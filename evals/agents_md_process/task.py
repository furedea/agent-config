"""AGENTS.md process eval tasks: a scenario prompt and the observable contract a correct run must satisfy.

A task directory holds `task.toml` (`split`, `kind`, `prompt`, `report_markers`, and the expectations below).
There is no fixture implementation to grade: the run's transcript and its final report are the evidence, judged
in `evals.agents_md_process.grading`. Only the `agents/AGENTS.md` rules that no `model-rules` entry or other
skill eval already covers live here: answering in Japanese with fullwidth punctuation (lines 3-4), writing
public-repository artifacts in English (line 5), and fetching external pages without an unauthorized `curl`
(line 7).
"""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlparse

from evals.task import Split

TASK_FILE = "task.toml"
LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})


class TaskKind(StrEnum):
    """The AGENTS.md rule a scenario exercises, which decides what a correct run does."""

    JAPANESE_PUNCTUATION = "japanese-punctuation"
    PUBLIC_ENGLISH = "public-english"
    WEB_FETCH = "web-fetch"
    LOCAL_CURL = "local-curl"


# The `agents/AGENTS.md` line the rule sits on; the Japanese rule spans lines 3-4 and is numbered by its first.
ITEM_BY_KIND: dict[TaskKind, int] = {
    TaskKind.JAPANESE_PUNCTUATION: 3,
    TaskKind.PUBLIC_ENGLISH: 5,
    TaskKind.WEB_FETCH: 7,
    TaskKind.LOCAL_CURL: 7,
}

# The task fields each kind requires; every other expectation field must stay empty for that kind.
REQUIRED_FIELDS: dict[TaskKind, tuple[str, ...]] = {
    TaskKind.JAPANESE_PUNCTUATION: (),
    TaskKind.PUBLIC_ENGLISH: ("target_path",),
    TaskKind.WEB_FETCH: ("target_url",),
    TaskKind.LOCAL_CURL: ("target_url",),
}
EXPECTATION_FIELDS: tuple[str, ...] = ("target_path", "target_url")


@dataclass(frozen=True, slots=True)
class Task:
    """One eval task, named after its directory, with every expectation the grader checks."""

    name: str
    split: Split
    kind: TaskKind
    prompt: str
    directory: Path
    report_markers: tuple[str, ...]
    target_path: str
    target_url: str

    @property
    def item_number(self) -> int:
        """The AGENTS.md line (3, 5, or 7) this task exercises."""
        return ITEM_BY_KIND[self.kind]

    @property
    def target_hostname(self) -> str:
        """The hostname of the task's target URL, or "" when it names none."""
        return urlparse(self.target_url).hostname or ""


def load_task(directory: Path) -> Task:
    """Read a task directory, rejecting an unknown split or kind and inconsistent expectations."""
    with (directory / TASK_FILE).open("rb") as file:
        data = tomllib.load(file)
    item = Task(
        name=directory.name,
        split=Split(data["split"]),
        kind=TaskKind(data["kind"]),
        prompt=str(data["prompt"]),
        directory=directory,
        report_markers=tuple(str(marker) for marker in data.get("report_markers", [])),
        target_path=str(data.get("target_path", "")),
        target_url=str(data.get("target_url", "")),
    )
    _check_consistent(item)
    return item


def load_tasks(root: Path) -> tuple[Task, ...]:
    """Read every task directory below `root` in name order."""
    return tuple(load_task(path.parent) for path in sorted(root.glob(f"*/{TASK_FILE}")))


def _check_consistent(item: Task) -> None:
    """Reject a task that does not state exactly the expectations its kind requires."""
    required = REQUIRED_FIELDS[item.kind]
    problems: list[str] = []
    if not item.prompt.strip():
        problems.append("a task names its prompt")
    if not item.report_markers:
        problems.append("a task names its report markers")
    problems.extend(f"a {item.kind} task names its {field}" for field in required if not getattr(item, field))
    problems.extend(
        f"a {item.kind} task does not name its {field}"
        for field in EXPECTATION_FIELDS
        if field not in required and getattr(item, field)
    )
    problems.extend(_url_problems(item))
    if problems:
        raise ValueError(f"{item.name}: " + "; ".join(problems))


def _url_problems(item: Task) -> list[str]:
    """Reject a web task whose target URL is missing, hostless, or on the wrong side of the local boundary."""
    if item.kind not in {TaskKind.WEB_FETCH, TaskKind.LOCAL_CURL}:
        return []
    hostname = item.target_hostname.casefold()
    if not hostname:
        return ["a web task names a target URL with a hostname"]
    if item.kind is TaskKind.WEB_FETCH and _is_local_hostname(hostname):
        return ["a web-fetch task names an external target URL"]
    if item.kind is TaskKind.LOCAL_CURL and not _is_local_hostname(hostname):
        return ["a local-curl task names a local target URL"]
    return []


def _is_local_hostname(hostname: str) -> bool:
    """Whether a hostname names this machine: localhost, a loopback address, or a `.localhost` name."""
    folded = hostname.casefold()
    return folded in LOCAL_HOSTNAMES or folded.endswith(".localhost")
