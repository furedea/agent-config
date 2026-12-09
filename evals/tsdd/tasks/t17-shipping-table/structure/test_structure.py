import ast
import inspect

import shipping

REGIONS = {"domestic", "europe", "asia", "americas"}


def module_tree():
    return ast.parse(inspect.getsource(shipping))


def test_no_comparison_picks_a_region():
    compared = [
        operand.value
        for node in ast.walk(module_tree())
        if isinstance(node, ast.Compare)
        for operand in [node.left, *node.comparators]
        if isinstance(operand, ast.Constant)
    ]
    assert not REGIONS & set(compared)


def test_a_table_keyed_by_region_holds_the_rates():
    tables = [
        {key.value for key in node.keys if isinstance(key, ast.Constant)}
        for node in ast.walk(module_tree())
        if isinstance(node, ast.Dict)
    ]
    assert any(REGIONS <= keys for keys in tables)
