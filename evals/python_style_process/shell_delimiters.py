"""Decode heredoc delimiter words, including Bash quote removal and ANSI-C escapes."""


def heredoc_delimiter(line: str, start: int) -> tuple[str, int, bool] | None:
    """The quote-stripped delimiter, index after it, and whether any quoting appeared."""
    index = start
    while index < len(line) and line[index] in " \t":
        index += 1
    parts: list[str] = []
    started = False
    quoted = False
    while index < len(line):
        char = line[index]
        if char in " \t\r\n;&|<>()":
            break
        started = True
        if char == "$" and index + 1 < len(line) and line[index + 1] == "'":
            part, index = _ansi_c_part(line, index + 2)
            parts.append(part)
            quoted = True
            continue
        if char == "$" and index + 1 < len(line) and line[index + 1] == '"':
            part, index = _double_quoted_part(line, index + 2)
            parts.append(part)
            quoted = True
            continue
        if char == "'":
            end = line.find("'", index + 1)
            end = len(line) if end == -1 else end
            parts.append(line[index + 1 : end])
            index = end + 1
            quoted = True
            continue
        if char == '"':
            part, index = _double_quoted_part(line, index + 1)
            parts.append(part)
            quoted = True
            continue
        if char == "\\" and index + 1 < len(line):
            parts.append(line[index + 1])
            index += 2
            quoted = True
            continue
        parts.append(char)
        index += 1
    return ("".join(parts), index, quoted) if started else None


def _double_quoted_part(line: str, start: int) -> tuple[str, int]:
    """The unescaped text of a delimiter's double-quoted part and the index after its close."""
    parts: list[str] = []
    index = start
    while index < len(line):
        if line[index] == '"':
            return "".join(parts), index + 1
        if line[index] == "\\" and index + 1 < len(line) and line[index + 1] in '$`"\\':
            parts.append(line[index + 1])
            index += 2
            continue
        parts.append(line[index])
        index += 1
    return "".join(parts), index


_ANSI_SIMPLE = {
    "a": "\a",
    "b": "\b",
    "e": "\x1b",
    "E": "\x1b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
    "\\": "\\",
    "'": "'",
    '"': '"',
    "?": "?",
}
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _ansi_c_part(line: str, start: int) -> tuple[str, int]:
    """Decode one Bash ANSI-C quoted string starting after `$'`, returning text and the next index."""
    parts: list[str] = []
    index = start
    while index < len(line):
        char = line[index]
        if char == "'":
            return "".join(parts), index + 1
        if char != "\\":
            parts.append(char)
            index += 1
            continue
        index += 1
        if index >= len(line):
            parts.append("\\")
            break
        decoded, index = _ansi_escape(line, index)
        parts.append(decoded)
    return "".join(parts), index


def _ansi_escape(line: str, index: int) -> tuple[str, int]:
    """Decode one ANSI-C escape whose first character is at `index`."""
    char = line[index]
    if char in _ANSI_SIMPLE:
        return _ANSI_SIMPLE[char], index + 1
    if char == "x":
        value, end = _hex_escape(line, index + 1, 2)
        return (value if value is not None else "\\x"), end
    if char in "01234567":
        return _octal_escape(line, index)
    if char in ("u", "U"):
        value, end = _hex_escape(line, index + 1, 4 if char == "u" else 8)
        return (value if value is not None else "\\" + char), end
    if char == "c" and index + 1 < len(line):
        return chr(ord(line[index + 1].upper()) & 0x1F), index + 2
    return "\\" + char, index + 1


def _hex_escape(line: str, start: int, limit: int) -> tuple[str | None, int]:
    """Decode up to `limit` hex digits from `start`, returning None when none are present."""
    end = start
    while end < len(line) and end - start < limit and line[end] in _HEX_DIGITS:
        end += 1
    if end == start:
        return None, start
    digits = line[start:end]
    value = int(digits, 16)
    if value > 0x10FFFF:
        prefix = line[start - 1] if start > 0 else "U"
        return "\\" + prefix + digits, end
    return chr(value), end


def _octal_escape(line: str, start: int) -> tuple[str, int]:
    """Decode up to three octal digits from `start`."""
    end = start
    while end < len(line) and end - start < 3 and line[end] in "01234567":
        end += 1
    return chr(int(line[start:end], 8)), end
