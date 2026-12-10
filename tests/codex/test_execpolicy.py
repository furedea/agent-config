"""Check generated rules with Codex's real policy evaluator without executing commands."""

import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
from tests.runtime import CliRunner

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def codex_policy(agent_harness: CliRunner, tmp_path_factory: pytest.TempPathFactory) -> tuple[str, Path]:
    requested = os.environ.get("CODEX_BIN", "codex")
    executable = shutil.which(requested)
    supported = (
        executable is not None
        and subprocess.run(
            [executable, "execpolicy", "check", "--help"], capture_output=True, timeout=10, check=False
        ).returncode
        == 0
    )
    if not supported:
        reason = f"Codex execpolicy check is not available: {requested}"
        if os.environ.get("REQUIRE_CODEX_EXECPOLICY") == "1":
            pytest.fail(reason)
        pytest.skip(reason)
    assert executable is not None
    path = tmp_path_factory.mktemp("codex-policy") / "default.rules"
    agent_harness("generate-codex-rules", "--output", str(path))
    return executable, path


# test_generated_rules compares every prefix of the generated rules with the source through its own reading of the
# file; these commands check that Codex's evaluator reads the file the same way, for each decision and for the forms
# the file's syntax has to carry: quoted and hyphenated words, a longer prefix that is stricter, and a shell script.
@pytest.mark.parametrize(
    ("decision", "command"),
    [
        ("allow", "uv run --frozen pytest tests/test_main.py"),
        ("allow", 'git commit -m "feat(test): allow double quotes"'),
        ("allow", "gh-gw git push --repo furedea/agent-config --branch feat/example"),
        ("allow", "rm scratch.txt"),
        ("allow", "cd src"),
        ("prompt", "uv run --with httpx python script.py"),
        ("prompt", "nix flake update nixpkgs"),
        ("prompt", "gh pr merge 42 --squash"),
        ("prompt", "kill 1234"),
        ("forbidden", "rm -rf /tmp/example"),
        ("forbidden", "gh stack submit --auto"),
        ("forbidden", 'bash -lc "git add path/to/file && rm -rf /tmp/example"'),
    ],
)
def test_generated_policy_decides_without_running_the_command(
    codex_policy: tuple[str, Path], decision: str, command: str
) -> None:
    executable, rules = codex_policy
    result = subprocess.run(
        [executable, "execpolicy", "check", "--rules", str(rules), "--", *shlex.split(command)],
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["decision"] == decision
