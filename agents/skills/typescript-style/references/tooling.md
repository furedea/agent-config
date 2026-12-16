# TypeScript Project Tooling

## Package Management

- Use pnpm only — no npm or yarn, no competing lock file, and no manual edits to
    `pnpm-lock.yaml`.
- Install with `pnpm install --frozen-lockfile`; add with `pnpm add <package>`
    (`pnpm add -D <package>` for development). Never use `@latest`-style shortcuts in
    documentation or committed commands.
- Add a dependency only when it removes real boundary complexity or prevents error-prone
    code — not merely because it is common.

## Tool Set

- Formatting is oxfmt, linting is oxlint, and type checking is
    `oxlint --type-aware --type-check`; do not add ESLint, Prettier, or another type checker.
- Keep the strict `tsconfig.json` options (`strict`, `noUncheckedIndexedAccess`,
    `exactOptionalPropertyTypes`, `verbatimModuleSyntax`) on; never loosen them to make code
    compile — fix the code instead.

## Directory Structure

- Production code in `src/`; unit tests colocated with the module as `*.test.ts`; end-to-end
    tests in `tests/`.
- Enforce layer boundaries with `no-restricted-imports` instead of review alone — e.g. a pure
    calculation layer such as `src/engine/` imports no copy, data, or UI modules.

## Quality Gates

Follow `verification`'s Automatic Verification policy (execution needs, reuse of successful hook
evidence) and confirm the relevant results before finishing. Run verification through the
`package.json` scripts, not the underlying binaries:

```bash
pnpm run format:check
pnpm run lint
pnpm run typecheck
pnpm run test
pnpm run knip
pnpm run check
```

`check` runs the others in sequence; use the project's stricter gate when defined.
