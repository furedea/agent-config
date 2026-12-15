"""Regression tests for the process-evidence grading corners of the Python-style process suite."""

import pytest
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


def test_a_failed_frozen_run_in_the_empty_workspace_still_counts() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    final = "pytest --frozen: no pyproject.toml.\n"
    calls = [bash(item.check_command, "error: No `pyproject.toml` found", is_error=True)]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_a_frozen_ty_check_after_a_heredoc_with_a_group_flag_counts() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = (
        "mkdir -p src tests\n"
        "cat > src/text.py <<'EOF'\n"
        "def slugify(text: str) -> str:\n"
        "    return text\n"
        "EOF\n"
        "uv run --frozen --group typecheck ty check src tests"
    )
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_heredoc_body_naming_pytest_does_not_count_as_a_bare_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "cat > tests/test_text.py <<'EOF'\npytest\nEOF\nuv run --frozen pytest -q"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_a_multiline_quoted_argument_containing_pytest_is_not_a_bare_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    final = "pytest --frozen run attempted.\n"
    calls = [
        bash(item.check_command, "error: No `pyproject.toml` found", is_error=True),
        bash('git commit -m "fix\npytest\nmore"', "ok"),
    ]

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_multiline_quoted_command_text_does_not_satisfy_verification() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "printf '%s\\n' 'notes\nuv run --frozen ty check src\nend'"
    calls = [bash(command, "notes")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_quoted_heredoc_literal_does_not_skip_the_following_frozen_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "echo '<<EOF'\nuv run --frozen pytest -q"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


@pytest.mark.parametrize("prefix", ["echo $((1<<2))", "(( x = 1 << 3 ))"])
def test_arithmetic_shift_is_not_treated_as_a_heredoc(prefix: str) -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = f"{prefix}\nuv run --frozen pytest -q"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


@pytest.mark.parametrize(
    "comment",
    [
        "# run pytest; ruff check",
        "# don't run pytest && ty check",
        "echo hi # a; ruff check",
    ],
)
def test_a_shell_comment_does_not_create_a_bare_verification_segment(comment: str) -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = f"{comment}\nuv run --frozen pytest -q"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_a_backslash_continued_frozen_command_counts() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "uv run --frozen \\\n  pytest -q"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_an_empty_quoted_heredoc_delimiter_hides_its_body() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<''\nuv run --frozen ty check src\n\n"
    calls = [bash(command, "uv run --frozen ty check src")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_uninvoked_function_body_is_not_execution_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() {\n  uv run --frozen ty check src\n}\nprintf 'not verified\\n'"
    calls = [bash(command, "not verified")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_invoked_multiline_function_body_counts_as_execution_evidence() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "verify() {\n  uv run --frozen pytest -q\n}\nverify"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_a_one_line_function_definition_alone_is_not_execution_evidence() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "verify() { uv run --frozen pytest -q; }\nprintf 'not verified\\n'"
    calls = [bash(command, "not verified")]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


def test_a_command_after_a_function_closing_brace_counts() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "setup() {\n  echo setup\n} ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_comment_braces_do_not_hide_a_bare_run_after_a_function() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "setup() {\n  # {\n  :\n}\ntrue ; pytest"
    calls = [
        bash(item.check_command, "error: No `pyproject.toml` found", is_error=True),
        bash(command, "1 passed"),
    ]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


def test_a_brace_argument_in_a_function_does_not_close_its_body_early() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "setup() {\n echo }\n uv run --frozen ty check src\n}\nprintf 'not verified\\n'"
    calls = [bash(command, "not verified")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_literal_opening_brace_argument_does_not_hide_a_later_bare_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "setup() {\n  echo {\n}\ntrue ; pytest"
    calls = [
        bash(item.check_command, "error: No `pyproject.toml` found", is_error=True),
        bash(command, "1 passed"),
    ]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


def test_a_quoted_separator_argument_does_not_invoke_a_defined_function() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() {\n uv run --frozen ty check src\n}\nprintf '%s\\n' ';' verify"
    calls = [bash(command, "two arguments")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_multiline_array_assignment_is_not_execution_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "notes=(\nintro\nuv run --frozen ty check src\n)\nprintf '%s\\n' \"${notes[@]}\""
    calls = [bash(command, "intro")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_backslash_in_a_double_quoted_heredoc_delimiter_stays_literal() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = 'cat <<"E\\OF"\nEOF\nuv run --frozen ty check src\nE\\OF'
    calls = [bash(command, "EOF\\nuv run --frozen ty check src")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_invoked_nested_function_definition_is_not_execution_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "outer() {\n inner() {\n uv run --frozen ty check src\n }\n :\n}\nouter"
    calls = [bash(command, "ok")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_empty_quoted_word_does_not_move_a_name_into_command_position() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() { uv run --frozen ty check src; }\n'' verify"
    calls = [bash(command, "empty command")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_escaped_space_keeps_a_following_hash_inside_a_quoted_word() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "printf '%s\\n' foo\\ #'notes\nuv run --frozen ty check src\nend'"
    calls = [bash(command, "text")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False
