"""Property tests for gh call classification: arbitrary words are judged, writes stay writes, foreign hosts ask."""

import gh_catalog
import gh_invocation
import shell_syntax
from hypothesis import given, settings
from hypothesis import strategies as st
from tests.runtime import REPO_ROOT

PROPERTY = settings(max_examples=100, deadline=None)
CATALOG = gh_catalog.load(REPO_ROOT / "agents/hooks/rules/gh_policy.json")
WORDS = list("abcxyz019._-/:=@#%+,'\"\\")
GH_TOKENS = st.one_of(
    st.sampled_from(
        [
            "api",
            "pr",
            "issue",
            "repo",
            "run",
            "graphql",
            "view",
            "list",
            "create",
            "comment",
            "edit",
            "merge",
            "delete",
            "GET",
            "POST",
            "PATCH",
            "PUT",
            "DELETE",
            "HEAD",
            "repos/o/r",
            "furedea/agent-config",
            "owner/repo#1",
            "https://api.github.com/repos/o/r",
            "https://github.com/o/r",
            "api.github.com",
            "other.example",
            "x=y",
            "body=x",
            "key=@file",
            "-R",
            "--repo",
            "-X",
            "--method",
            "-f",
            "-F",
            "--field",
            "--raw-field",
            "--input",
            "-H",
            "--header",
            "--hostname",
            "--web",
            "-q",
            "--jq",
            "--paginate",
            "--silent",
            "--",
            "-",
            "-XPOST",
            "--method=DELETE",
            "--hostname=evil.example",
            "--repo=furedea/agent-config",
        ]
    ),
    st.lists(st.sampled_from(WORDS), max_size=8).map("".join),
)
TOKEN_LISTS = st.lists(GH_TOKENS, max_size=6)
NEUTRAL_TOKENS = st.sampled_from(
    [
        "repos/o/r",
        "repos/o/r/issues",
        "furedea/agent-config",
        "owner/repo#1",
        "https://api.github.com/repos/o/r",
        "api.github.com",
        "x=y",
        "body=x",
        "key=@file",
        "-R",
        "--repo",
        "-f",
        "-F",
        "--field",
        "--raw-field",
        "--input",
        "-H",
        "--header",
        "--hostname",
        "--web",
        "-q",
        "--jq",
        "--paginate",
        "--silent",
        "--",
        "-",
    ]
)
EXTRA_TOKENS = st.lists(NEUTRAL_TOKENS, max_size=4)
METHOD_FLAG = st.sampled_from(["-X", "--method"])
WRITE_FLAG = st.sampled_from(["-f", "-F", "--field", "--raw-field", "--input"])
HOST_CHARS = list("abcdefghijklmnopqrstuvwxyz0123456789-.")
FOREIGN_HOST = (
    st.lists(st.sampled_from(HOST_CHARS), min_size=1, max_size=12)
    .map("".join)
    .filter(lambda host: host not in {"api.github.com", "github.com"})
)


def _command(words: tuple[str, ...]) -> shell_syntax.Command:
    return shell_syntax.Command(raw=" ".join(words), arguments=words, words=words)


def _is_read(result: gh_invocation.GhCall | gh_invocation.Unclassified) -> bool:
    return isinstance(result, gh_invocation.GhCall) and result.effect is gh_catalog.Effect.READ


@PROPERTY
@given(tokens=TOKEN_LISTS, single_call=st.booleans())
def test_classify_returns_a_result_for_arbitrary_token_lists(tokens: list[str], single_call: bool) -> None:
    result = gh_invocation.classify(_command(("gh", *tokens)), CATALOG, single_call=single_call)
    assert isinstance(result, (gh_invocation.GhCall, gh_invocation.Unclassified))


@PROPERTY
@given(
    tokens=EXTRA_TOKENS,
    method=st.sampled_from(["POST", "PATCH", "PUT", "DELETE"]),
    flag=METHOD_FLAG,
    single_call=st.booleans(),
)
def test_a_non_get_gh_api_call_is_never_a_read(tokens: list[str], method: str, flag: str, single_call: bool) -> None:
    words = ("gh", "api", *tokens, flag, method, "repos/o/r")
    assert not _is_read(gh_invocation.classify(_command(words), CATALOG, single_call=single_call))


@PROPERTY
@given(
    tokens=EXTRA_TOKENS,
    flag=WRITE_FLAG,
    value=st.sampled_from(["x=y", "body=x", "key=value", "body.json"]),
    single_call=st.booleans(),
)
def test_a_gh_api_call_with_a_write_flag_is_never_a_read(
    tokens: list[str], flag: str, value: str, single_call: bool
) -> None:
    words = ("gh", "api", *tokens, flag, value, "repos/o/r")
    assert not _is_read(gh_invocation.classify(_command(words), CATALOG, single_call=single_call))


@PROPERTY
@given(host=FOREIGN_HOST)
def test_a_host_other_than_api_github_com_is_never_a_safe_read(host: str) -> None:
    url = f"https://{host}/repos/o/r"
    forms = (
        ("gh", "api", "--hostname", host, "repos/o/r"),
        ("gh", "api", url),
        ("gh", "api", url, "--hostname", host),
    )
    for words in forms:
        result = gh_invocation.classify(_command(words), CATALOG, single_call=True)
        assert not _is_read(result), words
