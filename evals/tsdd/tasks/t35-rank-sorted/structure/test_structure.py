import ast
import inspect

import ranking


def test_rank_sorts_without_a_loop():
    function = ast.parse(inspect.getsource(ranking.rank))
    assert not [node for node in ast.walk(function) if isinstance(node, (ast.For, ast.While))]
