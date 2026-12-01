# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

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

[Unreleased]: https://github.com/zephel01/hf-model-audit/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/zephel01/hf-model-audit/releases/tag/v0.1.0
