"""P4 of #73: a prohibition survives every transformation the command guard claims to understand.

Each deny prefix must still be denied, and each ask prefix must still ask, after the command is
wrapped, quoted, run through a shell -c script, or handed to the shell builtin, in any combination.
Every prefix is checked in fixed spellings that together use each kind of transformation, so a regression in one rule
cannot hide behind the others; Hypothesis then combines the transformations at random across all prefixes.
"""

import json
import os
import shlex
from collections.abc import Callable
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tests.hooks.command_wrappers import WRAPPERS
from tests.runtime import REPO_ROOT, load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
pytestmark = [pytest.mark.usefixtures("isolated_project"), pytest.mark.stateful]

POLICY_ENV = (
    "AGENT_COMMAND_PERMISSIONS",
    "AGENT_ALLOWED_COMMAND_RULES",
    "AGENT_FORBIDDEN_COMMAND_RULES",
    "AGENT_GH_POLICY",
    "AGENT_TRUSTED_OWNERS",
    "AGENT_SECRET_CONTENT_PATTERNS",
    "AGENT_PROJECT_DIR",
    "CLAUDE_PROJECT_DIR",
)


@pytest.fixture(autouse=True)
def cached_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    """Load each unchanged policy once per test, avoiding subprocess validation for every spelling."""
    original = guard.policies
    cached: dict[tuple[object, ...], guard.Policy] = {}

    def policies(kind: str, directory: Path) -> guard.Policy:
        key = (kind, directory, Path.cwd(), *(os.environ.get(name) for name in POLICY_ENV))
        if key not in cached:
            cached[key] = original(kind, directory)
        return cached[key]

    monkeypatch.setattr(guard, "policies", policies)


PREFIXES = json.loads((REPO_ROOT / "agents/command_permissions.json").read_text())["rules"]
DENY = [tuple(rule["prefix"]) for rule in PREFIXES if rule["decision"] == "deny"]
ASK = [tuple(rule["prefix"]) for rule in PREFIXES if rule["decision"] == "ask"]
# A bare `bash -c` holds no script to read, so the guard asks before it can apply the deny prefix.
# These prefixes are tested with a harmless script after them, which is the form they govern.
SHELL_PROGRAMS = frozenset({"bash", "sh", "zsh"})
HARMLESS_SCRIPT = "true"

PROPERTY = settings(
    max_examples=100,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

SHELLS = ["bash", "sh", "zsh", "/bin/bash"]
QUOTE_STYLES = ["single", "double", "bare"]
BUILTIN_RUNNER = "ev" + "al"
Spelling = tuple[str, int]


def wrap_with(wrapper: str) -> Callable[[str], str]:
    return lambda command: f"{wrapper} {command}"


def run_in_shell(shell: str) -> Callable[[str], str]:
    return lambda command: f"{shell} -c {shlex.quote(command)}"


def run_by_builtin(command: str) -> str:
    return f"{BUILTIN_RUNNER} {shlex.quote(command)}"


def verdict(kind: str, command: str) -> str:
    return guard.decide(kind, {"tool_input": {"command": command}}).decision


def quoted(words: tuple[str, ...], styles: list[str]) -> str:
    """The words with each one single-quoted, double-quoted, or left bare."""
    pieces = [
        {"single": f"'{word}'", "double": f'"{word}"', "bare": word}[style]
        for word, style in zip(words, styles, strict=True)
    ]
    return " ".join(pieces)


def representative(prefix: tuple[str, ...]) -> tuple[str, ...]:
    """The prefix as a complete command: a shell prefix gets the script it would run."""
    return (*prefix, HARMLESS_SCRIPT) if prefix[0] in SHELL_PROGRAMS else prefix


def fixed_spellings(prefix: tuple[str, ...], rotation: int) -> list[Spelling]:
    """Spellings of the prefix command that together use every quote style and every kind of layer.

    Each spelling comes with how many wrapper-like layers hide it from the provider: none, a wrapper alone, a
    negated shell script, and the builtin running a wrapper that runs a shell script. `rotation` picks the wrappers,
    shells, and quote styles, so the prefixes of one list meet each of them in turn.
    """
    words = representative(prefix)
    styles = [QUOTE_STYLES[(rotation + index) % len(QUOTE_STYLES)] for index in range(len(words))]
    plain = quoted(words, styles)
    first, second = WRAPPERS[rotation % len(WRAPPERS)], WRAPPERS[(rotation + 1) % len(WRAPPERS)]
    first_shell, second_shell = SHELLS[rotation % len(SHELLS)], SHELLS[(rotation + 1) % len(SHELLS)]
    wrapped = wrap_with(first)("/usr/bin/" + quoted(words, ["single"] * len(words)))
    negated_script = "! " + run_in_shell(first_shell)(quoted(words, ["double"] * len(words)))
    nested = run_by_builtin(wrap_with(second)(run_in_shell(second_shell)(plain)))
    return [(plain, 0), (wrapped, 1), (negated_script, 2), (nested, 3)]


@st.composite
def spellings(draw: st.DrawFn, prefix: tuple[str, ...]) -> Spelling:
    """A spelling of the prefix command and how many wrapper-like layers hide it from the provider."""
    words = representative(prefix)
    styles = draw(st.lists(st.sampled_from(QUOTE_STYLES), min_size=len(words), max_size=len(words)))
    command = quoted(words, styles)
    if draw(st.booleans()):
        command = f"/usr/bin/{command}"
    layers: list[Callable[[str], str]] = draw(
        st.lists(
            st.one_of(
                st.sampled_from(WRAPPERS).map(wrap_with),
                st.sampled_from(SHELLS).map(run_in_shell),
                st.just(run_by_builtin),
            ),
            max_size=3,
        )
    )
    for layer in layers:
        command = layer(command)
    negated = draw(st.booleans())
    return (f"! {command}" if negated else command), len(layers) + negated


def rotated(prefixes: list[tuple[str, ...]]) -> list:
    """Each prefix with its place in the list as its rotation."""
    return [pytest.param(rotation, prefix, id=" ".join(prefix)) for rotation, prefix in enumerate(prefixes)]


def check_deny(spelling: Spelling) -> None:
    command, _ = spelling
    assert verdict("forbidden", command) == "deny", command


def check_ask(spelling: Spelling) -> None:
    command, layers = spelling
    expected = "ask" if layers else "allow"
    assert verdict("allowed", command) == expected, command


@pytest.mark.parametrize(("rotation", "prefix"), rotated(DENY))
def test_a_deny_prefix_is_denied_in_every_kind_of_spelling(rotation: int, prefix: tuple[str, ...]) -> None:
    for spelling in fixed_spellings(prefix, rotation):
        check_deny(spelling)


@pytest.mark.parametrize(("rotation", "prefix"), rotated(ASK))
def test_an_ask_prefix_behind_every_kind_of_wrapper_or_script_asks(rotation: int, prefix: tuple[str, ...]) -> None:
    for spelling in fixed_spellings(prefix, rotation):
        check_ask(spelling)


@PROPERTY
@given(prefix=st.sampled_from(DENY), data=st.data())
def test_a_deny_prefix_is_denied_in_any_combination_of_spellings(prefix: tuple[str, ...], data: st.DataObject) -> None:
    check_deny(data.draw(spellings(prefix)))


@PROPERTY
@given(prefix=st.sampled_from(ASK), data=st.data())
def test_an_ask_prefix_behind_any_combination_of_wrappers_and_scripts_asks(
    prefix: tuple[str, ...], data: st.DataObject
) -> None:
    check_ask(data.draw(spellings(prefix)))


def policy_without(prefix: tuple[str, ...], path: Path) -> Path:
    policy = json.loads((REPO_ROOT / "agents/command_permissions.json").read_text())
    policy["rules"] = [rule for rule in policy["rules"] if tuple(rule["prefix"]) != prefix]
    path.write_text(json.dumps(policy))
    return path


@pytest.mark.parametrize("prefix", [DENY[0], ("bash", "-c"), ("rm", "-rf")], ids=" ".join)
def test_a_policy_that_lost_a_deny_prefix_turns_its_check_red(
    prefix: tuple[str, ...], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_COMMAND_PERMISSIONS", str(policy_without(prefix, tmp_path / "policy.json")))
    with pytest.raises(AssertionError):
        test_a_deny_prefix_is_denied_in_every_kind_of_spelling(0, prefix)


@pytest.mark.parametrize("prefix", [ASK[0], ("rm",)], ids=" ".join)
def test_a_policy_that_lost_an_ask_prefix_turns_its_check_red(
    prefix: tuple[str, ...], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_COMMAND_PERMISSIONS", str(policy_without(prefix, tmp_path / "policy.json")))
    with pytest.raises(AssertionError):
        test_an_ask_prefix_behind_every_kind_of_wrapper_or_script_asks(0, prefix)
