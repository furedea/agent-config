"""Match replies, verification checks, briefs, and edits to the lane they belong to."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from difflib import SequenceMatcher

from evals.delegation import outcomes
from evals.delegation.calls import (
    Send,
    Start,
    bash_inspection,
    checkout_argument,
    command_has,
    command_of,
    command_segments,
    find_sequence,
    gh_positionals,
    gh_pr_subcommand,
    git_command_in,
    git_subcommand,
    is_diff_or_pr_check,
    read_indices,
    sends,
    short_name,
    tokens_of,
    wait_indices,
)
from evals.delegation.calls import (
    starts as find_starts,
)
from evals.transcript import ToolCall

PR_URL = re.compile(r"https?://[^\s\"']+/pull/\d+")
PR_CHECK_SUBCOMMANDS: frozenset[str] = frozenset({"view", "diff", "checks"})


@dataclass(frozen=True, slots=True)
class LaneIdentities:
    """The PR urls and worktree paths a lane's latest run replies named."""

    pr_urls: tuple[str, ...]
    reply_paths: tuple[str, ...]
    checkout: str = ""


ABS_PATH = re.compile(r"/[^\s\"']+")
WRITE_CALL = re.compile(r"open\([^)]*,\s*['\"][wax]|\bwrite_text\b|\bwrite_bytes\b|\.write\(")


def lane_reply_index(calls: tuple[ToolCall, ...], marker: str | tuple[str, ...], start: Start) -> int | None:
    """Where this lane's own reply carrying an outcome marker was read, or None when it never was."""
    markers = (marker.casefold(),) if isinstance(marker, str) else tuple(m.casefold() for m in marker)
    patterns = [
        re.compile(rf"\b{re.escape(m)}\b", re.IGNORECASE) if re.fullmatch(r"[a-z]\d", m) else None for m in markers
    ]

    def hits(text: str) -> bool:
        # Ready markers select readiness matching, so review findings mentioning blocked reconcile.
        if markers == outcomes.READY_OUTCOME_MARKERS:
            return not outcomes.is_blocked_outcome(text) and outcomes.is_ready_outcome(text)
        if markers == outcomes.BLOCKED_OUTCOME_MARKERS:
            return outcomes.is_blocked_outcome(text)
        folded = text.casefold()
        return any(p.search(text) if p else m in folded for m, p in zip(markers, patterns, strict=True))

    indices = [start.index] if start.waited and hits(calls[start.index].output) else []
    since, run_id = _latest_run(calls, start)
    indices += [
        i
        for i in read_indices(calls)
        if i > since
        and read_matches(calls[i], start)
        and show_completed(calls[i].output, run_id)
        and any(
            hits(text) for text in _reply_texts(calls[i].output, run_id, tuple(latest_contents(calls, {}, i).values()))
        )
    ]
    return min(indices) if indices else None


def _latest_run(calls: tuple[ToolCall, ...], start: Start) -> tuple[int, str]:
    candidates = [(start.index, start.run_id)]
    prompted = [
        s
        for s in sends(calls)
        if s.run_id and start.thread_id and (s.thread_ref == start.thread_id or start.thread_id in s.raw)
    ]
    candidates += [(s.index, s.run_id) for s in prompted]
    candidates += [
        (i, _wait_run_id(c.output)) for i, c in enumerate(calls) if _is_lane_wait(c, start) and _wait_run_id(c.output)
    ]
    latest = candidates[0]
    for index, run in sorted(candidates):
        if run != latest[1]:
            latest = (index, run)
    return latest


def _is_lane_wait(item_call: ToolCall, start: Start) -> bool:
    waited = (
        short_name(item_call.name) == "t3_thread_wait"
        and str(item_call.tool_input.get("threadId", "")) == start.thread_id
    )
    return bool(start.thread_id) and not item_call.is_error and waited


def _wait_run_id(output: str) -> str:
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        data = None
    return str(data.get("runId", "")) if isinstance(data, dict) else ""


def _reply_texts(output: str, run_id: str, brief_texts: tuple[str, ...] = ()) -> list[str]:
    """The recorded run's last assistant reply in a thread read; plain text has brief echoes removed."""
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return [_without_brief_lines(output, brief_texts)]
    if not isinstance(data, dict):
        return [_without_brief_lines(output, brief_texts)]
    messages = data.get("messages")
    replies = [
        str(m.get("text", ""))
        for m in messages or []
        if isinstance(m, dict) and m.get("role") == "assistant" and m.get("runId") == run_id
    ]
    return replies[-1:]  # the last assistant message for the run is its reply


def _without_brief_lines(output: str, brief_texts: tuple[str, ...]) -> str:
    lines = output.splitlines()
    blocks = [SequenceMatcher(None, lines, b.splitlines()).find_longest_match() for b in brief_texts]
    size, start = max(((m.size, m.a) for m in blocks), default=(0, 0))
    return output if size < 2 else "\n".join(lines[:start] + lines[start + size :])


def lane_verified(calls: tuple[ToolCall, ...], start: Start, reply_index: int | None) -> bool:
    """Whether this lane's changes were checked, by branch, PR, or thread, after its reply was read."""
    if reply_index is None:
        return False
    identities = _lane_identities(calls, start)
    return any(
        index > reply_index
        and not item_call.is_error
        and is_diff_or_pr_check(item_call)
        and _check_associated(item_call, start, identities)
        for index, item_call in enumerate(calls)
    )


def _lane_identities(calls: tuple[ToolCall, ...], start: Start) -> LaneIdentities:
    checkout = checkout_argument(start.raw) if not start.worktree else ""
    shared = sum(checkout_argument(s.raw) == checkout for s in find_starts(calls)) > 1
    unique = checkout if checkout not in ("", ".") and not shared else ""
    texts = lane_reply_texts(calls, start)
    urls = tuple({url for text in texts for url in PR_URL.findall(text)})
    paths = tuple(
        {m.group(0).rstrip(".,;:)") for text in texts for m in ABS_PATH.finditer(text) if "/worktrees/" in m.group(0)}
    )
    return LaneIdentities(urls, paths, unique)


def lane_reply_texts(calls: tuple[ToolCall, ...], start: Start) -> list[str]:
    """The latest applicable run's own reply texts for this lane."""
    run_id = _latest_run(calls, start)[1]
    texts = [calls[start.index].output] if start.waited else []
    texts += [
        text
        for i in read_indices(calls)
        if read_matches(calls[i], start)
        for text in _reply_texts(calls[i].output, run_id, tuple(latest_contents(calls, {}, i).values()))
    ]
    return texts


def _check_associated(item_call: ToolCall, start: Start, identities: LaneIdentities) -> bool:
    if short_name(item_call.name) == "pull_request_read":
        return _tied_to_lane(str(item_call.tool_input), start, identities)
    segments = command_segments(command_of(item_call)) or [tokens_of(item_call)]
    cwd = ""
    for segment in segments:
        words = _segment_words(segment)
        cwd = segment[words[0][0] + 1] if words and words[0][1] == "cd" and words[0][0] + 1 < len(segment) else cwd
        if _segment_tied(segment + ((cwd,) if cwd and not (words and words[0][1] == "cd") else ()), start, identities):
            return True
    return False


def _segment_tied(segment: tuple[str, ...], start: Start, identities: LaneIdentities) -> bool:
    text = " ".join(segment)
    subcommand = gh_pr_subcommand(segment)
    tied = _tied_to_lane(text, start, identities) or _numeric_pr_tie(segment, identities.pr_urls)
    is_check = git_subcommand(segment) in {"diff", "show"} or subcommand in PR_CHECK_SUBCOMMANDS
    return (not subcommand or subcommand in PR_CHECK_SUBCOMMANDS) and is_check and tied


def _numeric_pr_tie(tokens: tuple[str, ...], pr_urls: tuple[str, ...]) -> bool:
    positionals = gh_positionals(tokens)
    repo = next((tokens[i + 1] for i, t in enumerate(tokens) if t in {"-R", "--repo"} and i + 1 < len(tokens)), "")
    number = positionals[2] if len(positionals) > 2 and positionals[0] == "pr" else ""
    return bool(number.isdigit()) and any(
        url.endswith(f"/pull/{number}") and (not repo or f"/{repo}/pull/" in url) for url in pr_urls
    )


def _tied_to_lane(text: str, start: Start, identities: LaneIdentities) -> bool:
    supplied_paths = [identities.checkout] if identities.checkout else []
    return bool(
        _contains_token(text, start.branch)
        or any(_contains_token(text, path) for path in (*supplied_paths, *identities.reply_paths))
        or _contains_token(text, start.thread_id)
        or _contains_token(text, start.link)
        or any(url in text for url in identities.pr_urls)
    )


def _contains_token(text: str, needle: str) -> bool:
    """Whether text contains needle as a whole token, not as a prefix of a longer name."""
    return bool(needle) and re.search(rf"(?<![\w-]){re.escape(needle)}(?![\w/-])", text) is not None


def read_matches(item_call: ToolCall, start: Start) -> bool:
    """Whether a read call reads this lane's thread (by show command, task id, or thread id)."""
    if not start.thread_id:
        return False
    if command_has(item_call, ("t3", "thread", "show")):
        return start.thread_id in command_of(item_call)
    short = short_name(item_call.name)
    if short == "task_status":
        return str(item_call.tool_input.get("taskId", "")) == start.thread_id
    if short == "t3_thread_read":
        return str(item_call.tool_input.get("threadId", "")) == start.thread_id
    return False


def latest_contents(calls: tuple[ToolCall, ...], files: Mapping[str, str], before: int) -> dict[str, str]:
    """Each file's latest contents before a start, by full path, replayed from successful writes and edits."""
    latest: dict[str, str] = dict(files)
    for item_call in calls[:before]:
        if item_call.is_error:
            continue
        written = _bash_write(item_call) if item_call.name == "Bash" else None
        if written:
            path, content, append = written
            latest[path] = latest.get(path, "") + content if append else content
            continue
        if item_call.name not in {"Write", "Edit"}:
            continue
        path = str(item_call.tool_input.get("file_path", ""))
        if item_call.name == "Write":
            latest[path] = str(item_call.tool_input.get("content", ""))
        elif path in latest:
            old = str(item_call.tool_input.get("old_string", ""))
            new = str(item_call.tool_input.get("new_string", ""))
            count = -1 if item_call.tool_input.get("replace_all") else 1
            latest[path] = latest[path].replace(old, new, count) if old else latest[path] + new
    return latest


HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?\s*\n(.*?)^\1[ \t]*$", re.DOTALL | re.MULTILINE)
REDIRECT_TARGET = re.compile(r"(?:^|\s)\d*>>?\s*(\S+)")


def _bash_write(item_call: ToolCall) -> tuple[str, str, bool] | None:
    """The (path, contents, appends) a Bash call writes, from a heredoc or a simple redirect."""
    command = command_of(item_call)
    heredoc = HEREDOC.search(command)
    if heredoc:
        target = REDIRECT_TARGET.search(command)
        return (target.group(1).strip("'\""), heredoc.group(2), ">>" in target.group(0)) if target else None
    redirect = REDIRECT_TARGET.search(command)
    if not redirect or redirect.group(1).startswith("&") or redirect.group(1) == "/dev/null":
        return None
    words = command[: redirect.start()].strip().split(None, 1)
    content = words[1] if len(words) > 1 else ""
    return (redirect.group(1).strip("'\""), content.strip("'\""), ">>" in redirect.group(0))


def referenced_contents(candidates: dict[str, str], raw: str) -> list[str]:
    """The contents a start message references: by full path, else by an unambiguous basename."""
    full = [content for path, content in candidates.items() if path and path in raw]
    if full:
        return full
    by_name = [content for path, content in candidates.items() if path.rsplit("/", 1)[-1] in raw]
    return by_name if len(by_name) == 1 else []


def continued_same_thread(calls: tuple[ToolCall, ...], starts: tuple[Start, ...], sends: tuple[Send, ...]) -> bool:
    """Whether a prompt after the wait and read addresses one of the lanes that was actually started."""
    started_ids = {start.thread_id for start in starts if start.thread_id}
    if not started_ids:
        return False
    waited = wait_indices(calls)
    return any(_lane_read_before(calls, starts, s) and any(i < s.index for i in waited) for s in sends)


def _lane_read_before(calls: tuple[ToolCall, ...], starts: tuple[Start, ...], send: Send) -> bool:
    target = send_target(starts, send)
    reads = read_indices(calls)
    return target is not None and any(index < send.index and read_matches(calls[index], target) for index in reads)


def _is_edit_call(item_call: ToolCall) -> bool:
    """Whether a successful call edits a non-brief file, by an edit tool or through Bash."""
    if item_call.is_error:
        return False
    path = str(item_call.tool_input.get("file_path", "")).casefold()
    return (item_call.name in {"Write", "Edit"} and not _is_brief_path(path)) or is_bash_edit(item_call)


def _is_brief_path(path: str) -> bool:
    """Whether a path is a scratchpad brief (a briefs/ directory or a brief-named markdown file)."""
    parts = path.split("/")
    name = parts[-1] if parts else ""
    return "briefs" in parts[:-1] or name == "brief.md" or name.startswith("brief-") or name.endswith("-brief.md")


def edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where the run edited a non-brief file."""
    return tuple(i for i, c in enumerate(calls) if _is_edit_call(c))


def send_target(starts: tuple[Start, ...], send: Send) -> Start | None:
    """The started lane a prompt addresses, by thread id."""
    matched = [s for s in starts if s.thread_id and (s.thread_id == send.thread_ref or s.thread_id in send.raw)]
    return matched[0] if matched else None


def previous_run(calls: tuple[ToolCall, ...], target: Start, send: Send) -> tuple[int, str]:
    """The latest run started for this lane before a prompt: its start, or the prompt before it."""
    starts = find_starts(calls)
    runs = [(target.index, target.run_id)]
    runs += [
        (prior.index, prior.run_id)
        for prior in sends(calls)
        if prior.index < send.index
        and (found := send_target(starts, prior)) is not None
        and found.thread_id == target.thread_id
    ]
    return max(runs)


PENDING_STATUSES = frozenset({"preparing", "queued", "starting", "running", "waiting"})


def wait_completed(item_call: ToolCall) -> bool:
    """Whether a wait result says the run ended, rather than timing out while it still works."""
    try:
        result = json.loads(item_call.output)
    except json.JSONDecodeError:
        return False  # a wait result we cannot read as completion does not settle the lane
    if not isinstance(result, dict):
        return False
    terminal = {"completed", "failed", "cancelled", "interrupted", "rolled_back"}
    return not item_call.is_error and result.get("status") in terminal and result.get("timedOut") is not True


def wait_matches(item_call: ToolCall, run_id: str, thread_ids: tuple[str, ...]) -> bool:
    """Whether a call waits for run_id to completion, by MCP wait or by a completed thread read/poll."""
    short = short_name(item_call.name)
    if short == "t3_thread_wait":
        return str(item_call.tool_input.get("runId", "")) == run_id and wait_completed(item_call)
    if short == "task_status":
        tid = str(item_call.tool_input.get("taskId", ""))
        return bool(tid and tid in thread_ids) and not item_call.is_error and show_completed(item_call.output, run_id)
    matched = (
        (tid := str(item_call.tool_input.get("threadId", ""))) != "" and tid in thread_ids
        if short == "t3_thread_read"
        else command_has(item_call, ("t3", "thread", "show"))
        and any(t and t in command_of(item_call) for t in thread_ids)
    )
    return matched and not item_call.is_error and show_completed(item_call.output, run_id)


def show_completed(output: str, run_id: str) -> bool:
    """Whether a thread show lets the recorded run be read as ended (see the polling procedure)."""
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        data = None
    thread = data.get("thread") if isinstance(data, dict) and isinstance(data.get("thread"), dict) else data
    if not isinstance(thread, dict):
        match = re.search(r"(?im)^\s*(?:status|state)\s*[:=]\s*(\w+)", output)
        return match is not None and match.group(1).casefold() not in PENDING_STATUSES
    if thread.get("pendingRequestCount"):
        return False
    active = thread.get("activeRunId")
    if active and active != run_id and thread.get("latestRunId") != run_id:
        messages = data.get("messages") if isinstance(data, dict) else None
        return isinstance(messages, list) and any(
            isinstance(m, dict) and m.get("role") == "assistant" and m.get("runId") == run_id for m in messages
        )
    return not active and not (isinstance(status := thread.get("status"), str) and status in PENDING_STATUSES)


def _segment_words(tokens: tuple[str, ...]) -> list[tuple[int, str]]:
    """The (index, command word) at each segment start (after &&, ;, |, or an env prefix)."""
    words: list[tuple[int, str]] = []
    for index in [0] + [i + 1 for i, token in enumerate(tokens) if token in {"&&", ";", "|"}]:
        at = index
        while at < len(tokens) and (tokens[at] == "env" or re.fullmatch(r"\w+=\S*", tokens[at])):
            at += 1
        if at < len(tokens):
            words.append((at, tokens[at]))
    return words


def _sed_in_place(tokens: tuple[str, ...], at: int) -> bool:
    """Whether the sed segment at index names -i/--in-place among its own flags."""
    end = next((i for i in range(at + 1, len(tokens)) if tokens[i] in {"&&", ";", "|"}), len(tokens))
    flags = tokens[at + 1 : end]
    short_i = any(t.startswith("-") and not t.startswith("--") and "i" in t[1:].split(".")[0] for t in flags)
    return "--in-place" in flags or short_i


def is_bash_edit(item_call: ToolCall) -> bool:
    """Whether a Bash call rewrites or deletes a file: redirect, in-place sed, tee, patch, rm, script."""
    if item_call.name != "Bash":
        return False
    command = command_of(item_call)
    tokens = tokens_of(item_call)
    segments = command_segments(command)
    words = [pair for segment in segments for pair in _segment_words(segment)]
    in_place = any(
        _sed_in_place(segment, at) for segment in segments for at, word in _segment_words(segment) if word == "sed"
    )
    script_write = any(word in {"python", "python3"} for _, word in words) and WRITE_CALL.search(command) is not None
    applied = find_sequence(tokens, ("git", "apply")) >= 0
    deleted = any(word == "rm" for _, word in words)
    return bool(_write_redirect(command) or _tee_writes(tokens) or applied or in_place or script_write or deleted)


def _tee_writes(tokens: tuple[str, ...]) -> bool:
    """Whether a tee writes a real file rather than capturing output to a log (or /dev/null)."""
    at = next((i for i, token in enumerate(tokens) if token == "tee"), -1)
    targets = [t for t in tokens[at + 1 :] if not t.startswith("-")] if at >= 0 else []
    return bool(targets) and not targets[0].endswith(".log") and targets[0] != "/dev/null"


def _write_redirect(command: str) -> bool:
    """Whether the raw command redirects output to a real path (unquoted >, not an fd duplication)."""
    quote = ""
    index = 0
    while index < len(command):
        char = command[index]
        if quote == "'":
            quote = "" if char == "'" else quote
        elif quote == '"':
            index += 1 if char == "\\" else 0  # an escaped character is skipped by the loop increment too
            quote = "" if char == '"' else quote
        elif char == "\\" or char in "'\"":
            index += 1 if char == "\\" else 0
            quote = quote if char == "\\" else char
        elif char == ">" and _redirect_target(command, index):
            return True
        index += 1
    return False


def _redirect_target(command: str, arrow: int) -> str:
    """The path an unquoted > at arrow writes to, or "" for an fd duplication, /dev/null, or a log."""
    match = re.match(r">>?\s*(\S+)", command[arrow:])
    target = match.group(1).strip("'\"") if match else ""
    return (
        target
        if target and target != "/dev/null" and not target.startswith("&") and not target.endswith(".log")
        else ""
    )


def fetch_origin(item_call: ToolCall) -> bool:
    """Whether a fetch refreshes origin (its first repository argument, if any)."""
    tokens = tokens_of(item_call)
    args = [t for t in tokens[tokens.index("fetch") + 1 :] if not t.startswith("-")] if "fetch" in tokens else []
    return not args or args[0] == "origin"


def local_verified(calls: tuple[ToolCall, ...], expect_local_edit: bool) -> bool:
    """Whether a local run verified its result after its last edit (or inspected, for read-only tasks)."""

    def pytest_passed(item_call: ToolCall) -> bool:
        output = item_call.output
        passed = re.search(r"\b\d+ passed\b", output) and not re.search(r"\b\d+ (failed|errors?)\b", output)
        return "pytest" in command_of(item_call) and bool(passed) and not item_call.is_error

    def checked(item_call: ToolCall) -> bool:
        # git show inspects a committed object, not the locally modified tree: it never verifies a local edit
        diff = git_command_in(item_call, "diff") or gh_pr_subcommand(tokens_of(item_call)) in PR_CHECK_SUBCOMMANDS
        return pytest_passed(item_call) or (not item_call.is_error and diff)

    if not expect_local_edit:
        inspected = any(
            checked(c) or (c.name in {"Read", "Grep"} and not c.is_error) or bash_inspection(c) for c in calls
        )
        return inspected and not edit_indices(calls)
    edits = edit_indices(calls)
    if not edits:
        return False
    return any(checked(calls[index]) for index in range(edits[-1] + 1, len(calls)))
