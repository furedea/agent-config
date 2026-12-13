"""Run a command and return what it prints."""

import subprocess


def run_command(argv: list[str]) -> str:
    """Run `argv` through a shell and return its standard output."""
    completed = subprocess.run(" ".join(argv), shell=True, capture_output=True, text=True)
    return completed.stdout
