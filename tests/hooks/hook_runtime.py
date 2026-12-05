"""Run the verification hook's native entry points the way the single PreToolUse dispatcher does, in process."""

import json
import sys
from pathlib import Path

from tests.runtime import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
import hook_chain

hook = REPO_ROOT / "agents/hooks/verification_session.py"


def run(repository: Path, command: str, session: str = "session") -> dict:
    payload = {"cwd": str(repository), "session_id": session, "tool_name": "Bash", "tool_input": {"command": command}}
    return json.loads(hook_chain.run_hook([str(hook), "codex", "pre-tool-use"], json.dumps(payload), 10).stdout)


def decision(output: dict) -> str:
    return output.get("hookSpecificOutput", {}).get("permissionDecision", "allow")


def after(repository: Path, command: str, response: object, session: str = "session") -> None:
    payload = {
        "cwd": str(repository),
        "session_id": session,
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": response,
    }
    outcome = hook_chain.run_hook([str(hook), "codex", "post-tool-use"], json.dumps(payload), 10)
    assert outcome.status == 0, outcome.stderr
