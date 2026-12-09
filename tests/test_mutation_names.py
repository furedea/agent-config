"""Under mutmut, repository modules run under the names mutmut gives their mutants.

mutmut activates a mutant only in a module named after the file's path from the repository root, while the
hooks import their siblings by bare name; a module loaded under the bare name alone would never run a mutant.
"""

import importlib
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.mutation_names import PathNamedFinder
from tests.runtime import load_script_module

PROBE = "mutation_names_probe"
PACKAGE = "mutation_names_lib"
PATH_NAME = f"agents.hooks.{PACKAGE}.{PROBE}"


@pytest.fixture(autouse=True)
def forget_probe_modules() -> Iterator[None]:
    yield
    loaded = (PROBE, PACKAGE, "agents.hooks.lib.literal_words")
    for name in [name for name in sys.modules if any(part in name for part in loaded)]:
        del sys.modules[name]


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository copy whose hook library package holds a probe module, imported through the finder."""
    library = tmp_path / f"agents/hooks/{PACKAGE}"
    library.mkdir(parents=True)
    (library / "__init__.py").touch()
    (library / f"{PROBE}.py").write_text("def module_name() -> str:\n    return __name__\n")
    monkeypatch.syspath_prepend(str(library.parent))
    monkeypatch.syspath_prepend(str(library))
    monkeypatch.setattr(sys, "meta_path", [PathNamedFinder(tmp_path), *sys.meta_path])
    return tmp_path


@pytest.mark.usefixtures("repository")
def test_bare_import_of_a_hook_sibling_runs_under_its_repository_path_name() -> None:
    module = importlib.import_module(PROBE)

    assert module.module_name() == PATH_NAME
    assert sys.modules[PATH_NAME] is module


@pytest.mark.usefixtures("repository")
def test_repeated_bare_imports_share_one_module() -> None:
    first = importlib.import_module(PROBE)

    assert importlib.import_module(PROBE) is first


@pytest.mark.usefixtures("repository")
def test_package_relative_and_bare_imports_share_one_module() -> None:
    bare = importlib.import_module(PROBE)

    assert importlib.import_module(f"{PACKAGE}.{PROBE}") is bare
    assert getattr(importlib.import_module(PACKAGE), PROBE) is bare


def test_module_outside_the_agent_source_keeps_its_bare_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / f"{PROBE}.py").write_text("NAME = __name__\n")
    monkeypatch.syspath_prepend(str(elsewhere))
    monkeypatch.setattr(sys, "meta_path", [PathNamedFinder(tmp_path), *sys.meta_path])

    assert importlib.import_module(PROBE).NAME == PROBE


def test_script_module_loads_under_its_repository_path_name_under_mutmut(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MUTANT_UNDER_TEST", "")

    module = load_script_module("agents/hooks/lib/literal_words.py", PROBE)

    assert module.__name__ == "agents.hooks.lib.literal_words"
    assert sys.modules[PROBE] is module


def test_script_module_loaded_under_mutmut_leaves_the_shared_module_in_place(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MUTANT_UNDER_TEST", "")
    shared = load_script_module("agents/hooks/lib/literal_words.py", "agents.hooks.lib.literal_words")

    load_script_module("agents/hooks/lib/literal_words.py", PROBE)

    assert sys.modules["agents.hooks.lib.literal_words"] is shared


def test_script_module_keeps_the_given_name_outside_mutmut(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MUTANT_UNDER_TEST", raising=False)

    assert load_script_module("agents/hooks/lib/literal_words.py", PROBE).__name__ == PROBE
