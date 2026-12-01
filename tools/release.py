"""バージョン管理ヘルパー（標準ライブラリのみ）。

バージョンの単一ソースは src/hf_model_audit/__init__.py の __version__。
pyproject.toml はそこから動的に読む。

usage:
  python tools/release.py current
  python tools/release.py bump {patch|minor|major|X.Y.Z} [--date YYYY-MM-DD] [--dry-run]
  python tools/release.py check vX.Y.Z      # タグ・__version__・CHANGELOG の整合性を確認
  python tools/release.py notes X.Y.Z       # CHANGELOG の該当節を出力（リリースノート用）
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / "src" / "hf_model_audit" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"
REPO_URL = "https://github.com/zephel01/hf-model-audit"

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?$")
VERSION_LINE = re.compile(r'^__version__\s*=\s*"([^"]+)"', re.M)


class ReleaseError(Exception):
    pass


def current_version(init: Path = INIT) -> str:
    m = VERSION_LINE.search(init.read_text("utf-8"))
    if not m:
        raise ReleaseError(f"__version__ が見つかりません: {init}")
    return m.group(1)


def next_version(cur: str, part: str) -> str:
    if SEMVER.match(part):
        new = part
    else:
        m = SEMVER.match(cur)
        if not m:
            raise ReleaseError(f"現在のバージョンが SemVer ではありません: {cur}")
        major, minor, patch = (int(x) for x in m.groups()[:3])
        if part == "major":
            new = f"{major + 1}.0.0"
        elif part == "minor":
            new = f"{major}.{minor + 1}.0"
        elif part == "patch":
            new = f"{major}.{minor}.{patch + 1}"
        else:
            raise ReleaseError(f"patch / minor / major / X.Y.Z のいずれかを指定してください: {part}")
    if _key(new) <= _key(cur):
        raise ReleaseError(f"新しいバージョン {new} が現在の {cur} 以下です")
    return new


def _key(v: str) -> tuple:
    m = SEMVER.match(v)
    if not m:
        raise ReleaseError(f"SemVer ではありません: {v}")
    pre = m.group(4)
    # プレリリースは正式版より小さい
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if pre else 1, pre or "")


def _section_re(version: str) -> re.Pattern:
    return re.compile(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", re.M | re.S)


def release_notes(version: str, text: str | None = None) -> str:
    text = text if text is not None else CHANGELOG.read_text("utf-8")
    m = _section_re(version).search(text)
    if not m:
        raise ReleaseError(f"CHANGELOG に [{version}] の節がありません")
    body = m.group(1).strip()
    if not body:
        raise ReleaseError(f"CHANGELOG の [{version}] の節が空です")
    return body


def bump_changelog(text: str, new: str, prev: str, date: str) -> str:
    m = _section_re("Unreleased").search(text)
    if not m:
        raise ReleaseError("CHANGELOG に [Unreleased] の節がありません")
    if not m.group(1).strip():
        raise ReleaseError("[Unreleased] が空です。変更内容を書いてからリリースしてください")
    if re.search(rf"^## \[{re.escape(new)}\]", text, re.M):
        raise ReleaseError(f"CHANGELOG に [{new}] が既にあります")
    head = text[: m.start()]
    unreleased_body = m.group(1).strip() + "\n\n"
    tail = text[m.end():]
    out = head + "## [Unreleased]\n\n" + f"## [{new}] - {date}\n\n" + unreleased_body + tail

    link_unrel = re.compile(r"^\[Unreleased\]: .*$", re.M)
    new_unrel = f"[Unreleased]: {REPO_URL}/compare/v{new}...HEAD"
    new_link = f"[{new}]: {REPO_URL}/compare/v{prev}...v{new}"
    if link_unrel.search(out):
        out = link_unrel.sub(new_unrel + "\n" + new_link, out, count=1)
    else:
        out = out.rstrip() + "\n\n" + new_unrel + "\n" + new_link + "\n"
    return out


def bump(part: str, date: str | None = None, dry_run: bool = False,
         init: Path = INIT, changelog: Path = CHANGELOG) -> str:
    cur = current_version(init)
    new = next_version(cur, part)
    date = date or dt.date.today().isoformat()
    cl = bump_changelog(changelog.read_text("utf-8"), new, cur, date)
    init_text = VERSION_LINE.sub(f'__version__ = "{new}"', init.read_text("utf-8"), count=1)
    if not dry_run:
        init.write_text(init_text, "utf-8")
        changelog.write_text(cl, "utf-8")
    return new


def check(tag: str, init: Path = INIT, changelog: Path = CHANGELOG) -> str:
    if not tag.startswith("v"):
        raise ReleaseError(f"タグは v で始めてください: {tag}")
    version = tag[1:]
    if not SEMVER.match(version):
        raise ReleaseError(f"タグが SemVer ではありません: {tag}")
    cur = current_version(init)
    if cur != version:
        raise ReleaseError(f"タグ {tag} と __version__ {cur} が一致しません")
    release_notes(version, changelog.read_text("utf-8"))
    return version


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("current")
    b = sub.add_parser("bump")
    b.add_argument("part")
    b.add_argument("--date")
    b.add_argument("--dry-run", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("tag")
    n = sub.add_parser("notes")
    n.add_argument("version")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "current":
            print(current_version())
        elif a.cmd == "bump":
            new = bump(a.part, a.date, a.dry_run)
            print(new)
            if not a.dry_run:
                print(f"次の手順: git commit -am 'chore(release): v{new}' → PR → マージ後に "
                      f"git tag -a v{new} -m v{new} && git push origin v{new}", file=sys.stderr)
        elif a.cmd == "check":
            print(f"OK: v{check(a.tag)}")
        elif a.cmd == "notes":
            print(release_notes(a.version))
    except ReleaseError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
