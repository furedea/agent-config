# Rust Package Design

## Cargo Features

- Keep feature flags additive: enabling a feature should not remove behavior. Grow default
    features only when the behavior is truly the default user expectation.
- Name optional dependency features clearly after the capability they enable. Test important
    feature combinations explicitly; consider `cargo test --all-features` when features affect
    compiled code paths.
- Do not use features as a runtime configuration substitute.

## Public API Design

- Reserve `pub` for APIs intended to be consumed outside the crate. Use `pub(crate)` for
    items shared across internal modules, including inside private modules when it clarifies
    that the item is not an external API; keep items private when only the current module uses
    them. Keep public APIs smaller than internal APIs.
- Avoid exposing third-party types in public APIs unless that dependency is part of the
    intended API. Use `#[non_exhaustive]` for public enums or structs that may need new
    variants or fields, seal traits that downstream crates should not implement, and treat new
    public trait implementations as semver-relevant changes.

## Macro and Build Script Policy

- Prefer functions, traits, and generics before macros. Add a macro only when it removes
    repetition that ordinary Rust abstractions cannot express clearly; avoid procedural macros
    unless the project has a strong reason for compile-time code generation. Keep test helper
    macros small and obvious.
- Do not add `build.rs` until native linking, environment probing, or code generation is
    actually required. Generated code should have tests or snapshots that make the generated
    output reviewable.
