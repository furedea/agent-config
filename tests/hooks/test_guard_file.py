"""File-boundary contracts through real hook processes and disposable Git state."""

import json
import subprocess
from pathlib import Path

import pytest
from tests.runtime import CliRunner

SCRIPT = "agents/hooks/guard_file.py"


def protected_path(path: str, purpose: str = "harness") -> dict:
    return {"path": path, "kind": "directory", "purpose": purpose}


@pytest.fixture
def roots_policy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "write_protected_paths.json"
    path.write_text(json.dumps({"version": 1, "paths": [protected_path("~/.claude")]}))
    monkeypatch.setenv("AGENT_WRITE_PROTECTED_PATHS", str(path))
    return path


@pytest.mark.parametrize(
    "name,blocked",
    [
        ("~/.claude/settings.json", True),
        ("~/.claude/CLAUDE.md", True),
        ("~/.claude/hooks/custom.sh", True),
        ("~/.claude/skills/new/SKILL.md", True),
        ("~/.claude/../.claude/settings.json", True),
        ("~/.claude", True),
        ("~/.codex/config.toml", True),
        ("~/.codex/hooks/hook_adapter.py", True),
        ("~/.devin/hooks/hook_adapter.py", True),
        ("~/.config/devin/config.json", True),
        ("~/.hermes/config.yaml", True),
        ("~/.pi/agent/settings.json", True),
        ("~/.dsh/hooks.json", True),
        ("~/.gemini/config/AGENTS.md", True),
        ("~/.gemini/antigravity-cli/settings.json", True),
        ("~/.claudex/settings.json", False),
        ("~/.gemini/other.json", False),
        ("~/.config/devin/other.json", False),
        ("~/.config/gh/config.yml", False),
        ("~no-such-user-for-agent-config/x", False),
        ("agents/hooks/guard_command.py", False),
        ("agents/AGENTS.md", False),
        ("agents/codex/hooks/hook_adapter.py", False),
        ("/tmp/dotfiles/agents/hooks/guard_command.py", False),
        ("src/main.py", False),
        ("", False),
    ],
)
def test_edits_inside_a_harness_root_are_blocked(run_in_process: CliRunner, name: str, blocked: bool) -> None:
    result = run_in_process(SCRIPT, "harness", payload={"tool_name": "MultiEdit", "tool_input": {"file_path": name}})
    assert result.returncode == (2 if blocked else 0)
    if blocked:
        assert "BLOCKED" in result.stderr
        assert "agent harness boundary" in result.stderr
    else:
        assert result.stdout == result.stderr == ""


@pytest.mark.parametrize("name", ["~/.config/agent-harness/gh/config.yml", "~/.config/agent-harness/gh/hosts.yml"])
def test_edits_inside_the_agent_gh_config_directory_are_blocked_as_host_owned(
    run_in_process: CliRunner, name: str
) -> None:
    result = run_in_process(SCRIPT, "harness", payload={"tool_name": "Write", "tool_input": {"file_path": name}})
    assert result.returncode == 2
    assert "gh configuration" in result.stderr
    assert "agent harness boundary" not in result.stderr


@pytest.mark.parametrize("name", ["~/.config/agent-harness/ghost.yml", "~/.config/agent-harness/other/config.yml"])
def test_edits_beside_the_agent_gh_config_directory_are_not_blocked(run_in_process: CliRunner, name: str) -> None:
    result = run_in_process(SCRIPT, "harness", payload={"tool_name": "Write", "tool_input": {"file_path": name}})
    assert result.returncode == 0


def test_an_absolute_path_inside_a_harness_root_is_blocked(run_in_process: CliRunner) -> None:
    path = str(Path.home() / ".codex/AGENTS.md")
    result = run_in_process(SCRIPT, "harness", payload={"tool_name": "Write", "tool_input": {"file_path": path}})
    assert result.returncode == 2


def test_the_hook_does_not_read_a_generated_protection_list(run_in_process: CliRunner, tmp_path: Path) -> None:
    generated = tmp_path / "protected_paths.json"
    generated.write_text(json.dumps({"version": 1, "paths": ["src/main.py"]}))
    result = run_in_process(
        SCRIPT,
        "harness",
        payload={"tool_input": {"file_path": "src/main.py"}},
        env={"AGENT_PROTECTED_PATH_POLICY": str(generated)},
    )
    assert result.returncode == 0


@pytest.mark.parametrize(
    "paths",
    [
        [],
        [{"path": "~/.claude", "kind": "directory"}],
        [protected_path("~/.claude", "unknown")],
        [protected_path("")],
    ],
)
def test_an_invalid_write_protection_declaration_fails_closed(
    run_in_process: CliRunner, roots_policy: Path, paths: list
) -> None:
    roots_policy.write_text(json.dumps({"version": 1, "paths": paths}))
    result = run_in_process(SCRIPT, "harness", payload={"tool_input": {"file_path": "src/main.py"}})
    assert result.returncode == 2
    assert "invalid write protection policy" in result.stderr


@pytest.fixture
def temporary_root(tmp_path: Path, roots_policy: Path) -> Path:
    root = tmp_path / "harness"
    (root / "hooks").mkdir(parents=True)
    (tmp_path / "project").mkdir()
    roots_policy.write_text(json.dumps({"version": 1, "paths": [protected_path(str(root))]}))
    return root


@pytest.mark.parametrize("name", ["../harness/settings.json", "../project/../harness/hooks/x.py"])
def test_a_relative_target_is_judged_from_the_tool_directory(
    run_in_process: CliRunner, temporary_root: Path, name: str
) -> None:
    payload = {"cwd": str(temporary_root.parent / "project"), "tool_input": {"file_path": name}}
    result = run_in_process(SCRIPT, "harness", payload=payload)
    assert result.returncode == 2


def test_a_symlink_into_a_harness_root_is_blocked(run_in_process: CliRunner, temporary_root: Path) -> None:
    link = temporary_root.parent / "project/link"
    link.symlink_to(temporary_root)
    result = run_in_process(SCRIPT, "harness", payload={"tool_input": {"file_path": str(link / "settings.json")}})
    assert result.returncode == 2


def test_a_root_entry_that_links_elsewhere_stays_protected(run_in_process: CliRunner, temporary_root: Path) -> None:
    store = temporary_root.parent / "store"
    store.mkdir()
    (temporary_root / "rules").symlink_to(store)
    result = run_in_process(
        SCRIPT, "harness", payload={"tool_input": {"file_path": str(temporary_root / "rules/x.json")}}
    )
    assert result.returncode == 2


@pytest.mark.usefixtures("temporary_root")
def test_a_relative_target_outside_every_root_is_allowed(run_in_process: CliRunner, tmp_path: Path) -> None:
    payload = {"cwd": str(tmp_path / "project"), "tool_input": {"file_path": "src/main.py"}}
    result = run_in_process(SCRIPT, "harness", payload=payload)
    assert result.returncode == 0


@pytest.mark.usefixtures("roots_policy")
def test_a_roots_override_replaces_the_declared_roots(run_in_process: CliRunner) -> None:
    result = run_in_process(SCRIPT, "harness", payload={"tool_input": {"file_path": "~/.codex/config.toml"}})
    assert result.returncode == 0


@pytest.mark.stateful
def test_harness_denial_records_metadata(run_cli: CliRunner, isolated_project: Path) -> None:
    result = run_cli(
        SCRIPT,
        "harness",
        payload={
            "cwd": str(isolated_project.parent / "worktree"),
            "session_id": "boundary-session",
            "tool_name": "Edit",
            "tool_input": {"file_path": "~/.claude/settings.json"},
        },
    )
    assert result.returncode == 2
    logs = list(isolated_project.rglob("*.jsonl"))
    assert len(logs) == 1
    row = json.loads(logs[0].read_text())
    assert row["event"] == "Blocked"
    assert row["status"] == "blocked"
    assert row["session"] != "boundary-session"
    assert row["rule"] == "guard_harness_files.sh"
    assert "input" not in row and "reason" not in row


def stage(project: Path, *names: str) -> None:
    for name in names:
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("non-sensitive test fixture\n")
    subprocess.run(["git", "add", "--", *names], cwd=project, check=True, capture_output=True)


@pytest.mark.stateful
@pytest.mark.parametrize(
    "name,blocked",
    [
        *[
            (name, True)
            for name in (
                ".env",
                ".env.local",
                ".env.production",
                ".env.development",
                "credentials",
                "credential",
                "secrets",
                "secret",
                "server.pem",
                "private.key",
                "cert.p12",
                "cert.pkcs12",
                "keystore.jks",
                "cert.pfx",
                "id_rsa",
                "id_ed25519",
                ".aws/credentials",
                ".gcp/service-account.json",
                "config/client_secret.json",
            )
        ],
        *[
            (name, False)
            for name in (
                "README.md",
                "src/secret.rs",
                "src/secrets.rs",
                "src/credentials.rs",
                "src/secret_parser.rs",
                "agents/hooks/guard_secret_content.sh",
                "tests/guard_secret_content.bats",
                "src/generation/secret_path_policy.rs",
            )
        ],
    ],
)
def test_staged_filename_policy(run_in_process: CliRunner, git_project: Path, name: str, blocked: bool) -> None:
    stage(git_project, name)
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": 'git commit -m "fixture"'}})
    assert result.returncode == (2 if blocked else 0)
    if blocked:
        assert "BLOCKED" in result.stderr
        assert name in result.stderr
    else:
        assert result.stdout == result.stderr == ""


@pytest.mark.stateful
def test_commit_reports_all_sensitive_files(run_cli: CliRunner, git_project: Path) -> None:
    stage(git_project, ".env", "secrets")
    result = run_cli(SCRIPT, "commit", payload={"tool_input": {"command": "git commit"}})
    assert result.returncode == 2
    assert ".env" in result.stderr and "secrets" in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize("command", ["git status", "echo hello", "echo commit", "git commit"])
def test_no_relevant_staged_commit(run_in_process: CliRunner, git_project: Path, command: str) -> None:
    if command != "git commit":
        stage(git_project, ".env")
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": command}})
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


@pytest.fixture
def nested_project(git_project: Path) -> Path:
    """A second repository inside the working directory, reached only through cd or git -C."""
    nested = git_project / "nested"
    nested.mkdir()
    subprocess.run(["git", "init", "--quiet", str(nested)], check=True, capture_output=True)
    return nested


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        'cd nested && git commit -m "fixture"',
        'git -C nested commit -m "fixture"',
        "cd nested; git status; git commit",
        'git --git-dir=nested/.git --work-tree=nested commit -m "fixture"',
        'bash -c "cd nested && git commit"',
        "env -C nested git commit",
        "env --chdir=nested git commit",
        "env -u SOME_VAR -C nested git commit",
        "env -C . -C nested git commit",
    ],
)
def test_commits_in_another_repository_check_its_staged_files(
    run_in_process: CliRunner, nested_project: Path, command: str
) -> None:
    stage(nested_project, ".env")
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": command}})
    assert result.returncode == 2
    assert ".env" in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    ["(cd nested) && git commit", "cd nested || git commit", "(cd nested; git status); cd . && git commit"],
)
@pytest.mark.usefixtures("nested_project")
def test_commits_that_may_run_in_the_starting_repository_check_it(
    run_in_process: CliRunner, git_project: Path, command: str
) -> None:
    stage(git_project, ".env")
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": command}})
    assert result.returncode == 2
    assert ".env" in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    ["git -C nested commit -m $'fixture'", "cd nested && git commit -m $'fixture'"],
)
def test_commits_the_parser_cannot_place_are_left_to_the_user(
    run_in_process: CliRunner, nested_project: Path, command: str
) -> None:
    stage(nested_project, ".env")
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": command}})
    assert result.returncode == 0
    decision = json.loads(result.stdout)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "ask"
    assert "repository" in decision["permissionDecisionReason"]


@pytest.mark.stateful
def test_a_commit_reaching_a_repository_from_outside_any_repository_is_checked(
    run_in_process: CliRunner, isolated_project: Path
) -> None:
    nested = isolated_project / "nested"
    subprocess.run(["git", "init", "--quiet", str(nested)], check=True, capture_output=True)
    stage(nested, "README.md")
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": "cd nested && git commit"}})
    assert result.returncode == 0
    stage(nested, ".env")
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": "cd nested && git commit"}})
    assert result.returncode == 2


@pytest.mark.stateful
def test_git_variables_inside_a_script_the_shell_reads_are_blocked(
    run_in_process: CliRunner, git_project: Path
) -> None:
    (git_project / "script.sh").write_text("GIT_INDEX_FILE=other-index git commit -m fixture\n")
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": "sh < script.sh"}})
    assert result.returncode == 2
    assert "repository" in result.stderr


@pytest.mark.stateful
@pytest.mark.usefixtures("git_project")
def test_run_time_configuration_values_do_not_hide_the_repository(run_in_process: CliRunner) -> None:
    command = 'git -c user.name="$NAME" commit -m fixture'
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": command}})
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        'cd "$REPOSITORY" && git commit',
        'git -C "$REPOSITORY" commit',
        "cd - && git commit",
        "GIT_DIR=nested/.git git commit",
        "env GIT_WORK_TREE=nested git commit",
        "export GIT_INDEX_FILE=other; git commit",
        "env GIT_''INDEX_FILE=other git commit",
        "GIT_INDEX_FILE+=other git commit",
        "GIT_\\\nDIR=nested/.git git commit",
        'export GIT_"DIR"=other; git commit',
    ],
)
@pytest.mark.usefixtures("git_project")
def test_commits_in_a_repository_known_only_at_run_time_are_blocked(run_in_process: CliRunner, command: str) -> None:
    result = run_in_process(SCRIPT, "commit", payload={"tool_input": {"command": command}})
    assert result.returncode == 2
    assert "repository" in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize("valid", [True, False])
def test_commit_policy_override(run_in_process: CliRunner, git_project: Path, valid: bool) -> None:
    stage(git_project, "custom-sensitive.txt")
    policy = git_project / "commit-policy.json"
    rules = [{"pattern": "(^|/)custom-sensitive[.]txt$", "reason": "custom fixture rule"}] if valid else []
    policy.write_text(json.dumps({"version": 1, "rules": rules}))
    result = run_in_process(
        SCRIPT,
        "commit",
        payload={"tool_input": {"command": "git commit"}},
        env={"AGENT_SECRET_COMMIT_POLICY": str(policy)},
    )
    assert result.returncode == 2
    assert ("custom fixture rule" if valid else "invalid secret commit policy") in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize(
    "rules",
    [
        [{"pattern": "x"}],
        [{"pattern": "", "reason": "empty"}],
        [{"pattern": "x", "reason": 1}],
        ["x"],
        [{"pattern": "x", "reason": "ok"}, {"pattern": "[", "reason": "broken regex"}],
    ],
)
def test_malformed_commit_filename_rules_fail_closed(
    run_in_process: CliRunner, git_project: Path, rules: list[object]
) -> None:
    stage(git_project, "custom-sensitive.txt")
    policy = git_project / "commit-policy.json"
    policy.write_text(json.dumps({"version": 1, "rules": rules}))
    result = run_in_process(
        SCRIPT,
        "commit",
        payload={"tool_input": {"command": "git commit"}},
        env={"AGENT_SECRET_COMMIT_POLICY": str(policy)},
    )
    assert result.returncode == 2
    assert "invalid secret commit policy" in result.stderr


@pytest.mark.stateful
def test_commit_is_checked_in_the_payload_directory_not_the_hook_process_directory(
    run_in_process: CliRunner, git_project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    stage(git_project, ".env")
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    result = run_in_process(
        SCRIPT,
        "commit",
        payload={"cwd": str(git_project), "tool_input": {"command": "git commit -m x"}},
        cwd=elsewhere,
    )
    assert result.returncode == 2
    assert ".env" in result.stderr
