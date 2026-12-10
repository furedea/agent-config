"""PostToolUse and Stop record how long they made the agent wait, against their budgets (ADR-0040)."""

import io
import json
import os
from pathlib import Path

import pytest
import session_store
from pytest_mock import MockerFixture
from tests.runtime import load_script_module

audit = load_script_module("agents/hooks/audit_log.py", "audit_log")
budget = load_script_module("agents/hooks/lib/feedback_budget.py", "feedback_budget")
lint_format = load_script_module("agents/hooks/lint_format.py", "lint_format")
gate = load_script_module("agents/hooks/lib/session_gate.py", "session_gate")
hook_adapter = load_script_module("agents/codex/hooks/hook_adapter.py", "codex_hook_adapter")


def timed_rows() -> list[dict]:
    root = Path(os.environ["XDG_STATE_HOME"]) / "agent-harness/audit"
    rows = [json.loads(line) for path in root.glob("*/*/*.jsonl") for line in path.read_text().splitlines()]
    return [row for row in rows if row["event"] == "Timed"]


@pytest.mark.parametrize(
    ("timing", "over"),
    [
        (budget.Timing.post_tool_use(2.0, files=1), False),
        (budget.Timing.post_tool_use(2.1, files=1), True),
        (budget.Timing.post_tool_use(3.9, files=2), False),
        (budget.Timing.stop(60.0), False),
        (budget.Timing.stop(60.5), True),
    ],
)
def test_budget_is_two_seconds_per_edited_file_and_sixty_seconds_per_stop(timing: budget.Timing, over: bool) -> None:
    assert timing.over_budget is over


def test_timing_row_names_the_layer_its_seconds_and_budget_without_session_content(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    payload = {"session_id": "session-one", "cwd": str(project), "tool_input": {"command": "token=secret-value"}}
    audit.timed(budget.Timing.stop(75.25), payload, "codex")
    [row] = timed_rows()
    assert row["layer"] == "stop"
    assert row["seconds"] == 75.25
    assert row["budget_seconds"] == 60.0
    assert row["status"] == "over_budget"
    assert row["provider"] == "codex"
    assert row["session"] != "session-one"
    assert "secret-value" not in json.dumps(row)


def write_payload(path: Path) -> dict:
    return {
        "session_id": "session-one",
        "cwd": str(path.parent),
        "tool_name": "Write",
        "tool_input": {"file_path": str(path)},
    }


def test_lint_hook_records_its_duration_for_an_edited_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "project/source.py"
    source.parent.mkdir()
    source.write_text("x = 1\n")
    mocker.patch.object(lint_format, "check_file", autospec=True, return_value=())
    monkeypatch.setattr(lint_format.sys, "stdin", io.StringIO(json.dumps(write_payload(source))))
    assert lint_format.main([]) == 0
    [row] = timed_rows()
    assert row["layer"] == "post_tool_use"
    assert row["budget_seconds"] == 2.0
    assert row["status"] == "within_budget"
    assert capsys.readouterr().out == ""


def test_lint_hook_records_nothing_when_no_edited_file_has_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "project/data.bin"
    data.parent.mkdir()
    data.touch()
    monkeypatch.setattr(lint_format.sys, "stdin", io.StringIO(json.dumps(write_payload(data))))
    assert lint_format.main([]) == 0
    assert timed_rows() == []


def test_adapter_lint_budget_grows_with_the_patched_files_under_its_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    (project / "one.py").touch()
    (project / "two.sh").touch()
    mocker.patch.object(lint_format, "check_file", autospec=True, return_value=())
    patch = "*** Update File: one.py\n*** Update File: two.sh"
    assert hook_adapter.ADAPTER.lint({"session_id": "session-one", "tool_input": {"command": patch}}) == 0
    [row] = timed_rows()
    assert row["provider"] == "codex"
    assert row["budget_seconds"] == 4.0


@pytest.mark.stateful
def test_stop_that_runs_checks_records_its_duration_and_a_reuse_records_none(
    verification_record: session_store.SessionRecord,
) -> None:
    (verification_record.root / "source.py").write_text("task edit")
    gate.gate(verification_record)
    [row] = timed_rows()
    assert row["layer"] == "stop"
    assert row["provider"] == "codex"
    assert row["budget_seconds"] == 60.0
    assert "reused" in gate.gate(verification_record)["systemMessage"]
    assert len(timed_rows()) == 1
