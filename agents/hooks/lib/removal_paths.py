"""Let rm run unprompted only on files inside the worktree and the session's temporary directories.

Provider prefix rules see words, not paths, so this guard resolves each operand instead. Git cannot
restore what rm deletes, so Git metadata, paths outside those roots, operands known only at run
time, and recursive removal ask, and so does rm beside any program that is not a listed
read-only one, since it may move the working directory or create a link before rm runs. A tilde,
$HOME, or $PWD spelling resolves beforehand, as does a glob whose literal parent directory lies
inside those roots, so those run unprompted like the literal paths they name.
"""

import fnmatch
import os
import re
from pathlib import Path

import automation_paths
import command_policy
import hook_decision
import literal_words
import session_snapshot
import shell_inspection
import shell_syntax
import system_programs
from hook_decision import Verdict

PROGRAM = "rm"
RECURSIVE_SHORT = frozenset("rR")
RECURSIVE_LONG = "--recursive"
GIT_DIRECTORY = ".git"
# Programs that may share a command with rm: they neither move the working directory nor create
# files, so rm's operands still name what they named when the guard resolved them. A wrapper here
# runs its rm, which the guard judges as its own call. The builtins are named bare without an
# assignment before them, so neither a path nor an inherited PATH can swap in another program; ls
# is external, so it counts only as a system program. printf counts only without its -v form, which
# assigns a variable instead of writing to standard output.
COMPANIONS = frozenset({"echo", "true", "false", "test", "[", "pwd", "printf", "ls"})
WRAPPERS = frozenset({"command", "nohup", "nice", "time", "timeout", "stdbuf"})
# Companions the shell runs itself; every other program, rm and ls included, is found through PATH.
BUILTINS = frozenset({"echo", "true", "false", "test", "[", "pwd", "printf", "command"})
# A printf conversion specifier that assigns to a shell variable (e.g. %n, %1$n).
PRINTF_ASSIGN_SPECIFIER = re.compile(r"%[^a-zA-Z%]*n")
# A plain $HOME or $PWD spelling, optionally followed by a path suffix starting with a slash.
HOME_SPELLING = re.compile(r"(?:\$HOME|\$\{HOME\})(/.*)?", re.DOTALL)
PWD_SPELLING = re.compile(r"(?:\$PWD|\$\{PWD\})(/.*)?", re.DOTALL)
# Characters that make an unquoted expansion split into several words or glob at run time.
SPLIT_RISK = re.compile(r"[\s*?\[\]{}`$~]")
GLOB_CHARACTERS = frozenset("*?[")
# Shell-specific glob syntax (extended globs, negation, alternation, ...) and POSIX character
# classes can match names a plain glob reading cannot foresee, dotfiles included, so they ask.
GLOB_SYNTAX = re.compile(r"[()|<>^#~]|\[:|\[=|\[\.")
# System temporary roots other programs and users share; only a session's own directory below one counts.
SHARED_TEMPORARY_ROOTS = frozenset(
    Path(path).resolve() for path in ("/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp", "/dev/shm")
)
# Variables naming the parent a provider creates its session directories in; only its claude-* children
# count, and a general TMPDIR counts only as such a directory directly below a shared root.
PROVIDER_TEMPORARY_VARIABLES = ("CLAUDE_TMPDIR", "CLAUDE_CODE_TMPDIR")
PROVIDER_TEMPORARY_PREFIX = "claude-"
# macOS's per-user temporary directory, which every program the user runs shares.
PER_USER_TEMPORARY_ROOT = re.compile(r"/(private/)?var/folders/[^/]+/[^/]+/T")


def objection(payload: dict, command: str, commands: tuple[shell_syntax.Command, ...]) -> Verdict:
    """Ask when any rm call may delete something outside the session's writable roots or Git's own files."""
    calls = [candidate for item in commands if (candidate := command_policy.canonical(item)).arguments[0] == PROGRAM]
    if not calls:
        return hook_decision.ALLOW
    preview = shell_syntax.command_preview(calls[0].raw)
    if (unsafe := next((item for item in commands if not _is_safe_companion(item)), None)) is not None:
        other = unsafe.arguments[0] or "''"
        return hook_decision.ask(
            f"Needs review: rm shares the command with '{other}', which may change the working directory or the "
            f"file a path names, so its operands cannot be resolved beforehand.\n\nCommand: {preview}",
            PROGRAM,
        )
    directory = automation_paths.working_directory(payload)
    roots = _writable_roots(directory) if directory is not None else ()
    if shell_inspection.changes_variables(command) or _has_unjudged_expansion(command, commands, directory):
        return hook_decision.ask(
            f"Needs review: rm runs beside a variable change or an expansion, which can change PATH and so the "
            f"program it runs."
            f"\n\nCommand: {preview}",
            PROGRAM,
        )
    programs = [item.arguments[0] or "''" for item in commands if not _runs_a_system_program(item, roots)]
    if program := next(iter(programs), ""):
        return hook_decision.ask(
            f"Needs review: '{program}' does not resolve to a system program, so it may not be the program the "
            f"guard judged.\n\nCommand: {preview}",
            PROGRAM,
        )
    reason = next((reason for call in calls if (reason := _call_reason(call, directory, roots))), "")
    if not reason:
        return hook_decision.ALLOW
    return hook_decision.ask(f"Needs review: rm {reason}.\n\nCommand: {preview}", PROGRAM)


def _writable_roots(directory: Path) -> tuple[Path, ...]:
    """The worktree holding the directory, if any, and the session's own temporary directories."""
    root = worktree_root(directory)
    return (() if root is None else (root,)) + _session_temporary_roots()


def worktree_root(directory: Path) -> Path | None:
    """The narrower of git's worktree and the nearest directory holding a valid `.git`, or None if they disagree.

    Git's answer follows settings such as core.worktree, and a `.git` can be planted, so neither alone
    is trusted: each can only narrow what the other reports.
    """
    on_disk = next((folder for folder in (directory, *directory.parents) if _is_git_entry(folder / ".git")), None)
    try:
        reported = session_snapshot.repository_root(directory).resolve()
    except session_snapshot.SnapshotError:
        return None
    if on_disk is None:
        return None
    if on_disk.is_relative_to(reported):
        return on_disk
    return reported if reported.is_relative_to(on_disk) else None


def _is_git_entry(path: Path) -> bool:
    """A repository directory with HEAD and objects, or a gitfile naming a git directory with HEAD."""
    if path.is_dir() and not path.is_symlink():
        return (path / "HEAD").is_file() and (path / "objects").is_dir()
    try:
        text = path.read_text() if path.is_file() and not path.is_symlink() else ""
    except OSError:
        return False
    prefix, _, target = text.strip().partition("gitdir:")
    return not prefix and bool(target.strip()) and ((path.parent / target.strip()) / "HEAD").is_file()


def _session_temporary_roots() -> tuple[Path, ...]:
    """Temporary directories the provider issued for this session; a general TMPDIR may be any shared tree."""
    parents = [
        Path(value).expanduser().resolve() for name in PROVIDER_TEMPORARY_VARIABLES if (value := os.environ.get(name))
    ]
    own = f"{PROVIDER_TEMPORARY_PREFIX}{os.getuid()}"
    roots = [parent / own for parent in parents if (parent / own).is_dir()]
    general = os.environ.get("TMPDIR")
    if general and (root := Path(general).expanduser().resolve()).parent in SHARED_TEMPORARY_ROOTS:
        roots += [root] if root.name == own else []
    return tuple(
        root
        for root in roots
        if root not in SHARED_TEMPORARY_ROOTS and not PER_USER_TEMPORARY_ROOT.fullmatch(root.as_posix())
    )


def _has_unjudged_expansion(command: str, commands: tuple[shell_syntax.Command, ...], directory: Path | None) -> bool:
    """Whether any text expands at run time in a place this guard cannot resolve beforehand.

    Keeps the whole-command `literal_words.has_literal_words` check, relaxing only the exact source
    spans of judged rm operand words (a tilde, $HOME, or $PWD spelling, or a final-component glob).
    Expansions outside CallExpr (such as `[[ ... ]]`, `for`, `case`, heredocs), zsh `=name` words,
    assignments, redirection targets, options, program names, and companion words all still ask.
    """
    if literal_words.has_literal_words(command):
        return False
    if any(_item_has_unjudged_expansion(item, directory) for item in commands):
        return True
    return not literal_words.has_literal_words(_mask_judged_rm_operands(command, commands, directory))


def _mask_judged_rm_operands(command: str, commands: tuple[shell_syntax.Command, ...], directory: Path | None) -> str:
    """Replace only the exact source spans of judged rm operands with a safe placeholder."""
    try:
        tree = shell_syntax.syntax_tree(command)
    except shell_syntax.UnsupportedSyntaxError:
        return command
    calls = [c for item in commands if (c := command_policy.canonical(item)).arguments[0] == PROGRAM]
    judged = [
        (c.words, frozenset(i for i in _operand_indexes(c) if _classified_operand(c, i, directory)[1] != "unknown"))
        for c in calls
    ]
    data = command.encode()
    spans = [
        span
        for node in shell_syntax.nodes(tree)
        if node.get("Type") == "CallExpr"
        for span in _call_operand_spans(node.get("Args", []), data, judged)
    ]
    return _replace_spans(data, spans) if spans else command


def _call_operand_spans(
    args: list[dict],
    data: bytes,
    judged: list[tuple[tuple[str, ...], frozenset[int]]],
) -> list[tuple[int, int]]:
    sources = tuple(data[arg["Pos"]["Offset"] : arg["End"]["Offset"]].decode() for arg in args)
    matched = next(
        (
            (words, indexes)
            for words, indexes in judged
            if len(sources) >= len(words) and sources[-len(words) :] == words
        ),
        None,
    )
    if matched is None:
        return []
    words, indexes = matched
    base = len(sources) - len(words)
    return [(args[base + index]["Pos"]["Offset"], args[base + index]["End"]["Offset"]) for index in indexes]


def _replace_spans(data: bytes, spans: list[tuple[int, int]]) -> str:
    kept: list[bytes] = []
    cursor = 0
    for begin, end in sorted(set(spans)):
        if begin < cursor:
            continue
        kept.extend((data[cursor:begin], b"x"))
        cursor = end
    kept.append(data[cursor:])
    return b"".join(kept).decode()


def _item_has_unjudged_expansion(item: shell_syntax.Command, directory: Path | None) -> bool:
    """Whether one segment expands at run time in a place the guard cannot resolve beforehand."""
    if any(not literal_words.has_literal_words(target) for target in (*item.assignments, *item.redirections)):
        return True
    canonical = command_policy.canonical(item)
    return any(_word_is_unjudged(canonical, index, directory) for index in range(len(canonical.arguments)))


def _word_is_unjudged(call: shell_syntax.Command, index: int, directory: Path | None) -> bool:
    """Whether one word expands at run time, other than in a judgeable rm operand form."""
    if not call.dynamic[index] and not call.spreading[index]:
        return False
    operands = _operand_indexes(call) if call.arguments[0] == PROGRAM else frozenset()
    if index in operands:
        return _classified_operand(call, index, directory)[1] == "unknown"
    return True


def _operand_indexes(call: shell_syntax.Command) -> frozenset[int]:
    """Operand word indexes of an rm call, mirroring `_split`: options before `--` are not operands."""
    indexes: set[int] = set()
    ended = False
    for index in range(1, len(call.arguments)):
        dynamic = call.dynamic[index] or call.spreading[index]
        if not ended and call.arguments[index] == "--":
            ended = True
        elif not ended and not dynamic and call.arguments[index].startswith("-") and call.arguments[index] != "-":
            continue
        else:
            indexes.add(index)
    return frozenset(indexes)


def _is_safe_companion(item: shell_syntax.Command) -> bool:
    """Whether the segment is rm itself, or a listed read-only program or wrapper named bare with no assignment."""
    candidate = command_policy.canonical(item)
    name = candidate.arguments[0]
    if name == PROGRAM:
        return True
    bare = (
        not item.program_is_dynamic
        and item.arguments[0] == name
        and not shell_inspection.has_prefix_assignment(item.raw, name)
    )
    if not bare or name not in COMPANIONS | WRAPPERS:
        return False
    return name != "printf" or not _printf_assigns(candidate.arguments)


def _printf_assigns(arguments: tuple[str, ...]) -> bool:
    """Whether printf assigns a variable, either through `-v` or a `%n` conversion in its format."""
    format_index: int | None = None
    for index in range(1, len(arguments)):
        argument = arguments[index]
        if argument == "--":
            format_index = index + 1
            break
        if not argument.startswith("-") or argument == "-":
            format_index = index
            break
        if "v" in argument[1:]:
            return True
    if format_index is None or format_index >= len(arguments):
        return False
    return bool(PRINTF_ASSIGN_SPECIFIER.search(arguments[format_index].replace("%%", "")))


def _runs_a_system_program(item: shell_syntax.Command, roots: tuple[Path, ...]) -> bool:
    """A builtin the shell runs itself, or a root-owned system program run with no assignment before it.

    Behind an external wrapper even a builtin's name is looked up on PATH, an assignment such as PATH or
    LD_PRELOAD before a call can change which program runs, and a PATH entry before the program that the
    session can write could gain a program of the same name before the command runs.
    """
    if item.arguments[0] in BUILTINS and not item.wrapper_depth:
        return not system_programs.inherits_execution_overrides()
    earlier = [] if "/" in item.arguments[0] else system_programs.search_path_before(item.arguments[0])
    writable = any(entry.resolve().is_relative_to(root) for entry in earlier for root in roots)
    return (
        not writable
        and not shell_inspection.has_prefix_assignment(item.raw, item.words[0])
        and system_programs.is_system_program(item.arguments[0])
    )


def _call_reason(call: shell_syntax.Command, directory: Path | None, roots: tuple[Path, ...]) -> str:
    if call.appends_input:
        return "takes more operands from xargs, which are known only at run time"
    options, operands = _split(call, directory)
    if any(_is_recursive(option) for option in options):
        return "removes directory trees, which Git cannot restore"
    if directory is None:
        return "runs from an unknown working directory"
    return next((reason for operand in operands if (reason := _operand_reason(operand, directory, roots))), "")


def _split(call: shell_syntax.Command, directory: Path | None) -> tuple[list[str], list[tuple[str, str, bool]]]:
    """Options and (operand, kind) pairs; every word after `--` is an operand.

    The kind is "literal" for a word resolved beforehand, "glob" for a word whose only expansion
    is a glob in its final component, and "unknown" for a word known only at run time. A word that
    brace expansion or splitting can spread into several counts as known only at run time, except a
    tilde, $HOME, or $PWD spelling, whose substituted suffix is judged instead.
    """
    options: list[str] = []
    operands: list[tuple[str, str, bool]] = []
    ended = False
    for index in range(1, len(call.arguments)):
        word = call.arguments[index]
        dynamic = call.dynamic[index] or call.spreading[index]
        if not ended and word == "--":
            ended = True
        elif not ended and not dynamic and word.startswith("-") and word != "-":
            options.append(word)
        else:
            classified = _classified_operand(call, index, directory)
            operands.append((*classified, ended))
    return options, operands


def _classified_operand(call: shell_syntax.Command, index: int, directory: Path | None) -> tuple[str, str]:
    """An operand as the path it names, and whether that path is literal, a glob, or unknown."""
    source, argument = call.words[index], call.arguments[index]
    if source.startswith("="):
        return argument, "unknown"
    dynamic, spreading = call.dynamic[index], call.spreading[index]
    if not dynamic and not spreading:
        return argument, "literal"
    # Every other word is judged on its substituted spelling, a plain unquoted $HOME included, so a
    # suffix that braces, quotes, escapes, or globs in a parent component asks instead of passing
    # as the literal path the parser decoded.
    substituted = _substituted_operand(source, directory)
    if substituted is None:
        return argument, "unknown"
    effective, suffix = substituted
    if any(character in effective for character in "$`{}'\"") or "\\" in effective:
        return argument, "unknown"
    if GLOB_CHARACTERS & set(suffix):
        return (argument, "unknown") if GLOB_SYNTAX.search(suffix) else (effective, "glob")
    return effective, "literal"


def _substituted_operand(source: str, directory: Path | None) -> tuple[str, str] | None:
    """Replace a leading tilde, $HOME, or $PWD spelling with the path it names, with its suffix.

    One layer of surrounding quotes comes off, since a quoted expansion is still an expansion. A
    base the shell could split or glob when unquoted, another user's tilde, and an unknown working
    directory for $PWD resolve to nothing.
    """
    word, quoted = _unquoted(source)
    home = str(Path.home())
    if word == "~" or word.startswith("~/"):
        if not quoted and SPLIT_RISK.search(home):
            return None
        return home + word[1:], word[1:]
    if word.startswith("~"):
        return None
    for spelling, base in ((HOME_SPELLING, home), (PWD_SPELLING, None if directory is None else str(directory))):
        match = spelling.fullmatch(word)
        if match is None:
            continue
        if base is None or (not quoted and SPLIT_RISK.search(base)):
            return None
        suffix = match.group(1) or ""
        return base + suffix, suffix
    return word, word


def _unquoted(word: str) -> tuple[str, bool]:
    """The word without one layer of surrounding quotes, and whether that layer was there."""
    if len(word) >= 2 and word[0] == word[-1] and word[0] in {"'", '"'} and word[0] not in word[1:-1]:
        return word[1:-1], True
    return word, False


def _is_recursive(option: str) -> bool:
    if option.startswith("--"):
        return len(option) > len("--") and RECURSIVE_LONG.startswith(option)
    return bool(RECURSIVE_SHORT & set(option[1:]))


def _operand_reason(operand: tuple[str, str, bool], directory: Path, roots: tuple[Path, ...]) -> str:
    word, kind, _ = operand
    if kind == "unknown":
        return f"names '{word}', which is known only at run time"
    if kind == "glob":
        return _glob_reason(operand, directory, roots)
    target = _removed_entry(directory, word)
    if target is None:
        return f"names '{word}' through a link that cannot be resolved"
    if _names_git_metadata(Path(word)) or _names_git_metadata(target):
        return f"deletes Git metadata at '{word}'"
    if not any(target.is_relative_to(root) for root in roots):
        return f"deletes '{word}' outside the worktree and the session's temporary directories"
    return ""


def _glob_reason(operand: tuple[str, str, bool], directory: Path, roots: tuple[Path, ...]) -> str:
    """Whether a glob can name an entry outside the roots, or Git metadata, when the shell expands it.

    Only the final component may glob: every match then sits in the literal parent directory, which
    this guard resolves through links including its final component (since the shell traverses it to
    list matches), and rm without a recursive option unlinks the entry itself, never what a matched
    link points at. A final component that could match a
    dotfile asks, since shells differ on whether `*` reaches one and a leading dot, `?`, or `[`
    certainly can. Unless `--` already ended rm's options, a match that begins with `-` would become
    an option itself, so a bare leading `-`, or a leading `*` whose suffix holds no `.` to keep a
    match from being a bare option such as `-r`, asks.
    """
    pattern, _, after_terminator = operand
    parts = pattern.split("/")
    name, parents = parts[-1], parts[:-1]
    if (
        "**" in pattern
        or name in {"", ".", ".."}
        or name[0] in ".?["
        or any(GLOB_CHARACTERS & set(part) for part in parents)
        or (not after_terminator and _could_expand_to_an_option(parts))
    ):
        return f"names '{pattern}', which is known only at run time"
    if not parents:
        parent_text = "."
    elif parents == [""]:
        parent_text = "/"
    else:
        parent_text = "/".join(parents)
    parent = automation_paths.resolved_target(directory, parent_text)
    if parent is None:
        return f"names '{pattern}' through a link that cannot be resolved"
    if _names_git_metadata(Path(parent_text)) or _names_git_metadata(parent):
        return f"deletes Git metadata at '{pattern}'"
    # A match named .git is metadata only where a repository directory actually sits; companions in
    # the same command cannot create one, so an absent entry cannot be matched as one.
    if fnmatch.fnmatchcase(GIT_DIRECTORY, name.casefold()) and _is_git_entry(parent / GIT_DIRECTORY):
        return f"deletes Git metadata at '{pattern}'"
    if not any(parent.is_relative_to(root) for root in roots):
        return f"deletes '{pattern}' outside the worktree and the session's temporary directories"
    return ""


def _could_expand_to_an_option(parts: list[str]) -> bool:
    """Whether a match could be read by rm itself as an option rather than an operand.

    Only a word with no directory prefix can begin with `-`; with one, every match begins with that
    prefix. A leading `*` can match a leading `-`, and only a `.` in what follows keeps every match
    from being a bare option token, since no other character it could hold is one rm accepts.
    """
    if len(parts) != 1:
        return False
    (only,) = parts
    return only.startswith("-") or (only.startswith("*") and "." not in only.lstrip("*"))


def _removed_entry(directory: Path, word: str) -> Path | None:
    """The entry rm unlinks: its parent resolved through links, its own name kept, as rm removes a link itself."""
    path = Path(word)
    if path.name in {"", ".", ".."}:
        return automation_paths.resolved_target(directory, word)
    parent = automation_paths.resolved_target(directory, str(path.parent))
    return parent / path.name if parent is not None else None


def _names_git_metadata(path: Path) -> bool:
    return any(part.casefold() == GIT_DIRECTORY for part in path.parts)
