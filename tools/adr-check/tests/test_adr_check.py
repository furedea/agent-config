"""adr-check rejects departures from the ADR-0033 front-matter shape, legacy keys, and broken references."""

import subprocess
import textwrap
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT

BODY = "\n# Title\n\n## Context and Problem Statement\n\nText.\n"


def adr(front_matter: str, body: str = BODY) -> str:
    return f"---\n{textwrap.dedent(front_matter).strip()}\n---\n{body}"


def current(extra: str = "", body: str = BODY) -> str:
    return adr(f"date: 2026-01-01\n{extra}", body)


def run(directory: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["adr-check", *options, str(directory)], capture_output=True, text=True, check=False)


def write_all(directory: Path, files: dict[str, str]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (directory / name).write_text(text)
    return directory


def findings(tmp_path: Path, files: dict[str, str]) -> str:
    result = run(write_all(tmp_path / "adr", files))
    assert result.returncode == 1, result.stdout + result.stderr
    return result.stdout


def test_conforming_directory_passes(tmp_path: Path) -> None:
    directory = write_all(
        tmp_path / "adr",
        {
            "0001_first.md": adr(
                "date: 2026-01-01\ndecision-makers: [alice, bob]\nconsulted: [carol]\ninformed: [dave]"
            ),
            "0002_second.md": current("related: [ADR-0001, other-repo/ADR-0099]  # a comment"),
        },
    )
    result = run(directory)
    assert (result.returncode, result.stdout) == (0, "")


def test_this_repositorys_adrs_pass() -> None:
    result = run(REPO_ROOT / "docs" / "adr")
    assert (result.returncode, result.stdout) == (0, "")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("# Title\n\nText.\n", "front matter is missing"),
        ("---\ndate: 2026-01-01\n# Title\n", "front matter is missing"),
        (current("owner: alice"), "owner"),
        (adr("date: 01/01/2026"), "date"),
        (adr("date: 2026-02-30"), "date"),
        (adr("related: [ADR-0002]"), "'date' is a required property"),
        (current("related:"), "related"),
        (current("related: ADR-0002"), "related"),
        (current('related: ["see ADR-0002"]'), "related"),
        (current("related: [ADR-2]"), "related"),
        (adr("date: 2026-01-01\ndate: 2026-01-02"), "not valid YAML"),
        (adr("date: [2026-01-01"), "not valid YAML"),
        ("---\n- 2026-01-01\n---\n# Title\n", "front matter"),
    ],
)
def test_front_matter_outside_the_schema_is_a_violation(tmp_path: Path, text: str, expected: str) -> None:
    output = findings(tmp_path, {"0001_a.md": text})
    assert "0001_a.md" in output
    assert expected in output


@pytest.mark.parametrize(
    "legacy",
    [
        "status: accepted",
        "supersedes: [ADR-0002]",
        "superseded-by: [ADR-0002]",
        "partly-superseded-by: [ADR-0002]",
        'amended: ["2026-02-01: clarified"]',
    ],
)
def test_legacy_key_is_reported_with_how_to_migrate(tmp_path: Path, legacy: str) -> None:
    output = findings(tmp_path, {"0001_a.md": current(legacy), "0002_b.md": current()})
    key = legacy.split(":", maxsplit=1)[0]
    assert f"0001_a.md: {key}: " in output
    assert "remove the key" in output
    assert "delete a replaced ADR" in output


def test_file_name_without_an_id_is_a_violation(tmp_path: Path) -> None:
    assert "NNNN_words.md" in findings(tmp_path, {"decision.md": current()})


def test_duplicate_id_is_reported_for_both_files(tmp_path: Path) -> None:
    output = findings(tmp_path, {"0001_a.md": current(), "0001_b.md": current()})
    assert "0001_a.md: ID ADR-0001 is also used by 0001_b.md" in output
    assert "0001_b.md: ID ADR-0001 is also used by 0001_a.md" in output


def test_unprefixed_reference_to_a_missing_adr_is_a_violation(tmp_path: Path) -> None:
    assert "ADR-0099, which does not exist" in findings(tmp_path, {"0001_a.md": current("related: [ADR-0099]")})


def test_prefixed_reference_is_not_resolved(tmp_path: Path) -> None:
    result = run(write_all(tmp_path / "adr", {"0001_a.md": current("related: [elsewhere/ADR-0099]")}))
    assert result.returncode == 0


def test_all_findings_are_reported_in_one_run(tmp_path: Path) -> None:
    output = findings(tmp_path, {"0001_a.md": current("owner: x"), "0002_b.md": current("status: accepted")})
    assert "0001_a.md" in output
    assert "0002_b.md" in output


def test_missing_directory_is_a_usage_error(tmp_path: Path) -> None:
    result = run(tmp_path / "absent")
    assert result.returncode == 2
    assert "not a directory" in result.stderr


class Repository:
    """A git repository whose docs/adr directory changes after a base commit."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.directory = root / "docs" / "adr"
        self.directory.mkdir(parents=True)
        self.git("init", "--quiet", "-b", "main")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Test")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *arguments: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.root), *arguments], capture_output=True, text=True, check=True
        ).stdout.strip()

    def commit(self, files: dict[str, str]) -> str:
        write_all(self.directory, files)
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def remove(self, name: str) -> str:
        (self.directory / name).unlink()
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "remove")
        return self.git("rev-parse", "HEAD")

    def check_since(self, base: str) -> subprocess.CompletedProcess[str]:
        return run(self.directory, "--base", base)


@pytest.fixture
def repository(tmp_path: Path) -> Repository:
    return Repository(tmp_path / "repo")


def test_removing_an_adr_after_the_base_is_allowed(repository: Repository) -> None:
    base = repository.commit({"0001_a.md": current(), "0002_b.md": current()})
    (repository.directory / "0001_a.md").unlink()
    assert repository.check_since(base).returncode == 0


def test_editing_an_adr_after_the_base_is_allowed(repository: Repository) -> None:
    base = repository.commit({"0001_a.md": current()})
    repository.commit({"0001_a.md": current().replace("Text.", "Other text.")})
    assert repository.check_since(base).returncode == 0


def test_a_new_adr_with_an_unused_number_is_allowed(repository: Repository) -> None:
    base = repository.commit({"0001_a.md": current()})
    repository.commit({"0002_b.md": current()})
    assert repository.check_since(base).returncode == 0


def test_a_new_adr_may_take_a_number_above_a_removed_one(repository: Repository) -> None:
    repository.commit({"0001_a.md": current(), "0002_b.md": current()})
    base = repository.remove("0002_b.md")
    repository.commit({"0003_c.md": current()})
    assert repository.check_since(base).returncode == 0


def test_a_new_adr_reusing_a_removed_number_is_a_violation(repository: Repository) -> None:
    repository.commit({"0001_a.md": current(), "0002_b.md": current()})
    base = repository.remove("0002_b.md")
    repository.commit({"0002_c.md": current()})
    result = repository.check_since(base)
    assert result.returncode == 1
    assert "0002_c.md: ID ADR-0002 was used by an ADR" in result.stdout


def test_replacing_an_adr_by_a_file_of_another_name_with_the_same_number_is_a_violation(
    repository: Repository,
) -> None:
    base = repository.commit({"0001_a.md": current()})
    (repository.directory / "0001_a.md").unlink()
    repository.commit(
        {"0001_other.md": current(body="\n# Other\n\nAn entirely different decision with its own words.\n")}
    )
    result = repository.check_since(base)
    assert result.returncode == 1
    assert "0001_other.md: ID ADR-0001 was used by an ADR" in result.stdout


def test_a_shallow_clone_cannot_check_reuse(repository: Repository, tmp_path: Path) -> None:
    repository.commit({"0001_a.md": current()})
    repository.commit({"0002_b.md": current()})
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "--quiet", "--depth", "1", f"file://{repository.root}", str(shallow)], check=True)
    result = run(shallow / "docs" / "adr", "--base", "HEAD")
    assert result.returncode == 2
    assert "shallow" in result.stderr


def test_renaming_an_adr_to_a_removed_number_is_a_violation(repository: Repository) -> None:
    repository.commit({"0001_a.md": current(), "0002_b.md": current(body="\n# B\n\nOther words.\n")})
    repository.remove("0002_b.md")
    base = repository.commit({"0003_c.md": current()})
    (repository.directory / "0003_c.md").rename(repository.directory / "0002_c.md")
    repository.git("add", "-A")
    repository.git("commit", "--quiet", "-m", "rename")
    result = repository.check_since(base)
    assert result.returncode == 1
    assert "0002_c.md: ID ADR-0002 was used by an ADR" in result.stdout


def test_an_untracked_adr_with_a_removed_number_is_a_violation(repository: Repository) -> None:
    repository.commit({"0001_a.md": current()})
    base = repository.remove("0001_a.md")
    write_all(repository.directory, {"0001_b.md": current()})
    assert repository.check_since(base).returncode == 1


def test_a_rename_with_a_heavy_rewrite_is_reported_with_the_way_out(repository: Repository) -> None:
    base = repository.commit({"0001_a.md": current()})
    (repository.directory / "0001_a.md").unlink()
    write_all(repository.directory, {"0001_retitled.md": current(body="\n# Retitled\n\nCompletely new words.\n")})
    result = repository.check_since(base)
    assert result.returncode == 1
    assert "0001_retitled.md: ID ADR-0001 was used by an ADR" in result.stdout
    assert "keep its file name while rewriting it, or rename it in a separate change" in result.stdout


def test_an_id_removed_by_a_merge_commit_cannot_be_taken_again(repository: Repository) -> None:
    repository.commit({"0001_a.md": current()})
    repository.git("checkout", "--quiet", "-b", "side")
    repository.commit({"0002_b.md": current()})
    repository.git("checkout", "--quiet", "main")
    repository.commit({"0003_c.md": current()})
    repository.git("merge", "--quiet", "--no-commit", "--no-ff", "side")
    (repository.directory / "0002_b.md").unlink()
    repository.git("add", "-A")
    repository.git("commit", "--quiet", "-m", "merge")
    base = repository.git("rev-parse", "HEAD")
    repository.commit({"0002_d.md": current(body="\n# D\n\nOther words entirely.\n")})
    assert repository.check_since(base).returncode == 1


def test_renaming_an_existing_adr_keeps_its_number(repository: Repository) -> None:
    base = repository.commit({"0001_a.md": current()})
    (repository.directory / "0001_a.md").rename(repository.directory / "0001_renamed.md")
    repository.git("add", "-A")
    assert repository.check_since(base).returncode == 0


def test_unknown_base_is_a_usage_error(repository: Repository) -> None:
    repository.commit({"0001_a.md": current()})
    result = repository.check_since("no-such-revision")
    assert result.returncode == 2
    assert "cannot read ADRs at the base commit" in result.stderr


def test_base_without_the_directory_has_no_numbers_to_reuse(repository: Repository) -> None:
    repository.git("commit", "--quiet", "--allow-empty", "-m", "empty")
    base = repository.git("rev-parse", "HEAD")
    repository.commit({"0001_a.md": current()})
    assert repository.check_since(base).returncode == 0
