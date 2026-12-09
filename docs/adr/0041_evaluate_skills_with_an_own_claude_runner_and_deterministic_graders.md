# Evaluate skills with an own `claude -p` runner and deterministic graders

## Context and Problem Statement

Issue #336 improves skills in the order "raise accuracy first, then shorten while keeping it". That needs, per
skill, an eval set whose verdict is deterministic (no model grading), split into train, val, and test, and the
efficiency of each run: turns, input and output tokens, and wall time. The first skill is `tsdd`, whose behavior
shows only in what an agent does to a repository: whether a failing test came before the production change, and
whether the tests it wrote catch a wrong implementation. agent-config skills are rendered by agent-harness into
`~/.claude/skills`; they are not shipped as a Claude Code plugin.

## Considered Options

- An own runner: `claude -p --output-format stream-json` in a throwaway fixture repository per run, a PostToolUse
    hook that records the workspace after each tool call, and graders that run pytest on the final workspace
- `claude plugin eval` (Claude Code 2.1.337)
- skill-creator's evals
- jev-lint's `eval`

## Decision Outcome

Chosen option: "An own runner", because it is the only option that can grade the final repository by running
tests on it and that reports turns and tokens per run.

- `claude plugin eval` has no custom-code graders: its graders are regex, `tool_used`, `tool_order`, `file_exists`
    (files created during the run only), and model-judged `llm` and `baseline`. None can run the acceptance tests,
    swap in the original or a wrong implementation, or compare file states between tool calls. Its result reports
    cost and duration per suite, not turns or tokens per run; it starts each run in an empty workspace filled only by
    an opt-in scaffold script; and it loads a plugin, not a rendered skills directory
    (<https://code.claude.com/docs/en/plugin-evals>).
- skill-creator runs test prompts through subagents and grades them with a grader agent and a human review page;
    its scripted `run_eval.py` measures only whether a skill description triggers.
- jev-lint's `eval` scores lint-rule fixtures against a recorded baseline with a model; it does not run agent
    sessions.

### Consequences

- Good, because every criterion is a mechanical check of the transcript, the recorded file states, or pytest exit
    statuses, so a verdict is reproducible from the files a run keeps.
- Good, because the runner states the child's isolation in one place: `--setting-sources project`,
    `--strict-mcp-config`, `--no-session-persistence`, only the skill under test in the workspace, no Git remote,
    no GitHub token, gateway socket, SSH agent, or `gh` configuration, and Git without SSH.
- Bad, because the runner depends on Claude Code details that may change: the stream-json event shapes, the
    `PostToolUseFailure` hook event, and the flags above.
- Bad, because the child runs with `bypassPermissions` and is confined only by the environment the runner is started
    in; run it inside a sandbox or a disposable machine.
- Bad, because the child can read the hidden acceptance tests and the reference solutions as the same user; a run
    that names or lists their paths fails `task_files_untouched`, but nothing stops the read itself.
- Bad, because the global instructions reach the child through `--append-system-prompt` rather than as user memory,
    and the skills that `tsdd` links to are absent, so a run differs from a day-to-day session in those two ways.

## More Information

How to run the eval and what each criterion checks: [evals/README.md](../../evals/README.md).
