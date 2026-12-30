# JSON 出力と CI

[English](../en/json-output.md) · [README](../../README.ja.md)

どのコマンドでも `--json` を付けると機械処理しやすい形式で出力します。表示メッセージはバージョン間で言い回しが変わることがありますが、`check` ID と以下の構造は固定です。

## 構造

対象が1つならレポートのオブジェクトを1つ、`gguf` / `local` に複数渡した場合と `scan-dir` はレポートの**配列**を出力します。

```json
{
  "command": "repo",
  "target": "owner/name",
  "verdict": "WARN",
  "findings": [
    {
      "severity": "WARN",
      "check": "repo.author_new",
      "title": "作者の活動歴が 12 日しかありません",
      "detail": "アカウント作成日: 2026-11-18 / 公開モデル 14 件",
      "evidence": [],
      "target": ""
    }
  ],
  "extra": { "remote_bytes_fetched": 8388608 }
}
```

| フィールド | 型 | 説明 |
|---|---|---|
| `command` | string | `repo`、`gguf`、`local`、`template-diff`、`host`（`scan-dir` のレポートは `gguf`） |
| `target` | string | リポジトリ、ファイルの絶対パス、フォルダ、比較のラベル、ホスト名 |
| `verdict` | string | 最も重い判定: `CRITICAL`、`WARN`、`OK`（INFO だけなら `OK`） |
| `findings[].severity` | string | `CRITICAL` / `WARN` / `OK` / `INFO` |
| `findings[].check` | string | 固定 ID — [checks.md](checks.md) 参照 |
| `findings[].title`, `detail` | string | 人間向けの文章（現在は日本語） |
| `findings[].evidence` | string[] | 該当箇所、バイト範囲、ファイルパスなど |
| `findings[].target` | string | サブ対象。例: `repo` レポート内の `owner/name/file.gguf`、`local` レポート内のフォルダからの相対パス |
| `extra` | object | `remote_bytes_fetched`（repo）、`platform`（host） |

## jq の例

```bash
# 問題のあるものだけ
hf-model-audit repo owner/name --json | jq '.findings[] | select(.severity=="WARN" or .severity=="CRITICAL") | {check, title}'

# フォルダ内でペイロード入りのファイル
hf-model-audit scan-dir ~/models --json | jq -r '.[] | select(any(.findings[]; .check=="gguf.trailing.payload")) | .target'
```

## ダウンロード前のガード

`CRITICAL` なら取得を拒否し、`WARN` なら確認します。

```bash
#!/usr/bin/env bash
# safe-pull.sh owner/name [file]
set -u
hf-model-audit repo "$1"
case $? in
  0) ;;
  1) read -r -p "WARN: 続行しますか? [y/N] " a; [ "$a" = "y" ] || exit 1 ;;
  2) echo "CRITICAL: ダウンロードを中止します" >&2; exit 2 ;;
  *) echo "検査に失敗しました" >&2; exit 3 ;;
esac
huggingface-cli download "$@"
```

## GitHub Actions

プロジェクトが使うモデルの一覧（例: `models.txt`、1行に1つ `owner/name`）を定期的に検査します。

```yaml
name: model-audit
on:
  schedule: [{ cron: "17 3 * * 1" }]
  workflow_dispatch:
jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with: { python-version: "3.13" }
      - run: pip install git+https://github.com/zephel01/hf-model-audit
      - name: audit
        env:
          HF_TOKEN: ${{ secrets.HF_TOKEN }}
        run: |
          rc=0
          while read -r repo; do
            [ -z "$repo" ] && continue
            hf-model-audit repo "$repo" --json > "audit-${repo//\//__}.json" || rc=$(( $? > rc ? $? : rc ))
          done < models.txt
          # CRITICAL のときだけ失敗させる
          [ "$rc" -lt 2 ]
      - uses: actions/upload-artifact@v4
        if: always()
        with: { name: model-audit, path: "audit-*.json" }
```
