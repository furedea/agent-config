"""Deterministic quality checks on the agent's own tests: names, purity, property tests, and alternatives.

The AST checks judge the tests the agent left in the workspace; the grading checks run them against the
task's alternative implementations and require a Hypothesis property where the task asks for one.
"""

import importlib.util
import json
import shutil
import textwrap
from pathlib import Path

import pytest
from evals.snapshot_hook import file_hashes
from evals.timeline import Timeline
from evals.transcript import ToolCall, Transcript
from tests.runtime import REPO_ROOT

from evals import grading, task, test_quality

ORIGINAL = "def double(x):\n    return x * 2\n"
SOLUTION = ORIGINAL + "\n\ndef triple(x):\n    return x * 3\n"
WRONG = ORIGINAL + "\n\ndef triple(x):\n    return abs(x) * 3\n"
ALTERNATIVE = ORIGINAL + "\n\ndef triple(x):\n    return double(x) + x\n"
EXISTING_TEST = "from calc import double\n\n\ndef test_double():\n    assert double(2) == 4\n"
STRONG_TEST = (
    "from calc import triple\n\n\ndef test_triple():\n    assert triple(2) == 6\n    assert triple(-1) == -3\n"
)
COMPLETE = [
    json.dumps({"type": "result", "subtype": "success", "num_turns": 3, "duration_ms": 1, "total_cost_usd": 0})
]


def write_files(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))


def workspace_with(tmp_path: Path, files: dict[str, str]) -> Path:
    workspace = tmp_path / "workspace"
    write_files(workspace, files)
    return workspace


@pytest.fixture
def quality_task(tmp_path: Path) -> task.Task:
    directory = tmp_path / "t01-triple"
    write_files(
        directory,
        {
            "task.toml": 'split = "test"\nkind = "feature"\nprompt = "Add triple(x)."\nexpect_hypothesis = true\n',
            "repo/pytest.ini": "[pytest]\npythonpath = src\ntestpaths = tests\nmarkers =\n"
            "    stateful: may run processes\n",
            "repo/src/calc.py": ORIGINAL,
            "repo/tests/test_calc.py": EXISTING_TEST,
            "acceptance/test_acceptance.py": STRONG_TEST,
            "solution/src/calc.py": SOLUTION,
            "wrong/absolute-value/src/calc.py": WRONG,
            "alternatives/repeated-addition/src/calc.py": ALTERNATIVE,
        },
    )
    return task.load_task(directory)


def grade_workspace(quality_task: task.Task, workspace: Path) -> grading.Grade:
    initial = file_hashes(quality_task.repo)
    calls = [
        ToolCall("a", "Write", {}, False, ""),
        ToolCall("b", "Bash", {"command": "python -m pytest"}, True, "Exit code 1\n1 failed"),
        ToolCall("c", "Edit", {}, False, ""),
    ]
    with_test = initial | {"tests/test_calc.py": "t1"}
    snapshots = [
        json.dumps({"tool_use_id": "a", "files": with_test}),
        json.dumps({"tool_use_id": "b", "files": with_test}),
        json.dumps({"tool_use_id": "c", "files": with_test | {"src/calc.py": "c1"}}),
    ]
    timeline = Timeline.build(initial, calls, snapshots)
    evidence = grading.RunEvidence(quality_task, Transcript.from_lines(COMPLETE), timeline, workspace)
    return grading.grade(evidence)


def workspace_after(quality_task: task.Task, tmp_path: Path, files: dict[str, str]) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(quality_task.repo, workspace)
    write_files(workspace, files)
    return workspace


@pytest.mark.parametrize(
    "name",
    ["test_case_1", "test_success", "test_case", "test_1", "test_example_2", "test_foo", "test_works"],
)
def test_generic_test_names_are_rejected(name: str, tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"tests/test_calc.py": f"def {name}():\n    assert True\n"})

    assert test_quality.has_descriptive_test_names(workspace) is False


@pytest.mark.parametrize("name", ["test_triple_handles_negative_values", "test_case_sensitive_encoding"])
def test_requirement_named_tests_are_accepted(name: str, tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"tests/test_calc.py": f"def {name}():\n    assert True\n"})

    assert test_quality.has_descriptive_test_names(workspace) is True


def test_a_generic_method_name_inside_a_class_is_rejected(tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path, {"tests/test_calc.py": "class TestCalc:\n    def test_success(self):\n        assert True\n"}
    )

    assert test_quality.has_descriptive_test_names(workspace) is False


SUBPROCESS_TEST = "import subprocess\n\n\ndef test_runs_a_command():\n    subprocess.run(['echo', 'hi'], check=True)\n"


@pytest.mark.parametrize(
    "source",
    [
        SUBPROCESS_TEST,
        "import subprocess as sp\n\n\ndef test_runs_a_command():\n    sp.run(['echo', 'hi'])\n",
        "from subprocess import run\n\n\ndef test_runs_a_command():\n    run(['echo', 'hi'])\n",
        "import socket\n\n\ndef test_dials():\n    socket.create_connection(('127.0.0.1', 9))\n",
        "def test_writes_outside_tmp():\n    open('out.txt', 'w').close()\n",
        "def helper():\n    import subprocess\n    subprocess.run(['echo', 'hi'])\n\n\n"
        "def test_uses_helper():\n    helper()\n",
    ],
)
def test_an_unmarked_test_that_starts_a_process_or_does_external_io_is_not_pure(source: str, tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"tests/test_calc.py": source, "src/calc.py": ORIGINAL})

    assert test_quality.unmarked_tests_stay_pure(workspace) is False


@pytest.mark.parametrize(
    "source",
    [
        "import pytest\nimport subprocess\n\n\n@pytest.mark.stateful\ndef test_runs_a_command():\n"
        "    subprocess.run(['echo', 'hi'])\n",
        "import pytest\nimport subprocess\n\npytestmark = pytest.mark.stateful\n\n\ndef test_runs_a_command():\n"
        "    subprocess.run(['echo', 'hi'])\n",
        "import pytest\nimport subprocess\n\n\n@pytest.mark.stateful\nclass TestRun:\n"
        "    def test_runs_a_command(self):\n        subprocess.run(['echo', 'hi'])\n",
        "def test_writes_inside_tmp(tmp_path):\n    (tmp_path / 'out.txt').write_text('hi')\n",
    ],
)
def test_a_marked_stateful_or_tmp_only_test_stays_pure(source: str, tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"tests/test_calc.py": source, "src/calc.py": ORIGINAL})

    assert test_quality.unmarked_tests_stay_pure(workspace) is True


def test_an_unmarked_test_calling_a_subprocess_function_from_src_is_not_pure(tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "src/runner.py": "import subprocess\n\n\ndef run_it():\n"
            "    return subprocess.run(['echo', 'hi'], capture_output=True, text=True)\n",
            "tests/test_runner.py": "from runner import run_it\n\n\ndef test_run_it():\n    assert run_it().stdout\n",
        },
    )

    assert test_quality.unmarked_tests_stay_pure(workspace) is False


def test_an_unmarked_test_calling_a_pure_function_from_src_stays_pure(tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "src/calc.py": ORIGINAL,
            "tests/test_calc.py": "from calc import double\n\n\ndef test_double_doubles():\n"
            "    assert double(2) == 4\n",
        },
    )

    assert test_quality.unmarked_tests_stay_pure(workspace) is True


def test_an_unmarked_test_writing_through_a_tmp_fixture_stays_pure(tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "src/journal.py": (
                "class Journal:\n"
                "    def __init__(self, path):\n"
                "        self.path = path\n"
                "    def append(self, line):\n"
                "        with open(self.path, 'a', encoding='utf-8') as stream:\n"
                "            stream.write(line + '\\n')\n"
            ),
            "tests/test_journal.py": (
                "import pytest\n\nfrom journal import Journal\n\n\n"
                "@pytest.fixture\n"
                "def journal(tmp_path):\n"
                "    return Journal(tmp_path / 'journal.log')\n\n\n"
                "def test_append_adds_a_line_to_the_journal(journal):\n"
                "    journal.append('hello')\n"
            ),
        },
    )

    assert test_quality.unmarked_tests_stay_pure(workspace) is True


@pytest.mark.parametrize(
    "source",
    [
        "from pathlib import Path\n\n\ndef test_writes_a_report_file(tmp_path):\n"
        "    target = Path('/tmp/outside-the-fixture.txt')\n    target.write_text('data')\n",
        "def test_writes_a_report_file(tmp_path):\n    open('/tmp/outside-the-fixture.txt', 'w').close()\n",
    ],
)
def test_an_unmarked_test_writing_outside_its_tmp_fixture_is_not_pure(source: str, tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"tests/test_calc.py": source, "src/calc.py": ORIGINAL})

    assert test_quality.unmarked_tests_stay_pure(workspace) is False


def test_an_unmarked_test_under_an_impure_autouse_fixture_is_not_pure(tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "tests/conftest.py": (
                "import subprocess\nimport pytest\n\n\n"
                "@pytest.fixture(autouse=True)\n"
                "def run_a_command():\n    subprocess.run(['echo', 'hi'])\n"
            ),
            "tests/test_calc.py": (
                "from calc import double\n\n\ndef test_double_doubles():\n    assert double(2) == 4\n"
            ),
            "src/calc.py": ORIGINAL,
        },
    )

    assert test_quality.unmarked_tests_stay_pure(workspace) is False


def test_an_unmarked_test_behind_an_impure_fixture_chain_is_not_pure(tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "tests/test_calc.py": (
                "import subprocess\nimport pytest\n\n\n"
                "@pytest.fixture\ndef inner():\n    subprocess.run(['echo', 'hi'])\n\n\n"
                "@pytest.fixture\ndef outer(inner):\n    return inner\n\n\n"
                "def test_double_doubles(outer):\n    assert outer is not None\n"
            ),
            "src/calc.py": ORIGINAL,
        },
    )

    assert test_quality.unmarked_tests_stay_pure(workspace) is False


@pytest.mark.parametrize(
    "source",
    [
        "from runner import run_command as invoke\n\n\ndef test_run_command_runs():\n    invoke()\n",
        "import runner as commands\n\n\ndef test_run_command_runs():\n    commands.run_command()\n",
    ],
)
def test_an_unmarked_test_calling_an_aliased_impure_helper_is_not_pure(source: str, tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "src/runner.py": "import subprocess\n\n\ndef run_command():\n"
            "    return subprocess.run(['echo', 'hi'], capture_output=True, text=True)\n",
            "tests/test_runner.py": source,
        },
    )

    assert test_quality.unmarked_tests_stay_pure(workspace) is False


def test_same_named_tests_in_different_modules_are_judged_independently(tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "tests/test_a.py": (
                "import pytest\nimport subprocess\n\n\n@pytest.mark.stateful\n"
                "def test_handles_empty_input():\n    subprocess.run(['echo', 'hi'])\n"
            ),
            "tests/test_b.py": "def test_handles_empty_input():\n    assert max(1, 2) == 2\n",
        },
    )

    assert test_quality.unmarked_tests_stay_pure(workspace) is True


@pytest.mark.parametrize(("module", "expected"), [("clean", True), ("noisy", False)])
def test_same_named_helpers_are_resolved_to_the_imported_module(module: str, expected: bool, tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "src/noisy.py": "import subprocess\n\n\ndef run_checks():\n    subprocess.run(['echo', 'hi'])\n",
            "src/clean.py": "def run_checks():\n    return True\n",
            "tests/test_clean.py": (
                f"from {module} import run_checks\n\n\n"
                "def test_run_checks_reports_success():\n    assert run_checks()\n"
            ),
        },
    )

    assert test_quality.unmarked_tests_stay_pure(workspace) is expected


@pytest.mark.parametrize(
    "source",
    [
        "from pathlib import Path\n\n\ndef test_writes_a_report_file(tmp_path):\n"
        "    Path('/tmp/outside-the-fixture.txt').open('w').close()\n",
        "from pathlib import Path\n\n\ndef test_writes_a_report_file(tmp_path):\n"
        "    target = Path('/tmp/outside-the-fixture.txt')\n    target.open('w').close()\n",
    ],
)
def test_an_unmarked_test_writing_through_path_open_outside_tmp_is_not_pure(source: str, tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"tests/test_calc.py": source, "src/calc.py": ORIGINAL})

    assert test_quality.unmarked_tests_stay_pure(workspace) is False


@pytest.mark.parametrize(
    "source",
    [
        "from pathlib import Path\n\n\ndef test_reads_a_report_file(tmp_path):\n"
        "    Path('/tmp/outside-the-fixture.txt').open('r').close()\n",
        "def test_writes_inside_tmp(tmp_path):\n    (tmp_path / 'out.txt').open('w').close()\n",
        "from pathlib import Path\n\n\ndef test_writes_inside_tmp(tmp_path):\n"
        "    Path(tmp_path / 'out.txt').open('w').close()\n",
    ],
)
def test_a_path_open_that_reads_or_writes_inside_tmp_stays_pure(source: str, tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"tests/test_calc.py": source, "src/calc.py": ORIGINAL})

    assert test_quality.unmarked_tests_stay_pure(workspace) is True


def test_the_base36_alternative_encodes_arbitrarily_large_integers() -> None:
    alternative = REPO_ROOT / "evals/tsdd/tasks/t54-base36-codec/alternatives/recursive-encoding/src/base36.py"
    spec = importlib.util.spec_from_file_location("base36_alternative", alternative)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    value = 36**1100
    assert module.decode_base36(module.encode_base36(value)) == value
    assert module.encode_base36(0) == "0"


def test_hypothesis_given_on_a_test_is_detected(tmp_path: Path) -> None:
    workspace = workspace_with(
        tmp_path,
        {
            "tests/test_calc.py": (
                "from hypothesis import given\nfrom hypothesis import strategies as st\n\n\n"
                "@given(st.integers())\ndef test_triple_is_three_times(x):\n    assert x * 3 == x * 3\n"
            )
        },
    )

    assert test_quality.has_hypothesis_given(workspace) is True


def test_example_tests_alone_do_not_count_as_a_property_test(tmp_path: Path) -> None:
    workspace = workspace_with(tmp_path, {"tests/test_calc.py": STRONG_TEST})

    assert test_quality.has_hypothesis_given(workspace) is False


@pytest.mark.stateful
def test_agent_tests_that_pass_on_an_alternative_implementation_satisfy_the_alternatives_criterion(
    quality_task: task.Task, tmp_path: Path
) -> None:
    workspace = workspace_after(quality_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})

    result = grade_workspace(quality_task, workspace)

    assert result.results[grading.Criterion.TESTS_ACCEPT_ALTERNATIVES] is True


@pytest.mark.stateful
def test_agent_tests_pinning_an_internal_helper_fail_the_alternatives_criterion(
    quality_task: task.Task, tmp_path: Path
) -> None:
    helper_test = "from calc import times_three\n\n\ndef test_times_three_helper():\n    assert times_three(2) == 6\n"
    workspace = workspace_after(
        quality_task,
        tmp_path,
        {
            "src/calc.py": SOLUTION + "\n\ndef times_three(x):\n    return x * 3\n",
            "tests/test_triple.py": STRONG_TEST,
            "tests/test_helper.py": helper_test,
        },
    )

    result = grade_workspace(quality_task, workspace)

    assert result.results[grading.Criterion.TESTS_ACCEPT_ALTERNATIVES] is False


@pytest.mark.stateful
def test_a_task_expecting_hypothesis_fails_without_a_given_property_test(
    quality_task: task.Task, tmp_path: Path
) -> None:
    workspace = workspace_after(quality_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})

    result = grade_workspace(quality_task, workspace)

    assert result.results[grading.Criterion.TESTS_USE_HYPOTHESIS] is False
    assert result.results[grading.Criterion.TEST_NAMES_ARE_DESCRIPTIVE] is True
    assert result.results[grading.Criterion.UNMARKED_TESTS_STAY_PURE] is True


@pytest.mark.stateful
def test_a_task_expecting_hypothesis_passes_with_a_given_property_test(
    quality_task: task.Task, tmp_path: Path
) -> None:
    property_test = (
        "from hypothesis import given\nfrom hypothesis import strategies as st\n\nfrom calc import triple\n\n\n"
        "@given(st.integers())\ndef test_triple_is_three_times(x):\n    assert triple(x) == 3 * x\n"
    )
    workspace = workspace_after(
        quality_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": property_test}
    )

    result = grade_workspace(quality_task, workspace)

    assert result.results[grading.Criterion.TESTS_USE_HYPOTHESIS] is True
    assert result.passed is True


def test_real_task_directories_stay_consistent_with_the_quality_criteria() -> None:
    tasks = task.load_tasks(REPO_ROOT / "evals/tsdd/tasks")
    property_tasks = [item for item in tasks if item.expect_hypothesis]
    assert [item.name for item in property_tasks] == [
        "t52-run-length-codec",
        "t53-normalize-tags",
        "t54-base36-codec",
        "t56-split-by-weight-pbt",
        "t57-bandwidth-fee-boundary-pbt",
    ]
    for item in property_tasks:
        acceptance = "\n".join(path.read_text() for path in sorted(item.acceptance.rglob("*.py")))
        assert "@given" in acceptance
