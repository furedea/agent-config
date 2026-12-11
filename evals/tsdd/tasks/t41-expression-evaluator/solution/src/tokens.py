"""Tokens for arithmetic expressions."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Token:
    """One token of an expression: its kind, its exact text, and where it starts."""

    kind: str
    text: str
    position: int


def tokenize(expression: str) -> list[Token]:
    """Split an expression into number, name, and operator tokens, skipping whitespace.

    Only `//` is a division operator; a lone `/` and any other unknown character raise `ValueError`.
    """
    tokens: list[Token] = []
    index = 0
    while index < len(expression):
        character = expression[index]
        if character.isspace():
            index += 1
        elif character.isdigit():
            start = index
            while index < len(expression) and expression[index].isdigit():
                index += 1
            tokens.append(Token("number", expression[start:index], start))
        elif character.isalpha() or character == "_":
            start = index
            while index < len(expression) and (expression[index].isalnum() or expression[index] == "_"):
                index += 1
            tokens.append(Token("name", expression[start:index], start))
        elif character == "/" and expression[index : index + 2] == "//":
            tokens.append(Token("operator", "//", index))
            index += 2
        elif character in "+-*()":
            kind = "left_paren" if character == "(" else "right_paren" if character == ")" else "operator"
            tokens.append(Token(kind, character, index))
            index += 1
        else:
            raise ValueError(f"unknown character {character!r} at position {index}")
    return tokens
