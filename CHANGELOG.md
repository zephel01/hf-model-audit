# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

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

[Unreleased]: https://github.com/zephel01/hf-model-audit/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/zephel01/hf-model-audit/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/zephel01/hf-model-audit/releases/tag/v0.1.0
