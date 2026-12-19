"""The pilot auto-merge policy uses the v1 allow schema."""

import json

from tests.runtime import REPO_ROOT


def test_pilot_policy_uses_the_v1_allow_schema() -> None:
    policy = json.loads((REPO_ROOT / ".github/auto_merge.json").read_text())
    assert policy == {
        "schema": "agent-platform/auto-merge-policy/v1",
        "allow": ["docs", "test", "refactor", "renovate"],
    }
