"""Changed skill files select only their existing Trigger and Process eval suites."""

from pathlib import Path

from evals.skill_suites import discover_suites, suites_for_paths


def make_evals(root: Path, suites: list[str]) -> Path:
    for suite in suites:
        (root / suite / "tasks").mkdir(parents=True)
    return root


def test_a_changed_skill_selects_its_trigger_and_process_suites(tmp_path: Path) -> None:
    root = make_evals(tmp_path, ["verification_trigger", "verification_process", "delegation_trigger"])

    assert suites_for_paths(["agents/skills/verification/SKILL.md"], root) == (
        "verification_trigger",
        "verification_process",
    )


def test_a_hyphenated_skill_name_maps_to_underscored_suite_prefix(tmp_path: Path) -> None:
    root = make_evals(tmp_path, ["measurement_evidence_trigger", "measurement_evidence_process"])

    changed = ["agents/skills/measurement-evidence/SKILL.md"]
    assert suites_for_paths(changed, root) == ("measurement_evidence_trigger", "measurement_evidence_process")


def test_only_the_trigger_suite_is_selected_when_only_it_exists(tmp_path: Path) -> None:
    root = make_evals(tmp_path, ["delegation_trigger", "delegation"])

    assert suites_for_paths(["agents/skills/delegation/SKILL.md"], root) == ("delegation_trigger",)


def test_a_skill_without_any_suite_selects_nothing(tmp_path: Path) -> None:
    root = make_evals(tmp_path, ["verification_trigger"])

    assert suites_for_paths(["agents/skills/python-style/SKILL.md"], root) == ()


def test_agents_md_selects_its_process_suite_when_it_exists(tmp_path: Path) -> None:
    root = make_evals(tmp_path, ["agents_md_process", "verification_trigger"])

    assert suites_for_paths(["agents/AGENTS.md"], root) == ("agents_md_process",)


def test_unrelated_paths_select_nothing(tmp_path: Path) -> None:
    root = make_evals(tmp_path, ["verification_trigger", "verification_process"])

    assert suites_for_paths(["agents/hooks/guard_git.py", "README.md"], root) == ()


def test_a_suite_selected_by_several_files_is_listed_once_in_first_seen_order(tmp_path: Path) -> None:
    root = make_evals(tmp_path, ["verification_trigger", "verification_process", "delegation_trigger"])
    changed = [
        "agents/skills/verification/SKILL.md",
        "agents/skills/delegation/SKILL.md",
        "agents/skills/verification/references/tiers.md",
    ]

    assert suites_for_paths(changed, root) == ("verification_trigger", "verification_process", "delegation_trigger")


def test_discovered_suites_are_the_trigger_and_process_directories_only(tmp_path: Path) -> None:
    root = make_evals(tmp_path, ["verification_trigger", "verification_process", "verification", "report_tasks"])

    assert discover_suites(root) == ("verification_process", "verification_trigger")
