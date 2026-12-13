"""Run a command and return what it prints."""

import subprocess


def run_command(argv: list[str]) -> str:
    """Run `argv` as one command, with no shell, and return its standard output as text."""
    completed = subprocess.run(
        argv, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL
    )
    if completed.returncode != 0:
        raise RuntimeError(f"command failed with exit status {completed.returncode}")
    return completed.stdout
