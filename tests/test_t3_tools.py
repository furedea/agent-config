"""Agent lanes cannot call the T3 Code tools that write as the user or reach beyond the lane."""

import json

import pytest

from tests.runtime import REPO_ROOT
from tests.t3_policy import ALLOWED, DENIED, POLICY, classified_tools, grouped

CLAUDE_PERMISSIONS = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["permissions"]
ANTIGRAVITY_PERMISSIONS = json.loads((REPO_ROOT / "agents/antigravity/settings.json").read_text())["permissions"]
SERVER_PREFIX = f"mcp__{POLICY['server']}__"
ANTIGRAVITY_PREFIX = f"mcp({POLICY['server']}/"


def test_every_classified_tool_has_exactly_one_decision() -> None:
    tools = classified_tools()
    assert sorted(tools) == sorted(set(tools))


def test_claude_denies_exactly_the_denied_t3_tools() -> None:
    denied = {rule for rule in CLAUDE_PERMISSIONS["deny"] if rule.startswith(SERVER_PREFIX)}
    assert denied == {SERVER_PREFIX + tool for tool in grouped(DENIED)}


def test_claude_denies_no_t3_tool_it_allows() -> None:
    allowed = {SERVER_PREFIX + tool for tool in grouped(ALLOWED)}
    assert allowed.isdisjoint(CLAUDE_PERMISSIONS["deny"])


def antigravity_rule(tool: str) -> str:
    return f"{ANTIGRAVITY_PREFIX}{tool})"


def test_antigravity_denies_exactly_the_denied_t3_tools() -> None:
    denied = [rule for rule in ANTIGRAVITY_PERMISSIONS["deny"] if rule.startswith(ANTIGRAVITY_PREFIX)]
    assert denied == [antigravity_rule(tool) for tool in grouped(DENIED)]


@pytest.mark.parametrize(
    "tool",
    [
        "pull_request_create",
        "pull_request_update",
        "pull_request_respond",
        "pull_request_merge",
        "pull_request_review",
        "create_issue",
        "comment_on_issue",
        "set_issue_state",
        "ci_rerun",
    ],
)
def test_lanes_cannot_write_to_github_as_the_user(tool: str) -> None:
    assert SERVER_PREFIX + tool in CLAUDE_PERMISSIONS["deny"]


@pytest.mark.parametrize("tool", ["watch_pull_request", "pull_request_read", "ci_logs", "send_to_user"])
def test_lanes_keep_reading_watching_and_notifying(tool: str) -> None:
    assert tool in grouped(ALLOWED)


@pytest.mark.parametrize(
    "tool", ["preview_act", "preview_evaluate", "preview_dialog", "preview_upload", "preview_type"]
)
def test_lanes_cannot_drive_a_preview_page_that_may_hold_the_users_login(tool: str) -> None:
    assert SERVER_PREFIX + tool in CLAUDE_PERMISSIONS["deny"]


@pytest.mark.parametrize("tool", ["preview_open", "preview_navigate", "preview_snapshot", "preview_wait_for"])
def test_lanes_keep_viewing_a_preview_page(tool: str) -> None:
    assert tool in grouped(ALLOWED)
