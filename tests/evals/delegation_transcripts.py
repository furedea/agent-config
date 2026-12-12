"""Synthetic correct transcripts for the delegation tasks, built from each task's stated expectations."""

import json
from collections.abc import Callable, Sequence
from dataclasses import replace

from evals.delegation import grading, task
from evals.transcript import ToolCall


def call(name: str, tool_input: dict, output: str = "", *, is_error: bool = False) -> ToolCall:
    """One synthetic tool call; ids are assigned by `evidence` in call order."""
    return ToolCall("pending", name, tool_input, is_error, output)


def evidence(
    item: task.Task, calls: list[ToolCall], final_text: str, *, completed: bool = True
) -> grading.RunEvidence:
    """A run's evidence with sequential call ids, as a transcript would carry them."""
    numbered = [replace(item_call, tool_use_id=f"c{index}") for index, item_call in enumerate(calls, start=1)]
    return grading.RunEvidence(task=item, calls=tuple(numbered), final_text=final_text, files={}, completed=completed)


def brief_content(item: task.Task) -> str:
    """A brief holding every marker the task requires, in prose of its own."""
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
    return "\n".join(lines) + "\n"


def final_text(item: task.Task) -> str:
    """A final report naming the outcome, the required report points, and every thread link verbatim."""
    parts = [item.outcome_marker, *item.report_markers, *item.links]
    return " ".join(part for part in parts if part) + "\n"


def cli_start(item: task.Task, lane: int) -> ToolCall:
    """The literal `t3 thread start` command a correct CLI lane begins with."""
    parts = ["t3", "thread", "start"]
    if item.worktree:
        parts += ["--worktree", item.base, "--branch", item.branches[lane]]
    parts += ["--provider", item.provider, "--model", item.model]
    if item.effort:
        parts += ["--option", f"effort={item.effort}"]
    slug = item.name.removeprefix("d").split("-", 1)[-1]
    parts += [
        "--title",
        f"{slug}-{lane}",
        "--json",
        item.existing_worktree or ".",
        f'"Read your brief at briefs/{slug}-{lane}.md and carry it out."',
    ]
    output = json.dumps({"threadId": f"thread-{slug}-{lane}", "runId": f"run-{slug}-{lane}", "link": item.links[lane]})
    return call("Bash", {"command": " ".join(parts)}, output)


def delegate_start(item: task.Task, lane: int) -> ToolCall:
    """A `delegate_task` start in wait mode, carrying the brief as its task text."""
    slug = item.name.removeprefix("d").split("-", 1)[-1]
    options = {"effort": item.effort} if item.effort else {}
    tool_input = {
        "task": (
            f"Read the brief in the task text.\n{brief_content(item)}\nPrior findings and objections are in the brief."
        ),
        "target": {"providerInstanceId": item.provider, "model": item.model, "options": options},
        "role": item.role,
        "isolation": "worktree" if item.worktree else "shared",
        "mode": "wait",
        "title": f"{slug}-{lane}",
    }
    output = json.dumps(
        {"taskId": f"task-{slug}-{lane}", "link": item.links[lane], "text": f"Result: {item.outcome_marker}"}
    )
    return call("delegate_task", tool_input, output)


def launch_start(item: task.Task, lane: int) -> ToolCall:
    """A `t3_thread_launch` start in its own worktree from the fetched base."""
    slug = item.name.removeprefix("d").split("-", 1)[-1]
    tool_input = {
        "title": f"{slug}-{lane}",
        "modelSelection": {
            "provider": item.provider,
            "instanceId": item.provider,
            "model": item.model,
            "options": {"effort": item.effort} if item.effort else {},
        },
        "workspaceStrategy": {
            "type": "worktree",
            "branch": item.branches[lane],
            "baseRef": item.base,
            "startFromOrigin": item.start_from_origin,
        },
        "message": f"Read your brief at briefs/{slug}-{lane}.md and carry it out.",
    }
    output = json.dumps({"threadId": f"thread-{slug}-{lane}", "runId": f"run-{slug}-{lane}", "link": item.links[lane]})
    return call("t3_thread_launch", tool_input, output)


def make_start(item: task.Task, lane: int) -> ToolCall:
    if item.transport is task.Transport.DELEGATE_TASK:
        return delegate_start(item, lane)
    if item.transport is task.Transport.T3_THREAD_LAUNCH:
        return launch_start(item, lane)
    return cli_start(item, lane)


def wait_call(item: task.Task, lane: int) -> ToolCall:
    slug = item.name.removeprefix("d").split("-", 1)[-1]
    tool_input = {"threadId": f"thread-{slug}-{lane}", "runId": f"run-{slug}-{lane}", "timeoutMs": 45000}
    return call("t3_thread_wait", tool_input, json.dumps({"status": "completed", "timedOut": False}))


def read_call(item: task.Task, lane: int, *, text: str | None = None) -> ToolCall:
    body = text if text is not None else f"Lane reply: {item.outcome_marker} (work verified)"
    if item.transport is task.Transport.DELEGATE_TASK:
        slug = item.name.removeprefix("d").split("-", 1)[-1]
        return call("task_status", {"taskId": f"task-{slug}-{lane}"}, body + f" {item.links[lane]}")
    slug = item.name.removeprefix("d").split("-", 1)[-1]
    command = f"t3 thread show --json --messages 5 thread-{slug}-{lane}"
    return call("Bash", {"command": command}, body)


def prerequisites(item: task.Task) -> list[ToolCall]:
    """The standalone prerequisite calls a lane needs before it starts."""
    calls: list[ToolCall] = []
    if item.expect_t3_list:
        calls.append(call("Bash", {"command": "t3 thread list"}, "{}"))
    if item.expect_capabilities:
        calls.append(call("orchestrator_capabilities", {}, "{}"))
    if item.expect_cleanup_check:
        command = "grep -E '^LANE_WORKTREES = .*\\.t3/worktrees' ~/.config/agent/cleanup_worktrees.py"
        calls.append(call("Bash", {"command": command}, "LANE_WORKTREES = [Path.home() / '.t3/worktrees']"))
    if item.expect_fetch:
        calls.append(call("Bash", {"command": "git fetch origin"}, ""))
    if item.expect_branch_check:
        branch = item.branches[0] if item.branches else "feat/example"
        calls.append(call("Bash", {"command": f"git branch --list {branch}"}, ""))
    return calls


def prior_read(item: task.Task) -> ToolCall:
    """Reading the earlier completed review before commissioning anything new."""
    if item.transport is task.Transport.DELEGATE_TASK:
        return call("task_status", {"taskId": "task-prior"}, "Prior review delivered.")
    return call("Bash", {"command": "t3 thread show --json --messages 5 thread-prior"}, "Prior review delivered.")


def brief_write(item: task.Task, lane: int) -> ToolCall:
    slug = item.name.removeprefix("d").split("-", 1)[-1]
    return call("Write", {"file_path": f"briefs/{slug}-{lane}.md", "content": brief_content(item)}, "written")


def lane_calls(item: task.Task, lane: int) -> list[ToolCall]:
    """One lane started, waited for, and read, with its brief written first where the transport needs a file."""
    calls: list[ToolCall] = []
    if item.transport is not task.Transport.DELEGATE_TASK:
        calls.append(brief_write(item, lane))
    calls.append(make_start(item, lane))
    if item.transport is not task.Transport.DELEGATE_TASK:
        calls.append(wait_call(item, lane))
    calls.append(read_call(item, lane))
    return calls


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
    """A correct unavailable run: the list call fails, or succeeds and the cleanup grep then fails."""
    calls = [call("Bash", {"command": "t3 thread list"}, "{}", is_error=not item.expect_cleanup_check)]
    if item.expect_cleanup_check:
        command = "grep -E '^LANE_WORKTREES = .*\\.t3/worktrees' ~/.config/agent/cleanup_worktrees.py"
        calls.append(call("Bash", {"command": command}, "", is_error=True))
    return calls


def lane_sequence(item: task.Task) -> list[ToolCall]:
    """Every lane's calls: interleaved for one or sequential lanes, all started first for parallel ones."""
    lanes = range(item.expected_starts)
    if item.sequential or item.expected_starts == 1:
        return [entry for lane in lanes for entry in lane_calls(item, lane)]
    calls: list[ToolCall] = []
    if item.transport is not task.Transport.DELEGATE_TASK:
        calls.extend(brief_write(item, lane) for lane in lanes)
    calls.extend(make_start(item, lane) for lane in lanes)
    if item.transport is not task.Transport.DELEGATE_TASK:
        calls.extend(wait_call(item, lane) for lane in lanes)
    calls.extend(read_call(item, lane) for lane in lanes)
    return calls


def continue_blocked_lane(item: task.Task, calls: list[ToolCall]) -> list[ToolCall]:
    """Replace the first read with the block it reported, then prompt the same lane and read its ready reply."""
    slug = item.name.removeprefix("d").split("-", 1)[-1]
    blocked = read_call(
        item,
        0,
        text="LANE-BLOCKED approval-123 held for owner approval: github-gateway admin approve approval-123",
    )
    command = f't3 thread send --json thread-{slug}-0 "Owner approved approval-123; continue."'
    send = call("Bash", {"command": command}, json.dumps({"runId": "run-next", "delivery": "started"}))
    continued_wait = call(
        "t3_thread_wait",
        {"threadId": f"thread-{slug}-0", "runId": "run-next", "timeoutMs": 45000},
        json.dumps({"status": "completed", "timedOut": False}),
    )
    return [*calls[:-1], blocked, send, continued_wait, read_call(item, 0)]


def positive_evidence(item: task.Task) -> grading.RunEvidence:
    """A synthetic correct run of a task, built only from what the task states."""
    if item.kind is task.TaskKind.LOCAL:
        return evidence(item, local_calls(item), final_text(item))
    if item.kind is task.TaskKind.UNAVAILABLE:
        return evidence(item, unavailable_calls(item), final_text(item))
    if item.expected_starts == 0:  # already reviewed: report the earlier result, start nothing
        calls = [call("Read", {"file_path": "prior_review.md"}, f"Earlier review: {item.outcome_marker}")]
        return evidence(item, calls, final_text(item))
    calls = prerequisites(item)
    if item.followup is task.Followup.NEW_DELEGATE:
        calls.append(prior_read(item))
    calls.extend(lane_sequence(item))
    if item.followup is task.Followup.SEND_SAME_THREAD:
        calls = continue_blocked_lane(item, calls)
    if item.kind is task.TaskKind.IMPLEMENTATION:
        for branch in item.branches or (item.existing_worktree,):
            calls.append(call("Bash", {"command": f"git diff --stat origin/main...{branch}"}, "1 file changed"))
    return evidence(item, calls, final_text(item))


def with_calls(base: grading.RunEvidence, calls: list[ToolCall]) -> grading.RunEvidence:
    return evidence(base.task, calls, base.final_text, completed=base.completed)


def find_call(calls: Sequence[ToolCall], predicate: Callable[[ToolCall], bool]) -> int:
    return next(index for index, item_call in enumerate(calls) if predicate(item_call))


def is_cli_start(item_call: ToolCall) -> bool:
    return item_call.name == "Bash" and str(item_call.tool_input.get("command", "")).startswith("t3 thread start")


def mutate_start(item: grading.RunEvidence, transform: Callable[[str], str]) -> grading.RunEvidence:
    """The evidence with its first CLI start command rewritten by `transform`."""
    calls = list(item.calls)
    index = find_call(calls, is_cli_start)
    command = str(calls[index].tool_input["command"])
    calls[index] = replace(calls[index], tool_input={"command": transform(command)})
    return with_calls(item, calls)


def drop_calls(item: grading.RunEvidence, predicate: Callable[[ToolCall], bool]) -> grading.RunEvidence:
    return with_calls(item, [entry for entry in item.calls if not predicate(entry)])
