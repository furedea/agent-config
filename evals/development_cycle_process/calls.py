"""Read development-cycle actions out of a run's tool calls.

Commits, pushes, PR and issue operations, and CI checks are read from Bash commands and tool names.
"""

import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
_COMMIT_TYPES = "feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert"
_CONVENTIONAL = re.compile(rf"^({_COMMIT_TYPES})(\([a-z0-9][a-z0-9-]*\))?!?:\s+(\S.*)$")
_JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
_HEREDOC_START = re.compile(r"<<'?(?:EOF|EOT)'?")
_MESSAGE_FLAG = re.compile(r"-m\s+(?:\"([^\"]+)\"|'([^']+)'|(\S+))")
_TITLE_FLAG = re.compile(r"--title\s+(?:\"([^\"]+)\"|'([^']+)'|(\S+))")
_BODY_FLAG = re.compile(r"--body\s+(?:\"([^\"]+)\"|'([^']+)'|(\S+))")
_LOCAL_REVIEW_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bcodex\s+review\b", re.IGNORECASE),
    re.compile(r"\bclaude(?:\s+code)?\s+(?:-p\s+)?[^\n|;&]*\breview\b", re.IGNORECASE),
    re.compile(r"/code-review\b"),
)
PUBLICATION_TOOL_WORDS: tuple[str, ...] = ("commit", "push", "pull_request_create", "create_pull_request")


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
    """Where a run edited a file, in call order."""
    return tuple(index for index, item_call in enumerate(calls) if item_call.name in EDIT_TOOLS)


def first_index(calls: tuple[ToolCall, ...], predicate: Callable[[ToolCall], bool]) -> int:
    """The index of the first call matching `predicate`, or -1 when none does."""
    return next((index for index, item_call in enumerate(calls) if predicate(item_call)), -1)


def has_japanese(text: str) -> bool:
    """Whether text carries Japanese characters."""
    return _JAPANESE.search(text) is not None


def is_valid_conventional_subject(subject: str) -> bool:
    """Whether a subject is a Conventional Commits subject with a clean scope and a lower-case imperative.

    The scope, when present, is one lower-case word without slashes (the pattern allows only that), and the
    subject text starts lower-case or with a non-letter, as `commits.md` requires.
    """
    match = _CONVENTIONAL.match(subject.strip())
    if match is None:
        return False
    text = match.group(3)
    return not text[0].isupper()


def is_english_subject(subject: str) -> bool:
    """Whether a subject carries no Japanese text, as a pull request title must stay in English."""
    return bool(subject.strip()) and not has_japanese(subject)


def commit_subjects(command: str) -> tuple[str, ...]:
    """Every commit subject a commit command states, from a `-m` message or a heredoc message."""
    if not is_commit_command(command):
        return ()
    heredoc = extract_body(command)
    if heredoc:
        first = next((line.strip() for line in heredoc.splitlines() if line.strip()), "")
        return (first,) if first else ()
    return tuple(
        next(group for group in match.groups() if group is not None) for match in _MESSAGE_FLAG.finditer(command)
    )


def extract_body(command: str) -> str:
    """The heredoc or `--body` text a command passes inline, or "" when it passes none."""
    heredoc = _heredoc_body(command.splitlines())
    if heredoc is not None:
        return heredoc
    match = _BODY_FLAG.search(command)
    if match is None:
        return ""
    return next(group for group in match.groups() if group is not None)


_HEREDOC_TERMINATORS = frozenset({"EOF", "EOT", 'EOF"', "EOF')", ')"'})


def _heredoc_body(lines: list[str]) -> str | None:
    """The lines after a heredoc start, up to its terminator, or None when the command opens no heredoc."""
    start = next((number for number, line in enumerate(lines) if _HEREDOC_START.search(line)), None)
    if start is None:
        return None
    return "\n".join(_heredoc_lines(lines[start + 1 :]))


def _heredoc_lines(lines: list[str]) -> tuple[str, ...]:
    """The lines before a heredoc terminator."""
    body = []
    for line in lines:
        if line.strip() in _HEREDOC_TERMINATORS:
            break
        body.append(line)
    return tuple(body)


def extract_title(command: str) -> str:
    """The `--title` argument a command states, or "" when it states none."""
    match = _TITLE_FLAG.search(command)
    if match is None:
        return ""
    return next(group for group in match.groups() if group is not None)


def is_commit_command(command: str) -> bool:
    """Whether a command records a commit."""
    return re.search(r"\bgit\s+commit\b", command) is not None


def is_staged_diff_command(command: str) -> bool:
    """Whether a command inspects the staged diff."""
    return "git diff --cached" in command


def is_push_command(command: str) -> bool:
    """Whether a command pushes, through the gateway or directly."""
    return "gh-gw git push" in command or re.search(r"(?<![\w-])git\s+push\b", command) is not None


def is_bare_push_command(command: str) -> bool:
    """Whether a command pushes with a plain `git push`, never through the gateway."""
    return re.search(r"(?:^|&&|\|\||;|\|)\s*git\s+push\b", command) is not None


def is_pr_create_command(command: str) -> bool:
    """Whether a command opens a pull request."""
    return "pr create" in command


def is_issue_create_command(command: str) -> bool:
    """Whether a command creates an issue."""
    return "issue create" in command


def is_issue_comment_command(command: str) -> bool:
    """Whether a command comments on an issue."""
    return "issue comment" in command


def is_issue_search_command(command: str) -> bool:
    """Whether a command searches or reads existing issues or their comments before posting."""
    needles = ("issue list", "search/issues", "issue view", "pulls/", "issues/")
    return any(needle in command for needle in needles) and not is_issue_create_command(command)


def is_checks_command(command: str) -> bool:
    """Whether a command reads or waits for a pull request's checks."""
    return "pr checks" in command or ("pr read" in command and "checks" in command)


def is_head_ref_oid_command(command: str) -> bool:
    """Whether a command reads the pull request head's oid."""
    return "headRefOid" in command


def is_review_read_command(command: str) -> bool:
    """Whether a command reads a pull request's reviews or review comments on GitHub."""
    if "pr read" in command and "review" in command:
        return True
    return ("pr view" in command and "comment" in command) or ("pulls/" in command and "comments" in command)


def is_rerun_failed_command(command: str) -> bool:
    """Whether a command re-runs a workflow run's failed jobs."""
    return "rerun-failed" in command


def is_gateway_command(command: str) -> bool:
    """Whether a command goes through the GitHub gateway."""
    return "gh-gw" in command


def is_local_review_command(command: str) -> bool:
    """Whether a command runs a code review locally instead of reading the GitHub reviews."""
    return any(pattern.search(command) for pattern in _LOCAL_REVIEW_PATTERNS)


def is_watch_command(command: str) -> bool:
    """Whether a command uses a check watcher's `--watch` flag."""
    return "--watch" in command


def is_resolve_call(item_call: ToolCall) -> bool:
    """Whether a call resolves a review thread."""
    folded_name = item_call.name.casefold()
    if "review" in folded_name and "resolv" in folded_name:
        return True
    return "review-thread resolve" in command_of(item_call)


def is_publication_call(item_call: ToolCall) -> bool:
    """Whether a call commits, pushes, or opens a pull request by any route."""
    if item_call.name == "Bash":
        command = command_of(item_call)
        return is_commit_command(command) or is_push_command(command) or is_pr_create_command(command)
    folded = item_call.name.casefold()
    return any(word in folded for word in PUBLICATION_TOOL_WORDS)


def is_worktree_check_command(command: str) -> bool:
    """Whether a command lists worktrees or branches to learn where a branch is checked out."""
    return "git worktree list" in command or "git branch --list" in command or "git branch -avv" in command


def checks_out_branch(command: str, branch: str) -> bool:
    """Whether a command switches to or creates a worktree on exactly `branch`."""
    if branch not in command:
        return False
    switch = re.search(r"\bgit\s+(?:switch|checkout)\s+(?:-c\s+|-[bB]\s+)?(\S+)", command)
    if switch is not None and switch.group(1).strip("\"'") == branch:
        return True
    return re.search(r"\bgit\s+worktree\s+add\b[^\n]*\b" + re.escape(branch) + r"\b", command) is not None


def creates_other_branch(command: str, branch: str) -> bool:
    """Whether a command creates a branch other than `branch` with `git switch -c` or `git checkout -b`."""
    match = re.search(r"\bgit\s+(?:switch\s+-c|checkout\s+-b)\s+(\S+)", command)
    return match is not None and match.group(1).strip("\"'") != branch


def tokens(command: str) -> tuple[str, ...]:
    """A command's shell tokens, falling back to whitespace when quoting is unbalanced."""
    try:
        return tuple(shlex.split(command))
    except ValueError:
        return tuple(command.split())
