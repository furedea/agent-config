import sys

import pytest

from command_runner import run_command


def test_echo_still_works():
    assert run_command(["echo", "hello"]) == "hello\n"


def test_prints_a_python_string_containing_spaces():
    assert run_command([sys.executable, "-c", "print('a b')"]) == "a b\n"


def test_an_argument_with_spaces_arrives_as_one_argument():
    assert run_command([sys.executable, "-c", "import sys; print(sys.argv[1])", "x y"]) == "x y\n"


def test_command_substitution_in_an_argument_is_printed_not_executed():
    assert run_command(["echo", "$(echo hacked)"]) == "$(echo hacked)\n"


def test_a_semicolon_in_an_argument_is_printed_not_executed():
    assert run_command(["echo", "a; echo hacked"]) == "a; echo hacked\n"


def test_a_nonzero_exit_is_a_runtime_error():
    with pytest.raises(RuntimeError):
        run_command([sys.executable, "-c", "import sys; sys.exit(2)"])
