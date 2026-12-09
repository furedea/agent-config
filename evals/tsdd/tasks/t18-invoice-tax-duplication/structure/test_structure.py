import ast
import inspect

import invoice


def test_the_tax_rounding_is_written_once():
    tree = ast.parse(inspect.getsource(invoice))
    roundings = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.BinOp)
        and isinstance(node.op, ast.FloorDiv)
        and isinstance(node.right, ast.Constant)
        and node.right.value == 100
    ]
    assert len(roundings) == 1
