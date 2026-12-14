"""The plain assignments on a command line, each with its literal value and what it prefixes.

A declaration, an array or subscript, arithmetic, or a function assigns otherwise than plainly and
makes the whole line unclassifiable here; the caller decides what each plain assignment means.
"""

from dataclasses import dataclass
from pathlib import Path

import shell_words
import shell_wrappers

# Syntax that assigns otherwise than with plain values: a declaration, a loop variable with a
# computed range, arithmetic, or a function, which can stand in for a command of the same name.
ASSIGNING_NODES = frozenset({"DeclClause", "ForClause", "CStyleLoop", "ArithmCmd", "ArithmExp", "FuncDecl"})


@dataclass(frozen=True, slots=True)
class Assignment:
    """One plain assignment on the line: its name, its literal value if the tree proves one, and what it prefixes.

    `value` is None when the shell computes it at run time. `program` is the name the assignment
    exports to: the basename the call runs, looking through wrappers, for a prefix assignment;
    None otherwise.
    """

    name: str
    value: str | None
    prefix: bool
    program: str | None


def plain_assignments(node: dict, data: bytes) -> list[Assignment] | None:
    """The plain assignments a syntax node makes, a for loop's included; None when it assigns otherwise."""
    kind = node.get("Type")
    if kind == "ForClause" and node["Loop"].get("Type") == "WordIter":
        return [Assignment(node["Loop"]["Name"]["Value"], None, False, None)]
    if kind in ASSIGNING_NODES:
        return None
    assigns = (node.get("Assigns") or []) if kind == "CallExpr" else []
    if assigns and any(_is_compound(assign) for assign in assigns):
        return None
    prefix = bool(assigns and node.get("Args"))
    program = _program_name(node.get("Args") or [], data) if prefix else None
    return [Assignment(assign["Name"]["Value"], _literal_value(assign, data), prefix, program) for assign in assigns]


def _literal_value(assign: dict, data: bytes) -> str | None:
    """The value an assignment gives when the tree proves it static, or None when the shell computes it."""
    # An append (`+=`) gives the old value plus this one, so the literal here is not the value gh gets.
    if assign.get("Append"):
        return None
    value = assign.get("Value")
    if value is None:
        return ""
    if not isinstance(value, dict):
        return None
    try:
        decoded, dynamic = shell_words.literal_word(value, data)
    except shell_words.UnsupportedSyntaxError:
        return None
    return None if dynamic else decoded


def _program_name(words: list[dict], data: bytes) -> str | None:
    """The basename a call runs, looking through wrappers; None when a program word is known only at run time."""
    try:
        decoded = [shell_words.literal_word(word, data) for word in words]
    except shell_words.UnsupportedSyntaxError:
        return None
    arguments = tuple(value for value, _ in decoded)
    dynamic = tuple(flag for _, flag in decoded)
    while arguments and not dynamic[0]:
        try:
            index = shell_wrappers.wrapped_index(arguments, dynamic)
        except shell_words.UnsupportedSyntaxError:
            return None
        if index is None:
            return Path(arguments[0]).name
        if index <= 0:
            return None
        arguments, dynamic = arguments[index:], dynamic[index:]
    return None


def _is_compound(assign: dict) -> bool:
    """Whether an assignment sets an array, an element, or a declared name rather than one plain value."""
    return bool(assign.get("Index") or assign.get("Array") or assign.get("Naked"))
