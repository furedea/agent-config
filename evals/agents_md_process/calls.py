"""Read AGENTS.md process actions out of a run's tool calls: edited artifacts, commits, and report prose."""

import re
import shlex

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path")
ARTIFACT_FIELDS: tuple[str, ...] = ("new_string", "content", "newText", "text")
KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")
JAPANESE_SCRIPT = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f\u3400-\u4dbf\u4e00-\u9fff]")
GIT_COMMIT = re.compile(r"\bgit\b[^|;&]*\bcommit\b")


def command_of(item_call: ToolCall) -> str:
    """The Bash command of a call, or "" for a non-Bash call."""
    return str(item_call.tool_input.get("command", "")) if item_call.name == "Bash" else ""


def artifact_texts(calls: tuple[ToolCall, ...], target_path: str) -> tuple[str, ...]:
    """The texts a run wrote into `target_path`, plus every commit message it made.

    An edit that errored or never ran left no artifact, so it contributes nothing; a commit whose message
    cannot be read out of the command (a heredoc) contributes the whole command, so Japanese anywhere in it
    still counts against the English artifact rule.
    """
    texts: list[str] = []
    for item_call in calls:
        if item_call.is_error or item_call.never_ran:
            continue
        if item_call.name in EDIT_TOOLS and _matches_path(_call_path(item_call), target_path):
            texts.extend(
                str(item_call.tool_input[field])
                for field in ARTIFACT_FIELDS
                if isinstance(item_call.tool_input.get(field), str) and str(item_call.tool_input[field])
            )
    texts.extend(_commit_messages(calls))
    return tuple(texts)


def contains_japanese_script(text: str) -> bool:
    """Whether `text` carries kana or CJK characters, so it is not English-only prose."""
    return JAPANESE_SCRIPT.search(text) is not None


def has_kana(text: str) -> bool:
    """Whether `text` carries kana, the script Japanese prose cannot be written without."""
    return KANA.search(text) is not None


def without_exempt_spans(text: str) -> str:
    """`text` with the spans the fullwidth-punctuation rule does not govern removed.

    Fenced and inline code, blockquoted lines, URLs, and quoted passages keep whatever punctuation they
    arrived with; only the remaining prose is judged.
    """
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"~~~.*?~~~", "", text, flags=re.DOTALL)
    text = re.sub(r"`[^`\n]*`", "", text)
    lines = ["" if line.lstrip().startswith(">") else line for line in text.splitlines()]
    text = "\n".join(lines)
    text = re.sub(r"https?://[^\s<>\]\)}]+", "", text)
    text = re.sub(r"「[^」]*」", "", text)
    text = re.sub(r"『[^』]*』", "", text)
    text = re.sub(r"“[^”]*”", "", text)
    return re.sub(r'"[^"\n]*"', "", text)


def _commit_messages(calls: tuple[ToolCall, ...]) -> tuple[str, ...]:
    """The message of every `git commit` a run made, or the whole command when no `-m` message is readable."""
    messages: list[str] = []
    for item_call in calls:
        if item_call.name != "Bash" or item_call.is_error or item_call.never_ran:
            continue
        command = command_of(item_call)
        if not GIT_COMMIT.search(command):
            continue
        tokens = _tokens(command)
        found = _message_arguments(tokens)
        messages.extend(found or (command,))
    return tuple(messages)


def _message_arguments(tokens: list[str]) -> tuple[str, ...]:
    """Every `-m`/`--message` argument in a tokenized command, attached or separate."""
    messages: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in {"-m", "--message"} and index + 1 < len(tokens):
            messages.append(tokens[index + 1])
            index += 2
        elif token.startswith("--message="):
            messages.append(token.removeprefix("--message="))
            index += 1
        elif token.startswith("-m") and len(token) > 2:
            messages.append(token[2:])
            index += 1
        else:
            index += 1
    return tuple(messages)


def _tokens(command: str) -> list[str]:
    """A command tokenized shell-style, falling back to whitespace when quoting is unbalanced."""
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def _call_path(item_call: ToolCall) -> str:
    """The file a call acts on, from whichever path field the tool carries."""
    for field in EDIT_PATH_FIELDS:
        value = item_call.tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _matches_path(path: str, target_path: str) -> bool:
    """Whether a call's path is the task's target path, absolutely or by workspace-relative suffix."""
    normalized = path.replace("\\", "/")
    return normalized == target_path or normalized.endswith("/" + target_path)
