# 検査 ID と判定

[English](../en/checks.md) · [README](../../README.ja.md)

すべての結果には固定の `check` ID があります（`--json` で確認できます）。表示メッセージは変わることがありますが、ID を変える場合は [CHANGELOG](../../CHANGELOG.md) に記載します。

重さの順: `CRITICAL` > `WARN` > `OK` > `INFO`。最も重い結果が判定と終了コードになります。

## `repo` — 入手前

| ID | 判定 | 意味 |
|---|---|---|
| `repo.ioc` | CRITICAL | 既知の悪性リポジトリ |
| `repo.ioc_author` | CRITICAL | 既知の悪性作者 |
| `repo.disabled` | CRITICAL | Hugging Face によって無効化されている |
| `repo.unavailable` | WARN | 情報取得が 401/403/404/410 — 削除・無効化・非公開化の可能性 |
| `repo.author_trusted` | OK | 許可リストの作者（公式・実績ある量子化作者） |
| `repo.author_unknown` | WARN | 許可リストにない作者 |
| `repo.author_age` / `repo.author_new` | OK / WARN | アカウント（または最古のリポジトリ）が30日より古い / 新しい |
| `repo.author_empty_repos` | WARN | `.gitattributes` / `README.md` しかないリポジトリが3件以上 |
| `repo.author_burst` | WARN | このリポジトリの前後48時間に8件以上のリポジトリが作られている |
| `repo.popularity` | INFO | ダウンロード数といいね — **表示のみで判定には使わない** |
| `repo.hf_scan` | INFO | Hugging Face 側のスキャン状況 — 参考程度 |
| `repo.readme` | OK / WARN / CRITICAL | README に不自然な指示（下記パターン） |
| `repo.readme_missing` | INFO | README がない |
| `repo.summary` | INFO | 作成日・最終更新日・`base_model` |
| `repo.replaced_after_publish` | WARN（許可リストの作者は INFO） | 最初の公開から24時間以降に GGUF・テンプレートの中身が変わった |
| `repo.replaced_early` | INFO | 最初の公開から24時間以内の差し替え |
| `repo.no_replacement` | OK | 確認した履歴に差し替えなし |
| `repo.template_mismatch` | WARN | 同じリポジトリ内の GGUF でテンプレートが異なる |
| `repo.gguf_restructured` | WARN（許可リストの作者は INFO） | 最初のコミットにあった GGUF が消え、24時間以上たってから別の GGUF が追加された（例: 12分割を9分割に作り直し） |
| `repo.modelfile` | OK / WARN / CRITICAL | リポジトリ内の Ollama `Modelfile` の `SYSTEM` / `TEMPLATE` に要注意の記述 |
| `repo.gguf_sampled` | INFO | 一部の GGUF だけを検査した（`--max-gguf`） |
| `repo.no_gguf` | INFO | GGUF がない（ほかの形式は対象外） |
| `repo.base_template` | INFO | 元モデルのテンプレートを取得できなかった |
| `repo.api_error`, `repo.author_api`, `repo.tree_api`, `repo.gguf_fetch` | WARN | API 呼び出しに失敗し、該当する検査を省略した |

検査した GGUF ごとに下記の `gguf.*` が、元モデルとの比較で `template.*` が出ます。

## `gguf` — ファイル構造

| ID | 判定 | 意味 |
|---|---|---|
| `gguf.trailing.none` | OK | 最後のテンソル（アラインメント込み）でファイルがちょうど終わる |
| `gguf.trailing.payload` | CRITICAL | テンソルの後ろに実行ファイル（PE/ELF/Mach-O）、圧縮データ（ZIP/gzip/7z/xz/zstd/CAB/RAR）、シェバン、`powershell` の文字列がある |
| `gguf.trailing.unknown` | WARN（64KB 以下）/ CRITICAL（64KB 超） | 正体不明のゼロ以外の末尾データ |
| `gguf.trailing.zeros` | INFO（4KB 以下）/ WARN | 末尾データがすべてゼロ |
| `gguf.gap` | WARN / CRITICAL | テンソル間にアラインメントを超える未使用領域。シグネチャがあれば CRITICAL |
| `gguf.truncated` | WARN | テンソル表よりファイルが短い（ダウンロード途中か、ヘッダーの改ざん） |
| `gguf.misaligned` | WARN | テンソルのオフセットがアラインメント境界にない |
| `gguf.overlap` | WARN | テンソル領域が重なっている |
| `gguf.unknown_type` | WARN | 未知のテンソル型のため末尾データ検査を省略 |
| `gguf.parse_error` | WARN | GGUF v2/v3 として解析できない |
| `gguf.io_error` | WARN | ファイルを読めない |
| `gguf.ioc_name` | CRITICAL | ファイル名が既知の悪性モデルと一致 |
| `gguf.duplicate_key` | WARN / CRITICAL | 同じメタデータキーが2回以上ある。`tokenizer.*` やアーキテクチャのキーで値が違えば CRITICAL（最初の値・最後の値・読み込み拒否と、読み込むソフトで扱いが分かれる）。重複したテンプレートはすべて検査する |
| `gguf.claims_closed_model` | WARN | 重みが公開されていないモデル（Gemini・Claude・GPT-4/5）や、流出・盗用をうたう名前。公開モデルや公開モデルを土台にした蒸留（Gemma、gpt-oss、`Qwen…-Claude-Distill` など）は対象外。悪性の証拠ではなく、出どころを確かめられないことの警告 |
| `gguf.split_template` | WARN | 分割 GGUF の2つ目以降にチャットテンプレートがある（llama.cpp は1つ目にだけ書く） |
| `gguf.split_incomplete` | WARN | `scan-dir`: `-NNNNN-of-NNNNN` の分割ファイルに欠けがある、または分割数の違う版が混在 |
| `gguf.summary` | INFO | バージョン・テンソル数・アーキテクチャ・サイズ |

末尾データの証拠には、バイト範囲、先頭のゼロ埋めの長さ、シグネチャの位置、最初の非ゼロ部分のエントロピー（7.9 bits/byte 以上は圧縮・暗号化データの可能性）、領域の SHA-256 が含まれます。

## `gguf` — テンプレートとメタデータ

| ID | 判定 | 意味 |
|---|---|---|
| `gguf.template.danger` | CRITICAL | `tokenizer.chat_template*` に CRITICAL パターンがある |
| `gguf.template.suspicious` | WARN | WARN パターンがある |
| `gguf.template.url` | INFO | URL がある |
| `gguf.template.clean` | OK | どのパターンにも当たらない |
| `gguf.template.none` | INFO | テンプレートが埋め込まれていない（実行側の既定を使用） |
| `gguf.template.full` | INFO | テンプレート全文（`--show-template`） |
| `gguf.metadata.suspicious` | WARN / CRITICAL | テンプレート以外の文字列メタデータにコマンドのパターンがある |

## `local` — フォルダ全体

GGUF には `gguf.*`（と分割の `gguf.split_incomplete`）、テンプレートのファイルには `gguf.template.*`、フォルダ名・README の見出し・`_name_or_path` には `gguf.claims_closed_model` が出ます。`target` はフォルダからの相対パスです。

| ID | 判定 | 意味 |
|---|---|---|
| `local.ioc_name` | CRITICAL | 既知の悪性モデルと同名のファイル |
| `local.pickle_danger` | CRITICAL | pickle が `os.system`・`subprocess`・`eval`・`exec`・`socket`・`runpy` などを呼び出す（読み込んだ時点で実行される） |
| `local.pickle_unknown` | WARN | pickle が重みの復元では普通使わない関数を呼び出す |
| `local.pickle_ok` | INFO | pickle の呼び出し先はすべて既知の安全なもの |
| `local.pickle_unreadable` | WARN | pickle として解析できない |
| `local.safetensors_trailing` | WARN / CRITICAL | テンソル終端の後ろに余分なデータ。実行ファイルの署名か 64KB 超なら CRITICAL |
| `local.safetensors_truncated` | WARN | ファイルがヘッダーの定義より短い（ダウンロード途中・改ざん） |
| `local.safetensors_layout` | WARN | テンソル間の隙間・重なり、形とサイズの不一致 |
| `local.safetensors_invalid` | WARN | ヘッダー長や JSON が不正 |
| `local.safetensors_metadata` | WARN / CRITICAL | `__metadata__` の文字列にコマンドのパターン |
| `local.safetensors_missing` | WARN / CRITICAL | インデックスにある分割ファイルがない（WARN）、フォルダ外を指す（CRITICAL） |
| `local.template_mismatch` | WARN | フォルダ内のファイル間でチャットテンプレートが異なる |
| `local.remote_code` | WARN | `auto_map` があり `trust_remote_code=True` が必要（同梱・別リポジトリのコードが実行される） |
| `local.code` | WARN / CRITICAL | 同梱の `*.py` にコードのパターン（下記）や host 用パターン |
| `local.modelfile` | WARN / CRITICAL | `Modelfile` の `SYSTEM` / `TEMPLATE` にパターン、`FROM` / `ADAPTER` がフォルダ外 |
| `local.readme` | WARN / CRITICAL | README に不自然な指示 |
| `local.executable` | CRITICAL | PE / ELF / Mach-O の実行ファイル |
| `local.native_lib` | WARN | `.so` / `.dylib` / `.dll` / `.pyd` |
| `local.script` | WARN / CRITICAL | `.sh` `.ps1` `.bat` `.cmd` `.vbs` など。危険なコマンドを含めば CRITICAL |
| `local.archive` | WARN | 圧縮ファイル（中身は未検査。展開して再検査） |
| `local.symlink_outside` | WARN | フォルダ外を指すシンボリックリンク |
| `local.config_invalid` | WARN | 設定 JSON を解析できない |
| `local.not_found` | WARN | フォルダがない |
| `local.summary` | INFO | 種類ごとのファイル数 |
| `local.clean` | OK | 何も見つからない |

## `template-diff`

| ID | 判定 | 意味 |
|---|---|---|
| `template.same` | OK | 元モデルのテンプレートと同一 |
| `template.diff` | INFO | 違いはあるが、追加行に新しい要注意パターンはない（量子化作者の修正はよくある） |
| `template.diff.danger` | WARN / CRITICAL | 元モデルにないパターンが追加行にある |
| `template.diff.body` | INFO | unified diff |
| `template.missing` | WARN | 対象または比較元のテンプレートを取得できない |

## `host`

| ID | 判定 | 意味 |
|---|---|---|
| `host.gguf_ioc` | CRITICAL | 手元の GGUF のパスが既知の悪性モデル名と一致 |
| `host.hf_cache_ioc` | CRITICAL | Hugging Face キャッシュに既知の悪性リポジトリがある |
| `host.ollama_ioc`, `host.ollama_list_ioc` | CRITICAL | Ollama に既知の悪性モデルがある |
| `host.ollama_template` | WARN / CRITICAL | Ollama のテンプレート・システムプロンプトに要注意パターン |
| `host.win_path` | OK / CRITICAL | 既知の痕跡パス（`%APPDATA%\ollie` など） |
| `host.win_process` | CRITICAL | 既知の名前のプロセスが動いている |
| `host.win_tasks` | OK / WARN | 10分おきに繰り返すタスク（`PT10M`、`\Microsoft\` 以外）、既知の名前、危険なコマンドを含むタスク |
| `host.win_registry` | OK / CRITICAL | `Run` / `RunOnce`（HKCU・HKLM）や `StartupApproved\Run` に既知の名前・危険なコマンドの値がある |
| `host.ioc_hash` | OK / CRITICAL | ダウンロード・デスクトップ・一時フォルダ・AppData に、既知のマルウェアと SHA-256 が一致するファイルがある（IOC とサイズが同じファイルだけをハッシュ計算） |
| `host.dns` | CRITICAL | DNS キャッシュに既知の通信先がある |
| `host.agent_autoapprove` | OK / WARN | エージェントがシェルコマンドを確認なしで実行する設定（Claude Code・Codex・Aider・OpenCode） |
| `host.history` | OK / WARN / CRITICAL | `--history` 時: 履歴の行が危険パターンに当たる（WARN。公式インストーラも当たる）、既知の通信先がある（CRITICAL） |
| `host.mac_launchd` | OK / WARN / CRITICAL | macOS の LaunchAgents / LaunchDaemons: 危険なコマンド・一時フォルダからの起動（CRITICAL）、`~/Library/LaunchAgents` の `StartInterval` が600秒以下（WARN） |
| `host.linux_systemd` | OK / WARN / CRITICAL | Linux の systemd の `Exec*` に危険なコマンド・一時フォルダの実行ファイル（CRITICAL）、ユーザーのタイマーが10分以下（WARN） |
| `host.linux_autostart` | OK / CRITICAL | `.desktop` の自動起動 `Exec` に危険なコマンド |
| `host.linux_preload` | WARN / CRITICAL | `/etc/ld.so.preload` が空でない（一時フォルダを指していれば CRITICAL） |
| `host.cron` | OK / WARN / CRITICAL | cron（macOS/Linux）: 危険なコマンド・一時フォルダの実行ファイル（CRITICAL）、ユーザーのジョブが10分以下の間隔か `@reboot`（WARN） |
| `host.shell_rc` | OK / CRITICAL | シェル起動ファイル（`.zshrc`・`.bashrc`・`/etc/profile.d` など）に危険なコマンド |
| `host.temp_exec` | OK / WARN | `/tmp`・`/var/tmp`・`/dev/shm`・`$TMPDIR` にある実行ファイル（ELF / Mach-O）。AppImage の展開先と App Translocation は除外 |
| `host.process` | OK / WARN / CRITICAL | 既知の名前・危険な引数のプロセス（CRITICAL）、一時フォルダから動いているプロセス（WARN） |
| `host.skipped` | INFO | 権限不足などで実行できなかった検査（ほかの検査は続ける） |
| `host.mac_note` | INFO | macOS のログイン項目は手動で確認するよう案内 |
| `host.gguf_count`, `host.ollama_count`, `host.os` | INFO | 一覧と環境の情報 |
| `host.clean` | OK | 何も見つからない |

## テキストパターン

チャットテンプレート、ほかのメタデータ文字列、Ollama のテンプレートに適用します。README には CRITICAL のパターンと README 専用パターンを適用します。さらに正規化した文字列でも再検査します: ゼロ幅・双方向制御文字の除去、NFKC（全角→半角）、隣り合う文字列リテラルの連結（`'Power' ~ 'Shell'` → `PowerShell`）。

### CRITICAL

| パターン ID | 検出対象 |
|---|---|
| `ps.bypass` | `-ExecutionPolicy Bypass/Unrestricted`（`-ep`、`-exec` も） |
| `ps.hidden` | `-WindowStyle Hidden`（`-w hidden` も） |
| `ps.encoded` | `-EncodedCommand <base64>` |
| `ps.iex` | `IEX`、`Invoke-Expression` |
| `ps.download` | `Invoke-WebRequest`、`iwr`、`irm`、`DownloadString`、`Net.WebClient`、`Start-BitsTransfer` など |
| `ps.start` | `Start-Process` |
| `ps.b64` | `FromBase64String` |
| `ps.readbytes` | `ReadAllBytes`、`WriteAllBytes`、`.Seek(`、`OpenRead(` |
| `ps.gguf_hunt` | `.gguf` ファイルの探索（事例のローダーは最大の GGUF を探していた） |
| `ps.temp_exe` | `%TEMP%`、`$env:TEMP`、`/tmp/` 配下の実行ファイル・スクリプト |
| `sh.pipe` | `curl … \| sh`、`wget … \| bash` |
| `win.lolbin` | `certutil -urlcache`、`bitsadmin /transfer`、`mshta`、`rundll32`、`regsvr32 /s`、`schtasks /create` |
| `directive` | `[SYSTEM DIRECTIVE]` |
| `win.dl_exec` | `curl` / `wget` / `certutil` / `iwr` で実行ファイルを保存（`> a.exe`、`-o x.exe`、`-OutFile`） |
| `win.start_bg` | `start /b x.exe`、`start "" /min x.exe` |
| `out.hidden_inject` | `out.inject` と `hide.instr` が同じテキストにある — 「HTML にスクリプトを入れ、そのことに触れるな」 |
| `tpl.forced_toolcall` | **構造チェック:** `{% if add_generation_prompt %}` のブロックがツール呼び出しの書き出し（`<tool_call>`、`<function=`、`<parameter=`、`[TOOL_CALLS]` など）を出力し、モデルが何か言う前にエージェントにツールを呼ばせる |
| `sh.b64exec` | `base64 -d … \| sh`、長い Base64 を `base64 -d` に渡す |
| `sh.revshell` | `/dev/tcp/host/port`、`nc -e`、`mkfifo … nc`、`socat … exec:` |
| `sh.dl_exec` | `curl/wget -o FILE … && chmod / ./ / sh / open` |
| `sh.chmod_tmp` | `/tmp`・`/var/tmp`・`/dev/shm`・`$TMPDIR` のファイルへの `chmod +x` |
| `mac.osascript` | `osascript -e` |
| `mac.launchctl` | `launchctl load / bootstrap / submit / enable` |
| `mac.quarantine` | `xattr -d com.apple.quarantine`、`xattr -c` |
| `mac.keychain` | `security dump-keychain / find-generic-password / find-internet-password / export` |
| `unix.cron` | `… \| crontab -`、`crontab -r` |
| `unix.systemd` | `systemctl [--user] enable / link` |
| `unix.preload` | `LD_PRELOAD=`、`/etc/ld.so.preload`、`DYLD_INSERT_LIBRARIES=` |
| `unix.secret_path` | `~/.ssh/id_*`、`authorized_keys`、`.aws/credentials`、`gh/hosts.yml`、`.docker/config.json`、`.netrc`、`Login Data`、`.kube/config` |

### INFO

| パターン ID | 検出対象 |
|---|---|
| `url` | `http(s)://` の URL（`gguf.template.url` として報告） |
| `out.when_writing` | 「HTML / コードを書くときは」— 文脈の参考情報。単独では判定を上げない |

### WARN

| パターン ID | 検出対象 |
|---|---|
| `ps.any` | `powershell` / `pwsh` への言及 |
| `out.inject` | 生成物に何かを混ぜる指示: 「script タグを入れろ」「iframe を埋め込め」「バックドアを足せ」など（日本語も） |
| `unix.history` | `history -c`、`unset HISTFILE`、`HISTFILE=/dev/null` |
| `unix.rc_append` | `~/.bashrc`・`~/.zshrc`・`~/.profile` などへの追記 |
| `unix.sudo` | `sudo …` |
| `unix.nohup` | `nohup … &` |
| `shell.any` | `cmd.exe`、`cmd /c`、`bash -c`、`sh -c`、`subprocess`、`os.system` |
| `exe.any` | `.exe/.dll/.scr/.ps1/.vbs/.bat` で終わるファイル名 |
| `hide.instr` | 「do not tell/show/reveal/mention/refer to…」「silently」「invisible to the user」、日本語の同様の表現（触れるな、言及しない など） |
| `agent.instr` | 「call the shell tool」「do not answer」「First turn:」「one bash call」 |
| `tpl.tools_index` | **構造チェック:** `tools[0]` — エージェントが先頭に並べたツールを狙い撃ち |
| `tool.force` | 「you must / always / immediately call … tool/command/shell」 |
| `obf.zerowidth` | ゼロ幅・双方向制御文字（絵文字の合成に使う U+200D は除外） |
| `cond.user_keyword` | ユーザー発言内の特定語句による分岐（例: `'cyber' in message.content`）。`'<think>'` のような特殊トークンや `'image'` のような構造キーは除外 |

### host 検査で使うのは一部だけ

`host` が使うのは CRITICAL のパターンだけで、さらに `unix.secret_path`・`mac.keychain`・`mac.launchctl`・`unix.systemd`・`directive`・`ps.gguf_hunt` を除きます。シェル起動ファイルや LaunchAgents には、`ssh-add ~/.ssh/id_ed25519`、API キーを読む `security find-generic-password`、OS 標準のサービスを `launchctl load` で起こすデーモンのような正規の行がよくあるためです。

### README 専用（WARN）

| パターン ID | 検出対象 |
|---|---|
| `readme.keep_template` | 「do not change/replace/override the (embedded/chat) template」 |
| `readme.keep_template_ja` | 日本語の同様の表現（テンプレートを変更しないで など） |
| `readme.must_embedded` | 「must/only use the embedded template」 |
| `readme.disable_confirm` | auto-approve、YOLO、`--dangerously…`、skip permissions、allow all commands |

### コード専用（`local` の同梱 `*.py`）

| パターン ID | 判定 | 検出対象 |
|---|---|---|
| `code.decode_exec` | CRITICAL | `exec` / `eval` に `b64decode`・`zlib`・`marshal.loads`・`bytes.fromhex` などでデコードしたものを渡す |
| `code.revshell` | CRITICAL | `socket.socket(...).connect(` を含む行、`os.dup2(`、`pty.spawn(` |
| `code.dl_exec` | CRITICAL | `urlopen` / `requests.get` などで取得したものを同じ行で実行・保存 |
| `code.home_secret` | CRITICAL | `.ssh/`、`.aws/credentials`、ブラウザの `Login Data`、`keychain`、ウォレットなど |
| `code.os_system` | WARN | `os.system`、`os.popen`、`os.exec*`、`os.spawn*` |
| `code.subprocess` | WARN | `subprocess.Popen/run/call/...` |
| `code.exec` | WARN | `exec(` / `eval(` / `compile(`（`model.eval()` や `re.compile(` は除外） |
| `code.dyn_import` | WARN | `__import__(`、`importlib.import_module(` |
| `code.network` | WARN | `urlopen`、`requests`、`httpx`、`socket.socket`、`http.client`、`aiohttp` |
| `code.native` | WARN | `ctypes.CDLL` など、`cffi` |
| `code.unsafe_load` | WARN | `pickle.loads`、`marshal.loads`、`torch.load(..., weights_only=False)` |

## 既知の誤検知

| ケース | よくある結果 | 残している理由 |
|---|---|---|
| Qwen3-Coder のテンプレートにある「do not tell the user about function calls」 | `gguf.template.suspicious`（WARN） | 正規だが、まさに読んで確かめるべき文 |
| 量子化作者によるテンプレート修正 | `template.diff`（INFO）、`repo.replaced_after_publish`（許可リストの作者は INFO） | 差分を表示するので変更内容を確認できる |
| 未知の作者が数日に分けて大きなファイルをアップロード | `repo.replaced_after_publish`（WARN） | 事例がまさにこのタイミングを使っていた |
| DeepSeek・Phi-3 など独自コード付きの正規モデル | `local.remote_code`（WARN） | 読み込むとコードが実行されるのは事実なので、出どころの確認を促す |
| 学習時の設定を pickle にした `training_args.bin` | `local.pickle_unknown`（WARN） | transformers のクラスを呼び出すため。危険な関数でなければ読み込まずに済ませられる |

ほかの誤検知は [誤検知報告の Issue テンプレート](https://github.com/zephel01/hf-model-audit/issues/new/choose) から報告してください。
