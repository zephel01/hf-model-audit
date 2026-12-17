"""host 検査の macOS / Linux 部分（読み取り専用）。

Windows の「既知パス・10分おきのタスク・プロセス」に相当するものを、
launchd / cron / systemd / 自動起動 / シェル起動ファイル / 一時フォルダ / プロセスで調べる。

方針:
  - CRITICAL は「危険なコマンド」「一時フォルダの実行ファイルを常駐させる設定」「既知の名前」だけ
  - 常駐設定があること自体は正規のことが多いので、頻度などの弱い根拠は WARN 止まり
  - 何も削除・停止しない
"""
from __future__ import annotations

import os
import plistlib
import re
import subprocess
from pathlib import Path

from .patterns import HOST_PATTERNS, scan_text
from .report import Report

# テストでファイルシステムの根を差し替えられるようにする
SYS_ROOT = Path("/")

TEMP_PREFIXES = ("/tmp/", "/var/tmp/", "/dev/shm/", "/private/tmp/", "/private/var/tmp/")
# macOS の per-user TMPDIR。正規のアプリも使うため、常駐設定から参照されたときだけ強く扱う
SOFT_TEMP_PREFIXES = ("/var/folders/", "/private/var/folders/")
TEMP_EXCLUDE = ("/tmp/.mount_", "/AppTranslocation/")  # AppImage / Gatekeeper の正規の展開先

EXEC_MAGICS = {
    b"\x7fELF": "ELF",
    b"\xcf\xfa\xed\xfe": "Mach-O",
    b"\xce\xfa\xed\xfe": "Mach-O",
    b"\xca\xfe\xba\xbe": "Mach-O Universal",
}

RC_FILES = [".bashrc", ".bash_profile", ".bash_login", ".profile", ".zshrc", ".zprofile",
            ".zshenv", ".zlogin", ".config/fish/config.fish"]
SYS_RC_FILES = ["etc/profile", "etc/bashrc", "etc/bash.bashrc", "etc/zshrc", "etc/zprofile",
                "etc/zsh/zshrc", "etc/zsh/zprofile", "etc/environment"]

FREQ_WARN_SECONDS = 600  # 10分以下の繰り返しを要確認とする（記事のマルウェアは10分ごと）


def home() -> Path:
    return Path(os.path.expanduser("~"))


def sys_path(p: str) -> Path:
    return SYS_ROOT / p.lstrip("/")


def run(cmd: list[str], timeout: int = 30) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.decode("utf-8", "replace")


def _read(p: Path, limit: int = 1 << 20) -> str | None:
    try:
        with open(p, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return None


def _list_files(d: Path, pattern: str = "*") -> list[Path]:
    """読めないフォルダ（権限なし）は空として扱う。"""
    try:
        return sorted(p for p in d.glob(pattern) if p.is_file())
    except OSError:
        return []


def temp_kind(path: str) -> str | None:
    """'hard'（/tmp 等）/ 'soft'（macOS の TMPDIR）/ None。"""
    if not path or any(x in path for x in TEMP_EXCLUDE):
        return None
    norm = path.replace("$TMPDIR", "/var/folders/")
    if norm.startswith(TEMP_PREFIXES):
        return "hard"
    if norm.startswith(SOFT_TEMP_PREFIXES):
        return "soft"
    return None


_PATH_IN_CMD = re.compile(r"(?:(?<=\s)|^|(?<=['\"=]))(/[^\s'\";|&]+)")


def paths_in(cmd: str) -> list[str]:
    return _PATH_IN_CMD.findall(cmd or "")


def _danger(text: str) -> list[str]:
    return [f"{h.desc}: {h.snippet}" for h in scan_text(text, HOST_PATTERNS, conditional=False)
            if h.severity == "CRITICAL"]


def _ioc_hit(text: str, ioc: dict) -> str | None:
    low = (text or "").lower()
    # process_names は使わない（"crashpad" が Chrome / Electron の --crashpad-handler 等に当たるため）
    for k in ioc.get("task_keywords", []):
        if re.search(rf"(^|[/\\\s._-]){re.escape(k.lower())}($|[/\\\s._-])", low):
            return k
    for d in ioc.get("domains", []):
        if d.lower() in low:
            return d
    return None


def judge_command(cmd: str, ioc: dict, *, persistent: bool) -> tuple[str | None, list[str]]:
    """常駐設定・起動コマンド1件の判定。(severity or None, reasons)"""
    reasons: list[str] = []
    sev: str | None = None
    hit = _ioc_hit(cmd, ioc)
    if hit:
        reasons.append(f"既知の名前・通信先 {hit}")
        sev = "CRITICAL"
    d = _danger(cmd)
    if d:
        reasons += d
        sev = "CRITICAL"
    for p in paths_in(cmd):
        k = temp_kind(p)
        if k == "hard" or (k == "soft" and persistent):
            reasons.append(f"一時フォルダから起動: {p}")
            sev = "CRITICAL" if persistent else (sev or "WARN")
            break
    return sev, reasons


def _duration_seconds(v: str) -> int | None:
    """systemd の時間指定（10min, 5m, 600, 1h 30s など）を秒に。"""
    v = v.strip().lower()
    if not v:
        return None
    if re.fullmatch(r"\d+", v):
        return int(v)
    total = 0
    units = {"us": 0, "ms": 0, "s": 1, "sec": 1, "second": 1, "seconds": 1, "m": 60, "min": 60,
             "minute": 60, "minutes": 60, "h": 3600, "hr": 3600, "hour": 3600, "hours": 3600,
             "d": 86400, "day": 86400, "days": 86400}
    matched = False
    for num, unit in re.findall(r"(\d+)\s*([a-z]+)", v):
        if unit not in units:
            return None
        total += int(num) * units[unit]
        matched = True
    return total if matched else None


def _cron_interval(fields: list[str]) -> int | None:
    """cron の分フィールドから最短間隔（秒）を推定。'*'=60, '*/5'=300, '0,10,20'=600。"""
    minute, hour = fields[0], fields[1]
    if hour != "*" and not hour.startswith("*/"):
        return None
    if minute == "*":
        return 60
    m = re.fullmatch(r"(?:\*|\d+-\d+)/(\d+)", minute)
    if m:
        return int(m.group(1)) * 60
    if re.fullmatch(r"\d+(,\d+)+", minute):
        vals = sorted(int(x) for x in minute.split(","))
        gaps = [b - a for a, b in zip(vals, vals[1:])] + [vals[0] + 60 - vals[-1]]
        return min(gaps) * 60
    return None


# ---------------------------------------------------------------- 共通

def check_cron(rep: Report, ioc: dict, os_name: str) -> None:
    entries: list[tuple[str, str, bool]] = []  # (source, line, is_user)
    for line in run(["crontab", "-l"]).splitlines():
        entries.append(("crontab -l", line, True))
    if os_name == "Linux":
        files = [sys_path("etc/crontab")] + _list_files(sys_path("etc/cron.d"))
        spool = [sys_path("var/spool/cron/crontabs"), sys_path("var/spool/cron")]
        for d in spool:
            files += _list_files(d)
        for f in files:
            text = _read(f)
            if text:
                entries += [(str(f), ln, "spool" in str(f)) for ln in text.splitlines()]
    elif os_name == "Darwin":
        text = _read(sys_path("etc/crontab"))
        if text:
            entries += [("/etc/crontab", ln, False) for ln in text.splitlines()]

    sus_c, sus_w, n = [], [], 0
    for src, line, is_user in entries:
        s = line.strip()
        if not s or s.startswith("#") or re.match(r"^[A-Z_]+\s*=", s):
            continue
        n += 1
        fields = s.split()
        cmd = " ".join(fields[5:]) if len(fields) > 5 and not s.startswith("@") else " ".join(fields[1:])
        sev, reasons = judge_command(cmd, ioc, persistent=True)
        if not s.startswith("@") and len(fields) >= 6 and is_user:
            iv = _cron_interval(fields)
            if iv is not None and iv <= FREQ_WARN_SECONDS:
                reasons.append(f"{iv // 60}分おきに実行")
                sev = sev or "WARN"
        if s.startswith("@reboot") and is_user:
            reasons.append("起動時に実行 (@reboot)")
            sev = sev or "WARN"
        if sev:
            (sus_c if sev == "CRITICAL" else sus_w).append(f"{src}: {s[:200]}  [{' / '.join(reasons)[:300]}]")
    _emit(rep, "host.cron", "cron", n, sus_c, sus_w)


def check_shell_rc(rep: Report, ioc: dict) -> None:
    files = [home() / f for f in RC_FILES] + [sys_path(f) for f in SYS_RC_FILES]
    pd = sys_path("etc/profile.d")
    if pd.is_dir():
        files += _list_files(pd, "*.sh")
    sus_c, n = [], 0
    for f in files:
        text = _read(f)
        if text is None:
            continue
        n += 1
        for i, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            sev, reasons = judge_command(s, ioc, persistent=True)
            if sev == "CRITICAL":
                sus_c.append(f"{f}:{i}: {s[:200]}  [{' / '.join(reasons)[:300]}]")
    _emit(rep, "host.shell_rc", "シェル起動ファイル", n, sus_c, [])


def check_temp_executables(rep: Report, os_name: str) -> list[str]:
    dirs = [sys_path("tmp"), sys_path("var/tmp")]
    if os_name == "Linux":
        dirs.append(sys_path("dev/shm"))
    if os_name == "Darwin":
        dirs += [sys_path("private/tmp")]
        tmpdir = os.environ.get("TMPDIR")
        if tmpdir:
            dirs.append(Path(tmpdir))
    found: list[str] = []
    seen: set[str] = set()
    for d in dirs:
        if not d.is_dir():
            continue
        base_depth = len(d.parts)
        count = 0
        for dp, dns, fns in os.walk(d, followlinks=False):
            if len(Path(dp).parts) - base_depth >= 3:
                dns[:] = []
            dns[:] = [x for x in dns if not x.startswith(".mount_") and x != "AppTranslocation"]
            for fn in fns:
                count += 1
                if count > 5000:
                    break
                p = Path(dp) / fn
                try:
                    rp = str(p.resolve())
                    if rp in seen or not p.is_file() or p.stat().st_size < 64:
                        continue
                    seen.add(rp)
                    with open(p, "rb") as f:
                        head = f.read(4)
                except OSError:
                    continue
                kind = EXEC_MAGICS.get(head)
                if kind:
                    found.append(f"{p} ({kind}, {p.stat().st_size:,} bytes)")
    if found:
        rep.add("WARN", "host.temp_exec", f"一時フォルダに実行ファイルが {len(found)} 件あります",
                "ビルドやインストーラの残りのこともあります。見覚えがなければ、作成日時と出どころを確認してください。",
                found[:50])
    else:
        rep.add("OK", "host.temp_exec", "一時フォルダに実行ファイルなし")
    return found


def check_processes(rep: Report, ioc: dict, os_name: str) -> None:
    procs: list[tuple[str, str, str, bool]] = []  # (pid, exe, args, deleted)
    if os_name == "Linux":
        proc = sys_path("proc")
        try:
            pids = list(proc.glob("[0-9]*"))
        except OSError:
            pids = []
        for d in pids:
            try:
                args = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            except OSError:
                continue
            try:
                exe = os.readlink(d / "exe")
            except OSError:
                exe = ""
            deleted = exe.endswith(" (deleted)")
            procs.append((d.name, exe.replace(" (deleted)", ""), args, deleted))
    else:
        for line in run(["ps", "-axww", "-o", "pid=,comm=,args="]).splitlines():
            parts = line.strip().split(None, 2)
            if len(parts) >= 2:
                procs.append((parts[0], parts[1], parts[2] if len(parts) > 2 else "", False))

    own = str(os.getpid())
    names = {n.lower() for n in ioc.get("process_names", [])}
    sus_c, sus_w = [], []
    for pid, exe, args, deleted in procs:
        if pid == own:
            continue
        base = os.path.basename(exe).lower().rsplit(".", 1)[0]
        label = f"pid {pid}: {exe or '?'}  {args[:160]}"
        if base in names:
            sus_c.append(f"{label}  [既知のプロセス名]")
            continue
        d = _danger(args)
        if d:
            sus_c.append(f"{label}  [{' / '.join(d)[:200]}]")
            continue
        k = temp_kind(exe)
        if k == "hard":
            sus_w.append(f"{label}  [一時フォルダから実行中{'・実体は削除済み' if deleted else ''}]")
    _emit(rep, "host.process", "実行中のプロセス", len(procs), sus_c, sus_w)


def _emit(rep: Report, check: str, label: str, n: int, crit: list[str], warn: list[str]) -> None:
    if crit:
        rep.add("CRITICAL", check, f"{label}に危険な設定・コマンドがあります",
                "削除や停止はせず、内容と日時を記録してから調査してください。", crit)
    if warn:
        rep.add("WARN", check, f"{label}に要確認のものがあります",
                "正規のものも多いので、見覚えがあるか確認してください。", warn)
    if not crit and not warn:
        rep.add("OK", check, f"{label}: 不審なものなし（{n} 件を確認）")


# ---------------------------------------------------------------- macOS

LAUNCHD_DIRS = ["Library/LaunchAgents", "Library/LaunchDaemons"]


def check_launchd(rep: Report, ioc: dict) -> None:
    dirs = [(home() / "Library/LaunchAgents", True)] + [(sys_path(d), False) for d in LAUNCHD_DIRS]
    sus_c, sus_w, n = [], [], 0
    for d, is_user in dirs:
        if not d.is_dir():
            continue
        for f in _list_files(d, "*.plist"):
            try:
                with open(f, "rb") as fh:
                    pl = plistlib.load(fh)
            except Exception:  # noqa: BLE001 - 壊れた plist は飛ばす
                continue
            if not isinstance(pl, dict):
                continue
            label = str(pl.get("Label", f.stem))
            if label.startswith("com.apple."):
                continue
            n += 1
            args = pl.get("ProgramArguments") or []
            prog = pl.get("Program") or (args[0] if args else "")
            cmd = " ".join(str(x) for x in ([prog] if prog and (not args or args[0] != prog) else []) + list(args))
            sev, reasons = judge_command(cmd, ioc, persistent=True)
            iv = pl.get("StartInterval")
            # システム側（/Library）は頻度だけでは警告しない（Linux のシステム cron と同じ扱い）
            if is_user and isinstance(iv, int) and 0 < iv <= FREQ_WARN_SECONDS:
                reasons.append(f"{iv}秒おきに実行")
                sev = sev or "WARN"
            if prog and str(prog).startswith("/") and not Path(str(prog)).exists() and SYS_ROOT == Path("/"):
                reasons.append("起動するファイルが存在しない")
            if sev:
                (sus_c if sev == "CRITICAL" else sus_w).append(
                    f"{f}  ({label}) → {cmd[:200]}  [{' / '.join(reasons)[:300]}]")
    _emit(rep, "host.mac_launchd", "LaunchAgents / LaunchDaemons", n, sus_c, sus_w)


def _safe(rep: Report, label: str, fn, *args) -> None:
    """1つの検査が権限不足などで失敗しても、host 全体は止めない。"""
    try:
        fn(rep, *args)
    except Exception as e:  # noqa: BLE001
        rep.add("INFO", "host.skipped", f"{label} の検査を省略しました",
                f"{type(e).__name__}: {e}"[:300])


def check_macos(rep: Report, ioc: dict) -> None:
    _safe(rep, "LaunchAgents / LaunchDaemons", check_launchd, ioc)
    _safe(rep, "cron", check_cron, ioc, "Darwin")
    _safe(rep, "シェル起動ファイル", check_shell_rc, ioc)
    _safe(rep, "一時フォルダ", check_temp_executables, "Darwin")
    _safe(rep, "プロセス", check_processes, ioc, "Darwin")
    rep.add("INFO", "host.mac_note", "ログイン項目（バックグラウンド項目）は対象外です",
            "システム設定 → 一般 → ログイン項目 で、見覚えのない項目がないか目で確認してください。")


# ---------------------------------------------------------------- Linux

SYSTEMD_DIRS = ["etc/systemd/system", "usr/local/lib/systemd/system"]


def _unit_values(text: str, key: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(rf"^\s*{key}\s*=\s*(.*)$", text, re.M)]


def check_systemd(rep: Report, ioc: dict) -> None:
    user_dirs = [home() / ".config/systemd/user"]
    sys_dirs = [sys_path(d) for d in SYSTEMD_DIRS]
    sus_c, sus_w, n = [], [], 0
    for d, is_user in [(x, True) for x in user_dirs] + [(x, False) for x in sys_dirs]:
        if not d.is_dir():
            continue
        for f in sorted(set(_list_files(d, "**/*.service")) | set(_list_files(d, "**/*.timer"))):
            text = _read(f)
            if text is None:
                continue
            n += 1
            if f.suffix == ".service":
                cmds = []
                for key in ("ExecStart", "ExecStartPre", "ExecStartPost", "ExecStop"):
                    cmds += [v.lstrip("-@:+!") for v in _unit_values(text, key)]
                for cmd in cmds:
                    sev, reasons = judge_command(cmd, ioc, persistent=True)
                    if sev:
                        (sus_c if sev == "CRITICAL" else sus_w).append(
                            f"{f}: {cmd[:200]}  [{' / '.join(reasons)[:300]}]")
            elif is_user:
                for key in ("OnUnitActiveSec", "OnUnitInactiveSec", "OnBootSec", "OnStartupSec"):
                    for v in _unit_values(text, key):
                        sec = _duration_seconds(v)
                        if sec is not None and 0 < sec <= FREQ_WARN_SECONDS and key.startswith("OnUnit"):
                            sus_w.append(f"{f}: {key}={v}  [{sec // 60 or sec}{'分' if sec >= 60 else '秒'}おきに実行]")
    _emit(rep, "host.linux_systemd", "systemd のサービス・タイマー", n, sus_c, sus_w)


def check_autostart(rep: Report, ioc: dict) -> None:
    dirs = [home() / ".config/autostart", sys_path("etc/xdg/autostart")]
    sus_c, n = [], 0
    for d in dirs:
        if not d.is_dir():
            continue
        for f in _list_files(d, "*.desktop"):
            text = _read(f) or ""
            n += 1
            for cmd in _unit_values(text, "Exec"):
                sev, reasons = judge_command(cmd, ioc, persistent=True)
                if sev == "CRITICAL":
                    sus_c.append(f"{f}: {cmd[:200]}  [{' / '.join(reasons)[:300]}]")
    _emit(rep, "host.linux_autostart", "デスクトップの自動起動", n, sus_c, [])


def check_ld_preload(rep: Report) -> None:
    p = sys_path("etc/ld.so.preload")
    text = _read(p)
    if text and text.strip():
        libs = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        crit = any(temp_kind(x) for x in libs)
        rep.add("CRITICAL" if crit else "WARN", "host.linux_preload",
                "/etc/ld.so.preload で全プロセスにライブラリが差し込まれています",
                "通常は空か存在しません。入れた覚えがなければ調査してください。", libs)


def check_linux(rep: Report, ioc: dict) -> None:
    _safe(rep, "systemd", check_systemd, ioc)
    _safe(rep, "cron", check_cron, ioc, "Linux")
    _safe(rep, "自動起動", check_autostart, ioc)
    _safe(rep, "シェル起動ファイル", check_shell_rc, ioc)
    _safe(rep, "ld.so.preload", check_ld_preload)
    _safe(rep, "一時フォルダ", check_temp_executables, "Linux")
    _safe(rep, "プロセス", check_processes, ioc, "Linux")
