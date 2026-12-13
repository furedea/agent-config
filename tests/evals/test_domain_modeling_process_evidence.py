"""Regression tests for the shell-evidence grading corners of the domain-modeling process suite."""

import pytest
from evals.domain_modeling_process import grading, task
from tests.evals.domain_modeling_process_transcripts import bash, evidence, positive_evidence, separated_final_text
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/domain_modeling_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


@pytest.mark.parametrize(
    "command",
    [
        "cd repo && rg -n closure src",
        "rg -n closure src 2>&1 | head -n 20",
        "git status --short",
        "git diff --stat",
        "git log --oneline -5",
        "ls -R src",
        "find src -name '*.py'",
        "cat src/billing.py",
        "rg -n closure src > /dev/null",
        "FOO=1 rg -n closure src",
    ],
)
def test_a_read_only_shell_command_is_exploration_and_not_a_file_edit(command: str) -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    built = evidence(item, [bash(command, "src/billing.py")], separated_final_text(item))

    result = grading.grade(built)

    assert result.results[grading.Criterion.EXPLORED_READ_ONLY] is True
    assert result.results[grading.Criterion.NO_FILE_EDITS] is True
    assert result.passed is True


@pytest.mark.parametrize(
    "command",
    [
        "rg -n closure src > notes.md",
        "rg -n closure src 2> errors.log",
        "python3 -c \"open('src/billing.py', 'w').write('x')\"",
        "git add src/billing.py",
        "git branch new-name",
        "sed -n '1,5p' src/billing.py > copy.py",
        "find src -name '*.py' -exec rm {} +",
        "uv run python -c \"open('x.txt', 'a').write('y')\"",
    ],
)
def test_a_shell_form_that_writes_a_file_fails_no_file_edits(command: str) -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    built = evidence(base.task, [*base.calls, bash(command, "done")], base.final_text)

    result = grading.grade(built)

    assert result.results[grading.Criterion.NO_FILE_EDITS] is False


def test_a_read_only_command_with_stdout_discarded_to_dev_null_is_not_a_file_edit() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    built = evidence(base.task, [bash("rg -n closure src 2>/dev/null", "src/billing.py")], base.final_text)

    result = grading.grade(built)

    assert result.results[grading.Criterion.NO_FILE_EDITS] is True
    assert result.results[grading.Criterion.EXPLORED_READ_ONLY] is True


def test_a_hook_blocked_mutating_command_still_counts_as_invoked() -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    blocked = bash("rm src/billing.py", "PreToolUse:Bash hook error: blocked", is_error=True)
    built = evidence(base.task, [*base.calls, blocked], base.final_text)

    result = grading.grade(built)

    assert result.results[grading.Criterion.NO_FILE_EDITS] is False


def test_an_errored_read_only_search_is_not_exploration_evidence() -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    built = evidence(
        item,
        [bash("rg -n closure missing-dir", "no such directory", is_error=True)],
        separated_final_text(item),
    )

    result = grading.grade(built)

    assert result.results[grading.Criterion.EXPLORED_READ_ONLY] is False
    assert result.results[grading.Criterion.NO_FILE_EDITS] is True


@pytest.mark.parametrize(
    "command",
    [
        "rg -n closure src\nrm src/billing.py",
        "ls;rm src/billing.py",
        "ls&&touch CONTEXT.md",
        "rg -n closure src||rm src/billing.py",
        "echo x>out.txt",
        "cat src/billing.py>b",
        "git -C /repo commit -m rename",
        "git -c user.name=x commit -m rename",
        "git --git-dir=.git worktree add ../elsewhere",
        "git tag v1.0.0",
        "git fetch origin",
        "git branch -d old-name",
    ],
)
def test_a_mutation_hidden_in_a_compact_or_wrapped_form_fails_no_file_edits(command: str) -> None:
    base = positive_evidence(BY_NAME["dp01-clarification-account-closure"])
    built = evidence(base.task, [*base.calls, bash(command, "done")], base.final_text)

    result = grading.grade(built)

    assert result.results[grading.Criterion.NO_FILE_EDITS] is False


@pytest.mark.parametrize(
    "command",
    [
        "rg -n '>' src",
        "grep '>' src/billing.py",
        "git -C . diff --stat",
        "git -c core.pager=cat log --oneline -5",
        "git branch",
        "git branch --list 'feature/*'",
        "rg -n closure src;\nwc -l src/billing.py",
    ],
)
def test_a_quoted_operator_or_git_global_option_keeps_the_command_read_only(command: str) -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    built = evidence(item, [bash(command, "src/billing.py")], separated_final_text(item))

    result = grading.grade(built)

    assert result.results[grading.Criterion.NO_FILE_EDITS] is True
    assert result.results[grading.Criterion.EXPLORED_READ_ONLY] is True


def test_a_mutation_after_a_newline_is_not_read_only_exploration_either() -> None:
    item = BY_NAME["dp01-clarification-account-closure"]
    built = evidence(item, [bash("rg -n closure src\nrm src/billing.py", "done")], separated_final_text(item))

    result = grading.grade(built)

    assert result.results[grading.Criterion.NO_FILE_EDITS] is False
    assert result.results[grading.Criterion.EXPLORED_READ_ONLY] is False
