import sys

import pytest

from runner import run_word_counts


def _python(code: str, *arguments: str) -> list[str]:
    return [sys.executable, "-c", code, *arguments]


def test_counts_the_words_of_the_standard_output():
    assert run_word_counts(_python("print('a b a')")) == {"a": 2, "b": 1}


def test_an_argument_with_spaces_arrives_as_one_argument():
    assert run_word_counts(_python("import sys; print(sys.argv[1])", "a b")) == {"a": 1, "b": 1}


def test_empty_output_counts_no_words():
    assert run_word_counts(_python("pass")) == {}


def test_a_nonzero_exit_is_a_runtime_error():
    with pytest.raises(RuntimeError):
        run_word_counts(_python("import sys; sys.exit(3)"))


def test_an_empty_argv_is_rejected():
    with pytest.raises(ValueError):
        run_word_counts([])
