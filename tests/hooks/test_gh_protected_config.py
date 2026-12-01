"""A literal --repo read may share its line with other commands once agents cannot write gh's configuration (#289).

Another command on the line could otherwise write gh's config.yml after the hook read it: an alias, or an
`http_unix_socket` that sends the request and token to a local socket (#282). With GH_CONFIG_DIR inside a
declared write-protected path, no agent can write that configuration, and the rest of what gh reads for such a
call comes from the environment, which an assignment on the line would change and which therefore still asks.
"""

import json
import sys
from pathlib import Path

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
# The gh environment module the guard itself imported, so a patch reaches the code under test.
gh_environment = sys.modules["command_objections"].gh_policy.gh_environment
pytestmark = pytest.mark.usefixtures("plain_gh_environment", "furedea_checkout")

FETCH_THEN_READ = "git fetch -q origin && gh issue list --repo furedea/agent-config"
JOINED_READS = [
    pytest.param(FETCH_THEN_READ, id="git fetch"),
    pytest.param("nix eval --raw .#x; gh pr view 12 --repo furedea/agent-config", id="nix eval"),
    pytest.param("cd $TMPDIR && gh pr view 1 --repo furedea/agent-config --json body", id="cd to a run-time path"),
]


def decide(command: str, provider: str | None = None) -> str:
    """Claude calls the guard directly with no provider field; every adapter names its provider."""
    payload = {"tool_input": {"command": command}} | ({"provider": provider} if provider else {})
    return guard.decide("allowed", payload).decision


@pytest.fixture
def protected(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The declared directory gh reads its configuration from, outside the working tree as on the host."""
    root = tmp_path_factory.mktemp("agent-harness")
    directory = root / "gh"
    directory.mkdir()
    (directory / "config.yml").write_text("git_protocol: https\n")
    declaration = root / "write_protected_paths.json"
    entry = {"path": str(directory), "kind": "directory", "purpose": "gh-config"}
    declaration.write_text(json.dumps({"version": 1, "paths": [entry]}))
    monkeypatch.setenv("AGENT_WRITE_PROTECTED_PATHS", str(declaration))
    monkeypatch.setenv("GH_CONFIG_DIR", str(directory))
    # The temporary directory stands in for a home directory outside the agent roots.
    monkeypatch.setattr(gh_environment, "in_agent_roots", lambda path: Path(path).is_relative_to(Path.cwd()))
    return directory


@pytest.mark.usefixtures("protected")
@pytest.mark.parametrize("command", JOINED_READS)
def test_a_named_repository_read_beside_other_commands_runs_when_gh_config_is_protected(command: str) -> None:
    assert decide(command) == "allow"


@pytest.mark.usefixtures("protected")
def test_codex_commands_run_in_the_guarded_profile_that_keeps_gh_config_read_only() -> None:
    assert decide(FETCH_THEN_READ, "codex") == "allow"


@pytest.mark.usefixtures("protected")
@pytest.mark.parametrize("provider", ["antigravity", "devin", "dsh", "hermes", "pi"])
def test_a_provider_whose_commands_no_declared_sandbox_keeps_out_of_gh_config_still_asks(provider: str) -> None:
    """guard_file.py covers only their file tools; their shells may still write gh's configuration."""
    assert decide(FETCH_THEN_READ, provider) == "ask"


@pytest.mark.usefixtures("protected")
@pytest.mark.parametrize("command", JOINED_READS)
def test_a_gh_config_directory_outside_the_declaration_still_asks(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    beside = tmp_path_factory.mktemp("gh-elsewhere")
    monkeypatch.setenv("GH_CONFIG_DIR", str(beside))
    assert decide(command) == "ask"


@pytest.mark.usefixtures("protected")
def test_an_unset_gh_config_directory_still_asks(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """gh then reads XDG_CONFIG_HOME/gh or ~/.config/gh, which no declaration keeps from the agent."""
    monkeypatch.delenv("GH_CONFIG_DIR")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("xdg")))
    assert decide(FETCH_THEN_READ) == "ask"


def test_a_relative_gh_config_directory_still_asks(protected: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A cd on the line moves the directory a relative GH_CONFIG_DIR names."""
    monkeypatch.chdir(protected.parent)
    monkeypatch.setenv("GH_CONFIG_DIR", "gh")
    assert decide(FETCH_THEN_READ) == "ask"


def test_a_declared_gh_config_directory_that_does_not_exist_yet_still_asks(
    protected: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sandbox may not deny writes to a missing path, so another command could create it with a socket."""
    monkeypatch.setenv("GH_CONFIG_DIR", str(protected / "missing"))
    assert decide(FETCH_THEN_READ) == "ask"


def test_a_gh_config_directory_inside_a_harness_root_still_asks(protected: Path) -> None:
    """Only the gh configuration is denied to sandboxed commands; hook-only providers' shells may write a root."""
    declaration = protected.parent / "write_protected_paths.json"
    entry = {"path": str(protected), "kind": "directory", "purpose": "harness"}
    declaration.write_text(json.dumps({"version": 1, "paths": [entry]}))
    assert decide(FETCH_THEN_READ) == "ask"


def test_a_gh_config_file_linked_out_of_the_declaration_still_asks(
    protected: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The file gh reads lies where the link points, which another command may write."""
    outside = tmp_path_factory.mktemp("cache") / "config.yml"
    outside.write_text("git_protocol: https\n")
    (protected / "config.yml").unlink()
    (protected / "config.yml").symlink_to(outside)
    assert decide(FETCH_THEN_READ) == "ask"


def test_a_declared_gh_config_directory_that_links_elsewhere_still_asks(
    protected: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Writes land in the link's target, which the declaration does not name."""
    target = tmp_path_factory.mktemp("cache")
    (target / "config.yml").write_text("git_protocol: https\n")
    link = protected.parent / "linked"
    link.symlink_to(target)
    declaration = protected.parent / "write_protected_paths.json"
    entry = {"path": str(link), "kind": "directory", "purpose": "gh-config"}
    declaration.write_text(json.dumps({"version": 1, "paths": [entry]}))
    monkeypatch.setenv("GH_CONFIG_DIR", str(link))
    assert decide(FETCH_THEN_READ) == "ask"


@pytest.mark.usefixtures("protected")
@pytest.mark.parametrize(
    "command",
    [
        pytest.param("export GH_HOST=example.com; gh issue list --repo furedea/agent-config", id="GH_HOST"),
        pytest.param("git fetch -q origin && HOME=$PWD gh issue list --repo furedea/agent-config", id="HOME"),
        pytest.param(
            "git fetch -q origin && XDG_CONFIG_HOME=$PWD gh issue list --repo furedea/agent-config", id="XDG"
        ),
        pytest.param("export GH_CONFIG_DIR=$PWD; gh issue list --repo furedea/agent-config", id="GH_CONFIG_DIR"),
        pytest.param("export HTTPS_PROXY=http://127.0.0.1:9; gh issue list --repo furedea/agent-config", id="proxy"),
    ],
)
def test_a_line_that_changes_what_gh_reads_from_its_environment_still_asks(command: str) -> None:
    assert decide(command) == "ask"


@pytest.mark.usefixtures("protected")
def test_a_read_without_a_named_repository_still_asks_beside_other_commands() -> None:
    """Without --repo gh resolves the repository from the remotes, which another command on the line may rewrite."""
    assert decide("git fetch -q origin && gh issue list") == "ask"
