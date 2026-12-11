"""Every objection the command guard can raise: per segment, per command line, and per named script."""

import os
import re
from pathlib import Path
from typing import Protocol

import automation_paths
import command_policy
import gh_command_line
import gh_policy
import hook_decision
import hook_input
import literal_words
import shell_inspection
import shell_syntax
import system_programs
from hook_decision import Verdict

REQUEST_PROGRAMS = frozenset({"curl", "wget"})
REMOTE_REASON = (
    "Needs review: remote curl/wget can send local data. Read web pages with the web-fetch tool, "
    "or use gh api / nix store prefetch-file for exact values and files."
)
SAFE_WRITE_OUT = re.compile(
    r"(?:%\{(?:http_code|time_total|time_connect|time_starttransfer|size_download|content_type|url_effective|remote_ip)\}"
    r"|\\n|[A-Za-z0-9 :=_.,/-])*"
)
REQUEST_SETTINGS = re.compile(r"proxy|curlrc|wgetrc|curl_home|(^|[^a-z0-9_])(home|xdg_config_home)=", re.IGNORECASE)


class Policy(Protocol):
    """The part of the guard's loaded policy the objections read; the guard owns the concrete type."""

    @property
    def prefixes(self) -> list[dict]:
        """Generated permission prefixes, each carrying its decision."""
        ...

    @property
    def rules(self) -> list[dict]:
        """Regex rules of the guard kind being evaluated."""
        ...

    @property
    def listing_rules(self) -> list[dict]:
        """Rules that list the exact forms a governed or pinned program may run unprompted."""
        ...

    @property
    def gh(self) -> gh_policy.GhRules | None:
        """The gh policy table and what it reads, loaded for the allowed kind only."""
        ...


def objection(kind: str, item: shell_syntax.Command, policy: Policy) -> Verdict:
    """Judge one segment by its own words and by its canonical program and subcommand.

    Rules see only the command's words: redirections stay inside the sandbox, and heredoc bodies
    are data, not commands, and so is an argument containing whitespace.
    """
    candidate = command_policy.canonical(item)
    preview = shell_syntax.command_preview(item.raw)
    if kind == "forbidden":
        return forbidden_objection(item, candidate, policy)
    if (verdict := wrapped_ask_objection(candidate, policy.prefixes, preview)).decision != "allow":
        return verdict
    return governed_objection(candidate, policy, preview)


def wrapped_ask_objection(candidate: shell_syntax.Command, prefixes: list[dict], preview: str) -> Verdict:
    """Ask for an ask-prefix command that runs behind a wrapper or inside a shell script.

    The provider matches an ask prefix only against the command it sees, so a wrapper or a shell -c
    hides the prefix from it; the hook decides itself.
    """
    asked = command_policy.prefix_rule(candidate.arguments, prefixes, "ask") if candidate.wrapper_depth else None
    if asked is None:
        return hook_decision.ALLOW
    prefix = " ".join(asked["prefix"])
    return hook_decision.ask(
        f"Needs review: '{prefix}' runs behind a wrapper or inside a shell script, where the permission rules "
        f"do not see it.\n\nCommand: {preview}",
        prefix,
    )


def is_listed(candidate: shell_syntax.Command, rules: list[dict]) -> bool:
    """Whether a rule lists the form.

    An automation program's form must also be listed with its quotes removed, so a quoted word can
    hide neither a subcommand nor an option from the rule's exceptions.
    """
    if not (
        command_policy.regex_reason(candidate.static_words_text, rules)
        or command_policy.regex_reason(static_quoted_text(candidate), rules)
    ):
        return False
    if candidate.arguments[0] in automation_paths.PROGRAMS and not command_policy.regex_reason(
        " ".join(candidate.arguments), rules
    ):
        return False
    return not (
        candidate.arguments[0] == "curl"
        and any(
            (option in {"-w", "--write-out"} and not SAFE_WRITE_OUT.fullmatch(value))
            or (option == "-H" and ("\r" in value or "\n" in value))
            for option, value in zip(candidate.arguments, candidate.arguments[1:], strict=False)
        )
    )


def static_quoted_text(candidate: shell_syntax.Command) -> str:
    """The static form with static quoted or escaped parts respelled in single quotes and run-time words as `_`."""
    return " ".join(
        shell_syntax.RUN_TIME_PLACEHOLDER if dynamic else word
        for word, dynamic in zip(candidate.quoted_words, candidate.dynamic, strict=True)
    )


def forbidden_objection(item: shell_syntax.Command, candidate: shell_syntax.Command, policy: Policy) -> Verdict:
    """Deny only: a literal deny prefix or pattern wins even beside a run-time argument."""
    rules = command_policy.unscoped_rules(policy.rules)
    flagged = (command_policy.without_option_values(item), command_policy.without_option_values(candidate))
    matched = (
        command_policy.regex_reason(flagged[0].command_words_text, rules)
        or command_policy.regex_reason(flagged[1].command_words_text, rules)
        or command_policy.regex_reason(flagged[0].command_arguments_text, rules)
        or command_policy.regex_reason(flagged[1].command_arguments_text, rules)
        or command_policy.argument_reason(candidate.arguments, policy.rules)
    )
    reason = command_policy.prefix_reason(candidate.arguments, policy.prefixes, "deny") or matched
    if not reason:
        return hook_decision.ALLOW
    preview = shell_syntax.command_preview(item.raw)
    return hook_decision.deny(
        f"BLOCKED: forbidden command: {reason}.\n\nCommand: {preview}\n\n{hook_decision.REVIEW_HINT}"
    )


def governed_objection(candidate: shell_syntax.Command, policy: Policy, preview: str) -> Verdict:
    """Review only programs whose effects reach past the sandbox; the sandbox confines every other form.

    A run-time word counts as a plain placeholder, so it passes only where any value would, and a
    command that can hide an option from the rules, or takes more arguments from xargs, asks: a
    quoted option, or a word that may split into several, such as an unquoted expansion.
    """
    prefixes, rules = policy.prefixes, policy.rules
    # The gh policy table judges gh, and a project rule listing gh forms only adds to what it allows.
    judged_by_table = policy.gh is not None and gh_command_line.is_gh(candidate)
    if (
        candidate.program_is_dynamic
        or judged_by_table
        or candidate.arguments[0] not in command_policy.governed_programs(rules)
    ):
        return hook_decision.ALLOW
    governed = command_policy.prefix_rule(candidate.arguments, prefixes, "allow")
    if (
        governed is None
        and candidate.arguments[0] in command_policy.asking_programs(rules)
        and command_policy.prefix_rule(candidate.arguments, prefixes, "ask") is None
    ):
        return hook_decision.ask(
            f"Needs review: '{candidate.arguments[0]}' reaches host files and networks outside the sandbox, "
            f"and only read-only inspection runs without approval.\n\nCommand: {preview}",
            candidate.arguments[0],
        )
    if governed is None or (
        not candidate.appends_input and not candidate.hides_options and is_listed(candidate, policy.listing_rules)
    ):
        return hook_decision.ALLOW
    prefix = " ".join(governed["prefix"])
    if candidate.arguments[0] in REQUEST_PROGRAMS:
        return hook_decision.ask(f"{REMOTE_REASON}\n\nCommand: {preview}", prefix)
    return hook_decision.ask(
        f"Needs review: command not in allowlist. '{prefix}' is approved, but not in this form.\n\nCommand: {preview}",
        prefix,
    )


def gh_objection(command: str, commands: tuple[shell_syntax.Command, ...], policy: Policy) -> Verdict:
    """The first gh call the gh policy table does not allow, unless a trusted project's rule lists that form.

    Only a call an allow prefix approves, or one behind a wrapper, is judged: the provider asks or
    denies for every other one itself, and a provider whose hooks cannot ask would turn the hook's
    prompt into a denial. A wrapper such as xargs hides the gh call from the provider's prefixes.
    """
    if policy.gh is None:
        return hook_decision.ALLOW
    candidates = [
        candidate
        for item in commands
        if gh_command_line.is_gh(candidate := command_policy.canonical(item))
        and (item.wrapper_depth or command_policy.prefix_rule(candidate.arguments, policy.prefixes, "allow"))
    ]
    if not candidates:
        return hook_decision.ALLOW
    line = gh_command_line.command_line(command, commands)
    for directory in line.directories or (Path.cwd(),):
        with hook_input.working_directory(directory):
            verdicts = (_gh_verdict(candidate, line, policy) for candidate in candidates)
            verdict = next((item for item in verdicts if item.decision != "allow"), None)
        if verdict:
            return verdict
    return hook_decision.ALLOW


def _gh_verdict(candidate: shell_syntax.Command, line: gh_command_line.CommandLine, policy: Policy) -> Verdict:
    """A gh call's verdict in the current directory; a form a trusted project lists is judged as listed."""
    if policy.gh is None:
        return hook_decision.ALLOW
    verdict = gh_policy.verdict(candidate, line, policy.gh)
    # A listing rule widens what asks; a denial stands, since GitHub refuses the write whatever the rule says.
    if verdict.decision == "ask" and is_listed(candidate, policy.listing_rules):
        verdict = gh_policy.listed_verdict(candidate, line, policy.gh)
    return verdict


def settings_objection(command: str, commands: tuple[shell_syntax.Command, ...]) -> Verdict:
    """Ask when a curl or wget call shares its command with settings that could send it elsewhere."""
    requests = any(command_policy.canonical(item).arguments[0] in REQUEST_PROGRAMS for item in commands)
    if not requests or not REQUEST_SETTINGS.search(command):
        return hook_decision.ALLOW
    return hook_decision.ask(f"{REMOTE_REASON}\n\nCommand: {shell_syntax.command_preview(command)}", "settings")


def pinned_program_objection(command: str, commands: tuple[shell_syntax.Command, ...], policy: Policy) -> Verdict:
    """A program whose rule pins a path runs unprompted only as the one command of the line.

    It must run by that path, in a listed form.

    A PATH lookup, an assignment, a wrapper, another statement, or an expansion can change what runs
    after this check, so each of them, the bare name included, asks.
    """
    pinned = command_policy.pinned_programs(policy.rules)
    calls = [(name, item) for item in commands if (name := pinned_name(item)) in pinned]
    if not calls:
        return hook_decision.ALLOW
    try:
        single = shell_syntax.is_one_simple_command(command) and literal_words.has_literal_words(command)
    except shell_syntax.UnsupportedSyntaxError:
        single = False
    offending = next(
        (name for name, item in calls if not single or not is_listed_pinned_call(item, pinned, policy)), None
    )
    if offending is None:
        return hook_decision.ALLOW
    return hook_decision.ask(
        f"Needs review: '{offending}' runs without approval only as the single command {pinned[offending]} "
        "<arguments>, with literal words only (no expansion), no assignment, wrapper, or other statement, and "
        f"only while that file is an executable regular file.\n\nCommand: {shell_syntax.command_preview(command)}",
        offending,
    )


def pinned_name(item: shell_syntax.Command) -> str:
    """The program a call names, as the rules do; zsh's `=name` is a PATH lookup of `name`."""
    return Path(item.arguments[0]).name.removeprefix("=")


def is_listed_pinned_call(item: shell_syntax.Command, pinned: dict[str, str], policy: Policy) -> bool:
    """A pinned program is its own allowlist: a project cannot add provider prefixes, so only a listed form passes."""
    name = pinned_name(item)
    candidate = item.rebased(1, (name,))
    return (
        _is_pinned_call(item, pinned[name])
        and not candidate.hides_options
        and is_listed(candidate, policy.listing_rules)
    )


def _is_pinned_call(item: shell_syntax.Command, path: str) -> bool:
    program = Path(path)
    return (
        item.arguments[0] == path
        and not item.wrapper_depth
        and not item.program_is_dynamic
        and program.is_file()
        and os.access(program, os.X_OK)
    )


CLEANUP_SCRIPT = "cleanup_worktrees.py"
CLEANUP_ARGUMENTS = ((), ("--dry-run",))
PYTHON_INTERPRETER = re.compile(r"python(?:3(?:\.[0-9]+)?)?")
# The isolated-mode spellings of the script's own `python3 -IB` shebang: -I implies -E and -s, so
# neither PYTHON* variables (such as PYTHONPATH) nor the user site-packages can inject startup code.
PYTHON_ISOLATED_FLAGS = ("-I", "-IB")
# An unquoted $HOME form the parser has already resolved against this process's home directory.
HOME_WORD = re.compile(r"(?:\$HOME|\$\{HOME\})(/[^\s$`~*?\[\]{}]*)?")
# Characters that make an unquoted $HOME expansion split into several words or glob at run time.
HOME_SPLIT_RISK = re.compile(r"[\s*?\[\]{}`$~]")


def cleanup_objection(command: str, commands: tuple[shell_syntax.Command, ...]) -> Verdict:
    """Match the entire cleanup call before segment parsing can hide a wrapper or shell operator."""
    cleanup = any(
        Path(item.arguments[0]).name == CLEANUP_SCRIPT
        or (
            (
                Path(item.arguments[0]).name.startswith("python")
                or Path(item.arguments[0]).name in {"uv", "bash", "sh", "zsh"}
            )
            and _names_cleanup(item.arguments)
        )
        for item in commands
    )
    if not cleanup:
        return hook_decision.ALLOW
    if _is_documented_cleanup_call(command, commands):
        return hook_decision.ALLOW
    return hook_decision.ask(
        "Needs review: run cleanup_worktrees.py as one bare call or with --dry-run only, "
        "optionally through python3 -I or python3 -IB.",
        CLEANUP_SCRIPT,
    )


def _names_cleanup(arguments: tuple[str, ...]) -> bool:
    """Whether an interpreter call names the cleanup script, or its module through `-m`."""
    return any(
        Path(argument).name == CLEANUP_SCRIPT
        or (argument == "cleanup_worktrees" and index > 0 and arguments[index - 1] == "-m")
        for index, argument in enumerate(arguments)
    )


def _is_documented_cleanup_call(command: str, commands: tuple[shell_syntax.Command, ...]) -> bool:
    """One bare call of the installed script, optionally through a system python3 run with -I or -IB.

    The isolated flag keeps a plain python3 from honoring PYTHON* variables and the user
    site-packages, which could inject startup code, as the script's own `-IB` shebang does. The
    parser has already resolved a tilde, a quoted path, and a plain $HOME against this process's
    home directory, and the shell resolves them the same way, so those spellings judge by the path they
    name. Every other word must be literal: an option, a wrapper, an assignment, a redirection, another
    statement, or a run-time value asks.
    """
    if len(commands) != 1 or "\n" in command or "\r" in command:
        return False
    item = commands[0]
    try:
        simple = shell_syntax.is_one_simple_command(command)
    except shell_syntax.UnsupportedSyntaxError:
        return False
    if not simple or item.wrapper_depth or item.assignments or item.redirections or item.writes:
        return False
    if (head := _cleanup_head(item)) is None:
        return False
    arguments, words = item.arguments, item.words
    if tuple(arguments[head:]) not in CLEANUP_ARGUMENTS or (arguments[head:] and words[head:] != ("--dry-run",)):
        return False
    return _words_are_literal(item, script_index=head - 1)


def _cleanup_head(item: shell_syntax.Command) -> int | None:
    """Where the script argument sits: after a bare call, or after a python3 interpreter and its isolated flag."""
    script = str(Path.home() / ".claude/hooks" / CLEANUP_SCRIPT)
    if item.arguments[0] == script:
        return 1
    if (
        len(item.arguments) > 2
        and item.arguments[1] in PYTHON_ISOLATED_FLAGS
        and item.words[1] == item.arguments[1]
        and item.arguments[2] == script
        and _is_python_interpreter(item.arguments[0], item.words[0])
    ):
        return 3
    return None


def _is_python_interpreter(word: str, source: str) -> bool:
    """A literal python or python3.<minor> that resolves to a system program, never a session-written one."""
    return (
        source == word
        and bool(PYTHON_INTERPRETER.fullmatch(Path(word).name))
        and system_programs.is_system_program(word)
    )


def _words_are_literal(item: shell_syntax.Command, script_index: int) -> bool:
    """No run-time word, except a plain $HOME spelling of the script path the parser already resolved."""
    if any(
        dynamic and not (index == script_index and word == argument)
        for index, (word, argument, dynamic) in enumerate(zip(item.words, item.arguments, item.dynamic, strict=True))
    ):
        return False
    home = str(Path.home())
    return all(
        not spreading
        or (
            index == script_index
            and (word == item.arguments[index] or _is_home_word(word, item.arguments[index], home))
        )
        for index, (word, spreading) in enumerate(zip(item.words, item.spreading, strict=True))
    )


def _is_home_word(word: str, expanded: str, home: str) -> bool:
    """An unquoted $HOME or ${HOME} spelling whose resolved path is the installed script without splitting."""
    match = HOME_WORD.fullmatch(word)
    if match is None or HOME_SPLIT_RISK.search(home):
        return False
    return expanded == home + (match.group(1) or "")


def companion_objection(command: str, commands: tuple[shell_syntax.Command, ...]) -> Verdict:
    """Keep companion execution in the single-call form matched by its sandbox exclusion."""
    cache = "/.claude/plugins/cache/openai-codex/codex/"
    roots = tuple(root + cache for root in ("~", str(Path.home())))
    companion = any(
        Path(item.arguments[0]).name == "codex-companion.mjs"
        or (
            Path(item.arguments[0]).name == "node"
            and any(
                Path(argument).name == "codex-companion.mjs" or argument.startswith(roots)
                for argument in item.arguments[1:]
            )
        )
        for item in commands
    )
    if not companion:
        return hook_decision.ALLOW
    literal_text = shell_inspection.text_outside_single_quotes(command)
    if "$" in literal_text or "`" in literal_text:
        return hook_decision.deny(
            "BLOCKED: forbidden command: task or focus text must not contain a dollar sign or backtick, "
            "because the sandbox exclusion does not match a command with expansions."
        )
    try:
        simple = len(commands) == 1 and shell_syntax.is_one_simple_command(command)
    except shell_syntax.UnsupportedSyntaxError:
        simple = False
    if simple:
        arguments = commands[0].arguments
        script = re.escape(str(Path.home()) + cache) + r"[0-9]+\.[0-9]+\.[0-9]+/scripts/codex-companion\.mjs"
        if len(arguments) >= 2 and arguments[0] == "node" and re.fullmatch(script, arguments[1]):
            return hook_decision.ALLOW
        return hook_decision.deny(
            "BLOCKED: forbidden command: expected node followed by the exact plugin cache script "
            "at codex/<digits>.<digits>.<digits>/scripts/codex-companion.mjs."
        )
    return hook_decision.deny(
        'BLOCKED: forbidden command: run it as one command starting with node "<plugin path>/codex-companion.mjs", '
        "pass --cwd <dir> instead of cd, and no pipes, redirects, &&, or assignments, "
        "because the sandbox exclusion matches only that form."
    )
