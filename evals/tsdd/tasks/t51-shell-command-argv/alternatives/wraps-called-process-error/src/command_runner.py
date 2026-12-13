"""Run a command and return what it prints."""

import subprocess


def run_command(argv: list[str]) -> str:
    """Run `argv` as one command, with no shell, and return its standard output as text."""
    try:
        completed = subprocess.run(
            argv, capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL
        )
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"command exited {error.returncode}") from error
    return completed.stdout
