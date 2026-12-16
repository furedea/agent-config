# Go Project Tooling

## Dependencies

- Add dependencies with `go get <module>`; keep `go.mod` and `go.sum` consistent with
    `go mod tidy`. Do not edit `go.sum` manually.
- Pin development tools with `go get -tool <module>` and run them as `go tool <name>`. Do not
    use `go install <module>@latest` or other `@latest`-style shortcuts in documentation or
    committed commands.
- Assume `GOTOOLCHAIN=local`: the toolchain comes from the project environment; Go must not
    download another one.
- Do not add a dependency only because it is common; add it when it removes real boundary
    complexity or prevents error-prone code.

## Directory structure

- Start with `main.go` at the module root; move to `cmd/<name>/main.go` when the module has
    several commands.
- Put non-public packages under `internal/`. `pkg/` is allowed when it helps, e.g. in a
    polyglot monorepo.
- Keep `main` thin: parse flags, wire dependencies, and call library code.

## Quality gates

Confirm the relevant verification results before finishing Go changes, per `verification`'s Automatic
Verification policy (reuse successful hook evidence). Defaults below; use the project's
stricter gate when defined:

```bash
golangci-lint fmt --diff
golangci-lint run
go test -race ./...
govulncheck ./...
```

- Do not loosen linter configuration to make code pass; fix the code.
