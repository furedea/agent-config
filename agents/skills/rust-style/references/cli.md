# CLI Code

- Parse into typed structs and enums (for example clap `Parser`/`Subcommand`). Keep parsing
    separate from execution, with no filesystem or network work while parsing.
- Human-readable results go to stdout; progress, warnings, and diagnostics go to stderr.
    Never mix machine-readable output with human logs.
- Keep exit codes coarse, but meaningful enough for CI.
