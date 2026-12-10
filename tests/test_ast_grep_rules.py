"""ast-grep rule contracts: every rule has native valid and invalid cases, and every case behaves as declared."""

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.runtime import REPO_ROOT, load_script_module

LINT_ROOT = REPO_ROOT / "agents/hooks/lint"
SG_CONFIG = LINT_ROOT / "sgconfig.yml"
FILE_SCOPED_PATTERN = re.compile(r"^files:", re.MULTILINE)
RULE_FILES = sorted((LINT_ROOT / "rules").glob("*/*.yml"))
SNIPPET_RULE_FILES = [path for path in RULE_FILES if not FILE_SCOPED_PATTERN.search(path.read_text())]
FILE_SCOPED_RULE_IDS = sorted(path.stem for path in RULE_FILES if path not in SNIPPET_RULE_FILES)
CASE_DIRECTORY = LINT_ROOT / "rule-tests"
ID_PATTERN = re.compile(r"^id:\s*(\S+)\s*$", re.MULTILINE)
CASE_SECTION_PATTERN = re.compile(r"^(valid|invalid):\s*\n\s+- ", re.MULTILINE)
SEVERITY_PATTERN = re.compile(r"^severity:\s*(\S+)\s*$", re.MULTILINE)
# A top-level `note:` with an inline value, or a block scalar followed by an indented non-empty line.
NOTE_PATTERN = re.compile(r"^note:[ \t]*(?:[|>][+-]?[ \t]*\n[ \t]+\S|[^\s|>])", re.MULTILINE)


def blocks_without_fix(rule: str) -> bool:
    """Whether a rule blocks edits (severity error) without a `note` that tells the exact fix."""
    return SEVERITY_PATTERN.findall(rule) == ["error"] and NOTE_PATTERN.search(rule) is None


@pytest.mark.parametrize(
    "rule,expected",
    [
        ("severity: error\nmessage: Why.\n", True),
        ("severity: error\nmessage: Why.\nnote: Use y.\n", False),
        ("severity: error\nmessage: Why.\nnote: |\n  Use y.\n", False),
        ("severity: error\nmessage: Why.\nnote: |\n", True),
        ("severity: warning\nmessage: Why.\n", False),
    ],
    ids=["error without note", "inline note", "block note", "empty block note", "warning"],
)
def test_a_blocking_rule_without_a_note_is_recognized(rule: str, expected: bool) -> None:
    assert blocks_without_fix(rule) is expected


def test_every_rule_file_is_named_after_its_id() -> None:
    misnamed = [path.stem for path in RULE_FILES if ID_PATTERN.findall(path.read_text()) != [path.stem]]

    assert misnamed == []


def test_every_rule_has_at_least_one_valid_and_one_invalid_case() -> None:
    assert [path.stem for path in SNIPPET_RULE_FILES if not has_valid_and_invalid_cases(path)] == []


def has_valid_and_invalid_cases(rule_file: Path) -> bool:
    case_file = CASE_DIRECTORY / rule_file.name
    if not case_file.is_file():
        return False
    text = case_file.read_text()
    return ID_PATTERN.findall(text) == [rule_file.stem] and set(CASE_SECTION_PATTERN.findall(text)) == {
        "valid",
        "invalid",
    }


def test_every_case_file_belongs_to_a_rule() -> None:
    rule_names = {path.name for path in RULE_FILES}

    assert sorted(path.name for path in CASE_DIRECTORY.glob("*.yml") if path.name not in rule_names) == []


@pytest.mark.stateful
def test_ast_grep_accepts_every_valid_case_and_reports_every_invalid_case() -> None:
    executable = shutil.which("ast-grep")
    if executable is None:
        reason = "ast-grep is provided by the flake dev shell"
        if os.environ.get("REQUIRE_AST_GREP") == "1":
            pytest.fail(reason)
        pytest.skip(reason)

    result = subprocess.run(
        [executable, "test", "--config", str(SG_CONFIG), "--skip-snapshot-tests"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr


# Snippet tests carry no path, so a rule scoped by `files:` is exercised by scanning named files.
WORKFLOW_PATH = ".github/workflows/ci.yml"
# A workflow that breaks every workflow rule; the same text outside `.github/workflows` must stay clean.
UNSAFE_WORKFLOW = """\
on:
  pull_request:
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd
      - run: echo hi
"""
WORKFLOW_RULE_IDS = (
    "gha_job_timeout_minutes",
    "gha_workflow_permissions_deny_all",
)
FLAGGED_PATHS = {
    "go_no_vague_directory_name": ["util/user.go", "internal/util/user.go", "common/user.go"],
    **{rule_id: [WORKFLOW_PATH] for rule_id in WORKFLOW_RULE_IDS},
    "gha_pinned_uses_version_comment": [WORKFLOW_PATH, "actions/setup/action.yml"],
}
CLEAN_PATHS = {
    **{rule_id: ["config/ci.yml"] for rule_id in (*WORKFLOW_RULE_IDS, "gha_pinned_uses_version_comment")},
    "go_no_vague_directory_name": [
        "user_store.go",
        "util.go",
        "pkg/store/user.go",
        "internal/store/user.go",
        "internal/package/user.go",
    ],
}
SOURCE_BY_SUFFIX = {".go": "package a\n", ".yml": UNSAFE_WORKFLOW}


def require_ast_grep() -> str:
    executable = shutil.which("ast-grep")
    if executable is None:
        reason = "ast-grep is provided by the flake dev shell"
        if os.environ.get("REQUIRE_AST_GREP") == "1":
            pytest.fail(reason)
        pytest.skip(reason)
    return executable


def test_every_file_scoped_rule_has_flagged_and_clean_paths() -> None:
    assert sorted(FLAGGED_PATHS) == FILE_SCOPED_RULE_IDS
    assert sorted(CLEAN_PATHS) == FILE_SCOPED_RULE_IDS


@pytest.mark.stateful
def test_file_scoped_rules_flag_exactly_the_vaguely_named_paths(tmp_path: Path) -> None:
    executable = require_ast_grep()
    for rule_id in FILE_SCOPED_RULE_IDS:
        for relative in FLAGGED_PATHS[rule_id] + CLEAN_PATHS[rule_id]:
            (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / relative).write_text(SOURCE_BY_SUFFIX[Path(relative).suffix])

    result = subprocess.run(
        [executable, "scan", "--config", str(SG_CONFIG), "--no-ignore", "hidden", "--json=compact", "."],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )

    flagged: dict[str, set[str]] = {rule_id: set() for rule_id in FILE_SCOPED_RULE_IDS}
    for hit in json.loads(result.stdout):
        if hit["ruleId"] in flagged:
            flagged[hit["ruleId"]].add(Path(hit["file"]).as_posix().removeprefix("./"))
    assert flagged == {rule_id: set(FLAGGED_PATHS[rule_id]) for rule_id in FILE_SCOPED_RULE_IDS}, result.stderr


@pytest.mark.stateful
def test_directories_above_the_repository_do_not_change_what_the_hook_flags(
    tmp_path: Path, checkout_of: Callable[[Path], Path]
) -> None:
    require_ast_grep()
    static_rule_scan = load_script_module("agents/hooks/lint_format.py", "lint_format_for_ancestors").static_rule_scan
    repository = tmp_path.joinpath("common", "pkg", "util", "tests", "repo")
    clean, flagged = repository / "src/user.go", repository / "util/user.go"
    for path in (clean, flagged):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("package a\n")
    checkout_of(repository)

    report = static_rule_scan.diagnostics([clean, flagged])

    assert [message.split("\n")[0] for message in report.errors + report.advice] == [
        f"Static rule go_no_vague_directory_name · {flagged}:1"
    ]


@pytest.mark.stateful
def test_a_file_name_that_looks_like_an_option_is_scanned_as_a_path(
    tmp_path: Path, checkout_of: Callable[[Path], Path]
) -> None:
    require_ast_grep()
    static_rule_scan = load_script_module("agents/hooks/lint_format.py", "lint_format_for_options").static_rule_scan
    checkout_of(tmp_path)
    option_like = tmp_path / "-U.go"
    option_like.write_text("package a\n")

    assert static_rule_scan.diagnostics([option_like]) == static_rule_scan.Report()
    assert option_like.read_text() == "package a\n"


def test_every_blocking_rule_states_its_fix_in_a_note() -> None:
    assert [path.stem for path in RULE_FILES if blocks_without_fix(path.read_text())] == []
