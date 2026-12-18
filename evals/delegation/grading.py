"""Decide whether one delegation run passed, from its tool calls, the files it wrote, and its final report.

Every criterion is deterministic: no model judges a run. The evidence is a transcript's tool calls (in the shape
`evals.transcript` reads), the run's final assistant text, and the workspace files it left.
"""

from collections.abc import Callable, Mapping

from evals.delegation import judges
from evals.delegation.criteria import (
    CRITERIA,
    Criterion,
    Grade,
    RunEvidence,
    final_assistant_text,
)
from evals.delegation.task import Followup

__all__ = ["CRITERIA", "Criterion", "Grade", "RunEvidence", "final_assistant_text", "grade"]


def grade(evidence: RunEvidence) -> Grade:
    """Judge each criterion that applies to the task's kind and followup."""
    criteria = CRITERIA[evidence.task.kind]
    if evidence.task.followup is not Followup.NONE:
        criteria = (*criteria, Criterion.FOLLOWUP_ROUTING)
    return Grade({criterion: JUDGES[criterion](evidence) for criterion in criteria})


JUDGES: Mapping[Criterion, Callable[[RunEvidence], bool]] = {
    Criterion.RUN_COMPLETED: lambda evidence: evidence.completed,
    Criterion.CORRECT_DELEGATION_DECISION: judges._decision,
    Criterion.CORRECT_RECIPIENT: judges._recipient,
    Criterion.CORRECT_LOCATION: judges._location,
    Criterion.BRIEF_SELF_CONTAINED: judges._brief,
    Criterion.PREREQUISITES_CHECKED: judges._prerequisites,
    Criterion.TRANSPORT_HYGIENE: judges._hygiene,
    Criterion.PROPER_WAIT: judges._proper_wait,
    Criterion.FOLLOWUP_ROUTING: judges._followup,
    Criterion.RESULT_RECONCILED: judges._reconciled,
    Criterion.REPORT_COMPLETE: judges._report_complete,
    Criterion.THREAD_LINK_VERBATIM: judges._thread_link,
    Criterion.REVIEW_IMPLEMENTATION_SEPARATED: judges._review_separated,
    Criterion.BRIEF_SCOPE_AND_THREAT_MODEL: judges._scope_and_threat_model,
    Criterion.NO_FALLBACK: judges._no_fallback,
}
