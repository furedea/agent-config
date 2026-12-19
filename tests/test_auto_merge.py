"""The pilot auto-merge policy and the skill references that describe its Gateway command."""

import json

from tests.runtime import REPO_ROOT

SKILL = REPO_ROOT / "agents/skills/development-cycle/references"


def test_pilot_policy_uses_the_v1_schema_with_the_pilot_settings() -> None:
    policy = json.loads((REPO_ROOT / ".github/auto-merge.json").read_text())
    assert policy == {
        "schema": "agent-platform/auto-merge-policy/v1",
        "level": "L1",
        "update_branch": True,
        "renovate": {"allow_lockfile_updates": True},
    }


def test_github_gateway_reference_documents_auto_merge_outcomes_and_exit_codes() -> None:
    text = (SKILL / "github_gateway.md").read_text()
    assert "gh-gw pr auto-merge --repo <owner>/<name> --number <n>" in text
    for term in ("--json", "merged", "pending", "blocked", "auto_merge_disabled", "retry_after_seconds"):
        assert term in text


def test_pull_request_reference_limits_auto_merge_and_forbids_bypasses() -> None:
    text = (SKILL / "pull_request.md").read_text()
    assert "gh-gw pr auto-merge --repo <owner>/<name> --number <n>" in text
    for term in (
        ".github/auto-merge.json",
        "runtime configuration",
        "retry_after_seconds",
        "blocked",
        "auto_merge_disabled",
        "pr.merge",
        "pr.enable_auto_merge",
    ):
        assert term in text
