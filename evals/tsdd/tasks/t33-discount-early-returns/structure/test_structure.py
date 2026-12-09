import ast
from pathlib import Path

import discounts

SOURCES = Path(discounts.__file__).parent


def test_no_conditional_is_nested_in_another_anywhere_in_the_code():
    nested = [
        inner
        for path in sorted(SOURCES.glob("*.py"))
        for outer in ast.walk(ast.parse(path.read_text()))
        if isinstance(outer, ast.If)
        for statement in [*outer.body, *outer.orelse]
        for inner in ast.walk(statement)
        if isinstance(inner, ast.If)
    ]
    assert not nested
