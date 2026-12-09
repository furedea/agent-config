"""An ask caused by another command on the gh line names that cause and the fix, not the remotes (#282).

A lane that joined a gh read to `git fetch`, `nix eval`, or a `cd` once took the remotes reason for the
cause. The reason now says the line is the cause and tells the caller to run gh as its own Bash call.
Here gh's configuration lies where an agent may write it; test_gh_protected_config covers the other case.
"""

import json
from pathlib import Path

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
pytestmark = [
    pytest.mark.usefixtures("plain_gh_environment", "furedea_checkout", "unprotected_gh_config"),
    pytest.mark.stateful,
]


@pytest.fixture
def unprotected_gh_config(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Declare no path that holds gh's configuration, whatever GH_CONFIG_DIR the environment names."""
    declaration = tmp_path_factory.mktemp("rules") / "write_protected_paths.json"
    entry = {"path": str(Path.home() / ".claude"), "kind": "directory", "purpose": "harness"}
    declaration.write_text(json.dumps({"version": 1, "paths": [entry]}))
    monkeypatch.setenv("AGENT_WRITE_PROTECTED_PATHS", str(declaration))


@pytest.mark.usefixtures("furedea_checkout")
@pytest.mark.parametrize(
    "command",
    [
        pytest.param("git fetch -q origin && gh issue list --repo furedea/agent-config", id="git fetch"),
        pytest.param("nix eval --raw .#x; gh issue list --repo furedea/agent-config", id="nix eval"),
        pytest.param("cd $TMPDIR && gh pr view 1 --repo furedea/agent-config --json body", id="cd to a run-time path"),
    ],
)
def test_an_ask_caused_by_another_command_names_that_cause_and_the_fix(command: str) -> None:
    verdict = guard.decide("allowed", {"tool_input": {"command": command}})
    assert verdict.decision == "ask"
    assert "another command on the line" in verdict.reason
    assert "own Bash call" in verdict.reason
    assert "remotes" not in verdict.reason


@pytest.mark.parametrize("pinned_host", [None, "github.com"])
def test_a_named_repository_still_asks_beside_a_command_that_may_rewrite_gh_configuration(
    pinned_host: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kept deliberately (#282) while an agent may write gh's configuration, also with GH_HOST pinned to github.com.

    Pinning settles the host, because go-gh's DefaultHost reads GH_HOST before the configuration. It does not
    settle the request: the configuration's `http_unix_socket` sends gh's HTTP traffic, the token included, to a
    local socket whatever the host is, and a program on the same line may write that key after the hook looked.
    """
    if pinned_host:
        monkeypatch.setenv("GH_HOST", pinned_host)
    source = "nix eval --raw .#x; gh issue list --repo furedea/agent-config"
    verdict = guard.decide("allowed", {"tool_input": {"command": source}})
    assert verdict.decision == "ask"
    assert "another command on the line" in verdict.reason
    alone = guard.decide("allowed", {"tool_input": {"command": "gh issue list --repo furedea/agent-config"}})
    assert alone.decision == "allow"
