"""Changed skill files select only their existing Trigger and Process eval suites."""

import subprocess
from pathlib import Path

import pytest
from evals.skill_suites import body_of, discover_suites, frontmatter_of, main, suites_for_paths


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


@pytest.mark.stateful
def test_a_skill_change_with_unchanged_frontmatter_skips_the_trigger_suite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base, head = _skill_md_commits(
        tmp_path,
        "---\nname: verification\ndescription: Verification\n---\n\n# Verification\n\nold body\n",
        "---\nname: verification\ndescription: Verification\n---\n\n# Verification\n\nnew body\n",
    )
    monkeypatch.chdir(tmp_path)

    assert main(["--base", base, "--head", head, "agents/skills/verification/SKILL.md"]) == 0
    assert capsys.readouterr().out.splitlines() == ["verification_process"]


@pytest.mark.stateful
def test_a_frontmatter_only_change_skips_the_process_suite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base, head = _skill_md_commits(
        tmp_path,
        "---\nname: verification\ndescription: Verification\n---\n\n# Verification\n",
        "---\nname: verification\ndescription: Updated Verification\n---\n\n# Verification\n",
    )
    monkeypatch.chdir(tmp_path)

    assert main(["--base", base, "--head", head, "agents/skills/verification/SKILL.md"]) == 0
    assert capsys.readouterr().out.splitlines() == ["verification_trigger"]


@pytest.mark.stateful
def test_changed_frontmatter_and_body_keep_both_suites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base, head = _skill_md_commits(
        tmp_path,
        "---\nname: verification\ndescription: Verification\n---\n\n# Verification\n\nold body\n",
        "---\nname: verification\ndescription: Updated Verification\n---\n\n# Verification\n\nnew body\n",
    )
    monkeypatch.chdir(tmp_path)

    assert main(["--base", base, "--head", head, "agents/skills/verification/SKILL.md"]) == 0
    assert capsys.readouterr().out.splitlines() == ["verification_trigger", "verification_process"]


@pytest.mark.stateful
def test_changed_reference_and_frontmatter_keep_both_suites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base, head = _skill_md_commits(
        tmp_path,
        "---\nname: verification\ndescription: Verification\n---\n\n# Verification\n",
        "---\nname: verification\ndescription: Updated Verification\n---\n\n# Verification\n",
    )
    monkeypatch.chdir(tmp_path)

    changed = ["agents/skills/verification/SKILL.md", "agents/skills/verification/references/tiers.md"]
    assert main(["--base", base, "--head", head, *changed]) == 0
    assert capsys.readouterr().out.splitlines() == ["verification_trigger", "verification_process"]


@pytest.mark.stateful
def test_a_non_skill_md_change_skips_the_trigger_suite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base, head = _skill_md_commits(
        tmp_path,
        "---\nname: verification\ndescription: Verification\n---\n\n# Verification\n\nold body\n",
        "---\nname: verification\ndescription: Verification\n---\n\n# Verification\n\nnew body\n",
    )
    monkeypatch.chdir(tmp_path)

    assert main(["--base", base, "--head", head, "agents/skills/verification/references/tiers.md"]) == 0
    assert capsys.readouterr().out.splitlines() == ["verification_process"]


def test_frontmatter_of_extracts_the_leading_block_or_empty_string() -> None:
    text = "---\nname: verification\n---\nbody\n"
    assert frontmatter_of(text) == "---\nname: verification\n---\n"
    assert body_of(text) == "body\n"
    assert frontmatter_of("# no frontmatter\n") == ""
    assert frontmatter_of("---\nname: verification\n") == ""
    assert body_of("# no frontmatter\n") == "# no frontmatter\n"


def _skill_md_commits(repo: Path, base_text: str, head_text: str) -> tuple[str, str]:
    skill_md = repo / "agents/skills/verification/SKILL.md"
    skill_md.parent.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    skill_md.write_text(base_text)
    _git(repo, "add", "agents/skills/verification/SKILL.md")
    _git(repo, "-c", "user.name=Eval", "-c", "user.email=eval@example.com", "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD").stdout.strip()
    skill_md.write_text(head_text)
    _git(repo, "add", "agents/skills/verification/SKILL.md")
    _git(repo, "-c", "user.name=Eval", "-c", "user.email=eval@example.com", "commit", "-q", "-m", "head")
    return base, _git(repo, "rev-parse", "HEAD").stdout.strip()


def _git(repo: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *arguments], cwd=repo, check=True, capture_output=True, text=True)
