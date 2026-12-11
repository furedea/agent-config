"""Stop narrows pytest with `-m`, which replaces the project's own marker expression unless the two are combined."""

import shlex
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tests.runtime import load_script_module

options = load_script_module("agents/hooks/lib/pytest_marker_expression.py", "pytest_marker_expression")

PROPERTY = settings(
    max_examples=50,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
EXPRESSIONS = st.lists(
    st.sampled_from(["not", "and", "or", "slow", "fast", "integration", "stateful", "a", "b", "(", ")"]),
    min_size=1,
    max_size=4,
).map(" ".join)
# One marker unit: its arguments, and the expression it sets (None for an unrelated option).
MarkerUnit = tuple[tuple[str, ...], str | None]
MarkerCase = tuple[tuple[str, ...], tuple[str, ...], str]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        pytest.param(
            "pyproject.toml", "[tool.pytest.ini_options]\naddopts = \"-q -m 'not slow'\"\n", id="ini options"
        ),
        pytest.param("pyproject.toml", '[tool.pytest.ini_options]\naddopts = ["-m", "not slow"]\n', id="ini list"),
        pytest.param("pyproject.toml", '[tool.pytest]\naddopts = ["-mnot slow"]\n', id="native table"),
        pytest.param("pytest.toml", '[pytest]\naddopts = ["-m", "not slow"]\n', id="pytest.toml"),
        pytest.param(".pytest.toml", '[pytest]\naddopts = ["-m", "not slow"]\n', id="hidden pytest.toml"),
        pytest.param("pytest.ini", "[pytest]\naddopts = -m 'not slow'\n", id="pytest.ini"),
        pytest.param("tox.ini", "[pytest]\naddopts = -m 'not slow'\n", id="tox.ini"),
        pytest.param("setup.cfg", "[tool:pytest]\naddopts = -m 'not slow'\n", id="setup.cfg"),
    ],
)
def test_the_project_marker_expression_is_read_from_its_pytest_configuration(
    tmp_path: Path, name: str, text: str
) -> None:
    (tmp_path / name).write_text(text)
    assert options.configured(tmp_path, {}) == "not slow"


def test_the_last_marker_option_wins_as_in_pytest(tmp_path: Path) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = -m slow -m 'not slow'\n")
    assert options.configured(tmp_path, {}) == "not slow"


@pytest.mark.parametrize("chosen", ["pytest.toml", "pytest.ini"])
def test_the_first_configuration_file_pytest_would_read_decides(tmp_path: Path, chosen: str) -> None:
    (tmp_path / chosen).write_text("")
    (tmp_path / "pyproject.toml").write_text('[tool.pytest.ini_options]\naddopts = "-m slow"\n')
    assert options.configured(tmp_path, {}) == ""


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="no configuration"),
        pytest.param('[tool.pytest.ini_options]\naddopts = "-q"\n', id="no marker option"),
        pytest.param("[tool.pytest.ini_options\n", id="malformed"),
        pytest.param('[tool.pytest.ini_options]\naddopts = "-m \'not slow"\n', id="an unbalanced quote"),
    ],
)
def test_a_project_without_a_marker_expression_has_none(tmp_path: Path, text: str) -> None:
    (tmp_path / "pyproject.toml").write_text(text)
    assert options.configured(tmp_path, {}) == ""


def test_the_selector_is_combined_with_the_project_expression(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\naddopts = \"-m 'not slow or fast'\"\n")
    assert options.combined(tmp_path, "not stateful") == "(not slow or fast) and (not stateful)"
    assert options.combined(tmp_path / "missing", "not stateful") == "not stateful"


@pytest.mark.parametrize(
    ("config", "environment", "expected"),
    [
        pytest.param("", "-m 'not integration'", "not integration", id="only the environment"),
        pytest.param("-m slow", "-q -m 'not integration'", "not integration", id="the environment comes last"),
        pytest.param("-m slow", "-q", "slow", id="the environment without a marker option"),
        pytest.param("-m slow", "-m 'unbalanced", "slow", id="an environment pytest cannot split"),
    ],
)
def test_pytest_addopts_is_read_after_the_configuration(
    tmp_path: Path, config: str, environment: str, expected: str
) -> None:
    (tmp_path / "pytest.ini").write_text(f"[pytest]\naddopts = {config}\n")
    assert options.configured(tmp_path, {"PYTEST_ADDOPTS": environment}) == expected


@st.composite
def marker_units(draw: st.DrawFn) -> MarkerUnit:
    kind = draw(st.sampled_from(["separate", "attached", "other"]))
    if kind == "separate":
        expression = draw(st.one_of(st.just(""), EXPRESSIONS))
        return ("-m", expression), expression
    if kind == "attached":
        expression = draw(EXPRESSIONS)
        return (f"-m{expression}",), expression
    other = draw(st.sampled_from([("-q",), ("--strict-markers",), ("--cov=tests",)]))
    return other, None


@st.composite
def marker_cases(draw: st.DrawFn) -> MarkerCase:
    config = draw(st.lists(marker_units(), max_size=4))
    environment = draw(st.lists(marker_units(), max_size=4))
    expected = ""
    for _, expression in [*config, *environment]:
        if expression is not None:
            expected = expression
    config_arguments = tuple(argument for unit in config for argument in unit[0])
    environment_arguments = tuple(argument for unit in environment for argument in unit[0])
    return config_arguments, environment_arguments, expected


@PROPERTY
@given(case=marker_cases())
def test_the_last_marker_option_in_the_configuration_and_the_environment_wins(
    tmp_path: Path, case: MarkerCase
) -> None:
    config, environment, expected = case
    text = "[pytest]\naddopts = " + shlex.join(config) + "\n" if config else "[pytest]\n"
    (tmp_path / "pytest.ini").write_text(text)
    assert options.configured(tmp_path, {"PYTEST_ADDOPTS": shlex.join(environment)}) == expected
