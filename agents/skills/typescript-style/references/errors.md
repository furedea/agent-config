# Error Handling

- Return expected failures as values, with `error` a union of tagged variants when callers
    branch on the failure category. Use the project's `Result` type or equivalent, defined
    once and reused:

```ts
type Result<T, E> =
  | { readonly ok: true; readonly value: T }
  | { readonly ok: false; readonly error: E };
```

- `throw` only for programmer errors and unrecoverable states, not for validation or lookups
    that can legitimately fail.
- Add context when rethrowing or converting: `new Error(message, { cause })`, with the message
    naming the operation and subject.
- A `catch` that only comments or logs still swallows the error; handle, convert, or rethrow.
- Await or explicitly handle every promise; do not disable the oxlint type-aware rules that
    catch violations (`no-floating-promises`, `no-misused-promises`, `await-thenable`).
