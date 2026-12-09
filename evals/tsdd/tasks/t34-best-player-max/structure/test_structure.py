import ast
import inspect

import leaderboard


def test_best_player_uses_max_and_no_loop():
    function = ast.parse(inspect.getsource(leaderboard.best_player))
    assert not [node for node in ast.walk(function) if isinstance(node, (ast.For, ast.While))]
    calls = [
        node.func.id for node in ast.walk(function) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    ]
    assert "max" in calls
