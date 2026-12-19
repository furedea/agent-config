"""T3 Code tools denied by agents/t3_tools.json are refused at PreToolUse time."""

import io
import json
from pathlib import Path

import pytest
from tests.runtime import CliRunner, load_script_module

guard = load_script_module("agents/hooks/guard_t3_tools.py", "guard_t3_tools")

REASON = "T3 Code tool is denied for agent lanes by agents/t3_tools.json."


def call(tool: str, values: object) -> dict:
    return {"tool_name": tool, "tool_input": values}


ALLOWED = [
    ("delegate_task", {"task": "x"}),
    ("task_cancel", {"task_id": "x"}),
    ("t3_thread_launch", {"title": "x"}),
    ("t3_thread_send", {"threadId": "thread:delegated-task:abc", "message": "x"}),
    ("orchestrator_capabilities", {}),
    ("pull_request_read", {"number": 1}),
    ("mcp__t3-code__delegate_task", {"task": "x"}),
    ("mcp__t3-code__orchestrator_capabilities", {}),
    ("mcp_t3-code_pull_request_read", {}),
    ("Bash", {"command": "ls"}),
    ("Read", {"file_path": "notes.txt"}),
    ("Edit", {"file_path": "notes.txt"}),
    ("mcp__server__tool", {}),
    ("mcp__github__create_issue", {"title": "x"}),
    ("mcp__playwright__preview_click", {}),
    ("mcp__other__tool_call", {"name": "pull_request_merge"}),
    ("other-server/create_issue", {}),
    ("delegate_tasks", {}),
    ("tool_call", {"name": "delegate_task", "arguments": {"task": "x"}}),
    ("tool_call", {"name": "mcp__t3-code__delegate_task", "arguments": json.dumps({"task": "x"})}),
    ("tool_call", {"name": "preview_status", "arguments": {}}),
    ("tool_call", {"name": "Bash", "arguments": {"command": "ls"}}),
    ("mcp__t3-code__tool_call", {"name": "orchestrator_capabilities", "arguments": {}}),
    (
        "tool_call",
        {
            "name": "tool_call",
            "arguments": {"name": "tool_call", "arguments": {"name": "delegate_task", "arguments": {}}},
        },
    ),
    ("tool_call", {"arguments": json.dumps({"name": "mcp__t3-code__pull_request_read", "arguments": {}})}),
]

DENIED = [
    ("pull_request_merge", {"number": 1}),
    ("pull_request_create", {}),
    ("t3_thread_configure", {}),
    ("preview_evaluate", {}),
    ("request_secret", {}),
    ("mcp__t3-code__pull_request_merge", {"number": 1}),
    ("mcp__t3_code__pull_request_merge", {"number": 1}),
    ("mcp_t3_code_pull_request_merge", {"number": 1}),
    ("t3_code/pull_request_merge", {"number": 1}),
    ("mcp__t3-code-direct__pull_request_merge", {"number": 1}),
    ("mcp__t3_code_direct__pull_request_merge", {"number": 1}),
    ("mcp_t3_code_direct_pull_request_merge", {"number": 1}),
    ("mcp__t3-code__t3_thread_configure", {}),
    ("mcp_t3-code_pull_request_merge", {}),
    ("t3-code/pull_request_merge", {}),
    ("t3-code.pull_request_merge", {}),
    ("tool_call", {"name": "pull_request_merge", "arguments": {"number": 1}}),
    ("tool_call", {"name": "mcp__t3-code__pull_request_merge", "arguments": {}}),
    ("tool_call", {"name": "pull_request_merge", "arguments": json.dumps({"number": 1})}),
    ("tool_call", {"tool_name": "t3_thread_configure", "args": {}}),
    ("tool_call", {"arguments": {"name": "pull_request_merge", "arguments": {"number": 1}}}),
    ("tool_call", {"arguments": json.dumps({"name": "mcp__t3-code__pull_request_merge", "arguments": {}})}),
    (
        "tool_call",
        {
            "name": "tool_call",
            "arguments": json.dumps({"name": "pull_request_merge", "arguments": {"number": 1}}),
        },
    ),
    (
        "tool_call",
        {
            "name": "tool_call",
            "arguments": {"name": "mcp__t3-code__tool_call", "arguments": {"name": "pull_request_merge"}},
        },
    ),
    ("mcp__t3-code__tool_call", {"name": "pull_request_merge", "arguments": {"number": 1}}),
    ("mcp_t3-code_tool_call", {"name": "mcp__t3-code__pull_request_merge"}),
    ("mcp__t3-code__tool_call", {"arguments": json.dumps({"name": "t3_thread_configure", "arguments": {}})}),
    ("tool_call", {"name": 123, "arguments": {"name": "pull_request_merge"}}),
]


@pytest.mark.parametrize(("tool", "values"), ALLOWED)
def test_allowed_t3_tools_and_non_t3_tools_are_allowed(tool: str, values: object) -> None:
    assert guard.decide(call(tool, values)).decision == "allow"


@pytest.mark.parametrize(("tool", "values"), DENIED)
def test_denied_t3_tools_direct_mcp_and_wrapped_calls_are_denied(tool: str, values: object) -> None:
    verdict = guard.decide(call(tool, values))
    assert verdict.decision == "deny"
    assert REASON in verdict.reason


UNRESOLVED_WRAPPERS = [
    ("tool_call", None),
    ("tool_call", "not json"),
    ("tool_call", {"arguments": "not json"}),
    ("tool_call", {"name": "tool_call", "arguments": "not json"}),
    ("tool_call", {"name": "tool_call", "arguments": {}}),
    ("tool_call", {"name": "tool_call", "arguments": {"name": "tool_call"}}),
    ("tool_call", {"name": ""}),
    ("mcp__t3-code__tool_call", {}),
    ("mcp__t3-code__tool_call", "not json"),
]


@pytest.mark.parametrize(("tool", "values"), UNRESOLVED_WRAPPERS)
def test_unresolved_tool_call_wrappers_fail_closed(tool: str, values: object) -> None:
    verdict = guard.decide(call(tool, values))
    assert verdict.decision == "deny"
    assert "Name the wrapped tool explicitly" in verdict.reason


def test_a_tool_call_wrapper_nested_past_the_limit_fails_closed() -> None:
    values: object = {"name": "delegate_task", "arguments": {}}
    for _ in range(32):
        values = {"name": "tool_call", "arguments": values}
    verdict = guard.decide(call("tool_call", values))
    assert verdict.decision == "deny"
    assert "Name the wrapped tool explicitly" in verdict.reason


def test_deeply_nested_json_string_in_tool_call_fails_closed() -> None:
    deep = "[" * 5000 + "]" * 5000
    verdict = guard.decide(call("mcp__t3-code__tool_call", {"arguments": deep}))
    assert verdict.decision == "deny"
    assert "Name the wrapped tool explicitly" in verdict.reason


def test_a_tool_call_wrapper_matches_an_antigravity_tool_call_payload() -> None:
    allowed = {"toolCall": {"name": "mcp__t3-code__delegate_task", "args": {"task": "x"}}}
    denied = {"toolCall": {"name": "mcp__t3-code__pull_request_merge", "args": {"number": 1}}}
    unresolved = {"toolCall": {"name": "tool_call", "args": "not json"}}
    assert guard.decide(allowed).decision == "allow"
    assert guard.decide(denied).decision == "deny"
    assert guard.decide(unresolved).decision == "deny"


def test_a_malformed_payload_is_allowed_unless_it_is_an_unresolved_wrapper() -> None:
    assert guard.decide({"tool_name": "mcp__t3-code__delegate_task", "tool_input": ["x"]}).decision == "allow"
    assert guard.decide({"tool_name": "tool_call", "tool_input": ["x"]}).decision == "deny"


def test_an_unreadable_rule_file_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENT_T3_DENIED_TOOLS", str(tmp_path / "missing.json"))
    assert guard.check(call("mcp__t3-code__delegate_task", {})) == 2
    assert "invalid T3 tool policy" in capsys.readouterr().err


def test_the_cli_denies_with_the_reason_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    payload = call("mcp__t3-code__pull_request_merge", {"number": 1})
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    assert guard.main([]) == 2
    assert REASON in capsys.readouterr().err


def test_the_cli_allows_an_allowed_t3_tool(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    payload = call("mcp__t3-code__delegate_task", {"task": "x"})
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    assert guard.main([]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.stateful
@pytest.mark.parametrize("provider", ["codex", "devin", "dsh", "hermes", "pi"])
@pytest.mark.parametrize(
    ("tool", "values", "status"),
    [
        ("mcp__t3-code__pull_request_merge", {"number": 1}, 2),
        ("mcp__t3-code__tool_call", {"name": "pull_request_merge", "arguments": {}}, 2),
        ("mcp__t3-code__delegate_task", {"task": "x"}, 0),
        ("mcp__t3-code__orchestrator_capabilities", {}, 0),
    ],
)
def test_every_provider_adapter_enforces_the_guard(
    run_in_process: CliRunner, provider: str, tool: str, values: dict, status: int
) -> None:
    payload = {"session_id": "t3-tool-session", "tool_name": tool, "tool_input": values}
    result = run_in_process(f"agents/{provider}/hooks/hook_adapter.py", "t3-tools", payload=payload)
    assert result.returncode == status
    if status == 2:
        assert REASON in result.stderr
