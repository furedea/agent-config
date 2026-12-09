"""Judge each gh call by its effect: classify it, find where it acts, and look the pair up in the gh policy table.

A read, or a change to the local checkout only, runs on any repository. A write runs unprompted
only when a grant covers its operation on the target class. The agent's gh token reads public
repositories only, so where gh-gw is installed a write the table's gateway section names is denied
with the gh-gw command that performs it; every other write asks, as does any call the guard cannot classify. What a
granted call sends to GitHub is scanned for secrets first.
"""

import os
import re
from dataclasses import dataclass, replace
from pathlib import Path

import gh_environment
import gh_invocation
import gh_options
import gh_repository
import github_push
import hook_decision
import secret_content
import shell_syntax
import trusted_owners
import write_protected_paths
from gh_catalog import Catalog, Effect, TargetClass
from gh_command_line import (
    QUOTED_HEREDOC,
    CommandLine,
    input_redirects,
)
from gh_invocation import GhCall, Unclassified
from gh_repository import Repository
from hook_decision import Verdict

SENT_FILE_LIMIT_BYTES = 100000
GITHUB_HOST = "github.com"
# Input redirections in a call's trailer: a heredoc whose delimiter is quoted keeps its body literal
# and in the line; a file is read at run time; anything else, a herestring, an unquoted heredoc, or a
# descriptor copy, may carry text the guard cannot read.
INPUT_FILE = re.compile(r"^<\s*((?:~/)?[^\s$`'\"\\*?\[<>&(~][^\s$`'\"\\*?\[<>&(]*)$")
# A file named by a quoted parameter, which stays one path and is read like a body file named at run time.
RUN_TIME_FILE = re.compile(r'^<\s*"[^"`]*\$[^"`]*"$')
# A plain parameter in the line's text; one the environment lacks expands to nothing, as in the shell.
PLAIN_PARAMETER = re.compile(r"\$(?:([A-Za-z_][A-Za-z0-9_]*)|\{([A-Za-z_][A-Za-z0-9_]*)\})")
LINE_READ_REASON = (
    "shares its line with another command on the line that may write a file or run a program, so the guard "
    "cannot tell which host gh will reach; run gh as its own Bash call, with --repo given literally, "
    "and no cd or variable assignment on the same line"
)
READ_ONLY_TOKEN = "writes to GitHub, but the agent's gh token reads public repositories only"
IRREVERSIBLE_REASON = "cannot be taken back or promotes work (class D)"
TARGET_REASONS = {
    TargetClass.UNTRUSTED: "writes to a repository whose owner is not in trusted_owners.json (class C)",
    TargetClass.UNRESOLVED: "writes to a repository the guard cannot determine before the call (class C)",
    TargetClass.NODE: "is a GraphQL mutation outside the reversible allowlist (class D)",
    TargetClass.TRUSTED: "is not granted on a trusted repository",
}


@dataclass(frozen=True, slots=True)
class GhRules:
    """Everything the gh judgement reads: the policy table, the trusted owners, and the secret patterns."""

    catalog: Catalog
    trusted: trusted_owners.TrustedOwners
    secret_patterns: Path
    # The paths no agent can write, where a gh configuration directory is out of reach of the line.
    protected: write_protected_paths.WriteProtectedPaths
    # The calling provider's commands run in a sandbox that keeps them out of the gh configuration path.
    sandboxed_commands: bool = False
    # A trusted project's listing rule covers the call: the table's classification and grants do not apply.
    listed: bool = False


def verdict(candidate: shell_syntax.Command, line: CommandLine, rules: GhRules) -> Verdict:
    """Allow a gh call a grant covers and that sends no secret, deny a write gh-gw makes instead, and ask otherwise."""
    preview = shell_syntax.command_preview(candidate.raw)
    call = _judged_call(candidate, line, rules)
    if isinstance(call, Unclassified):
        if rules.listed:
            return _listed_unclassified_verdict(candidate, line, rules)
        return _ask(f"cannot classify this gh call: {call.reason}", preview)
    if isinstance(call, str):
        return _ask(call, preview)
    if refusal := _gateway_refusal(call, line, rules):
        return hook_decision.deny(f"BLOCKED: '{call.label}' {refusal}.\n\nCommand: {preview}", f"gh {call.label}")
    ungranted = _ungranted(call, line, rules)
    problem = f"'{call.label}' {ungranted}" if ungranted else _sent_secret_problem(call, line, rules)
    return _ask(problem, preview, call.label) if problem else hook_decision.ALLOW


def _listed_unclassified_verdict(candidate: shell_syntax.Command, line: CommandLine, rules: GhRules) -> Verdict:
    """A listed form the table cannot classify passes only with literal words and no secret among them.

    Without a classification the guard cannot tell which word is a body or a file, so a value known only
    at run time asks rather than leave unscanned.
    """
    preview = shell_syntax.command_preview(candidate.raw)
    if any(candidate.dynamic):
        return _ask("a listed gh form the table cannot classify takes a value known only at run time", preview)
    problem = _secret_problem(f"{line.source}\n{line.arguments}", rules)
    return _ask(problem, preview) if problem else hook_decision.ALLOW


def listed_verdict(candidate: shell_syntax.Command, line: CommandLine, rules: GhRules) -> Verdict:
    """A form a trusted project lists skips only the table's classification and grants; every other check stays."""
    return verdict(candidate, line, replace(rules, listed=True))


def _sent_secret_problem(call: GhCall, line: CommandLine, rules: GhRules) -> str:
    return _secret_problem("\n".join([_sent_text(call, line), line.arguments]), rules)


def _secret_problem(text: str, rules: GhRules) -> str:
    """Which secret pattern matches what a call sends, or an empty string."""
    match = secret_content.first_match(text, rules.secret_patterns)
    return f"{match.message} ({match.name}) in what this gh call sends to GitHub" if match else ""


def _judged_call(candidate: shell_syntax.Command, line: CommandLine, rules: GhRules) -> GhCall | Unclassified | str:
    """The classified call with its standard input resolved, or why the guard cannot judge it."""
    if problem := gh_environment.environment_problem(line):
        return problem
    if line.hides_code:
        return "zsh may evaluate a subscript or assignment on this line as code the guard cannot see"
    if line.changes_environment:
        return "the line sets variables or an environment that may change where gh goes"
    call = gh_invocation.classify(candidate, rules.catalog, single_call=line.single_call)
    if isinstance(call, Unclassified):
        return call
    stdin = _with_stdin(call, candidate)
    if isinstance(stdin, str):
        return f"this gh call {stdin or 'reads its body from a pipe or terminal'}"
    return stdin


def _expand_parameters(text: str) -> str:
    return PLAIN_PARAMETER.sub(lambda match: _shell_value(match[1] or match[2]), text)


def _shell_value(name: str) -> str:
    """What a plain parameter holds in a shell started in the hook's directory with the hook's environment."""
    return str(Path.cwd()) if name == "PWD" else os.environ.get(name, "")


def _ask(reason: str, preview: str, operation: str = "") -> Verdict:
    return hook_decision.ask(f"Needs review: {reason}.\n\nCommand: {preview}", f"gh {operation}".strip())


def _gateway_refusal(call: GhCall, line: CommandLine, rules: GhRules) -> str:
    """Why gh cannot make an ungranted write the gateway section names, and what makes it instead; else empty."""
    gateway = rules.catalog.gateway
    if not github_push.gateway_installed() or not all(operation in gateway for operation in call.operations):
        return ""
    if _granted(call, _target(call, line, rules.trusted), rules):
        return ""
    commands = [gateway[operation] for operation in call.operations]
    if None in commands:
        return f"{READ_ONLY_TOKEN}, and no gh-gw operation performs it; leave it to the user"
    runs = " and ".join(f"`{command} --repo <owner>/<name>`" for command in dict.fromkeys(commands))
    return f"{READ_ONLY_TOKEN}. Run {runs} instead, which asks the GitHub Gateway; `--help` lists the options"


def _granted(call: GhCall, target: TargetClass, rules: GhRules) -> bool:
    return rules.listed or all(rules.catalog.grant(target, operation, call.effect) for operation in call.operations)


def _ungranted(call: GhCall, line: CommandLine, rules: GhRules) -> str:
    """Why no grant allows the call where it acts, or an empty string when one does."""
    if call.reads_working_repository:
        if problem := _read_host_problem(call, line, rules):
            return problem
    target = _target(call, line, rules.trusted)
    if not _granted(call, target, rules):
        return IRREVERSIBLE_REASON if call.effect is Effect.IRREVERSIBLE else TARGET_REASONS[target]
    if "repo.clone" in call.operations and gh_environment.clone_may_run_code():
        return "clones with a hook template, hooks path, filter, or credential helper that may run code"
    return _file_problem(call, line)


def _read_host_problem(call: GhCall, line: CommandLine, rules: GhRules) -> str:
    """Why the host a read reaches cannot be settled before the call, or an empty string.

    A literal --repo OWNER/REPO names no host: gh takes GH_HOST or the default host of its configuration, and
    the configuration's `http_unix_socket` sends gh's HTTP traffic, the token included, to a local socket
    whatever the host is (#282). Another command on the line that may write a file or run a program can rewrite
    that configuration, or the remotes, after the hook has read them. So beside such a command only a --repo read
    whose configuration no agent can write passes (#289); everything else it reads for that call comes from the
    environment, which the line could change only by an assignment that already asks:

    - GH_HOST, GH_REPO, GH_CONFIG_DIR, HOME, XDG_CONFIG_HOME, proxies, and CA bundles are variables.
    - Aliases, the pager, and `http_unix_socket` live in config.yml and hosts.yml, inside the protected directory,
      which only a provider that sandboxes commands keeps from shell writes.
    - The working directory's remotes and git configuration are not read once --repo names the repository.
    - Extensions cannot shadow a built-in command, and the state and cache directories choose no host.
    """
    if line.changes_directory and not (call.names_repository and _config_out_of_reach(rules)):
        return LINE_READ_REASON
    if not (call.names_repository or _remotes_on_github()):
        return "reads a repository whose host the working directory's remotes may not keep on github.com"
    return ""


def _config_out_of_reach(rules: GhRules) -> bool:
    """Whether no command on the line can write gh's configuration: file tools and the sandbox both refuse it.

    The file guard refuses the path for every provider, but only Claude's sandbox and Codex's guarded profile keep
    shell commands out; the other providers' shells could still write it.
    """
    return rules.sandboxed_commands and gh_environment.config_is_protected(rules.protected)


def _file_problem(call: GhCall, line: CommandLine) -> str:
    """Why the files a call sends cannot be scanned as they will be sent, or an empty string."""
    if (call.files or call.unscanned_files) and not line.single_call:
        return "sends a file another command on the line may write after the guard reads it"
    # gh_options expands only TMPDIR and HOME, which the hook shares with the sandboxed shell. Any other path
    # named at run time may name another file than the hook scans, so it asks until the GitHub Gateway (#181).
    if call.unscanned_files:
        return "sends a file named at run time, which the guard cannot scan as gh will read it"
    return _scan_problem([Path(name) for name in call.files])


def _scan_problem(paths: list[Path]) -> str:
    """Why the scan cannot read sent files as gh will: missing, unreadable, not regular, or too large."""
    if any(not path.exists() for path in paths):
        return "sends a file that does not exist yet, so the guard cannot scan what gh will read"
    if any(not os.access(path, os.R_OK) for path in paths):
        return "sends a file the guard cannot read to scan"
    if any(_is_irregular(path) for path in paths):
        return "sends a FIFO, device, or other file that is not a regular file"
    if any(_exceeds_scan(path) for path in paths):
        return "sends a file larger than the secret scan reads"
    return ""


def _with_stdin(call: GhCall, candidate: shell_syntax.Command) -> GhCall | str:
    """The call with what its standard input sends, or why the guard cannot read that input.

    Input written in the line, a heredoc or herestring without expansions, is part of the scanned
    line; one literal file is scanned; a file named at run time counts as unscanned, as a body file
    would. Expanded input, a descriptor copy, several redirections, or a pipe cannot be read.
    """
    if not call.reads_stdin:
        return call
    redirects = input_redirects(candidate)
    if len(redirects) != 1:
        return "reads its body from input the guard cannot see" if redirects else ""
    redirect = redirects[0].removeprefix("0")
    if redirect.startswith("<<"):
        expands = not QUOTED_HEREDOC.match(redirect) and re.search(r"[$`\\]", candidate.trailer)
        return "sends input that expands at run time" if expands else call
    if match := INPUT_FILE.match(redirect):
        return _with_stdin_file(call, match[1])
    if RUN_TIME_FILE.match(redirect):
        return replace(call, unscanned_files=(*call.unscanned_files, redirect.removeprefix("<").strip()))
    return "reads its body from input the guard cannot see"


def _with_stdin_file(call: GhCall, name: str) -> GhCall | str:
    """The call with a literal file its standard input reads, judged like any sent file path.

    The redirect's text is the shell's own, so a leading `~/` is the home directory, as the shell expands it.
    """
    try:
        path = gh_invocation.sent_path(str(Path(name).expanduser()))
    except (gh_options.UnclassifiableError, RuntimeError) as error:
        return f"cannot send its standard input: {error}"
    if path == "-":
        return "reads its body from the shell's own standard input"
    return replace(call, files=(*call.files, path))


def _target(call: GhCall, line: CommandLine, trusted: trusted_owners.TrustedOwners) -> TargetClass:
    """Where a write acts; a read or local change is judged as acting on a trusted target, which it does not need.

    gh resolves the repository of the working directory at run time, so the guard resolves it only
    for a call that is the whole line: nothing on it can change the directory, remotes, or GH_REPO.
    """
    if call.effect in {Effect.READ, Effect.LOCAL}:
        return TargetClass.TRUSTED
    if call.unknown_target or os.environ.get("GH_HOST", GITHUB_HOST).lower() != GITHUB_HOST:
        return TargetClass.UNRESOLVED
    if call.node:
        return TargetClass.NODE
    repositories = call.repositories
    if call.implicit:
        repositories = _working_repositories() if line.single_call else ()
    if not repositories:
        return TargetClass.UNRESOLVED
    repositories = (*repositories, *call.related)
    owners_trusted = all(repository.owner.lower() in trusted.owners for repository in repositories)
    return TargetClass.TRUSTED if owners_trusted else TargetClass.UNTRUSTED


def _working_repositories() -> tuple[Repository, ...]:
    """Every repository gh may pick for the working directory: GH_REPO, or each remote as git resolves it.

    A remote whose URL does not name a github.com repository leaves the target unresolved, since gh
    may still map it to one through an ssh alias or a URL rewrite the guard does not follow.
    """
    if configured := os.environ.get("GH_REPO"):
        repository = gh_repository.repository(configured)
        return (repository,) if repository else ()
    urls = _remote_urls()
    if urls is None:
        return ()
    origins = [trusted_owners.parse_origin(url) for url in urls]
    resolved = [gh_repository.repository(value) for value in _resolved_defaults()]
    if None in origins or None in resolved:
        return ()
    return (*(Repository(owner, name) for owner, name in filter(None, origins)), *filter(None, resolved))


def _remotes_on_github() -> bool:
    """Whether every remote of the working directory, and its gh default, names a github.com repository."""
    urls = _remote_urls()
    if urls is None:
        return False
    origins_known = all(trusted_owners.parse_origin(url) for url in urls)
    return origins_known and all(gh_repository.repository(value) for value in _resolved_defaults())


def _remote_urls() -> set[str] | None:
    """Each remote URL as git resolves it, insteadOf rewrites applied; None when git cannot be asked."""
    output = gh_environment.git_output("remote", "-v")
    if output is None:
        return None
    return {line.split()[1] for line in output.splitlines() if len(line.split()) >= 2}


def _resolved_defaults() -> list[str]:
    """Each repository a remote's gh-resolved setting names; `base` points at that remote itself."""
    output = gh_environment.git_output("config", "--get-regexp", r"^remote\..*\.gh-resolved$")
    if output is None:
        return ["unreadable"]
    values = [line.split(" ", 1)[-1].strip() for line in output.splitlines()]
    # `base` marks the remote it is set on, whose URL is already among the remotes.
    return [value for value in values if value != "base"]


def _sent_text(call: GhCall, line: CommandLine) -> str:
    """The command text, inline bodies and heredocs included, and the start of each literal file the call sends."""
    # A line reaching here assigns nothing gh reads, so each plain parameter in gh's words holds the harness
    # environment's value.
    expanded = _expand_parameters(line.source)
    return "\n".join([line.source, expanded, *(_file_head(Path(name)) for name in call.files)])


def _is_irregular(path: Path) -> bool:
    """Whether a path exists but is not a regular file; opening a FIFO would block the hook and drain gh's input."""
    return path.exists() and not path.is_file()


def _exceeds_scan(path: Path) -> bool:
    """Whether a regular file is longer than the part the secret scan reads."""
    return path.is_file() and path.stat().st_size > SENT_FILE_LIMIT_BYTES


def _file_head(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        with path.open("rb") as stream:
            return stream.read(SENT_FILE_LIMIT_BYTES).decode(errors="replace")
    except OSError:
        return ""
