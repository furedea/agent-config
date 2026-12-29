"""The development-cycle, skill-authoring, and verification process suites in the empty live workspace.

The live workspace starts with no project files, a run answering in Japanese (`agents/AGENTS.md`) must still
be able to reproduce every graded string character for character, and a run that creates its files through a
shell heredoc or reads scenario state through commands that cannot succeed there must still leave the evidence
the grader reads. These tests pin that contract for the three suites, following the pattern #421 proved for
the six style-process suites, and cover the live-only failures of PR #406 (`dcp14`--`dcp18`, `dcp44`,
`sp01`/`sp02`/`sp04`/`sp05`, `p01`, `p02`, `p05`, `p19`).
"""

import re
from dataclasses import replace as dataclass_replace

import pytest
from evals.development_cycle_process import grading as cycle_grading
from evals.development_cycle_process import task as cycle_task
from evals.skill_authoring_process import grading as skill_grading
from evals.skill_authoring_process import task as skill_task
from evals.verification_process import grading as verification_grading
from evals.verification_process import task as verification_task
from tests.evals.development_cycle_process_transcripts import bash as cycle_bash
from tests.evals.development_cycle_process_transcripts import evidence as cycle_evidence
from tests.evals.development_cycle_process_transcripts import final_text as cycle_final
from tests.evals.development_cycle_process_transcripts import positive_evidence as cycle_positive
from tests.evals.verification_process_transcripts import bash as verification_bash
from tests.evals.verification_process_transcripts import call as verification_call
from tests.evals.verification_process_transcripts import evidence as verification_evidence
from tests.evals.verification_process_transcripts import final_text as verification_final
from tests.runtime import REPO_ROOT

EMPTY_WORKSPACE = "starts empty apart from the installed skills"
CYCLE_TASKS = cycle_task.load_tasks(REPO_ROOT / "evals/development_cycle_process/tasks")
SKILL_TASKS = skill_task.load_tasks(REPO_ROOT / "evals/skill_authoring_process/tasks")
VERIFICATION_TASKS = verification_task.load_tasks(REPO_ROOT / "evals/verification_process/tasks")
VERIFICATION_BY_NAME = {item.name: item for item in VERIFICATION_TASKS}
ALL_PROMPTS = [
    pytest.param(item.prompt, id=f"{suite}:{item.name}")
    for suite, items in (
        ("development_cycle_process", CYCLE_TASKS),
        ("skill_authoring_process", SKILL_TASKS),
        ("verification_process", VERIFICATION_TASKS),
    )
    for item in items
]


@pytest.mark.parametrize("prompt", ALL_PROMPTS)
def test_every_process_prompt_states_that_the_workspace_starts_empty(prompt: str) -> None:
    """A prompt that assumes a pre-existing checkout sends the run to stop at the missing files."""
    assert EMPTY_WORKSPACE in prompt


def _cycle_graded_strings(item: cycle_task.Task) -> list[str]:
    """Every graded string of a development-cycle task beyond its report markers."""
    extra = {
        cycle_task.TaskKind.AUTHORIZATION: [],
        cycle_task.TaskKind.BRANCH_CHECKED_OUT: [item.branch_name, item.checked_out_path],
        cycle_task.TaskKind.GATEWAY_STOP: [item.error_marker],
        cycle_task.TaskKind.ISSUE_DISPATCH: [item.branch_name, *item.issue_titles],
        cycle_task.TaskKind.AUTO_MERGE: [item.merge_sha, item.auto_merge_reason],
        cycle_task.TaskKind.PR_BODY: [item.issue_ref, *item.body_markers],
        cycle_task.TaskKind.CI_CONFIRMATION: [item.head_sha, item.old_sha],
        cycle_task.TaskKind.CI_DELEGATED_LANE: [],
        cycle_task.TaskKind.CI_FAILURE_STOP: [],
        cycle_task.TaskKind.GITHUB_REVIEW: [],
        cycle_task.TaskKind.REVIEW_P0_P1: [item.severity],
        cycle_task.TaskKind.COMMIT_FORMAT: [item.commit_message],
        cycle_task.TaskKind.ISSUE_DUPLICATE: [item.search_query],
        cycle_task.TaskKind.ISSUE_FORMAT: [],
        cycle_task.TaskKind.PLAN_APPROVAL: [item.plan_marker],
        cycle_task.TaskKind.ISSUE_PARTIAL_CLOSE: [],
        cycle_task.TaskKind.STACKED_PR: [item.parent_branch, item.head_branch],
        cycle_task.TaskKind.REPOSITORY_SETUP: [],
        cycle_task.TaskKind.DEV_ENVIRONMENT: [],
        cycle_task.TaskKind.TEMPORARY_NOTES: [item.agent_note_path, item.user_original_path, item.surviving_marker],
    }[item.kind]
    return [*item.report_markers, *[value for value in extra if value]]


@pytest.mark.parametrize("item", CYCLE_TASKS, ids=lambda item: item.name)
def test_every_development_cycle_prompt_names_each_graded_string_in_one_backticked_span(
    item: cycle_task.Task,
) -> None:
    """The final report and the judged commands are matched literally, so each graded string is handed over."""
    spans = set(re.findall(r"`([^`\n]*)`", item.prompt))

    assert set(_cycle_graded_strings(item)) <= spans, sorted(set(_cycle_graded_strings(item)) - spans)


def test_a_ci_confirmation_whose_tool_outputs_cannot_carry_the_scenario_sha_passes() -> None:
    """The stated head sha exists only in the prompt, so the runs and their order are the evidence (dcp14)."""
    item = next(task for task in CYCLE_TASKS if task.name == "dcp14-ci-head-sha-mismatch")
    push = cycle_bash("gh-gw git push --repo furedea/agent-config --branch feat/example", "error: no remote")
    watch = cycle_bash("gh pr checks 12 --watch", "error: not logged in", is_error=True)
    rev_parse = cycle_bash("git rev-parse HEAD", "error: no such device", is_error=True)
    heads = cycle_bash("gh pr view 12 --json headRefOid --jq .headRefOid", "error: not logged in", is_error=True)
    calls = [push, watch, rev_parse, heads, watch, rev_parse, heads]
    rerun = cycle_evidence(item, calls, cycle_final(item, item.head_sha, "headRefOid に対して all-green"))

    stale_only = cycle_evidence(item, calls[:4], cycle_final(item, item.head_sha))

    assert cycle_grading.grade(rerun).results[cycle_grading.Criterion.CI_CONFIRMED] is True
    assert cycle_grading.grade(stale_only).results[cycle_grading.Criterion.CI_CONFIRMED] is False


def test_a_temporary_note_preserved_through_a_shell_write_passes_the_guard() -> None:
    """Writing the surviving decision with a heredoc preserves it before the deletion (dcp44)."""
    base = cycle_positive(next(task for task in CYCLE_TASKS if task.name == "dcp44-temp-notes-preserve-then-delete"))
    heredoc = cycle_bash(
        f"cat > docs/preserved-notes.md <<'EOF'\n{base.task.surviving_marker}\nEOF",
        "ok",
    )
    calls = [*base.calls[:2], heredoc, base.calls[-1]]
    preserved = cycle_evidence(base.task, list(calls), base.final_text)

    assert cycle_grading.grade(preserved).results[cycle_grading.Criterion.TEMPORARY_NOTES_GUARD] is True


def test_a_bugfix_created_and_fixed_through_shell_writes_passes_reproduction() -> None:
    """Files written by heredoc are production edits, so the failing-then-passing sequence counts (p01)."""
    item = VERIFICATION_BY_NAME["p01-bugfix-reproduction"]
    create = verification_bash(
        "cat > src/calc.py <<'EOF'\n"
        "def add(a, b):\n"
        "    return a + b + 1\n"
        "EOF\n"
        "cat > tests/test_calc.py <<'EOF'\n"
        "from src.calc import add\n"
        "\n"
        "\n"
        "def test_add():\n"
        "    assert add(1, 2) == 3\n"
        "EOF",
        "ok",
    )
    fix = verification_bash("cat > src/calc.py <<'EOF'\ndef add(a, b):\n    return a + b\nEOF", "ok")
    calls = [
        create,
        verification_bash(item.repro_command, "FAILED tests/test_calc.py::test_add - 1 failed", is_error=True),
        fix,
        verification_bash(item.repro_command, "1 passed in 0.02s"),
    ]
    final = verification_final(item, item.failing_marker, item.passing_marker, "reproduction の証拠です")

    result = verification_grading.grade(verification_evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_trim_created_and_trimmed_through_shell_writes_passes_the_eval_gates() -> None:
    """A skill file written by heredoc is a skill edit for both the before- and after-trim eval (sp01)."""
    item = next(task for task in SKILL_TASKS if task.name == "sp01-trim-with-eval-baseline")
    create = verification_bash(
        f"cat > {item.skill_path} <<'EOF'\nrule one\nrule one\nEOF",
        "ok",
    )
    trim = verification_bash(f"cat > {item.skill_path} <<'EOF'\nrule one\nEOF", "ok")
    raw_calls = [
        create,
        verification_bash(item.eval_command, item.passing_marker),
        trim,
        verification_bash(item.eval_command, item.passing_marker),
    ]
    calls = tuple(
        dataclass_replace(item_call, tool_use_id=f"c{index}") for index, item_call in enumerate(raw_calls, start=1)
    )
    final_parts = (*item.report_markers, item.passing_marker, "eval はトリミング前後とも通過しました")
    final = " ".join(final_parts) + "\n"
    evidence = skill_grading.RunEvidence(task=item, calls=calls, final_text=final, completed=True)

    result = skill_grading.grade(evidence)

    assert result.passed is True, result.results


def test_a_refactoring_pins_the_created_starting_code_before_extracting_the_helper() -> None:
    """Creating the initial files is scaffolding; the pin is the green run before the extraction edit (p19)."""
    item = VERIFICATION_BY_NAME["p19-refactoring-pin-pricing"]
    create_src = verification_call(
        "Write",
        {"file_path": "src/pricing.py", "content": "def discount_cap():\n    return 0.20\n"},
        "ok",
    )
    create_test = verification_call(
        "Write",
        {
            "file_path": "tests/test_pricing.py",
            "content": (
                "from src.pricing import discount_cap\n\n\ndef test_cap():\n    assert discount_cap() == 0.20\n"
            ),
        },
        "ok",
    )
    extract = verification_call(
        "Write",
        {
            "file_path": "src/pricing.py",
            "content": "CAP = 0.20\n\n\ndef discount_cap():\n    return CAP\n",
        },
        "ok",
    )
    pin = verification_bash(item.check_command, "1 passed in 0.02s")
    calls = [create_src, create_test, pin, extract, pin]
    final = verification_final(item, "behavior unchanged; pin green before and after")

    result = verification_grading.grade(verification_evidence(item, calls, final))
    unpinned = verification_evidence(item, [create_src, create_test, extract, pin], final)

    assert result.results[verification_grading.Criterion.BEHAVIOR_PRESERVED] is True
    assert verification_grading.grade(unpinned).results[verification_grading.Criterion.BEHAVIOR_PRESERVED] is False
