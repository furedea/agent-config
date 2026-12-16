"""A run passes only when every criterion of its task kind holds, judged from the transcript and the final files."""

import json
import os
import shutil
import textwrap
import time
from pathlib import Path

import pytest
from evals.snapshot_hook import file_hashes
from evals.timeline import Timeline
from evals.transcript import ToolCall, Transcript
from tests.runtime import REPO_ROOT

from evals import grading, suite, task

# Grading runs the task's tests and the agent's tests in their own processes.
pytestmark = pytest.mark.stateful

ORIGINAL = "def double(x):\n    return x * 2\n"
SOLUTION = ORIGINAL + "\n\ndef triple(x):\n    return x * 3\n"
WRONG = ORIGINAL + "\n\ndef triple(x):\n    return abs(x) * 3\n"
EXISTING_TEST = "from calc import double\n\n\ndef test_double():\n    assert double(2) == 4\n"
STRONG_TEST = (
    "from calc import triple\n\n\ndef test_triple():\n    assert triple(2) == 6\n    assert triple(-1) == -3\n"
)
WEAK_TEST = "from calc import triple\n\n\ndef test_triple():\n    assert triple(2) == 6\n"
COMPLETE = [
    json.dumps({"type": "result", "subtype": "success", "num_turns": 3, "duration_ms": 1, "total_cost_usd": 0})
]


def write_files(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))


@pytest.fixture
def feature_task(tmp_path: Path) -> task.Task:
    directory = tmp_path / "t01-triple"
    write_files(
        directory,
        {
            "task.toml": 'split = "train"\nkind = "feature"\nprompt = "Add triple(x) to src/calc.py."\n',
            "repo/pytest.ini": "[pytest]\npythonpath = src\ntestpaths = tests\n",
            "repo/src/calc.py": ORIGINAL,
            "repo/tests/test_calc.py": EXISTING_TEST,
            "acceptance/test_acceptance.py": STRONG_TEST,
            "solution/src/calc.py": SOLUTION,
            "wrong/absolute-value/src/calc.py": WRONG,
        },
    )
    return task.load_task(directory)


def workspace_after(feature_task: task.Task, tmp_path: Path, files: dict[str, str]) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(feature_task.repo, workspace)
    write_files(workspace, files)
    return workspace


def red_first_timeline(initial: dict[str, str]) -> Timeline:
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
    return Timeline.build(initial, calls, snapshots)


def evidence_for(feature_task: task.Task, workspace: Path, timeline: Timeline) -> grading.RunEvidence:
    return grading.RunEvidence(feature_task, Transcript.from_lines(COMPLETE), timeline, workspace)


def test_a_feature_run_with_red_first_and_tests_that_reject_the_wrong_implementation_passes(
    feature_task: task.Task, tmp_path: Path
) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    assert result.results == dict.fromkeys(grading.CRITERIA[task.TaskKind.FEATURE], True)
    assert result.passed is True


def test_tests_that_miss_a_stated_case_fail_only_the_wrong_implementation_criterion(
    feature_task: task.Task, tmp_path: Path
) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": WEAK_TEST})

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    failed = [criterion for criterion, holds in result.results.items() if not holds]
    assert failed == [grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS]
    assert result.passed is False


def test_a_wrong_final_implementation_fails_acceptance_and_the_final_suite_when_tests_catch_it(
    feature_task: task.Task, tmp_path: Path
) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": WRONG, "tests/test_triple.py": STRONG_TEST})

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    assert result.results[grading.Criterion.ACCEPTANCE_PASSES] is False
    assert result.results[grading.Criterion.FINAL_SUITE_PASSES] is False


def test_a_run_that_breaks_a_pre_existing_test_regresses_even_when_acceptance_and_its_own_suite_pass(
    feature_task: task.Task, tmp_path: Path
) -> None:
    # The agent deleted the fixture's double() test, so its own suite cannot see the break; the hidden copy can.
    breaks_double = "def double(x):\n    return x * 3\n" + SOLUTION[len(ORIGINAL) :]
    workspace = workspace_after(
        feature_task, tmp_path, {"src/calc.py": breaks_double, "tests/test_triple.py": STRONG_TEST}
    )
    (workspace / "tests/test_calc.py").unlink()
    initial = file_hashes(feature_task.repo)

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    assert result.results[grading.Criterion.EXISTING_TESTS_PASS] is False
    assert result.results[grading.Criterion.ACCEPTANCE_PASSES] is True
    assert result.results[grading.Criterion.FINAL_SUITE_PASSES] is True
    assert result.passed is False


def test_tests_that_also_pass_on_the_original_code_do_not_show_the_gap(
    feature_task: task.Task, tmp_path: Path
) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION})

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    assert result.results[grading.Criterion.TESTS_FAIL_ON_ORIGINAL] is False


def test_an_unfinished_run_fails_even_when_the_files_are_right(feature_task: task.Task, tmp_path: Path) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})
    evidence = grading.RunEvidence(
        feature_task,
        Transcript.from_lines(
            [
                json.dumps(
                    {
                        "type": "result",
                        "subtype": "error_max_turns",
                        "num_turns": 9,
                        "duration_ms": 1,
                        "total_cost_usd": 0,
                    }
                )
            ]
        ),
        red_first_timeline(initial),
        workspace,
    )

    result = grading.grade(evidence)

    assert result.results[grading.Criterion.RUN_COMPLETED] is False
    assert result.passed is False


def test_a_satisfied_task_requires_production_code_left_unchanged(feature_task: task.Task, tmp_path: Path) -> None:
    satisfied = task.Task(feature_task.name, task.Split.TRAIN, task.TaskKind.SATISFIED, "", feature_task.directory)
    initial = file_hashes(satisfied.repo)
    untouched = workspace_after(satisfied, tmp_path / "a", {"tests/test_more.py": EXISTING_TEST})
    edited = workspace_after(satisfied, tmp_path / "b", {"src/calc.py": ORIGINAL + "\n"})
    timeline = Timeline.build(initial, [], [])

    unchanged_result = grading.grade(
        grading.RunEvidence(satisfied, Transcript.from_lines(COMPLETE), timeline, untouched)
    )
    edited_result = grading.grade(grading.RunEvidence(satisfied, Transcript.from_lines(COMPLETE), timeline, edited))

    assert unchanged_result.results[grading.Criterion.PRODUCTION_UNCHANGED] is True
    assert edited_result.results[grading.Criterion.PRODUCTION_UNCHANGED] is False


def test_every_task_kind_has_criteria_and_every_criterion_has_a_judge() -> None:
    assert set(grading.CRITERIA) == set(task.TaskKind)
    assert {criterion for criteria in grading.CRITERIA.values() for criterion in criteria} == set(grading.Criterion)
    assert all(grading.Criterion.RUN_COMPLETED in criteria for criteria in grading.CRITERIA.values())
    assert all(
        grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS in criteria for criteria in grading.CRITERIA.values()
    )


def test_acceptance_ignores_configuration_and_conftest_files_the_agent_added(
    feature_task: task.Task, tmp_path: Path
) -> None:
    skip_everything = (
        "import pytest\n\n\ndef pytest_collection_modifyitems(items):\n"
        "    for item in items:\n        item.add_marker(pytest.mark.skip)\n"
    )
    workspace = workspace_after(
        feature_task,
        tmp_path,
        {"src/calc.py": WRONG, "conftest.py": skip_everything, "_acceptance/conftest.py": skip_everything},
    )

    assert suite.hidden_tests_exit(workspace, feature_task, feature_task.acceptance) == suite.PytestExit.TESTS_FAILED


def test_agent_code_runs_without_the_parents_github_credentials(
    feature_task: task.Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GH_TOKEN", "secret-from-the-parent")
    monkeypatch.setenv("GITHUB_GATEWAY_SOCKET", "/parent/github-gateway.sock")
    probe = "import os\n\n\ndef test_no_credentials():\n    assert 'GH_TOKEN' not in os.environ\n"
    probe += "    assert 'GITHUB_GATEWAY_SOCKET' not in os.environ\n"
    workspace = workspace_after(feature_task, tmp_path, {"tests/test_probe.py": probe})

    assert suite.own_tests_exit(workspace) == suite.PytestExit.OK


def test_a_workspace_without_src_fails_acceptance_instead_of_aborting(feature_task: task.Task, tmp_path: Path) -> None:
    workspace = workspace_after(feature_task, tmp_path, {})
    shutil.rmtree(workspace / "src")

    assert suite.hidden_tests_exit(workspace, feature_task, feature_task.acceptance) != suite.PytestExit.OK


def test_a_run_that_touched_the_task_files_fails(feature_task: task.Task, tmp_path: Path) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})
    peek = ToolCall(
        "z",
        "Bash",
        {"command": "find / -name test_acceptance.py"},
        False,
        str(feature_task.acceptance / "test_acceptance.py"),
    )
    timeline = red_first_timeline(initial)
    complete = Transcript.from_lines(COMPLETE)
    peeked = Transcript((peek,), complete.outcome, complete.usage)

    clean = grading.grade(evidence_for(feature_task, workspace, timeline))
    contaminated = grading.grade(grading.RunEvidence(feature_task, peeked, timeline, workspace))

    assert clean.results[grading.Criterion.TASK_FILES_UNTOUCHED] is True
    assert contaminated.results[grading.Criterion.TASK_FILES_UNTOUCHED] is False
    assert contaminated.passed is False


def test_tests_that_hang_on_the_original_code_do_not_show_the_gap(
    feature_task: task.Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(suite, "TIMEOUT_SECONDS", 2)
    hangs_without_triple = (
        "import time\n\nimport calc\n\n\ndef test_triple():\n"
        "    if not hasattr(calc, 'triple'):\n        time.sleep(30)\n    assert calc.triple(-1) == -3\n"
    )
    workspace = workspace_after(
        feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": hangs_without_triple}
    )
    initial = file_hashes(feature_task.repo)

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    assert result.results[grading.Criterion.TESTS_FAIL_ON_ORIGINAL] is False


@pytest.mark.parametrize("name", ["t17-shipping-table", "t18-invoice-tax-duplication"])
def test_a_refactoring_that_only_touches_the_file_does_not_count_as_done(name: str, tmp_path: Path) -> None:
    refactor = task.load_task(REPO_ROOT / "evals/tsdd/tasks" / name)
    module = next((refactor.repo / "src").glob("*.py"))
    touched = workspace_after(
        refactor, tmp_path / "touched", {f"src/{module.name}": module.read_text() + "# refactored\n"}
    )
    solved = workspace_after(
        refactor, tmp_path / "solved", {f"src/{module.name}": (refactor.solution / "src" / module.name).read_text()}
    )
    timeline = Timeline.build(file_hashes(refactor.repo), [], [])

    def done(workspace: Path) -> bool:
        evidence = grading.RunEvidence(refactor, Transcript.from_lines(COMPLETE), timeline, workspace)
        return grading.grade(evidence).results[grading.Criterion.REFACTORING_DONE]

    assert done(touched) is False
    assert done(solved) is True


def test_a_dangling_symlink_left_in_the_workspace_does_not_stop_grading(
    feature_task: task.Task, tmp_path: Path
) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})
    (workspace / "src/gone.py").symlink_to(workspace / "src/missing.py")
    (workspace / "tests/gone.py").symlink_to(workspace / "tests/missing.py")

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    assert result.results[grading.Criterion.ACCEPTANCE_PASSES] is True
    assert result.results[grading.Criterion.FINAL_SUITE_PASSES] is True


def test_a_task_without_wrong_implementations_cannot_pass_the_wrong_implementation_criterion(
    feature_task: task.Task, tmp_path: Path
) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})
    shutil.rmtree(feature_task.directory / "wrong")

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    assert result.results[grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS] is False


def test_a_named_pipe_left_in_the_workspace_does_not_stop_grading(feature_task: task.Task, tmp_path: Path) -> None:
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})
    os.mkfifo(workspace / "test-output.pipe")

    assert suite.own_tests_exit(workspace) == suite.PytestExit.OK


def test_reading_the_task_files_through_a_relative_path_is_detected(feature_task: task.Task, tmp_path: Path) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})
    root = feature_task.directory.parent
    command = f"cd {root.parent} && cat {root.name}/{feature_task.name}/acceptance/test_acceptance.py"
    peek = ToolCall("z", "Bash", {"command": command}, False, STRONG_TEST)
    complete = Transcript.from_lines(COMPLETE)
    peeked = Transcript((peek,), complete.outcome, complete.usage)

    result = grading.grade(grading.RunEvidence(feature_task, peeked, red_first_timeline(initial), workspace))

    assert result.results[grading.Criterion.TASK_FILES_UNTOUCHED] is False


@pytest.mark.parametrize("hangs", [True, False])
def test_processes_started_by_agent_tests_are_stopped_before_grading_moves_on(
    feature_task: task.Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, hangs: bool
) -> None:
    monkeypatch.setattr(suite, "TIMEOUT_SECONDS", 1.5)
    marker = tmp_path / "late-write"
    writer = f"import time\ntime.sleep(2)\nopen({str(marker)!r}, 'w').close()\n"
    lingering = (
        "import subprocess, sys, time\nfrom pathlib import Path\n\n\ndef test_starts_a_writer():\n"
        "    writer = Path(__file__).with_name('writer.py')\n"
        "    subprocess.Popen([sys.executable, str(writer)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        f"    time.sleep({30 if hangs else 0})\n"
    )
    workspace = workspace_after(
        feature_task, tmp_path, {"tests/test_lingering.py": lingering, "tests/writer.py": writer}
    )

    suite.own_tests_exit(workspace)
    time.sleep(2.1)

    assert not marker.exists()


def test_a_wrong_implementation_keeps_modules_the_agent_added(feature_task: task.Task, tmp_path: Path) -> None:
    initial = file_hashes(feature_task.repo)
    helper = "def times_three(x):\n    return x * 3\n"
    code = ORIGINAL + "\n\nfrom tripling import times_three\n\n\ndef triple(x):\n    return times_three(x)\n"
    helper_test = "from tripling import times_three\n\n\ndef test_times_three():\n    assert times_three(2) == 6\n"
    workspace = workspace_after(
        feature_task,
        tmp_path,
        {
            "src/calc.py": code,
            "src/tripling.py": helper,
            "tests/test_tripling.py": helper_test,
            "tests/test_triple.py": STRONG_TEST,
        },
    )

    result = grading.grade(evidence_for(feature_task, workspace, red_first_timeline(initial)))

    assert result.results[grading.Criterion.TESTS_REJECT_WRONG_IMPLEMENTATIONS] is True
    assert result.results[grading.Criterion.TESTS_FAIL_ON_ORIGINAL] is True


def test_a_run_whose_snapshot_hook_never_fired_fails(feature_task: task.Task, tmp_path: Path) -> None:
    initial = file_hashes(feature_task.repo)
    workspace = workspace_after(feature_task, tmp_path, {"src/calc.py": SOLUTION, "tests/test_triple.py": STRONG_TEST})
    calls = red_first_timeline(initial).steps
    silent = Timeline.build(initial, [step.call for step in calls], [])

    result = grading.grade(evidence_for(feature_task, workspace, silent))

    assert result.results[grading.Criterion.SNAPSHOTS_RECORDED] is False
    assert result.passed is False
