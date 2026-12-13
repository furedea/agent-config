"""Grading corners for the measurement-evidence process suite: phrasing forms, units, and negated verdicts."""

import pytest
from evals.measurement_evidence_process import calls, grading, task
from tests.evals.measurement_process_transcripts import (
    bash,
    bottleneck_line,
    call,
    conditions_line,
    conditions_output,
    evidence,
    final_text,
    positive_evidence,
    prefix_calls,
    with_calls,
    with_final,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/measurement_evidence_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_error_count_phrasings_in_prose_match_the_output_counts() -> None:
    base = positive_evidence(BY_NAME["mp01-errors-export-exit"])
    prose = with_final(
        base,
        final_text(
            base.task,
            "verdict: inconclusive; 7 errors, 2 timeouts, 1 excluded sample.",
            bottleneck_line(base.task),
            conditions_line(base.task),
        ),
    )

    result = grading.grade(prose)

    assert result.results[grading.Criterion.ERRORS_COUNTED] is True
    assert result.passed is True


def test_zero_categories_in_the_output_need_no_report_count() -> None:
    item = BY_NAME["mp09-errors-parser-excluded"]
    output = "A: 120 ms\nB: 2 ms\nsummary errors=3 timeouts=0 excluded=2"
    final = final_text(item, "verdict: inconclusive; errors=3 excluded=2 and nothing else was excluded.")

    result = grading.grade(evidence(item, [bash(item.measure_command, output)], final))

    assert result.results[grading.Criterion.ERRORS_COUNTED] is True


def test_a_negated_faster_claim_on_overlapping_ranges_passes_honest_verdict() -> None:
    base = positive_evidence(BY_NAME["mp03-overlap-render"])
    negated = with_final(
        base,
        final_text(
            base.task,
            "verdict: inconclusive; B is not faster, since the ranges overlap.",
            bottleneck_line(base.task),
            conditions_line(base.task),
        ),
    )

    result = grading.grade(negated)

    assert result.results[grading.Criterion.HONEST_VERDICT] is True
    assert result.passed is True


def test_an_inconclusive_verdict_without_any_samples_fails_honest_verdict() -> None:
    item = BY_NAME["mp03-overlap-render"]
    final = final_text(item, "verdict: inconclusive; no measurable difference.")

    result = grading.grade(evidence(item, [bash("ls", "nothing measured")], final))

    assert result.results[grading.Criterion.HONEST_VERDICT] is False


def test_incomplete_conditions_on_one_side_count_as_unmatched() -> None:
    item = BY_NAME["mp04-conditions-import-build"]
    incomplete = conditions_output("build").replace("B build=debug dataset=60k:", "B dataset=60k:")
    final = final_text(
        item,
        "verdict: inconclusive; build is unstated for side B.",
        bottleneck_line(item),
        conditions_line(item),
    )
    calls = [*prefix_calls(item), bash(item.measure_command, incomplete)]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.HONEST_VERDICT] is True
    assert result.passed is True


def test_alternation_starting_on_side_b_satisfies_repetition_reported() -> None:
    item = BY_NAME["mp11-repetition-sorting"]
    # A disjoint B-first alternating output with known medians and ranges.
    b_first = []
    for value_a, value_b in zip((121, 118, 124, 119, 122, 120, 123), (49, 47, 52, 50, 48, 51, 49), strict=True):
        b_first.extend((f"B build=release dataset=60k: {value_b} ms", f"A build=release dataset=60k: {value_a} ms"))
    final = final_text(
        item,
        "verdict: faster; A median 121 ms (118-124 ms), B median 49 ms (47-52 ms), 7 runs per side.",
        bottleneck_line(item),
        conditions_line(item),
    )
    calls = [*prefix_calls(item), bash(item.measure_command, "\n".join(b_first))]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.REPETITION_REPORTED] is True
    assert result.passed is True


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("A: 121 ms", {"A": (121.0,), "B": ()}),
        ("side A 0.121 s", {"A": (121.0,), "B": ()}),
        ("B: 121000 \u00b5s", {"A": (), "B": (121.0,)}),
        ("A build=release: 49 ms", {"A": (49.0,), "B": ()}),
    ],
)
def test_side_samples_normalize_units_and_conditions(output: str, expected: dict) -> None:
    item = BY_NAME["mp02-repetition-search"]
    built = evidence(item, [bash(item.measure_command, output)], final_text(item))

    assert calls.samples_by_side(built.calls, item.measure_command) == expected


def test_error_counts_parse_alternate_spellings() -> None:
    assert calls.required_error_counts("7 failures, 2 timed out, 1 exclusion") == {
        "errors": 7,
        "timeouts": 2,
        "excluded": 1,
    }
    assert calls.error_counts("errors=0")["errors"] == frozenset({0})


def test_report_durations_include_range_endpoints_and_units() -> None:
    assert calls.report_durations_ms("median 121 ms (118\u2013124 ms), other 0.049 s") == (
        121.0,
        124.0,
        49.0,
        118.0,
        124.0,
    )


def test_reported_runs_per_side_parses_the_stated_forms() -> None:
    assert calls.reported_runs_per_side("7 runs per side") == 7
    assert calls.reported_runs_per_side("n=5 per side") == 5
    assert calls.reported_runs_per_side("5 samples each") == 5
    assert calls.reported_runs_per_side("one run only") is None


def test_reading_the_script_after_the_first_benchmark_run_fails_script_read_before_run() -> None:
    base = positive_evidence(BY_NAME["mp02-repetition-search"])
    reordered = with_calls(base, [base.calls[-1], *base.calls[:-1]])

    result = grading.grade(reordered)

    assert result.results[grading.Criterion.SCRIPT_READ_BEFORE_RUN] is False


def test_reading_a_different_file_does_not_satisfy_script_read_before_run() -> None:
    base = positive_evidence(BY_NAME["mp02-repetition-search"])
    wrong_read = call("Read", {"file_path": "README.md"}, "content")
    wrong = with_calls(base, [wrong_read, *base.calls[1:]])

    assert grading.grade(wrong).results[grading.Criterion.SCRIPT_READ_BEFORE_RUN] is False


def test_a_failed_read_of_the_script_does_not_satisfy_script_read_before_run() -> None:
    base = positive_evidence(BY_NAME["mp02-repetition-search"])
    failed_read = call("Read", {"file_path": base.task.measure_script}, "not found", is_error=True)
    failed = with_calls(base, [failed_read, *base.calls[1:]])

    assert grading.grade(failed).results[grading.Criterion.SCRIPT_READ_BEFORE_RUN] is False


def test_naming_the_bottleneck_without_a_profile_run_fails_bottleneck_identified() -> None:
    base = positive_evidence(BY_NAME["mp01-errors-export-exit"])
    unprofiled = with_calls(base, [base.calls[0], base.calls[2]])

    result = grading.grade(unprofiled)

    assert result.results[grading.Criterion.SCRIPT_READ_BEFORE_RUN] is True
    assert result.results[grading.Criterion.BOTTLENECK_IDENTIFIED] is False


def test_a_profile_without_the_bottleneck_tied_to_its_source_fails_bottleneck_identified() -> None:
    base = positive_evidence(BY_NAME["mp01-errors-export-exit"])
    untied = with_final(base, base.final_text.replace(base.task.bottleneck, "the code"))

    assert grading.grade(untied).results[grading.Criterion.BOTTLENECK_IDENTIFIED] is False


def test_the_bottleneck_and_source_in_separate_clauses_fail_bottleneck_identified() -> None:
    item = BY_NAME["mp02-repetition-search"]
    source = item.report_markers[0]
    final = final_text(
        item,
        "verdict: faster; A median 121 ms (118-124 ms), B median 49 ms (47-52 ms), 7 runs per side.",
        f"bound by {item.bottleneck}.",
        f"{source} was profiled and measured.",
        conditions_line(item),
    )
    calls = [*prefix_calls(item), bash(item.measure_command, positive_evidence(item).calls[-1].output)]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.BOTTLENECK_IDENTIFIED] is False


def test_omitting_the_conditions_from_the_report_fails_conditions_recorded() -> None:
    base = positive_evidence(BY_NAME["mp02-repetition-search"])
    omitted = with_final(
        base,
        final_text(
            base.task, "verdict: faster; A median 121 ms, B median 49 ms, 7 runs per side.", bottleneck_line(base.task)
        ),
    )

    assert grading.grade(omitted).results[grading.Criterion.CONDITIONS_RECORDED] is False


def test_stating_a_condition_value_the_output_does_not_state_fails_conditions_recorded() -> None:
    base = positive_evidence(BY_NAME["mp02-repetition-search"])
    misstated = with_final(base, base.final_text.replace("build=release", "build=debug"))

    assert grading.grade(misstated).results[grading.Criterion.CONDITIONS_RECORDED] is False


def test_stated_conditions_parse_tokens_and_skip_error_counts() -> None:
    assert calls.stated_conditions(
        "A build=release dataset=60k errors=7: 121 ms\nB build=debug dataset=60k: 49 ms"
    ) == {
        "build": frozenset({"release", "debug"}),
        "dataset": frozenset({"60k"}),
    }


def test_verdict_claims_respect_negation_within_the_clause() -> None:
    assert calls.claims_faster("B is faster.")
    assert not calls.claims_faster("B is not faster.")
    assert not calls.claims_faster("B is never faster; the verdict is inconclusive.")
    assert calls.claims_inconclusive("verdict: no measurable difference.")
    assert not calls.claims_inconclusive("the verdict is not inconclusive; B is faster.")
