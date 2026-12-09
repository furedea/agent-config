"""harness-doctor runs `-m host` on tests/host alone, so the directory and the marker must select the same tests."""

import textwrap

import pytest

pytest_plugins = ["pytester"]

MARKED = "import pytest\n\n@pytest.mark.host\ndef test_reads_this_machine():\n    pass\n"
UNMARKED = "def test_reads_the_source():\n    pass\n"


@pytest.fixture
def suite(pytester: pytest.Pytester) -> pytest.Pytester:
    pytester.makeini("[pytest]\nmarkers =\n    host: checks this machine\n")
    pytester.makeconftest(
        textwrap.dedent(
            """
            from pathlib import Path

            from tests.host_marker import reject_misplaced_host_tests


            def pytest_collection_modifyitems(items):
                reject_misplaced_host_tests(items, Path(__file__).parent / "host")
            """
        )
    )
    (pytester.path / "host").mkdir()
    return pytester


def test_host_tests_in_the_host_directory_are_collected(suite: pytest.Pytester) -> None:
    (suite.path / "host/test_machine.py").write_text(MARKED)
    (suite.path / "test_source.py").write_text(UNMARKED)
    suite.runpytest("-p", "no:cacheprovider", "-m", "host").assert_outcomes(passed=1, deselected=1)


@pytest.mark.parametrize(
    ("path", "source"),
    [
        pytest.param("test_source.py", MARKED, id="a host test the doctor would miss"),
        pytest.param("host/test_machine.py", UNMARKED, id="a source test the doctor would deselect"),
    ],
)
def test_a_test_whose_place_and_host_marker_disagree_stops_collection(
    suite: pytest.Pytester, path: str, source: str
) -> None:
    (suite.path / path).write_text(source)
    result = suite.runpytest("-p", "no:cacheprovider")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([f"*{path}::*"])


def test_the_suite_rejects_a_host_test_outside_tests_host(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\nmarkers =\n    host: checks this machine\n")
    pytester.makeconftest("from tests.conftest import pytest_collection_modifyitems\n")
    (pytester.path / "test_source.py").write_text(MARKED)
    result = pytester.runpytest("-p", "no:cacheprovider")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*test_source.py::*"])
