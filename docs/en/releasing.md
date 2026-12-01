# Versioning and releases

[日本語](../ja/releasing.md) · [README](../../README.md)

## Policy

hf-model-audit follows [Semantic Versioning](https://semver.org/).

| Change | Bump | Examples |
|---|---|---|
| Breaking change to CLI options, exit codes, JSON structure or **check IDs** | MAJOR (`1.0.0` → `2.0.0`) | Renaming `gguf.trailing.payload`, removing an option |
| New check, new command or option, new detection pattern | MINOR (`0.1.0` → `0.2.0`) | Adding safetensors support, a new `host` check |
| Bug fix, false-positive fix, IOC / allowlist update, docs | PATCH (`0.1.0` → `0.1.1`) | New entries in `ioc.json` |

While the version is `0.x`, MINOR releases may still contain breaking changes; they are always called out in the CHANGELOG.

Severity changes (for example WARN → CRITICAL for an existing check) are treated as MINOR and listed under **Changed**.

## Single source of truth

| Where | What |
|---|---|
| `src/hf_model_audit/__init__.py` | `__version__` — the only place the version is written |
| `pyproject.toml` | `dynamic = ["version"]`, read from `__version__` |
| `CHANGELOG.md` | One section per version, plus `[Unreleased]` |
| Git tag | `vX.Y.Z`, must equal `__version__` |
| CLI / HTTP | `hf-model-audit --version`, and the `User-Agent` sent to Hugging Face |

## Day-to-day

Every pull request adds a line under `## [Unreleased]` in `CHANGELOG.md` (Added / Changed / Fixed / Removed / Security).

## Cutting a release

```bash
# 1. Branch from up-to-date main
git switch main && git pull
git switch -c release/v0.2.0

# 2. Bump (moves [Unreleased] into a dated section and updates compare links)
python tools/release.py bump minor        # or patch / major / 0.2.0
python tools/release.py check v0.2.0      # sanity check

# 3. Commit, open a PR, merge it
git commit -am "chore(release): v0.2.0"
git push -u origin release/v0.2.0
gh pr create --fill

# 4. After the PR is merged, tag main
git switch main && git pull
git tag -a v0.2.0 -m "v0.2.0"
git push origin v0.2.0
```

Pushing the tag runs [`.github/workflows/release.yml`](../../.github/workflows/release.yml), which:

1. Refuses tags that are not on `main`.
2. Runs `tools/release.py check` (tag = `__version__`, CHANGELOG section exists and is not empty).
3. Runs the test suite.
4. Builds the wheel and sdist, and writes `SHA256SUMS.txt`.
5. Creates a GitHub Release using the CHANGELOG section as notes. Tags containing `-` (e.g. `v1.0.0-rc.1`) are marked as pre-release.

## `tools/release.py`

| Command | Description |
|---|---|
| `current` | Print the current version |
| `bump {patch\|minor\|major\|X.Y.Z} [--date YYYY-MM-DD] [--dry-run]` | Update `__version__` and `CHANGELOG.md`. Refuses an empty `[Unreleased]` or a non-increasing version |
| `check vX.Y.Z` | Verify the tag, `__version__` and the CHANGELOG section |
| `notes X.Y.Z` | Print the CHANGELOG section (used for release notes) |

## Fixing a bad release

- Never move or re-push an existing tag. Release a new PATCH version instead.
- If a release must be withdrawn, mark it as pre-release or delete the GitHub Release, keep the tag, and explain it in the next CHANGELOG entry.
