# Testing with bats

Test shell scripts with [bats](https://github.com/bats-core/bats-core). Layout, one `test-helper/`
per category (helpers are domain-specific; `test-helper/` is the standard name):

```
tests/<category>/
├── test-helper/
│   └── setup.bash          # shared fixtures and helpers for this category
├── feature_a.bats
└── feature_b.bats
```

Test files use `.bats`; helpers use `.bash`, loaded via `load test-helper/setup`.

## File Structure

Every `.bats` file follows this order:

```bash
#!/usr/bin/env bats
# One-line description of what this file tests.

setup() {
  load test-helper/setup
  SCRIPT="$REPO_ROOT/path/to/script_under_test.sh"
}

@test "descriptive lowercase sentence" {
  run bash "$SCRIPT" --help
  [ "$status" -eq 0 ]
  [[ "$output" == *"Usage:"* ]]
}
```

- `setup()` runs before each `@test`: wire fixtures and paths there, not assertions.
- With no shared helpers, derive `REPO_ROOT` inline in `setup()`:
    `REPO_ROOT="$(cd "$BATS_TEST_DIRNAME/../.." && pwd)"`.

## Lifecycle

Use the narrowest scope that fits:

- `setup` / `teardown` (in the `.bats` file): per `@test`; the default — cheap wiring such as variable
    assignment and path setup.
- `setup_file` / `teardown_file` (in the `.bats` file): per file — expensive one-time setup shared by
    the file's tests (temp git repos, compiled fixtures), under `$BATS_FILE_TMPDIR`.
- `setup_suite` / `teardown_suite` (in `setup_suite.bash`, auto-discovered at the test root): per run —
    global preconditions such as tool availability and environment validation.

Variables set in `setup_file` must be `export`ed to be visible in `setup` and `@test`, which run in
subshells.

## Test Naming and Organization

- `@test "descriptive lowercase sentence"` — the observable behavior, not the implementation, e.g.
    `@test "allows push to feature branch"`, `@test "blocks --force"`,
    `@test "exits 0 when no file_path in input"`.
- Group related tests with comment banners:

```bash
# ============================================================
# Allowed: normal pushes
# ============================================================
```

- One `.bats` file per script or module under test; allowed/passing cases first, then blocked/failing.
- Each `@test` tests one behavior: split independently changing outcomes, not multiple assertions
    observing the same behavior. Keep bodies short; move complex setup into helpers.

## Assertions

Use raw bats built-ins (`run`, `$status`, `$output`, `${lines[@]}`):

```bash
run bash "$SCRIPT" "$arg"
[ "$status" -eq 0 ]                    # exit status
[[ "$output" == *"expected text"* ]]   # output substring
[ "${lines[0]}" = "first line" ]       # exact line
[ "${#lines[@]}" -eq 3 ]               # line count
! [[ "$output" == *"unexpected"* ]]    # negation
```

Always `run` before checking `$status` or `$output` — without it a non-zero exit aborts the test (bats
runs `@test` blocks under `set -e`). When a command is expected to succeed and only its side effects
matter (a file created, a variable set), omit `run`: `set -e` fails the test on error.

In a loop over multiple items, report which item failed:

```bash
@test "all scripts pass syntax check" {
  for script in "${SCRIPTS[@]}"; do
    bash -n "$script" || { echo "Syntax error in: $script"; return 1; }
  done
}
```

## Helpers (`test-helper/setup.bash`)

Put shared fixtures here. Build JSON with `jq` (proper escaping), never by string concatenation, and
mirror the input format of the code under test:

```bash
REPO_ROOT="$(cd "$BATS_TEST_DIRNAME/../.." && pwd)"
HOOK_DIR="$REPO_ROOT/agents/hooks"

make_input() {
  jq -n --arg cmd "$1" '{"tool_input":{"command":$cmd}}'
}
```

- External command stubs (e.g. `gh`): create an executable script in `$BATS_TEST_TMPDIR/bin/` and
    prepend it to `$PATH`.
- Temp git repos: create once in `setup_file` under `$BATS_FILE_TMPDIR` (`mktemp -d`, `git init`, and
    set `user.email`, `user.name`, `commit.gpgsign false` so the initial commit succeeds).

## Temporary Directories

Use the narrowest auto-cleaned bats directory instead of raw `mktemp`: `$BATS_TEST_TMPDIR` (per
`@test`), `$BATS_FILE_TMPDIR` (per `.bats` file), `$BATS_SUITE_TMPDIR` (per `bats` invocation).

## Making Scripts Testable

Guard the entry point so tests can `source` the script and call functions without running `main`:

```bash
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  main "$@"
fi
```

## Running Tests

```bash
bats tests/                        # all tests
bats tests/zsh/                    # one category
bats tests/zsh/cache.bats          # one file
bats --filter "blocks" tests/      # only tests matching pattern
bats --negative-filter "slow" tests/  # exclude tests matching pattern
```
