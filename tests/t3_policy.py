"""The T3 Code tool classification in agents/t3_tools.json, shared by the source and the host tests."""

import json

from tests.runtime import REPO_ROOT

POLICY = json.loads((REPO_ROOT / "agents/t3_tools.json").read_text())
DENIED = "denied"
ALLOWED = "allowed"


def grouped(decision: str) -> list[str]:
    return [tool for tools in POLICY[decision].values() for tool in tools]


def classified_tools() -> list[str]:
    return grouped(DENIED) + grouped(ALLOWED)
