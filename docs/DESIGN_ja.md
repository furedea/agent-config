# 設計

<p align="center">
  <a href="DESIGN.md"><img alt="English" src="https://img.shields.io/badge/lang-English-8c959f"></a>
  <a href="DESIGN_ja.md"><img alt="日本語" src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-0969da"></a>
</p>

依頼からマージ済みのプルリクエストまで作業がどう流れるか，各ステップをどのセッションが担うか，そこでエージェントがどのスキルに従うか，フックが作業をどう検証し取り締まるか．判断とその理由は [`docs/adr/`](adr/) にある．

## 開発サイクル

セッションをどこで開いても，サイクルは同じである．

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

| ステップ              | 担当          | 開始                                                                                                                                                                                                                                                                                                                                                                                                              | スキル                                                    |
| --------------------- | ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| 1. Issue and plan     | Parent        | —                                                                                                                                                                                                                                                                                                                                                                                                                 | `development-cycle`                                       |
| 2. Approve            | User          | —                                                                                                                                                                                                                                                                                                                                                                                                                 | —                                                         |
| 3. Open lanes         | Parent        | `orchestrator_capabilities` で既定の worker（`codex`，`gpt-6.3-astra`，`reasoningEffort` は `xhigh`）を確認したあと，レーンごとに，専用の worktree で `t3_thread_launch` によりその worker の T3 Code thread を起動し，または同じ・複数リポジトリのプロジェクトでは `delegate_task` の子タスクを，自己完結した brief 付きで始める．T3 Code の委任ツールを使えないときはレーンを起動せず，理由をユーザーに報告する | `development-cycle` (branches), `delegation`              |
| 4. Implement          | Lane          | レーンが実装（テストが先，コミットなし）                                                                                                                                                                                                                                                                                                                                                                          | `verification`, 各言語のスタイルスキル，`domain-modeling` |
| 5. Verify and deliver | Lane          | —                                                                                                                                                                                                                                                                                                                                                                                                                 | `development-cycle` (commits, delivery)                   |
| 6. Review and fix     | Lane          | GitHub の `claude-review` と `codex-review`．レーンがすべての指摘を修正する                                                                                                                                                                                                                                                                                                                                       | `development-cycle` (delivery), `delegation`              |
| 7. Report             | Lane → Parent | レーンは `LANE-READY` で終わり，親は `task_status` または `t3_thread_wait` で run の終了を待ち，その返信を読む．子タスクには `t3_thread_send` でメッセージを送る．承認や質問を待つレーンにはユーザーが T3 で答える                                                                                                                                                                                                | `delegation`                                              |
| 8. Check and report   | Parent        | —                                                                                                                                                                                                                                                                                                                                                                                                                 | —                                                         |
| 9. Merge              | User          | —                                                                                                                                                                                                                                                                                                                                                                                                                 | —                                                         |
| 10. Clean up          | Parent        | ユーザーがマージした後：レンダリングされた `excludedCommands` のエントリに示されるとおり，ホームディレクトリを展開した絶対パスで `cleanup_worktrees.py` を実行する．レーンの worktree を手で削除しない                                                                                                                                                                                                            | `development-cycle` (branches)                            |

| 誰                    | すること                                                                         | 決してしないこと                     |
| --------------------- | -------------------------------------------------------------------------------- | ------------------------------------ |
| User                  | 計画の承認，マージ，ワークフロー変更の push の承認，リポジトリの削除やアーカイブ | —                                    |
| Parent session (Opus) | Issue，計画，レーン，最終確認，クリーンアップ                                    | ファイルの編集，マージ               |
| Lane (codex worker)   | 実装，検証，コミット，PR の作成，レビュー指摘の修正                              | マージ，親の thread やペインへの入力 |

レーンは最後のメッセージを `LANE-READY` で終えて報告し，親がそれを読む．親はその文字列とユーザーの入力を区別できないので，レーンは親の thread やペインに入力しない．

注意：サンドボックスが制限するのはエージェントの書き込み先であり，その外であとから実行するものではない．そのため，エージェントの変更は，レビューしてマージした後にだけ実行すること．

注意：サンドボックスはセッションが作業ディレクトリ以下のあらゆる場所に書き込めるようにするので，ホームディレクトリでセッションを開かないこと．

### 制約

- 親は他のリポジトリの `.git` に書き込めない．そこでの fetch，コミット，push はレーンが行う．
- どのセッションも，どのリポジトリの `.git/hooks` と `.git/config` にも書き込めないので，レーンは `-u` なしで push する．
- GitHub への書き込みはすべて `gh-gw` を通す．エージェントの `gh` のトークンは公開リポジトリの読み取りだけができる．
- すべてのレーンは既定の worker（`codex`，`gpt-6.3-astra`，`reasoningEffort` は `xhigh`）で動く．別の承認済み worker はユーザーが明示的に求めたときだけ使う．`guard_delegation.py` は承認済みの worker，model，effort の組み合わせだけを通すからである．
- `orchestrator_capabilities` で委任ツールの可用性を確認してから，T3 の guard 付き MCP ツール（`delegate_task`，`t3_thread_launch`，子タスク専用の `t3_thread_send`）で委任し，`task_status` または `t3_thread_wait` で待つ．各 Codex プラグインの呼び出しは 1 つのコマンドとして実行する：`cd`，パイプ，リダイレクト，`$` は使わない．
- 依存関係の更新と Nix のハッシュの計算はレーンが行う．sandbox がネットワークや Nix デーモンに届かないレーンは，そのチェックを実行できなかったと報告し，実行したとは主張しない．
- ワークフロー変更の push と Issue からの作業開始では，Gateway がその場で本人確認する．
- 公開から 7 日未満の依存関係はインストールしない（pnpm の `minimumReleaseAge`，uv の `exclude-newer`）．

## 検証

プロバイダのネイティブなライフサイクルフックが，セッションの worktree を登録し，変更を自動的に検証する．[ADR-0003](adr/0003_register_verification_in_native_hooks.md) を参照．

- 状態は `${XDG_STATE_HOME:-~/.local/state}/agent-harness/verification/<worktree>/<session>/` の下にある．そこの `results.json` が，プロバイダのセッションと最新のチェック結果を識別する．
- 記録済みのセッションを再び検証するには，`~/.claude/hooks/verification_session.py verify <session-directory>` を，エージェントの sandbox の外でユーザー自身が実行する（エージェントは記録を書けない）．レシートがまだ有効なチェックも再実行するには `--force` を付ける．`status <session-directory>` は記録を表示するだけで，書き込まない．
- **hook だけが書く状態．** 検証レシート，セッションの baseline，信頼済みオーナーのキャッシュ，監査ログ，モデルルールの verdict cache，test-first のガードが覚えるテストの実行は，Stop が何を再実行し，何を信頼し，何を編集してよいかを決める．そのため sandbox の外で動く hook だけが `agent-harness/` 配下の `verification/`，`model-rules/`，`trusted-owners/`，`audit/`，`test-first/` に書く．Claude の sandbox は `~/.local/state/agent-harness` 自体への書き込みを許し（エディタのログと，エージェントのセッションが `PREK_HOME` にする `prek/` がある．こうすると git フックは sandbox の中で動き，利用者自身のコミットが使う `~/.cache/prek` にはエージェントが書けない），`agents/claude/settings.json` の `denyWrite` にこの 5 つのディレクトリを書いてある．agent-harness は設定をレンダリングするときこの `denyWrite` を残す（[agent-harness#213](https://github.com/furedea/agent-harness/issues/213)）．`secret_path_policy.json` も，これらを名指しするファイルツールの編集を拒否するが，コマンドや読み取りツールからの読み取りは許す（エージェントが失敗ログを読むため）．sandbox の外で動くツール（`excludedCommands`）は，この sandbox の規則では防げない．読めない記録や壊れた記録は再利用せず，Stop は `Verification unresolved` と報告する．
- 終了または非アクティブになった記録は 7 日で失効する．失敗ログは 1 件あたり 1 MiB，合計 100 MiB までに制限される．
- 各チェックは 300 秒まで実行できる．`RUN_RELATED_TESTS_TIMEOUT_SECONDS` を明示的に設定すると，その上限を上書きする．
- **pure と stateful の pytest のテスト．** `stateful` の印のない pytest のテストは pure とみなす．Python の範囲をそれより狭められない変更（`pyproject.toml`，`uv.lock`，`conftest.py` の変更や，名前の合うテストがないソース）では，すべての pure なテスト（`-m "not stateful"`）と，変更が選んだテストファイルの stateful なテスト（`-m stateful <files>`）を実行する．pytest は最後の `-m` しか使わないので，プロジェクトの pytest の `addopts` と `PYTEST_ADDOPTS` の最後の `-m` とは `and` でつなぐ．テストファイルだけを選ぶ変更では，そのファイルを丸ごと実行する．CI はすべてを実行する．印を使わないプロジェクトはすべて pure なので，これまでどおり全体を実行し，印の式ですべてのテストが外れた実行は失敗ではなく skipped とする．このリポジトリは自分のテストを実行時に pure の契約で検査する．[ADR-0042](adr/0042_hold_unmarked_tests_to_a_pure_contract_at_run_time.md) を参照．
- **所要時間．** PostToolUse の lint の hook と，チェックを実行した Stop は，1 回ごとに監査ログ `${XDG_STATE_HOME:-~/.local/state}/agent-harness/audit/<worktree>/<provider>/<session>-<YYYYMMDD>[.<n>].jsonl` に 1 行を足す．上限は [ADR-0040](adr/0040_budget_each_feedback_layer_and_report_runs_over_budget.md) のとおり．読む側は `"event": "Timed"` の行を選び，`layer`（`post_tool_use` か `stop`），`seconds`，`budget_seconds`，`status`（`within_budget` か `over_budget`），`provider`，`ts`（UTC）を読む．ほかの event と知らない項目は無視する．行は監査ログと同じく 7 日で消える．上限を超えても知らせるだけで，止めない．
- チェックのツールはまずエージェントの `PATH` から探す．見つからず，プロジェクトの `flake.nix` が dev shell を宣言していれば，同じタイムアウトとログのまま `nix develop --no-write-lock-file --command ...` で実行する（`flake.lock` は書き込まない）．`PATH` にも dev shell にも無いツールは `Verification unavailable` と報告する．これは失敗ではなく Stop をブロックしないが，成功でもないため，`verify` は 0 以外で終了する．この結果は再利用せず毎回再試行する．dev shell を宣言しているプロジェクトは dev shell に入れる前提なので，nix が dev shell に入る前にエラーで終了した場合（`flake.nix` の評価エラーなど）は失敗として Stop をブロックし，nix の出力をログに残す．この失敗は `dev_shell_failed` として記録し，`missing_tool` と同様に再利用せず検証のたびに再実行する．`flake.nix` が壊れていれば nix がすぐ失敗するので毎回ブロックし，一時的な nix の問題なら `verify --force` なしで次の Stop で解消する．起動前に予算を使い切った場合だけは同じ「利用不可」として扱い，毎回再試行する．

## Stop 時のモデルルール

検証が通ったあと，同じ Stop フックがセッションの変更を `agents/hooks/lint/model-rules/` のモデルルールで採点する．対象は Python，TypeScript，Go，Rust で，コマンド/クエリ命名（M-05），エラーメッセージが操作と対象を示すこと（M-21），既知の欠陥マーカーに除去条件を添えること（M-60）の 3 つに，`agents/AGENTS.md` から移した 5 つ（`function-single-purpose`，`construction-separate-from-execution`，`no-reaching-through-collaborators`，`no-comment-restating-code`，`no-exposed-mutable-collection`）を加えた計 8 つ．[ADR-0021](adr/0021_enforce_prose_rules_with_each_tools_own_checks_that_report_before_they_block.md) を参照．ルールは助言であり，gate には昇格しない（[ADR-0044](adr/0044_remove_coding_guideline_prose_covered_by_model_rules.md)）．止める必要がある規則は，ast-grep の error 規則か linter の検査に言い直す．Delivery に書いた 1 回だけの Stop のブロックは，#245 が指摘の見せ方を決めるまで残る．しきい値は，そのルール自身のフィクスチャで調整したものが 5 つ（M-05 の Python，TypeScript，Rust，M-21 の TypeScript，M-60 の Rust）あり，残り（`AGENTS.md` から移した 5 つを含む．これらはフィクスチャがまだ無い）は開始値の 0.5 のままである（最初の 3 つのフィクスチャは 0.5 で余裕を持って分離する）．少数のフィクスチャへの調整は較正ではないので，言語横断の設計指針は `agents/skills/verification/references/coding_guidelines.md` に置き，`agents/AGENTS.md` はプロセスの 3 行だけを残し，英語成果物の規則は `development-cycle` に置く（[ADR-0044](adr/0044_remove_coding_guideline_prose_covered_by_model_rules.md)）．

- **渡し方．** `results.json` の検証レシートと同じ方式にする．まだ採点していない入力に対する指摘は Stop を 1 回だけブロックし，エージェントに見せる．同じ入力では通知だけにし（`jev-lint: 2 findings · unchanged; not rerun`），二度とブロックしない．Stop の表示はテストの行と同じ形の 1 行で，`jev-lint: 0 findings · 74 subjects · passed · $0.0004 · 4.3s` とする．指摘があれば状態は `advisory`，上限で見送った対象があれば件数は `判定した数/全体` (`2000/2400 subjects`)，実行できなかったときは `jev-lint: skipped · <理由>` と出す．費用はレビュー JSON の `spent.usd` を 2 回のレビューで合計した値である．指摘（ルールの文章は繰り返さず `- rule · file:line`）と「Fix each one, or say why it does not apply.」はブロックの reason にだけ出す．レシートには，あとで時間を測れるよう，リクエスト数，キャッシュ数，秒数，費用も保存する．`stop_hook_active` が立っているときはブロックしないが，そうして見せられなかった指摘は「未提示」として記録し，同じ入力の次の Stop で 1 回だけブロックする．モデルルールが使える時間は，検証が使った分を引いた Stop の残り時間までで，足りなければ実行しない．実行できなかった場合（キルスイッチ，信頼されないリポジトリ，Keychain 項目の欠落，`op` や `jev-lint` の欠落，タイムアウト，0 以外の終了，読めない出力）は 1 行の通知にとどめ，ブロックしない．子プロセスは `/usr/bin/timeout -s TERM -k 5 <予算>` の下で起動する（システムのものを絶対パスで呼び，BSD 版と GNU 版が共通で受け付けるオプションだけを使う）．そのため Claude Code が hook を強制終了しても，予算（最大 60 秒，加えて 5 秒）の内に終わる．`/usr/bin/timeout` が無ければ hook 自身の process group の kill だけになる（ADR-0021）．
- **何を採点するか．** `jev-lint review` には「セッション開始以降すべて」を 1 回で採点するモードがない．`--base <commit>` はそのコミット以降のコミット（`base...HEAD`）を，指定しなければ未コミットの変更と git が追跡していないファイルを採点する（こちらは，登録以降にセッションが変えたファイルだけに限る．最初から dirty で触っていないファイルは送らない．`agents/hooks/lint/model-rules/**/fixtures/**` のルールの例と，`.fixtures` マーカーを置いたディレクトリより下（`furedea/treefmt-config` の formatter の fixture など）は，わざと違反を含むので送らない．どの言語のプロジェクトにも属さないので，Stop のテスト選択からも外す）．そこでフックは両方を実行する．前者にはセッション開始時に `HEAD` が指していたコミット（`baseline.json` に記録．古い記録には無く，その場合は後者のみ）を渡し，後者は常に実行する．1 回の Stop で採点する対象は最大 2000 個で，ファイル単位でまとめて採り，残りはスキップとして報告する．この値は測定による．merge 済みの最大の PR（#201）は 988 個を 60 リクエストで計画し，キャッシュなしの 1 回の実行は 3.41 秒だった（ADR-0021）．判定キャッシュにある対象は数えない．全対象がキャッシュ済みのファイルは常に渡し，1 ファイルも上限に収まらなければ何も送らない．`trusted_owners.json` が信頼しない所有者のリポジトリは，モデルに送らない．`AGENT_MODEL_RULES=off` でルールを止められる．
- **キャッシュ．** `${XDG_STATE_HOME:-~/.local/state}/agent-harness/model-rules/verdicts.json`．全リポジトリとセッションで共有し，隣のロックファイルで直列化する．ルールを黙らせうる信頼された入力なので，そのパスを `secret_path_policy.json` に入れ，パスを名指しするツール呼び出しを拒否する．この guard が見るのは，ツール呼び出しやコマンドが文字どおり名指しするパスだけである．実行時にパスを組み立てるコマンドや，書き込むプログラムは対象外なので，Claude の sandbox にもこのディレクトリへの書き込みを拒否させる（現状は上の「hook だけが書く状態」）．
- **プロセス境界．** `jev-lint review --json --no-config --fail-on error -R <rules> -c <cache> [--base <commit>]` を `op run --environment <id> --` の下で実行し，キーは `op` が注入する．`--no-config` は，リポジトリの `.jev-lint.yaml` がコードの送り先を別のエンドポイントに変えるのを防ぐ．子プロセスに渡す環境変数は `HOME`，`USER`，`LANG`，`LC_ALL`，`XDG_STATE_HOME`，`TMPDIR`，固定値の `GIT_LITERAL_PATHSPECS=1`（git がパスをパターンではなくファイル名として読む），下記の信頼ディレクトリと `/usr/bin:/bin` だけの `PATH` で，`op` にだけサービスアカウントのトークンを加える．トークンもキーも，読まず，表示せず，記録せず，`op` と `jev-lint` の標準エラーは捨てる．先に（キー不要の）`--dry-run` で対象数を数える．
- **起動するプログラム．** `op` はトークンを受け取るため，どちらのプログラムも `PATH` からは探さない．プロジェクトの `bin` やエージェントが書き込めるディレクトリが `PATH` の先頭にあると，偽の `op` がトークンを受け取りうる．どちらも絶対パスで起動し，`/etc/profiles/per-user/<user>/bin`，`/run/current-system/sw/bin`，`/nix/var/nix/profiles/default/bin` からだけ探す．実体のパスが `/nix/store`（読み取り専用で root 所有）の中にあり，root 所有で group と others が書き込めない通常の実行可能ファイルのときだけ使う．それ以外（たとえば Homebrew の `op`）は，Keychain を読む前に `<program> is not trusted (<理由>)` として拒否する．
- **送るもの．** リポジトリ内に実体がある通常ファイルだけを送る．シンボリックリンクと，リンクに置き換わったディレクトリ経由のファイルは送らず，`~/.ssh/config` へのリンクでその内容が送られるのを防ぐ．2 つのレビューとも対象ファイルを明示して渡す（コミット側は `git diff --name-only` から得る）．送らなかったファイルは件数だけを通知し，名前は出さない．

### 新しいマシンの準備

フックには Nix でシステムプロファイルに入れた `jev-lint` と `op`（`jev-lint` は dotfiles が agent-config から入れる．「起動するプログラム」を参照），そして現在のユーザーの macOS Keychain 項目が 2 つ必要．マシンごとに 1 回だけ行う．

1. 1Password で，Environment `jev` とその専用 vault に読み取り専用でアクセスできるサービスアカウントを作る．トークン（`ops_` で始まる）と Environment ID を控える．ID は UUID ではなく，英小文字と数字である．
2. 両方をログインキーチェーンに保存する．値をコマンドラインに書かず，プロンプトに入力すれば，シェル履歴に残らない．`security add-generic-password -a "$USER" -s agent-model-rules-op-token -w` と `security add-generic-password -a "$USER" -s agent-model-rules-op-environment -w`．
3. 値を表示せずに，両方あることを確かめる．`security find-generic-password -a "$USER" -s agent-model-rules-op-token` と，`-s agent-model-rules-op-environment` で同じことをする（`-w` を付けなければ属性だけが出て，値は出ない）．
4. `op` がプロンプト無しでキーを注入できることを，有無だけ表示して確かめる．`OP_SERVICE_ACCOUNT_TOKEN="$(security find-generic-password -a "$USER" -s agent-model-rules-op-token -w)" op run --environment "<id>" -- sh -c 'test -n "$TYPESAFE_API_KEY" && echo present'`．

項目が無ければ，フックは Stop のたびに `Model rules skipped` と報告するだけで，ほかには何もしない．

## フックの判断

- 1 回のツール呼び出しで起動する PreToolUse のプロセスは 1 つである．`pre_tool_use.py <provider>` が，`agents/hooks/rules/pre_tool_use.json` にそのプロバイダについて宣言された検証ステップとガードを順に実行し（Hermes，Pi，dsh はそれぞれのマニフェストに持つ），最初の拒否，なければ最初の確認を答えとする．クラッシュしたガードは拒否する．[ADR-0037](adr/0037_run_pretooluse_hooks_in_one_process_that_stops_at_the_first_denial.md) を参照．
- 拒否は，deny プレフィックス，禁止パターン，危険な Git 操作，シークレットのポリシー，検証登録の欠落，エージェントの読み取り専用の `gh` トークンではできない GitHub への書き込み（代わりに `gh-gw` の形を示す），今のテストを pytest の実行が見る前の Claude による Python の production コードの編集に限る．
- テストのあるプロジェクトで Python のモジュールを Write か Edit で編集するには，同じセッションの pytest の実行が今のテストを見ている必要がある．新しいテストは実装の前に失敗するのを見て，リファクタリングの前には suite が通るのを見ることになる．Bash による production コードの編集は対象外である．[ADR-0043](adr/0043_hold_production_edits_until_a_test_run_has_seen_the_current_tests.md) を参照．
- ファイルツールは書込み禁止パスに書き込まない．一覧は `agents/hooks/rules/write_protected_paths.json` に一度だけ宣言する：ハーネスのルート（`~/.claude`，`~/.codex` など）と，ホストがエージェント用に発行する gh の設定（`~/.config/agent-harness/gh`）．規則を持つ provider はその設定で拒否し，`guard_file.py harness` はすべての provider で拒否する．sandbox のコマンドはこれらを含まない許可リストにだけ書く．作業ディレクトリと一時ディレクトリは許可リストに関係なく書けるため，gh の設定は Claude の `denyWrite` にも入れ，Codex の `guarded` では読み取り専用にする．GitHub のホストと sandbox の中の `gh` はソースで宣言し，トークンの発行と `GH_CONFIG_DIR` はホストが受け持つ．[ADR-0031](adr/0031_own_the_harness_protection_and_agent_github_policy_in_the_source.md) と [ADR-0032](adr/0032_declare_every_write_protected_path_and_trust_a_protected_gh_configuration.md) を参照．
- 承認済みのファミリー内にあって，精密なルールに載っていない形式のコマンド，静的な検査で解読できないコマンド，worktree とセッションの一時ディレクトリのどちらの外にもあるツールの対象は，拒否せずプロバイダの権限プロンプトに回す．[ADR-0006](adr/0006_escalate_unrecognized_command_forms_to_the_provider_prompt.md) を参照．
- スクリプトの実行，インプレースの編集，任意の引数での読み取り専用の調査など，影響をサンドボックスが封じ込めるコマンドは，プロンプトなしで実行する．サンドボックスを越える，または元に戻せない影響だけが確認を求める．[ADR-0009](adr/0009_review_only_commands_that_reach_past_the_sandbox.md) を参照．
- Docker はサンドボックスの外で動くため，読み取り専用の調査だけをプロンプトなしで実行し，それ以外の形式はすべて確認を求める．[ADR-0017](adr/0017_ask_for_every_docker_form_the_allowlist_does_not_list.md) を参照．
- allow prefix が承認した `gh` の呼び出しは，書き方ではなく効果で判定する．ガードは呼び出しをリポジトリ，操作，効果に変換し，`agents/hooks/rules/gh_policy.json` の対象 × 操作の grant と照合する．読み取りとローカルの checkout はどのリポジトリでも実行し，run の成果物のダウンロードは `trusted_owners.json` にある owner のリポジトリでだけ実行する．エージェントの `gh` のトークンは公開リポジトリの読み取りだけができるので，表の `gateway` 節にある書き込みは，それを行う `gh-gw` のコマンドを示して拒否し，GitHub Gateway に該当する操作がなければユーザーに任せる．それ以外の書き込み，分類できない呼び出し，`secret_content_patterns.json` に一致する本文は確認を求める．github.com の remote への `git push` も同じように `gh-gw git push` の形を示して拒否する．どちらの拒否も `gh-gw` が `PATH` にあるときだけ働き，ないときは書き込みは確認を求め，push は Git の規則に従う．[ADR-0038](adr/0038_deny_github_writes_through_gh_and_name_the_gh_gw_form.md) を参照．
- ファイルを書くかプログラムを実行しうる別のコマンドと同じ行の読み取りは確認を求める．そのコマンドが hook の確認後に gh の設定やリモートを書き換えうるからだ．ただし，読み取りが literal な `--repo` でリポジトリを名指しし，`GH_CONFIG_DIR` が gh の設定用に宣言した書込み禁止パスの中にあり，provider の sandbox がコマンドからの書込みを防ぐ（Claude，Codex）なら実行する．[ADR-0032](adr/0032_declare_every_write_protected_path_and_trust_a_protected_gh_configuration.md) を参照．
- `gh-gw` は GitHub への書き込みと private リポジトリの読み取りの唯一の経路である．`gh-gw` はトークンを持たず，型付きの操作を 1 つ [agent-platform](https://github.com/furedea/agent-platform) の GitHub Gateway に送るだけで，Gateway が owner，ブランチ，秘密情報，予算を確認してから実行する．Gateway のソケットは `~/.local/state/agent-platform/run/github-gateway.sock` で，`GITHUB_GATEWAY_SOCKET` がこれを指す．すべての provider の sandbox は `~/.local/state/agent-platform/gateway`（Gateway の書き込み用トークン，mirror，監査ログ）の読み書きと `~/.local/state/agent-platform/run` への書き込みを拒否し，Claude の `allowUnixSockets` と Codex の `unix_sockets` はソケットを許可する．`secret_path_policy.json` も，Gateway の状態を名指しするツール呼び出しと，`run/` 配下へのファイルツールの編集を拒否する．書き込み用トークンを持つのは Gateway だけで，`gh-gw run rerun-failed` に要る `actions:write` もそこにある．
- `furedea-agent` App は `workflows` 権限を持たない．`.github/workflows/**` の変更は，Gateway が push の処理中に本人確認し，短命トークンで push する．Issue から作業を開始するには，まず `agent:run` なしで Issue を作成し，次にラベルだけを編集して本人確認を受ける．その場で本人確認できない場合は，所有者が GitHub 上で作成済みの Issue に `agent:run` を付ける．[GitHub Gateway](../agents/skills/development-cycle/references/github_gateway.md) を参照．
- Antigravity は当面 GitHub に書き込まず，`gh-gw` を使わない．その terminal sandbox は unix ソケットへの `connect` をすべて拒否し，それを許す権限の種類もない．sandbox の外で起動する MCP の窓口を作っても，`git push` と `repo fetch` を sandbox が読めないリポジトリで実行しうる．`gh` は読み取り専用のトークンで公開リポジトリを読み続け，`read_url` のホスト（`api.github.com` と Actions のログのホスト）だけを通す sandbox のプロキシを経由する．Antigravity 自身の `read_url_content` ツールも，これらのホストはプロンプトなしで取得できる．`GH_CONFIG_DIR` は dotfiles の `agy` ラッパーが渡す．[#291 の記録](https://github.com/furedea/agent-config/issues/291#issuecomment-7512724812)を参照．
- `agent-browser` と `agent-desktop` はサンドボックスの外で動き，許可された形式はプロンプトなしで実行する．`file:` と `chrome:` の URL，ターミナル，システム設定，認証情報のアプリは拒否し，ログイン済みのセッションや名前のない対象に届く形式は確認を求める．[ADR-0018](adr/0018_allow_browser_and_desktop_automation_except_named_risky_forms.md) を参照．各サブコマンドは一覧にあるオプションだけを使え，それ以外のオプションは確認を求める．引数はシンボリックリンクをたどって worktree かセッションの一時ディレクトリの中に解決できなければ確認を求める．ブラウザーの daemon が書き込むファイルは，パスを指定しない screenshot を除いて確認を求める．[ADR-0019](adr/0019_resolve_automation_path_arguments_through_symlinks.md) を参照．
- 補助のガードは，静的に判定できるシェルのテキストだけを判定し，残りは確認を求める．[ADR-0015](adr/0015_judge_only_statically_determinable_shell_text_in_the_guards.md) と [ADR-0016](adr/0016_inspect_shell_syntax_in_the_supplementary_command_guards.md) を参照．
- provider 自身の `ask` 接頭辞は，権限を広げるコマンド（取得したコードや固定していないコード，コンテナ，他人のワークスペース，外部のホスト）と，作業を反映し取り消せないコマンド（merge，release，stash drop，remote の変更，シグナル）だけに残す．`ask` ルールは Claude Code の auto mode でも確認を出す．依存の変更（`uv add`，`uv lock --upgrade`，`pnpm add`，`cargo add`，`cargo update`，`go get`，`go mod tidy`，`nix flake update`）は確認のまま残す．年齢制限を外したり別の取得元を指したりする設定を，ガードがすべて見ることはできないため．
- `rm` は，ワークツリーとセッション自身の一時ディレクトリ（`CLAUDE_TMPDIR`，または `/tmp/claude-<uid>` のような `TMPDIR` が示すもの．共有の `/tmp`，`/var/tmp`，macOS のユーザー共通の一時ディレクトリは除く）の中のファイルなら確認なしで走る．Git のメタデータ，それ以外のパス（親ディレクトリのリンクをたどって解決する），実行時にしか決まらないパス，xargs の引数，拒否の接頭辞にない再帰の形，列挙したシェル組み込み（`echo`，`test`，`pwd` など）以外のプログラムと並んだ `rm`（先に作業ディレクトリを変えたりリンクを作ったりしうる）はコマンドガードが確認を求める．PATH で解決した `rm`・ラッパーが root 所有のシステムのプログラムでないとき，継承したシェル関数や `BASH_ENV` があるとき，git とディスク上の `.git` でワークツリーの判断が食い違うときも確認する．
