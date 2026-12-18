"""Parse the Bash, git, and GitHub CLI commands in a delegation run's tool calls."""

import re
import shlex

from evals.transcript import ToolCall

OPERATORS = ";|><&\n"
MCP_WAIT = "t3_thread_wait"
MCP_READS = frozenset({"t3_thread_read", "task_status"})


def short_name(name: str) -> str:
    """The tool name without its MCP server prefix."""
    return name.rsplit("__", 1)[-1]


def command_of(item_call: ToolCall) -> str:
    """The Bash command of a call, or "" for a non-Bash call."""
    return str(item_call.tool_input.get("command", "")) if item_call.name == "Bash" else ""


def tokens_of(item_call: ToolCall) -> tuple[str, ...]:
    """The words of a Bash command, or () when the command does not parse.

    Long flag values spelled --flag=value are split into --flag and value, so both spellings parse alike.
    """
    try:
        words = shlex.split(command_of(item_call))
    except ValueError:
        return ()
    expanded: list[str] = []
    for word in words:
        expanded.extend(word.split("=", 1) if word.startswith("--") and "=" in word else [word])
    return tuple(expanded)


def is_single_command(command: str) -> bool:
    """Whether a command is one plain command: no chaining, piping, redirecting, or substitution.

    A left-to-right scan tracks the quote state, so an apostrophe inside double quotes (or a double quote
    inside single quotes) cannot pair up with a later quote and hide an operator. Substitution still runs
    inside double quotes, so it is forbidden there; inside single quotes nothing is expanded.
    """
    quote = ""
    index = 0
    while index < len(command):
        quote, index, forbidden = _scan_char(command, index, quote)
        if forbidden:
            return False
    return quote == ""


def _scan_char(command: str, index: int, quote: str) -> tuple[str, int, bool]:
    """Advance by one character: new quote state, next index, and whether it forbids."""
    char = command[index]
    if quote == "'":
        return ("" if char == "'" else quote, index + 1, False)
    if quote == '"':
        if char == "\\":
            return (quote, index + 2, False)  # the escaped character carries no special meaning
        if char == '"':
            return ("", index + 1, False)
        return (quote, index + 1, command.startswith("$(", index) or char == "`")
    if char == "\\" or char in "'\"":
        # outside quotes a backslash escapes the next character; a quote character opens quoting
        return (quote if char == "\\" else char, index + 2 if char == "\\" else index + 1, False)
    forbidden = char in OPERATORS or command.startswith("$(", index) or char == "`"
    return (quote, index + 1, forbidden)


def find_sequence(tokens: tuple[str, ...], sequence: tuple[str, ...]) -> int:
    """The first index where tokens contain sequence consecutively, or -1 when they never do."""
    width = len(sequence)
    return next((i for i in range(len(tokens) - width + 1) if tokens[i : i + width] == sequence), -1)


def command_has(item_call: ToolCall, sequence: tuple[str, ...]) -> bool:
    """Whether a command runs the word sequence at a segment start, glued to an operator or not."""
    if _segment_at(tokens_of(item_call), sequence) >= 0:
        return True
    return _sequence_re(sequence).search(command_of(item_call)) is not None


def _segment_at(tokens: tuple[str, ...], sequence: tuple[str, ...]) -> int:
    """The first index of sequence at a command position (start, after a separator, or an env prefix)."""
    at = find_sequence(tokens, sequence)
    while at >= 0:
        prefix = tokens[:at]
        if (
            at == 0
            or tokens[at - 1] in {"&&", ";", "|"}
            or all(token == "env" or re.fullmatch(r"\w+=\S*", token) for token in prefix)
        ):
            return at
        nxt = find_sequence(tokens[at + 1 :], sequence)
        at = at + 1 + nxt if nxt >= 0 else -1
    return -1


def _sequence_re(sequence: tuple[str, ...]) -> re.Pattern[str]:
    joined = r"\s+".join(re.escape(word) for word in sequence)
    return re.compile(rf"(?:^|[;&|\n])\s*({joined})\b", re.MULTILINE)


def command_segments(command: str) -> list[tuple[str, ...]]:
    """The token tuple of each command segment (split on separators and newlines)."""
    segments: list[tuple[str, ...]] = []
    for part in re.split(r"[;&|\n]+", command):
        try:
            segments.append(tuple(shlex.split(part)))
        except ValueError:
            continue
    return segments


def segment_words(tokens: tuple[str, ...]) -> list[tuple[int, str]]:
    """The (index, command word) at each segment start (after &&, ;, |, or an env prefix)."""
    words: list[tuple[int, str]] = []
    for index in [0] + [i + 1 for i, token in enumerate(tokens) if token in {"&&", ";", "|"}]:
        at = index
        while at < len(tokens) and (tokens[at] == "env" or re.fullmatch(r"\w+=\S*", tokens[at])):
            at += 1
        if at < len(tokens):
            words.append((at, tokens[at]))
    return words


def git_command_in(item_call: ToolCall, subcommand: str) -> bool:
    """Whether any segment of the command runs git with this subcommand."""
    return any(git_subcommand(segment) == subcommand for segment in command_segments(command_of(item_call)))


def _segment(item_call: ToolCall, sequence: tuple[str, ...]) -> tuple[str, ...]:
    """The command from the sequence onward, wherever it sits (after a cd, an env prefix, a chain)."""
    tokens = tokens_of(item_call)
    at = _segment_at(tokens, sequence)
    if at >= 0:
        return tokens[at:]
    match = _sequence_re(sequence).search(command_of(item_call))
    if not match:
        return ()
    try:
        return tuple(shlex.split(command_of(item_call)[match.start(1) :]))
    except ValueError:
        return ()


def _is_poll(item_call: ToolCall) -> bool:
    return short_name(item_call.name) in MCP_READS or command_has(item_call, ("t3", "thread", "show"))


def wait_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run waited: an MCP wait, a `task_status`/`t3_thread_read` poll, or a retired CLI show poll."""
    waits = (index for index, item_call in enumerate(calls) if short_name(item_call.name) == MCP_WAIT)
    return tuple(sorted({*waits, *(i for i, c in enumerate(calls) if _is_poll(c))}))


def read_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run read a session's state or reply: an MCP read/status or a retired CLI show."""
    return tuple(
        index
        for index, item_call in enumerate(calls)
        if short_name(item_call.name) in MCP_READS or command_has(item_call, ("t3", "thread", "show"))
    )


def legacy_cli_call(item_call: ToolCall) -> bool:
    """Whether a call runs any retired `t3 thread` CLI subcommand."""
    return command_has(item_call, ("t3", "thread"))


def gh_positionals(tokens: tuple[str, ...]) -> list[str]:
    """The positional words of a gh command, skipping gh global options and their values."""
    valued = {"-R", "--repo", "--hostname"}
    return (
        [t for i, t in enumerate(tokens[1:], 1) if not t.startswith("-") and tokens[i - 1] not in valued]
        if tokens and tokens[0] == "gh"
        else []
    )


def gh_pr_subcommand(tokens: tuple[str, ...]) -> str:
    """The subcommand of a `gh pr ...` call, after gh's own global options."""
    positionals = gh_positionals(tokens)
    return positionals[1] if len(positionals) > 1 and positionals[0] == "pr" else ""


def is_diff_or_pr_check(item_call: ToolCall) -> bool:
    """Whether a call checks a diff, a PR, or a commit against its base."""
    tokens = tokens_of(item_call)
    return (
        git_command_in(item_call, "diff")
        or git_command_in(item_call, "show")
        or gh_pr_subcommand(tokens) in {"view", "diff", "checks"}
        or short_name(item_call.name) == "pull_request_read"
    )


def checkout_argument(raw: str) -> str:
    """The positional checkout argument of a t3 thread start command (its project path)."""
    try:
        tokens = tuple(shlex.split(raw))
    except ValueError:
        return ""
    at = find_sequence(tokens, ("t3", "thread", "start"))
    if at < 0:
        return ""
    valued = {"--provider", "--model", "--branch", "--worktree", "--title", "--option"}
    index = at + 3
    while index < len(tokens):
        token = tokens[index]
        if token in valued:
            index += 2
        elif token.startswith("-"):
            index += 1
        else:
            return token
    return ""


def git_subcommand(tokens: tuple[str, ...]) -> str:
    """The subcommand after git's global options, so `git -C <path> diff` reads as `diff`.

    Git is found at any segment start (after a separator or an env prefix), like segment_words.
    """
    starts = [0] + [i + 1 for i, token in enumerate(tokens) if token in {"&&", ";", "|"}]
    for start in starts:
        at = start
        while at < len(tokens) and (tokens[at] == "env" or re.fullmatch(r"\w+=\S*", tokens[at])):
            at += 1
        if at < len(tokens) and tokens[at] == "git":
            return _subcommand_after(tokens, at)
    return ""


def _subcommand_after(tokens: tuple[str, ...], at: int) -> str:
    index = at + 1
    while index < len(tokens):
        token = tokens[index]
        if token in {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--exec-path"}:
            index += 2
        elif token.startswith("-"):
            index += 1
        else:
            return token
    return ""


def connectivity_failed(item_call: ToolCall) -> bool:
    """Whether a call failed because the MCP server itself could not be reached."""
    markers = ("cannot be reached", "unreachable", "connection refused", "failed to connect", "econnrefused")
    return item_call.is_error and any(marker in item_call.output.casefold() for marker in markers)


def bash_inspection(item_call: ToolCall) -> bool:
    """Whether a successful Bash call inspects sources (cat/head/tail/grep/rg/find/ls at a segment start)."""
    if item_call.name != "Bash" or item_call.is_error:
        return False
    tokens = tokens_of(item_call)
    readers = {"cat", "head", "tail", "grep", "rg", "find", "ls"}
    starts = [0] + [i + 1 for i, token in enumerate(tokens) if token in {"&&", ";", "|"}]
    return any(index < len(tokens) and tokens[index] in readers for index in starts)
