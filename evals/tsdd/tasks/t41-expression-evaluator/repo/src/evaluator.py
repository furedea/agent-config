"""Evaluate arithmetic expressions over integers."""

from collections.abc import Mapping

from tokens import tokenize


def evaluate(expression: str, variables: Mapping[str, int] | None = None) -> int:
    """Evaluate an integer arithmetic expression; currently only a single integer literal is supported."""
    tokens = tokenize(expression)
    if len(tokens) == 1 and tokens[0].kind == "number":
        return int(tokens[0].text)
    raise ValueError("only a single integer literal is supported")
