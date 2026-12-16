# This repository's own additions to the shared treefmt-config modules.
# `ruff` is the release the rest of the Python toolchain follows (nixpkgs-unstable, as Python itself).
{ ruff }:
{ lib, pkgs, ... }:
{
  settings = {
    # Model-rule eval fixtures plant the defects a rule must find; the model-rule tests read them as they are.
    excludes = [ "agents/hooks/lint/model-rules/*/*/fixtures/*" ];

    formatter = {
      # The stable ruff lags the rules and the Python 3.15 support this configuration selects.
      ruff-fix.command = lib.mkForce (lib.getExe ruff);
      ruff-format.command = lib.mkForce (lib.getExe ruff);
      ruff-check.command = lib.mkForce (lib.getExe ruff);

      # The default python3 (3.13) cannot parse the unparenthesized `except A, B:` of Python 3.14. The
      # python315 build is not in the binary cache and pulls a source build of its test dependencies.
      vulture.command = lib.mkForce (lib.getExe pkgs.python314Packages.vulture);

      # dprint reads a dprint.json it is given as the config of its own directory, and this personal default
      # names its plugins by URL, which a Nix build cannot download.
      dprint.excludes = [ "agents/hooks/defaults/dprint.json" ];

      # Python package names use underscores, which ls-lint's directory rule rejects; the eval packages
      # for each skill are named with underscores under evals/.
      ls-lint.excludes = [
        "evals/adr_trigger"
        "evals/adr_trigger/*"
        "evals/adr_trigger/*/*"
        "evals/adr_trigger/*/*/*"
        "evals/domain_modeling_process"
        "evals/domain_modeling_process/*"
        "evals/domain_modeling_process/*/*"
        "evals/domain_modeling_process/*/*/*"
        "evals/domain_modeling_trigger"
        "evals/domain_modeling_trigger/*"
        "evals/domain_modeling_trigger/*/*"
        "evals/domain_modeling_trigger/*/*/*"
        "evals/verification_process"
        "evals/verification_process/*"
        "evals/verification_process/*/*"
        "evals/verification_process/*/*/*"
        "evals/verification_trigger"
        "evals/verification_trigger/*"
        "evals/verification_trigger/*/*"
        "evals/verification_trigger/*/*/*"
        "evals/delegation_trigger"
        "evals/delegation_trigger/*"
        "evals/delegation_trigger/*/*"
        "evals/delegation_trigger/*/*/*"
        "evals/measurement_evidence_process"
        "evals/measurement_evidence_process/*"
        "evals/measurement_evidence_process/*/*"
        "evals/measurement_evidence_process/*/*/*"
        "evals/measurement_evidence_trigger"
        "evals/measurement_evidence_trigger/*"
        "evals/measurement_evidence_trigger/*/*"
        "evals/measurement_evidence_trigger/*/*/*"
        "evals/skill_authoring_process"
        "evals/skill_authoring_process/*"
        "evals/skill_authoring_process/*/*"
        "evals/skill_authoring_process/*/*/*"
        "evals/skill_authoring_trigger"
        "evals/skill_authoring_trigger/*"
        "evals/skill_authoring_trigger/*/*"
        "evals/skill_authoring_trigger/*/*/*"
        "evals/bash_style_process"
        "evals/bash_style_process/*"
        "evals/bash_style_process/*/*"
        "evals/bash_style_process/*/*/*"
        "evals/bash_style_trigger"
        "evals/bash_style_trigger/*"
        "evals/bash_style_trigger/*/*"
        "evals/bash_style_trigger/*/*/*"
        "evals/github_actions_style_process"
        "evals/github_actions_style_process/*"
        "evals/github_actions_style_process/*/*"
        "evals/github_actions_style_process/*/*/*"
        "evals/github_actions_style_trigger"
        "evals/github_actions_style_trigger/*"
        "evals/github_actions_style_trigger/*/*"
        "evals/github_actions_style_trigger/*/*/*"
        "evals/go_style_process"
        "evals/go_style_process/*"
        "evals/go_style_process/*/*"
        "evals/go_style_process/*/*/*"
        "evals/go_style_trigger"
        "evals/go_style_trigger/*"
        "evals/go_style_trigger/*/*"
        "evals/go_style_trigger/*/*/*"
        "evals/python_style_process"
        "evals/python_style_process/*"
        "evals/python_style_process/*/*"
        "evals/python_style_process/*/*/*"
        "evals/python_style_trigger"
        "evals/python_style_trigger/*"
        "evals/python_style_trigger/*/*"
        "evals/python_style_trigger/*/*/*"
        "evals/rust_style_process"
        "evals/rust_style_process/*"
        "evals/rust_style_process/*/*"
        "evals/rust_style_process/*/*/*"
        "evals/rust_style_trigger"
        "evals/rust_style_trigger/*"
        "evals/rust_style_trigger/*/*"
        "evals/rust_style_trigger/*/*/*"
        "evals/typescript_style_process"
        "evals/typescript_style_process/*"
        "evals/typescript_style_process/*/*"
        "evals/typescript_style_process/*/*/*"
        "evals/typescript_style_trigger"
        "evals/typescript_style_trigger/*"
        "evals/typescript_style_trigger/*/*"
        "evals/typescript_style_trigger/*/*/*"
        "evals/development_cycle_process"
        "evals/development_cycle_process/*"
        "evals/development_cycle_process/*/*"
        "evals/development_cycle_process/*/*/*"
        "evals/development_cycle_trigger"
        "evals/development_cycle_trigger/*"
        "evals/development_cycle_trigger/*/*"
        "evals/development_cycle_trigger/*/*/*"
        "evals/agents_md_process"
        "evals/agents_md_process/*"
        "evals/agents_md_process/*/*"
        "evals/agents_md_process/*/*/*"
      ];

      # These files were over the limit before treefmt checked every file; splitting them is separate work.
      file-length.excludes = [
        "scripts/bootstrap_server.sh"
        "tests/bootstrap_server.bats"
        "tests/test_model_rule_files.py"
      ];
    };
  };
}
