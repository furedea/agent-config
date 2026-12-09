{
  description = "Personal agent-harness source, rendered by agent-harness";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-26.05-darwin";
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    agent-harness = {
      url = "github:furedea/agent-harness";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.nixpkgs-unstable.follows = "nixpkgs-unstable";
    };
    treefmt-config = {
      url = "github:furedea/treefmt-config/v0.1.0";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      nixpkgs-unstable,
      agent-harness,
      treefmt-config,
      ...
    }:
    let
      systems = [
        "aarch64-darwin"
        "aarch64-linux"
        "x86_64-linux"
      ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
      pkgsFor = system: import nixpkgs { inherit system; };
      # 3.15.2 is the first release whose `ssl` module denylists the compromised eMudhra
      # intermediates; the stable nixpkgs input still ships 3.15.0.
      pythonFor = system: nixpkgs-unstable.legacyPackages.${system}.python315;
      uvFor = pkgs: pkgs.callPackage ./nix/uv.nix { };
      treefmtFor =
        system:
        (pkgsFor system).treefmt.withConfig [
          treefmt-config.modules.base
          treefmt-config.modules.docs
          treefmt-config.modules.python
          treefmt-config.modules.shell
          (import ./treefmt.nix { inherit (nixpkgs-unstable.legacyPackages.${system}) ruff; })
        ];
    in
    {
      formatter = forAllSystems treefmtFor;

      packages = forAllSystems (
        system:
        let
          pkgs = pkgsFor system;
        in
        {
          # The rendered hooks run on this interpreter, so shebangs are pinned at build time.
          default =
            pkgs.runCommand "agent-source"
              {
                buildInputs = [ (pythonFor system) ];
                # The plain source path lets consumers read files at evaluation time without import-from-derivation.
                passthru.tree = ./agents;
              }
              ''
                cp -R ${./agents}/. "$out"
                chmod -R u+w "$out"
                patchShebangs --host "$out"
              '';

          # The Stop hook runs this linter, as it runs ast-grep.
          jev-lint = pkgs.callPackage ./nix/jev_lint.nix { };

          # harness-doctor runs the tests that check this machine from the pinned source, without uv.
          host-tests = pkgs.writeShellApplication {
            name = "host-tests";
            text = ''
              cd ${self}
              exec ${
                (pythonFor system).withPackages (packages: [ packages.pytest ])
              }/bin/python3 -I -B -m pytest -p no:cacheprovider -o addopts= -q -rfEs -m host tests/host "$@"
            '';
          };
        }
      );

      checks = forAllSystems (
        system:
        let
          pkgs = pkgsFor system;
          source = self.packages.${system}.default;
        in
        {
          formatting = (treefmtFor system).check self;

          # Building it in CI catches lockfile or npmDepsHash drift, and covers the Linux autoPatchelf path.
          jev-lint = self.packages.${system}.jev-lint;

          # A derivation here would force consumers to build the source before reading it.
          source-tree =
            pkgs.runCommand "agent-source-tree"
              {
                nativeBuildInputs = [ pkgs.findutils ];
                treeType = builtins.typeOf source.tree;
              }
              ''
                if [ "$treeType" != path ]; then
                  echo "tree must be a plain path, got: $treeType" >&2
                  exit 1
                fi
                (cd ${source.tree} && find . | sort) > expected
                (cd ${source} && find . | sort) > actual
                diff expected actual
                touch "$out"
              '';

          # An executable keeping `env python3` would run an unpinned interpreter.
          pinned-shebangs =
            pkgs.runCommand "agent-source-pinned-shebangs" { nativeBuildInputs = [ pkgs.findutils ]; }
              ''
                status=0
                while IFS= read -r -d "" file; do
                  if head -n 1 "$file" | grep -Eq '^#!/usr/bin/env (-S )?python'; then
                    echo "unpinned Python shebang: $file" >&2
                    status=1
                  fi
                done < <(find ${source} -type f -perm -u+x -print0)
                [ "$status" -eq 0 ]
                touch "$out"
              '';
        }
      );

      devShells = forAllSystems (
        system:
        let
          pkgs = pkgsFor system;
        in
        {
          default = pkgs.mkShell {
            packages =
              (with pkgs; [
                ast-grep
                bats
                commitlint
                deadnix
                jq
                ls-lint
                nixfmt
                nodejs_22
                prek
                ripgrep
                shellcheck
                shfmt
                statix
              ])
              ++ [
                (pythonFor system)
                (treefmtFor system)
                (uvFor pkgs)
                # The hook tests plan and run ruff for projects without treefmt; the same release treefmt runs.
                nixpkgs-unstable.legacyPackages.${system}.ruff
              ]
              # The locked agent-harness, on the systems its flake publishes a package for.
              ++ nixpkgs.lib.optional (
                agent-harness.packages ? ${system}
              ) agent-harness.packages.${system}.default;

            env = {
              UV_PYTHON_DOWNLOADS = "never";
              UV_PYTHON_PREFERENCE = "only-system";
            }
            # The z3-solver wheel links libstdc++, which a Nix Python on Linux does not find by itself.
            // nixpkgs.lib.optionalAttrs pkgs.stdenv.hostPlatform.isLinux {
              LD_LIBRARY_PATH = nixpkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc.lib ];
            };

            # --overwrite replaces the earlier lefthook shims instead of keeping them as `.legacy` hooks.
            # An agent sandbox cannot write the hooks directory or the prek cache; the shell must still
            # start there, including under `set -e` loaders such as direnv.
            shellHook = ''
              if [ -d .venv/bin ]; then
                export PATH="$PWD/.venv/bin:$PATH"
              fi
              prek install --overwrite --quiet || echo "prek install failed; run it outside the sandbox" >&2
            '';
          };
        }
      );
    };
}
