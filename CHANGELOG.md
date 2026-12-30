# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.4] - 2026-12-31

### Added
- `local <folder>`: audit a downloaded model folder from any source (Hugging Face download, HF cache snapshot, torrent, mirror). Read-only; nothing is loaded, unpickled or executed.
  - GGUF checks and split-set checks for every `*.gguf`.
  - safetensors: header consistency, trailing data (`local.safetensors_trailing`, CRITICAL with an executable signature), truncation, `__metadata__` strings, and index files with missing shards.
  - Pickle-based files (`.bin` `.pt` `.pth` `.ckpt` `.pkl` `.pickle` `.joblib`, torch zip and legacy formats): imports are listed statically with `pickletools`; dangerous calls (`os.system`, `subprocess`, `eval`, `exec`, `socket`, `runpy`, …) are CRITICAL, unknown ones WARN.
  - Templates in `*.jinja`, `tokenizer_config.json` and `chat_template.json`, and mismatches between files.
  - `auto_map` → `local.remote_code` (needs `trust_remote_code=True`); bundled `*.py` scanned with new `code.*` patterns.
  - `Modelfile` `SYSTEM` / `TEMPLATE` and `FROM` outside the folder; README patterns and closed-model names.
  - Unexpected executables, native libraries, scripts and archives; symlinks leaving the folder (HF cache `snapshots` → `blobs` is allowed).
- User manual: `docs/en/manual.md`, `docs/ja/manual.md`.

### Changed
- `obf.zerowidth` ignores U+200D inside emoji sequences (e.g. 👩‍🍳 in the Phi-3 README).

## [0.1.3] - 2026-12-31

### Added
- Checks prompted by the "leaked Gemini weights" torrents (2026-12; Google has not said weights were stolen):
  - `gguf.duplicate_key`: duplicated metadata keys are kept and reported; every duplicated `tokenizer.chat_template` value is scanned (previously only the last value was kept; loaders differ in which value they use).
  - `out.inject` (WARN), `out.hidden_inject` (CRITICAL): instructions to put scripts / iframes / backdoors into generated output, escalated when combined with "never mention it". `out.when_writing` (INFO) for context.
  - `gguf.claims_closed_model` (WARN): names claiming never-released weights (Gemini, Claude, GPT-4/5) or "leaked / stolen". Open models and distills on open bases are ignored. Also applied to `repo` names.
  - `gguf.split_template`, `gguf.split_incomplete`: templates in later shards, and missing / mixed shards in `scan-dir`.
- `hide.instr` also matches "do not mention / refer to / acknowledge" and 触れるな / 言及しない.

### Changed
- CI: macOS moved to its own `macos` workflow on `macos-15-intel`. `macos-latest` (arm64) jobs were frequently cancelled with "The job was not acquired by Runner of type hosted" because of GitHub's macOS capacity, which turned the whole `ci` run red although no test had failed.

## [0.1.2] - 2026-12-17

### Added
- Detection for the "Agent Takeout" technique reported by JFrog Security Research (2026-12-15, `AmbreAi/Qwen4-35B-A3B-Uncensored-GGUF`):
  - `tpl.forced_toolcall` (CRITICAL, structural): the `add_generation_prompt` block pre-fills a tool call (`<tool_call>`, `<function=`, `<parameter=`, …).
  - `tpl.tools_index` (WARN, structural): `tools[0]`.
  - `win.dl_exec`, `win.start_bg` (CRITICAL): `curl … > a.exe && start /b a.exe` and similar.
  - `agent.instr` (WARN): "call the shell tool", "do not answer", "First turn:".
- `repo`: `repo.gguf_restructured` (GGUF shards removed and re-added after publishing), `repo.modelfile` (Ollama `Modelfile` SYSTEM / TEMPLATE), and template scan from the API metadata when the file list is unavailable.
- `host`: `host.win_registry` (`Run`, `RunOnce`, `StartupApproved\Run`) and `host.ioc_hash` (size-filtered SHA-256 match in Downloads / Desktop / temp / AppData).
- IOCs: `AmbreAi`, `cdn78.surge.sh`, `pool.supportxmr.com`, the Tor onion C2, `%APPDATA%\crashpad\Crashpad.exe`, Run value `Crashpad`, task `Crashpad_task`, SHA-256 of the RAT/miner. New IOC keys `registry_run_values` and `files`.

### Changed
- macOS / Linux persistence checks match IOC `task_keywords` only (not `process_names`), so `--crashpad-handler` arguments of Chrome / Electron are not flagged.

## [0.1.1] - 2026-12-02

### Added
- `host` on **macOS**: LaunchAgents / LaunchDaemons (`com.apple.*` excluded), cron, shell rc files, executables in temp folders, running processes. Check IDs: `host.mac_launchd`, `host.cron`, `host.shell_rc`, `host.temp_exec`, `host.process`, `host.mac_note`.
- `host` on **Linux**: systemd services and timers, cron (`crontab -l`, `/etc/crontab`, `/etc/cron.d`, spool), desktop autostart, shell rc files and `/etc/profile.d`, `/etc/ld.so.preload`, executables in temp folders, `/proc` processes. Check IDs: `host.linux_systemd`, `host.linux_autostart`, `host.linux_preload`.
- `host` on all OSes: agent auto-approve settings (`host.agent_autoapprove`: Claude Code, Codex, Aider, OpenCode) and opt-in shell history scan (`--history`, `host.history`).
- macOS / Linux command patterns: `sh.b64exec`, `sh.revshell`, `sh.dl_exec`, `sh.chmod_tmp`, `mac.osascript`, `mac.launchctl`, `mac.quarantine`, `mac.keychain`, `unix.cron`, `unix.systemd`, `unix.preload`, `unix.secret_path` (CRITICAL); `unix.history`, `unix.rc_append`, `unix.sudo`, `unix.nohup` (WARN).
- CI: read-only `host` smoke test on the real Ubuntu / macOS / Windows runners.

### Changed
- CI: run `push` only on `main` (branches are tested once via `pull_request`), cancel superseded runs, and keep a single macOS job. macOS jobs were being cancelled with "The job was not acquired by Runner of type hosted" due to GitHub's macOS arm64 capacity, not because of test failures.
- `ps.encoded` now requires a PowerShell context (or `-EncodedCommand`) and Base64 that does not start with a path, fixing a false positive on `test -e /run/systemd/system` in Debian's `e2scrub` cron job.
- `ps.gguf_hunt` also matches `find`, `locate` and `mdfind`.
- `host` excludes `mac.launchctl` / `unix.systemd` from persistence-entry scanning and flags `StartInterval` only for user LaunchAgents (false positive found on the real GitHub macOS runner: an Anka LaunchDaemon loading `ssh.plist`).

### Added
- English README (`README.md`) and Japanese README (`README.ja.md`) with banner, badges, diagram and sample output.
- Documentation in `docs/en/` and `docs/ja/`: command reference, check IDs, IOC/allowlist format, incident response, JSON output & CI.
- `SECURITY.md`, `CONTRIBUTING.md`, issue templates (bug, false positive, new IOC) and a pull request template.
- `tools/render_terminal_svg.py` for regenerating README sample images.
- Versioning: single source of truth in `__version__` (pyproject reads it dynamically), `tools/release.py` (`bump` / `check` / `notes`), and a tag-triggered release workflow that verifies the tag, runs tests, builds wheel/sdist with `SHA256SUMS.txt` and publishes a GitHub Release.
- `docs/en/releasing.md` and `docs/ja/releasing.md`.

### Changed
- CI: `actions/checkout@v5`, `actions/setup-python@v6` (Node.js 20 deprecation).

## [0.1.0] - 2026-12-01

### Added
- `repo`: Hugging Face repository checks (publisher allowlist, account age, empty-repo bursts, README instructions, post-publish swaps, remote GGUF header inspection via HTTP Range, base-template diff, IOC, disabled flag).
- `gguf` / `scan-dir`: trailing and gap data scan (PE/ELF/Mach-O/archives/scripts), chat template and metadata patterns, obfuscation normalization.
- `template-diff`: compare templates from GGUF files, Jinja/JSON files or Hugging Face repositories.
- `host`: local GGUF inventory, Hugging Face cache, Ollama manifests and template blobs, Windows IOCs (paths, process, 10-minute scheduled tasks, DNS cache).
- JSON output and exit codes (0 OK / 1 WARN / 2 CRITICAL / 3 error).

[Unreleased]: https://github.com/zephel01/hf-model-audit/compare/v0.1.4...HEAD
[0.1.4]: https://github.com/zephel01/hf-model-audit/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/zephel01/hf-model-audit/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/zephel01/hf-model-audit/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/zephel01/hf-model-audit/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/zephel01/hf-model-audit/releases/tag/v0.1.0
