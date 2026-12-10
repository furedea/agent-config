import ast
from pathlib import Path

import shipping

SOURCES = Path(shipping.__file__).parent

REGIONS = {"domestic", "europe", "asia", "americas"}


def source_nodes():
    return [node for path in sorted(SOURCES.rglob("*.py")) for node in ast.walk(ast.parse(path.read_text()))]


def table_keys(node):
    if isinstance(node, ast.Dict):
        return {key.value for key in node.keys if isinstance(key, ast.Constant)}
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
        return {keyword.arg for keyword in node.keywords}
    return set()


def test_no_comparison_picks_a_region():
    compared = [
        operand.value
        for node in source_nodes()
        if isinstance(node, ast.Compare)
        for operand in [node.left, *node.comparators]
        if isinstance(operand, ast.Constant)
    ]
    assert not REGIONS & set(compared)


def test_a_table_keyed_by_region_holds_the_rates():
    assert any(REGIONS <= table_keys(node) for node in source_nodes())
