"""バージョン管理（tools/release.py）とバージョンの整合性。"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release", ROOT / "tools" / "release.py")
release = importlib.util.module_from_spec(spec)
sys.modules["release"] = release
spec.loader.exec_module(release)

CL = """# Changelog

## [Unreleased]

### Added
- something new

## [0.1.0] - 2026-12-01

### Added
- first

[Unreleased]: https://github.com/zephel01/hf-model-audit/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/zephel01/hf-model-audit/releases/tag/v0.1.0
"""


def _files(tmp_path, version="0.1.0", cl=CL):
    init = tmp_path / "__init__.py"
    init.write_text(f'"""doc"""\n__version__ = "{version}"\n')
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(cl)
    return init, changelog


def test_repo_version_is_consistent():
    """パッケージの __version__ が CHANGELOG に記載済みであること。"""
    import hf_model_audit
    v = release.current_version()
    assert v == hf_model_audit.__version__
    assert release.release_notes(v)


@pytest.mark.parametrize("cur,part,new", [
    ("0.1.0", "patch", "0.1.1"), ("0.1.9", "minor", "0.2.0"), ("0.9.3", "major", "1.0.0"),
    ("0.1.0", "0.3.0", "0.3.0"), ("1.0.0-rc.1", "1.0.0", "1.0.0"),
])
def test_next_version(cur, part, new):
    assert release.next_version(cur, part) == new


@pytest.mark.parametrize("cur,part", [("0.2.0", "0.1.0"), ("0.2.0", "0.2.0"), ("1.0.0", "1.0.0-rc.1"), ("0.1.0", "huge")])
def test_next_version_rejects(cur, part):
    with pytest.raises(release.ReleaseError):
        release.next_version(cur, part)


def test_bump_moves_unreleased(tmp_path):
    init, cl = _files(tmp_path)
    new = release.bump("minor", "2026-12-10", init=init, changelog=cl)
    assert new == "0.2.0"
    assert '__version__ = "0.2.0"' in init.read_text()
    text = cl.read_text()
    assert "## [Unreleased]\n\n## [0.2.0] - 2026-12-10\n\n### Added\n- something new" in text
    assert "[Unreleased]: https://github.com/zephel01/hf-model-audit/compare/v0.2.0...HEAD" in text
    assert "[0.2.0]: https://github.com/zephel01/hf-model-audit/compare/v0.1.0...v0.2.0" in text
    assert release.release_notes("0.2.0", text).startswith("### Added")
    assert release.check("v0.2.0", init=init, changelog=cl) == "0.2.0"


def test_bump_dry_run_does_not_write(tmp_path):
    init, cl = _files(tmp_path)
    before = (init.read_text(), cl.read_text())
    assert release.bump("patch", "2026-12-10", dry_run=True, init=init, changelog=cl) == "0.1.1"
    assert (init.read_text(), cl.read_text()) == before


def test_bump_refuses_empty_unreleased(tmp_path):
    init, cl = _files(tmp_path, cl=CL.replace("### Added\n- something new\n\n", ""))
    with pytest.raises(release.ReleaseError, match="空"):
        release.bump("patch", init=init, changelog=cl)


def test_check_mismatch(tmp_path):
    init, cl = _files(tmp_path)
    with pytest.raises(release.ReleaseError, match="一致しません"):
        release.check("v0.2.0", init=init, changelog=cl)
    with pytest.raises(release.ReleaseError):
        release.check("0.1.0", init=init, changelog=cl)
