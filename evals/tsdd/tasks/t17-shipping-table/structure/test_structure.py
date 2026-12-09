import ast
import inspect

import shipping

REGIONS = {"domestic", "europe", "asia", "americas"}


def module_tree():
    return ast.parse(inspect.getsource(shipping))


def table_keys(node):
    if isinstance(node, ast.Dict):
        return {key.value for key in node.keys if isinstance(key, ast.Constant)}
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
        return {keyword.arg for keyword in node.keywords}
    return set()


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
    assert any(REGIONS <= table_keys(node) for node in ast.walk(module_tree()))
