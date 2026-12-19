"""The PreToolUse declaration routes every provider's tool calls to the guards that govern them."""

import json
import sys

import pytest

from tests.runtime import REPO_ROOT, load_script_module

sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
import hook_dispatch

DECLARATION = json.loads((REPO_ROOT / "agents/hooks/rules/pre_tool_use.json").read_text())["providers"]
ADAPTERS = {
    "codex": "agents/codex/hooks/hook_adapter.py",
    "devin": "agents/devin/hooks/hook_adapter.py",
    "antigravity": "agents/antigravity/hooks/hook_adapter.py",
}
ADAPTER_SCRIPT = 'hook_adapter.py" '


def commands(provider: str, tool: str) -> list[str]:
    """The declared commands that run, in order, for one tool call."""
    hooks = hook_dispatch.matching_hooks(DECLARATION[provider], tool)
    return [hook["command"] for hook in hooks if isinstance(hook, dict)]


def adapter_commands(provider: str, tool: str) -> list[str]:
    return [command.split(ADAPTER_SCRIPT)[1] for command in commands(provider, tool) if ADAPTER_SCRIPT in command]


def test_every_provider_whose_hooks_start_the_dispatcher_is_declared() -> None:
    source = (REPO_ROOT / "agents/hooks.json").read_text()
    started = {provider for provider in DECLARATION if f'pre_tool_use.py\\" {provider}' in source}
    assert started == set(DECLARATION)


@pytest.mark.parametrize("provider", sorted(DECLARATION))
@pytest.mark.parametrize("tool", ["Bash", "Read", "Write", "exec", "run_command", "mcp__server__tool"])
def test_verification_runs_first_for_every_tool(provider: str, tool: str) -> None:
    assert "pre-tool-use" in commands(provider, tool)[0]


@pytest.mark.parametrize(
    "tool,mode",
    [("Write", "harness"), ("Edit", "write"), ("NotebookEdit", "harness"), ("Read", "read"), ("Grep", "read")],
)
def test_claude_file_guards_cover_every_file_tool(tool: str, mode: str) -> None:
    assert any(command.endswith(f'guard_file.py" {mode}') for command in commands("claude", tool))


def test_claude_matchers_name_tools_exactly() -> None:
    assert commands("claude", "BashOutput") == commands("claude", "mcp__server__tool")
    assert len(commands("claude", "Bash")) == 5


SHELL_GUARDS = ["shell forbidden", "shell commit", "shell git", "shell allowed"]


@pytest.mark.parametrize(
    "provider,tool",
    [("codex", "Bash"), ("codex", "exec_command"), ("devin", "exec"), ("antigravity", "run_command")],
)
def test_shell_tools_run_every_command_guard_in_order(provider: str, tool: str) -> None:
    declared = adapter_commands(provider, tool)
    assert [command for command in declared if command in SHELL_GUARDS] == SHELL_GUARDS
    assert "paths command" in declared


@pytest.mark.parametrize("tool", ["write", "edit", "multi_edit", "notebook_edit", "apply_patch"])
def test_devin_edit_tools_run_the_harness_and_content_guards(tool: str) -> None:
    declared = adapter_commands("devin", tool)
    assert {"paths patch", "harness", "content suppression"} <= set(declared)


@pytest.mark.parametrize("tool", ["run_command", "write_to_file", "read_file", "search_web"])
def test_antigravity_runs_every_guard_on_every_tool(tool: str) -> None:
    declared = adapter_commands("antigravity", tool)
    expected = ["native pre-tool-use", "paths command", *SHELL_GUARDS]
    expected += ["paths patch", "harness", "content write", "content suppression"]
    assert declared[: len(expected)] == expected


@pytest.mark.parametrize("tool", ["read_file", "view_file", "grep_search"])
def test_antigravity_reads_alone_run_the_content_read_guard(tool: str) -> None:
    assert "content read" in adapter_commands("antigravity", tool)
    assert "content read" not in adapter_commands("antigravity", "run_command")


@pytest.mark.parametrize("provider", sorted(ADAPTERS))
def test_declared_adapter_commands_run_the_deployed_adapter_with_arguments_it_accepts(provider: str) -> None:
    adapter = load_script_module(ADAPTERS[provider], f"{provider}_adapter_declaration").ADAPTER
    declared = [hook["command"] for group in DECLARATION[provider] for hook in group["hooks"]]
    for command in declared:
        if ADAPTER_SCRIPT not in command:
            continue
        kind, *rest = command.split(ADAPTER_SCRIPT)[1].split()
        assert adapter._accepts(kind, rest), command


@pytest.mark.parametrize("tool", ["Write", "Edit"])
def test_claude_edits_wait_for_a_test_run(tool: str) -> None:
    assert any(command.endswith('guard_test_first.py" pre') for command in commands("claude", tool))


DELEGATION_TOOLS = [
    "delegate_task",
    "mcp__t3-code__delegate_task",
    "mcp_t3-code_delegate_task",
    "t3_thread_launch",
    "mcp__t3-code__t3_thread_launch",
    "t3_thread_send",
    "mcp__t3-code__t3_thread_send",
    "create_threads",
    "mcp__t3-code__create_threads",
    "tool_call",
    "mcp__t3-code__tool_call",
    "mcp_t3-code_tool_call",
]


@pytest.mark.parametrize("provider", sorted(DECLARATION))
@pytest.mark.parametrize("tool", DELEGATION_TOOLS)
def test_every_dispatcher_provider_declares_the_delegation_guard(provider: str, tool: str) -> None:
    assert any(
        "guard_delegation.py" in command or command.endswith(" delegation") for command in commands(provider, tool)
    )


@pytest.mark.parametrize("provider", sorted(DECLARATION))
@pytest.mark.parametrize("tool", ["Bash", "mcp__server__tool", "delegate_tasks"])
def test_no_provider_declares_the_delegation_guard_for_other_tools(provider: str, tool: str) -> None:
    assert not any(
        "guard_delegation.py" in command or command.endswith(" delegation") for command in commands(provider, tool)
    )


T3_GUARD_TOOLS = [
    "pull_request_merge",
    "mcp__t3-code__pull_request_merge",
    "mcp_t3-code_pull_request_merge",
    "t3-code/pull_request_merge",
    "t3-code.pull_request_merge",
    "tool_call",
    "mcp__t3-code__tool_call",
    "mcp_t3-code_tool_call",
    "mcp__t3-code__delegate_task",
    "mcp__t3-code__orchestrator_capabilities",
]


@pytest.mark.parametrize("provider", sorted(DECLARATION))
@pytest.mark.parametrize("tool", T3_GUARD_TOOLS)
def test_every_dispatcher_provider_declares_the_t3_tool_guard(provider: str, tool: str) -> None:
    assert any("guard_t3_tools.py" in command or command.endswith(" t3-tools") for command in commands(provider, tool))


@pytest.mark.parametrize("provider", sorted(DECLARATION))
@pytest.mark.parametrize("tool", ["Bash", "mcp__server__tool", "delegate_tasks"])
def test_no_provider_declares_the_t3_tool_guard_for_other_tools(provider: str, tool: str) -> None:
    assert not any(
        "guard_t3_tools.py" in command or command.endswith(" t3-tools") for command in commands(provider, tool)
    )


@pytest.mark.parametrize(
    ("provider", "event"),
    [("pi", "tool_call"), ("hermes", "pre_tool_call"), ("dsh", "tools/pre-execute")],
)
@pytest.mark.parametrize("tool", T3_GUARD_TOOLS)
def test_adapter_providers_declare_the_t3_tool_guard(provider: str, event: str, tool: str) -> None:
    groups = json.loads((REPO_ROOT / "agents/hooks.json").read_text())[provider]["hooks"][event]
    declared = [hook["command"] for hook in hook_dispatch.matching_hooks(groups, tool) if isinstance(hook, dict)]
    assert any(command.endswith('hook_adapter.py" t3-tools') for command in declared)


@pytest.mark.parametrize(
    ("provider", "event"),
    [("pi", "tool_call"), ("hermes", "pre_tool_call"), ("dsh", "tools/pre-execute")],
)
@pytest.mark.parametrize("tool", DELEGATION_TOOLS)
def test_adapter_providers_declare_the_delegation_guard(provider: str, event: str, tool: str) -> None:
    groups = json.loads((REPO_ROOT / "agents/hooks.json").read_text())[provider]["hooks"][event]
    declared = [hook["command"] for hook in hook_dispatch.matching_hooks(groups, tool) if isinstance(hook, dict)]
    assert any(command.endswith('hook_adapter.py" delegation') for command in declared)


@pytest.mark.parametrize("event", ["PostToolUse", "PostToolUseFailure"])
def test_claude_bash_calls_are_recorded_for_the_test_run_guard_whatever_their_exit_status(event: str) -> None:
    groups = json.loads((REPO_ROOT / "agents/hooks.json").read_text())["claude"][event]
    recorded = [
        hook
        for hook in hook_dispatch.matching_hooks(groups, "Bash")
        if isinstance(hook, dict) and hook.get("command", "").endswith('guard_test_first.py" record')
    ]
    assert recorded
    assert all("if" not in hook for hook in recorded)
