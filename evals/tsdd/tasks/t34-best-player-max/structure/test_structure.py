import ast
from pathlib import Path

import leaderboard

SOURCES = Path(leaderboard.__file__).parent


def source_nodes():
    return [node for path in sorted(SOURCES.rglob("*.py")) for node in ast.walk(ast.parse(path.read_text()))]


def test_no_loop_is_left_in_the_code():
    assert not [node for node in source_nodes() if isinstance(node, (ast.For, ast.While))]


def test_the_best_entry_is_chosen_with_max():
    calls = [node.func.id for node in source_nodes() if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
    assert "max" in calls
