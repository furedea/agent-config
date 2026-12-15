"""Track parenthesized subshell groups so definitions stay scoped."""


def is_subshell_open(chunk: str) -> bool:
    """Whether `chunk` is a standalone opening parenthesis for a subshell group."""
    return chunk.strip() == "("


def collect_subshell_group(raw_chunks: list[str], index: int) -> tuple[list[str], str, int]:
    """Collect chunks inside a parenthesized group, returning body, trailing text, and next index."""
    body: list[str] = []
    depth = 1
    while index < len(raw_chunks):
        chunk = raw_chunks[index]
        stripped = chunk.strip()
        if stripped == "(":
            depth += 1
        elif stripped.startswith(")") and not stripped.startswith("))") and depth == 1:
            return body, stripped[1:].strip(), index + 1
        elif stripped.startswith(")") and not stripped.startswith("))"):
            depth -= 1
        body.append(chunk)
        index += 1
    return body, "", index
