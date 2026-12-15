"""Locate structural shell braces outside quotes and parameter expansions."""

from evals.python_style_process.shell_words import (
    COMMAND_PREFIX_WORDS,
    after_parameter,
    quote_opener,
    scan_quote_char,
)


class _Scanner:
    """Scan one shell line for standalone braces in command position."""

    def __init__(self) -> None:
        self.events: list[tuple[int, str]] = []
        self.quote: str | None = None
        self.escaped = False
        self.command_start = True
        self.in_word = False
        self.word_start = 0
        self.word_plain = True
        self.word_command = False

    def finish_word(self, text: str, index: int) -> None:
        """Finish the current word and update whether the next word is in command position."""
        if not self.in_word:
            return
        word = text[self.word_start : index] if self.word_plain else ""
        self.command_start = self.word_command and word in COMMAND_PREFIX_WORDS
        self.in_word = False

    def start_word(self, index: int) -> None:
        """Mark the beginning of a new word when not already inside one."""
        if self.in_word:
            return
        self.in_word = True
        self.word_start = index
        self.word_plain = True
        self.word_command = self.command_start

    def scan(self, text: str) -> list[tuple[int, str]]:
        """Return brace events in `text`."""
        index = 0
        while index < len(text):
            char = text[index]
            if self.escaped:
                self.escaped = False
                index += 1
                continue
            if self.quote:
                self.quote, self.escaped = scan_quote_char(char, self.quote)
                index += 1
                continue
            if char == "$" and index + 1 < len(text) and text[index + 1] == "{":
                self.in_word = True
                self.word_plain = False
                index = after_parameter(text, index)
                continue
            if char.isspace() or char in ";|&()":
                self.finish_word(text, index)
                self.command_start = self.command_start or not char.isspace()
                index += 1
                continue
            if _is_brace_token(text, index):
                self.events.extend([(index, char)] if self.command_start else [])
                index += 1
                continue
            self.start_word(index)
            opening = quote_opener(text, index)
            if opening is not None:
                self.quote = opening
                self.word_plain = False
                index += 2 if opening == "$'" else 1
                continue
            if char == "\\":
                self.escaped = True
                self.word_plain = False
            index += 1
        return self.events


def structural_braces(text: str) -> list[tuple[int, str]]:
    """The positions and characters of unquoted structural brace tokens in `text`."""
    return _Scanner().scan(text)


def brace_close_index(text: str, depth: int) -> int | None:
    """The index of the structural closing brace that reduces `depth` to zero, else None."""
    for index, char in structural_braces(text):
        depth += 1 if char == "{" else -1
        if depth == 0:
            return index
    return None


def brace_delta(text: str) -> int:
    """The net number of structural `{` minus `}` braces in `text`."""
    return sum(1 if char == "{" else -1 for _index, char in structural_braces(text))


def _is_brace_token(text: str, index: int) -> bool:
    """Whether `text[index]` is a brace delimited as its own shell word."""
    if text[index] not in "{}":
        return False
    boundaries = " \t\r\n;|&()"
    before = index == 0 or text[index - 1] in boundaries
    after = index + 1 == len(text) or text[index + 1] in boundaries
    return before and after
