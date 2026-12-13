"""`uv add --dev` is forbidden while named dependency groups stay allowed."""

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
pytestmark = [pytest.mark.usefixtures("isolated_project"), pytest.mark.stateful]


@pytest.mark.parametrize(
    "command",
    [
        "uv add --dev pytest",
        "uv add pytest --dev",
        "uv add --dev=true pytest",
        "uv -q add --dev pytest",
        "cd /tmp/project && uv add --dev pytest",
        "env UV_PYTHON=3.15 uv add --dev pytest",
    ],
)
def test_uv_add_dev_is_forbidden(command: str) -> None:
    verdict = guard.decide("forbidden", {"tool_input": {"command": command}})
    assert verdict.decision == "deny"
    assert "--dev" in verdict.reason
    assert "dependency-groups" in verdict.reason
    assert "`uv add --group <group> <package>`" in verdict.reason


@pytest.mark.parametrize(
    "command",
    [
        "uv add --group test pytest",
        "uv add --group=test pytest",
        "uv add --group dev pytest",
        "uv add pytest",
        "uv add 'requests[dev]'",
    ],
)
def test_uv_add_without_dev_is_not_forbidden(command: str) -> None:
    assert guard.decide("forbidden", {"tool_input": {"command": command}}).decision == "allow"
