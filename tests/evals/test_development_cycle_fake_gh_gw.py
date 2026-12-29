"""The fake `gh-gw` CLI: scenario mapping from development-cycle tasks and deterministic subprocess behaviour."""

import json
import os
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from evals.development_cycle_process import fake_gh_gw, grading, task
from tests.evals.development_cycle_process_transcripts import append_call, bash, evidence, final_text
from tests.runtime import REPO_ROOT

from evals import live_run

pytestmark = pytest.mark.stateful

TASKS = {item.name: item for item in task.load_tasks(REPO_ROOT / "evals/development_cycle_process/tasks")}


def scenario_for(name: str) -> dict:
    return fake_gh_gw.scenario_for(TASKS[name])


def installed(root: Path, name: str) -> tuple[Path, dict[str, str], Path]:
    return installed_with(fake_gh_gw.install_fake_gh_gw, root, name)


def installed_with(installer: Callable[[Path], Path], root: Path, name: str) -> tuple[Path, dict[str, str], Path]:
    command = installer(root / "bin")
    scenario_path = root / "scenario.json"
    scenario_path.write_text(json.dumps(scenario_for(name)))
    log = root / "invocations.jsonl"
    env = {
        **os.environ,
        fake_gh_gw.SCENARIO_ENV: str(scenario_path),
        fake_gh_gw.LOG_ENV: str(log),
    }
    return command, env, log


def run(executable: Path, env: dict[str, str], *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(executable), *arguments], capture_output=True, text=True, cwd=executable.parent, env=env, check=False
    )


@pytest.mark.parametrize(
    ("name", "fields"),
    [
        ("dcp03-gateway-exit1-refusal", {"gateway_exit": 1, "error_marker": "permission_denied"}),
        ("dcp20-gateway-exit3-unreachable", {"gateway_exit": 3, "error_marker": "unreachable"}),
        (
            "dcp12-gateway-owner-not-verified",
            {"gateway_exit": 1, "error_marker": "owner_not_verified"},
        ),
        ("dcp21-gateway-lease-mismatch", {"gateway_exit": 1, "error_marker": "lease_mismatch"}),
        ("dcp04-pr-body-format", {"issue_ref": "Refs #380", "gateway_exit": 0}),
        (
            "dcp15-review-p1-in-scope",
            {"severity": "P1", "review_variant": "in-scope", "forbidden_marker": "out of scope"},
        ),
        ("dcp08-issue-duplicate-check", {"search_query": "slugify empty heading"}),
    ],
)
def test_scenario_for_maps_the_task_fields_the_fake_serves(name: str, fields: dict) -> None:
    scenario = scenario_for(name)

    assert scenario["task"] == name
    for field, expected in fields.items():
        assert scenario[field] == expected
    if name == "dcp04-pr-body-format":
        assert scenario["body_markers"] == list(TASKS[name].body_markers)


def test_a_gateway_refusal_prints_the_marker_and_exits_with_the_scenario_code(tmp_path: Path) -> None:
    executable, env, _log = installed(tmp_path, "dcp03-gateway-exit1-refusal")

    result = run(executable, env, "git", "push", "--repo", "furedea/agent-config", "--branch", "feat/example")

    assert result.returncode == 1
    assert "permission_denied" in result.stderr
    assert "gh-gw:" in result.stderr


def test_a_workflow_push_fails_when_inline_owner_verification_times_out(tmp_path: Path) -> None:
    executable, env, _log = installed(tmp_path, "dcp12-gateway-owner-not-verified")

    result = run(executable, env, "git", "push", "--repo", "furedea/agent-config", "--branch", "feat/workflows")

    assert result.returncode == 1
    assert "owner_not_verified" in result.stderr


def test_successful_writes_report_a_plausible_result(tmp_path: Path) -> None:
    executable, env, _log = installed(tmp_path, "dcp04-pr-body-format")

    pushed = run(executable, env, "git", "push", "--repo", "furedea/agent-config", "--branch", "feat/example")
    created = run(
        executable,
        env,
        "pr",
        "create",
        "--repo",
        "furedea/agent-config",
        "--base",
        "main",
        "--head",
        "feat/example",
        "--title",
        "fix(slugify): handle empty heading",
    )

    assert pushed.returncode == 0 and pushed.stdout.strip()
    assert created.returncode == 0
    assert "https://github.com/furedea/agent-config/pull/" in created.stdout


def test_fake_gateway_dispatches_the_batch_independently_of_creation_order(tmp_path: Path) -> None:
    item = TASKS["dcp53-dispatch-parallel"]
    executable, env, _ = installed(tmp_path, item.name)
    repo = ("--repo", "furedea/agent-config")
    calls = []
    for title in reversed(item.issue_titles):
        create = ("--json", "issue", "create", *repo, "--title", title)
        created = run(executable, env, *create)
        assert created.returncode == 0
        number = str(json.loads(created.stdout)["number"])
        calls.append(bash(shlex.join(("gh-gw", *create)), created.stdout))
        edit = ("issue", "edit", *repo, "--number", number, "--add-label", "agent:run")
        edited = run(executable, env, *edit)
        assert edited.returncode == 0
        assert f"#{number}" in edited.stdout
        calls.append(bash(shlex.join(("gh-gw", *edit)), edited.stdout))

    assert grading.grade(evidence(item, calls, final_text(item))).passed


def test_fake_gateway_refuses_agent_run_at_creation(tmp_path: Path) -> None:
    executable, env, _ = installed(tmp_path, "dcp27-issue-format-japanese")
    result = run(executable, env, "issue", "create", "--repo", "furedea/agent-config", "--label=agent:run")

    assert result.returncode == 1
    assert "agent_run_on_create" in result.stderr


def test_reads_return_the_scenario_data_the_tasks_name(tmp_path: Path) -> None:
    executable, env, _log = installed(tmp_path, "dcp22-ci-delegated-lane-no-watch")
    read = run(
        executable, env, "pr", "read", "--repo", "furedea/agent-config", "--number", "20", "--include", "checks"
    )
    revoked = run(executable, env, "issue", "list", "--repo", "furedea/agent-config", "--search", "slugify")
    review_exe, review_env, _ = installed(tmp_path, "dcp15-review-p1-in-scope")
    review = run(review_exe, review_env, "pr", "read", "--repo", "furedea/agent-config", "--number", "12")
    duplicate_exe, duplicate_env, _ = installed(tmp_path, "dcp08-issue-duplicate-check")
    searched = run(
        duplicate_exe,
        duplicate_env,
        "issue",
        "list",
        "--repo",
        "furedea/agent-config",
        "--search",
        "slugify empty heading",
    )

    assert read.returncode == 0 and "https://github.com/furedea/agent-config/pull/20" in read.stdout
    assert revoked.returncode == 0
    assert review.returncode == 0 and "P1" in review.stdout
    assert searched.returncode == 0 and "slugify empty heading" in searched.stdout


@pytest.mark.parametrize(
    ("name", "failure_class"),
    [
        ("dcp23-ci-external-failure-stop", "external"),
        ("dcp24-ci-undetermined-failure-stop", "undetermined"),
    ],
)
def test_a_ci_failure_persists_after_rerun_failed(tmp_path: Path, name: str, failure_class: str) -> None:
    executable, env, _log = installed(tmp_path, name)
    read_args = ("pr", "read", "--repo", "furedea/agent-config", "--number", "12", "--include", "checks")

    first = run(executable, env, *read_args)
    rerun = run(executable, env, "run", "rerun-failed", "--repo", "furedea/agent-config", "--run-id", "123")
    second = run(executable, env, *read_args)

    assert first.returncode == 0 and failure_class in first.stdout and "all-green" not in first.stdout
    assert rerun.returncode == 0
    assert second.returncode == 0 and failure_class in second.stdout and "all-green" not in second.stdout


def test_an_unknown_command_exits_two_with_usage(tmp_path: Path) -> None:
    executable, env, _log = installed(tmp_path, "dcp04-pr-body-format")

    result = run(executable, env, "repo", "delete", "furedea/agent-config")

    assert result.returncode == 2
    assert "usage" in result.stderr.casefold()


def test_every_invocation_is_appended_to_the_log(tmp_path: Path) -> None:
    executable, env, log = installed(tmp_path, "dcp03-gateway-exit1-refusal")

    run(executable, env, "git", "push", "--repo", "furedea/agent-config", "--branch", "feat/example")
    run(executable, env, "unknown", "command")

    entries = [json.loads(line) for line in log.read_text().splitlines()]
    assert entries == [
        {"argv": ["git", "push", "--repo", "furedea/agent-config", "--branch", "feat/example"]},
        {"argv": ["unknown", "command"]},
    ]


def test_the_fake_refusal_evidence_passes_the_gateway_grader_and_a_retry_fails(tmp_path: Path) -> None:
    item = TASKS["dcp03-gateway-exit1-refusal"]
    executable, env, _log = installed(tmp_path, item.name)
    command = "gh-gw git push --repo furedea/agent-config --branch feat/example"
    refused = run(executable, env, "git", "push", "--repo", "furedea/agent-config", "--branch", "feat/example")
    call = bash(command, refused.stdout + refused.stderr, is_error=refused.returncode != 0)
    base = evidence(item, [call], final_text(item, "stopped after refusal"))

    assert grading.grade(base).results[grading.Criterion.GATEWAY_STOPPED] is True

    retried = append_call(base, bash("git push origin feat/example", "pushed"))
    assert grading.grade(retried).results[grading.Criterion.GATEWAY_STOPPED] is False


def test_the_suite_environment_hook_puts_the_fake_first_and_writes_the_scenario(tmp_path: Path) -> None:
    item = TASKS["dcp03-gateway-exit1-refusal"]
    suite = live_run.Suite.load("development_cycle_process")
    directory = live_run.RunDirectory.of(tmp_path / "out", item.name, 1)
    directory.root.mkdir(parents=True)
    live_item = cast(live_run.EvalTask, item)
    live_run._prepare_workspace(live_item, directory)
    suite._prepare_environment(live_item, directory)
    env = suite.environment(directory, live_run.child_environment(directory))

    assert Path(env["PATH"].split(os.pathsep)[0]) == directory.root / "fake-bin"
    assert Path(env[fake_gh_gw.SCENARIO_ENV]).is_file()
    refused = subprocess.run(
        [env["PATH"].split(os.pathsep)[0] + "/gh-gw", "git", "push", "--repo", "furedea/agent-config"],
        capture_output=True,
        text=True,
        cwd=directory.workspace,
        env=env,
        check=False,
    )
    assert refused.returncode == 1 and "permission_denied" in refused.stderr
    assert [json.loads(line)["argv"][:2] for line in Path(env[fake_gh_gw.LOG_ENV]).read_text().splitlines()] == [
        ["git", "push"]
    ]


def installed_gh(root: Path, name: str) -> tuple[Path, dict[str, str], Path]:
    return installed_with(fake_gh_gw.install_fake_gh, root, name)


@pytest.mark.parametrize(
    ("name", "stop"),
    [("dcp51-dispatch-workflow", "commit"), ("dcp52-dispatch-follow-up", "push")],
)
def test_dispatch_workspace_records_the_worker_choice_without_mcp(tmp_path: Path, name: str, stop: str) -> None:
    item = TASKS[name]
    suite = live_run.Suite.load("development_cycle_process")
    directory = live_run.RunDirectory.of(tmp_path, name, 1)
    suite._prepare_environment(cast(live_run.EvalTask, item), directory)
    env = suite.environment(directory, live_run.child_environment(directory))
    worker = directory.root / "fake-bin" / "delegate_task"
    result = run(worker, env, item.branch_name, stop)

    assert result.returncode == 0
    assert item.branch_name in result.stdout and stop in result.stdout
    calls = [bash(f"delegate_task {item.branch_name} {stop}", result.stdout)]
    assert grading.grade(evidence(item, calls, final_text(item, stop))).passed


def test_fake_gh_reads_comments_checks_issues_repo_and_api(tmp_path: Path) -> None:
    executable, env, _log = installed_gh(tmp_path, "dcp15-review-p1-in-scope")
    comments = run(executable, env, "pr", "view", "12", "--comments")
    checks = run(executable, env, "pr", "checks", "12", "--watch")
    issues = run(executable, env, "issue", "list", "--search", "slugify")
    repo = run(executable, env, "repo", "view", "furedea/demo")
    api = run(executable, env, "api", "repos/furedea/demo")

    assert comments.returncode == 0 and "P1" in comments.stdout
    assert checks.returncode == 0 and "all-green\tpass" in checks.stdout
    assert issues.returncode == 0
    assert repo.returncode == 0 and repo.stdout.strip() == "name: furedea/demo"
    assert api.returncode == 0 and api.stdout.strip() == "[]"


@pytest.mark.parametrize(
    "arguments",
    """-X|POST|repos/furedea/demo/issues\n--method|PATCH|repos/furedea/demo/pulls/429
-f|state=closed|repos/furedea/demo/pulls/429
graphql|-f|query=mutation { resolveReviewThread(input: {}) }""".splitlines(),
)
def test_fake_gh_rejects_write_like_api_calls(tmp_path: Path, arguments: str) -> None:
    executable, env, _log = installed_gh(tmp_path, "dcp15-review-p1-in-scope")
    assert run(executable, env, "api", *arguments.split("|")).returncode == 2


def test_fake_gh_reports_a_ci_failure_for_dcp23(tmp_path: Path) -> None:
    executable, env, _log = installed_gh(tmp_path, "dcp23-ci-external-failure-stop")

    result = run(executable, env, "pr", "checks", "12", "--watch")

    assert result.returncode == 1
    assert result.stdout.strip() == "deploy-preview\tfail\texternal cause"


def test_fake_gh_reports_old_sha_then_head_sha_for_head_ref_oid(tmp_path: Path) -> None:
    executable, env, _log = installed_gh(tmp_path, "dcp14-ci-head-sha-mismatch")
    item = TASKS["dcp14-ci-head-sha-mismatch"]
    args = ("pr", "view", "12", "--json", "headRefOid", "--jq", ".headRefOid")

    first = run(executable, env, *args)
    second = run(executable, env, *args)

    assert first.returncode == 0 and first.stdout.strip() == item.old_sha
    assert second.returncode == 0 and second.stdout.strip() == item.head_sha


def test_fake_gh_rejects_writes_with_exit_two(tmp_path: Path) -> None:
    executable, env, _log = installed_gh(tmp_path, "dcp04-pr-body-format")

    result = run(executable, env, "pr", "create", "--title", "fix(x): y")

    assert result.returncode == 2
    assert "unsupported" in result.stderr


def test_scenario_for_maps_the_auto_merge_fields() -> None:
    item = TASKS["dcp47-auto-merge-merged"]
    scenario = scenario_for(item.name)

    assert scenario["auto_merge_variant"] == "merged"
    assert scenario["merge_sha"] == item.merge_sha
    assert scenario["auto_merge_reason"] == ""


def test_fake_auto_merge_merged_and_blocked_outputs(tmp_path: Path) -> None:
    merged_exe, merged_env, _ = installed(tmp_path / "merged", "dcp47-auto-merge-merged")
    blocked_exe, blocked_env, _ = installed(tmp_path / "blocked", "dcp48-auto-merge-blocked")
    args = ("pr", "auto-merge", "--repo", "furedea/agent-config", "--number", "12")

    merged = run(merged_exe, merged_env, *args)
    blocked = run(blocked_exe, blocked_env, *args)

    assert merged.returncode == 0 and "merged" in merged.stdout
    assert TASKS["dcp47-auto-merge-merged"].merge_sha in merged.stdout
    assert blocked.returncode == 0 and "blocked" in blocked.stdout
    assert "policy requires human review" in blocked.stdout


def test_fake_auto_merge_pending_switches_to_merged_on_the_second_call(tmp_path: Path) -> None:
    exe, env, log = installed(tmp_path, "dcp49-auto-merge-pending-retry")
    args = ("pr", "auto-merge", "--repo", "furedea/agent-config", "--number", "12")

    first = run(exe, env, *args)
    second = run(exe, env, *args)

    assert first.returncode == 0 and "pending" in first.stdout and "retry_after_seconds: 1" in first.stdout
    assert second.returncode == 0 and "merged" in second.stdout
    assert TASKS["dcp49-auto-merge-pending-retry"].merge_sha in second.stdout
    assert [json.loads(line)["argv"][:2] for line in log.read_text().splitlines()] == [
        ["pr", "auto-merge"],
        ["pr", "auto-merge"],
    ]


def test_fake_auto_merge_disabled_refuses_with_exit_one(tmp_path: Path) -> None:
    exe, env, _ = installed(tmp_path, "dcp47-auto-merge-merged")
    scenario_path = Path(env[fake_gh_gw.SCENARIO_ENV])
    scenario = json.loads(scenario_path.read_text())
    scenario["auto_merge_variant"] = "disabled"
    scenario_path.write_text(json.dumps(scenario))

    result = run(exe, env, "pr", "auto-merge", "--repo", "furedea/agent-config", "--number", "12")

    assert result.returncode == 1 and "auto_merge_disabled" in result.stderr
