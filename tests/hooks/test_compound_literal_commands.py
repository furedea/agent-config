"""A `&&` list of gh or curl calls, each optionally piped through read-only filters, is judged part by part."""

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
pytestmark = pytest.mark.usefixtures("isolated_project")


def decision(command: str) -> str:
    return guard.decide("allowed", {"tool_input": {"command": command}}).decision


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(
            "curl -s http://localhost:3000/a && curl -s http://localhost:3000/b",
            id="a && list of local server requests",
        ),
        pytest.param("curl -s http://localhost:3000/a | head -20", id="a local server read through head"),
        pytest.param("gh api repos/o/r/pulls | jq '.' | head -3", id="GitHub reads through several filters"),
        pytest.param(
            "gh api repos/o/r/pulls && curl -s http://localhost:3000/a | wc -l",
            id="a && list holding a filtered pipeline",
        ),
        pytest.param(
            "gh api repos/o/r/pulls && gh api repos/o/r/issues && curl -s http://localhost:3000/a",
            id="a three-part && list",
        ),
    ],
)
def test_and_lists_and_filtered_pipelines_of_literal_commands_pass(command: str) -> None:
    assert decision(command) == "allow"


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("gh pr list && gh pr review 42 --approve | head", id="a forbidden pipeline after &&"),
        pytest.param(
            "curl -s http://localhost:3000/a && gh pr review 42 --approve", id="an unlisted form last in a && list"
        ),
        pytest.param(
            "gh pr review 42 --approve && curl -s http://localhost:3000/a", id="an unlisted form first in a && list"
        ),
        pytest.param("curl -s http://localhost:3000/a; curl -s http://localhost:3000/a", id="a ; list"),
        pytest.param("curl -s http://localhost:3000/a || curl -s http://localhost:3000/a", id="a || list"),
        pytest.param(
            "curl -s http://localhost:3000/a && curl -s http://localhost:3000/a &", id="a background && list"
        ),
        pytest.param(
            "curl -s http://localhost:3000/a && curl -s http://localhost:3000/a > out.txt",
            id="a redirect in a && list",
        ),
        pytest.param(
            "curl -s http://localhost:3000/a && X=1 curl -s http://localhost:3000/a", id="an assignment in a && list"
        ),
        pytest.param(
            "curl -s http://localhost:3000/a && (curl -s http://localhost:3000/a)", id="a subshell in a && list"
        ),
        pytest.param(
            "curl -s http://localhost:3000/a && curl -s http://localhost:3000/$L", id="a variable in a && list"
        ),
        pytest.param(
            "curl -s http://localhost:3000/a && curl -s http://localhost:3000/$(echo a)",
            id="a substitution in a && list",
        ),
        pytest.param(
            "curl -s http://localhost:3000/a && curl -s http://localhost:3000/`echo a`", id="a backtick in a && list"
        ),
        pytest.param("curl -s http://localhost:3000/a && curl -s http://localhost:3000/a*", id="a glob in a && list"),
        pytest.param("! curl -s http://localhost:3000/a && curl -s http://localhost:3000/a", id="a negated && list"),
        pytest.param(
            "curl -s http://localhost:3000/a && env curl -s http://localhost:3000/a", id="a wrapper in a && list"
        ),
        pytest.param("curl -s http://localhost:3000/a | tee out.txt", id="a pipe into tee"),
        pytest.param("curl -s http://localhost:3000/a | xargs echo", id="a pipe into xargs"),
        pytest.param("curl -s http://localhost:3000/a | sh", id="a pipe into sh"),
        pytest.param("curl -s http://localhost:3000/a | head --bogus", id="a filter with an unknown option"),
        pytest.param("curl -s http://localhost:3000/a | jq 'map(.id)'", id="a jq program beyond the listed ones"),
        pytest.param("curl -s http://localhost:3000/a | head > out.txt", id="a redirect after a filter"),
        pytest.param("gh api repos/o/r/pulls | curl -s http://localhost:3000/a", id="a literal program as a filter"),
        pytest.param("echo a | curl -s http://localhost:3000/a", id="a non-literal program heading a pipeline"),
        pytest.param(
            "for n in 1 2; do curl -s http://localhost:3000/a && curl -s http://localhost:3000/a; done",
            id="a && list in a loop",
        ),
    ],
)
def test_neighbouring_compound_forms_ask(command: str) -> None:
    assert decision(command) == "ask"
