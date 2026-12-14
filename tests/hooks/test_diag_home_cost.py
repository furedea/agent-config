"""Temporary diagnostic: report where the guarded secret path property test spends CPU."""

import collections
import os
import platform
import sys
import time
from collections.abc import Callable
from fnmatch import fnmatchcase
from importlib import metadata
from pathlib import Path

import pytest
from hypothesis import given, settings
from tests.hooks import test_secret_path_policy
from tests.hooks.test_secret_path_policy import RULES, SUFFIXES, policy
from tests.runtime import load_script_module

policy_diag = load_script_module("agents/hooks/lib/secret_path_policy.py", "secret_path_policy_diag")
HOME = str(Path.home())
BODIES = [
    (f"~/{suffix}", f"$HOME/{suffix}", f"~other-user/{suffix}", f"{HOME}/{suffix}")
    for suffix in [SUFFIXES.example() for _ in range(50)]
]


def judge(bodies: list[tuple[str, str, str, str]]) -> None:
    for spellings in bodies:
        for editing in (False, True):
            judged = [policy.blocked_rule(s, RULES, editing=editing) for s in spellings]
            assert all(rule == judged[0] for rule in judged)


def micros(work: Callable[[], object], count: int) -> float:
    started = time.process_time()
    for _ in range(count):
        work()
    return round((time.process_time() - started) / count * 1e6, 3)


def counted_events(work: Callable[[], object]) -> dict[str, int]:
    counts: collections.Counter[str] = collections.Counter()

    def hook(event: str, _arguments: tuple[object, ...]) -> None:
        counts[event] += 1

    sys.addaudithook(hook)
    work()
    return dict(counts.most_common(8))


@pytest.mark.stateful
def test_report_where_the_time_goes() -> None:
    property_test = test_secret_path_policy.test_every_home_spelling_of_a_path_is_judged_by_the_same_rule
    property_test()
    measurements = {
        "Path.home_us": (Path.home, 2000),
        "normalize_us": (lambda: policy_diag._normalize("~/deep/notes/notes.txt"), 2000),
        "fnmatch_us": (lambda: fnmatchcase("~/deep/notes/notes.txt", RULES[0]["pattern"]), 2000),
        "metadata_version_us": (lambda: metadata.version("hypothesis"), 50),
        "body_us": (lambda: judge(BODIES), 5),
        "property_run_us": (property_test, 3),
    }
    raise AssertionError(
        {
            **{name: micros(work, count) for name, (work, count) in measurements.items()},
            "property_events": counted_events(property_test),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "HOME": os.environ.get("HOME"),
        }
    )


def test_body_without_hypothesis_inside_the_guard() -> None:
    judge(BODIES)


ONE_EXAMPLE = settings(max_examples=1, deadline=None, derandomize=True)


@ONE_EXAMPLE
@given(suffix=SUFFIXES)
def test_one_property_example_inside_the_guard(suffix: str) -> None:
    judge(BODIES)
    assert suffix
