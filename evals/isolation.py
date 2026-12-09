"""The environment for every process that runs agent-written code: the child session and the graders' pytest runs."""

import os

# Credentials and the gateway socket through which the parent reaches GitHub, and the marker that tells Claude Code
# it runs inside another session.
REMOVED_VARIABLES = frozenset(
    {
        "CLAUDECODE",
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GH_ENTERPRISE_TOKEN",
        "GITHUB_ENTERPRISE_TOKEN",
        "GITHUB_GATEWAY_SOCKET",
    }
)


REMOVED_PREFIXES = ("SSH_",)


def isolated_environment() -> dict[str, str]:
    """The parent's environment without GitHub tokens or the SSH agent, and with Git unable to use SSH.

    This narrows what reaches GitHub; it is no sandbox. Key files and other credentials on disk stay readable unless
    the runner itself runs in one.
    """
    kept = {
        name: value
        for name, value in os.environ.items()
        if name not in REMOVED_VARIABLES and not name.startswith(REMOVED_PREFIXES)
    }
    return kept | {"GIT_SSH_COMMAND": "false"}
