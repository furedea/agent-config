import ast
from pathlib import Path

import invoice

SOURCES = Path(invoice.__file__).parent


def test_the_tax_rounding_is_written_once_in_the_code():
    roundings = [
        node
        for path in sorted(SOURCES.glob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.BinOp)
        and isinstance(node.op, ast.FloorDiv)
        and isinstance(node.right, ast.Constant)
        and node.right.value == 100
    ]
    assert len(roundings) == 1
