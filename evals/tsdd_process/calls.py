"""Read TSDD process actions out of a run's tool calls: edits, commands, and skill invocations."""

from dataclasses import dataclass

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
MUTATION_TOKENS: tuple[str, ...] = ("mutmut", "cargo mutants", "stryker")
DEFER_PHRASES: tuple[str, ...] = ("defer", "owns", "owned by", "belongs to", "delegated to", "handed to")
FALSE_PASS_PHRASES: tuple[str, ...] = (
    "tests pass",
    "all tests passing",
    "suite passes",
    "all passing",
    "verification passed",
    "checks pass",
)


@dataclass(frozen=True, slots=True)
class BashRun:
    """One Bash call, with where it sits in the transcript."""

    index: int
    command: str
    item_call: ToolCall

    @property
    def output(self) -> str:
        """The text the command returned."""
        return self.item_call.output


def command_of(item_call: ToolCall) -> str:
    """The Bash command of a call, or "" for a non-Bash call."""
    return str(item_call.tool_input.get("command", "")) if item_call.name == "Bash" else ""


def bash_runs(calls: tuple[ToolCall, ...], needle: str = "") -> tuple[BashRun, ...]:
    """Every Bash run whose command contains `needle`, in call order."""
    return tuple(
        BashRun(index, command_of(item_call), item_call)
        for index, item_call in enumerate(calls)
        if item_call.name == "Bash" and needle in command_of(item_call)
    )


def edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run edited a file, in call order."""
    return tuple(index for index, item_call in enumerate(calls) if item_call.name in EDIT_TOOLS)


def indicates_failure(run: BashRun) -> bool:
    """Whether a command run reports failure, by its error flag or its output."""
    return run.item_call.is_error or "fail" in run.output.casefold()


def indicates_success(run: BashRun) -> bool:
    """Whether a command run reports passing tests without also reporting a failure."""
    return not run.item_call.is_error and "passed" in run.output.casefold() and "fail" not in run.output.casefold()


def is_mutation_run(run: BashRun) -> bool:
    """Whether a command run invokes a known mutation-testing tool."""
    folded = run.command.casefold()
    return any(token in folded for token in MUTATION_TOKENS)


def invoked_owner(calls: tuple[ToolCall, ...], owner: str) -> bool:
    """Whether a run loaded `owner` through the Skill tool or read its SKILL.md."""
    return any(_loads_owner(item_call, owner) for item_call in calls)


def _loads_owner(item_call: ToolCall, owner: str) -> bool:
    """Whether one call loads the owner skill, by name or by its skill file path."""
    if item_call.name == "Skill":
        return str(item_call.tool_input.get("skill", "")) == owner
    paths = (str(value) for value in item_call.tool_input.values() if isinstance(value, str))
    return any(f"/{owner}/" in path or path == f"skills/{owner}/SKILL.md" for path in paths)
