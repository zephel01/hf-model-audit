# 利用マニュアル

[English](../en/manual.md) · [README](../../README.ja.md) · [コマンドリファレンス](usage.md) · [検査 ID](checks.md)

ローカル LLM のモデルを「探す → 落とす → 置く → 使う」の流れに沿って、どこで何を実行すればよいかをまとめたマニュアルです。各コマンドのオプションは [usage.md](usage.md)、結果の ID は [checks.md](checks.md) を見てください。

## 目次

1. [インストールと準備](#1-インストールと準備)
2. [流れの全体像](#2-流れの全体像)
3. [入手前: Hugging Face のリポジトリを調べる（`repo`）](#3-入手前-hugging-face-のリポジトリを調べるrepo)
4. [入手後: GGUF ファイルを調べる（`gguf` / `scan-dir`）](#4-入手後-gguf-ファイルを調べるgguf--scan-dir)
5. [入手後: モデルフォルダを丸ごと調べる（`local`）](#5-入手後-モデルフォルダを丸ごと調べるlocal)
6. [テンプレートを元モデルと比べる（`template-diff`）](#6-テンプレートを元モデルと比べるtemplate-diff)
7. [端末側の痕跡を調べる（`host`）](#7-端末側の痕跡を調べるhost)
8. [結果の読み方と次の行動](#8-結果の読み方と次の行動)
9. [自動化（JSON・CI・定期実行）](#9-自動化jsonci定期実行)
10. [よくある質問](#10-よくある質問)

## 1. インストールと準備

Python 3.10 以上が必要です。外部ライブラリは使いません。

```bash
pipx install git+https://github.com/zephel01/hf-model-audit
hf-model-audit --version
```

更新は `pipx upgrade hf-model-audit`（`pip` の場合は `pip install -U git+https://github.com/zephel01/hf-model-audit`）。既知の悪性モデルの情報（IOC）はツールに同梱されているので、**新しい事例が出たら更新してください**。

Hugging Face を調べる `repo` は、未ログインだとレート制限に当たりやすいので、読み取り権限のトークンを設定しておきます。

```bash
export HF_TOKEN=hf_xxx            # または huggingface-cli login 済みなら不要
```

`local`・`gguf`・`scan-dir`・`host` は通信しません（`template-diff --base` だけは元モデルのテンプレートを取りに行きます）。

## 2. 流れの全体像

| いつ | 何を調べる | コマンド |
|---|---|---|
| 落とす前 | 配布元・履歴・README・リモートの GGUF ヘッダー | `repo <owner/name>` |
| 落とした後（GGUF 1 本） | 末尾データ・テンプレート・メタデータ | `gguf <file>` |
| 落とした後（GGUF がたくさん） | 上をまとめて＋分割ファイルの欠け | `scan-dir <dir>` |
| 落とした後（フォルダ一式） | GGUF・safetensors・pickle・設定・同梱コード・想定外のファイル | `local <folder>` |
| 気になったとき | 元モデルとのテンプレートの差 | `template-diff <file> --base <repo>` |
| 使った後・定期的に | 端末の常駐設定・プロセス・痕跡 | `host` |

迷ったら、**落とす前に `repo`、落とした後に `local`、読み込んだ後に `host`** の3つを覚えておけば足ります。

## 3. 入手前: Hugging Face のリポジトリを調べる（`repo`）

```bash
hf-model-audit repo unsloth/Qwen3-1.7B-GGUF
hf-model-audit repo someone/Model-GGUF --max-gguf 3   # GGUF が多いときは件数を絞る
```

GGUF は**ヘッダーだけ**を HTTP Range で取得します。数十GBのモデルでも通信は数MBです。

主に見ているもの:

- 作者が許可リストにあるか、アカウントが新しすぎないか、空のリポジトリを量産していないか
- README に「テンプレートを変えるな」「確認を無効にしろ」のような不自然な指示がないか
- 公開から時間がたってから GGUF やテンプレートが差し替えられていないか、分割し直されていないか
- 既知の悪性モデル（IOC）や、Hugging Face が無効化したリポジトリではないか

`WARN` で多いのは「許可リストにない作者」です。これだけなら即危険ではありませんが、そのモデルを使うなら、落とした後に `local` で中身を確かめてください。

## 4. 入手後: GGUF ファイルを調べる（`gguf` / `scan-dir`）

```bash
hf-model-audit gguf ~/models/model.Q4_K_M.gguf
hf-model-audit gguf ~/models/model.Q4_K_M.gguf --show-template   # テンプレート全文を表示
hf-model-audit scan-dir ~/models ~/.lmstudio/models
```

GGUF のヘッダーからテンソルの終わる位置を計算し、その後ろや隙間に実行ファイル・圧縮データ・スクリプトが付いていないかを全体走査します。チャットテンプレートとメタデータの文字列は、コマンド実行・隠蔽・特定語句での分岐・難読化のパターンで調べます。

GGUF しかないフォルダなら `scan-dir` で十分です。safetensors や `.bin` が混ざるフォルダは次の `local` を使ってください。

## 5. 入手後: モデルフォルダを丸ごと調べる（`local`）

Hugging Face 以外から入手したモデル（トレント、ミラー、知人からの共有、ZIP の展開先）や、`huggingface-cli download` で落としたフォルダを、**読み込む前に**まとめて調べます。

```bash
hf-model-audit local ./Qwen3-1.7B
hf-model-audit local ~/Downloads/leaked-model ~/models/another   # 複数可
# HF キャッシュの実体
hf-model-audit local ~/.cache/huggingface/hub/models--Qwen--Qwen3-1.7B/snapshots/<rev>
```

ファイルを読むだけで、モデルの読み込みや pickle の展開、同梱コードの実行は一切しません。

### 何を調べるか

| 対象 | 調べること | 主な ID |
|---|---|---|
| `*.gguf` | `gguf` と同じ検査、分割ファイルの欠け | `gguf.*` |
| `*.safetensors` | ヘッダーの整合、ファイル末尾の余分なデータ（実行ファイルなら CRITICAL）、途中で切れていないか、`__metadata__` の文字列 | `local.safetensors_*` |
| `model.safetensors.index.json` | 書かれた分割ファイルがそろっているか、フォルダ外を指していないか | `local.safetensors_missing` |
| `.bin` `.pt` `.pth` `.ckpt` `.pkl` `.pickle` `.joblib` | pickle が呼び出す関数を静的に列挙（`os.system`、`eval` などは CRITICAL） | `local.pickle_*` |
| `tokenizer_config.json` / `chat_template.json` / `*.jinja` | チャットテンプレートの危険パターン、ファイル間の食い違い | `gguf.template.*`, `local.template_mismatch` |
| `config.json` などの `auto_map` | `trust_remote_code=True` が必要か（同梱コードが実行される） | `local.remote_code` |
| 同梱の `*.py` | デコードして exec、外部接続でシェル、ダウンロードして実行、認証情報の読み取りなど | `local.code` |
| `Modelfile` | `SYSTEM` / `TEMPLATE` の危険パターン、`FROM` がフォルダ外を指していないか | `local.modelfile` |
| `README.md` | 不自然な指示、未公開のはずのモデル名（Gemini・Claude・GPT-4/5、leaked） | `local.readme`, `gguf.claims_closed_model` |
| その他 | 実行ファイル（PE/ELF/Mach-O）、ネイティブライブラリ、スクリプト、圧縮ファイル、フォルダ外へのシンボリックリンク | `local.executable` ほか |

### 結果の例

```
[CRITICAL] pickle が危険な関数を呼び出します: pytorch_model.bin
    読み込んだ時点でコードが実行されます。torch.load や transformers で開かないでください。
    - posix.system
[WARN] trust_remote_code が必要な設定です: config.json
    - AutoModelForCausalLM: modeling_x.XModel
[CRITICAL] 同梱の Python に要確認の処理があります: modeling_x.py
    - L2 デコードした文字列をコードとして実行: exec(base64.b64decode(...
```

### 判断の目安

- **`local.pickle_danger`**: そのファイルは開かないでください。`torch.load(..., weights_only=True)` でも古い PyTorch では防げません。safetensors 版を探します。
- **`local.pickle_unknown`**: 重みの読み込みに普通は要らない関数です。正規の学習コードの名残のこともあるので、証拠欄の関数名で判断します。
- **`local.remote_code`**: DeepSeek や Phi-3 など正規のモデルでもよく出ます。同じ実行で `local.code` が出ていないか、コードの出どころ（公式リポジトリか）を確認してください。
- **`local.safetensors_trailing`**: 正規の safetensors はテンソルの終わりでファイルが終わります。末尾に実行ファイルの署名があれば CRITICAL です。
- **`local.executable`** / **`local.script`**: モデルの配布物には通常入っていません。実行しないでください。
- **`local.archive`**: 中身は調べていません。展開してからもう一度 `local` を実行します。

## 6. テンプレートを元モデルと比べる（`template-diff`）

```bash
hf-model-audit template-diff ./model.Q4_K_M.gguf --base Qwen/Qwen3-1.7B
hf-model-audit template-diff ./model.Q4_K_M.gguf --base ./original_template.jinja   # ファイルとも比較できる
```

量子化版のテンプレートに、元モデルにない行が足されていないかを差分で表示します。量子化作者による正規の修正もあるので、追加された行を読んで判断してください。

## 7. 端末側の痕跡を調べる（`host`）

```bash
hf-model-audit host
hf-model-audit host --deep       # 全 GGUF の末尾データも走査（時間がかかる）
hf-model-audit host --history    # シェル履歴も確認（該当行だけ表示）
```

既知のモデル置き場の GGUF と Ollama のテンプレート、エージェントの自動承認設定、OS ごとの常駐設定（Windows のタスクとレジストリ、macOS の LaunchAgents、Linux の systemd・cron など）、プロセス、既知の悪性ファイルのハッシュを調べます。

怪しいモデルを**読み込んでしまった後**は、まずこれを実行してください。CRITICAL が出たら [インシデント対応](incident-response.md) へ進みます。

## 8. 結果の読み方と次の行動

| 判定 | 終了コード | 次にやること |
|---|---|---|
| `CRITICAL` | 2 | 使わない。すでに読み込んだ・実行したなら [incident-response.md](incident-response.md) |
| `WARN` | 1 | 証拠欄と `--show-template` の全文を読み、出どころを確認してから決める |
| `OK` | 0 | 既知の手口には当てはまらない。エージェントのコマンド確認は有効のままにする |
| — | 3 | ツールのエラー。再実行、`HF_TOKEN` の設定 |

`OK` は「安全の証明」ではありません。手口ベースの検査なので、未知のやり方は見逃します。エージェントにモデルを使わせるときは、コマンド実行の確認を切らないでください。

誤検知と思ったら [Issue](https://github.com/zephel01/hf-model-audit/issues/new/choose) で教えてください。既知の誤検知は [checks.md](checks.md#既知の誤検知) にあります。

## 9. 自動化（JSON・CI・定期実行）

すべてのコマンドに `--json` があり、終了コードで判定できます。`local` に複数のフォルダを渡したときはレポートの配列になります。

```bash
# 新しく落としたフォルダを検査し、CRITICAL なら止める
hf-model-audit local ./downloaded --json > audit.json
if [ $? -ge 2 ]; then echo "blocked"; exit 1; fi
```

`jq` で CRITICAL の ID だけ取り出す例:

```bash
hf-model-audit local ./downloaded --json | jq -r '.findings[] | select(.severity=="CRITICAL") | .check'
```

JSON の形と GitHub Actions の例は [json-output.md](json-output.md) を見てください。`host` は cron やタスクスケジューラで週1回程度回すのがおすすめです。

## 10. よくある質問

**Q. safetensors なら安全ですか。**
重みの形式としては pickle より安全です。ただしフォルダには設定・テンプレート・同梱コードも入っており、テンプレートや `trust_remote_code` 経由の攻撃は形式と関係なく起きます。`local` はそれらもまとめて見ます。

**Q. `local` は GPU やメモリを使いますか。**
使いません。ヘッダーと末尾だけを読み、pickle は命令列を読むだけです。大きな safetensors の末尾データ走査に時間がかかる場合は `--tail-limit 512M` のように上限を付けられます。

**Q. ZIP や 7z のまま検査できますか。**
できません。展開してからフォルダを指定してください。

**Q. Ollama や LM Studio に入れたモデルは。**
`host` が既知の置き場を自動で調べます。特定のフォルダだけ見たいときは `local` か `scan-dir` に直接渡してください。

**Q. 新しい悪性モデルが出たら。**
ツールを更新するか、[ioc.md](ioc.md) の手順で自分の IOC ファイルを `--ioc` で追加します。
