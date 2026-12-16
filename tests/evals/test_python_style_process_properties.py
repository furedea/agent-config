"""Property tests for Python-style shell parsing: helpers survive arbitrary text and heredocs keep neighbours."""

from evals.python_style_process import calls as style_calls
from evals.transcript import ToolCall
from hypothesis import given, settings
from hypothesis import strategies as st

PROPERTY = settings(max_examples=100, deadline=None)
SYNTAX_CHARS = list("ab ' \" \\ < > ( ) $ { } ; \n\t|&=`")
SYNTAX_FRAGMENTS = [
    "<<",
    "<<<",
    "$((",
    "))",
    "\\\n",
    "''",
    '""',
    "<<EOF",
    "\nEOF\n",
    ";",
    "&&",
    "||",
]
SYNTAX_TEXTS = st.lists(
    st.one_of(
        st.sampled_from(SYNTAX_FRAGMENTS),
        st.lists(st.sampled_from(SYNTAX_CHARS), max_size=8).map("".join),
    ),
    max_size=6,
).map("".join)
BODY_CHARS = list("abcxyz019 ' \" \\ < > $ ( ) { } ; = + - / . _")
BODY_LINES = st.lists(
    st.lists(st.sampled_from(BODY_CHARS), max_size=12).map("".join),
    max_size=4,
).map("\n".join)


def _heredoc_before(tail: str, body: str) -> str:
    return f"cat > notes.txt <<'EOF'\n{body}\nEOF\n{tail}"


@PROPERTY
@given(text=SYNTAX_TEXTS)
def test_shell_helpers_survive_arbitrary_syntax(text: str) -> None:
    kept = style_calls._without_heredoc_bodies(text.splitlines())
    assert isinstance(kept, list)
    logical = style_calls._logical_lines(text)
    assert isinstance(logical, str)
    segments = style_calls._command_segments(text)
    assert isinstance(segments, list)


@PROPERTY
@given(body=BODY_LINES)
def test_a_heredoc_body_before_a_frozen_run_preserves_the_frozen_run(body: str) -> None:
    command = _heredoc_before("uv run --frozen pytest -q", body)
    assert ["uv", "run", "--frozen", "pytest", "-q"] in style_calls._command_segments(command)


@PROPERTY
@given(body=BODY_LINES)
def test_a_bare_pytest_run_after_a_heredoc_is_detected_as_unfrozen(body: str) -> None:
    command = _heredoc_before("uv run pytest -q", body)
    assert ["uv", "run", "pytest", "-q"] in style_calls._command_segments(command)
    calls = (ToolCall("call-1", "Bash", {"command": command}, False, ""),)
    assert style_calls.frozen_tooling_used(calls) is False
