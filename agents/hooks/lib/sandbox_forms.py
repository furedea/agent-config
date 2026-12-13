"""Name the agent forms of Git commands whose usual form fails inside the sandbox.

Signing, an interactive rebase, and a commit message read from a file are settled by
their literal words, so they deny beside run-time words, as a hook-skipping form does.
"""

import re
from itertools import pairwise
from pathlib import Path

import git_safety

SIGNING_REASON = (
    "agent commits and tags are unsigned; drop the signing option, since agent commits are "
    "intentionally unsigned (GitHub signs the squash merge into main) and the sandbox cannot sign"
)
INTERACTIVE_REBASE_REASON = (
    "interactive rebase hangs in an agent's non-interactive shell; use a non-interactive rebase instead, "
    "for example with `--onto`"
)
COMMIT_MESSAGE_FILE_REASON = (
    "git commit must not read its message from a file; pass it with a quoted heredoc instead "
    "(`git commit -F - <<'EOF'`, or `git commit -m` with a heredoc-built message)"
)
GPGSIGN_KEY = "commit.gpgsign"


def reason(arguments: tuple[str, ...]) -> str:
    """The sandbox-form objection to a Git call, or git_safety's own reason when there is none."""
    if sandboxed := _sandbox_reason(arguments):
        return sandboxed
    return git_safety.reason(arguments)


def settled_reason(arguments: tuple[str, ...], assignments: tuple[str, ...] = ()) -> str:
    """The hook-skipping and sandbox-form objections that literal words settle beside run-time words."""
    if settled := git_safety.hook_bypass_reason(arguments, assignments):
        return settled
    if _environment_signs(arguments, _settings(arguments, assignments)):
        return SIGNING_REASON
    return _sandbox_reason(arguments)


def _settings(arguments: tuple[str, ...], assignments: tuple[str, ...]) -> tuple[str, ...]:
    """The environment settings a call carries: its prefix assignments and env's own words."""
    program = Path(arguments[0]).name if arguments else ""
    words = git_safety.env_assignments(arguments[1:]) if program == "env" else ()
    return (*assignments, *words)


def _sandbox_reason(arguments: tuple[str, ...]) -> str:
    """The sandbox-form objection to one Git call, with its global options read as git_safety reads them."""
    if not arguments or Path(arguments[0]).name != "git":
        return ""
    try:
        globals_, command = git_safety.git_arguments(arguments)
    except ValueError:
        return ""
    if not command:
        return ""
    return sandbox_form_reason(command[0], git_safety.spelled_out(command[0], command[1:]), globals_)


def sandbox_form_reason(verb: str, arguments: tuple[str, ...], globals_: tuple[str, ...] = ()) -> str:
    """Name the agent form of a Git command whose usual form fails inside the sandbox."""
    if verb == "commit" and _gpgsign_configured(globals_):
        return SIGNING_REASON
    if verb in {"commit", "tag"} and _signing_forced(verb, arguments):
        return SIGNING_REASON
    if verb == "commit" and _commit_message_from_file(arguments):
        return COMMIT_MESSAGE_FILE_REASON
    if verb == "rebase" and _interactive_rebase(arguments):
        return INTERACTIVE_REBASE_REASON
    if verb == "push" and {"-u", "--set-upstream"} & set(arguments):
        return (
            "the sandbox cannot write .git/config; push without --set-upstream, "
            "to GitHub with `gh-gw git push --repo <owner>/<name> --branch <branch>`"
        )
    return ""


def _option_words(verb: str, arguments: tuple[str, ...]) -> tuple[str, ...]:
    """The arguments Git reads as options, never an option's value nor a word after `--`."""
    return tuple(arguments[index] for index in git_safety.option_positions(verb, arguments))


def _short_flags(names: frozenset[str]) -> frozenset[str]:
    """The short spellings among one verb's options."""
    return frozenset(name for name in names if re.fullmatch(r"-[A-Za-z]", name))


def _signing_forced(verb: str, arguments: tuple[str, ...]) -> bool:
    """Whether a commit or tag option forces signing, reading a cluster only up to its first value."""
    return any(_signing_option(word, verb) for word in _option_words(verb, arguments))


def _signing_option(word: str, verb: str) -> bool:
    """Whether one option word forces signing for its verb."""
    if word.startswith("--"):
        key = word.split("=", 1)[0]
        positives = ("--gpg-sign",) if verb == "commit" else ("--sign", "--local-user")
        return any(git_safety.abbreviates(key, name) for name in positives)
    match = re.match(r"-([A-Za-z]+)", word)
    if not match:
        return False
    valued = _short_flags(git_safety.VALUED_OPTIONS.get(verb, frozenset()))
    attached = _short_flags(git_safety.ATTACHED_VALUE_FLAGS.get(verb, frozenset())) | (
        frozenset({"-n"}) if verb == "tag" else frozenset()
    )
    for letter in match.group(1):
        if _signing_short(letter, verb):
            return True
        if f"-{letter}" in valued or f"-{letter}" in attached:
            return False
    return False


def _signing_short(letter: str, verb: str) -> bool:
    """Whether a short flag forces signing: -S for a commit, -s or -u for a tag."""
    return letter == "S" if verb == "commit" else letter in {"s", "u"}


def _interactive_rebase(arguments: tuple[str, ...]) -> bool:
    """Whether a rebase option asks Git to edit the commit list, never an option's value."""
    valued = _short_flags(
        git_safety.VALUED_OPTIONS.get("rebase", frozenset())
        | git_safety.HOOK_SKIPPING_VALUED.get("rebase", frozenset())
    )
    attached = _short_flags(git_safety.ATTACHED_VALUE_FLAGS.get("rebase", frozenset()))
    return any(_interactive_option(word, valued, attached) for word in _option_words("rebase", arguments))


def _interactive_option(word: str, valued: frozenset[str], attached: frozenset[str]) -> bool:
    """Whether one rebase option word is or carries the interactive flag."""
    if word.startswith("--"):
        return git_safety.abbreviates(word.split("=", 1)[0], "--interactive")
    return _interactive_short(word, valued, attached)


def _interactive_short(word: str, valued: frozenset[str], attached: frozenset[str]) -> bool:
    """Whether a short cluster reaches -i before a flag whose rest is its value."""
    match = re.match(r"-([A-Za-z]+)", word)
    if not match:
        return False
    for letter in match.group(1):
        if letter == "i":
            return True
        if f"-{letter}" in valued or f"-{letter}" in attached:
            return False
    return False


def _commit_message_from_file(arguments: tuple[str, ...]) -> bool:
    """Whether a commit -F or --file option names a file other than standard input."""
    return any(
        (path := _message_file(arguments, index)) is not None and path != "-"
        for index in git_safety.option_positions("commit", arguments)
    )


def _message_file(arguments: tuple[str, ...], index: int) -> str | None:
    """The path one commit option reads its message from, or None when it reads no such path."""
    word = arguments[index]
    if word.startswith("--"):
        key, separator, value = word.partition("=")
        if key == "--file" or git_safety.abbreviates(key, "--file"):
            return value if separator else _following(arguments, index)
        return None
    match = re.match(r"-([A-Za-z]+)", word)
    if not match:
        return None
    valued = _short_flags(git_safety.VALUED_OPTIONS.get("commit", frozenset()))
    attached = _short_flags(git_safety.ATTACHED_VALUE_FLAGS.get("commit", frozenset()))
    for position, letter in enumerate(match.group(1), 1):
        flag = f"-{letter}"
        if flag in attached or (flag in valued and letter != "F"):
            return None
        if flag not in valued:
            continue
        rest = word[position + 1 :]
        return rest.removeprefix("=") if rest else _following(arguments, index)
    return None


def _following(arguments: tuple[str, ...], index: int) -> str | None:
    """The word after an option, or None at the end of the command."""
    return arguments[index + 1] if index + 1 < len(arguments) else None


def _gpgsign_configured(globals_: tuple[str, ...]) -> bool:
    """Whether a global setting forces commit signing; --config-env names the key, so its value is unknown."""
    settings = [value for option, value in pairwise(globals_) if option == "-c"]
    if any(_config_signs(setting) for setting in settings):
        return True
    return any(_config_env_signs(option) for option in globals_ if option.startswith("--config-env="))


def _config_signs(setting: str) -> bool:
    """Whether one -c setting sets commit.gpgsign truthy."""
    key, separator, value = setting.partition("=")
    return key.lower() == GPGSIGN_KEY and (not separator or _truthy_value(value))


def _config_env_signs(option: str) -> bool:
    """Whether one --config-env option names commit.gpgsign."""
    return option.removeprefix("--config-env=").partition("=")[0].lower() == GPGSIGN_KEY


def _truthy_value(value: str) -> bool:
    """Whether an explicit Git boolean value is truthy; a number counts by its magnitude."""
    text = value.strip().strip("'\"").lower()
    if text in {"", "false", "no", "off"}:
        return False
    try:
        return int(text) != 0
    except ValueError:
        return True


def _environment_signs(arguments: tuple[str, ...], settings: tuple[str, ...]) -> bool:
    """Whether environment config forces signing for a Git commit call, env's own command included."""
    if not arguments:
        return False
    if Path(arguments[0]).name == "env":
        arguments = arguments[1 + git_safety.env_scan(arguments[1:])[1] :]
    if not arguments or Path(arguments[0]).name != "git":
        return False
    try:
        _, command = git_safety.git_arguments(arguments)
    except ValueError:
        return False
    return bool(command) and command[0] == "commit" and _env_gpgsign_truthy(settings)


def _env_gpgsign_truthy(settings: tuple[str, ...]) -> bool:
    """Whether a GIT_CONFIG_KEY_<n>/VALUE_<n> pair sets commit.gpgsign truthy."""
    values = {
        name: value.strip("'\"") for name, separator, value in (word.partition("=") for word in settings) if separator
    }
    return any(
        re.fullmatch(r"GIT_CONFIG_KEY_\d+", name)
        and key.lower() == GPGSIGN_KEY
        and _truthy_value(values.get(name.replace("KEY", "VALUE", 1), "true"))
        for name, key in values.items()
    )
