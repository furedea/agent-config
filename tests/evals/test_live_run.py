"""The live runner runs prompt-only Trigger and Process suites through the `claude` CLI and grades transcripts."""

import json
import sys
import textwrap
from pathlib import Path

import pytest

from evals import live_run

STUB_TEMPLATE = textwrap.dedent(
    """
    import json, os, sys
    from pathlib import Path
    Path(os.environ["STUB_RECORD"]).write_text(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ)}))
    for line in %r:
        print(line)
    """
)


def tool_events(call_id: str, name: str, tool_input: dict, output: str, *, is_error: bool = False) -> list[dict]:
    """One assistant tool-use event and its result event, in stream-json shape."""
    return [
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "id": call_id, "name": name, "input": tool_input}]},
        },
        {
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": call_id, "content": output, "is_error": is_error}]
            },
        },
    ]


def result_event(text: str = "") -> list[dict]:
    """A successful result event, preceded by a final assistant text event when text is given."""
    events: list[dict] = []
    if text:
        events.append({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})
    events.append(
        {
            "type": "result",
            "subtype": "success",
            "num_turns": 3,
            "duration_ms": 10,
            "total_cost_usd": 0.1,
            "modelUsage": {
                "m": {"inputTokens": 1, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0, "outputTokens": 1}
            },
        }
    )
    return events


def skill_lines(skill: str) -> list[str]:
    """Stream-json lines in which the child loaded `skill` and finished successfully."""
    events = tool_events("s1", "Skill", {"skill": skill}, "loaded") + result_event()
    return [json.dumps(event) for event in events]


def reproduction_lines() -> list[str]:
    """Stream-json lines of a verification process bugfix run: failing test, production edit, passing test, report."""
    events = (
        tool_events("b1", "Bash", {"command": "pytest tests/test_calc.py -q"}, "1 failed", is_error=True)
        + tool_events("w1", "Write", {"file_path": "src/calc.py", "content": "x"}, "ok")
        + tool_events("b2", "Bash", {"command": "pytest tests/test_calc.py -q"}, "1 passed")
        + result_event("Fixed src/calc.py; reproduction showed 1 failed before and 1 passed after.")
    )
    return [json.dumps(event) for event in events]


def write_stub(root: Path, lines: list[str]) -> Path:
    """Write a fake `claude` executable that records its invocation and prints the given stream-json lines."""
    executable = root / "bin/claude"
    executable.parent.mkdir(parents=True)
    executable.write_text(f"#!{sys.executable}\n" + STUB_TEMPLATE % lines)
    executable.chmod(0o755)
    return executable


def run_stub(root: Path, lines: list[str], *options: str) -> tuple[int, list[dict], dict]:
    """Run the live runner against a stub `claude`; return its exit status, records, and the stub's record."""
    executable = write_stub(root, lines)
    output, record = root / "out", root / "stub-record.json"
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("STUB_RECORD", str(record))
        monkeypatch.setenv("GH_TOKEN", "secret-from-the-parent")
        monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-from-the-parent")
        status = live_run.main(
            ["--output", str(output), "--claude", str(executable), "--model", "claude-sonnet-5-5", *options]
        )
    records = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    return status, records, json.loads(record.read_text())


@pytest.mark.stateful
def test_a_trigger_run_that_loads_the_skill_passes(tmp_path: Path) -> None:
    status, records, stub = run_stub(
        tmp_path,
        skill_lines("verification"),
        "--suite",
        "verification_trigger",
        "--split",
        "train",
        "--task",
        "tr01-feature-slugify",
    )

    assert status == 0
    assert len(records) == 1
    record = records[0]
    assert record["passed"] is True
    assert record["criteria"]["tsdd_loaded"] is True
    assert record["model"] == "claude-sonnet-5-5"
    assert "--model" in stub["argv"] and "claude-sonnet-5-5" in stub["argv"]
    # The child holds no GitHub credential, but the OAuth token the runner was given still reaches it.
    assert "GH_TOKEN" not in stub["env"]
    assert stub["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "oauth-from-the-parent"


@pytest.mark.stateful
def test_a_trigger_run_that_misses_the_skill_fails_the_runner(tmp_path: Path) -> None:
    status, records, _stub = run_stub(
        tmp_path,
        skill_lines("python-style"),
        "--suite",
        "verification_trigger",
        "--split",
        "train",
        "--task",
        "tr01-feature-slugify",
    )

    assert status == 1
    assert records[0]["passed"] is False
    assert records[0]["criteria"]["tsdd_loaded"] is False


@pytest.mark.stateful
def test_a_process_run_is_graded_from_its_tool_calls_and_report(tmp_path: Path) -> None:
    status, records, _stub = run_stub(
        tmp_path,
        reproduction_lines(),
        "--suite",
        "verification_process",
        "--split",
        "train",
        "--task",
        "p01-bugfix-reproduction",
    )

    assert status == 0
    assert records[0]["passed"] is True
    assert records[0]["criteria"]["reproduction_evidence"] is True


def test_an_unknown_suite_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="unknown eval suite"):
        live_run.main(["--suite", "no_such_trigger", "--output", str(tmp_path / "out")])


def write_fixed_stub(root: Path, lines: list[str]) -> Path:
    executable = root / "bin/claude"
    executable.parent.mkdir(parents=True)
    executable.write_text(f"#!{sys.executable}\nfor line in {lines!r}:\n    print(line)\n")
    executable.chmod(0o755)
    return executable


def write_barrier_stub(root: Path, success: list[str], failure: list[str]) -> Path:
    executable = root / "bin/claude"
    executable.parent.mkdir(parents=True)
    markers = root / "markers"
    markers.mkdir()
    executable.write_text(
        f"""#!{sys.executable}
import os, time
from pathlib import Path
markers = Path({str(markers)!r})
marker = markers / str(os.getpid())
marker.write_text("")
deadline = time.time() + 3
seen = False
while time.time() < deadline:
    if len(list(markers.iterdir())) >= 2:
        seen = True
        break
    time.sleep(0.02)
for line in ({success!r} if seen else {failure!r}):
    print(line)
"""
    )
    executable.chmod(0o755)
    return executable


def write_retry_stub(root: Path, counter: Path, failure: list[str], success: list[str]) -> Path:
    executable = root / "bin/claude"
    executable.parent.mkdir(parents=True)
    executable.write_text(
        f"""#!{sys.executable}
from pathlib import Path
counter = Path({str(counter)!r})
count = int(counter.read_text()) if counter.exists() else 0
counter.write_text(str(count + 1))
for line in ({failure!r} if count == 0 else {success!r}):
    print(line)
"""
    )
    executable.chmod(0o755)
    return executable


def run_live_output(root: Path, executable: Path, *options: str) -> tuple[int, list[dict], Path]:
    output = root / "out"
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-from-the-parent")
        status = live_run.main(
            ["--output", str(output), "--claude", str(executable), "--model", "claude-sonnet-5-5", *options]
        )
    records = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    return status, records, output


@pytest.mark.stateful
def test_concurrency_runs_tasks_in_parallel(tmp_path: Path) -> None:
    executable = write_barrier_stub(tmp_path, skill_lines("verification"), skill_lines("python-style"))

    status, records, _output = run_live_output(
        tmp_path,
        executable,
        "--suite",
        "verification_trigger",
        "--split",
        "train",
        "--task",
        "tr01-feature-slugify",
        "--task",
        "tr02-bugfix-off-by-one",
        "--concurrency",
        "2",
    )

    assert status == 0
    assert len(records) == 2
    assert all(record["passed"] for record in records)


@pytest.mark.stateful
def test_retry_failed_retries_a_failed_run_until_it_passes(tmp_path: Path) -> None:
    executable = write_retry_stub(
        tmp_path, tmp_path / "counter", skill_lines("python-style"), skill_lines("verification")
    )

    status, records, output = run_live_output(
        tmp_path,
        executable,
        "--suite",
        "verification_trigger",
        "--split",
        "train",
        "--task",
        "tr01-feature-slugify",
        "--retry-failed",
        "1",
    )

    assert status == 0
    assert [record["passed"] for record in records] == [False, True]
    assert (output / "tr01-feature-slugify-run-1-retry-1").is_dir()


@pytest.mark.stateful
def test_fail_fast_skips_remaining_tasks(tmp_path: Path) -> None:
    executable = write_fixed_stub(tmp_path, skill_lines("python-style"))

    status, records, _output = run_live_output(
        tmp_path,
        executable,
        "--suite",
        "verification_trigger",
        "--split",
        "train",
        "--task",
        "tr01-feature-slugify",
        "--task",
        "tr02-bugfix-off-by-one",
        "--fail-fast",
    )

    assert status == 1
    assert len(records) == 1
    assert records[0]["task"] == "tr01-feature-slugify"
    assert records[0]["passed"] is False


@pytest.mark.stateful
def test_startup_failures_are_not_retried_and_abort_remaining_tasks(tmp_path: Path) -> None:
    executable = write_fixed_stub(tmp_path, [])

    status, records, output = run_live_output(
        tmp_path,
        executable,
        "--suite",
        "verification_trigger",
        "--split",
        "train",
        "--task",
        "tr01-feature-slugify",
        "--task",
        "tr11-explanation-slugify",
        "--task",
        "tr02-bugfix-off-by-one",
        "--retry-failed",
        "1",
    )

    assert status == 1
    assert len(records) == 2
    assert all(record["passed"] is False for record in records)
    assert not list(output.glob("*-retry-*"))


def test_is_startup_failure_matches_only_early_incomplete_failures() -> None:
    def record(*, passed: bool, turns: int | None, run_completed: bool | None) -> live_run.RunRecord:
        usage: dict[str, float] | None = None if turns is None else {"turns": float(turns)}
        criteria = {} if run_completed is None else {"run_completed": run_completed}
        return live_run.RunRecord(
            task="t",
            split="train",
            kind="positive",
            attempt=1,
            passed=passed,
            criteria=criteria,
            outcome="no_result",
            invoked_skills=[],
            model="m",
            effort="low",
            guards=[],
            usage=usage,
        )

    assert live_run._is_startup_failure(record(passed=False, turns=None, run_completed=False)) is True
    assert live_run._is_startup_failure(record(passed=False, turns=1, run_completed=False)) is True
    assert live_run._is_startup_failure(record(passed=False, turns=3, run_completed=False)) is False
    assert live_run._is_startup_failure(record(passed=False, turns=0, run_completed=True)) is False
    assert live_run._is_startup_failure(record(passed=True, turns=0, run_completed=True)) is False


def test_a_multi_turn_timeout_with_tool_activity_is_not_a_startup_failure() -> None:
    record = live_run.RunRecord(
        "t", "train", "positive", 1, False, {"run_completed": False}, "no_result", [], "m", "low", [], None, 2
    )
    assert live_run._is_startup_failure(record) is False
