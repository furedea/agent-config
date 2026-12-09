"""A directory that holds a `.fixtures` marker is a tree of planted inputs, not code the repository runs.

Such trees, like the formatter fixtures of furedea/treefmt-config, are wrong on purpose and belong to no language
project, so the Stop hook neither selects tests for them nor sends them to the model rules.
"""

import subprocess
from pathlib import Path

import pytest
from tests.runtime import REPO_ROOT, load_script_module

fixture_tree = load_script_module("agents/hooks/lib/fixture_tree.py", "fixture_tree")
selection = load_script_module("agents/hooks/lib/check_selection.py", "check_selection")
model_rules_files = load_script_module("agents/hooks/lib/model_rules_files.py", "model_rules_files")

PLANTED = "tests/fixtures/python/bad/ruff/unused.py"


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A repository with no Python project whose `tests/fixtures` declares itself a fixture tree."""
    root = tmp_path / "repository"
    marked = root / "tests/fixtures"
    marked.mkdir(parents=True)
    (marked / ".fixtures").touch()
    planted = root / PLANTED
    planted.parent.mkdir(parents=True)
    planted.write_text("import os\n")
    return root


@pytest.mark.parametrize("path", [PLANTED, "tests/fixtures/README.md", "tests/fixtures/.fixtures"])
def test_files_below_a_marked_directory_are_in_a_fixture_tree(repository: Path, path: str) -> None:
    assert fixture_tree.in_fixture_tree(repository, path)


@pytest.mark.parametrize("path", ["tests/test_format.py", "tests/other/fixtures/bad.py", "flake.nix"])
def test_files_outside_a_marked_directory_are_not(repository: Path, path: str) -> None:
    assert not fixture_tree.in_fixture_tree(repository, path)


def test_a_marker_above_the_repository_root_does_not_mark_it(tmp_path: Path) -> None:
    (tmp_path / ".fixtures").touch()
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    assert not fixture_tree.in_fixture_tree(root, "src/main.py")


def test_planted_sources_need_no_project_marker_and_select_no_tests(repository: Path) -> None:
    rules = selection.load_defaults(REPO_ROOT / "agents/hooks/rules/related_test_defaults.json")
    assert selection.language_plan(repository, rules, (PLANTED,)) == ([], [])


def test_an_unmarked_source_outside_a_project_still_needs_its_marker(repository: Path) -> None:
    rules = selection.load_defaults(REPO_ROOT / "agents/hooks/rules/related_test_defaults.json")
    (repository / "tool.py").touch()
    _, errors = selection.language_plan(repository, rules, ("tool.py",))
    assert errors and "pyproject.toml" in errors[0]


def test_planted_files_are_not_sent_to_the_model_rules(repository: Path) -> None:
    subprocess.run(["git", "init", "--quiet", str(repository)], check=True)
    (repository / "notes.txt").write_text("notes\n")
    chosen = model_rules_files.select(repository, (PLANTED, "notes.txt"), model_rules_files.ReviewedSpan("HEAD"))
    assert chosen.sendable == ("notes.txt",)
    assert chosen.withheld == frozenset()
