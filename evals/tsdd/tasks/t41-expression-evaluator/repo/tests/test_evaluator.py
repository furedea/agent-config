import pytest

from evaluator import evaluate
from tokens import tokenize


def test_tokenize_splits_numbers_names_and_operators():
    tokens = tokenize("12 + value*3")

    assert [(token.kind, token.text) for token in tokens] == [
        ("number", "12"),
        ("operator", "+"),
        ("name", "value"),
        ("operator", "*"),
        ("number", "3"),
    ]


@pytest.mark.parametrize("expression", ["1 / 2", "1 $ 2"])
def test_tokenize_rejects_unknown_characters(expression):
    with pytest.raises(ValueError):
        tokenize(expression)


@pytest.mark.parametrize("expression", ["42", " 7 "])
def test_evaluate_a_single_integer_literal(expression):
    assert evaluate(expression) == int(expression)
