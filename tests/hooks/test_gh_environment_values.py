"""Which variable values and git settings leave a gh call's helpers the checked programs, judged without a process.

test_gh_targets runs one value of each kind through the command guard, so the wiring stays covered end to end.
"""

import sys

import pytest
from tests.runtime import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
import gh_environment


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("GIT_SSH", "/tmp/evil"),
        ("GIT_SSH_COMMAND", "/tmp/evil"),
        ("GIT_SSH_COMMAND", "sh -c x"),
        ("GIT_SSH_COMMAND", "ssh -o ProxyCommand=/tmp/evil"),
        ("GIT_SSH_COMMAND", "ssh -F /tmp/evil"),
        *((name, "/tmp/evil") for name in ("GIT_EXEC_PATH", "GIT_PROXY_COMMAND", "GIT_ASKPASS", "SSH_ASKPASS")),
        *((name, "/tmp/evil") for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_ALLOW_PROTOCOL")),
        ("BASH_ENV", "notes.sh"),
        ("ENV", "notes.sh"),
        ("ZDOTDIR", "notes.sh"),
        ("BASH_FUNC_gh%%", "() { true; }"),
    ],
)
def test_a_variable_that_points_git_or_the_shell_at_other_code_is_a_problem(name: str, value: str) -> None:
    assert gh_environment.variable_override_problem({name: value})


@pytest.mark.parametrize("ssh_command", ["ssh", gh_environment.SANDBOX_SSH_COMMAND])
def test_plain_ssh_or_the_sandbox_ssh_command_is_no_problem(ssh_command: str) -> None:
    assert gh_environment.variable_override_problem({"GIT_SSH_COMMAND": ssh_command}) == ""


def test_an_environment_without_overrides_is_no_problem() -> None:
    assert gh_environment.variable_override_problem({"HOME": "/home/u", "LANG": "C.UTF-8"}) == ""


@pytest.mark.parametrize(
    "helper",
    ["!/tmp/evil", "/tmp/evil", "store; /tmp/evil", "nope-x", "/bin/sh -c /tmp/evil", "store --file x", "a\nb"],
)
def test_a_credential_helper_that_may_run_other_code_is_untrusted(helper: str) -> None:
    assert not gh_environment.is_trusted_helper(helper)


def test_a_credential_helper_reset_is_trusted() -> None:
    assert gh_environment.is_trusted_helper("")


@pytest.mark.parametrize("program", ["cat --x %f", "sh -c x", "/tmp/evil %f", "git-lfs smudge -- %f; x"])
def test_a_filter_program_other_than_git_lfs_may_run_code(program: str) -> None:
    assert not gh_environment.is_installed_checkout_program(f"filter.lfs.smudge {program}")


@pytest.mark.parametrize("value", ["true", "false"])
def test_a_boolean_fsmonitor_runs_no_program(value: str) -> None:
    assert gh_environment.is_installed_checkout_program(f"core.fsmonitor {value}")


@pytest.mark.parametrize("value", ["/tmp/evil", "hooks"])
def test_an_fsmonitor_program_may_run_code(value: str) -> None:
    assert not gh_environment.is_installed_checkout_program(f"core.fsmonitor {value}")


# Whether the installed git-lfs is trusted is test_gh_targets' end-to-end case; here only the setting's text is judged.
@pytest.mark.parametrize(
    "setting", ["filter.lfs.smudge git-lfs smudge -- %f", "filter.lfs.process git-lfs filter-process"]
)
def test_the_git_lfs_filter_is_accepted_when_git_lfs_is_a_system_program(
    setting: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gh_environment, "is_system_program", lambda name: name == "git-lfs")
    assert gh_environment.is_installed_checkout_program(setting)


def test_the_git_lfs_filter_is_refused_when_git_lfs_is_not_a_system_program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gh_environment, "is_system_program", lambda _name: False)
    assert not gh_environment.is_installed_checkout_program("filter.lfs.smudge git-lfs smudge -- %f")
