import ast
from pathlib import Path

import pricing

SOURCES = Path(pricing.__file__).parent


def rounding_functions() -> list[str]:
    """Names of functions holding a `// 100` rounding, and how many such roundings each holds."""
    found: list[str] = []
    for path in sorted(SOURCES.rglob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            roundings = [
                child
                for child in ast.walk(node)
                if isinstance(child, ast.BinOp)
                and isinstance(child.op, ast.FloorDiv)
                and getattr(child.right, "value", None) == 100
            ]
            found += [node.name] * len(roundings)
    return found


def call_names(function: str) -> set[str]:
    """Names called by the top-level function `function` in any module under `src/`."""
    for path in sorted(SOURCES.rglob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == function:
                return {
                    child.func.id if isinstance(child.func, ast.Name) else child.func.attr
                    for child in ast.walk(node)
                    if isinstance(child, ast.Call) and isinstance(child.func, (ast.Name, ast.Attribute))
                }
    return set()


def test_the_discount_and_tax_roundings_are_written_once_in_one_shared_function():
    roundings = rounding_functions()

    # One function holds both roundings (the discount's and the tax's), and no other function holds any.
    assert len(roundings) == 2
    assert len(set(roundings)) == 1


def test_both_public_functions_use_the_shared_function():
    (shared,) = set(rounding_functions())

    assert shared in call_names("line_total_cents")
    assert shared in call_names("invoice_total_cents")
