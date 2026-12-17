# IOC and allowlist updates

[日本語](../ja/ioc.md) · [README](../../README.md)

hf-model-audit ships two data files in `src/hf_model_audit/data/`:

| File | Purpose |
|---|---|
| `ioc.json` | Known bad repositories, authors, Ollama models, file names, Windows paths, process names, task keywords and domains |
| `trusted_authors.json` | Official publishers and established quantizers |

You can extend both **without editing the package** — pass extra JSON files and they are merged with the bundled data (lists are concatenated, duplicates removed).

```bash
hf-model-audit host --ioc ./my-ioc.json
hf-model-audit repo owner/name --ioc ./my-ioc.json --trusted ./my-trusted.json
```

## IOC format

All keys are optional lists of strings. Matching is case-insensitive.

```json
{
  "hf_repos": ["owner/bad-repo"],
  "hf_authors": ["bad-owner"],
  "ollama_models": ["namespace/model"],
  "filename_hints": ["bad-model-name"],
  "windows_paths": ["%APPDATA%\\something", "C:\\Windows\\Temp\\payload.ps1"],
  "process_names": ["something"],
  "task_keywords": ["something"],
  "domains": ["example.invalid"],
  "registry_run_values": ["Something"],
  "files": [{"name": "x.exe", "size": 123456, "sha256": "..."}],
  "sha256": []
}
```

| Key | Used by | How it matches |
|---|---|---|
| `hf_repos` | `repo`, `host` (HF cache) | Exact `owner/name` |
| `hf_authors` | `repo`, `host` | Owner part of the repository / Ollama namespace |
| `ollama_models` | `host` | `namespace/model` from Ollama manifests and `ollama list` |
| `filename_hints` | `gguf`, `scan-dir`, `host` | Substring of the file path |
| `windows_paths` | `host` (Windows) | `%VAR%` is expanded, then existence is checked |
| `process_names` | `host` (Windows) | Image name without `.exe` |
| `task_keywords` | `host` (Windows) | Substring of task path/name/actions |
| `domains` | `host` (Windows) | Substring of `ipconfig /displaydns` output |
| `registry_run_values` | `host` (Windows) | Value names under `Run`, `RunOnce`, `StartupApproved\\Run` |
| `files` | `host` (all OS) | `{name, size, sha256}` — files of this size in Downloads / Desktop / temp / AppData are hashed and compared |
| `sha256` | reference | Plain list of known hashes (matching uses `files`) |

### Bundled IOCs (2026-12-17)

Sources: Malspark blog (2026-11-27), Corgea follow-up, JFrog Security Research (2026-12-15, "Agent Takeout").

- Hugging Face: `Mir2k/Huihui-Qwen3.5-9B-abliterated-GGUF`, `Mir2k/Inkling-2-Mini-Uncensored-GGUF`, `timdedid/qwen3.8-cyber-uncensored`, `timdedid/qwen3-cyber-UNCENSORED-2`, `timdedid/qwen3-cyber-UNCENSORED` (and the authors `Mir2k`, `timdedid`)
- Ollama: `timdedid/qwen3-1.7b-cyber`
- Windows: `%APPDATA%\ollie`, `%TEMP%\d.exe`, `C:\Windows\Temp\payload.ps1`, process `ollie`
- Network: `technoarteng[.]com`
- JFrog / AmbreAi (2026-12-15): `AmbreAi/Qwen4-35B-A3B-Uncensored-GGUF` (and the author `AmbreAi`); delivery `cdn78[.]surge[.]sh`; mining pool `pool[.]supportxmr[.]com`; Tor C2 `aghvsjoomolwovvuhaqeeqj2hstdodgefrzncijqqsodwy73ian6a3yd[.]onion`; `%APPDATA%\crashpad\Crashpad.exe`, `watchdog.pid`, `installed.dat`; Run value `Crashpad`; task `Crashpad_task`; process `Crashpad`; SHA-256 `8c3910bd75b7efe0418a222b137f60df16f01065984300bcc1a973233d72a0b3` (11,500,544 bytes)
- `Crashpad` is matched as an exact process / value name, so Chrome's and Electron's `crashpad_handler` are **not** flagged

## Allowlist

```json
{
  "official": ["my-company"],
  "quantizers": ["my-trusted-quantizer"]
}
```

Being on the allowlist only changes how `repo.author_*` and `repo.replaced_after_publish` are reported. **Templates and file contents are always checked**, because accounts can be compromised and names can be imitated (the incident used a well-known abliteration author's naming).

## Reporting a new IOC

Please open an issue with the **New IOC** template and include:

- The repository / model / path / domain
- A public source (blog, advisory, Hugging Face discussion)
- Whether it is still reachable

Please **do not attach malware samples** to issues. Hashes and links to public analyses are enough.
