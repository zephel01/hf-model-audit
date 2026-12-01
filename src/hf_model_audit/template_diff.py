"""チャットテンプレートの取得と差分。"""
from __future__ import annotations

import difflib
import json
import os

from .ggufparse import GGUFParseError, parse_file
from .hfapi import HFClient, HFError
from .patterns import COMMAND_PATTERNS, scan_text
from .report import Finding


def template_from_hf(client: HFClient, repo: str) -> tuple[str | None, str]:
    """HF リポジトリから既定のチャットテンプレートを取得。(template, 出典) を返す。"""
    try:
        info = client.get_json(f"/api/models/{repo}")
        tpl = (info.get("gguf") or {}).get("chat_template")
        if isinstance(tpl, str) and tpl:
            return tpl, f"{repo} (GGUF メタデータ)"
    except HFError as e:
        if e.status not in (401, 403, 404):
            raise
    jinja = client.get_text(repo, "chat_template.jinja")
    if jinja:
        return jinja, f"{repo}/chat_template.jinja"
    for fname in ("tokenizer_config.json", "chat_template.json"):
        raw = client.get_text(repo, fname)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        tpl = data.get("chat_template")
        if isinstance(tpl, list):
            tpl = next((x.get("template") for x in tpl if x.get("name") == "default"), None) \
                or (tpl[0].get("template") if tpl else None)
        if isinstance(tpl, str) and tpl:
            return tpl, f"{repo}/{fname}"
    return None, repo


def template_from_local(path: str) -> tuple[str | None, str]:
    if path.lower().endswith(".gguf"):
        try:
            info = parse_file(path)
        except GGUFParseError:
            return None, path
        return info.metadata.get("tokenizer.chat_template"), path
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    if path.lower().endswith(".json"):
        try:
            data = json.loads(raw)
            tpl = data.get("chat_template")
            if isinstance(tpl, list):
                tpl = tpl[0].get("template") if tpl else None
            return tpl, path
        except json.JSONDecodeError:
            pass
    return raw, path


def resolve_template(spec: str, client: HFClient | None) -> tuple[str | None, str]:
    if os.path.exists(spec):
        return template_from_local(spec)
    if client is None:
        client = HFClient()
    return template_from_hf(client, spec)


def compare(target_tpl: str, base_tpl: str, target_label: str, base_label: str,
            show_diff: bool = True) -> list[Finding]:
    out: list[Finding] = []
    if target_tpl.strip() == base_tpl.strip():
        out.append(Finding("OK", "template.same", "元モデルとテンプレートが一致しています",
                           f"{target_label} == {base_label}", target=target_label))
        return out
    diff = list(difflib.unified_diff(base_tpl.splitlines(), target_tpl.splitlines(),
                                     base_label, target_label, lineterm="", n=1))
    added = "\n".join(l[1:] for l in diff if l.startswith("+") and not l.startswith("+++"))
    base_hits = {(h.pattern_id) for h in scan_text(base_tpl, COMMAND_PATTERNS)}
    new_hits = [h for h in scan_text(added, COMMAND_PATTERNS)
                if h.pattern_id not in base_hits and h.severity in ("WARN", "CRITICAL")]
    n_add = sum(1 for l in diff if l.startswith("+") and not l.startswith("+++"))
    n_del = sum(1 for l in diff if l.startswith("-") and not l.startswith("---"))
    if new_hits:
        sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in new_hits) else "WARN"
        out.append(Finding(sev, "template.diff.danger",
                           "元モデルにない危険な記述がテンプレートに追加されています",
                           f"+{n_add} / -{n_del} 行",
                           [f"{h.desc}: {h.snippet}" for h in new_hits], target_label))
    else:
        out.append(Finding("INFO", "template.diff", f"元モデルとテンプレートに差分があります (+{n_add} / -{n_del} 行)",
                           "量子化作者による修正のこともあります。追加行を確認してください。",
                           target=target_label))
    if show_diff:
        out.append(Finding("INFO", "template.diff.body", "差分", "\n".join(diff[:400]),
                           target=target_label))
    return out
