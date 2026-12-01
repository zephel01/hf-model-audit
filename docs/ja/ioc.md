# IOC と許可リストの更新

[English](../en/ioc.md) · [README](../../README.ja.md)

hf-model-audit は `src/hf_model_audit/data/` に2つのデータファイルを同梱しています。

| ファイル | 用途 |
|---|---|
| `ioc.json` | 既知の悪性リポジトリ・作者・Ollama モデル・ファイル名・Windows のパス・プロセス名・タスクのキーワード・通信先 |
| `trusted_authors.json` | 公式の配布元と実績ある量子化作者 |

どちらも**パッケージを書き換えずに**追加できます。追加の JSON を渡すと同梱データとマージされます（リストは連結し、重複は除去）。

```bash
hf-model-audit host --ioc ./my-ioc.json
hf-model-audit repo owner/name --ioc ./my-ioc.json --trusted ./my-trusted.json
```

## IOC の形式

キーはすべて省略可能な文字列リストです。大文字小文字は区別しません。

```json
{
  "hf_repos": ["owner/bad-repo"],
  "hf_authors": ["bad-owner"],
  "ollama_models": ["namespace/model"],
  "filename_hints": ["bad-model-name"],
  "windows_paths": ["%APPDATA%\\something", "C:\\Windows\\Temp\\payload.ps1"],
  "process_names": ["something"],
  "task_keywords": ["something"],
  "domains": ["example.invalid"],
  "sha256": []
}
```

| キー | 使うコマンド | 照合方法 |
|---|---|---|
| `hf_repos` | `repo`、`host`（HF キャッシュ） | `owner/name` の完全一致 |
| `hf_authors` | `repo`、`host` | リポジトリの owner 部分 / Ollama の namespace |
| `ollama_models` | `host` | Ollama の manifest と `ollama list` の `namespace/model` |
| `filename_hints` | `gguf`、`scan-dir`、`host` | ファイルパスの部分一致 |
| `windows_paths` | `host`（Windows） | `%VAR%` を展開して存在を確認 |
| `process_names` | `host`（Windows） | `.exe` を除いたイメージ名 |
| `task_keywords` | `host`（Windows） | タスクのパス・名前・アクションの部分一致 |
| `domains` | `host`（Windows） | `ipconfig /displaydns` の出力の部分一致 |
| `sha256` | 予約 | 未使用 |

### 同梱の IOC（2026-12-01 時点）

出典: Malspark ブログ（2026-11-27）と Corgea の続報。

- Hugging Face: `Mir2k/Huihui-Qwen3.5-9B-abliterated-GGUF`、`Mir2k/Inkling-2-Mini-Uncensored-GGUF`、`timdedid/qwen3.8-cyber-uncensored`、`timdedid/qwen3-cyber-UNCENSORED-2`、`timdedid/qwen3-cyber-UNCENSORED`（作者 `Mir2k`、`timdedid` も対象）
- Ollama: `timdedid/qwen3-1.7b-cyber`
- Windows: `%APPDATA%\ollie`、`%TEMP%\d.exe`、`C:\Windows\Temp\payload.ps1`、プロセス `ollie`
- 通信先: `technoarteng[.]com`

## 許可リスト

```json
{
  "official": ["my-company"],
  "quantizers": ["my-trusted-quantizer"]
}
```

許可リストに入れると、`repo.author_*` と `repo.replaced_after_publish` の報告のしかたが変わるだけです。アカウントは乗っ取られることがあり、名前は真似されることがあるため（事例でも有名な abliteration 作者の名前を流用していました）、**テンプレートとファイルの中身は常に検査します**。

## 新しい IOC の報告

**New IOC** の Issue テンプレートで、次の情報を添えて報告してください。

- リポジトリ / モデル / パス / 通信先
- 公開されている出典（ブログ、アドバイザリ、Hugging Face のディスカッション）
- 現在も取得できるかどうか

Issue に**マルウェアの検体を添付しないでください**。ハッシュと公開分析へのリンクで十分です。
