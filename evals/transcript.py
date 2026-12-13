"""Read a `claude -p --output-format stream-json` transcript into tool calls and the run's usage."""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Self

SUCCESS = "success"
ERROR_RESULT = "error_result"
SKILL_TOOL = "Skill"
# Event and content-block types of the stream-json protocol.
TOOL_USE = ("assistant", "tool_use")
TOOL_RESULT = ("user", "tool_result")
RESULT_EVENT = "result"
INPUT_TOKEN_FIELDS = ("inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
# The results Claude Code returns in place of running a tool: its own input check failed, or a PreToolUse hook exited
# with status 2.
NOT_RUN = re.compile(r"<tool_use_error>|PreToolUse:\w+ hook error: ")


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One tool call in call order, with the result Claude Code returned for it ("" when none arrived)."""

    tool_use_id: str
    name: str
    tool_input: Mapping[str, Any]
    is_error: bool
    output: str
    has_result: bool = True

    @property
    def never_ran(self) -> bool:
        """Whether the tool never ran: Claude Code rejected its input, or a PreToolUse hook refused it.

        No PostToolUse hook fires for such a call.
        """
        return self.is_error and NOT_RUN.match(self.output) is not None


@dataclass(frozen=True, slots=True)
class Usage:
    """The cost of one run; input tokens include cached input, summed over every model the run called."""

    turns: int
    input_tokens: int
    output_tokens: int
    duration_ms: int
    cost_usd: float

    @classmethod
    def from_result(cls, event: Mapping[str, Any]) -> Self:
        """Read the totals of a `result` event; a missing field counts as 0."""
        models = event.get("modelUsage", {}).values()
        return cls(
            turns=event.get("num_turns", 0),
            input_tokens=sum(model.get(field, 0) for model in models for field in INPUT_TOKEN_FIELDS),
            output_tokens=sum(model.get("outputTokens", 0) for model in models),
            duration_ms=event.get("duration_ms", 0),
            cost_usd=event.get("total_cost_usd", 0),
        )


@dataclass(frozen=True, slots=True)
class Transcript:
    """The tool calls of one run and, when the run reached its end, its outcome and usage."""

    calls: tuple[ToolCall, ...]
    outcome: str
    usage: Usage | None

    @property
    def is_complete(self) -> bool:
        """Whether the run ended on its own rather than at the turn limit, an error, or a kill."""
        return self.outcome == SUCCESS

    @property
    def invoked_skills(self) -> tuple[str, ...]:
        """The skills the run loaded through the Skill tool, in first-call order."""
        names = (str(call.tool_input.get("skill", "")) for call in self.calls if call.name == SKILL_TOOL)
        return tuple(dict.fromkeys(names))

    @classmethod
    def from_lines(cls, lines: Iterable[str]) -> Self:
        """Parse stream-json lines, skipping any line that is not a JSON object."""
        uses: list[dict[str, Any]] = []
        results: dict[str, dict[str, Any]] = {}
        final: Mapping[str, Any] = {}
        for event in _events(lines):
            uses.extend(_blocks(event, *TOOL_USE))
            results.update((block["tool_use_id"], block) for block in _blocks(event, *TOOL_RESULT))
            if event.get("type") == RESULT_EVENT:
                final = event
        calls = tuple(_call(use, results.get(use["id"], {}), has_result=use["id"] in results) for use in uses)
        usage = Usage.from_result(final) if final else None
        # A result can say "success" and still be an error, as when the API rejects the credential.
        outcome = ERROR_RESULT if final.get("is_error") else final.get("subtype", "")
        return cls(calls=calls, outcome=outcome, usage=usage)


def _events(lines: Iterable[str]) -> Iterable[Mapping[str, Any]]:
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def _blocks(event: Mapping[str, Any], event_type: str, block_type: str) -> list[dict[str, Any]]:
    if event.get("type") != event_type:
        return []
    content = event.get("message", {}).get("content")
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict) and block.get("type") == block_type]


def _call(use: Mapping[str, Any], result: Mapping[str, Any], *, has_result: bool) -> ToolCall:
    return ToolCall(
        tool_use_id=use["id"],
        name=use["name"],
        tool_input=use.get("input", {}),
        is_error=bool(result.get("is_error", False)),
        output=_text(result.get("content", "")),
        has_result=has_result,
    )


def _text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""
