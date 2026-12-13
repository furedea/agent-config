"""Repository test mappings name existing sources and targets and reach tests that names alone miss."""

import fnmatch
import json
import subprocess

import pytest

from tests.runtime import REPO_ROOT, load_script_module

selection = load_script_module("agents/hooks/lib/check_selection.py", "check_selection")

RULES = REPO_ROOT / ".agents/hooks/rules/related_test_extensions.json"
DEFAULTS = REPO_ROOT / "agents/hooks/rules/related_test_defaults.json"


@pytest.fixture(scope="module")
def extension() -> dict[str, list[str]]:
    return json.loads(RULES.read_text())


@pytest.fixture(scope="module")
def repository_files() -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    return [path for path in result.stdout.splitlines() if (REPO_ROOT / path).is_file()]


def selected_tests(*changed: str) -> set[str]:
    commands, errors = selection.language_plan(REPO_ROOT, selection.load_defaults(DEFAULTS), changed)
    assert not errors
    return {argument for command in commands for argument in command.arguments if argument.startswith("tests/")}


def test_extension_values_are_nonempty_arrays_of_paths(extension: dict[str, list[str]]) -> None:
    assert extension
    for source, targets in extension.items():
        assert isinstance(targets, list) and targets, source
        assert all(isinstance(target, str) and target for target in targets), source


@pytest.mark.stateful
def test_every_extension_source_matches_a_repository_file(
    extension: dict[str, list[str]], repository_files: list[str]
) -> None:
    unmatched = {source for source in extension if not fnmatch.filter(repository_files, source)}
    assert not unmatched


def test_every_extension_target_exists(extension: dict[str, list[str]]) -> None:
    missing = {target for targets in extension.values() for target in targets if not (REPO_ROOT / target).is_file()}
    assert not missing


@pytest.mark.parametrize(
    ("source", "required"),
    [
        ("agents/hooks/lib/command_policy.py", "tests/test_command_permission_sync.py"),
        ("agents/command_permissions.json", "tests/test_command_permission_sync.py"),
        ("agents/command_permissions.json", "tests/test_prefix_rules.py"),
        ("tests/prefix_audit.py", "tests/test_prefix_audit.py"),
        ("agents/hooks/rules/forbidden_commands.json", "tests/test_forbidden_overlap.py"),
        ("agents/command_permissions.json", "tests/test_forbidden_overlap.py"),
        ("agents/command_permissions.json", "tests/test_generated_rules.py"),
        ("agents/hooks/rules/forbidden_commands.json", "tests/test_denial_difference.py"),
        ("agents/claude/settings.json", "tests/test_generated_rules.py"),
        ("flake.lock", "tests/test_generated_rules.py"),
        ("flake.lock", "tests/test_denial_difference.py"),
        ("tests/generated_rules.py", "tests/test_generated_rules.py"),
        ("tests/denial_difference.py", "tests/test_denial_difference.py"),
        ("tests/ere_to_z3.py", "tests/test_ere_to_z3.py"),
        ("tests/rule_overlap.py", "tests/test_forbidden_overlap.py"),
        ("agents/command_permissions.json", "tests/hooks/test_guard_transformations.py"),
        ("agents/hooks/guard_command.py", "tests/hooks/test_guard_transformations.py"),
        ("agents/hooks/rules/allowed_commands.json", "tests/hooks/test_allowed_command.py"),
        ("agents/hooks/rules/trusted_owners.json", "tests/hooks/test_trusted_owners.py"),
        ("agents/hooks/lib/trusted_owners.py", "tests/hooks/test_trusted_owners.py"),
        ("agents/hooks/rules/related_test_defaults.json", "tests/hooks/test_check_selection.py"),
        ("agents/claude/settings.json", "tests/claude/test_settings.py"),
        ("agents/antigravity/settings.json", "tests/test_t3_tools.py"),
        ("agents/antigravity/settings.json", "tests/test_harness_protection.py"),
        ("agents/pi/settings.json", "tests/pi/test_pi_settings.py"),
        ("agents/codex/config.toml", "tests/codex/test_config.py"),
        ("agents/hooks.json", "tests/test_hook_generation.py"),
        ("agents/hooks/lib/provider_adapter.py", "tests/test_provider_adapters.py"),
        ("agents/claude/settings.json", "tests/codex/test_config.py"),
        ("agents/hooks.json", "tests/hooks/test_t3_ownership.py"),
        ("agents/hooks/guard_git.py", "tests/test_replay_commands.py"),
        ("agents/hooks/guard_suppression.py", "tests/codex/test_hook_adapter_cli.py"),
        ("agents/hooks/lib/check_execution.py", "tests/hooks/test_verification_status.py"),
        ("agents/hooks/rules/related_test_defaults.json", "tests/hooks/test_hook_lock_wait.py"),
        ("agents/hooks/lib/patch_input.py", "tests/hooks/test_guard_suppression.py"),
        ("agents/codex/hooks/hook_adapter.py", "tests/codex/test_hook_adapter_cli.py"),
        ("agents/hooks/lib/session_store.py", "tests/hooks/test_t3_ownership.py"),
        ("agents/skills/grilling/SKILL.md", "tests/test_workflow_skill_layout.py"),
        ("agents/skills/delegation/SKILL.md", "tests/test_workflow_skill_layout.py"),
        (".agents/hooks/rules/related_test_extensions.json", "tests/test_related_test_extensions.py"),
        ("scripts/replay_commands.py", "tests/skills/test_skill_commands.py"),
    ],
)
def test_changed_source_selects_tests_its_name_does_not_match(source: str, required: str) -> None:
    assert required in selected_tests(source)


@pytest.mark.parametrize("source", ["agents/hooks/lib/unmapped_module.py", "agents/codex/hooks/unmapped_module.py"])
def test_an_unmapped_hook_module_keeps_its_full_suite_fallback(extension: dict[str, list[str]], source: str) -> None:
    assert not [pattern for pattern in extension if fnmatch.fnmatchcase(source, pattern)]
