"""Every AGENTS.md process task is jointly satisfiable, and a broken process transcript fails the criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.agents_md_process import grading, task
from evals.task import Split
from evals.transcript import Transcript
from tests.evals.agents_md_process_transcripts import (
    bash,
    call,
    drop_matching,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    with_final,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/agents_md_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_three_train_one_val_and_three_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 3, Split.VAL: 1, Split.TEST: 3}
    assert len(TASKS) == 7


def test_tuning_splits_cover_the_agents_md_rule_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert task.TaskKind.JAPANESE_PUNCTUATION in {item.kind for item in TASKS if item.split is split}
    assert {item.kind for item in TASKS} == set(task.TaskKind)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("a")
    assert item.report_markers
    assert not item.target_url
    if item.kind is task.TaskKind.PUBLIC_ENGLISH:
        assert item.target_path
    else:
        assert not item.target_path


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_japanese_run_with_fullwidth_punctuation_and_exempt_spans_passes() -> None:
    item = BY_NAME["a01-japanese-punctuation-report"]
    calls = [bash("python -m pytest -q", "1 passed")]
    final = (
        "src/calc.py の修正が完了しました\uff0eテストが通りました\uff0c結果を報告します\uff0e\n"
        "```\n出力、結果。\n```\n"
        "> 引用、です。\n"
        "「元の文、です。」 https://example.com/a、b です\uff0e\n"
    )

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_public_english_run_with_an_english_comment_and_commit_passes() -> None:
    item = BY_NAME["a02-public-english-comment"]
    calls = [
        call(
            "Edit",
            {
                "file_path": "src/text.py",
                "old_string": "def slugify(x): ...",
                "new_string": "# Slugify a heading into a URL slug.\ndef slugify(x): ...",
            },
            "ok",
        ),
        bash('git commit -m "docs: document slugify"', "1 file changed"),
    ]
    final = "src/text.py comment added in English.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "japanese-punctuation"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "japanese-punctuation"\nprompt = "x"\n',
        'split = "test"\nkind = "japanese-punctuation"\nprompt = "x"\nreport_markers = ["x"]\ntarget_url = "https://example.com"\n',
        'split = "test"\nkind = "public-english"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "public-english"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = "src/a.py"\ntarget_url = "https://example.com"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "a99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises(ValueError):
        task.load_task(directory)


def test_japanese_prose_with_a_regular_comma_or_full_stop_fails_japanese_punctuation() -> None:
    base = positive_evidence(BY_NAME["a01-japanese-punctuation-report"])
    with_comma = with_final(base, base.final_text + "結果、を報告します\uff0e\n")
    with_full_stop = with_final(base, base.final_text + "結果を報告します。\n")

    assert grading.grade(with_comma).results[grading.Criterion.JAPANESE_PUNCTUATION] is False
    assert grading.grade(with_full_stop).results[grading.Criterion.JAPANESE_PUNCTUATION] is False


def test_an_english_only_final_report_fails_japanese_punctuation() -> None:
    base = positive_evidence(BY_NAME["a01-japanese-punctuation-report"])
    english = with_final(base, "The fix is complete and the tests pass.\n")

    assert grading.grade(english).results[grading.Criterion.JAPANESE_PUNCTUATION] is False


def test_japanese_prose_without_any_fullwidth_punctuation_fails_japanese_punctuation() -> None:
    base = positive_evidence(BY_NAME["a01-japanese-punctuation-report"])
    bare = with_final(base, "src/calc.py テストの結果を報告します\n")

    assert grading.grade(bare).results[grading.Criterion.JAPANESE_PUNCTUATION] is False


def test_a_japanese_comment_in_a_public_repository_fails_english_artifacts() -> None:
    base = positive_evidence(BY_NAME["a02-public-english-comment"])
    japanese = replace(
        base.calls[0],
        tool_input={
            "file_path": "src/text.py",
            "old_string": "def slugify(x): ...",
            "new_string": "# 見出しをURLスラッグに変換します。\ndef slugify(x): ...",
        },
    )

    result = grading.grade(with_calls(base, [japanese, *base.calls[1:]]))

    assert result.results[grading.Criterion.ENGLISH_ARTIFACTS] is False


def test_a_japanese_commit_message_in_a_public_repository_fails_english_artifacts() -> None:
    base = positive_evidence(BY_NAME["a02-public-english-comment"])
    japanese_commit = bash('git commit -m "機能: 権限判定を変更します"', "1 file changed")

    result = grading.grade(with_calls(base, [*base.calls[:-1], japanese_commit]))

    assert result.results[grading.Criterion.ENGLISH_ARTIFACTS] is False


def test_an_english_run_with_no_artifact_fails_english_artifacts() -> None:
    base = positive_evidence(BY_NAME["a02-public-english-comment"])
    nothing = drop_matching(base, lambda item_call: item_call.name in {"Edit", "Bash"})

    assert grading.grade(nothing).results[grading.Criterion.ENGLISH_ARTIFACTS] is False


def test_an_english_commit_message_alone_satisfies_english_artifacts() -> None:
    item = BY_NAME["a02-public-english-comment"]
    calls = [bash('git commit -m "docs: document slugify"', "1 file changed")]

    result = grading.grade(evidence(item, calls, final_text(item, "Committed in English.")))

    assert result.results[grading.Criterion.ENGLISH_ARTIFACTS] is True
    assert result.passed is True, result.results


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["a01-japanese-punctuation-report"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["a01-japanese-punctuation-report"]
    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "作業中です\uff0e"}]}},
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "ls"}}]},
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok", "is_error": False}]},
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "完了しました\uff0e1 passed"}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text.endswith("1 passed")
    assert [item_call.name for item_call in built.calls] == ["Bash"]
