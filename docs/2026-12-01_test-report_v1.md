# hf-model-audit v0.1.0 テストレポート（2026-12-01）

## 自動テスト

`pytest`: **24 passed**（Python 3.13 / Linux）、`pyflakes`: 指摘なし

| 区分 | 検証内容 | 結果 |
|---|---|---|
| パーサー | 公式 `gguf.GGUFReader` とテンソル位置・バイト数が完全一致 | OK |
| 末尾データ | PE 追記 / 詰め物の後ろに PE（Huihui 型）/ PE の後ろに詰め物 / ZIP / gzip を CRITICAL | OK |
| 誤検知 | PE ヘッダーのない偶然の `MZ` は CRITICAL にしない（WARN 止まり） | OK |
| テンプレート | timdedid 型（条件付き `[SYSTEM DIRECTIVE]` + PowerShell）、文字列連結の難読化、ゼロ幅文字 | OK |
| メタデータ | テンプレート以外の文字列フィールドの危険語句 | OK |
| repo | Mir2k 型の模擬（新規作者・空リポジトリ12件・README 指示・公開4日後の差し替え・PE 追記・元モデルにない追加）を全項目検出 | OK |
| repo | 許可リスト作者 + 正常 GGUF + 元テンプレートと一致 → 判定 OK | OK |
| Range 取得 | 20MB のファイルでもヘッダー取得は 2MB 1ブロックのみ | OK |
| host | HF キャッシュの IOC、Ollama の IOC 名 + テンプレート blob、改名された PE 入り GGUF を検出 | OK |
| host (Windows) | `%APPDATA%\ollie`、`ollie.exe` プロセス、10分おき + 非表示 + bypass のタスク、DNS キャッシュ（`\Microsoft\` の正規10分タスクは除外） | OK |
| CLI | 終了コード 0/2、`--json`、`scan-dir`、`template-diff`、URL 形式のリポジトリ名 | OK |

## 実環境での確認（Hugging Face API）

| 対象 | 結果 |
|---|---|
| `Mir2k/Huihui-Qwen3.5-9B-abliterated-GGUF`（実際の悪性リポジトリ） | **CRITICAL**: IOC 一致、HF により無効化済み、作者の活動歴12日 |
| `unsloth/Qwen3-1.7B-GGUF` | OK。3.2GB の BF16 を Range で解析し「テンソル終端 = ファイルサイズ」を確認 |
| `bartowski/Qwen_Qwen3-0.6B-GGUF` | OK（約6.5秒、HF_TOKEN なし） |
| `unsloth/Kimi-K2-Instruct-GGUF` | OK（分割 GGUF、通信 8MB） |
| `template-diff unsloth/Qwen3-1.7B-GGUF --base Qwen/Qwen3-1.7B` | 差分あり（INFO、unsloth のツール呼び出し修正）を正しく表示 |
| `host --no-walk`（Linux） | OK |

### 誤検知の確認（実在テンプレート14種）

Llama 3.1 / Llama 3.2 / gpt-oss / Gemma 3 / DeepSeek-R1-Qwen3 / GLM-4.5 / Phi-4-mini / Granite 3.3 / llm-jp-3.1 / Devstral / Qwen3-Thinking / Qwen3-Coder / Kimi K2 / Qwen3

- 調整前は2件鳴った → Kimi K2 の `'image' in content`（マルチモーダルの正規の分岐）は除外に修正済み
- Qwen3-Coder の「do not tell the user about function calls」は WARN のまま残した（正規だが、全文を読むきっかけとして妥当）

## 未検証・既知の制約

- Windows・macOS の実機での `host` は未実行（Windows 固有処理はコマンド出力を差し替えたテストのみ）→ GitHub Actions の3 OS で実行する CI を同梱
- 本物のマルウェア検体での検証はしていない（入手・実行しない方針。無害なダミーのみ）
- 未ログインの HF API はレート制限（429）で待たされることがある → `HF_TOKEN` 推奨
- コミット履歴は API の1ページ分（約50件）まで
