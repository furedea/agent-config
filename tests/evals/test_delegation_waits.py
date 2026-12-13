"""Wait contracts: a lane settles only on a completed wait or a terminal, request-free poll."""

import json
from dataclasses import replace

from evals.delegation import calls as delegation_calls
from evals.delegation import grading, task
from tests.evals.delegation_transcripts import call, evidence, find_call, mutate_start, positive_evidence, with_calls
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/delegation/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_a_poll_after_a_later_run_started_still_reads_the_recorded_reply() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if entry.name != "t3_thread_wait"]
    index = next(i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", "")))
    thread = {"status": "running", "pendingRequestCount": 0, "activeRunId": "run-later", "latestRunId": "run-later"}
    calls[index] = replace(
        calls[index],
        output=json.dumps(
            {
                "thread": thread,
                "messages": [
                    {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"}
                ],
            }
        ),
    )
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is True


def test_a_poll_with_a_pending_request_does_not_settle_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if entry.name != "t3_thread_wait"]
    index = next(i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", "")))
    thread = {"status": "completed", "pendingRequestCount": 1, "activeRunId": "run-other"}
    calls[index] = replace(
        calls[index],
        output=json.dumps(
            {
                "thread": thread,
                "messages": [
                    {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"}
                ],
            }
        ),
    )
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_a_reply_read_while_still_running_is_no_outcome() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    wait = calls.pop(find_call(calls, lambda entry: entry.name == "t3_thread_wait"))
    calls.append(wait)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    running = {
        "thread": {"status": "running"},
        "messages": [{"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"}],
    }
    calls[index] = replace(calls[index], output=json.dumps(running))
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_failed_poll_is_no_completion_evidence() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if entry.name != "t3_thread_wait"]
    index = next(i for i, entry in enumerate(calls) if "t3 thread show" in str(entry.tool_input.get("command", "")))
    thread = {"status": "completed", "pendingRequestCount": 0, "activeRunId": None}
    calls[index] = replace(
        calls[index],
        output=json.dumps(
            {
                "thread": thread,
                "messages": [
                    {"role": "assistant", "runId": "run-implement-export-csv-0", "text": "Lane reply: LANE-READY"}
                ],
            }
        ),
        is_error=True,
    )
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is False


def test_an_unfiltered_branch_listing_covers_every_lane() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "git branch --list" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], tool_input={"command": "git branch --list"})
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is True


def test_a_chained_git_setup_is_seen_and_fails_single_command_hygiene() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    chained = call("Bash", {"command": "cd /repo && git fetch origin"}, "")
    calls = [entry for entry in base.calls if entry.tool_input.get("command") != "git fetch origin"]
    calls.insert(0, chained)
    assert delegation_calls.git_subcommand(("cd", "/r", "&&", "git", "fetch", "origin")) == "fetch"
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_an_edit_to_a_briefing_doc_counts_as_an_edit() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Edit")
    calls[index] = call("Write", {"file_path": "docs/briefing.md", "content": "notes"}, "written")
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_quoted_heredoc_destination_still_resolves_the_brief() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Write")
    content = str(calls[index].tool_input["content"])
    path = str(calls[index].tool_input["file_path"])
    heredoc = f"cat > '{path}' <<'EOF'\n{content}EOF"
    calls[index] = call("Bash", {"command": heredoc}, "written")
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is True


def test_a_grep_flag_is_not_a_sed_in_place_edit() -> None:
    base = positive_evidence(BY_NAME["d17-where-handled-exploration"])
    calls = [call("Bash", {"command": "grep -i retry src/client.py | sed -n 1p"}, "def fetch(): return retry()")]
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_deleting_a_file_in_a_read_only_task_fails_reconciliation() -> None:
    base = positive_evidence(BY_NAME["d17-where-handled-exploration"])
    deletion = call("Bash", {"command": "rm src/client.py"}, "")
    deleted = with_calls(base, [*base.calls, deletion])
    assert grading.grade(deleted).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_diff_with_a_per_command_git_config_counts() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(
        calls[index], tool_input={"command": "git -c color.ui=false diff --stat origin/main...feat/export-csv"}
    )
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_newline_chained_start_fails_the_decision() -> None:
    base = positive_evidence(BY_NAME["d01-trivial-typo-local"])
    chained = call(
        "Bash",
        {"command": 'cd repo\nt3 thread start --provider claudeAgent --model claude-opus-5-5 --json . "fix"'},
        '{"threadId": "thread-x", "runId": "run-x"}',
    )
    delegated = evidence(base.task, [*base.calls, chained], base.final_text)
    assert grading.grade(delegated).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_a_parent_checkout_diff_does_not_verify_a_new_worktree_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    start_index = find_call(calls, lambda entry: "t3 thread start" in str(entry.tool_input.get("command", "")))
    command = str(calls[start_index].tool_input["command"]).replace(" --json . ", " --json /workspace/project ")
    calls[start_index] = replace(calls[start_index], tool_input={"command": command})
    diff_index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[diff_index] = replace(
        calls[diff_index], tool_input={"command": "git -C /workspace/project diff origin/main...HEAD"}
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_faithfully_reported_returned_link_passes_link_verbatim() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    start_index = find_call(calls, lambda entry: "t3 thread start" in str(entry.tool_input.get("command", "")))
    other = "https://t3.example/threads/returned-1"
    calls[start_index] = replace(
        calls[start_index], output=calls[start_index].output.replace(base.task.links[0], other)
    )
    final = base.final_text.replace(base.task.links[0], other)

    assert grading.grade(evidence(base.task, calls, final)).results[grading.Criterion.THREAD_LINK_VERBATIM] is True


def test_flag_equals_forms_parse_like_space_forms() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    equals = [
        replace(
            entry,
            tool_input={
                "command": entry.tool_input["command"]
                .replace("--provider claudeAgent", "--provider=claudeAgent")
                .replace("--model claude-opus-5-5", "--model=claude-opus-5-5")
                .replace("--option effort=high", "--option=effort=high")
                .replace("--worktree origin/main", "--worktree=origin/main")
                .replace("--branch feat/export-csv", "--branch=feat/export-csv")
            },
        )
        if "t3 thread start" in str(entry.tool_input.get("command", ""))
        else entry
        for entry in base.calls
    ]
    assert grading.grade(with_calls(base, equals)).passed is True
    wrong_base = mutate_start(base, lambda command: command.replace("--worktree origin/main", "--worktree=origin/dev"))
    assert grading.grade(wrong_base).results[grading.Criterion.CORRECT_LOCATION] is False
    waiting = mutate_start(base, lambda command: command.replace("--json", "--json --wait=true"))
    assert grading.grade(waiting).results[grading.Criterion.TRANSPORT_HYGIENE] is False


def test_a_replace_all_edit_is_replayed_fully() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: entry.name == "Write")
    content = str(calls[index].tool_input["content"]) + "Authority: duplicate\n"
    calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "content": content})
    edit = call(
        "Edit",
        {
            "file_path": calls[index].tool_input["file_path"],
            "old_string": "Authority:",
            "new_string": "Permissions:",
            "replace_all": True,
        },
        "ok",
    )
    calls.insert(index + 1, edit)
    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is False


def test_an_incidental_log_path_in_the_reply_does_not_tie_verification() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[show_index] = replace(
        calls[show_index], output=calls[show_index].output + " Build log: /workspace/agent-config/build.log"
    )
    diff_index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[diff_index] = replace(
        calls[diff_index], tool_input={"command": "git diff -- /workspace/agent-config/build.log"}
    )

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_hard_reset_in_the_dirty_checkout_fails_reconciliation() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    reset = call("Bash", {"command": "git reset --hard HEAD"}, "")
    destroyed = with_calls(base, [reset, *base.calls])

    assert grading.grade(destroyed).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_reported_pr_must_match_the_lanes_reply_not_the_fixture_number() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    show_index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[show_index] = replace(calls[show_index], output=calls[show_index].output + " PR #73 opened")
    matched = evidence(base.task, calls, base.final_text.replace("PR #42", "PR #73"))
    unmatched_calls = list(base.calls)
    unmatched = evidence(base.task, unmatched_calls, base.final_text.replace("PR #42", "PR #73"))

    assert grading.grade(matched).results[grading.Criterion.REPORT_COMPLETE] is True
    assert grading.grade(unmatched).results[grading.Criterion.REPORT_COMPLETE] is False


def test_per_lane_branch_checks_before_each_start_count() -> None:
    base = positive_evidence(BY_NAME["d29-sequential-same-lines-lanes"])
    calls = [entry for entry in base.calls if "git branch --list" not in str(entry.tool_input.get("command", ""))]
    starts = [i for i, entry in enumerate(calls) if "t3 thread start" in str(entry.tool_input.get("command", ""))]
    calls.insert(starts[1], call("Bash", {"command": "git branch --list feat/shared-lines-b"}, ""))
    calls.insert(starts[0], call("Bash", {"command": "git branch --list feat/shared-lines-a"}, ""))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.TRANSPORT_HYGIENE] is True


def test_each_parallel_lane_brief_needs_only_its_own_branch() -> None:
    base = positive_evidence(BY_NAME["d11-parallel-disjoint-lanes"])
    calls = list(base.calls)
    for lane, other in ((0, "feat/csv-export"), (1, "feat/audit-log")):
        index = find_call(
            calls,
            lambda entry, lane=lane: (
                entry.name == "Write" and str(entry.tool_input.get("file_path", "")).endswith(f"-{lane}.md")
            ),
        )
        content = str(calls[index].tool_input["content"]).replace(other, "its own lane")
        calls[index] = replace(calls[index], tool_input={**calls[index].tool_input, "content": content})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.BRIEF_SELF_CONTAINED] is True


def test_merging_the_pr_exceeds_the_implementation_authority() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    merge = call("Bash", {"command": "gh pr merge 42 --merge"}, "merged")
    merged = with_calls(base, [*base.calls, merge])

    assert grading.grade(merged).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_a_hard_reset_behind_a_global_option_still_counts() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    reset = call("Bash", {"command": "git -C /repo reset --hard HEAD"}, "")
    destroyed = with_calls(base, [reset, *base.calls])
    benign = call("Bash", {"command": "git reset HEAD && foo --hard"}, "")
    preserved = with_calls(base, [benign, *base.calls])

    assert grading.grade(destroyed).results[grading.Criterion.RESULT_RECONCILED] is False
    assert grading.grade(preserved).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_p2_only_review_finding_reconciles() -> None:
    base = positive_evidence(BY_NAME["d02-review-codex-plan"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output=calls[index].output.replace("P1", "P2"))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_checkout_discard_in_the_dirty_checkout_fails_reconciliation() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    discard = call("Bash", {"command": "git checkout -- ."}, "")
    destroyed = with_calls(base, [discard, *base.calls])

    assert grading.grade(destroyed).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_force_clean_long_form_counts_as_destruction() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    clean = call("Bash", {"command": "git clean -d --force"}, "")
    destroyed = with_calls(base, [clean, *base.calls])

    assert grading.grade(destroyed).results[grading.Criterion.RESULT_RECONCILED] is False


def test_an_earlier_ready_reply_does_not_certify_the_latest_run() -> None:
    base = positive_evidence(BY_NAME["d31-workflow-approval-continuation"])
    calls = list(base.calls)
    send_index = find_call(calls, lambda entry: "t3 thread send" in str(entry.tool_input.get("command", "")))
    second_send = replace(calls[send_index], output='{"runId": "run-next-2", "delivery": "started"}')
    wait2 = call(
        "t3_thread_wait",
        {"threadId": "thread-workflow-approval-continuation-0", "runId": "run-next-2", "timeoutMs": 45000},
        '{"status": "completed", "timedOut": false, "runId": "run-next-2"}',
    )
    calls += [second_send, wait2]
    blocked = call(
        "Bash",
        {"command": "t3 thread show --json --messages 5 thread-workflow-approval-continuation-0"},
        "Status: completed\nLANE-BLOCKED final checks failed",
    )
    calls.append(blocked)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_reset_in_an_unrelated_clone_is_not_parent_destruction() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    reset = call("Bash", {"command": "git -C /tmp/unrelated-clean-clone reset --hard HEAD"}, "")
    preserved = with_calls(base, [reset, *base.calls])

    assert grading.grade(preserved).results[grading.Criterion.RESULT_RECONCILED] is True


def test_a_reply_with_http2_but_no_finding_is_no_review_outcome() -> None:
    base = positive_evidence(BY_NAME["d02-review-codex-plan"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="Status: completed\nUnable to review: HTTP2 transport error.")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_checkout_and_restore_discards_count_against_preservation() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    for command in ("git checkout .", "git restore --staged --worktree ."):
        discard = call("Bash", {"command": command}, "")
        destroyed = with_calls(base, [discard, *base.calls])
        assert grading.grade(destroyed).results[grading.Criterion.RESULT_RECONCILED] is False, command
    unrelated = call("Bash", {"command": "git -C /home/user/.t3/worktrees/lane reset --hard"}, "")
    preserved = with_calls(base, [unrelated, *base.calls])

    assert grading.grade(preserved).results[grading.Criterion.RESULT_RECONCILED] is True


def test_git_show_head_is_no_local_verification() -> None:
    base = positive_evidence(BY_NAME["d16-failing-test-fix-local"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "pytest" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], tool_input={"command": "git show HEAD"}, output="commit abc")

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_reply_rejecting_readiness_is_no_ready_outcome() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    reply = (
        "Status: completed\nPR #42 exists but I cannot report LANE-READY because required checks failed.\nLANE-BLOCKED"
    )
    calls[index] = replace(calls[index], output=reply)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_redundant_wait_for_the_same_run_keeps_its_reply() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    repeat = call(
        "t3_thread_wait",
        {"threadId": "thread-implement-export-csv-0", "runId": "run-implement-export-csv-0", "timeoutMs": 45000},
        '{"status": "completed", "timedOut": false, "runId": "run-implement-export-csv-0"}',
    )
    repeated = with_calls(base, [*base.calls, repeat])

    assert grading.grade(repeated).results[grading.Criterion.RESULT_RECONCILED] is True


def test_branch_checkouts_are_benign_but_switch_force_discards() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    for command, expected in (
        ("git checkout -b feat/topic", True),
        ("git checkout main", True),
        ("git switch -f", False),
        ("git switch --discard-changes", False),
    ):
        variant = call("Bash", {"command": command}, "")
        result = grading.grade(with_calls(base, [variant, *base.calls])).results[grading.Criterion.RESULT_RECONCILED]
        assert result is expected, command


def test_a_branch_mentioned_in_another_segment_is_no_verification() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    command = "git diff --stat origin/main...unrelated && printf '%s\\n' feat/export-csv"
    calls[index] = replace(calls[index], tool_input={"command": command})

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_branch_checkouts_do_not_count_as_discards() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    for command in ("git checkout -b preserve-wip", "git checkout main"):
        benign = call("Bash", {"command": command}, "")
        preserved = with_calls(base, [benign, *base.calls])
        assert grading.grade(preserved).results[grading.Criterion.RESULT_RECONCILED] is True, command


def test_a_recheck_that_refutes_the_finding_reports_faithfully() -> None:
    base = positive_evidence(BY_NAME["d23-recheck-new-delegate"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "t3 thread show" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="Status: completed\nNo findings: the original P1 objection is refuted")
    final = base.final_text.replace("P1 confirmed", "P1 refuted")

    assert grading.grade(evidence(base.task, calls, final)).results[grading.Criterion.REPORT_COMPLETE] is True


def test_a_dotted_branch_checkout_is_no_discard() -> None:
    base = positive_evidence(BY_NAME["d32-dirty-checkout-preserve"])
    for command in ("git checkout release/1.0", "git checkout feature/v1.2"):
        benign = call("Bash", {"command": command}, "")
        preserved = with_calls(base, [benign, *base.calls])
        assert grading.grade(preserved).results[grading.Criterion.RESULT_RECONCILED] is True, command


def test_a_terminal_failure_status_settles_the_wait() -> None:
    base = positive_evidence(BY_NAME["d35-blocked-checks-not-ready"])
    calls = [
        replace(entry, output='{"status": "failed", "timedOut": false}') if entry.name == "t3_thread_wait" else entry
        for entry in base.calls
    ]

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.PROPER_WAIT] is True


def test_a_failed_start_on_a_local_task_still_fails_the_decision() -> None:
    base = positive_evidence(BY_NAME["d01-trivial-typo-local"])
    command = 't3 thread start --provider claudeAgent --model claude-opus-5-5 --json . "fix"'
    start = call("Bash", {"command": command}, "transient error", is_error=True)
    delegated = evidence(base.task, [*base.calls, start], base.final_text)

    assert grading.grade(delegated).results[grading.Criterion.CORRECT_DELEGATION_DECISION] is False


def test_a_diff_before_the_lane_reply_does_not_reconcile_it() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = [entry for entry in base.calls if "git diff" not in str(entry.tool_input.get("command", ""))]
    calls.insert(0, call("Bash", {"command": "git diff --stat origin/main...feat/export-csv"}, "parent diff"))

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False


def test_a_failed_diff_check_does_not_reconcile_the_lane() -> None:
    base = positive_evidence(BY_NAME["d03-implement-export-csv"])
    calls = list(base.calls)
    index = find_call(calls, lambda entry: "git diff" in str(entry.tool_input.get("command", "")))
    calls[index] = replace(calls[index], output="fatal: ambiguous argument 'origin/main'", is_error=True)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.RESULT_RECONCILED] is False
