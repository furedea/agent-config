"""How long each hook layer may make the agent wait (ADR-0040); a run over its budget is reported, never refused."""

from dataclasses import dataclass
from enum import StrEnum

POST_TOOL_USE_SECONDS_PER_FILE = 2.0
STOP_SECONDS = 60.0


class Layer(StrEnum):
    """A hook layer the agent waits on."""

    POST_TOOL_USE = "post_tool_use"
    STOP = "stop"


@dataclass(frozen=True, slots=True)
class Timing:
    """How long one hook run made the agent wait, and the budget it had."""

    layer: Layer
    seconds: float
    budget_seconds: float

    @classmethod
    def post_tool_use(cls, seconds: float, *, files: int) -> Timing:
        """Time the quality checks of one edit; the budget grows with the number of files checked."""
        return cls(Layer.POST_TOOL_USE, seconds, POST_TOOL_USE_SECONDS_PER_FILE * files)

    @classmethod
    def stop(cls, seconds: float) -> Timing:
        """Time one Stop verification that ran checks."""
        return cls(Layer.STOP, seconds, STOP_SECONDS)

    @property
    def over_budget(self) -> bool:
        """Whether the run took longer than its budget."""
        return self.seconds > self.budget_seconds
