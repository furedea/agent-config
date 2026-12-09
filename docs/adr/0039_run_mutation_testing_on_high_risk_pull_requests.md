# Run mutation testing on pull requests that change high-risk code

## Context and Problem Statement

`tsdd` and the language style skills described mutation testing, but no tool was installed anywhere: none was on
`PATH`, and neither this repository nor the project templates had a dependency or a configuration for one. The only
recorded run is furedea/agent-platform#10 (5 of 97 mutants missed); the lane of furedea/agent-platform#9 could not
install `cargo-mutants` in its sandbox and skipped it. Agents write both the tests and the code, so a fault the tests
do not observe can pass every check. Issue #331 asks how mutation testing actually runs, and which tools back the
property-based tests the skills now ask for.

## Considered Options

- Install the tools up front, and run them for each pull request that changes high-risk code, recording the result
    in a required `## Mutation 結果` section; never in the per-push CI gate
- Run mutation testing in every CI run
- Keep installing a tool only when a change needs it
- `@mizchi/mutator` for TypeScript instead of StrykerJS
- For the Python tests here: restructure the hooks into a package that tests import by its path, instead of loading
    modules under their path names while mutmut runs

## Decision Outcome

Chosen option: "Install the tools up front, and run them for each pull request that changes high-risk code", because a run
costs minutes to hours (here, the statistics pass alone runs the whole suite in one process, about 15 minutes), which
the per-push gate cannot absorb, while a tool that is already installed removes the reason runs were skipped.

- Tools: `mutmut` (Python), `cargo-mutants` (Rust), StrykerJS (TypeScript), `gremlins` (Go, pinned in `go.mod` because
    nixpkgs does not package it). Property-based tools: Hypothesis, `proptest`, fast-check through `@fast-check/vitest`,
    and `rapid`, each the maintained option with automatic shrinking for its language.
- High-risk code is safety and permission decisions, parsers of untrusted input, and policy evaluation; `tsdd` names
    the section and what it records.
- mutmut switches a mutant on only in a module named after its file's path, while the hooks import siblings by bare
    name. While mutmut runs, `tests/mutation_names.py` loads agent source modules under their path names and registers
    them under the names they are imported by; outside mutmut, imports are unchanged.

### Consequences

- Good, because a surviving mutant on a high-risk change is either killed by a new test or recorded as equivalent in
    the pull request, where review sees it.
- Good, because the hooks keep their standalone import layout, which the rendered harness depends on.
- Bad, because the section depends on the author running the tool, and nothing here checks that it exists; #331 tracks
    a review check for it and a weekly run across each repository.
- Bad, because hooks that tests run as subprocesses import without the shim, so mutmut cannot see what only those
    tests exercise; such mutants show as "no tests".
- Bad, because the Claude Code sandbox on macOS denies `os.sysconf("SC_SEM_NSEMS_MAX")`, which mutmut's process pool
    reads, so mutmut runs need CI or a shell outside that sandbox.

## More Information

Dropped for these reasons:

- Every CI run: the cost lands on every push, while the gain is concentrated in the few changes to high-risk code.
- Installing on demand: that is what left the tools unused, and a lane sandbox may not be able to install them.
- `testing/quick` for Go: the standard library froze it, and it does not shrink a failing input. `quickcheck` for
    Rust: it shrinks by type rather than by the strategy that generated the value, so a constrained input can shrink
    out of its domain.
- `@mizchi/mutator`: it requires Vitest 5 and Node 24 or later; revisit it if StrykerJS falls short.
- Restructuring the hooks into a package: the hooks run as standalone scripts that put their own directory on
    `sys.path`, and changing every import to serve one test tool costs more than a test-only shim.
