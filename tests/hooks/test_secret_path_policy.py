"""Secret path rules deny credential-shaped files without denying ordinary source code."""

from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT, load_script_module

policy = load_script_module("agents/hooks/lib/secret_path_policy.py", "secret_path_policy")
RULES = policy.load(REPO_ROOT / "agents/hooks/rules/secret_path_policy.json")

# Every spelling of the own home — `~`, `$HOME`, another user's `~name`, and the absolute home — must reach the same
# rule. The enumerated suffixes judge every credential-shaped name below each directory shape, and the paths the
# home-specific rules guard. A generated property spends more CPU on generating and shrinking its examples than the
# pure test's budget allows under coverage's tracing, so the cases are written out instead.
DIRECTORIES = ("a1b2", "config", "deep", "keys", ".aws", ".ssh")
CREDENTIAL_NAMES = (
    ".env",
    ".env.local",
    ".netrc",
    "api_key",
    "api_token",
    "client.pem",
    "credentials",
    "credentials.json",
    "hosts.yml",
    "id_ed25519",
    "id_rsa",
    "notes",
    "notes.txt",
    "oauth-token",
    "server.key",
    "service-account-prod.json",
    "token",
    "token.json",
)
HOME_ONLY_PATHS = (
    ".aws/credentials",
    ".ssh/id_rsa",
    ".config/gh/hosts.yml",
    ".docker/config.json",
    ".gnupg/private-keys-v1.d/0123456789ABCDEF.key",
    ".kube/config",
    "Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock",
    "agent-harness/model-rules/verdicts.json",
    "agent-platform/gateway/token",
    "secrets/prod/token",
    "deep/dir/credentials.json",
    "a/b/c/d/.env.local",
)
SUFFIXES = [*(f"{directory}/{name}" for directory in DIRECTORIES for name in CREDENTIAL_NAMES), *HOME_ONLY_PATHS]


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        "config/github.token",
        "config/api_token",
        "auth/token.json",
        "~/.t3/userdata/providers/antigravity/default/antigravity-oauth-token",
        "certs/server.key",
        "certs/server.pem",
        "certs/client.p12",
        "keys/api_key.json",
        "home/.netrc",
        "credentials.json",
        "id_ed25519",
        "id_rsa",
        "sub/.env",
        "a/b/.env.local",
        "x/id_rsa",
        "x/id_ed25519",
        "deep/dir/credentials.json",
        "keys/service-account-prod.json",
    ],
)
def test_credential_paths_are_denied(path: str) -> None:
    assert policy.blocked_rule(path, RULES) is not None


@pytest.mark.parametrize(
    "path",
    [
        "~/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock",
        "~/Library/Group Containers/2BUA8C4S2C.com.1password/"
        "Library/Application Support/1Password/Data/1password.sqlite",
    ],
)
def test_1password_data_and_sockets_are_denied_for_reading(path: str) -> None:
    rule = policy.blocked_rule(path, RULES)
    assert rule is not None
    assert "read" in rule["access"]


@pytest.mark.parametrize(
    "path",
    [
        "~/.local/state/agent-harness/model-rules/verdicts.json",
        "/Users/someone/.local/state/agent-harness/model-rules/verdicts.json",
        "$HOME/.local/state/agent-harness/model-rules/.lock",
    ],
)
def test_the_model_rule_verdict_cache_is_denied_to_agents(path: str) -> None:
    rule = policy.blocked_rule(path, RULES)
    assert rule is not None
    assert "write" in rule["access"]


HOOK_OWNED_STATE = [
    "~/.local/state/agent-harness/verification/0463f9a1/claude-c3602be4/results.json",
    "~/.local/state/agent-harness/verification/0463f9a1/claude-c3602be4/baseline.json",
    "/Users/someone/.local/state/agent-harness/trusted-owners/owners.json",
    "$HOME/.local/state/agent-harness/audit/claude/2026-11-11.jsonl",
    "~/.local/state/agent-harness/model-rules/verdicts.json",
    "~/.local/state/agent-harness/test-first/0463f9a1.json",
]


@pytest.mark.parametrize("path", HOOK_OWNED_STATE)
def test_file_tools_cannot_write_the_state_only_hooks_may_write(path: str) -> None:
    rule = policy.blocked_rule(path, RULES, editing=True)
    assert rule is not None
    assert "write" in rule["access"]


@pytest.mark.parametrize("path", HOOK_OWNED_STATE[:4])
def test_agents_can_read_the_verification_logs_and_other_hook_state(path: str) -> None:
    assert policy.blocked_rule(path, RULES) is None


def test_the_agent_state_directory_itself_stays_writable_for_the_editor_log() -> None:
    assert policy.blocked_rule("~/.local/state/agent-harness/nvim.log", RULES, editing=True) is None


@pytest.mark.parametrize("path", ["~root/.aws/credentials", "~no-such-user/.ssh/id_rsa", "~root/.config/gh/hosts.yml"])
def test_another_users_home_is_judged_by_the_rules_written_for_the_own_home(path: str) -> None:
    assert policy.blocked_rule(path, RULES) is not None


def test_a_harmless_file_in_another_users_home_is_not_denied() -> None:
    assert policy.blocked_rule("~root/notes.txt", RULES) is None


@pytest.mark.parametrize(
    "path",
    [
        ".venv/lib/python3.15/site-packages/pygments/token.py",
        ".envrc",
        "src/tokenizer.rs",
        "src/keyboard.ts",
        "lib/monkey_patch.py",
        "docs/token_design.md",
        "docs/oauth-design.md",
        "src/oauth-client.ts",
    ],
)
def test_source_code_paths_are_readable(path: str) -> None:
    assert policy.blocked_rule(path, RULES) is None


GATEWAY_STATE = [
    "~/.local/state/agent-platform/gateway/token",
    "/Users/someone/.local/state/agent-platform/gateway/token.previous",
    "$HOME/.local/state/agent-platform/gateway/mirrors/furedea/agent-config.git/config",
    "~/.local/state/agent-platform/gateway/audit.jsonl",
]


@pytest.mark.parametrize("path", GATEWAY_STATE)
def test_agents_can_neither_read_nor_write_the_github_gateway_state(path: str) -> None:
    for editing in (False, True):
        rule = policy.blocked_rule(path, RULES, editing=editing)
        assert rule is not None
        assert {"read", "write"} <= set(rule["access"])


def test_file_tools_cannot_replace_the_github_gateway_socket() -> None:
    rule = policy.blocked_rule("~/.local/state/agent-platform/run/github-gateway.sock", RULES, editing=True)
    assert rule is not None
    assert "write" in rule["access"]


def test_a_command_may_name_the_github_gateway_socket_it_connects_to() -> None:
    assert policy.blocked_rule("~/.local/state/agent-platform/run/github-gateway.sock", RULES) is None


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_every_home_spelling_of_a_path_is_judged_by_the_same_rule(suffix: str) -> None:
    spellings = (f"~/{suffix}", f"$HOME/{suffix}", f"~other-user/{suffix}", f"{Path.home()}/{suffix}")
    for editing in (False, True):
        judged = [policy.blocked_rule(spelling, RULES, editing=editing) for spelling in spellings]
        assert all(rule == judged[0] for rule in judged)
