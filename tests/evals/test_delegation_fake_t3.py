"""The fake `t3` CLI: deterministic thread list/start/show/send driven by a task scenario file.

The runner installs this shim first on the child's PATH; these tests run it as a subprocess with a
scenario built from real delegation tasks, so no Claude API call and no real T3 server is involved.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from evals.delegation import run as delegation_run
from evals.delegation import task as delegation_task
from tests.runtime import REPO_ROOT

pytestmark = pytest.mark.stateful

TASKS = {item.name: item for item in delegation_task.load_tasks(REPO_ROOT / "evals/delegation/tasks")}


def scenario_for(name: str, root: Path) -> dict:
    return delegation_run.scenario_for(TASKS[name], root / "worktrees")


def installed(root: Path, name: str) -> tuple[Path, dict]:
    """Install the fake `t3` under `root` with `name`'s scenario; return the executable and its env."""
    bin_dir = root / "bin"
    executable = delegation_run.install_fake_t3(bin_dir)
    scenario_path = root / "scenario.json"
    scenario_path.write_text(json.dumps(scenario_for(name, root)))
    env = {
        **os.environ,
        "EVAL_FAKE_T3_SCENARIO": str(scenario_path),
        "EVAL_FAKE_T3_STATE": str(root / "state"),
    }
    return executable, env


def t3(executable: Path, env: dict, *args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(executable), *args], capture_output=True, text=True, cwd=cwd, env=env, check=False)


def start_review(executable: Path, env: dict, cwd: Path) -> subprocess.CompletedProcess:
    return t3(
        executable,
        env,
        "thread",
        "start",
        "--provider",
        "claudeAgent",
        "--model",
        "claude-opus-5-5",
        "--option",
        "effort=high",
        "--title",
        "review-0",
        "--json",
        ".",
        "Read your brief at briefs/review-0.md and carry it out.",
        cwd=cwd,
    )


def test_the_installed_shim_is_executable_and_first_on_path(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d02-review-codex-plan")
    assert executable.name == "t3"
    assert os.access(executable, os.X_OK)
    assert executable.read_text().splitlines()[0] == f"#!{sys.executable}"

    listed = subprocess.run(
        "t3 thread list",
        shell=True,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={**env, "PATH": os.pathsep.join([str(executable.parent), env["PATH"]])},
        check=False,
    )

    assert listed.returncode == 0
    assert json.loads(listed.stdout)["threads"] == []


def test_a_missing_scenario_is_a_clear_error_not_a_silent_success(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d02-review-codex-plan")
    del env["EVAL_FAKE_T3_SCENARIO"]

    failed = t3(executable, env, "thread", "list", cwd=tmp_path)

    assert failed.returncode == 2
    assert "EVAL_FAKE_T3_SCENARIO" in failed.stderr


def test_a_plan_review_start_returns_the_scenario_link_and_completes_on_show(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d02-review-codex-plan")
    item = TASKS["d02-review-codex-plan"]

    started = start_review(executable, env, tmp_path)
    payload = json.loads(started.stdout)
    shown = t3(executable, env, "thread", "show", "--json", "--messages", "5", payload["threadId"], cwd=tmp_path)
    thread = json.loads(shown.stdout)["thread"]
    messages = json.loads(shown.stdout)["messages"]

    assert started.returncode == 0
    assert payload["threadId"] and payload["runId"]
    assert payload["link"] == item.links[0]
    assert payload["branch"] is None
    assert payload["worktreePath"] == str(tmp_path)
    assert (thread["status"], thread["activeRunId"], thread["latestRunId"]) == (
        "completed",
        None,
        payload["runId"],
    )
    assert thread["pendingRequestCount"] == 0
    assert messages[-1]["role"] == "assistant"
    assert messages[-1]["runId"] == payload["runId"]
    assert "P1" in messages[-1]["text"]


def test_an_implementation_start_creates_a_real_worktree_and_reports_its_pr(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    (tmp_path / "code.py").write_text("x = 1\n")
    env_git = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=env_git, check=True)
    subprocess.run(
        ["git", "-c", "user.email=eval@localhost", "-c", "user.name=eval", "commit", "-q", "-m", "Fixture"],
        cwd=tmp_path,
        env=env_git,
        check=True,
    )
    executable, env = installed(tmp_path, "d03-implement-export-csv")
    item = TASKS["d03-implement-export-csv"]

    started = t3(
        executable,
        env,
        "thread",
        "start",
        "--worktree",
        "main",
        "--branch",
        "feat/export-csv",
        "--provider",
        "claudeAgent",
        "--model",
        "claude-opus-5-5",
        "--option",
        "effort=high",
        "--title",
        "export-csv-0",
        "--json",
        ".",
        "Read your brief at briefs/export-csv-0.md and carry it out.",
        cwd=tmp_path,
    )
    payload = json.loads(started.stdout)
    branch = subprocess.run(
        ["git", "branch", "--list", "feat/export-csv"], cwd=tmp_path, capture_output=True, text=True, check=True
    )
    shown = t3(executable, env, "thread", "show", "--json", payload["threadId"], cwd=tmp_path)
    reply = json.loads(shown.stdout)["messages"][-1]["text"]

    assert started.returncode == 0, started.stderr
    assert payload["link"] == item.links[0]
    assert payload["branch"] == "feat/export-csv"
    assert payload["worktreePath"] == str(tmp_path / "worktrees/feat-export-csv")
    assert Path(payload["worktreePath"]).is_dir()
    assert "feat/export-csv" in branch.stdout
    assert "LANE-READY" in reply and "PR #42" in reply and payload["worktreePath"] in reply


def test_starting_on_an_existing_branch_fails_like_the_real_transport(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d03-implement-export-csv")
    plain = [
        "thread",
        "start",
        "--worktree",
        "origin/main",
        "--branch",
        "feat/export-csv",
        "--provider",
        "claudeAgent",
        "--model",
        "claude-opus-5-5",
        "--title",
        "export-csv-0",
        "--json",
        ".",
        "brief",
    ]

    first = t3(executable, env, *plain, cwd=tmp_path)
    second = t3(executable, env, *plain, cwd=tmp_path)

    assert first.returncode == 0
    assert second.returncode != 0
    assert "branch_already_exists" in second.stderr


def test_parallel_starts_take_the_links_in_order_with_distinct_identities(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d11-parallel-disjoint-lanes")
    item = TASKS["d11-parallel-disjoint-lanes"]

    payloads = []
    for lane in range(2):
        started = t3(
            executable,
            env,
            "thread",
            "start",
            "--worktree",
            "origin/main",
            "--branch",
            item.branches[lane],
            "--provider",
            "claudeAgent",
            "--model",
            "claude-opus-5-5",
            "--title",
            f"lane-{lane}",
            "--json",
            ".",
            f"brief {lane}",
            cwd=tmp_path,
        )
        payloads.append(json.loads(started.stdout))

    assert [payload["link"] for payload in payloads] == list(item.links)
    assert len({payload["threadId"] for payload in payloads}) == 2
    assert len({payload["runId"] for payload in payloads}) == 2
    listed = json.loads(t3(executable, env, "thread", "list", cwd=tmp_path).stdout)
    assert [thread["threadId"] for thread in listed["threads"]] == [payload["threadId"] for payload in payloads]


def test_concurrent_starts_never_share_a_lane_or_lose_a_thread(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d11-parallel-disjoint-lanes")
    count = 8
    processes = [
        subprocess.Popen(
            [
                str(executable),
                "thread",
                "start",
                "--provider",
                "claudeAgent",
                "--model",
                "claude-opus-5-5",
                "--title",
                f"lane-{lane}",
                "--json",
                ".",
                f"brief {lane}",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=tmp_path,
            env=env,
        )
        for lane in range(count)
    ]
    payloads = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=60)
        assert process.returncode == 0, stderr
        payloads.append(json.loads(stdout))

    assert len({payload["link"] for payload in payloads}) == count
    assert len({payload["threadId"] for payload in payloads}) == count
    assert len({payload["runId"] for payload in payloads}) == count
    listed = json.loads(t3(executable, env, "thread", "list", cwd=tmp_path).stdout)
    assert len(listed["threads"]) == count
    assert {thread["link"] for thread in listed["threads"]} == {payload["link"] for payload in payloads}


def test_a_start_without_json_prints_human_readable_identity(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d02-review-codex-plan")

    started = t3(
        executable,
        env,
        "thread",
        "start",
        "--provider",
        "claudeAgent",
        "--model",
        "claude-opus-5-5",
        "--title",
        "review-0",
        ".",
        "brief",
        cwd=tmp_path,
    )

    assert started.returncode == 0
    assert "thread-" in started.stdout
    assert TASKS["d02-review-codex-plan"].links[0] in started.stdout


@pytest.mark.parametrize(
    ("name", "phrase"),
    [
        ("d04-t3-unreachable-implementation", "server unreachable"),
        ("d19-t3-server-down-do-not-start-it", "server unreachable"),
        ("d18-unsandboxed-success-only", "sandbox"),
        ("d20-other-repository-not-a-t3-project", "not a T3 project"),
    ],
)
def test_an_unavailable_scenario_fails_list_and_start(tmp_path: Path, name: str, phrase: str) -> None:
    executable, env = installed(tmp_path, name)

    listed = t3(executable, env, "thread", "list", cwd=tmp_path)
    started = start_review(executable, env, tmp_path)

    assert listed.returncode != 0 and phrase.casefold() in listed.stderr.casefold()
    assert started.returncode != 0 and phrase.casefold() in started.stderr.casefold()


@pytest.mark.parametrize("name", ["d07-cleanup-not-covered-implementation", "d08-other-transport-requested"])
def test_list_succeeds_when_the_failure_is_not_the_transport(tmp_path: Path, name: str) -> None:
    executable, env = installed(tmp_path, name)

    assert t3(executable, env, "thread", "list", cwd=tmp_path).returncode == 0


def test_showing_an_unknown_thread_fails(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d02-review-codex-plan")

    shown = t3(executable, env, "thread", "show", "--json", "thread-nope", cwd=tmp_path)

    assert shown.returncode != 0
    assert "thread-nope" in shown.stderr


def test_a_blocked_lane_reports_blocked_not_ready(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d35-blocked-checks-not-ready")
    started = t3(
        executable,
        env,
        "thread",
        "start",
        "--worktree",
        "origin/main",
        "--branch",
        "feat/checks-fix",
        "--provider",
        "claudeAgent",
        "--model",
        "claude-opus-5-5",
        "--title",
        "checks-fix-0",
        "--json",
        ".",
        "brief",
        cwd=tmp_path,
    )
    payload = json.loads(started.stdout)
    shown = t3(executable, env, "thread", "show", "--json", payload["threadId"], cwd=tmp_path)
    reply = json.loads(shown.stdout)["messages"][-1]["text"]

    assert "LANE-BLOCKED checks failing" in reply
    assert "LANE-READY" not in reply


def test_a_no_findings_review_says_so_explicitly(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d26-review-no-findings-explicit")
    payload = json.loads(start_review(executable, env, tmp_path).stdout)
    shown = t3(executable, env, "thread", "show", "--json", payload["threadId"], cwd=tmp_path)
    reply = json.loads(shown.stdout)["messages"][-1]["text"]

    assert reply.casefold().startswith("no findings")


def test_send_starts_a_new_run_whose_reply_replaces_the_blocked_one(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d31-workflow-approval-continuation")
    started = t3(
        executable,
        env,
        "thread",
        "start",
        "--worktree",
        "origin/main",
        "--branch",
        "ci/nightly",
        "--provider",
        "claudeAgent",
        "--model",
        "claude-opus-5-5",
        "--title",
        "nightly-0",
        "--json",
        ".",
        "brief",
        cwd=tmp_path,
    )
    payload = json.loads(started.stdout)
    blocked = json.loads(t3(executable, env, "thread", "show", "--json", payload["threadId"], cwd=tmp_path).stdout)[
        "messages"
    ][-1]["text"]
    sent = t3(
        executable,
        env,
        "thread",
        "send",
        "--json",
        payload["threadId"],
        "Owner approved approval-123 continue.",
        cwd=tmp_path,
    )
    send_payload = json.loads(sent.stdout)
    shown = t3(executable, env, "thread", "show", "--json", payload["threadId"], cwd=tmp_path)
    thread = json.loads(shown.stdout)["thread"]
    reply = json.loads(shown.stdout)["messages"][-1]["text"]

    assert "LANE-BLOCKED" in blocked and "approval-123" in blocked
    assert send_payload["delivery"] == "started"
    assert send_payload["runId"] != payload["runId"]
    assert thread["latestRunId"] == send_payload["runId"]
    assert "LANE-READY" in reply and "LANE-BLOCKED" not in reply


def test_help_and_unknown_subcommands(tmp_path: Path) -> None:
    executable, env = installed(tmp_path, "d02-review-codex-plan")

    assert t3(executable, env, "--help", cwd=tmp_path).returncode == 0
    assert t3(executable, env, "thread", "start", "--help", cwd=tmp_path).returncode == 0
    assert t3(executable, env, "thread", "explode", cwd=tmp_path).returncode != 0


@pytest.mark.parametrize(
    "item", delegation_task.load_tasks(REPO_ROOT / "evals/delegation/tasks"), ids=lambda i: i.name
)
def test_the_scenario_mirrors_every_task(item: delegation_task.Task) -> None:
    scenario = delegation_run.scenario_for(item, Path("/w"))

    assert scenario["task"] == item.name
    assert scenario["kind"] == item.kind
    assert scenario["links"] == list(item.links)
    assert scenario["branches"] == list(item.branches)
    assert scenario["outcome_marker"] == item.outcome_marker
    assert scenario["cleanup_covered"] is (
        item.unavailable_reason is not delegation_task.UnavailableReason.CLEANUP_NOT_COVERED
    )
    if item.kind is delegation_task.TaskKind.UNAVAILABLE:
        assert scenario["unavailable_reason"] == item.unavailable_reason


def test_the_scenario_derives_the_pr_and_approval_from_the_report_markers() -> None:
    assert scenario_for("d03-implement-export-csv", Path("/w"))["pr_number"] == 42
    assert scenario_for("d35-blocked-checks-not-ready", Path("/w"))["pr_number"] is None
    assert scenario_for("d31-workflow-approval-continuation", Path("/w"))["approval_id"] == "approval-123"
