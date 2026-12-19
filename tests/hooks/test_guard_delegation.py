"""Sub-threads and delegates name an approved worker, its model, and its reasoning effort."""

import io
import json
import tomllib
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT, CliRunner, load_script_module

guard = load_script_module("agents/hooks/guard_delegation.py", "guard_delegation")

REASON = "Sub-threads and delegates must name an approved worker, its model, and its reasoning effort."
CODEX_CONFIG = REPO_ROOT / "agents/codex/config.toml"
CODEX_SETTINGS = tomllib.loads(CODEX_CONFIG.read_text())
CODEX_MODEL = CODEX_SETTINGS["model"]
CODEX_EFFORT = CODEX_SETTINGS["model_reasoning_effort"]
PI = {"providerInstanceId": "pi", "model": "default"}
CODEX = {"providerInstanceId": "codex", "model": CODEX_MODEL, "options": {"reasoningEffort": CODEX_EFFORT}}
CLAUDE = {"providerInstanceId": "claudeAgent", "model": "claude-opus-5-5", "options": {"effort": "high"}}
ANTIGRAVITY = {"providerInstanceId": "antigravity", "model": "gemini-4-neon", "options": {"thought_level": "high"}}


@pytest.fixture(autouse=True)
def managed_codex_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Judge Codex against the repository's managed config, not what this host happens to have deployed."""
    monkeypatch.setattr(guard, "CODEX_CONFIG", CODEX_CONFIG)


def call(tool: str, values: object) -> dict:
    return {"tool_name": tool, "tool_input": values}


def without_option(target: dict) -> dict:
    return {key: value for key, value in target.items() if key != "options"}


def allowed(target: object) -> bool:
    return guard.decide(call("delegate_task", {"task": "x", "target": target})).decision == "allow"


ALLOWED = [
    ("delegate_task", {"task": "x", "target": PI}),
    ("delegate_task", {"task": "x", "target": {"driverKind": "pi", "model": "default"}}),
    ("delegate_task", {"task": "x", "target": {**PI, "options": {"effort": "high"}}}),
    ("delegate_task", {"task": "x", "target": CODEX}),
    (
        "delegate_task",
        {"task": "x", "target": {**CODEX, "options": [{"id": "reasoningEffort", "value": CODEX_EFFORT}]}},
    ),
    ("delegate_task", {"task": "x", "target": {**CODEX, "driverKind": "codex", "providerInstanceId": "codex"}}),
    ("mcp__t3-code__delegate_task", {"task": "x", "target": CLAUDE}),
    ("mcp_t3-code_delegate_task", {"task": "x", "target": ANTIGRAVITY}),
    ("mcp__t3_code__delegate_task", {"task": "x", "target": PI}),
    ("t3_thread_launch", {"title": "x", "modelSelection": {"instanceId": "pi", "model": "default"}}),
    ("t3_thread_launch", {"title": "x", "modelSelection": {"provider": "pi", "model": "default"}}),
    ("t3_thread_launch", {"title": "x", "modelSelection": {**CODEX, "instanceId": "codex"}}),
    (
        "t3_thread_launch",
        {
            "title": "x",
            "modelSelection": {
                **CODEX,
                "instanceId": "codex",
                "options": [{"id": "reasoningEffort", "value": CODEX_EFFORT}],
            },
        },
    ),
    ("mcp__t3-code__t3_thread_launch", {"title": "x", "modelSelection": {**CLAUDE, "provider": "claudeAgent"}}),
    (
        "t3_thread_launch",
        {
            "title": "x",
            "modelSelection": {
                **ANTIGRAVITY,
                "instanceId": "antigravity",
                "options": [{"id": "thought_level", "value": "high"}],
            },
        },
    ),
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
                {"prompt": "a", "target": CODEX},
                {"prompt": "b", "target": {"driverKind": "pi", "model": "default"}},
            ]
        },
    ),
    ("mcp__t3-code__create_threads", {"threads": [{"prompt": "a", "target": ANTIGRAVITY}]}),
    (
        "tool_call",
        {
            "name": "mcp__t3-code__t3_thread_launch",
            "arguments": {"modelSelection": {"provider": "pi", "model": "default"}},
        },
    ),
    ("tool_call", {"name": "delegate_task", "arguments": {"target": CODEX}}),
    ("tool_call", {"arguments": {"name": "delegate_task", "arguments": {"target": PI}}}),
    ("tool_call", {"name": "create_threads", "arguments": json.dumps({"threads": [{"target": CLAUDE}]})}),
    (
        "tool_call",
        {
            "name": "tool_call",
            "arguments": {
                "name": "tool_call",
                "arguments": {"name": "delegate_task", "arguments": {"target": PI}},
            },
        },
    ),
    ("tool_call", {"arguments": json.dumps({"name": "delegate_task", "arguments": {"target": PI}})}),
    ("mcp__t3-code__tool_call", {"name": "delegate_task", "arguments": {"task": "x", "target": PI}}),
    ("mcp_t3-code_tool_call", {"name": "delegate_task", "arguments": {"task": "x", "target": PI}}),
]

DENIED = [
    ("delegate_task", {"task": "x"}),
    ("delegate_task", {"task": "x", "target": {}}),
    ("delegate_task", {"task": "x", "target": {"providerInstanceId": "pi"}}),
    ("delegate_task", {"task": "x", "target": {"model": "default"}}),
    ("delegate_task", {"task": "x", "target": {"providerInstanceId": "codx", "model": CODEX_MODEL}}),
    ("delegate_task", {"task": "x", "target": {"providerInstanceId": "claude", "model": "claude-opus-5-5"}}),
    ("delegate_task", {"task": "x", "target": {**PI, "model": CODEX_MODEL}}),
    ("delegate_task", {"task": "x", "target": {**CODEX, "model": "default"}}),
    ("delegate_task", {"task": "x", "target": without_option(CODEX)}),
    ("delegate_task", {"task": "x", "target": {**CODEX, "options": {"effort": CODEX_EFFORT}}}),
    ("delegate_task", {"task": "x", "target": {**CODEX, "options": {"reasoningEffort": "high"}}}),
    ("delegate_task", {"task": "x", "target": {**CODEX, "options": [{"value": CODEX_EFFORT}]}}),
    (
        "delegate_task",
        {
            "task": "x",
            "target": {
                **CODEX,
                "options": [
                    {"id": "reasoningEffort", "value": CODEX_EFFORT},
                    {"id": "reasoningEffort", "value": "high"},
                ],
            },
        },
    ),
    ("delegate_task", {"task": "x", "target": {**CODEX, "options": f"reasoningEffort={CODEX_EFFORT}"}}),
    ("delegate_task", {"task": "x", "target": without_option(CLAUDE)}),
    ("delegate_task", {"task": "x", "target": {**CLAUDE, "options": {"effort": "max"}}}),
    ("delegate_task", {"task": "x", "target": {**CLAUDE, "model": "claude-sonnet-5-5"}}),
    ("delegate_task", {"task": "x", "target": without_option(ANTIGRAVITY)}),
    ("delegate_task", {"task": "x", "target": {**ANTIGRAVITY, "options": {"effort": "high"}}}),
    ("delegate_task", {"task": "x", "target": {**ANTIGRAVITY, "model": "gemini-4-pro"}}),
    ("delegate_task", {"task": "x", "target": {**CODEX, "driverKind": "pi", "model": "default"}}),
    ("delegate_task", {"task": "x", "target": {"provider": "pi", "model": "default"}}),
    ("delegate_task", {"task": "x", "target": {"providerInstanceId": 3, "model": "default"}}),
    ("delegate_task", {"task": "x", "target": "pi/default"}),
    ("mcp__t3-code__delegate_task", {"task": "x", "mode": "async"}),
    ("t3_thread_launch", {"title": "x"}),
    ("t3_thread_launch", {"modelSelection": {}}),
    ("t3_thread_launch", {"modelSelection": {"instanceId": "pi", "model": "claude-sonnet-4-5"}}),
    ("t3_thread_launch", {"modelSelection": {"instanceId": "codex", "model": CODEX_MODEL}}),
    ("t3_thread_launch", {"modelSelection": {**CLAUDE, "instanceId": "claudeAgent", "options": {"effort": "low"}}}),
    (
        "t3_thread_launch",
        {
            "modelSelection": {
                **ANTIGRAVITY,
                "instanceId": "antigravity",
                "options": [{"id": "thoughtLevel", "value": "high"}],
            }
        },
    ),
    ("t3_thread_launch", {"modelSelection": {**CODEX, "provider": "codex", "instanceId": "pi"}}),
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
    ("create_threads", {"threads": [{"target": PI}, {"target": {**PI, "model": "other"}}]}),
    ("create_threads", {"threads": [{"target": PI}, {"prompt": "b", "target": {"model": "default"}}]}),
    ("create_threads", {"threads": [{"target": without_option(CODEX)}]}),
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
def test_a_delegation_on_an_approved_worker_is_allowed(tool: str, values: object) -> None:
    assert guard.decide(call(tool, values)).decision == "allow"


@pytest.mark.parametrize(("tool", "values"), DENIED)
def test_a_delegation_without_an_approved_worker_model_and_effort_is_denied(tool: str, values: object) -> None:
    verdict = guard.decide(call(tool, values))
    assert verdict.decision == "deny"
    assert REASON in verdict.reason


def test_a_refusal_names_every_approved_worker() -> None:
    reason = guard.decide(call("delegate_task", {"task": "x"})).reason
    approved = ("pi", "default", "codex", CODEX_MODEL, CODEX_EFFORT, "claudeAgent", "claude-opus-5-5", "antigravity")
    assert all(name in reason for name in approved)
    assert "gemini-4-neon" in reason


def test_the_codex_worker_follows_the_managed_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "config.toml"
    config.write_text('model = "gpt-9-next"\nmodel_reasoning_effort = "medium"\n')
    monkeypatch.setattr(guard, "CODEX_CONFIG", config)

    updated = {"providerInstanceId": "codex", "model": "gpt-9-next", "options": {"reasoningEffort": "medium"}}

    assert allowed(updated) is True
    assert allowed(CODEX) is False


def test_the_codex_worker_falls_back_to_the_bundled_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "config.toml"
    monkeypatch.setattr(guard, "CODEX_CONFIG", config)
    bundled = {
        "providerInstanceId": "codex",
        "model": guard.CODEX_MODEL,
        "options": {"reasoningEffort": guard.CODEX_EFFORT},
    }

    assert allowed(bundled) is True
    config.write_text("model = ")
    assert allowed(bundled) is True
    config.write_text('model = "gpt-9-next"\n')
    assert allowed({**bundled, "model": "gpt-9-next"}) is True
    assert allowed(bundled) is False
    config.write_text('model_reasoning_effort = "medium"\n')
    assert allowed({**bundled, "options": {"reasoningEffort": "medium"}}) is True
    assert allowed(bundled) is False


def test_a_tool_call_wrapper_that_cannot_be_resolved_to_a_tool_is_denied() -> None:
    values: object = {"name": "delegate_task", "arguments": {"target": PI}}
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
    allowed_call = {"toolCall": {"name": "mcp__t3-code__delegate_task", "args": {"target": ANTIGRAVITY}}}
    denied_call = {"toolCall": {"name": "delegate_task", "args": {"task": "x"}}}
    assert guard.decide(allowed_call).decision == "allow"
    assert guard.decide(denied_call).decision == "deny"


def test_a_malformed_delegation_payload_is_denied() -> None:
    assert guard.decide({"tool_name": "delegate_task", "tool_input": ["target"]}).decision == "deny"
    assert guard.decide({"tool_name": "delegate_task"}).decision == "deny"


def test_the_cli_denies_with_the_reason_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(call("delegate_task", {"task": "x"}))))
    assert guard.main([]) == 2
    assert REASON in capsys.readouterr().err


def test_the_cli_allows_an_approved_worker(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    payload = call("delegate_task", {"target": CLAUDE})
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    assert guard.main([]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.stateful
@pytest.mark.parametrize("provider", ["codex", "devin", "dsh", "hermes", "pi"])
@pytest.mark.parametrize("values", [{"task": "x"}, {"target": PI}])
def test_every_provider_adapter_enforces_the_guard(run_in_process: CliRunner, provider: str, values: dict) -> None:
    payload = {"session_id": "delegation-session", "tool_name": "mcp__t3-code__delegate_task", "tool_input": values}
    result = run_in_process(f"agents/{provider}/hooks/hook_adapter.py", "delegation", payload=payload)
    if values.get("target"):
        assert result.returncode == 0
        assert result.stderr == ""
    else:
        assert result.returncode == 2
        assert REASON in result.stderr


def test_sending_to_an_existing_thread_is_denied_with_a_child_thread_hint() -> None:
    thread = "e0808c6c-ac93-4e9e-9a0b-cbbd0ad58a8c"
    for tool, values in (
        ("t3_thread_send", {"threadId": thread, "message": "x"}),
        ("tool_call", {"name": "t3_thread_send", "arguments": {"threadId": thread, "message": "x"}}),
    ):
        verdict = guard.decide(call(tool, values))
        assert verdict.decision == "deny"
        assert guard.SEND_HINT in verdict.reason
