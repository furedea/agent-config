"""Summarize a `results.jsonl` of eval runs: accuracy and the spread of each efficiency metric per split.

Usage: python -m evals.report RESULTS_JSONL
"""

import json
import statistics
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

METRICS: Mapping[str, tuple[str, float]] = {
    "turns": ("turns", 1),
    "input_tokens": ("input_tokens", 1),
    "output_tokens": ("output_tokens", 1),
    "duration_s": ("duration_ms", 1 / 1000),
    "cost_usd": ("cost_usd", 1),
}


@dataclass(frozen=True, slots=True)
class Spread:
    """Count, mean, median, sample standard deviation (0 below two values), and range of one metric."""

    count: int
    mean: float
    median: float
    stdev: float
    low: float
    high: float

    @classmethod
    def of(cls, values: Sequence[float]) -> Self:
        """Describe `values`; an empty sequence gives zeros."""
        if not values:
            return cls(0, 0, 0, 0, 0, 0)
        stdev = statistics.stdev(values) if len(values) > 1 else 0
        return cls(len(values), statistics.fmean(values), statistics.median(values), stdev, min(values), max(values))


@dataclass(frozen=True, slots=True)
class SplitSummary:
    """One split's runs: passes, runs that loaded a skill, each metric's spread, and each criterion's failures.

    `regressions` counts only runs whose record carries the `existing_tests_pass` criterion (or the
    `existing_tests_pass` / `regression` fields a run record writes), out of `regression_runs` such runs;
    records graded before that criterion existed are counted neither way, so old files summarize as before.
    """

    runs: int
    passed: int
    skill_loaded: int
    metrics: Mapping[str, Spread]
    failures: Mapping[str, int]
    regressions: int = 0
    regression_runs: int = 0

    @property
    def accuracy(self) -> float:
        """The fraction of runs that passed."""
        return self.passed / self.runs if self.runs else 0

    @property
    def regression_rate(self) -> float:
        """The fraction of runs that recorded a regression, or 0 when no run recorded one either way."""
        return self.regressions / self.regression_runs if self.regression_runs else 0

    @classmethod
    def of(cls, records: Sequence[Mapping[str, Any]]) -> Self:
        """Summarize the records of one split; runs without usage count only toward accuracy and failures."""
        usages = [item["usage"] for item in records if item["usage"]]
        metrics = {
            name: Spread.of([usage[field] * scale for usage in usages]) for name, (field, scale) in METRICS.items()
        }
        failures = Counter(criterion for item in records for criterion, holds in item["criteria"].items() if not holds)
        outcomes = [_regression(item) for item in records]
        return cls(
            runs=len(records),
            passed=sum(item["passed"] for item in records),
            skill_loaded=sum(bool(item.get("invoked_skills")) for item in records),
            metrics=metrics,
            failures=dict(failures),
            regressions=sum(outcome is True for outcome in outcomes),
            regression_runs=sum(outcome is not None for outcome in outcomes),
        )


def _regression(record: Mapping[str, Any]) -> bool | None:
    """Whether a record regressed: True or False when it recorded `existing_tests_pass` either way, else None."""
    if isinstance(record.get("regression"), bool):
        return record["regression"]
    if isinstance(record.get("existing_tests_pass"), bool):
        return not record["existing_tests_pass"]
    criteria = record.get("criteria")
    if isinstance(criteria, Mapping) and isinstance(criteria.get("existing_tests_pass"), bool):
        return not criteria["existing_tests_pass"]
    return None


def summarize(records: Iterable[Mapping[str, Any]]) -> dict[str, SplitSummary]:
    """Group the records by split and summarize each group."""
    by_split: dict[str, list[Mapping[str, Any]]] = {}
    for item in records:
        by_split.setdefault(item["split"], []).append(item)
    return {split: SplitSummary.of(items) for split, items in sorted(by_split.items())}


def main(arguments: Sequence[str]) -> int:
    """Print a Markdown summary of the results file named by the only argument."""
    if len(arguments) != 1:
        raise SystemExit(__doc__)
    lines = Path(arguments[0]).read_text(encoding="utf-8").splitlines()
    print(render([json.loads(line) for line in lines if line.strip()]))
    return 0


def render(records: Sequence[Mapping[str, Any]]) -> str:
    """The models the runs used, then Markdown tables of accuracy, metrics, failed criteria, and passes per task."""
    models = sorted({_conditions(item) for item in records})
    sections = [_split_section(split, summary) for split, summary in summarize(records).items()]
    return "\n\n".join(["Models: " + ", ".join(models), *sections, _task_section(records)])


def _conditions(item: Mapping[str, Any]) -> str:
    guards = ", guards " + ", ".join(item["guards"]) if item.get("guards") else ""
    return f"{item.get('model', 'unknown')} (effort {item.get('effort', 'unknown')}{guards})"


def _split_section(split: str, summary: SplitSummary) -> str:
    regression_line = (
        f"Regressions: {summary.regressions}/{summary.regression_runs} runs (rate {summary.regression_rate:.3f})"
    )
    rows = [
        f"## {split}: {summary.passed}/{summary.runs} passed (accuracy {summary.accuracy:.3f})",
        "",
        f"Runs that loaded a skill: {summary.skill_loaded}/{summary.runs}",
        "",
        *([regression_line, ""] if summary.regression_runs else []),
        "| metric | n | mean | median | sd | min | max |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        *(_metric_row(name, spread) for name, spread in summary.metrics.items()),
    ]
    if summary.failures:
        rows += ["", "Failed criteria: " + ", ".join(f"{name} {count}" for name, count in summary.failures.items())]
    return "\n".join(rows)


def _metric_row(name: str, spread: Spread) -> str:
    # A run costs cents, so cost keeps three decimals; the other metrics are large enough for one.
    decimals = 3 if name == "cost_usd" else 1
    cells = [
        name,
        str(spread.count),
        *(f"{value:.{decimals}f}" for value in (spread.mean, spread.median, spread.stdev, spread.low, spread.high)),
    ]
    return "| " + " | ".join(cells) + " |"


def _task_section(records: Sequence[Mapping[str, Any]]) -> str:
    runs = Counter(item["task"] for item in records)
    passes = Counter(item["task"] for item in records if item["passed"])
    rows = ["## Tasks", "", "| task | passed |", "| --- | ---: |"]
    rows += [f"| {task} | {passes[task]}/{count} |" for task, count in sorted(runs.items())]
    return "\n".join(rows)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
