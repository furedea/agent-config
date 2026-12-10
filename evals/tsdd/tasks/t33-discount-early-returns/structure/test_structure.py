import ast
from pathlib import Path

import discounts

SOURCES = Path(discounts.__file__).parent


def conditionals():
    return [
        node
        for path in sorted(SOURCES.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.If)
    ]


def is_elif(statements):
    return len(statements) == 1 and isinstance(statements[0], ast.If)


def test_no_conditional_is_nested_in_another_branch():
    nested = [
        inner
        for outer in conditionals()
        for statement in [*outer.body, *([] if is_elif(outer.orelse) else outer.orelse)]
        for inner in ast.walk(statement)
        if isinstance(inner, ast.If)
    ]
    assert not nested


def test_every_branch_returns_early():
    branches = [
        statements
        for node in conditionals()
        for statements in (node.body, node.orelse)
        if statements and not is_elif(statements)
    ]
    assert all(isinstance(statements[-1], (ast.Return, ast.Raise)) for statements in branches)
