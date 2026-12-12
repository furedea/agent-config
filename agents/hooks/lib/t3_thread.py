"""Judge `t3 thread` calls, which run outside the sandbox and hand work to another agent.

A lane starts only on an explicitly named Claude or Pi instance: without `--provider` T3 uses
the project's default, which may be Antigravity, and Antigravity must never be driven by another
agent on a subscription. Every other form must keep to the documented options so that no word can
change the data directory, the provider, or the target unseen. Whether a send targets a thread
this session started is the session's ownership check (`t3_ownership`).
"""

import re
from dataclasses import dataclass
from pathlib import Path

import hook_decision
import literal_words
import shell_syntax
from hook_decision import Verdict

PROGRAM = "t3"
PROVIDERS = frozenset({"claudeAgent", "pi"})
PROVIDER_REASON = (
    "BLOCKED: a T3 thread must name its provider instance: --provider claudeAgent or --provider pi, "
    "with --model. Without it T3 uses the project default, which may be Antigravity, and no other "
    "agent may drive Antigravity.\n\nCommand: {preview}\n\n" + hook_decision.REVIEW_HINT
)
MODEL_OPTION = "--option"
MODEL_OPTION_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9]*=[A-Za-z0-9._-]+")
# The ids `t3 project list` prints. T3 resolves an id, or a path inside a registered project, to
# that project and rejects a path in none of them (creating a project is the server's opt-in
# --auto-bootstrap-project-from-cwd, not a thread start), so either form names only a project the
# user already registered with T3; this deliberately widens the old "."-only start form.
PROJECT_ID_PATTERN = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


@dataclass(frozen=True, slots=True)
class Grammar:
    """The documented options and positional count of one `t3 thread` action."""

    valued: frozenset[str]
    flags: frozenset[str]
    positionals: int


GRAMMARS = {
    "start": Grammar(
        frozenset({"--title", "--provider", "--model", MODEL_OPTION, "--worktree", "--branch"}),
        frozenset({"--wait", "--no-wait", "--json", "--no-json", "--generate-title", "--no-generate-title"}),
        2,
    ),
    "send": Grammar(frozenset(), frozenset({"--wait", "--no-wait", "--json", "--no-json"}), 2),
    "show": Grammar(frozenset({"--messages"}), frozenset({"--json", "--no-json"}), 1),
    "list": Grammar(frozenset({"--project"}), frozenset({"--json", "--no-json"}), 0),
}
# A flag and its negation together may be read either way, last-wins included, so neither form is
# the one the hooks judge; a start naming both could also print a non-JSON reply that a later
# ownership record must never take for the server's launch result.
OPPOSING_FLAGS = (("--json", "--no-json"), ("--wait", "--no-wait"), ("--generate-title", "--no-generate-title"))


@dataclass(frozen=True, slots=True)
class ThreadCall:
    """A `t3 thread` call read word by word; a positional known only at run time is None."""

    action: str
    options: tuple[tuple[str, str], ...]
    positionals: tuple[str | None, ...]

    def values(self, name: str) -> list[str]:
        """Every value given for one option, in order; a flag's value is empty."""
        return [value for option, value in self.options if option == name]

    @property
    def target(self) -> str | None:
        """The thread a send or show names, as T3 reads it, or None when it is known only at run time."""
        thread = self.positionals[0]
        return None if thread is None else thread.strip()


@dataclass(frozen=True, slots=True)
class Unreadable:
    """A `t3 thread` call whose effect the guard cannot read from its words."""

    reason: str


def refusal(commands: tuple[shell_syntax.Command, ...]) -> Verdict:
    """Deny a thread start that does not name only allowed provider instances, wherever it runs."""
    for item in commands:
        words = _thread_words(item)
        if words is None or words[:1] != ("start",):
            continue
        providers = _provider_values(item, len(item.arguments) - len(words) + 1)
        if not providers or not {value for value in providers if value is not None} <= PROVIDERS:
            preview = shell_syntax.command_preview(item.raw)
            return hook_decision.deny(PROVIDER_REASON.format(preview=preview), "t3 thread start")
    return hook_decision.ALLOW


def objection(command: str, commands: tuple[shell_syntax.Command, ...]) -> Verdict:
    """Ask for a `t3 thread` call outside the documented, directly run, literal forms.

    The whole line of an excluded command runs outside the sandbox, so a substitution in any word,
    or another command in the line, would run there too.
    """
    literal = literal_words.allows_literal_rules(command, commands) and all(
        _thread_words(item) is not None or literal_words.is_read_only_filter(item) for item in commands
    )
    for item in commands:
        if _thread_words(item) is None:
            continue
        call = read(item)
        problem = (
            _direct_problem(item) or _form_problem(call) or _line_problem(call, literal, alone=len(commands) == 1)
        )
        if problem:
            preview = shell_syntax.command_preview(item.raw)
            return hook_decision.ask(f"Needs review: {problem}.\n\nCommand: {preview}", "t3 thread")
    return hook_decision.ALLOW


def read(item: shell_syntax.Command) -> ThreadCall | Unreadable | None:
    """The `t3 thread` call a command makes, or None when it makes none."""
    if _thread_words(item) is None:
        return None
    if item.arguments[1] != "thread" or len(item.arguments) < 3:
        return Unreadable("t3 options before the thread subcommand shift its words")
    action = item.arguments[2]
    grammar = GRAMMARS.get(action)
    if grammar is None:
        return Unreadable(f"t3 thread {action} is not a lane command")
    return _parse(item, action, grammar)


def _parse(item: shell_syntax.Command, action: str, grammar: Grammar) -> ThreadCall | Unreadable:
    options: list[tuple[str, str]] = []
    positionals: list[str | None] = []
    index = 3
    words = list(zip(item.arguments, item.dynamic, item.spreading, strict=True))
    while index < len(words):
        word, dynamic, spreading = words[index]
        index += 1
        if spreading:
            return Unreadable("a word may split into options at run time")
        if dynamic or word == "-" or not word.startswith("-"):
            positionals.append(None if dynamic else word)
            continue
        name, separator, attached = word.partition("=")
        if name in grammar.flags and not separator:
            options.append((name, ""))
            continue
        if name not in grammar.valued:
            return Unreadable(f"option {name} of t3 thread {action} needs the user's judgment")
        value = attached if separator else _next_value(words[index : index + 1], name)
        index += 0 if separator else 1
        if isinstance(value, Unreadable):
            return value
        options.append((name, value))
    if len(positionals) != grammar.positionals:
        return Unreadable(f"t3 thread {action} takes {grammar.positionals} words besides its options")
    return ThreadCall(action, tuple(options), tuple(positionals))


def _next_value(words: list[tuple[str, bool, bool]], name: str) -> str | Unreadable:
    """The literal word after a valued option; an option or a run-time word there cannot be read as its value."""
    if not words:
        return Unreadable(f"option {name} has no value")
    value, dynamic, spreading = words[0]
    if dynamic or spreading or value.startswith("-"):
        return Unreadable(f"the value of {name} is an option or known only at run time")
    return value


def _form_problem(call: ThreadCall | Unreadable | None) -> str:
    if isinstance(call, Unreadable):
        return call.reason
    if call is None:
        return ""
    names = [name for name, _ in call.options if name != MODEL_OPTION]
    if len(names) != len(set(names)):
        return "an option given twice may be read either way"
    if any(call.values(positive) and call.values(negative) for positive, negative in OPPOSING_FLAGS):
        return "an option and its negation given together may be read either way"
    return _start_problem(call) if call.action == "start" else ""


def _start_problem(call: ThreadCall) -> str:
    if not (call.values("--provider") and call.values("--model")):
        return "a thread start needs --provider claudeAgent or pi together with --model"
    if not set(call.values("--provider")) <= PROVIDERS:
        return "a thread start may name only the claudeAgent or pi provider instance"
    model_options = call.values(MODEL_OPTION)
    if not all(MODEL_OPTION_PATTERN.fullmatch(entry) for entry in model_options):
        return "a model option must be one literal id=value word"
    model_option_ids = [entry.partition("=")[0] for entry in model_options]
    if len(model_option_ids) != len(set(model_option_ids)):
        return "a model option id given twice may be read either way"
    project = call.positionals[0]
    if project is None or not (project == "." or PROJECT_ID_PATTERN.fullmatch(project) or Path(project).is_absolute()):
        return "a lane starts in ., a project id, or a project path, and any other project needs the user's judgment"
    return ""


def _line_problem(call: ThreadCall | Unreadable | None, literal: bool, *, alone: bool) -> str:
    """Why the line around a readable call cannot run unprompted: it must be literal, and a start recordable."""
    if not literal:
        return "the line runs outside the sandbox, so it must be literal t3 calls only"
    if isinstance(call, ThreadCall) and call.action == "start" and not (alone and call.values("--json")):
        return "only one plain t3 thread start --json records its thread, so this session could not message it"
    return ""


def _direct_problem(item: shell_syntax.Command) -> str:
    if item.wrapper_depth:
        return "a t3 thread call behind a wrapper or inside a script hides its form from the permission rules"
    if item.assignments:
        return "an environment assignment can move T3 to another data directory or server"
    if item.redirections:
        return "a redirect of an unsandboxed t3 call can read or write any file"
    return ""


def _thread_words(item: shell_syntax.Command) -> tuple[str, ...] | None:
    """The words after the first `thread` of a t3 call, or None when the command is no t3 thread call."""
    if not item.arguments or item.program_is_dynamic or Path(item.arguments[0]).name != PROGRAM:
        return None
    arguments = item.arguments[1:]
    return arguments[arguments.index("thread") + 1 :] if "thread" in arguments else None


def _provider_values(item: shell_syntax.Command, start: int) -> list[str | None]:
    """Every `--provider` value after the action word; a value known only at run time is None."""
    values: list[str | None] = []
    arguments = item.arguments
    for index in range(start, len(arguments)):
        word = arguments[index]
        if word.startswith("--provider="):
            values.append(None if item.dynamic[index] else word.partition("=")[2])
        elif word == "--provider" and index + 1 < len(arguments):
            values.append(None if item.dynamic[index + 1] else arguments[index + 1])
    return values
