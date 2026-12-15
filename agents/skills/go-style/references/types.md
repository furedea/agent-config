# Types

## Structs

- Keep fields unexported when the type has invariants; construct with
    `NewX(...) (X, error)` that validates once.
- Prefer a useful zero value when no invariant requires construction.
- Replace a boolean flag parameter with typed constants.

## Enums

- Give an `iota` enum type a `String()` method, falling back to
    `fmt.Sprintf("State(%d)", int(s))` for unknown values.

## Sum types

- Model data-carrying variants as an interface with an unexported marker method implemented by
    every variant, annotated `//sumtype:decl`; `gochecksumtype` checks type switches for
    exhaustiveness.

## Interfaces

- Keep interfaces small; define them in the consuming package, not next to the implementation,
    and accept them as parameters.
- Do not introduce an interface until a second implementation or a test fake needs it.
