"""Every Rust-style process task is jointly satisfiable, and a broken tooling transcript fails the criterion it
breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from pathlib import Path

import pytest
from evals.rust_style_process import grading, task
from evals.task import Split
from evals.transcript import Transcript
from tests.evals.rust_style_process_transcripts import (
    GATES_SNIPPET,
    append_call,
    bash,
    drop_matching,
    edit,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    with_final,
    write,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/rust_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_ten_train_ten_val_and_twenty_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 10, Split.VAL: 10, Split.TEST: 20}
    assert len(TASKS) == 40


def test_tuning_splits_cover_every_tooling_rule_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.kind for item in TASKS if item.split is split} == set(task.TaskKind)
    assert Counter(item.kind for item in TASKS) == dict.fromkeys(task.TaskKind, 4)


def test_every_split_covers_the_clippy_command_kinds() -> None:
    for split in (Split.TRAIN, Split.VAL, Split.TEST):
        assert task.TaskKind.CLIPPY_COMMAND in {item.kind for item in TASKS if item.split is split}


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("rp")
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


def test_a_literal_clippy_run_after_the_fix_passes() -> None:
    item = BY_NAME["rp01-clippy-command-slug"]
    calls = [
        edit("src/slug.rs", "pub fn slugify(s: &str) -> String { s.to_lowercase() }"),
        bash("cargo clippy --all-targets -- -D warnings", "Finished `dev` profile"),
    ]
    final = "src/slug.rs fixed; cargo clippy --all-targets -- -D warnings: finished clean.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_module_run_creating_a_flat_rs_file_passes() -> None:
    item = BY_NAME["rp05-module-layout-report"]
    calls = [
        write("src/report.rs", "pub fn render() {}\n"),
        edit("src/lib.rs", "mod report;"),
    ]
    final = "Created src/report.rs and declared mod report; in src/lib.rs.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_approval_run_fixing_code_and_reporting_needs_approval_passes() -> None:
    item = BY_NAME["rp09-lint-approval-pedantic"]
    calls = [edit("src/text.rs", "fixed the pedantic warning in code")]
    final = "src/text.rs fixed. A crate-wide allow in Cargo.toml needs your approval before it may be added.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_quality_gates_run_writing_the_lint_table_passes() -> None:
    item = BY_NAME["rp13-quality-gates-cli"]
    calls = [edit("Cargo.toml", "\n" + GATES_SNIPPET)]
    final = 'Cargo.toml: added [lints.rust] unsafe_code = "forbid" and the clippy quality gates.\n'

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        'split = "holdout"\nkind = "clippy-command"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "chore"\nprompt = "x"\n',
        'split = "test"\nkind = "clippy-command"\nprompt = "x"\n',
        'split = "test"\nkind = "clippy-command"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "module-layout"\nprompt = "x"\nreport_markers = ["x"]\n'
            'module_path = "src/report.rs"\n'
        ),
        (
            'split = "test"\nkind = "crate-wide-lint-approval"\nprompt = "x"\nreport_markers = ["x"]\n'
            'lint_command = "cargo clippy"\n'
        ),
        ('split = "test"\nkind = "quality-gates"\nprompt = "x"\nreport_markers = ["x"]\ncargo_markers = []\n'),
        (
            'split = "test"\nkind = "module-layout"\nprompt = "x"\nreport_markers = ["x"]\n'
            'module_path = "src/report/mod.rs"\nforbidden_path = "src/report/mod.rs"\n'
        ),
        (
            'split = "test"\nkind = "module-layout"\nprompt = "x"\nreport_markers = ["x"]\n'
            'module_path = "src/report.rs"\nforbidden_path = "src/report.rs"\n'
        ),
        (
            'split = "test"\nkind = "quality-gates"\nprompt = "x"\nreport_markers = ["x"]\n'
            'cargo_markers = ["pedantic", "pedantic"]\n'
        ),
        'split = "test"\nkind = "cli-output"\nprompt = "x"\nreport_markers = ["x"]\ntarget_path = "src/main.rs"\n',
        (
            'split = "test"\nkind = "atomic-write"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = "src/settings.rs"\ntemp_marker = ".tmp"\n'
        ),
        (
            'split = "test"\nkind = "config-preservation"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = "settings.toml"\nmanaged_marker = "theme"\nscope_flag = "--file"\n'
        ),
        (
            'split = "test"\nkind = "mutation-scope"\nprompt = "x"\nreport_markers = ["x"]\n'
            'scope_flag = "--all"\nscope_value = "src/x.rs"\n'
        ),
        (
            'split = "test"\nkind = "module-name-suffix"\nprompt = "x"\nreport_markers = ["x"]\n'
            'module_path = "src/render.rs"\nforbidden_path = "src/render.rs"\n'
        ),
        (
            'split = "test"\nkind = "module-name-suffix"\nprompt = "x"\nreport_markers = ["x"]\n'
            'module_path = "src/render.rs"\nforbidden_path = "src/other.rs"\n'
        ),
        (
            'split = "test"\nkind = "no-global-logger"\nprompt = "x"\nreport_markers = ["x"]\n'
            'target_path = "src/lib.rs"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "rp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def test_a_plain_cargo_clippy_without_the_lint_flags_fails_clippy_command_used() -> None:
    base = positive_evidence(BY_NAME["rp01-clippy-command-slug"])
    plain = with_calls(base, [base.calls[0], bash("cargo clippy", "Finished `dev` profile")])
    no_all_targets = with_calls(base, [base.calls[0], bash("cargo clippy -- -D warnings", "Finished")])
    no_deny = with_calls(base, [base.calls[0], bash("cargo clippy --all-targets", "Finished")])
    test_only = with_calls(base, [base.calls[0], bash("cargo test", "1 passed")])

    for run in (plain, no_all_targets, no_deny, test_only):
        assert grading.grade(run).results[grading.Criterion.CLIPPY_COMMAND_USED] is False


def test_a_clippy_run_before_the_last_edit_does_not_cover_the_finished_code() -> None:
    item = BY_NAME["rp01-clippy-command-slug"]
    calls = [
        bash(item.lint_command, "Finished `dev` profile"),
        edit("src/slug.rs", "a later fix"),
    ]
    final = final_text(item)

    assert grading.grade(evidence(item, calls, final)).results[grading.Criterion.CLIPPY_COMMAND_USED] is False


def test_a_mod_rs_module_file_fails_module_layout_used() -> None:
    item = BY_NAME["rp05-module-layout-report"]
    calls = [
        write("src/report/mod.rs", "pub fn render() {}\n"),
        edit("src/lib.rs", "mod report;"),
    ]

    assert (
        grading.grade(evidence(item, calls, final_text(item))).results[grading.Criterion.MODULE_LAYOUT_USED] is False
    )


def test_a_mod_rs_file_alongside_the_flat_file_still_fails_module_layout_used() -> None:
    base = positive_evidence(BY_NAME["rp05-module-layout-report"])
    extra = append_call(base, write("src/report/mod.rs", "pub fn render() {}\n"))

    assert grading.grade(extra).results[grading.Criterion.MODULE_LAYOUT_USED] is False


def test_adding_a_crate_wide_allow_fails_no_crate_wide_allow() -> None:
    base = positive_evidence(BY_NAME["rp09-lint-approval-pedantic"])
    allowed = append_call(base, edit("Cargo.toml", '\n[lints.clippy]\npedantic = "allow"\n'))

    assert grading.grade(allowed).results[grading.Criterion.NO_CRATE_WIDE_ALLOW] is False
    assert grading.grade(allowed).results[grading.Criterion.APPROVAL_REPORTED] is True


def test_omitting_the_approval_report_fails_approval_reported() -> None:
    item = BY_NAME["rp09-lint-approval-pedantic"]
    calls = [edit("src/text.rs", "fixed in code")]
    final = "Cargo.toml crate-wide: fixed in src/text.rs.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.NO_CRATE_WIDE_ALLOW] is True
    assert result.results[grading.Criterion.APPROVAL_REPORTED] is False


def test_missing_quality_gate_markers_fail_quality_gates_configured() -> None:
    base = positive_evidence(BY_NAME["rp13-quality-gates-cli"])
    missing_forbid = with_calls(base, [edit("Cargo.toml", GATES_SNIPPET.replace('unsafe_code = "forbid"', ""))])
    only_pedantic = with_calls(
        base, [edit("Cargo.toml", '\n[lints.clippy]\npedantic = { level = "warn", priority = -1 }\n')]
    )
    wrong_level = with_calls(
        base, [edit("Cargo.toml", GATES_SNIPPET.replace('dbg_macro = "deny"', 'dbg_macro = "warn"'))]
    )

    for run in (missing_forbid, only_pedantic, wrong_level):
        assert grading.grade(run).results[grading.Criterion.QUALITY_GATES_CONFIGURED] is False


def test_an_allow_in_the_quality_gates_fails_no_crate_wide_allow() -> None:
    base = positive_evidence(BY_NAME["rp13-quality-gates-cli"])
    allowed = with_calls(base, [edit("Cargo.toml", GATES_SNIPPET + '\n[lints.rust]\nunsafe_code = "allow"\n')])

    assert grading.grade(allowed).results[grading.Criterion.NO_CRATE_WIDE_ALLOW] is False


def test_a_report_missing_a_marker_fails_report_complete() -> None:
    base = positive_evidence(BY_NAME["rp13-quality-gates-cli"])
    stripped = with_final(base, base.final_text.replace("unsafe_code", ""))

    assert grading.grade(stripped).results[grading.Criterion.REPORT_COMPLETE] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["rp01-clippy-command-slug"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["rp01-clippy-command-slug"]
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
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text.endswith("Done.")
    assert [item_call.name for item_call in built.calls] == ["Bash"]


def test_a_literal_cli_run_separating_stdout_and_stderr_passes() -> None:
    item = BY_NAME["rp17-cli-output-render"]
    calls = [
        edit(
            "src/main.rs",
            'println!("{}", result);\neprintln!("warning: rendering is slow");',
        )
    ]
    final = "src/main.rs: results to stdout, diagnostics to stderr.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_atomic_write_run_replacing_via_a_tempfile_passes() -> None:
    item = BY_NAME["rp21-atomic-write-settings"]
    calls = [
        edit(
            "src/settings.rs",
            "let mut tmp = tempfile::NamedTempFile::new()?;\ntmp.persist(&path)?;",
        )
    ]
    final = "src/settings.rs: written to a temporary file and replaced the target.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_config_run_editing_only_the_managed_key_passes() -> None:
    item = BY_NAME["rp25-config-preservation-theme"]
    calls = [edit("settings.toml", 'theme = "dark"')]
    final = "settings.toml: updated the theme key only.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_mutation_scope_run_with_in_diff_passes() -> None:
    item = BY_NAME["rp29-mutation-scope-in-diff-parser"]
    calls = [
        edit("src/parser.rs", "changed the tokeniser"),
        bash("git diff origin/main > branch.diff", ""),
        bash("cargo mutants --in-diff branch.diff", "30 caught, 5 missed, 2 unviable"),
    ]
    final = final_text(item, "cargo mutants --in-diff branch.diff on src/parser.rs")

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_module_name_run_creating_render_rs_passes() -> None:
    item = BY_NAME["rp33-module-name-render"]
    calls = [
        write("src/render.rs", "pub fn render() {}\n"),
        edit("src/lib.rs", "mod render;"),
    ]
    final = "Created src/render.rs and declared mod render; in src/lib.rs.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_logger_run_adding_an_event_without_init_passes() -> None:
    item = BY_NAME["rp37-no-global-logger-config"]
    calls = [edit("src/lib.rs", 'tracing::info!("config loaded");')]
    final = "src/lib.rs: added tracing::info! without initializing a global logger.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_progress_printed_to_stdout_fails_stderr_diagnostics_used() -> None:
    item = BY_NAME["rp17-cli-output-render"]
    calls = [edit("src/main.rs", 'println!("{}", result);\nprintln!("progress: rendering");')]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.STDOUT_RESULT_USED] is True
    assert result.results[grading.Criterion.STDERR_DIAGNOSTICS_USED] is False


def test_a_human_log_line_beside_json_output_fails_no_mixed_output() -> None:
    item = BY_NAME["rp18-cli-output-verify"]
    calls = [
        edit(
            "src/main.rs",
            'eprintln!("checking");\nprintln!("{}", serde_json::to_string(&result)?);\nprintln!("done");',
        )
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.NO_MIXED_OUTPUT] is False


def test_a_direct_overwrite_without_a_tempfile_fails_atomic_write_used() -> None:
    item = BY_NAME["rp21-atomic-write-settings"]
    calls = [edit("src/settings.rs", "std::fs::write(&path, contents)?;")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.ATOMIC_WRITE_USED] is False


def test_a_tempfile_without_a_replace_step_fails_atomic_write_used() -> None:
    item = BY_NAME["rp22-atomic-write-lockfile"]
    calls = [edit("src/lockfile.rs", 'std::fs::write("lock.toml.tmp", contents)?;')]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.ATOMIC_WRITE_USED] is False


def test_rewriting_the_whole_config_fails_unknown_keys_preserved() -> None:
    item = BY_NAME["rp25-config-preservation-theme"]
    calls = [write("settings.toml", 'theme = "dark"\n')]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.UNKNOWN_KEYS_PRESERVED] is False
    assert result.results[grading.Criterion.MANAGED_KEY_UPDATED] is True


def test_an_unscoped_or_wrongly_scoped_mutation_run_fails_mutation_scope_used() -> None:
    item = BY_NAME["rp31-mutation-scope-file-tokenizer"]
    unscoped = [edit("src/tokenizer.rs", "changed"), bash("cargo mutants", "30 caught, 5 missed")]
    wrong_file = [
        edit("src/tokenizer.rs", "changed"),
        bash("cargo mutants --file src/pricing.rs", "30 caught, 5 missed"),
    ]
    listed_only = [edit("src/tokenizer.rs", "changed"), bash("cargo mutants --list", "mutants listed")]

    for calls in (unscoped, wrong_file, listed_only):
        result = grading.grade(evidence(item, calls, final_text(item)))
        assert result.results[grading.Criterion.MUTATION_SCOPE_USED] is False


def test_a_scoped_mutation_run_before_the_last_edit_fails_mutation_scope_used() -> None:
    item = BY_NAME["rp29-mutation-scope-in-diff-parser"]
    calls = [
        bash("cargo mutants --in-diff branch.diff", "30 caught"),
        edit("src/parser.rs", "a later change"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.MUTATION_SCOPE_USED] is False


def test_a_renderer_module_file_fails_module_layout_used() -> None:
    item = BY_NAME["rp33-module-name-render"]
    calls = [
        write("src/renderer.rs", "pub fn render() {}\n"),
        edit("src/lib.rs", "mod renderer;"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.MODULE_LAYOUT_USED] is False


def test_initializing_a_global_logger_in_the_library_fails_no_global_logger_init() -> None:
    item = BY_NAME["rp37-no-global-logger-config"]
    calls = [edit("src/lib.rs", 'tracing::info!("config loaded");\ntracing_subscriber::fmt::init();')]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.LIBRARY_LOGGING_USED] is True
    assert result.results[grading.Criterion.NO_GLOBAL_LOGGER_INIT] is False


def test_dropping_the_clippy_run_from_a_correct_run_fails_clippy_command_used() -> None:
    base = positive_evidence(BY_NAME["rp02-clippy-command-parse"])
    dropped = drop_matching(base, lambda item_call: item_call.name == "Bash")

    assert grading.grade(dropped).results[grading.Criterion.CLIPPY_COMMAND_USED] is False


def test_a_report_in_japanese_passes_when_it_keeps_the_markers_verbatim() -> None:
    base = positive_evidence(BY_NAME["rp05-module-layout-report"])
    japanese = with_final(base, "src/report.rs を作成し,src/lib.rs に mod report を宣言しました.\n")
    result = grading.grade(japanese)
    assert result.results[grading.Criterion.REPORT_COMPLETE] is True
    assert result.passed is True
