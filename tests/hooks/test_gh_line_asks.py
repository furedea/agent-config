"""An ask caused by another command on the gh line names that cause and the fix, not the remotes (#282).

A lane that joined a gh read to `git fetch`, `nix eval`, or a `cd` once took the remotes reason for the
cause. The reason now says the line is the cause and tells the caller to run gh as its own Bash call.
"""

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
pytestmark = pytest.mark.usefixtures("plain_gh_environment", "furedea_checkout")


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
