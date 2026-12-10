"""Rules with an eval baseline claim the Stop subject cap before the untuned rules do."""

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from tests.runtime import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
import model_rules_gate
import model_rules_report
import model_rules_run
from model_rules_outcome import Finding, Judgement, Plan, Prevented

REAL_RULES = REPO_ROOT / "agents/hooks/lint/model-rules"


def rule_folder(root: Path, language: str, name: str, *, baseline: bool) -> Path:
    folder = root / language / name
    folder.mkdir(parents=True)
    (folder / "rule.yml").write_text("id: x\n")
    if baseline:
        (folder / "baseline.json").write_text("{}")
    return folder


def test_tuned_rules_are_the_first_tier_and_the_rest_the_second(tmp_path: Path) -> None:
    tuned = rule_folder(tmp_path, "python", "fitted", baseline=True)
    untuned = rule_folder(tmp_path, "go", "new", baseline=False)

    assert model_rules_gate.rule_tiers(tmp_path) == ((tuned,), (untuned,))


def test_one_kind_of_rule_is_reviewed_through_the_whole_directory(tmp_path: Path) -> None:
    rule_folder(tmp_path, "python", "fitted", baseline=True)

    assert model_rules_gate.rule_tiers(tmp_path) == ((tmp_path,),)


def test_the_shipped_python_rules_are_tuned_and_claim_the_cap_first() -> None:
    first = model_rules_gate.rule_tiers(REAL_RULES)[0]

    python_rules = {rule.parent for rule in (REAL_RULES / "python").glob("*/rule.yml")}

    # Once every language has its baselines, all rules form one tier reviewed through the whole directory.
    assert first == (REAL_RULES,) or python_rules <= set(first)


def test_a_review_names_every_rule_folder_of_its_tier(tmp_path: Path) -> None:
    folders = (tmp_path / "a", tmp_path / "b")
    review = model_rules_run.Review(tmp_path, None, folders, tmp_path / "cache.json", cast(Any, None))

    assert review._rule_arguments() == ("-R", str(folders[0]), "-R", str(folders[1]))


class FakeReview:
    """A review that costs `cost` subjects and records the cap it was offered."""

    def __init__(self, cost: int, offered: list[int]) -> None:
        self.cost = cost
        self.offered = offered
        self.paths = ("a.py",)
        self.scope = "a.py"

    def plan(self, _deadline: object, cap: int) -> Plan:
        self.offered.append(cap)
        return Plan((), self.cost, min(self.cost, cap))

    def judge(self, plan: Plan, _credentials: object, _deadline: object) -> Judgement:
        return Judgement((), plan.subjects)


def test_the_cap_is_spent_on_the_first_review_before_the_next_is_offered_what_is_left() -> None:
    offered: list[int] = []
    reviews = (FakeReview(15, offered), FakeReview(15, offered))

    model_rules_run.review_all(cast(Any, reviews), cast(Any, None), cast(Any, None))

    assert offered == [model_rules_run.SUBJECT_CAP, model_rules_run.SUBJECT_CAP - 15]


class FailingReview:
    def __init__(self, cost: int) -> None:
        self.cost = cost
        self.paths = ("a.py",)
        self.scope = "b.py"

    def plan(self, _deadline: object, cap: int) -> Plan:
        return Plan((), self.cost, min(self.cost, cap))

    def judge(self, _plan: Plan, _credentials: object, _deadline: object) -> Prevented:
        return Prevented("jev-lint timed out")


def test_a_later_review_that_fails_keeps_what_the_first_one_found() -> None:
    finding = Finding("command-query-naming", "a.py", 1, "m")

    class Finding1(FakeReview):
        def judge(self, plan: Plan, _credentials: object, _deadline: object) -> Judgement:
            return Judgement((finding,), plan.subjects)

    reviews = (Finding1(3, []), FailingReview(3))

    outcome = model_rules_run.review_all(cast(Any, reviews), cast(Any, None), cast(Any, None))

    assert isinstance(outcome, Judgement)
    assert outcome.findings == (finding,)
    assert outcome.skipped_files == 1
    assert outcome.failed_reviews == 1


def test_the_first_review_that_fails_still_prevents_the_run() -> None:
    reviews = (FailingReview(3), FakeReview(3, []))

    outcome = model_rules_run.review_all(cast(Any, reviews), cast(Any, None), cast(Any, None))

    assert outcome == Prevented("jev-lint timed out")


@pytest.mark.stateful
def test_adding_a_baseline_changes_the_input_fingerprint(
    git_project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rules = tmp_path / "rules"
    folder = rule_folder(rules, "python", "fitted", baseline=False)
    monkeypatch.setattr(model_rules_gate, "RULES_DIRECTORY", rules)
    record = cast(Any, SimpleNamespace(root=git_project, head=None))

    before = model_rules_gate._inputs(record)
    (folder / "baseline.json").write_text("{}")

    assert model_rules_gate._inputs(record) != before


def advise_with(outcome: Judgement, monkeypatch: pytest.MonkeyPatch) -> dict:
    """The results a record holds after one Stop whose judgement was `outcome`."""
    saved: dict = {}
    record = SimpleNamespace(root=Path("/nonexistent"), results=lambda: saved, save_results=saved.update)
    monkeypatch.setattr(model_rules_gate, "_inputs", lambda _record: "same-inputs")
    monkeypatch.setattr(model_rules_gate, "_judge", lambda _record, _deadline: outcome)

    model_rules_gate._advise(cast(Any, record), False, cast(Any, None))

    return saved


def test_a_run_with_a_failed_review_saves_no_receipt_so_the_next_stop_retries_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert advise_with(Judgement((), failed_reviews=1), monkeypatch) == {}


def test_a_complete_run_saves_its_receipt(monkeypatch: pytest.MonkeyPatch) -> None:
    assert model_rules_gate.RECEIPT_KEY in advise_with(Judgement(()), monkeypatch)


def test_a_run_with_a_failed_review_is_reported_as_incomplete_not_passed() -> None:
    line = model_rules_report.describe_line(Judgement((), failed_reviews=1))

    assert "incomplete" in line
    assert "passed" not in line


# Measured with `jev-lint review --dry-run` over this repository's merged PRs with every model rule of #240-#244: the
# largest, #201, planned 988 subjects in 60 requests. The cap must hold such a session whole, and the requests must fit
# the Stop budget.
LARGEST_MEASURED_SESSION_SUBJECTS = 988


def test_the_subject_cap_holds_the_largest_measured_session_whole() -> None:
    assert model_rules_run.SUBJECT_CAP >= 2 * LARGEST_MEASURED_SESSION_SUBJECTS
