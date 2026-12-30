# User manual

[日本語](../ja/manual.md) · [README](../../README.md) · [Command reference](usage.md) · [Check IDs](checks.md)

This manual follows the life of a local LLM model — find it, download it, store it, use it — and says what to run at each step. Options are in [usage.md](usage.md); result IDs are in [checks.md](checks.md).

## Contents

1. [Install and set up](#1-install-and-set-up)
2. [The big picture](#2-the-big-picture)
3. [Before download: check the Hugging Face repo (`repo`)](#3-before-download-check-the-hugging-face-repo-repo)
4. [After download: check GGUF files (`gguf` / `scan-dir`)](#4-after-download-check-gguf-files-gguf--scan-dir)
5. [After download: check a whole model folder (`local`)](#5-after-download-check-a-whole-model-folder-local)
6. [Compare templates with the base model (`template-diff`)](#6-compare-templates-with-the-base-model-template-diff)
7. [Check the machine for traces (`host`)](#7-check-the-machine-for-traces-host)
8. [Reading results and what to do next](#8-reading-results-and-what-to-do-next)
9. [Automation (JSON, CI, schedules)](#9-automation-json-ci-schedules)
10. [FAQ](#10-faq)

## 1. Install and set up

Python 3.10 or later. No third-party libraries.

```bash
pipx install git+https://github.com/zephel01/hf-model-audit
hf-model-audit --version
```

Upgrade with `pipx upgrade hf-model-audit` (or `pip install -U git+https://github.com/zephel01/hf-model-audit`). Known-bad indicators (IOCs) ship with the tool, so **upgrade when new cases are published**.

`repo` hits Hugging Face rate limits quickly without a token, so set a read-only one:

```bash
export HF_TOKEN=hf_xxx            # not needed if you ran huggingface-cli login
```

`local`, `gguf`, `scan-dir` and `host` make no network requests (only `template-diff --base <repo>` fetches the base template).

## 2. The big picture

| When | What is checked | Command |
|---|---|---|
| Before download | Publisher, history, README, remote GGUF headers | `repo <owner/name>` |
| After download (one GGUF) | Trailing data, template, metadata | `gguf <file>` |
| After download (many GGUFs) | The above in bulk, plus missing split shards | `scan-dir <dir>` |
| After download (a model folder) | GGUF, safetensors, pickle, configs, bundled code, unexpected files | `local <folder>` |
| When in doubt | Template differences from the base model | `template-diff <file> --base <repo>` |
| After use, and regularly | Persistence, processes and traces on the machine | `host` |

If you remember only three: **`repo` before download, `local` after download, `host` after loading**.

## 3. Before download: check the Hugging Face repo (`repo`)

```bash
hf-model-audit repo unsloth/Qwen3-1.7B-GGUF
hf-model-audit repo someone/Model-GGUF --max-gguf 3   # limit the number of GGUFs fetched
```

Only GGUF **headers** are fetched with HTTP Range requests — a few MB even for models of tens of GB.

Main questions:

- Is the author on the allowlist? Is the account very new? Is it mass-creating empty repos?
- Does the README contain odd instructions such as "do not change the template" or "turn off confirmations"?
- Were GGUFs or templates replaced long after publishing, or re-split into a different shard count?
- Is the repo a known-bad model (IOC) or disabled by Hugging Face?

The most common `WARN` is "author not on the allowlist". That alone is not proof of danger, but if you use the model, run `local` on it after downloading.

## 4. After download: check GGUF files (`gguf` / `scan-dir`)

```bash
hf-model-audit gguf ~/models/model.Q4_K_M.gguf
hf-model-audit gguf ~/models/model.Q4_K_M.gguf --show-template   # print the full template
hf-model-audit scan-dir ~/models ~/.lmstudio/models
```

The end of tensor data is computed from the header, and everything after it (and unexplained gaps) is scanned for executables, archives and scripts. The chat template and metadata strings are checked against command-execution, hiding, keyword-trigger and obfuscation patterns.

`scan-dir` is enough for folders that hold only GGUFs. If a folder also has safetensors or `.bin` files, use `local`.

## 5. After download: check a whole model folder (`local`)

Use it on models you got outside Hugging Face (torrents, mirrors, files shared by someone, an extracted ZIP) and on folders created by `huggingface-cli download` — **before loading them**.

```bash
hf-model-audit local ./Qwen3-1.7B
hf-model-audit local ~/Downloads/leaked-model ~/models/another   # several folders
# A Hugging Face cache snapshot
hf-model-audit local ~/.cache/huggingface/hub/models--Qwen--Qwen3-1.7B/snapshots/<rev>
```

Files are only read. Nothing is loaded, no pickle is unpickled and no bundled code is run.

### What is checked

| Target | What | Main IDs |
|---|---|---|
| `*.gguf` | Same as `gguf`, plus missing shards | `gguf.*` |
| `*.safetensors` | Header consistency, extra data at the end (CRITICAL if it is an executable), truncation, `__metadata__` strings | `local.safetensors_*` |
| `model.safetensors.index.json` | All listed shards present, none outside the folder | `local.safetensors_missing` |
| `.bin` `.pt` `.pth` `.ckpt` `.pkl` `.pickle` `.joblib` | Functions the pickle would call, listed statically (`os.system`, `eval` … are CRITICAL) | `local.pickle_*` |
| `tokenizer_config.json` / `chat_template.json` / `*.jinja` | Template patterns; templates that differ between files | `gguf.template.*`, `local.template_mismatch` |
| `auto_map` in `config.json` etc. | Needs `trust_remote_code=True` (bundled code will run) | `local.remote_code` |
| Bundled `*.py` | exec of decoded data, reverse shells, download-and-run, reading credentials | `local.code` |
| `Modelfile` | `SYSTEM` / `TEMPLATE` patterns; `FROM` pointing outside the folder | `local.modelfile` |
| `README.md` | Odd instructions; names of never-released models (Gemini, Claude, GPT-4/5, "leaked") | `local.readme`, `gguf.claims_closed_model` |
| Everything else | Executables (PE/ELF/Mach-O), native libraries, scripts, archives, symlinks leaving the folder | `local.executable` etc. |

### Example output

```
[CRITICAL] pickle が危険な関数を呼び出します: pytorch_model.bin
    読み込んだ時点でコードが実行されます。torch.load や transformers で開かないでください。
    - posix.system
[WARN] trust_remote_code が必要な設定です: config.json
    - AutoModelForCausalLM: modeling_x.XModel
[CRITICAL] 同梱の Python に要確認の処理があります: modeling_x.py
    - L2 デコードした文字列をコードとして実行: exec(base64.b64decode(...
```

Messages are currently in Japanese; the IDs and evidence lines are what to look at.

### How to judge

- **`local.pickle_danger`**: do not open the file. Older PyTorch versions are not protected even with `weights_only=True`. Look for a safetensors version.
- **`local.pickle_unknown`**: a function not normally needed to load weights. It can be a leftover from training code; decide from the function names in the evidence.
- **`local.remote_code`**: common for legitimate models such as DeepSeek or Phi-3. Check whether `local.code` fired in the same run, and where the code comes from (the official repo?).
- **`local.safetensors_trailing`**: a valid safetensors file ends where the tensors end. An executable signature in the extra data makes it CRITICAL.
- **`local.executable`** / **`local.script`**: model releases do not normally include these. Do not run them.
- **`local.archive`**: contents are not checked. Extract and run `local` again.

## 6. Compare templates with the base model (`template-diff`)

```bash
hf-model-audit template-diff ./model.Q4_K_M.gguf --base Qwen/Qwen3-1.7B
hf-model-audit template-diff ./model.Q4_K_M.gguf --base ./original_template.jinja   # a file works too
```

Shows lines in the quantized model's template that the base model does not have. Quantizers sometimes fix templates legitimately, so read the added lines before deciding.

## 7. Check the machine for traces (`host`)

```bash
hf-model-audit host
hf-model-audit host --deep       # also scan trailing data of every GGUF (slow)
hf-model-audit host --history    # also check shell history (matching lines only)
```

Checks GGUFs in known model locations and Ollama templates, agent auto-approve settings, per-OS persistence (Windows tasks and registry, macOS LaunchAgents, Linux systemd and cron, …), processes, and hashes of known-bad files.

If you **already loaded** a suspicious model, run this first. On CRITICAL, go to [incident response](incident-response.md).

## 8. Reading results and what to do next

| Verdict | Exit code | Next step |
|---|---|---|
| `CRITICAL` | 2 | Do not use it. If it was already loaded or run, see [incident-response.md](incident-response.md) |
| `WARN` | 1 | Read the evidence and the full template (`--show-template`), check the source, then decide |
| `OK` | 0 | No known technique matched. Keep your agent's command confirmation on |
| — | 3 | Tool error. Retry; set `HF_TOKEN` |

`OK` is not proof of safety. Detection is technique-based and misses new tricks. Keep command confirmation on when agents use the model.

Report false positives through an [Issue](https://github.com/zephel01/hf-model-audit/issues/new/choose). Known ones are listed in [checks.md](checks.md#known-false-positives).

## 9. Automation (JSON, CI, schedules)

Every command has `--json`, and the exit code carries the verdict. `local` with several folders prints an array of reports.

```bash
# Check a freshly downloaded folder and stop on CRITICAL
hf-model-audit local ./downloaded --json > audit.json
if [ $? -ge 2 ]; then echo "blocked"; exit 1; fi
```

Only the CRITICAL IDs, with `jq`:

```bash
hf-model-audit local ./downloaded --json | jq -r '.findings[] | select(.severity=="CRITICAL") | .check'
```

See [json-output.md](json-output.md) for the JSON shape and a GitHub Actions example. Running `host` weekly from cron or Task Scheduler is a good habit.

## 10. FAQ

**Q. Is safetensors safe?**
As a weight format it is safer than pickle. But a model folder also contains configs, templates and code, and attacks through the template or `trust_remote_code` work regardless of the weight format. `local` checks all of them.

**Q. Does `local` use the GPU or much memory?**
No. It reads headers and trailing data, and only reads the pickle opcode stream. If scanning trailing data of large safetensors is slow, limit it with `--tail-limit 512M`.

**Q. Can it check a ZIP or 7z directly?**
No. Extract it and pass the folder.

**Q. What about models already in Ollama or LM Studio?**
`host` checks the known locations automatically. To check one folder, pass it to `local` or `scan-dir`.

**Q. A new malicious model was reported.**
Upgrade the tool, or add your own IOC file with `--ioc` as described in [ioc.md](ioc.md).
