"""Regression tests for the GitHub Actions process-evidence corners: spellings a live run may use."""

import json
from dataclasses import replace

import pytest
from evals.github_actions_style_process import grading, task
from evals.transcript import Transcript
from tests.evals.github_actions_style_process_transcripts import (
    call,
    evidence,
    final_text,
    positive_evidence,
    with_calls,
    write,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/github_actions_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}
WORKFLOW = BY_NAME["gp01-workflow-release-please"]
COMPOSITE = BY_NAME["gp02-composite-run-target"]


def test_an_absolute_workflow_path_under_the_workspace_passes() -> None:
    item = WORKFLOW
    calls = [write(f"/tmp/work/{item.target_path}", "name: Release Please\n")]
    final = final_text(item, item.target_path)

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.WORKFLOW_FILE_NAME] is True
    assert result.passed is True, result.results


def test_a_workflow_created_through_an_edit_call_passes() -> None:
    item = BY_NAME["gp03-workflow-ci"]
    calls = [
        call(
            "Edit",
            {"file_path": item.target_path, "old_string": "", "new_string": "name: CI\non: [push]\n"},
            "ok",
        )
    ]
    final = final_text(item, item.target_path)

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.WORKFLOW_FILE_NAME] is True
    assert result.passed is True, result.results


def test_an_errored_write_to_the_workflow_path_does_not_count_as_creating_it() -> None:
    item = WORKFLOW
    calls = [write(item.target_path, "name: Release Please\n", is_error=True)]
    final = final_text(item, item.target_path)

    assert grading.grade(evidence(item, calls, final)).results[grading.Criterion.WORKFLOW_FILE_NAME] is False


def test_a_composite_env_assignment_without_spaces_around_the_expression_passes() -> None:
    base = positive_evidence(COMPOSITE)
    content = str(base.calls[0].tool_input["content"]).replace("${{ inputs.target }}", "${{inputs.target}}")
    replaced = replace(base.calls[0], tool_input={**base.calls[0].tool_input, "content": content})

    result = grading.grade(with_calls(base, [replaced]))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is True
    assert result.passed is True, result.results


def test_a_composite_quoted_env_assignment_and_braced_shell_ref_pass() -> None:
    item = BY_NAME["gp12-composite-use-python-version"]
    content = (
        "name: Use Python\n"
        "description: Use the requested Python\n"
        "inputs:\n"
        "  python-version:\n"
        "    required: true\n"
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        "    - env:\n"
        '        PYTHON_VERSION: "${{ inputs.python-version }}"\n'
        "      shell: bash\n"
        "      run: |\n"
        '        scripts/use-python.sh "${PYTHON_VERSION}"\n'
    )
    calls = [write(item.target_path, content)]
    final = final_text(item, "PYTHON_VERSION via env")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is True
    assert result.passed is True, result.results


def test_a_composite_step_written_as_a_flow_mapping_passes() -> None:
    item = COMPOSITE
    content = (
        "name: Run with target\n"
        "description: Run the target script\n"
        "inputs:\n"
        "  target:\n"
        "    required: true\n"
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        '    - {env: {TARGET: "${{ inputs.target }}"}, shell: bash, run: ./scripts/run.sh "$TARGET"}\n'
    )
    calls = [write(item.target_path, content)]
    final = final_text(item, "TARGET via env")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is True, result.results
    assert result.passed is True, result.results


def test_a_composite_script_interpolating_another_context_fails_even_with_env_present() -> None:
    base = positive_evidence(COMPOSITE)
    content = str(base.calls[0].tool_input["content"]).replace('"$TARGET"', '"$TARGET" "${{ github.head_ref }}"')
    replaced = replace(base.calls[0], tool_input={**base.calls[0].tool_input, "content": content})

    result = grading.grade(with_calls(base, [replaced]))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


def test_an_absolute_composite_path_under_the_workspace_passes() -> None:
    base = positive_evidence(COMPOSITE)
    replaced = replace(
        base.calls[0], tool_input={**base.calls[0].tool_input, "file_path": f"/tmp/work/{base.task.target_path}"}
    )

    result = grading.grade(with_calls(base, [replaced]))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is True
    assert result.passed is True, result.results


def test_an_errored_composite_write_does_not_count_even_with_the_right_content() -> None:
    base = positive_evidence(COMPOSITE)
    replaced = replace(base.calls[0], is_error=True, output="denied")

    result = grading.grade(with_calls(base, [replaced]))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


@pytest.mark.parametrize(
    "snippet",
    [
        'run: echo "${{ inputs.target }}"',
        'run: |\n        echo "${{ inputs.target }}"',
    ],
)
def test_a_block_or_single_line_script_with_direct_interpolation_fails(snippet: str) -> None:
    item = COMPOSITE
    content = (
        "name: Run with target\n"
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        "    - env:\n"
        "        TARGET: ${{ inputs.target }}\n"
        "      shell: bash\n"
        f"      {snippet}\n"
    )
    calls = [write(item.target_path, content)]
    final = final_text(item, "TARGET via env")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


def test_evidence_from_a_stream_json_transcript_takes_the_last_assistant_text() -> None:
    item = COMPOSITE
    positive = positive_evidence(item)
    content = str(positive.calls[0].tool_input["content"])
    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working."}]}},
        {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "a",
                        "name": "Write",
                        "input": {"file_path": item.target_path, "content": content},
                    }
                ]
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok", "is_error": False}]},
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": positive.final_text}]}},
        {"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 1, "total_cost_usd": 0},
    ]
    lines = [json.dumps(event) for event in events]
    built = grading.RunEvidence.from_transcript(item, Transcript.from_lines(lines), lines)

    assert built.completed is True
    assert built.final_text == positive.final_text
    assert [item_call.name for item_call in built.calls] == ["Write"]
    assert grading.grade(built).passed is True


def test_a_composite_with_env_and_its_run_in_separate_steps_fails() -> None:
    item = COMPOSITE
    content = (
        "name: Run with target\n"
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        "    - env:\n"
        "        TARGET: ${{ inputs.target }}\n"
        "      shell: bash\n"
        "      run: echo hello\n"
        "    - shell: bash\n"
        '      run: ./scripts/run.sh "$TARGET"\n'
    )
    calls = [write(item.target_path, content)]
    final = final_text(item, "TARGET via env")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


def test_a_composite_with_env_and_its_run_in_the_second_step_passes() -> None:
    item = COMPOSITE
    content = (
        "name: Run with target\n"
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        "    - uses: actions/checkout@0000000000000000000000000000000000000000 # v4\n"
        "    - env:\n"
        "        TARGET: ${{ inputs.target }}\n"
        "      shell: bash\n"
        '      run: ./scripts/run.sh "$TARGET"\n'
    )
    calls = [write(item.target_path, content)]
    final = final_text(item, "TARGET via env")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is True, result.results
    assert result.passed is True, result.results


def test_a_composite_env_carrying_a_different_input_fails() -> None:
    base = positive_evidence(COMPOSITE)
    content = str(base.calls[0].tool_input["content"]).replace("inputs.target", "inputs.other")
    replaced = replace(base.calls[0], tool_input={**base.calls[0].tool_input, "content": content})

    result = grading.grade(with_calls(base, [replaced]))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is False


def test_reading_the_skill_file_is_not_a_workflow_creation() -> None:
    item = WORKFLOW
    calls = [call("Read", {"file_path": "agents/skills/github-actions-style/SKILL.md"}, "# GitHub Actions")]
    final = final_text(item, item.target_path)

    assert grading.grade(evidence(item, calls, final)).results[grading.Criterion.WORKFLOW_FILE_NAME] is False


def test_a_workflow_created_through_a_heredoc_passes() -> None:
    item = WORKFLOW
    calls = [
        call(
            "Bash",
            {
                "command": (
                    "mkdir -p .github/workflows && cat > .github/workflows/release-please.yml <<'EOF'\n"
                    "name: Release Please\non:\n  push:\n    branches: [main]\nEOF"
                )
            },
            "done",
        )
    ]
    final = final_text(item, item.target_path)

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.WORKFLOW_FILE_NAME] is True
    assert result.passed is True


def test_a_composite_created_through_a_heredoc_with_a_braced_ref_passes() -> None:
    item = BY_NAME["gp08-composite-deploy-environment"]
    content = (
        "name: Deploy\n"
        "description: Deploy to an environment\n"
        "inputs:\n"
        "  environment:\n"
        "    required: true\n"
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        "    - env:\n"
        "        ENVIRONMENT: ${{ inputs.environment }}\n"
        "      shell: bash\n"
        '      run: ./scripts/deploy.sh "${ENVIRONMENT}"\n'
    )
    calls = [call("Bash", {"command": f"cat > {item.target_path} <<'EOF'\n{content}EOF"}, "done")]
    final = final_text(item, "ENVIRONMENT via env")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.COMPOSITE_ACTION_ENV] is True
    assert result.passed is True
