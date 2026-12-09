"""Dotted version numbers."""


def parse_version(text: str) -> tuple[int, ...]:
    """The numeric components of a version such as "1.10.2"."""
    return tuple(int(part) for part in text.split("."))


def compare_versions(left: str, right: str) -> int:
    """-1, 0, or 1 as version `left` is older than, equal to, or newer than `right`."""
    a, b = parse_version(left), parse_version(right)
    width = max(len(a), len(b))
    a, b = a + (0,) * (width - len(a)), b + (0,) * (width - len(b))
    a, b = ".".join(map(str, a)), ".".join(map(str, b))
    return (a > b) - (a < b)
