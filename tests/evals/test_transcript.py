"""A `claude -p` stream-json transcript yields the ordered tool calls with their outcomes and the run's usage."""

import json

from evals import transcript


def assistant_tool_use(tool_use_id: str, name: str, tool_input: dict) -> dict:
    content = [
        {"type": "text", "text": "Running it."},
        {"type": "tool_use", "id": tool_use_id, "name": name, "input": tool_input},
    ]
    return {"type": "assistant", "message": {"content": content}}


def user_tool_result(tool_use_id: str, content: object, *, is_error: bool) -> dict:
    result = {"type": "tool_result", "tool_use_id": tool_use_id, "content": content, "is_error": is_error}
    return {"type": "user", "message": {"content": [result]}}


def result_event(**overrides: object) -> dict:
    model_usage = {
        "claude-opus-5-5": {
            "inputTokens": 10,
            "cacheReadInputTokens": 1000,
            "cacheCreationInputTokens": 200,
            "outputTokens": 300,
        },
        "claude-haiku-5-5": {
            "inputTokens": 5,
            "cacheReadInputTokens": 0,
            "cacheCreationInputTokens": 0,
            "outputTokens": 7,
        },
    }
    event = {
        "type": "result",
        "subtype": "success",
        "num_turns": 4,
        "duration_ms": 12_345,
        "total_cost_usd": 0.5,
        "modelUsage": model_usage,
    }
    return event | overrides


def lines(*events: dict) -> list[str]:
    return [json.dumps(event) for event in events]


def test_tool_calls_keep_their_order_and_pair_with_their_results() -> None:
    parsed = transcript.Transcript.from_lines(
        lines(
            {"type": "system", "subtype": "init"},
            assistant_tool_use("a", "Write", {"file_path": "tests/test_x.py", "content": "..."}),
            user_tool_result("a", "File created", is_error=False),
            assistant_tool_use("b", "Bash", {"command": "python -m pytest"}),
            user_tool_result("b", [{"type": "text", "text": "Exit code 1\n1 failed"}], is_error=True),
            result_event(),
        )
    )

    assert [(call.tool_use_id, call.name) for call in parsed.calls] == [("a", "Write"), ("b", "Bash")]
    assert parsed.calls[0].tool_input == {"file_path": "tests/test_x.py", "content": "..."}
    assert parsed.calls[0].is_error is False
    assert parsed.calls[0].output == "File created"
    assert parsed.calls[0].has_result is True
    assert parsed.calls[1].is_error is True
    assert parsed.calls[1].output == "Exit code 1\n1 failed"


def test_a_tool_call_without_a_result_is_kept_with_empty_output() -> None:
    parsed = transcript.Transcript.from_lines(lines(assistant_tool_use("a", "Bash", {"command": "sleep 999"})))

    assert parsed.calls[0].output == ""
    assert parsed.calls[0].is_error is False
    assert parsed.calls[0].has_result is False


def test_usage_sums_every_model_and_counts_cached_input_as_input() -> None:
    parsed = transcript.Transcript.from_lines(lines(result_event()))

    assert parsed.usage == transcript.Usage(
        turns=4,
        input_tokens=10 + 1000 + 200 + 5,
        output_tokens=300 + 7,
        duration_ms=12_345,
        cost_usd=0.5,
    )


def test_a_run_is_complete_only_when_its_result_reports_success() -> None:
    finished = transcript.Transcript.from_lines(lines(result_event()))
    out_of_turns = transcript.Transcript.from_lines(lines(result_event(subtype="error_max_turns")))
    cut_off = transcript.Transcript.from_lines(lines(assistant_tool_use("a", "Bash", {"command": "ls"})))

    assert finished.is_complete is True
    assert out_of_turns.is_complete is False
    assert cut_off.is_complete is False
    assert cut_off.usage is None


def test_lines_that_are_not_json_objects_are_skipped() -> None:
    parsed = transcript.Transcript.from_lines(["", "not json", "[1, 2]", *lines(result_event())])

    assert parsed.is_complete is True


def test_the_skills_a_run_invoked_are_listed_in_call_order_without_repeats() -> None:
    parsed = transcript.Transcript.from_lines(
        lines(
            assistant_tool_use("a", "Skill", {"skill": "verification"}),
            assistant_tool_use("b", "Bash", {"command": "ls"}),
            assistant_tool_use("c", "Skill", {"skill": "python-style"}),
            assistant_tool_use("d", "Skill", {"skill": "verification"}),
        )
    )

    assert parsed.invoked_skills == ("verification", "python-style")


def test_a_success_result_flagged_as_an_error_is_not_complete() -> None:
    parsed = transcript.Transcript.from_lines(lines(result_event(is_error=True)))

    assert parsed.is_complete is False


def test_a_result_without_usage_fields_counts_them_as_zero() -> None:
    parsed = transcript.Transcript.from_lines([json.dumps({"type": "result", "subtype": "error_during_execution"})])

    assert parsed.usage == transcript.Usage(turns=0, input_tokens=0, output_tokens=0, duration_ms=0, cost_usd=0)
