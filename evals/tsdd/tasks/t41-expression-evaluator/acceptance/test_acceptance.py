import pytest

from evaluator import evaluate


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 3 * 4", 14),
        ("10 - 2 * 3", 4),
        ("(2 + 3) * 4", 20),
        ("10 - 4 - 3", 3),
        ("20 // 3 // 2", 3),
        ("100 // 10 * 2", 20),
        ("-7 // 2", -4),
        ("7 // -2", -4),
        ("-3 + 5", 2),
        ("2 * -3", -6),
        ("2 - -3", 5),
        ("--5", 5),
        ("-(2 + 3) * 2", -10),
        ("((1 + 2) * (3 + 4)) // 5", 4),
    ],
)
def test_precedence_associativity_unary_minus_and_parentheses(expression, expected):
    assert evaluate(expression) == expected


def test_variables_are_read_from_the_mapping():
    variables = {"price": 12, "quantity": 3, "fee": 5}

    assert evaluate("price * quantity + fee", variables) == 41
    assert evaluate("-price + quantity", variables) == -9


def test_a_missing_variable_raises_key_error():
    with pytest.raises(KeyError):
        evaluate("missing + 1", {"present": 1})

    with pytest.raises(KeyError):
        evaluate("missing")


def test_division_by_zero_raises():
    with pytest.raises(ZeroDivisionError):
        evaluate("1 // 0")


@pytest.mark.parametrize(
    "expression",
    ["", "   ", "1 +", "(1 + 2", "1 + 2)", "1 2", "* 3", "()", "1 + * 2", "+5", "price quantity"],
)
def test_malformed_expressions_raise_value_error(expression):
    with pytest.raises(ValueError):
        evaluate(expression, {"price": 1, "quantity": 2})
