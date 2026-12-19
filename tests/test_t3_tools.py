"""Agent lanes cannot call the T3 Code tools that write as the user or reach beyond the lane."""

import json

from tests.runtime import REPO_ROOT
from tests.t3_policy import ALLOWED, DENIED, POLICY, classified_tools, grouped

CLAUDE_PERMISSIONS = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["permissions"]
ANTIGRAVITY_PERMISSIONS = json.loads((REPO_ROOT / "agents/antigravity/settings.json").read_text())["permissions"]
SERVER_PREFIX = f"mcp__{POLICY['server']}__"
ANTIGRAVITY_PREFIX = f"mcp({POLICY['server']}/"
HOOK_RULE = REPO_ROOT / "agents/hooks/rules/t3_denied_tools.json"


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


def test_hook_rule_denies_exactly_the_denied_t3_tools() -> None:
    assert json.loads(HOOK_RULE.read_text()) == {"version": 1, "denied": grouped(DENIED)}


GITHUB_WRITES = {
    "pull_request_create",
    "pull_request_update",
    "pull_request_respond",
    "pull_request_merge",
    "pull_request_review",
    "create_issue",
    "comment_on_issue",
    "set_issue_state",
    "ci_rerun",
}
PREVIEW_DRIVING = {"preview_act", "preview_evaluate", "preview_dialog", "preview_upload", "preview_type"}


def claude_denied_tools() -> set[str]:
    return {rule.removeprefix(SERVER_PREFIX) for rule in CLAUDE_PERMISSIONS["deny"] if rule.startswith(SERVER_PREFIX)}


def test_lanes_cannot_write_to_github_as_the_user() -> None:
    assert GITHUB_WRITES - claude_denied_tools() == set()


def test_lanes_keep_reading_watching_and_notifying() -> None:
    assert {"watch_pull_request", "pull_request_read", "ci_logs", "send_to_user"} - set(grouped(ALLOWED)) == set()


def test_lanes_allow_guarded_delegation() -> None:
    assert {"delegate_task", "task_cancel", "t3_thread_launch", "t3_thread_send"} - set(grouped(ALLOWED)) == set()
    assert {"t3_thread_interrupt", "t3_thread_configure", "t3_pending_request_respond"} <= claude_denied_tools()


def test_lanes_deny_the_pruned_t3_tools() -> None:
    pruned = {
        "t3_attachment_prepare_upload",
        "t3_attachment_discard",
        "t3_queue_list",
        "t3_queue_read",
        "t3_pending_request_list",
        "t3_pending_request_read",
        "t3_thread_transfers",
        "t3_theme_read",
        "list_scheduled_tasks",
        "t3_environment_read",
        "t3_environment_links",
    }
    assert pruned <= claude_denied_tools()
    assert pruned.isdisjoint(grouped(ALLOWED))


def test_lanes_cannot_drive_a_preview_page_that_may_hold_the_users_login() -> None:
    assert PREVIEW_DRIVING - claude_denied_tools() == set()


def test_lanes_keep_viewing_a_preview_page() -> None:
    assert {"preview_open", "preview_navigate", "preview_snapshot", "preview_wait_for"} - set(
        grouped(ALLOWED)
    ) == set()
