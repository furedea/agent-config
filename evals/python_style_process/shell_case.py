"""Track shell case-statement context while stripping pattern prefixes from command chunks."""

import re


def strip_case_pattern(chunk: str, state: tuple[bool, bool]) -> tuple[str, tuple[bool, bool]]:
    """Strip a case pattern prefix while carrying shell case context across chunks."""
    active, expecting_pattern = state
    stripped = chunk.strip()
    if not active:
        return _start_case_pattern(chunk, stripped, state)
    if re.match(r"esac(?:\s|$)", stripped):
        return chunk, (False, False)
    if expecting_pattern:
        close = stripped.find(")")
        if close == -1:
            return chunk, state
        return _case_continuation(stripped[close + 1 :].strip())
    text, closed = _strip_trailing_esac(stripped)
    if closed:
        return text, (False, False)
    return chunk, (True, True) if re.search(r";;|;&", stripped) else state


def _start_case_pattern(chunk: str, stripped: str, state: tuple[bool, bool]) -> tuple[str, tuple[bool, bool]]:
    """Enter case-pattern context when `chunk` starts a case statement."""
    if re.match(r"case(?:\s|$)", stripped) is None:
        return chunk, state
    if re.search(r"\besac\b", stripped) is not None:
        return _one_line_case_remainder(stripped), (False, False)
    return chunk, (True, True)


def _case_continuation(remainder: str) -> tuple[str, tuple[bool, bool]]:
    """Continue case processing after a pattern match line's closing parenthesis."""
    text, closed = _strip_trailing_esac(remainder)
    if closed:
        return text, (False, False)
    return text, (True, re.search(r";;|;&", text) is not None)


def _strip_trailing_esac(text: str) -> tuple[str, bool]:
    """Remove an `esac` keyword and join any command text before and after it."""
    match = re.search(r"\besac\b", text)
    if match is None:
        return text, False
    before = text[: match.start()].strip().rstrip(";& \t")
    after = text[match.end() :].strip()
    if before and after:
        separator = " " if after.startswith((";", "|", "&")) else " ; "
        return before + separator + after, True
    return before or after, True


def _one_line_case_remainder(stripped: str) -> str:
    """The command text after a one-line case pattern, keeping text after its esac."""
    close = stripped.find(")")
    if close == -1:
        return stripped
    return _strip_trailing_esac(stripped[close + 1 :].strip())[0]
