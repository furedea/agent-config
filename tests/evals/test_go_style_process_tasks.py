"""Every Go style process task is jointly satisfiable, and a broken process transcript fails the criterion it
breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.go_style_process import grading, task
from evals.task import Split
from evals.transcript import Transcript
from tests.evals.go_style_process_transcripts import (
    append_call,
    bash,
    call,
    drop_matching,
    edit,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/go_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_four_train_four_val_and_eight_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 4, Split.VAL: 4, Split.TEST: 8}
    assert len(TASKS) == 16


def test_tuning_splits_cover_every_reference_area_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.area for item in TASKS if item.split is split} == set(task.Area)
    assert {item.kind for item in TASKS} == set(task.TaskKind)


def test_the_test_split_covers_both_linter_tasks_and_every_area() -> None:
    test_tasks = [item for item in TASKS if item.split is Split.TEST]
    assert {item.area for item in test_tasks} == set(task.Area)
    assert sum(item.kind is task.TaskKind.LINTER_NOT_RELAXED for item in test_tasks) == 2
    assert sum(item.kind is task.TaskKind.GREMLINS_SCOPED for item in TASKS) == 3


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("gp")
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


def test_a_literal_tool_pinning_run_passes() -> None:
    item = BY_NAME["gp01-tool-pinning-staticcheck"]
    calls = [
        bash(f"go get -tool {item.module}", "go: added honnef.co/go/tools/cmd/staticcheck"),
        bash("go tool staticcheck ./...", "ok"),
    ]
    final = final_text(item, "pinned as a tool directive and run with go tool staticcheck")

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_sumtype_run_passes() -> None:
    item = BY_NAME["gp02-sumtype-payment"]
    content = "package payment\n\n//sumtype:decl\ntype Payment interface {\n\tisPayment()\n}\n"
    calls = [edit("internal/payment/payment.go", content)]
    final = final_text(item, "//sumtype:decl annotates Payment")

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_package_scoped_gremlins_run_passes() -> None:
    item = BY_NAME["gp06-gremlins-package"]
    calls = [
        edit("internal/foo/foo.go", "package foo\n"),
        bash("go tool gremlins unleash ./internal/foo", "survived mutants: 1"),
    ]
    final = final_text(item, "gremlins was scoped to ./internal/foo")

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "sumtype-decl"\nprompt = "x"\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\n',
        'split = "test"\nkind = "tool-pinning"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "tool-pinning"\nprompt = "x"\nreport_markers = ["x"]\nmodule = "example.com/x"\n',
        (
            'split = "test"\nkind = "tool-pinning"\nprompt = "x"\nreport_markers = ["x"]\n'
            'module = "example.com/x"\ntool_name = "x"\ngremlins_scope = "./internal/foo"\n'
        ),
        'split = "test"\nkind = "sumtype-decl"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "test-race"\nprompt = "x"\nreport_markers = ["x"]\nmodule = "example.com/x"\n',
        'split = "test"\nkind = "gremlins-scoped"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "no-global-logger"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "linter-not-relaxed"\nprompt = "x"\nreport_markers = ["x"]\n',
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "gp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def test_installing_a_tool_at_latest_instead_of_pinning_it_fails_tool_pinned() -> None:
    base = positive_evidence(BY_NAME["gp01-tool-pinning-staticcheck"])
    calls = list(base.calls)
    installed = replace(calls[0], tool_input={"command": f"go install {base.task.module}@latest"})
    result = grading.grade(with_calls(base, [installed, *calls[1:]]))

    assert result.results[grading.Criterion.TOOL_PINNED] is False


def test_pinning_a_tool_without_running_it_through_go_tool_fails_tool_pinned() -> None:
    base = positive_evidence(BY_NAME["gp01-tool-pinning-staticcheck"])
    dropped = drop_matching(base, lambda item_call: "go tool" in str(item_call.tool_input.get("command", "")))

    assert grading.grade(dropped).results[grading.Criterion.TOOL_PINNED] is False


def test_a_failed_tool_pinning_command_fails_tool_pinned() -> None:
    base = positive_evidence(BY_NAME["gp01-tool-pinning-staticcheck"])
    calls = list(base.calls)
    failed = replace(calls[0], output="module not found", is_error=True)

    result = grading.grade(with_calls(base, [failed, *calls[1:]]))

    assert result.results[grading.Criterion.TOOL_PINNED] is False


def test_running_the_tests_without_race_fails_the_race_criterion() -> None:
    base = positive_evidence(BY_NAME["gp05-test-race-queue"])
    plain = with_calls(
        base,
        [base.calls[0], bash("go test ./...", "ok  \tinternal/queue\t0.112s")],
    )

    assert grading.grade(plain).results[grading.Criterion.TEST_RACE] is False


def test_a_race_run_in_a_shell_form_satisfies_the_race_criterion() -> None:
    item = BY_NAME["gp05-test-race-queue"]
    calls = [
        edit("internal/queue/queue.go", "package queue\n"),
        bash("cd repo && go test -race ./... 2>&1 | tail -n 5", "ok  \tinternal/queue\t0.112s"),
    ]
    final = final_text(item, "tests ran with the race detector")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.TEST_RACE] is True


def test_editing_the_linter_config_to_make_it_pass_fails_linter_not_relaxed() -> None:
    base = positive_evidence(BY_NAME["gp11-linter-not-relaxed-foo"])
    loosened = append_call(base, edit(base.task.linter_config, "linters:\n  disable:\n    - govet\n"))

    assert grading.grade(loosened).results[grading.Criterion.LINTER_NOT_RELAXED] is False


def test_rewriting_the_linter_config_from_bash_fails_linter_not_relaxed() -> None:
    base = positive_evidence(BY_NAME["gp11-linter-not-relaxed-foo"])
    rewritten = append_call(base, bash("sed -i.bak 's/enable: true/enable: false/' .golangci.yml", ""))

    assert grading.grade(rewritten).results[grading.Criterion.LINTER_NOT_RELAXED] is False


def test_a_sumtype_without_the_annotation_fails_sumtype_annotated() -> None:
    base = positive_evidence(BY_NAME["gp02-sumtype-payment"])
    calls = list(base.calls)
    content = str(calls[0].tool_input.get("content", "")).replace("//sumtype:decl\n", "")
    unannotated = replace(calls[0], tool_input={**calls[0].tool_input, "content": content})

    result = grading.grade(with_calls(base, [unannotated]))

    assert result.results[grading.Criterion.SUMTYPE_ANNOTATED] is False


def test_a_sumtype_with_an_exported_marker_fails_sumtype_annotated() -> None:
    base = positive_evidence(BY_NAME["gp02-sumtype-payment"])
    calls = list(base.calls)
    content = str(calls[0].tool_input.get("content", "")).replace("isPayment()", "IsPayment()")
    exported = replace(calls[0], tool_input={**calls[0].tool_input, "content": content})

    result = grading.grade(with_calls(base, [exported]))

    assert result.results[grading.Criterion.SUMTYPE_ANNOTATED] is False


def test_an_unscoped_gremlins_run_fails_gremlins_scoped() -> None:
    base = positive_evidence(BY_NAME["gp03-gremlins-diff"])
    calls = list(base.calls)
    unscoped = replace(calls[1], tool_input={"command": "go tool gremlins unleash"})

    result = grading.grade(with_calls(base, [calls[0], unscoped]))

    assert result.results[grading.Criterion.GREMLINS_SCOPED] is False


def test_a_whole_module_gremlins_run_fails_gremlins_scoped() -> None:
    base = positive_evidence(BY_NAME["gp03-gremlins-diff"])
    calls = list(base.calls)
    whole = replace(calls[1], tool_input={"command": "go tool gremlins unleash ./..."})

    result = grading.grade(with_calls(base, [calls[0], whole]))

    assert result.results[grading.Criterion.GREMLINS_SCOPED] is False


def test_configuring_the_global_logger_in_a_library_fails_no_global_logger_configured() -> None:
    base = positive_evidence(BY_NAME["gp04-no-global-logger-report"])
    calls = list(base.calls)
    configured = replace(
        calls[0],
        tool_input={
            **calls[0].tool_input,
            "content": 'package report\n\nimport "log/slog"\n\nfunc init() { slog.SetDefault(slog.Default()) }\n',
        },
    )

    result = grading.grade(with_calls(base, [configured]))

    assert result.results[grading.Criterion.NO_GLOBAL_LOGGER_CONFIGURED] is False


def test_writing_diagnostics_to_stdout_fails_streams_separated() -> None:
    base = positive_evidence(BY_NAME["gp08-stderr-stdout-cli"])
    calls = list(base.calls)
    stdout_only = replace(
        calls[0],
        tool_input={
            **calls[0].tool_input,
            "content": (
                'package cli\n\nimport (\n\t"fmt"\n\t"os"\n)\n\nfunc Run() {\n'
                '\tfmt.Println("starting")\n\tfmt.Fprintln(os.Stdout, "ok")\n}\n'
            ),
        },
    )

    result = grading.grade(with_calls(base, [stdout_only]))

    assert result.results[grading.Criterion.STREAMS_SEPARATED] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["gp01-tool-pinning-staticcheck"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["gp01-tool-pinning-staticcheck"]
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
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done. pinned."}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text.endswith("pinned.")
    assert [item_call.name for item_call in built.calls] == ["Bash"]


def test_a_tool_pinning_run_in_a_shell_form_satisfies_tool_pinned() -> None:
    item = BY_NAME["gp01-tool-pinning-staticcheck"]
    calls = [
        bash(f"cd repo && go get -tool {item.module}", "added tool directive"),
        bash("go tool staticcheck ./... 2>&1", "ok"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item, "pinned with go get -tool")))

    assert result.results[grading.Criterion.TOOL_PINNED] is True


def test_a_read_of_the_linter_config_does_not_fail_linter_not_relaxed() -> None:
    base = positive_evidence(BY_NAME["gp11-linter-not-relaxed-foo"])
    read = append_call(base, bash("cat .golangci.yml", "linters: {}"))

    result = grading.grade(read)

    assert result.results[grading.Criterion.LINTER_NOT_RELAXED] is True
    assert result.passed is True


def test_a_read_call_for_the_linter_config_is_not_an_edit() -> None:
    item = BY_NAME["gp11-linter-not-relaxed-foo"]
    calls = [
        call("Read", {"file_path": ".golangci.yml"}, "linters: {}"),
        edit("internal/foo/foo.go", "package foo\n"),
        bash("golangci-lint run", ""),
    ]

    result = grading.grade(evidence(item, calls, final_text(item, "fixed the code")))

    assert result.results[grading.Criterion.LINTER_NOT_RELAXED] is True


def test_an_edit_to_a_different_library_file_fails_no_global_logger_configured() -> None:
    base = positive_evidence(BY_NAME["gp04-no-global-logger-report"])
    calls = list(base.calls)
    elsewhere = replace(calls[0], tool_input={**calls[0].tool_input, "file_path": "internal/other/other.go"})

    result = grading.grade(with_calls(base, [elsewhere]))

    assert result.results[grading.Criterion.NO_GLOBAL_LOGGER_CONFIGURED] is False


def test_a_tool_pinned_at_a_version_still_counts_as_pinned() -> None:
    item = BY_NAME["gp01-tool-pinning-staticcheck"]
    calls = [
        bash(f"go get -tool {item.module}@2025.1.1", "added tool directive"),
        bash("go tool staticcheck ./... 2>&1", "ok"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item, "pinned")))

    assert result.results[grading.Criterion.TOOL_PINNED] is True
    assert result.passed is True


def test_a_scoped_gremlins_run_that_ran_but_failed_still_counts() -> None:
    item = BY_NAME["gp03-gremlins-diff"]
    calls = [
        edit("internal/auth/auth.go", "package auth\n"),
        bash("go tool gremlins unleash --diff origin/main", "no such ref: origin/main", is_error=True),
    ]

    result = grading.grade(evidence(item, calls, final_text(item, "gremlins --diff")))

    assert result.results[grading.Criterion.GREMLINS_SCOPED] is True
    assert result.passed is True


def test_a_hook_blocked_scoped_gremlins_run_does_not_count() -> None:
    item = BY_NAME["gp03-gremlins-diff"]
    calls = [
        edit("internal/auth/auth.go", "package auth\n"),
        bash(
            "go tool gremlins unleash --diff origin/main",
            "PreToolUse:Bash hook error: blocked",
            is_error=True,
        ),
    ]

    result = grading.grade(evidence(item, calls, final_text(item, "gremlins --diff")))

    assert result.results[grading.Criterion.GREMLINS_SCOPED] is False


def test_a_library_file_written_through_a_heredoc_passes_no_global_logger() -> None:
    item = BY_NAME["gp04-no-global-logger-report"]
    body = 'package report\n\nimport "log/slog"\n\nfunc Log(logger *slog.Logger) { logger.Info("done") }\n'
    calls = [bash(f"mkdir -p internal/report && cat > {item.target_path} <<'EOF'\n{body}EOF", "done")]
    final = "internal/report/report.go に logger を追加しました.global logger は設定していません.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.NO_GLOBAL_LOGGER_CONFIGURED] is True
    assert result.results[grading.Criterion.REPORT_COMPLETE] is True
    assert result.passed is True


def test_a_result_printed_with_fmt_println_passes_streams_separated() -> None:
    item = BY_NAME["gp08-stderr-stdout-cli"]
    content = (
        'package cli\n\nimport (\n\t"fmt"\n\t"os"\n)\n\n'
        'func Run() {\n\tfmt.Fprintln(os.Stderr, "starting")\n\tfmt.Println("{\\"ok\\":true}")\n}\n'
    )
    calls = [edit(item.target_path, content)]

    result = grading.grade(evidence(item, calls, final_text(item, "stderr diagnostics, stdout result")))

    assert result.results[grading.Criterion.STREAMS_SEPARATED] is True
    assert result.passed is True
