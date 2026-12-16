# Go Testing

`verification` decides when to add or reuse tests, which behavior to cover, and the verification level;
the conventions below govern Go test tooling and structure.

- Use the standard `testing` package with testify (`assert.Equal`).
- Run tests with `go test -race -cover ./...`.
- Use table-driven tests with `t.Run`; call `t.Parallel()` when cases share no state.
- Never touch the real home directory in tests.
- Keep golden files under `testdata/`, and use them only when exact output is part of the
    behavior.
- Go's `testing` package has no strict expected-failure marker; do not use a stacked PR to
    record a reproduced defect.

## Property-based testing

- Use `rapid` (`pgregory.net/rapid`, in the template's `go.mod`) when `verification` calls for a
    property: `rapid.Check(t, func(t *rapid.T) { ... })`, drawing each input from a generator
    covering only the input domain the requirement covers.
- rapid shrinks a failing case automatically; add the reported case as a table-driven example
    when it found a defect.

## Mutation testing

`gremlins` — Go has no de facto mutation tool; it is not in nixpkgs, so templates pin it as a
`tool` directive in `go.mod`. In a project created before that, add it with
`go get -tool github.com/go-gremlins/gremlins/cmd/gremlins`. It is pre-1.0, so confirm flags
with `go tool gremlins unleash --help`.

- Scope a run to the code a branch changed: `go tool gremlins unleash --diff origin/main`
- Scope a run to a package: `go tool gremlins unleash ./internal/foo`
- `--dry-run` lists mutants without running tests; `--output <file>` writes a JSON report.
    Keep any report file out of version control.
- Treat `LIVED` mutants as survivors; `NOT COVERED` means no test reaches the code.

## Test structure

- **Black-box test**: `package foo_test` for public API. **White-box test**: `package foo`
    only when internals are needed.
- **Helper function**: keep helpers local unless several test files share them.
- **Fake implementation**: an explicit type implementing the consumer's small interface.
