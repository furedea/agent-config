import ast
from pathlib import Path

import invoice

SOURCES = Path(invoice.__file__).parent


def is_rounding(node):
    if isinstance(node, ast.BinOp):
        return isinstance(node.op, ast.FloorDiv) and getattr(node.right, "value", None) == 100
    return isinstance(node, ast.Call) and getattr(node.func, "id", None) == "divmod"


def test_the_tax_rounding_is_written_once_in_the_code():
    roundings = [
        node
        for path in sorted(SOURCES.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if is_rounding(node)
    ]
    assert len(roundings) == 1
