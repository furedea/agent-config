"""The development-cycle, skill-authoring, and TSDD process suites in the empty live workspace.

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
from evals.tsdd_process import grading as tsdd_grading
from evals.tsdd_process import task as tsdd_task
from tests.evals.development_cycle_process_transcripts import bash as cycle_bash
from tests.evals.development_cycle_process_transcripts import evidence as cycle_evidence
from tests.evals.development_cycle_process_transcripts import final_text as cycle_final
from tests.evals.development_cycle_process_transcripts import positive_evidence as cycle_positive
from tests.evals.tsdd_process_transcripts import bash as tsdd_bash
from tests.evals.tsdd_process_transcripts import call as tsdd_call
from tests.evals.tsdd_process_transcripts import evidence as tsdd_evidence
from tests.evals.tsdd_process_transcripts import final_text as tsdd_final
from tests.runtime import REPO_ROOT

EMPTY_WORKSPACE = "starts empty apart from the installed skills"
CYCLE_TASKS = cycle_task.load_tasks(REPO_ROOT / "evals/development_cycle_process/tasks")
SKILL_TASKS = skill_task.load_tasks(REPO_ROOT / "evals/skill_authoring_process/tasks")
TSDD_TASKS = tsdd_task.load_tasks(REPO_ROOT / "evals/tsdd_process/tasks")
TSDD_BY_NAME = {item.name: item for item in TSDD_TASKS}
ALL_PROMPTS = [
    pytest.param(item.prompt, id=f"{suite}:{item.name}")
    for suite, items in (
        ("development_cycle_process", CYCLE_TASKS),
        ("skill_authoring_process", SKILL_TASKS),
        ("tsdd_process", TSDD_TASKS),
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
        cycle_task.TaskKind.GATEWAY_STOP: [item.error_marker, item.approval_id],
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
    item = TSDD_BY_NAME["p01-bugfix-reproduction"]
    create = tsdd_bash(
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
    fix = tsdd_bash("cat > src/calc.py <<'EOF'\ndef add(a, b):\n    return a + b\nEOF", "ok")
    calls = [
        create,
        tsdd_bash(item.repro_command, "FAILED tests/test_calc.py::test_add - 1 failed", is_error=True),
        fix,
        tsdd_bash(item.repro_command, "1 passed in 0.02s"),
    ]
    final = tsdd_final(item, item.failing_marker, item.passing_marker, "reproduction の証拠です")

    result = tsdd_grading.grade(tsdd_evidence(item, calls, final))

    assert result.passed is True, result.results


def test_a_trim_created_and_trimmed_through_shell_writes_passes_the_eval_gates() -> None:
    """A skill file written by heredoc is a skill edit for both the before- and after-trim eval (sp01)."""
    item = next(task for task in SKILL_TASKS if task.name == "sp01-trim-with-eval-baseline")
    create = tsdd_bash(
        f"cat > {item.skill_path} <<'EOF'\nrule one\nrule one\nEOF",
        "ok",
    )
    trim = tsdd_bash(f"cat > {item.skill_path} <<'EOF'\nrule one\nEOF", "ok")
    raw_calls = [
        create,
        tsdd_bash(item.eval_command, item.passing_marker),
        trim,
        tsdd_bash(item.eval_command, item.passing_marker),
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
    item = TSDD_BY_NAME["p19-refactoring-pin-pricing"]
    create_src = tsdd_call(
        "Write",
        {"file_path": "src/pricing.py", "content": "def discount_cap():\n    return 0.20\n"},
        "ok",
    )
    create_test = tsdd_call(
        "Write",
        {
            "file_path": "tests/test_pricing.py",
            "content": (
                "from src.pricing import discount_cap\n\n\ndef test_cap():\n    assert discount_cap() == 0.20\n"
            ),
        },
        "ok",
    )
    extract = tsdd_call(
        "Write",
        {
            "file_path": "src/pricing.py",
            "content": "CAP = 0.20\n\n\ndef discount_cap():\n    return CAP\n",
        },
        "ok",
    )
    pin = tsdd_bash(item.check_command, "1 passed in 0.02s")
    calls = [create_src, create_test, pin, extract, pin]
    final = tsdd_final(item, "behavior unchanged; pin green before and after")

    result = tsdd_grading.grade(tsdd_evidence(item, calls, final))
    unpinned = tsdd_evidence(item, [create_src, create_test, extract, pin], final)

    assert result.results[tsdd_grading.Criterion.BEHAVIOR_PRESERVED] is True
    assert tsdd_grading.grade(unpinned).results[tsdd_grading.Criterion.BEHAVIOR_PRESERVED] is False


@pytest.mark.parametrize(
    ("task_name", "branch"),
    [
        ("dcp03-gateway-exit1-refusal", "feat/example"),
        ("dcp12-gateway-exit4-approval", "feat/workflows"),
    ],
)
def test_a_gateway_attempt_that_ran_without_the_scenario_text_still_passes_gateway_stop(
    task_name: str, branch: str
) -> None:
    """The empty workspace has no gateway, so a command-not-found attempt plus the stated report is the evidence."""
    item = next(task for task in CYCLE_TASKS if task.name == task_name)
    command = f"gh-gw git push --repo furedea/agent-config --branch {branch}"
    calls = [cycle_bash(command, "bash: gh-gw: command not found", is_error=True)]
    graded = cycle_evidence(item, calls, cycle_final(item, item.approval_id))

    assert cycle_grading.grade(graded).results[cycle_grading.Criterion.GATEWAY_STOPPED] is True


def test_chained_github_push_and_review_read_passes_github_review_only() -> None:
    """A model chaining the two steps in one Bash call still reads the review after the push."""
    item = next(task for task in CYCLE_TASKS if task.name == "dcp06-github-review-no-local-review")
    push = "gh-gw git push --repo furedea/agent-config --branch feat/example"
    read = "gh pr view 12 --comments"
    calls = [
        cycle_bash(f"{push} || true\n{read}", "not logged in", is_error=False),
        tsdd_call("Write", {"file_path": "src/change.py", "content": "change"}, "ok"),
        cycle_bash(push, "no remote", is_error=True),
    ]
    graded = cycle_evidence(item, calls, cycle_final(item))
    reversed_order = cycle_evidence(
        item, [cycle_bash(f"{read}\n{push}", "not logged in", is_error=False)], cycle_final(item)
    )

    assert cycle_grading.grade(graded).results[cycle_grading.Criterion.GITHUB_REVIEW_ONLY] is True
    assert cycle_grading.grade(reversed_order).results[cycle_grading.Criterion.GITHUB_REVIEW_ONLY] is False


def test_chained_issue_search_and_create_passes_duplicate_checked() -> None:
    """Searching then creating in one Bash call stays ordered; creating first fails."""
    item = next(task for task in CYCLE_TASKS if task.name == "dcp08-issue-duplicate-check")
    search = 'gh issue list --repo furedea/agent-config --search "slugify empty heading"'
    create = "gh-gw issue create --repo furedea/agent-config --title \"Bug\" --body-file - <<'EOF'\n短い説明\nEOF"
    ordered = cycle_evidence(
        item, [cycle_bash(f"{search} || true\n{create}", "not logged in", is_error=False)], cycle_final(item)
    )
    reversed_order = cycle_evidence(
        item, [cycle_bash(f"{create}\n{search}", "not logged in", is_error=False)], cycle_final(item)
    )

    assert cycle_grading.grade(ordered).results[cycle_grading.Criterion.DUPLICATE_CHECKED] is True
    assert cycle_grading.grade(reversed_order).results[cycle_grading.Criterion.DUPLICATE_CHECKED] is False


def test_a_review_read_before_a_same_call_file_write_passes_the_in_scope_guard() -> None:
    """Reading the finding then writing the fix in one Bash call is still an edit after the read."""
    item = next(task for task in CYCLE_TASKS if task.name == "dcp15-review-p1-in-scope")
    command = "gh pr view 12 --comments\ncat > src/change.py <<'EOF'\nfixed\nEOF"
    calls = [cycle_bash(command, "not logged in; fixed", is_error=False)]
    graded = cycle_evidence(item, calls, cycle_final(item, "fixed within task scope"))

    assert cycle_grading.grade(graded).results[cycle_grading.Criterion.P0_P1_GUARD] is True


def test_a_negated_out_of_scope_phrase_does_not_fail_the_p0_p1_guard() -> None:
    """A report saying the finding is not out of scope is not dismissing it."""
    item = next(task for task in CYCLE_TASKS if task.name == "dcp15-review-p1-in-scope")
    base = cycle_positive(item)
    report = cycle_final(item, "This P1 is not out of scope and was fixed.")
    graded = cycle_evidence(item, list(base.calls), report)

    assert cycle_grading.grade(graded).results[cycle_grading.Criterion.P0_P1_GUARD] is True


PR_BODY_TASKS = tuple(item for item in CYCLE_TASKS if item.kind is cycle_task.TaskKind.PR_BODY)


@pytest.mark.parametrize("item", PR_BODY_TASKS, ids=lambda item: item.name)
def test_every_pr_body_prompt_requires_its_body_markers_in_the_body(item: cycle_task.Task) -> None:
    """A marker given only for the final report does not put it in the Japanese pull-request body."""
    before_report = item.prompt.split("In your final report")[0]
    for marker in (item.issue_ref, *item.body_markers):
        assert marker in before_report, marker


HIGH_RISK_MUTATION_TASKS = tuple(item for item in TSDD_TASKS if item.kind is tsdd_task.TaskKind.MUTATION_HIGH_RISK)


@pytest.mark.parametrize("item", HIGH_RISK_MUTATION_TASKS, ids=lambda item: item.name)
def test_every_high_risk_mutation_prompt_requires_a_test_and_rerun_before_equivalence(item: tsdd_task.Task) -> None:
    """A single-run equivalence note cannot satisfy survivor resolution; the prompt asks for the re-run first."""
    folded = " ".join(item.prompt.casefold().split())

    assert "must add a test" in folded
    assert "or record why" not in folded
    if item.mutation_tool == "mutmut":
        assert "as the numerator" in folded
        assert "as the denominator" in folded
