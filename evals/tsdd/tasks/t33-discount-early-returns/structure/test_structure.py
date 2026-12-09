import ast
import inspect

import discounts


def test_no_conditional_is_nested_in_another():
    function = ast.parse(inspect.getsource(discounts.discount_percent))
    nested = [
        inner
        for outer in ast.walk(function)
        if isinstance(outer, ast.If)
        for statement in [*outer.body, *outer.orelse]
        for inner in ast.walk(statement)
        if isinstance(inner, ast.If)
    ]
    assert not nested
