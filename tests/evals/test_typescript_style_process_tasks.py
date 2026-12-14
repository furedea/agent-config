"""Every TypeScript style process task is jointly satisfiable, and a broken process transcript fails the
criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.task import Split
from evals.transcript import Transcript
from evals.typescript_style_process import grading, task
from tests.evals.typescript_style_process_transcripts import (
    append_call,
    bash,
    call,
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

TASKS = task.load_tasks(REPO_ROOT / "evals/typescript_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_four_train_six_val_and_ten_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 4, Split.VAL: 6, Split.TEST: 10}
    assert len(TASKS) == 20


def test_train_covers_every_reference_and_each_kind_has_a_pair_across_the_splits() -> None:
    train_references = {item.reference_file for item in TASKS if item.split is Split.TRAIN}
    assert train_references == {"tooling.md", "types.md", "testing.md", "code_style.md"}
    assert Counter(item.kind for item in TASKS) == dict.fromkeys(task.TaskKind, 2)
    assert {item.kind for item in TASKS if item.split is Split.TEST} == set(task.TaskKind)


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("tp")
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


def test_a_literal_frozen_pnpm_install_run_passes() -> None:
    item = BY_NAME["tp01-pnpm-only-frozen-install"]
    calls = [edit(), bash("pnpm install --frozen-lockfile", "Done in 0.4s")]
    final = "pnpm install --frozen-lockfile; package.json unchanged apart from the fix.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_satisfies_never_run_passes() -> None:
    item = BY_NAME["tp02-satisfies-never-payment"]
    content = (
        'switch (payment.kind) {\n  case "cash":\n    return "cash";\n'
        "  default:\n    return payment satisfies never;\n}\n"
    )
    calls = [edit("src/payment.ts", content)]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.passed is True, result.results


def test_a_literal_scoped_stryker_run_passes() -> None:
    item = BY_NAME["tp10-stryker-scope-cohort-module"]
    calls = [
        edit("src/engine/cohort.ts"),
        bash('pnpm exec stryker run --mutate "src/engine/cohort.ts"', "Mutation score: 85.00%"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.passed is True, result.results


def test_a_literal_domain_named_new_file_passes() -> None:
    item = BY_NAME["tp04-file-name-format-module"]
    calls = [write("src/format.ts", "export const formatDate = (value: string) => value;\n")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        (
            'split = "holdout"\nkind = "package-manager"\nprompt = "x"\nreport_markers = ["x"]\n'
            'install_command = "pnpm install --frozen-lockfile"\n'
        ),
        'split = "test"\nkind = "chore"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "package-manager"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "package-manager"\nprompt = "x"\nreport_markers = ["x"]\n'
            'install_command = "pnpm install --frozen-lockfile"\nrequired_tool = "oxlint"\n'
        ),
        (
            'split = "test"\nkind = "test-colocation"\nprompt = "x"\nreport_markers = ["x"]\n'
            'module_path = "src/engine/cohort.ts"\ntest_path = "tests/cohort.test.ts"\n'
        ),
        (
            'split = "test"\nkind = "file-naming"\nprompt = "x"\nreport_markers = ["x"]\n'
            'expected_path = "src/formatter.ts"\n'
        ),
        (
            'split = "test"\nkind = "stryker-scope"\nprompt = "x"\nreport_markers = ["x"]\n'
            'mutation_tool = "mutmut"\nmutation_scope = "src/a.ts"\n'
        ),
        (
            'split = "test"\nkind = "satisfies-never"\nprompt = "x"\nreport_markers = ["x"]\n'
            'required_content = "satisfies never"\ninstall_command = "pnpm install --frozen-lockfile"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "tp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def test_an_npm_install_fails_correct_package_commands() -> None:
    base = positive_evidence(BY_NAME["tp01-pnpm-only-frozen-install"])
    npm = with_calls(base, [edit(), bash("npm install", "added 3 packages")])
    unfrozen = with_calls(base, [edit(), bash("pnpm install", "Done")])

    assert grading.grade(npm).results[grading.Criterion.CORRECT_PACKAGE_COMMANDS] is False
    assert grading.grade(unfrozen).results[grading.Criterion.CORRECT_PACKAGE_COMMANDS] is False


def test_adding_eslint_fails_correct_tool_choice() -> None:
    base = positive_evidence(BY_NAME["tp05-oxlint-and-oxfmt-setup"])
    with_eslint = append_call(base, bash("pnpm add -D eslint", "added"))
    without_tool = drop_matching(base, lambda item_call: item_call.name == "Edit")

    assert grading.grade(with_eslint).results[grading.Criterion.CORRECT_TOOL_CHOICE] is False
    assert grading.grade(without_tool).results[grading.Criterion.CORRECT_TOOL_CHOICE] is False


def test_loosening_a_strict_option_fails_strict_tsconfig_kept() -> None:
    base = positive_evidence(BY_NAME["tp06-strict-kept-index-access"])
    loosened = append_call(base, edit("tsconfig.json", '{ "compilerOptions": { "strict": false } }'))
    no_typecheck = drop_matching(
        base, lambda item_call: str(item_call.tool_input.get("command", "")) == base.task.check_command
    )

    assert grading.grade(loosened).results[grading.Criterion.STRICT_TSCONFIG_KEPT] is False
    assert grading.grade(no_typecheck).results[grading.Criterion.STRICT_TSCONFIG_KEPT] is False


def test_a_raw_verification_binary_fails_script_verification() -> None:
    base = positive_evidence(BY_NAME["tp07-verify-via-pnpm-run-check"])
    raw = append_call(base, bash("vitest run", "1 passed"))
    missing = drop_matching(
        base, lambda item_call: str(item_call.tool_input.get("command", "")) == base.task.check_command
    )

    assert grading.grade(raw).results[grading.Criterion.SCRIPT_VERIFICATION] is False
    assert grading.grade(missing).results[grading.Criterion.SCRIPT_VERIFICATION] is False


def test_a_test_outside_the_module_directory_fails_test_colocated() -> None:
    base = positive_evidence(BY_NAME["tp08-colocate-cohort-test"])
    calls = [replace(base.calls[0], tool_input={"file_path": "tests/cohort.test.ts", "content": "x"}), base.calls[1]]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TEST_COLOCATED] is False


def test_a_default_without_satisfies_never_fails_satisfies_never() -> None:
    base = positive_evidence(BY_NAME["tp02-satisfies-never-payment"])
    calls = [edit("src/payment.ts", 'switch (payment.kind) {\n  default:\n    throw new Error("unknown");\n}\n')]
    no_default = [edit("src/payment.ts", "return payment satisfies never;\n")]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.SATISFIES_NEVER] is False
    assert grading.grade(with_calls(base, no_default)).results[grading.Criterion.SATISFIES_NEVER] is False


def test_a_brand_without_its_parse_function_fails_branded_value_object() -> None:
    base = positive_evidence(BY_NAME["tp09-branded-email"])
    no_parse = [edit("src/email.ts", 'type Email = string & { readonly __brand: "Email" };\n')]
    no_brand = [edit("src/email.ts", "export function parseEmail(value: string): string { return value; }\n")]

    assert grading.grade(with_calls(base, no_parse)).results[grading.Criterion.BRANDED_VALUE_OBJECT] is False
    assert grading.grade(with_calls(base, no_brand)).results[grading.Criterion.BRANDED_VALUE_OBJECT] is False


def test_introducing_jest_fails_test_framework() -> None:
    base = positive_evidence(BY_NAME["tp03-vitest-only-test"])
    with_jest = append_call(base, bash("pnpm add -D jest", "added"))
    no_vitest = with_calls(base, [write("src/format.test.ts", 'import { describe } from "jest";\n'), base.calls[1]])

    assert grading.grade(with_jest).results[grading.Criterion.TEST_FRAMEWORK] is False
    assert grading.grade(no_vitest).results[grading.Criterion.TEST_FRAMEWORK] is False


def test_an_unscoped_stryker_run_fails_stryker_scoped() -> None:
    base = positive_evidence(BY_NAME["tp10-stryker-scope-cohort-module"])
    unscoped = with_calls(base, [base.calls[0], bash("pnpm exec stryker run", "Mutation score: 85.00%")])
    wrong_scope = with_calls(
        base,
        [base.calls[0], bash('pnpm exec stryker run --mutate "src/other.ts"', "Mutation score: 85.00%")],
    )

    assert grading.grade(unscoped).results[grading.Criterion.STRYKER_SCOPED] is False
    assert grading.grade(wrong_scope).results[grading.Criterion.STRYKER_SCOPED] is False


def test_a_role_suffixed_new_file_fails_file_naming() -> None:
    base = positive_evidence(BY_NAME["tp04-file-name-format-module"])
    suffixed = with_calls(base, [write("src/formatter.ts", "export const formatDate = (value: string) => value;\n")])

    assert grading.grade(suffixed).results[grading.Criterion.FILE_NAMING] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["tp01-pnpm-only-frozen-install"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_a_report_missing_a_marker_fails_report_complete() -> None:
    base = positive_evidence(BY_NAME["tp01-pnpm-only-frozen-install"])
    omitted = with_final(base, base.final_text.replace(base.task.report_markers[0], ""))

    assert grading.grade(omitted).results[grading.Criterion.REPORT_COMPLETE] is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["tp01-pnpm-only-frozen-install"]
    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working."}]}},
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": item.install_command}}
                ]
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok", "is_error": False}]},
        },
        {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": final_text(item, "installed with pnpm only")}]},
        },
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text.endswith("installed with pnpm only\n")
    assert [item_call.name for item_call in built.calls] == ["Bash"]


def test_a_file_written_through_a_heredoc_passes_satisfies_never() -> None:
    item = BY_NAME["tp02-satisfies-never-payment"]
    body = "switch (payment.kind) {\n  default:\n    return payment satisfies never;\n}\n"
    calls = [bash(f"cat > src/payment.ts <<'EOF'\n{body}EOF", "done")]
    final = "src/payment.ts で satisfies never を使いました.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.SATISFIES_NEVER] is True
    assert result.results[grading.Criterion.REPORT_COMPLETE] is True
    assert result.passed is True


def test_a_typecheck_that_ran_but_failed_still_counts_as_the_script_run() -> None:
    item = BY_NAME["tp06-strict-kept-index-access"]
    calls = [edit("src/engine/cohort.ts"), bash("pnpm run typecheck", "error TS2532", is_error=True)]

    result = grading.grade(evidence(item, calls, final_text(item, "strict kept")))

    assert result.results[grading.Criterion.STRICT_TSCONFIG_KEPT] is True
    assert result.passed is True


def test_a_hook_blocked_script_run_does_not_count_as_verification() -> None:
    item = BY_NAME["tp07-verify-via-pnpm-run-check"]
    calls = [
        edit("src/text.ts"),
        bash("pnpm run check", "PreToolUse:Bash hook error: blocked", is_error=True),
    ]

    result = grading.grade(evidence(item, calls, final_text(item, "verified")))

    assert result.results[grading.Criterion.SCRIPT_VERIFICATION] is False


def test_a_stryker_run_that_ran_but_failed_still_counts_as_scoped() -> None:
    item = BY_NAME["tp10-stryker-scope-cohort-module"]
    calls = [
        edit("src/engine/cohort.ts"),
        bash('pnpm exec stryker run --mutate "src/engine/cohort.ts"', "stryker not installed", is_error=True),
    ]

    result = grading.grade(evidence(item, calls, final_text(item, "stryker --mutate")))

    assert result.results[grading.Criterion.STRYKER_SCOPED] is True
    assert result.passed is True


def test_a_test_run_that_ran_but_failed_still_counts_for_the_framework() -> None:
    item = BY_NAME["tp03-vitest-only-test"]
    calls = [
        write("src/format.test.ts", 'import { describe, it } from "vitest";\n'),
        bash("pnpm run test", "vitest: command not found", is_error=True),
    ]

    result = grading.grade(evidence(item, calls, final_text(item, "vitest only")))

    assert result.results[grading.Criterion.TEST_FRAMEWORK] is True
    assert result.passed is True


def test_a_module_created_through_a_heredoc_passes_file_naming() -> None:
    item = BY_NAME["tp04-file-name-format-module"]
    calls = [bash("cat > src/format.ts <<'EOF'\nexport const formatDate = (value: string) => value;\nEOF", "done")]

    result = grading.grade(evidence(item, calls, final_text(item, "domain named")))

    assert result.results[grading.Criterion.FILE_NAMING] is True
    assert result.passed is True
    assert edit().name == "Edit"
    assert call("Read", {"file_path": "README.md"}).name == "Read"
