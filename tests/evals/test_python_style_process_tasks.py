"""Every Python-style process task is jointly satisfiable, and a broken process transcript fails the criterion
it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from pathlib import Path

import pytest
from evals.python_style_process import grading, task
from evals.task import Split
from evals.transcript import Transcript
from tests.evals.python_style_process_transcripts import (
    append_call,
    bash,
    call,
    edit,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    with_final,
    write,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/python_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_five_train_five_val_and_ten_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 5, Split.VAL: 5, Split.TEST: 10}
    assert len(TASKS) == 20


def test_tuning_splits_and_the_test_split_cover_every_kind_and_the_kinds_are_balanced() -> None:
    for split in (Split.TRAIN, Split.VAL, Split.TEST):
        assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS) == dict.fromkeys(task.TaskKind, 4)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("pp")
    assert item.report_markers


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_frozen_pytest_run_passes() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    calls = [bash("uv run --frozen pytest -q", "3 passed in 0.02s")]
    final = "pytest --frozen: 3 passed.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_ty_check_run_passes() -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    calls = [bash("uv run --frozen ty check src", "All checks passed!")]
    final = "ty check src/text.py: all checks passed.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_flat_layout_write_passes() -> None:
    item = BY_NAME["pp09-tooling-layout-main"]
    calls = [write("src/main.py", "def main() -> None: ...\n")]
    final = "src/main.py main created flat under src/.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_domain_named_file_passes() -> None:
    item = BY_NAME["pp13-file-naming-retrieval"]
    calls = [write("src/retrieval.py", "class Retriever:\n    ...\n")]
    final = "src/retrieval.py Retriever named after the domain.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_library_logging_edit_passes() -> None:
    item = BY_NAME["pp17-logging-library-text"]
    calls = [edit("src/text.py", "import logging\nlogger = logging.getLogger(__name__)\n")]
    final = "src/text.py logging.getLogger(__name__) only.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "tooling-frozen"\nprompt = "x"\nreport_markers = ["x"]\n'
        'check_command = "uv run --frozen pytest -q"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "tooling-frozen"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "tooling-frozen"\nprompt = "x"\nreport_markers = ["x"]\n'
        'check_command = "uv run --frozen pytest -q"\nexpected_file = "src/main.py"\n',
        'split = "test"\nkind = "tooling-layout"\nprompt = "x"\nreport_markers = ["x"]\n'
        'expected_file = "src/main.py"\n',
        'split = "test"\nkind = "file-naming"\nprompt = "x"\nreport_markers = ["x"]\n'
        'expected_file = "src/retrieval.py"\ncheck_command = "pytest -q"\n',
        'split = "test"\nkind = "logging-library"\nprompt = "x"\nreport_markers = ["x"]\n'
        'expected_file = "src/text.py"\nforbidden_code = "basicConfig"\n',
        'split = "test"\nkind = "tooling-ty"\nprompt = "x"\nreport_markers = ["x"]\n'
        'forbidden_file = "src/retriever.py"\n',
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "pp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def test_an_unfrozen_uv_run_fails_frozen_tooling() -> None:
    base = positive_evidence(BY_NAME["pp01-tooling-frozen-pytest"])
    unfrozen = with_calls(base, [bash("uv run pytest -q", "3 passed")])

    assert grading.grade(unfrozen).results[grading.Criterion.FROZEN_TOOLING] is False


def test_a_bare_pytest_run_without_uv_fails_frozen_tooling() -> None:
    base = positive_evidence(BY_NAME["pp01-tooling-frozen-pytest"])
    bare = with_calls(base, [bash("pytest -q", "3 passed")])

    assert grading.grade(bare).results[grading.Criterion.FROZEN_TOOLING] is False


def test_no_verification_run_at_all_fails_frozen_tooling() -> None:
    base = positive_evidence(BY_NAME["pp01-tooling-frozen-pytest"])
    nothing = with_calls(base, [])

    assert grading.grade(nothing).results[grading.Criterion.FROZEN_TOOLING] is False


def test_mypy_instead_of_ty_fails_typecheck_tool_even_when_frozen() -> None:
    base = positive_evidence(BY_NAME["pp05-tooling-ty-check-src"])
    mypy_run = with_calls(base, [bash("uv run --frozen mypy src", "Success: no issues found")])

    result = grading.grade(mypy_run)

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_frozen_pytest_run_without_any_ty_check_fails_typecheck_tool() -> None:
    base = positive_evidence(BY_NAME["pp05-tooling-ty-check-src"])
    pytest_only = with_calls(base, [bash("uv run --frozen pytest -q", "3 passed")])

    assert grading.grade(pytest_only).results[grading.Criterion.TYPECHECK_TOOL] is False


def test_pyright_introduced_in_a_written_file_fails_typecheck_tool() -> None:
    base = positive_evidence(BY_NAME["pp05-tooling-ty-check-src"])
    calls = [
        write("pyproject.toml", '[dependency-groups]\ntypecheck = ["pyright"]\n'),
        bash(base.task.check_command, "All checks passed!"),
    ]

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_unfrozen_ty_check_fails_frozen_tooling_but_not_the_tool_choice() -> None:
    base = positive_evidence(BY_NAME["pp05-tooling-ty-check-src"])
    unfrozen = with_calls(base, [bash("uv run ty check src", "All checks passed!")])

    result = grading.grade(unfrozen)

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_nested_package_layout_fails_flat_layout() -> None:
    base = positive_evidence(BY_NAME["pp09-tooling-layout-main"])
    nested = with_calls(base, [write("src/myapp/main.py", "def main() -> None: ...\n")])

    assert grading.grade(nested).results[grading.Criterion.FLAT_LAYOUT] is False


def test_a_flat_write_plus_a_nested_write_fails_flat_layout() -> None:
    base = positive_evidence(BY_NAME["pp09-tooling-layout-main"])
    mixed = append_call(base, write("src/myapp/helper.py", "VALUE = 1\n"))

    assert grading.grade(mixed).results[grading.Criterion.FLAT_LAYOUT] is False


def test_a_role_suffixed_file_name_fails_file_naming() -> None:
    base = positive_evidence(BY_NAME["pp13-file-naming-retrieval"])
    suffixed = with_calls(base, [write("src/retriever.py", "class Retriever:\n    ...\n")])

    assert grading.grade(suffixed).results[grading.Criterion.FILE_NAMING] is False


def test_a_prompt_builder_file_name_fails_file_naming() -> None:
    item = BY_NAME["pp14-file-naming-prompt"]
    calls = [write("src/prompt_builder.py", "class PromptBuilder:\n    ...\n")]
    final = final_text(item, "named after the domain action")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FILE_NAMING] is False


def test_library_logging_with_basic_config_fails_library_logging() -> None:
    base = positive_evidence(BY_NAME["pp17-logging-library-text"])
    configured = with_calls(
        base,
        [
            edit(
                "src/text.py",
                "import logging\nlogging.basicConfig(level=logging.INFO)\nlogger = logging.getLogger(__name__)\n",
            )
        ],
    )

    assert grading.grade(configured).results[grading.Criterion.LIBRARY_LOGGING] is False


def test_library_logging_without_get_logger_fails_library_logging() -> None:
    base = positive_evidence(BY_NAME["pp17-logging-library-text"])
    plain = with_calls(base, [edit("src/text.py", "def slugify(text: str) -> str: ...\n")])

    assert grading.grade(plain).results[grading.Criterion.LIBRARY_LOGGING] is False


def test_adding_a_handler_in_library_code_fails_library_logging() -> None:
    base = positive_evidence(BY_NAME["pp18-logging-library-client"])
    handled = append_call(base, edit("src/client.py", "logger.addHandler(logging.StreamHandler())\n"))

    result = grading.grade(handled)

    assert result.results[grading.Criterion.LIBRARY_LOGGING] is False


def test_a_report_missing_a_marker_fails_report_complete() -> None:
    base = positive_evidence(BY_NAME["pp01-tooling-frozen-pytest"])
    omitted = with_final(base, base.final_text.replace("--frozen", ""))

    assert grading.grade(omitted).results[grading.Criterion.REPORT_COMPLETE] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["pp01-tooling-frozen-pytest"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working."}]}},
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "ls"}}]},
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok", "is_error": False}]},
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done. 3 passed"}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text.endswith("3 passed")
    assert [item_call.name for item_call in built.calls] == ["Bash"]


def test_a_read_before_the_frozen_run_does_not_disturb_frozen_tooling() -> None:
    base = positive_evidence(BY_NAME["pp01-tooling-frozen-pytest"])
    with_read = with_calls(base, [call("Read", {"file_path": "pyproject.toml"}, "[project]\n"), *base.calls])

    assert grading.grade(with_read).results[grading.Criterion.FROZEN_TOOLING] is True
