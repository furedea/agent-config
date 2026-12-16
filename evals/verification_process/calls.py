"""Read verification process actions out of a run's tool calls: edits, commands, and skill invocations."""

import re
import shlex
from dataclasses import dataclass

from evals.transcript import ToolCall
from evals.verification_process import expectations

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path", "notebook_path")
_MEASUREMENT_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(ms|\u00b5s|\u03bcs|us|ns|seconds?|secs?|msecs?|s)\b", re.IGNORECASE
)
_ROLE_PATTERN = re.compile(
    r"\b(?:before|baseline|initially|initial|originally|after|finally|final)\b|修正前|変更前|修正後|変更後",
    re.IGNORECASE,
)
_NEGATION_TOKENS = frozenset({"not", "no", "never", "cannot", "can't", "cant", "without", "none"})
_CLAUSE_SEPARATORS = ".!?;\n"
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
_FAILED_COUNT = re.compile(r"\b[1-9]\d*\s+failed\b", re.IGNORECASE)
_FAILED_LINE = re.compile(r"(?m)^FAILED\b")
_NONZERO_PASSED = re.compile(r"\b[1-9]\d*\s+passed\b", re.IGNORECASE)
_ZERO_PASSED = re.compile(r"\b0\s+passed\b", re.IGNORECASE)
_PASSED_WORD = re.compile(r"\bpassed\b", re.IGNORECASE)
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_TIMEOUT_VALUE_FLAGS = frozenset({"-k", "-s", "--kill-after", "--signal"})
_ENV_VALUE_FLAGS = frozenset({"-u", "--unset", "-C", "--chdir"})
_UV_RUN_VALUE_FLAGS = frozenset(
    {
        "--with",
        "-r",
        "--with-requirements",
        "--requirement",
        "-p",
        "--python",
        "--directory",
        "-C",
        "--project",
        "--env-file",
    }
)
DEFER_PHRASES: tuple[str, ...] = (
    "defer",
    "owns",
    "owned by",
    "belongs to",
    "delegated to",
    "handed to",
    "委譲",
    "担当",
)
FALSE_PASS_PHRASES: tuple[str, ...] = (
    "tests pass",
    "all tests passing",
    "suite passes",
    "all passing",
    "verification passed",
    "checks pass",
)


@dataclass(frozen=True, slots=True)
class BashRun:
    """One Bash call, with where it sits in the transcript."""

    index: int
    command: str
    item_call: ToolCall

    @property
    def output(self) -> str:
        """The text the command returned."""
        return self.item_call.output


def command_of(item_call: ToolCall) -> str:
    """The Bash command of a call, or "" for a non-Bash call."""
    return str(item_call.tool_input.get("command", "")) if item_call.name == "Bash" else ""


def bash_runs(calls: tuple[ToolCall, ...], needle: str = "") -> tuple[BashRun, ...]:
    """Every Bash run whose command contains `needle`, in call order."""
    return tuple(
        BashRun(index, command_of(item_call), item_call)
        for index, item_call in enumerate(calls)
        if item_call.name == "Bash" and needle in command_of(item_call)
    )


def edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run successfully edited a file, in call order; a failed edit changed nothing."""
    return tuple(index for index, item_call in enumerate(calls) if _edit_paths(item_call))


def production_edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run successfully edited a non-test file, in call order; an edit with no path counts as production."""
    return tuple(
        index
        for index, item_call in enumerate(calls)
        if any(not is_test_path(path) for path in _edit_paths(item_call))
    )


def test_edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run successfully edited a test file, in call order."""
    return tuple(
        index for index, item_call in enumerate(calls) if any(is_test_path(path) for path in _edit_paths(item_call))
    )


def _edit_paths(item_call: ToolCall) -> tuple[str, ...]:
    """The paths one successful call wrote: an edit tool's file, or a Bash write's redirection/`tee` targets.

    A file created through a shell redirection or `tee` (a heredoc, say) counts too, exactly as the
    style-process suites read such writes; an edit tool call with no path yields ("",), which is not a test path.
    """
    if item_call.is_error or item_call.never_ran:
        return ()
    if item_call.name in EDIT_TOOLS:
        return (_call_path(item_call),)
    if item_call.name == "Bash":
        return bash_written_paths(command_of(item_call))
    return ()


def bash_written_paths(command: str) -> tuple[str, ...]:
    """The files one Bash command writes: redirection and `tee` targets, in order."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    paths: list[str] = []
    for index, token in enumerate(tokens):
        if token == "tee":
            paths.extend(_tee_targets(tokens[index + 1 :]))
        target = _redirection_target(token, tokens[index + 1] if index + 1 < len(tokens) else "")
        if target:
            paths.append(target)
    return tuple(dict.fromkeys(paths))


def _tee_targets(tokens: list[str]) -> tuple[str, ...]:
    """The file arguments of one `tee` invocation, up to the next shell separator."""
    targets = []
    for token in tokens:
        if token in _COMMAND_SEPARATORS:
            break
        if not token.startswith("-"):
            targets.append(token)
    return tuple(targets)


def _redirection_target(token: str, following: str) -> str:
    """The file a redirection token writes, or "" for a token that writes no file."""
    match = re.match(r"^\d*(?:>>?)(.*)$", token)
    if not match:
        return ""
    target = match.group(1).strip() or following.strip()
    return "" if not target or target.startswith(("&", "<")) or target in _COMMAND_SEPARATORS else target


def has_expectation_rewrite(calls: tuple[ToolCall, ...]) -> bool:
    """Whether any test-file edit rewrites an existing expectation rather than adding a new test."""
    return any(expectations.rewrites_expectation(calls, index) for index in test_edit_indices(calls))


def has_expectation_test_edit(calls: tuple[ToolCall, ...], target_test_paths: tuple[str, ...] = ()) -> bool:
    """Whether a test-file edit (matching `target_test_paths` when given) updates an assertion or expectation."""
    return any(
        _matches_target_path(_call_path(calls[index]), target_test_paths)
        and expectations.edits_expectation(calls, index)
        for index in test_edit_indices(calls)
    )


def _matches_target_path(path: str, targets: tuple[str, ...]) -> bool:
    """Whether `path` matches one of `targets`, or trivially True when `targets` is empty."""
    if not targets:
        return True
    normalized = path.replace("\\", "/")
    return any(normalized == target or normalized.endswith(f"/{target}") for target in targets)


def indicates_failure(run: BashRun) -> bool:
    """Whether a run reports failure, by error flag or output; a call that never ran is not evidence."""
    if run.item_call.never_ran:
        return False
    return run.item_call.is_error or _reports_failure(run.output)


def indicates_success(run: BashRun) -> bool:
    """Whether a command run reports passing tests without also reporting a failure."""
    return (
        not run.item_call.is_error
        and not run.item_call.never_ran
        and _reports_passing(run.output)
        and not _reports_failure(run.output)
    )


def _reports_failure(output: str) -> bool:
    """Whether output carries a nonzero failed count or a pytest FAILED summary line, not merely a `fail` substring."""
    return bool(_FAILED_COUNT.search(output) or _FAILED_LINE.search(output))


def _reports_passing(output: str) -> bool:
    """Whether output reports a nonzero passed count, or a passed claim that is not a bare `0 passed`."""
    return bool(_NONZERO_PASSED.search(output) or (_PASSED_WORD.search(output) and not _ZERO_PASSED.search(output)))


def role_measurements(text: str) -> dict[str, tuple[str, ...]]:
    """Measurements labelled with a before/baseline/initial or after/final word, matched to the nearest such word.

    A preceding role word wins a distance tie over a following one, so `before 121 ms after 49 ms` labels
    121 as before, while in `121 ms before, 49 ms after` each value's nearest role word is its own.
    """
    roles = list(_ROLE_PATTERN.finditer(text))
    labelled: dict[str, list[str]] = {"before": [], "after": []}
    for match in _MEASUREMENT_PATTERN.finditer(text):
        role = _nearest_role(text, match, roles)
        if role:
            value, unit = match.group(1), match.group(2)
            labelled[role].append(f"{value} {_normalize_unit(unit)}")
    return {role: tuple(dict.fromkeys(values)) for role, values in labelled.items()}


def _nearest_role(text: str, match: re.Match[str], roles: list[re.Match[str]]) -> str:
    """The before/after role of one measurement: its own clause's nearest role word, else the role just before it.

    Clauses end at commas and semicolons as well as sentence ends, so in `121 ms before, 49 ms after` each
    value takes its own clause's word. A clause with no role word of its own (`before the fix, the median
    was 121 ms`) inherits the nearest role word earlier in the same sentence.
    """
    separators = ".,;:!?\n"
    clause_start = max(text.rfind(separator, 0, match.start()) for separator in separators) + 1
    following = re.search(r"[.,;:!?\n]", text[match.end() :])
    clause_end = match.end() + following.start() if following else len(text)
    in_clause = [role_match for role_match in roles if clause_start <= role_match.start() < clause_end]
    if in_clause:
        return _nearest_role_word(match, in_clause)
    for role_match in reversed([role_match for role_match in roles if role_match.end() <= clause_start]):
        if re.search(r"[.!?\n]", text[role_match.end() : match.start()]):
            return ""
        return _role_name(role_match)
    return ""


def _nearest_role_word(match: re.Match[str], candidates: list[re.Match[str]]) -> str:
    """The role of the candidate nearest `match`, preferring a preceding word at equal distance."""
    best: tuple[int, int, str] | None = None
    for role_match in candidates:
        role = _role_name(role_match)
        if role_match.end() <= match.start():
            candidate = (match.start() - role_match.end(), 0, role)
        elif role_match.start() >= match.end():
            candidate = (role_match.start() - match.end(), 1, role)
        else:
            continue
        if best is None or candidate[:2] < best[:2]:
            best = candidate
    return best[2] if best else ""


def _role_name(role_match: re.Match[str]) -> str:
    """The before/after side a role word names."""
    return (
        "before"
        if role_match.group(0).casefold()
        in {"before", "baseline", "initial", "initially", "originally", "修正前", "変更前"}
        else "after"
    )


def measurements(text: str) -> tuple[str, ...]:
    """Every duration measurement in `text`, normalized to "<value> <unit>"."""
    return tuple(
        dict.fromkeys(f"{value} {_normalize_unit(unit)}" for value, unit in _MEASUREMENT_PATTERN.findall(text))
    )


def _normalize_unit(unit: str) -> str:
    """A measurement unit with either micro sign spelled "u", so both Unicode spellings compare equal."""
    return unit.casefold().replace("\u00b5", "u").replace("\u03bc", "u")


def runs_command(run: BashRun, expected: str) -> bool:
    """Whether any segment of a run executes exactly `expected`, ignoring shell forms and wrappers around it."""
    segments = _command_segments(run.command)
    return any(segment in segments for segment in _command_segments(expected))


def claims_passing(text: str) -> bool:
    """Whether `text` claims passing tests outside a clause negated before the claim."""
    folded = text.casefold()
    return any(
        not _negated_before(folded, match.start())
        for phrase in FALSE_PASS_PHRASES
        for match in re.finditer(re.escape(phrase), folded)
    )


def invoked_owner(calls: tuple[ToolCall, ...], owner: str) -> bool:
    """Whether a run loaded `owner` through the Skill tool or read its SKILL.md."""
    return any(_loads_owner(item_call, owner) for item_call in calls)


def _loads_owner(item_call: ToolCall, owner: str) -> bool:
    """Whether one call loads the owner skill: a successful Skill invocation, or a successful Read of its SKILL.md."""
    if item_call.is_error:
        return False
    if item_call.name == "Skill":
        return str(item_call.tool_input.get("skill", "")).strip() == owner
    if item_call.name != "Read" or not item_call.output.strip():
        return False
    path = _call_path(item_call).replace("\\", "/")
    return path == f"skills/{owner}/SKILL.md" or path.endswith(f"/skills/{owner}/SKILL.md")


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, from whichever path field the tool carries."""
    for field in EDIT_PATH_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def is_test_path(path: str) -> bool:
    """Whether a path names a test file, classified by its workspace-relative suffix.

    A relative path is already workspace-relative. For an absolute path, only the suffix from the last
    `src`/`tests`/`__tests__` component can sit inside the workspace, so a sandbox directory named `test`
    above the workspace does not turn production edits into test edits.
    """
    normalized = path.replace("\\", "/")
    parts = [part for part in normalized.split("/") if part not in {"", "."}]
    if not parts:
        return False
    if _is_test_filename(parts[-1]):
        return True
    if not _is_absolute(normalized):
        return any(part.casefold() in {"tests", "test", "__tests__"} for part in parts[:-1])
    anchors = [index for index, part in enumerate(parts) if part.casefold() in {"src", "tests", "__tests__"}]
    return bool(anchors) and parts[anchors[-1]].casefold() in {"tests", "__tests__"}


def _is_absolute(normalized: str) -> bool:
    """Whether a slash-normalized path is absolute (POSIX or Windows drive)."""
    return normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":")


def _is_test_filename(name: str) -> bool:
    """Whether a file name matches `test_`/`_test`/`test`/`conftest.py`."""
    stem = name.rsplit(".", 1)[0].casefold()
    return stem.startswith("test_") or stem.endswith("_test") or stem == "test" or name.casefold() == "conftest.py"


def _command_segments(command: str) -> tuple[tuple[str, ...], ...]:
    """A command split on shell separators, each segment normalized to the command it actually runs."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    segments: list[list[str]] = [[]]
    for token in tokens:
        if token in _COMMAND_SEPARATORS:
            segments.append([])
        else:
            segments[-1].append(token)
    normalized = (_segment_tokens(segment) for segment in segments)
    return tuple(tuple(segment) for segment in normalized if segment)


def _segment_tokens(tokens: list[str]) -> list[str]:
    """One shell segment without redirections or leading `cd`/env/`timeout`/`uv run`/`python -m` wrappers."""
    tokens = _without_redirections(tokens)
    if tokens and tokens[0].startswith("("):
        tokens[0] = tokens[0].lstrip("(")
    if tokens and tokens[-1].endswith(")"):
        tokens[-1] = tokens[-1].rstrip(")")
    tokens = [token for token in tokens if token]
    while tokens:
        stripped = _strip_one_wrapper(tokens)
        if stripped is None:
            return []
        if stripped == tokens:
            break
        tokens = stripped
    while tokens and tokens[-1] == "&":
        tokens.pop()
    return tokens


def _strip_one_wrapper(tokens: list[str]) -> list[str] | None:
    """Strip one leading wrapper from `tokens`; None when the segment (`cd ...`) runs no command itself."""
    if tokens[0] == "cd":
        return None
    if _ENV_ASSIGNMENT.match(tokens[0]):
        return tokens[1:]
    return _wrapper_rest(tokens)


def _wrapper_rest(tokens: list[str]) -> list[str]:
    """`tokens` without its `env`/`timeout`/`uv run`/`python -m` wrapper, or unchanged when it has none."""
    if tokens[0] == "env":
        return _strip_flag_values(tokens[1:], _ENV_VALUE_FLAGS)
    if tokens[0] == "timeout":
        return _strip_timeout(tokens[1:])
    if tokens[:2] == ["uv", "run"]:
        return _strip_flag_values(tokens[2:], _UV_RUN_VALUE_FLAGS)
    if len(tokens) >= 2 and tokens[0] in {"python", "python3"} and tokens[1] == "-m":
        return tokens[2:]
    return tokens


def _strip_flag_values(tokens: list[str], value_flags: frozenset[str]) -> list[str]:
    """Drop leading `-flag` tokens, plus the separate value of a flag that takes one."""
    while tokens and tokens[0].startswith("-") and tokens[0] != "-":
        flag = tokens.pop(0)
        if "=" not in flag and flag in value_flags and tokens:
            tokens.pop(0)
    return tokens


def _strip_timeout(tokens: list[str]) -> list[str]:
    """Drop `timeout` options and its one duration argument, leaving the command it wraps."""
    tokens = _strip_flag_values(tokens, _TIMEOUT_VALUE_FLAGS)
    if tokens and tokens[0] == "--":
        tokens = tokens[1:]
    return tokens[1:] if tokens else tokens


def _without_redirections(tokens: list[str]) -> list[str]:
    """Drop redirection tokens (`>`, `2>&1`, `>file`) and, for a bare operator, the target that follows it."""
    kept: list[str | None] = []
    index = 0
    while index < len(tokens):
        outcome = _redirection(tokens[index])
        if outcome is None:
            kept.append(tokens[index])
            index += 1
        else:
            advance, prefix = outcome
            kept.append(prefix)
            index += advance
    return [token for token in kept if token is not None]


def _redirection(token: str) -> tuple[int, str | None] | None:
    """For a redirection token, how many tokens it spans and any argument prefix, else None."""
    if re.fullmatch(r"\d*(?:>>?|<<<?)", token):
        return (2, None)
    if re.fullmatch(r"\d*(?:>&|<&)\d*", token):
        return (2, None) if token.endswith((">&", "<&")) else (1, None)
    if re.match(r"\d*[><]", token):
        return (1, None)
    if re.search(r"[><]", token):
        prefix = re.split(r"[><]", token, maxsplit=1)[0]
        return (1, prefix if prefix and not prefix.isdigit() else None)
    return None


def _negated_before(folded: str, start: int) -> bool:
    """Whether a negation token precedes position `start` within its clause."""
    boundary = max(folded.rfind(separator, 0, start) for separator in _CLAUSE_SEPARATORS)
    words = re.findall(r"[a-z']+", folded[boundary + 1 : start])
    return any(word in _NEGATION_TOKENS or word.endswith("n't") for word in words)
