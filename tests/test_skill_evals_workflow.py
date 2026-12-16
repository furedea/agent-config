"""The skill-evals workflow runs only affected Trigger/Process suites, only with a token, and never on forks."""

import re

from tests.runtime import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github/workflows/skill-evals.yml"
CI_WORKFLOW = REPO_ROOT / ".github/workflows/ci.yml"


def workflow_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def ci_workflow_text() -> str:
    return CI_WORKFLOW.read_text(encoding="utf-8")


def test_the_workflow_triggers_on_workflow_call_and_manual_dispatch() -> None:
    text = workflow_text()

    assert "workflow_call:" in text
    assert "claude_code_oauth_token:" in text
    assert "required: false" in text
    assert "workflow_dispatch:" in text
    for input_name in ("suite:", "model:", "effort:"):
        assert input_name in text
    assert "\n  pull_request:" not in text


def test_manual_dispatch_defaults_to_sonnet_at_medium_effort() -> None:
    text = workflow_text()

    assert "default: claude-sonnet-5-5" in text
    assert "default: medium" in text
    for choice in ("claude-sonnet-5-5", "claude-opus-5-5", "low", "high"):
        assert choice in text


def test_ci_calls_the_workflow_and_requires_it_in_all_green() -> None:
    text = ci_workflow_text()

    assert "    types: [opened, synchronize, reopened, ready_for_review]" in text
    assert "  skill-evals:\n    uses: ./.github/workflows/skill-evals.yml" in text
    assert "claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}" in text
    skill_evals_job = text.split("  skill-evals:", 1)[1].split("\n  all-green:", 1)[0]
    assert "contents: read" in skill_evals_job
    all_green = text.split("  all-green:", 1)[1]
    assert "      - skill-evals" in all_green


def test_the_gate_runs_before_nix_setup_and_never_skips_the_job() -> None:
    text = workflow_text()

    assert "    if: ${{ github.event_name ==" not in text
    assert "Decide whether to run skill evals" in text
    assert text.index("Decide whether to run skill evals") < text.index("Set up Nix")
    assert "steps.gate.outputs.should_run == 'true'" in text


def test_fork_pull_requests_never_run_the_workflow() -> None:
    text = workflow_text()

    assert "github.event.pull_request.head.repo.full_name != github.repository" in text
    assert "PR_IS_FORK" in text
    assert "Fork pull requests do not receive secrets" in text


def test_draft_pull_requests_never_run_the_workflow() -> None:
    text = workflow_text()

    assert "github.event.pull_request.draft == true" in text
    assert "PR_IS_DRAFT" in text
    assert "Draft pull requests are skipped" in text


def test_push_events_skip_without_checkout_or_nix() -> None:
    text = workflow_text()

    assert "if: ${{ env.EVENT_NAME != 'push' }}" in text
    assert 'EVENT_NAME" != "pull_request"' in text


def test_non_skill_changes_skip_after_a_fast_diff() -> None:
    text = workflow_text()

    assert 'changed="$(git diff --name-only "$BASE_SHA" "$HEAD_SHA")' in text
    assert "if grep -qE '^(agents/skills/|agents/AGENTS\\.md$)' <<<\"$changed\"; then" in text
    assert "No skill or agents/AGENTS.md files changed in this pull request" in text


def test_the_workflow_follows_the_github_actions_conventions() -> None:
    text = workflow_text()

    assert "permissions: {}" in text
    assert "contents: read" in text
    assert "shell: bash" in text
    assert "timeout-minutes:" in text
    assert "cancel-in-progress: true" in text
    for uses in re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, re.MULTILINE):
        assert re.search(r"@[0-9a-f]{40}$", uses), uses


def _expression_outside_run_scripts(stripped: str) -> bool:
    # Allowed outside `run:` scripts: concurrency group, job `if:` conditions, and env assignments.
    prefixes = ("group:", "if:", "||", "&&", "${{ github.event_name")
    return bool(stripped.startswith(prefixes) or re.match(r"^[A-Z][A-Z_]+: ", stripped) or stripped.endswith("}}"))


def test_untrusted_context_is_passed_through_env_never_into_run_scripts() -> None:
    for line in workflow_text().splitlines():
        if "${{" in line:
            assert _expression_outside_run_scripts(line.strip()), line


def test_a_missing_oauth_token_skips_instead_of_failing() -> None:
    text = workflow_text()

    assert "secrets.CLAUDE_CODE_OAUTH_TOKEN != ''" in text
    assert "CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}" in text
    assert "TOKEN_PRESENT" in text
    assert "Skipping skill evals" in text


def test_pr_runs_select_suites_from_the_diff_with_per_kind_effort() -> None:
    text = workflow_text()

    assert "git diff --name-only" in text
    assert "evals.skill_suites" in text
    assert 'evals.skill_suites --base "$BASE_SHA" --head "$HEAD_SHA"' in text
    assert "evals.live_run" in text
    assert "--split train" in text and "--split val" in text
    assert "--concurrency 3" in text
    assert "--retry-failed 1" in text
    assert "--fail-fast" in text
    assert "*_trigger" in text
    assert 'effort="low"' in text
    assert 'effort="medium"' in text
    assert "claude-sonnet-5-5" in text
