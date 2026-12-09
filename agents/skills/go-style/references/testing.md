# Go Testing

Use `tsdd` to decide when to add or reuse tests, which behavior to cover, and the appropriate
verification level. The conventions below govern Go test tooling and structure.

- Use the standard `testing` package with testify.
- Run tests with `go test -race -cover ./...`.
- Use table-driven tests with `t.Run`; call `t.Parallel()` when cases share no state.
- Never touch the real home directory in tests.
- Keep golden files under `testdata/`, and use them only when exact output is part of the behavior.
- Go's `testing` package has no strict expected-failure marker; do not use a stacked PR to record
    a reproduced defect.

## Property-Based Testing

Use `rapid` (`pgregory.net/rapid`) when `tsdd` calls for a property; it belongs in the template's
`go.mod`.

- Write a property with `rapid.Check(t, func(t *rapid.T) { ... })`, drawing each input from a
    generator that covers only the input domain the requirement covers.
- rapid shrinks a failing case automatically; add the reported case as a table-driven example when
    it found a defect.

## Mutation Testing

Go has no de facto mutation testing tool; the templates use `gremlins`. It is not in nixpkgs, so
the template pins it as a `tool` directive in `go.mod`. In a project created before that, add it
with `go get -tool github.com/go-gremlins/gremlins/cmd/gremlins`, then run it. It is pre-1.0, so
flags and configuration can change between minor releases.

- Scope a run to the code a branch changed: `go tool gremlins unleash --diff origin/main`
- Scope a run to a package: `go tool gremlins unleash ./internal/foo`
- Run `go tool gremlins unleash --help` to confirm the flags of the pinned version; `--dry-run`
    lists mutants without running tests and `--output <file>` writes a JSON report.
- Treat `LIVED` mutants as survivors; `NOT COVERED` means no test reaches the code.
- Keep any report file out of version control.

## Test Structure

- **Black-box test**: `package foo_test` for public API.
- **White-box test**: `package foo` only when internals are needed.
- **Helper function**: keep helpers local unless several test files share them.
- **Fake implementation**: an explicit type implementing the consumer's small interface.

```go
func TestNewPort(t *testing.T) {
	t.Parallel()
	tests := []struct {
		name    string
		value   int
		wantErr bool
	}{
		{"valid", 8080, false},
		{"zero", 0, true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Parallel()
			_, err := foo.NewPort(tt.value)
			assert.Equal(t, tt.wantErr, err != nil)
		})
	}
}
```
