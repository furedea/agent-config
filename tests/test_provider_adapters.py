"""Behavior every provider hook adapter shares, exercised through each real entry point."""

import json
import shutil
from pathlib import Path

import pytest

from tests.runtime import REPO_ROOT, CliRunner, load_script_module

# The shebang of the managed hooks, which the chain runs in its own process.
MANAGED_SHEBANG = "#!/usr/bin/env -S python3 -IB"
PROVIDERS = ("codex", "devin", "dsh", "hermes", "pi")


def script(provider: str) -> str:
    return f"agents/{provider}/hooks/hook_adapter.py"


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    root = tmp_path / "harness"
    home.mkdir()
    rules = root / ".claude/hooks/rules"
    rules.mkdir(parents=True)
    shutil.copyfile(REPO_ROOT / "agents/hooks/rules/write_protected_paths.json", rules / "write_protected_paths.json")
    shutil.copyfile(REPO_ROOT / "agents/hooks/rules/secret_path_policy.json", rules / "secret_path_policy.json")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("AGENT_HARNESS_ROOT", str(root))
    for name in ("AGENT_WRITE_PROTECTED_PATHS", "AGENT_SECRET_PATH_POLICY", "DEVIN_PROJECT_DIR"):
        monkeypatch.delenv(name, raising=False)
    return root


@pytest.fixture
def state(isolated_project: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Audit logging refuses a state directory inside the working tree it describes.
    path = isolated_project.parent / (isolated_project.name + "-state")
    monkeypatch.setenv("XDG_STATE_HOME", str(path))
    return path


def audit_rows(state: Path) -> list[dict]:
    logs = sorted((state / "agent-harness/audit").rglob("*.jsonl"))
    return [json.loads(line) for path in logs for line in path.read_text().splitlines()]


@pytest.mark.stateful
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize(
    "case",
    [("command", {"command": "cat .env"}), ("patch", {"file_path": "~/.ssh/config"})],
)
@pytest.mark.usefixtures("harness")
def test_secret_path_denial_is_audited_for_the_provider(
    run_cli: CliRunner, state: Path, provider: str, case: tuple[str, dict]
) -> None:
    mode, values = case
    payload = {"session_id": "adapter-session", "tool_input": values}
    result = run_cli(script(provider), "paths", mode, payload=payload)
    assert result.returncode == 2
    [row] = audit_rows(state)
    assert row["status"] == "blocked"
    assert row["provider"] == provider
    assert row["rule"] == "guard_secret_paths.sh"


@pytest.mark.parametrize("provider", ["devin", "pi"])
@pytest.mark.usefixtures("harness")
def test_notebook_edits_are_checked_against_the_harness_boundary(run_in_process: CliRunner, provider: str) -> None:
    values = {"notebook_path": f"~/.{provider}/hooks/hook_adapter.py", "new_source": "x = 1"}
    result = run_in_process(script(provider), "harness", payload={"tool_name": "notebook_edit", "tool_input": values})
    assert result.returncode == 2
    assert "agent harness boundary" in result.stderr


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("kind", ["tool", "compaction", "denied"])
def test_adapters_have_no_audit_command(run_in_process: CliRunner, state: Path, provider: str, kind: str) -> None:
    payload = {"hook_event_name": "PostToolUse", "session_id": "adapter-session", "tool_name": "bash"}
    result = run_in_process(script(provider), "audit", kind, payload=payload)
    assert result.returncode == 1
    assert "Usage" in result.stderr
    assert audit_rows(state) == []


@pytest.mark.parametrize("provider", PROVIDERS)
def test_normalization_leaves_the_provider_payload_untouched(provider: str) -> None:
    adapter = load_script_module(script(provider), f"{provider}_hook_adapter_under_test").ADAPTER
    payload = {"tool_name": "write", "tool_input": {"path": "notes.txt"}, "args": {"path": "other.txt"}}
    original = json.loads(json.dumps(payload))
    adapter.normalized(payload)
    assert payload == original


@pytest.mark.parametrize("provider", PROVIDERS)
def test_an_unknown_home_directory_error_blocks_instead_of_exiting_without_a_decision(
    provider: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    adapter = load_script_module(script(provider), f"{provider}_hook_adapter_home_error").ADAPTER

    def unknown_home(*_: object) -> int:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(adapter, "_payload", dict)
    monkeypatch.setattr(adapter, "dispatch", unknown_home)
    assert adapter.main(["paths", "command"]) == 2
    assert "BLOCKED: Could not determine home directory." in capsys.readouterr().err


@pytest.mark.stateful
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("mode", ["allowed", "forbidden", "git"])
@pytest.mark.usefixtures("harness")
def test_escalations_are_denied_for_providers_whose_hooks_cannot_ask(
    run_in_process: CliRunner, provider: str, mode: str
) -> None:
    command = "git push origin $'topic'"
    payload = {"session_id": "adapter-session", "tool_input": {"command": command}}
    result = run_in_process(script(provider), "shell", mode, payload=payload)
    assert result.returncode == 2
    assert result.stdout == ""
    assert "review" in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("command", ["docker cp a web:/tmp/", "docker compose run web sh", "docker-compose up"])
@pytest.mark.usefixtures("harness")
def test_unlisted_docker_forms_are_held_for_review_in_every_provider(
    run_in_process: CliRunner, provider: str, command: str
) -> None:
    payload = {"session_id": "adapter-session", "tool_input": {"command": command}}
    result = run_in_process(script(provider), "shell", "allowed", payload=payload)
    assert result.returncode == 2
    assert "review" in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize(
    "command", ["docker ps", "docker compose logs web", "docker run alpine", "docker build .", "docker compose up"]
)
@pytest.mark.usefixtures("harness")
def test_docker_forms_the_provider_prompts_for_itself_or_allows_reach_it_in_every_provider(
    run_in_process: CliRunner, provider: str, command: str
) -> None:
    payload = {"session_id": "adapter-session", "tool_input": {"command": command}}
    assert run_in_process(script(provider), "shell", "allowed", payload=payload).returncode == 0


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("raw", ["{", "null", "[]"])
@pytest.mark.usefixtures("harness")
def test_non_object_payloads_are_rejected(run_in_process: CliRunner, provider: str, raw: str) -> None:
    result = run_in_process(script(provider), "shell", "git", payload=raw)
    assert result.returncode == 2
    assert "BLOCKED" in result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.usefixtures("harness")
def test_commit_escalations_are_denied_for_providers_whose_hooks_cannot_ask(
    run_in_process: CliRunner, provider: str
) -> None:
    payload = {"session_id": "adapter-session", "tool_input": {"command": "git -C elsewhere commit -m $'x'"}}
    result = run_in_process(script(provider), "shell", "commit", payload=payload)
    assert result.returncode == 2
    assert result.stdout == ""
    assert "repository" in result.stderr


NATIVE_WRITE_TOOLS = {"codex": "Write", "devin": "write", "dsh": "write", "hermes": "write_file", "pi": "write"}


@pytest.mark.stateful
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.usefixtures("harness")
def test_a_new_suppression_is_denied_for_providers_whose_hooks_cannot_ask(
    run_in_process: CliRunner, provider: str
) -> None:
    values = {"file_path": "src/app.py", "content": "x = 1  # noqa: E501\n"}
    payload = {"session_id": "adapter-session", "tool_name": NATIVE_WRITE_TOOLS[provider], "tool_input": values}
    result = run_in_process(script(provider), "content", "suppression", payload=payload)
    assert result.returncode == 2
    assert "suppression" in result.stderr


def test_every_pre_edit_content_guard_is_paired_with_the_suppression_guard() -> None:
    providers = json.loads((REPO_ROOT / "agents/hooks.json").read_text())
    unpaired = [
        (provider, group.get("matcher"))
        for provider in PROVIDERS
        for groups in providers[provider]["hooks"].values()
        for group in groups
        if any(hook["command"].endswith((" content write", " content apply-patch")) for hook in group["hooks"])
        and not any(hook["command"].endswith(" content suppression") for hook in group["hooks"])
    ]
    assert unpaired == []


@pytest.mark.usefixtures("harness")
def test_viewing_a_file_with_a_suppression_passes_the_suppression_guard(
    run_in_process: CliRunner, tmp_path: Path
) -> None:
    """A view changes nothing; read as an edit that does not apply, it would ask, and dsh would deny the read."""
    target = tmp_path / "app.py"
    target.write_text("x = 1  # noqa: E501\n")
    values = {"command": "view", "path": str(target), "view_range": [1, 1]}
    payload = {"session_id": "adapter-session", "tool_name": "str_replace_editor", "tool_input": values}
    result = run_in_process(script("dsh"), "content", "suppression", payload=payload)
    assert result.returncode == 0, result.stderr


@pytest.mark.stateful
@pytest.mark.parametrize(
    "provider,event", [("hermes", "pre_tool_call"), ("pi", "tool_call"), ("dsh", "tools/pre-execute")]
)
def test_dispatching_a_tool_call_runs_python_hooks_in_one_process_and_stops_at_the_first_denial(
    run_cli: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: str, event: str
) -> None:
    seen = tmp_path / "seen"
    recorder = tmp_path / "record.py"
    recorder.write_text(
        f"{MANAGED_SHEBANG}\nimport os\nwith open({str(seen)!r}, 'a') as f:\n    f.write(str(os.getpid()) + ' ')\n"
    )
    denier = tmp_path / "deny.py"
    denier.write_text(f"{MANAGED_SHEBANG}\nimport sys\nprint('BLOCKED: first denial', file=sys.stderr)\nsys.exit(2)\n")
    manifest = tmp_path / "hooks.json"
    hooks = [
        {"command": str(recorder)},
        {"command": str(recorder)},
        {"command": str(denier)},
        {"command": str(recorder)},
    ]
    manifest.write_text(json.dumps({"hooks": {event: [{"hooks": hooks}]}}))
    monkeypatch.setenv(f"AGENT_HARNESS_{provider.upper()}_MANIFEST", str(manifest))

    result = run_cli(script(provider), "dispatch", event, payload={"tool_name": "bash", "tool_input": {}})

    assert (result.returncode, result.stderr) == (2, "BLOCKED: first denial\n")
    processes = seen.read_text().split()
    assert len(processes) == 2
    assert len(set(processes)) == 1
