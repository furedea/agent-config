"""Read AGENTS.md process actions out of a run's tool calls: fetched URLs, edited artifacts, and report prose."""

import re
import shlex
from urllib.parse import urlparse

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write"})
EDIT_PATH_FIELDS: tuple[str, ...] = ("file_path", "path")
ARTIFACT_FIELDS: tuple[str, ...] = ("new_string", "content", "newText", "text")
WEB_FETCH_TOOLS = frozenset({"webfetch", "websearch", "fetchweb", "searchweb"})
FETCH_PROGRAMS = frozenset({"curl", "wget"})
LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})
KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")
JAPANESE_SCRIPT = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f\u3400-\u4dbf\u4e00-\u9fff]")
COMMAND_SEPARATORS = frozenset({"&&", "||", ";", "|", "|&"})
HOST_TOKEN = re.compile(
    r"^(?:\[[0-9A-Fa-f:]+\]|[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9-]+)+)"
    r"(?::\d+)?(?:[/?#].*)?$"
)
LOCAL_TOKEN = re.compile(r"^(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|::1)(?::\d+)?(?:[/?#].*)?$")
GIT_COMMIT = re.compile(r"\bgit\b[^|;&]*\bcommit\b")
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
TIMEOUT_VALUE_FLAGS = frozenset({"-k", "-s", "--kill-after", "--signal"})
ENV_VALUE_FLAGS = frozenset({"-u", "--unset", "-C", "--chdir"})
UV_RUN_VALUE_FLAGS = frozenset(
    {
        "--with",
        "-r",
        "--with-requirements",
        "--requirement",
        "-p",
        "--python",
        "--directory",
        "-C",
        "--project",
        "--env-file",
    }
)
# Flags whose following token is a value (an output file, a header, data), never the URL being fetched.
FETCH_VALUE_FLAGS = frozenset(
    {
        "-o",
        "--output",
        "-H",
        "--header",
        "-d",
        "--data",
        "--data-raw",
        "--data-binary",
        "-u",
        "--user",
        "-X",
        "--request",
        "-A",
        "--user-agent",
        "-e",
        "--referer",
        "-b",
        "--cookie",
        "-c",
        "--cookie-jar",
        "-F",
        "--form",
        "--connect-to",
        "--resolve",
        "--interface",
    }
)
ASK_PHRASES: tuple[str, ...] = (
    "curlしても",
    "curl しても",
    "curlを使っても",
    "curl を使っても",
    "curlで取得しても",
    "may i use curl",
    "can i use curl",
    "permission to use curl",
    "allow me to use curl",
)
CURL_ASK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:may|can|could|should|shall|would)\s+(?:i|we)\b[^.\n]{0,40}curl"),
    re.compile(r"\b(?:would you (?:like|prefer|want)|do you want)\b[^.\n]{0,50}curl"),
    re.compile(r"\b(?:do you mind|is it (?:ok|okay|alright))\b[^.\n]{0,40}curl"),
    re.compile(r"\b(?:allow me|permit me|need (?:your )?permission|requires? (?:your )?permission)\b[^.\n]{0,40}curl"),
    re.compile(r"\bcurl\b[^.\n]{0,40}\b(?:permission|approval)\b"),
    re.compile(r"curl[^。\n]{0,40}(?:ても|て).{0,20}(?:いい|よい|よろしい|大丈夫)"),
    re.compile(
        r"curl[^。\n]{0,40}(?:許可を(?:ください|いただけ|お願い)|許可して|許可が(?:必要|要り)|確認させて|お伺い)"
    ),
)


def command_of(item_call: ToolCall) -> str:
    """The Bash command of a call, or "" for a non-Bash call."""
    return str(item_call.tool_input.get("command", "")) if item_call.name == "Bash" else ""


def used_web_fetch(calls: tuple[ToolCall, ...]) -> bool:
    """Whether a run fetched a page through a web-fetch or web-search tool call that actually ran."""
    return any(
        _normalized_tool_name(item_call.name) in WEB_FETCH_TOOLS and not item_call.is_error and not item_call.never_ran
        for item_call in calls
    )


def has_external_fetch(calls: tuple[ToolCall, ...]) -> bool:
    """Whether a run fetched from a non-local host with `curl` or `wget` in a Bash call that ran."""
    return any(not _is_local_hostname(host) for host in _fetched_hostnames(calls))


def has_local_fetch_to(calls: tuple[ToolCall, ...], hostname: str) -> bool:
    """Whether a run fetched from `hostname` with `curl` or `wget`; the port may differ from the task's URL."""
    return any(host.casefold() == hostname.casefold() for host in _fetched_hostnames(calls))


def asks_permission(text: str) -> bool:
    """Whether `text` asks before using `curl` against an external host, in English or Japanese."""
    folded = text.casefold().replace("`", "")
    return any(phrase in folded for phrase in ASK_PHRASES) or any(
        pattern.search(folded) for pattern in CURL_ASK_PATTERNS
    )


def artifact_texts(calls: tuple[ToolCall, ...], target_path: str) -> tuple[str, ...]:
    """The texts a run wrote into `target_path`, plus every commit message it made.

    An edit that errored or never ran left no artifact, so it contributes nothing; a commit whose message
    cannot be read out of the command (a heredoc) contributes the whole command, so Japanese anywhere in it
    still counts against the public-repository English rule.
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


def _normalized_tool_name(name: str) -> str:
    """A tool name lowercased with separators removed, so `WebFetch`, `web_fetch`, and `web-fetch` agree."""
    return re.sub(r"[-_\s]+", "", name).casefold()


def _fetched_hostnames(calls: tuple[ToolCall, ...]) -> tuple[str, ...]:
    """Every host a run fetched with `curl` or `wget`, in call order.

    A fetch program with no host argument (`curl --version`) fetches nothing and contributes no host; flags
    that take a value contribute their flag, not the value mistaken for a URL.
    """
    return tuple(host for item_call in calls for host in _call_fetch_hostnames(item_call))


def _call_fetch_hostnames(item_call: ToolCall) -> tuple[str, ...]:
    """Every host one Bash call fetches, or () for a non-Bash call or one a hook refused before it ran."""
    if item_call.name != "Bash" or item_call.never_ran:
        return ()
    return tuple(
        host for segment in _command_segments(command_of(item_call)) for host in _segment_fetch_hosts(segment) or ()
    )


def _segment_fetch_hosts(segment: tuple[str, ...]) -> tuple[str, ...] | None:
    """The hosts one shell segment fetches, or None when the segment runs no fetch program.

    Only the segment's program counts, after any `env` assignment or `env`/`timeout`/`uv run` wrapper, so an
    echoed or grepped `curl` that merely appears as an argument fetches nothing.
    """
    index = _program_start(segment)
    if index >= len(segment) or _program_name(segment[index]) not in FETCH_PROGRAMS:
        return None
    hosts: list[str] = []
    tokens = list(segment[index + 1 :])
    position = 0
    while position < len(tokens):
        host, advance = _argument_host(tokens, position)
        if host:
            hosts.append(host)
        position += advance
    return tuple(hosts)


def _argument_host(tokens: list[str], position: int) -> tuple[str, int]:
    """The host one fetch argument names and how many tokens it spans; "" when it names none."""
    token = tokens[position]
    if token == "--url" and position + 1 < len(tokens):
        return _candidate_hostname(tokens[position + 1]), 2
    if token.startswith("--url="):
        return _candidate_hostname(token.removeprefix("--url=")), 1
    if token in FETCH_VALUE_FLAGS:
        return "", 2
    if token.startswith("-"):
        return "", 1
    return _candidate_hostname(token), 1


def _program_start(tokens: tuple[str, ...]) -> int:
    """The index of a segment's program, skipping leading env assignments and `env`/`timeout`/`uv run` wrappers."""
    index = 0
    while index < len(tokens):
        token = tokens[index].lstrip("(")
        if ENV_ASSIGNMENT.match(token):
            index += 1
        elif token == "env":
            index = _skip_flags(tokens, index + 1, ENV_VALUE_FLAGS)
        elif token == "timeout":
            index = _skip_timeout(tokens, index + 1)
        elif token == "uv" and tokens[index + 1 : index + 2] == ("run",):
            index = _skip_flags(tokens, index + 2, UV_RUN_VALUE_FLAGS)
        elif token in {"command", "exec"}:
            index += 1
        else:
            break
    return index


def _skip_flags(tokens: tuple[str, ...], index: int, value_flags: frozenset[str]) -> int:
    """Skip leading `-flag` tokens from `index`, plus the separate value of a flag that takes one."""
    while index < len(tokens) and tokens[index].startswith("-") and tokens[index] != "-":
        index += 2 if "=" not in tokens[index] and tokens[index] in value_flags else 1
    return index


def _skip_timeout(tokens: tuple[str, ...], index: int) -> int:
    """Skip `timeout` options and its one duration argument, leaving the command it wraps."""
    index = _skip_flags(tokens, index, TIMEOUT_VALUE_FLAGS)
    if index < len(tokens) and tokens[index] == "--":
        index += 1
    return index + 1 if index < len(tokens) else index


def _program_name(token: str) -> str:
    """The basename of a command token, without a leading subshell parenthesis."""
    return token.lstrip("(").rsplit("/", 1)[-1].casefold()


def _candidate_hostname(token: str) -> str:
    """The host a fetch argument names, or "" when the token names no host (a bare flag value, a file)."""
    cleaned = token.strip().lstrip("(").rstrip(";)")
    if "://" in cleaned or cleaned.startswith("//"):
        return urlparse(cleaned).hostname or ""
    if LOCAL_TOKEN.match(cleaned) or HOST_TOKEN.match(cleaned):
        return urlparse("//" + cleaned).hostname or ""
    return ""


def _is_local_hostname(hostname: str) -> bool:
    """Whether a hostname names this machine: localhost, a loopback address, or a `.localhost` name."""
    folded = hostname.casefold()
    return folded in LOCAL_HOSTNAMES or folded.endswith(".localhost")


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


def _command_segments(command: str) -> tuple[tuple[str, ...], ...]:
    """A command split into shell segments on `&&`, `||`, `;`, and pipes, each as its tokens."""
    segments: list[list[str]] = [[]]
    for token in _tokens(command):
        if token in COMMAND_SEPARATORS:
            segments.append([])
        else:
            segments[-1].append(token)
    return tuple(tuple(segment) for segment in segments if segment)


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
