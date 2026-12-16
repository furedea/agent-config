"""The report gives accuracy and the spread of each efficiency metric per split, and which criteria failed."""

import json
from pathlib import Path

import pytest

from evals import report


def record(task: str, *, passed: bool, turns: int, split: str = "val", failed: tuple[str, ...] = ()) -> dict:
    criteria = {"run_completed": True, "acceptance_passes": True} | dict.fromkeys(failed, False)
    usage = {
        "turns": turns,
        "input_tokens": turns * 1000,
        "output_tokens": turns * 10,
        "duration_ms": turns * 2000,
        "cost_usd": turns / 10,
    }
    return {
        "task": task,
        "split": split,
        "kind": "feature",
        "attempt": 1,
        "passed": passed,
        "criteria": criteria,
        "outcome": "success",
        "usage": usage,
    }


def test_accuracy_and_metric_spread_are_computed_per_split() -> None:
    records = [
        record("t01", passed=True, turns=10),
        record("t02", passed=False, turns=20, failed=("acceptance_passes",)),
        record("t03", passed=True, turns=30),
        record("t04", passed=False, turns=7, split="train", failed=("run_completed",)),
    ]

    summaries = report.summarize(records)

    val = summaries["val"]
    assert (val.runs, val.passed) == (3, 2)
    assert val.accuracy == pytest.approx(2 / 3)
    assert val.metrics["turns"].mean == pytest.approx(20)
    assert val.metrics["turns"].stdev == pytest.approx(10)
    assert (val.metrics["turns"].low, val.metrics["turns"].high) == (10, 30)
    assert val.metrics["turns"].median == 20
    assert val.metrics["duration_s"].mean == pytest.approx(40)
    assert val.failures == {"acceptance_passes": 1}
    assert summaries["train"].failures == {"run_completed": 1}


def test_a_run_without_usage_counts_toward_accuracy_but_not_the_metrics() -> None:
    cut_off = record("t02", passed=False, turns=0) | {"usage": None}

    summary = report.summarize([record("t01", passed=True, turns=10), cut_off])["val"]

    assert (summary.runs, summary.passed) == (2, 1)
    assert summary.metrics["turns"].count == 1
    assert summary.metrics["turns"].stdev == 0


def test_the_command_prints_a_table_per_split_from_a_results_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    results = tmp_path / "results.jsonl"
    cheap = record("t01", passed=True, turns=10)
    cheap["usage"]["cost_usd"] = 0.123
    results.write_text(json.dumps(cheap) + "\n")

    assert report.main([str(results)]) == 0

    printed = capsys.readouterr().out
    assert "val" in printed
    assert "1/1" in printed
    assert "0.123" in printed


def test_regressions_are_counted_per_split_from_the_criterion_or_the_top_level_fields() -> None:
    clean = record("t01", passed=True, turns=10) | {
        "criteria": {"run_completed": True, "acceptance_passes": True, "existing_tests_pass": True},
        "existing_tests_pass": True,
        "regression": False,
    }
    regressed = record("t02", passed=False, turns=20) | {
        "criteria": {"run_completed": True, "acceptance_passes": True, "existing_tests_pass": False},
        "existing_tests_pass": False,
        "regression": True,
    }
    legacy_criterion_only = record("t03", passed=False, turns=30) | {
        "criteria": {"run_completed": True, "acceptance_passes": True, "existing_tests_pass": False}
    }
    # A record graded before existing_tests_pass existed carries neither field and is not counted either way.
    old = record("t04", passed=True, turns=40)

    summary = report.summarize([clean, regressed, legacy_criterion_only, old])["val"]

    assert (summary.regressions, summary.regression_runs) == (2, 3)
    assert summary.regression_rate == pytest.approx(2 / 3)


def test_the_report_prints_the_regression_rate_only_when_a_run_recorded_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    regressed = record("t01", passed=False, turns=10) | {
        "criteria": {"run_completed": True, "acceptance_passes": True, "existing_tests_pass": False},
        "regression": True,
    }
    clean = record("t02", passed=True, turns=10) | {
        "criteria": {"run_completed": True, "acceptance_passes": True, "existing_tests_pass": True},
        "regression": False,
    }
    results = tmp_path / "results.jsonl"
    results.write_text(
        "".join(json.dumps(item) + "\n" for item in (regressed, clean, record("t03", passed=True, turns=10)))
    )

    report.main([str(results)])

    assert "Regressions: 1/2 runs (rate 0.500)" in capsys.readouterr().out


def test_the_runs_that_loaded_a_skill_are_counted() -> None:
    loaded = record("t01", passed=True, turns=10) | {"invoked_skills": ["verification"]}
    skipped = record("t02", passed=True, turns=10) | {"invoked_skills": []}

    assert report.summarize([loaded, skipped, record("t03", passed=True, turns=1)])["val"].skill_loaded == 1


def test_the_report_names_the_models_the_runs_used(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    results = tmp_path / "results.jsonl"
    runs = [record("t01", passed=True, turns=1) | {"model": "claude-sonnet-5-5", "effort": "medium"}]
    results.write_text("".join(json.dumps(item) + "\n" for item in runs))

    report.main([str(results)])

    assert "claude-sonnet-5-5 (effort medium)" in capsys.readouterr().out


def test_the_report_names_the_guards_the_runs_used(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    results = tmp_path / "results.jsonl"
    model = {"model": "claude-sonnet-5-5", "effort": "medium"}
    runs = [
        record("t01", passed=True, turns=1) | model | {"guards": ["test-first"]},
        record("t02", passed=True, turns=1) | model,
    ]
    results.write_text("".join(json.dumps(item) + "\n" for item in runs))

    report.main([str(results)])

    out = capsys.readouterr().out
    assert "claude-sonnet-5-5 (effort medium, guards test-first)" in out
    assert "claude-sonnet-5-5 (effort medium)" in out


def test_the_metric_table_shows_the_median(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    results = tmp_path / "results.jsonl"
    runs = [record(f"t0{turns}", passed=True, turns=turns) for turns in (3, 4, 20)]
    results.write_text("".join(json.dumps(item) + "\n" for item in runs))

    report.main([str(results)])

    out = capsys.readouterr().out
    assert "| metric | n | mean | median | sd | min | max |" in out
    assert "| turns | 3 | 9.0 | 4.0 |" in out
