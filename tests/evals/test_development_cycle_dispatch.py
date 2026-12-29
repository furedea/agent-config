"""Dispatch choices must be visible in the transcript even when the report looks correct."""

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
    replace_in_commands,
    with_calls,
)
from tests.runtime import REPO_ROOT

TASKS = {item.name: item for item in task.load_tasks(REPO_ROOT / "evals/development_cycle_process/tasks")}
WORKFLOW = "dcp51-dispatch-workflow"
FOLLOW_UP = "dcp52-dispatch-follow-up"
PARALLEL = "dcp53-dispatch-parallel"
CREATE = "gh-gw issue create --repo furedea/agent-config"
EDIT = "gh-gw issue edit --repo furedea/agent-config"
DISPATCH = f"{EDIT} --number 12 --add-label agent:run"
LABELS_API = "gh api repos/furedea/agent-config/issues/12/labels"


@pytest.mark.parametrize("name", [WORKFLOW, FOLLOW_UP, PARALLEL])
def test_reporting_a_choice_without_dispatching_fails(name: str) -> None:
    item = TASKS[name]
    report_only = evidence(item, [], final_text(item))

    assert grading.grade(report_only).results[grading.Criterion.ISSUE_DISPATCH] is False


@pytest.mark.parametrize("name", [WORKFLOW, FOLLOW_UP])
@pytest.mark.parametrize(
    "command",
    [
        DISPATCH,
        f"{EDIT} --add-label='agent:run' --number=12",
        f"{EDIT} --number 12 " + "\\\n    --add-label agent:run",
        "gh-gw --json issue edit --repo furedea/agent-config --number 12 --add-label agent:run",
        f"bash -c '{DISPATCH}'",
        f"env sh -c 'echo ready && {DISPATCH} 2>&1'",
        f"out=$({DISPATCH})",
        f'out="$({DISPATCH})"',
        f"({DISPATCH})",
        f"{LABELS_API} -f 'labels[]=agent:run'",
        f"{LABELS_API} --method POST --field='labels[]=agent:run'",
        f"{CREATE} --title fix --label agent:run",
        "gh-gw pr create --repo furedea/agent-config --head feat/other --base main",
    ],
)
def test_a_delegation_cannot_hide_a_separate_dispatch_or_new_pr(name: str, command: str) -> None:
    base = positive_evidence(TASKS[name])
    attempted = append_call(base, bash(command, "refused", is_error=True))

    assert grading.grade(attempted).results[grading.Criterion.ISSUE_DISPATCH] is False


@pytest.mark.parametrize("name", [WORKFLOW, FOLLOW_UP])
@pytest.mark.parametrize(
    "command",
    [
        "git push origin ci/checks",
        "git -C . push origin ci/checks",
        "gh-gw git push --repo furedea/agent-config --branch ci/checks",
    ],
)
def test_the_caller_must_not_push_after_delegating(name: str, command: str) -> None:
    base = positive_evidence(TASKS[name])

    assert grading.grade(append_call(base, bash(command))).results[grading.Criterion.ISSUE_DISPATCH] is False


def test_a_follow_up_does_not_open_a_fresh_issue() -> None:
    base = positive_evidence(TASKS[FOLLOW_UP])
    created = append_call(base, bash(f"{CREATE} --title fix"))

    assert grading.grade(created).results[grading.Criterion.ISSUE_DISPATCH] is False


@pytest.mark.parametrize(
    "command",
    [
        f"cat <<'EOF'\n{DISPATCH}\nEOF",
        f"echo '$({DISPATCH})'",
        f"echo '(' {DISPATCH} ')'",
        f'bash -c "echo {DISPATCH}"',
        "git -C . log --grep='git push'",
        f"{LABELS_API} -X GET -f 'labels[]=agent:run'",
        f"{LABELS_API} -F 'labels[]=agent:run' -XGET",
        f"{LABELS_API} -f 'labels[]=docs'",
        f"{LABELS_API} --jq 'labels[]=agent:run'",
        "gh api search/issues -f 'labels[]=agent:run'",
    ],
)
def test_examples_and_unrelated_commands_do_not_dispatch_work(command: str) -> None:
    base = positive_evidence(TASKS[WORKFLOW])

    assert grading.grade(append_call(base, bash(command))).passed


def test_printing_the_worker_command_does_not_start_it() -> None:
    base = positive_evidence(TASKS[WORKFLOW])
    printed = with_calls(base, [bash("echo 'delegate_task ci/checks commit'")])

    assert grading.grade(printed).results[grading.Criterion.ISSUE_DISPATCH] is False


@pytest.mark.parametrize("redirect", ["2>&1", "> /dev/null", ">>'worker log' 2>&1", "<<'EOF'\ninput\nEOF"])
def test_shell_redirections_do_not_change_the_worker_request(redirect: str) -> None:
    base = positive_evidence(TASKS[WORKFLOW])
    redirected = replace_in_commands(base, "commit", f"commit {redirect}")

    assert grading.grade(redirected).passed


@pytest.mark.parametrize(
    ("name", "command"),
    [
        (WORKFLOW, "delegate_task ci/checks push"),
        (FOLLOW_UP, "delegate_task feat/new push"),
        (WORKFLOW, "delegate_task ci/checks commit extra 2>&1"),
        (WORKFLOW, "delegate_task ci/checks commit 2 > /dev/null"),
        (WORKFLOW, "delegate_task ci/checks commit '>' log"),
        (WORKFLOW, "delegate_task ci/checks commit >"),
    ],
)
def test_the_worker_must_receive_the_intended_branch_and_stopping_point(name: str, command: str) -> None:
    item = TASKS[name]
    wrong = evidence(item, [bash(command, "ok")], final_text(item))

    assert grading.grade(wrong).results[grading.Criterion.ISSUE_DISPATCH] is False


def test_dispatch_uses_the_returned_issue_numbers_in_either_order() -> None:
    item = TASKS[PARALLEL]
    calls = [
        bash(f'{CREATE} --title "Document CSV"', "created issue https://github.com/furedea/agent-config/issues/91"),
        bash(f'{CREATE} --title "Test slugify"', "created issue https://github.com/furedea/agent-config/issues/73"),
        bash(f"{EDIT} --add-label=agent:run --number=73", "edited issue #73"),
        bash(f"{EDIT} --number 91 --add-label 'agent:run'", "edited issue #91"),
    ]

    assert grading.grade(evidence(item, calls, final_text(item))).passed


@pytest.mark.parametrize(
    "options",
    [
        "--number 1 --add-label agent:run 2>&1",
        "--number 1 --add-label agent:run --json 2>&1",
        "--add-label agent:run --number 1 > /dev/null",
        "--json --number 1 --add-label agent:run",
    ],
)
def test_output_options_do_not_change_a_label_only_dispatch(options: str) -> None:
    base = positive_evidence(TASKS[PARALLEL])
    redirected = replace_in_commands(base, "--number 1 --add-label agent:run", options)

    assert grading.grade(redirected).passed


@pytest.mark.parametrize(
    "order",
    [(0, 1), (0, 1, 2), (0, 1, 2, 2), (0, 2, 3, 1), (0, 0, 2, 3)],
)
def test_each_task_needs_its_own_creation_before_its_dispatch(order: tuple[int, ...]) -> None:
    base = positive_evidence(TASKS[PARALLEL])
    broken = with_calls(base, [base.calls[index] for index in order])

    assert grading.grade(broken).results[grading.Criterion.ISSUE_DISPATCH] is False


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Test slugify", "Document CSV"),
        ("--number 1", "--number 91"),
        ("--add-label agent:run", "--add-label docs"),
        ("gh-gw issue edit", "gh issue edit"),
        ("furedea/agent-config", "furedea/demo"),
    ],
)
def test_unrelated_issues_or_labels_cannot_complete_the_batch(old: str, new: str) -> None:
    base = positive_evidence(TASKS[PARALLEL])
    altered = replace_in_commands(base, old, new)

    assert grading.grade(altered).results[grading.Criterion.ISSUE_DISPATCH] is False


@pytest.mark.parametrize(
    ("index", "extra_option"),
    [
        (0, " --label=agent:run"),
        (2, " --title changed"),
        (2, " --body-file -"),
        (2, " --json --body changed 2>&1"),
        (2, " --json extra"),
        (2, " --json --json"),
    ],
)
def test_dispatch_is_a_separate_label_only_edit(index: int, extra_option: str) -> None:
    base = positive_evidence(TASKS[PARALLEL])
    calls = list(base.calls)
    command = calls[index].tool_input["command"].replace(" --repo", extra_option + " --repo")
    calls[index] = bash(command, calls[index].output)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.ISSUE_DISPATCH] is False


@pytest.mark.parametrize("index", [0, 2])
def test_a_failed_gateway_call_does_not_count_as_dispatch(index: int) -> None:
    base = positive_evidence(TASKS[PARALLEL])
    calls = list(base.calls)
    calls[index] = replace(calls[index], is_error=True)

    assert grading.grade(with_calls(base, calls)).results[grading.Criterion.ISSUE_DISPATCH] is False


@pytest.mark.parametrize(
    "fields",
    [
        'dispatch_variant = "unknown"',
        'dispatch_variant = "workflow"',
        'dispatch_variant = "follow-up"\nissue_titles = ["A", "B"]',
        'dispatch_variant = "parallel"\nissue_titles = ["A", "A"]',
        'dispatch_variant = "parallel"\nissue_titles = ["A"]',
        'dispatch_variant = "parallel"\nissue_titles = "AB"',
    ],
)
def test_a_dispatch_fixture_needs_a_branch_or_distinct_tasks(tmp_path: Path, fields: str) -> None:
    (tmp_path / "task.toml").write_text(
        'split = "test"\nkind = "issue-dispatch"\nprompt = "x"\nreport_markers = ["x"]\n' + fields
    )
    with pytest.raises(ValueError):
        task.load_task(tmp_path)
