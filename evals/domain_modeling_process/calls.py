"""Read domain-modeling process actions out of a run's tool calls.

File edits, mutating shell commands, and read-only exploration are read from the calls a run made. Shell
commands are tokenized here rather than by `shlex` alone, because the grader needs boundaries that `shlex`
loses: a newline or a separator written without spaces still ends a command, and a `>` is only a redirection
when the shell would read it as one, not when it is a quoted argument.
"""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from evals.transcript import ToolCall

EDIT_TOOLS = frozenset({"Edit", "Write", "NotebookEdit", "MultiEdit"})
READ_ONLY_TOOLS = frozenset({"Read", "Grep", "Glob"})
READ_ONLY_PROGRAMS = frozenset(
    {"ls", "rg", "grep", "egrep", "fgrep", "cat", "head", "tail", "wc", "pwd", "tree", "stat"}
)
MUTATING_PROGRAMS = frozenset(
    {
        "chmod",
        "chown",
        "cp",
        "dd",
        "install",
        "ln",
        "mkdir",
        "mv",
        "patch",
        "rm",
        "rmdir",
        "shred",
        "tee",
        "touch",
        "truncate",
    }
)
# Only these subcommands read; every other `git` subcommand counts as mutating, including ones not listed here.
GIT_READ_ONLY = frozenset(
    {
        "blame",
        "cat-file",
        "describe",
        "diff",
        "for-each-ref",
        "grep",
        "help",
        "log",
        "ls-files",
        "ls-tree",
        "merge-base",
        "name-rev",
        "rev-list",
        "rev-parse",
        "shortlog",
        "show",
        "show-ref",
        "status",
        "version",
        "whatchanged",
    }
)
# A subcommand that mutates when it creates or deletes something but only lists when given no operand.
GIT_LISTING = frozenset({"branch", "tag", "remote", "stash", "config"})
GIT_LISTING_VERBS = frozenset({"list", "show", "get"})
GIT_MUTATING_FLAGS = frozenset(
    {
        "-c",
        "-C",
        "-d",
        "-D",
        "-m",
        "-M",
        "-u",
        "--add",
        "--copy",
        "--create",
        "--delete",
        "--edit",
        "--force",
        "--move",
        "--remove",
        "--set",
        "--track",
        "--unset",
    }
)
GIT_GLOBAL_VALUE_FLAGS = frozenset(
    {"-C", "-c", "--config-env", "--exec-path", "--git-dir", "--namespace", "--work-tree"}
)
GIT_VALUE_FLAGS = GIT_GLOBAL_VALUE_FLAGS | frozenset(
    {
        "-f",
        "-n",
        "--author",
        "--column",
        "--contains",
        "--file",
        "--format",
        "--get",
        "--get-all",
        "--get-regexp",
        "--grep",
        "--list",
        "--merged",
        "--no-merged",
        "--points-at",
        "--since",
        "--sort",
        "--until",
    }
)
FIND_MUTATING_FLAGS = frozenset({"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls"})
IN_PLACE_FLAGS = frozenset({"-i", "--in-place"})
ENV_VALUE_FLAGS = frozenset({"-u", "--unset", "-C", "--chdir"})
TIMEOUT_VALUE_FLAGS = frozenset({"-k", "-s", "--kill-after", "--signal"})
UV_RUN_VALUE_FLAGS = frozenset(
    {"--with", "-r", "--with-requirements", "--requirement", "-p", "--python", "--directory", "-C", "--project"}
)
_OPERATOR_CHARS = frozenset("();<>|&")
_DOUBLE_OPERATORS = frozenset({"&&", "||", ">>", "<<", ">&", "<&", ">|", "&>", "|&", ";;"})
_SEPARATORS = frozenset({";", ";;", "&", "&&", "|", "||", "|&", "\n", "(", ")"})
_REDIRECTION_OPERATORS = frozenset({">", ">>", ">|", "<", "<<", "<<<", "<>", ">&", "<&", "&>", "&>>"})
_INPUT_OPERATORS = frozenset({"<", "<<", "<<<", "<&"})
_FD_OPERATORS = frozenset({">&", "<&"})
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_PYTHON_FILE_WRITE = re.compile(r"\bopen\s*\([^)]*['\"][wax]|\.(?:write_text|write_bytes)\s*\(")
_PYTHON_REMOVE = re.compile(
    r"\b(?:os\.remove|os\.rename|os\.mkdir|os\.rmdir|shutil\.(?:copy|move|rmtree|copytree))\s*\("
)


@dataclass(frozen=True, slots=True)
class Token:
    """One shell token: a word, or an operator the shell itself would interpret."""

    text: str
    is_operator: bool = False


def file_edit_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run invoked a file-modifying tool, in call order, whether or not the call succeeded."""
    return tuple(index for index, item_call in enumerate(calls) if item_call.name in EDIT_TOOLS)


def mutating_bash_indices(calls: tuple[ToolCall, ...]) -> tuple[int, ...]:
    """Where a run invoked a mutating shell command, in call order, whether or not the call succeeded."""
    return tuple(
        index
        for index, item_call in enumerate(calls)
        if item_call.name == "Bash" and mutating_command(str(item_call.tool_input.get("command", "")))
    )


def explored_read_only(calls: tuple[ToolCall, ...]) -> bool:
    """Whether a run gathered evidence read-only.

    A successful Read, Grep, or Glob call, or a read-only Bash search, counts.
    """
    return any(_is_exploration(item_call) for item_call in calls)


def mutating_command(command: str) -> bool:
    """Whether any segment of a shell command writes a file or runs a mutating program."""
    return any(_segment_mutating(segment) for segment in segments(command))


def segments(command: str) -> tuple[tuple[Token, ...], ...]:
    """A command split into the segments the shell runs, each as its tokens, dropping empty segments."""
    result: list[list[Token]] = [[]]
    for token in tokens(command):
        if token.is_operator and token.text in _SEPARATORS:
            result.append([])
        else:
            result[-1].append(token)
    return tuple(tuple(segment) for segment in result if segment)


def tokens(command: str) -> tuple[Token, ...]:
    """Tokenize a shell command, keeping the operators the shell itself interprets as separate tokens.

    Quotes and backslashes mark their contents as words, so a quoted `>` is an argument rather than a
    redirection. A newline ends a command, as it does for the shell, so a multi-line call cannot hide a second
    command behind the first.
    """
    return _Scan().feed(command)


@dataclass(slots=True)
class _Scan:
    """The tokenizer's state while it reads one command."""

    result: list[Token]
    word: list[str]
    quote: str = ""

    def __init__(self) -> None:
        self.result = []
        self.word = []
        self.quote = ""

    def feed(self, command: str) -> tuple[Token, ...]:
        """Read the whole command, returning its tokens."""
        index = 0
        while index < len(command):
            index += self.read(command, index)
        self._flush()
        return tuple(self.result)

    def read(self, command: str, index: int) -> int:
        """Read the character at `index`, appending what it names, and return how far to advance."""
        return self._read_quoted(command, index) if self.quote else self._read_unquoted(command, index)

    def _read_quoted(self, command: str, index: int) -> int:
        """Read one character inside quotes: the closing quote, an escape, or literal text."""
        char = command[index]
        if char == self.quote:
            self.quote = ""
            return 1
        if char == "\\" and self.quote == '"' and index + 1 < len(command):
            self.word.append(command[index + 1])
            return 2
        self.word.append(char)
        return 1

    def _read_unquoted(self, command: str, index: int) -> int:
        """Read one character outside quotes."""
        char = command[index]
        if char in {"'", '"'}:
            self.quote = char
            return 1
        if char == "\\" and index + 1 < len(command):
            self.word.append(command[index + 1])
            return 2
        if char == "\n":
            self._flush()
            self.result.append(Token("\n", True))
            return 1
        if char.isspace():
            self._flush()
            return 1
        if char in _OPERATOR_CHARS:
            self._flush()
            operator, advance = _operator_at(command, index)
            self.result.append(Token(operator, True))
            return advance
        self.word.append(char)
        return 1

    def _flush(self) -> None:
        """Append the pending word to the result and clear it."""
        if self.word:
            self.result.append(Token("".join(self.word)))
            self.word.clear()


def _operator_at(command: str, index: int) -> tuple[str, int]:
    """The operator starting at `index`, two characters when the shell reads them as one, and its length."""
    pair = command[index : index + 2]
    return (pair, 2) if pair in _DOUBLE_OPERATORS else (command[index], 1)


def _is_exploration(item_call: ToolCall) -> bool:
    """Whether one successful call is read-only exploration; an errored or never-run call is no evidence."""
    if item_call.is_error or item_call.never_ran:
        return False
    if item_call.name in READ_ONLY_TOOLS:
        return True
    if item_call.name != "Bash":
        return False
    return _bash_is_read_only(str(item_call.tool_input.get("command", "")))


def _bash_is_read_only(command: str) -> bool:
    """Whether every segment of a Bash command is a read-only search, ignoring bare `cd` segments."""
    parsed = segments(command)
    programs = [(segment, _program(segment)) for segment in parsed]
    present = [program for _, program in programs if program]
    if not present or any(_segment_mutating(segment) for segment in parsed):
        return False
    return all(_program_read_only(program, _words(segment)) for segment, program in programs if program)


def _program_read_only(program: str, words: list[str]) -> bool:
    """Whether one segment's program only reads: a known reader, `find` without a mutating flag, or read-only Git."""
    if program in READ_ONLY_PROGRAMS:
        return True
    if program == "find":
        return not _find_mutating(words)
    if program == "git":
        return _git_read_only(words)
    return False


def _words(segment: tuple[Token, ...]) -> list[str]:
    """The word tokens of a segment, without the redirection operators the shell would consume."""
    return [token.text for token in segment if not token.is_operator]


def _program(segment: tuple[Token, ...]) -> str:
    """The program a segment runs, without its wrappers or a leading path; "" for a bare `cd`."""
    words = _strip_wrappers(_words(segment))
    return _basename(words[0]) if words else ""


def _basename(token: str) -> str:
    """The file name of a program token, so `/usr/bin/rm` is the `rm` program."""
    return PurePosixPath(token.replace("\\", "/")).name


def _segment_mutating(segment: tuple[Token, ...]) -> bool:
    """Whether one shell segment writes a file or runs a mutating program."""
    words = _words(segment)
    program = _program(segment)
    joined = " ".join(words)
    in_place = any(token in IN_PLACE_FLAGS or token.startswith("--in-place=") for token in words)
    return (
        _has_file_redirection(segment)
        or _PYTHON_FILE_WRITE.search(joined) is not None
        or _PYTHON_REMOVE.search(joined) is not None
        or program in MUTATING_PROGRAMS
        or (program in {"sed", "perl"} and in_place)
        or (program == "find" and _find_mutating(words))
        or (program == "git" and not _git_read_only(words))
    )


def _find_mutating(words: list[str]) -> bool:
    """Whether a `find` segment deletes, executes, or writes through one of its action flags."""
    return any(token in FIND_MUTATING_FLAGS or token.startswith(("-exec", "-ok")) for token in words)


def _git_read_only(words: list[str]) -> bool:
    """Whether a `git` segment only reads, by allowlist: a subcommand outside the read-only set mutates."""
    subcommand = _git_subcommand(words)
    if subcommand in GIT_READ_ONLY:
        return True
    return subcommand in GIT_LISTING and _listing_only(words, subcommand)


def _git_subcommand(words: list[str]) -> str:
    """The subcommand a `git` segment runs, skipping the value of a global option such as `-C /repo`."""
    index = 1
    while index < len(words):
        if words[index].startswith("-"):
            index += 2 if words[index] in GIT_GLOBAL_VALUE_FLAGS and index + 1 < len(words) else 1
            continue
        return words[index]
    return ""


def _listing_only(words: list[str], subcommand: str) -> bool:
    """Whether a listing subcommand only lists: no mutating flag and no operand beyond a listing verb."""
    rest = words[words.index(subcommand) + 1 :]
    if any(token in GIT_MUTATING_FLAGS for token in rest):
        return False
    return all(operand in GIT_LISTING_VERBS for operand in _operands(rest))


def _operands(words: list[str]) -> list[str]:
    """The positional operands of a command's words, skipping the values of the flags that take one."""
    operands: list[str] = []
    index = 0
    while index < len(words):
        if words[index].startswith("-"):
            index += 2 if words[index] in GIT_VALUE_FLAGS and index + 1 < len(words) else 1
            continue
        operands.append(words[index])
        index += 1
    return operands


def _has_file_redirection(segment: tuple[Token, ...]) -> bool:
    """Whether a segment redirects output to a file other than `/dev/null`; fd duplications are not writes."""
    for index, token in enumerate(segment):
        if not token.is_operator or token.text not in _REDIRECTION_OPERATORS:
            continue
        target = segment[index + 1].text if _has_word_at(segment, index + 1) else ""
        if _redirect_writes(token.text, target):
            return True
    return False


def _has_word_at(segment: tuple[Token, ...], index: int) -> bool:
    """Whether `segment` holds a word token at `index`."""
    return index < len(segment) and not segment[index].is_operator


def _redirect_writes(operator: str, target: str) -> bool:
    """Whether one redirection operator, with its target, writes to a real file."""
    if operator in _INPUT_OPERATORS:
        return False
    if not target or target == "/dev/null" or target.startswith("&"):
        return False
    return not (operator in _FD_OPERATORS and target.isdigit())


def _strip_wrappers(words: list[str]) -> list[str]:
    """Drop leading `cd` wrappers, env assignments, and `env`/`timeout`/`uv run`/`python -m` wrappers."""
    rest = list(words)
    while rest:
        stripped = _strip_one_wrapper(rest)
        if stripped is None:
            return []
        if stripped == rest:
            return rest
        rest = stripped
    return rest


def _strip_one_wrapper(words: list[str]) -> list[str] | None:
    """Strip one leading wrapper from `words`; None when the segment (`cd ...`) runs no command itself."""
    if _basename(words[0]) == "cd":
        return None
    if _ENV_ASSIGNMENT.match(words[0]):
        return words[1:]
    return _wrapper_rest(words)


def _wrapper_rest(words: list[str]) -> list[str]:
    """`words` without its `env`/`timeout`/`uv run`/`python -m` wrapper, or unchanged when it has none."""
    program = _basename(words[0])
    if program == "env":
        return _strip_flag_values(words[1:], ENV_VALUE_FLAGS)
    if program == "timeout":
        return _strip_timeout(words[1:])
    if len(words) >= 2 and program == "uv" and words[1] == "run":
        return _strip_flag_values(words[2:], UV_RUN_VALUE_FLAGS)
    if len(words) >= 2 and program in {"python", "python3"} and words[1] == "-m":
        return [program, *words[2:]]
    return words


def _strip_timeout(words: list[str]) -> list[str]:
    """Drop `timeout` options and its one duration argument, leaving the command it wraps."""
    rest = _strip_flag_values(words, TIMEOUT_VALUE_FLAGS)
    if rest and rest[0] == "--":
        rest = rest[1:]
    return rest[1:] if rest else rest


def _strip_flag_values(words: list[str], value_flags: frozenset[str]) -> list[str]:
    """Drop leading `-flag` tokens, plus the separate value of a flag that takes one."""
    rest = list(words)
    while rest and rest[0].startswith("-") and rest[0] != "-":
        flag = rest.pop(0)
        if "=" not in flag and flag in value_flags and rest:
            rest.pop(0)
    return rest
