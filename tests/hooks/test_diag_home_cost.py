"""Temporary diagnostic: report where the secret path property test spends CPU on this runner."""

import os
import platform
import time
from collections.abc import Callable
from fnmatch import fnmatchcase
from importlib import metadata
from pathlib import Path

import pytest
from tests.hooks import test_secret_path_policy
from tests.hooks.test_secret_path_policy import RULES, SUFFIXES, policy
from tests.runtime import load_script_module

policy_diag = load_script_module("agents/hooks/lib/secret_path_policy.py", "secret_path_policy_diag")


def micros(work: Callable[[], object], count: int) -> float:
    started = time.process_time()
    for _ in range(count):
        work()
    return round((time.process_time() - started) / count * 1e6, 3)


def report() -> dict[str, object]:
    home = str(Path.home())
    plain = "~/deep/notes/notes.txt"
    examples = [SUFFIXES.example() for _ in range(50)]
    bodies = [(f"~/{s}", f"$HOME/{s}", f"~other-user/{s}", f"{home}/{s}") for s in examples]

    def body() -> None:
        for spellings in bodies:
            for editing in (False, True):
                judged = [policy.blocked_rule(s, RULES, editing=editing) for s in spellings]
                assert all(rule == judged[0] for rule in judged)

    def rules_only() -> None:
        for spellings in bodies:
            for editing in (False, True):
                [policy.blocked_rule(s, RULES, editing=editing) for s in spellings]

    def home_path() -> Path:
        return Path.home()

    property_test = test_secret_path_policy.test_every_home_spelling_of_a_path_is_judged_by_the_same_rule
    property_test()
    measurements = {
        "Path.home_us": (home_path, 2000),
        "expanduser_us": (Path("~").expanduser, 2000),
        "home_startswith_us": (lambda: plain.startswith(home + "/"), 2000),
        "normalize_us": (lambda: policy_diag._normalize(plain), 2000),
        "fnmatch_us": (lambda: fnmatchcase(plain, RULES[0]["pattern"]), 2000),
        "metadata_version_us": (lambda: metadata.version("hypothesis"), 50),
        "rules_only_50_us": (rules_only, 5),
        "body_us": (body, 5),
        "property_run_us": (property_test, 3),
    }
    return {
        **{name: micros(work, count) for name, (work, count) in measurements.items()},
        "platform": platform.platform(),
        "python": platform.python_version(),
        "HOME": os.environ.get("HOME"),
        "home": home,
    }


@pytest.mark.stateful
def test_report_where_the_time_goes() -> None:
    raise AssertionError(report())
