# Contributing / 貢献ガイド

Thanks for helping make local LLMs safer. / ローカル LLM を安全に使うための協力に感謝します。

## Ways to help / 協力の方法

| | English | 日本語 |
|---|---|---|
| False positive | Use the **False positive** issue template with the repo / file and check ID | **誤検知** テンプレートで、リポジトリ / ファイルと check ID を添えて報告 |
| New IOC | Use the **New IOC** template with a public source | **New IOC** テンプレートで、公開されている出典を添えて報告 |
| Bug | Use the **Bug report** template | **バグ報告** テンプレート |
| Code | Open a pull request (see below) | 下記の手順で PR |

**Never attach live malware.** / **本物のマルウェアは添付しないでください。**

## Development / 開発

```bash
git clone https://github.com/zephel01/hf-model-audit && cd hf-model-audit
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest
```

- Runtime code must stay **standard-library only** (Python 3.10+). `gguf` and `numpy` are test-only.
  実行時コードは**標準ライブラリのみ**（Python 3.10+）。`gguf` と `numpy` はテスト専用です。
- Tests build synthetic GGUF files with the official `gguf` package. Executables are imitated with harmless bytes (`tests/conftest.py: fake_pe`).
  テストは公式の `gguf` パッケージで合成 GGUF を作ります。実行ファイルは無害なバイト列で模擬します。
- The tool must remain **read-only**: no deletes, no process kills, no network writes.
  ツールは**読み取り専用**を保ちます（削除・プロセス停止・書き込み系の通信はしない）。

## Pull requests

1. Create a branch: `feature/xxx` or `fix/xxx`.
2. Commit with [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`).
3. Add or update tests. For a new pattern, add both a detecting test and a non-detecting (false-positive) test.
4. Update **both** `docs/en/` and `docs/ja/` when behavior or check IDs change, and add a line to `CHANGELOG.md`.
5. CI (`ci`: Linux / Windows × Python 3.10 / 3.13) must pass. The separate `macos` workflow runs on `macos-15-intel`; if it is cancelled because GitHub could not provide a macOS runner, re-run it later.

## Releases / リリース

Maintainers only. See [docs/en/releasing.md](docs/en/releasing.md) / [docs/ja/releasing.md](docs/ja/releasing.md).
Version bumps follow SemVer; check IDs are part of the public interface. / バージョンは SemVer に従い、check ID は公開インターフェースとして扱います。

## Adding a detection pattern / 検出パターンの追加

- Put it in `src/hf_model_audit/patterns.py` with a unique ID, severity and Japanese description.
- `CRITICAL` only for things that should never appear in a legitimate chat template.
- Check real templates for false positives, e.g.:

  ```bash
  hf-model-audit repo unsloth/Qwen3-1.7B-GGUF --max-gguf 1
  hf-model-audit repo bartowski/Meta-Llama-3.1-8B-Instruct-GGUF --max-gguf 1
  ```

## Regenerating README images / README 画像の再生成

```bash
hf-model-audit gguf demo.gguf --no-color | python tools/render_terminal_svg.py '$ hf-model-audit gguf demo.gguf' > docs/assets/demo-gguf.svg
rsvg-convert -w 1280 -h 640 docs/assets/social-preview.svg -o docs/assets/social-preview.png
```
