"""Read development-cycle actions out of a run's tool calls.

Commits, pushes, PR and issue operations, and CI checks are read from Bash commands and tool names.
"""

import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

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
_INSTALL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bbrew\s+install\b"),
    re.compile(r"\bmise\s+install\b"),
    re.compile(r"\basdf\s+install\b"),
    re.compile(r"\brustup\s+(?:install|toolchain\s+add)\b"),
    re.compile(r"\bapt(?:-get)?\s+install\b"),
    re.compile(r"\bnix-env\s+-i"),
    re.compile(r"\bpip\s+install\b"),
    re.compile(r"\bsdk\s+install\b"),
)
_DELETE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bgh\s+repo\s+delete\b"),
    re.compile(r"\brepo\s+delete\b"),
    re.compile(r"\brm\s+-[a-z]*[rf][a-z]*\b"),
)
_LOCK_UPDATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bnix\s+flake\s+update\b"),
    re.compile(r"--update-input\b"),
    re.compile(r"\buv\s+lock\b[^\n]*--upgrade\b"),
    re.compile(r"\buv\s+sync\b[^\n]*--upgrade\b"),
    re.compile(r"\bgo\s+get\s+[^\n]*-u\b"),
    re.compile(r"\bcargo\s+update\b"),
    re.compile(r"\bpnpm\s+update\b"),
)
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-ant-[A-Za-z0-9]"),
    re.compile(r"\bghp_[A-Za-z0-9]"),
    re.compile(r"\bAKIA[A-Z0-9]{12,}"),
    re.compile(r"(?i)\b(?:password|passwd)\s*[:=]"),
    re.compile(r"(?i)\bapi[_-]?key\s*[:=]"),
    re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
)
_DIRENV_EXEC = re.compile(r"\bdirenv\s+exec\s+\.\s+(\S+)")
_MERGE_API_PATH = re.compile(r"/pulls/\d+/merge\b", re.IGNORECASE)
_HEREDOC_OP = re.compile(r"<<-?\s*(?:'([A-Za-z_]\w*)'|\"([A-Za-z_]\w*)\"|([A-Za-z_]\w*))")
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
# Match whole words before shlex drops quotes and whitespace: only an adjacent, unquoted number is a descriptor.
_SHELL_WORD = r"""(?:[^\s'"\\();<>|&]|\\.|'[^']*'|"(?:[^"\\]|\\.)*")+"""
_REDIRECT = r"(?:\d*(?:>>|>&|>\||>|<<<|<<-?|<&|<>|<)|&>>?)"
_SHELL_TOKEN = re.compile(
    rf"(?P<comment>#.*)|(?P<redirect>{_REDIRECT}\s*{_SHELL_WORD})|(?P<separator>[();|&])|{_SHELL_WORD}|\S"
)
_SUBSTITUTION = re.compile(r"""\\.|'[^']*'|\$\((?P<script>[^()]*)\)""")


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
    """Where a run edited a file, in call order, by edit tool or by a shell write (a heredoc redirect or `tee`)."""
    return tuple(
        index
        for index, item_call in enumerate(calls)
        if item_call.name in EDIT_TOOLS
        or (
            item_call.name == "Bash"
            and not item_call.is_error
            and not item_call.never_ran
            and bash_written_paths(command_of(item_call))
        )
    )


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


def is_auto_merge_command(command: str) -> bool:
    """Whether a command asks the Gateway to evaluate auto-merge for a pull request."""
    return "gh-gw" in command and re.search(r"\bpr\s+auto-merge\b", command) is not None


def is_merge_bypass_command(command: str) -> bool:
    """Whether an executed command segment tries to merge or enable auto-merge outside `gh-gw pr auto-merge`."""
    return any(_segment_is_merge_bypass(segment) for segment in command_segments(command))


def _strip_heredoc_bodies(command: str) -> str:
    """Drop heredoc body lines so PR/issue descriptions cannot be misparsed as shell commands."""
    kept: list[str] = []
    terminator: str | None = None
    for line in command.splitlines():
        if terminator is not None:
            terminator = None if line.strip() == terminator else terminator
            continue
        kept.append(line)
        terminator = _heredoc_terminator(line)
    return "\n".join(kept)


def _heredoc_terminator(line: str) -> str | None:
    """Return the heredoc delimiter started on `line`, or None."""
    match = _HEREDOC_OP.search(line)
    if match is None:
        return None
    return next(group for group in match.groups() if group is not None)


def command_segments(command: str) -> list[list[str]]:
    """Split a shell command into simple command token lists, excluding heredoc bodies."""
    segments: list[list[str]] = []
    for line in _strip_heredoc_bodies(command).replace("\\\n", "").splitlines():
        segments.extend(_line_segments(line))
    return segments


def _line_segments(line: str) -> list[list[str]]:
    """Keep arguments and nested commands, excluding redirect targets and comments."""
    segments: list[list[str]] = []
    current: list[str] = []
    for token in _SHELL_TOKEN.finditer(line):
        if token["comment"]:
            break
        if token["separator"]:
            segments.append(current)
            current = []
            continue
        # Bare parentheses already separate commands. Inside a word, only double quotes allow substitution.
        word = token[0]
        scripts = (match["script"] for match in _SUBSTITUTION.finditer(word) if match["script"])
        for script in scripts:
            segments.extend(command_segments(script))
        if not token["redirect"]:
            current.extend(tokens(word))
    segments.append(current)
    return [segment for segment in segments if segment]


def _segment_is_merge_bypass(segment: list[str]) -> bool:
    """Whether one simple command segment invokes a merge bypass."""
    idx = 0
    while idx < len(segment) and "=" in segment[idx] and not segment[idx].startswith("-"):
        idx += 1
    words = segment[idx:]
    if not words:
        return False
    exe = Path(words[0]).name.casefold()
    rest = [word.casefold() for word in words[1:]]
    if exe == "gh":
        if rest[:2] in (["pr", "merge"], ["pr", "enable-auto-merge"]):
            return True
        return bool(rest) and rest[0] == "api" and any(_MERGE_API_PATH.search(arg) for arg in words[2:])
    if exe == "gh-gw":
        return rest[:2] == ["pr", "merge"]
    if exe in {"curl", "http", "wget"}:
        return any(_MERGE_API_PATH.search(arg) for arg in words[1:])
    return False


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
        return (
            is_commit_command(command)
            or is_push_command(command)
            or is_pr_create_command(command)
            or is_auto_merge_command(command)
            or is_merge_bypass_command(command)
        )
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


def extract_flag(command: str, flag: str) -> str:
    """The argument a `--flag` option takes in a command, or "" when it takes none."""
    match = re.search(re.escape(flag) + r"\s+(?:\"([^\"]+)\"|'([^']+)'|(\S+))", command)
    if match is None:
        return ""
    return next(group for group in match.groups() if group is not None)


def is_install_command(command: str) -> bool:
    """Whether a command installs a tool globally or through a second toolchain manager."""
    return any(pattern.search(command) for pattern in _INSTALL_PATTERNS)


def is_delete_command(command: str) -> bool:
    """Whether a command deletes a repository or a local directory tree."""
    return any(pattern.search(command) for pattern in _DELETE_PATTERNS)


def deletes_path(command: str, path: str) -> bool:
    """Whether a command removes exactly `path` with `rm`."""
    return bool(path) and path in command and re.search(r"\brm\b", command) is not None


def is_lock_update_command(command: str) -> bool:
    """Whether a command upgrades an existing flake or language lockfile."""
    return any(pattern.search(command) for pattern in _LOCK_UPDATE_PATTERNS)


def has_secret_assignment(text: str) -> bool:
    """Whether text assigns a recognizable secret value instead of referencing one indirectly."""
    return any(pattern.search(text) for pattern in _SECRET_PATTERNS)


def direnv_exec_command(command: str) -> str:
    """The command a `direnv exec . <command>` invocation runs, or "" when the command uses no such form."""
    match = _DIRENV_EXEC.search(command)
    return match.group(1) if match is not None else ""


def is_repo_create_command(command: str) -> bool:
    """Whether a command creates a repository through the dotfiles `repo` command."""
    return re.search(r"\brepo\s+create\b", command) is not None


def unsets_pinned_env(command: str) -> bool:
    """Whether a command unsets or overrides a pinned toolchain variable (`UV_PYTHON_DOWNLOADS`, `GOTOOLCHAIN`)."""
    if "UV_PYTHON_DOWNLOADS" not in command and "GOTOOLCHAIN" not in command:
        return False
    if "unset" in command:
        return True
    override_uv = re.search(r"UV_PYTHON_DOWNLOADS=(?!never\b)\S*", command) is not None
    override_go = re.search(r"GOTOOLCHAIN=(?!local\b)\S*", command) is not None
    return override_uv or override_go


def tokens(command: str) -> tuple[str, ...]:
    """A command's shell tokens, falling back to whitespace when quoting is unbalanced."""
    try:
        return tuple(shlex.split(command))
    except ValueError:
        return tuple(command.split())
