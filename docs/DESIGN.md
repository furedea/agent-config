# Design

<p align="center">
  <a href="DESIGN.md"><img alt="English" src="https://img.shields.io/badge/lang-English-0969da"></a>
  <a href="DESIGN_ja.md"><img alt="日本語" src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-8c959f"></a>
</p>

How work flows from a request to a merged pull request, which session owns each step, which skill
the agent follows there, and how the hooks verify and police the work. Decisions and their reasons
live in [`docs/adr/`](adr/).

## Development Cycle

The cycle is the same wherever the session is opened.

```mermaid
flowchart LR
  P[Parent: Issue and plan] --> A{User approves}
  A --> L[Parent: open lanes]
  L --> I[Lane: implements]
  I --> V[Lane: verify, commit, PR]
  V --> RV[GitHub: claude-review and codex-review]
  RV -->|findings, lane fixes and pushes| RV
  RV --> R[Lane: LANE-READY]
  R --> W[Parent: check and report]
  W --> M[User merges]
  M --> C[Parent: clean up]
```

| Step                  | Owner         | Starts                                                                                                                                                                                                                                                                                                                                                                                                      | Skills                                                       |
| --------------------- | ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| 1. Issue and plan     | Parent        | —                                                                                                                                                                                                                                                                                                                                                                                                           | `development-cycle`                                          |
| 2. Approve            | User          | —                                                                                                                                                                                                                                                                                                                                                                                                           | —                                                            |
| 3. Open lanes         | Parent        | after `orchestrator_capabilities` confirms the default worker (`codex` on `gpt-6.3-astra` with `reasoningEffort` `xhigh`), per lane a T3 Code thread launched with `t3_thread_launch` on that worker in its own worktree, or a `delegate_task` child for a same or multi-repo project, with a self-contained brief; when T3 Code delegation is unavailable, start no lane and report the reason to the user | `development-cycle` (branches), `delegation`                 |
| 4. Implement          | Lane          | implements (tests first, no commits)                                                                                                                                                                                                                                                                                                                                                                        | `verification`, the language style skills, `domain-modeling` |
| 5. Verify and deliver | Lane          | —                                                                                                                                                                                                                                                                                                                                                                                                           | `development-cycle` (commits, delivery)                      |
| 6. Review and fix     | Lane          | the GitHub `claude-review` and `codex-review` checks; the lane fixes every finding                                                                                                                                                                                                                                                                                                                          | `development-cycle` (delivery), `delegation`                 |
| 7. Report             | Lane → Parent | the lane ends with `LANE-READY`; the parent waits with `task_status` or `t3_thread_wait` until the run ends and reads the reply, messaging a child task with `t3_thread_send`; a lane waiting for an approval or an answer is answered by the user in T3                                                                                                                                                    | `delegation`                                                 |
| 8. Check and report   | Parent        | —                                                                                                                                                                                                                                                                                                                                                                                                           | —                                                            |
| 9. Merge              | User          | —                                                                                                                                                                                                                                                                                                                                                                                                           | —                                                            |
| 10. Clean up          | Parent        | after the user merges: run `cleanup_worktrees.py` by its absolute path with the home directory expanded, as shown in the rendered `excludedCommands` entry; never remove lane worktrees by hand                                                                                                                                                                                                             | `development-cycle` (branches)                               |

| Who                   | Does                                                                             | Never does                                     |
| --------------------- | -------------------------------------------------------------------------------- | ---------------------------------------------- |
| User                  | approves plans and workflow pushes, merges PRs, deletes or archives repositories | —                                              |
| Parent session (Opus) | Issues, plans, lanes, final check, cleanup                                       | edits files, merges                            |
| Lane (codex worker)   | implements, verifies, commits, opens PRs, fixes review findings                  | merges, types into the parent's thread or pane |

The lane reports by ending its last message with `LANE-READY`, and the parent reads it. The lane
never types into the parent's thread or pane, because the parent cannot tell that text from the user's.

Caution: the sandbox limits where an agent writes, not what you later run outside it, so run agent
changes only after they are reviewed and merged.

Caution: do not open a session in the home directory, because the sandbox lets a session write
everywhere under its working directory.

### Constraints

- The parent cannot write another repository's `.git`; lanes fetch, commit, and push there.
- No session writes any repository's `.git/hooks` or `.git/config`, so lanes push without `-u`.
- Every GitHub write goes through `gh-gw`; the agent's `gh` token reads public repositories only.
- Every lane runs on the configured default worker (`codex` on `gpt-6.3-astra` with `reasoningEffort` `xhigh`); another approved worker only when the user explicitly asks for it, because `guard_delegation.py` admits only the approved worker, model, and effort combinations.
- Confirm delegation availability with `orchestrator_capabilities`, then delegate through T3's guarded MCP tools (`delegate_task`, `t3_thread_launch`, child-only `t3_thread_send`) and wait with `task_status` or `t3_thread_wait`; run each Codex plugin call as one command: no `cd`, pipe, redirect, or `$`.
- The lane updates dependencies and computes Nix hashes; a lane whose sandbox cannot reach the network or the Nix daemon reports that check as not run instead of claiming it.
- The Gateway asks the owner to confirm workflow pushes and Issue dispatch inline.
- Dependencies younger than seven days are not installed (pnpm `minimumReleaseAge`, uv `exclude-newer`).

## Verification

Native provider lifecycle hooks register the session's worktree and verify changes automatically;
see [ADR-0003](adr/0003_register_verification_in_native_hooks.md).

- State lives under
    `${XDG_STATE_HOME:-~/.local/state}/agent-harness/verification/<worktree>/<session>/`.
    `results.json` there identifies the provider session and its latest check results.
- To verify a recorded session again, run
    `~/.claude/hooks/verification_session.py verify <session-directory>` yourself, outside the agent sandbox:
    the agent cannot write the record. Add `--force` to rerun
    checks whose receipts are still valid. `status <session-directory>` prints the record and is read-only.
- **Hook-owned state.** The receipts, the session baseline, the trusted-owner cache, the audit log, the
    model-rule verdict cache, and the test runs the test-first guard remembers decide what Stop reruns, what is
    trusted, and what may be edited, so only the hooks, which run outside
    the sandbox, write `verification/`, `model-rules/`, `trusted-owners/`, `audit/`, and `test-first/` under
    `agent-harness/`. The Claude sandbox keeps `~/.local/state/agent-harness` writable (the editor log lives there, and `prek/`,
    the `PREK_HOME` that agent sessions set so that git hooks run inside the sandbox without letting agents
    write the `~/.cache/prek` the user's own commits use),
    and `agents/claude/settings.json` lists those five directories in `denyWrite`, which agent-harness keeps when it
    renders the settings ([agent-harness#213](https://github.com/furedea/agent-harness/issues/213)).
    `secret_path_policy.json` also refuses file-tool edits that name the directories, but lets commands and read
    tools read them, because the agent reads the failure logs. Tools that run outside the sandbox
    (`excludedCommands`) are not contained by the sandbox rule. An unreadable or malformed record is never
    reused: Stop reports `Verification unresolved`.
- Ended or inactive records expire after seven days. Failure logs are capped at 1 MiB each and
    100 MiB in total.
- Each check may run for 300 seconds. `RUN_RELATED_TESTS_TIMEOUT_SECONDS` overrides that budget
    when it is set explicitly.
- **Pure and stateful pytest tests.** A pytest test without the `stateful` marker is pure. A change that has
    no narrower Python scope (a `pyproject.toml`, `uv.lock`, or `conftest.py` change, or a source no test name
    matches) runs every pure test (`-m "not stateful"`) and the stateful tests of the test files the change selects
    (`-m stateful <files>`), each joined with `and` to the last `-m` of the project's pytest `addopts` and `PYTEST_ADDOPTS`, since pytest keeps
    only the last `-m`; a change that selects test files and nothing broader runs those files whole. CI runs
    everything. A project without the marker has only pure tests, so it runs its full suite as before, and a run
    whose marker expression deselects every test is skipped, not failed. This repository holds its own tests to the
    pure contract at run time; see [ADR-0042](adr/0042_hold_unmarked_tests_to_a_pure_contract_at_run_time.md).
- **Durations.** The PostToolUse lint hook and each Stop pass that runs a check append one row to the audit log,
    `${XDG_STATE_HOME:-~/.local/state}/agent-harness/audit/<worktree>/<provider>/<session>-<YYYYMMDD>[.<n>].jsonl`,
    against the budgets of [ADR-0040](adr/0040_budget_each_feedback_layer_and_report_runs_over_budget.md). A reader
    selects rows with `"event": "Timed"` and reads `layer` (`post_tool_use` or `stop`), `seconds`, `budget_seconds`,
    `status` (`within_budget` or `over_budget`), `provider`, and `ts` (UTC); it ignores other events and unknown
    fields. Rows expire with the audit log after seven days. A run over budget is reported only, never refused.
- A check's tool is looked up on the agent's `PATH` first. When it is absent and the project's
    `flake.nix` declares a dev shell, the check runs as `nix develop --no-write-lock-file --command ...` (it never writes `flake.lock`) under the same
    timeout and logs. A tool that neither `PATH` nor a dev shell provides is reported as
    `Verification unavailable`; it is not a failure and does not block Stop, but it is not a pass
    and `verify` still exits non-zero. Such a result is retried on every pass instead of reused,
    and a budget spent before the dev shell came up is reported the same way. A project that
    declares a dev shell is expected to enter it, so nix failing before the shell starts (for
    example an evaluation error in a `flake.nix` edited this session) is a failure that blocks
    Stop, with nix's output in the log. That failure is recorded as `dev_shell_failed` and, like
    `missing_tool`, is rerun on every verification instead of reused: a broken `flake.nix` blocks
    every time because nix fails fast, while a transient nix problem clears on the next Stop
    without `verify --force`.

## Model Rules at Stop

After the verification passes, the same Stop hook judges the session's changes with the model rules in
`agents/hooks/lint/model-rules/` (Python, TypeScript, Go and Rust: command/query naming M-05, error messages that name the
operation and subject M-21, known-defect markers with a removal condition M-60, and five rules migrated from
`agents/AGENTS.md`: `function-single-purpose`, `construction-separate-from-execution`,
`no-reaching-through-collaborators`, `no-comment-restating-code`, `no-exposed-mutable-collection`); see
[ADR-0021](adr/0021_enforce_prose_rules_with_each_tools_own_checks_that_report_before_they_block.md). The rules are
advisory and are never promoted to a gate ([ADR-0044](adr/0044_remove_coding_guideline_prose_covered_by_model_rules.md)):
a rule that must block is restated as an ast-grep error rule or a linter check. The one-time Stop block of the Delivery
bullet below stays until #245 decides how findings are shown. Five cutoffs are fitted on the rule's own fixtures (M-05 for Python, TypeScript and Rust, M-21 for
TypeScript, and M-60 for Rust); the others, including the five migrated from `AGENTS.md` (which have no fixtures yet), stay at the 0.5 starting value; the fixtures of the first three separate it with a wide margin. A fit on so
few cases is not a calibration, so cross-language design guidelines live in `agents/skills/verification/references/coding_guidelines.md`, `agents/AGENTS.md` keeps only the three process bullets, and the English artifact rule lives in `development-cycle` ([ADR-0044](adr/0044_remove_coding_guideline_prose_covered_by_model_rules.md)).

- **Delivery.** It follows the verification receipts in `results.json`. Findings on inputs not judged before block
    Stop once, so the agent sees them. The same inputs only notify (`jev-lint: 2 findings · unchanged; not rerun`) and
    never block again. The Stop message is one line, shaped like the test lines:
    `jev-lint: 0 findings · 74 subjects · passed · $0.0004 · 4.3s`. With findings the state reads `advisory`; when the
    cap skipped subjects the count reads `judged/total` (`2000/2400 subjects`); a review that did not run reads
    `jev-lint: skipped · <reason>`. The cost is `spent.usd` of the review JSON, summed over the two reviews. The
    findings (`- rule · file:line`, without the rule's text) and the instruction "Fix each one, or say why it does not
    apply." appear only in the block reason. The receipt also stores the requests, cached count, seconds and cost so
    the timing can be measured later. Nothing blocks when `stop_hook_active` is set; findings kept from blocking that way are recorded as not
    yet shown and block once at the next Stop on the same inputs. The model rules get only the time the Stop hook has
    left after the verification (at most 90 seconds), and do not run when too little remains. Anything that prevents a run (the kill switch, an untrusted
    repository, a missing Keychain item, a missing `op` or `jev-lint`, a timeout, a non-zero exit, unreadable output) is
    a one-line notice and never blocks. Each child runs under `/usr/bin/timeout -s TERM -k 5 <budget>` (the
    system's, by absolute path, with only options the BSD and GNU versions share), so it still ends within its
    budget (at most 60 seconds, plus 5) if Claude Code kills the hook; without `/usr/bin/timeout` only the hook's
    own process-group kill applies (see ADR-0021).
- **ADR rules.** Two advisory rules under `model-rules/markdown/` judge how an ADR is written: `adr-states-why` (the
    chosen option carries a justification, not only a description) and `adr-options-are-real-alternatives` (each
    rejected option is a plausible alternative with a reason). Their subject is the whole document. jev-lint cannot
    restrict a `Text` rule to a path, so the hook does: rule folders named `adr-*` are reviewed apart from the other
    rules, and only with the ADRs under `docs/adr/` that are new or whose body, the text after the front matter,
    differs from the revision the review is based on (`select()` in `model_rules_files.py`); other Markdown and
    front-matter-only edits never reach them. Whether the options were really considered cannot be read from the
    document, so the rules judge the reason and its plausibility. Their cutoffs stay 0.5: the fixtures separate with a wide
    margin (highest clean 0.03 and 0.13, lowest bad 0.91 and 0.94), but ten cases are not a calibration. They run only in
    the Stop hook, never in CI.
- **What is judged.** `jev-lint review` has no single mode for "everything since the session started": with
    `--base <commit>` it judges the commits since that commit (`base...HEAD`), and without it the uncommitted changes
    and the files git does not track yet (limited here to the files the session changed since registration, so
    files that were already dirty and untouched are not sent; the rule fixtures under
    `agents/hooks/lint/model-rules/**/fixtures/**` and every directory below one that holds a `.fixtures` marker,
    such as the formatter fixtures of `furedea/treefmt-config`, hold violations on purpose and are never sent; the
    Stop test selection drops them too, since they belong to no language project). The hook runs both: the first with the commit `HEAD` named at session start
    (recorded in `baseline.json`; an older record has none and only the second runs), the second always. At most 2000
    subjects are judged per Stop, whole files at a time; the rest is reported as skipped. The cap comes from
    measurement: the largest merged PR, #201, plans 988 subjects in 60 requests, and one uncached run of it took 3.41
    seconds (ADR-0021). Subjects already in the verdict cache are not counted, a file whose subjects are all cached is
    always kept, and when no file fits nothing is sent. A repository whose owner `trusted_owners.json` does not trust is never sent to the
    model. `AGENT_MODEL_RULES=off` turns the rules off.
- **Process boundary.** `jev-lint review --json --no-config --fail-on error -R <rules> -c <cache> [--base <commit>]`
    runs under `op run --environment <id> --`, which injects the key; `--no-config` keeps a repository's
    `.jev-lint.yaml` from redirecting the code to another endpoint. The hook passes the child only `HOME`, `USER`,
    `LANG`, `LC_ALL`, `XDG_STATE_HOME`, and `TMPDIR`, the fixed `GIT_LITERAL_PATHSPECS=1` (so git reads every path as
    a file name, never as a pathspec pattern), a `PATH` of the trusted directories below plus `/usr/bin:/bin`,
    and the service-account token to `op`. It never reads, prints, or logs the token or the key, and discards the
    stderr of `op` and `jev-lint`. A planning run (`--dry-run`, no key) counts the subjects first.
- **Which programs run.** `op` receives the token, so neither program is looked up through `PATH`: a project `bin`
    directory or any directory the agent can write to could stand earlier on it and receive the token. Both are
    started by absolute path, found only in `/etc/profiles/per-user/<user>/bin`, `/run/current-system/sw/bin`, and
    `/nix/var/nix/profiles/default/bin`, and only if the real path is inside `/nix/store` (read-only, root-owned) and
    the file is a regular, executable file owned by root that group and others cannot write. Anything else (for
    example a Homebrew `op`) is refused as `<program> is not trusted (<reason>)`, before the Keychain is read.
- **What is sent.** Only regular files whose real path is inside the repository: a symbolic link, or a file reached
    through a directory that now links elsewhere, is withheld, so that a link to `~/.ssh/config` cannot send that
    file. Both reviews name their files explicitly (the commits' files come from `git diff --name-only`). The notice
    counts the withheld files and never names them.
- **Cache.** `${XDG_STATE_HOME:-~/.local/state}/agent-harness/model-rules/verdicts.json`, shared by every repository
    and session and serialized by a lock file beside it. It is trusted input that can silence rules, so the path is in
    `secret_path_policy.json`, which refuses any tool call that names it. That guard sees paths that a tool call or
    command names literally; a command that builds the path at run time, or a program that writes it, is not covered,
    so the Claude sandbox is meant to deny writes to it as well (see Hook-owned state below for its current state).

### Setting up a new machine

The hook needs `jev-lint` and `op` installed through Nix into a system profile (dotfiles installs `jev-lint` from
agent-config; see "Which programs run") and two macOS Keychain items for the current user. Do this once per machine.

1. In 1Password, create a service account with read-only access to the Environment `jev` and its dedicated vault.
    Copy the token (it starts with `ops_`) and the Environment ID. The ID is not a UUID: it is lowercase letters and
    digits.
2. Store both in the login Keychain. Leave the value off the command line so that it prompts and the value stays out
    of the shell history:
    `security add-generic-password -a "$USER" -s agent-model-rules-op-token -w` and
    `security add-generic-password -a "$USER" -s agent-model-rules-op-environment -w`.
3. Check that both exist without printing them:
    `security find-generic-password -a "$USER" -s agent-model-rules-op-token` and the same with
    `-s agent-model-rules-op-environment` (without `-w` they print attributes, not the value).
4. Check that `op` can inject the key without a prompt, printing only whether it is present:
    `OP_SERVICE_ACCOUNT_TOKEN="$(security find-generic-password -a "$USER" -s agent-model-rules-op-token -w)" op run --environment "<id>" -- sh -c 'test -n "$TYPESAFE_API_KEY" && echo present'`.

Without the items, the hook reports `Model rules skipped` at every Stop and does nothing else.

## Hook Decisions

- A tool call starts one PreToolUse process: `pre_tool_use.py <provider>` runs, in order, the verification step and the
    guards that `agents/hooks/rules/pre_tool_use.json` declares for the provider (Hermes, Pi, and dsh keep them in
    their manifests), and answers with the first denial, else the first review. A guard that crashes denies; see
    [ADR-0037](adr/0037_run_pretooluse_hooks_in_one_process_that_stops_at_the_first_denial.md).
- Denials are reserved for deny prefixes, forbidden patterns, dangerous Git operations, secret
    policies, missing verification registration, GitHub writes the agent's read-only `gh` token cannot
    make, which name the `gh-gw` form instead, and Claude's edits of Python production code before a pytest run has
    seen the current tests.
- A Write or Edit of a Python module in a project with tests waits until a pytest run in the same session has seen
    the tests as they are now, so a new test is seen failing before the code and a suite is seen passing before a
    refactoring; production code edited through Bash is not held; see
    [ADR-0043](adr/0043_hold_production_edits_until_a_test_run_has_seen_the_current_tests.md).
- File tools never write a write-protected path, declared once in `agents/hooks/rules/write_protected_paths.json`:
    the harness roots (`~/.claude`, `~/.codex`, and the others) and the gh configuration the host mints for agents
    (`~/.config/agent-harness/gh`). Each provider's settings deny them natively where it has rules,
    `guard_file.py harness` denies them for every provider, and sandboxed commands write only an allowlist that
    excludes them; the gh configuration is also in Claude's `denyWrite` and read-only in Codex's `guarded` profile,
    because the working directory and temporary directories stay writable whatever the allowlist says. The GitHub
    hosts and the sandboxed `gh` are declared in the source; the host mints the token and supplies `GH_CONFIG_DIR`;
    see [ADR-0031](adr/0031_own_the_harness_protection_and_agent_github_policy_in_the_source.md) and
    [ADR-0032](adr/0032_declare_every_write_protected_path_and_trust_a_protected_gh_configuration.md).
- A command inside an approved family whose form the precise rules do not list, a command the
    static inspection cannot decode, or a tool target outside both the worktree and the session temp
    directories is escalated to the provider's permission prompt instead; see
    [ADR-0006](adr/0006_escalate_unrecognized_command_forms_to_the_provider_prompt.md).
- Commands whose effects the sandbox contains, such as script execution, in-place edits, and
    read-only inspection with any argument, run without a prompt. Only effects that escape the
    sandbox or cannot be undone ask; see
    [ADR-0009](adr/0009_review_only_commands_that_reach_past_the_sandbox.md).
- Docker runs outside the sandbox, so only its read-only inspection forms run without a prompt and
    every other form asks; see
    [ADR-0017](adr/0017_ask_for_every_docker_form_the_allowlist_does_not_list.md).
- A `gh` call an allow prefix approves is judged by its effect, not its spelling: the guard turns
    it into the repository, operation, and effect it has, and looks that up in the target x
    operation grants of `agents/hooks/rules/gh_policy.json`. Reads and local checkouts run on any
    repository, and downloads of run artifacts on repositories whose owner `trusted_owners.json`
    lists. The agent's `gh` token reads public repositories only, so every write the table's
    `gateway` section names is denied with the `gh-gw` command that performs it, or left to the user
    where the GitHub Gateway has no such operation; every other write, every call the guard cannot
    classify, and every body that matches `secret_content_patterns.json` asks. A `git push` to a
    github.com remote is denied the same way with its `gh-gw git push` form. Both denials apply only
    where `gh-gw` is on `PATH`; elsewhere a write asks and a push keeps the Git rules; see
    [ADR-0038](adr/0038_deny_github_writes_through_gh_and_name_the_gh_gw_form.md).
- A read beside another command that may write a file or run a program asks, because that command could
    rewrite gh's configuration or the remotes after the hook read them, unless the read names its repository with
    a literal `--repo`, `GH_CONFIG_DIR` lies inside a write-protected path declared for the gh configuration, and
    the provider's sandbox keeps commands out of it (Claude, Codex); see
    [ADR-0032](adr/0032_declare_every_write_protected_path_and_trust_a_protected_gh_configuration.md).
- `gh-gw` is the only path for GitHub writes and private-repository reads.
    It holds no token and sends one typed operation to the GitHub Gateway
    of [agent-platform](https://github.com/furedea/agent-platform), which checks the owner, branch,
    secrets, and budget before it acts. It reaches the Gateway's socket,
    `~/.local/state/agent-platform/run/github-gateway.sock`, which `GITHUB_GATEWAY_SOCKET` names. Every
    provider's sandbox denies reading and writing `~/.local/state/agent-platform/gateway` (the Gateway's
    write token, mirrors, and audit log) and writing `~/.local/state/agent-platform/run`, and both Claude's
    `allowUnixSockets` and Codex's `unix_sockets` list the socket; `secret_path_policy.json` refuses tool calls that name the Gateway's
    state and file-tool edits under `run/`. The Gateway alone holds the write token, with the
    `actions:write` permission `gh-gw run rerun-failed` needs.
- The `furedea-agent` App lacks `workflows` permission. For `.github/workflows/**` changes the Gateway
    verifies the owner during the push and uses a short-lived token. To dispatch work,
    create the Issue without `agent:run`, then add it in a separate label-only edit with inline owner
    confirmation. If verification is unavailable the owner can label the existing Issue on GitHub.
    See [GitHub Gateway](../agents/skills/development-cycle/references/github_gateway.md).
- Pull request approval and low-risk auto-merging run in GitHub Actions rather than on the agent host.
    `.github/workflows/review-gate.yml` reports the required `review-gate / review-gate` check with a
    read-only token and passes either on `@furedea`'s approval of the current head SHA or when the PR
    satisfies the shared static policy (`docs`, `test`, and Renovate updates in `reusable-workflows/config/auto_merge.json`).
    An isolated `on: workflow_run` workflow (`.github/workflows/auto-merge.yml`) rechecks every gate
    without checking out PR code and squash-merges eligible PRs at the inspected SHA using a
    repository-scoped `furedea-auto-merge` App token that has no `workflows` permission.
- Antigravity does not write to GitHub for now and has no `gh-gw`: its terminal sandbox refuses
    every unix-socket `connect` and has no permission kind that grants one, and an MCP front end
    started outside the sandbox would run `git push` and `repo fetch` in repositories the sandbox
    cannot read. Its `gh` keeps public reads with the read-only token, through the sandbox proxy that
    passes only the `read_url` hosts (`api.github.com` and the Actions log host), which Antigravity's
    own `read_url_content` tool can also fetch without a prompt; the `agy` wrapper in
    dotfiles supplies its `GH_CONFIG_DIR`. See the
    [#291 record](https://github.com/furedea/agent-config/issues/291#issuecomment-7512724812).
- `agent-browser` and `agent-desktop` run outside the sandbox, and their listed forms run without
    a prompt. `file:` and `chrome:` URLs, and terminals, System Settings, and credential apps, are
    denied, and forms that reach logged-in sessions or unnamed targets ask; see
    [ADR-0018](adr/0018_allow_browser_and_desktop_automation_except_named_risky_forms.md). Each
    subcommand may use only the options listed for it, and its arguments must resolve, through
    symlinks, inside the worktree or the session's temporary directory, or the call asks, and so
    does every file the browser daemon writes but a bare screenshot; see
    [ADR-0019](adr/0019_resolve_automation_path_arguments_through_symlinks.md).
- The supplementary guards judge only statically determinable shell text and ask for the rest; see
    [ADR-0015](adr/0015_judge_only_statically_determinable_shell_text_in_the_guards.md) and
    [ADR-0016](adr/0016_inspect_shell_syntax_in_the_supplementary_command_guards.md).
- The provider's own `ask` prefixes are kept for commands that widen authority (fetched or
    unpinned code, containers, other people's workspaces, outside hosts) or promote work and cannot be
    undone (merge, release, stash drop, remote changes, signals); an `ask` rule still
    prompts in Claude Code's auto mode. Dependency changes (`uv add`, `uv lock --upgrade`, `pnpm add`,
    `cargo add`, `cargo update`, `go get`, `go mod tidy`, `nix flake update`) keep asking: the guard
    cannot see every setting that lifts the package-age limit or points the change elsewhere.
- `rm` runs unprompted for files inside the worktree and the session's own temporary directories
    (named by `CLAUDE_TMPDIR`, or a `TMPDIR` such as `/tmp/claude-<uid>`; never a shared `/tmp`,
    `/var/tmp`, or macOS's per-user temporary directory). The command guard asks for Git metadata,
    any other path (resolved through links in its parent directories), a path known only at run time, xargs
    operands, recursive forms the deny prefixes do not list, and rm beside any program other than a
    listed shell builtin (`echo`, `test`, `pwd`, ...), since it may change the working directory or
    create a link first. So does an `rm` or wrapper that PATH resolves to anything but a root-owned
    system program, an inherited shell function or `BASH_ENV`, and a worktree on which git and the
    `.git` on disk disagree.
