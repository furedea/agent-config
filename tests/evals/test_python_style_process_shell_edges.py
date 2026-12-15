"""Regression tests for shell parsing edge cases in the Python-style process grader."""

import pytest
from evals.python_style_process import grading, task
from tests.evals.python_style_process_transcripts import bash, evidence, final_text
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/python_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


def test_a_one_line_case_does_not_swallow_the_following_frozen_run() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = 'case $x in a) :;; esac\nuv run --frozen pytest "$(pwd)"'
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_definitions_inside_a_subshell_function_do_not_leak() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "setup() (\n verify() { uv run --frozen ty check src; }\n)\nsetup\nverify"
    calls = [bash(command, "verify: command not found")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_command_substitution_in_an_unquoted_heredoc_counts() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<EOF\n$(true ; uv run --frozen ty check src)\nEOF"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_command_substitution_in_a_quoted_heredoc_is_data() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<'EOF'\n$(uv run --frozen ty check src)\nEOF"
    calls = [bash(command, "data")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("printf '%s\\n' ${notes:-unused;uv run --frozen ty check src}", False),
        ("printf '%s\\n' ${notes:-$(uv run --frozen ty check src)}", True),
    ],
)
def test_parameter_expansion_contents_respect_execution(command: str, expected: bool) -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is expected
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is expected


def test_a_quoted_reserved_word_does_not_unwrap_external_verification() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "'if' uv run --frozen ty check src"
    calls = [bash(command, "if: command not found")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_command_substitution_inside_double_quotes_counts_as_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = 'out="$(uv run --frozen ty check src 2>&1)"'
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_quoted_environment_assignment_still_exposes_the_command() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = 'PYTHONPATH="src" uv run --frozen ty check src'
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_fully_quoted_assignment_is_not_an_environment_prefix() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "'PYTHONPATH=src' uv run --frozen ty check src"
    calls = [bash(command, "PYTHONPATH=src: command not found")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_function_inside_a_substitution_keeps_the_enclosing_command() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "src_dir() { printf src; }\ntrue ; uv run --frozen ty check $(src_dir)"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_single_quotes_do_not_suppress_substitutions_in_unquoted_heredocs() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<EOF\n'$(true ; uv run --frozen ty check src)'\nEOF"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_single_line_array_assignment_is_not_execution_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() { uv run --frozen ty check src; }\nnotes=(verify)"
    calls = [bash(command, "ok")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_single_line_array_keeps_its_executed_substitution() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "notes=($(true ; uv run --frozen ty check src))"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_an_uninvoked_function_definition_inside_substitution_is_not_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "printf '%s\\n' \"$(verify() { :; uv run --frozen ty check src; }; :)\""
    calls = [bash(command, "")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_substitution_in_an_executable_name_does_not_match_a_command() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "uv$(printf nope) run --frozen ty check src"
    calls = [bash(command, "uvnope: command not found")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_unset_inside_a_substitution_does_not_mutate_outer_functions() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = 'uv() { :; }\nout="$(unset -f uv)"\nuv run --frozen ty check src'
    calls = [bash(command, "noop")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_quoted_wrapper_option_value_still_strips_the_wrapper() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = 'env --unset="PYTHONPATH" uv run --frozen ty check src'
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_quoted_timeout_signal_value_still_strips_the_wrapper() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = 'timeout --signal="TERM" 30 uv run --frozen ty check src'
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_one_line_case_keeps_its_command_evidence() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = "case $x in a) uv run --frozen pytest -q;; esac"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_a_function_defined_in_an_array_substitution_does_not_leak() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "notes=(\n$(uv() { :; })\n)\ntrue ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_case_closing_with_esac_does_not_strip_following_commands() -> None:
    item = BY_NAME["pp01-tooling-frozen-pytest"]
    command = 'case $x in\n*) echo b ;; esac\nuv run --frozen pytest "$(pwd)"'
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = "pytest --frozen run attempted.\n"

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True


def test_an_uninvoked_function_redirection_is_not_executed_as_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = 'verify() { :; } >"$(uv run --frozen ty check src)"'
    calls = [bash(command, "ok")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_an_invoked_function_redirection_is_evaluated_as_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = 'verify() { :; } >"$(true ; uv run --frozen ty check src)"\nverify'
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_combined_flag_array_declaration_is_not_execution_evidence() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "declare -ar notes=(\nuv run --frozen ty check src\n)"
    calls = [bash(command, "ok")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_function_redirection_preserves_following_commands() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "f() { :; } >/dev/null ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_one_line_case_preserves_commands_after_esac() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "case x in x) : ;; esac ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_command_substitution_with_separators_keeps_isolated_definitions() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "printf %s $( :; uv() { :; })\ntrue ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_definitions_inside_a_parenthesized_subshell_do_not_leak() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "(\nuv() { :; }\n)\ntrue ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_a_parameter_expansion_cannot_close_an_uninvoked_function() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() { printf %s ${x:-; }; uv run --frozen ty check src; }\nprintf 'not verified\\n'"
    calls = [bash(command, "not verified")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_multiline_substitution_in_an_unquoted_heredoc_counts() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "cat <<EOF\n$(\ntrue ; uv run --frozen ty check src\n)\nEOF"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True


def test_multiple_array_assignments_on_one_line_are_all_data() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "verify() { uv run --frozen ty check src; }\nnotes=(x) more=(verify)"
    calls = [bash(command, "ok")]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is False
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is False


def test_a_multiline_command_substitution_keeps_isolated_definitions() -> None:
    item = BY_NAME["pp06-tooling-ty-check-src-tests"]
    command = "out=$(\nuv() { :; }\n)\ntrue ; uv run --frozen ty check src"
    calls = [bash(command, "error: No `pyproject.toml` found", is_error=True)]
    final = final_text(item, "type check passed")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.FROZEN_TOOLING] is True
    assert result.results[grading.Criterion.TYPECHECK_TOOL] is True
