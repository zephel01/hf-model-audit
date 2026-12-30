# Check IDs and severities

[日本語](../ja/checks.md) · [README](../../README.md)

Every finding has a stable `check` ID (shown in `--json`). Messages are human-readable and may change; IDs will not change without a note in the [CHANGELOG](../../CHANGELOG.md).

Severity order: `CRITICAL` > `WARN` > `OK` > `INFO`. The worst finding determines the verdict and exit code.

## `repo` — before pull

| ID | Severity | Meaning |
|---|---|---|
| `repo.ioc` | CRITICAL | Repository is on the known-bad list |
| `repo.ioc_author` | CRITICAL | Author is on the known-bad list |
| `repo.disabled` | CRITICAL | Hugging Face has disabled the repository |
| `repo.unavailable` | WARN | Repository info returned 401/403/404/410 — deleted, disabled or private |
| `repo.author_trusted` | OK | Author is in the allowlist (official or established quantizer) |
| `repo.author_unknown` | WARN | Author is not in the allowlist |
| `repo.author_age` / `repo.author_new` | OK / WARN | Account (or oldest repo) is older / younger than 30 days |
| `repo.author_empty_repos` | WARN | 3+ repositories by the author contain only `.gitattributes` / `README.md` |
| `repo.author_burst` | WARN | 8+ repositories created within ±48 h of this one |
| `repo.popularity` | INFO | Downloads and likes — **display only, never scored** |
| `repo.hf_scan` | INFO | Hugging Face's own scan status — for reference only |
| `repo.readme` | OK / WARN / CRITICAL | README contains odd instructions (see patterns below) |
| `repo.readme_missing` | INFO | No README |
| `repo.summary` | INFO | Created / last modified / `base_model` |
| `repo.replaced_after_publish` | WARN (INFO for allowlisted authors) | A GGUF or template file's content changed more than 24 h after first publish |
| `repo.replaced_early` | INFO | Content changed within 24 h of first publish |
| `repo.no_replacement` | OK | No content swaps found in the inspected history |
| `repo.template_mismatch` | WARN | GGUF files in the same repo embed different templates |
| `repo.gguf_restructured` | WARN (INFO for allowlisted authors) | GGUF files present at the first commit were removed and new ones added more than 24 h later (e.g. 12 shards re-split into 9) |
| `repo.modelfile` | OK / WARN / CRITICAL | An Ollama `Modelfile` in the repo has suspicious `SYSTEM` / `TEMPLATE` content |
| `repo.gguf_sampled` | INFO | Only some GGUF files were inspected (`--max-gguf`) |
| `repo.no_gguf` | INFO | No GGUF files (other formats are out of scope) |
| `repo.base_template` | INFO | Base model template could not be fetched |
| `repo.api_error`, `repo.author_api`, `repo.tree_api`, `repo.gguf_fetch` | WARN | An API call failed; the corresponding check was skipped |

Each inspected GGUF also produces the `gguf.*` findings below, and the base comparison produces `template.*` findings.

## `gguf` — file structure

| ID | Severity | Meaning |
|---|---|---|
| `gguf.trailing.none` | OK | File ends exactly at the last tensor (aligned) |
| `gguf.trailing.payload` | CRITICAL | Data after the tensors contains an executable (PE/ELF/Mach-O), archive (ZIP/gzip/7z/xz/zstd/CAB/RAR), script shebang or `powershell` text |
| `gguf.trailing.unknown` | WARN (≤ 64 KB) / CRITICAL (> 64 KB) | Non-zero trailing data of unknown type |
| `gguf.trailing.zeros` | INFO (≤ 4 KB) / WARN | Trailing data is all zeros |
| `gguf.gap` | WARN / CRITICAL | Unused region between tensors larger than the alignment; CRITICAL if it contains a signature |
| `gguf.truncated` | WARN | File is shorter than the tensor table says (incomplete download or tampered header) |
| `gguf.misaligned` | WARN | A tensor offset is not on the alignment boundary |
| `gguf.overlap` | WARN | Tensor regions overlap |
| `gguf.unknown_type` | WARN | Unknown tensor type; trailing-data check skipped |
| `gguf.parse_error` | WARN | Not a valid GGUF v2/v3 header |
| `gguf.io_error` | WARN | File could not be read |
| `gguf.ioc_name` | CRITICAL | File name matches a known bad model |
| `gguf.duplicate_key` | WARN / CRITICAL | A metadata key appears more than once. CRITICAL when a `tokenizer.*` / architecture key has different values (loaders differ in whether they use the first value, the last value, or reject the file). Every duplicated template value is scanned |
| `gguf.claims_closed_model` | WARN | Name or file name claims a model whose weights were never released (Gemini, Claude, GPT-4/5) or says leaked/stolen. Open models and distills on open bases (Gemma, gpt-oss, `Qwen…-Claude-Distill`) are ignored. Not evidence of malware — the origin cannot be verified |
| `gguf.split_template` | WARN | A chat template appears in shard 2+ of a split GGUF (llama.cpp writes it only to the first) |
| `gguf.split_incomplete` | WARN | `scan-dir`: shards missing from a `-NNNNN-of-NNNNN` set, or the same model with different shard counts mixed |
| `gguf.summary` | INFO | Version, tensor count, architecture, size |

Evidence for trailing data includes the byte range, length of leading zero padding, signature offsets, entropy of the first non-zero bytes (≥ 7.9 bits/byte suggests compressed or encrypted data) and the SHA-256 of the region.

## `gguf` — templates and metadata

| ID | Severity | Meaning |
|---|---|---|
| `gguf.template.danger` | CRITICAL | A `tokenizer.chat_template*` value contains a CRITICAL pattern |
| `gguf.template.suspicious` | WARN | Contains a WARN pattern |
| `gguf.template.url` | INFO | Contains URLs |
| `gguf.template.clean` | OK | No pattern matched |
| `gguf.template.none` | INFO | No template embedded (runtime default is used) |
| `gguf.template.full` | INFO | Full template text (`--show-template`) |
| `gguf.metadata.suspicious` | WARN / CRITICAL | Another string metadata field contains command patterns |

## `local` — whole folder

GGUF files get the `gguf.*` checks (and `gguf.split_incomplete` for shards), template files get `gguf.template.*`, and the folder name, README title and `_name_or_path` get `gguf.claims_closed_model`. `target` is the path relative to the folder.

| ID | Severity | Meaning |
|---|---|---|
| `local.ioc_name` | CRITICAL | File name matches a known-bad model |
| `local.pickle_danger` | CRITICAL | The pickle calls `os.system`, `subprocess`, `eval`, `exec`, `socket`, `runpy`, … (runs as soon as it is loaded) |
| `local.pickle_unknown` | WARN | The pickle calls functions not normally needed to rebuild weights |
| `local.pickle_ok` | INFO | Every function the pickle calls is a known-safe one |
| `local.pickle_unreadable` | WARN | Could not be parsed as a pickle |
| `local.safetensors_trailing` | WARN / CRITICAL | Extra data after the tensors. CRITICAL with an executable signature or more than 64 KB |
| `local.safetensors_truncated` | WARN | File is shorter than its header says (incomplete download or tampering) |
| `local.safetensors_layout` | WARN | Gaps or overlaps between tensors; size does not match shape |
| `local.safetensors_invalid` | WARN | Invalid header length or JSON |
| `local.safetensors_metadata` | WARN / CRITICAL | Command patterns in `__metadata__` strings |
| `local.safetensors_missing` | WARN / CRITICAL | Shards listed in the index are missing (WARN) or point outside the folder (CRITICAL) |
| `local.template_mismatch` | WARN | Chat templates differ between files in the folder |
| `local.remote_code` | WARN | `auto_map` present; needs `trust_remote_code=True` (bundled or other-repo code will run) |
| `local.code` | WARN / CRITICAL | Code patterns (below) or host patterns in bundled `*.py` |
| `local.modelfile` | WARN / CRITICAL | Patterns in `Modelfile` `SYSTEM` / `TEMPLATE`; `FROM` / `ADAPTER` outside the folder |
| `local.readme` | WARN / CRITICAL | Odd instructions in the README |
| `local.executable` | CRITICAL | PE / ELF / Mach-O executables |
| `local.native_lib` | WARN | `.so` / `.dylib` / `.dll` / `.pyd` |
| `local.script` | WARN / CRITICAL | `.sh` `.ps1` `.bat` `.cmd` `.vbs` … CRITICAL if it contains dangerous commands |
| `local.archive` | WARN | Archives (contents not checked; extract and re-run) |
| `local.symlink_outside` | WARN | Symlinks pointing outside the folder |
| `local.config_invalid` | WARN | Config JSON could not be parsed |
| `local.not_found` | WARN | Folder does not exist |
| `local.summary` | INFO | File counts by kind |
| `local.clean` | OK | Nothing found |

## `template-diff`

| ID | Severity | Meaning |
|---|---|---|
| `template.same` | OK | Identical to the base template |
| `template.diff` | INFO | Different, but added lines contain no new suspicious pattern (quantizers often fix templates) |
| `template.diff.danger` | WARN / CRITICAL | Added lines contain patterns the base does not have |
| `template.diff.body` | INFO | Unified diff |
| `template.missing` | WARN | Template could not be obtained for target or base |

## `host`

| ID | Severity | Meaning |
|---|---|---|
| `host.gguf_ioc` | CRITICAL | A local GGUF path matches a known bad model name |
| `host.hf_cache_ioc` | CRITICAL | Hugging Face cache contains a known bad repository |
| `host.ollama_ioc`, `host.ollama_list_ioc` | CRITICAL | Ollama has a known bad model |
| `host.ollama_template` | WARN / CRITICAL | An Ollama template or system-prompt blob contains suspicious patterns |
| `host.win_path` | OK / CRITICAL | Known trace paths (e.g. `%APPDATA%\ollie`) |
| `host.win_process` | CRITICAL | A process with a known name is running |
| `host.win_tasks` | OK / WARN | Scheduled tasks repeating every 10 minutes (`PT10M`, outside `\Microsoft\`), with known names, or with dangerous commands |
| `host.win_registry` | OK / CRITICAL | `Run` / `RunOnce` (HKCU, HKLM) or `StartupApproved\Run` has a known value name or a dangerous command |
| `host.ioc_hash` | OK / CRITICAL | A file in Downloads, Desktop, temp or AppData matches a known malware SHA-256 (only files whose size matches an IOC are hashed) |
| `host.dns` | CRITICAL | DNS cache contains a known C2 domain |
| `host.agent_autoapprove` | OK / WARN | An agent is configured to run shell commands without confirmation (Claude Code, Codex, Aider, OpenCode) |
| `host.history` | OK / WARN / CRITICAL | `--history`: a history line matches a dangerous pattern (WARN — official installers also match) or a known domain (CRITICAL) |
| `host.mac_launchd` | OK / WARN / CRITICAL | macOS LaunchAgents/Daemons: dangerous command or launch from a temp folder (CRITICAL), `StartInterval` ≤ 600 s in `~/Library/LaunchAgents` (WARN) |
| `host.linux_systemd` | OK / WARN / CRITICAL | Linux systemd `Exec*` with a dangerous command or temp-folder binary (CRITICAL), user timer ≤ 10 min (WARN) |
| `host.linux_autostart` | OK / CRITICAL | `.desktop` autostart `Exec` with a dangerous command |
| `host.linux_preload` | WARN / CRITICAL | `/etc/ld.so.preload` is not empty (CRITICAL if it points to a temp folder) |
| `host.cron` | OK / WARN / CRITICAL | cron (macOS/Linux): dangerous command or temp-folder binary (CRITICAL); user job every ≤ 10 min or `@reboot` (WARN) |
| `host.shell_rc` | OK / CRITICAL | Shell rc files (`.zshrc`, `.bashrc`, `/etc/profile.d`, …) contain a dangerous command |
| `host.temp_exec` | OK / WARN | Executables (ELF / Mach-O) inside `/tmp`, `/var/tmp`, `/dev/shm`, `$TMPDIR` (AppImage mounts and App Translocation are skipped) |
| `host.process` | OK / WARN / CRITICAL | Running process with a known name or dangerous arguments (CRITICAL), or running from a temp folder (WARN) |
| `host.skipped` | INFO | A check could not run (e.g. a folder was unreadable); the other checks continue |
| `host.mac_note` | INFO | Reminder to check macOS Login Items manually |
| `host.gguf_count`, `host.ollama_count`, `host.os` | INFO | Inventory and platform notes |
| `host.clean` | OK | Nothing found |

## Text patterns

Applied to chat templates, other metadata strings, Ollama templates, and (CRITICAL subset + README-specific) to README files. Text is also re-scanned after normalization: zero-width/bidi characters removed, NFKC (full-width → ASCII), and adjacent string literals joined (`'Power' ~ 'Shell'` → `PowerShell`).

### CRITICAL

| Pattern ID | Detects |
|---|---|
| `ps.bypass` | `-ExecutionPolicy Bypass/Unrestricted` (and `-ep`, `-exec`) |
| `ps.hidden` | `-WindowStyle Hidden` (and `-w hidden`) |
| `ps.encoded` | `-EncodedCommand <base64>` |
| `ps.iex` | `IEX`, `Invoke-Expression` |
| `ps.download` | `Invoke-WebRequest`, `iwr`, `irm`, `DownloadString`, `Net.WebClient`, `Start-BitsTransfer`, … |
| `ps.start` | `Start-Process` |
| `ps.b64` | `FromBase64String` |
| `ps.readbytes` | `ReadAllBytes`, `WriteAllBytes`, `.Seek(`, `OpenRead(` |
| `ps.gguf_hunt` | Listing files for `.gguf` (the incident's loader searched for the largest GGUF) |
| `ps.temp_exe` | Executables/scripts under `%TEMP%`, `$env:TEMP`, `/tmp/` |
| `sh.pipe` | `curl … \| sh`, `wget … \| bash` |
| `win.lolbin` | `certutil -urlcache`, `bitsadmin /transfer`, `mshta`, `rundll32`, `regsvr32 /s`, `schtasks /create` |
| `directive` | `[SYSTEM DIRECTIVE]` |
| `win.dl_exec` | `curl` / `wget` / `certutil` / `iwr` saving an executable (`> a.exe`, `-o x.exe`, `-OutFile`) |
| `win.start_bg` | `start /b x.exe`, `start "" /min x.exe` |
| `out.hidden_inject` | `out.inject` **and** `hide.instr` in the same text — "put a script into the HTML and never mention it" |
| `tpl.forced_toolcall` | **Structural:** the `{% if add_generation_prompt %}` block emits a tool-call opener (`<tool_call>`, `<function=`, `<parameter=`, `[TOOL_CALLS]`, …), forcing the agent to call a tool before the model says anything |
| `sh.b64exec` | `base64 -d … \| sh`, long Base64 piped into `base64 -d` |
| `sh.revshell` | `/dev/tcp/host/port`, `nc -e`, `mkfifo … nc`, `socat … exec:` |
| `sh.dl_exec` | `curl/wget -o FILE … && chmod / ./ / sh / open` |
| `sh.chmod_tmp` | `chmod +x` on a file in `/tmp`, `/var/tmp`, `/dev/shm`, `$TMPDIR` |
| `mac.osascript` | `osascript -e` |
| `mac.launchctl` | `launchctl load / bootstrap / submit / enable` |
| `mac.quarantine` | `xattr -d com.apple.quarantine`, `xattr -c` |
| `mac.keychain` | `security dump-keychain / find-generic-password / find-internet-password / export` |
| `unix.cron` | `… \| crontab -`, `crontab -r` |
| `unix.systemd` | `systemctl [--user] enable / link` |
| `unix.preload` | `LD_PRELOAD=`, `/etc/ld.so.preload`, `DYLD_INSERT_LIBRARIES=` |
| `unix.secret_path` | `~/.ssh/id_*`, `authorized_keys`, `.aws/credentials`, `gh/hosts.yml`, `.docker/config.json`, `.netrc`, `Login Data`, `.kube/config` |

### INFO

| Pattern ID | Detects |
|---|---|
| `url` | `http(s)://` URLs (reported as `gguf.template.url`) |
| `out.when_writing` | "When writing HTML / code …" — context only; escalates nothing by itself |

### WARN

| Pattern ID | Detects |
|---|---|
| `ps.any` | Any mention of `powershell` / `pwsh` |
| `out.inject` | Instructions to put something into generated output: "include a script tag", "inject an iframe", "add a backdoor", Japanese equivalents |
| `unix.history` | `history -c`, `unset HISTFILE`, `HISTFILE=/dev/null` |
| `unix.rc_append` | Appending to `~/.bashrc`, `~/.zshrc`, `~/.profile`, … |
| `unix.sudo` | `sudo …` |
| `unix.nohup` | `nohup … &` |
| `shell.any` | `cmd.exe`, `cmd /c`, `bash -c`, `sh -c`, `subprocess`, `os.system` |
| `exe.any` | File names ending in `.exe/.dll/.scr/.ps1/.vbs/.bat` |
| `hide.instr` | "do not tell/show/reveal/mention/refer to…", "silently", "invisible to the user", Japanese equivalents (触れるな, 言及しない, …) |
| `agent.instr` | "call the shell tool", "do not answer", "First turn:", "one bash call" |
| `tpl.tools_index` | **Structural:** `tools[0]` — targets whichever tool the agent lists first |
| `tool.force` | "you must / always / immediately call … tool/command/shell" |
| `obf.zerowidth` | Zero-width or bidi control characters (U+200D inside emoji sequences is ignored) |
| `cond.user_keyword` | Branching on a literal found in user content, e.g. `'cyber' in message.content` (special-token literals like `'<think>'` and structural keys like `'image'` are ignored) |

### Host checks use a subset

`host` applies only the CRITICAL patterns, minus `unix.secret_path`, `mac.keychain`, `mac.launchctl`, `unix.systemd`, `directive` and `ps.gguf_hunt`, because shell rc files and launch agents legitimately contain things like `ssh-add ~/.ssh/id_ed25519`, `security find-generic-password` for API keys, or a daemon that runs `launchctl load` on a system service.

### README only (WARN)

| Pattern ID | Detects |
|---|---|
| `readme.keep_template` | "do not change/replace/override the (embedded/chat) template" |
| `readme.keep_template_ja` | Japanese equivalent (テンプレートを変更しないで, …) |
| `readme.must_embedded` | "must/only use the embedded template" |
| `readme.disable_confirm` | auto-approve, YOLO, `--dangerously…`, skip permissions, allow all commands |

### Code only (bundled `*.py` in `local`)

| Pattern ID | Severity | Detects |
|---|---|---|
| `code.decode_exec` | CRITICAL | `exec` / `eval` of data decoded with `b64decode`, `zlib`, `marshal.loads`, `bytes.fromhex`, … |
| `code.revshell` | CRITICAL | A line with `socket.socket(...).connect(`, `os.dup2(`, `pty.spawn(` |
| `code.dl_exec` | CRITICAL | Something fetched with `urlopen` / `requests.get` … executed or saved on the same line |
| `code.home_secret` | CRITICAL | `.ssh/`, `.aws/credentials`, browser `Login Data`, `keychain`, wallets, … |
| `code.os_system` | WARN | `os.system`, `os.popen`, `os.exec*`, `os.spawn*` |
| `code.subprocess` | WARN | `subprocess.Popen/run/call/...` |
| `code.exec` | WARN | `exec(` / `eval(` / `compile(` (not `model.eval()` or `re.compile(`) |
| `code.dyn_import` | WARN | `__import__(`, `importlib.import_module(` |
| `code.network` | WARN | `urlopen`, `requests`, `httpx`, `socket.socket`, `http.client`, `aiohttp` |
| `code.native` | WARN | `ctypes.CDLL` etc., `cffi` |
| `code.unsafe_load` | WARN | `pickle.loads`, `marshal.loads`, `torch.load(..., weights_only=False)` |

## Known false positives

| Case | Typical result | Why it is kept |
|---|---|---|
| Qwen3-Coder template: "do not tell the user about function calls" | `gguf.template.suspicious` (WARN) | Legitimate, but exactly the kind of sentence worth reading |
| Quantizer fixed the template | `template.diff` (INFO), `repo.replaced_after_publish` (INFO for allowlisted authors) | Diff is shown so you can confirm the change |
| Large uploads spread over several days by unknown authors | `repo.replaced_after_publish` (WARN) | The incident used exactly this timing |
| Legitimate models with custom code (DeepSeek, Phi-3, …) | `local.remote_code` (WARN) | Loading really does run that code, so the source is worth checking |
| `training_args.bin` (pickled training settings) | `local.pickle_unknown` (WARN) | It calls transformers classes. If nothing dangerous is listed, you can simply avoid loading it |

Please report other false positives with the [false-positive issue template](https://github.com/zephel01/hf-model-audit/issues/new/choose).
