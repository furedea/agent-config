"""A repository whose flake outputs a treefmt formatter formats an edited file with that treefmt alone."""

import os
from pathlib import Path

import pytest
from lib import formatter_policy, lint_engine
from tests.runtime import StubWriter

TREEFMT_FLAKE = """{
  outputs = { self, nixpkgs, treefmt-config }: {
    formatter.aarch64-darwin = nixpkgs.legacyPackages.aarch64-darwin.treefmt.withConfig [
      treefmt-config.modules.base
    ];
  };
}
"""
PLAIN_FLAKE = "{ outputs = { self, nixpkgs }: { devShells = { }; }; }\n"
KINDS = ("py", "sh", "js", "rs", "go", "nix", "md", "json_toml", "gha", "txt", "lua", "tex")


@pytest.fixture
def without_treefmt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Leave only an empty directory on PATH, as in an agent session outside the dev shell."""
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


@pytest.mark.parametrize("kind", KINDS)
def test_treefmt_on_path_replaces_every_language_plan(tmp_path: Path, executable: StubWriter, kind: str) -> None:
    executable("treefmt", "")
    (tmp_path / "flake.nix").write_text(TREEFMT_FLAKE)
    target = tmp_path / "src" / "file"
    assert formatter_policy.plan(kind, target) == (
        formatter_policy.Step("treefmt", ("treefmt", "--no-cache", str(target)), tmp_path, mutates=True),
    )


@pytest.mark.usefixtures("without_treefmt")
def test_flake_formatter_runs_through_nix_fmt_outside_the_dev_shell(tmp_path: Path) -> None:
    (tmp_path / "flake.nix").write_text(TREEFMT_FLAKE)
    target = tmp_path / "file.py"
    assert formatter_policy.plan("py", target) == (
        formatter_policy.Step(
            "treefmt",
            ("nix", "fmt", "--no-write-lock-file", "--", "--no-cache", str(target)),
            tmp_path,
            mutates=True,
        ),
    )


def test_nearest_flake_decides_for_a_nested_file(tmp_path: Path, executable: StubWriter) -> None:
    executable("treefmt", "")
    (tmp_path / "flake.nix").write_text(TREEFMT_FLAKE)
    nested = tmp_path / "tools"
    nested.mkdir()
    (nested / "flake.nix").write_text(PLAIN_FLAKE)
    steps = formatter_policy.plan("sh", nested / "run.sh")
    assert [step.label for step in steps] == ["shfmt format", "shellcheck lint"]


def test_flake_without_a_treefmt_formatter_keeps_the_language_plan(tmp_path: Path, executable: StubWriter) -> None:
    executable("treefmt", "")
    (tmp_path / "flake.nix").write_text(PLAIN_FLAKE)
    steps = formatter_policy.plan("nix", tmp_path / "default.nix")
    assert [step.label for step in steps] == ["nixfmt format", "statix fix", "statix lint", "deadnix lint"]


@pytest.mark.parametrize(
    "flake",
    [
        # The formatter output is not treefmt, though a dev shell carries treefmt.
        "{ outputs = { self, nixpkgs }: { formatter.x = nixpkgs.nixfmt;"
        " devShells.x.default = mkShell { packages = [ treefmt ]; }; }; }\n",
        # Both words appear only in comments.
        "# TODO: output a treefmt formatter\n{ outputs = { self, nixpkgs }: { }; }\n",
        "{ /* formatter = treefmt.withConfig [ ]; */ outputs = { self }: { }; }\n",
    ],
)
def test_a_flake_that_only_mentions_treefmt_keeps_the_language_plan(
    tmp_path: Path, executable: StubWriter, flake: str
) -> None:
    executable("treefmt", "")
    (tmp_path / "flake.nix").write_text(flake)
    steps = formatter_policy.plan("sh", tmp_path / "run.sh")
    assert [step.label for step in steps] == ["shfmt format", "shellcheck lint"]


@pytest.mark.parametrize(
    "formatter",
    [
        "formatter = forAllSystems (pkgs: pkgs.treefmt.withConfig [ ./treefmt.nix ]);",
        "formatter.x86_64-linux = treefmt-nix.lib.evalModule pkgs ./treefmt.nix;",
    ],
)
def test_a_formatter_output_built_with_treefmt_selects_treefmt(
    tmp_path: Path, executable: StubWriter, formatter: str
) -> None:
    executable("treefmt", "")
    (tmp_path / "flake.nix").write_text(f"{{ outputs = {{ self }}: {{ {formatter} }}; }}\n")
    assert [step.label for step in formatter_policy.plan("sh", tmp_path / "run.sh")] == ["treefmt"]


def test_readonly_plan_runs_no_treefmt_because_it_rewrites_the_file(tmp_path: Path, executable: StubWriter) -> None:
    executable("treefmt", "")
    (tmp_path / "flake.nix").write_text(TREEFMT_FLAKE)
    assert formatter_policy.plan("py", tmp_path / "file.py", readonly=True) == ()


def test_treefmt_runs_from_the_flake_root_with_the_edited_file(tmp_path: Path, executable: StubWriter) -> None:
    calls = tmp_path / "calls.log"
    executable(
        "treefmt",
        f"import os, sys; open({str(calls)!r}, 'a').write(os.getcwd() + ' ' + ' '.join(sys.argv[1:]))",
    )
    (tmp_path / "flake.nix").write_text(TREEFMT_FLAKE)
    target = tmp_path / "src" / "file.py"
    target.parent.mkdir()
    target.touch()
    assert lint_engine.check_file("py", target) == ()
    assert calls.read_text() == f"{os.path.realpath(tmp_path)} --no-cache {target}"


def test_treefmt_findings_are_reported_as_a_failed_step(tmp_path: Path, executable: StubWriter) -> None:
    executable("treefmt", "import sys; print('file.py:1:1: F401 unused import', file=sys.stderr); sys.exit(1)")
    (tmp_path / "flake.nix").write_text(TREEFMT_FLAKE)
    target = tmp_path / "file.py"
    target.touch()
    (message,) = lint_engine.check_file("py", target)
    assert "treefmt" in message
    assert "F401 unused import" in message


def test_prek_hook_command_declares_ruff_formatter_adoption(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[dependency-groups]\nlint = ["ruff"]\n')
    (tmp_path / "prek.toml").write_text(
        '[[repos]]\nrepo = "local"\nhooks = [{ id = "format", entry = "ruff format --check", language = "system" }]\n'
    )
    steps = formatter_policy.plan("py", tmp_path / "src" / "file.py")
    assert [step.label for step in steps] == ["ruff fix", "ruff format", "ruff lint"]
