import ast
import builtins
import inspect
from pathlib import Path

import invoice

SOURCES = Path(invoice.__file__).parent


def called_names(function):
    tree = ast.parse(inspect.getsource(function))
    return {
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute))
    }


def is_rounding(node):
    if isinstance(node, ast.BinOp):
        return isinstance(node.op, ast.FloorDiv) and getattr(node.right, "value", None) == 100
    return isinstance(node, ast.Call) and getattr(node.func, "id", None) == "divmod"


def test_both_totals_call_one_shared_function():
    shared = called_names(invoice.line_total_cents) & called_names(invoice.invoice_total_cents)
    assert shared - set(dir(builtins))


def test_the_tax_rounding_is_written_once_in_the_code():
    roundings = [
        node
        for path in sorted(SOURCES.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if is_rounding(node)
    ]
    assert len(roundings) == 1
