# Command reference

[日本語](../ja/usage.md) · [README](../../README.md)

```
hf-model-audit [--version] <command> [options]
```

| Command | Phase | Purpose |
|---|---|---|
| [`repo`](#repo) | Before pull | Inspect a Hugging Face repository through the read-only API |
| [`gguf`](#gguf) | After pull | Inspect one or more local GGUF files |
| [`scan-dir`](#scan-dir) | After pull | Find and inspect every GGUF under directories |
| [`template-diff`](#template-diff) | Compare | Diff a chat template against the base model |
| [`host`](#host) | On machine | Look for known bad models and traces on this computer |

## Common options

Available on every command.

| Option | Description |
|---|---|
| `--json` | Print machine-readable JSON instead of text ([format](json-output.md)) |
| `-v`, `--verbose` | Also print every `INFO` finding |
| `--no-color` | Disable ANSI colors (also honored: `NO_COLOR=1`) |
| `--ioc FILE` | Extra IOC JSON merged with the bundled list. Repeatable ([format](ioc.md)) |

## `repo`

```bash
hf-model-audit repo <owner/name | https://huggingface.co/owner/name> [options]
```

Fetches repository metadata, the author's profile and model list, README, file tree and commit history. For GGUF files it downloads **only the header** with HTTP Range requests (usually 2–8 MB per file) and checks the template and the exact expected file size.

| Option | Default | Description |
|---|---|---|
| `--revision REV` | `main` | Branch, tag or commit to inspect |
| `--max-gguf N` | `6` | Number of GGUF files whose headers are fetched. Smallest and largest files are sampled first. `0` = all |
| `--tail-limit SIZE` | `64M` | Upper bound of trailing data scanned remotely (`K`/`M`/`G` suffixes) |
| `--no-base` | off | Skip the template comparison with `base_model` from the model card |
| `--show-template` | off | Print full templates and the diff against the base model (implies `-v`) |
| `--trusted FILE` | — | Extra allowlist JSON. Repeatable ([format](ioc.md#allowlist)) |

Typical run time: 5–15 s with `HF_TOKEN`. Without a token, Hugging Face may answer `429` and the tool waits for the `retryAfter` value.

## `gguf`

```bash
hf-model-audit gguf <file.gguf> [<file.gguf> ...] [options]
```

| Option | Default | Description |
|---|---|---|
| `--show-template` | off | Print every embedded chat template in full |
| `--tail-limit SIZE` | unlimited | Upper bound of trailing data to scan |

The parser reads only the header and tensor table, then scans the region after the last tensor (and any unexplained gaps between tensors). File names that match a known bad model are reported as `CRITICAL` even if the content looks clean.

## `scan-dir`

```bash
hf-model-audit scan-dir <dir> [<dir> ...] [--tail-limit SIZE]
```

Recursively finds `*.gguf` (skipping `node_modules`, `.git`, virtualenvs, …) and runs the `gguf` checks on each. It also checks split sets (`-00001-of-00012.gguf` …) for missing shards and mixed shard counts, which helps with large torrents. With `--json` the output is a list of reports.

## `local`

```bash
hf-model-audit local <folder> [<folder> ...] [--show-template] [--tail-limit SIZE]
```

Checks a downloaded model folder as a whole. Use it for models from outside Hugging Face (torrents, mirrors, extracted ZIPs), for `huggingface-cli download` targets, and for Hugging Face cache `snapshots/<rev>` folders. No network access.

| Option | Default | Description |
|---|---|---|
| `--show-template` | off | Print every chat template found, in full |
| `--tail-limit SIZE` | unlimited | Limit for scanning trailing data of GGUF / safetensors files |

Covers: GGUF (same checks as `gguf`, plus missing shards), safetensors (header, trailing data, truncation, `__metadata__`, index), pickle-based files (`.bin` `.pt` `.pth` `.ckpt` `.pkl` `.pickle` `.joblib`; called functions are listed statically, nothing is unpickled), templates (`*.jinja`, `tokenizer_config.json`, `chat_template.json`), `auto_map` (`trust_remote_code`), bundled `*.py`, `Modelfile`, README, unexpected files (executables, native libraries, scripts, archives) and symlinks leaving the folder (Hugging Face cache `snapshots` → `blobs` links are treated as normal). `.git`, `node_modules` and virtualenvs are skipped.

See [manual.md](manual.md#5-after-download-check-a-whole-model-folder-local) for the workflow.

## `template-diff`

```bash
hf-model-audit template-diff <target> --base <base>
```

`<target>` and `<base>` can each be:

- a local `.gguf` file (uses `tokenizer.chat_template`)
- a local `.jinja` / `tokenizer_config.json` / `chat_template.json`
- a Hugging Face repository (`owner/name`) — resolved from GGUF metadata, `chat_template.jinja`, `tokenizer_config.json` or `chat_template.json`, in that order

The result is `OK` if identical, `INFO` if different, and `WARN`/`CRITICAL` when **lines added relative to the base** contain suspicious patterns that the base does not have. The unified diff is always printed.

## `host`

```bash
hf-model-audit host [--root DIR ...] [--no-walk] [--deep] [--history] [--tail-limit SIZE]
```

| Option | Default | Description |
|---|---|---|
| `--root DIR` | home + known stores | Directories to walk for GGUF files. Repeatable |
| `--no-walk` | off | Only look at known model stores (fast) |
| `--deep` | off | Run the full `gguf` check on every GGUF found |
| `--tail-limit SIZE` | `512M` | Upper bound of trailing data scanned per file with `--deep` |
| `--history` | off | Also scan shell history (zsh / bash / fish / PowerShell PSReadLine). Only matching lines are printed |

Known model stores: Hugging Face cache (`$HF_HUB_CACHE`, `$HF_HOME/hub`), LM Studio (`~/.lmstudio/models`, `~/.cache/lm-studio/models`), llama.cpp cache, GPT4All, Jan, Ollama (`$OLLAMA_MODELS`, `~/.ollama/models`, `/usr/share/ollama/.ollama/models`).

Checks by OS (all read-only):

| OS | What is checked |
|---|---|
| All | Known-malware SHA-256 in Downloads / Desktop / temp / AppData (size-filtered). Agent auto-approve settings: Claude Code (`~/.claude/settings*.json`: `bypassPermissions`, `Bash(*)`), Codex (`~/.codex/config.toml`: `approval_policy = "never"`, `danger-full-access`), Aider (`yes-always`), OpenCode (`permission.bash = allow`). Shell history with `--history` |
| Windows | Known trace paths, `reg query` of `Run` / `RunOnce` / `StartupApproved`, `tasklist`, `Get-ScheduledTask` (via PowerShell), `ipconfig /displaydns` |
| macOS | `~/Library/LaunchAgents`, `/Library/LaunchAgents`, `/Library/LaunchDaemons` (except `com.apple.*`), `crontab -l` and `/etc/crontab`, shell rc files, executables (Mach-O/ELF) in `/tmp`, `/private/tmp`, `/var/tmp`, `$TMPDIR`, running processes (`ps`) |
| Linux | systemd units and timers (user: `~/.config/systemd/user`, system: `/etc/systemd/system`), `crontab -l`, `/etc/crontab`, `/etc/cron.d`, `/var/spool/cron`, `~/.config/autostart` and `/etc/xdg/autostart`, shell rc files and `/etc/profile.d`, `/etc/ld.so.preload`, executables in `/tmp`, `/var/tmp`, `/dev/shm`, processes from `/proc` |

How persistence entries are judged:

- **CRITICAL** — the command matches a dangerous pattern (download-and-execute, reverse shell, Base64-decode-to-shell, quarantine removal, …), a persistence entry launches something from a temp folder, or a known IOC name/domain appears.
- **WARN** — weaker signals that are often legitimate: a user-level job repeating every 10 minutes or more often (user cron, user systemd timer, `StartInterval` in `~/Library/LaunchAgents`), `@reboot` in a user crontab, an executable lying in a temp folder, a process running from `/tmp`.
- System-wide cron jobs, timers and `/Library/LaunchDaemons` are **not** flagged for frequency alone (distributions and MDM/VM agents ship many, e.g. `sysstat` every 10 minutes).
- macOS Login Items (Background Items) are not readable without admin rights — check them in System Settings → General → Login Items.

> [!NOTE]
> `host` never deletes or stops anything. If it finds traces, keep them as evidence and follow [incident response](incident-response.md).

## Environment variables

| Variable | Used for |
|---|---|
| `HF_TOKEN` / `HUGGING_FACE_HUB_TOKEN` | Hugging Face API token (read scope is enough). Falls back to `$HF_HOME/token` |
| `HF_ENDPOINT` | Alternative Hub endpoint (mirrors, self-hosted) |
| `HF_HOME`, `HF_HUB_CACHE` | Location of the Hugging Face cache for `host` |
| `OLLAMA_MODELS` | Location of Ollama models for `host` |
| `NO_COLOR` | Disable colors |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Worst finding is `OK` / `INFO` |
| 1 | Worst finding is `WARN` |
| 2 | Worst finding is `CRITICAL` |
| 3 | Error (network, API, interrupted) |

For multiple files, the highest code wins.
