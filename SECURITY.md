# Security Policy / セキュリティポリシー

## Reporting a vulnerability in hf-model-audit

If you find a vulnerability **in this tool itself** (for example, a crafted GGUF that crashes the parser, makes it hang, or lets a payload evade detection in a way that looks like a design flaw), please report it privately via **[GitHub Security Advisories](https://github.com/zephel01/hf-model-audit/security/advisories/new)** instead of opening a public issue.

Please include:

- Version (`hf-model-audit --version`) and OS
- Steps to reproduce, or a **harmless** proof-of-concept file
- Expected and actual behavior

You will get an initial response within 7 days.

**Do not send live malware.** Hashes, links to public analyses, or a synthetic file that reproduces the structure are enough.

## Reporting malicious models

A malicious model on Hugging Face or Ollama is **not** a vulnerability in this tool. Please:

1. Report it to the platform (Hugging Face: "Report" on the model page; Ollama: the model's page).
2. Open a public **New IOC** issue here so others can detect it.

## Supported versions

Only the latest release receives fixes.

---

## hf-model-audit 自体の脆弱性の報告

**このツール自体**の脆弱性（細工した GGUF でパーサーが落ちる・止まる、設計上の欠陥と思われる方法でペイロードが検出をすり抜ける、など）を見つけた場合は、公開 Issue ではなく **[GitHub Security Advisories](https://github.com/zephel01/hf-model-audit/security/advisories/new)** から非公開で報告してください。

含めてほしい情報:

- バージョン（`hf-model-audit --version`）と OS
- 再現手順、または**無害な**再現用ファイル
- 期待した動作と実際の動作

7日以内に一次回答します。

**本物のマルウェアは送らないでください。** ハッシュ、公開分析へのリンク、構造だけを再現した合成ファイルで十分です。

## 悪性モデルの報告

Hugging Face や Ollama 上の悪性モデルは、このツールの脆弱性ではありません。次の対応をお願いします。

1. 配布プラットフォームに報告する（Hugging Face はモデルページの「Report」、Ollama はモデルのページ）。
2. ほかの人も検出できるよう、このリポジトリに公開の **New IOC** Issue を立てる。

## サポート対象

修正は最新リリースにのみ提供します。
