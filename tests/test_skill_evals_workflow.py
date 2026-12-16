"""The skill-evals workflow runs only affected Trigger/Process suites, only with a token, and never on forks."""

import re

from tests.runtime import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github/workflows/skill-evals.yml"


def workflow_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_the_workflow_triggers_on_skill_changes_and_manual_dispatch() -> None:
    text = workflow_text()

    assert "pull_request:" in text
    assert '"agents/skills/**"' in text
    assert '"agents/AGENTS.md"' in text
    assert "ready_for_review" in text
    assert "workflow_dispatch:" in text
    for input_name in ("suite:", "model:", "effort:"):
        assert input_name in text


def test_manual_dispatch_defaults_to_sonnet_at_medium_effort() -> None:
    text = workflow_text()

    assert "default: claude-sonnet-5-5" in text
    assert "default: medium" in text
    for choice in ("claude-sonnet-5-5", "claude-opus-5-5", "low", "high"):
        assert choice in text


def test_fork_pull_requests_never_run_the_workflow() -> None:
    assert "github.event.pull_request.head.repo.full_name == github.repository" in workflow_text()


def test_draft_pull_requests_never_run_the_workflow() -> None:
    assert "!github.event.pull_request.draft" in workflow_text()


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
