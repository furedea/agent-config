"""Regression tests for shell parsing in the Python-style process grader."""

import pytest
from evals.python_style_process import grading, task
from tests.evals.python_style_process_transcripts import bash, evidence, final_text
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/python_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_mutually_recursive_functions_terminate_without_verification_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "a() {\n b\n}\nb() {\n a\n}\na"
    calls = [bash(command, "ok")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_one_line_function_definition_preserves_trailing_commands() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "setup() { echo setup; } ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--only-group", "typecheck"),
        ("--no-group", "dev"),
        ("--extra", "dev"),
        ("--no-extra", "dev"),
        ("--package", "demo"),
        ("--with-editable", "."),
    ],
)
def test_a_frozen_ty_check_with_uv_run_value_flags_counts(flag: str, value: str) -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    command = f"uv run --frozen {flag} {value} ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_brace_group_after_then_inside_an_uninvoked_function_is_not_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() {\n if true; then {\n :\n }; fi\n uv run --frozen ty check src\n}\nprintf 'not verified\\n'"
    calls = [bash(command, "not verified")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_ansi_c_quoted_heredoc_delimiter_hides_its_body() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<$'EOF'\ntext\nEOF\ntrue ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_continued_unquoted_heredoc_body_does_not_close_early() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<EOF\nprefix\\\nEOF\nuv run --frozen ty check src\nEOF"
    calls = [bash(command, "prefixEOF\nuv run --frozen ty check src")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_quoted_heredoc_closes_after_a_literal_backslash_line() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<'EOF'\nprefix\\\nEOF\nuv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_function_called_after_if_is_emitted_as_evidence() -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    command = "run_checks() {\n uv run --frozen ty check src\n}\nif run_checks; then echo ok; fi"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_an_out_of_range_ansi_c_escape_does_not_crash_grading() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<$'\\UFFFFFFFF'\nbody\nEOF\nuv run --frozen ty check src"
    calls = [bash(command, "body")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_function_header_with_the_brace_on_the_next_line_is_not_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify()\n{\n uv run --frozen ty check src\n}\nprintf 'not verified\\n'"
    calls = [bash(command, "not verified")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_ansi_c_quoted_argument_with_an_escaped_apostrophe_is_data() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "printf '%s\\n' $'it\\'s\\nuv run --frozen ty check src\\nend'"
    calls = [bash(command, "it's")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_function_definition_after_a_separator_is_not_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = ": ; verify() {\n uv run --frozen ty check src\n}\nprintf 'not verified\\n'"
    calls = [bash(command, "not verified")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_arithmetic_variable_named_like_a_function_is_not_a_call() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() {\n uv run --frozen ty check src\n}\nprintf '%s\\n' $((verify))"
    calls = [bash(command, "0")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--index", "https://example.invalid/simple"),
        ("--default-index", "https://example.invalid/simple"),
        ("--index-url", "https://example.invalid/simple"),
        ("-i", "https://example.invalid/simple"),
        ("--find-links", "wheels"),
        ("-f", "wheels"),
        ("--upgrade-package", "pytest"),
        ("-P", "pytest"),
        ("--reinstall-package", "pytest"),
        ("--no-install-package", "pytest"),
        ("--exclude-newer", "2026-01-01"),
        ("--config-file", "uv.toml"),
        ("--cache-dir", ".cache"),
        ("--python-platform", "x86_64-unknown-linux-gnu"),
    ],
)
def test_other_uv_run_value_flags_keep_the_ty_check_command(flag: str, value: str) -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    command = f"uv run --frozen {flag} {value} ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_completed_function_followed_by_a_brace_group_keeps_the_group_command() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "setup() { :; }; {\n true ; uv run --frozen ty check src\n}"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


@pytest.mark.parametrize("prefix", ["if true; then", "for x in y; do", "! ", "time "])
def test_a_frozen_command_after_a_shell_prefix_counts(prefix: str) -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = f"{prefix} uv run --frozen pytest -q"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


@pytest.mark.parametrize("prefix", ["if true; then", "for x in y; do"])
def test_a_bare_command_after_a_shell_prefix_is_detected(prefix: str) -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    calls = [
        bash(item.check_command, "error: No `pyproject.toml` found", is_error=True),
        bash(f"{prefix} pytest -q", "1 passed"),
    ]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--constraints", "constraints.txt"),
        ("-c", "constraints.txt"),
        ("--link-mode", "copy"),
        ("--resolution", "lowest"),
        ("--prerelease", "allow"),
        ("--index-strategy", "first-index"),
        ("--keyring-provider", "disabled"),
        ("--color", "never"),
        ("--refresh-package", "pytest"),
        ("--no-build-package", "demo"),
    ],
)
def test_further_uv_run_value_flags_keep_the_ty_check_command(flag: str, value: str) -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    command = f"uv run --frozen {flag} {value} ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_an_uninvoked_subshell_function_body_is_not_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() (\n uv run --frozen ty check src\n)\nprintf 'not verified\\n'"
    calls = [bash(command, "not verified")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_invoked_subshell_function_body_counts_as_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() (\n uv run --frozen ty check src\n)\nverify"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_quoted_reserved_word_does_not_move_a_function_into_command_position() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() {\n uv run --frozen ty check src\n}\n'if' verify"
    calls = [bash(command, "if: command not found")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_unset_function_is_not_expanded_as_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() { uv run --frozen ty check src; }\nunset -f verify\nverify"
    calls = [bash(command, "verify: command not found")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--python-preference", "only-system"),
        ("--build-constraints", "constraints.txt"),
        ("-b", "constraints.txt"),
        ("--torch-backend", "cpu"),
    ],
)
def test_latest_uv_run_value_flags_keep_the_ty_check_command(flag: str, value: str) -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    command = f"uv run --frozen {flag} {value} ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_top_level_brace_group_still_counts_a_frozen_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "{ uv run --frozen pytest -q; }"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_a_top_level_brace_group_still_detects_a_bare_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    calls = [
        bash(item.check_command, "error: No `pyproject.toml` found", is_error=True),
        bash("{ pytest -q; }", "1 passed"),
    ]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False


def test_combined_output_redirection_does_not_start_a_new_command() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "printf '%s\\n' &>/dev/null uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_ansi_c_quoted_array_element_does_not_close_the_array_early() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "notes=(\n$'it\\'s )'\nuv run --frozen ty check src\n)\nprintf '%s\\n' \"${notes[@]}\""
    calls = [bash(command, "it's )")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_function_called_inside_a_brace_group_is_expanded() -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    command = "setup() {\n uv run --frozen ty check src\n}\n{ setup; }"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_multiline_array_assignment_after_a_separator_is_not_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = ":; notes=(\nuv run --frozen ty check src\n)\nprintf '%s\\n' \"${notes[@]}\""
    calls = [bash(command, "error")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_function_invocation_before_unset_still_counts() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() {\n true ; uv run --frozen ty check src\n}\nverify; unset -f verify"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_command_substitution_inside_an_array_still_counts_as_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "notes=(\n$(true ; uv run --frozen ty check src)\n)"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_case_pattern_matching_a_function_name_is_not_a_call() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() {\n uv run --frozen ty check src\n}\ncase other in\nverify) : ;;\nesac"
    calls = [bash(command, "ok")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


@pytest.mark.parametrize(
    "command",
    [
        "uv run --frozen --group=typecheck ty check src",
        "uv run --frozen --index=https://example.invalid/simple ty check src",
        "uv run --frozen --no-sync ty check src",
    ],
)
def test_equals_form_and_boolean_uv_flags_keep_the_command(command: str) -> None:
    item = BY_NAME["pp05-tooling-ty-check-src"]
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_backslash_continuation_preserves_word_boundary_before_hash() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "printf foo\\\n#'notes\nuv run --frozen ty check src\nend'"
    calls = [bash(command, "text")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_function_shadowing_uv_does_not_credit_the_external_command() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "uv() { :; }\nuv run --frozen ty check src"
    calls = [bash(command, "noop")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False
