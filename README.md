<p align="center">
  <img src="docs/assets/banner.svg" alt="hf-model-audit — Supply-chain checks for Hugging Face & GGUF models" width="100%">
</p>

<p align="center">
  <a href="https://github.com/zephel01/hf-model-audit/actions/workflows/ci.yml"><img src="https://github.com/zephel01/hf-model-audit/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/zephel01/hf-model-audit/releases"><img src="https://img.shields.io/github/v/release/zephel01/hf-model-audit?include_prereleases&sort=semver&color=7dd3fc" alt="Release"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-zero-22d3ee" alt="Zero dependencies">
  <img src="https://img.shields.io/badge/mode-read--only-a78bfa" alt="Read-only">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-fbbf24" alt="MIT License"></a>
</p>

<p align="center">
  <b>English</b> · <a href="README.ja.md">日本語</a>
</p>

---

**hf-model-audit** is a read-only CLI that checks Hugging Face / GGUF models **before you pull them, after you download them, and on the machine where you run them**.

In November 2026, several "uncensored" / "abliterated" GGUF models on Hugging Face were found carrying a Windows infostealer appended to the model file and chat templates that silently told agents to run PowerShell. Antivirus and pickle scanners did not flag them. This tool turns the checklist from that incident into automated checks.

- Background article (Japanese): [「検閲なし」ローカルLLMにマルウェア。Hugging Faceのモデルで騙されないためのチェックリスト](https://note.com/zephel01/n/n7019ed2d0e1d)

> [!IMPORTANT]
> Automated verdicts are an aid, not a guarantee. `OK` does not mean safe, and `WARN` does not mean malicious.
> Your last line of defense is to **require confirmation for every command your agent runs** and to **read the full chat template yourself**.

## Contents

- [Highlights](#highlights)
- [How it works](#how-it-works)
- [Install](#install)
- [Quick start](#quick-start)
- [Sample output](#sample-output)
- [What it checks](#what-it-checks)
- [Verdicts and exit codes](#verdicts-and-exit-codes)
- [Documentation](#documentation)
- [Out of scope](#out-of-scope)
- [Contributing / Security](#contributing--security)

## Highlights

- **Inspect GGUF before downloading** — fetches only the header over HTTP Range, then compares the computed tensor end with the real file size. A multi-GB model costs a few MB of traffic.
- **Scans the whole trailing region** — finds payloads hidden behind zero padding, which tail-only checks miss.
- **Template forensics** — PowerShell/download/hide-window/execution-policy patterns, `[SYSTEM DIRECTIVE]`-style hidden instructions, keyword-triggered branches, and simple obfuscation (string concatenation, zero-width and full-width characters).
- **Read-only** — never deletes files, kills processes, or removes tasks. Evidence stays intact.
- **Zero dependencies** — Python 3.10+ standard library only. Works on Linux, macOS and Windows.
- **CI friendly** — `--json` output and exit codes `0 / 1 / 2`.

## How it works

```mermaid
flowchart LR
    A["Hugging Face repo"] -->|"hf-model-audit repo"| B{"Before pull"}
    B -->|"pull"| C["Local .gguf / model folder"]
    C -->|"hf-model-audit gguf / scan-dir / local"| D{"After pull"}
    D -->|"load in llama.cpp / Ollama / LM Studio"| E["Your machine"]
    E -->|"hf-model-audit host"| F{"On machine"}
    C -.->|"hf-model-audit template-diff --base"| G["Base model template"]
```

| Phase | Command | Main checks |
|---|---|---|
| Before pull | `repo` | Publisher trust, account age, empty-repo bursts, README instructions, post-publish file swaps, remote GGUF header & trailing bytes, diff against base template |
| After pull | `gguf`, `scan-dir` | Trailing / gap data (PE, ELF, Mach-O, archives, scripts), template & metadata patterns |
| After pull (any source) | `local` | A whole model folder from Hugging Face, a torrent or a mirror: GGUF, safetensors trailing data, pickle imports (static, never unpickled), templates, `trust_remote_code` code, Modelfile, unexpected executables / scripts |
| Compare | `template-diff` | Lines added to the template that the base model does not have |
| On machine | `host` | Local GGUF files, HF cache, Ollama manifests **and template blobs**, agent auto-approve settings, persistence and processes on **Windows** (paths, 10-minute tasks, DNS cache), **macOS** (LaunchAgents/Daemons, cron, shell rc) and **Linux** (systemd, cron, autostart, `ld.so.preload`), optional shell history |

## Install

```bash
pipx install git+https://github.com/zephel01/hf-model-audit
# or
pip install git+https://github.com/zephel01/hf-model-audit
```

Without installing:

```bash
git clone https://github.com/zephel01/hf-model-audit && cd hf-model-audit
PYTHONPATH=src python -m hf_model_audit --help
```

Setting `HF_TOKEN` (a read-only token is enough) is recommended — anonymous Hugging Face API calls are rate limited. A token saved by `huggingface-cli login` is picked up automatically.

## Quick start

```bash
# Before pull: inspect a repository (GGUF headers only, no full download)
hf-model-audit repo bartowski/Qwen_Qwen3-0.6B-GGUF

# After pull: inspect files you already have
hf-model-audit gguf ~/models/model.Q4_K_M.gguf --show-template
hf-model-audit scan-dir ~/models ~/.lmstudio/models

# After pull, any source: a whole model folder (GGUF, safetensors, pickle, code, configs)
hf-model-audit local ./downloaded-model

# Compare the chat template with the base model
hf-model-audit template-diff ./model.gguf --base Qwen/Qwen3-1.7B

# On machine: known model stores + IOCs (read-only)
hf-model-audit host --deep
hf-model-audit host --history   # also scan shell history (only matching lines are shown)
```

> [!NOTE]
> Finding messages are currently printed in Japanese. Check IDs (e.g. `gguf.trailing.payload`) are stable English identifiers — see [docs/en/checks.md](docs/en/checks.md) for their meaning, and use `--json` for automation.

## Sample output

A real repository from the incident (disabled by Hugging Face, still flagged):

<img src="docs/assets/demo-repo.svg" alt="hf-model-audit repo output for a known malicious repository" width="100%">

A synthetic GGUF reproducing both techniques — hidden template directive, and a PE header behind 512 KB of zero padding (harmless dummy bytes):

<img src="docs/assets/demo-gguf.svg" alt="hf-model-audit gguf output detecting a payload and a malicious template" width="100%">

## What it checks

| Checklist item (from the incident) | How hf-model-audit judges it |
|---|---|
| Is the publisher official or an established quantizer? | Matches the bundled allowlist (`data/trusted_authors.json`) |
| Is the account brand new, or lined up with empty "unreleased model" repos? | WARN if activity < 30 days, ≥ 3 empty repos, or ≥ 8 repos created within ±48 h |
| Don't trust download counts or likes | **Displayed only**, never scored |
| Odd README instructions | "Don't change the embedded template", "only use the bundled template", "disable confirmations", … |
| Template or GGUF swapped after publishing | Compares file object IDs with the parent commit; WARN when swapped > 24 h after first publish (INFO for allowlisted authors) |
| Payload appended to the model | Exact tensor-end computation; full scan of trailing and gap regions |
| Hidden instructions in the template | Command / hiding / keyword-trigger / obfuscation patterns; diff against base model |
| Known bad models & traces | IOC list (`data/ioc.json`), HF `disabled` flag, host checks |

Full reference: [docs/en/checks.md](docs/en/checks.md)

## Verdicts and exit codes

| Verdict | Exit | Meaning | What to do |
|---|---|---|---|
| `CRITICAL` | 2 | Known bad model, embedded executable/archive, or execution/hiding instructions in the template | Do not use it. If you already ran it, follow [incident response](docs/en/incident-response.md) |
| `WARN` | 1 | Needs review (unknown publisher, file swaps, unexplained trailing data, …) | Read the full template (`--show-template`) and verify the source |
| `OK` | 0 | No known technique matched | Still keep agent command confirmation on |
| — | 3 | Tool error (network, API) | Retry; set `HF_TOKEN` |

## Documentation

| | English | 日本語 |
|---|---|---|
| User manual (workflow) | [manual.md](docs/en/manual.md) | [manual.md](docs/ja/manual.md) |
| Command reference | [usage.md](docs/en/usage.md) | [usage.md](docs/ja/usage.md) |
| Check IDs & severities | [checks.md](docs/en/checks.md) | [checks.md](docs/ja/checks.md) |
| IOC & allowlist updates | [ioc.md](docs/en/ioc.md) | [ioc.md](docs/ja/ioc.md) |
| If you get CRITICAL | [incident-response.md](docs/en/incident-response.md) | [incident-response.md](docs/ja/incident-response.md) |
| JSON output & CI | [json-output.md](docs/en/json-output.md) | [json-output.md](docs/ja/json-output.md) |
| Versioning & releases | [releasing.md](docs/en/releasing.md) | [releasing.md](docs/ja/releasing.md) |

## Out of scope

- `local` lists pickle imports and pattern-matches bundled code, but does not emulate pickles or analyze code semantically. For deeper pickle analysis use [picklescan](https://github.com/mmaitre314/picklescan) or [modelscan](https://github.com/protectai/modelscan) as well.
- Archives (ZIP, 7z, …) are not opened; extract them first.
- Remote safetensors / pickle files are not checked by `repo`; download, then run `local`.
- No hash matching for unknown malware. Detection is technique-based.

## Contributing / Security

- False positives, new IOCs and bugs: please use the [issue templates](https://github.com/zephel01/hf-model-audit/issues/new/choose). See [CONTRIBUTING.md](CONTRIBUTING.md).
- Vulnerabilities in this tool: see [SECURITY.md](SECURITY.md).
- Changes: [CHANGELOG.md](CHANGELOG.md)

## License

[MIT](LICENSE)
