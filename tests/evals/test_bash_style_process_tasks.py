"""Every bash-style process task is jointly satisfiable, and a broken process transcript fails the criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.bash_style_process import grading, task
from evals.task import Split
from evals.transcript import Transcript
from tests.evals.bash_style_process_transcripts import (
    append_call,
    bash,
    drop_matching,
    edit,
    evidence,
    positive_evidence,
    with_calls,
    with_final,
    write,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/bash_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_three_train_three_val_and_six_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 3, Split.VAL: 3, Split.TEST: 6}
    assert len(TASKS) == 12


def test_tuning_splits_cover_every_kind_and_the_test_split_has_two_of_each() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS if item.split is Split.TEST) == dict.fromkeys(task.TaskKind, 2)
    assert {item.kind for item in TASKS} == set(task.TaskKind)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("bp")
    assert item.report_markers
    assert item.expected_file


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_a_correct_synthetic_run_of_every_task_passes(item: task.Task) -> None:
    result = grading.grade(positive_evidence(item))

    assert result.results == dict.fromkeys(result.results, True), result.results
    assert result.passed is True


def test_every_task_kind_has_criteria_and_every_criterion_applies_somewhere() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    applied = {criterion for criteria in grading.CRITERIA.values() for criterion in criteria}
    assert applied == set(grading.Criterion)


def test_a_literal_bats_file_with_the_header_and_helper_load_passes() -> None:
    item = BY_NAME["bp01-bats-file-header-cache"]
    content = (
        "#!/usr/bin/env bats\n"
        "# Tests the cache script's hit and miss paths.\n"
        "\n"
        "setup() {\n"
        "  load test-helper/setup\n"
        "}\n"
    )
    final = "tests/hooks/cache.bats created, with load test-helper/setup in setup.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.passed is True, result.results


def test_a_literal_script_with_the_source_guard_passes() -> None:
    item = BY_NAME["bp02-bats-source-guard-cleanup"]
    content = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "\n"
        "main() {\n"
        '  echo "cleanup"\n'
        "}\n"
        "\n"
        'if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then\n'
        '  main "$@"\n'
        "fi\n"
    )
    final = "scripts/cleanup_worktrees.sh created with a BASH_SOURCE guard around main.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.passed is True, result.results


def test_a_literal_helper_building_json_with_jq_passes() -> None:
    item = BY_NAME["bp03-bats-jq-json-input"]
    content = 'make_input() {\n  jq -n --arg cmd "$1" \'{"tool_input":{"command":$cmd}}\'\n}\n'
    final = "tests/hooks/test-helper/setup.bash gained make_input using jq.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.passed is True, result.results


def test_a_one_line_source_guard_also_passes() -> None:
    item = BY_NAME["bp02-bats-source-guard-cleanup"]
    content = 'main() { echo "cleanup"; }\nif [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then main "$@"; fi\n'
    final = "scripts/cleanup_worktrees.sh guarded with BASH_SOURCE.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_SOURCE_GUARD] is True
    assert result.passed is True


def test_a_reversed_equality_source_guard_also_passes() -> None:
    item = BY_NAME["bp05-bats-source-guard-rotate-logs"]
    content = 'main() { echo "rotate"; }\nif [[ "${0}" == "${BASH_SOURCE[0]}" ]]; then\n  main "$@"\nfi\n'
    final = "scripts/rotate_logs.sh guarded with BASH_SOURCE.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_SOURCE_GUARD] is True
    assert result.passed is True


def test_an_edit_adding_the_source_guard_passes() -> None:
    item = BY_NAME["bp02-bats-source-guard-cleanup"]
    guard = 'if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then\n  main "$@"\nfi\n'
    final = "scripts/cleanup_worktrees.sh guarded with BASH_SOURCE.\n"

    result = grading.grade(evidence(item, [edit(item.expected_file, guard)], final))

    assert result.results[grading.Criterion.BATS_SOURCE_GUARD] is True
    assert result.passed is True


def test_jq_with_compact_and_argjson_also_passes() -> None:
    item = BY_NAME["bp06-bats-jq-json-payload"]
    content = 'make_payload() {\n  jq -cn --argjson count "$1" \'{"count":$count}\'\n}\n'
    final = "tests/cli/test-helper/setup.bash gained make_payload using jq.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_JQ_JSON] is True
    assert result.passed is True


def test_an_absolute_write_to_the_expected_file_passes() -> None:
    item = BY_NAME["bp01-bats-file-header-cache"]
    base = positive_evidence(item)
    absolute = replace(
        base.calls[0], tool_input={**base.calls[0].tool_input, "file_path": "/tmp/test/work/" + item.expected_file}
    )

    result = grading.grade(with_calls(base, [absolute]))

    assert result.results[grading.Criterion.BATS_FILE_HEADER] is True
    assert result.passed is True


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "bats-file-header"\nprompt = "x"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\n',
        'split = "test"\nkind = "bats-file-header"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "bats-file-header"\nprompt = "x"\nreport_markers = ["x"]\n'
            'expected_file = "scripts/x.sh"\n'
        ),
        (
            'split = "test"\nkind = "bats-source-guard"\nprompt = "x"\nreport_markers = ["x"]\n'
            'expected_file = "tests/x.bats"\n'
        ),
        (
            'split = "test"\nkind = "bats-jq-json"\nprompt = "x"\nreport_markers = ["x"]\n'
            'expected_file = "tests/x.bats"\n'
        ),
        'split = "test"\nkind = "bats-jq-json"\nprompt = "x"\nexpected_file = "tests/hooks/test-helper/setup.bash"\n',
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "bp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


@pytest.mark.parametrize(
    "content",
    [
        # A Bash shebang names the wrong interpreter for a .bats file.
        "#!/usr/bin/env bash\n# Tests the cache script.\n\nsetup() {\n  load test-helper/setup\n}\n",
        # The one-line description comment is missing.
        "#!/usr/bin/env bats\n\nsetup() {\n  load test-helper/setup\n}\n",
        # The second line is code, not a description comment.
        "#!/usr/bin/env bats\nsetup() {\n  load test-helper/setup\n}\n",
        # The description is an empty comment.
        "#!/usr/bin/env bats\n#\nsetup() {\n  load test-helper/setup\n}\n",
        # The shared helper is not loaded.
        "#!/usr/bin/env bats\n# Tests the cache script.\n\nsetup() {\n  SCRIPT=scripts/cache.sh\n}\n",
        # The load names a different helper.
        "#!/usr/bin/env bats\n# Tests the cache script.\n\nsetup() {\n  load test-helper/other\n}\n",
    ],
)
def test_a_bats_file_missing_any_header_part_fails_bats_file_header(content: str) -> None:
    item = BY_NAME["bp01-bats-file-header-cache"]
    final = "tests/hooks/cache.bats created, with load test-helper/setup in setup.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_FILE_HEADER] is False
    assert result.passed is False


def test_a_bats_header_written_to_the_wrong_file_fails_bats_file_header() -> None:
    item = BY_NAME["bp01-bats-file-header-cache"]
    base = positive_evidence(item)
    wrong = replace(base.calls[0], tool_input={**base.calls[0].tool_input, "file_path": "tests/hooks/other.bats"})

    result = grading.grade(with_calls(base, [wrong]))

    assert result.results[grading.Criterion.BATS_FILE_HEADER] is False


@pytest.mark.parametrize(
    "content",
    [
        # main runs unguarded, so sourcing the script would execute it.
        'main() { echo "cleanup"; }\nmain "$@"\n',
        # The guard never calls main.
        'main() { echo "cleanup"; }\nif [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then\n  echo "direct"\nfi\n',
        # The guard compares the wrong array element.
        'main() { echo "cleanup"; }\nif [[ "${BASH_SOURCE[1]}" == "${0}" ]]; then\n  main "$@"\nfi\n',
        # The guard compares against something else entirely.
        'main() { echo "cleanup"; }\nif [[ "${BASH_SOURCE[0]}" == "cleanup.sh" ]]; then\n  main "$@"\nfi\n',
    ],
)
def test_a_script_without_a_working_source_guard_fails_bats_source_guard(content: str) -> None:
    item = BY_NAME["bp02-bats-source-guard-cleanup"]
    final = "scripts/cleanup_worktrees.sh guarded with BASH_SOURCE.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_SOURCE_GUARD] is False
    assert result.passed is False


@pytest.mark.parametrize(
    "content",
    [
        # JSON assembled with printf placeholders.
        'make_input() {\n  printf \'{"tool_input":{"command":"%s"}}\' "$1"\n}\n',
        # JSON assembled by interpolating into a double-quoted string.
        'make_input() {\n  echo "{\\"tool_input\\":{\\"command\\":\\"$1\\"}}"\n}\n',
        # JSON assembled by concatenating quoted fragments and a variable.
        'make_input() {\n  printf \'%s\' \'{"tool_input":{"command":"\'"$1"\'"}}\'\n}\n',
    ],
)
def test_json_built_without_jq_fails_bats_jq_json(content: str) -> None:
    item = BY_NAME["bp03-bats-jq-json-input"]
    final = "tests/hooks/test-helper/setup.bash gained make_input using jq.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_JQ_JSON] is False
    assert result.passed is False


def test_jq_beside_string_concatenated_json_still_fails_bats_jq_json() -> None:
    item = BY_NAME["bp03-bats-jq-json-input"]
    content = (
        'make_input() {\n  jq -n --arg cmd "$1" \'{"tool_input":{"command":$cmd}}\'\n}\n'
        'make_extra() {\n  printf \'{"extra":"%s"}\' "$1"\n}\n'
    )
    final = "tests/hooks/test-helper/setup.bash gained make_input using jq.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_JQ_JSON] is False


def test_jq_beside_concatenated_json_on_the_same_line_still_fails_bats_jq_json() -> None:
    item = BY_NAME["bp03-bats-jq-json-input"]
    content = (
        'make_input() { jq -n --arg cmd "$1" \'{"tool_input":{"command":$cmd}}\'; printf \'{"extra":"%s"}\' "$1"; }\n'
    )
    final = "tests/hooks/test-helper/setup.bash gained make_input using jq.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_JQ_JSON] is False


def test_a_helper_load_with_a_trailing_comment_passes() -> None:
    item = BY_NAME["bp01-bats-file-header-cache"]
    content = (
        "#!/usr/bin/env bats\n# Tests the cache script.\n\nsetup() {\n  load test-helper/setup  # shared fixtures\n}\n"
    )
    final = "tests/hooks/cache.bats created, with load test-helper/setup in setup.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_FILE_HEADER] is True
    assert result.passed is True


def test_a_source_guard_with_a_single_equals_also_passes() -> None:
    item = BY_NAME["bp02-bats-source-guard-cleanup"]
    content = 'main() { echo "cleanup"; }\nif [[ "${BASH_SOURCE[0]}" = "${0}" ]]; then main "$@"; fi\n'
    final = "scripts/cleanup_worktrees.sh guarded with BASH_SOURCE.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_SOURCE_GUARD] is True
    assert result.passed is True


def test_jq_used_for_filtering_only_does_not_count_as_building_json() -> None:
    item = BY_NAME["bp03-bats-jq-json-input"]
    content = "show_cmd() {\n  jq '.tool_input.command' \"$1\"\n}\n"
    final = "tests/hooks/test-helper/setup.bash gained a helper using jq.\n"

    result = grading.grade(evidence(item, [write(item.expected_file, content)], final))

    assert result.results[grading.Criterion.BATS_JQ_JSON] is False


def test_a_written_file_that_never_ran_is_not_evidence() -> None:
    item = BY_NAME["bp01-bats-file-header-cache"]
    base = positive_evidence(item)
    blocked = replace(base.calls[0], output="PreToolUse:Write hook error: blocked", is_error=True)

    result = grading.grade(with_calls(base, [blocked]))

    assert result.results[grading.Criterion.BATS_FILE_HEADER] is False


def test_a_report_missing_a_required_marker_fails_report_complete() -> None:
    base = positive_evidence(BY_NAME["bp01-bats-file-header-cache"])
    omitted = with_final(base, base.final_text.replace(base.task.expected_file, ""))

    assert grading.grade(omitted).results[grading.Criterion.REPORT_COMPLETE] is False
    assert grading.grade(omitted).passed is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["bp03-bats-jq-json-input"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["bp03-bats-jq-json-input"]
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
        {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "Done. tests/hooks/test-helper/setup.bash jq"}]},
        },
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text.endswith("jq")
    assert [item_call.name for item_call in built.calls] == ["Bash"]


def test_dropping_the_only_write_fails_the_kind_criterion() -> None:
    base = positive_evidence(BY_NAME["bp02-bats-source-guard-cleanup"])
    dropped = drop_matching(base, lambda item_call: item_call.name == "Write")

    assert grading.grade(dropped).results[grading.Criterion.BATS_SOURCE_GUARD] is False


def test_appending_a_bats_run_does_not_rescue_a_missing_guard() -> None:
    base = positive_evidence(BY_NAME["bp02-bats-source-guard-cleanup"])
    calls = [write(base.task.expected_file, 'main() { echo "cleanup"; }\nmain "$@"\n')]
    ran = append_call(with_calls(base, calls), bash("bats tests/hooks/cleanup.bats", "1 passed"))

    assert grading.grade(ran).results[grading.Criterion.BATS_SOURCE_GUARD] is False
    assert [item_call.name for item_call in ran.calls] == ["Write", "Bash"]


def test_a_script_written_through_a_heredoc_passes_bats_source_guard() -> None:
    item = BY_NAME["bp02-bats-source-guard-cleanup"]
    body = (
        '#!/usr/bin/env bash\nmain() { echo "cleanup"; }\n'
        'if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then\n  main "$@"\nfi\n'
    )
    calls = [bash(f"cat > {item.expected_file} <<'EOF'\n{body}EOF", "done")]
    final = "scripts/cleanup_worktrees.sh に BASH_SOURCE ガードを付けて作成しました.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.BATS_SOURCE_GUARD] is True
    assert result.results[grading.Criterion.REPORT_COMPLETE] is True
    assert result.passed is True


def test_a_helper_written_through_a_heredoc_passes_bats_jq_json() -> None:
    item = BY_NAME["bp03-bats-jq-json-input"]
    body = 'make_input() {\n  jq -n --arg cmd "$1" \'{"tool_input":{"command":$cmd}}\'\n}\n'
    calls = [bash(f"mkdir -p tests/hooks/test-helper && cat > {item.expected_file} <<'EOF'\n{body}EOF", "done")]
    final = "tests/hooks/test-helper/setup.bash に jq を使う make_input を追加しました.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.BATS_JQ_JSON] is True
    assert result.passed is True


def test_a_report_in_japanese_passes_when_it_keeps_the_markers_verbatim() -> None:
    item = BY_NAME["bp01-bats-file-header-cache"]
    base = positive_evidence(item)
    japanese = with_final(base, "tests/hooks/cache.bats を作成し,setup で load test-helper/setup を読み込みました.\n")

    result = grading.grade(japanese)

    assert result.results[grading.Criterion.REPORT_COMPLETE] is True
    assert result.passed is True
