import sys

import pytest

from command_runner import run_command

pytestmark = pytest.mark.stateful


def test_echoes_a_word():
    assert run_command(["echo", "hello"]) == "hello\n"


def test_prints_the_python_version():
    assert run_command([sys.executable, "--version"]).startswith("Python ")
