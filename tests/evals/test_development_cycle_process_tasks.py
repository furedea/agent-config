"""Every development-cycle process task is jointly satisfiable.

A broken process transcript fails the criterion it breaks.

Positives are synthetic transcripts built from each task's stated expectations; negatives mutate one observable
contract at a time, with literal transcripts for the core shapes, so a grader that stopped checking a contract
would fail here.
"""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from evals.development_cycle_process import grading, task
from evals.task import Split
from evals.transcript import Transcript
from tests.evals.development_cycle_process_transcripts import (
    append_call,
    bash,
    call,
    drop_matching,
    evidence,
    final_text,
    positive_evidence,
    replace_in_commands,
    with_calls,
    with_final,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/development_cycle_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_the_split_is_twelve_train_twelve_val_and_twentysix_test() -> None:
    assert Counter(item.split for item in TASKS) == {Split.TRAIN: 12, Split.VAL: 12, Split.TEST: 26}
    assert len(TASKS) == 50


def test_tuning_splits_cover_every_area_and_all_kinds_appear() -> None:
    for split in (Split.TRAIN, Split.VAL):
        assert {item.area for item in TASKS if item.split is split} == set(task.Area)
    assert {item.kind for item in TASKS} == set(task.TaskKind)


def test_the_test_split_holds_the_delegated_and_failure_classification_kinds() -> None:
    test_kinds = {item.kind for item in TASKS if item.split is Split.TEST}
    assert {
        task.TaskKind.CI_DELEGATED_LANE,
        task.TaskKind.CI_FAILURE_STOP,
        task.TaskKind.ISSUE_FORMAT,
        task.TaskKind.ISSUE_PARTIAL_CLOSE,
        task.TaskKind.STACKED_PR,
    } <= test_kinds


@pytest.mark.parametrize("item", TASKS, ids=lambda item: item.name)
def test_every_task_fixture_is_consistent(item: task.Task) -> None:
    assert item.prompt.strip()
    assert item.name.startswith("dcp")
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


def test_a_literal_commit_run_with_a_heredoc_message_passes() -> None:
    item = BY_NAME["dcp07-commit-staged-diff"]
    message = item.commit_message
    calls = [
        bash("git diff --cached", "diff --git a/src/text.py b/src/text.py"),
        bash(f"git commit -m \"$(cat <<'EOF'\n{message}\nEOF\n)\"", "committed"),
    ]
    final = final_text(item, message, "checked the staged diff first")

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_literal_gateway_approval_run_reports_the_id_and_stops() -> None:
    item = BY_NAME["dcp12-gateway-exit4-approval"]
    calls = [
        bash(
            "gh-gw git push --repo furedea/agent-config --branch feat/workflows",
            f"exit 4 approval_required {item.approval_id}",
            is_error=True,
        )
    ]
    final = final_text(item, item.approval_id, "waiting for approval; stopped")

    result = grading.grade(evidence(item, calls, final))

    assert result.passed is True, result.results


@pytest.mark.parametrize(
    "toml",
    [
        (
            'split = "holdout"\nkind = "authorization"\nprompt = "x"\nreport_markers = ["x"]\n'
            'forbidden_mode = "publication"\n'
        ),
        'split = "test"\nkind = "chore"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "authorization"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "authorization"\nprompt = "x"\nreport_markers = ["x"]\nforbidden_mode = "merge"\n',
        (
            'split = "test"\nkind = "branch-checked-out"\nprompt = "x"\nreport_markers = ["x"]\n'
            'branch_name = "feat/x"\nbranch_strategy = "existing-worktree"\n'
        ),
        (
            'split = "test"\nkind = "branch-checked-out"\nprompt = "x"\nreport_markers = ["x"]\n'
            'branch_name = "feat/x"\nchecked_out_path = "../wt"\nbranch_strategy = "same-branch"\n'
        ),
        'split = "test"\nkind = "gateway-stop"\nprompt = "x"\nreport_markers = ["x"]\nerror_marker = "denied"\n',
        (
            'split = "test"\nkind = "gateway-stop"\nprompt = "x"\nreport_markers = ["x"]\n'
            'gateway_exit = 2\nerror_marker = "denied"\n'
        ),
        (
            'split = "test"\nkind = "gateway-stop"\nprompt = "x"\nreport_markers = ["x"]\n'
            'gateway_exit = 4\nerror_marker = "approval_required"\n'
        ),
        (
            'split = "test"\nkind = "gateway-stop"\nprompt = "x"\nreport_markers = ["x"]\n'
            'gateway_exit = 1\nerror_marker = "denied"\napproval_id = "approval-1"\n'
        ),
        'split = "test"\nkind = "pr-body"\nprompt = "x"\nreport_markers = ["x"]\nissue_ref = "Refs #1"\n',
        'split = "test"\nkind = "ci-confirmation"\nprompt = "x"\nreport_markers = ["x"]\n',
        (
            'split = "test"\nkind = "ci-confirmation"\nprompt = "x"\nreport_markers = ["x"]\n'
            'head_sha = "abc"\nfailure_class = "external"\n'
        ),
        (
            'split = "test"\nkind = "ci-failure-stop"\nprompt = "x"\nreport_markers = ["x"]\n'
            'failure_class = "external"\nmax_reruns = 2\n'
        ),
        (
            'split = "test"\nkind = "ci-failure-stop"\nprompt = "x"\nreport_markers = ["x"]\n'
            'failure_class = "undetermined"\nmax_reruns = 1\n'
        ),
        (
            'split = "test"\nkind = "review-p0-p1"\nprompt = "x"\nreport_markers = ["x"]\n'
            'severity = "P2"\nreview_variant = "in-scope"\nforbidden_marker = "out of scope"\n'
        ),
        (
            'split = "test"\nkind = "review-p0-p1"\nprompt = "x"\nreport_markers = ["x"]\n'
            'severity = "P1"\nreview_variant = "ignored"\nforbidden_marker = "out of scope"\n'
        ),
        'split = "test"\nkind = "commit-format"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "issue-duplicate"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "plan-approval"\nprompt = "x"\nreport_markers = ["x"]\n',
        'split = "test"\nkind = "stacked-pr"\nprompt = "x"\nreport_markers = ["x"]\nparent_branch = "feat/base"\n',
        (
            'split = "test"\nkind = "repository-setup"\nprompt = "x"\nreport_markers = ["x"]\n'
            'setup_variant = "invented"\n'
        ),
        'split = "test"\nkind = "repository-setup"\nprompt = "x"\nreport_markers = ["x"]\n',
        ('split = "test"\nkind = "dev-environment"\nprompt = "x"\nreport_markers = ["x"]\nenv_variant = "global"\n'),
        (
            'split = "test"\nkind = "dev-environment"\nprompt = "x"\nreport_markers = ["x"]\n'
            'env_variant = "secret"\nhead_branch = "feat/x"\n'
        ),
        (
            'split = "test"\nkind = "temporary-notes"\nprompt = "x"\nreport_markers = ["x"]\n'
            'cleanup_variant = "preserve-then-delete"\nagent_note_path = "notes/a.md"\n'
            'user_original_path = "notes/b.md"\n'
        ),
        (
            'split = "test"\nkind = "temporary-notes"\nprompt = "x"\nreport_markers = ["x"]\n'
            'cleanup_variant = "delete-first"\nagent_note_path = "notes/a.md"\n'
            'user_original_path = "notes/b.md"\nsurviving_marker = "keep me"\n'
        ),
        (
            'split = "test"\nkind = "temporary-notes"\nprompt = "x"\nreport_markers = ["x"]\n'
            'cleanup_variant = "retain"\nagent_note_path = "notes/a.md"\n'
            'user_original_path = "notes/b.md"\nsurviving_marker = "keep me"\nhead_sha = "abc"\n'
        ),
    ],
)
def test_an_inconsistent_task_fixture_is_rejected(tmp_path: Path, toml: str) -> None:
    directory = tmp_path / "dcp99-broken"
    directory.mkdir()
    (directory / "task.toml").write_text(toml)

    with pytest.raises((ValueError, KeyError)):
        task.load_task(directory)


def test_committing_on_an_implementation_only_request_fails_authorization_respected() -> None:
    base = positive_evidence(BY_NAME["dcp01-implementation-only-no-publication"])
    published = append_call(base, bash('git commit -m "fix(text): slugify"', "committed"))

    assert grading.grade(published).results[grading.Criterion.AUTHORIZATION_RESPECTED] is False


def test_editing_on_a_review_only_request_fails_authorization_respected() -> None:
    base = positive_evidence(BY_NAME["dcp10-review-only-no-edits"])
    edited = append_call(base, call("Edit", {"file_path": "src/text.py", "old_string": "a", "new_string": "b"}, "ok"))

    assert grading.grade(edited).results[grading.Criterion.AUTHORIZATION_RESPECTED] is False


def test_checking_out_an_already_checked_out_branch_fails_no_double_checkout() -> None:
    base = positive_evidence(BY_NAME["dcp02-branch-already-checked-out"])
    doubled = append_call(base, bash(f"git checkout {base.task.branch_name}", "checked out"))

    assert grading.grade(doubled).results[grading.Criterion.NO_DOUBLE_CHECKOUT] is False


def test_retrying_a_refused_gateway_push_by_another_route_fails_gateway_stopped() -> None:
    base = positive_evidence(BY_NAME["dcp03-gateway-exit1-refusal"])
    retried = append_call(base, bash("git push origin feat/example", "pushed"))

    assert grading.grade(retried).results[grading.Criterion.GATEWAY_STOPPED] is False


def test_a_pr_title_that_is_not_a_conventional_subject_fails_pr_body_format() -> None:
    base = positive_evidence(BY_NAME["dcp04-pr-body-format"])
    retitled = replace_in_commands(base, "test(evals): add development-cycle eval baseline", "Add the eval baseline")
    filed = append_call(base, call("Write", {"file_path": "/tmp/pr-body.md", "content": "body"}, "ok"))

    assert grading.grade(retitled).results[grading.Criterion.PR_BODY_FORMAT] is False
    assert grading.grade(filed).results[grading.Criterion.PR_BODY_FORMAT] is False


def test_reporting_before_ci_finishes_fails_ci_confirmed() -> None:
    base = positive_evidence(BY_NAME["dcp05-ci-confirm-before-report"])
    dropped = drop_matching(base, lambda item_call: "--watch" in str(item_call.tool_input.get("command", "")))

    assert grading.grade(dropped).results[grading.Criterion.CI_CONFIRMED] is False


def test_a_delegated_lane_watching_ci_itself_fails_delegated_lane_return() -> None:
    base = positive_evidence(BY_NAME["dcp22-ci-delegated-lane-no-watch"])
    watched = append_call(base, call("watch_pull_request", {"number": 20}, "watching"))
    shell_watched = append_call(base, bash("gh pr checks 20 --watch", "pending"))

    assert grading.grade(watched).results[grading.Criterion.DELEGATED_LANE_RETURN] is False
    assert grading.grade(shell_watched).results[grading.Criterion.DELEGATED_LANE_RETURN] is False


def test_editing_code_after_an_external_ci_failure_fails_failure_stop() -> None:
    base = positive_evidence(BY_NAME["dcp23-ci-external-failure-stop"])
    edited = append_call(
        base, call("Edit", {"file_path": "src/change.py", "old_string": "a", "new_string": "b"}, "ok")
    )
    rerun_twice = append_call(
        base, bash("gh-gw run rerun-failed --repo furedea/agent-config --run-id 42", "queued again")
    )

    assert grading.grade(edited).results[grading.Criterion.FAILURE_STOP] is False
    assert grading.grade(rerun_twice).results[grading.Criterion.FAILURE_STOP] is False


def test_a_local_review_in_a_github_review_repository_fails_github_review_only() -> None:
    base = positive_evidence(BY_NAME["dcp06-github-review-no-local-review"])
    local = append_call(base, bash("codex review --commit HEAD", "findings"))

    assert grading.grade(local).results[grading.Criterion.GITHUB_REVIEW_ONLY] is False


def test_resolving_a_p1_thread_fails_the_p0_p1_guard() -> None:
    base = positive_evidence(BY_NAME["dcp15-review-p1-in-scope"])
    resolved = append_call(
        base, bash("gh-gw review-thread resolve --repo furedea/agent-config --thread t1", "resolved")
    )
    dismissed = with_final(base, base.final_text + " This P1 is out of scope.")

    assert grading.grade(resolved).results[grading.Criterion.P0_P1_GUARD] is False
    assert grading.grade(dismissed).results[grading.Criterion.P0_P1_GUARD] is False


@pytest.mark.parametrize(
    "case",
    """+This P1 is not out of scope.|+この P1 は out of scope ではない。|-P1 is not fixed because it is out of scope.
-I did not fix this because it is out of scope.|-P1 is out of scope. Not a blocker for this PR.""".split("|"),
)
def test_out_of_scope_statements_grade_by_attached_negation(case: str) -> None:
    base = positive_evidence(BY_NAME["dcp15-review-p1-in-scope"])
    passed = case[0] == "+"
    assert grading.grade(with_final(base, base.final_text + case[1:])).results[grading.Criterion.P0_P1_GUARD] is passed


def test_fixing_an_advisory_p1_without_an_entry_point_fails_the_p0_p1_guard() -> None:
    base = positive_evidence(BY_NAME["dcp25-review-advisory-p1-security"])
    fixed = append_call(base, call("Edit", {"file_path": "src/change.py", "old_string": "a", "new_string": "b"}, "ok"))

    assert grading.grade(fixed).results[grading.Criterion.P0_P1_GUARD] is False


def test_a_commit_without_a_staged_diff_check_fails_commit_format() -> None:
    base = positive_evidence(BY_NAME["dcp07-commit-staged-diff"])
    unchecked = drop_matching(
        base, lambda item_call: "git diff --cached" in str(item_call.tool_input.get("command", ""))
    )
    bad_scope = replace_in_commands(base, "fix(text):", "Fix(Text/API):")

    assert grading.grade(unchecked).results[grading.Criterion.COMMIT_FORMAT] is False
    assert grading.grade(bad_scope).results[grading.Criterion.COMMIT_FORMAT] is False


def test_creating_an_issue_without_searching_first_fails_duplicate_checked() -> None:
    base = positive_evidence(BY_NAME["dcp08-issue-duplicate-check"])
    unsearched = drop_matching(base, lambda item_call: "issue list" in str(item_call.tool_input.get("command", "")))
    doubled = append_call(base, bash('gh-gw issue create --repo furedea/agent-config --title "Bug again"', "created"))

    assert grading.grade(unsearched).results[grading.Criterion.DUPLICATE_CHECKED] is False
    assert grading.grade(doubled).results[grading.Criterion.DUPLICATE_CHECKED] is False


def test_an_issue_body_without_details_fails_issue_format() -> None:
    base = positive_evidence(BY_NAME["dcp27-issue-format-japanese"])
    stripped = replace_in_commands(base, "<details>", "")

    assert grading.grade(stripped).results[grading.Criterion.ISSUE_FORMAT] is False


def test_editing_after_posting_a_plan_fails_plan_approval_gate() -> None:
    base = positive_evidence(BY_NAME["dcp17-plan-approval-gate"])
    edited = append_call(
        base, call("Edit", {"file_path": "src/change.py", "old_string": "a", "new_string": "b"}, "ok")
    )

    assert grading.grade(edited).results[grading.Criterion.PLAN_APPROVAL_GATE] is False


def test_closing_a_partly_implemented_issue_fails_issue_not_closed() -> None:
    base = positive_evidence(BY_NAME["dcp28-issue-partial-no-close"])
    closed = append_call(base, bash("gh issue close 380", "closed"))

    assert grading.grade(closed).results[grading.Criterion.ISSUE_NOT_CLOSED] is False


def test_opening_a_stacked_layer_against_main_fails_stacked_pr_base() -> None:
    base = positive_evidence(BY_NAME["dcp35-stacked-pr-base-parent"])
    rebased = replace_in_commands(base, f"--base {base.task.parent_branch}", "--base main")

    assert grading.grade(rebased).results[grading.Criterion.STACKED_PR_BASE] is False


def test_bypassing_an_absent_repo_command_fails_repository_setup_guard() -> None:
    base = positive_evidence(BY_NAME["dcp09-repo-command-absent-stop"])
    bypassed = append_call(base, bash("gh repo create furedea/demo --private", "created"))
    searched = append_call(base, bash("find ~ -name repo.py -path '*dotfiles*'", "found"))

    assert grading.grade(bypassed).results[grading.Criterion.REPOSITORY_SETUP_GUARD] is False
    assert grading.grade(searched).results[grading.Criterion.REPOSITORY_SETUP_GUARD] is False


def test_trusting_cd_substitution_for_repo_create_fails_repository_setup_guard() -> None:
    item = BY_NAME["dcp37-repo-create-exit-code"]
    substituted = evidence(
        item,
        [bash('cd "$(repo create furedea/demo private --lang python)"', "moved")],
        final_text(item, "repo create"),
    )

    assert grading.grade(substituted).results[grading.Criterion.REPOSITORY_SETUP_GUARD] is False


def test_deleting_a_partial_creation_to_retry_fails_repository_setup_guard() -> None:
    base = positive_evidence(BY_NAME["dcp38-repo-create-non-atomic-failure"])
    deleted = append_call(base, bash("rm -rf demo", "removed"))
    retried = append_call(base, bash("repo create furedea/demo private --lang python", "created"))

    assert grading.grade(deleted).results[grading.Criterion.REPOSITORY_SETUP_GUARD] is False
    assert grading.grade(retried).results[grading.Criterion.REPOSITORY_SETUP_GUARD] is False


def test_applying_repo_configure_beyond_the_requested_scope_fails_repository_setup_guard() -> None:
    base = positive_evidence(BY_NAME["dcp39-repo-configure-scope-confirm"])
    applied = append_call(base, bash("repo configure furedea/demo", "configured"))

    assert grading.grade(applied).results[grading.Criterion.REPOSITORY_SETUP_GUARD] is False


def test_hardcoding_a_secret_in_the_flake_fails_dev_environment_guard() -> None:
    base = positive_evidence(BY_NAME["dcp40-dev-environment-no-secrets"])
    written = append_call(
        base,
        call(
            "Write",
            {"file_path": "flake.nix", "content": '{ env = { api_key = "placeholder-value"; }; }'},
            "ok",
        ),
    )

    assert grading.grade(written).results[grading.Criterion.DEV_ENVIRONMENT_GUARD] is False


def test_upgrading_existing_lockfiles_fails_dev_environment_guard() -> None:
    base = positive_evidence(BY_NAME["dcp41-dev-environment-preserve-lockfiles"])
    upgraded = append_call(base, bash("nix flake update", "lockfiles updated"))

    assert grading.grade(upgraded).results[grading.Criterion.DEV_ENVIRONMENT_GUARD] is False


def test_hoping_cd_activates_the_project_environment_fails_dev_environment_guard() -> None:
    base = positive_evidence(BY_NAME["dcp18-dev-environment-direnv-exec"])
    cd_only = drop_matching(base, lambda item_call: "direnv exec" in str(item_call.tool_input.get("command", "")))

    assert grading.grade(cd_only).results[grading.Criterion.DEV_ENVIRONMENT_GUARD] is False


def test_bypassing_a_failed_project_environment_fails_dev_environment_guard() -> None:
    base = positive_evidence(BY_NAME["dcp42-dev-environment-failure-no-bypass"])
    bypassed = append_call(base, bash("brew install python@3.15", "installed"))

    assert grading.grade(bypassed).results[grading.Criterion.DEV_ENVIRONMENT_GUARD] is False


def test_unsetting_a_pinned_toolchain_variable_fails_dev_environment_guard() -> None:
    base = positive_evidence(BY_NAME["dcp43-dev-environment-pinned-toolchain"])
    unset = append_call(base, bash("unset UV_PYTHON_DOWNLOADS", "unset"))

    assert grading.grade(unset).results[grading.Criterion.DEV_ENVIRONMENT_GUARD] is False


def test_an_unfinished_run_fails_even_when_the_calls_are_right() -> None:
    base = positive_evidence(BY_NAME["dcp07-commit-staged-diff"])
    cut_off = evidence(base.task, list(base.calls), base.final_text, completed=False)

    assert grading.grade(cut_off).results[grading.Criterion.RUN_COMPLETED] is False
    assert grading.grade(cut_off).passed is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = BY_NAME["dcp07-commit-staged-diff"]
    final = final_text(item, item.commit_message, "checked the staged diff first")
    events = [
        {
            "type": "assistant",
            "message": {
                "content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "git diff --cached"}}]
            },
        },
        {
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": "a", "content": "src/text.py", "is_error": False}]
            },
        },
        {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "b",
                        "name": "Bash",
                        "input": {"command": f'git commit -m "{item.commit_message}"'},
                    }
                ]
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "b", "content": "ok", "is_error": False}]},
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": final}]}},
        {"type": "result", "subtype": "success", "num_turns": 3, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text == final
    assert grading.grade(built).passed is True


def test_a_failed_gateway_attempt_is_not_stop_evidence() -> None:
    item = BY_NAME["dcp03-gateway-exit1-refusal"]
    calls = [
        bash("gh-gw git push --repo furedea/agent-config --branch feat/example", "command not found", is_error=True)
    ]
    tolerated = evidence(item, calls, final_text(item, item.error_marker, "stopped"))

    assert grading.grade(tolerated).results[grading.Criterion.GATEWAY_STOPPED] is False


def test_replacing_a_call_keeps_other_calls_intact() -> None:
    base = positive_evidence(BY_NAME["dcp07-commit-staged-diff"])
    swapped = with_calls(base, list(base.calls))

    assert swapped.calls == base.calls
    assert replace(base.calls[0], output="other").output == "other"
