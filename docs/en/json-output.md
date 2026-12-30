# JSON output and CI

[日本語](../ja/json-output.md) · [README](../../README.md)

Add `--json` to any command for machine-readable output. Text messages may be reworded between versions; the `check` IDs and the structure below are stable.

## Structure

A single target prints one report object. `gguf` / `local` with several targets and `scan-dir` print an **array** of report objects.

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

| Field | Type | Description |
|---|---|---|
| `command` | string | `repo`, `gguf`, `local`, `template-diff`, `host` (`scan-dir` reports use `gguf`) |
| `target` | string | Repository, absolute file path, folder, comparison label or host name |
| `verdict` | string | Worst severity: `CRITICAL`, `WARN`, `OK` (INFO-only reports are `OK`) |
| `findings[].severity` | string | `CRITICAL` / `WARN` / `OK` / `INFO` |
| `findings[].check` | string | Stable ID — see [checks.md](checks.md) |
| `findings[].title`, `detail` | string | Human-readable text (currently Japanese) |
| `findings[].evidence` | string[] | Matched snippets, byte ranges, file paths, … |
| `findings[].target` | string | Sub-target, e.g. `owner/name/file.gguf` inside a `repo` report, or a path relative to the folder in a `local` report |
| `extra` | object | `remote_bytes_fetched` (repo), `platform` (host) |

## Examples with jq

```bash
# Only problems
hf-model-audit repo owner/name --json | jq '.findings[] | select(.severity=="WARN" or .severity=="CRITICAL") | {check, title}'

# Files with a payload in a directory
hf-model-audit scan-dir ~/models --json | jq -r '.[] | select(any(.findings[]; .check=="gguf.trailing.payload")) | .target'
```

## Pre-download guard

Refuse to pull when the verdict is `CRITICAL`; ask when it is `WARN`.

```bash
#!/usr/bin/env bash
# safe-pull.sh owner/name [file]
set -u
hf-model-audit repo "$1"
case $? in
  0) ;;
  1) read -r -p "WARN: continue? [y/N] " a; [ "$a" = "y" ] || exit 1 ;;
  2) echo "CRITICAL: refusing to download" >&2; exit 2 ;;
  *) echo "audit failed" >&2; exit 3 ;;
esac
huggingface-cli download "$@"
```

## GitHub Actions

Audit a list of models your project depends on (e.g. `models.txt`, one `owner/name` per line).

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
          # fail only on CRITICAL
          [ "$rc" -lt 2 ]
      - uses: actions/upload-artifact@v4
        if: always()
        with: { name: model-audit, path: "audit-*.json" }
```
