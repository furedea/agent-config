"""Sandbox-form Git habits are rejected, and option values that only spell them are not."""

import pytest
from tests.runtime import load_script_module

forms = load_script_module("agents/hooks/lib/sandbox_forms.py", "sandbox_forms")


@pytest.mark.parametrize(
    "arguments,expected",
    [
        (("git", "commit", "-S", "-m", "x"), "agent commits and tags are unsigned"),
        (("git", "tag", "--local-user=me", "v1"), "agent commits and tags are unsigned"),
        (("git", "push", "-u", "origin", "topic"), "the sandbox cannot write .git/config"),
    ],
)
def test_each_sandbox_reason_branch_keeps_its_verdict(arguments: tuple[str, ...], expected: str) -> None:
    actual = forms.reason(arguments)
    assert actual.startswith(expected)


@pytest.mark.parametrize(
    "arguments",
    [
        ("git", "commit", "--gpg", "-m", "feat"),
        ("git", "push", "--set-up", "origin", "topic"),
    ],
)
def test_unique_abbreviations_of_sandbox_options_are_judged_as_the_full_option(
    arguments: tuple[str, ...],
) -> None:
    assert forms.reason(arguments)


@pytest.mark.parametrize(
    "arguments",
    [
        ("git", "tag", "-m", "msg", "--sig", "v1"),
        ("git", "tag", "-m", "--sig", "--sign", "v1"),
        ("git", "commit", "-m", "x", "--gpg"),
    ],
)
def test_a_sandbox_abbreviation_after_an_option_value_is_still_normalized(
    arguments: tuple[str, ...],
) -> None:
    assert forms.reason(arguments)


@pytest.mark.parametrize(
    "arguments",
    [
        ("git", "commit", "-S", "-m", "x"),
        ("git", "commit", "-SKEY", "-m", "x"),
        ("git", "commit", "-SABC123", "-m", "x"),
        ("git", "commit", "-aS", "-m", "x"),
        ("git", "commit", "--gpg-sign", "-m", "x"),
        ("git", "commit", "--gpg-sign=KEY", "-m", "x"),
        ("git", "commit", "--gpg-sig", "-m", "x"),
        ("git", "commit", "--gpg", "-m", "x"),
        ("git", "-c", "commit.gpgsign=true", "commit", "-m", "x"),
        ("git", "-c", "commit.gpgsign=yes", "commit", "-m", "x"),
        ("git", "-c", "COMMIT.GPGSIGN=1", "commit", "-m", "x"),
        ("git", "-c", "commit.gpgsign", "commit", "-m", "x"),
        ("git", "--config-env=commit.gpgsign=GPGSIGN", "commit", "-m", "x"),
        ("git", "tag", "-s", "v1"),
        ("git", "tag", "--sign", "v1"),
        ("git", "tag", "-u", "KEY", "v1"),
        ("git", "tag", "--local-user=KEY", "v1"),
        ("git", "tag", "-as", "v1"),
    ],
)
def test_signing_options_are_rejected_as_unsigned_agent_work(arguments: tuple[str, ...]) -> None:
    assert "unsigned" in forms.reason(arguments)


@pytest.mark.stateful
@pytest.mark.parametrize(
    "arguments",
    [
        ("git", "commit", "--no-gpg-sign", "-m", "x"),
        ("git", "commit", "--no-gpg", "-m", "x"),
        ("git", "-c", "commit.gpgsign=false", "commit", "-m", "x"),
        ("git", "-c", "commit.gpgsign=0", "commit", "-m", "x"),
        ("git", "-c", "commit.gpgsign=true", "status"),
        ("git", "commit", "-m", "--gpg-sign"),
        ("git", "commit", "-m", "-S"),
        ("git", "commit", "-mS"),
        ("git", "commit", "--message=--gpg-sign"),
        ("git", "commit", "-m", "x", "--", "--gpg-sign"),
        ("git", "commit", "-uno", "-m", "x"),
        ("git", "tag", "-m", "--sign", "v1"),
        ("git", "tag", "--no-sign", "v1"),
    ],
)
def test_unsigned_commits_and_signing_words_as_values_are_not_rejected(arguments: tuple[str, ...]) -> None:
    assert forms.reason(arguments) == ""


@pytest.mark.parametrize(
    "arguments",
    [
        ("git", "rebase", "-i", "main"),
        ("git", "rebase", "--interactive", "main"),
        ("git", "rebase", "--inter", "main"),
        ("git", "rebase", "-vi", "main"),
        ("git", "rebase", "-iv", "main"),
    ],
)
def test_interactive_rebase_is_rejected(arguments: tuple[str, ...]) -> None:
    reason = forms.reason(arguments)
    assert "interactive rebase" in reason
    assert "non-interactive" in reason


@pytest.mark.stateful
@pytest.mark.parametrize(
    "arguments",
    [
        ("git", "rebase", "main"),
        ("git", "rebase", "--onto", "main", "feature"),
        ("git", "rebase", "--onto=main", "feature"),
        ("git", "rebase", "--rebase-merges=interactive", "main"),
        ("git", "rebase", "-x", "echo i", "main"),
        ("git", "rebase", "-xecho i", "main"),
        ("git", "rebase", "--exec=echo i", "main"),
        ("git", "rebase", "--onto", "-i"),
        ("git", "rebase", "-C", "2", "main"),
        ("git", "rebase", "main", "--", "-i"),
    ],
)
def test_noninteractive_rebase_and_option_values_are_not_rejected(arguments: tuple[str, ...]) -> None:
    assert forms.reason(arguments) == ""


@pytest.mark.parametrize(
    "arguments",
    [
        ("git", "commit", "-F", "msg.txt"),
        ("git", "commit", "-Fmsg.txt"),
        ("git", "commit", "-aF", "msg.txt"),
        ("git", "commit", "-aFmsg.txt"),
        ("git", "commit", "--file", "msg.txt"),
        ("git", "commit", "--file=msg.txt"),
        ("git", "commit", "--fil", "msg.txt"),
        ("git", "commit", "-F", ".git/COMMIT_MSG"),
        ("git", "commit", "-F", "-n"),
    ],
)
def test_commit_messages_read_from_files_are_rejected(arguments: tuple[str, ...]) -> None:
    assert "heredoc" in forms.reason(arguments)


@pytest.mark.stateful
@pytest.mark.parametrize(
    "arguments",
    [
        ("git", "commit", "-F", "-"),
        ("git", "commit", "-F-"),
        ("git", "commit", "--file", "-"),
        ("git", "commit", "--file=-"),
        ("git", "commit", "-m", "-F file"),
        ("git", "commit", "-m", "-F"),
        ("git", "commit", "-mFfile"),
        ("git", "commit", "--message", "--file"),
        ("git", "commit", "-m", "x", "--", "-F"),
        ("git", "commit", "--no-file", "pathspec"),
        ("git", "commit", "-t", "template.txt", "-m", "x"),
    ],
)
def test_commit_messages_not_read_from_files_are_not_rejected(arguments: tuple[str, ...]) -> None:
    assert forms.reason(arguments) == ""
