"""The gh option scanner recovers the words as spelled, in every spelling pflag accepts, and refuses the rest."""

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tests.runtime import load_script_module

gh_options = load_script_module("agents/hooks/lib/gh_options.py", "gh_options")

PROPERTY = settings(
    max_examples=25,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

TABLE = gh_options.OptionTable(
    frozenset({"--title", "--label", "-t", "-l"}), frozenset({"--draft", "--json", "-d", "-j"})
)
# One spelled unit: its words, the (option, value) pairs it sets, its positionals, and the flags it sets.
Spelled = tuple[tuple[str, ...], tuple[tuple[str, str], ...], tuple[str, ...], frozenset[str]]
ScanCase = tuple[tuple[str, ...], tuple[tuple[str, str], ...], tuple[str, ...], frozenset[str], str, bool]


@st.composite
def values(draw: st.DrawFn) -> str:
    """A value word whose first character is never `=` or `-`, so an attached short spelling keeps it whole.

    The tail is a list of sampled characters rather than `st.text`: materialising a text strategy builds
    Hypothesis's full Unicode charmap on first draw when no cache exists yet, which alone can blow the
    pure-test CPU budget on a fresh CI checkout. The set of tails drawn is the same either way.
    """
    head = draw(st.sampled_from("abcxyz019._"))
    tail = draw(st.lists(st.sampled_from("abcxyz019._="), max_size=7).map("".join))
    return head + tail


POSITIONALS = st.one_of(values(), st.just("-"))


@st.composite
def spelled_unit(draw: st.DrawFn) -> Spelled:
    kind = draw(st.sampled_from(["long-flag", "long-value", "short-flags", "short-value", "positional"]))
    if kind == "long-flag":
        name = draw(st.sampled_from(["--draft", "--json"]))
        return (name,), (), (), frozenset({name})
    if kind == "long-value":
        name = draw(st.sampled_from(["--title", "--label"]))
        value = draw(values())
        if draw(st.booleans()):
            return (name, value), ((name, value),), (), frozenset()
        return (f"{name}={value}",), ((name, value),), (), frozenset()
    if kind == "short-flags":
        letters = draw(st.sampled_from(["d", "j", "dj", "jd"]))
        return (f"-{letters}",), (), (), frozenset(f"-{letter}" for letter in letters)
    if kind == "short-value":
        prefix = draw(st.sampled_from(["", "d", "j", "dj"]))
        letter = draw(st.sampled_from("tl"))
        name = f"-{letter}"
        value = draw(values())
        spelling = draw(st.sampled_from(["separate", "attached", "attached-equals"]))
        word = f"-{prefix}{letter}"
        if spelling == "separate":
            words = (word, value)
        elif spelling == "attached":
            words = (word + value,)
        else:
            words = (word + "=" + value,)
        return words, ((name, value),), (), frozenset(f"-{letter}" for letter in prefix)
    value = draw(POSITIONALS)
    return (value,), (), (value,), frozenset()


@st.composite
def scan_case(draw: st.DrawFn) -> ScanCase:
    units = draw(st.lists(spelled_unit(), max_size=6))
    words = tuple(word for unit in units for word in unit[0])
    options = tuple(option for unit in units for option in unit[1])
    positionals = [value for unit in units for value in unit[2]]
    flags = frozenset().union(*(unit[3] for unit in units)) if units else frozenset()
    unknown = draw(st.sampled_from(["--nope", "--nope=1", "-z", "-dz"]))
    terminated = draw(st.booleans())
    if terminated:
        tail = draw(st.lists(st.sampled_from(["--title", "--draft=x", "-t", "-z", "plain", "-"]), max_size=3))
        words += ("--", *tail)
        positionals += tail
    return words, options, tuple(positionals), flags, unknown, terminated


@PROPERTY
@given(case=scan_case())
def test_scan_recovers_the_spelled_words_and_refuses_an_unknown_option(case: ScanCase) -> None:
    words, expected_options, expected_positionals, expected_flags, unknown, terminated = case
    spelled = tuple(gh_options.Word(word, word) for word in words)
    scan = gh_options.scan(spelled, TABLE)
    assert [(name, word.value) for name, word in scan.options] == list(expected_options)
    assert [word.value for word in scan.positionals] == list(expected_positionals)
    assert expected_flags <= scan.flags
    if terminated:
        return
    with pytest.raises(gh_options.UnclassifiableError):
        gh_options.scan((*spelled, gh_options.Word(unknown, unknown)), TABLE)
