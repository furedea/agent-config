"""The PostToolUse hook records the workspace files after each tool call, so grading sees edits made by any tool."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT

# Each test runs the hook as its own process.
pytestmark = pytest.mark.stateful

HOOK = REPO_ROOT / "evals/snapshot_hook.py"


def run_hook(workspace: Path, log: Path, tool_use_id: str) -> subprocess.CompletedProcess[str]:
    env = {"EVAL_WORKSPACE": str(workspace), "EVAL_SNAPSHOT_LOG": str(log)}
    payload = json.dumps({"hook_event_name": "PostToolUse", "tool_use_id": tool_use_id, "cwd": "/elsewhere"})
    return subprocess.run(
        [sys.executable, "-I", str(HOOK)],
        input=payload,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_each_call_appends_the_content_hash_of_every_workspace_file(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    write(workspace / "src/money.py", "A = 1\n")
    write(workspace / "tests/test_money.py", "def test_a(): ...\n")
    log = tmp_path / "snapshots.jsonl"

    run_hook(workspace, log, "toolu_1")
    write(workspace / "src/money.py", "A = 2\n")
    result = run_hook(workspace, log, "toolu_2")

    assert result.returncode == 0
    records = [json.loads(line) for line in log.read_text().splitlines()]
    assert [record["tool_use_id"] for record in records] == ["toolu_1", "toolu_2"]
    assert records[1]["files"] == {
        "src/money.py": hashlib.sha256(b"A = 2\n").hexdigest(),
        "tests/test_money.py": hashlib.sha256(b"def test_a(): ...\n").hexdigest(),
    }
    assert records[0]["files"]["src/money.py"] != records[1]["files"]["src/money.py"]


def test_version_control_skill_and_cache_directories_are_not_recorded(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    write(workspace / "src/money.py", "A = 1\n")
    for ignored in (
        ".git/HEAD",
        ".claude/skills/verification/SKILL.md",
        "src/__pycache__/money.pyc",
        ".pytest_cache/x",
    ):
        write(workspace / ignored, "x")
    log = tmp_path / "snapshots.jsonl"

    run_hook(workspace, log, "toolu_1")

    assert list(json.loads(log.read_text())["files"]) == ["src/money.py"]


def test_a_dangling_symlink_is_skipped_rather_than_failing_the_snapshot(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    write(workspace / "src/money.py", "A = 1\n")
    (workspace / "src/gone.py").symlink_to(workspace / "src/missing.py")
    log = tmp_path / "snapshots.jsonl"

    result = run_hook(workspace, log, "toolu_1")

    assert result.returncode == 0
    assert list(json.loads(log.read_text())["files"]) == ["src/money.py"]
