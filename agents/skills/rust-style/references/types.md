# Types and Ownership

## Module Item Order

- Put module-level constants that configure the following code before the types they
    configure, and `type` aliases and enums before structs that use them.
- Put public structs, enums, and traits before their implementations; keep related types and
    their `impl` blocks close together.

## Structs

- Derive `Debug` for most domain structs. Derive `Clone`, `PartialEq`, `Eq`, `Ord`, or `Hash`
    only when the type actually needs that capability.
- Keep fields private when the type has invariants; use constructors for validation or
    normalization (a value object: private inner field, a fallible `parse(...)` constructor
    returning `Result<Self, E>`, and an `as_*` accessor). Use tuple structs for narrow newtypes
    and named-field structs when field names improve clarity.
- Avoid boolean constructor arguments; prefer an enum or options struct.

## Enums

- Use enums for fixed states, providers, modes, and policy decisions. Convert user input
    strings into enums at the boundary; do not pass raw string modes through the codebase.
- Implement `Display` when the enum has a stable user-facing representation, and `FromStr`
    or `TryFrom<&str>` when parsing user input. Prefer exhaustive `match` for domain control
    flow.

## Functions and Methods

- Prefer borrowing in parameters: `&str`, `&Path`, `&[T]`. Return owned values when the
    function creates or transforms ownership. Use associated functions for pure construction.
- Keep I/O in module-level functions or dedicated service structs, not inside Value Object
    constructors.
- Avoid `async` unless the project has real concurrency or nonblocking I/O requirements.

## Getter and Conversion Naming

- Borrowed views use `as_*`: `as_str`, `as_path`, `as_slice`. Consuming conversions use
    `into_*`: `into_inner`, `into_path_buf`. Cheap copies can use the value name directly:
    `len`, `status`, `provider`.
- Avoid Java-style `get_*` unless following an existing local convention. Boolean queries use
    `is_*`, `has_*`, `can_*`, or `should_*`. Fallible parsing uses `parse`, `try_from`, or
    `from_str`.

## Ownership and Borrowing

- Accept `impl AsRef<Path>` only at outer convenience boundaries; inside the codebase, pass
    `&Path`. Accept `impl Into<String>` for constructors that store owned strings.
- Do not clone to satisfy the borrow checker until the ownership model is understood. Use
    `Cow` only when profiling or API shape shows it is worthwhile.

## Collections

- `Vec<T>` for ordered sequences. `BTreeMap` or sorted vectors when serialized or printed
    output must be in a deterministic order (`clippy::iter_over_hash_type` covers only
    iteration); `HashMap` when order is irrelevant and lookup dominates.
- Do not expose mutable collections directly from domain types.

## Strings and Formatting

- `&str` for borrowed string input, `String` for owned storage. Use `format!` when
    constructing a new owned string from values; prefer `to_owned()` or `String::from` when
    converting a string literal to `String`; avoid unnecessary `to_string()` in hot or repeated
    code.

## Numeric Conversions

- Use `usize` for indexing and collection lengths. Use `TryFrom` or `try_into` when a
    conversion can fail. Use newtypes when a number has a domain unit or invariant, and make
    lossy conversions explicit in the function or variable name.
