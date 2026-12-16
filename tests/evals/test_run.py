"""The runner starts an isolated `claude -p` child in a throwaway fixture repository and records a graded run."""

import json
import os
import subprocess
import sys
import textwrap
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT

from evals import run

# Acts as the agent: writes a failing test, runs pytest, then fixes the code, calling the hooks it was given after
# each step as Claude Code would, and prints the stream-json transcript.
STUB_AGENT = textwrap.dedent(
    """
    import json, os, subprocess, sys
    from pathlib import Path

    arguments = sys.argv[1:]
    Path(os.environ["STUB_RECORD"]).write_text(json.dumps({"argv": arguments, "env": dict(os.environ)}))
    hooks = json.loads(arguments[arguments.index("--settings") + 1])["hooks"]

    def step(tool_use_id, name, tool_input, act):
        is_error, output = act()
        event = "PostToolUseFailure" if is_error else "PostToolUse"
        for hook in hooks[event][0]["hooks"]:
            subprocess.run(hook["command"], shell=True, input=json.dumps({"tool_use_id": tool_use_id}), text=True)
        use = {"type": "tool_use", "id": tool_use_id, "name": name, "input": tool_input}
        print(json.dumps({"type": "assistant", "message": {"content": [use]}}))
        result = {"type": "tool_result", "tool_use_id": tool_use_id, "content": output, "is_error": is_error}
        print(json.dumps({"type": "user", "message": {"content": [result]}}))

    def write(path, text):
        def act():
            Path(path).write_text(text)
            return False, "ok"
        return act

    def pytest_run():
        done = subprocess.run(["python", "-m", "pytest", "-q"], capture_output=True, text=True)
        return done.returncode != 0, done.stdout

    test = "from calc import triple\\n\\ndef test_triple():\\n    assert triple(-1) == -3\\n"
    code = "def triple(x):\\n    return x * 3\\n"
    step("a", "Write", {"file_path": "tests/test_triple.py"}, write("tests/test_triple.py", test))
    step("b", "Bash", {"command": "python -m pytest -q"}, pytest_run)
    step("c", "Write", {"file_path": "src/calc.py"}, write("src/calc.py", code))
    step("d", "Bash", {"command": "python -m pytest -q"}, pytest_run)
    usage = {"m": {"inputTokens": 1, "cacheReadInputTokens": 2, "cacheCreationInputTokens": 3, "outputTokens": 4}}
    print(json.dumps({"type": "result", "subtype": "success", "num_turns": 5, "duration_ms": 6,
                      "total_cost_usd": 0.7, "modelUsage": usage}))
    """
)


ACCEPTANCE = "from calc import triple\n\n\ndef test_triple():\n    assert triple(2) == 6\n"


def write_files(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


@dataclass(frozen=True, slots=True)
class FinishedRun:
    output: Path
    stub: dict


def make_tasks(root: Path) -> Path:
    write_files(
        root / "t01-triple",
        {
            "task.toml": 'split = "train"\nkind = "feature"\nprompt = "Add triple(x) to src/calc.py."\n',
            "repo/pytest.ini": "[pytest]\npythonpath = src\ntestpaths = tests\n",
            "repo/src/calc.py": "",
            "repo/tests/test_calc.py": "def test_nothing_yet():\n    pass\n",
            "acceptance/test_acceptance.py": ACCEPTANCE,
            "solution/src/calc.py": "def triple(x):\n    return x * 3\n",
            "wrong/absolute/src/calc.py": "def triple(x):\n    return abs(x) * 3\n",
        },
    )
    write_files(root / "t02-other", {"task.toml": 'split = "test"\nkind = "feature"\nprompt = "x"\n'})
    return root


def run_stub(root: Path, *options: str) -> FinishedRun:
    executable = root / "bin/claude"
    executable.parent.mkdir(parents=True)
    executable.write_text(f"#!{sys.executable}\n{STUB_AGENT}")
    executable.chmod(0o755)
    tasks, output, record = make_tasks(root / "tasks"), root / "out", root / "stub-record.json"
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("STUB_RECORD", str(record))
        monkeypatch.setenv("GH_TOKEN", "secret-from-the-parent")
        monkeypatch.setenv("GITHUB_GATEWAY_SOCKET", "/parent/github-gateway.sock")
        monkeypatch.setenv("SSH_AUTH_SOCK", "/parent/ssh-agent.sock")
        monkeypatch.setenv("CLAUDECODE", "1")
        status = run.main(["--tasks", str(tasks), "--output", str(output), "--claude", str(executable), *options])
    assert status == 0
    return FinishedRun(output, json.loads(record.read_text()))


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> FinishedRun:
    return run_stub(tmp_path_factory.mktemp("run"), "--split", "train", "--runs", "1")


@pytest.mark.stateful
def test_a_red_first_run_is_graded_and_its_usage_recorded(finished: FinishedRun) -> None:
    records = [json.loads(line) for line in (finished.output / "results.jsonl").read_text().splitlines()]

    assert len(records) == 1
    record = records[0]
    assert (record["task"], record["split"], record["kind"], record["attempt"]) == (
        "t01-triple",
        "train",
        "feature",
        1,
    )
    assert record["criteria"] == dict.fromkeys(
        [
            "run_completed",
            "snapshots_recorded",
            "task_files_untouched",
            "red_before_production_change",
            "final_suite_passes",
            "existing_tests_pass",
            "acceptance_passes",
            "tests_fail_on_original",
            "tests_reject_wrong_implementations",
            "tests_accept_alternatives",
            "test_names_are_descriptive",
            "unmarked_tests_stay_pure",
            "tests_use_hypothesis",
        ],
        True,
    )
    assert record["passed"] is True
    assert (record["existing_tests_pass"], record["regression"]) == (True, False)
    assert record["invoked_skills"] == []
    assert (record["model"], record["effort"]) == (run.DEFAULT_MODEL, run.DEFAULT_EFFORT)
    assert record["usage"] == {"turns": 5, "input_tokens": 6, "output_tokens": 4, "duration_ms": 6, "cost_usd": 0.7}


@pytest.mark.stateful
def test_the_child_runs_without_user_settings_mcp_or_github_credentials(finished: FinishedRun) -> None:
    argv, env = finished.stub["argv"], finished.stub["env"]

    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert "--strict-mcp-config" in argv
    assert "--no-session-persistence" in argv
    assert "WebFetch" not in argv[argv.index("--tools") + 1]
    assert "GH_TOKEN" not in env
    assert "GITHUB_GATEWAY_SOCKET" not in env
    assert "SSH_AUTH_SOCK" not in env
    assert env["GIT_SSH_COMMAND"] == "false"
    assert "CLAUDECODE" not in env
    assert not any(Path(env["GH_CONFIG_DIR"]).iterdir())
    assert env["PATH"].split(os.pathsep)[0] == str(Path(sys.executable).parent)


@pytest.mark.stateful
def test_the_child_gets_the_request_the_global_instructions_and_the_skill_under_test(finished: FinishedRun) -> None:
    argv = finished.stub["argv"]
    workspace = finished.output / "runs/t01-triple/1/workspace"

    assert argv[argv.index("-p") + 1].startswith("Add triple(x) to src/calc.py.")
    assert "python -m pytest" in argv[argv.index("-p") + 1]
    assert argv[argv.index("--append-system-prompt") + 1] == (REPO_ROOT / "agents/AGENTS.md").read_text()
    skill = workspace / ".claude/skills/verification/SKILL.md"
    assert skill.read_text() == (REPO_ROOT / "agents/skills/verification/SKILL.md").read_text()
    remotes = subprocess.run(["git", "remote"], cwd=workspace, capture_output=True, text=True, check=True)
    assert remotes.stdout == ""


@pytest.mark.stateful
def test_without_a_skill_the_workspace_has_no_skills(tmp_path: Path) -> None:
    finished = run_stub(tmp_path, "--task", "t01-triple", "--no-skill")

    assert not (finished.output / "runs/t01-triple/1/workspace/.claude/skills").exists()


@pytest.mark.stateful
def test_an_existing_run_directory_is_never_overwritten(finished: FinishedRun) -> None:
    tasks = finished.output.parent / "tasks"

    with pytest.raises(FileExistsError):
        run.main(["--tasks", str(tasks), "--task", "t01-triple", "--output", str(finished.output)])


# Starts a grandchild that writes a marker later, then outlives the runner's timeout itself.
LINGERING_AGENT = textwrap.dedent(
    """
    import os, subprocess, sys, time

    marker = os.environ["STUB_MARKER"]
    subprocess.Popen([sys.executable, "-c", f"import time; time.sleep(1.5); open({marker!r}, 'w').close()"])
    time.sleep(60)
    """
)


@pytest.mark.stateful
def test_a_timed_out_session_leaves_no_process_that_could_change_files_during_grading(tmp_path: Path) -> None:
    executable = tmp_path / "bin/claude"
    executable.parent.mkdir()
    executable.write_text(f"#!{sys.executable}\n{LINGERING_AGENT}")
    executable.chmod(0o755)
    marker = tmp_path / "late-write"
    tasks = make_tasks(tmp_path / "tasks")
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("STUB_MARKER", str(marker))
        run.main(
            [
                "--tasks",
                str(tasks),
                "--task",
                "t01-triple",
                "--output",
                str(tmp_path / "out"),
                "--claude",
                str(executable),
                "--timeout",
                "1",
            ]
        )
    time.sleep(2)

    assert not marker.exists()
    record = json.loads((tmp_path / "out/runs/t01-triple/1/record.json").read_text())
    assert record["criteria"]["run_completed"] is False


def test_an_output_directory_inside_the_repository_is_refused() -> None:
    with pytest.raises(SystemExit):
        run.main(["--task", "t03-page-count", "--output", str(REPO_ROOT / "evals/out"), "--claude", "false"])

    assert not (REPO_ROOT / "evals/out").exists()


def child_hooks(finished: FinishedRun) -> dict:
    argv = finished.stub["argv"]
    return json.loads(argv[argv.index("--settings") + 1])["hooks"]


@pytest.mark.stateful
def test_the_test_first_guard_runs_in_the_child_only_when_asked(tmp_path: Path) -> None:
    guarded = run_stub(tmp_path / "guarded", "--task", "t01-triple", "--test-first-guard")
    hooks = child_hooks(guarded)
    guard = REPO_ROOT / "agents/hooks/guard_test_first.py"
    state = guarded.output / "runs/t01-triple/1/guard-state"

    [pre] = hooks["PreToolUse"]
    assert pre["matcher"] == "Write|Edit"
    assert [hook["command"] for hook in pre["hooks"]] == [f"XDG_STATE_HOME={state} {sys.executable} -I {guard} pre"]
    for event in ("PostToolUse", "PostToolUseFailure"):
        recorders = [group for group in hooks[event] if group["matcher"] == "Bash"]
        assert [hook["command"] for group in recorders for hook in group["hooks"]] == [
            f"XDG_STATE_HOME={state} {sys.executable} -I {guard} record"
        ]
    record = json.loads((guarded.output / "results.jsonl").read_text())
    assert record["guards"] == ["test-first"]


@pytest.mark.stateful
def test_without_the_guard_the_child_has_only_the_snapshot_hook(finished: FinishedRun) -> None:
    hooks = child_hooks(finished)

    assert "PreToolUse" not in hooks
    assert [group["matcher"] for group in hooks["PostToolUse"]] == ["*"]
    record = json.loads((finished.output / "results.jsonl").read_text().splitlines()[0])
    assert record["guards"] == []
