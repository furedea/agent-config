# Python Project Tooling

## Package Management

- Use only `uv` for package management.
- Install dependencies using `uv sync`.
- Run verification tools using `uv run --frozen {tool}` so checks never rewrite `uv.lock`.
- Baseline tooling dependencies belong in template-defined dependency groups, not ad hoc commands.
- Add project dependencies with `uv add {package}`, tool dependencies with
    `uv add --group <group> {package}`; upgrade pinned packages with
    `uv lock --upgrade-package {package}`. Prohibited: `@latest`.

## Directory Structure

- Production code, including entry points, in `./src`; test code in `./tests`.
- Prefer flat module placement like `src/main.py` for an application or internal project.
    `src/<package_name>/` only for a distributable package or library with a real package namespace — do
    not keep a template-generated `src/<package_name>/` unless the project needs package semantics.

## Static Type Checking

- Use `ty` for static type checking.
- `ty` should already be provided by the project's `typecheck` dependency group.
- Run type checks using `uv run --frozen ty check`.
- Check specific paths using `uv run --frozen ty check src tests`.
- Use `uv run --frozen ty server` only for editor or language-server integration.
- Do not introduce another type checker unless the existing project is already standardized on it.
