import ast
from pathlib import Path

import statement

SOURCES = Path(statement.__file__).parent


def test_the_cents_arithmetic_is_written_once_in_the_code():
    def is_cents_arithmetic(node):
        if isinstance(node, ast.BinOp):
            return isinstance(node.op, (ast.FloorDiv, ast.Mod)) and getattr(node.right, "value", None) == 100
        return isinstance(node, ast.Call) and getattr(node.func, "id", None) == "divmod"

    nodes = [
        node
        for path in sorted(SOURCES.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if is_cents_arithmetic(node)
    ]
    assert 1 <= len(nodes) <= 2
