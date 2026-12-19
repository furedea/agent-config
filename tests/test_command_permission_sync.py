"""Generated Claude permissions and precise command rules share the same boundaries."""

import json
import re
from pathlib import Path

import pytest

from tests.runtime import REPO_ROOT, CliRunner

pytestmark = pytest.mark.integration
POLICY = json.loads((REPO_ROOT / "agents/command_permissions.json").read_text())
ALLOW = {tuple(rule["prefix"]) for rule in POLICY["rules"] if rule["decision"] == "allow"}
ASK = {tuple(rule["prefix"]) for rule in POLICY["rules"] if rule["decision"] == "ask"}
VERIFICATION_PREFIXES = [
    "actionlint",
    "autocorrect --lint",
    "bats",
    "bash -n",
    "cargo test",
    "cargo check",
    "cargo clippy",
    "cargo fmt --check",
    "cargo mutants",
    "go test",
    "go vet",
    "golangci-lint run",
    "govulncheck",
    "commitlint",
    "deadnix",
    "dprint check",
    "nixfmt --check",
    "npm test",
    "npm run test",
    "npm run lint",
    "npm run format-check",
    "npm run format:check",
    "npm run typecheck",
    "node --test",
    "oxfmt --check",
    "oxlint",
    "pnpm test",
    "pnpm run test",
    "pnpm run lint",
    "pnpm run format-check",
    "pnpm run format:check",
    "pnpm run typecheck",
    "selene",
    "shellcheck",
    "shfmt -d",
    "statix",
    "stylua --check",
    "tex-fmt --check",
    "tsgolint",
    "uv run --frozen pytest",
    "uv run --frozen ruff",
    "uv run --frozen ty",
    "uv run --frozen bats",
    "uv run --frozen mutmut run",
    "uv run --frozen --group audit deptry",
    "uv run --frozen --group audit vulture",
    "lefthook run",
    "nix flake check",
]


@pytest.fixture(scope="module")
def generated_permissions(agent_harness: CliRunner, tmp_path_factory: pytest.TempPathFactory) -> dict:
    path = tmp_path_factory.mktemp("claude-permissions") / "settings.json"
    agent_harness("generate-claude-settings", "--output", str(path))
    return json.loads(path.read_text())["permissions"]


def bash_prefixes(permissions: dict, decision: str) -> set[str]:
    return {value[5:-3] for value in permissions[decision] if value.startswith("Bash(") and value.endswith(":*)")}


def test_generated_runtime_permissions_are_accepted_by_the_guard(
    agent_harness: CliRunner, tmp_path: Path, run_cli: CliRunner
) -> None:
    path = tmp_path / "command_permissions.json"
    agent_harness("generate-command-permissions", "--output", str(path))
    result = run_cli(
        "agents/hooks/guard_command.py",
        "allowed",
        payload={"tool_input": {"command": "gh pr list"}},
        env={"AGENT_COMMAND_PERMISSIONS": str(path)},
    )
    assert result.returncode == 0, result.stderr


def test_generated_bash_allows_exactly_match_shared_allow_prefixes(generated_permissions: dict) -> None:
    assert bash_prefixes(generated_permissions, "allow") == {" ".join(prefix) for prefix in ALLOW}


def test_every_shared_allow_prefix_of_a_governed_program_has_a_precise_global_rule() -> None:
    rules = json.loads((REPO_ROOT / "agents/hooks/rules/allowed_commands.json").read_text())
    patterns = [pattern for rule in rules["rules"] for pattern in rule["patterns"]]
    governed = {program for rule in rules["rules"] for program in rule["programs"]}
    for prefix in (prefix for prefix in ALLOW if prefix[0] in governed):
        start = "^" + " ".join(prefix)
        assert any(
            pattern.startswith(start + boundary) for pattern in patterns for boundary in (" ", "(", "$", r"\s")
        ), prefix


# How an allow prefix renders is checked once for all of them: the generated allows equal the shared ones above, and
# test_generated_rules finds every prefix whose generated decision differs from its own.
def test_local_verification_is_allowed() -> None:
    assert {tuple(prefix.split()) for prefix in VERIFICATION_PREFIXES} - ALLOW == set()


@pytest.mark.parametrize(
    "prefix",
    [
        ["uv", "run", "pytest"],
        ["uv", "run", "ruff"],
        ["uv", "run", "ty"],
        ["uv", "run", "--with", "pytest", "pytest"],
        ["uv", "run", "--frozen", "--with", "pytest", "pytest"],
    ],
)
def test_obsolete_nonfrozen_and_transient_prefix_is_absent(prefix: list[str]) -> None:
    assert all(rule["prefix"] != prefix for rule in POLICY["rules"])


@pytest.mark.parametrize("prefix", [("docker", "build"), ("docker", "run"), ("docker", "compose", "up")])
def test_container_execution_requires_approval(prefix: tuple[str, ...]) -> None:
    assert prefix in ASK
    assert prefix not in ALLOW


def test_docker_catch_all_is_a_hook_rule_because_a_prefix_ask_would_override_the_allows(
    generated_permissions: dict,
) -> None:
    assert ("docker",) not in ASK and ("docker-compose",) not in ASK
    assert {"docker", "docker-compose"}.isdisjoint(bash_prefixes(generated_permissions, "ask"))
    assert {"docker ps", "docker images", "docker logs", "docker compose ps", "docker compose logs"} <= bash_prefixes(
        generated_permissions, "allow"
    )
    rules = json.loads((REPO_ROOT / "agents/hooks/rules/allowed_commands.json").read_text())["rules"]
    asking = {program for rule in rules if rule.get("ask_unlisted") for program in rule["programs"]}
    assert asking == {"docker", "docker-compose", "t3"}


# Class C widens authority (fetched code, sandbox escape, other people's resources); class D promotes
# work or cannot be undone. Every other external effect stays inside the session's grant and runs.
WIDENING_AUTHORITY = {
    ("uv", "run", "--with"),
    ("uv", "add"),
    ("uv", "lock", "--upgrade-package"),
    ("uv", "lock", "--upgrade"),
    ("pnpm", "add"),
    ("cargo", "add"),
    ("cargo", "update"),
    ("go", "get"),
    ("go", "mod", "tidy"),
    ("nix", "flake", "update"),
    ("uvx",),
    ("npm", "install"),
    ("nix", "run"),
    ("nix", "shell"),
    ("npx",),
    ("pnpm", "dlx"),
    ("bunx",),
    ("esa", "post", "create"),
    ("esa", "post", "update"),
    ("docker", "build"),
    ("docker", "run"),
    ("docker", "exec"),
    ("docker", "compose", "up"),
    ("terraform", "init"),
}
PROMOTING_OR_IRREVERSIBLE = {
    ("kill",),
    ("pkill",),
    ("git", "remote", "add"),
    ("git", "remote", "set-url"),
    ("git", "stash", "drop"),
    ("git", "stash", "clear"),
    ("gh", "pr", "merge"),
    ("gh", "stack", "merge"),
    ("gh", "stack", "unstack"),
    ("gh", "workflow", "run"),
    ("gh", "release"),
    ("docker", "compose", "down"),
}
WITHIN_THE_GRANT = [
    ("rm",),
]


def test_only_commands_that_widen_authority_or_promote_work_ask() -> None:
    assert WIDENING_AUTHORITY.isdisjoint(PROMOTING_OR_IRREVERSIBLE)
    assert ASK == WIDENING_AUTHORITY | PROMOTING_OR_IRREVERSIBLE


def test_effects_inside_the_grant_are_allowed_without_asking() -> None:
    assert set(WITHIN_THE_GRANT) <= ALLOW
    assert set(WITHIN_THE_GRANT).isdisjoint(ASK)


def test_justifications_are_provider_neutral() -> None:
    provider_specific = [rule for rule in POLICY["rules"] if re.search(r"\b(Codex|Claude)\b", rule["justification"])]
    assert provider_specific == []


def test_stryker_waits_for_approval_because_its_config_file_can_turn_on_in_place_runs() -> None:
    assert ("pnpm", "exec", "stryker") not in ALLOW
    assert ("pnpm", "exec", "stryker", "run") not in ALLOW


def test_ask_prefix_has_no_allow_ancestor() -> None:
    for ask in ASK:
        assert not any(ask[: len(allow)] == allow for allow in ALLOW), ask


def test_a_locked_development_shell_runs_while_arbitrary_packages_ask() -> None:
    assert ("nix", "develop") in ALLOW
    assert {("nix", "shell"), ("nix", "run")} <= ASK


def test_herdr_commands_get_no_rule_so_every_form_asks_inside_the_sandbox() -> None:
    assert not [prefix for prefix in ALLOW | ASK if prefix[0] == "herdr"]


def test_the_1password_cli_is_denied_for_every_subcommand(
    generated_permissions: dict, agent_harness: CliRunner, tmp_path: Path
) -> None:
    deny = {tuple(rule["prefix"]) for rule in POLICY["rules"] if rule["decision"] == "deny"}
    assert ("op",) in deny
    assert "op" in bash_prefixes(generated_permissions, "deny")
    rules = tmp_path / "default.rules"
    agent_harness("generate-codex-rules", "--output", str(rules))
    assert 'pattern = ["op"],\n    decision = "forbidden"' in rules.read_text()


def test_rm_is_left_to_the_path_aware_guard_and_recursive_rm_is_denied_by_the_shared_prefixes() -> None:
    assert ("rm",) in ALLOW
    deny = {tuple(rule["prefix"]) for rule in POLICY["rules"] if rule["decision"] == "deny"}
    recursive = {("rm", flag) for flag in ("-r", "-rf", "-fr", "-R", "-Rf", "--recursive")}
    assert recursive <= deny


GO_ALLOW = [
    "go build",
    "go test",
    "go vet",
    "go run",
    "go tool",
    "go list",
    "go env",
    "go version",
    "go mod download",
    "golangci-lint run",
    "golangci-lint fmt",
    "govulncheck",
]
GO_ASK = ["go mod tidy", "go get"]


def test_go_builds_verification_and_inspection_are_allowed() -> None:
    assert {tuple(prefix.split()) for prefix in GO_ALLOW} - ALLOW == set()


def test_go_dependency_changes_require_approval() -> None:
    go_ask = {tuple(prefix.split()) for prefix in GO_ASK}
    assert go_ask <= ASK
    assert go_ask.isdisjoint(ALLOW)


def test_go_install_stays_denied() -> None:
    assert any(rule["decision"] == "deny" and rule["prefix"] == ["go", "install"] for rule in POLICY["rules"])
    assert ("go", "install") not in ALLOW | ASK


def test_every_gh_gw_operation_runs_without_approval_because_the_gateway_judges_it(
    generated_permissions: dict,
) -> None:
    assert ("gh-gw",) in ALLOW
    assert "gh-gw" in bash_prefixes(generated_permissions, "allow")
    assert [prefix for prefix in ASK if prefix[0] == "gh-gw"] == []


def test_auto_merge_runs_only_through_the_judged_gateway_command() -> None:
    assert ("gh-gw",) in ALLOW
    assert ("gh", "pr", "merge") not in ALLOW
    assert ("gh", "pr", "merge") in ASK
    assert ("gh", "pr", "enable-auto-merge") not in ALLOW | ASK
    assert all(prefix[:2] != ("gh", "pr") or prefix[2] not in {"merge", "enable-auto-merge"} for prefix in ALLOW)
    gateway = json.loads((REPO_ROOT / "agents/hooks/rules/gh_policy.json").read_text())["gateway"]["operations"]
    assert gateway["pr.merge"] is None
    assert "pr.enable_auto_merge" not in gateway
