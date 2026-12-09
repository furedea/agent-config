# ADR-0005: Bound external agent audit logs

In the context of native Claude Code and Codex hook observations, facing repository-local logs
that could retain prompts, commands, patches, URLs, and unbounded history, we decided for
provider- and worktree-scoped metadata-only JSONL logs in the user's state directory with
retention, per-file, and total-size limits, and against copying event bodies into audit records or
letting observability failures affect enforcement, to keep audit data useful without making the
repository a transcript store, accepting that existing repository logs require an explicit manual
migration decision if they ever need to be retained elsewhere. The log covers only guard refusals, approval
denials, and the durations of this repository's own hooks (ADR-0040); per-call and compaction records live in atuin
threads and Claude Code's transcript (ADR-0029).

Related: [dotfiles ADR-0032](https://github.com/furedea/dotfiles/blob/dbda061838d568c569635bbdfeee5b6ef33940d1/docs/adr/0032_bound_external_agent_audit_logs.md), [ADR-0029](0029_leave_session_content_to_atuin_and_keep_only_guard_and_approval_records.md), [ADR-0040](0040_budget_each_feedback_layer_and_report_runs_over_budget.md).
