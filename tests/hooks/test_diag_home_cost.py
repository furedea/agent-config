"""Temporary diagnostic: measure the guarded cost of the secret path property test on this runner."""

import sys
import time
import warnings
from collections.abc import Callable
from pathlib import Path

import pytest
from tests.hooks import test_secret_path_policy
from tests.hooks.test_secret_path_policy import RULES, SUFFIXES, policy

HOME = str(Path.home())
BODIES = [
    (f"~/{suffix}", f"$HOME/{suffix}", f"~other-user/{suffix}", f"{HOME}/{suffix}")
    for suffix in [SUFFIXES.example() for _ in range(50)]
]
PROPERTY = test_secret_path_policy.test_every_home_spelling_of_a_path_is_judged_by_the_same_rule
PROPERTY()


def judge() -> None:
    for spellings in BODIES:
        for editing in (False, True):
            judged = [policy.blocked_rule(s, RULES, editing=editing) for s in spellings]
            assert all(rule == judged[0] for rule in judged)


def seconds(work: Callable[[], object]) -> float:
    started = time.process_time()
    work()
    return round(time.process_time() - started, 4)


def announce(name: str, work: Callable[[], object]) -> None:
    measured = seconds(work)
    warnings.warn(
        f"DIAGNOSTIC {name} internal={measured} python={sys.version}",
        UserWarning,
        stacklevel=1,
    )


def test_probe_property() -> None:
    announce("property", PROPERTY)


def test_probe_judge() -> None:
    announce("judge", judge)


def test_probe_calibration() -> None:
    announce("calibration", lambda: [None for _ in range(200_000)])


@pytest.mark.stateful
def test_probe_reference_stateful() -> None:
    announce("property-stateful", PROPERTY)
