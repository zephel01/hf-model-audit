"""端末側チェック: 手元の GGUF / HF キャッシュ / Ollama / LM Studio と既知の痕跡。

すべて読み取りのみ。ファイルの削除・プロセス停止・タスク削除は行わない
（記事の指示どおり、痕跡は消さずに記録する）。
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

from .config import load_ioc, lower_set
from .gguf_check import check_file
from .patterns import COMMAND_PATTERNS, HOST_PATTERNS, scan_text
from .report import Report

SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".Trash", "Library", "AppData",
             ".npm", ".cargo", ".rustup", ".venv", "venv", "site-packages", "proc", "sys"}
IS_WIN = platform.system() == "Windows"


def _home() -> Path:
    return Path(os.path.expanduser("~"))


def _expand_win(p: str) -> str:
    """%VAR% を展開（Windows 以外でもテストできるよう自前実装）。"""
    out = re.sub(r"%(\w+)%", lambda m: os.environ.get(m.group(1), m.group(0)), p)
    if os.sep != "\\":
        out = out.replace("\\", os.sep)
    return out


def model_dirs() -> list[Path]:
    home = _home()
    hf_home = Path(os.environ.get("HF_HOME", home / ".cache" / "huggingface"))
    cands = [
        Path(os.environ.get("HF_HUB_CACHE", hf_home / "hub")),
        home / ".lmstudio" / "models",
        home / ".cache" / "lm-studio" / "models",
        home / ".cache" / "llama.cpp",
        home / "Library" / "Caches" / "llama.cpp",
        home / "AppData" / "Local" / "llama.cpp",
        home / ".local" / "share" / "nomic.ai" / "GPT4All",
        home / "Library" / "Application Support" / "nomic.ai" / "GPT4All",
        home / "AppData" / "Local" / "nomic.ai" / "GPT4All",
        home / ".jan" / "models",
        home / "jan" / "models",
    ]
    return [p for p in cands if p.is_dir()]


def ollama_dirs() -> list[Path]:
    cands = []
    if os.environ.get("OLLAMA_MODELS"):
        cands.append(Path(os.environ["OLLAMA_MODELS"]))
    cands += [_home() / ".ollama" / "models", Path("/usr/share/ollama/.ollama/models"),
              Path("/var/lib/ollama/.ollama/models")]
    seen, out = set(), []
    for p in cands:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if p.is_dir() and rp not in seen:
            seen.add(rp)
            out.append(p)
    return out


def find_gguf(roots: list[Path], max_depth: int = 12) -> list[Path]:
    found: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        root_depth = len(root.parts)
        for dp, dns, fns in os.walk(root, followlinks=False):
            if len(Path(dp).parts) - root_depth >= max_depth:
                dns[:] = []
            # 重いディレクトリは除外（モデル置き場は model_dirs() で別途 root に加える）
            dns[:] = [d for d in dns if d not in SKIP_DIRS]
            for fn in fns:
                if fn.lower().endswith(".gguf"):
                    p = Path(dp) / fn
                    try:
                        key = str(p.resolve())
                    except OSError:
                        key = str(p)
                    if key not in seen:
                        seen.add(key)
                        found.append(p)
    return found


def _match_hint(name: str, hints) -> str | None:
    low = name.lower()
    for h in hints:
        if h.lower() in low:
            return h
    return None


def _check_hf_cache(rep: Report, ioc: dict) -> None:
    bad = lower_set(ioc.get("hf_repos", []))
    bad_auth = lower_set(ioc.get("hf_authors", []))
    for d in model_dirs():
        for child in d.glob("models--*"):
            parts = child.name.split("--")
            if len(parts) < 3:
                continue
            repo = f"{parts[1]}/{'--'.join(parts[2:])}"
            if repo.lower() in bad or parts[1].lower() in bad_auth:
                rep.add("CRITICAL", "host.hf_cache_ioc", f"既知の悪性リポジトリのキャッシュがあります: {repo}",
                        "このフォルダのモデルを使っていた場合は「実行してしまった場合の対処」を参照してください。",
                        [str(child)])


def _ollama_manifests(base: Path):
    man = base / "manifests"
    if not man.is_dir():
        return
    for f in man.rglob("*"):
        if f.is_file():
            rel = f.relative_to(man).parts  # registry/namespace/model/tag
            yield f, rel


def _check_ollama(rep: Report, ioc: dict) -> None:
    bad = lower_set(ioc.get("ollama_models", []))
    bad_auth = lower_set(ioc.get("hf_authors", []))
    n = 0
    for base in ollama_dirs():
        for f, rel in _ollama_manifests(base):
            n += 1
            if len(rel) >= 4:
                ns, model, tag = rel[-3], rel[-2], rel[-1]
                name = f"{ns}/{model}:{tag}" if ns != "library" else f"{model}:{tag}"
                if rel[0].startswith("hf.co") or rel[0].startswith("huggingface.co"):
                    name = f"hf.co/{ns}/{model}:{tag}"
            else:
                ns, model, name = "", rel[-1], "/".join(rel)
            if f"{ns}/{model}".lower() in bad or ns.lower() in bad_auth:
                rep.add("CRITICAL", "host.ollama_ioc", f"既知の悪性 Ollama モデルがあります: {name}",
                        "ollama rm で削除する前に、使用履歴と痕跡を確認・記録してください。", [str(f)])
            try:
                manifest = json.loads(f.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            for layer in manifest.get("layers", []):
                mt = layer.get("mediaType", "")
                if not mt.endswith((".template", ".system")):
                    continue
                blob = base / "blobs" / layer.get("digest", "").replace(":", "-")
                try:
                    text = blob.read_text("utf-8", errors="replace")
                except OSError:
                    continue
                hits = [h for h in scan_text(text, COMMAND_PATTERNS) if h.severity in ("CRITICAL", "WARN")]
                if hits:
                    sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in hits) else "WARN"
                    kind = "テンプレート" if mt.endswith(".template") else "システムプロンプト"
                    rep.add(sev, "host.ollama_template", f"Ollama モデル {name} の{kind}に要確認の記述があります",
                            f"確認: ollama show {name} --modelfile",
                            [f"L{h.line} {h.desc}: {h.snippet}" for h in hits])
    if n:
        rep.add("INFO", "host.ollama_count", f"Ollama のモデル {n} 件を確認しました")
    exe = shutil.which("ollama")
    if exe:
        try:
            out = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        for line in out.splitlines()[1:]:
            name = line.split()[0] if line.split() else ""
            base_name = name.split(":")[0].lower()
            if base_name in bad or base_name.split("/")[0] in bad_auth:
                rep.add("CRITICAL", "host.ollama_list_ioc", f"ollama list に既知の悪性モデル: {name}")


def _check_gguf_files(rep: Report, ioc: dict, roots: list[Path], deep: bool, tail_limit) -> None:
    files = find_gguf(roots)
    hints = ioc.get("filename_hints", [])
    total = 0
    for p in files:
        try:
            total += p.stat().st_size
        except OSError:
            pass
        h = _match_hint(str(p), hints)
        if h:
            rep.add("CRITICAL", "host.gguf_ioc", f"既知の悪性モデルと同名の GGUF があります: {p.name}",
                    f"一致: {h}", [str(p)])
        if deep:
            findings, _ = check_file(str(p), tail_scan_limit=tail_limit)
            rep.extend([f for f in findings if f.severity in ("WARN", "CRITICAL")
                        or f.check in ("gguf.trailing.none",)])
    rep.add("INFO", "host.gguf_count", f"GGUF ファイル {len(files)} 件 ({total / 1e9:.1f} GB)",
            "" if deep else "--deep で各ファイルの末尾データとテンプレートを検査します。",
            [str(p) for p in files][:50])


def _run(cmd: list[str], timeout: int = 60) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    for enc in ("utf-8", "cp932", "latin-1"):
        try:
            return r.stdout.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


_PS_TASKS = (
    "Get-ScheduledTask | ForEach-Object { $t=$_; "
    "$iv=($t.Triggers | ForEach-Object { $_.Repetition.Interval }) -join ','; "
    "$ac=($t.Actions | ForEach-Object { \"$($_.Execute) $($_.Arguments)\" }) -join ';'; "
    "[pscustomobject]@{Name=$t.TaskName;Path=$t.TaskPath;State=\"$($t.State)\";Interval=$iv;Actions=$ac} } "
    "| ConvertTo-Json -Compress"
)


_RUN_KEYS = [
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\RunOnce",
    r"HKLM\Software\Microsoft\Windows\CurrentVersion\Run",
    r"HKLM\Software\Microsoft\Windows\CurrentVersion\RunOnce",
]
_STARTUP_APPROVED = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
_REG_LINE = re.compile(r"^\s{2,}(.+?)\s{2,}(REG_\w+)\s{2,}(.*)$")


def parse_reg_query(out: str) -> list[tuple[str, str]]:
    """`reg query` の出力から (値の名前, データ) を取り出す。"""
    vals = []
    for line in out.splitlines():
        m = _REG_LINE.match(line)
        if m:
            vals.append((m.group(1).strip(), m.group(3).strip()))
    return vals


def _check_win_registry(rep: Report, ioc: dict) -> None:
    names = lower_set(ioc.get("registry_run_values", []))
    crit, n = [], 0
    for key in _RUN_KEYS + [_STARTUP_APPROVED]:
        for name, data in parse_reg_query(_run(["reg", "query", key])):
            n += 1
            label = f"{key}\\{name} = {data[:200]}"
            if name.lower() in names:
                crit.append(f"{label}  [既知の名前]")
            elif key != _STARTUP_APPROVED and any(
                    h.severity == "CRITICAL" for h in scan_text(data, HOST_PATTERNS, conditional=False)):
                crit.append(f"{label}  [危険なコマンド]")
    if crit:
        rep.add("CRITICAL", "host.win_registry", "自動起動のレジストリに不審な値があります",
                "削除せずに記録してください。StartupApproved はタスクマネージャーのスタートアップ一覧から隠すのに使われます。",
                crit)
    else:
        rep.add("OK", "host.win_registry", f"自動起動のレジストリに不審な値なし（{n} 件を確認）")


def _check_windows(rep: Report, ioc: dict) -> None:
    hit = False
    for p in ioc.get("windows_paths", []):
        ep = _expand_win(p)
        if os.path.exists(ep):
            hit = True
            rep.add("CRITICAL", "host.win_path", f"マルウェアの痕跡があります: {ep}",
                    "削除せずに記録し、ネットワークから切断してください（記事「実行してしまった場合の対処」）。")
    if not hit:
        rep.add("OK", "host.win_path", "既知の痕跡パスなし", evidence=[_expand_win(p) for p in ioc.get("windows_paths", [])])

    _check_win_registry(rep, ioc)

    procs = _run(["tasklist", "/fo", "csv", "/nh"])
    names = lower_set(ioc.get("process_names", []))
    for line in procs.splitlines():
        img = line.split(",")[0].strip('"').lower()
        if img.rsplit(".", 1)[0] in names:
            rep.add("CRITICAL", "host.win_process", f"不審なプロセスが動いています: {img}",
                    "重要プロセス化されている可能性があり、強制終了すると Windows が停止することがあります。")

    raw = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_TASKS], timeout=120)
    tasks = []
    try:
        data = json.loads(raw) if raw.strip() else []
        tasks = data if isinstance(data, list) else [data]
    except ValueError:
        rep.add("INFO", "host.win_tasks", "タスク一覧を取得できませんでした（権限または PowerShell 無効）")
    kw = lower_set(ioc.get("task_keywords", []))
    sus = []
    for t in tasks:
        name = f"{t.get('Path', '')}{t.get('Name', '')}"
        acts = str(t.get("Actions", ""))
        iv = str(t.get("Interval", ""))
        reasons = []
        if re.search(r"\bPT10M\b", iv):
            reasons.append("10分おき")
        if any(k in (name + acts).lower() for k in kw):
            reasons.append("既知の名前")
        if acts and any(h.severity == "CRITICAL" for h in scan_text(acts, COMMAND_PATTERNS, conditional=False)):
            reasons.append("危険なコマンド")
        strong = "既知の名前" in reasons or "危険なコマンド" in reasons
        # \Microsoft\ 配下の 10分おきタスクは正規のものが多いため、強い理由がある場合のみ報告
        if strong or (reasons and not name.lower().startswith("\\microsoft\\")):
            sus.append(f"{name} [{', '.join(reasons)}] → {acts[:200]}")
    if sus:
        rep.add("WARN", "host.win_tasks", "要確認のスケジュールタスクがあります",
                "記事のマルウェアは10分ごとのタスクで永続化します。見覚えがなければ記録して調査してください。", sus)
    elif tasks:
        rep.add("OK", "host.win_tasks", f"スケジュールタスク {len(tasks)} 件に不審なものなし")

    dns = _run(["ipconfig", "/displaydns"]).lower()
    for d in ioc.get("domains", []):
        if d.lower() in dns:
            rep.add("CRITICAL", "host.dns", f"既知の通信先の名前解決履歴があります: {d.replace('.', '[.]')}")


def check_host(roots: list[str] | None = None, *, deep: bool = False, walk_home: bool = True,
               tail_limit: int | None = 512 << 20, ioc_extra=None, history: bool = False,
               os_name: str | None = None) -> Report:
    from . import agent_check, hash_check, unix_check

    rep = Report("host", platform.node() or "localhost")
    ioc = load_ioc(ioc_extra)
    rep.extra["platform"] = platform.platform()
    os_name = os_name or ("Windows" if IS_WIN else platform.system())
    if roots:
        scan_roots = [Path(r) for r in roots]
    else:
        scan_roots = ([_home()] if walk_home else []) + model_dirs()
    _check_gguf_files(rep, ioc, [r for r in scan_roots if r.is_dir()], deep, tail_limit)
    _check_hf_cache(rep, ioc)
    _check_ollama(rep, ioc)
    agent_check.check_agent_settings(rep)
    try:
        hash_check.check_hashes(rep, ioc)
    except Exception as e:  # noqa: BLE001
        rep.add("INFO", "host.skipped", "ハッシュ照合を省略しました", f"{type(e).__name__}: {e}"[:300])
    if history:
        agent_check.check_history(rep, ioc)
    if os_name == "Windows":
        _check_windows(rep, ioc)
    elif os_name == "Darwin":
        unix_check.check_macos(rep, ioc)
    elif os_name == "Linux":
        unix_check.check_linux(rep, ioc)
    else:
        rep.add("INFO", "host.os", f"{os_name}: OS 固有の痕跡チェックは対象外です")
    if not any(f.severity in ("WARN", "CRITICAL") for f in rep.findings):
        rep.add("OK", "host.clean", "既知の悪性モデル・痕跡は見つかりませんでした")
    return rep
