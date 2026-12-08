"""Each provider's own settings keep agents out of the write-protected paths and let gh use the agent token."""

import json
import tomllib
from pathlib import PurePosixPath

import pytest

from tests.runtime import REPO_ROOT, load_script_module

secret_paths = load_script_module("agents/hooks/lib/secret_path_policy.py", "secret_path_policy")
SECRET_RULES = secret_paths.load(REPO_ROOT / "agents/hooks/rules/secret_path_policy.json")
ROOTS = json.loads((REPO_ROOT / "agents/hooks/rules/write_protected_paths.json").read_text())["paths"]
# The secret mounts of NixOS and its secret managers, which agy may otherwise read under /run.
RUN_SECRETS = (
    "/run/credentials",
    "/run/secrets",
    "/run/secrets.d",
    "/run/secrets-for-users",
    "/run/agenix",
    "/run/agenix.d",
    "/run/keys",
    "/run/user",
)


def claude_settings() -> dict:
    return json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())


def codex_config() -> dict:
    return tomllib.loads((REPO_ROOT / "agents/codex/config.toml").read_text())


def antigravity_settings() -> dict:
    return json.loads((REPO_ROOT / "agents/antigravity/settings.json").read_text())


def overlaps(path: str, root: str) -> bool:
    first, second = PurePosixPath(path), PurePosixPath(root)
    return first == second or first.is_relative_to(second) or second.is_relative_to(first)


def test_every_write_protected_path_is_a_home_path_of_a_known_kind_and_purpose() -> None:
    assert ROOTS
    for root in ROOTS:
        assert root["path"].startswith("~/")
        assert root["kind"] in {"directory", "file"}
        assert root["purpose"] in {"harness", "gh-config"}


@pytest.mark.parametrize(
    "path",
    [
        "~/.claude",
        "~/.codex",
        "~/.devin",
        "~/.config/devin/config.json",
        "~/.hermes",
        "~/.pi",
        "~/.dsh",
        "~/.gemini/config",
        "~/.gemini/antigravity-cli/settings.json",
    ],
)
def test_every_harness_the_source_installs_has_a_root(path: str) -> None:
    assert {"path": path, "purpose": "harness"}.items() <= next(root for root in ROOTS if root["path"] == path).items()


def test_the_agent_gh_config_directory_the_host_supplies_is_write_protected() -> None:
    """An agent that wrote gh's config.yml could add an alias or http_unix_socket the gh guard never sees."""
    entry = {"path": "~/.config/agent-harness/gh", "kind": "directory", "purpose": "gh-config"}
    assert entry in ROOTS


def test_claude_file_tools_cannot_write_any_protected_path() -> None:
    deny = set(claude_settings()["permissions"]["deny"])
    for root in ROOTS:
        rule = f"Edit({root['path']}/**)" if root["kind"] == "directory" else f"Edit({root['path']})"
        assert rule in deny


def test_claude_sandboxed_commands_cannot_write_any_protected_path() -> None:
    writable = claude_settings()["sandbox"]["filesystem"]["allowWrite"]
    assert [(path, root["path"]) for path in writable for root in ROOTS if overlaps(path, root["path"])] == []


def test_claude_sandboxed_commands_cannot_write_the_gh_config_even_from_the_working_directory() -> None:
    """The sandbox always writes the working directory and TMPDIR, so the allowlist alone would not keep it out."""
    deny = claude_settings()["sandbox"]["filesystem"]["denyWrite"]
    assert {root["path"] for root in ROOTS if root["purpose"] == "gh-config"} <= set(deny)


def test_codex_runs_every_command_in_the_guarded_profile() -> None:
    config = codex_config()
    assert config["default_permissions"] == "guarded"
    filesystem = config["permissions"]["guarded"]["filesystem"]
    assert filesystem[":root"] == "read"
    assert filesystem[":workspace_roots"]["."] == "write"


def test_codex_writes_only_where_claude_sandboxed_commands_write() -> None:
    filesystem = codex_config()["permissions"]["guarded"]["filesystem"]
    writable = {path for path, access in filesystem.items() if access == "write"}
    assert writable == {":tmpdir", ":slash_tmp", *claude_settings()["sandbox"]["filesystem"]["allowWrite"]}


def test_codex_commands_cannot_write_any_protected_path() -> None:
    filesystem = codex_config()["permissions"]["guarded"]["filesystem"]
    writable = [path for path, access in filesystem.items() if access == "write" and not path.startswith(":")]
    assert [(path, root["path"]) for path in writable for root in ROOTS if overlaps(path, root["path"])] == []


def test_codex_guarded_commands_reach_the_network() -> None:
    assert codex_config()["permissions"]["guarded"]["network"]["enabled"] is True


def test_antigravity_tools_cannot_write_any_protected_path() -> None:
    deny = set(antigravity_settings()["permissions"]["deny"])
    assert {f"write_file({root['path']})" for root in ROOTS} <= deny


def test_antigravity_runs_its_terminal_in_the_sandbox_with_the_default_mode() -> None:
    settings = antigravity_settings()
    assert settings["agentMode"] == ""
    assert settings["enableTerminalSandbox"] is True


def test_antigravity_reads_the_nix_store_and_run_but_not_its_secret_mounts() -> None:
    permissions = antigravity_settings()["permissions"]
    assert {"read_file(/nix)", "read_file(/run)"} <= set(permissions["allow"])
    assert {f"read_file({path})" for path in RUN_SECRETS} <= set(permissions["deny"])


def test_gh_runs_inside_the_claude_sandbox_and_reaches_github() -> None:
    sandbox = claude_settings()["sandbox"]
    assert [command for command in sandbox["excludedCommands"] if command.split()[0] == "gh"] == []
    assert {"github.com", "api.github.com"} <= set(sandbox["network"]["allowedDomains"])
    assert sandbox["enableWeakerNetworkIsolation"] is True


def test_antigravity_gh_reaches_only_the_github_api_and_actions_log_hosts() -> None:
    allow = antigravity_settings()["permissions"]["allow"]
    assert [entry for entry in allow if entry.startswith("read_url(")] == [
        "read_url(api.github.com)",
        "read_url(results-receiver.actions.githubusercontent.com)",
    ]


def test_the_host_supplies_the_agent_gh_config_directory() -> None:
    assert "GH_CONFIG_DIR" not in claude_settings()["env"]
    assert "GH_CONFIG_DIR" not in codex_config()["shell_environment_policy"]["set"]


@pytest.mark.parametrize("path", ["~/.ssh/github_app.pem", "/srv/keys/agent-app.private-key.pem"])
def test_agents_cannot_read_an_app_key_in_the_usual_places(path: str) -> None:
    assert secret_paths.blocked_rule(path, SECRET_RULES) is not None


def test_agents_can_read_the_agent_gh_config_the_host_mints() -> None:
    assert secret_paths.blocked_rule("~/.config/agent-harness/gh/hosts.yml", SECRET_RULES) is None


def test_claude_tools_and_sandboxed_commands_cannot_read_the_ssh_directory() -> None:
    settings = claude_settings()
    assert "Read(~/.ssh/**)" in settings["permissions"]["deny"]
    assert "~/.ssh" in settings["sandbox"]["filesystem"]["denyRead"]


def test_codex_commands_cannot_read_the_ssh_directory() -> None:
    assert codex_config()["permissions"]["guarded"]["filesystem"]["~/.ssh"] == "deny"


def test_antigravity_tools_cannot_read_the_ssh_directory() -> None:
    assert "read_file(~/.ssh)" in antigravity_settings()["permissions"]["deny"]


def test_codex_commands_cannot_write_what_claude_sandboxed_commands_cannot() -> None:
    filesystem = codex_config()["permissions"]["guarded"]["filesystem"]
    workspace = filesystem[":workspace_roots"]
    for path in claude_settings()["sandbox"]["filesystem"]["denyWrite"]:
        table, entry = (workspace, path.removeprefix("~/**/")) if path.startswith("~/**/") else (filesystem, path)
        covering = [
            table[str(prefix)]
            for prefix in (PurePosixPath(entry), *PurePosixPath(entry).parents)
            if str(prefix) in table
        ]
        assert covering[:1] in (["read"], ["none"], ["deny"]), path


def test_codex_path_entries_with_a_glob_only_deny() -> None:
    filesystem = codex_config()["permissions"]["guarded"]["filesystem"]
    entries = {**filesystem, **filesystem[":workspace_roots"]}
    assert [path for path, access in entries.items() if "*" in path and access not in {"deny", "none"}] == []


GATEWAY_STATE = "~/.local/state/agent-platform/gateway"
GATEWAY_RUN = "~/.local/state/agent-platform/run"
GATEWAY_SOCKET = f"{GATEWAY_RUN}/github-gateway.sock"
ALLOW = "allow"


def test_codex_commands_can_neither_read_nor_write_the_github_gateway_state() -> None:
    assert codex_config()["permissions"]["guarded"]["filesystem"][GATEWAY_STATE] == "deny"


def test_codex_commands_cannot_replace_the_github_gateway_socket() -> None:
    assert codex_config()["permissions"]["guarded"]["filesystem"][GATEWAY_RUN] == "read"


def test_codex_commands_connect_to_the_github_gateway_socket_the_claude_sandbox_allows() -> None:
    claude_sockets = claude_settings()["sandbox"]["network"]["allowUnixSockets"]
    codex_sockets = codex_config()["permissions"]["guarded"]["network"]["unix_sockets"]
    assert codex_sockets == {GATEWAY_SOCKET: ALLOW}
    assert GATEWAY_SOCKET in claude_sockets


def test_antigravity_tools_can_neither_read_nor_write_the_github_gateway_state() -> None:
    deny = set(antigravity_settings()["permissions"]["deny"])
    assert {f"read_file({GATEWAY_STATE})", f"write_file({GATEWAY_STATE})", f"write_file({GATEWAY_RUN})"} <= deny
