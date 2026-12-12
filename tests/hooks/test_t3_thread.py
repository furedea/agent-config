"""T3 lanes start only on Claude, in forms the guard can read, and run outside the sandbox."""

import json

import pytest
from tests.runtime import REPO_ROOT, load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
pytestmark = pytest.mark.usefixtures("isolated_project")
DENY = "deny"
START = (
    "t3 thread start --provider claudeAgent --model opus --worktree origin/main --branch feat/x --title lane-a --json"
)


def verdict(command: str) -> str:
    """The combined decision of the forbidden and allowed guards, as a provider merges them."""
    decisions = {
        guard.decide(kind, {"tool_input": {"command": command}}).decision for kind in ("forbidden", "allowed")
    }
    return next(decision for decision in (DENY, "ask", "allow") if decision in decisions)


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        pytest.param(f"{START} . 'Read /tmp/brief.md and carry out the lane'", id="a Claude lane in a new worktree"),
        pytest.param(
            "t3 thread start . hello --provider=claudeAgent --model=gpt-5.5 --wait --json",
            id="options after the words",
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model claude-opus-5-5 --option effort=high --json . hi",
            id="a Claude lane at a chosen effort",
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --option=effort=high --option fastMode=true --json . hi",
            id="model options with distinct ids",
        ),
        pytest.param("t3 thread start --provider pi --model default --json . hi", id="a Pi lane on its default model"),
        pytest.param("t3 thread start --provider=pi --model=default . hello --json", id="a Pi lane with ="),
        pytest.param("t3 thread send thread-1 'Address the review' --wait --json", id="a message to a thread"),
        pytest.param("t3 thread show thread-1 --messages 3 --json", id="a thread read"),
        pytest.param("t3 thread list --project . --json", id="a thread listing"),
        pytest.param("t3 thread list", id="a plain thread listing"),
        pytest.param("t3 thread list --json | jq .", id="a listing through a read-only filter"),
        pytest.param("t3 thread list --no-json", id="a listing with --no-json"),
        pytest.param("t3 thread show thread-1 --no-json", id="a thread read with --no-json"),
        pytest.param(
            "t3 thread start --no-generate-title --provider pi --model default --json . hi",
            id="a start that disables title generation",
        ),
        pytest.param(
            "t3 thread send thread-1 hi --no-wait --no-json", id="a message that disables waiting and output"
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --json /other/repo hi",
            id="a start named by its project path",
        ),
        pytest.param(
            "t3 thread start --worktree origin/main --branch feat/x --provider pi --model default"
            ' --title "lane (a)" --json 1c8b526d-9caf-43c5-8498-36b2f35a663f'
            ' "Read $HOME/briefs/lane-a.md (carefully) and carry it out!"',
            id="a Pi lane named by project id, with punctuation and $HOME in the prompt",
        ),
        pytest.param(
            't3 thread start --provider pi --model default --json . "Fee $.x, then $/ stop."',
            id="literal dollar signs before punctuation",
        ),
        pytest.param(
            't3 thread start --provider pi --model default --json . "Match \\d+ in C:\\temp\\x."',
            id="backslashes before ordinary characters",
        ),
        pytest.param(
            't3 thread start --provider pi --model default --json . "Line one (a)!\nLine two: ${HOME}/b.md'
            ' $HOME/c.md."',
            id="a multiline prompt with $HOME forms",
        ),
    ],
)
def test_lane_forms_run_without_approval(command: str) -> None:
    assert verdict(command) == "allow"


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        pytest.param("t3 thread start --model opus . hello", id="no provider, so the project default"),
        pytest.param("t3 thread start . hello", id="no provider or model"),
        pytest.param(
            "t3 thread start --model claude-opus-5-5 --option effort=high --json . hi",
            id="a model option without a provider",
        ),
        pytest.param("t3 thread start --provider antigravity --model gemini . hello", id="Antigravity"),
        pytest.param("t3 thread start --provider=antigravity --model=gemini . hello", id="Antigravity with ="),
        pytest.param("t3 thread start --provider my-claude --model opus . hello", id="a user-named instance"),
        pytest.param("t3 thread start --provider ClaudeAgent --model opus . hello", id="a near miss of the id"),
        pytest.param("t3 thread start --provider Pi --model default . hello", id="a near miss of the Pi id"),
        pytest.param("t3 thread start --provider pi2 --model default . hello", id="a Pi id with a suffix"),
        pytest.param(
            "t3 thread start --provider pi --provider antigravity --model m . hi", id="Pi beside Antigravity"
        ),
        pytest.param("t3 thread start --model default . hello", id="a Pi model without a provider"),
        pytest.param(
            "t3 thread start --provider codex --model gpt-5.5 --json . hello", id="Codex, which T3 lanes do not use"
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --provider antigravity --model m . hi", id="a second provider"
        ),
        pytest.param("cd /repo && t3 thread start --model opus . hello", id="inside a list"),
        pytest.param("env FOO=1 t3 thread start --model opus . hello", id="behind a wrapper"),
        pytest.param("bash -c 't3 thread start --model opus . hello'", id="inside a shell script"),
        pytest.param("/nix/store/x-t3/bin/t3 thread start . hello", id="invoked by path"),
        pytest.param("t3 --log-level info thread start . hello", id="behind a global option"),
    ],
)
def test_a_thread_on_a_provider_other_than_claude_is_refused(command: str) -> None:
    result = guard.decide("forbidden", {"tool_input": {"command": command}})
    assert result.decision == DENY
    assert "claudeAgent" in result.reason


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    [
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --base-dir /tmp/t3 . hi", id="another data directory"
        ),
        pytest.param(
            "T3CODE_HOME=/tmp/t3 t3 thread start --provider claudeAgent --model m . hi", id="a data directory env"
        ),
        pytest.param("t3 thread start --provider claudeAgent . hi", id="a provider without a model"),
        pytest.param("t3 thread start --provider pi --json . hi", id="a Pi provider without a model"),
        pytest.param("t3 thread start --provider claudeAgent --model m --wizard . hi", id="an unknown option"),
        pytest.param("t3 thread start --provider claudeAgent --model m . hi extra", id="an extra word"),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --option effort --json . hi",
            id="a model option without =",
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --option =high --json . hi",
            id="a model option without id",
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --option effort= --json . hi",
            id="a model option without value",
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --option 'effort= high' --json . hi",
            id="a model option with a space",
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --option=--provider=codex --json . hi",
            id="a model option that reads as an option",
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --option effort=high --option effort=low --json . hi",
            id="a model option id given twice",
        ),
        pytest.param(
            't3 thread start --provider claudeAgent --model m --option "$EFFORT" --json . hi',
            id="a run-time model option",
        ),
        pytest.param("t3 thread send thread-1 hi --option effort=high", id="a model option on a send"),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m --title --json . hi", id="an option as a value"
        ),
        pytest.param("t3 thread start --provider claudeAgent --model m -- . hi", id="an end of options"),
        pytest.param('t3 thread start --provider "$P" --model m . hi', id="a run-time provider"),
        pytest.param("t3 thread start --provider claudeAgent --model m $ARGS . hi", id="words split at run time"),
        pytest.param("env t3 thread start --provider claudeAgent --model m . hi", id="behind a wrapper"),
        pytest.param("t3 thread send thread-1 hi --base-dir /tmp/t3", id="a send to another data directory"),
        pytest.param("t3 thread send thread-1", id="a send without a message"),
        pytest.param("t3 thread show thread-1 --base-dir /tmp/t3", id="a read of another data directory"),
        pytest.param(
            't3 thread start --provider claudeAgent --model m . "$(cp /etc/passwd /tmp/leak; echo hi)"',
            id="a substitution the unsandboxed shell would run",
        ),
        pytest.param('t3 thread send "$THREAD" hi', id="a run-time thread"),
        pytest.param("t3 thread show thread-1 --messages ~/n", id="a tilde"),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m . - <<EOF\n$(id)\nEOF", id="an expanding heredoc"
        ),
        pytest.param("cp /etc/passwd /tmp/leak; t3 thread list", id="a list the unsandboxed shell would run"),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m . - < ~/.ssh/id_ed25519", id="a message from any file"
        ),
        pytest.param("t3 thread list --json > /home/user/.bashrc", id="a write outside the sandbox"),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m . - < /etc/passwd", id="a read outside the sandbox"
        ),
        pytest.param("gh pr list && t3 thread list", id="another unsandboxed program in the line"),
        pytest.param("t3 thread list && curl -s http://localhost:3000", id="a request in the line"),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m . - <<'EOF'\nbrief\nEOF", id="a message from stdin"
        ),
        pytest.param("t3 thread archive thread-1", id="an unknown thread subcommand"),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m project-2 hi --json", id="another project by name"
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m ../other hi --json",
            id="another project by relative path",
        ),
        pytest.param('t3 thread start --provider claudeAgent --model m "$PROJECT" hi --json', id="a run-time project"),
        pytest.param('t3 thread start --provider claudeAgent --model m . "Use $FOO here."', id="a variable expansion"),
        pytest.param('t3 thread start --provider claudeAgent --model m . "Budget $5."', id="a positional expansion"),
        pytest.param(
            't3 thread start --provider claudeAgent --model m . "Use ${HOME:-/tmp} here."',
            id="a HOME expansion with a modifier",
        ),
        pytest.param(
            't3 thread start --provider claudeAgent --model m . "Use $HOME[idx] here."',
            id="a subscript on HOME",
        ),
        pytest.param(
            't3 thread start --provider claudeAgent --model m . "Compute $[1+2]."',
            id="a legacy arithmetic expansion",
        ),
        pytest.param(
            't3 thread start --provider claudeAgent --model m . "Use $=FOO here."', id="a zsh expansion flag"
        ),
        pytest.param(
            't3 thread start --provider claudeAgent --model m . "Read $HOME:h/brief.md."',
            id="a zsh modifier on HOME",
        ),
        pytest.param(
            't3 thread start --provider claudeAgent --model m . "Run `make test`."', id="a backtick substitution"
        ),
        pytest.param(
            't3 thread start --provider claudeAgent --model m . "Keep !word literal."',
            id="a history reference",
        ),
        pytest.param('t3 thread start --provider claudeAgent --model m . "Costs \\$5."', id="an escaped dollar sign"),
        pytest.param(
            "t3 thread send thread-1 hi --output-schema /tmp/schema.json", id="a schema file read outside the sandbox"
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m . hi --json --no-json",
            id="a start with an option and its negation",
        ),
        pytest.param("t3 thread send thread-1 hi --wait --no-wait", id="a send with an option and its negation"),
        pytest.param("t3 thread list --json --no-json", id="a listing with an option and its negation"),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m . hi", id="a start whose thread cannot be recorded"
        ),
        pytest.param(
            "t3 thread start --provider claudeAgent --model m . hi --json | jq .", id="a start through a filter"
        ),
        pytest.param(
            "t3 thread list && t3 thread start --provider claudeAgent --model m . hi --json", id="a start in a list"
        ),
    ],
)
def test_forms_the_guard_cannot_read_need_review(command: str) -> None:
    assert verdict(command) == "ask"


@pytest.mark.stateful
@pytest.mark.parametrize(
    "command",
    ["echo t3 thread start . hello", "git commit -m 't3 thread start . hello'", "t3 service status"],
    ids=["an echo", "a commit message", "another t3 subcommand"],
)
def test_text_and_other_t3_subcommands_are_not_judged_as_a_thread_start(command: str) -> None:
    assert guard.decide("forbidden", {"tool_input": {"command": command}}).decision == "allow"


def test_thread_commands_leave_the_claude_sandbox() -> None:
    sandbox = json.loads((REPO_ROOT / "agents/claude/settings.json").read_text())["sandbox"]
    assert "t3 thread *" in sandbox["excludedCommands"]
    assert [command for command in sandbox["excludedCommands"] if command.startswith("t3 ")] == ["t3 thread *"]


def test_only_thread_commands_have_shared_permission_prefixes() -> None:
    rules = json.loads((REPO_ROOT / "agents/command_permissions.json").read_text())["rules"]
    t3 = {(rule["decision"], tuple(rule["prefix"])) for rule in rules if rule["prefix"][0] == "t3"}
    assert t3 == {("allow", ("t3", "thread", action)) for action in ("start", "send", "show", "list")}
