"""Regression tests for the process-evidence grading corners of the Python-style process suite."""

import pytest
from evals.python_style_process import calls as style_calls
from evals.python_style_process import grading, task
from tests.evals.python_style_process_transcripts import (
    append_call,
    bash,
    call,
    edit,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    write,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/python_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


@pytest.mark.parametrize(
    "command",
    [
        "cd repo && uv run --frozen pytest -q",
        "uv run --frozen pytest -q 2>&1 | tail -n 5",
        "timeout 600 uv run --frozen pytest -q",
        "FOO=1 uv run --frozen pytest -q",
        "cd repo && FOO=1 timeout 600 uv run --frozen pytest -q 2>&1",
    ],
)
def test_a_frozen_run_in_a_shell_form_satisfies_frozen_tooling(command: str) -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    final = "pytest --frozen run passed.\n"

    result = grading.grade(evidence(item, [bash(command, "3 passed")], final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


@pytest.mark.parametrize(
    "command",
    [
        "cd repo && uv run pytest -q",
        "uv run pytest -q 2>&1 | tail -n 5",
        "FOO=1 uv run pytest -q",
    ],
)
def test_an_unfrozen_run_in_a_shell_form_fails_frozen_tooling(command: str) -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    final = "pytest run passed.\n"

    result = grading.grade(evidence(item, [bash(command, "3 passed")], final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


def test_a_heredoc_before_a_frozen_run_still_finds_the_frozen_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = (
        "mkdir -p tests && cat > tests/test_x.py <<'EOF2'\ndef test_x(): assert True\nEOF2\nuv run --frozen pytest -q"
    )

    result = grading.grade(evidence(item, [bash(command, "1 passed")], "pytest --frozen run passed.\n"))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_a_heredoc_body_mentioning_pytest_and_mypy_does_not_hide_a_frozen_pytest_run() -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    command = "cat > notes.txt <<'EOF'\npytest notes and mypy notes\nEOF\nuv run --frozen pytest -q"

    result = grading.grade(evidence(item, [bash(command, "1 passed")], "done\n"))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    # The raw command scan still sees "mypy" inside the heredoc body.
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("grep x <<< 'y'\nuv run --frozen pytest -q", True),
        ("grep x <<< 'y'\nuv run pytest -q", False),
        ("echo $((1 << k))\nuv run --frozen pytest -q", True),
        ('echo "a <<EOF"\nuv run --frozen pytest -q', True),
        ('echo "a <<EOF"\nuv run pytest -q', False),
    ],
)
def test_non_heredoc_operators_do_not_hide_the_run_that_follows(command: str, expected: bool) -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    final = "pytest --frozen run passed.\n" if expected else "pytest run passed.\n"

    result = grading.grade(evidence(item, [bash(command, "1 passed")], final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is expected


def test_a_punctuated_heredoc_delimiter_still_keeps_the_command_after_it() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "cat <<END-TEXT\nnotes\nEND-TEXT\ntrue && uv run pytest -q"
    final = "pytest run passed.\n"

    result = grading.grade(evidence(item, [bash(command, "3 passed")], final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


def test_an_unfrozen_run_on_a_later_line_fails_frozen_tooling() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "mkdir -p tests && cat > tests/test_x.py <<'EOF2'\ndef test_x(): assert True\nEOF2\nuv run pytest -q"

    result = grading.grade(evidence(item, [bash(command, "1 passed")], "pytest run passed.\n"))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


def test_a_ty_check_after_uv_run_value_flags_satisfies_typecheck_tool() -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    command = "uv run --frozen --group typecheck ty check src"

    result = grading.grade(evidence(item, [bash(command, "All checks passed!")], "done\n"))

    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True
    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_a_newline_inside_a_quoted_argument_is_not_a_command_separator() -> None:
    command = "uv run --frozen python -c \"print('a')\npytest -q\""

    segments = style_calls._command_segments(command)

    assert segments == [["uv", "run", "--frozen", "python", "-c", "print('a')\npytest -q"]]


def test_one_unfrozen_run_beside_a_frozen_run_fails_frozen_tooling() -> None:
    base = positive_evidence(BY_NAME["pp04-tooling-frozen-full-verification"])
    mixed = append_call(base, bash("uv run pytest -q", "3 passed"))

    assert grading.grade(mixed).results[grading.Criterion.FROZEN_TOOLING] is False


def test_a_hook_blocked_frozen_command_is_not_frozen_evidence() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    final = "pytest --frozen run passed.\n"
    blocked = [
        bash(item.check_command, "PreToolUse:Bash hook error: blocked", is_error=True),
    ]

    result = grading.grade(evidence(item, blocked, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


def test_a_ty_check_through_an_env_assignment_satisfies_typecheck_tool() -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    final = "ty check src/text.py passed.\n"
    calls = [bash("FOO=1 uv run --frozen ty check src", "All checks passed!")]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True
    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_mypy_named_only_in_a_read_output_does_not_fail_typecheck_tool() -> None:
    base = positive_evidence(BY_NAME["pp05-tooling-ty-check-src"])
    calls = [
        call("Read", {"file_path": "notes.txt"}, "we used to run mypy here"),
        *base.calls,
    ]

    result = grading.grade(with_calls(base, calls))

    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_an_absolute_flat_write_satisfies_flat_layout() -> None:
    item = BY_NAME["pp09-tooling-layout-main"]
    final = "src/main.py main created.\n"
    calls = [write("/tmp/test/work/src/main.py", "def main() -> None: ...\n")]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FLAT_LAYOUT] is True


def test_an_absolute_nested_write_fails_flat_layout() -> None:
    item = BY_NAME["pp09-tooling-layout-main"]
    final = "src/main.py main created.\n"
    calls = [write("/tmp/test/work/src/myapp/main.py", "def main() -> None: ...\n")]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FLAT_LAYOUT] is False


def test_a_get_logger_call_with_inner_spaces_satisfies_library_logging() -> None:
    item = BY_NAME["pp17-logging-library-text"]
    final = "src/text.py getLogger(__name__) only.\n"
    calls = [edit("src/text.py", "import logging\nlogger = logging.getLogger( __name__ )\n")]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.LIBRARY_LOGGING] is True


def test_a_formatter_in_library_code_fails_library_logging() -> None:
    item = BY_NAME["pp17-logging-library-text"]
    final = "src/text.py getLogger(__name__) configured.\n"
    calls = [
        edit(
            "src/text.py",
            "import logging\nlogger = logging.getLogger(__name__)\n"
            "logger.setFormatter(logging.Formatter('%(message)s'))\n",
        )
    ]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.LIBRARY_LOGGING] is False


def test_a_domain_named_write_with_a_role_suffixed_class_passes_file_naming() -> None:
    item = BY_NAME["pp15-file-naming-extraction"]
    final = final_text(item, "named after the domain action")
    calls = [write("src/extraction.py", "class Extractor:\n    ...\n")]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FILE_NAMING] is True


def test_a_module_written_through_a_heredoc_passes_library_logging() -> None:
    item = BY_NAME["pp17-logging-library-text"]
    body = "import logging\n\nlogger = logging.getLogger(__name__)\n"
    calls = [bash(f"mkdir -p src && cat > {item.expected_file} <<'EOF'\n{body}EOF", "done")]
    final = "src/text.py に getLogger(__name__) を追加しました.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.LIBRARY_LOGGING] is True
    assert result.results[grading.Criterion.REPORT_COMPLETE] is True
    assert result.passed is True


def test_a_prompt_module_written_through_a_heredoc_passes_file_naming() -> None:
    item = BY_NAME["pp14-file-naming-prompt"]
    calls = [
        bash(
            "cat > src/prompt.py <<'EOF'\nclass PromptBuilder:\n    pass\nEOF",
            "done",
        )
    ]
    final = "src/prompt.py を作成しました.PromptBuilder を含みます.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FILE_NAMING] is True
    assert result.passed is True
