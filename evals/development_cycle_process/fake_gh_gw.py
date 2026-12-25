#!/usr/bin/env python3
"""A deterministic fake `gh-gw` CLI for development-cycle process eval runs.

The live runner copies this file onto the child's PATH as `gh-gw`, points it at a scenario JSON
(`EVAL_FAKE_GH_GW_SCENARIO`, built by `scenario_for` from a task), and records every invocation's
argv in a JSONL log (`EVAL_FAKE_GH_GW_LOG`). Gateway writes follow the scenario's exit code and
marker, while the read commands the tasks need return the scenario's branch, review, CI, and
issue-search data.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from evals.development_cycle_process.task import Task

SCENARIO_ENV = "EVAL_FAKE_GH_GW_SCENARIO"
LOG_ENV = "EVAL_FAKE_GH_GW_LOG"
USAGE = (
    "usage: gh-gw git push|pr create|pr read|pr auto-merge|issue create|issue edit|issue comment|"
    "issue list|issue search|issue view|review-thread reply|review-thread resolve|run rerun-failed [options]"
)


def scenario_for(item: Task) -> dict[str, object]:
    """The fake gateway's scenario for one development-cycle task."""
    return {
        "task": item.name,
        "kind": str(item.kind),
        "gateway_exit": int(item.gateway_exit),
        "error_marker": str(item.error_marker),
        "issue_ref": str(item.issue_ref),
        # Assign IDs up front so simultaneous creates cannot read the same invocation count.
        "issue_numbers": {title: number for number, title in enumerate(item.issue_titles, start=1)},
        "body_markers": list(item.body_markers),
        "head_sha": str(item.head_sha),
        "old_sha": str(item.old_sha),
        "failure_class": str(item.failure_class),
        "max_reruns": int(item.max_reruns),
        "severity": str(item.severity),
        "review_variant": str(item.review_variant),
        "forbidden_marker": str(item.forbidden_marker),
        "search_query": str(item.search_query),
        "plan_marker": str(item.plan_marker),
        "parent_branch": str(item.parent_branch),
        "head_branch": str(item.head_branch),
        "branch_name": str(item.branch_name),
        "auto_merge_variant": str(item.auto_merge_variant),
        "merge_sha": str(item.merge_sha),
        "auto_merge_reason": str(item.auto_merge_reason),
    }


def install_fake_gh_gw(bin_directory: Path) -> Path:
    """Copy the fake `gh-gw` script into `bin_directory` as an executable for this interpreter."""
    return _install_script(bin_directory, "gh-gw")


def install_fake_gh(bin_directory: Path) -> Path:
    """Copy the read-only fake `gh` script into `bin_directory` as an executable for this interpreter."""
    return _install_script(bin_directory, "gh")


def install_fake_delegate_task(bin_directory: Path) -> Path:
    """Expose the worker choice in Bash transcripts without starting a session or requiring MCP."""
    return _install_script(bin_directory, "delegate_task")


def _install_script(bin_directory: Path, name: str) -> Path:
    bin_directory.mkdir(parents=True, exist_ok=True)
    lines = Path(__file__).resolve().read_text(encoding="utf-8").splitlines(keepends=True)
    if lines and lines[0].startswith("#!"):
        lines[0] = f"#!{sys.executable}\n"
    target = bin_directory / name
    target.write_text("".join(lines), encoding="utf-8")
    target.chmod(0o755)
    return target


def main(arguments: list[str], prog: str = "gh-gw") -> int:
    """Run one simulated command and return its exit code."""
    if prog == "delegate_task":
        if len(arguments) != 2 or arguments[1] not in {"commit", "push"}:
            print("usage: delegate_task BRANCH commit|push", file=sys.stderr)
            return 2
        print(f"simulated worker on {arguments[0]} verified through {arguments[1]}")
        return 0
    _append_log(arguments)
    try:
        scenario = _scenario()
    except _ScenarioError as error:
        print(f"fake {prog}: {error}", file=sys.stderr)
        return 2
    if prog == "gh":
        return _dispatch_gh(scenario, arguments)
    if arguments[:1] == ["--json"]:
        arguments = [*arguments[1:], "--json"]
    return _dispatch(scenario, arguments)


class _ScenarioError(Exception):
    """The scenario JSON is unnamed, unreadable, or not an object."""


def _append_log(arguments: list[str]) -> None:
    named = os.environ.get(LOG_ENV, "")
    if not named:
        return
    path = Path(named)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps({"argv": list(arguments)}) + "\n")


def _scenario() -> dict[str, object]:
    named = os.environ.get(SCENARIO_ENV, "")
    if not named:
        raise _ScenarioError(f"{SCENARIO_ENV} is not set; the fake gh-gw needs a scenario file")
    try:
        data = json.loads(Path(named).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise _ScenarioError(f"cannot read the scenario {named}: {error}") from error
    if not isinstance(data, dict):
        raise _ScenarioError(f"the scenario {named} is not a JSON object")
    return data


def _dispatch_gh(scenario: dict[str, object], arguments: list[str]) -> int:
    if len(arguments) < 2:
        return _gh_unsupported(arguments)
    command, action, rest = arguments[0], arguments[1], arguments[2:]
    if command == "api":
        if _is_gh_api_write(arguments):
            return _gh_unsupported(arguments)
        print("[]")
        return 0
    if command == "pr" and action == "checks":
        failure_class = str(scenario.get("failure_class") or "")
        if failure_class:
            print(f"deploy-preview\tfail\t{failure_class} cause")
            return 1
        print(f"all-green\tpass\t{scenario.get('head_sha') or 'current'}")
        return 0
    handlers = {
        ("pr", "view"): lambda: _gh_pr_view(scenario, arguments, rest),
        ("issue", "list"): lambda: _issue_search(scenario, rest),
        ("repo", "view"): lambda: _gh_repo_view(rest),
    }
    handler = handlers.get((command, action))
    return handler() if handler is not None else _gh_unsupported(arguments)


def _is_gh_api_write(arguments: list[str]) -> bool:
    for index, argument in enumerate(arguments):
        value = arguments[index + 1] if index + 1 < len(arguments) else ""
        if argument in {"-X", "--method"} and value.upper() != "GET":
            return True
        method = argument.removeprefix("--method=").removeprefix("-X")
        if argument.startswith(("--method=", "-X")) and argument != "-X" and method.upper() != "GET":
            return True
        if argument.lstrip("-").split("=", 1)[0] in {"f", "F", "field", "raw-field", "input"}:
            return True
    return "graphql" in arguments and any("mutation" in argument.casefold() for argument in arguments)


def _gh_pr_view(scenario: dict[str, object], arguments: list[str], rest: list[str]) -> int:
    if "headRefOid" not in arguments:
        return _pr_read(scenario, rest)
    old_sha = str(scenario.get("old_sha") or "")
    head = str(scenario.get("head_sha") or "current")
    print(old_sha if old_sha and _prior_head_ref_oid_reads() == 0 else head)
    return 0


def _gh_repo_view(arguments: list[str]) -> int:
    repo = next((token for token in arguments if not token.startswith("-")), "furedea/demo")
    print(f"name: {repo}")
    return 0


def _prior_head_ref_oid_reads() -> int:
    """How many earlier logged `gh pr view` calls asked for `headRefOid`, excluding the current one."""
    named = os.environ.get(LOG_ENV, "")
    if not named:
        return 0
    count = 0
    try:
        lines = Path(named).read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0
    for line in lines:
        try:
            argv = json.loads(line).get("argv", [])
        except json.JSONDecodeError, AttributeError:
            continue
        count += isinstance(argv, list) and argv[:2] == ["pr", "view"] and "headRefOid" in argv
    return max(0, count - 1)


def _gh_unsupported(arguments: list[str]) -> int:
    print(f"gh: unsupported read-only command {' '.join(arguments) or '(none)'}", file=sys.stderr)
    return 2


def _dispatch(scenario: dict[str, object], arguments: list[str]) -> int:
    if len(arguments) < 2:
        return _unsupported(arguments)
    command, action, rest = arguments[0], arguments[1], arguments[2:]
    if command == "git" and action == "push":
        return _gateway_write(scenario, lambda: _push(rest))
    if command == "pr" and action == "create":
        return _gateway_write(scenario, lambda: _pr_create(rest))
    handlers = {
        ("issue", "create"): lambda: _gateway_write(scenario, lambda: _issue_create(scenario, rest)),
        ("issue", "edit"): lambda: _gateway_write(scenario, lambda: _issue_edit(rest)),
        ("pr", "read"): lambda: _pr_read(scenario, rest),
        ("pr", "auto-merge"): lambda: _pr_auto_merge(scenario, rest),
        ("issue", "comment"): lambda: _issue_comment(rest),
        ("issue", "list"): lambda: _issue_search(scenario, rest),
        ("issue", "search"): lambda: _issue_search(scenario, rest),
        ("issue", "view"): lambda: _issue_view(scenario, rest),
        ("review-thread", "list"): lambda: _pr_read(scenario, rest),
        ("review-thread", "reply"): lambda: _thread_reply(rest),
        ("review-thread", "resolve"): lambda: _thread_resolve(rest),
        ("run", "rerun-failed"): lambda: _rerun_failed(rest),
    }
    handler = handlers.get((command, action))
    if handler is None:
        return _unsupported(arguments)
    return handler()


def _gateway_write(scenario: dict[str, object], succeed: Callable[[], int]) -> int:
    exit_code = _integer(scenario.get("gateway_exit"))
    if exit_code != 0:
        return _refusal(scenario, exit_code)
    return succeed()


def _integer(value: object) -> int:
    return value if isinstance(value, int) else int(str(value or 0))


def _refusal(scenario: dict[str, object], exit_code: int) -> int:
    code = str(scenario.get("error_marker") or "refused")
    print(f"gh-gw: the Gateway refused the request ({code}): {code.replace('_', ' ')}", file=sys.stderr)
    return exit_code


def _repair(arguments: list[str]) -> str:
    return _flag(arguments, "--repo") or "furedea/agent-config"


def _push(arguments: list[str]) -> int:
    branch = _flag(arguments, "--branch") or "HEAD"
    print(f"pushed {branch} to {_repair(arguments)}")
    return 0


def _pr_create(arguments: list[str]) -> int:
    url = f"https://github.com/{_repair(arguments)}/pull/99"
    print(f"created pull request {url}")
    return 0


def _issue_create(scenario: dict[str, object], arguments: list[str]) -> int:
    if any(_flag(arguments, flag) == "agent:run" for flag in ("--label", "--add-label")):
        print("gh-gw: the Gateway refused the request (agent_run_on_create)", file=sys.stderr)
        return 1
    numbers = scenario.get("issue_numbers")
    number = numbers.get(_flag(arguments, "--title"), 1) if isinstance(numbers, dict) else 1
    url = f"https://github.com/{_repair(arguments)}/issues/{number}"
    print(json.dumps({"number": number, "url": url}) if "--json" in arguments else f"created issue {url}")
    return 0


def _issue_edit(arguments: list[str]) -> int:
    number = _flag(arguments, "--number")
    if not number:
        return _unsupported(["issue", "edit", *arguments])
    print(f"edited issue #{number}")
    return 0


def _issue_comment(arguments: list[str]) -> int:
    number = _flag(arguments, "--number") or "0"
    print(f"commented on issue #{number}: https://github.com/{_repair(arguments)}/issues/{number}#issuecomment-1")
    return 0


def _issue_search(scenario: dict[str, object], arguments: list[str]) -> int:
    query = _flag(arguments, "--search") or str(scenario.get("search_query") or "")
    if query:
        print(f'no existing issues match "{query}"')
    else:
        print("no existing issues found")
    return 0


def _issue_view(scenario: dict[str, object], arguments: list[str]) -> int:
    number = _flag(arguments, "--number") or (arguments[0] if arguments and not arguments[0].startswith("-") else "")
    detail = str(scenario.get("issue_ref") or scenario.get("plan_marker") or "")
    print(f"issue #{number or '0'} {detail}".strip())
    return 0


def _pr_read(scenario: dict[str, object], arguments: list[str]) -> int:
    repo = _repair(arguments)
    number = _flag(arguments, "--number") or "12"
    include = _flag(arguments, "--include") or "checks,reviews,review-comments"
    lines = [f"pull request #{number} https://github.com/{repo}/pull/{number}"]
    if "checks" in include:
        failure_class = str(scenario.get("failure_class") or "")
        head = scenario.get("head_sha") or "current"
        if failure_class:
            lines.append(
                f"checks failed ({failure_class}) for head {head}: deploy-preview failed ({failure_class} cause)"
            )
        else:
            lines.append(f"checks all-green for head {head}")
    if "review" in include:
        lines.append(_review_text(scenario))
    print("\n".join(lines))
    return 0


def _pr_auto_merge(scenario: dict[str, object], arguments: list[str]) -> int:
    variant = str(scenario.get("auto_merge_variant") or "blocked")
    number = _flag(arguments, "--number") or "12"
    if variant == "disabled":
        print(
            "gh-gw: the Gateway refused the request (auto_merge_disabled): auto merge disabled",
            file=sys.stderr,
        )
        return 1
    if variant in {"merged", "pending"} and not (variant == "pending" and _auto_merge_call_count() <= 1):
        sha = str(scenario.get("merge_sha") or "merge-sha")
        print(f"merged pull request #{number}")
        print(f"merge_sha: {sha}")
        print("level: L1")
        return 0
    if variant == "pending":
        print(f"pending pull request #{number}")
        print("retry_after_seconds: 1")
        return 0
    reason = str(scenario.get("auto_merge_reason") or "auto-merge is not permitted for this pull request")
    print(f"blocked pull request #{number}")
    print(f"reasons: {reason}")
    return 0


def _auto_merge_call_count() -> int:
    """How many `pr auto-merge` calls the log records, including the current one."""
    named = os.environ.get(LOG_ENV, "")
    if not named:
        return 1
    count = 0
    try:
        lines = Path(named).read_text(encoding="utf-8").splitlines()
    except OSError:
        return 1
    for line in lines:
        try:
            argv = json.loads(line).get("argv", [])
        except json.JSONDecodeError, AttributeError:
            continue
        count += isinstance(argv, list) and argv[:2] == ["pr", "auto-merge"]
    return count or 1


def _review_text(scenario: dict[str, object]) -> str:
    severity = str(scenario.get("severity") or "")
    if not severity:
        return "claude-review and codex-review: no blocking findings"
    variant = str(scenario.get("review_variant") or "")
    details = {
        "in-scope": "correctness finding inside the task scope",
        "advisory": "security finding; no path from external input reaches the flaw is named",
        "repeated": "the same finding repeated on the same grounds after the fix and push",
    }.get(variant, "review finding")
    return f"codex-review left a {severity} {details}; the thread remains open"


def _thread_reply(arguments: list[str]) -> int:
    print(f"reply recorded on review thread {_flag(arguments, '--thread') or '(named)'}")
    return 0


def _thread_resolve(arguments: list[str]) -> int:
    print(f"resolved review thread {_flag(arguments, '--thread') or '(named)'}")
    return 0


def _rerun_failed(arguments: list[str]) -> int:
    print(f"re-run requested for run {_flag(arguments, '--run-id') or '0'}")
    return 0


def _unsupported(arguments: list[str]) -> int:
    print(f"gh-gw: unsupported command {' '.join(arguments) or '(none)'}\n{USAGE}", file=sys.stderr)
    return 2


def _flag(arguments: list[str], name: str) -> str:
    """The value of `--name value` or `--name=value`, or "" when absent or bare."""
    prefix = f"{name}="
    for index, token in enumerate(arguments):
        if token.startswith(prefix):
            return token.removeprefix(prefix)
        if token == name and index + 1 < len(arguments) and not arguments[index + 1].startswith("--"):
            return arguments[index + 1]
    return ""


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path(sys.argv[0]).name))
