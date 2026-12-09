"""Load repository modules under the names mutmut gives their mutants.

mutmut names a mutant after its file's path from the repository root (`agents.hooks.lib.shell_words`) and runs
it only in a module of that name, but the hooks put their own directories on `sys.path` and import their
siblings by bare or package-relative name (`import shell_words`, `from lib import formatter_policy`). Under
mutmut, such a module is loaded under its path name and registered under every name it is imported by, so all
importers share the one module whose mutants mutmut can switch on. Hooks run as subprocesses import without
this finder, so mutmut cannot see what only those runs exercise.
"""

import os
import sys
from collections.abc import Sequence
from importlib.machinery import ModuleSpec, PathFinder, SourceFileLoader
from pathlib import Path
from types import ModuleType
from typing import override

# mutmut sets this variable in the process that runs the tests, before pytest imports any conftest.
MUTMUT_VARIABLE = "MUTANT_UNDER_TEST"
PACKAGE_MODULE = "__init__"
AGENT_SOURCE = "agents"
SOURCE_SUFFIX = ".py"


def is_mutmut_run() -> bool:
    return MUTMUT_VARIABLE in os.environ


def path_name(path: Path, root: Path) -> str:
    """The module name mutmut derives from a source file's path under the repository root."""
    parts = path.relative_to(root).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == PACKAGE_MODULE else parts)


class PathNamedFinder:
    """Find a module of the agent source imported under another name, and load it under its path name."""

    __slots__ = ("_root", "_source")

    def __init__(self, root: Path) -> None:
        self._source = root / AGENT_SOURCE
        self._root = root

    def find_spec(
        self, fullname: str, path: Sequence[str] | None = None, target: ModuleType | None = None
    ) -> ModuleSpec | None:
        """Leave modules outside the agent source, and those already imported by path name, to the default finders."""
        found = PathFinder.find_spec(fullname, path, target)
        origin = Path(found.origin) if found is not None and found.origin is not None else None
        if origin is None or origin.suffix != SOURCE_SUFFIX or not origin.is_relative_to(self._source):
            return None
        name = path_name(origin, self._root)
        if name == fullname:
            return None
        spec = ModuleSpec(name, _AliasedLoader(name, str(origin), alias=fullname), origin=str(origin))
        spec.has_location = True
        if origin.stem == PACKAGE_MODULE:
            spec.submodule_search_locations = [str(origin.parent)]
        return spec


class _AliasedLoader(SourceFileLoader):
    """Register the module under the name it was imported by, reusing it when its path name is already loaded."""

    def __init__(self, fullname: str, path: str, *, alias: str) -> None:
        super().__init__(fullname, path)
        self._alias = alias
        self._loaded = sys.modules.get(fullname)

    @override
    def create_module(self, spec: ModuleSpec) -> ModuleType | None:
        return self._loaded

    @override
    def exec_module(self, module: ModuleType) -> None:
        sys.modules[self._alias] = module
        if module is not self._loaded:
            super().exec_module(module)
