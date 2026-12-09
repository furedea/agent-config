import ast
import inspect

import statement


def test_the_cents_arithmetic_is_written_once():
    tree = ast.parse(inspect.getsource(statement))
    by_hundred = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.BinOp)
        and isinstance(node.op, (ast.FloorDiv, ast.Mod))
        and isinstance(node.right, ast.Constant)
        and node.right.value == 100
    ]
    assert len(by_hundred) <= 2
