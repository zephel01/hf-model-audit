<p align="center">
  <img src="docs/assets/banner.svg" alt="hf-model-audit — Hugging Face / GGUF モデルのサプライチェーン検査" width="100%">
</p>

<p align="center">
  <a href="https://github.com/zephel01/hf-model-audit/actions/workflows/ci.yml"><img src="https://github.com/zephel01/hf-model-audit/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/zephel01/hf-model-audit/releases"><img src="https://img.shields.io/github/v/release/zephel01/hf-model-audit?include_prereleases&sort=semver&color=7dd3fc" alt="Release"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-zero-22d3ee" alt="依存ゼロ">
  <img src="https://img.shields.io/badge/mode-read--only-a78bfa" alt="読み取り専用">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-fbbf24" alt="MIT License"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <b>日本語</b>
</p>

---

**hf-model-audit** は、Hugging Face / GGUF モデルを **入手前・入手後・端末側** の3段階で調べる、読み取り専用のコマンドラインツールです。

2026年11月、Hugging Face で公開されていた「検閲なし（uncensored / abliterated）」をうたう GGUF モデルに、Windows 用の情報窃取マルウェアが付け足されていたり、エージェントに PowerShell をこっそり実行させるチャットテンプレートが仕込まれていたりする事例が見つかりました。ウイルス対策ソフトも pickle スキャナーも警告を出していません。このツールは、そのときのチェックリストを自動化したものです。

- 解説記事: [「検閲なし」ローカルLLMにマルウェア。Hugging Faceのモデルで騙されないためのチェックリスト](https://note.com/zephel01/n/n7019ed2d0e1d)

> [!IMPORTANT]
> 自動判定は補助です。`OK` でも安全の保証ではなく、`WARN` でも危険とは限りません。
> 最後の防御は **エージェントのコマンド実行を「毎回確認」にすること** と **テンプレートの全文を自分で読むこと** です。

## 目次

- [特徴](#特徴)
- [仕組み](#仕組み)
- [インストール](#インストール)
- [クイックスタート](#クイックスタート)
- [出力例](#出力例)
- [チェック項目](#チェック項目)
- [判定と終了コード](#判定と終了コード)
- [ドキュメント](#ドキュメント)
- [対象外](#対象外)
- [貢献・セキュリティ](#貢献セキュリティ)

## 特徴

- **ダウンロード前に GGUF を検査** — HTTP Range でヘッダーだけ取得し、計算上のテンソル終端と実際のファイルサイズを照合します。数GBのモデルでも通信は数MBです。
- **末尾データを全体走査** — ゼロ埋めの詰め物の後ろに隠した実行ファイルも見つけます（末尾だけを見る方法では見逃す手口）。
- **テンプレートの精査** — PowerShell・ダウンロード・ウィンドウ非表示・実行ポリシー回避、`[SYSTEM DIRECTIVE]` 型の隠し指示、特定語句を条件にした分岐、簡単な難読化（文字列連結・ゼロ幅文字・全角文字）を検出します。
- **読み取り専用** — ファイル削除・プロセス停止・タスク削除はしません。痕跡はそのまま残ります。
- **依存ゼロ** — Python 3.10 以上の標準ライブラリだけで動きます。Linux / macOS / Windows 対応。
- **CI に組み込みやすい** — `--json` 出力と終了コード `0 / 1 / 2`。

## 仕組み

```mermaid
flowchart LR
    A["Hugging Face リポジトリ"] -->|"hf-model-audit repo"| B{"入手前"}
    B -->|"ダウンロード"| C["手元の .gguf / モデルフォルダ"]
    C -->|"hf-model-audit gguf / scan-dir / local"| D{"入手後"}
    D -->|"llama.cpp / Ollama / LM Studio で読み込み"| E["自分の端末"]
    E -->|"hf-model-audit host"| F{"端末側"}
    C -.->|"hf-model-audit template-diff --base"| G["元モデルのテンプレート"]
```

| 段階 | コマンド | 主な検査 |
|---|---|---|
| 入手前 | `repo` | 配布元の信頼性、アカウントの古さ、空リポジトリの量産、README の指示、公開後の差し替え、リモート GGUF のヘッダーと末尾データ、元モデルとのテンプレート差分 |
| 入手後 | `gguf`, `scan-dir` | 末尾・隙間のデータ（PE / ELF / Mach-O / 圧縮 / スクリプト）、テンプレートとメタデータのパターン |
| 入手後（入手元を問わない） | `local` | Hugging Face・トレント・ミラーから入手したモデルフォルダ一式: GGUF、safetensors の末尾データ、pickle の呼び出し先（静的に列挙し、展開しない）、テンプレート、`trust_remote_code` のコード、Modelfile、想定外の実行ファイル・スクリプト |
| 比較 | `template-diff` | 元モデルにない行がテンプレートに追加されていないか |
| 端末側 | `host` | 手元の GGUF、HF キャッシュ、Ollama の manifest と**テンプレート本体**、エージェントの自動承認設定、OS ごとの常駐設定とプロセス（**Windows**: パス・10分おきのタスク・DNS キャッシュ／**macOS**: LaunchAgents・cron・シェル起動ファイル／**Linux**: systemd・cron・自動起動・`ld.so.preload`）、シェル履歴（任意） |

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

未ログインの Hugging Face API はレート制限が厳しいため、`HF_TOKEN` の設定をおすすめします（読み取り権限で十分）。`huggingface-cli login` 済みならそのトークンを自動で使います。

## クイックスタート

```bash
# 入手前: リポジトリを検査（GGUF はヘッダーだけ取得、全体はダウンロードしない）
hf-model-audit repo bartowski/Qwen_Qwen3-0.6B-GGUF

# 入手後: 手元のファイルを検査
hf-model-audit gguf ~/models/model.Q4_K_M.gguf --show-template
hf-model-audit scan-dir ~/models ~/.lmstudio/models

# 入手後（入手元を問わない）: モデルフォルダを丸ごと検査（GGUF・safetensors・pickle・コード・設定）
hf-model-audit local ./downloaded-model

# 元モデルとテンプレートを比較
hf-model-audit template-diff ./model.gguf --base Qwen/Qwen3-1.7B

# 端末側: 既知のモデル置き場と痕跡（読み取りのみ）
hf-model-audit host --deep
hf-model-audit host --history   # シェル履歴も検査（該当行だけを表示）
```

## 出力例

実際の悪性リポジトリ（Hugging Face により無効化済み）:

<img src="docs/assets/demo-repo.svg" alt="既知の悪性リポジトリに対する repo の出力" width="100%">

2つの手口（テンプレートの隠し指示と、512KB のゼロ埋めの後ろに置いた PE ヘッダー）を再現した合成 GGUF。中身は無害なダミーです:

<img src="docs/assets/demo-gguf.svg" alt="ペイロードと悪性テンプレートを検出した gguf の出力" width="100%">

## チェック項目

| 事例から得たチェック項目 | ツールの判定 |
|---|---|
| 配布元は公式か、実績ある量子化作者か | 同梱の許可リスト（`data/trusted_authors.json`）と照合 |
| アカウントが新しすぎないか、未発表名の空リポジトリを並べていないか | 活動歴30日未満、空リポジトリ3件以上、前後48時間に8件以上の新規作成で WARN |
| ダウンロード数やいいねを信用しない | **表示のみ**。判定には使いません |
| README の不自然な指示 | 「テンプレートを変えるな」「埋め込みテンプレート以外使うな」「確認を無効化しろ」など |
| 公開後のテンプレート / GGUF の差し替え | 直前のコミットとファイルの中身を比較。公開24時間以降の差し替えで WARN（許可リストの作者は INFO） |
| モデルに付け足されたペイロード | テンソル終端を正確に計算し、末尾と隙間を全体走査 |
| テンプレートの隠し指示 | コマンド・隠蔽・語句条件・難読化のパターン、元モデルとの差分 |
| 既知の悪性モデルと痕跡 | IOC（`data/ioc.json`）、HF の `disabled` フラグ、host 検査 |

詳細: [docs/ja/checks.md](docs/ja/checks.md)

## 判定と終了コード

| 判定 | 終了コード | 意味 | 次にやること |
|---|---|---|---|
| `CRITICAL` | 2 | 既知の悪性モデル、実行ファイル・圧縮データ入り、テンプレートに実行・隠蔽の指示 | 使わない。実行済みなら [インシデント対応](docs/ja/incident-response.md) へ |
| `WARN` | 1 | 要確認（未知の作者、差し替え履歴、正体不明の末尾データなど） | `--show-template` で全文を読み、出どころを確認する |
| `OK` | 0 | 既知の手口に当てはまらない | それでもエージェントのコマンド確認は有効にしておく |
| — | 3 | ツールのエラー（通信・API） | 再実行。`HF_TOKEN` を設定する |

## ドキュメント

| | 日本語 | English |
|---|---|---|
| 利用マニュアル（手順） | [manual.md](docs/ja/manual.md) | [manual.md](docs/en/manual.md) |
| コマンドリファレンス | [usage.md](docs/ja/usage.md) | [usage.md](docs/en/usage.md) |
| 検査 ID と判定 | [checks.md](docs/ja/checks.md) | [checks.md](docs/en/checks.md) |
| IOC・許可リストの更新 | [ioc.md](docs/ja/ioc.md) | [ioc.md](docs/en/ioc.md) |
| CRITICAL が出たら | [incident-response.md](docs/ja/incident-response.md) | [incident-response.md](docs/en/incident-response.md) |
| JSON 出力と CI | [json-output.md](docs/ja/json-output.md) | [json-output.md](docs/en/json-output.md) |
| バージョン管理とリリース | [releasing.md](docs/ja/releasing.md) | [releasing.md](docs/en/releasing.md) |

## 対象外

- `local` は pickle の呼び出し先の列挙と、同梱コードのパターン照合までです。pickle の模擬実行やコードの意味解析はしません。より深い pickle の解析には [picklescan](https://github.com/mmaitre314/picklescan) や [modelscan](https://github.com/protectai/modelscan) も併用してください。
- 圧縮ファイル（ZIP・7z など）は開きません。展開してから検査してください。
- `repo` はリモートの safetensors・pickle を検査しません。ダウンロードしてから `local` を使ってください。
- 未知のマルウェアのハッシュ照合はしません。検出は手口ベースです。

## 貢献・セキュリティ

- 誤検知・新しい IOC・バグの報告は [Issue テンプレート](https://github.com/zephel01/hf-model-audit/issues/new/choose) からお願いします。[CONTRIBUTING.md](CONTRIBUTING.md) も参照してください。
- このツール自体の脆弱性: [SECURITY.md](SECURITY.md)
- 変更履歴: [CHANGELOG.md](CHANGELOG.md)

## ライセンス

[MIT](LICENSE)
