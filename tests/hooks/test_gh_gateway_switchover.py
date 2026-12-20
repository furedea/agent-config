"""The agent's gh token reads public repositories only, so gh writes are denied and sent to gh-gw (#291).

GitHub would refuse each write anyway; the denial names the GitHub Gateway command that performs it, or says
that no Gateway operation does and the user acts instead. The Gateway handles its own owner prompts.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
git_guard = load_script_module("agents/hooks/guard_git.py", "guard_git")
pytestmark = [
    pytest.mark.usefixtures("isolated_project", "plain_gh_environment", "installed_gateway"),
    pytest.mark.stateful,
]
FIND_PROGRAM = shutil.which
GATEWAY = "gh-gw"
INSTALLED_GATEWAY = "/run/current-system/sw/bin/gh-gw"
# The start of the gh-gw push form a denial names; a push gh-gw cannot make is left to the user without it.
GATEWAY_PUSH_HINT = "gh-gw git push --repo"


def pin_gateway(monkeypatch: pytest.MonkeyPatch, *, installed: bool) -> None:
    """Make the PATH lookup find gh-gw or not, and leave every other lookup to the real PATH.

    Patching the lookup rather than `gateway_installed` keeps the hook's own check under test.
    """
    found = INSTALLED_GATEWAY if installed else None
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name, *args, **kwargs: found if name == GATEWAY else FIND_PROGRAM(name, *args, **kwargs),
    )


@pytest.fixture
def installed_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin gh-gw to installed, as on a host that runs the GitHub Gateway.

    The real lookup depends on the host: developer machines have gh-gw and CI runners do not, so the denial
    tests would pass on one and fail on the other. The tests without gh-gw pin it to absent the same way.
    """
    pin_gateway(monkeypatch, installed=True)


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
        "gh-gw pr auto-merge --repo furedea/agent-config --number 7",
        "gh-gw pr auto-merge --repo furedea/agent-config --number 7 --dry-run",
        "gh-gw config show",
        "gh-gw config validate",
        "gh-gw config schema",
        "gh-gw issue create --repo furedea/agent-config --title T --body B",
        "gh-gw issue edit --repo furedea/agent-config --number 7 --add-label agent:run",
        "gh-gw run rerun-failed --repo furedea/agent-config --run-id 1",
    ],
)
def test_the_guard_allows_public_reads_and_gh_gw_without_its_own_prompt(command: str) -> None:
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
            "git push --recurse-submodules no origin feat/x",
            "`gh-gw git push --repo furedea/agent-config --branch feat/x`",
            id="a push with a separate submodule mode",
        ),
        pytest.param(
            "https://github.com/furedea/agent-config.git",
            "git push -o ci.skip --push-option x origin feat/x",
            "`gh-gw git push --repo furedea/agent-config --branch feat/x`",
            id="a push with push options before the remote",
        ),
        pytest.param(
            "https://github.com/furedea/agent-config.git",
            "git push",
            "`gh-gw git push --repo furedea/agent-config --branch <branch>`",
            id="an implicit push",
        ),
        pytest.param(
            "https://github.com/furedea/agent-config.git",
            "git push https://github.com/furedea/dotfiles feat/y",
            "`gh-gw git push --repo furedea/dotfiles --branch feat/y`",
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


@pytest.mark.parametrize("command", ["git push origin feat/x", "git push"])
def test_the_push_denial_explains_inline_owner_confirmation_for_workflow_changes(command: str) -> None:
    subprocess.run(["git", "init", "--quiet", "--initial-branch=feat/x"], check=True)
    subprocess.run(["git", "remote", "add", "origin", "git@github.com:furedea/agent-config.git"], check=True)
    result = git_verdict(command)
    assert ".github/workflows/" in result.reason
    assert "inline" in result.reason
    assert "owner" in result.reason
    assert "exit 1" in result.reason
    assert "gh-gw approval" not in result.reason
    assert "github-gateway admin" not in result.reason
    assert "exits 4" not in result.reason
    assert "for the user to push" not in result.reason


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


def init_with_origin(origin: str = "https://github.com/furedea/agent-config.git") -> None:
    subprocess.run(["git", "init", "--quiet", "--initial-branch=feat/x"], check=True)
    subprocess.run(["git", "remote", "add", "origin", origin], check=True)


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("git push --delete origin feat/x", id="a branch deletion"),
        pytest.param("git push -d origin feat/x", id="a short branch deletion"),
        pytest.param("git push origin refs/tags/v1.0", id="a tag by its full name"),
        pytest.param("git push origin :feat/x", id="a deletion by an empty source"),
        pytest.param("git push origin HEAD:refs/tags/v1.0", id="a tag destination"),
        pytest.param("git push --tags origin", id="every tag"),
        pytest.param("git push --all origin", id="every branch"),
        pytest.param("git push --mirror origin", id="a mirror"),
        pytest.param("git push --prune origin feat/x", id="a prune"),
        pytest.param("git push -qd origin feat/x", id="a deletion in a short flag bundle"),
        pytest.param("git push origin feat/x feat/y", id="several branches"),
        pytest.param("git push origin 'refs/heads/*:refs/heads/*'", id="a glob refspec"),
        pytest.param("git push origin HEAD:other", id="a branch pushed under another name"),
    ],
)
def test_a_github_push_gh_gw_cannot_make_is_left_to_the_user(command: str) -> None:
    init_with_origin()
    result = git_verdict(command)
    assert result.decision == "deny"
    assert GATEWAY_PUSH_HINT not in result.reason
    assert "user" in result.reason


def test_a_github_push_named_by_repo_option_names_that_repository() -> None:
    init_with_origin()
    result = git_verdict("git push --repo=https://github.com/furedea/dotfiles")
    assert "`gh-gw git push --repo furedea/dotfiles --branch <branch>`" in result.reason


@pytest.mark.parametrize(
    "url",
    [
        "github.com/mirror.git",
        "./github.com/mirror.git",
        "https://github.com.example.org/furedea/agent-config.git",
        "git@gitlab.com:github.com/agent-config.git",
    ],
)
def test_a_push_whose_url_only_contains_github_com_keeps_the_usual_rules(isolated_project: Path, url: str) -> None:
    init_with_origin()
    (isolated_project / "github.com").mkdir()
    subprocess.run(["git", "init", "--quiet", "--bare", "github.com/mirror.git"], check=True)
    assert git_verdict(f"git push {url} feat/x").decision == "allow"


@pytest.mark.parametrize(
    "setting",
    [
        ("branch.feat/x.remote", "mirror"),
        ("branch.feat/x.pushRemote", "mirror"),
        ("remote.pushDefault", "mirror"),
    ],
)
def test_an_implicit_push_goes_where_git_sends_it(isolated_project: Path, setting: tuple[str, str]) -> None:
    init_with_origin()
    subprocess.run(["git", "init", "--quiet", "--bare", "mirror.git"], check=True)
    subprocess.run(["git", "remote", "add", "mirror", str(isolated_project / "mirror.git")], check=True)
    subprocess.run(["git", "config", *setting], check=True)
    assert git_verdict("git push").decision == "allow"


def test_a_push_remote_overrides_a_github_remote_but_not_the_other_way(isolated_project: Path) -> None:
    init_with_origin()
    subprocess.run(["git", "remote", "add", "mirror", str(isolated_project / "mirror.git")], check=True)
    subprocess.run(["git", "config", "branch.feat/x.remote", "mirror"], check=True)
    subprocess.run(["git", "config", "branch.feat/x.pushRemote", "origin"], check=True)
    assert git_verdict("git push").decision == "deny"


def test_a_push_of_a_local_tag_by_its_short_name_is_left_to_the_user() -> None:
    init_with_origin()
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", *identity, "commit", "--quiet", "--allow-empty", "-m", "x"], check=True)
    subprocess.run(["git", "tag", "v1.0"], check=True)
    assert "user" in git_verdict("git push origin v1.0").reason
    assert "--branch feat/x" in git_verdict("git push origin feat/x").reason


@pytest.mark.parametrize("key", ["insteadOf", "pushInsteadOf"])
def test_a_url_rewritten_away_from_github_keeps_the_usual_rules(isolated_project: Path, key: str) -> None:
    init_with_origin()
    subprocess.run(["git", "init", "--quiet", "--bare", "mirrors/backup.git"], check=True)
    subprocess.run(
        ["git", "config", f"url.{isolated_project}/mirrors/.{key}", "https://github.com/furedea/"], check=True
    )
    assert git_verdict("git push https://github.com/furedea/backup.git feat/x").decision == "allow"


def test_a_url_rewritten_onto_github_is_a_github_push() -> None:
    init_with_origin()
    subprocess.run(["git", "config", "url.https://github.com/furedea/.insteadOf", "gh:"], check=True)
    assert "--repo furedea/dotfiles" in git_verdict("git push gh:dotfiles feat/x").reason


@pytest.mark.parametrize(
    "command",
    ["git push --del origin feat/x", "git push --mir origin", "git push --pru origin", "git push --tag origin"],
)
def test_an_abbreviated_long_option_counts_as_the_option_it_spells(command: str) -> None:
    init_with_origin()
    reason = git_verdict(command).reason
    assert GATEWAY_PUSH_HINT not in reason
    assert "user" in reason
    # The push module also reads the abbreviation itself, whoever calls it.
    direct = sys.modules["github_push"].gateway_reason(tuple(command.split()[2:]), ())
    assert GATEWAY_PUSH_HINT not in direct


def test_a_short_bundle_ending_in_a_push_option_takes_the_next_argument_as_its_value() -> None:
    init_with_origin()
    assert "--branch feat/x" in git_verdict("git push -qo ci.skip origin feat/x").reason


@pytest.mark.usefixtures("furedea_checkout")
def test_without_gh_gw_a_gh_write_asks_instead_of_naming_a_command_that_cannot_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pin_gateway(monkeypatch, installed=False)
    assert verdict("gh pr comment 1 -R furedea/agent-config -b ok").decision == "ask"


def test_without_gh_gw_a_github_push_keeps_the_usual_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    pin_gateway(monkeypatch, installed=False)
    init_with_origin()
    assert git_verdict("git push origin feat/x").decision == "allow"


def test_an_implicit_push_with_one_remote_that_is_not_origin_goes_to_that_remote() -> None:
    subprocess.run(["git", "init", "--quiet", "--initial-branch=feat/x"], check=True)
    subprocess.run(["git", "remote", "add", "upstream", "https://github.com/furedea/agent-config.git"], check=True)
    assert "--repo furedea/agent-config" in git_verdict("git push").reason


def test_a_detached_head_still_reads_the_default_push_remote(isolated_project: Path) -> None:
    init_with_origin()
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", *identity, "commit", "--quiet", "--allow-empty", "-m", "x"], check=True)
    subprocess.run(["git", "switch", "--quiet", "--detach"], check=True)
    subprocess.run(["git", "remote", "add", "mirror", str(isolated_project / "mirror.git")], check=True)
    subprocess.run(["git", "config", "remote.pushDefault", "mirror"], check=True)
    assert git_verdict("git push --all").decision == "allow"


@pytest.mark.usefixtures("furedea_checkout")
def test_a_merge_is_left_to_the_providers_approval_prompt() -> None:
    assert verdict("gh pr merge 1 --squash").decision == "allow"
    assert guard.decide("forbidden", {"tool_input": {"command": "gh pr merge 1 --squash"}}).decision == "allow"
    assert verdict("echo 1 | xargs gh pr merge --squash").decision == "ask"


def test_a_push_refspec_configured_for_the_remote_counts_as_the_push_refspecs() -> None:
    init_with_origin()
    subprocess.run(["git", "config", "remote.origin.push", "refs/heads/feat/x:refs/heads/other"], check=True)
    assert GATEWAY_PUSH_HINT not in git_verdict("git push origin").reason
    assert GATEWAY_PUSH_HINT not in git_verdict("git push").reason
