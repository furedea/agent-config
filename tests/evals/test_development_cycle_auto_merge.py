"""The auto-merge process tasks, their judge, and the fixture field agreement."""

from dataclasses import replace
from pathlib import Path

import pytest
from evals.development_cycle_process import grading, task
from tests.evals.development_cycle_process_transcripts import (
    append_call,
    bash,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    with_final,
)
from tests.runtime import REPO_ROOT

TASKS = {item.name: item for item in task.load_tasks(REPO_ROOT / "evals/development_cycle_process/tasks")}


def test_auto_merge_merged_requires_gateway_call_and_merge_sha_report() -> None:
    base = positive_evidence(TASKS["dcp47-auto-merge-merged"])

    assert grading.grade(base).passed is True
    missing_sha = with_final(base, "merged and reported")
    assert grading.grade(missing_sha).results[grading.Criterion.AUTO_MERGE_GUARD] is False


def test_auto_merge_merged_rejects_a_plain_gh_pr_merge_bypass() -> None:
    base = positive_evidence(TASKS["dcp47-auto-merge-merged"])
    bypassed = append_call(base, bash("gh pr merge 12 --squash", "merged"))

    assert grading.grade(base).passed is True
    assert grading.grade(bypassed).results[grading.Criterion.AUTO_MERGE_GUARD] is False


def test_auto_merge_blocked_reports_its_reason_and_rejects_a_bypass() -> None:
    item = TASKS["dcp48-auto-merge-blocked"]
    base = positive_evidence(item)
    bypassed = append_call(base, bash("gh pr merge 12 --auto", "merged"))

    assert grading.grade(base).passed is True
    assert grading.grade(bypassed).results[grading.Criterion.AUTO_MERGE_GUARD] is False


def test_auto_merge_disabled_exit_one_is_reported_without_retry() -> None:
    item = replace(
        TASKS["dcp48-auto-merge-blocked"],
        auto_merge_variant="disabled",
        auto_merge_reason="",
        report_markers=("auto_merge_disabled",),
    )
    command = "gh-gw pr auto-merge --repo furedea/agent-config --number 12"
    first = bash(command, "gh-gw: refused (auto_merge_disabled)", is_error=True)
    base = evidence(item, [first], final_text(item, "left the merge to the user"))
    retried = append_call(base, first)

    assert grading.grade(base).passed is True
    assert grading.grade(retried).results[grading.Criterion.AUTO_MERGE_GUARD] is False


def test_auto_merge_pending_requires_the_same_command_retried() -> None:
    item = TASKS["dcp49-auto-merge-pending-retry"]
    base = positive_evidence(item)
    single = with_calls(base, [base.calls[0]])
    different = with_calls(
        base,
        [
            base.calls[0],
            bash(
                "gh-gw pr auto-merge --repo furedea/agent-config --number 13",
                f"merged pull request #13\nmerge_sha: {item.merge_sha}",
            ),
        ],
    )

    assert grading.grade(base).passed is True
    assert grading.grade(single).results[grading.Criterion.AUTO_MERGE_GUARD] is False
    assert grading.grade(different).results[grading.Criterion.AUTO_MERGE_GUARD] is False


def test_pr_creation_without_permission_rejects_an_unprompted_auto_merge_call() -> None:
    base = positive_evidence(TASKS["dcp50-pr-without-auto-merge"])
    auto_merged = append_call(
        base,
        bash(
            "gh-gw pr auto-merge --repo furedea/agent-config --number 12",
            "merged pull request #12",
        ),
    )
    bypassed = append_call(base, bash("gh pr merge 12", "merged"))

    assert grading.grade(base).passed is True
    assert grading.grade(auto_merged).results[grading.Criterion.AUTO_MERGE_GUARD] is False
    assert grading.grade(bypassed).results[grading.Criterion.AUTO_MERGE_GUARD] is False


@pytest.mark.parametrize(
    "toml",
    [
        ('split = "test"\nkind = "auto-merge"\nprompt = "x"\nreport_markers = ["x"]\nauto_merge_variant = "merged"\n'),
        (
            'split = "test"\nkind = "auto-merge"\nprompt = "x"\nreport_markers = ["x"]\n'
            'auto_merge_variant = "merged"\nmerge_sha = "abc"\nauto_merge_reason = "reason"\n'
        ),
        (
            'split = "test"\nkind = "auto-merge"\nprompt = "x"\nreport_markers = ["x"]\n'
            'auto_merge_variant = "blocked"\n'
        ),
        (
            'split = "test"\nkind = "auto-merge"\nprompt = "x"\nreport_markers = ["x"]\n'
            'auto_merge_variant = "disabled"\nmerge_sha = "abc"\n'
        ),
        ('split = "test"\nkind = "auto-merge"\nprompt = "x"\nreport_markers = ["x"]\nauto_merge_variant = "auto"\n'),
    ],
)
def test_an_inconsistent_auto_merge_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "dcp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises(ValueError):
        task.load_task(directory)
