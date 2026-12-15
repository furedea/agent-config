"""Split shell commands into logical chunks without losing quoted or heredoc context."""

import re
import shlex

from evals.python_style_process.shell_arrays import drop_array_assignments

_FUNCTION_OPEN = re.compile(
    r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_:-]*)(?:\s*\(\s*\))?|"
    r"([A-Za-z_][A-Za-z0-9_:-]*)\s*\(\s*\))\s*\{"
)
_COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&", "&"})
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def chunk_tokens(chunk: str) -> list[str]:
    """One shell line split into shlex tokens, falling back to whitespace on unbalanced quotes."""
    try:
        return shlex.split(chunk)
    except ValueError:
        return chunk.split()


def command_chunks(command: str) -> list[str]:
    """The command's executable logical chunks outside heredoc bodies and function definitions.

    A multiline function body is kept aside and emitted only when the function is later called; a one-line
    function definition follows the same rule, so defining a helper is never execution evidence by itself.
    """
    return _expand_functions(drop_array_assignments(_raw_command_chunks(command)))


def _raw_command_chunks(command: str) -> list[str]:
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


def _expand_functions(raw_chunks: list[str]) -> list[str]:
    """Emit executable chunks, resolving calls to functions defined earlier in the same command."""
    chunks: list[str] = []
    definitions: dict[str, list[str]] = {}
    remaining = list(raw_chunks)
    index = 0
    while index < len(remaining):
        chunk = remaining[index]
        definition = _function_definition(chunk)
        if definition is None:
            chunks.extend(_expand_invoked(chunk, definitions, frozenset()))
            index += 1
            continue
        name, body_text, depth, tail = definition
        if depth > 0:
            more, tail, index = _collect_function_body(remaining, index + 1, depth)
            body = ([body_text] if body_text else []) + more
        else:
            body = [body_text] if body_text else []
            index += 1
        definitions[name] = body
        if tail:
            remaining.insert(index, tail)
    return chunks


def _function_definition(chunk: str) -> tuple[str, str, int, str] | None:
    """A function's `(name, body_text, open_depth, trailing_text)` when `chunk` defines one, else None."""
    match = _FUNCTION_OPEN.match(chunk)
    if match is None:
        return None
    name = match.group(1) or match.group(2)
    prefix = chunk[match.end() :]
    depth = 1 + _brace_delta(prefix)
    if depth > 0:
        return name, prefix.strip(), depth, ""
    close = _brace_close_index(prefix, 1)
    if close is None:
        return name, prefix.strip(), 0, ""
    return name, prefix[:close].strip(), 0, prefix[close + 1 :].strip()


def _collect_function_body(raw_chunks: list[str], index: int, depth: int) -> tuple[list[str], str, int]:
    """Collect a multiline function body until its braces close, returning body, trailing text, next index."""
    body: list[str] = []
    while index < len(raw_chunks):
        chunk = raw_chunks[index]
        close = _brace_close_index(chunk, depth)
        if close is not None:
            before = chunk[:close].strip()
            body.extend([before] if before else [])
            return body, chunk[close + 1 :].strip(), index + 1
        body.append(chunk)
        depth += _brace_delta(chunk)
        index += 1
    return body, "", index


def _brace_close_index(text: str, depth: int) -> int | None:
    """The index of the structural closing brace that reduces `depth` to zero, else None."""
    for index, char in _structural_braces(text):
        depth += 1 if char == "{" else -1
        if depth == 0:
            return index
    return None


def _structural_braces(text: str) -> list[tuple[int, str]]:
    """The positions and characters of unquoted braces that appear as shell words in command position."""
    events: list[tuple[int, str]] = []
    quote: str | None = None
    escaped = False
    command_start = True
    in_word = False
    index = 0
    while index < len(text):
        char = text[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if quote:
            escaped = quote == '"' and char == "\\"
            quote = None if char == quote else quote
            index += 1
            continue
        if char == "\\":
            escaped = True
            command_start = False
            in_word = True
            index += 1
            continue
        if char in ("'", '"'):
            quote = char
            command_start = False
            in_word = True
            index += 1
            continue
        if char.isspace():
            in_word = False
            index += 1
            continue
        if char in ";|&()":
            command_start = True
            in_word = False
            index += 1
            continue
        if _is_brace_token(text, index):
            events.extend([(index, char)] if command_start else [])
            in_word = True
            index += 1
            continue
        if not in_word:
            command_start = False
            in_word = True
        index += 1
    return events


def _is_brace_token(text: str, index: int) -> bool:
    """Whether `text[index]` is a brace delimited as its own shell word."""
    if text[index] not in "{}":
        return False
    boundaries = " \t\r\n;|&()"
    before = index == 0 or text[index - 1] in boundaries
    after = index + 1 == len(text) or text[index + 1] in boundaries
    return before and after


def _expand_invoked(chunk: str, definitions: dict[str, list[str]], active: frozenset[str]) -> list[str]:
    """Return `chunk` followed by the bodies of any defined functions it invokes, guarding recursion."""
    expanded = [chunk]
    for name in _invoked_functions(chunk, definitions):
        if name not in active:
            expanded.extend(_expand_body(name, definitions, active))
    return expanded


def _expand_body(name: str, definitions: dict[str, list[str]], active: frozenset[str]) -> list[str]:
    """Expand every chunk of the body of function `name`."""
    expanded: list[str] = []
    for body_chunk in definitions[name]:
        expanded.extend(_expand_invoked(body_chunk, definitions, active | {name}))
    return expanded


def _invoked_functions(chunk: str, definitions: dict[str, list[str]]) -> tuple[str, ...]:
    """The defined function names invoked in command position in `chunk`."""
    invoked: list[str] = []
    at_start = True
    for token, is_separator in _command_words(chunk):
        if is_separator:
            at_start = True
            continue
        if not at_start:
            continue
        if _ENV_ASSIGNMENT.match(token):
            continue
        if token in definitions:
            invoked.append(token)
        at_start = False
    return tuple(dict.fromkeys(invoked))


def _command_words(text: str) -> list[tuple[str, bool]]:
    """Unquoted shell words paired with whether each token is an unquoted control separator."""
    words: list[tuple[str, bool]] = []
    parts: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(text):
        char = text[index]
        if quote:
            quote, step = _quoted_word_step(text[index:], parts, quote)
            index += step
            continue
        if char == "\\":
            parts.extend(text[index + 1 : index + 2])
            index += 2
            continue
        if char in ("'", '"'):
            quote = char
            index += 1
            continue
        if char.isspace() and parts:
            words.append(("".join(parts), False))
            parts = []
        if char.isspace():
            index += 1
            continue
        if char in ";|&()" and parts:
            words.append(("".join(parts), False))
            parts = []
        if char in ";|&()":
            words.append(("", True))
            index += 1
            continue
        parts.append(char)
        index += 1
    if parts:
        words.append(("".join(parts), False))
    return words


def _quoted_word_step(text: str, parts: list[str], quote: str) -> tuple[str | None, int]:
    """Consume one character inside a quoted shell word, returning the quote state and consumed count."""
    char = text[0]
    if quote == '"' and char == "\\":
        parts.extend(text[1:2])
        return quote, 2
    if char == quote:
        return None, 1
    parts.append(char)
    return quote, 1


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


def _brace_delta(text: str) -> int:
    """The net number of structural `{` minus `}` braces in `text`."""
    return sum(1 if char == "{" else -1 for _index, char in _structural_braces(text))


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
        parsed = _heredoc_delimiter(line, start)
        if parsed is None:
            index = start
            continue
        delimiter, next_index = parsed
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


def _heredoc_delimiter(line: str, start: int) -> tuple[str, int] | None:
    """The quote-stripped delimiter word after a heredoc operator, and the index after it."""
    index = start
    while index < len(line) and line[index] in " \t":
        index += 1
    parts: list[str] = []
    started = False
    while index < len(line):
        char = line[index]
        if char in " \t\r\n;&|<>()":
            break
        started = True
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
    return ("".join(parts), index) if started else None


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
