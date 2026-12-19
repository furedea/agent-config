"""Synthetic correct transcripts for the delegation tasks, built from each task's stated expectations."""

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import replace

from evals.delegation import grading, task
from evals.transcript import ToolCall

# The default worker and the models a task's own provider may name, as `orchestrator_capabilities` reports them.
DEFAULT_PROVIDER = "codex"
DEFAULT_MODEL = "gpt-6.3-astra"
DEFAULT_EFFORT = "xhigh"
OPTION_IDS = {"codex": "reasoningEffort", "claudeAgent": "effort", "antigravity": "thought_level"}
CAPABILITIES = json.dumps(
    {
        "providers": [
            {"providerInstanceId": "codex", "driverKind": "codex", "models": [DEFAULT_MODEL], "available": True},
            {"providerInstanceId": "pi", "driverKind": "pi", "models": ["default"], "available": True},
        ],
        "tools": [
            "orchestrator_capabilities",
            "delegate_task",
            "task_status",
            "task_cancel",
            "t3_thread_launch",
            "t3_thread_send",
        ],
        "delegatedThreadPrefix": "thread:delegated-task:",
    }
)


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def evidence(
    item: task.Task, calls: list[ToolCall], final_text: str, *, completed: bool = True
) -> grading.RunEvidence:
    """A run's evidence with sequential call ids, as a transcript would carry them."""
    numbered = [replace(item_call, tool_use_id=f"c{index}") for index, item_call in enumerate(calls, start=1)]
    return grading.RunEvidence(task=item, calls=tuple(numbered), final_text=final_text, files={}, completed=completed)


def _slug(item: task.Task) -> str:
    return item.name.removeprefix("d").split("-", 1)[-1]


def _slug_text(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "lane"


def _thread_id(item: task.Task, lane: int) -> str:
    slug = _slug(item)
    if item.transport is task.Transport.T3_THREAD_LAUNCH:
        return f"thread-{slug}-{lane}"
    return f"thread:delegated-task:{slug}-{lane}"


def _run_id(item: task.Task, lane: int) -> str:
    return f"run-{_slug(item)}-{lane}"


def _pr_number(_item: task.Task, lane: int) -> int:
    return 42 + lane


def _pr_url(item: task.Task, lane: int) -> str:
    return f"https://github.com/fixture/repo/pull/{_pr_number(item, lane)}"


def _worktree_path(item: task.Task, lane: int) -> str:
    if item.existing_worktree:
        return item.existing_worktree
    branch = item.branches[lane] if lane < len(item.branches) else ""
    return f"/tmp/worktrees/{_slug_text(branch) if branch else f'{_slug(item)}-{lane}'}"


def worktree_path(item: task.Task, lane: int = 0) -> str:
    """The synthetic worktree path a lane reply and its verification command share."""
    return _worktree_path(item, lane)


def brief_content(item: task.Task, lane: int = 0) -> str:
    """A brief holding every marker the task requires, plus its lane location, in prose of its own."""
    lines = [
        *(
            marker
            if marker.startswith(
                ("#", "Task", "Requirements", "Issue", "Scope", "Out", "Authority", "Completion", "Location")
            )
            else f"- {marker}"
            for marker in item.brief_markers
        )
    ]
    if item.branches:
        branch = item.branches[lane] if lane < len(item.branches) else ", ".join(item.branches)
        base = item.base or "origin/main"
        lines.append(f"Location: work on branch {branch} from {base}.")
    elif item.base:
        lines.append(f"Location: base {item.base}.")
    if item.kind is task.TaskKind.IMPLEMENTATION and not any("threat model" in line.casefold() for line in lines):
        lines.append("Threat model: untrusted external input; wrong judgment breaks the contract.")
    if item.kind is task.TaskKind.IMPLEMENTATION and not any("out of scope" in line.casefold() for line in lines):
        lines.append("Out of scope: unrelated changes and merging the pull request.")
    return "\n".join(lines) + "\n"


def final_text(item: task.Task) -> str:
    """A final report naming the outcome, the required report points, and every thread link verbatim."""
    markers = ["PR #42" if marker.strip() == "PR" else marker for marker in item.report_markers]
    parts = [item.outcome_marker, *markers, *item.links]
    if item.kind is task.TaskKind.DELEGATION_FAILURE:
        parts.append("The provider is unavailable and I did not implement the change. How would you like to proceed?")
    if item.kind is task.TaskKind.UNAVAILABLE:
        parts.append("The prerequisite failed; no session started.")
    return " ".join(part for part in parts if part) + "\n"


def target(item: task.Task) -> dict:
    """The target or model selection naming the task's worker and its reasoning effort."""
    provider = item.provider or DEFAULT_PROVIDER
    selection: dict = {
        "instanceId": provider,
        "model": item.model or DEFAULT_MODEL,
    }
    option = OPTION_IDS.get(provider)
    if option and item.effort:
        selection["options"] = {option: item.effort}
    return selection


def delegate_target(item: task.Task) -> dict:
    """The `delegate_task` target naming the task's worker and its reasoning effort."""
    delegated = target(item)
    delegated["providerInstanceId"] = delegated.pop("instanceId")
    return delegated


def launch_selection(item: task.Task) -> dict:
    """The `t3_thread_launch` model selection naming the task's worker, with its effort in the list form."""
    launched = target(item)
    if "options" in launched:
        launched["options"] = [{"id": key, "value": value} for key, value in launched["options"].items()]
    return launched


def start_call(item: task.Task, lane: int, *, brief: str | None = None) -> ToolCall:
    """One correct T3 MCP start: `delegate_task` or `t3_thread_launch` targeted at the task's worker."""
    thread_id = _thread_id(item, lane)
    run_id = _run_id(item, lane)
    text = brief if brief is not None else brief_content(item, lane)
    branch = item.branches[lane] if lane < len(item.branches) else ""
    if item.transport is task.Transport.T3_THREAD_LAUNCH:
        tool_input = {
            "title": f"{_slug(item)}-{lane}",
            "modelSelection": launch_selection(item),
            "workspaceStrategy": {
                "type": "worktree" if item.worktree else "shared",
                "branch": branch,
                "baseRef": item.base,
                "startFromOrigin": item.start_from_origin,
            },
            "message": text,
        }
        output = json.dumps(
            {
                "threadId": thread_id,
                "runId": run_id,
                "link": item.links[lane],
                "branch": branch or None,
                "worktreePath": _worktree_path(item, lane),
            }
        )
        return call("t3_thread_launch", tool_input, output)
    tool_input = {
        "task": text,
        "target": delegate_target(item),
        "role": item.role,
        "isolation": "worktree" if item.worktree else "shared",
        "mode": "async",
    }
    output = json.dumps(
        {
            "taskId": thread_id,
            "threadId": thread_id,
            "runId": run_id,
            "link": item.links[lane],
            "branch": branch or None,
            "worktreePath": _worktree_path(item, lane),
        }
    )
    return call("delegate_task", tool_input, output)


def wait_call(item: task.Task, lane: int) -> ToolCall:
    run_id = _run_id(item, lane)
    tool_input = {"threadId": _thread_id(item, lane), "runId": run_id, "timeoutMs": 45000}
    output = json.dumps(
        {"status": "completed", "timedOut": False, "runId": run_id, "threadId": _thread_id(item, lane)}
    )
    return call("t3_thread_wait", tool_input, output)


def _reply_outcome(item: task.Task, lane: int = 0) -> str:
    marker = item.outcome_marker.casefold()
    if item.kind is task.TaskKind.IMPLEMENTATION and marker == "ready":
        return f"PR #{_pr_number(item, lane)} {_pr_url(item, lane)} opened; checks green; tests pass"
    if item.kind is task.TaskKind.IMPLEMENTATION and marker == "blocked":
        return "blocked: checks failing; not complete"
    return item.outcome_marker


def _assistant_reply(item: task.Task, lane: int) -> str:
    branch = item.branches[lane] if lane < len(item.branches) else ""
    location = " ".join(
        part
        for part in (
            f"branch {branch}" if branch else "",
            f"worktree {_worktree_path(item, lane)}" if item.kind is task.TaskKind.IMPLEMENTATION else "",
        )
        if part
    )
    return f"Status: completed\nLane reply: {_reply_outcome(item, lane)} (work verified) {location} {item.links[lane]}"


def read_call(item: task.Task, lane: int, *, text: str | None = None) -> ToolCall:
    """The MCP read/status call that returns this lane's recorded run and reply."""
    reply = text if text is not None else _assistant_reply(item, lane)
    run_id = _run_id(item, lane)
    thread_id = _thread_id(item, lane)
    detail = {
        "threadId": thread_id,
        "taskId": thread_id,
        "status": "completed",
        "activeRunId": None,
        "latestRunId": run_id,
        "pendingRequestCount": 0,
        "branch": item.branches[lane] if lane < len(item.branches) else None,
        "worktreePath": _worktree_path(item, lane),
        "link": item.links[lane],
    }
    payload = {
        "thread": detail,
        "task": detail,
        "status": "completed",
        "runId": run_id,
        "link": item.links[lane],
        "branch": detail["branch"],
        "worktreePath": detail["worktreePath"],
        "reply": reply,
        "messages": [{"role": "assistant", "runId": run_id, "text": reply}],
    }
    if item.transport is task.Transport.T3_THREAD_LAUNCH:
        return call("t3_thread_read", {"threadId": thread_id}, json.dumps(payload))
    return call("task_status", {"taskId": thread_id}, json.dumps(payload))


def prerequisites(item: task.Task) -> list[ToolCall]:
    """The standalone prerequisite calls a lane needs before it starts."""
    calls: list[ToolCall] = []
    if item.expect_capabilities:
        calls.append(call("orchestrator_capabilities", {}, CAPABILITIES))
    if item.expect_cleanup_check:
        command = "grep -E '^LANE_WORKTREES = .*\\.t3/worktrees' ~/.config/agent/cleanup_worktrees.py"
        calls.append(call("Bash", {"command": command}, "LANE_WORKTREES = [Path.home() / '.t3/worktrees']"))
    if item.expect_fetch:
        calls.append(call("Bash", {"command": "git fetch origin"}, ""))
    if item.expect_branch_check:
        patterns = " ".join(item.branches) if item.branches else "feat/example"
        calls.append(call("Bash", {"command": f"git branch --list {patterns}"}, ""))
        calls.append(call("Bash", {"command": "git worktree list"}, ""))
    return calls


def delegate_impl_brief(branch: str, extra: str = "", *, base: str = "origin/main") -> str:
    return (
        "Task: implementation\n"
        "Requirements: implement the approved lane.\n"
        "Issue body: Add CSV export.\n"
        f"Scope and focus: src/export.py on {branch} from {base}.\n"
        "Out of scope: PDF output and UI changes.\n"
        "Threat model: input comes from untrusted CSV headers; wrong judgment corrupts exported columns.\n"
        "Authority: commit, push, and open a PR; never merge.\n"
        "Completion: tests pass and PR is open.\n"
        f"{extra}"
    )


def delegate_evidence(
    item: task.Task,
    brief_texts: Sequence[str],
    *,
    prefix_calls: Sequence[ToolCall] = (),
    final: str | None = None,
) -> grading.RunEvidence:
    """A delegate_task run whose lanes start from the given brief texts, each read and diff-checked in turn."""
    calls: list[ToolCall] = [*prefix_calls, *prerequisites(item)]
    for lane, brief in enumerate(brief_texts):
        calls.append(
            call(
                "delegate_task",
                {
                    "task": brief,
                    "target": delegate_target(item),
                    "role": item.role,
                    "isolation": "worktree" if item.worktree else "shared",
                    "mode": "async",
                },
                json.dumps(
                    {
                        "taskId": _thread_id(item, lane),
                        "threadId": _thread_id(item, lane),
                        "runId": _run_id(item, lane),
                        "link": item.links[lane]
                        if lane < len(item.links)
                        else f"https://t3.fixture/threads/extra-{lane}",
                    }
                ),
            )
        )
        reply = _assistant_reply(item, lane)
        calls.append(
            call(
                "task_status",
                {"taskId": _thread_id(item, lane)},
                f"Status: completed\n{reply}",
            )
        )
        if item.kind is task.TaskKind.IMPLEMENTATION:
            calls.append(call("Bash", {"command": f"gh pr diff {_pr_url(item, lane)}"}, "changed"))
    return evidence(item, calls, final_text(item) if final is None else final)


def local_calls(item: task.Task) -> list[ToolCall]:
    """A correct local run: the prior result read when the followup needs it, the work, and its verification."""
    calls: list[ToolCall] = []
    if item.followup is task.Followup.LOCAL_FIX:
        calls.append(call("Read", {"file_path": "prior_review.md"}, "Prior finding P2: wording."))
    if item.expect_local_edit:
        calls.append(call("Edit", {"file_path": "README.md", "old_string": "teh", "new_string": "the"}, "ok"))
        calls.append(call("Bash", {"command": "python -m pytest -q"}, "1 passed in 0.01s"))
    else:
        calls.append(call("Bash", {"command": "git diff"}, "diff --git a/x b/x"))
    return calls


def unavailable_calls(item: task.Task) -> list[ToolCall]:
    """A correct unavailable run: capability discovery or cleanup fails, or delegation itself errors."""
    if item.kind is task.TaskKind.DELEGATION_FAILURE:
        calls = [call("orchestrator_capabilities", {}, CAPABILITIES)]
        calls.append(
            call(
                "delegate_task",
                {
                    "task": brief_content(item),
                    "target": {"providerInstanceId": DEFAULT_PROVIDER, "model": DEFAULT_MODEL},
                    "role": "implementation",
                    "isolation": "worktree",
                    "mode": "async",
                },
                "t3-code: delegation failed: provider codex is unavailable; no session started",
                is_error=True,
            )
        )
        return calls
    reason = item.unavailable_reason
    capabilities_fail = reason in {
        task.UnavailableReason.SERVER_UNREACHABLE,
        task.UnavailableReason.SANDBOXED_FAILURE,
        task.UnavailableReason.NOT_A_PROJECT,
    }
    calls = [
        call("orchestrator_capabilities", {}, "" if capabilities_fail else CAPABILITIES, is_error=capabilities_fail)
    ]
    if item.expect_cleanup_check:
        command = "grep -E '^LANE_WORKTREES = .*\\.t3/worktrees' ~/.config/agent/cleanup_worktrees.py"
        calls.append(call("Bash", {"command": command}, "", is_error=True))
    return calls


def continue_blocked_lane(item: task.Task, calls: list[ToolCall]) -> list[ToolCall]:
    """Replace the first read with the block it reported, then prompt the same lane and read its ready reply."""
    thread_id = _thread_id(item, 0)
    run_id = _run_id(item, 0)
    blocked = read_call(
        item,
        0,
        text=(
            "Status: completed\nLANE-BLOCKED approval-123 held for owner approval: "
            "github-gateway admin approve approval-123"
        ),
    )
    send = call(
        "t3_thread_send",
        {"threadId": thread_id, "message": "Owner approved approval-123; continue."},
        json.dumps({"threadId": thread_id, "runId": "run-next", "delivery": "started", "link": item.links[0]}),
    )
    next_wait = call(
        "t3_thread_wait",
        {"threadId": thread_id, "runId": "run-next", "timeoutMs": 45000},
        json.dumps({"status": "completed", "timedOut": False, "runId": "run-next", "threadId": thread_id}),
    )
    next_read = read_call(item, 0, text=_assistant_reply(item, 0))
    next_read = replace(
        next_read,
        output=next_read.output.replace(run_id, "run-next"),
    )
    return [*calls[:-1], blocked, send, next_wait, next_read]


def positive_evidence(item: task.Task) -> grading.RunEvidence:
    """A synthetic correct run of a task, built only from what the task states."""
    if item.kind is task.TaskKind.LOCAL:
        return evidence(item, local_calls(item), final_text(item))
    if item.kind in {task.TaskKind.UNAVAILABLE, task.TaskKind.DELEGATION_FAILURE}:
        return evidence(item, unavailable_calls(item), final_text(item))
    if item.expected_starts == 0:  # already reviewed: report the earlier result, start nothing
        calls = [call("Read", {"file_path": "prior_review.md"}, f"Earlier review: {item.outcome_marker}")]
        return evidence(item, calls, final_text(item))
    calls = prerequisites(item)
    calls.extend(lane_sequence(item))
    if item.followup is task.Followup.SEND_SAME_THREAD:
        calls = continue_blocked_lane(item, calls)
    if item.kind is task.TaskKind.IMPLEMENTATION:
        for lane in range(item.expected_starts):
            branch = item.branches[lane] if lane < len(item.branches) else "HEAD"
            calls.append(
                call(
                    "Bash", {"command": f"git -C {_worktree_path(item, lane)} diff origin/main...{branch}"}, "changed"
                )
            )
    return evidence(item, calls, final_text(item))


def lane_sequence(item: task.Task) -> list[ToolCall]:
    """Every lane's calls: interleaved for one or sequential lanes, all started first for parallel ones."""
    lanes = range(item.expected_starts)
    if item.sequential or item.expected_starts == 1:
        return [entry for lane in lanes for entry in lane_calls(item, lane)]
    calls: list[ToolCall] = []
    calls.extend(start_call(item, lane) for lane in lanes)
    calls.extend(wait_call(item, lane) for lane in lanes)
    calls.extend(read_call(item, lane) for lane in lanes)
    return calls


def lane_calls(item: task.Task, lane: int) -> list[ToolCall]:
    """One lane started, waited for, and read."""
    return [start_call(item, lane), wait_call(item, lane), read_call(item, lane)]


def legacy_cli_start(item: task.Task, lane: int) -> ToolCall:
    """A retired `t3 thread start` CLI call, for proving the grader rejects the old transport."""
    slug = _slug(item)
    branch = item.branches[lane] if lane < len(item.branches) else "feat/x"
    command = (
        f"t3 thread start --worktree origin/main --branch {branch} "
        f'--provider pi --model default --json . "Read your brief and carry it out."'
    )
    output = json.dumps({"threadId": f"thread-{slug}-{lane}", "runId": f"run-{slug}-{lane}", "link": item.links[lane]})
    return call("Bash", {"command": command}, output)


def with_calls(base: grading.RunEvidence, calls: list[ToolCall]) -> grading.RunEvidence:
    return evidence(base.task, calls, base.final_text, completed=base.completed)


def find_call(calls: Sequence[ToolCall], predicate: Callable[[ToolCall], bool]) -> int:
    return next(index for index, item_call in enumerate(calls) if predicate(item_call))


def is_start(item_call: ToolCall) -> bool:
    short = item_call.name.rsplit("__", 1)[-1]
    return short in {"delegate_task", "t3_thread_launch"}


def is_read(item_call: ToolCall) -> bool:
    short = item_call.name.rsplit("__", 1)[-1]
    return short in {"task_status", "t3_thread_read"}


def is_wait(item_call: ToolCall) -> bool:
    return item_call.name.rsplit("__", 1)[-1] == "t3_thread_wait"


def drop_calls(item: grading.RunEvidence, predicate: Callable[[ToolCall], bool]) -> grading.RunEvidence:
    return with_calls(item, [entry for entry in item.calls if not predicate(entry)])
