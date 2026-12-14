# Error Handling

- Wrap with the operation and subject: `fmt.Errorf("read config %s: %w", path, err)`.
- Define a sentinel error (`ErrNotFound`) or a custom error type only when callers branch on
    it, via `errors.Is`/`errors.As`.
- Handle an error at one level, usually the outermost; do not log and return the same error.
- Comment why an error is safe to drop.
- Use `panic` only for programmer errors and initialization failures, never for expected
    failures.
