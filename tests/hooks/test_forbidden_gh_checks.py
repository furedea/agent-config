"""`gh pr checks --required` is forbidden while every other check read stays allowed."""

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
pytestmark = [pytest.mark.usefixtures("isolated_project"), pytest.mark.stateful]


@pytest.mark.parametrize(
    "command",
    [
        "gh pr checks 1 --required",
        "gh pr checks --required",
        "gh pr checks 1 --required=true -R furedea/agent-config",
        "gh pr checks 1 --required=false",
        "gh pr checks 1 --watch --required",
        "cd /tmp/project && gh pr checks 1 --required",
        "env GH_PAGER=cat gh pr checks 1 --required",
    ],
)
def test_gh_pr_checks_required_is_forbidden(command: str) -> None:
    verdict = guard.decide("forbidden", {"tool_input": {"command": command}})
    assert verdict.decision == "deny"
    assert "--required" in verdict.reason
    assert "all-green" in verdict.reason


@pytest.mark.parametrize(
    "command",
    [
        "gh pr checks 1",
        "gh pr checks 1 --watch",
        "gh pr checks 1 --watch --fail-fast -R furedea/agent-config",
        "gh pr checks 1 --json state --jq .name",
        "gh pr checks 1 --requiredx",
        "gh pr view 1 --json title",
    ],
)
def test_gh_pr_checks_without_required_is_not_forbidden(command: str) -> None:
    assert guard.decide("forbidden", {"tool_input": {"command": command}}).decision == "allow"
