"""Evaluate arithmetic expressions over integers."""

from collections.abc import Mapping

from tokens import Token, tokenize


class _Parser:
    def __init__(self, tokens: list[Token], variables: Mapping[str, int]) -> None:
        self._tokens = tokens
        self._variables = variables
        self._index = 0

    def parse(self) -> int:
        value = self._expression()
        if self._index != len(self._tokens):
            raise ValueError(f"unexpected token {self._tokens[self._index].text!r}")
        return value

    def _expression(self) -> int:
        value = self._term()
        while self._peek() in {"+", "-"}:
            operator = self._next()
            right = self._term()
            value = value + right if operator == "+" else value - right
        return value

    def _term(self) -> int:
        value = self._factor()
        while self._peek() in {"*", "//"}:
            operator = self._next()
            right = self._factor()
            value = value * right if operator == "*" else value // right
        return value

    def _factor(self) -> int:
        token = self._current()
        if token.text == "-":
            self._index += 1
            return -self._factor()
        if token.kind == "number":
            self._index += 1
            return int(token.text)
        if token.kind == "name":
            self._index += 1
            return self._variables[token.text]
        if token.kind == "left_paren":
            self._index += 1
            value = self._expression()
            if self._current().kind != "right_paren":
                raise ValueError("unbalanced parentheses")
            self._index += 1
            return value
        raise ValueError(f"expected an operand, found {token.text!r}")

    def _current(self) -> Token:
        if self._index >= len(self._tokens):
            raise ValueError("expected an operand, found the end of the expression")
        return self._tokens[self._index]

    def _peek(self) -> str | None:
        return self._tokens[self._index].text if self._index < len(self._tokens) else None

    def _next(self) -> str:
        text = self._tokens[self._index].text
        self._index += 1
        return text


def evaluate(expression: str, variables: Mapping[str, int] | None = None) -> int:
    """Evaluate an integer arithmetic expression, reading variable names from `variables`."""
    return _Parser(tokenize(expression), variables or {}).parse()
