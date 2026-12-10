import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT, load_script_module

sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
gate = load_script_module("agents/hooks/lib/session_gate.py", "session_gate")
import check_execution
import session_store


@pytest.fixture
def record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> session_store.SessionRecord:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "repo"
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    (root / "pyproject.toml").write_text("")
    (root / "source.py").write_text("preexisting edit")
    (root / "tests").mkdir()
    (root / "tests/test_source.py").write_text("def test_source(): pass")
    binary = tmp_path / "bin"
    binary.mkdir()
    runner = binary / "uv"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, sys\n"
        "with pathlib.Path(os.environ['TEST_CALLS']).open('a') as stream:\n"
        "    stream.write(json.dumps({'cwd': str(pathlib.Path.cwd()), 'argv': sys.argv[1:]}) + '\\n')\n"
        "mode = os.environ.get('TEST_OUTCOME', 'passed')\n"
        "if mode == 'mutate': pathlib.Path('source.py').write_text('changed while testing')\n"
        "print('1 failed' if mode == 'failed' else '1 passed in 0.01s')\n"
        "sys.exit(1 if mode == 'failed' else 0)\n"
    )
    runner.chmod(0o755)
    monkeypatch.setenv("PATH", f"{binary}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("TEST_CALLS", str(tmp_path / "calls"))
    return session_store.register(root, "codex", "session")


def calls() -> list[dict]:
    path = Path(os.environ["TEST_CALLS"])
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@pytest.mark.stateful
def test_read_only_stop_does_not_test_preexisting_branch_changes(record: session_store.SessionRecord) -> None:
    assert "no changes" in gate.gate(record)["systemMessage"]
    assert calls() == []


@pytest.mark.stateful
def test_first_stop_after_edit_tests_registered_worktree_and_reuses_success(
    record: session_store.SessionRecord,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (record.root / "source.py").write_text("task edit")
    monkeypatch.chdir(tmp_path)
    assert "passed" in gate.gate(record)["systemMessage"]
    assert "reused" in gate.gate(record)["systemMessage"]
    assert len(calls()) == 1
    assert calls()[0]["cwd"] == str(record.root)
    assert calls()[0]["argv"][-1] == "tests/test_source.py"


@pytest.mark.stateful
def test_unchanged_failure_remains_unresolved_without_rerun_or_stop_loop(
    record: session_store.SessionRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (record.root / "source.py").write_text("task edit")
    monkeypatch.setenv("TEST_OUTCOME", "failed")
    first = gate.gate(record)
    assert first["decision"] == "block"
    assert "failed" in first["reason"]
    repeated = gate.gate(record)
    assert "decision" not in repeated
    assert "unresolved" in repeated["systemMessage"]
    assert len(calls()) == 1
    assert next(iter(record.results()["checks"].values()))["status"] == "failed"


@pytest.mark.stateful
@pytest.mark.parametrize("source", ["startup", "resume", "compact"])
def test_session_start_reuses_failed_evidence_without_resetting_baseline(
    record: session_store.SessionRecord, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    (record.root / "source.py").write_text("task edit")
    monkeypatch.setenv("TEST_OUTCOME", "failed")
    assert gate.gate(record)["decision"] == "block"
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(REPO_ROOT / "agents/hooks/verification_session.py"),
            "codex",
            "session-start",
        ],
        input=json.dumps({"cwd": str(record.root), "session_id": "session", "source": source}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    context = json.loads(result.stdout)["hookSpecificOutput"]
    assert context["additionalContext"] == f"Verification record: {record.directory}"
    assert "unresolved" in gate.gate(record)["systemMessage"]
    assert len(calls()) == 1


@pytest.mark.stateful
def test_edit_after_failure_is_rechecked_and_recovery_replaces_failure(
    record: session_store.SessionRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (record.root / "source.py").write_text("bad edit")
    monkeypatch.setenv("TEST_OUTCOME", "failed")
    gate.gate(record)
    monkeypatch.setenv("TEST_OUTCOME", "passed")
    (record.root / "source.py").write_text("fixed")
    assert "passed" in gate.gate(record)["systemMessage"]
    assert len(calls()) == 2
    assert {value["status"] for value in record.results()["checks"].values()} == {"passed"}


@pytest.mark.stateful
def test_forced_retry_can_resolve_unchanged_external_failure(
    record: session_store.SessionRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (record.root / "source.py").write_text("task edit")
    monkeypatch.setenv("TEST_OUTCOME", "failed")
    gate.gate(record)
    monkeypatch.setenv("TEST_OUTCOME", "passed")
    assert "passed" in gate.gate(record, force=True)["systemMessage"]
    assert len(calls()) == 2


@pytest.mark.stateful
def test_changes_during_tests_cannot_be_saved_as_current_success(
    record: session_store.SessionRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (record.root / "source.py").write_text("task edit")
    monkeypatch.setenv("TEST_OUTCOME", "mutate")
    result = gate.gate(record)
    assert result["decision"] == "block"
    assert "changed during" in result["reason"]
    assert not record.results()["checks"]


@pytest.mark.stateful
def test_expired_resume_runs_tests_even_without_a_new_edit(record: session_store.SessionRecord) -> None:
    record.save_results({"checks": {}, "revalidate_all": True})
    assert "passed" in gate.gate(record)["systemMessage"]
    assert calls()


@pytest.mark.stateful
def test_timeout_remains_unresolved_without_repeating_the_same_wait(
    record: session_store.SessionRecord,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    binary = tmp_path / "bin/uv"
    binary.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(30)\n")
    monkeypatch.setenv("RUN_RELATED_TESTS_TIMEOUT_SECONDS", "0.1")
    (record.root / "source.py").write_text("task edit")
    assert "timeout" in gate.gate(record)["reason"]
    assert "unresolved" in gate.gate(record)["systemMessage"]


@pytest.mark.stateful
def test_skipped_only_tests_are_not_success(record: session_store.SessionRecord, tmp_path: Path) -> None:
    binary = tmp_path / "bin/uv"
    binary.write_text(f"#!{sys.executable}\nprint('1 skipped in 0.01s')\n")
    (record.root / "source.py").write_text("task edit")
    assert gate.gate(record)["decision"] == "block"


@pytest.mark.stateful
def test_relevant_configuration_changes_invalidate_receipts(record: session_store.SessionRecord) -> None:
    (record.root / "source.py").write_text("task edit")
    gate.gate(record)
    before = len(calls())
    (record.root / "pyproject.toml").write_text("# changed test configuration")
    gate.gate(record)
    assert len(calls()) > before


@pytest.mark.stateful
def test_log_budget_is_enforced_before_a_long_session_ends(
    record: session_store.SessionRecord,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(session_store, "TOTAL_LOG_LIMIT_BYTES", 1)
    monkeypatch.setenv("TEST_OUTCOME", "failed")
    (record.root / "source.py").write_text("task edit")
    assert gate.gate(record)["decision"] == "block"
    assert not list(record.directory.glob("logs/*.log"))
    assert "unresolved" in gate.gate(record)["systemMessage"]


@pytest.mark.stateful
def test_verbose_runner_output_does_not_inflate_reused_notifications(
    record: session_store.SessionRecord,
    tmp_path: Path,
) -> None:
    binary = tmp_path / "bin/uv"
    binary.write_text(f"#!{sys.executable}\nprint('1 passed ' + 'diagnostic ' * 20000)\n")
    (record.root / "source.py").write_text("task edit")
    for _ in range(2):
        notification = gate.gate(record)
        assert "passed" in notification["systemMessage"]
        assert len(json.dumps(notification)) < 4096


@pytest.mark.stateful
def test_invalid_test_configuration_blocks_once_then_only_notifies(record: session_store.SessionRecord) -> None:
    mapping = record.root / ".agents/hooks/rules/related_test_extensions.json"
    mapping.parent.mkdir(parents=True)
    mapping.write_text("[]")
    (record.root / "source.py").write_text("task edit")
    first = gate.gate(record)
    second = gate.gate(record)
    assert first["decision"] == "block"
    assert first["reason"].startswith("Verification unresolved · invalid test configuration\n")
    assert second == {"systemMessage": first["reason"]}
    assert calls() == []


@pytest.mark.stateful
def test_missing_tool_is_reported_as_unavailable_without_blocking_stop(
    record: session_store.SessionRecord, monkeypatch: pytest.MonkeyPatch
) -> None:
    unavailable = check_execution.Result(
        check_execution.Status.MISSING_TOOL, "pytest: uv not found on PATH or in a flake dev shell"
    )
    monkeypatch.setattr(gate, "execute", lambda *_: unavailable)
    (record.root / "source.py").write_text("task edit")
    first = gate.gate(record)
    assert "decision" not in first
    assert first["systemMessage"].startswith("Verification unavailable")
    assert "failed" not in first["systemMessage"]
    assert "uv not found" in first["systemMessage"]
    assert gate.unresolved(record)


@pytest.mark.stateful
def test_a_failure_next_to_a_missing_tool_still_blocks(
    record: session_store.SessionRecord, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = check_execution.Result(check_execution.Status.FAILED, "pytest: 1 failed")
    monkeypatch.setattr(gate, "execute", lambda *_: failed)
    (record.root / "source.py").write_text("task edit")
    assert gate.gate(record)["decision"] == "block"


@pytest.mark.stateful
def test_dev_shell_entry_failure_blocks_then_is_rerun_and_passes_once_nix_succeeds(
    record: session_store.SessionRecord, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls_made: list[int] = []
    outcomes = iter(
        [
            check_execution.Result(check_execution.Status.DEV_SHELL_FAILED, "pytest: nix daemon unreachable"),
            check_execution.Result(check_execution.Status.DEV_SHELL_FAILED, "pytest: nix daemon unreachable"),
            check_execution.Result(check_execution.Status.PASSED, "pytest: 1 passed"),
        ]
    )

    def fake_execute(*_: object) -> check_execution.Result:
        calls_made.append(1)
        return next(outcomes)

    monkeypatch.setattr(gate, "execute", fake_execute)
    (record.root / "source.py").write_text("task edit")
    first = gate.gate(record)
    assert first["decision"] == "block"
    assert first["reason"].startswith("Verification failed")
    second = gate.gate(record)
    assert second["decision"] == "block"
    assert "not rerun" not in second["reason"]
    assert len(calls_made) == 2
    assert gate.gate(record)["systemMessage"].startswith("Verification passed")


@pytest.mark.stateful
def test_missing_tool_receipt_is_retried_on_the_next_pass_not_reused(
    record: session_store.SessionRecord, monkeypatch: pytest.MonkeyPatch
) -> None:
    outcomes = iter(
        [
            check_execution.Result(check_execution.Status.MISSING_TOOL, "pytest: dev shell did not start"),
            check_execution.Result(check_execution.Status.PASSED, "pytest: 1 passed"),
        ]
    )
    monkeypatch.setattr(gate, "execute", lambda *_: next(outcomes))
    (record.root / "source.py").write_text("task edit")
    assert gate.gate(record)["systemMessage"].startswith("Verification unavailable")
    assert gate.gate(record)["systemMessage"].startswith("Verification passed")


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["missing_tool"], "unavailable"),
        (["passed", "missing_tool"], "unavailable"),
        (["failed", "missing_tool"], "failed"),
        (["timeout", "missing_tool"], "failed"),
        (["passed", "skipped"], "passed"),
    ],
)
def test_status_reports_a_missing_tool_as_unavailable_unless_a_check_failed(
    statuses: list[str], expected: str
) -> None:
    rows = [{"applicability": "current", "status": status} for status in statuses]
    assert gate._current_status(rows) == expected


@pytest.mark.stateful
def test_status_command_reports_unavailable_for_a_saved_missing_tool_receipt(
    record: session_store.SessionRecord, monkeypatch: pytest.MonkeyPatch
) -> None:
    unavailable = check_execution.Result(check_execution.Status.MISSING_TOOL, "pytest: uv not found")
    monkeypatch.setattr(gate, "execute", lambda *_: unavailable)
    (record.root / "source.py").write_text("task edit")
    gate.gate(record)
    assert gate.status(record)["state"] == "unavailable"
