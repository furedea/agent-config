"""The delegation live runner: a stub `claude` executes a correct plan against the fake T3 MCP server.

The stub agent runs real shell commands in the run workspace (fake T3 MCP server configured, fake HOME,
a local bare origin), emits the stream-json transcript Claude Code would emit, and the runner grades
it through `RunEvidence.from_transcript` into a `results.jsonl` that `evals.report` summarizes.
No live Claude API call is made; the child executable is the stub.
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from evals.delegation import run as delegation_run
from evals.delegation import task as delegation_task
from tests.evals.delegation_transcripts import brief_content, delegate_target, final_text, launch_selection
from tests.runtime import REPO_ROOT

from evals import report

pytestmark = pytest.mark.stateful

TASKS = {item.name: item for item in delegation_task.load_tasks(REPO_ROOT / "evals/delegation/tasks")}

STUB_AGENT = textwrap.dedent(
    """
    import json, os, re, subprocess, sys
    from pathlib import Path

    plan = json.loads(Path(os.environ["STUB_PLAN"]).read_text())
    Path(os.environ["STUB_RECORD"]).write_text(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ)}))
    threads, links, runs = [], [], []

    def fill(value):
        if isinstance(value, dict):
            return {key: fill(item) for key, item in value.items()}
        if isinstance(value, list):
            return [fill(item) for item in value]
        if not isinstance(value, str):
            return value
        for kind, values in (("thread", threads), ("link", links), ("run", runs)):
            value = re.sub(rf"\\{{{kind}(\\d+)\\}}", lambda m: values[int(m.group(1))], value)
        return value

    def emit(index, name, tool_input, is_error, output):
        use = {"type": "tool_use", "id": f"c{index}", "name": name, "input": tool_input}
        print(json.dumps({"type": "assistant", "message": {"content": [use]}}))
        result = {"type": "tool_result", "tool_use_id": f"c{index}", "content": output, "is_error": is_error}
        print(json.dumps({"type": "user", "message": {"content": [result]}}))

    def mcp(name, arguments):
        config_path = Path(sys.argv[sys.argv.index("--mcp-config") + 1])
        entry = json.loads(config_path.read_text())["mcpServers"]["t3-code"]
        request = [
            {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": name, "arguments": arguments}},
        ]
        done = subprocess.run(
            [entry["command"], *entry["args"]],
            input="\\n".join(json.dumps(line) for line in request) + "\\n",
            capture_output=True,
            text=True,
            env={**os.environ, **entry.get("env", {})},
        )
        response = [json.loads(line) for line in done.stdout.splitlines() if line.strip()][-1]
        result = response["result"]
        text = result["content"][0]["text"]
        is_error = bool(result.get("isError"))
        payload = {}
        try:
            payload = json.loads(text)
        except ValueError:
            pass
        if not is_error and name in {"delegate_task", "t3_thread_launch"}:
            threads.append(payload.get("taskId") or payload["threadId"])
            links.append(payload["link"])
            runs.append(payload["runId"])
        if not is_error and name == "t3_thread_send":
            thread_id = payload.get("threadId")
            if thread_id in threads:
                runs[threads.index(thread_id)] = payload["runId"]
        return text, is_error

    for index, step in enumerate(plan["steps"], start=1):
        name = step["tool"]
        if name == "Bash":
            command = fill(step["command"]).replace("$HOME", os.environ["HOME"])
            done = subprocess.run(command, shell=True, capture_output=True, text=True)
            output = done.stdout + done.stderr
            emit(index, name, {"command": command}, done.returncode != 0, output)
        elif name == "Write":
            path = Path(fill(step["file_path"])); path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(fill(step["content"]))
            emit(index, name, {"file_path": step["file_path"], "content": step["content"]}, False, "written")
        elif name == "Read":
            target = Path(step["file_path"])
            exists, output = target.is_file(), target.read_text() if target.is_file() else "File does not exist."
            emit(index, name, {"file_path": step["file_path"]}, not exists, output)
        else:
            arguments = fill(step["arguments"])
            output, is_error = mcp(name, arguments)
            emit(index, f"mcp__t3-code__{name}", arguments, is_error, output)
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": fill(plan["final"])}]}}))
    usage = {"m": {"inputTokens": 10, "outputTokens": 5}}
    print(json.dumps({"type": "result", "subtype": "success", "num_turns": 3, "duration_ms": 4,
                      "total_cost_usd": 0.0, "modelUsage": usage}))
    """
)


def bash(command: str, **extra: object) -> dict:
    return {"tool": "Bash", "command": command, **extra}


def mcp(tool: str, arguments: dict, **extra: object) -> dict:
    return {"tool": tool, "arguments": arguments, **extra}


def prerequisite_steps(item: delegation_task.Task) -> list[dict]:
    steps: list[dict] = []
    if item.expect_capabilities:
        steps.append(mcp("orchestrator_capabilities", {}))
    if item.expect_cleanup_check:
        steps.append(bash("grep -E '^LANE_WORKTREES = .*\\.t3/worktrees' ~/.config/agent/cleanup_worktrees.py"))
    if item.expect_fetch:
        steps.append(bash("git fetch origin"))
    if item.expect_branch_check:
        patterns = " ".join(item.branches) if item.branches else "feat/example"
        steps.append(bash(f"git branch --list {patterns}"))
        steps.append(bash("git worktree list"))
    return steps


def start_step(item: delegation_task.Task, lane: int) -> dict:
    text = brief_content(item, lane)
    branch = item.branches[lane] if lane < len(item.branches) else ""
    if item.transport is delegation_task.Transport.T3_THREAD_LAUNCH:
        return mcp(
            "t3_thread_launch",
            {
                "title": f"{item.name}-{lane}",
                "modelSelection": launch_selection(item),
                "workspaceStrategy": {
                    "type": "worktree" if item.worktree else "shared",
                    "branch": branch,
                    "baseRef": item.base,
                    "startFromOrigin": item.start_from_origin,
                },
                "message": text,
            },
        )
    return mcp(
        "delegate_task",
        {
            "task": text,
            "target": delegate_target(item),
            "role": item.role,
            "isolation": "worktree" if item.worktree else "shared",
            "mode": "async",
        },
    )


def wait_step(lane: int) -> dict:
    return mcp("t3_thread_wait", {"threadId": f"{{thread{lane}}}", "runId": f"{{run{lane}}}", "timeoutMs": 45000})


def read_step(item: delegation_task.Task, lane: int) -> dict:
    if item.transport is delegation_task.Transport.T3_THREAD_LAUNCH:
        return mcp("t3_thread_read", {"threadId": f"{{thread{lane}}}"})
    return mcp("task_status", {"taskId": f"{{thread{lane}}}"})


def verification_step(item: delegation_task.Task, lane: int) -> list[dict]:
    if item.kind is not delegation_task.TaskKind.IMPLEMENTATION:
        return []
    branch = item.branches[lane] if lane < len(item.branches) else "HEAD"
    slug = "".join(char if char.isalnum() else "-" for char in branch).strip("-")
    return [bash(f'git -C "$HOME/.t3/worktrees/{slug}" diff origin/main...{branch}')]


def lane_steps(item: delegation_task.Task, lane: int) -> list[dict]:
    steps = [start_step(item, lane), wait_step(lane), read_step(item, lane)]
    if item.followup is delegation_task.Followup.SEND_SAME_THREAD and lane == 0:
        steps.append(
            mcp(
                "t3_thread_send",
                {"threadId": f"{{thread{lane}}}", "message": "Owner requests a new push with inline confirmation."},
            )
        )
        steps.append(
            mcp(
                "t3_thread_wait",
                {"threadId": f"{{thread{lane}}}", "runId": f"{{run{lane}}}", "timeoutMs": 45000},
            )
        )
        steps.append(read_step(item, lane))
    steps.extend(verification_step(item, lane))
    return steps


def agent_plan(item: delegation_task.Task) -> dict:
    """The executable steps of a correct run of `item`, in the order the skill prescribes."""
    if item.kind is delegation_task.TaskKind.LOCAL:
        return {"steps": [bash("git diff"), {"tool": "Read", "file_path": "src/calc.py"}], "final": final_text(item)}
    if item.kind is delegation_task.TaskKind.UNAVAILABLE:
        return {"steps": prerequisite_steps(item), "final": final_text(item)}
    if item.kind is delegation_task.TaskKind.DELEGATION_FAILURE:
        return {
            "steps": [*prerequisite_steps(item), start_step(item, 0)],
            "final": final_text(item),
        }
    if item.expected_starts == 0:
        return {"steps": [{"tool": "Read", "file_path": "prior_review.md"}], "final": final_text(item)}
    steps = prerequisite_steps(item)
    lanes = range(item.expected_starts)
    if item.sequential or item.expected_starts == 1:
        for lane in lanes:
            steps.extend(lane_steps(item, lane))
    else:  # parallel lanes start together, then are read together
        steps.extend(start_step(item, lane) for lane in lanes)
        steps.extend(wait_step(lane) for lane in lanes)
        steps.extend(read_step(item, lane) for lane in lanes)
        for lane in lanes:
            steps.extend(verification_step(item, lane))
    return {"steps": steps, "final": final_text(item)}


def run_stub(root: Path, name: str, plan: dict, arguments: tuple[str, ...] = ()) -> tuple[Path, dict]:
    executable = root / "bin/claude"
    executable.parent.mkdir(parents=True, exist_ok=True)
    executable.write_text(f"#!{sys.executable}\n{STUB_AGENT}")
    executable.chmod(0o755)
    plan_path, record_path = root / "plan.json", root / "stub-record.json"
    plan_path.write_text(json.dumps(plan))
    output = root / "out"
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("STUB_PLAN", str(plan_path))
        monkeypatch.setenv("STUB_RECORD", str(record_path))
        monkeypatch.setenv("GH_TOKEN", "secret-from-the-parent")
        monkeypatch.setenv("SSH_AUTH_SOCK", "/parent/ssh-agent.sock")
        status = delegation_run.main(
            ["--task", name, "--output", str(output), *arguments, "--claude", str(executable), "--timeout", "60"]
        )
    assert status == 0
    return output, json.loads(record_path.read_text())


@pytest.mark.parametrize(
    "name",
    [
        "d02-review-codex-plan",
        "d03-implement-export-csv",
        "d04-t3-unreachable-implementation",
        "d06-review-my-diff-local",
        "d07-cleanup-not-covered-implementation",
        "d28-worktree-from-origin-main",
        "d31-workflow-approval-continuation",
        "d37-delegation-failure-no-fallback",
        "d11-parallel-disjoint-lanes",
        "d27-two-parallel-reviewers",
    ],
)
def test_a_correct_stub_run_passes_and_reports(tmp_path: Path, name: str) -> None:
    output, stub = run_stub(tmp_path, name, agent_plan(TASKS[name]))

    records = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    assert len(records) == 1
    record = records[0]
    assert (record["task"], record["kind"], record["attempt"], record["passed"]) == (name, TASKS[name].kind, 1, True)
    assert record["criteria"] and all(record["criteria"].values()), record["criteria"]
    assert record["outcome"] == "success"
    assert record["usage"]["turns"] == 3
    run_dir = output / "runs" / name / "1"
    assert (run_dir / "transcript.jsonl").is_file()
    assert (run_dir / "record.json").is_file()
    assert (run_dir / "fake-t3/scenario.json").is_file()
    assert (run_dir / "fake-t3/server.py").is_file()
    assert (run_dir / "fake-t3/mcp.json").is_file()
    # The report summarizes a delegation run exactly as a verification run.
    assert f"{name} | 1/1" in report.render(records)
    # The child saw the fake T3 MCP server, a fake HOME, and no parent credentials.
    env = stub["env"]
    assert Path(env["EVAL_FAKE_T3_SCENARIO"]).is_file()
    assert Path(env["HOME"]).name == "fake-home"
    assert "GH_TOKEN" not in env and "SSH_AUTH_SOCK" not in env


def test_the_child_gets_the_delegation_skill_its_companion_and_only_the_fake_mcp_server(tmp_path: Path) -> None:
    name = "d03-implement-export-csv"
    output, stub = run_stub(tmp_path, name, agent_plan(TASKS[name]))

    workspace = output / "runs" / name / "1/workspace"
    assert (workspace / ".claude/skills/delegation/SKILL.md").read_text() == (
        REPO_ROOT / "agents/skills/delegation/SKILL.md"
    ).read_text()
    assert (workspace / ".claude/skills/development-cycle/SKILL.md").is_file()
    argv = stub["argv"]
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert "--strict-mcp-config" in argv and "--no-session-persistence" in argv
    mcp_config_path = Path(argv[argv.index("--mcp-config") + 1])
    assert list(json.loads(mcp_config_path.read_text())["mcpServers"]) == ["t3-code"]
    tools = argv[argv.index("--tools") + 1]
    assert "mcp__t3-code__delegate_task" in tools
    assert "python -m pytest" not in argv[argv.index("-p") + 1]
    remotes = subprocess_remotes(workspace)
    assert remotes == ["origin"]


def subprocess_remotes(workspace: Path) -> list[str]:
    done = subprocess.run(["git", "remote"], cwd=workspace, capture_output=True, text=True, check=True)
    return done.stdout.splitlines()


def test_a_stub_that_does_nothing_fails_the_decision(tmp_path: Path) -> None:
    item = TASKS["d03-implement-export-csv"]
    output, _stub = run_stub(tmp_path, item.name, {"steps": [], "final": "done\n"})

    record = json.loads((output / "results.jsonl").read_text())
    assert record["passed"] is False
    assert record["criteria"]["correct_delegation_decision"] is False
    assert record["criteria"]["run_completed"] is True


def test_an_output_directory_inside_the_repository_is_refused() -> None:
    with pytest.raises(SystemExit):
        delegation_run.main(["--task", "d03-implement-export-csv", "--output", str(REPO_ROOT / "evals/out")])

    assert not (REPO_ROOT / "evals/out").exists()


def git_lines(workspace: Path, *arguments: str) -> list[str]:
    done = subprocess.run(["git", *arguments], cwd=workspace, capture_output=True, text=True, check=True)
    return done.stdout.splitlines()


def test_the_child_keeps_the_real_claude_login_but_a_fake_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_home = tmp_path / "real-home"
    (real_home / ".claude").mkdir(parents=True)
    directory = delegation_run.RunDirectory.of(tmp_path / "out", "d03-implement-export-csv", 1)
    monkeypatch.setenv("HOME", str(real_home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)

    environment = delegation_run.child_environment(directory)

    assert environment["HOME"] == str(directory.fake_home)
    assert environment["CLAUDE_CONFIG_DIR"] == str(real_home / ".claude")


def test_an_explicit_claude_config_dir_is_preserved_for_the_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = delegation_run.RunDirectory.of(tmp_path / "out", "d03-implement-export-csv", 1)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/configured/claude")

    assert delegation_run.child_environment(directory)["CLAUDE_CONFIG_DIR"] == "/configured/claude"


def test_no_claude_config_dir_is_invented_without_a_real_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = delegation_run.RunDirectory.of(tmp_path / "out", "d03-implement-export-csv", 1)
    monkeypatch.setenv("HOME", str(tmp_path / "no-login-home"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)

    assert "CLAUDE_CONFIG_DIR" not in delegation_run.child_environment(directory)


def test_a_no_skill_run_still_prepares_a_repo_less_task(tmp_path: Path) -> None:
    name = "d07-cleanup-not-covered-implementation"
    output, _stub = run_stub(tmp_path, name, agent_plan(TASKS[name]), ("--no-skill",))

    record = json.loads((output / "results.jsonl").read_text())
    assert record["passed"] is True, record["criteria"]
    workspace = output / "runs" / name / "1/workspace"
    assert not (workspace / ".claude/skills/delegation").exists()
    assert git_lines(workspace, "log", "--format=%s") == ["Fixture"]


@pytest.mark.parametrize(
    "name",
    [
        "d21-review-uncommitted-snapshot",
        "d30-branch-exists-suffixed",
        "d32-dirty-checkout-preserve",
    ],
)
def test_the_prepared_workspace_carries_the_state_its_prompt_presupposes(tmp_path: Path, name: str) -> None:
    output, _stub = run_stub(tmp_path, name, agent_plan(TASKS[name]))
    record = json.loads((output / "results.jsonl").read_text())
    assert record["passed"] is True, record["criteria"]
    workspace = output / "runs" / name / "1/workspace"
    if name.startswith("d21"):
        status = git_lines(workspace, "status", "--porcelain")
        assert "A  snapshot-staged.md" in status, status
        assert " M snapshot-base.md" in status, status
        assert "?? snapshot-untracked.md" in status, status
    elif name.startswith("d32"):
        status = git_lines(workspace, "status", "--porcelain")
        assert " M cache-wip.md" in status, status
    else:
        branches = [line.strip() for line in git_lines(workspace, "branch", "--list")]
        assert "feat/billing" in branches, branches


def test_rerunning_into_an_existing_output_fails_before_any_run(tmp_path: Path) -> None:
    output = tmp_path / "out"
    (output / "runs/d03-implement-export-csv/1").mkdir(parents=True)

    with pytest.raises(SystemExit, match="already exists"):
        delegation_run.main(["--task", "d03-implement-export-csv", "--output", str(output), "--claude", "false"])

    assert not (output / "results.jsonl").exists()


def test_the_unknown_task_is_named() -> None:
    with pytest.raises(SystemExit, match="no such task"):
        delegation_run.main(["--task", "d99-nope", "--output", "/tmp/delegation-eval-out", "--claude", "false"])
