---
name: bash-style
description: >
    User-specific conventions for designing, writing, and reviewing Bash scripts and bats tests.
---

# Shell Script Coding Style Guidelines

## Header, Working Directory, Tracing

- Start every executable script with `#!/usr/bin/env bash` and `set -euo pipefail` before the first
    command that does work; turn an option back on after any section that turns it off. `-e` exits on
    error, `-u` on undefined variables, `pipefail` if any pipeline command fails. The static shebang
    rule only checks files that already have a shebang, so a missing one is not reported.
- Choose the working directory by responsibility. Hooks that operate on a project use the target
    project's directory; resolve bundled resources relative to the script's location. Use
    `cd "$(dirname "$0")"` only when every relative operation should use that location.
- Keep `set -x` tracing off by default, and never on for scripts handling secrets or user input. Enable
    it without editing the script (`bash -x ./script.sh`), or opt in after the header with
    `if [[ "${TRACE-0}" == "1" ]]; then set -o xtrace; fi` (optional; no rule requires it). Suppress it
    around noisy or sensitive sections, and restore it only where tracing is safe:

```sh
set +x
# ... noisy or sensitive section ...
set -x
```

## usage, Constants, Variables

A script that takes arguments defines `usage`, printing its documentation from a heredoc in the body:

```sh
function usage() {
  cat <<EOF
Description:
    Description of this script.

Usage:
    $0 [OPTIONS] <FILE>

Options:
    --help, -h: print this
EOF
}
```

Requested help (`--help`/`-h`): `usage`, then `exit 0`. Missing or invalid arguments: `usage >&2`, then
`exit 1`.

Declare constants with `readonly` and SCREAMING_SNAKE_CASE names. Default variables that may be empty
or undefined, and fail fast for required ones:

```sh
readonly INPUT_DIR="$SCRIPT_DIR/../data/input"
readonly MAX_RETRY=3
readonly OUTPUT="${1:-output.txt}"   # default value
readonly NAME="${NAME:?NAME is required}"  # error if unset/empty
```

- Define variables just before first use (minimize lifetime).
- Variables and functions use `snake_case`. Declare function locals with `local` and a leading `_`:

```sh
function build_output() {
  local _src="$1"
  local _dst="$2"
  cp "$_src" "$_dst"
}
```

## Formatting and References

Indent with 2 spaces (`.editorconfig` at the project root; `shfmt` reads it automatically). Check with
`shfmt -d <file>`. Shell scripts are tested with bats; the tools are bats, shellcheck, and shfmt.

Read only the reference relevant to the task:

- New script and a complete skeleton is useful: [script_template.md](references/script_template.md)
- bats tests — layout, fixtures, assertions, commands: [bats_testing.md](references/bats_testing.md)
