"""Tokenize shell words, quote state, and command separators for Python evidence grading."""

import re
from collections.abc import Mapping

COMMAND_PREFIX_WORDS = frozenset({"if", "then", "elif", "else", "while", "until", "do", "time", "!", "coproc"})
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def quote_opener(text: str, index: int) -> str | None:
    """The quote state opened at `index` (`$'` for ANSI-C), or None."""
    if text[index] == "$" and index + 1 < len(text) and text[index + 1] == "'":
        return "$'"
    if text[index] in ("'", '"'):
        return text[index]
    return None


def scan_quote_char(char: str, quote: str) -> tuple[str | None, bool]:
    """Update quote and escape state for `char` inside an open quoted span."""
    if quote == "$'":
        return (None if char == "'" else quote), char == "\\"
    if quote == "'":
        return (None if char == "'" else quote), False
    return (None if char == '"' else quote), char == "\\"


def arithmetic_start(line: str, index: int) -> int | None:
    """The index after an arithmetic expansion opener at `index`, or None when there is none."""
    if line.startswith("$((", index):
        return index + 3
    if line.startswith("((", index):
        return index + 2
    return None


def after_arithmetic(line: str, start: int) -> int:
    """The index after the arithmetic expression beginning just after `((` or `$((`."""
    depth = 0
    index = start
    while index < len(line):
        char = line[index]
        if char == "(":
            depth += 1
        elif char == ")" and depth == 0 and line.startswith("))", index):
            return index + 2
        elif char == ")":
            depth = max(0, depth - 1)
        index += 1
    return len(line)


def invoked_functions(chunk: str, definitions: Mapping[str, object]) -> tuple[str, ...]:
    """The defined function names invoked in command position in `chunk`."""
    invoked: list[str] = []
    at_start = True
    for token, is_separator, plain, assignment in command_words(chunk):
        if is_separator:
            at_start = True
            continue
        if not at_start:
            continue
        if assignment:
            continue
        if plain and (token in COMMAND_PREFIX_WORDS or token in ("{", "}")):
            continue
        if token in definitions:
            invoked.append(token)
        at_start = False
    return tuple(dict.fromkeys(invoked))


def _skip_expansion(text: str, index: int) -> tuple[int, bool]:
    """Skip an arithmetic or command expansion at `index`, returning its end and whether one was found."""
    arithmetic = arithmetic_start(text, index)
    if arithmetic is not None:
        return after_arithmetic(text, arithmetic), True
    if is_substitution_start(text, index):
        _inner, end = substitution_inner(text, index + 2)
        return end, True
    return index, False


class _WordState:
    """Mutable accumulator for one shell word being scanned."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.started = False
        self.plain = False
        self.quote: str | None = None
        self.prefix_length = 0
        self.unquoted_prefix = True

    def add_escaped(self, char: str) -> None:
        """Append an escaped character, marking the word as non-plain."""
        self.parts.append(char)
        self.started = True
        self.plain = False
        self.unquoted_prefix = False

    def open_quote(self, quote: str) -> None:
        """Start a quoted span inside the current word."""
        self.quote = quote
        self.started = True
        self.plain = False
        self.unquoted_prefix = False

    def append(self, char: str) -> None:
        """Append one unquoted character to the current word."""
        self.plain = self.plain or not self.started
        self.started = True
        self.parts.append(char)
        self.prefix_length += int(self.unquoted_prefix)

    def flush(self) -> tuple[str, bool, bool, bool]:
        """Finish the current word, reset the accumulator, and return its token record."""
        word = "".join(self.parts)
        entry = (word, False, self.plain, _plain_assignment(word, self.prefix_length))
        self.parts = []
        self.started = False
        self.plain = False
        self.prefix_length = 0
        self.unquoted_prefix = True
        return entry


def command_words(text: str) -> list[tuple[str, bool, bool, bool]]:
    """Shell words with separator, plain, and plain-assignment flags."""
    words: list[tuple[str, bool, bool, bool]] = []
    state = _WordState()
    index = 0
    while index < len(text):
        char = text[index]
        if state.quote:
            state.quote, step = _quoted_word_step(text[index:], state.parts, state.quote)
            index += step
            continue
        next_index, expanded = _skip_expansion(text, index)
        if expanded:
            index = next_index
            state.add_escaped("\x00")
            continue
        if char == "\\":
            state.add_escaped(text[index + 1 : index + 2])
            index += 2
            continue
        opening = quote_opener(text, index)
        if opening is not None:
            state.open_quote(opening)
            index += 2 if opening == "$'" else 1
            continue
        is_boundary = char.isspace() or char in ";|&()"
        if is_boundary and state.started:
            words.append(state.flush())
        if char.isspace():
            index += 1
            continue
        if char in ";|&()":
            words.append(("", True, False, False))
            index += 1
            continue
        state.append(char)
        index += 1
    if state.started:
        words.append(state.flush())
    return words


def _plain_assignment(text: str, prefix_length: int) -> bool:
    """Whether the assignment name and `=` were unquoted, regardless of how the value was quoted."""
    match = _ENV_ASSIGNMENT.match(text)
    return match is not None and match.end() <= prefix_length


def _quoted_word_step(text: str, parts: list[str], quote: str) -> tuple[str | None, int]:
    """Consume one character inside a quoted shell word, returning the quote state and consumed count."""
    char = text[0]
    closing = "'" if quote == "$'" else quote
    if quote in ('"', "$'") and char == "\\":
        parts.extend(text[1:2])
        return quote, 2
    if char == closing:
        return None, 1
    parts.append(char)
    return quote, 1


def is_substitution_start(text: str, index: int) -> bool:
    """Whether `$(` at `index` begins a command substitution rather than arithmetic `$((`."""
    return (
        index + 1 < len(text) and text[index] == "$" and text[index + 1] == "(" and not text.startswith("$((", index)
    )


def substitution_inner(text: str, start: int) -> tuple[str, int]:
    """The command text inside one `$(` substitution beginning body at `start`, and the next index."""
    parts: list[str] = []
    quote: str | None = None
    escaped = False
    depth = 1
    index = start
    while index < len(text):
        char = text[index]
        if escaped:
            parts.append(char)
            escaped = False
            index += 1
            continue
        if quote in ("'", "$'"):
            quote, escaped = scan_quote_char(char, quote)
            parts.append(char)
            index += 1
            continue
        if quote == '"':
            escaped = char == "\\"
            quote = None if char == '"' else quote
            parts.append(char)
            index += 1
            continue
        opening = quote_opener(text, index)
        if opening is not None:
            quote = opening
            step = 2 if opening == "$'" else 1
            parts.append(text[index : index + step])
            index += step
            continue
        if char == "(":
            depth += 1
        elif char == ")" and depth == 1:
            return "".join(parts), index + 1
        elif char == ")":
            depth -= 1
        parts.append(char)
        index += 1
    return "".join(parts), index


def _after_parameter(text: str, start: int) -> int:
    """The index after the `${...}` parameter expansion beginning at `start`."""
    depth = 0
    quote: str | None = None
    escaped = False
    index = start
    while index < len(text):
        char = text[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if quote:
            quote, escaped = scan_quote_char(char, quote)
            index += 1
            continue
        opening = quote_opener(text, index)
        if opening is not None:
            quote = opening
            index += 2 if opening == "$'" else 1
            continue
        if char == "\\":
            escaped = True
            index += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}" and depth == 1:
            return index + 1
        elif char == "}":
            depth -= 1
        index += 1
    return len(text)


def split_leading_redirection(text: str) -> tuple[str, str]:
    """Split a leading redirection prefix from commands after a shell control separator."""
    quote: str | None = None
    escaped = False
    index = 0
    while index < len(text):
        char = text[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if quote:
            quote, escaped = scan_quote_char(char, quote)
            index += 1
            continue
        if char == "$" and index + 1 < len(text) and text[index + 1] == "{":
            index = _after_parameter(text, index)
            continue
        next_index, expanded = _skip_expansion(text, index)
        if expanded:
            index = next_index
            continue
        opening = quote_opener(text, index)
        if opening is not None:
            quote = opening
            index += 2 if opening == "$'" else 1
            continue
        if char == "\\":
            escaped = True
            index += 1
            continue
        redirect_ampersand = char == "&" and (
            (index > 0 and text[index - 1] in "><") or (index + 1 < len(text) and text[index + 1] == ">")
        )
        if char in ";|&" and not redirect_ampersand:
            return text[:index].strip(), text[index:].strip()
        index += 1
    return text.strip(), ""


def split_command_segments(text: str) -> list[str]:
    """Split `text` at unquoted shell control separators, trimming each segment."""
    segments: list[str] = []
    start = 0
    quote: str | None = None
    escaped = False
    index = 0
    while index < len(text):
        char = text[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if quote:
            quote, escaped = scan_quote_char(char, quote)
            index += 1
            continue
        if char == "$" and index + 1 < len(text) and text[index + 1] == "{":
            index = _after_parameter(text, index)
            continue
        arithmetic = arithmetic_start(text, index)
        if arithmetic is not None:
            index = after_arithmetic(text, arithmetic)
            continue
        opening = quote_opener(text, index)
        if opening is not None:
            quote = opening
            index += 2 if opening == "$'" else 1
            continue
        if char == "\\":
            escaped = True
            index += 1
            continue
        redirect_ampersand = char == "&" and (
            (index > 0 and text[index - 1] in "><") or (index + 1 < len(text) and text[index + 1] == ">")
        )
        if char in ";|&" and not redirect_ampersand:
            segment = text[start:index].strip()
            segments.extend([segment] if segment else [])
            index += 1
            start = index
            continue
        index += 1
    segment = text[start:].strip()
    if segment:
        segments.append(segment)
    return segments
