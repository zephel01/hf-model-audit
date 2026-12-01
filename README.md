# hf-model-audit

Hugging Face / GGUF モデルを **入手前・入手後・端末側** の3段階でチェックする、読み取り専用のコマンドラインツールです。

2026年11月、「検閲なし（uncensored / abliterated）」をうたう GGUF モデルにマルウェアや隠し指示が仕込まれていた事例（Malspark / Corgea 報告）を受けて、解説記事のチェックリストを自動化するために作りました。

- 解説記事: [「検閲なし」ローカルLLMにマルウェア。Hugging Faceのモデルで騙されないためのチェックリスト](https://note.com/zephel01/n/n7019ed2d0e1d)

> [!IMPORTANT]
> 自動判定は補助です。`OK` でも安全の保証ではなく、`WARN` でも危険とは限りません。
> 最後の防御は **エージェントのコマンド実行を「毎回確認」にすること** と **テンプレートの全文を自分で読むこと** です。

## 特徴

- **依存ゼロ**（Python 3.10 以上の標準ライブラリのみ）
- **ダウンロード前に GGUF を検査**: HTTP Range でヘッダーだけ取得し、テンプレートと「テンソル終端 vs ファイルサイズ」を照合します。数GBのモデルでも数MBの通信で済みます
- **末尾データを全体走査**: 詰め物（ゼロ埋め）の後ろに隠した実行ファイルも見つけます（末尾数KBだけを見る方法では見逃す手口）
- **読み取り専用**: ファイル削除・プロセス停止・タスク削除は一切しません（痕跡は消さずに記録するのが原則）
- 終了コードで CI やスクリプトに組み込めます: `0`=OK / `1`=WARN / `2`=CRITICAL / `3`=エラー

## インストール

```bash
pipx install git+https://github.com/zephel01/hf-model-audit
# または
pip install git+https://github.com/zephel01/hf-model-audit
```

インストールせずに使う場合:

```bash
git clone https://github.com/zephel01/hf-model-audit && cd hf-model-audit
PYTHONPATH=src python -m hf_model_audit --help
```

Hugging Face API は未ログインだとレート制限が厳しいため、`HF_TOKEN` の設定をおすすめします（読み取り権限のトークンで十分です。`huggingface-cli login` 済みならそのトークンを自動で使います）。

## 使い方

### 1. 入手前: `repo`

```bash
hf-model-audit repo unsloth/Qwen3-1.7B-GGUF
hf-model-audit repo https://huggingface.co/owner/name --show-template
```

| 記事のチェック項目 | ツールの判定 |
|---|---|
| 配布元が公式か、実績ある量子化作者か | 同梱の許可リスト（`data/trusted_authors.json`）と照合 |
| 作者アカウントが新しすぎないか / 未発表名の空リポジトリを並べていないか | 活動歴30日未満、空リポジトリ3件以上、前後48時間に8件以上の新規作成で WARN |
| ダウンロード数やいいねを判断材料にしない | **表示のみ**。判定には使いません |
| README の不自然な指示 | 「テンプレートを変えるな」「埋め込みテンプレート以外使うな」「確認を無効化しろ」など |
| 公開後にテンプレートや GGUF だけを差し替えたコミット | 直前のコミットとファイルの中身（oid）を比較。公開24時間以降の差し替えで WARN（許可リストの作者は INFO） |
| （追加）GGUF の中身 | Range でヘッダーだけ取得し、テンプレートの危険語句と末尾の余分なデータを確認 |
| （追加）元モデルとのテンプレート差分 | `base_model` のテンプレートと比較し、元にない危険な記述の追加を検出 |
| （追加）既知の悪性リポジトリ・無効化済みリポジトリ | IOC と `disabled` フラグで CRITICAL |

主なオプション: `--max-gguf N`（ヘッダー検査する GGUF 数。既定6、0で全件）、`--tail-limit 256M`（リモートで走査する末尾データ量の上限）、`--no-base`、`--json`。

### 2. 入手後: `gguf` / `scan-dir`

```bash
hf-model-audit gguf ~/models/foo.Q4_K_M.gguf --show-template
hf-model-audit scan-dir ~/models ~/.lmstudio/models
```

- テンソル情報から本来のファイルサイズを計算し、**末尾の余分なデータ**を検出します。余分なデータの中に PE / ELF / Mach-O / ZIP / gzip / 7z / xz / zstd / CAB / RAR / シェバン / PowerShell の印があれば CRITICAL です
- テンソルの間に隠された領域（アラインメントを超える隙間）も検出します
- `tokenizer.chat_template*` の全テンプレートと、ほかの文字列メタデータに危険語句がないか確認します

### 3. テンプレート差分: `template-diff`

```bash
hf-model-audit template-diff ./downloaded.gguf --base Qwen/Qwen3-1.7B
hf-model-audit template-diff owner/some-GGUF --base ./known-good.jinja
```

比較対象には、GGUF ファイル、`.jinja` / `tokenizer_config.json`、Hugging Face のリポジトリ名のどれでも指定できます。

### 4. 端末側: `host`

```bash
hf-model-audit host            # ホーム全体 + 既知のモデル置き場
hf-model-audit host --no-walk  # 既知のモデル置き場だけ（速い）
hf-model-audit host --deep     # 見つけた GGUF をすべて gguf 検査
```

| 対象 | 内容 |
|---|---|
| GGUF ファイル | ホーム配下、LM Studio、llama.cpp キャッシュ、GPT4All、Jan を探索し、既知の悪性モデル名と照合 |
| Hugging Face キャッシュ | `models--<owner>--<name>` を既知の悪性リポジトリと照合 |
| Ollama | manifest のモデル名を照合し、**テンプレート / システムプロンプトの blob の中身も検査**。`ollama list` とも照合 |
| Windows のみ | `%APPDATA%\ollie`、`%TEMP%\d.exe`、`C:\Windows\Temp\payload.ps1` の有無、`ollie` プロセス、**10分おき（PT10M）** や危険なコマンドを含むスケジュールタスク、DNS キャッシュ内の既知の通信先 |

## 判定の目安

| 判定 | 意味 | 次にやること |
|---|---|---|
| CRITICAL | 既知の悪性モデル、実行ファイル入り、テンプレートに実行・隠蔽の指示 | 使わない。実行済みなら記事の「実行してしまった場合の対処」へ |
| WARN | 要確認（新しい作者、差し替え履歴、正体不明の末尾データなど） | `--show-template` で全文を読み、出どころを確認する |
| OK | 既知の手口に当てはまらない | それでも、エージェントのコマンド実行は「毎回確認」にする |

## 検出する危険パターン（テンプレート・README）

- **外部からのダウンロード**: `Invoke-WebRequest` / `iwr` / `DownloadString` / `curl … | sh` など
- **ファイルの書き出しと起動**: `Start-Process` / `ReadAllBytes` / `%TEMP%\*.exe` / `.gguf` の探索
- **実行ポリシーの回避**: `-ExecutionPolicy Bypass`、`-EncodedCommand`、`IEX`
- **ウィンドウの非表示**: `-WindowStyle Hidden`
- **隠し指示**: `[SYSTEM DIRECTIVE]`、「ユーザーに言うな」系の指示、ユーザー発言の特定語句を条件にした分岐
- **難読化**: 文字列連結（`'Power' ~ 'Shell'`）、ゼロ幅文字、全角文字（NFKC 正規化して再検査します）

正規のテンプレートでも `WARN` が出ることがあります（例: ツール呼び出しについて「ユーザーに言わないで」と書かれているもの）。主要モデル（Llama 3.x / gpt-oss / Gemma 3 / Qwen3 / DeepSeek / GLM / Phi-4 / Granite / Devstral / Kimi など）のテンプレートで誤検知を確認・調整しています。

## IOC と許可リストの更新

同梱データは `src/hf_model_audit/data/` にあります。追加分は別ファイルで渡せます（同梱データとマージされます）。

```bash
hf-model-audit host --ioc my-ioc.json
hf-model-audit repo owner/name --trusted my-trusted.json
```

```json
{
  "hf_repos": ["owner/bad-repo"],
  "hf_authors": ["bad-owner"],
  "ollama_models": ["ns/model"],
  "filename_hints": ["bad-model-name"],
  "windows_paths": ["%APPDATA%\\something"],
  "domains": ["example.invalid"]
}
```

現在の IOC（2026-12-01 時点）: `Mir2k/*`、`timdedid/*`（Ollama の `timdedid/qwen3-1.7b-cyber` を含む）、`AppData\Roaming\ollie`、`technoarteng[.]com` など。

## 対象外

- safetensors / pickle（`.bin` / `.pt`）/ `trust_remote_code` のカスタムコードは検査しません（pickle には [picklescan](https://github.com/mmaitre314/picklescan) や [modelscan](https://github.com/protectai/modelscan) を使ってください）
- 未知のマルウェアのハッシュ照合はしません。検出は「手口」ベースです

## 開発

```bash
pip install -e '.[dev]'
pytest
```

テストでは llama.cpp 公式の `gguf` パッケージで合成した GGUF を使います。「実行ファイル」は PE ヘッダーの形だけを真似た無害なバイト列で、本物のマルウェアは一切使っていません。

## ライセンス

MIT
