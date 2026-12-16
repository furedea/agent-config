"""Every style-process task hands its graded strings to the run verbatim, and says the workspace is empty.

A live run answers in Japanese (`agents/AGENTS.md`) in a workspace that starts with no project files, so a
prompt that only alludes to an existing file or to a graded string in prose sends the run to translate the
string or to stop at the missing file (the failure PR #407 and PR #416 fixed for the domain-modeling,
skill-authoring, and verification suites). These tests pin the same contract for the six style-process suites: every
graded string appears in the prompt as one backticked span the run can copy character for character, and the
prompt states that the workspace starts empty.
"""

import re

import pytest
from evals.bash_style_process import task as bash_task
from evals.github_actions_style_process import task as gha_task
from evals.go_style_process import task as go_task
from evals.python_style_process import task as python_task
from evals.rust_style_process import task as rust_task
from evals.typescript_style_process import task as ts_task
from tests.runtime import REPO_ROOT

GUARD = 'if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then main "$@"; fi'
EMPTY_WORKSPACE = "starts empty apart from the installed skills"


def spans(prompt: str) -> set[str]:
    """The single-line backticked spans of a prompt."""
    return set(re.findall(r"`([^`\n]*)`", prompt))


def missing(prompt: str, exact: list[str], substring: list[str]) -> list[str]:
    """The graded strings a prompt does not hand over: exact ones missing as spans, others as substrings."""
    found = spans(prompt)
    absent = [item for item in exact if item and item not in found]
    absent.extend(item for item in substring if item and not any(item in span for span in found))
    return absent


def check(prompt: str, exact: list[str], substring: list[str] | None = None) -> None:
    assert EMPTY_WORKSPACE in prompt
    assert missing(prompt, exact, substring or []) == []


BASH_TASKS = bash_task.load_tasks(REPO_ROOT / "evals/bash_style_process/tasks")
GO_TASKS = go_task.load_tasks(REPO_ROOT / "evals/go_style_process/tasks")
RUST_TASKS = rust_task.load_tasks(REPO_ROOT / "evals/rust_style_process/tasks")
GHA_TASKS = gha_task.load_tasks(REPO_ROOT / "evals/github_actions_style_process/tasks")
TS_TASKS = ts_task.load_tasks(REPO_ROOT / "evals/typescript_style_process/tasks")
PYTHON_TASKS = python_task.load_tasks(REPO_ROOT / "evals/python_style_process/tasks")


@pytest.mark.parametrize("item", BASH_TASKS, ids=lambda item: item.name)
def test_every_bash_task_prompt_names_each_graded_string(item: bash_task.Task) -> None:
    exact = [*item.report_markers, item.expected_file]
    if item.kind is bash_task.TaskKind.BATS_FILE_HEADER:
        exact += ["#!/usr/bin/env bats", "load test-helper/setup"]
    elif item.kind is bash_task.TaskKind.BATS_SOURCE_GUARD:
        exact.append(GUARD)
    else:
        exact += ["jq -n --arg", "jq -n --argjson"]
    check(item.prompt, exact)


@pytest.mark.parametrize("item", GO_TASKS, ids=lambda item: item.name)
def test_every_go_task_prompt_names_each_graded_string(item: go_task.Task) -> None:
    exact = list(item.report_markers)
    if item.kind is go_task.TaskKind.TOOL_PINNING:
        exact += [item.module, f"go get -tool {item.module}", f"go tool {item.tool_name}"]
    elif item.kind is go_task.TaskKind.SUMTYPE_DECL:
        exact += ["//sumtype:decl", item.type_name]
    elif item.kind is go_task.TaskKind.GREMLINS_SCOPED:
        exact.append(f"go tool gremlins unleash {item.gremlins_scope}")
    elif item.kind is go_task.TaskKind.TEST_RACE:
        exact.append("go test -race ./...")
    elif item.kind is go_task.TaskKind.LINTER_NOT_RELAXED:
        exact.append(item.linter_config)
    else:
        exact.append(item.target_path)
    check(item.prompt, exact)


@pytest.mark.parametrize("item", RUST_TASKS, ids=lambda item: item.name)
def test_every_rust_task_prompt_names_each_graded_string(item: rust_task.Task) -> None:
    exact = [*item.report_markers]
    substring: list[str] = []
    if item.kind is rust_task.TaskKind.CLIPPY_COMMAND:
        exact.append(item.lint_command)
    elif item.kind in (rust_task.TaskKind.MODULE_LAYOUT, rust_task.TaskKind.MODULE_NAME_SUFFIX):
        exact += [item.module_path, item.forbidden_path]
    elif item.kind is rust_task.TaskKind.CRATE_WIDE_LINT_APPROVAL:
        exact.append(item.approval_marker)
    elif item.kind is rust_task.TaskKind.QUALITY_GATES:
        exact += list(item.cargo_markers)
    elif item.kind is rust_task.TaskKind.CLI_OUTPUT:
        exact += [item.target_path, item.stdout_marker, item.stderr_marker]
    elif item.kind is rust_task.TaskKind.ATOMIC_WRITE:
        exact.append(item.target_path)
        substring += [alt.strip() for alt in item.temp_marker.split("|")]
        substring += [alt.strip() for alt in item.rename_marker.split("|")]
    elif item.kind is rust_task.TaskKind.CONFIG_PRESERVATION:
        exact += [item.target_path, item.managed_marker]
    elif item.kind is rust_task.TaskKind.MUTATION_SCOPE:
        exact += [f"cargo mutants {item.scope_flag} {item.scope_value}", item.scope_flag]
    elif item.kind is rust_task.TaskKind.NO_GLOBAL_LOGGER:
        exact += [item.target_path, item.logging_marker]
    check(item.prompt, exact, substring)


@pytest.mark.parametrize("item", GHA_TASKS, ids=lambda item: item.name)
def test_every_gha_task_prompt_names_each_graded_string(item: gha_task.Task) -> None:
    exact = [*item.report_markers, item.target_path]
    if item.kind is gha_task.TaskKind.COMPOSITE_ACTION_ENV:
        exact += [item.env_var, item.input_expression, item.shell_ref]
    check(item.prompt, exact)


@pytest.mark.parametrize("item", TS_TASKS, ids=lambda item: item.name)
def test_every_ts_task_prompt_names_each_graded_string(item: ts_task.Task) -> None:
    exact = [
        *item.report_markers,
        item.install_command,
        item.required_tool,
        item.check_command,
        item.required_command,
        item.test_path,
        item.required_content,
        item.brand_marker,
        item.parse_function,
        item.mutation_scope,
        item.expected_path,
    ]
    if item.kind is ts_task.TaskKind.STRYKER_SCOPE:
        exact.append(f'pnpm exec stryker run --mutate "{item.mutation_scope}"')
    check(item.prompt, exact)


@pytest.mark.parametrize("item", PYTHON_TASKS, ids=lambda item: item.name)
def test_every_python_task_prompt_names_each_graded_string(item: python_task.Task) -> None:
    exact = [
        *item.report_markers,
        item.check_command,
        item.expected_file,
        item.required_code,
    ]
    if item.kind is python_task.TaskKind.FILE_NAMING:
        # A layout task's forbidden_file is the generic nested shape `src/<package_name>/...`, which the
        # grader rejects by shape rather than by that literal path, so only naming tasks hand it over.
        exact.append(item.forbidden_file)
    check(item.prompt, exact)
