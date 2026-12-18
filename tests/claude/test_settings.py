"""Claude session settings shape the environment every agent command and hook inherits."""

import json

from tests.runtime import REPO_ROOT


def test_agent_git_commands_run_without_the_sandboxed_fsmonitor_daemon() -> None:
    environment = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["env"]
    count = int(environment["GIT_CONFIG_COUNT"])
    configured = {
        environment[f"GIT_CONFIG_KEY_{index}"]: environment[f"GIT_CONFIG_VALUE_{index}"] for index in range(count)
    }
    assert configured["core.fsmonitor"] == "false"


def test_commands_run_sandboxed_by_default() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert sandbox["enabled"] is True


def test_verification_and_agent_tools_work_without_escaping_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert {
        "~/.cache/nix",
        "~/.cache/uv",
        "~/.cache/gh",
        "~/Library/Caches/dprint",
        "~/.cache/dprint",
        "~/.local/state/agent-harness",
    } <= set(sandbox["filesystem"]["allowWrite"])
    assert "herdr *" not in sandbox["excludedCommands"]


def test_cleanup_sandbox_exclusions_are_exact_tilde_calls() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    cleanup = "~/.claude/hooks/cleanup_worktrees.py"
    assert [command for command in sandbox["excludedCommands"] if "cleanup_worktrees" in command] == [
        cleanup,
        f"{cleanup} --dry-run",
    ]
    assert [command for command in sandbox["excludedCommands"] if not command.endswith(" *")] == [
        cleanup,
        f"{cleanup} --dry-run",
    ]


def test_sandbox_paths_use_the_home_prefix_the_sandbox_expands() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert [path for path in sandbox["filesystem"]["allowWrite"] if "$" in path] == []


def test_go_clis_can_verify_tls_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert sandbox["enableWeakerNetworkIsolation"] is True


def test_agent_git_and_its_hooks_run_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert [command for command in sandbox["excludedCommands"] if command.startswith("git ")] == []


def test_sandboxed_commands_cannot_write_git_hooks_and_configuration() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert {
        "~/**/.git/hooks",
        "~/**/.git/config",
        "~/**/.git/worktrees/*/config.worktree",
    } <= set(sandbox["filesystem"]["denyWrite"])
    assert all(path.startswith(("~/", "/")) for path in sandbox["filesystem"]["denyWrite"])


def test_sandboxed_commands_cannot_write_the_state_only_hooks_write() -> None:
    filesystem = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]["filesystem"]
    assert "~/.local/state/agent-harness" in filesystem["allowWrite"]
    assert {
        "~/.local/state/agent-harness/verification",
        "~/.local/state/agent-harness/model-rules",
        "~/.local/state/agent-harness/trusted-owners",
        "~/.local/state/agent-harness/audit",
        "~/.local/state/agent-harness/test-first",
    } <= set(filesystem["denyWrite"])


def test_agent_git_hooks_keep_prek_state_in_a_sandbox_writable_home_apart_from_the_user_cache() -> None:
    settings = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())
    home = settings["env"]["PREK_HOME"]
    filesystem = settings["sandbox"]["filesystem"]
    assert any(home.startswith(f"{entry}/") for entry in filesystem["allowWrite"])
    assert not any(home == entry or home.startswith(f"{entry}/") for entry in filesystem["denyWrite"])
    assert not home.startswith("~/.cache/")


def test_agent_commits_and_tags_are_left_unsigned() -> None:
    environment = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["env"]
    count = int(environment["GIT_CONFIG_COUNT"])
    configured = {
        environment[f"GIT_CONFIG_KEY_{index}"]: environment[f"GIT_CONFIG_VALUE_{index}"] for index in range(count)
    }
    assert configured["commit.gpgsign"] == "false"
    assert configured["tag.gpgsign"] == "false"


def test_no_command_escapes_the_sandbox_except_the_excluded_tools() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert sandbox["allowUnsandboxedCommands"] is False


def test_nix_reaches_its_daemon_from_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert "/nix/var/nix/daemon-socket/socket" in sandbox["network"]["allowUnixSockets"]


def test_gh_gw_reaches_the_github_gateway_socket_from_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert sandbox["network"]["allowUnixSockets"] == [
        "/nix/var/nix/daemon-socket/socket",
        "~/.local/state/agent-platform/run/github-gateway.sock",
    ]


def test_sandboxed_commands_can_neither_read_nor_write_the_github_gateway_state() -> None:
    filesystem = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]["filesystem"]
    assert "~/.local/state/agent-platform/gateway" in filesystem["denyRead"]
    assert "~/.local/state/agent-platform/gateway" in filesystem["denyWrite"]


def test_sandboxed_commands_cannot_replace_the_github_gateway_socket() -> None:
    filesystem = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]["filesystem"]
    assert "~/.local/state/agent-platform/run" in filesystem["denyWrite"]
    assert not [path for path in filesystem["allowWrite"] if "agent-platform" in path]


def test_nix_resolves_the_flake_registry_from_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert {"channels.nixos.org"} <= set(sandbox["network"]["allowedDomains"])


def test_nix_fetches_github_flake_input_tarballs_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert {"codeload.github.com"} <= set(sandbox["network"]["allowedDomains"])


def test_pnpm_fetches_packages_from_the_npm_registry_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert {"registry.npmjs.org"} <= set(sandbox["network"]["allowedDomains"])


def test_uv_fetches_packages_from_pypi_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert {"pypi.org", "files.pythonhosted.org"} <= set(sandbox["network"]["allowedDomains"])


def test_gh_run_view_fetches_failed_ci_logs_from_the_actions_results_host_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    domains = set(sandbox["network"]["allowedDomains"])
    assert {"results-receiver.actions.githubusercontent.com"} <= domains
    assert not {domain for domain in domains if domain.startswith("*")}


def test_pnpm_installs_into_its_shared_store_from_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert {"~/.local/share/pnpm"} <= set(sandbox["filesystem"]["allowWrite"])


def test_go_downloads_and_verifies_modules_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    domains = set(sandbox["network"]["allowedDomains"])
    assert {"proxy.golang.org", "sum.golang.org"} <= domains
    assert "direct" not in domains


def test_go_builds_and_lints_into_the_default_macos_caches_from_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    writable = set(sandbox["filesystem"]["allowWrite"])
    assert {"~/go/pkg/mod", "~/Library/Caches/go-build", "~/Library/Caches/golangci-lint"} <= writable
    assert "~/Library/Application Support/go" not in writable


def test_go_records_the_verified_checksum_tree_head_from_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    writable = set(sandbox["filesystem"]["allowWrite"])
    assert "~/go/pkg/sumdb" in writable
    assert not {"~/go", "~/go/bin", "~/go/pkg"} & writable


def test_govulncheck_downloads_the_go_vulnerability_database_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert "vuln.go.dev" in sandbox["network"]["allowedDomains"]


def test_dprint_downloads_its_hash_pinned_plugins_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert "plugins.dprint.dev" in sandbox["network"]["allowedDomains"]


def test_cargo_fetches_crates_from_the_sparse_crates_io_registry_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    domains = set(sandbox["network"]["allowedDomains"])
    assert {"index.crates.io", "static.crates.io"} <= domains


def test_cargo_caches_fetched_sources_and_takes_its_cache_locks_from_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    writable = set(sandbox["filesystem"]["allowWrite"])
    assert {
        "~/.cargo/registry",
        "~/.cargo/git",
        "~/.cargo/.package-cache",
        "~/.cargo/.package-cache-mutate",
        "~/.cargo/.global-cache",
        "~/.cargo/.global-cache-journal",
    } <= writable


def test_cargo_installed_binaries_and_configuration_stay_read_only_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    writable = set(sandbox["filesystem"]["allowWrite"])
    assert (
        not {
            "~/.cargo",
            "~/.cargo/bin",
            "~/.cargo/config.toml",
            "~/.cargo/credentials.toml",
            "~/.cargo/.crates.toml",
            "~/.cargo/.crates2.json",
        }
        & writable
    )


def test_uv_audit_queries_the_osv_vulnerability_service_inside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert "api.osv.dev" in sandbox["network"]["allowedDomains"]


def test_dev_servers_and_end_to_end_tests_can_listen_on_local_ports() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert sandbox["network"]["allowLocalBinding"] is True


def test_codex_plugin_companion_reaches_codex_outside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    companion = '"~/.claude/plugins/cache/openai-codex/codex/*/scripts/codex-companion.mjs"'
    assert f"node {companion} *" in sandbox["excludedCommands"]


def test_only_the_guarded_companion_path_has_an_internal_wildcard() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert [command for command in sandbox["excludedCommands"] if "*" in command.removesuffix(" *")] == [
        'node "~/.claude/plugins/cache/openai-codex/codex/*/scripts/codex-companion.mjs" *'
    ]


def test_sandboxed_commands_cannot_read_the_codex_login() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert "~/.codex/auth.json" in sandbox["filesystem"]["denyRead"]


def test_sandboxed_commands_cannot_read_1password_data_or_agent_sockets() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert "~/Library/Group Containers/2BUA8C4S2C.com.1password/**" in sandbox["filesystem"]["denyRead"]


def test_claude_code_tools_cannot_read_the_codex_login() -> None:
    permissions = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["permissions"]
    assert "Read(~/.codex/auth.json)" in permissions["deny"]


def test_bypass_permissions_mode_is_disabled_so_full_access_falls_back_to_auto() -> None:
    permissions = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["permissions"]
    assert permissions["disableBypassPermissionsMode"] == "disable"
    assert permissions["defaultMode"] == "auto"


def test_browser_and_desktop_automation_run_outside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert {"agent-browser *", "agent-desktop *"} <= set(sandbox["excludedCommands"])


def test_t3_thread_cli_does_not_run_outside_the_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert not [command for command in sandbox["excludedCommands"] if command.startswith("t3 ")]
