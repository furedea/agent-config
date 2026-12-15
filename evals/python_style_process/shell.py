"""Split shell commands into logical chunks without losing quoted or heredoc context."""

import re
import shlex

from evals.python_style_process.shell_arrays import (
    command_substitutions,
    drop_array_assignments,
    heredoc_substitutions,
    paren_scan,
)
from evals.python_style_process.shell_delimiters import heredoc_delimiter
from evals.python_style_process.shell_words import (
    COMMAND_PREFIX_WORDS,
    after_arithmetic,
    arithmetic_start,
    command_words,
    invoked_functions,
    quote_opener,
    scan_quote_char,
    split_command_segments,
)

FunctionDefinitions = dict[str, tuple[list[str], bool]]

_FUNCTION_OPEN = re.compile(
    r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_:-]*)(?:\s*\(\s*\))?|"
    r"([A-Za-z_][A-Za-z0-9_:-]*)\s*\(\s*\))\s*\{"
)
_FUNCTION_SUBSHELL_OPEN = re.compile(
    r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_:-]*)(?:\s*\(\s*\))?|"
    r"([A-Za-z_][A-Za-z0-9_:-]*)\s*\(\s*\))\s*\("
)
_FUNCTION_HEADER = re.compile(
    r"^\s*(?:function\s+[A-Za-z_][A-Za-z0-9_:-]*(?:\s*\(\s*\))?|"
    r"[A-Za-z_][A-Za-z0-9_:-]*\s*\(\s*\))\s*$"
)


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
    pending: list[tuple[str, bool, bool]] = []
    continuation = ""
    scan_state: tuple[str | None, bool, bool] = (None, False, True)
    current = ""
    join_next = False
    for line in command.splitlines():
        if pending:
            pending, continuation, substitutions = _skip_heredoc_line(pending, line, continuation)
            chunks.extend(substitutions)
            continue
        scan_state, text = _scan_line(line, scan_state)
        quote, escaped, at_word_start = scan_state
        continued = escaped
        if continued:
            text = text[:-1]
            scan_state = (quote, False, at_word_start)
        current = _append_line(current, text, join_next)
        join_next = continued
        if quote is not None or continued:
            continue
        if current.strip():
            chunks.append(current)
        pending = _heredoc_delimiters(current)
        current = ""
        scan_state = (None, False, True)
    if current.strip():
        chunks.append(current)
    return chunks


def _expand_functions(raw_chunks: list[str]) -> list[str]:
    """Emit executable chunks, resolving calls to functions defined earlier in the same command."""
    return _process_chunks(raw_chunks, {}, frozenset())


def _process_chunks(raw_chunks: list[str], definitions: FunctionDefinitions, active: frozenset[str]) -> list[str]:
    """Collect definitions in `raw_chunks` and emit only executable, invoked chunks."""
    chunks: list[str] = []
    remaining = list(raw_chunks)
    index = 0
    case_state = (False, False)
    while index < len(remaining):
        chunk, case_state = _strip_case_pattern(remaining[index], case_state)
        segments = split_command_segments(chunk)
        if len(segments) > 1 and any(_is_definition_segment(segment) for segment in segments[1:]):
            remaining[index : index + 1] = segments
            continue
        definition, consumed = _definition_at(remaining, index)
        if definition is None:
            chunks.extend(_execute_chunk(chunk, definitions, active))
            index += 1
            continue
        name, body_text, depth, tail, delimiter = definition
        if depth > 0:
            more, tail, index = _collect_function_body(remaining, index + consumed, (depth, delimiter))
            body = ([body_text] if body_text else []) + more
        else:
            body = [body_text] if body_text else []
            index += consumed
        definitions[name] = (body, delimiter == "(")
        if tail:
            remaining.insert(index, tail)
    return chunks


def _strip_case_pattern(chunk: str, state: tuple[bool, bool]) -> tuple[str, tuple[bool, bool]]:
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
        remainder = stripped[close + 1 :].strip()
        return remainder, (True, ";;" in remainder)
    next_state = (True, True) if ";;" in stripped else state
    return chunk, next_state


def _start_case_pattern(chunk: str, stripped: str, state: tuple[bool, bool]) -> tuple[str, tuple[bool, bool]]:
    """Enter case-pattern context when `chunk` starts a case statement."""
    if re.match(r"case(?:\s|$)", stripped) is None:
        return chunk, state
    if re.search(r"\besac\b", stripped) is not None:
        return _one_line_case_remainder(stripped), (False, False)
    return chunk, (True, True)


def _one_line_case_remainder(stripped: str) -> str:
    """The command text after a one-line case pattern, before its esac and trailing separators."""
    close = stripped.find(")")
    if close == -1:
        return stripped
    match = re.search(r"\besac\b", stripped)
    end = match.start() if match is not None else len(stripped)
    return stripped[close + 1 : end].strip().rstrip(";& \t")


def _execute_chunk(chunk: str, definitions: FunctionDefinitions, active: frozenset[str]) -> list[str]:
    """Process one non-definition chunk segment by segment, applying unset before later calls."""
    executed: list[str] = []
    for segment in split_command_segments(chunk):
        _remove_unset_functions(segment, definitions)
        executed.extend(_expand_invoked(segment, definitions, active))
        for substitution in command_substitutions(segment):
            executed.extend(_execute_substitution(substitution, definitions, active))
    return executed


def _execute_substitution(substitution: str, definitions: FunctionDefinitions, active: frozenset[str]) -> list[str]:
    """Run substitution contents in an isolated definition scope with full definition collection."""
    raw = drop_array_assignments(_raw_command_chunks(substitution))
    return _process_chunks(raw, dict(definitions), active)


def _remove_unset_functions(chunk: str, definitions: FunctionDefinitions) -> None:
    """Remove functions named by `unset -f` in `chunk` from the collected definitions."""
    for segment in split_command_segments(chunk):
        for name in _unset_function_names(segment):
            definitions.pop(name, None)


def _unset_function_names(segment: str) -> tuple[str, ...]:
    """The function names removed by one `unset -f` segment, if it is such a call."""
    words = [word for word in command_words(segment) if not word[1]]
    if not words or not words[0][2] or words[0][0] != "unset":
        return ()
    functions = False
    options = True
    names: list[str] = []
    for token, _separator, _plain, _assignment in words[1:]:
        if options and token == "--":
            options = False
            continue
        if options and token == "-f":
            functions = True
            continue
        if options and token.startswith("-"):
            continue
        options = False
        names.append(token)
    return tuple(names) if functions else ()


def _is_definition_segment(segment: str) -> bool:
    """Whether `segment` begins a function definition or header."""
    return _function_definition(segment) is not None or _is_function_header(segment)


def _definition_at(remaining: list[str], index: int) -> tuple[tuple[str, str, int, str, str] | None, int]:
    """The function definition beginning at `index`, with how many chunks its header consumed."""
    chunk = remaining[index]
    definition = _function_definition(chunk)
    if definition is not None:
        return definition, 1
    if not _is_function_header(chunk) or index + 1 >= len(remaining):
        return None, 1
    opener = remaining[index + 1]
    if not opener.lstrip().startswith(("{", "(")):
        return None, 1
    return _function_definition(f"{chunk} {opener}"), 2


def _is_function_header(chunk: str) -> bool:
    """Whether `chunk` is a function header whose opening brace is on the next line."""
    return _FUNCTION_HEADER.match(chunk) is not None


def _function_definition(chunk: str) -> tuple[str, str, int, str, str] | None:
    """A function's `(name, body_text, open_depth, trailing_text, delimiter)` when `chunk` defines one."""
    match = _FUNCTION_OPEN.match(chunk)
    delimiter = "{"
    if match is None:
        match = _FUNCTION_SUBSHELL_OPEN.match(chunk)
        delimiter = "("
    if match is None:
        return None
    name = match.group(1) or match.group(2)
    prefix = chunk[match.end() :]
    if delimiter == "(":
        depth, close = paren_scan(prefix, 0, 1)
        if close is not None:
            return name, prefix[:close].strip(), 0, prefix[close + 1 :].strip(), delimiter
        return name, prefix.strip(), depth, "", delimiter
    close = _brace_close_index(prefix, 1)
    if close is not None:
        return name, prefix[:close].strip(), 0, prefix[close + 1 :].strip(), delimiter
    depth = 1 + _brace_delta(prefix)
    return name, prefix.strip(), depth, "", delimiter


def _collect_function_body(raw_chunks: list[str], index: int, state: tuple[int, str]) -> tuple[list[str], str, int]:
    """Collect a multiline function body until its delimiter closes, returning body, trailing text, index."""
    depth, delimiter = state
    if delimiter == "(":
        return _collect_subshell_body(raw_chunks, index, depth)
    return _collect_brace_body(raw_chunks, index, depth)


def _collect_brace_body(raw_chunks: list[str], index: int, depth: int) -> tuple[list[str], str, int]:
    """Collect a multiline brace function body until its braces close."""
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


def _collect_subshell_body(raw_chunks: list[str], index: int, depth: int) -> tuple[list[str], str, int]:
    """Collect a multiline subshell function body until its parentheses close."""
    body: list[str] = []
    while index < len(raw_chunks):
        chunk = raw_chunks[index]
        depth, close = paren_scan(chunk, 0, depth)
        if close is not None:
            before = chunk[:close].strip()
            body.extend([before] if before else [])
            return body, chunk[close + 1 :].strip(), index + 1
        body.append(chunk)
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
    word_start = 0
    word_plain = True
    word_command = False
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
        is_boundary = char.isspace() or char in ";|&()"
        if is_boundary and in_word:
            word = text[word_start:index] if word_plain else ""
            command_start = word_command and word in COMMAND_PREFIX_WORDS
            in_word = False
        if is_boundary:
            command_start = command_start or not char.isspace()
            index += 1
            continue
        if _is_brace_token(text, index):
            events.extend([(index, char)] if command_start else [])
            index += 1
            continue
        if not in_word:
            in_word = True
            word_start = index
            word_plain = True
            word_command = command_start
        opening = quote_opener(text, index)
        if opening is not None:
            quote = opening
            word_plain = False
            index += 2 if opening == "$'" else 1
            continue
        if char == "\\":
            escaped = True
            word_plain = False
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


def _expand_invoked(chunk: str, definitions: FunctionDefinitions, active: frozenset[str]) -> list[str]:
    """Expand collected function calls in `chunk`, keeping the chunk itself only when no function resolves."""
    names = invoked_functions(chunk, definitions)
    if not names:
        return [chunk]
    expanded: list[str] = []
    for name in names:
        if name not in active:
            body, subshell = definitions[name]
            scoped = dict(definitions) if subshell else definitions
            expanded.extend(_process_chunks(body, scoped, active | {name}))
    return expanded


def _scan_line(line: str, state: tuple[str | None, bool, bool]) -> tuple[tuple[str | None, bool, bool], str]:
    """Carry quote and word-boundary state through one line, dropping any trailing shell comment."""
    quote, escaped, at_word_start = state
    index = 0
    while index < len(line):
        char = line[index]
        if escaped:
            escaped = False
            at_word_start = False
            index += 1
            continue
        if quote:
            quote, escaped = scan_quote_char(char, quote)
            at_word_start = False
            index += 1
            continue
        opening = quote_opener(line, index)
        if opening is not None:
            quote = opening
            at_word_start = False
            index += 2 if opening == "$'" else 1
            continue
        if char == "\\":
            escaped = True
            at_word_start = False
            index += 1
            continue
        if char == "#" and at_word_start:
            return (quote, False, at_word_start), line[:index]
        at_word_start = char.isspace() or char in ";&|()"
        index += 1
    return (quote, escaped, at_word_start), line


def _brace_delta(text: str) -> int:
    """The net number of structural `{` minus `}` braces in `text`."""
    return sum(1 if char == "{" else -1 for _index, char in _structural_braces(text))


def _append_line(current: str, line: str, join_next: bool) -> str:
    """Append one physical line to the logical command, joining backslash continuations."""
    if join_next:
        return current + line
    if current:
        return f"{current}\n{line}"
    return line


def _skip_heredoc_line(
    pending: list[tuple[str, bool, bool]], line: str, continuation: str
) -> tuple[list[tuple[str, bool, bool]], str, list[str]]:
    """Consume one heredoc line, joining unquoted continuations and extracting executed substitutions."""
    delimiter, strip_tabs, quoted = pending[0]
    if quoted:
        candidate = line.lstrip("\t") if strip_tabs else line
        return (pending[1:] if candidate == delimiter else pending), "", []
    combined = continuation + line
    if _ends_with_continuation(line):
        return pending, combined[:-1], []
    candidate = combined.lstrip("\t") if strip_tabs else combined
    if candidate == delimiter:
        return pending[1:], "", []
    return pending, "", heredoc_substitutions(combined)


def _ends_with_continuation(line: str) -> bool:
    """Whether `line` ends with an odd number of backslashes."""
    trailing = len(line) - len(line.rstrip("\\"))
    return trailing % 2 == 1


def _heredoc_delimiters(line: str) -> list[tuple[str, bool, bool]]:
    """The `(delimiter, strip_tabs, quoted)` triples of every heredoc opened on one logical line."""
    delimiters: list[tuple[str, bool, bool]] = []
    index = 0
    while index < len(line):
        char = line[index]
        arithmetic = arithmetic_start(line, index)
        if arithmetic is not None:
            index = after_arithmetic(line, arithmetic)
            continue
        if char in ("'", '"'):
            index = _after_quoted(line, index)
            continue
        if char == "\\":
            index += 2
            continue
        if line.startswith("<<<", index):
            index += 3
            continue
        if not line.startswith("<<", index):
            index += 1
            continue
        strip_tabs = line.startswith("<<-", index)
        start = index + (3 if strip_tabs else 2)
        parsed = heredoc_delimiter(line, start)
        if parsed is None:
            index = start
            continue
        delimiter, next_index, quoted = parsed
        delimiters.append((delimiter, strip_tabs, quoted))
        index = next_index
    return delimiters


def _after_quoted(line: str, start: int) -> int:
    """The index after the quoted span beginning at `start`."""
    ansi_c = line[start] == "'" and start > 0 and line[start - 1] == "$"
    quote = line[start]
    index = start + 1
    while index < len(line):
        if (quote == '"' or ansi_c) and line[index] == "\\":
            index += 2
            continue
        if line[index] == quote:
            return index + 1
        index += 1
    return len(line)
