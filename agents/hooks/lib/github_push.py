"""Find where a git push goes, and send a push to GitHub to the GitHub Gateway.

The agent's gh token, which git pushes to GitHub with, reads public repositories only, so a push
to github.com fails there. The guard denies it and names the `gh-gw git push` form, or leaves the
push to the user where gh-gw, which pushes one branch to its own name, cannot make it. A branch that
changes .github/workflows/ is held for the owner's step-up approval, which the message describes.
"""

import re
import shutil
import subprocess
from itertools import pairwise
from urllib.parse import urlsplit

import trusted_owners

GATEWAY_PROGRAM = "gh-gw"
GITHUB_HOSTS = frozenset({"github.com", "ssh.github.com"})
REPO_OPTION = "--repo"
REPOSITORY_PLACEHOLDER = "<owner>/<name>"
BRANCH_PLACEHOLDER = "<branch>"
# The long options of git push, as `git push -h` lists them, so an abbreviation reads as git reads it.
PUSH_LONG_OPTIONS = frozenset(
    "--all --atomic --branches --delete --dry-run --exec --follow-tags --force --force-if-includes "
    "--force-with-lease --ipv4 --ipv6 --mirror --no-verify --porcelain --progress --prune --push-option --quiet "
    "--receive-pack --recurse-submodules --repo --set-upstream --signed --tags --thin --verbose --verify".split()
)
# The push options that read the next argument as their value, as `git push -h` lists them.
VALUED_PUSH_OPTIONS = frozenset(
    {"-o", "--push-option", REPO_OPTION, "--receive-pack", "--exec", "--recurse-submodules"}
)
# Forms that push something other than one branch to its own name: deletions, tags, and whole sets of refs.
UNBRANCHED_FLAGS = frozenset(
    {"-d", "--delete", "--prune", "--tags", "--follow-tags", "--all", "--branches", "--mirror"}
)
# A refspec gh-gw can push: the current branch, or one branch named alone, outside any other refs/ namespace.
BRANCH_REFSPEC = re.compile(r"HEAD|(?!refs/(?!heads/))[^:+^~*?\[\\]+")
# A bundle of short flags; its letters stop at -o, which takes the rest as its value.
SHORT_FLAGS = re.compile(r"-(?P<letters>[A-Za-z]+)")
END_OF_OPTIONS = "--"
# The short push option that reads a value: in a bundle, the letters after it are that value.
PUSH_OPTION_LETTER = "o"
REWRITE_SECTION = "url."
REWRITE_KEYS = (".pushinsteadof", ".insteadof")
REWRITE_SETTINGS = r"^url\..*\.(push)?insteadof$"
# scp-like syntax: [user@]host:path, where no slash comes before the first colon.
SCP_LIKE = re.compile(r"(?:[^@/]+@)?(?P<host>[^:/]+):")
TOKEN_REASON = "the agent's gh token, which git pushes to GitHub with, reads public repositories only"
GATEWAY_PUSH = (
    f"{TOKEN_REASON}; push with `gh-gw git push --repo {{repository}} --branch {{branch}}`, which asks the "
    "GitHub Gateway. A branch that changes .github/workflows/ is held for the owner's step-up approval: "
    "gh-gw exits 4 and prints an approval id, so report the id and wait for the owner, then confirm with "
    "`gh-gw approval status --repo {repository} <id>`"
)
UNBRANCHED_PUSH = (
    f"{TOKEN_REASON}, and gh-gw pushes one branch to its own name only, so leave a deletion, tag, rename, "
    "or multi-ref push to the user"
)


def gateway_installed() -> bool:
    """Whether gh-gw is on PATH; a host without the GitHub Gateway, such as a bootstrapped server, keeps gh writes."""
    return shutil.which(GATEWAY_PROGRAM) is not None


def gateway_reason(arguments: tuple[str, ...], globals_: tuple[str, ...]) -> str:
    """Why a push to GitHub cannot run, with the gh-gw form that makes it; empty for a push elsewhere or no gh-gw."""
    if not gateway_installed():
        return ""
    repository = _named_repository(arguments) or _default_remote(globals_)
    urls = _urls(repository, globals_)
    if not any(_on_github(url) for url in urls):
        return ""
    # A push that names no refspec sends what remote.<name>.push configures, when it configures anything.
    refspecs = positionals(arguments)[1:] or _git(globals_, "config", "--get-all", f"remote.{repository}.push").split()
    if _flags(arguments) & UNBRANCHED_FLAGS or not _pushes_one_branch(refspecs, globals_):
        return UNBRANCHED_PUSH
    return _gateway_push_form(urls, refspecs)


def _gateway_push_form(urls: tuple[str, ...], refspecs: list[str]) -> str:
    """The gh-gw push form, naming the repository and branch where the push names exactly one of each."""
    repositories = {origin for url in urls if (origin := trusted_owners.parse_origin(url))}
    repository = "/".join(repositories.pop()) if len(repositories) == 1 else REPOSITORY_PLACEHOLDER
    named = refspecs and refspecs[0] != "HEAD"
    branch = refspecs[0].removeprefix("refs/heads/") if named else BRANCH_PLACEHOLDER
    return GATEWAY_PUSH.format(repository=repository, branch=branch)


def _named_repository(arguments: tuple[str, ...]) -> str:
    """The repository a push names, as its first argument or else by --repo, or an empty string."""
    if names := positionals(arguments):
        return names[0]
    for option, value in pairwise(arguments):
        if option == REPO_OPTION:
            return value
    named = next((argument for argument in arguments if argument.startswith(f"{REPO_OPTION}=")), "")
    return named.removeprefix(f"{REPO_OPTION}=")


def positionals(arguments: tuple[str, ...]) -> list[str]:
    """The repository and refspecs of a push, skipping options and their values."""
    found: list[str] = []
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == END_OF_OPTIONS:
            found.extend(arguments[index + 1 :])
            break
        if argument in VALUED_PUSH_OPTIONS or _ends_in_push_option(argument):
            index += 2
            continue
        if not argument.startswith("-"):
            found.append(argument)
        index += 1
    return found


def _ends_in_push_option(argument: str) -> bool:
    """Whether a short bundle such as `-qo` ends in -o, which then reads the next argument as its value."""
    bundle = SHORT_FLAGS.fullmatch(argument)
    return bool(bundle) and bundle["letters"].partition(PUSH_OPTION_LETTER)[1:] == (PUSH_OPTION_LETTER, "")


def _flags(arguments: tuple[str, ...]) -> set[str]:
    """The options a push gives, each long one under its full name.

    A short bundle such as `-qd` counts as each of its letters, so it hides no `-d`.
    """
    flags = {_spelled_out(argument.split("=", 1)[0]) for argument in arguments if argument.startswith("--")}
    for argument in arguments:
        if bundle := SHORT_FLAGS.fullmatch(argument.split("=", 1)[0]):
            flags |= {f"-{letter}" for letter in bundle["letters"].partition(PUSH_OPTION_LETTER)[0]}
    return flags


def _spelled_out(option: str) -> str:
    """A long option under its full name when it abbreviates exactly one push option, as git reads it."""
    matches = [name for name in PUSH_LONG_OPTIONS if name.startswith(option)]
    return matches[0] if option not in PUSH_LONG_OPTIONS and len(matches) == 1 else option


def _pushes_one_branch(refspecs: list[str], globals_: tuple[str, ...]) -> bool:
    """Whether the push sends the current branch or one named branch to its own name, as gh-gw does."""
    if not refspecs:
        return True
    refspec = refspecs[0]
    tag = _git(globals_, "rev-parse", "--verify", "--quiet", f"refs/tags/{refspec}")
    return len(refspecs) == 1 and bool(BRANCH_REFSPEC.fullmatch(refspec)) and not tag


def _default_remote(globals_: tuple[str, ...]) -> str:
    """The remote a push that names none goes to, in git's order.

    That is the branch's pushRemote, remote.pushDefault, the upstream's remote, the only remote, then origin.
    """
    branch = _git(globals_, "symbolic-ref", "--quiet", "--short", "HEAD")
    keys = (f"branch.{branch}.pushRemote", "remote.pushDefault", f"branch.{branch}.remote")
    keys = keys if branch else ("remote.pushDefault",)
    configured = next((remote for key in keys if (remote := _git(globals_, "config", "--get", key))), "")
    remotes = _git(globals_, "remote").split()
    return configured or (remotes[0] if len(remotes) == 1 else "origin")


def _urls(repository: str, globals_: tuple[str, ...]) -> tuple[str, ...]:
    """The URLs a remote pushes to, insteadOf rewrites applied, or the repository itself when it is no remote."""
    output = _git(globals_, "remote", "get-url", "--push", "--all", repository)
    return tuple(output.split()) if output else (_rewritten(repository, globals_),)


def _rewritten(url: str, globals_: tuple[str, ...]) -> str:
    """A URL after git's rewrites for a push: the longest pushInsteadOf prefix, else the longest insteadOf one."""
    output = _git(globals_, "config", "--get-regexp", REWRITE_SETTINGS)
    settings = [line.partition(" ") for line in output.splitlines()]
    for suffix in REWRITE_KEYS:
        matches = [
            (prefix, key[len(REWRITE_SECTION) : -len(suffix)])
            for key, _, prefix in settings
            if key.lower().endswith(suffix) and url.startswith(prefix)
        ]
        if matches:
            prefix, base = max(matches, key=lambda match: len(match[0]))
            return base + url[len(prefix) :]
    return url


def _on_github(url: str) -> bool:
    """Whether a URL connects to GitHub; a local path never does, whatever directory names it holds."""
    if "://" in url:
        return (urlsplit(url).hostname or "").lower() in GITHUB_HOSTS
    match = SCP_LIKE.match(url)
    return bool(match) and match["host"].lower() in GITHUB_HOSTS


def _git(globals_: tuple[str, ...], *arguments: str) -> str:
    try:
        return subprocess.run(
            ["git", *globals_, *arguments], capture_output=True, text=True, check=True
        ).stdout.strip()
    except OSError, subprocess.CalledProcessError:
        return ""
