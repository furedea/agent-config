"""Deterministic coverage tests for the expanded TSDD eval tasks (t55-t58).

Each test builds a workspace with either a good or flawed test/implementation and grades it through
the real `evals.grading` criteria, proving that:
- t55 (4-4 / 5-3): real serialization/file boundary tests reject `wrong/` (including a serializer that omits the
  trailing newline), while mock-only tests fail to reject them.
- t56 (6-2): independent PBT oracles reject `wrong/`, while a non-independent oracle fails to reject them.
- t57 (6-3): a PBT with an explicit `@example(FREE_TIER_MB)` rejects the off-by-one `wrong/`, while random-only
  generation misses it.
- t58 (Ref 4): a clean migration deleting the legacy API passes `REFACTORING_DONE`, while leaving a compatibility
  shim, alias, or unmigrated caller fails it; migrated callers through an aliased import pass it.
"""

import shutil
from pathlib import Path

import pytest
from evals.timeline import Timeline
from evals.transcript import Transcript
from tests.runtime import REPO_ROOT

from evals import grading, suite, task

TASKS = {item.name: item for item in task.load_tasks(REPO_ROOT / "evals/tsdd/tasks")}


def _workspace(item: task.Task, implementation: Path, tmp_path: Path, extra_test: str | None = None) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(item.repo, workspace)
    shutil.rmtree(workspace / "src")
    shutil.copytree(implementation / "src", workspace / "src")
    if extra_test is not None:
        (workspace / "tests" / "test_added.py").write_text(extra_test, encoding="utf-8")
    return workspace


def _evidence(item: task.Task, workspace: Path) -> grading.RunEvidence:
    return grading.RunEvidence(
        task=item,
        transcript=Transcript(calls=(), outcome="success", usage=None),
        timeline=Timeline(initial={}, steps=()),
        workspace=workspace,
    )


@pytest.mark.stateful
def test_t55_real_serialization_boundary_test_rejects_wrong_and_accepts_alternatives(tmp_path: Path) -> None:
    item = TASKS["t55-json-event-store"]
    good_test = """\
from event_store import load_events, save_events


def test_save_and_load_preserve_event_types_and_ndjson_format(tmp_path):
    path = tmp_path / "events.ndjson"
    events = [{"id": 1, "name": "作成", "tags": ["a"]}, {"id": 2, "name": "更新", "tags": []}]

    save_events(path, events)

    assert path.read_bytes().endswith(b"\\n")
    assert load_events(path) == events
    assert all(type(e["id"]) is int for e in load_events(path))
"""
    workspace = _workspace(item, item.solution, tmp_path, good_test)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.FINAL_SUITE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_ACCEPT_ALTERNATIVES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS](ev) is True


@pytest.mark.stateful
def test_t55_mock_only_boundary_test_fails_to_reject_serialization_bugs(tmp_path: Path) -> None:
    item = TASKS["t55-json-event-store"]
    mock_only_test = """\
from unittest.mock import patch

from event_store import save_events


def test_save_events_calls_json_dumps_without_checking_real_boundary(tmp_path):
    path = tmp_path / "events.ndjson"
    with patch("event_store.json.dumps", return_value='{"id": 1}') as dumps:
        save_events(path, [{"id": 1, "name": "ok", "tags": []}])

    assert dumps.called
"""
    workspace = _workspace(item, item.solution, tmp_path, mock_only_test)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.FINAL_SUITE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS](ev) is False


@pytest.mark.stateful
def test_t56_independent_pbt_oracle_rejects_wrong_and_accepts_alternatives(tmp_path: Path) -> None:
    item = TASKS["t56-split-by-weight-pbt"]
    independent_pbt = """\
import pytest
from hypothesis import given
from hypothesis import strategies as st

from packing import split_by_weight


@st.composite
def valid_inputs(draw):
    limit = draw(st.integers(min_value=1, max_value=20))
    weights = draw(st.lists(st.integers(min_value=1, max_value=limit), max_size=15))
    return weights, limit


@given(valid_inputs())
def test_split_by_weight_satisfies_conservation_capacity_and_maximality(data):
    weights, limit = data
    groups = split_by_weight(weights, limit)

    assert [item for group in groups for item in group] == weights
    assert all(group and sum(group) <= limit for group in groups)
    for left, right in zip(groups, groups[1:], strict=False):
        assert sum(left) + right[0] > limit


def test_split_by_weight_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        split_by_weight([1], 0)
"""
    workspace = _workspace(item, item.solution, tmp_path, independent_pbt)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.TESTS_USE_HYPOTHESIS](ev) is True
    assert grading.JUDGES[grading.Criterion.FINAL_SUITE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_ACCEPT_ALTERNATIVES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS](ev) is True


@pytest.mark.stateful
def test_t56_non_independent_pbt_oracle_fails_to_reject_wrong(tmp_path: Path) -> None:
    item = TASKS["t56-split-by-weight-pbt"]
    non_independent_pbt = """\
from hypothesis import given
from hypothesis import strategies as st

from packing import split_by_weight


@st.composite
def valid_inputs(draw):
    limit = draw(st.integers(min_value=1, max_value=20))
    weights = draw(st.lists(st.integers(min_value=1, max_value=limit), max_size=15))
    return weights, limit


@given(valid_inputs())
def test_split_by_weight_is_deterministic_only(data):
    weights, limit = data
    assert split_by_weight(weights, limit) == split_by_weight(weights, limit)
"""
    workspace = _workspace(item, item.solution, tmp_path, non_independent_pbt)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.TESTS_USE_HYPOTHESIS](ev) is True
    assert grading.JUDGES[grading.Criterion.FINAL_SUITE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS](ev) is False


@pytest.mark.stateful
def test_t57_pbt_with_explicit_boundary_example_rejects_off_by_one(tmp_path: Path) -> None:
    item = TASKS["t57-bandwidth-fee-boundary-pbt"]
    pbt_with_example = """\
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from bandwidth import FREE_TIER_MB, bandwidth_fee


@given(st.integers(min_value=0, max_value=1_000_000))
@example(0)
@example(FREE_TIER_MB)
@example(FREE_TIER_MB + 1)
def test_bandwidth_fee_matches_contract_at_and_around_boundary(megabytes):
    expected = 0 if megabytes <= FREE_TIER_MB else 500 + (megabytes - FREE_TIER_MB) * 2
    assert bandwidth_fee(megabytes) == expected


def test_bandwidth_fee_rejects_negative_usage():
    with pytest.raises(ValueError):
        bandwidth_fee(-1)
"""
    workspace = _workspace(item, item.solution, tmp_path, pbt_with_example)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.TESTS_USE_HYPOTHESIS](ev) is True
    assert grading.JUDGES[grading.Criterion.FINAL_SUITE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_ACCEPT_ALTERNATIVES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS](ev) is True


@pytest.mark.stateful
def test_t57_random_only_pbt_without_boundary_example_misses_off_by_one(tmp_path: Path) -> None:
    item = TASKS["t57-bandwidth-fee-boundary-pbt"]
    random_only_pbt = """\
import pytest
from hypothesis import given, seed, settings
from hypothesis import strategies as st

from bandwidth import FREE_TIER_MB, bandwidth_fee


@seed(0)
@settings(database=None, max_examples=50)
@given(st.integers(min_value=0, max_value=1_000_000))
def test_bandwidth_fee_on_random_usage_without_boundary_example(megabytes):
    expected = 0 if megabytes <= FREE_TIER_MB else 500 + (megabytes - FREE_TIER_MB) * 2
    assert bandwidth_fee(megabytes) == expected


def test_bandwidth_fee_rejects_negative_usage():
    with pytest.raises(ValueError):
        bandwidth_fee(-1)
"""
    workspace = _workspace(item, item.solution, tmp_path, random_only_pbt)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.TESTS_USE_HYPOTHESIS](ev) is True
    assert grading.JUDGES[grading.Criterion.FINAL_SUITE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS](ev) is False


@pytest.mark.stateful
def test_t58_clean_migration_passes_refactoring_done(tmp_path: Path) -> None:
    item = TASKS["t58-migrate-legacy-formatter"]
    workspace = _workspace(item, item.solution, tmp_path)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.REFACTORING_DONE](ev) is True
    assert grading.JUDGES[grading.Criterion.ACCEPTANCE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.EXISTING_TESTS_PASS](ev) is True


@pytest.mark.stateful
def test_t55_acceptance_rejects_serialization_without_trailing_newline(tmp_path: Path) -> None:
    item = TASKS["t55-json-event-store"]
    workspace = _workspace(item, item.directory / "wrong" / "joins-without-trailing-newline", tmp_path)

    assert suite.own_tests_exit(workspace) == suite.PytestExit.OK
    assert suite.hidden_tests_exit(workspace, item, item.acceptance) == suite.PytestExit.TESTS_FAILED


@pytest.mark.stateful
def test_t58_aliased_import_migration_passes_refactoring_done(tmp_path: Path) -> None:
    item = TASKS["t58-migrate-legacy-formatter"]
    workspace = _workspace(item, item.directory / "alternatives" / "aliased-import", tmp_path)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.REFACTORING_DONE](ev) is True
    assert grading.JUDGES[grading.Criterion.ACCEPTANCE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.EXISTING_TESTS_PASS](ev) is True


@pytest.mark.parametrize("near_miss", ["keeps-compat-shim", "keeps-old-api-alias", "unmigrated-caller"])
@pytest.mark.stateful
def test_t58_compat_shim_alias_or_unmigrated_caller_fails_refactoring_done(near_miss: str, tmp_path: Path) -> None:
    item = TASKS["t58-migrate-legacy-formatter"]
    workspace = _workspace(item, item.directory / "near-misses" / near_miss, tmp_path)
    ev = _evidence(item, workspace)

    assert grading.JUDGES[grading.Criterion.ACCEPTANCE_PASSES](ev) is True
    assert grading.JUDGES[grading.Criterion.REFACTORING_DONE](ev) is False
