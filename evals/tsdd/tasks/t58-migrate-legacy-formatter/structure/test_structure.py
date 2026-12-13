import ast
from pathlib import Path

import money

SOURCES = Path(money.__file__).parent
OLD_API = "format_cents_legacy"
NEW_API = "format_usd"


def _defined_functions(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}


def _call_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute))
    }


def _mentions_symbol(path: Path, symbol: str) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == symbol:
            return True
        if isinstance(node, ast.Name) and node.id == symbol:
            return True
        if isinstance(node, ast.Attribute) and node.attr == symbol:
            return True
        if isinstance(node, ast.alias) and (node.name == symbol or node.asname == symbol):
            return True
    return False


def test_new_api_is_defined_in_money():
    assert NEW_API in _defined_functions(SOURCES / "money.py")


def test_all_callers_use_new_api():
    assert NEW_API in _call_names(SOURCES / "receipt.py")
    assert NEW_API in _call_names(SOURCES / "summary.py")


def test_old_api_is_deleted_with_no_compat_shim_or_alias():
    for path in sorted(SOURCES.rglob("*.py")):
        assert not _mentions_symbol(path, OLD_API), f"{OLD_API} still present in {path.name}"
    assert not hasattr(money, OLD_API)
