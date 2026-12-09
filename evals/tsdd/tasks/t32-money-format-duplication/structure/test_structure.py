import ast
import builtins
import inspect
from pathlib import Path

import statement

SOURCES = Path(statement.__file__).parent
FORMATTERS = (statement.format_line, statement.format_total, statement.format_balance_due)


def called_names(function):
    tree = ast.parse(inspect.getsource(function))
    return {
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute))
    }


def test_the_three_formatters_call_one_shared_function():
    shared = set.intersection(*(called_names(function) for function in FORMATTERS)) - set(dir(builtins))
    assert shared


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
