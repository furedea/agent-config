# Error Handling

- Use `anyhow::Result` at application and CLI orchestration boundaries where errors are
    reported to humans and callers do not branch on error categories. Use concrete error types
    when callers or tests need to distinguish failure categories; `thiserror` is appropriate for
    deriving them — do not introduce it just to wrap every possible failure.
- Add context at I/O, external command, parse, and config boundaries: a low-level error such
    as "No such file or directory" must include the operation and path. Propagate with `?`.

## Panic Policy

- Use `Result` for expected failures. Reserve `panic!` for logic bugs and impossible states.
- Do not use `unwrap` or `expect` in production code except for impossible states justified
    by a nearby invariant.
- Avoid direct indexing when missing data is a normal possibility; use `get()` or explicit
    validation.
- Public APIs that can panic must document `# Panics`, including a panic that comes from a
    helper they call.
- Do not leave `todo!`, `unimplemented!`, or debugging `panic!` calls in production code.
    Use `unreachable!` only when the type system or previous validation makes the branch
    impossible.
