import ast
from pathlib import Path

import ranking

SOURCES = Path(ranking.__file__).parent


def source_nodes():
    return [node for path in sorted(SOURCES.rglob("*.py")) for node in ast.walk(ast.parse(path.read_text()))]


def test_no_loop_is_left_in_the_code():
    assert not [node for node in source_nodes() if isinstance(node, (ast.For, ast.While))]


def test_the_players_are_ordered_with_sorted_or_sort():
    calls = {
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in source_nodes()
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute))
    }
    assert calls & {"sorted", "sort"}
