"""Shared process, disposable-project, and agent-harness fixtures for repository tests."""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.host_marker import reject_misplaced_host_tests
from tests.mutation_names import PathNamedFinder, is_mutmut_run
from tests.pure_test_guard import PureContract, PureTestGuard, imply_stateful
from tests.runtime import REPO_ROOT, CliRunner, StubWriter

if is_mutmut_run():
    sys.meta_path.insert(0, PathNamedFinder(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "agents/hooks/lib"))
import hook_chain

# CPU time of a pure test's body; mutmut's instrumentation slows every call past any budget the suite keeps.
PURE_TEST_BUDGET_SECONDS = math.inf if is_mutmut_run() else 0.5
# Fixtures that start a process for the test that uses them; a test using one must be marked stateful.
STATEFUL_FIXTURES = frozenset({"agent_harness", "checkout_of", "git_project", "run_cli"})
# Markers that already declare a process or this machine's state; their tests are stateful without saying so again.
STATEFUL_MARKERS = ("integration", "host", "needs_jev_lint")


def pytest_configure(config: pytest.Config) -> None:
    """Hold every test without the `stateful` marker to the pure contract."""
    roots = (Path(tempfile.gettempdir()), *([Path(config.option.basetemp)] if config.option.basetemp else []))
    contract = PureContract(PURE_TEST_BUDGET_SECONDS, roots, STATEFUL_FIXTURES)
    config.pluginmanager.register(PureTestGuard(contract), "pure_test_guard")


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Skip tests that need a Nix-built command without it; REQUIRE_<NAME>=1 (CI) makes its absence a failure."""
    require_command(item, "needs_jev_lint", "jev-lint", "REQUIRE_JEV_LINT")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark tests stateful before `-m` deselects by marker, and keep host tests in tests/host."""
    imply_stateful(items, STATEFUL_MARKERS)
    reject_misplaced_host_tests(items, REPO_ROOT / "tests/host")


def require_command(item: pytest.Item, marker: str, command: str, requirement: str) -> None:
    if item.get_closest_marker(marker) is None or shutil.which(command) is not None:
        return
    reason = f"{command} is provided by `nix build .#{command}`"
    if os.environ.get(requirement) == "1":
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture
def executable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> StubWriter:
    """Install explicit process-boundary fakes on an isolated PATH."""
    directory = tmp_path / "bin"
    directory.mkdir(exist_ok=True)
    monkeypatch.setenv("PATH", str(directory) + os.pathsep + os.environ["PATH"])

    def write(name: str, source: str) -> Path:
        path = directory / name
        path.write_text(f"#!{sys.executable} -I\n" + textwrap.dedent(source))
        path.chmod(0o700)
        return path

    return write


@pytest.fixture
def git_project(isolated_project: Path) -> Path:
    """Create a disposable repository with a predictable branch and local identity."""
    for arguments in (
        ["init", "--quiet", "-b", "main"],
        ["config", "user.email", "test@example.invalid"],
        ["config", "user.name", "Test"],
        ["config", "commit.gpgsign", "false"],
        ["config", "core.fsmonitor", "false"],
        ["commit", "--quiet", "--allow-empty", "-m", "test fixture"],
    ):
        subprocess.run(["git", *arguments], cwd=isolated_project, check=True, capture_output=True)
    return isolated_project


@pytest.fixture
def isolated_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep working files, state writes, and agent policy discovery inside the test's project."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for name in ("CLAUDE_PROJECT_DIR", "AGENT_PROJECT_DIR"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setenv("AGENT_COMMAND_PERMISSIONS", str(REPO_ROOT / "agents/command_permissions.json"))
    monkeypatch.setenv("AGENT_TRUSTED_OWNERS", str(REPO_ROOT / "agents/hooks/rules/trusted_owners.json"))
    monkeypatch.setenv("AGENT_GH_POLICY", str(REPO_ROOT / "agents/hooks/rules/gh_policy.json"))
    for kind in ("ALLOWED", "FORBIDDEN"):
        monkeypatch.setenv(
            f"AGENT_{kind}_COMMAND_RULES", str(REPO_ROOT / f"agents/hooks/rules/{kind.lower()}_commands.json")
        )
    return tmp_path


@pytest.fixture
def run_cli(isolated_project: Path) -> CliRunner:
    """Exercise the real isolated Python entry point, never an implicit shell."""

    def run(
        script: str,
        *arguments: str,
        payload: dict | str = "",
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", "-B", str(REPO_ROOT / script), *arguments],
            input=json.dumps(payload) if isinstance(payload, dict) else payload,
            cwd=cwd or isolated_project,
            env=os.environ | (env or {}),
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )

    return run


@pytest.fixture
def run_in_process(isolated_project: Path, monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    """Run a hook entry point in the test process, as the single PreToolUse dispatcher runs it.

    It answers like `run_cli` without starting an interpreter, so exhaustive judgement tests stay fast; the
    process contract itself (shebang, isolated interpreter, inherited environment) stays with `run_cli` tests.
    """

    def run(
        script: str,
        *arguments: str,
        payload: dict | str = "",
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        argv = [str(REPO_ROOT / script), *arguments]
        with monkeypatch.context() as scope:
            for name, value in (env or {}).items():
                scope.setenv(name, value)
            scope.chdir(cwd or isolated_project)
            outcome = hook_chain.run_hook(argv, json.dumps(payload) if isinstance(payload, dict) else payload, 30)
        return subprocess.CompletedProcess(argv, outcome.status, outcome.stdout, outcome.stderr)

    return run


@pytest.fixture(scope="session")
def agent_harness() -> CliRunner:
    """Render the repository's provider configuration with the real harness CLI."""
    executable = shutil.which(os.environ.get("AGENT_HARNESS_BIN", "agent-harness"))
    if executable is None:
        pytest.fail("agent-harness is required for provider integration tests")

    def run(*arguments: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [executable, "--profile", "minimal", *arguments, "--source", str(REPO_ROOT / "agents")],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        return result

    return run


TRUSTED_OWNER = "trusted-owner"


@pytest.fixture
def checkout_of(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """Make a directory a git checkout whose origin belongs to an owner; only TRUSTED_OWNER is trusted."""
    owners = tmp_path / "trusted_owners.json"
    owners.write_text(json.dumps({"owners": [TRUSTED_OWNER], "exclude_forks": False}))
    monkeypatch.setenv("AGENT_TRUSTED_OWNERS", str(owners))

    def checkout(directory: Path, owner: str = TRUSTED_OWNER) -> Path:
        subprocess.run(["git", "init", "--quiet", str(directory)], check=True)
        origin = f"https://github.com/{owner}/work.git"
        subprocess.run(["git", "-C", str(directory), "remote", "add", "origin", origin], check=True)
        return directory

    return checkout
