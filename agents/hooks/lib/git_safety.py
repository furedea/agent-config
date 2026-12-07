"""Evaluate explicit Git operations without relying on whitespace-based argument parsing."""

import re
import subprocess
from itertools import pairwise
from pathlib import Path

import trusted_owners

PROTECTED_BRANCHES = {"main", "master"}
DESTRUCTIVE_VERBS = {"clean", "filter-branch", "filter-repo", "replace"}
FORCE_FLAGS = {"-f", "--force"}
DANGEROUS_OPTIONS = {
    "branch": {"-D"},
    "rm": FORCE_FLAGS,
    "mv": FORCE_FLAGS,
    "symbolic-ref": {"-d", "--delete"},
    "update-ref": {"-d", "--delete"},
    "gc": {"--prune"},
    "reset": {"--hard", "--keep", "--merge"},
    "switch": {"-f", "--force", "-C", "--force-create", "--discard-changes"},
    "checkout": {"-f", "--force", "-B", "--", "."},
}
OPTION_VERBS = frozenset({*DANGEROUS_OPTIONS, "push", "restore"})
"""Verbs whose verdict depends on their arguments, so a run-time argument can hide a destructive form."""
SUBCOMMAND_VERBS = {"worktree": {"remove"}, "reflog": set()}
"""Verbs judged by a subcommand, mapped to the subcommands whose verdict also depends on their arguments."""
LONG_OPTIONS = {
    verb: frozenset(names.split())
    for verb, names in {
        "reset": "--auto-advance --hard --intent-to-add --inter-hunk-context --keep --merge --mixed --no-refresh "
        "--patch --pathspec-file-nul --pathspec-from-file --quiet --recurse-submodules --refresh --soft --unified",
        "push": "--all --atomic --branches --delete --dry-run --exec --follow-tags --force --force-if-includes "
        "--force-with-lease --ipv4 --ipv6 --mirror --no-verify --porcelain --progress --prune --push-option --quiet "
        "--receive-pack --recurse-submodules --repo --set-upstream --signed --tags --thin --verbose --verify",
        "checkout": "--auto-advance --conflict --detach --force --guess --ignore-other-worktrees "
        "--ignore-skip-worktree-bits --inter-hunk-context --merge --orphan --ours --overlay --overwrite-ignore "
        "--patch --pathspec-file-nul --pathspec-from-file --progress --quiet --recurse-submodules --theirs --track "
        "--unified",
        "switch": "--conflict --create --detach --discard-changes --force --force-create --guess "
        "--ignore-other-worktrees --merge --orphan --overwrite-ignore --progress --quiet --recurse-submodules --track",
        "restore": "--conflict --ignore-skip-worktree-bits --ignore-unmerged --inter-hunk-context --merge --ours "
        "--overlay --patch --pathspec-file-nul --pathspec-from-file --progress --quiet --recurse-submodules --source "
        "--staged --theirs --unified --worktree --no-staged --no-worktree",
        "rm": "--cached --dry-run --force --ignore-unmatch --pathspec-file-nul --pathspec-from-file --quiet --sparse",
        "mv": "--dry-run --force --sparse --verbose",
        "gc": "--aggressive --auto --cruft --detach --expire-to --force --keep-largest-pack --max-cruft-size --prune "
        "--quiet",
        "symbolic-ref": "--delete --no-recurse --quiet --recurse --short",
        "update-ref": "--batch-updates --create-reflog --deref --no-deref --stdin",
        "branch": "--abbrev --all --color --column --contains --copy --create-reflog --delete --edit-description "
        "--force --format --ignore-case --list --merged --move --no-contains --no-merged --omit-empty --points-at "
        "--quiet --recurse-submodules --remotes --set-upstream-to --show-current --sort --track --unset-upstream "
        "--verbose",
        "worktree": "--force",
        "commit": "--ahead-behind --all --allow-empty --allow-empty-message --amend --author --branch --cleanup "
        "--date --dry-run --edit --file --fixup --gpg-sign --include --inter-hunk-context --interactive --long "
        "--message --no-post-rewrite --no-verify --null --only --patch --pathspec-file-nul --pathspec-from-file "
        "--porcelain --post-rewrite --quiet --reedit-message --reset-author --reuse-message --short --signoff "
        "--squash --status --template --trailer --unified --untracked-files --verbose --verify",
        "tag": "--annotate --cleanup --color --column --contains --create-reflog --delete --edit --file --force "
        "--format --ignore-case --list --local-user --merged --message --no-column --no-contains --no-merged "
        "--omit-empty --points-at --sign --sort --trailer --verify",
    }.items()
}
"""The long options of each judged verb, as `git <verb> -h` lists them, so an abbreviation reads as git reads it."""
VALUED_OPTIONS = {
    "commit": frozenset(
        "-m -F -C -c -t --message --file --reuse-message --reedit-message --author --date --cleanup --fixup "
        "--squash --template --trailer".split()
    ),
    "tag": frozenset("-m -F -u --message --file --local-user --format --sort --points-at --trailer".split()),
    "branch": frozenset("-u --set-upstream-to --format --sort --points-at".split()),
    "checkout": frozenset("-b -B".split()),
    "switch": frozenset("-c -C --create --force-create".split()),
    "restore": frozenset("-s --source".split()),
    "push": frozenset("-o --push-option --repo --receive-pack --exec".split()),
}
"""The options of each judged verb that read the next argument as their value, which is never an option."""
HOOK_SKIPPING_OPTIONS = {
    "commit": {"-n", "--no-verify", "--no-post-rewrite"},
    "push": {"--no-verify"},
    "merge": {"--no-verify"},
    "pull": {"--no-verify"},
    "am": {"-n", "--no-verify"},
    "rebase": {"--no-verify"},
}
"""The options that make each verb skip client-side hooks, as `git <verb> -h` lists them for this Git."""
HOOK_SKIPPING_VALUED = {
    "merge": frozenset("-m -F -s -X --message --file --strategy --strategy-option --into-name --cleanup".split()),
    "pull": frozenset("-s -X -o --strategy --strategy-option --depth --upload-pack --server-option".split()),
    "am": frozenset("-p -C --directory --exclude --include --whitespace --patch-format --resolvemsg".split()),
    "rebase": frozenset("-s -X -x -C --strategy --strategy-option --exec --onto --whitespace --empty".split()),
}
"""The valued options of the hook-skipping verbs that VALUED_OPTIONS does not list."""
ATTACHED_VALUE_FLAGS = {"commit": frozenset({"-u", "-S"}), "am": frozenset({"-S"})}
"""The short flags whose optional value is only read when attached, so the rest of a cluster is that value."""
HOOK_CONFIG_PREFIXES = ("alias.", "include.", "includeif.")
MIN_ABBREVIATION = len("--no-v")
HOOKS_PATH_KEY = "core.hookspath"
HOOK_SKIP_SUFFIX = "skips repository hooks; let the hooks run"
GATEWAY_PUSH = (
    "the agent's gh token, which git pushes to GitHub with, reads public repositories only; push with "
    "`gh-gw git push --repo {repository} --branch {branch}`, which asks the GitHub Gateway, and leave a branch "
    "that changes .github/workflows/ for the user to push"
)


def branch(arguments: tuple[str, ...] = ()) -> str:
    """Read the current branch, retaining any supported global Git path options."""
    try:
        return subprocess.check_output(
            ["git", *arguments, "branch", "--show-current"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError("cannot determine the implicit Git push target") from error


def git_arguments(arguments: tuple[str, ...]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Separate supported global Git options from the subcommand."""
    index = 1
    while index < len(arguments) and arguments[index].startswith("-"):
        option = arguments[index]
        if option in {"-C", "-c", "--git-dir", "--work-tree"}:
            index += 2
        elif option.startswith(("--git-dir=", "--work-tree=", "--config-env=")) or option in {
            "--no-pager",
            "--paginate",
            "--no-optional-locks",
        }:
            index += 1
        else:
            raise ValueError(f"unsupported global Git option requires review: {option}")
    return arguments[1:index], arguments[index:]


def push_reason(arguments: tuple[str, ...], globals_: tuple[str, ...]) -> str:
    """Reject unleased force pushes and protected destinations, including implicit destinations."""
    flags = {argument.split("=", 1)[0] for argument in arguments}
    if flags & FORCE_FLAGS:
        return "force-push flag detected"
    if "--force-with-lease" in flags and "--force-if-includes" not in flags:
        return "force-with-lease without --force-if-includes detected"
    refspecs = push_refspecs(arguments)
    if not refspecs:
        destination = branch(globals_)
        return f"push target is '{destination}'" if destination in PROTECTED_BRANCHES else ""
    for refspec in refspecs:
        if refspec.startswith("+"):
            return "'+refspec' force push detected"
        destination = refspec.rsplit(":", 1)[-1]
        if destination == "HEAD":
            destination = branch(globals_)
        destination = destination.removeprefix("refs/heads/")
        if destination in PROTECTED_BRANCHES:
            return f"push target is '{destination}'"
    return ""


def gateway_push_reason(arguments: tuple[str, ...], globals_: tuple[str, ...]) -> str:
    """Send a push to GitHub to the GitHub Gateway; a push to any other repository keeps the usual rules.

    A push that names no repository goes to origin, git's default remote, as far as the guard tells.
    """
    urls = _push_urls(push_repository(arguments) or "origin", globals_)
    if not any("github.com" in url.lower() for url in urls):
        return ""
    repositories = {origin for url in urls if (origin := trusted_owners.parse_origin(url))}
    repository = "/".join(repositories.pop()) if len(repositories) == 1 else "<owner>/<name>"
    refspecs = push_refspecs(arguments)
    named = len(refspecs) == 1 and not re.search(r"[:+^~]|^HEAD$", refspecs[0])
    branch_name = refspecs[0].removeprefix("refs/heads/") if named else "<branch>"
    return GATEWAY_PUSH.format(repository=repository, branch=branch_name)


def push_repository(arguments: tuple[str, ...]) -> str:
    """The repository a push names, by --repo or as its first argument, or an empty string."""
    for option, value in pairwise(arguments):
        if option == "--repo":
            return value
    if named := next((argument for argument in arguments if argument.startswith("--repo=")), ""):
        return named.removeprefix("--repo=")
    positional = _push_positionals(arguments)
    return positional[0] if positional else ""


def _push_urls(repository: str, globals_: tuple[str, ...]) -> tuple[str, ...]:
    """The URLs a remote pushes to, insteadOf rewrites applied, or the repository itself when it is no remote."""
    try:
        output = subprocess.run(
            ["git", *globals_, "remote", "get-url", "--push", "--all", repository],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except OSError, subprocess.CalledProcessError:
        return (repository,)
    return tuple(output.split())


def push_refspecs(arguments: tuple[str, ...]) -> list[str]:
    """Return the refspecs after the remote, skipping options and their values."""
    return _push_positionals(arguments)[1:]


def _push_positionals(arguments: tuple[str, ...]) -> list[str]:
    positional: list[str] = []
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--":
            positional.extend(arguments[index + 1 :])
            break
        if argument in {"--repo", "--receive-pack", "--exec"}:
            index += 2
            continue
        if not argument.startswith("-"):
            positional.append(argument)
        index += 1
    return positional


def pushes_current_branch(arguments: tuple[str, ...]) -> bool:
    """Whether the push destination is read from the repository rather than named in the command."""
    refspecs = push_refspecs(arguments)
    return not refspecs or any(refspec.rsplit(":", 1)[-1] == "HEAD" for refspec in refspecs)


def reason(arguments: tuple[str, ...]) -> str:
    """Return the independently forbidden operation, or no supplementary objection."""
    if not arguments:
        return ""
    executable = Path(arguments[0]).name
    if executable == "gh" and arguments[1:3] == ("pr", "merge") and "--admin" in arguments[3:]:
        return "gh pr merge --admin bypasses branch protection"
    return _git_reason(arguments) if executable == "git" else ""


def hook_bypass_reason(arguments: tuple[str, ...], assignments: tuple[str, ...] = ()) -> str:
    """The hook-skipping objection that its literal words already settle, whatever run-time words sit beside them."""
    if reason := environment_reason(arguments, assignments):
        return reason
    if not arguments or Path(arguments[0]).name != "git":
        return ""
    try:
        globals_, command = git_arguments(arguments)
    except ValueError:
        return ""
    if not command:
        return ""
    return hook_skip_reason(globals_, command[0], spelled_out(command[0], command[1:]))


def _git_reason(arguments: tuple[str, ...]) -> str:
    globals_, command = git_arguments(arguments)
    if not command:
        return ""
    verb, *rest = command
    remaining = spelled_out(verb, tuple(rest))
    if skipped := hook_skip_reason(globals_, verb, remaining):
        return skipped
    if sandboxed := sandbox_form_reason(verb, remaining):
        return sandboxed
    options = {argument.split("=", 1)[0] for argument in remaining}
    if verb == "push":
        return push_reason(remaining, globals_) or gateway_push_reason(remaining, globals_)
    destructive = verb in DESTRUCTIVE_VERBS
    destructive |= verb == "worktree" and bool(remaining) and remaining[0] in {"move", "repair"}
    destructive |= verb == "worktree" and remaining[:1] == ("remove",) and bool(options & FORCE_FLAGS)
    destructive |= verb == "reflog" and bool(remaining) and remaining[0] in {"delete", "expire"}
    destructive |= bool(options & DANGEROUS_OPTIONS.get(verb, set()))
    destructive |= verb == "branch" and forces_deletion(remaining)
    if verb == "restore":
        destructive = restores_worktree(remaining)
    return f"destructive git operation: {verb}" if destructive else ""


def hook_skip_reason(globals_: tuple[str, ...], verb: str, arguments: tuple[str, ...]) -> str:
    """Name the option or setting that makes Git skip repository hooks, or nothing when the hooks run."""
    if key := hook_config_key(globals_):
        return f"-c {key} can hide an option that {HOOK_SKIP_SUFFIX}"
    if option := hook_skipping_option(verb, arguments):
        return f"git {verb} {option} {HOOK_SKIP_SUFFIX}"
    return ""


def environment_reason(arguments: tuple[str, ...], assignments: tuple[str, ...]) -> str:
    """Name an environment assignment that gives Git a hook-moving setting, as -c does.

    Reads prefix assignments and the NAME=value words of env; GIT_CONFIG_PARAMETERS carries whole
    settings and is refused, GIT_CONFIG_KEY_<n> only when it names a key that hook_config_key refuses.
    """
    program = Path(arguments[0]).name if arguments else ""
    words = env_assignments(arguments[1:]) if program == "env" else ()
    for word in (*assignments, *words):
        name, separator, value = word.partition("=")
        key = value.strip("'\"")
        if separator and (
            name == "GIT_CONFIG_PARAMETERS" or (re.fullmatch(r"GIT_CONFIG_KEY_\d+", name) and hides_hooks(key))
        ):
            return f"{name} {HOOK_SKIP_SUFFIX}"
    return ""


def env_assignments(arguments: tuple[str, ...]) -> tuple[str, ...]:
    """The NAME=value words env sets before the command it runs, skipping its options; the command's words are not."""
    assignments: list[str] = []
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument in {"-u", "-C", "-S", "-P", "--unset", "--chdir", "--split-string"}:
            index += 1
        elif re.match(r"[A-Za-z_][A-Za-z0-9_]*=", argument):
            assignments.append(argument)
        elif not argument.startswith("-"):
            break
        index += 1
    return tuple(assignments)


def hides_hooks(key: str) -> bool:
    """Whether a config key moves the hooks or can alias or include a skipping option."""
    name = key.lower()
    return name == HOOKS_PATH_KEY or name.startswith(HOOK_CONFIG_PREFIXES)


def hook_config_key(globals_: tuple[str, ...]) -> str:
    """The first one-command setting that moves the hooks or can smuggle in a skipping option, by -c or --config-env.

    core.hooksPath moves them; alias.* and include.* hide a skipping option behind a name or a file.
    """
    settings = [value for option, value in pairwise(globals_) if option == "-c"]
    settings += [option.removeprefix("--config-env=") for option in globals_ if option.startswith("--config-env=")]
    keys = (setting.split("=", 1)[0] for setting in settings)
    return next(
        (key for key in keys if key.lower() == HOOKS_PATH_KEY or key.lower().startswith(HOOK_CONFIG_PREFIXES)), ""
    )


def hook_skipping_option(verb: str, arguments: tuple[str, ...]) -> str:
    """The first skipping option of the verb, reading option values as data; empty when there is none.

    A later --verify or --post-rewrite does not clear it: an option this module does not know could take that
    word as its value, so a skip is never taken back.
    """
    skipping = HOOK_SKIPPING_OPTIONS.get(verb, set())
    reading_value = VALUED_OPTIONS.get(verb, frozenset()) | HOOK_SKIPPING_VALUED.get(verb, frozenset())
    reading_value |= ATTACHED_VALUE_FLAGS.get(verb, frozenset())
    skipped = (skipped_in(arguments[index], skipping, reading_value) for index in option_positions(verb, arguments))
    return next(filter(None, skipped), "")


def appends_to_hook_verb(arguments: tuple[str, ...]) -> bool:
    """Whether the command is a Git verb with hook-skipping options, run by xargs, which appends words from input."""
    try:
        _, command = git_arguments(arguments)
    except ValueError:
        return False
    return Path(arguments[0]).name == "git" and (not command or command[0] in HOOK_SKIPPING_OPTIONS)


def hides_hook_skip(verb: str, arguments: tuple[str, ...], dynamic: tuple[bool, ...]) -> bool:
    """Whether a run-time word sits where an option could be, so it might spell a skipping option."""
    return verb in HOOK_SKIPPING_OPTIONS and any(dynamic[index] for index in option_positions(verb, arguments))


def option_positions(verb: str, arguments: tuple[str, ...]) -> list[int]:
    """The indexes of the arguments that Git reads as options: not a value, and none after a bare `--`."""
    valued = VALUED_OPTIONS.get(verb, frozenset()) | HOOK_SKIPPING_VALUED.get(verb, frozenset())
    attached = ATTACHED_VALUE_FLAGS.get(verb, frozenset())
    positions: list[int] = []
    takes_value = False
    for index, argument in enumerate(arguments):
        if takes_value:
            takes_value = False
        elif argument == "--":
            break
        else:
            positions.append(index)
            takes_value = reads_next_value(argument, argument, valued) and not attached_value(argument, attached)
    return positions


def skipped_in(argument: str, skipping: set[str], reading_value: frozenset[str]) -> str:
    """The skipping option an argument spells: a long option or its abbreviation, or a short flag in a cluster.

    A flag in reading_value ends a short cluster, since the rest of it is that flag's value.
    """
    if argument.startswith("--"):
        key = argument.split("=", 1)[0]
        return next((name for name in sorted(skipping) if abbreviates(key, name)), "")
    if not re.fullmatch(r"-[A-Za-z0-9]+", argument):
        return ""
    for flag in argument[1:]:
        if f"-{flag}" in reading_value:
            return ""
        if f"-{flag}" in skipping:
            return f"-{flag}"
    return ""


def attached_value(argument: str, attached: frozenset[str]) -> bool:
    """Whether a short cluster ends in a flag that only reads an attached value, so it leaves the next word alone."""
    return bool(re.fullmatch(r"-[A-Za-z0-9]+", argument)) and any(f"-{flag}" in attached for flag in argument[1:])


def abbreviates(key: str, name: str) -> bool:
    """Whether key is name or a prefix long enough that Git could read it as name; a shared prefix over-matches."""
    return key == name or (name.startswith("--") and len(key) >= MIN_ABBREVIATION and name.startswith(key))


def forces_deletion(arguments: tuple[str, ...]) -> bool:
    """Whether a branch command deletes with force, spelled -D, -df, or --delete with --force in any form."""
    flags = set(option_flags(arguments))
    return "-D" in flags or bool(flags & {"-d", "--delete"} and flags & FORCE_FLAGS)


def restores_worktree(arguments: tuple[str, ...]) -> bool:
    """Whether git restore writes the working tree, as the last of each -S and -W toggle decides.

    Without either, restore writes the working tree; any --source also counts, as before.
    """
    staged, worktree = False, None
    for flag in option_flags(arguments):
        if flag in {"--source", "-s"}:
            return True
        if flag in {"--staged", "-S", "--no-staged"}:
            staged = flag != "--no-staged"
        elif flag in {"--worktree", "-W", "--no-worktree"}:
            worktree = flag != "--no-worktree"
    return not staged if worktree is None else worktree


def option_flags(arguments: tuple[str, ...]) -> list[str]:
    """The options before `--` in order, a long one without its value and a short cluster split into flags."""
    end = arguments.index("--") if "--" in arguments else len(arguments)
    flags: list[str] = []
    for argument in arguments[:end]:
        if argument.startswith("--"):
            flags.append(argument.split("=", 1)[0])
        elif re.fullmatch(r"-[A-Za-z]+", argument):
            flags += [f"-{flag}" for flag in argument[1:]]
    return flags


def spelled_out(verb: str, arguments: tuple[str, ...]) -> tuple[str, ...]:
    """Read each option before `--` under its full name; git accepts a unique abbreviation and rejects others.

    An option's separate value is kept as written: it is data, not an abbreviated option.
    """
    end = arguments.index("--") if "--" in arguments else len(arguments)
    names = LONG_OPTIONS.get(verb, frozenset())
    valued = VALUED_OPTIONS.get(verb, frozenset())
    spelled: list[str] = []
    takes_value = False
    for argument in arguments[:end]:
        if takes_value:
            spelled.append(argument)
            takes_value = False
            continue
        full = _full_option(argument, names)
        spelled.append(full)
        takes_value = reads_next_value(full, argument, valued)
    return tuple(spelled) + arguments[end:]


def reads_next_value(full: str, argument: str, valued: frozenset[str]) -> bool:
    """Whether an option leaves its value to the next argument: a bare valued option or a cluster ending in one."""
    if argument.startswith("--"):
        return "=" not in argument and full in valued
    if re.fullmatch(r"-[A-Za-z]+", argument):
        first = next((flag for flag in argument[1:] if f"-{flag}" in valued), None)
        return first is not None and argument.endswith(first)
    return False


def _full_option(argument: str, names: frozenset[str]) -> str:
    key, separator, value = argument.partition("=")
    if not key.startswith("--") or key in names:
        return argument
    matches = [name for name in names if name.startswith(key)]
    return matches[0] + separator + value if len(matches) == 1 else argument


def sandbox_form_reason(verb: str, arguments: tuple[str, ...]) -> str:
    """Name the agent form of a Git command whose usual form fails inside the sandbox."""
    signing = {"commit": ("-S", "--gpg-sign"), "tag": ("-s", "--sign", "-u", "--local-user")}
    if any(argument.split("=", 1)[0] in signing.get(verb, ()) for argument in arguments):
        return (
            "agent commits and tags are unsigned; drop the signing option, "
            "since the sandbox cannot reach the SSH agent that signs"
        )
    if verb == "push" and {"-u", "--set-upstream"} & set(arguments):
        return (
            "the sandbox cannot write .git/config; push without --set-upstream, "
            "to GitHub with `gh-gw git push --repo <owner>/<name> --branch <branch>`"
        )
    return ""
