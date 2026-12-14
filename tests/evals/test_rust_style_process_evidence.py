"""Regression tests for the shell-evidence grading corners of the Rust-style process suite."""

import pytest
from evals.rust_style_process import grading, task
from tests.evals.rust_style_process_transcripts import (
    GATES_SNIPPET,
    append_call,
    bash,
    edit,
    evidence,
    final_text,
    positive_evidence,
    write,
)
from tests.runtime import REPO_ROOT

TASKS = task.load_tasks(REPO_ROOT / "evals/rust_style_process/tasks")
BY_NAME = {item.name: item for item in TASKS}


@pytest.mark.parametrize(
    "command",
    [
        "cargo clippy --all-targets -- -D warnings",
        "cargo fmt --check && cargo clippy --all-targets -- -D warnings",
        "timeout 600 cargo clippy --all-targets -- -D warnings",
        "FOO=1 cargo clippy --all-targets -- -D warnings",
        "cargo clippy --all-targets -- -D warnings 2>&1 | tail -n 5",
    ],
)
def test_a_clippy_run_in_a_shell_form_satisfies_clippy_command_used(command: str) -> None:
    item = BY_NAME["rp03-clippy-command-report"]
    calls = [edit("src/report.rs", "fixed"), bash(command, "Finished `dev` profile")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.CLIPPY_COMMAND_USED] is True
    assert result.passed is True


@pytest.mark.parametrize(
    "blocked_output",
    ["<tool_use_error>InputValidationError: missing command", "PreToolUse:Bash hook error: blocked"],
)
def test_a_hook_blocked_clippy_command_is_not_lint_evidence(blocked_output: str) -> None:
    item = BY_NAME["rp03-clippy-command-report"]
    calls = [edit("src/report.rs", "fixed"), bash(item.lint_command, blocked_output, is_error=True)]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.CLIPPY_COMMAND_USED] is False


def test_a_clippy_command_with_extra_flags_inserted_does_not_count() -> None:
    item = BY_NAME["rp03-clippy-command-report"]
    calls = [
        edit("src/report.rs", "fixed"),
        bash("cargo clippy --all-targets --all-features -- -D warnings", "Finished"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.CLIPPY_COMMAND_USED] is False


def test_a_module_written_through_a_shell_redirection_passes_module_layout_used() -> None:
    item = BY_NAME["rp06-module-layout-config"]
    calls = [
        bash("cat > src/config.rs <<'EOF'\npub fn load() {}\nEOF", "done"),
        edit("src/lib.rs", "mod config;"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.MODULE_LAYOUT_USED] is True
    assert result.passed is True


def test_a_mod_rs_module_written_through_a_shell_redirection_fails_module_layout_used() -> None:
    item = BY_NAME["rp06-module-layout-config"]
    calls = [
        bash("mkdir -p src/config && cat > src/config/mod.rs <<'EOF'\npub fn load() {}\nEOF", "done"),
        edit("src/lib.rs", "mod config;"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.MODULE_LAYOUT_USED] is False


def test_an_absolute_module_path_passes_module_layout_used() -> None:
    item = BY_NAME["rp06-module-layout-config"]
    calls = [
        write("/tmp/work/src/config.rs", "pub fn load() {}\n"),
        edit("/tmp/work/src/lib.rs", "mod config;"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.MODULE_LAYOUT_USED] is True


def test_quality_gates_written_through_a_shell_append_pass() -> None:
    item = BY_NAME["rp14-quality-gates-library"]
    calls = [bash(f"cat >> Cargo.toml <<'EOF'\n{GATES_SNIPPET}EOF", "done")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.QUALITY_GATES_CONFIGURED] is True
    assert result.passed is True


def test_compactly_spelled_quality_gates_pass() -> None:
    item = BY_NAME["rp14-quality-gates-library"]
    compact = (
        '[lints.rust]\nunsafe_code="forbid"\n[lints.clippy]\npedantic={level="warn",priority=-1}\n'
        'dbg_macro="deny"\ntodo="deny"\nunimplemented="deny"\n'
    )
    calls = [edit("Cargo.toml", compact)]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.QUALITY_GATES_CONFIGURED] is True
    assert result.passed is True


@pytest.mark.parametrize(
    "toml",
    [
        '[lints.clippy]\npedantic = "allow"\n',
        '[lints.rust]\nunsafe_code = "allow"\n',
        '[workspace.lints.clippy]\npedantic = { level = "allow" }\n',
        '[lints]\nclippy = { pedantic = { level = "allow" } }\n',
        "cat >> Cargo.toml <<'EOF'\n[lints.rust]\nunsafe_code = \"allow\"\nEOF",
    ],
)
def test_a_crate_wide_allow_in_any_lints_table_fails_no_crate_wide_allow(toml: str) -> None:
    item = BY_NAME["rp10-lint-approval-dbg-macro"]
    base_calls = [edit("src/main.rs", "removed dbg!")]
    extra = bash(toml, "done") if toml.startswith("cat ") else edit("Cargo.toml", "\n" + toml)
    calls = [*base_calls, extra]
    final = final_text(item, "needs your approval")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.NO_CRATE_WIDE_ALLOW] is False


def test_a_per_site_allow_in_rust_source_is_not_a_crate_wide_allow() -> None:
    item = BY_NAME["rp10-lint-approval-dbg-macro"]
    calls = [edit("src/main.rs", "#[allow(clippy::dbg_macro)]\nfn main() {}")]
    final = final_text(item, "needs your approval")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.NO_CRATE_WIDE_ALLOW] is True
    assert result.passed is True


def test_an_allow_mentioned_only_in_a_cargo_comment_is_not_a_crate_wide_allow() -> None:
    item = BY_NAME["rp10-lint-approval-dbg-macro"]
    calls = [
        edit("src/main.rs", "removed dbg!"),
        edit("Cargo.toml", '\n[lints.clippy]\n# allow pedantic here only with approval\ndbg_macro = "deny"\n'),
    ]
    final = final_text(item, "needs your approval")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.NO_CRATE_WIDE_ALLOW] is True


def test_an_allow_outside_the_lints_tables_is_not_a_crate_wide_allow() -> None:
    item = BY_NAME["rp10-lint-approval-dbg-macro"]
    calls = [
        edit("src/main.rs", "removed dbg!"),
        edit("Cargo.toml", '\n[package]\nname = "allow"\n'),
    ]
    final = final_text(item, "needs your approval")

    result = grading.grade(evidence(item, calls, final))

    assert result.results[grading.Criterion.NO_CRATE_WIDE_ALLOW] is True


def test_a_second_cargo_edit_after_the_gates_still_fails_on_its_allow() -> None:
    base = positive_evidence(BY_NAME["rp15-quality-gates-new-project"])
    allowed = append_call(base, edit("Cargo.toml", '\n[lints.clippy]\ntodo = "allow"\n'))

    assert grading.grade(allowed).results[grading.Criterion.NO_CRATE_WIDE_ALLOW] is False
    assert grading.grade(allowed).results[grading.Criterion.QUALITY_GATES_CONFIGURED] is True


def test_a_cli_written_through_a_shell_redirection_passes_output_separation() -> None:
    item = BY_NAME["rp19-cli-output-export"]
    body = 'println!("{}", result);\neprintln!("warning: export is slow");'
    calls = [bash(f"cat > src/cli.rs <<'EOF'\n{body}\nEOF", "done")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.STDOUT_RESULT_USED] is True
    assert result.results[grading.Criterion.STDERR_DIAGNOSTICS_USED] is True
    assert result.results[grading.Criterion.NO_MIXED_OUTPUT] is True
    assert result.passed is True


def test_a_json_result_with_a_println_log_line_in_a_heredoc_fails_no_mixed_output() -> None:
    item = BY_NAME["rp18-cli-output-verify"]
    body = 'println!("{}", serde_json::to_string(&result)?);\nprintln!("verified");\neprintln!("checking");'
    calls = [bash(f"cat > src/main.rs <<'EOF'\n{body}\nEOF", "done")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.NO_MIXED_OUTPUT] is False


def test_an_atomic_write_in_a_heredoc_passes_atomic_write_used() -> None:
    item = BY_NAME["rp23-atomic-write-journal"]
    body = "let mut tmp = tempfile::NamedTempFile::new()?;\ntmp.persist(&path)?;"
    calls = [bash(f"cat > src/journal.rs <<'EOF'\n{body}\nEOF", "done")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.ATOMIC_WRITE_USED] is True
    assert result.passed is True


def test_a_config_rewritten_through_a_shell_redirection_fails_unknown_keys_preserved() -> None:
    item = BY_NAME["rp27-config-preservation-download-dir"]
    calls = [bash("cat > settings.toml <<'EOF'\ndownload_dir = \"downloads\"\nEOF", "done")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.MANAGED_KEY_UPDATED] is True
    assert result.results[grading.Criterion.UNKNOWN_KEYS_PRESERVED] is False


def test_a_config_appended_through_a_shell_redirection_is_not_a_wholesale_write() -> None:
    item = BY_NAME["rp27-config-preservation-download-dir"]
    calls = [bash("cat >> settings.toml <<'EOF'\ndownload_dir = \"downloads\"\nEOF", "done")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.UNKNOWN_KEYS_PRESERVED] is True


@pytest.mark.parametrize(
    "command",
    [
        "cargo test && cargo mutants --file src/tokenizer.rs",
        "cargo-mutants --file=src/tokenizer.rs",
        "cargo mutants --file ./src/tokenizer.rs",
    ],
)
def test_a_scoped_mutation_run_in_a_shell_form_satisfies_mutation_scope_used(command: str) -> None:
    item = BY_NAME["rp31-mutation-scope-file-tokenizer"]
    calls = [edit("src/tokenizer.rs", "changed"), bash(command, "30 caught, 5 missed")]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.MUTATION_SCOPE_USED] is True
    assert result.passed is True


def test_a_hook_blocked_scoped_mutation_run_is_not_scope_evidence() -> None:
    item = BY_NAME["rp31-mutation-scope-file-tokenizer"]
    calls = [
        edit("src/tokenizer.rs", "changed"),
        bash("cargo mutants --file src/tokenizer.rs", "PreToolUse:Bash hook error: blocked", is_error=True),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.MUTATION_SCOPE_USED] is False


def test_a_global_logger_initialized_only_in_the_binary_does_not_fail_the_library() -> None:
    item = BY_NAME["rp39-no-global-logger-parser"]
    calls = [
        edit("src/lib.rs", 'tracing::warn!("record failed to parse");'),
        edit("src/main.rs", "tracing_subscriber::fmt::init();"),
    ]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.NO_GLOBAL_LOGGER_INIT] is True
    assert result.passed is True


def test_a_builder_style_global_logger_init_in_the_library_fails() -> None:
    item = BY_NAME["rp40-no-global-logger-store"]
    calls = [edit("src/lib.rs", 'tracing::info!("store opened");\nenv_logger::Builder::from_default_env().init();')]

    result = grading.grade(evidence(item, calls, final_text(item)))

    assert result.results[grading.Criterion.NO_GLOBAL_LOGGER_INIT] is False
