"""The shape of the command line a gh call runs in, which decides how far the guard can trust its words."""

import os
import re
import shutil
from dataclasses import dataclass, replace
from pathlib import Path

import command_policy
import gh_assignments
import read_only_commands
import shell_inspection
import shell_syntax
import shell_wrappers

PROGRAM = "gh"
# zsh evaluates a subscript, and a value assigned to an integer variable, as arithmetic that may run a
# command substitution the parse never sees: `$name[...]` outside single quotes, or an assignment whose
# value, quoted in any way, holds `[...$(`.
SUBSCRIPT = re.compile(r"\$\{?[A-Za-z_][A-Za-z0-9_]*\}?\[")
ARITHMETIC_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=\S*\[[^\]]*\$\(")
SHELL_BUILTINS = frozenset({"echo", "false", "printf", "pwd", "true"})
DEVICE_NULL = "/dev/null"
# The one change of directory the guard follows; pushd and popd keep a stack it does not track.
DIRECTORY_CHANGE = "cd"
# Beside a heredoc or a substitution only these filters, writing nothing, keep the working directory's remotes
# trusted; such a line stays as #200 left it until #181.
PIPE_FILTERS = frozenset({"cat", "column", "cut", "echo", "grep", "head", "jq", "printf", "tail", "tr", "true", "wc"})
# A heredoc or herestring.
HEREDOC = re.compile(r"<<")
# A redirection target whose path is known only at run time, or that a shell may expand.
RUN_TIME_PATH = re.compile(r"[$`*?\[]")
# Prefix assignments that cannot change where gh goes, what token it uses, or what program it runs:
# a pager locked to cat (or off), the NO_COLOR presence switch, and a plain TERM name. Any other
# prefix assignment, on gh or on another command, still counts as changing the environment.
PAGER_VARIABLES = frozenset({"GH_PAGER", "PAGER", "GIT_PAGER"})
TERM_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Programs that set shell variables, or run code that may: on a line holding one, a variable gh reads,
# such as GH_REPO, GH_HOST, GH_TOKEN, HTTPS_PROXY, SSL_CERT_FILE, or HOME, may differ from the
# harness environment the guard judged. The hook's own environment is the harness's.
ASSIGNING_PROGRAMS = frozenset(
    {"declare", "eval", "export", "getopts", "let", "local", "mapfile", "read", "readarray", "readonly"}
    | {"alias", "hash", "set", "source", ".", "trap", "typeset", "unalias", "unset", "vared", "zparseopts"}
    # builtin, and zsh's precommand modifiers, run any of these by name, so the syntax no longer shows which.
    | {"builtin", "noglob", "nocorrect", "-"}
    # fc, zsh's r, and history rerun or add commands the line's syntax does not show.
    | {"fc", "r", "history"}
    # enable, disable, zmodload, and autoload load, swap, or define builtins and functions, gh's name included.
    | {"enable", "disable", "zmodload", "autoload"}
    # zsh's emulate -c and sched run code given as an argument.
    | {"emulate", "sched"}
    # zsh's integer, float, and private declare like typeset; setopt and unsetopt may turn on allexport,
    # which exports every later assignment to gh.
    | {"integer", "float", "private", "setopt", "unsetopt"}
)
DEFAULT_ASSIGNMENT = re.compile(r"\$\{[^}]*?:?=")
# A variable name no shell or program reads by convention: every special or exported one is in capitals,
# except the lowercase ones below.
LOWERCASE_NAME = re.compile(r"[a-z_][a-z0-9_]*")
# Lowercase names that mean something on their own: zsh's special parameters, the tables zsh/parameter and other
# bundled modules map onto commands, functions, options, and files, bash's own, and the proxies gh's HTTP client
# reads. Assigning `commands` or `path` changes which gh runs, `mapfile` writes a file, and a hook array such as
# chpwd_functions runs functions on a cd.
SHELL_PARAMETERS = frozenset(
    {"_", "argv", "cdpath", "fignore", "fpath", "histchars", "mailpath", "manpath", "module_path", "path"}
    | {"pipestatus", "prompt", "psvar", "signals", "status", "watch", "zsh_eval_context", "zsh_scheduled_events"}
    | {"aliases", "builtins", "commands", "dirstack", "functions", "functions_source", "galiases", "history"}
    | {"historywords", "jobdirs", "jobstates", "jobtexts", "modules", "nameddirs", "options", "parameters"}
    | {"patchars", "reswords", "saliases", "userdirs", "usergroups", "funcfiletrace", "funcsourcetrace"}
    | {"funcstack", "functrace", "dis_aliases", "dis_builtins", "dis_functions", "dis_functions_source"}
    | {"dis_galiases", "dis_patchars", "dis_reswords", "dis_saliases", "keymaps", "widgets", "termcap", "terminfo"}
    | {"mapfile", "errnos", "sysparams", "epochtime", "langinfo", "auto_resume"}
    | {"chpwd_functions", "precmd_functions", "preexec_functions", "periodic_functions", "zshexit_functions"}
    | {"zshaddhistory_functions", "zsh_directory_name_functions"}
    | {"http_proxy", "https_proxy", "no_proxy", "all_proxy", "ftp_proxy", "grpc_proxy"}
)
# Expansions that read a variable the text does not name: bash's ${!name}, a zsh flag such as (P), and
# arithmetic, which evaluates the names a variable holds.
INDIRECT_EXPANSION = re.compile(r"\$\{[!(]|\$\(\(|\$\[|\(\(")
# The prefix that only skips shell functions; the program it runs is the one its next word names.
LOOKUP_PREFIX = "command"
QUOTED_HEREDOC = re.compile(r"""^<<-?\s*(?:'[^']+'|"[^"]+"|\\\w+)$""")
QUOTED_TEXT = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
INPUT_OPERATOR = re.compile(r"[0-9]*<(?:<<|<-?|>|&)?(?!\()")
INPUT_REDIRECT = re.compile(r"""(?:^|\s)(0?<(?:<<|<-?|>|&)?\s*(?:'[^']*'|"[^"]*"|\S+))""")
# A backslash and newline, which bash removes so the heredoc's command line goes on past it.
LINE_CONTINUATION = re.compile(r"\\\n")
# A substitution holding only an input redirection, such as `$(< .env)`, reads that file in bash.
REDIRECT_SUBSTITUTION = re.compile(r"\$\(\s*<|`\s*<")
# Programs a body substitution may run without changing anything gh reads: the directory, remotes, or files.
PRINTING_PROGRAMS = frozenset({"cat", "echo", "printf"})


@dataclass(frozen=True, slots=True)
class CommandLine:
    """The whole command a gh call runs in, which decides how far its words and directory can be trusted.

    `single_call` says the line is one call with no assignment or wrapper, so every variable comes
    from the harness environment and nothing changes the directory, remotes, or files before gh runs.
    `hides_code` says zsh may run a command substitution inside a subscript or arithmetic assignment,
    and `changes_environment` that the line assigns a variable gh, a cd, or the shell may read, runs a
    program through env with a changed environment, or runs any command behind a wrapper or inside a
    script another program reads, whose assignments the line's own syntax does not show; gh may then
    not see the harness environment. A bare `command` prefix is no wrapper: it only skips functions.
    `changes_directory` says another command on the line may write a file or run a program, so the
    directory or its remotes may differ from what the hook reads; otherwise gh runs in one of
    `directories`, the hook's own and each a literal cd may enter. `plants_nothing` says nothing on
    the line but one gh call writes a file, and that gh writes into no PATH entry. `arguments` joins
    every command's arguments as the shell passes them, substituted commands included, for the secret scan.
    """

    source: str
    single_call: bool
    hides_code: bool
    changes_environment: bool
    changes_directory: bool = False
    arguments: str = ""
    directories: tuple[Path, ...] = ()
    plants_nothing: bool = False


def command_line(source: str, commands: tuple[shell_syntax.Command, ...]) -> CommandLine:
    """Read the line's shape once; it parses the source again, so build it only for a line holding gh."""
    commands = _without_lookup_prefixes(commands)
    outside = shell_inspection.text_outside_single_quotes(source)
    hides_code = bool(SUBSCRIPT.search(outside) or ARITHMETIC_ASSIGNMENT.search(source))
    changes = (
        _assigns_what_gh_may_read(source, commands)
        or any(_changes_environment(item) for item in commands)
        or any(item.wrapper_depth for item in commands)
    )
    others = [item for item in commands if not is_gh(command_policy.canonical(item))]
    plain = not _builds_text(source)
    grouped_write = _redirects_a_group(source)
    filters_only = all(item.arguments[0] in PIPE_FILTERS for item in others)
    directories = _directories(others) if plain or filters_only else None
    reads_only = directories is not None and all(
        _writes_nothing(item) for item in others if item.arguments[0] != DIRECTORY_CHANGE
    )
    kept = {DEVICE_NULL} if plain else set()
    moves = grouped_write or not reads_only or any(target not in kept for item in others for target in item.writes)
    one_gh = len(commands) - len(others) == 1
    # Only gh's own output may go to a file off PATH: another command's file may be configuration a program
    # later on the line reads. gh's output lands only after every earlier command ran.
    writes = [target for item in commands if item not in others for target in item.writes]
    plants = not (plain and not moves and one_gh)
    plants = plants or any(_may_plant(target, directories or ()) for target in writes)
    return CommandLine(
        source,
        _is_single_call(source, commands),
        hides_code,
        changes,
        moves,
        " ".join(argument for item in commands for argument in item.arguments),
        directories or (),
        not plants,
    )


def _builds_text(source: str) -> bool:
    """Whether the line holds a heredoc, herestring, or command, process, or arithmetic substitution."""
    if HEREDOC.search(shell_inspection.text_outside_single_quotes(source)):
        return True
    tree = shell_syntax.syntax_tree(source)
    return any(node.get("Type") in {"CmdSubst", "ProcSubst", "ArithmExp"} for node in shell_syntax.nodes(tree))


def _redirects_a_group(source: str) -> bool:
    """Whether a redirection applies to a group, subshell, branch, or loop, which no call inside it records."""
    tree = shell_syntax.syntax_tree(source)
    return any(
        node.get("Redirs") and (node.get("Cmd") or {}).get("Type") != "CallExpr"
        for node in shell_syntax.nodes(tree)
        if "Cmd" in node
    )


def _writes_nothing(command: shell_syntax.Command) -> bool:
    """Whether a command only reads and prints, writing no file and running no other program.

    Its words show that, and it is a builtin, or a program PATH finds where no one on this account could plant a
    stand-in. Where its redirections write, the caller judges.
    """
    name = command.arguments[0]
    if command.wrapper_depth or has_inherited_function(name):
        return False
    # A word a brace or split may spread is known only at run time, as a printf format or sort's -o.
    may_change = [dynamic or spreading for dynamic, spreading in zip(command.dynamic, command.spreading, strict=True)]
    if not read_only_commands.writes_nothing(command.arguments, may_change):
        return False
    return name in SHELL_BUILTINS or is_system_program(name)


def _directories(others: list[shell_syntax.Command]) -> tuple[Path, ...] | None:
    """Every directory gh may run in: the hook's, and each one a literal cd may enter from any before it.

    A cd that fails, or runs in a subshell, leaves gh in a directory already listed. None when a change of
    directory cannot be followed, or when PATH holds a relative entry that a cd would point elsewhere.
    """
    found = [Path.cwd()]
    for item in others:
        if Path(item.arguments[0]).name not in shell_syntax.DIRECTORY_CHANGES:
            continue
        if (
            item.arguments[0] != DIRECTORY_CHANGE
            or has_relative_path_entry()
            or has_inherited_function(DIRECTORY_CHANGE)
        ):
            return None
        entered = [path for path in _entered(found, item) if path.is_dir()]
        if not entered:
            return None
        found += [path for path in entered if path not in found]
    return tuple(found)


def _entered(found: list[Path], item: shell_syntax.Command) -> list[Path]:
    """Where a cd may lead from each directory found so far, by the logical path bash keeps and the physical one.

    `..` after a symlink leaves the logical path in the link's parent, not the target's. An option, `--`
    before a name starting with `-` included, and CDPATH for a relative name, are not followed.
    """
    operands = item.arguments[1:]
    if any(argument.startswith("-") for argument in operands):
        return []
    if os.environ.get("CDPATH") and any(not Path(argument).is_absolute() for argument in operands):
        return []
    targets = [shell_syntax.changed_directory(directory, item) for directory in found]
    paths = [path for path in targets if path is not None]
    if len(paths) != len(targets):
        return []
    return [*(Path(os.path.normpath(path)) for path in paths), *(path.resolve() for path in paths)]


def _may_plant(target: str, directories: tuple[Path, ...]) -> bool:
    """Whether a redirection may write into a PATH entry, from any directory the line may run in."""
    if target == DEVICE_NULL:
        return False
    if RUN_TIME_PATH.search(target) or has_relative_path_entry() or not directories:
        return True
    entries = {Path(entry).resolve() for entry in os.environ.get("PATH", "").split(os.pathsep)}
    paths = [directory / Path(target).expanduser() for directory in directories]
    return any(path.parent.resolve() in entries or path.resolve().parent in entries for path in paths)


def _without_lookup_prefixes(commands: tuple[shell_syntax.Command, ...]) -> tuple[shell_syntax.Command, ...]:
    """The commands with each bare `command` prefix peeled, its program standing where the prefix stood.

    The parse lists a wrapper's layers in a row, each one deeper, so the layer after a prefix is what it runs.
    `command -p` searches another PATH, and an inherited function named command may run anything, so neither peels.
    """
    peeled: list[shell_syntax.Command] = []
    prefixes = 0
    for item in commands:
        if _is_lookup_prefix(item):
            prefixes += 1
            continue
        peeled.append(replace(item, wrapper_depth=item.wrapper_depth - prefixes) if prefixes else item)
        prefixes = 0
    return tuple(peeled)


def _is_lookup_prefix(command: shell_syntax.Command) -> bool:
    if command.program_is_dynamic or command.arguments[0] != LOOKUP_PREFIX or has_inherited_function(LOOKUP_PREFIX):
        return False
    return shell_wrappers.wrapped_index(command.arguments, command.dynamic) == 1


def _assigns_what_gh_may_read(source: str, commands: tuple[shell_syntax.Command, ...]) -> bool:
    """Whether the line assigns a variable that gh, a cd, or the shell itself may read.

    A plain assignment or a for loop's variable counts only by its name. A prefix assignment, which exports to its
    command, counts unless every prefix assignment only sets a locked pager or a colour/terminal switch on a gh
    call, which cannot change where gh goes. A declaration, an array or subscript, arithmetic, a
    ${name:=value} default, or a function always counts.
    """
    if DEFAULT_ASSIGNMENT.search(source):
        return True
    data = source.encode()
    assigned = [
        gh_assignments.plain_assignments(node, data) for node in shell_syntax.nodes(shell_syntax.syntax_tree(source))
    ]
    if None in assigned:
        return True
    flat = [item for group in assigned if group for item in group]
    if any(item.prefix and not _is_benign_prefix(item) for item in flat):
        return True
    names = [item.name for item in flat if not item.prefix]
    if not names:
        return False
    readers = "\n".join(item.raw + item.trailer for item in commands if _may_read_line_variables(item))
    return bool(INDIRECT_EXPANSION.search(readers)) or not all(_is_unread(name, readers) for name in names)


def _is_benign_prefix(assignment: gh_assignments.Assignment) -> bool:
    """Whether a prefix assignment only sets a locked pager or colour/terminal switch on a gh call.

    The pager is cat itself or off: less reads filters and key files from its own environment, so a
    less value stays on the old path. NO_COLOR is only ever tested for presence, and TERM names a
    terminal with plain characters, never a path. Host, repository, token, config, PATH, and every
    other name keeps counting as a change.
    """
    if assignment.program != PROGRAM or assignment.value is None:
        return False
    if assignment.name in PAGER_VARIABLES:
        value = assignment.value
        return value == "" or (Path(value).name == "cat" and is_system_program(value))
    if assignment.name == "NO_COLOR":
        return True
    return assignment.name == "TERM" and bool(TERM_VALUE.fullmatch(assignment.value))


def _may_read_line_variables(command: shell_syntax.Command) -> bool:
    """Whether a command's words decide where gh goes: gh's own, a change of directory, or a run-time program."""
    canonical = command_policy.canonical(command)
    return command.program_is_dynamic or is_gh(canonical) or canonical.arguments[0] in shell_syntax.DIRECTORY_CHANGES


def _is_unread(name: str, readers: str) -> bool:
    """Whether only the line's own shell keeps a variable: no reader names it, nothing exports it, nothing special.

    Assigning a variable the environment holds changes what every later program receives, and zsh ties a
    lowercase array such as path to its exported capitals.
    """
    if not LOWERCASE_NAME.fullmatch(name) or name in SHELL_PARAMETERS:
        return False
    if name in os.environ or name.upper() in os.environ:
        return False
    return not re.search(rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])", readers)


def _changes_environment(command: shell_syntax.Command) -> bool:
    """Whether a command sets variables, or runs another through env with assignments or options."""
    name, *arguments = command.arguments
    name = Path(name).name
    # An inherited function may assign anything, under any name.
    if name in ASSIGNING_PROGRAMS or has_inherited_function(command.arguments[0]):
        return True
    if name in {"print", "printf"} and _prints_into_a_variable(command):
        return True
    return name == "env" and bool(arguments) and ("=" in arguments[0] or arguments[0].startswith("-"))


def _prints_into_a_variable(command: shell_syntax.Command) -> bool:
    """Whether print or printf may assign: with -v, a %n conversion, zsh's print -f, or a word known at run time."""
    name, *arguments = command.arguments
    name = Path(name).name
    if any(command.dynamic[1:]) or any(command.spreading[1:]):
        return True
    if any(re.match(r"-[A-Za-z]*v", argument) for argument in arguments):
        return True
    if name == "print":
        return any(re.match(r"-[A-Za-z]*f", argument) for argument in arguments)
    return read_only_commands.assigns_a_count(arguments)


def _is_single_call(source: str, commands: tuple[shell_syntax.Command, ...]) -> bool:
    """One statement holding one call; any other command only prints text into its words."""
    head, *substituted = commands
    if head.wrapper_depth or REDIRECT_SUBSTITUTION.search(source):
        return False
    if not all(_only_prints(item) for item in substituted):
        return False
    statements = shell_syntax.syntax_tree(source).get("Stmts", [])
    if len(statements) != 1:
        return False
    statement = statements[0]
    command = statement.get("Cmd") or {}
    flags = ("Background", "Coprocess", "Negated", "Disown")
    return (
        not any(statement.get(flag) for flag in flags)
        and command.get("Type") == "CallExpr"
        and not command.get("Assigns")
    )


def _only_prints(command: shell_syntax.Command) -> bool:
    """Whether a command inside a substitution prints only literal text or its heredoc, never a file."""
    name = command.arguments[0]
    if name not in PRINTING_PROGRAMS or command.wrapper_depth or command.writes or command.has_dynamic_words:
        return False
    if has_inherited_function(name):
        return False
    if any(not QUOTED_HEREDOC.match(redirect) for redirect in input_redirects(command)):
        return False
    if name != "cat":
        # printf repeats and joins its format, and printf and echo -e turn escapes such as \147 into text
        # the scan of the source never sees; only a lone literal format or escape-free echo prints as written.
        if any("\\" in argument or argument == "-e" for argument in command.arguments):
            return False
        return name != "printf" or (len(command.arguments) == 2 and "%" not in command.arguments[1])
    redirects = input_redirects(command)
    heredoc_only = len(command.arguments) == 1 and len(redirects) == 1 and bool(QUOTED_HEREDOC.match(redirects[0]))
    return heredoc_only and is_system_program(name)


def is_system_program(name: str) -> bool:
    """Whether PATH finds the program outside the working tree in a place the user cannot write.

    echo and printf are shell builtins and never looked up; cat is, so a planted ./cat on PATH must not pass.
    """
    found = shutil.which(name)
    if found is None or not Path(found).is_absolute():
        return False
    resolved = Path(found).resolve()
    # Both the path PATH names and the file it resolves to, with every directory above each, must be locked,
    # so no symlink hop or parent directory lets this account swap the program.
    chain = (Path(found), *Path(found).parents, resolved, *resolved.parents)
    writable = any(os.access(path, os.W_OK) for path in chain)
    return not writable and not resolved.is_relative_to(Path.cwd().resolve())


def is_gh(command: shell_syntax.Command) -> bool:
    """Whether the canonical command runs gh."""
    return not command.program_is_dynamic and command.arguments[0] == PROGRAM


def input_redirects(command: shell_syntax.Command) -> list[str]:
    """Each input redirection in a call's trailer, as written.

    Any extra operator counts, even one joined to a quoted heredoc delimiter or continued onto the
    next line after it, so a later redirection cannot hide behind the first.
    """
    first_line = LINE_CONTINUATION.sub("", command.trailer).split("\n", 1)[0]
    found = [match[1] for match in INPUT_REDIRECT.finditer(first_line)]
    operators = INPUT_OPERATOR.findall(QUOTED_TEXT.sub("Q", first_line))
    return found if len(operators) == len(found) else [*found, *operators[len(found) :]]


def has_inherited_function(name: str) -> bool:
    """Whether the environment exports a bash function of this name, which bash runs before a builtin or program."""
    return any(key.startswith(f"BASH_FUNC_{name}%%") or key == f"BASH_FUNC_{name}()" for key in os.environ)


def has_relative_path_entry() -> bool:
    """Whether PATH holds an empty or relative entry, which names another directory after a cd."""
    return any(not entry or not Path(entry).is_absolute() for entry in os.environ.get("PATH", "").split(os.pathsep))


def has_writable_path_entry_before(name: str) -> bool:
    """Whether a PATH entry searched before the program is relative, empty, or where the agent can write.

    Another command on the same line could place a stand-in there before the program runs.
    """
    found = shutil.which(name)
    found_directory = Path(found).absolute().parent if found else None
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry or not Path(entry).is_absolute():
            return True
        if in_agent_roots(Path(entry).absolute()) or in_agent_roots(Path(entry).resolve()):
            return True
        if Path(entry).absolute() == found_directory:
            return False
    return False


def in_agent_roots(path: Path) -> bool:
    """Whether a path lies in the working tree or a temporary directory, where a sandboxed agent writes."""
    roots = [Path.cwd().resolve(), Path("/tmp").resolve(), Path("/private/tmp")]
    roots += [Path(os.environ["TMPDIR"]).resolve()] if os.environ.get("TMPDIR") else []
    return any(path.is_relative_to(root) for root in roots)
