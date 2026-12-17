"""既知のマルウェアのハッシュ照合（host 用、読み取りのみ）。

全ファイルをハッシュすると遅いので、IOC の "files"（size + sha256）とサイズが一致した
ファイルだけを計算する。対象はダウンロード・一時フォルダ・既知の痕跡パスに限る。
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from .report import Report

MAX_FILES_PER_DIR = 5000


def _expand(p: str) -> str:
    out = re.sub(r"%(\w+)%", lambda m: os.environ.get(m.group(1), m.group(0)), p)
    return out.replace("\\", os.sep) if os.sep != "\\" else out


def candidate_dirs() -> list[Path]:
    home = Path(os.path.expanduser("~"))
    dirs = [home / "Downloads", home / "Desktop"]
    for env in ("TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA"):
        v = os.environ.get(env)
        if v:
            dirs.append(Path(v))
    dirs += [Path("/tmp"), Path("/var/tmp"), Path("/dev/shm")]
    appdata = os.environ.get("APPDATA")
    if appdata:
        dirs.append(Path(appdata) / "crashpad")
    out, seen = [], set()
    for d in dirs:
        try:
            r = d.resolve()
        except OSError:
            continue
        if d.is_dir() and r not in seen:
            seen.add(r)
            out.append(d)
    return out


def _sha256(p: Path) -> str | None:
    h = hashlib.sha256()
    try:
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def check_hashes(rep: Report, ioc: dict, dirs: list[Path] | None = None, extra_files: list[Path] | None = None) -> None:
    entries = [e for e in ioc.get("files", []) if isinstance(e, dict) and e.get("sha256")]
    if not entries:
        return
    by_size: dict[int, list[dict]] = {}
    for e in entries:
        if isinstance(e.get("size"), int):
            by_size.setdefault(e["size"], []).append(e)
    files: list[Path] = list(extra_files or [])
    for d in dirs if dirs is not None else candidate_dirs():
        count = 0
        base_depth = len(d.parts)
        for dp, dns, fns in os.walk(d, followlinks=False):
            if len(Path(dp).parts) - base_depth >= 2:  # 直下と1階層下まで
                dns[:] = []
            for fn in fns:
                count += 1
                if count > MAX_FILES_PER_DIR:
                    break
                files.append(Path(dp) / fn)
    hits, checked = [], 0
    seen: set[str] = set()
    for p in files:
        try:
            if not p.is_file():
                continue
            size = p.stat().st_size
            key = str(p.resolve())
        except OSError:
            continue
        if key in seen or size not in by_size:
            continue
        seen.add(key)
        checked += 1
        digest = _sha256(p)
        for e in by_size[size]:
            if digest and digest.lower() == e["sha256"].lower():
                hits.append(f"{p}  ({e.get('name', 'known malware')}, sha256 {digest[:16]}…)")
    if hits:
        rep.add("CRITICAL", "host.ioc_hash", "既知のマルウェアと同じファイルがあります",
                "実行していなくても削除前に記録してください。実行した可能性があれば「CRITICAL が出たら」の手順へ。", hits)
    else:
        rep.add("OK", "host.ioc_hash",
                f"既知のマルウェアのハッシュに一致するファイルなし（サイズ一致 {checked} 件をハッシュ照合）")
