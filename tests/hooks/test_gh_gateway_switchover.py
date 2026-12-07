"""The agent's gh token reads public repositories only, so gh writes are denied and sent to gh-gw (#291).

GitHub would refuse each write anyway; the denial names the GitHub Gateway command that performs it, or says
that no Gateway operation does and the user acts instead. Reads, and gh-gw itself, keep running unprompted.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
git_guard = load_script_module("agents/hooks/guard_git.py", "guard_git")
pytestmark = pytest.mark.usefixtures("isolated_project", "plain_gh_environment")

RESOLVE = 'mutation{resolveReviewThread(input:{threadId:"PRRT_kwDOVVcfb863Y9LM"}){thread{id}}}'


def verdict(command: str):  # noqa: ANN201 - the guard's Verdict type is loaded at run time
    return guard.decide("allowed", {"tool_input": {"command": command}})


def git_verdict(command: str):  # noqa: ANN201 - the guard's Verdict type is loaded at run time
    return git_guard.decide({"tool_input": {"command": command}})


@pytest.mark.usefixtures("furedea_checkout")
@pytest.mark.parametrize(
    ("command", "gateway"),
    [
        pytest.param(
            "gh pr create -R furedea/agent-config -H feat/x -t 'feat: x' -b body", "gh-gw pr create", id="a PR"
        ),
        pytest.param("gh pr edit 1 -R furedea/agent-config -t 'fix: y'", "gh-gw pr edit", id="a PR edit"),
        pytest.param("gh pr ready 1 -R furedea/agent-config", "gh-gw pr edit", id="a ready PR"),
        pytest.param("gh pr comment 1 -R furedea/agent-config -b ok", "gh-gw pr comment", id="a PR comment"),
        pytest.param("gh issue create -R furedea/agent-config -t T -b B", "gh-gw issue create", id="an Issue"),
        pytest.param("gh issue edit 1 -R furedea/agent-config -t T", "gh-gw issue edit", id="an Issue edit"),
        pytest.param("gh issue comment 1 -R furedea/agent-config -b ok", "gh-gw issue comment", id="an Issue comment"),
        pytest.param(
            "gh api repos/furedea/agent-config/issues/comments/9 -X PATCH -f body=ok",
            "gh-gw comment edit",
            id="a comment edit",
        ),
        pytest.param(
            "gh api repos/furedea/agent-config/issues/1/labels -f 'labels[]=bug'",
            "gh-gw issue edit",
            id="a label added to an Issue",
        ),
        pytest.param(
            "gh api repos/furedea/agent-config/pulls/1/comments/9/replies -f body=Fixed",
            "gh-gw review-thread reply",
            id="a review reply",
        ),
        pytest.param(
            f"gh api graphql -f query='{RESOLVE}'",
            "gh-gw review-thread resolve",
            id="a thread resolution",
        ),
        pytest.param(
            "gh run rerun 123 --failed -R furedea/agent-config", "gh-gw run rerun-failed", id="a rerun of failed jobs"
        ),
    ],
)
def test_a_gh_write_the_gateway_performs_is_denied_with_its_gh_gw_command(command: str, gateway: str) -> None:
    result = verdict(command)
    assert result.decision == "deny"
    assert f"`{gateway}" in result.reason
    assert "public repositories" in result.reason


@pytest.mark.usefixtures("furedea_checkout")
@pytest.mark.parametrize(
    "command",
    [
        pytest.param("gh pr close 1 -R furedea/agent-config", id="a PR close"),
        pytest.param("gh pr review 1 -R furedea/agent-config --approve", id="an approval"),
        pytest.param("gh label create bug -R furedea/agent-config", id="a label"),
        pytest.param("gh run cancel 123 -R furedea/agent-config", id="a run cancel"),
        pytest.param(
            "gh api graphql -f query='mutation{unresolveReviewThread(input:{threadId:\"PRRT_x\"}){thread{id}}}'",
            id="a thread unresolution",
        ),
    ],
)
def test_a_gh_write_no_gateway_operation_performs_is_denied_and_left_to_the_user(command: str) -> None:
    result = verdict(command)
    assert result.decision == "deny"
    assert "no gh-gw operation" in result.reason
    assert "user" in result.reason


@pytest.mark.usefixtures("furedea_checkout")
def test_a_write_to_another_owner_is_denied_the_same_way() -> None:
    assert verdict("gh issue comment 1 -R other/project -b ok").decision == "deny"


@pytest.mark.usefixtures("furedea_checkout")
@pytest.mark.parametrize(
    "command",
    [
        "gh pr view 1 -R furedea/agent-config --json state",
        "gh pr checks 1 --watch",
        "gh run view 123 --log-failed",
        "gh api repos/furedea/agent-config/pulls/1/comments --paginate",
        "gh run download 123 -R furedea/agent-config -D artifacts",
        "gh-gw pr create --repo furedea/agent-config --title T --body-file - --base main --head feat/x",
        "gh-gw run rerun-failed --repo furedea/agent-config --run-id 1",
    ],
)
def test_public_reads_and_gh_gw_still_run_without_a_prompt(command: str) -> None:
    assert verdict(command).decision == "allow"


@pytest.mark.parametrize(
    ("origin", "command", "gateway"),
    [
        pytest.param(
            "https://github.com/furedea/agent-config.git",
            "git push origin feat/x",
            "`gh-gw git push --repo furedea/agent-config --branch feat/x`",
            id="a branch to an HTTPS origin",
        ),
        pytest.param(
            "git@github.com:furedea/agent-config.git",
            "git push --force-with-lease --force-if-includes origin feat/x",
            "`gh-gw git push --repo furedea/agent-config --branch feat/x`",
            id="a leased push to an SSH origin",
        ),
        pytest.param(
            "https://github.com/furedea/agent-config.git",
            "git push",
            "`gh-gw git push --repo furedea/agent-config --branch <branch>`",
            id="an implicit push",
        ),
        pytest.param(
            "https://github.com/furedea/agent-config.git",
            "git push https://github.com/furedea/dotfiles HEAD:feat/y",
            "`gh-gw git push --repo furedea/dotfiles --branch <branch>`",
            id="a push to a GitHub URL",
        ),
    ],
)
def test_a_push_to_github_is_denied_with_its_gh_gw_command(origin: str, command: str, gateway: str) -> None:
    subprocess.run(["git", "init", "--quiet", "--initial-branch=feat/x"], check=True)
    subprocess.run(["git", "remote", "add", "origin", origin], check=True)
    result = git_verdict(command)
    assert result.decision == "deny"
    assert gateway in result.reason
    assert ".github/workflows/" in result.reason


def test_a_push_to_a_local_repository_keeps_the_usual_git_rules(isolated_project: Path) -> None:
    subprocess.run(["git", "init", "--quiet", "--bare", "mirror.git"], check=True)
    subprocess.run(["git", "init", "--quiet"], check=True)
    subprocess.run(["git", "remote", "add", "mirror", str(isolated_project / "mirror.git")], check=True)
    assert git_verdict("git push mirror feat/x").decision == "allow"
    assert git_verdict("git push ./mirror.git feat/x").decision == "allow"
    assert "force-push" in git_verdict("git push --force mirror feat/x").reason


@pytest.mark.usefixtures("furedea_checkout")
def test_a_project_listing_rule_cannot_lift_the_denial(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys.modules["command_objections"], "is_listed", lambda _candidate, _rules: True)
    assert verdict("gh pr comment 1 -R furedea/agent-config -b ok").decision == "deny"


@pytest.mark.parametrize("command", ["gh stack submit --auto", "gh stack push", "gh stack sync"])
def test_a_stack_push_is_denied_with_the_gh_gw_forms(command: str) -> None:
    result = guard.decide("forbidden", {"tool_input": {"command": command}})
    assert result.decision == "deny"
    assert "gh-gw git push" in result.reason
