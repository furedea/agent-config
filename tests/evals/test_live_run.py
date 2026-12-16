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
