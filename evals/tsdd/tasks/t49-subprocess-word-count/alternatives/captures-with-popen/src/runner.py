"""Run a command and count the words of its output."""

import subprocess


def word_counts(text: str) -> dict[str, int]:
    """How often each whitespace-separated word occurs in `text`."""
    counts: dict[str, int] = {}
    for word in text.split():
        counts[word] = counts.get(word, 0) + 1
    return counts


def run_word_counts(argv: list[str]) -> dict[str, int]:
    """Run `argv` without a shell and count the words of its standard output."""
    if not argv:
        raise ValueError("no command given")
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True) as process:
        stdout, _ = process.communicate()
        if process.returncode != 0:
            raise RuntimeError(f"exit status {process.returncode}")
    return word_counts(stdout)
