"""Allowed-command contracts inspect text without executing the submitted commands."""

import pytest
from tests.runtime import load_script_module

guard = load_script_module("agents/hooks/guard_command.py", "guard_command")
literal_words = load_script_module("agents/hooks/lib/literal_words.py", "literal_words")
pytestmark = [pytest.mark.usefixtures("isolated_project"), pytest.mark.stateful]
# Line shapes that ask for a curl form but not for a GitHub read, which runs in any shape.
GH_READ_FORMS = frozenset(
    {
        "a backtick anywhere",
        "a glob character anywhere",
        "a redirect to a file",
    }
)


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(
            'git commit -m "style: subject" -m "Body line one\nline two." -m "Refs #18" 2>&1 | head -40',
            id="git commit in any form",
        ),
        pytest.param("git commit -F .git/COMMIT_MSG", id="git commit messages read from files"),
        pytest.param('git commit -m "feat: $(cat subject.txt)"', id="git commit messages built at run time"),
        pytest.param("git branch -r --contains abc1234", id="git branch in any form"),
        pytest.param("git rebase -i origin/main", id="interactive git forms"),
        pytest.param("git config user.name example", id="git configuration the sandbox confines"),
        pytest.param("git -c core.fsmonitor=false switch main --force", id="forms the Git guard judges"),
        pytest.param('W=/tmp/x; git -C $W add src/main.py && git -C "$W" diff', id="run-time words in local git"),
        pytest.param("sed -i '' -E 's/^  final: .*,$/  final: 0.61,/' src/engine/parameters.ts", id="in-place edits"),
        pytest.param("D=/tmp/x; mkdir -p $D && cat > $D/pr.md <<'EOF'\n## Summary\nEOF", id="run-time file targets"),
        pytest.param('for f in "0.55:0.85" "0.57:0.85"; do echo "${f%%:*}"; done', id="parameter expansions"),
        pytest.param("cp *.md backup/", id="globs"),
        pytest.param('for c in $(git rev-list main..HEAD); do printf "%s " ${c:0:7}; done', id="parameter operations"),
        pytest.param("cd $DIR && ls", id="run-time directories"),
        pytest.param("$CMD --help", id="run-time program names, which the Git guard judges"),
        pytest.param("pnpm test $(touch /tmp/scratch)", id="substitutions of local commands"),
        pytest.param("uv run --frozen ty server", id="unlisted subcommands of approved tools"),
        pytest.param("pnpm install --frozen-lockfile --prefer-offline", id="unlisted flags of approved tools"),
        pytest.param("bash -n -- ./first.sh ./second.sh", id="unlisted shell syntax checks"),
        pytest.param("python3 - <<'EOF'\nprint(1)\nEOF", id="interpreters"),
        pytest.param("git push --force-with-lease origin feat/example", id="push forms the Git guard judges"),
        pytest.param("gh pr list", id="listed GitHub forms"),
        pytest.param(
            "gh-gw pr create --repo furedea/agent-config --title T --body-file pr.md --base main --head feat/x",
            id="GitHub Gateway requests, which the Gateway judges",
        ),
        pytest.param("gh-gw git push --repo furedea/agent-config --branch feat/x", id="GitHub Gateway pushes"),
        pytest.param(
            "gh-gw pr auto-merge --repo furedea/agent-config --number 7", id="GitHub Gateway auto-merge requests"
        ),
        pytest.param("/opt/homebrew/bin/gh pr list", id="listed GitHub forms invoked by path"),
        pytest.param('gh pr view "$NUMBER" --json state', id="quoted run-time words in listed GitHub forms"),
        pytest.param("gh api user", id="GitHub reads 1"),
        pytest.param(
            "gh api 'search/code?q=%22struct+X%22+repo:openai/codex' --jq '.items[].path'", id="GitHub searches"
        ),
        pytest.param(
            "gh api repos/o/r/actions/runs --paginate -H 'Accept: application/json'", id="GitHub reads with headers"
        ),
        pytest.param(
            "gh api 'repos/openai/codex/contents/a.rs?ref=rust-v0.163.0' --jq .content", id="GitHub reads with bare jq"
        ),
        pytest.param(
            "gh api \"repos/furedea/$r/dependabot/alerts\" --jq '.[] | .number'", id="GitHub reads at run time"
        ),
        pytest.param("gh api repos/owner/repo/pulls/1/comments --jq '.[] | .body'", id="GitHub reads 2"),
        pytest.param("gh api '/advisories?ecosystem=pip&affects=urllib3' --jq '.[] | .summary'", id="GitHub reads 3"),
        pytest.param("gh api graphql -f query='query { viewer { login } }'", id="GitHub GraphQL queries"),
        pytest.param("gh pr list 2>&1 | head -5", id="GitHub forms in pipelines"),
        pytest.param("curl -fsS http://localhost:3000/health", id="local server requests"),
        pytest.param(
            "curl -s -H 'Accept: x' -o /dev/null http://127.0.0.1:8080/api", id="local server discarded output"
        ),
        pytest.param("curl -X POST -d '{\"a\": 1}' http://127.0.0.1:8080/api", id="local server writes"),
        pytest.param(
            'gh api -H "Accept: application/vnd.github.raw" repos/o/r/contents/README.md',
            id="GitHub reads with a header before the endpoint",
        ),
        pytest.param(
            "gh api --header 'X-GitHub-Api-Version: 2022-11-28' repos/o/r/releases --jq .name",
            id="GitHub reads with a version header",
        ),
        pytest.param(
            'gh api "repos/o/r/contents/f?ref=x" -H "Accept: application/vnd.github.raw"',
            id="a double-quoted query beside a double-quoted header",
        ),
        pytest.param(
            "gh api 'repos/o/r/contents/f?ref=x' -H 'Accept: application/vnd.github.raw'",
            id="a single-quoted query beside a single-quoted header",
        ),
        pytest.param(
            "gh api -H 'Accept: x' repos/o/r/pulls --jq \".[0].number\"",
            id="a double-quoted jq filter beside a header",
        ),
        pytest.param(
            "gh api -H 'Accept: application/vnd.github.raw' repos/o/r/contents/README.md", id="a plain header read"
        ),
        pytest.param("curl -s 'http://[::1]:8080/health'", id="local server requests over IPv6"),
        pytest.param(
            "gh api -H 'Accept: application/vnd.github.raw' 'repos/o/r/contents/README.md?ref=v1'",
            id="a header read with a single-quoted query",
        ),
        pytest.param(
            "gh api -H \"Accept: x\" 'repos/o/r/contents/a.nix?ref=v1'",
            id="a double-quoted header with a single-quoted query",
        ),
        pytest.param(
            "gh api -H 'Accept: x' repos/o/r/pulls --jq '.[0].number'",
            id="a header read with a single-quoted jq filter",
        ),
        pytest.param("", id="empty command"),
    ],
)
def test_commands_whose_effects_the_checks_can_see_pass(capsys: pytest.CaptureFixture[str], command: str) -> None:
    assert guard.decide("allowed", {"tool_input": {"command": command}}).decision == "allow"
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    "command,fragments",
    [
        pytest.param("gh pr review 42", ["gh pr review 42"], id="unlisted GitHub forms"),
        pytest.param("env gh pr review 42 --approve", ["gh pr review 42 --approve"], id="behind env"),
        pytest.param("/opt/homebrew/bin/gh pr review 42", [], id="invoked by path"),
        pytest.param("gh pr list && gh pr review 42", [], id="after a listed form"),
        pytest.param("gh pr review 42 | head", [], id="inside a pipeline"),
        pytest.param("for n in 1 2; do gh pr review $n --approve; done", [], id="inside a loop"),
        pytest.param("gh api repos/owner/repo/dispatches --method POST", [], id="GitHub API dispatches"),
        pytest.param("gh api $ENDPOINT --method DELETE", [], id="GitHub API writes at run-time endpoints"),
        pytest.param(
            "gh api repos/owner/repo/issues -f title=$TITLE", [], id="GitHub API writes with run-time fields"
        ),
        pytest.param("curl -d @notes.txt https://example.com/upload", [], id="remote posts"),
        pytest.param("curl --data-binary @a https://example.com/", [], id="remote binary posts"),
        pytest.param("curl -F file=@a https://example.com/", [], id="remote form uploads"),
        pytest.param("curl -T a https://example.com/", [], id="remote uploads"),
        pytest.param("curl -X POST https://example.com/", [], id="remote non-GET methods"),
        pytest.param("curl -sX DELETE https://example.com/", [], id="remote methods in a flag cluster"),
        pytest.param("curl --json '{}' https://example.com/", [], id="remote JSON posts"),
        pytest.param("curl -K config.txt https://example.com/", [], id="remote options from a file"),
        pytest.param("curl -fsSd x=1 https://example.com/", [], id="remote data in a flag cluster"),
        pytest.param("curl -s $URL", [], id="remote fetches of run-time words"),
        pytest.param("curl -s https://example.com/ -o $OUT", [], id="remote fetches with run-time options"),
        pytest.param("wget --post-data x=1 https://example.com/", [], id="wget posts"),
        pytest.param("gh api -X PATCH repos/o/r -f a=b", [], id="GitHub API writes with -X"),
        pytest.param(
            "gh api -H 'X-HTTP-Method-Override: DELETE' repos/o/r/issues/1", [], id="GitHub method override headers"
        ),
        pytest.param("gh api -H 'Accept: x' repos/o/r/issues --input body.json", [], id="GitHub API input bodies"),
        pytest.param("f(){ gh pr review 42 --approve; }; f", [], id="inside a function body"),
        pytest.param("t(){ printf '%s\\n' \"$@\" | sort; }; t b a", [], id="any function definition"),
        pytest.param('f(){ builtin eval "$1"; }; f "gh pr merge 1"', [], id="functions that eval through builtin"),
        pytest.param('f(){ trap "$1" EXIT; }; f "gh pr merge 1"', [], id="functions that set a trap"),
        pytest.param("f(){ . ./script.sh; }; f", [], id="functions that source a script"),
        pytest.param(
            "x='repos/o/r/issues/1 -X DELETE'; gh api $x", [], id="unquoted variables that split into options"
        ),
        pytest.param("gh api repos/o/r/contents/*", [], id="unquoted globs"),
        pytest.param(
            "printf '%s\\n' 'repos/o/r/issues/comments/123 -X DELETE' | read -rA a; gh api -H 'Accept: x' \"$a[@]\"",
            [],
            id="a zsh array expansion beside an allowed header",
        ),
        pytest.param(
            "gh api -H 'Accept: x' {repos/o/r/issues/comments/123,-\"X\"DELETE}",
            [],
            id="brace expansion split by quotes",
        ),
        pytest.param("gh api repos/o/r/issues/comments/{1}", [], id="any unquoted brace"),
        pytest.param("gh api repos/o/r/issues/1 -\\\nXDELETE", [], id="a line continuation inside an option"),
        pytest.param(
            "idx='pipestatus[1$(rm -rf /tmp/review-target)]'; gh api -H 'Accept: x' \"$HOME[idx]\"",
            [],
            id="a zsh subscript on HOME beside an allowed header",
        ),
        *(
            pytest.param(command, [], id=f"{name} for {program}")
            for program, plain in (
                ("gh api", "gh api -H 'Accept: x' repos/o/r"),
                ("curl", "curl -s http://localhost:3000/health"),
            )
            for name, command in (
                ("an expansion in the program name", f'"$HOME[idx]"/__missing__/{plain}'),
                ("an expansion in a leading assignment", f'Z="$HOME[idx]" {plain}'),
                ("an expansion in a redirect target", f'{plain} > "$HOME[idx]"/out'),
                ("an expansion in a compound redirect", f'{{ {plain}; }} > "$HOME[idx]"/out'),
                ("a backtick anywhere", f"{plain}; echo `date`"),
                ("a glob character anywhere", f"{plain} > out?"),
                ("a zsh integer assignment prefix", f"RANDOM='pipestatus[1$(printf REVIEW_MARKER >&2)]' {plain}"),
                ("a plain assignment prefix", f"X=1 {plain}"),
                ("a redirect to a file", f"{plain} > out.txt"),
                (
                    "a redirect into a process substitution",
                    f"{plain} > >(RANDOM='pipestatus[1$(printf REVIEW_MARKER >&2)]' cat)",
                ),
                ("eval of a single-quoted script", "eval '" + plain.replace("'", '"') + "'"),
                (
                    "eval re-expanding a zsh array",
                    "printf '%s\\n' 'x' | read -rA a; eval '" + plain.replace("'", '"') + ' "$a[@]"\'',
                ),
            )
            if program != "gh api" or name not in GH_READ_FORMS
        ),
        pytest.param("f(){ gh api -H 'Accept: x' repos/o/r; }; f", [], id="an allowed header read in a function"),
        pytest.param("echo x | xargs gh api -H 'Accept: x' repos/o/r", [], id="an allowed header read through xargs"),
        pytest.param(
            "gh api -H 'Accept: x' repos/o/r/contents/README.md?ref=v1",
            [],
            id="an unquoted question mark beside a header",
        ),
        pytest.param(
            'gh api -H "Accept: application/vnd.github.raw" "repos/o/r/contents/f?ref=x"*',
            [],
            id="an unquoted glob after a double-quoted word",
        ),
        pytest.param('curl -s "http://localhost:3000/a?b=c"~', [], id="an unquoted tilde after a double-quoted word"),
        pytest.param(
            "gh api -H 'Accept: x' 'repos/o/r'\"$HOME[idx]\"", [], id="an expansion adjacent to a single quote"
        ),
        pytest.param("gh api -H 'Accept: x' \\'repos/$HOME\\'", [], id="escaped quotes around an expansion"),
        pytest.param("gh api -H 'Accept: x' 'repos/o/r", [], id="an unterminated single quote"),
        pytest.param("gh api -H 'Accept: x' $'repos/o/r?x'", [], id="ANSI-C quoting"),
        pytest.param(
            "f(){ x=$*; gh api $x; }; f -X DELETE repos/o/r/issues/1", [], id="functions forwarding through a variable"
        ),
        pytest.param(
            'c(){ msg="$1"; shift; git add -- "$@" && git commit -q -m "$msg"; }; c \'fix: x\' a.py',
            [],
            id="functions that run git",
        ),
        pytest.param("f(){ gh pr list; }; f", [], id="functions that run even a listed gh form"),
        pytest.param(
            't(){ uv run --frozen pytest -q "$@"; }; t tests/a.py',
            [],
            id="functions that run a program with deny forms",
        ),
        pytest.param("f(){ rm a.txt; }; f", [], id="functions that remove files"),
        pytest.param("f(){ find . -name x; }; f", [], id="functions that run a program a forbidden rule names"),
        pytest.param('f(){ "$@"; }; f ls', [], id="functions that run a run-time program"),
        pytest.param("f(){ curl http://localhost:3000/; }; f", [], id="functions that make requests"),
        pytest.param("curl '-d' @f https://example.com/", [], id="send options in single quotes"),
        pytest.param('curl "-d" @f https://example.com/', [], id="send options in double quotes"),
        pytest.param("curl \\-d @f https://example.com/", [], id="send options escaped"),
        pytest.param("wget '--post-file=f' https://example.com/", [], id="wget send options in quotes"),
        pytest.param("gh api '-XDELETE' repos/o/r/issues/1", [], id="GitHub methods in quotes"),
        pytest.param(
            'f(){ gh api "$@"; }; f -X DELETE repos/o/r/issues/1', [], id="functions forwarding all arguments"
        ),
        pytest.param(
            "f(){ curl $*; }; f -d @a https://example.com/", [], id="functions forwarding unquoted arguments"
        ),
        pytest.param(
            'f(){ gh api "$1" "$2"; }; f -XDELETE repos/o/r', [], id="functions forwarding positional arguments"
        ),
        pytest.param('gh api "${args[@]}"', [], id="array expansions"),
        pytest.param("curl -H @headers.txt https://example.com/", [], id="headers read from a file"),
        pytest.param("curl --header @- https://example.com/", [], id="headers read from input"),
        pytest.param("curl -sH '@h' https://example.com/", [], id="quoted headers read from a file"),
        pytest.param("printf '%s\\n' -d @notes.txt | xargs curl https://pypi.org/", [], id="curl options from xargs"),
        pytest.param("echo -X DELETE | xargs gh api repos/o/r/issues/1", [], id="gh api options from xargs"),
        pytest.param("xargs wget https://example.com/ < urls.txt", [], id="wget options from xargs"),
        pytest.param("curl -H \\@headers.txt https://pypi.org/", [], id="headers read from an escaped file name"),
        pytest.param("curl -H 'Accept: '$TYPE https://example.com/", [], id="run-time header values"),
        pytest.param("curl --data-urlencode q=x https://example.com/", [], id="options outside the read-only list"),
        pytest.param("curl --max-time=5 https://example.com/", [], id="attached long option values"),
        pytest.param("gh api graphql -f query='mutation { x }'", [], id="GitHub GraphQL mutations"),
        pytest.param(
            "gh api -H 'X-HTTP-Method-Override: DELETE' repos/o/r/issues/1",
            [],
            id="other headers before the endpoint",
        ),
        pytest.param("curl -d{} https://example.com/", [], id="send options that need quoting"),
        pytest.param("curl -sd'a b' https://example.com/", [], id="send options with spaces in a cluster"),
        pytest.param("curl --data 'a b' https://example.com/", [], id="long send options with spaces"),
        pytest.param("wget '--post-data=a b' https://example.com/", [], id="wget send options that need quoting"),
        pytest.param("wget --post-data '{}' https://example.com/", [], id="wget send options with a separate value"),
        pytest.param("wget -e use_proxy=on https://example.com/", [], id="wget commands"),
        pytest.param("curl -X 'GET -d x' https://example.com/", [], id="methods with spaces"),
        pytest.param("curl -o", [], id="an option without its value"),
        pytest.param('gh api repos/o/r/issues/1 --jq .x -"X" DELETE', [], id="GitHub options decoded from quotes"),
        pytest.param("f(){ curl -d @a https://example.com/; }", [], id="inside a function that is never called"),
    ],
)
def test_unlisted_forms_of_commands_that_reach_github_or_the_network_ask(
    capsys: pytest.CaptureFixture[str], command: str, fragments: list[str]
) -> None:
    verdict = guard.decide("allowed", {"tool_input": {"command": command}})
    assert verdict.decision == "ask"
    for fragment in fragments:
        assert fragment in verdict.reason
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    "command,expected",
    [
        pytest.param('curl -s "http://localhost:3000/a?b=c"', True, id="curl with a double-quoted query"),
        pytest.param('gh api "repos/o/r/contents/f?ref=x"', True, id="gh with a double-quoted query"),
        pytest.param("curl -s http://localhost:3000/a?b=c", False, id="curl with an unquoted query"),
        pytest.param('curl -s "http://localhost:3000/$p?b=c"', False, id="curl with a double-quoted expansion"),
        pytest.param('curl -s "http://localhost:3000/$[1+2]"', False, id="curl with a legacy arithmetic expansion"),
        pytest.param('curl -s "http://localhost:3000/$=p"', False, id="curl with a zsh expansion flag"),
        pytest.param(
            'curl -s "http://localhost:3000/a\\?b=c"', True, id="curl with a backslash before an ordinary character"
        ),
        pytest.param('curl -s "http://localhost:3000/a\\$b=c"', False, id="curl with an escaped dollar sign"),
        pytest.param('curl -s "http://localhost:3000/a?b=c"?', False, id="curl with a glob beside a quoted word"),
    ],
)
def test_literal_rules_treat_double_quoted_globs_as_literal(command: str, expected: bool) -> None:
    assert literal_words.allows_literal_rules(command, guard.shell_syntax.parse(command)) is expected


def test_commit_messages_inline_through_a_quoted_heredoc_pass() -> None:
    command = "git commit -m \"$(cat <<'EOF'\nfix: don't run `rm -rf $HOME`\n\nBody.\nEOF\n)\""
    for kind in ("allowed", "forbidden"):
        assert guard.decide(kind, {"tool_input": {"command": command}}).decision == "allow"


def test_t3_thread_cli_is_not_allowed_after_the_cli_path_is_removed() -> None:
    assert guard.decide("allowed", {"tool_input": {"command": "t3 thread list"}}).decision == "ask"
