# コマンドリファレンス

[English](../en/usage.md) · [README](../../README.ja.md)

```
hf-model-audit [--version] <command> [options]
```

| コマンド | 段階 | 用途 |
|---|---|---|
| [`repo`](#repo) | 入手前 | Hugging Face のリポジトリを読み取り専用 API で検査 |
| [`gguf`](#gguf) | 入手後 | 手元の GGUF ファイルを検査（複数可） |
| [`scan-dir`](#scan-dir) | 入手後 | フォルダ配下の GGUF をすべて探して検査 |
| [`template-diff`](#template-diff) | 比較 | チャットテンプレートを元モデルと比較 |
| [`host`](#host) | 端末側 | この端末にある既知の悪性モデルと痕跡を確認 |

## 共通オプション

すべてのコマンドで使えます。

| オプション | 説明 |
|---|---|
| `--json` | テキストの代わりに JSON で出力（[形式](json-output.md)） |
| `-v`, `--verbose` | `INFO` の結果もすべて表示 |
| `--no-color` | 色を付けない（`NO_COLOR=1` でも同じ） |
| `--ioc FILE` | 同梱の IOC にマージする追加 JSON。複数指定可（[形式](ioc.md)） |

## `repo`

```bash
hf-model-audit repo <owner/name | https://huggingface.co/owner/name> [options]
```

リポジトリのメタデータ、作者のプロフィールとモデル一覧、README、ファイル一覧、コミット履歴を取得します。GGUF は HTTP Range で**ヘッダーだけ**を取得し（通常 1ファイル 2〜8MB）、テンプレートと本来のファイルサイズを確認します。

| オプション | 既定値 | 説明 |
|---|---|---|
| `--revision REV` | `main` | 検査するブランチ・タグ・コミット |
| `--max-gguf N` | `6` | ヘッダーを取得する GGUF の数。小さいファイルと大きいファイルから順に選びます。`0` で全件 |
| `--tail-limit SIZE` | `64M` | リモートで走査する末尾データ量の上限（`K`/`M`/`G` 指定可） |
| `--no-base` | なし | モデルカードの `base_model` とのテンプレート比較をしない |
| `--show-template` | なし | テンプレート全文と元モデルとの差分を表示（`-v` も有効になる） |
| `--trusted FILE` | — | 追加の許可リスト JSON。複数指定可（[形式](ioc.md#許可リスト)） |

所要時間の目安は `HF_TOKEN` ありで 5〜15 秒です。トークンなしだと Hugging Face が `429` を返すことがあり、その場合は `retryAfter` の秒数だけ待ちます。

## `gguf`

```bash
hf-model-audit gguf <file.gguf> [<file.gguf> ...] [options]
```

| オプション | 既定値 | 説明 |
|---|---|---|
| `--show-template` | なし | 埋め込まれたチャットテンプレートをすべて全文表示 |
| `--tail-limit SIZE` | 無制限 | 走査する末尾データ量の上限 |

ヘッダーとテンソル表だけを読み、最後のテンソルより後ろの領域（とテンソル間の説明のつかない隙間）を走査します。ファイル名が既知の悪性モデルと一致した場合は、中身に問題がなくても `CRITICAL` になります。

## `scan-dir`

```bash
hf-model-audit scan-dir <dir> [<dir> ...] [--tail-limit SIZE]
```

`*.gguf` を再帰的に探し（`node_modules`、`.git`、仮想環境などは除外）、それぞれに `gguf` 検査を実行します。分割ファイル（`-00001-of-00012.gguf` など）の欠けや、分割数の違う版の混在も確認するので、大きなトレントの確認に使えます。`--json` ではレポートの配列を出力します。

## `local`

```bash
hf-model-audit local <folder> [<folder> ...] [--show-template] [--tail-limit SIZE]
```

ダウンロード済みのモデルフォルダを丸ごと検査します。Hugging Face 以外の入手元（トレント、ミラー、ZIP の展開先）や、`huggingface-cli download` の保存先、HF キャッシュの `snapshots/<rev>` に使えます。通信はしません。

| オプション | 既定値 | 説明 |
|---|---|---|
| `--show-template` | なし | 見つけたチャットテンプレートをすべて全文表示 |
| `--tail-limit SIZE` | 無制限 | GGUF / safetensors の末尾データを走査する上限 |

対象: GGUF（`gguf` と同じ検査と分割の欠け）、safetensors（ヘッダー・末尾データ・欠け・`__metadata__`・インデックス）、pickle 形式（`.bin` `.pt` `.pth` `.ckpt` `.pkl` `.pickle` `.joblib`。呼び出す関数を静的に列挙し、展開はしない）、テンプレート（`*.jinja`、`tokenizer_config.json`、`chat_template.json`）、`auto_map`（`trust_remote_code`）、同梱の `*.py`、`Modelfile`、README、想定外のファイル（実行ファイル・ネイティブライブラリ・スクリプト・圧縮ファイル）、フォルダ外へのシンボリックリンク（HF キャッシュの `snapshots` → `blobs` は正常として扱う）。`.git`、`node_modules`、仮想環境は除外します。

使い方の流れは [manual.md](manual.md#5-入手後-モデルフォルダを丸ごと調べるlocal) を見てください。

## `template-diff`

```bash
hf-model-audit template-diff <target> --base <base>
```

`<target>` と `<base>` には次のどれでも指定できます。

- ローカルの `.gguf`（`tokenizer.chat_template` を使用）
- ローカルの `.jinja` / `tokenizer_config.json` / `chat_template.json`
- Hugging Face のリポジトリ（`owner/name`）— GGUF メタデータ、`chat_template.jinja`、`tokenizer_config.json`、`chat_template.json` の順に探します

一致すれば `OK`、違いがあれば `INFO`、**元モデルに対して追加された行**に元モデルにない要注意パターンがあれば `WARN` / `CRITICAL` です。unified diff は常に表示します。

## `host`

```bash
hf-model-audit host [--root DIR ...] [--no-walk] [--deep] [--history] [--tail-limit SIZE]
```

| オプション | 既定値 | 説明 |
|---|---|---|
| `--root DIR` | ホーム + 既知の置き場 | GGUF を探すフォルダ。複数指定可 |
| `--no-walk` | なし | 既知のモデル置き場だけを見る（速い） |
| `--deep` | なし | 見つけた GGUF すべてに `gguf` 検査を実行 |
| `--tail-limit SIZE` | `512M` | `--deep` 時に1ファイルあたり走査する末尾データ量の上限 |
| `--history` | なし | シェル履歴（zsh / bash / fish / PowerShell PSReadLine）も検査。表示するのは該当した行だけ |

既知のモデル置き場: Hugging Face キャッシュ（`$HF_HUB_CACHE`、`$HF_HOME/hub`）、LM Studio（`~/.lmstudio/models`、`~/.cache/lm-studio/models`）、llama.cpp キャッシュ、GPT4All、Jan、Ollama（`$OLLAMA_MODELS`、`~/.ollama/models`、`/usr/share/ollama/.ollama/models`）。

OS ごとの検査（すべて読み取りのみ）:

| OS | 検査対象 |
|---|---|
| 全 OS | ダウンロード・デスクトップ・一時フォルダ・AppData の既知マルウェアの SHA-256（サイズで絞り込み）。エージェントの自動承認設定: Claude Code（`~/.claude/settings*.json` の `bypassPermissions`、`Bash(*)`）、Codex（`~/.codex/config.toml` の `approval_policy = "never"`、`danger-full-access`）、Aider（`yes-always`）、OpenCode（`permission.bash = allow`）。`--history` 時はシェル履歴 |
| Windows | 既知の痕跡パス、`Run`・`RunOnce`・`StartupApproved` の `reg query`、`tasklist`、`Get-ScheduledTask`（PowerShell 経由）、`ipconfig /displaydns` |
| macOS | `~/Library/LaunchAgents`、`/Library/LaunchAgents`、`/Library/LaunchDaemons`（`com.apple.*` は除外）、`crontab -l` と `/etc/crontab`、シェル起動ファイル、`/tmp`・`/private/tmp`・`/var/tmp`・`$TMPDIR` の実行ファイル（Mach-O/ELF）、実行中のプロセス（`ps`） |
| Linux | systemd のユニットとタイマー（ユーザー: `~/.config/systemd/user`、システム: `/etc/systemd/system`）、`crontab -l`・`/etc/crontab`・`/etc/cron.d`・`/var/spool/cron`、`~/.config/autostart` と `/etc/xdg/autostart`、シェル起動ファイルと `/etc/profile.d`、`/etc/ld.so.preload`、`/tmp`・`/var/tmp`・`/dev/shm` の実行ファイル、`/proc` のプロセス |

常駐設定の判定:

- **CRITICAL** — コマンドが危険パターン（ダウンロードして実行、リバースシェル、Base64 をデコードしてシェルへ、隔離属性の削除など）に当たる、常駐設定が一時フォルダのものを起動する、既知の名前・通信先がある。
- **WARN** — 正規のことも多い弱い根拠: ユーザーの cron・systemd タイマー・`~/Library/LaunchAgents` の `StartInterval` が10分以下の間隔で繰り返す、ユーザーの crontab の `@reboot`、一時フォルダに置かれた実行ファイル、`/tmp` から動いているプロセス。
- システム全体の cron・タイマー・`/Library/LaunchDaemons` は、頻度だけでは警告しません（ディストリビューションや管理・仮想化ソフトが10分おきの `sysstat` などを標準で入れているため）。
- macOS のログイン項目（バックグラウンド項目）は管理者権限なしでは読めません。システム設定 → 一般 → ログイン項目 で目視してください。

> [!NOTE]
> `host` は何も削除・停止しません。痕跡が見つかったら証拠として残し、[インシデント対応](incident-response.md) に従ってください。

## 環境変数

| 変数 | 用途 |
|---|---|
| `HF_TOKEN` / `HUGGING_FACE_HUB_TOKEN` | Hugging Face API トークン（読み取り権限で十分）。なければ `$HF_HOME/token` を使用 |
| `HF_ENDPOINT` | 別の Hub エンドポイント（ミラー、自前ホスト） |
| `HF_HOME`, `HF_HUB_CACHE` | `host` が見る Hugging Face キャッシュの場所 |
| `OLLAMA_MODELS` | `host` が見る Ollama モデルの場所 |
| `NO_COLOR` | 色を付けない |

## 終了コード

| コード | 意味 |
|---|---|
| 0 | 最も重い結果が `OK` / `INFO` |
| 1 | 最も重い結果が `WARN` |
| 2 | 最も重い結果が `CRITICAL` |
| 3 | エラー（通信・API・中断） |

複数ファイルの場合は最も大きいコードを返します。
