"""Split shell commands into logical chunks without losing quoted or heredoc context."""

import shlex


def chunk_tokens(chunk: str) -> list[str]:
    """One shell line split into shlex tokens, falling back to whitespace on unbalanced quotes."""
    try:
        return shlex.split(chunk)
    except ValueError:
        return chunk.split()


def command_chunks(command: str) -> list[str]:
    """The command's logical lines outside heredoc bodies, splitting only on unquoted newlines."""
    chunks: list[str] = []
    pending: list[tuple[str, bool]] = []
    quote: str | None = None
    escaped = False
    current = ""
    join_next = False
    for line in command.splitlines():
        if pending:
            pending = _skip_heredoc_line(pending, line)
            continue
        quote, escaped, text = _scan_line(line, quote, escaped)
        continued = escaped
        if continued:
            escaped = False
            text = text[:-1]
        current = _append_line(current, text, join_next)
        join_next = continued
        if quote is not None or continued:
            continue
        if current.strip():
            chunks.append(current)
        pending = _heredoc_delimiters(current)
        current = ""
    if current.strip():
        chunks.append(current)
    return chunks


def _scan_line(line: str, quote: str | None, escaped: bool) -> tuple[str | None, bool, str]:
    """Carry shell quote state through one line and drop any shell comment at its end."""
    previous = ""
    for index, char in enumerate(line):
        if escaped:
            escaped = False
            previous = char
            continue
        if quote == "'":
            quote = None if char == "'" else quote
            previous = char
            continue
        if quote == '"':
            escaped = char == "\\"
            quote = None if char == '"' else quote
            previous = char
            continue
        if char == "\\":
            escaped = True
        elif char in ("'", '"'):
            quote = char
        elif _starts_comment(char, previous):
            return quote, False, line[:index]
        previous = char
    return quote, escaped, line


def _starts_comment(char: str, previous: str) -> bool:
    """Whether `char` begins a shell comment after `previous`."""
    return char == "#" and (not previous or previous in " \t;&|(")


def _append_line(current: str, line: str, join_next: bool) -> str:
    """Append one physical line to the logical command, joining backslash continuations."""
    if join_next:
        return current + line
    if current:
        return f"{current}\n{line}"
    return line


def _skip_heredoc_line(pending: list[tuple[str, bool]], line: str) -> list[tuple[str, bool]]:
    """Drop the finished heredoc from `pending`, or keep it while its body continues."""
    delimiter, strip_tabs = pending[0]
    candidate = line.lstrip("\t") if strip_tabs else line
    return pending[1:] if candidate == delimiter else pending


def _heredoc_delimiters(line: str) -> list[tuple[str, bool]]:
    """The `(delimiter, strip_tabs)` pairs of every unquoted heredoc opened on one logical line."""
    delimiters: list[tuple[str, bool]] = []
    index = 0
    while index < len(line):
        char = line[index]
        arithmetic = _arithmetic_start(line, index)
        if arithmetic is not None:
            index = _after_arithmetic(line, arithmetic)
            continue
        if char in ("'", '"'):
            index = _after_quoted(line, index)
            continue
        if char == "\\":
            index += 2
            continue
        if char == "#" and _starts_comment(char, line[index - 1] if index else ""):
            break
        if line.startswith("<<<", index):
            index += 3
            continue
        if not line.startswith("<<", index):
            index += 1
            continue
        strip_tabs = line.startswith("<<-", index)
        start = index + (3 if strip_tabs else 2)
        delimiter, next_index = _heredoc_delimiter(line, start)
        if not delimiter:
            index = start
            continue
        delimiters.append((delimiter, strip_tabs))
        index = next_index
    return delimiters


def _arithmetic_start(line: str, index: int) -> int | None:
    """The index after an arithmetic expansion opener at `index`, or None when there is none."""
    if line.startswith("$((", index):
        return index + 3
    if line.startswith("((", index):
        return index + 2
    return None


def _after_arithmetic(line: str, start: int) -> int:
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


def _after_quoted(line: str, start: int) -> int:
    """The index after the quoted span beginning at `start`."""
    quote = line[start]
    index = start + 1
    while index < len(line):
        if quote == '"' and line[index] == "\\":
            index += 2
            continue
        if line[index] == quote:
            return index + 1
        index += 1
    return len(line)


def _heredoc_delimiter(line: str, start: int) -> tuple[str, int]:
    """The quote-stripped delimiter word after a heredoc operator, and the index after it."""
    index = start
    while index < len(line) and line[index] in " \t":
        index += 1
    parts: list[str] = []
    while index < len(line):
        char = line[index]
        if char in " \t\r\n;&|<>()":
            break
        if char == "'":
            end = line.find("'", index + 1)
            end = len(line) if end == -1 else end
            parts.append(line[index + 1 : end])
            index = end + 1
            continue
        if char == '"':
            part, index = _double_quoted_part(line, index + 1)
            parts.append(part)
            continue
        if char == "\\" and index + 1 < len(line):
            parts.append(line[index + 1])
            index += 2
            continue
        parts.append(char)
        index += 1
    return "".join(parts), index


def _double_quoted_part(line: str, start: int) -> tuple[str, int]:
    """The unescaped text of a delimiter's double-quoted part and the index after its close."""
    parts: list[str] = []
    index = start
    while index < len(line):
        if line[index] == '"':
            return "".join(parts), index + 1
        if line[index] == "\\" and index + 1 < len(line):
            parts.append(line[index + 1])
            index += 2
            continue
        parts.append(line[index])
        index += 1
    return "".join(parts), index
