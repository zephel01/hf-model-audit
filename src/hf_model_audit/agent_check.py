"""host 検査の全 OS 共通部分: エージェントの自動承認設定と、シェル履歴（--history 時のみ）。

前回記事「確認3：エージェントの設定」と「使い方で守る」を自動化したもの。読み取りのみ。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .patterns import HOST_PATTERNS, scan_text
from .report import Report


def home() -> Path:
    return Path(os.path.expanduser("~"))


def _load_json(p: Path):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


_BROAD_BASH = re.compile(r"^(Bash|Shell|PowerShell)(\((\*|\*:\*|:\*)?\))?$", re.I)


def _claude_code(out: list[str]) -> None:
    for name in ("settings.json", "settings.local.json"):
        p = home() / ".claude" / name
        data = _load_json(p)
        if not isinstance(data, dict):
            continue
        perm = data.get("permissions") or {}
        if perm.get("defaultMode") == "bypassPermissions":
            out.append(f"Claude Code ({p}): defaultMode = bypassPermissions（すべてのツールを確認なしで実行）")
        for rule in perm.get("allow") or []:
            if isinstance(rule, str) and _BROAD_BASH.match(rule.strip()):
                out.append(f"Claude Code ({p}): allow に \"{rule}\"（どのシェルコマンドも確認なし）")


def _codex(out: list[str]) -> None:
    p = home() / ".codex" / "config.toml"
    try:
        text = p.read_text("utf-8")
    except OSError:
        return
    for m in re.finditer(r'^\s*approval_policy\s*=\s*["\']never["\']', text, re.M):
        out.append(f"Codex ({p}): approval_policy = \"never\"（コマンド実行の確認なし）")
        break
    if re.search(r'^\s*sandbox_mode\s*=\s*["\']danger-full-access["\']', text, re.M):
        out.append(f"Codex ({p}): sandbox_mode = \"danger-full-access\"（サンドボックスなし）")


def _aider(out: list[str]) -> None:
    p = home() / ".aider.conf.yml"
    try:
        text = p.read_text("utf-8")
    except OSError:
        return
    if re.search(r"^\s*yes-always\s*:\s*(true|yes)\b", text, re.M | re.I):
        out.append(f"Aider ({p}): yes-always: true（確認に自動で yes）")


def _opencode(out: list[str]) -> None:
    for p in (home() / ".config/opencode/opencode.json", home() / ".config/opencode/config.json"):
        data = _load_json(p)
        if not isinstance(data, dict):
            continue
        perm = data.get("permission") or {}
        bash = perm.get("bash") if isinstance(perm, dict) else None
        if bash == "allow" or (isinstance(bash, dict) and bash.get("*") == "allow"):
            out.append(f"OpenCode ({p}): permission.bash = allow（シェルコマンドの確認なし）")


def check_agent_settings(rep: Report) -> None:
    found: list[str] = []
    for fn in (_claude_code, _codex, _aider, _opencode):
        try:
            fn(found)
        except Exception:  # noqa: BLE001 - 設定の読み違いで host 全体を止めない
            continue
    if found:
        rep.add("WARN", "host.agent_autoapprove", "エージェントがコマンドを確認なしで実行する設定です",
                "テンプレートに仕込まれた指示は画面に出ませんが、実行前の確認画面には出ます。"
                "ローカルモデルをつなぐなら、シェル実行は「毎回確認」に戻してください。", found)
    else:
        rep.add("OK", "host.agent_autoapprove", "エージェントの自動承認設定は見つかりませんでした",
                "対象: Claude Code / Codex / Aider / OpenCode の設定ファイル")


def history_files() -> list[Path]:
    h = home()
    files = [h / ".zsh_history", h / ".bash_history", h / ".local/share/fish/fish_history",
             h / ".sh_history"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        files.append(Path(appdata) / "Microsoft/Windows/PowerShell/PSReadLine/ConsoleHost_history.txt")
    return [f for f in files if f.is_file()]


_ZSH_EXT = re.compile(r"^: \d+:\d+;")
_FISH = re.compile(r"^- cmd: ")


def check_history(rep: Report, ioc: dict) -> None:
    files = history_files()
    domains = [d.lower() for d in ioc.get("domains", [])]
    crit, warn, n = [], [], 0
    for f in files:
        try:
            raw = f.read_bytes()[-(8 << 20):]  # 末尾 8MB まで
        except OSError:
            continue
        for line in raw.decode("utf-8", "replace").splitlines():
            s = _FISH.sub("", _ZSH_EXT.sub("", line)).strip()
            if not s:
                continue
            n += 1
            low = s.lower()
            if any(d in low for d in domains):
                crit.append(f"{f.name}: {s[:200]}  [既知の通信先]")
                continue
            hits = [h for h in scan_text(s, HOST_PATTERNS, conditional=False) if h.severity == "CRITICAL"]
            if hits:
                warn.append(f"{f.name}: {s[:200]}  [{hits[0].desc}]")
    if crit:
        rep.add("CRITICAL", "host.history", "シェル履歴に既知の通信先へのアクセスがあります",
                "記事の「実行してしまった場合の対処」に進んでください。", crit)
    if warn:
        rep.add("WARN", "host.history", f"シェル履歴に危険なパターンのコマンドが {len(warn)} 件あります",
                "公式のインストーラ（curl … | sh など）も当たります。LLM の出力を貼って実行したものがないか確認してください。",
                warn[-50:])
    if not crit and not warn:
        rep.add("OK", "host.history", f"シェル履歴に危険なパターンなし（{len(files)} ファイル・{n} 行）")
