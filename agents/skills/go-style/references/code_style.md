# Go Code Conventions

- Short, single-word package names; let name length match scope (`i` in a short loop, a
    descriptive name for a package-level identifier).
- Comments explain why, not what. Architectural choices, dependency decisions, and
    external-tool boundary rules belong in ADRs.
- Human diagnostics on stderr, machine-readable command output on stdout. Libraries must not
    configure the global logger.
