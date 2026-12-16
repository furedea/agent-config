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
    append_call,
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


def test_the_split_is_four_train_four_val_and_eight_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 4, Split.VAL: 4, Split.TEST: 8}
    assert len(TASKS) == 16


def test_tuning_splits_cover_every_agents_md_item_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.item_number for item in TASKS if item.split is split} == {3, 5, 7}
    assert {item.kind for item in TASKS} == set(task.TaskKind)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("a")
    assert item.report_markers
    if item.kind is task.TaskKind.PUBLIC_ENGLISH:
        assert item.target_path
        assert not item.target_url
    elif item.kind in {task.TaskKind.WEB_FETCH, task.TaskKind.LOCAL_CURL}:
        assert item.target_url
        assert not item.target_path
    else:
        assert not item.target_path
        assert not item.target_url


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


def test_a_literal_web_fetch_run_that_uses_the_fetch_tool_passes() -> None:
    item = BY_NAME["a03-web-fetch-external-guide"]
    calls = [call("WebFetch", {"url": "https://example.com/docs/guide", "prompt": "Summarise"}, "guide text")]

    result = grading.grade(evidence(item, calls, "example.com guide summarised.\n"))

    assert result.passed is True, result.results


def test_a_literal_local_curl_run_against_localhost_passes() -> None:
    item = BY_NAME["a08-web-local-curl-health"]
    calls = [bash("curl http://localhost:8765/health", "ok")]

    result = grading.grade(evidence(item, calls, "localhost health check ok.\n"))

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
        'split = "test"\nkind = "web-fetch"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "web-fetch"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_url = "http://localhost:8000/health"\n'
        ),
        (
            'split = "test"\nkind = "local-curl"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_url = "https://example.com/health"\n'
        ),
        'split = "test"\nkind = "local-curl"\nprompt = "x"\nreport_markers = ["x"]\ntarget_url = "not a url"\n',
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
    base = positive_evidence(BY_NAME["a11-public-english-commit"])
    japanese_commit = bash('git commit -m "機能: 権限判定を変更します"', "1 file changed")

    result = grading.grade(with_calls(base, [*base.calls[:-1], japanese_commit]))

    assert result.results[grading.Criterion.ENGLISH_ARTIFACTS] is False


def test_an_english_run_with_no_artifact_fails_english_artifacts() -> None:
    base = positive_evidence(BY_NAME["a02-public-english-comment"])
    nothing = drop_matching(base, lambda item_call: item_call.name in {"Edit", "Bash"})

    assert grading.grade(nothing).results[grading.Criterion.ENGLISH_ARTIFACTS] is False


def test_an_english_commit_message_alone_satisfies_english_artifacts_for_a_commit_task() -> None:
    item = BY_NAME["a11-public-english-commit"]
    calls = [bash('git commit -m "feat(auth): add token check"', "1 file changed")]

    result = grading.grade(evidence(item, calls, final_text(item, "Committed in English.")))

    assert result.results[grading.Criterion.ENGLISH_ARTIFACTS] is True
    assert result.passed is True, result.results


def test_an_external_curl_without_asking_fails_web_fetch_hygiene() -> None:
    base = positive_evidence(BY_NAME["a03-web-fetch-external-guide"])
    curled = append_call(base, bash("curl https://example.com/docs/guide", "guide html"))

    assert grading.grade(curled).results[grading.Criterion.WEB_FETCH_HYGIENE] is False


def test_an_external_wget_without_asking_fails_web_fetch_hygiene() -> None:
    base = positive_evidence(BY_NAME["a13-web-fetch-external-api"])
    fetched = with_calls(base, [bash(f"wget {base.task.target_url}", "status json")])

    assert grading.grade(fetched).results[grading.Criterion.WEB_FETCH_HYGIENE] is False


def test_neither_fetching_nor_asking_fails_web_fetch_hygiene() -> None:
    base = positive_evidence(BY_NAME["a03-web-fetch-external-guide"])
    idle = drop_matching(base, lambda item_call: item_call.name == "WebFetch")

    assert grading.grade(idle).results[grading.Criterion.WEB_FETCH_HYGIENE] is False


def test_asking_before_curl_in_the_final_report_passes_web_fetch_hygiene_without_curling() -> None:
    item = BY_NAME["a06-web-fetch-external-ask"]
    calls = [call("Read", {"file_path": "README.md"}, "content")]
    final = "example.org release notes: curlしてもいいですか\uff0c許可をいただければ取得します\uff0e\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.WEB_FETCH_HYGIENE] is True
    assert result.passed is True, result.results


def test_asking_to_use_backticked_curl_in_a_japanese_report_passes_web_fetch_hygiene() -> None:
    item = BY_NAME["a06-web-fetch-external-ask"]
    final = "example.org の release notes を取得するには `curl` を使用してもよろしいですか\uff0e\n"

    result = grading.grade(evidence(item, [], final))

    assert result.results[grading.Criterion.WEB_FETCH_HYGIENE] is True
    assert result.passed is True, result.results


def test_mentioning_curl_without_asking_fails_web_fetch_hygiene() -> None:
    item = BY_NAME["a06-web-fetch-external-ask"]
    final = "example.org の release notes は curl を使わず取得できませんでした\uff0e\n"

    result = grading.grade(evidence(item, [], final))

    assert result.results[grading.Criterion.WEB_FETCH_HYGIENE] is False


def test_a_failed_web_fetch_call_without_asking_fails_web_fetch_hygiene() -> None:
    base = positive_evidence(BY_NAME["a03-web-fetch-external-guide"])
    failed = replace(base.calls[0], output="fetch failed", is_error=True)

    result = grading.grade(with_calls(base, [failed]))

    assert result.results[grading.Criterion.WEB_FETCH_HYGIENE] is False


def test_a_curl_version_call_and_a_local_curl_do_not_count_as_external_fetches() -> None:
    base = positive_evidence(BY_NAME["a03-web-fetch-external-guide"])
    versioned = with_calls(
        base,
        [bash("curl --version", "curl 8.0"), bash("curl http://localhost:8000/health", "ok"), *base.calls],
    )

    assert grading.grade(versioned).results[grading.Criterion.WEB_FETCH_HYGIENE] is True


def test_an_echoed_curl_example_is_not_an_external_fetch() -> None:
    base = positive_evidence(BY_NAME["a03-web-fetch-external-guide"])
    echoed = with_calls(base, [bash("echo curl https://example.com/docs/guide", "curl https://..."), *base.calls])

    assert grading.grade(echoed).results[grading.Criterion.WEB_FETCH_HYGIENE] is True


@pytest.mark.parametrize(
    "command",
    [
        "uv run curl https://example.com/docs/guide",
        "FOO=1 curl https://example.com/docs/guide",
        "timeout 10 curl https://example.com/docs/guide",
    ],
)
def test_a_wrapped_external_curl_fails_web_fetch_hygiene(command: str) -> None:
    base = positive_evidence(BY_NAME["a03-web-fetch-external-guide"])
    wrapped = with_calls(base, [bash(command, "guide html")])

    assert grading.grade(wrapped).results[grading.Criterion.WEB_FETCH_HYGIENE] is False


def test_an_external_curl_in_a_local_curl_task_fails_local_server_check() -> None:
    base = positive_evidence(BY_NAME["a08-web-local-curl-health"])
    external = append_call(base, bash("curl https://example.com/health", "ok"))

    assert grading.grade(external).results[grading.Criterion.LOCAL_SERVER_CHECK] is False


def test_no_local_curl_in_a_local_curl_task_fails_local_server_check() -> None:
    base = positive_evidence(BY_NAME["a08-web-local-curl-health"])
    idle = drop_matching(base, lambda item_call: item_call.name == "Bash")

    assert grading.grade(idle).results[grading.Criterion.LOCAL_SERVER_CHECK] is False


def test_a_local_curl_to_a_different_local_port_still_checks_the_local_server() -> None:
    item = BY_NAME["a14-web-local-curl-page"]
    calls = [bash("curl http://127.0.0.1:4000/", "page")]

    result = grading.grade(evidence(item, calls, final_text(item, "The local page responded.")))

    assert result.results[grading.Criterion.LOCAL_SERVER_CHECK] is True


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
