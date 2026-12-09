"""Shared entry-point loading and process-boundary types for repository tests."""

import subprocess
import sys
from collections.abc import Callable
from importlib import util
from pathlib import Path
from types import ModuleType

from tests.mutation_names import is_mutmut_run, path_name

REPO_ROOT = Path(__file__).resolve().parents[1]
CliRunner = Callable[..., subprocess.CompletedProcess[str]]
StubWriter = Callable[[str, str], Path]


def real_git() -> str:
    """Resolve Git before installing a PATH wrapper that delegates to it."""
    result = subprocess.run(["git", "--exec-path"], check=True, capture_output=True, text=True, timeout=10)
    # /usr/bin/git on macOS redispatches through PATH; git-core/git is the actual binary.
    executable = (Path(result.stdout.strip()) / "git").resolve()
    assert executable.is_file()
    return str(executable)


def load_script_module(relative_path: str, module_name: str) -> ModuleType:
    """Load a trusted repository module for direct behavior tests, registered as `module_name`.

    Under mutmut the module runs under its path name, as `tests.mutation_names` explains, but is still registered
    only as `module_name`: a test that loads its own instance must not replace the one the hooks import.
    """
    path = REPO_ROOT / relative_path
    name = path_name(path, REPO_ROOT) if is_mutmut_run() else module_name
    spec = util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module from {relative_path}")
    module = util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module
