# Run PreToolUse hooks in one process that stops at the first denial

## Context and Problem Statement

Every tool call started each PreToolUse hook as its own Python process: five for a Claude `Bash` call, up to ten for
Antigravity. Each process paid the interpreter start and the policy imports again, and the shfmt and grep results that
PR #315 keeps per process could not be shared between the command guards. The provider combined the answers: any denial
blocked, and a hook that crashed or timed out did not block in Claude Code. Issue #317 asks for one process per tool
call without changing what the guards decide.

## Considered Options

- One dispatcher per provider that runs the declared hooks in its own process
- Keep the matchers in each provider's hook settings and join only the hooks of one matcher group into one command
- Rewrite the guards as one Python API that the dispatcher calls instead of their entry points

## Decision Outcome

Chosen option: "One dispatcher per provider that runs the declared hooks in its own process", because only a dispatcher
that sees every hook can run the verification step and the guards together, and running each hook's own entry point
keeps its output contract byte for byte.

- `agents/hooks/rules/pre_tool_use.json` declares, per native provider (Claude, Codex, Devin, Antigravity), the hook
    groups and matchers that `agents/hooks.json` used to list; the provider settings start only
    `pre_tool_use.py <provider>`. Hermes, Pi, and dsh already start one `hook_adapter.py dispatch` per event, so their
    manifests keep the groups and only the PreToolUse event runs in process.
- `lib/hook_chain.py` runs each hook of this harness (a script starting with its `python3 -IB` shebang) with `runpy`
    as `__main__`, with its own argv and stdin, and puts back the working directory, argv, and import path after it.
    Any other command, a custom Python hook included, still runs as a process, so its interpreter and imports stay
    its own.
- The answer is the first denial (exit status 2, or a JSON `deny` or `block`), else the first review (JSON `ask` or
    `force_ask`) beside the other hooks' notices, else the merged notices. A hook that raises, exits with another
    status, cannot start, or runs past its timeout denies.
- Joining only one matcher group was rejected because the verification step has no matcher; it would stay a second
    process, or run twice, since Codex's regex matchers cannot express "every other tool".
- One Python API was rejected because the entry points differ in how they read input and report answers per provider,
    and reproducing that in a new API is the drift this change must not cause.

### Consequences

- Good, because a Claude `Bash` call starts one interpreter instead of five, and the command guards share shfmt and grep
    results.
- Good, because a crashing guard now blocks the call instead of letting it through.
- Bad, because the hooks after a denial no longer run, so they no longer record their own audit rows for that call.
- Bad, because Claude Code shows only the first denial's reason where it used to show every blocking hook's, and Codex
    shows one status message instead of one per hook.
- Bad, because a slow hook delays the ones after it: each keeps its declared timeout, but all of them share a
    50-second budget inside the provider's 60, and a hook past either limit denies the call.

## More Information

The equivalence tests are `tests/hooks/test_pre_tool_use.py` and `tests/test_pre_tool_use_declaration.py`.
