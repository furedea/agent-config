"""Agent lanes cannot call the T3 Code tools that write as the user or reach beyond the lane."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.runtime import REPO_ROOT

POLICY = json.loads((REPO_ROOT / "agents/t3_tools.json").read_text())
CLAUDE_PERMISSIONS = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["permissions"]
ANTIGRAVITY_PERMISSIONS = json.loads((REPO_ROOT / "agents/antigravity/settings.json").read_text())["permissions"]
SERVER_PREFIX = f"mcp__{POLICY['server']}__"
ANTIGRAVITY_PREFIX = f"mcp({POLICY['server']}/"
TOOL_NAME_PATTERN = re.compile(r"^\t([a-z][a-z0-9_]*): tool\(\[", re.MULTILINE)
NOT_INSTALLED = "T3 Code is not installed here; compare agents/t3_tools.json by hand when upgrading T3"
DENIED = "denied"
ALLOWED = "allowed"
TOOL_DEFINITION_PATTERN = re.compile(r'^const \w+ = make\$\d+\("([a-z][a-z0-9_]*)", \{', re.MULTILINE)
TOOLS_TABLE_START = "const T3_MCP_TOOLS = {"
TOOLS_TABLE_END = "const T3_MCP_TOOL_NAMES"


def grouped(decision: str) -> list[str]:
    return [tool for tools in POLICY[decision].values() for tool in tools]


def classified_tools() -> list[str]:
    return grouped(DENIED) + grouped(ALLOWED)


def installed_t3_tool_names() -> set[str]:
    """Collect tool names from the installed T3 Code bundle; fail when `t3` is there but unreadable.

    The presentation table lists every tool T3 labels, and the server's own definitions list the tools it
    registers; their union catches a tool that appears in only one of them.
    """
    executable = shutil.which("t3")
    assert executable is not None
    completions = Path(executable).resolve().parents[1] / "share/zsh/site-functions/_t3"
    dist = completions.resolve().parents[3] / "libexec/t3code/apps/server/dist"
    sources = [bundle.read_text() for bundle in dist.glob("*.mjs")]
    tables = [source for source in sources if TOOLS_TABLE_START in source]
    definitions = [bundle.read_text() for bundle in dist.glob("server-*.mjs")]
    assert tables and definitions, "the T3 Code bundle layout changed; update installed_t3_tool_names"
    defined = {name for source in definitions for name in TOOL_DEFINITION_PATTERN.findall(source)}
    assert defined, "the T3 Code tool definitions changed shape; update TOOL_DEFINITION_PATTERN"
    table = tables[0].split(TOOLS_TABLE_START, 1)[1].split(TOOLS_TABLE_END, 1)[0]
    return set(TOOL_NAME_PATTERN.findall(table)) | defined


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


def test_every_tool_the_installed_t3_exposes_is_classified() -> None:
    if shutil.which("t3") is None:
        pytest.skip(NOT_INSTALLED)
    installed = installed_t3_tool_names()
    classified = set(classified_tools())
    assert (installed - classified, classified - installed) == (set(), set())


def test_the_installed_t3_is_the_version_the_classification_was_made_for() -> None:
    if shutil.which("t3") is None:
        pytest.skip(NOT_INSTALLED)
    output = subprocess.run(["t3", "--version"], check=True, capture_output=True, text=True, timeout=30).stdout
    assert output.strip().removeprefix("t3 v") == POLICY["t3_version"], "reclassify the tools, then update t3_version"


@pytest.mark.parametrize(
    "tool", ["preview_act", "preview_evaluate", "preview_dialog", "preview_upload", "preview_type"]
)
def test_lanes_cannot_drive_a_preview_page_that_may_hold_the_users_login(tool: str) -> None:
    assert SERVER_PREFIX + tool in CLAUDE_PERMISSIONS["deny"]


@pytest.mark.parametrize("tool", ["preview_open", "preview_navigate", "preview_snapshot", "preview_wait_for"])
def test_lanes_keep_viewing_a_preview_page(tool: str) -> None:
    assert tool in grouped(ALLOWED)
