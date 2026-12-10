"""Read the marker expression a project passes to pytest, so a narrower `-m` keeps it instead of replacing it.

pytest keeps only the last `-m`, so a check that adds its own would run the tests the project's `addopts` excludes.
"""

import configparser
import shlex
import tomllib
from pathlib import Path

MARKER_OPTION = "-m"
ADDOPTS = "addopts"
# The section or table pytest reads in pytest.toml, pytest.ini, tox.ini, and under `tool` in pyproject.toml.
PYTEST_SECTION = "pytest"


def combined(root: Path, selector: str) -> str:
    """The project's marker expression and the selector, both required; the selector alone when there is none."""
    project = configured(root)
    return f"({project}) and ({selector})" if project else selector


def configured(root: Path) -> str:
    """The last `-m` of the addopts in the configuration pytest would read in root, or an empty string."""
    arguments = _addopts(root)
    expression = ""
    for index, argument in enumerate(arguments):
        if argument == MARKER_OPTION and index + 1 < len(arguments):
            expression = arguments[index + 1]
        elif argument.startswith(MARKER_OPTION) and len(argument) > len(MARKER_OPTION):
            expression = argument[len(MARKER_OPTION) :].strip()
    return expression


def _addopts(root: Path) -> list[str]:
    """The addopts of the first configuration pytest would choose, in pytest's own order.

    A pytest.toml or pytest.ini is chosen even without a pytest section; the other files only with one.
    """
    for name in ("pytest.toml", ".pytest.toml"):
        if (root / name).is_file():
            return _toml_addopts(root / name, (PYTEST_SECTION,)) or []
    for name in ("pytest.ini", ".pytest.ini"):
        if (root / name).is_file():
            return _ini_addopts(root / name, PYTEST_SECTION) or []
    for found in (
        _toml_addopts(root / "pyproject.toml", ("tool", PYTEST_SECTION)),
        _ini_addopts(root / "tox.ini", PYTEST_SECTION),
    ):
        if found is not None:
            return found
    return _ini_addopts(root / "setup.cfg", "tool:pytest") or []


def _toml_addopts(path: Path, keys: tuple[str, ...]) -> list[str] | None:
    """The addopts of a TOML file with a pytest table at keys, or None when it has none."""
    try:
        table: object = tomllib.loads(path.read_text())
    except OSError, tomllib.TOMLDecodeError:
        return None
    for key in keys:
        table = table.get(key) if isinstance(table, dict) else None
    if not isinstance(table, dict):
        return None
    options = table.get("ini_options", table)
    value = options.get(ADDOPTS, []) if isinstance(options, dict) else []
    if not isinstance(value, str):
        return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
    try:
        return shlex.split(value)
    except ValueError:
        return []  # pytest would refuse this addopts; no expression to keep


def _ini_addopts(path: Path, section: str) -> list[str] | None:
    """The addopts of an ini file with the pytest section, or None when it has none."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(path.read_text())
        if not parser.has_section(section):
            return None
        return shlex.split(parser.get(section, ADDOPTS, fallback=""))
    except OSError, configparser.Error, ValueError:
        return None
