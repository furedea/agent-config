"""Sub-threads and delegates may only be spawned explicitly on pi with the default model."""

import io
import json

import pytest
from tests.runtime import CliRunner, load_script_module

guard = load_script_module("agents/hooks/guard_delegation.py", "guard_delegation")

REASON = "Sub-threads and delegates must explicitly use provider 'pi' with model 'default'."
PI_TARGET = {"providerInstanceId": "pi", "model": "default"}


def call(tool: str, values: object) -> dict:
    return {"tool_name": tool, "tool_input": values}


ALLOWED = [
    ("delegate_task", {"task": "x", "target": PI_TARGET}),
    ("delegate_task", {"task": "x", "target": {"driverKind": "pi", "model": "default"}}),
    ("mcp__t3-code__delegate_task", {"task": "x", "target": PI_TARGET}),
    ("mcp_t3-code_delegate_task", {"task": "x", "target": PI_TARGET}),
    ("mcp__t3_code__delegate_task", {"task": "x", "target": PI_TARGET}),
    ("t3_thread_launch", {"title": "x", "modelSelection": {"instanceId": "pi", "model": "default"}}),
    ("t3_thread_launch", {"title": "x", "modelSelection": {"provider": "pi", "model": "default"}}),
    ("mcp__t3-code__t3_thread_launch", {"modelSelection": {"instanceId": "pi", "model": "default"}}),
    ("t3_thread_send", {"threadId": "thread:delegated-task:abc123", "message": "x"}),
    ("mcp__t3-code__t3_thread_send", {"threadId": "thread:delegated-task:abc123", "message": "x"}),
    (
        "tool_call",
        {"name": "t3_thread_send", "arguments": {"threadId": "thread:delegated-task:abc123", "message": "x"}},
    ),
    (
        "tool_call",
        {
            "name": "mcp__t3-code__t3_thread_send",
            "arguments": json.dumps({"threadId": "thread:delegated-task:abc123", "message": "x"}),
        },
    ),
    (
        "create_threads",
        {
            "threads": [
                {"prompt": "a", "target": PI_TARGET},
                {"prompt": "b", "target": {"driverKind": "pi", "model": "default"}},
            ]
        },
    ),
    ("mcp__t3-code__create_threads", {"threads": [{"prompt": "a", "target": PI_TARGET}]}),
    (
        "tool_call",
        {
            "name": "mcp__t3-code__t3_thread_launch",
            "arguments": {"modelSelection": {"provider": "pi", "model": "default"}},
        },
    ),
    ("tool_call", {"name": "delegate_task", "arguments": {"target": PI_TARGET}}),
    ("tool_call", {"arguments": {"name": "delegate_task", "arguments": {"target": PI_TARGET}}}),
    ("tool_call", {"name": "create_threads", "arguments": json.dumps({"threads": [{"target": PI_TARGET}]})}),
    (
        "tool_call",
        {
            "name": "tool_call",
            "arguments": {
                "name": "tool_call",
                "arguments": {"name": "delegate_task", "arguments": {"target": PI_TARGET}},
            },
        },
    ),
    ("tool_call", {"arguments": json.dumps({"name": "delegate_task", "arguments": {"target": PI_TARGET}})}),
    (
        "mcp__t3-code__tool_call",
        {"name": "delegate_task", "arguments": {"task": "x", "target": PI_TARGET}},
    ),
    (
        "mcp_t3-code_tool_call",
        {"name": "delegate_task", "arguments": {"task": "x", "target": PI_TARGET}},
    ),
]

DENIED = [
    ("delegate_task", {"task": "x"}),
    ("delegate_task", {"task": "x", "target": {}}),
    ("delegate_task", {"task": "x", "target": {"providerInstanceId": "pi"}}),
    ("delegate_task", {"task": "x", "target": {"model": "default"}}),
    ("delegate_task", {"task": "x", "target": {"providerInstanceId": "antigravity", "model": "default"}}),
    ("delegate_task", {"task": "x", "target": {"driverKind": "claudeAgent", "model": "default"}}),
    ("delegate_task", {"task": "x", "target": {"providerInstanceId": "pi", "model": "gpt-5-codex"}}),
    (
        "delegate_task",
        {"task": "x", "target": {"providerInstanceId": "pi", "driverKind": "codex", "model": "default"}},
    ),
    ("delegate_task", {"task": "x", "target": {"provider": "pi", "model": "default"}}),
    ("delegate_task", {"task": "x", "target": "pi/default"}),
    ("mcp__t3-code__delegate_task", {"task": "x", "mode": "async"}),
    ("t3_thread_launch", {"title": "x"}),
    ("t3_thread_launch", {"modelSelection": {}}),
    ("t3_thread_launch", {"modelSelection": {"instanceId": "pi", "model": "claude-sonnet-4-5"}}),
    ("t3_thread_launch", {"modelSelection": {"provider": "codex", "model": "default"}}),
    ("t3_thread_launch", {"modelSelection": {"provider": "pi", "instanceId": "codex", "model": "default"}}),
    ("t3_thread_launch", {"modelSelection": {"providerInstanceId": "pi", "model": "default"}}),
    ("t3_thread_send", {"threadId": "e0808c6c-ac93-4e9e-9a0b-cbbd0ad58a8c", "message": "x"}),
    ("mcp__t3-code__t3_thread_send", {"threadId": "e0808c6c-ac93-4e9e-9a0b-cbbd0ad58a8c", "message": "x"}),
    ("t3_thread_send", {"threadId": "", "message": "x"}),
    ("t3_thread_send", {"threadId": "thread:delegated-task:", "message": "x"}),
    ("t3_thread_send", {"message": "x"}),
    ("t3_thread_send", {"threadId": 123, "message": "x"}),
    ("t3_thread_send", {"threadId": None, "message": "x"}),
    ("t3_thread_send", {"threadId": ["thread:delegated-task:abc123"], "message": "x"}),
    (
        "tool_call",
        {"name": "t3_thread_send", "arguments": {"threadId": "e0808c6c-ac93-4e9e-9a0b-cbbd0ad58a8c", "message": "x"}},
    ),
    ("tool_call", {"name": "t3_thread_send", "arguments": {"threadId": "thread:delegated-task:", "message": "x"}}),
    ("tool_call", {"name": "t3_thread_send", "arguments": {"message": "x"}}),
    ("tool_call", {"name": "t3_thread_send", "arguments": json.dumps({"threadId": "", "message": "x"})}),
    ("tool_call", {"name": "t3_thread_send", "arguments": {"threadId": 123, "message": "x"}}),
    ("create_threads", {"threads": []}),
    ("create_threads", {"threads": [{"prompt": "a"}]}),
    (
        "create_threads",
        {"threads": [{"target": PI_TARGET}, {"target": {"providerInstanceId": "pi", "model": "other"}}]},
    ),
    ("create_threads", {"threads": [{"target": PI_TARGET}, {"prompt": "b", "target": {"model": "default"}}]}),
    ("create_threads", {"threads": "pi/default"}),
    ("tool_call", {"name": "delegate_task", "arguments": {"task": "x"}}),
    ("tool_call", {"arguments": {"name": "t3_thread_launch", "arguments": {"modelSelection": {"model": "default"}}}}),
    ("tool_call", {"name": "create_threads", "arguments": "not json"}),
    ("tool_call", {"name": "mcp__t3-code__delegate_task"}),
    (
        "tool_call",
        {
            "name": "tool_call",
            "arguments": {"name": "tool_call", "arguments": {"name": "delegate_task", "arguments": {"task": "x"}}},
        },
    ),
    ("tool_call", {"arguments": json.dumps({"name": "delegate_task", "arguments": {"task": "x"}})}),
    (
        "tool_call",
        {"name": "tool_call", "arguments": json.dumps({"name": "delegate_task", "arguments": {"task": "x"}})},
    ),
    (
        "tool_call",
        {"name": "mcp__server__tool_call", "arguments": {"name": "delegate_task", "arguments": {"task": "x"}}},
    ),
    ("mcp__t3-code__tool_call", {"name": "delegate_task", "arguments": {"task": "x"}}),
    ("mcp_t3-code_tool_call", {"name": "delegate_task", "arguments": {"task": "x"}}),
]


@pytest.mark.parametrize(("tool", "values"), ALLOWED)
def test_a_delegation_explicitly_on_pi_default_is_allowed(tool: str, values: object) -> None:
    assert guard.decide(call(tool, values)).decision == "allow"


@pytest.mark.parametrize(("tool", "values"), DENIED)
def test_a_delegation_not_explicitly_on_pi_default_is_denied(tool: str, values: object) -> None:
    verdict = guard.decide(call(tool, values))
    assert verdict.decision == "deny"
    assert REASON in verdict.reason


def test_a_tool_call_wrapper_that_cannot_be_resolved_to_a_tool_is_denied() -> None:
    values: object = {"name": "delegate_task", "arguments": {"target": PI_TARGET}}
    for _ in range(32):
        values = {"name": "tool_call", "arguments": values}
    assert guard.decide(call("tool_call", values)).decision == "deny"
    assert guard.decide(call("tool_call", {"arguments": "not json"})).decision == "deny"
    assert guard.decide(call("tool_call", {"name": "tool_call", "arguments": "not json"})).decision == "deny"


@pytest.mark.parametrize(
    ("tool", "values"),
    [
        ("Bash", {"command": "ls"}),
        ("Read", {"file_path": "notes.txt"}),
        ("mcp__server__tool", {"target": {"model": "other"}}),
        ("delegate_tasks", {"target": {}}),
        ("tool_call", {"name": "preview_status", "arguments": {}}),
        ("tool_call", {"name": "Bash", "arguments": {"command": "ls"}}),
    ],
)
def test_a_call_that_is_not_a_delegation_is_allowed(tool: str, values: object) -> None:
    assert guard.decide(call(tool, values)).decision == "allow"


def test_an_antigravity_payload_is_judged_by_its_tool_call() -> None:
    allowed = {"toolCall": {"name": "mcp__t3-code__delegate_task", "args": {"target": PI_TARGET}}}
    denied = {"toolCall": {"name": "delegate_task", "args": {"task": "x"}}}
    assert guard.decide(allowed).decision == "allow"
    assert guard.decide(denied).decision == "deny"


def test_a_malformed_delegation_payload_is_denied() -> None:
    assert guard.decide({"tool_name": "delegate_task", "tool_input": ["target"]}).decision == "deny"
    assert guard.decide({"tool_name": "delegate_task"}).decision == "deny"


def test_the_cli_denies_with_the_reason_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(call("delegate_task", {"task": "x"}))))
    assert guard.main([]) == 2
    assert REASON in capsys.readouterr().err


def test_the_cli_allows_an_explicit_pi_default(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    payload = call("delegate_task", {"target": PI_TARGET})
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    assert guard.main([]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.stateful
@pytest.mark.parametrize("provider", ["codex", "devin", "dsh", "hermes", "pi"])
@pytest.mark.parametrize(
    ("values", "status"),
    [({"task": "x"}, 2), ({"target": PI_TARGET}, 0)],
)
def test_every_provider_adapter_enforces_the_guard(
    run_in_process: CliRunner, provider: str, values: dict, status: int
) -> None:
    payload = {"session_id": "delegation-session", "tool_name": "mcp__t3-code__delegate_task", "tool_input": values}
    result = run_in_process(f"agents/{provider}/hooks/hook_adapter.py", "delegation", payload=payload)
    assert result.returncode == status
    if status == 2:
        assert "provider 'pi' with model 'default'" in result.stderr


def test_sending_to_an_existing_thread_is_denied_with_a_child_thread_hint() -> None:
    thread = "e0808c6c-ac93-4e9e-9a0b-cbbd0ad58a8c"
    for tool, values in (
        ("t3_thread_send", {"threadId": thread, "message": "x"}),
        ("tool_call", {"name": "t3_thread_send", "arguments": {"threadId": thread, "message": "x"}}),
    ):
        verdict = guard.decide(call(tool, values))
        assert verdict.decision == "deny"
        assert guard.HINTS["t3_thread_send"] in verdict.reason
