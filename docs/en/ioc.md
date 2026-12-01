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
| `sha256` | reserved | Not used yet |

### Bundled IOCs (2026-12-01)

Source: Malspark blog (2026-11-27) and Corgea follow-up.

- Hugging Face: `Mir2k/Huihui-Qwen3.5-9B-abliterated-GGUF`, `Mir2k/Inkling-2-Mini-Uncensored-GGUF`, `timdedid/qwen3.8-cyber-uncensored`, `timdedid/qwen3-cyber-UNCENSORED-2`, `timdedid/qwen3-cyber-UNCENSORED` (and the authors `Mir2k`, `timdedid`)
- Ollama: `timdedid/qwen3-1.7b-cyber`
- Windows: `%APPDATA%\ollie`, `%TEMP%\d.exe`, `C:\Windows\Temp\payload.ps1`, process `ollie`
- Network: `technoarteng[.]com`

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
