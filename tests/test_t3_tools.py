"""Agent lanes cannot call the T3 Code tools that write as the user or reach beyond the lane."""

import json
import re
import shutil
from pathlib import Path

import pytest

from tests.runtime import REPO_ROOT

POLICY = json.loads((REPO_ROOT / "agents/t3_tools.json").read_text())
CLAUDE_PERMISSIONS = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["permissions"]
SERVER_PREFIX = f"mcp__{POLICY['server']}__"
TOOL_NAME_PATTERN = re.compile(r"^\t([a-z][a-z0-9_]*): tool\(\[", re.MULTILINE)
TOOLS_TABLE_START = "const T3_MCP_TOOLS = {"
TOOLS_TABLE_END = "const T3_MCP_TOOL_NAMES"


def grouped(decision: str) -> list[str]:
    return [tool for tools in POLICY[decision].values() for tool in tools]


def classified_tools() -> list[str]:
    return grouped("denied") + grouped("allowed")


def installed_t3_tool_names() -> set[str] | None:
    """Read the tool table from the installed T3 Code server bundle, or None when it is not found."""
    executable = shutil.which("t3")
    if executable is None:
        return None
    completions = Path(executable).resolve().parents[1] / "share/zsh/site-functions/_t3"
    if not completions.exists():
        return None
    package = completions.resolve().parents[3]
    bundles = list((package / "libexec/t3code/apps/server/dist").glob("WorkflowStore-*.mjs"))
    for bundle in bundles:
        source = bundle.read_text()
        if TOOLS_TABLE_START in source:
            table = source.split(TOOLS_TABLE_START, 1)[1].split(TOOLS_TABLE_END, 1)[0]
            return set(TOOL_NAME_PATTERN.findall(table))
    return None


def test_every_classified_tool_has_exactly_one_decision() -> None:
    tools = classified_tools()
    assert sorted(tools) == sorted(set(tools))


def test_claude_denies_exactly_the_denied_t3_tools() -> None:
    denied = {rule for rule in CLAUDE_PERMISSIONS["deny"] if rule.startswith(SERVER_PREFIX)}
    assert denied == {SERVER_PREFIX + tool for tool in grouped("denied")}


def test_claude_denies_no_t3_tool_it_allows() -> None:
    allowed = {SERVER_PREFIX + tool for tool in grouped("allowed")}
    assert allowed.isdisjoint(CLAUDE_PERMISSIONS["deny"])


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
    assert tool in grouped("allowed")


def test_every_tool_the_installed_t3_exposes_is_classified() -> None:
    installed = installed_t3_tool_names()
    if installed is None:
        pytest.skip("the installed T3 Code bundle is not readable; update agents/t3_tools.json by hand")
    classified = set(classified_tools())
    assert (installed - classified, classified - installed) == (set(), set())
