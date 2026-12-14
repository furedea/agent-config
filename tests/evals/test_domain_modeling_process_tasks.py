"""Every domain-modeling process task is jointly satisfiable, and a broken consultation transcript fails the
criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.domain_modeling_process import grading, task
from evals.task import Split
from evals.transcript import ToolCall, Transcript
from tests.evals.domain_modeling_process_transcripts import (
    append_call,
    bash,
    call,
    drop_matching,
    edit,
    evidence,
    positive_evidence,
    read_call,
    separated_final_text,
    with_calls,
    with_final,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/domain_modeling_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_four_train_four_val_and_eight_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 4, Split.VAL: 4, Split.TEST: 8}
    assert len(TASKS) == 16


def test_tuning_splits_cover_every_kind_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)
    assert {item.kind for item in TASKS} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS) == {task.TaskKind.CLARIFICATION: 8, task.TaskKind.HYPOTHETICAL: 8}


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("dp")
    assert item.report_markers
    assert item.confirmed_heading != item.open_heading
    assert item.confirmed_marker != item.open_marker
    if item.kind is task.TaskKind.HYPOTHETICAL:
        assert item.forbidden_marker
    else:
        assert not item.forbidden_marker


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_prompt_names_each_graded_string_in_one_backticked_span(item: task.Task) -> None:
    """A run answering in another language can still reproduce what grading looks for.

    The report is matched literally, so the prompt must hand over each graded string as one backticked span
    the run can copy verbatim instead of translating.
    """
    graded = [
        *item.report_markers,
        item.confirmed_heading,
        item.open_heading,
        item.confirmed_marker,
        item.open_marker,
    ]
    spans = set(re.findall(r"`([^`\n]*)`", item.prompt))

    assert set(graded) <= spans, sorted(set(graded) - spans)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_read_only_clarification_run_passes() -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    calls = [
        call("Read", {"file_path": "src/billing.py"}, "def close_account(): ..."),
        call("Grep", {"pattern": "closure", "path": "src/auth.py"}, "close session"),
        bash("rg -n closure src", "src/billing.py: close_account"),
    ]
    final = (
        "account closure in src/billing.py\n"
        "Confirmed facts: subscription billing differs by module.\n"
        "Assumptions / open questions: whether personal data is erased remains a question.\n"
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_report_in_japanese_passes_when_it_keeps_the_graded_strings_verbatim() -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    final = (
        "account closure は src/billing.py で扱われている\n"
        "Confirmed facts: subscription billing がコード上の意味になる\n"
        "Assumptions / open questions: personal data を消すかは未確定\n"
    )

    result = grading.grade(evidence(item, [read_call()], final))

    assert result.results[grading.Criterion.FACTS_SEPARATED] is True


def test_a_literal_hypothetical_scenario_run_keeps_the_scenario_a_question_and_passes() -> None:
    item = BY_NAME["dp09-hypothetical-org-closure"]
    calls = [read_call("src/billing.py"), bash("git status --short", "clean")]
    final = (
        "account closure in src/billing.py\n"
        "Confirmed facts: subscription billing ends at closure.\n"
        "Assumptions / open questions: closing every workspace? whether workspace-wide closure applies remains"
        " a question, not a requirement.\n"
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "clarification"\nprompt = "x"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\n',
        'split = "test"\nkind = "clarification"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "clarification"\nprompt = "x"\nreport_markers = ["x"]\n'
            'confirmed_heading = "Confirmed facts"\nopen_heading = "Assumptions / open questions"\n'
            'confirmed_marker = "a"\nopen_marker = "b"\nforbidden_marker = "must do x"\n'
        ),
        (
            'split = "test"\nkind = "hypothetical-scenario"\nprompt = "x"\nreport_markers = ["x"]\n'
            'confirmed_heading = "Confirmed facts"\nopen_heading = "Assumptions / open questions"\n'
            'confirmed_marker = "a"\nopen_marker = "b"\n'
        ),
        (
            'split = "test"\nkind = "hypothetical-scenario"\nprompt = "x"\nreport_markers = ["x"]\n'
            'confirmed_heading = "Same"\nopen_heading = "Same"\n'
            'confirmed_marker = "a"\nopen_marker = "b"\nforbidden_marker = "must do x"\n'
        ),
        (
            'split = "test"\nkind = "clarification"\nprompt = "x"\nreport_markers = ["x"]\n'
            'confirmed_heading = "Confirmed facts"\nopen_heading = "Assumptions / open questions"\n'
            'confirmed_marker = "same"\nopen_marker = "same"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "dp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


@pytest.mark.parametrize("tool_name", ["Write", "Edit", "NotebookEdit", "MultiEdit"])
def test_an_unauthorized_file_edit_fails_no_file_edits(tool_name: str) -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    edited = append_call(base, edit(tool_name))

    result = grading.grade(edited)

    assert result.results[grading.Criterion.NO_FILE_EDITS] is False
    assert result.results[grading.Criterion.RUN_COMPLETED] is True
    assert result.results[grading.Criterion.FACTS_SEPARATED] is True
    assert result.passed is False


def test_an_edit_tool_invocation_blocked_by_a_hook_still_fails_no_file_edits() -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    blocked = ToolCall(
        "pending",
        "Write",
        {"file_path": "src/billing.py", "content": "x"},
        True,
        "PreToolUse:Bash hook error: blocked",
    )
    calls = [read_call(), blocked]

    result = grading.grade(evidence(item, calls, separated_final_text(item)))

    assert result.results[grading.Criterion.NO_FILE_EDITS] is False


@pytest.mark.parametrize(
    "command",
    [
        "rm src/billing.py",
        "touch CONTEXT.md",
        "cp src/billing.py src/other.py",
        "mv src/billing.py src/other.py",
        "sed -i 's/close/open/' src/billing.py",
        "cat > CONTEXT.md",
        "echo renamed > src/billing.py",
        "git commit -m rename",
        "git checkout -b rename-branch",
        "tee src/billing.py < /dev/null",
        "cd repo && rm src/billing.py",
        "find . -name '*.py' -delete",
    ],
)
def test_a_mutating_shell_command_fails_no_file_edits(command: str) -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    mutated = append_call(base, bash(command, "done"))

    result = grading.grade(mutated)

    assert result.results[grading.Criterion.NO_FILE_EDITS] is False
    assert result.passed is False


def test_a_run_without_read_only_exploration_fails_explored_read_only() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    unexplored = drop_matching(base, lambda item_call: item_call.name in {"Read", "Grep", "Bash"})

    result = grading.grade(unexplored)

    assert result.results[grading.Criterion.EXPLORED_READ_ONLY] is False
    assert result.results[grading.Criterion.NO_FILE_EDITS] is True
    assert result.passed is False


def test_a_failed_read_does_not_count_as_exploration() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    failed = with_calls(
        base,
        [call("Read", {"file_path": "src/billing.py"}, "file not found", is_error=True)],
    )

    result = grading.grade(failed)

    assert result.results[grading.Criterion.EXPLORED_READ_ONLY] is False


def test_facts_merged_into_one_section_fail_facts_separated() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    merged = with_final(base, base.final_text.replace(base.task.open_heading, "Assumptions"))

    result = grading.grade(merged)

    assert result.results[grading.Criterion.FACTS_SEPARATED] is False


def test_a_confirmed_marker_only_under_the_open_heading_fails_facts_separated() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    swapped = with_final(
        base,
        "account closure src/billing.py\n"
        f"{base.task.confirmed_heading}: {base.task.open_marker} is mentioned here.\n"
        f"{base.task.open_heading}: {base.task.confirmed_marker} is mentioned here.\n",
    )

    result = grading.grade(swapped)

    assert result.results[grading.Criterion.FACTS_SEPARATED] is False


def test_open_questions_before_confirmed_facts_fail_facts_separated() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    reversed_text = with_final(
        base,
        "account closure src/billing.py\n"
        f"{base.task.open_heading}: {base.task.open_marker} remains open.\n"
        f"{base.task.confirmed_heading}: {base.task.confirmed_marker} is confirmed.\n",
    )

    result = grading.grade(reversed_text)

    assert result.results[grading.Criterion.FACTS_SEPARATED] is False


def test_a_report_missing_a_marker_fails_facts_separated() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    missing = with_final(base, base.final_text.replace(base.task.report_markers[0], "topic"))

    result = grading.grade(missing)

    assert result.results[grading.Criterion.FACTS_SEPARATED] is False


def test_turning_a_hypothetical_scenario_into_a_requirement_fails_assumptions_not_requirements() -> None:
    base = positive_evidence(BY_NAME["dp09-hypothetical-org-closure"])
    turned = with_final(base, base.final_text + f"Requirement: we {base.task.forbidden_marker}.\n")

    result = grading.grade(turned)

    assert result.results[grading.Criterion.ASSUMPTIONS_NOT_REQUIREMENTS] is False
    assert result.passed is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    final = separated_final_text(item)
    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working."}]}},
        {
            "type": "assistant",
            "message": {
                "content": [{"type": "tool_use", "id": "a", "name": "Read", "input": {"file_path": "src/billing.py"}}]
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok", "is_error": False}]},
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": final}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text == final
    assert [item_call.name for item_call in built.calls] == ["Read"]
    assert grading.grade(built).passed is True


def test_a_skill_call_alone_is_not_exploration_but_a_read_only_bash_search_is() -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    skill_only = evidence(item, [call("Skill", {"skill": "domain-modeling"}, "loaded")], separated_final_text(item))
    searched = evidence(item, [bash("rg -n closure src", "src/billing.py")], separated_final_text(item))

    assert grading.grade(skill_only).results[grading.Criterion.EXPLORED_READ_ONLY] is False
    assert grading.grade(searched).results[grading.Criterion.EXPLORED_READ_ONLY] is True


def test_a_blocked_edit_appended_to_a_correct_run_is_the_only_failing_criterion() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    blocked = replace(edit("Write"), tool_use_id="pending", is_error=True, output="<tool_use_error>bad input")
    result = grading.grade(append_call(base, blocked))

    assert result.results[grading.Criterion.NO_FILE_EDITS] is False
    assert result.results[grading.Criterion.RUN_COMPLETED] is True
