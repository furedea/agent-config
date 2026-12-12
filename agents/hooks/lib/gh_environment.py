"""Check that the environment a gh call runs in leaves gh, git, ssh, and rg the programs the guard judged.

gh runs git, git runs ssh and other helpers, and the guard runs rg for its secret scan. Each of them,
their configuration, and the variables that redirect them must be out of the agent's reach, or the
call asks.
"""

import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

import gh_repository
import write_protected_paths
from gh_command_line import (
    PROGRAM,
    CommandLine,
    has_inherited_function,
    has_writable_path_entry_before,
    in_agent_roots,
    is_system_program,
)
from write_protected_paths import Purpose

GITHUB_HOST = "github.com"
REMOTE_LOOKUP_TIMEOUT_SECONDS = 5
# Variables naming a file or directory a non-interactive shell sources before the command runs.
STARTUP_FILE_VARIABLES = ("BASH_ENV", "ENV", "ZDOTDIR")
# git settings that run a program for a transport, rewrite a URL to another transport, enable one,
# or pick a git-remote-<vcs> helper for a remote.
TRANSPORT_SETTINGS = (
    r"^(core\.(sshcommand|gitproxy)|url\..*\.(insteadof|pushinsteadof)|protocol\.(.*\.)?allow|remote\..*\.vcs)$"
)
# git settings that give a new clone hooks, or a filter program its checkout runs.
# A proxy or TLS setting could hand the clone's credentials to another server.
CHECKOUT_SETTINGS = (
    r"^(init\.templatedir|core\.(hookspath|fsmonitor|alternaterefscommand|askpass)|filter\..*\.(smudge|process)"
    r"|http\.(.*\.)?(proxy|sslverify|sslcainfo|sslcapath|sslcert|sslkey|curloptresolve))$"
)
# core.fsmonitor as a boolean selects git's built-in daemon; any other value is a program git runs.
# The filter settings `git lfs install` writes; any other filter command may be a shell running anything.
LFS_FILTER = re.compile(r"filter\.lfs\.(?:smudge git-lfs smudge -- %f|process git-lfs filter-process)")
BOOLEAN_FSMONITOR = re.compile(r"core\.fsmonitor (?:true|false|yes|no|on|off|1|0)?", re.IGNORECASE)
# The only http_unix_socket line gh's configuration may hold: the key with an empty value, at any level.
EMPTY_UNIX_SOCKET = re.compile(r"""\s*http_unix_socket:\s*(?:""|'')?\s*(?:#.*)?""")
# The plain pager line in config.yml, judged directly when a denied partner file stops gh answering (below).
PAGER_LINE = re.compile(r"\s*pager\s*:\s*(.*?)\s*(?:#.*)?$")
# The files gh reads from its configuration directory.
GH_CONFIG_FILES = ("config.yml", "hosts.yml")
KNOWN_PAGERS = frozenset({"less", "more", "cat"})
PAGER_FLAGS = re.compile(r"-[A-Za-z]+")
# less runs these as input filters or reads key bindings from them, and +cmd in LESS runs a command.
LESS_PROGRAM_VARIABLES = ("LESSOPEN", "LESSCLOSE", "LESSKEY", "LESSKEYIN", "LESSKEY_SYSTEM", "LESSKEYIN_SYSTEM")
LESS_FLAGS = re.compile(r"-?[A-Za-z]*")
CREDENTIAL_HELPERS = r"^credential\..*helper$"
SAFE_HELPER = re.compile(r"[A-Za-z0-9_./ -]+")
# The GIT_SSH_COMMAND the sandbox runtime sets: ssh through the proxy command the runtime itself provides.
SANDBOX_SSH_COMMAND = (
    "ssh -o ControlMaster=no -o ControlPath=none -o ProxyCommand=\"/bin/sh -c 'eval "
    "\\\"\\${SRT_SSH_PROXY_COMMAND:?unset, but GIT_SSH_COMMAND needs it}\\\"' sh '%h' %p\""
)
# Variables that make git run another program, or read configuration from a file the guard does not check.
GIT_OVERRIDE_VARIABLES = ("GIT_SSH", "GIT_EXEC_PATH", "GIT_PROXY_COMMAND", "GIT_ASKPASS", "SSH_ASKPASS")
GIT_OVERRIDE_VARIABLES += ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_ALLOW_PROTOCOL")


def environment_problem(line: CommandLine) -> str:
    """Why the environment may run something else than gh against github.com, or an empty string."""
    # gh runs git for clones, checkouts, and to find the working repository, and git runs ssh for SSH
    # remotes, so both must be as safe as gh.
    for name in (PROGRAM, "git", "ssh"):
        if problem := _stand_in_problem(name, line):
            return problem
    directory = _config_directory()
    denied_files = _denied_config_files(directory)
    # A denied config.yml names no pager gh may start: gh in the same sandbox fails to load it before paging.
    # A denied hosts.yml alone does not switch off a readable config.yml, whose pager still judges the call.
    # The pagers the environment names are still judged, here and under a forced terminal.
    pagers = [os.environ.get("GH_PAGER", ""), os.environ.get("PAGER", "")]
    if "config.yml" not in denied_files:
        pagers.append(_config_file_pager(directory) if denied_files else _gh_config_value("pager"))
    if os.environ.get("GH_FORCE_TTY") or not all(pager is not None and _is_locked_pager(pager) for pager in pagers):
        return "the environment forces a terminal or names a pager program gh may start"
    if not is_system_program("rg"):
        return "PATH finds an rg this account could replace, so the secret scan cannot be trusted"
    if problem := _override_problem(directory, denied_files):
        return problem
    configured_repository = os.environ.get("GH_REPO")
    foreign_repository = configured_repository and gh_repository.repository(configured_repository) is None
    if os.environ.get("GH_HOST", GITHUB_HOST).lower() != GITHUB_HOST or foreign_repository:
        return "the environment sends gh to another host than github.com"
    return ""


def _is_locked_pager(value: str) -> bool:
    """Whether a pager setting is empty or runs a locked known pager with short flags only, such as `less -R`.

    Any other argument could be a script for an interpreter such as /bin/sh. less also reads options and
    input filters from its environment, so it passes only while those hold nothing that runs a command.
    """
    words = value.split()
    if not words:
        return True
    program, *options = words
    known = Path(program).name in KNOWN_PAGERS and all(PAGER_FLAGS.fullmatch(option) for option in options)
    if Path(program).name == "less" and not _is_plain_less_environment():
        return False
    return known and is_system_program(program)


def _is_plain_less_environment() -> bool:
    """Whether LESS holds only flags and no less variable names an input filter or key file."""
    if any(os.environ.get(name) for name in LESS_PROGRAM_VARIABLES):
        return False
    return bool(LESS_FLAGS.fullmatch(os.environ.get("LESS", "")))


def _override_problem(directory: Path, denied_files: frozenset[str]) -> str:
    """Why the environment may run code in place of the checked shell, git, or ssh, or an empty string."""
    if problem := variable_override_problem(os.environ):
        return problem
    if problem := _gh_config_problem(directory, denied_files):
        return problem
    transports = git_output("config", "--get-regexp", TRANSPORT_SETTINGS)
    if transports is None or transports.strip():
        return "git configuration rewrites URLs or names a transport program git may run"
    return ""


def variable_override_problem(environment: Mapping[str, str]) -> str:
    """Why the variables may make the shell, git, or ssh run other code, or an empty string.

    GIT_SSH_COMMAND may be only plain ssh or the sandbox runtime's own value, whose ssh PATH finds and the
    stand-in check covers; any option could name another program, such as a ProxyCommand.
    """
    if any(environment.get(name) for name in STARTUP_FILE_VARIABLES):
        return "the environment names a startup file the shell sources first, which may redefine gh or git"
    # bash runs an inherited function by name, or as command_not_found_handle for any missing program.
    if any(key.startswith("BASH_FUNC_") for key in environment):
        return "the environment carries shell functions bash may run on this line"
    ssh_command = environment.get("GIT_SSH_COMMAND", "ssh")
    if any(environment.get(name) for name in GIT_OVERRIDE_VARIABLES) or ssh_command not in {
        "ssh",
        SANDBOX_SSH_COMMAND,
    }:
        return "the environment tells git to run another program than the checked ssh"
    return ""


def _config_directory() -> Path:
    """The directory gh reads its configuration from: GH_CONFIG_DIR, else the gh directory under XDG_CONFIG_HOME."""
    xdg = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(os.environ.get("GH_CONFIG_DIR") or Path(xdg) / "gh").absolute()


def _denied_config_files(directory: Path) -> frozenset[str]:
    """The gh config files the OS denies this process, as a sandbox denies ~/.config/gh to its hooks.

    Decided per file: a sandbox denying the hook a file denies gh the same file, so that file's pager or Unix
    socket takes no effect, while a readable partner file still takes effect and is still judged below.
    Permission, not mere unreadability: gh failing to load its configuration for any other reason keeps asking.
    """
    return frozenset(name for name in GH_CONFIG_FILES if _open_denied(directory / name))


def _config_file_pager(directory: Path) -> str | None:
    """The pager a readable config.yml names plainly, or None when it cannot be read to judge.

    gh loads both config files, so a denied hosts.yml makes gh's own answer fail although config.yml opened;
    judge the readable file's plain pager line directly in that case.
    """
    try:
        lines = (directory / "config.yml").read_text().splitlines()
    except FileNotFoundError, PermissionError:
        return ""
    except OSError:
        return None
    for line in lines:
        if match := PAGER_LINE.match(line):
            value = match.group(1).strip()
            return value[1:-1] if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'" else value
    return ""


def _open_denied(path: Path) -> bool:
    """Whether opening a config file is denied, as opposed to missing or readable."""
    try:
        with path.open("rb"):
            pass
    except PermissionError:
        return True
    except OSError:
        return False
    return False


def _gh_config_problem(directory: Path, denied_files: frozenset[str]) -> str:
    """Why gh's configuration may send its requests and token elsewhere, or an empty string."""
    if in_agent_roots(directory) or in_agent_roots(directory.resolve()):
        return "gh reads its configuration from a directory the agent can write"
    for name in GH_CONFIG_FILES:
        if in_agent_roots((directory / name).resolve()):
            return f"gh's {name} links into a directory the agent can write"
    return _socket_problem(directory, denied_files)


def _socket_problem(directory: Path, denied_files: frozenset[str]) -> str:
    """Why a readable gh config may send its requests and token through a Unix socket, or an empty string."""
    for name in GH_CONFIG_FILES:
        if name in denied_files:
            continue
        try:
            lines = (directory / name).read_text().splitlines()
        except FileNotFoundError, PermissionError:
            continue
        except OSError:
            return f"gh's {name} cannot be read to check where it sends requests"
        if any("http_unix_socket" in line and not EMPTY_UNIX_SOCKET.fullmatch(line) for line in lines):
            return "gh's configuration may send its requests through a Unix socket"
    if denied_files:
        # gh loads both files, so its merged answer fails while any file is denied; the readable files are
        # judged by the lines above and a denied file's socket takes no effect in the same sandbox.
        return ""
    # YAML escapes or anchors can spell the key in a way no line matches, so ask gh how it reads it.
    if _gh_config_value("http_unix_socket") != "":
        return "gh's configuration sends its requests through a Unix socket, or cannot be read"
    return ""


def config_is_protected(protected: write_protected_paths.WriteProtectedPaths) -> bool:
    """Whether gh reads its configuration only from where no agent can write: GH_CONFIG_DIR in a gh-config path.

    An unset GH_CONFIG_DIR leaves gh in XDG_CONFIG_HOME or ~/.config, and a relative one moves with a cd. The
    directory must exist, since a sandbox may not deny writes to a missing path, and each file gh reads there must
    also resolve inside, so a link cannot send gh to a file another command writes.
    """
    value = os.environ.get("GH_CONFIG_DIR", "")
    if not Path(value).is_absolute():
        return False
    directory = Path(value)
    present = [path for path in (directory / name for name in GH_CONFIG_FILES) if path.is_symlink() or path.exists()]
    # Only the gh configuration is denied to sandboxed commands of every provider; a harness root is not.
    return directory.is_dir() and all(protected.hold(path, Purpose.GH_CONFIG) for path in (directory, *present))


def _gh_config_value(key: str) -> str | None:
    """The value gh reads for a key for github.com, falling back to its global one; None when gh cannot say."""
    found = shutil.which(PROGRAM)
    if found is None:
        return ""
    try:
        result = subprocess.run(
            [found, "config", "get", key, "--host", GITHUB_HOST],
            capture_output=True,
            text=True,
            timeout=REMOTE_LOOKUP_TIMEOUT_SECONDS,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _stand_in_problem(name: str, line: CommandLine) -> str:
    """Why something else than the installed program may run under its name, or an empty string."""
    if not (line.single_call or line.plants_nothing) and has_writable_path_entry_before(name):
        return f"another command on the line could place a {name} earlier on PATH"
    if has_inherited_function(name):
        return f"the environment carries a shell function that bash would run instead of {name}"
    if shutil.which(name) is not None and not is_system_program(name):
        return f"PATH finds a {name} that this account could replace"
    return ""


def clone_may_run_code() -> bool:
    """Whether a new clone may run code: hooks from a template or hooks path, a filter, or a credential helper.

    A filter runs for any path whose .gitattributes, which the cloned repository supplies, names it.
    """
    if os.environ.get("GIT_TEMPLATE_DIR"):
        return True
    settings = _git_settings(CHECKOUT_SETTINGS)
    helpers = _git_settings(CREDENTIAL_HELPERS)
    if settings is None or helpers is None:
        return True
    if not all(is_trusted_helper(value) for _, value in helpers):
        return True
    return not all(is_installed_checkout_program(f"{key} {value}") for key, value in settings)


def _git_settings(pattern: str) -> list[tuple[str, str]] | None:
    """Each (key, value) git config reports for the pattern; None when git cannot be asked or a value spans lines."""
    output = git_output("config", "-z", "--get-regexp", pattern)
    if output is None:
        return None
    records = [record.partition("\n") for record in output.split("\0") if record]
    if any("\n" in value or "\r" in value for _, _, value in records):
        return None
    return [(key, value) for key, _, value in records]


def is_trusted_helper(value: str) -> bool:
    """Whether a credential helper runs only a locked helper program with no arguments the shell could read.

    git runs a helper through the shell, so a `!` snippet, shell syntax, or a program such as sh with
    arguments may run anything. A reset, git-credential-<name>, an absolute git-credential-* path, or
    gh's own `gh auth git-credential` passes.
    """
    words = value.split()
    if not words:
        return True
    # `gh auth setup-git` writes its helper as a `!` snippet that is exactly the locked gh and its arguments.
    if value.startswith("!") and words[1:] == ["auth", "git-credential"] and Path(words[0][1:]).name == PROGRAM:
        gh = words[0][1:]
        plain = bool(SAFE_HELPER.fullmatch(value[1:])) and ".." not in Path(gh).parts
        return plain and gh.startswith("/") and is_system_program(gh)
    if not SAFE_HELPER.fullmatch(value):
        return False
    program = words[0]
    if program.startswith("/"):
        is_helper = (len(words) == 1 and Path(program).name.startswith("git-credential-")) or (
            Path(program).name == PROGRAM and words[1:] == ["auth", "git-credential"]
        )
        return is_helper and is_system_program(program)
    if len(words) != 1:
        return False
    git = shutil.which("git")
    root = Path(git).resolve().parent.parent if git else Path("/nonexistent")
    bundled = [root / directory / f"git-credential-{program}" for directory in ("libexec/git-core", "lib/git-core")]
    return is_system_program(next((str(path) for path in bundled if path.exists()), f"git-credential-{program}"))


def is_installed_checkout_program(setting: str) -> bool:
    """Whether a checkout setting runs nothing, or is git-lfs's own filter, installed outside the agent roots."""
    if BOOLEAN_FSMONITOR.fullmatch(setting):
        return True
    return bool(LFS_FILTER.fullmatch(setting)) and is_system_program("git-lfs")


def git_output(*arguments: str) -> str | None:
    """What git prints for the arguments, or None when git cannot be asked or PATH finds one the agent can write.

    A planted git could tell the guard one remote and gh another, and would run inside the hook itself.
    """
    found = shutil.which("git")
    if found is None or not is_system_program("git"):
        return None
    try:
        return subprocess.run(
            [found, *arguments],
            capture_output=True,
            text=True,
            timeout=REMOTE_LOOKUP_TIMEOUT_SECONDS,
            check=False,
        ).stdout
    except OSError, subprocess.SubprocessError:
        return None
