"""Read-only gh forms run unprompted, also behind a benign environment prefix (#197).

The shared prefixes already list the read-only gh forms; what escalated them was the line judgement:
a prefix assignment such as GH_PAGER=cat made the whole line count as changing gh's environment.
Only pager and colour/terminal assignments with locked literal values are exempt there, and every
gh effect, target, and secret check still decides the call itself.
"""

import json
import shutil

import pytest
from tests.generated_rules import decide, policy_rules
from tests.runtime import REPO_ROOT, load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
pytestmark = [
    pytest.mark.usefixtures("isolated_project", "plain_gh_environment", "installed_gateway"),
    pytest.mark.stateful,
]
FIND_PROGRAM = shutil.which
GATEWAY = "gh-gw"
INSTALLED_GATEWAY = "/run/current-system/sw/bin/gh-gw"


@pytest.fixture
def installed_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin gh-gw to installed, as on a host that runs the GitHub Gateway, so write denials are deterministic."""
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name, *args, **kwargs: INSTALLED_GATEWAY if name == GATEWAY else FIND_PROGRAM(name, *args, **kwargs),
    )


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(
            "gh pr list --repo furedea/agent-config --state open --json number,title --jq '.[].number'",
            id="pr list with json and jq",
        ),
        pytest.param(
            "gh pr view 197 --repo furedea/agent-config --json state,title --jq .state", id="pr view with json"
        ),
        pytest.param("gh pr checks 197 --repo furedea/agent-config", id="pr checks"),
        pytest.param("gh pr diff 197 --repo furedea/agent-config", id="pr diff"),
        pytest.param("gh issue view 197 --repo furedea/agent-config --json state,title --jq .state", id="issue view"),
        pytest.param(
            "gh issue list --repo furedea/agent-config --state open --limit 5 --json number --jq '.[].number'",
            id="issue list",
        ),
        pytest.param(
            "gh run view 123456 --repo furedea/agent-config --job 789 --log-failed", id="run view failed logs"
        ),
        pytest.param("gh repo view furedea/agent-config", id="repo view"),
        pytest.param("gh repo view --json nameWithOwner --jq .nameWithOwner", id="repo view json"),
        pytest.param("gh api repos/furedea/agent-config/issues/197 --jq .title", id="api read with jq"),
    ],
)
def test_read_only_gh_forms_run_without_review(command: str) -> None:
    result = guard.decide("allowed", {"tool_input": {"command": command}})
    assert result.decision == "allow", result.reason


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(
            "GH_PAGER=cat gh pr list --repo furedea/agent-config --state open --json number --jq '.[].number'",
            id="GH_PAGER=cat pr list",
        ),
        pytest.param(
            "GH_PAGER=cat gh pr view 197 --repo furedea/agent-config --json state", id="GH_PAGER=cat pr view"
        ),
        pytest.param("GH_PAGER=cat gh pr checks 197 --repo furedea/agent-config", id="GH_PAGER=cat pr checks"),
        pytest.param("GH_PAGER=cat gh pr diff 197 --repo furedea/agent-config", id="GH_PAGER=cat pr diff"),
        pytest.param(
            "GH_PAGER=cat gh issue view 197 --repo furedea/agent-config --json state,title --jq .state",
            id="GH_PAGER=cat issue view",
        ),
        pytest.param(
            "GH_PAGER=cat gh issue list --repo furedea/agent-config --limit 5 --json number",
            id="GH_PAGER=cat issue list",
        ),
        pytest.param(
            "GH_PAGER=cat gh run view 123456 --repo furedea/agent-config --job 789 --log-failed",
            id="GH_PAGER=cat run view",
        ),
        pytest.param("GH_PAGER=cat gh repo view furedea/agent-config", id="GH_PAGER=cat repo view"),
        pytest.param("PAGER=cat gh pr list --repo furedea/agent-config", id="PAGER=cat"),
        pytest.param("GIT_PAGER=cat gh pr list --repo furedea/agent-config", id="GIT_PAGER=cat"),
        pytest.param("GH_PAGER= gh pr list --repo furedea/agent-config", id="empty GH_PAGER"),
        pytest.param("GH_PAGER='' gh pr list --repo furedea/agent-config", id="quoted empty GH_PAGER"),
        pytest.param('GH_PAGER="cat" gh pr list --repo furedea/agent-config', id="double-quoted cat"),
        pytest.param("GH_PAGER='cat' gh pr list --repo furedea/agent-config", id="single-quoted cat"),
        pytest.param("GH_PAGER=/bin/cat gh pr list --repo furedea/agent-config", id="absolute cat"),
        pytest.param("NO_COLOR=1 gh pr list --repo furedea/agent-config", id="NO_COLOR"),
        pytest.param("TERM=dumb gh pr list --repo furedea/agent-config", id="TERM=dumb"),
        pytest.param(
            "NO_COLOR=1 TERM=dumb GH_PAGER=cat gh pr list --repo furedea/agent-config --json number",
            id="several benign assignments",
        ),
        pytest.param("GH_PAGER=cat /opt/homebrew/bin/gh pr list --repo furedea/agent-config", id="gh invoked by path"),
        pytest.param("GH_PAGER=cat command gh pr list --repo furedea/agent-config", id="behind command"),
        pytest.param("GH_PAGER=cat gh pr list --repo furedea/agent-config | head -5", id="in a pipeline"),
        pytest.param(
            "GH_PAGER=cat gh pr list -R furedea/agent-config && GH_PAGER=cat gh pr view 197 -R furedea/agent-config",
            id="two prefixed calls in a list",
        ),
    ],
)
def test_read_only_gh_behind_a_benign_env_prefix_runs_without_review(command: str) -> None:
    result = guard.decide("allowed", {"tool_input": {"command": command}})
    assert result.decision == "allow", result.reason


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("GH_PAGER=evil gh pr list --repo furedea/agent-config", id="an unlisted pager program"),
        pytest.param("GH_PAGER=/tmp/evil gh pr list --repo furedea/agent-config", id="a pager path off PATH"),
        pytest.param("GH_PAGER=less gh pr list --repo furedea/agent-config", id="a pager other than cat"),
        pytest.param('GH_PAGER="cat -n" gh pr list --repo furedea/agent-config', id="a pager with flags"),
        pytest.param("GH_PAGER=$PAGER_CMD gh pr list --repo furedea/agent-config", id="a pager known at run time"),
        pytest.param("GH_PAGER+=cat gh pr list --repo furedea/agent-config", id="an append assignment"),
        pytest.param(
            "GH_PAGER=cat GH_PAGER+=cat gh pr list --repo furedea/agent-config", id="a benign assignment then append"
        ),
        pytest.param(
            "GH_PAGER=$(printf cat) gh pr list --repo furedea/agent-config", id="a pager from a substitution"
        ),
        pytest.param(
            "GH_PAGER=cat GH_PAGER=evil gh pr list --repo furedea/agent-config", id="a repeated assignment ending evil"
        ),
        pytest.param("GH_TOKEN=x gh pr list --repo furedea/agent-config", id="a token assignment"),
        pytest.param("GH_HOST=example.com gh pr list --repo furedea/agent-config", id="a host assignment"),
        pytest.param("GH_REPO=furedea/agent-config gh pr list", id="a repository assignment"),
        pytest.param("GH_CONFIG_DIR=/tmp/gh gh pr list --repo furedea/agent-config", id="a config assignment"),
        pytest.param("PATH=/tmp/bin gh pr list --repo furedea/agent-config", id="a PATH assignment"),
        pytest.param("GIT_SSH_COMMAND=evil gh pr list --repo furedea/agent-config", id="a transport assignment"),
        pytest.param("BASH_ENV=/tmp/x gh pr list --repo furedea/agent-config", id="a startup file assignment"),
        pytest.param("LESSOPEN=evil gh pr list --repo furedea/agent-config", id="a less filter assignment"),
        pytest.param("LESS=-make gh pr list --repo furedea/agent-config", id="a less options assignment"),
        pytest.param("GH_FORCE_TTY=1 gh pr list --repo furedea/agent-config", id="a forced terminal assignment"),
        pytest.param("TERM=$TERM gh pr list --repo furedea/agent-config", id="a run-time TERM"),
        pytest.param("TERM='xterm 256' gh pr list --repo furedea/agent-config", id="a TERM with a space"),
        pytest.param("TERM=../xterm gh pr list --repo furedea/agent-config", id="a TERM with a slash"),
        pytest.param("NO_COLOR=$COLORS gh pr list --repo furedea/agent-config", id="a run-time NO_COLOR"),
        pytest.param("SOME_FLAG=1 gh pr list --repo furedea/agent-config", id="an unlisted assignment name"),
        pytest.param("local_flag=1 gh pr list --repo furedea/agent-config", id="a lowercase prefix assignment"),
        pytest.param("GH_PAGER=cat echo hi; gh pr list --repo furedea/agent-config", id="a prefix on another command"),
        pytest.param("GH_PAGER=cat; gh pr list --repo furedea/agent-config", id="a separate assignment statement"),
        pytest.param("export GH_PAGER=cat; gh pr list --repo furedea/agent-config", id="an exported assignment"),
        pytest.param("env GH_PAGER=cat gh pr list --repo furedea/agent-config", id="behind the env wrapper"),
    ],
)
def test_a_line_whose_environment_change_is_not_benign_still_asks(command: str) -> None:
    result = guard.decide("allowed", {"tool_input": {"command": command}})
    assert result.decision == "ask", result.reason
    assert "sets variables" in result.reason


def test_a_benign_prefix_inside_a_function_body_still_asks() -> None:
    result = guard.decide(
        "allowed", {"tool_input": {"command": "f(){ GH_PAGER=cat gh pr list --repo furedea/agent-config; }; f"}}
    )
    assert result.decision == "ask", result.reason


@pytest.mark.parametrize(
    ("command", "gateway"),
    [
        pytest.param(
            "GH_PAGER=cat gh pr create -R furedea/agent-config -H feat/x -t T -b B",
            "gh-gw pr create",
            id="pr create",
        ),
        pytest.param("GH_PAGER=cat gh pr edit 1 -R furedea/agent-config -t T", "gh-gw pr edit", id="pr edit"),
        pytest.param(
            "GH_PAGER=cat gh pr comment 1 -R furedea/agent-config -b ok", "gh-gw pr comment", id="pr comment"
        ),
        pytest.param(
            "GH_PAGER=cat gh issue create -R furedea/agent-config -t T -b B",
            "gh-gw issue create",
            id="issue create",
        ),
        pytest.param(
            "GH_PAGER=cat gh issue comment 1 -R furedea/agent-config -b ok",
            "gh-gw issue comment",
            id="issue comment",
        ),
        pytest.param(
            "GH_PAGER=cat gh api repos/furedea/agent-config/issues -X POST -f title=x",
            "gh-gw issue create",
            id="api POST with a field",
        ),
        pytest.param(
            "GH_PAGER=cat gh run rerun 123 --failed -R furedea/agent-config",
            "gh-gw run rerun-failed",
            id="run rerun",
        ),
    ],
)
def test_a_mutation_the_gateway_performs_is_denied_behind_a_benign_prefix(command: str, gateway: str) -> None:
    result = guard.decide("allowed", {"tool_input": {"command": command}})
    assert result.decision == "deny", result.reason
    assert f"`{gateway}" in result.reason
    assert "public repositories" in result.reason


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("GH_PAGER=cat gh pr close 1 -R furedea/agent-config", id="pr close"),
        pytest.param("GH_PAGER=cat gh pr review 1 -R furedea/agent-config --approve", id="pr review"),
        pytest.param("GH_PAGER=cat gh issue close 1 -R furedea/agent-config", id="issue close"),
    ],
)
def test_a_mutation_no_gateway_operation_performs_is_denied_behind_a_benign_prefix(command: str) -> None:
    result = guard.decide("allowed", {"tool_input": {"command": command}})
    assert result.decision == "deny", result.reason
    assert "no gh-gw operation" in result.reason


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("GH_PAGER=cat gh pr view 1 -R furedea/agent-config --web", id="a read opening the browser"),
        pytest.param("GH_PAGER=cat gh pr view 1 -R furedea/agent-config -w", id="a read opening the browser short"),
        pytest.param("GH_PAGER=cat gh api -X DELETE repos/furedea/agent-config/issues/1", id="api delete by method"),
        pytest.param(
            "GH_PAGER=cat gh api -H 'X-HTTP-Method-Override: DELETE' repos/furedea/agent-config/issues/1",
            id="api delete by header override",
        ),
        pytest.param("GH_PAGER=cat gh api repos/furedea/agent-config --input body.json", id="api post by input"),
        pytest.param("GH_PAGER=cat gh issue delete 1 -R furedea/agent-config", id="issue delete"),
    ],
)
def test_a_mutation_or_browser_read_behind_a_benign_prefix_still_asks(command: str) -> None:
    result = guard.decide("allowed", {"tool_input": {"command": command}})
    assert result.decision == "ask", result.reason


def test_mutating_gh_prefixes_never_decide_allow() -> None:
    """Forms with no allow prefix stay with the provider's ask/deny prefixes, benign prefix or not."""
    rules = policy_rules(json.loads((REPO_ROOT / "agents/command_permissions.json").read_text())["rules"])
    expected = {
        ("gh", "pr", "merge"): "ask",
        ("gh", "release"): "ask",
        ("gh", "auth"): "deny",
        ("gh", "secret"): "deny",
        ("gh", "variable", "set"): "deny",
        ("gh", "repo", "create"): "deny",
        ("gh", "issue", "delete"): "deny",
    }
    for words, decision in expected.items():
        assert decide(rules, words) == decision, words
