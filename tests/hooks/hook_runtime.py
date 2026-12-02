"""Run the verification hook's native entry points the way a provider does."""

import json
import subprocess
import sys
from pathlib import Path

from tests.runtime import REPO_ROOT

hook = REPO_ROOT / "agents/hooks/verification_session.py"


def run(repository: Path, command: str, session: str = "session") -> dict:
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(hook), "codex", "pre-tool-use"],
        input=json.dumps(
            {"cwd": str(repository), "session_id": session, "tool_name": "Bash", "tool_input": {"command": command}}
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    return json.loads(result.stdout)


def decision(output: dict) -> str:
    return output.get("hookSpecificOutput", {}).get("permissionDecision", "allow")


def after(repository: Path, command: str, response: object, session: str = "session") -> None:
    subprocess.run(
        [sys.executable, "-I", "-B", str(hook), "codex", "post-tool-use"],
        input=json.dumps(
            {
                "cwd": str(repository),
                "session_id": session,
                "tool_name": "Bash",
                "tool_input": {"command": command},
                "tool_response": response,
            }
        ),
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
