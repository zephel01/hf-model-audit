# バージョン管理とリリース

[English](../en/releasing.md) · [README](../../README.ja.md)

## 方針

hf-model-audit は [セマンティック バージョニング](https://semver.org/lang/ja/) に従います。

| 変更内容 | 上げる番号 | 例 |
|---|---|---|
| CLI オプション・終了コード・JSON 構造・**check ID** の互換性を壊す変更 | MAJOR（`1.0.0` → `2.0.0`） | `gguf.trailing.payload` の改名、オプションの削除 |
| 新しい検査・コマンド・オプション・検出パターン | MINOR（`0.1.0` → `0.2.0`） | safetensors 対応、`host` の新しい検査 |
| バグ修正・誤検知の修正・IOC / 許可リストの更新・ドキュメント | PATCH（`0.1.0` → `0.1.1`） | `ioc.json` への追加 |

`0.x` の間は MINOR でも互換性を壊す変更が入ることがあります。その場合は必ず CHANGELOG に明記します。

既存の検査の判定の重さを変える場合（例: WARN → CRITICAL）は MINOR として扱い、**Changed** に記載します。

## バージョンの単一ソース

| 場所 | 内容 |
|---|---|
| `src/hf_model_audit/__init__.py` | `__version__` — バージョンを書くのはここだけ |
| `pyproject.toml` | `dynamic = ["version"]` で `__version__` から読む |
| `CHANGELOG.md` | バージョンごとの節と `[Unreleased]` |
| Git タグ | `vX.Y.Z`。`__version__` と一致している必要がある |
| CLI / 通信 | `hf-model-audit --version` と、Hugging Face に送る `User-Agent` |

## 普段の運用

PR ごとに `CHANGELOG.md` の `## [Unreleased]` に1行追加します（Added / Changed / Fixed / Removed / Security）。

## リリース手順

```bash
# 1. 最新の main からブランチを作る
git switch main && git pull
git switch -c release/v0.2.0

# 2. バージョンを上げる（[Unreleased] を日付付きの節に移し、比較リンクも更新）
python tools/release.py bump minor        # patch / major / 0.2.0 も可
python tools/release.py check v0.2.0      # 整合性の確認

# 3. コミットして PR を作り、マージする
git commit -am "chore(release): v0.2.0"
git push -u origin release/v0.2.0
gh pr create --fill

# 4. PR のマージ後、main にタグを付ける
git switch main && git pull
git tag -a v0.2.0 -m "v0.2.0"
git push origin v0.2.0
```

タグを push すると [`.github/workflows/release.yml`](../../.github/workflows/release.yml) が次を実行します。

1. `main` 上にないタグは拒否する。
2. `tools/release.py check` を実行する（タグ = `__version__`、CHANGELOG の節が存在し空でない）。
3. テストを実行する。
4. wheel と sdist をビルドし、`SHA256SUMS.txt` を作る。
5. CHANGELOG の該当節をリリースノートにして GitHub Release を作る。`-` を含むタグ（例: `v1.0.0-rc.1`）はプレリリースになる。

## `tools/release.py`

| コマンド | 説明 |
|---|---|
| `current` | 現在のバージョンを表示 |
| `bump {patch\|minor\|major\|X.Y.Z} [--date YYYY-MM-DD] [--dry-run]` | `__version__` と `CHANGELOG.md` を更新。`[Unreleased]` が空、またはバージョンが増えない場合は拒否 |
| `check vX.Y.Z` | タグ・`__version__`・CHANGELOG の節を確認 |
| `notes X.Y.Z` | CHANGELOG の該当節を出力（リリースノート用） |

## リリースを間違えたとき

- 既存のタグは動かさない・再 push しない。新しい PATCH バージョンを出す。
- リリースを取り下げる必要がある場合は、GitHub Release をプレリリース扱いにするか削除し、タグは残して、次の CHANGELOG で理由を説明する。
