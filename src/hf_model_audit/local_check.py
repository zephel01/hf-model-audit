"""local: ダウンロード済みのモデルフォルダをまとめて検査する（repo の手元版）。

対象の例: huggingface-cli download の保存先、HF キャッシュの snapshots/<rev>、
LM Studio / Ollama 以外の自分で置いたフォルダ、トレントで落としたフォルダ。
すべて読み取りのみで、モデルの読み込みやコードの実行はしない。
"""
from __future__ import annotations

import json
import os
import re
import struct
from pathlib import Path

from .gguf_check import (check_file, closed_model_findings, scan_region, split_set_findings,
                         template_findings)
from .ggufparse import FileSource
from .patterns import (CODE_PATTERNS, COMMAND_PATTERNS, HOST_PATTERNS, README_PATTERNS,
                       scan_text)
from .pickle_check import scan_pickle_file
from .report import Finding, Report

PICKLE_EXT = (".bin", ".pt", ".pth", ".ckpt", ".pkl", ".pickle", ".joblib")
SCRIPT_EXT = (".sh", ".bash", ".zsh", ".ps1", ".psm1", ".bat", ".cmd", ".vbs", ".js", ".command", ".applescript")
LIB_EXT = (".so", ".dylib", ".dll", ".pyd")
ARCHIVE_EXT = (".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".xz", ".zst", ".bz2", ".cab", ".msi", ".dmg", ".pkg")
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}
MAGIC = {b"MZ": "PE（Windows 実行ファイル）", b"\x7fELF": "ELF（Linux 実行ファイル）",
         b"\xcf\xfa\xed\xfe": "Mach-O（macOS 実行ファイル）", b"\xce\xfa\xed\xfe": "Mach-O（macOS 実行ファイル）",
         b"\xca\xfe\xba\xbe": "Mach-O Universal"}
SAFETENSORS_MAX_HEADER = 100 << 20
SAFETENSORS_DTYPE = {"F64": 8, "F32": 4, "F16": 2, "BF16": 2, "I64": 8, "I32": 4, "I16": 2, "I8": 1,
                     "U8": 1, "U16": 2, "U32": 4, "U64": 8, "BOOL": 1, "F8_E4M3": 1, "F8_E5M2": 1,
                     "F8_E8M0": 1, "F4": 1, "F6_E2M3": 1, "F6_E3M2": 1, "C64": 8}


def _read_head(p: Path, n: int = 8) -> bytes:
    try:
        with open(p, "rb") as f:
            return f.read(n)
    except OSError:
        return b""


def _text(p: Path, limit: int = 4 << 20) -> str | None:
    try:
        with open(p, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return None


def _rel(p: Path, root: Path) -> str:
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def walk(root: Path) -> tuple[list[Path], list[Path]]:
    """(ファイル, シンボリックリンク) を返す。リンク先はたどらない。"""
    files, links = [], []
    for dp, dns, fns in os.walk(root, followlinks=False):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for d in list(dns):
            if (Path(dp) / d).is_symlink():
                links.append(Path(dp) / d)
        for fn in fns:
            p = Path(dp) / fn
            (links if p.is_symlink() else files).append(p)
    return files, links


def _allowed_link_root(root: Path) -> Path:
    """HF キャッシュの snapshots/<rev> は ../../blobs を指すのが正常なので、models--* を許可範囲にする。"""
    parts = root.resolve().parts
    if "snapshots" in parts:
        i = len(parts) - 1 - parts[::-1].index("snapshots")
        if i >= 1 and parts[i - 1].startswith("models--"):
            return Path(*parts[:i])
    return root.resolve()


# ---------------------------------------------------------------- safetensors

def check_safetensors(p: Path, rel: str) -> list[Finding]:
    out: list[Finding] = []
    size = p.stat().st_size
    head = _read_head(p, 8)
    if len(head) < 8:
        return [Finding("WARN", "local.safetensors_invalid", f"safetensors として読めません: {rel}", target=rel)]
    (n,) = struct.unpack("<Q", head)
    if n > SAFETENSORS_MAX_HEADER or 8 + n > size:
        return [Finding("WARN", "local.safetensors_invalid", f"safetensors のヘッダー長が異常です: {rel}",
                        f"ヘッダー長 {n:,} bytes / ファイル {size:,} bytes", target=rel)]
    try:
        with open(p, "rb") as f:
            f.seek(8)
            header = json.loads(f.read(n).decode("utf-8"))
    except (OSError, ValueError) as e:
        return [Finding("WARN", "local.safetensors_invalid", f"safetensors のヘッダーを解析できません: {rel}",
                        str(e)[:200], target=rel)]
    meta = header.pop("__metadata__", None) or {}
    spans = []
    for name, t in header.items():
        if not isinstance(t, dict) or "data_offsets" not in t:
            continue
        b, e = t["data_offsets"]
        spans.append((int(b), int(e), name))
        shape = t.get("shape") or []
        isz = SAFETENSORS_DTYPE.get(str(t.get("dtype")))
        if isz and all(isinstance(x, int) for x in shape):
            nel = 1
            for x in shape:
                nel *= x
            if str(t.get("dtype")) not in ("F4", "F6_E2M3", "F6_E3M2") and e - b != nel * isz:
                out.append(Finding("WARN", "local.safetensors_layout",
                                   f"safetensors のテンソル {name} のサイズが形と合いません: {rel}", target=rel))
                break
    spans.sort()
    data_start = 8 + n
    end = max((e for _, e, _ in spans), default=0)
    prev = 0
    for b, e, name in spans:
        if b > prev:
            out.append(Finding("WARN", "local.safetensors_layout",
                               f"safetensors のテンソル間に {b - prev:,} bytes の隙間があります: {rel}",
                               f"{name} の手前", target=rel))
            break
        if b < prev:
            out.append(Finding("WARN", "local.safetensors_layout", f"safetensors のテンソル領域が重なっています: {rel}",
                               name, target=rel))
            break
        prev = e
    trailing = size - (data_start + end)
    if trailing < 0:
        out.append(Finding("WARN", "local.safetensors_truncated",
                           f"safetensors がヘッダーの定義より {-trailing:,} bytes 短いです: {rel}",
                           "ダウンロード途中か、ヘッダーが改ざんされている可能性があります。", target=rel))
    elif trailing > 0:
        with FileSource(str(p)) as src:
            res = scan_region(src, data_start + end, trailing)
        sigs = [f"{nm} @ +{off:,}" for nm, off, sev in res["signatures"]]
        crit = any(sev == "CRITICAL" for _, _, sev in res["signatures"])
        out.append(Finding("CRITICAL" if crit or trailing > 64 * 1024 else "WARN", "local.safetensors_trailing",
                           f"safetensors の後ろに {trailing:,} bytes の余分なデータがあります: {rel}",
                           "正規の safetensors はテンソル終端でファイルが終わります。",
                           sigs + ([f"先頭 {res['first_nonzero']:,} bytes はゼロ埋め"] if res["first_nonzero"] else []),
                           rel))
    for k, v in meta.items():
        if isinstance(v, str):
            hits = [h for h in scan_text(v, COMMAND_PATTERNS, conditional=False) if h.severity in ("WARN", "CRITICAL")]
            if hits:
                sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in hits) else "WARN"
                out.append(Finding(sev, "local.safetensors_metadata",
                                   f"safetensors の __metadata__.{k} に要確認の記述があります: {rel}",
                                   evidence=[f"{h.desc}: {h.snippet}" for h in hits], target=rel))
    return out


def check_safetensors_index(p: Path, root: Path, rel: str) -> list[Finding]:
    try:
        data = json.loads(_text(p) or "{}")
    except ValueError:
        return [Finding("WARN", "local.safetensors_invalid", f"インデックスを解析できません: {rel}", target=rel)]
    files = sorted(set((data.get("weight_map") or {}).values()))
    missing = [f for f in files if not (p.parent / f).exists()]
    outside = [f for f in files if ".." in Path(f).parts or Path(f).is_absolute()]
    out = []
    if missing:
        out.append(Finding("WARN", "local.safetensors_missing", f"インデックスにある safetensors がありません: {rel}",
                           "ダウンロード途中か、一部のファイルが差し替えられている可能性があります。", missing[:20], rel))
    if outside:
        out.append(Finding("CRITICAL", "local.safetensors_missing", f"インデックスがフォルダの外を指しています: {rel}",
                           evidence=outside[:20], target=rel))
    return out


# ---------------------------------------------------------------- 本体

def check_local(folder: str, *, show_template: bool = False, tail_limit: int | None = None,
                ioc_extra=None) -> Report:
    from .config import load_ioc

    root = Path(folder).expanduser()
    rep = Report("local", str(root))
    if not root.is_dir():
        rep.add("WARN", "local.not_found", "フォルダが見つかりません", str(root))
        return rep
    ioc = load_ioc(ioc_extra)
    files, links = walk(root)
    counts: dict[str, int] = {}

    def bump(k: str) -> None:
        counts[k] = counts.get(k, 0) + 1

    # ---- シンボリックリンク ----
    allowed = _allowed_link_root(root)
    bad_links = []
    for ln in links:
        try:
            target = ln.resolve()
        except OSError:
            bad_links.append(f"{_rel(ln, root)} → (解決できない)")
            continue
        if allowed not in target.parents and target != allowed:
            bad_links.append(f"{_rel(ln, root)} → {target}")
        elif target.is_file():
            files.append(ln)  # HF キャッシュの blobs など、許可範囲内の実体は検査対象に含める
    if bad_links:
        rep.add("WARN", "local.symlink_outside", "フォルダの外を指すシンボリックリンクがあります",
                "読み込み時にフォルダ外のファイルが使われます。意図したものか確認してください。", bad_links[:20])

    hints = [h.lower() for h in ioc.get("filename_hints", [])]
    gguf_paths: list[str] = []
    tpl_by_file: dict[str, str] = {}
    exes, libs, scripts, archives = [], [], [], []

    for p in sorted(set(files)):
        rel = _rel(p, root)
        name = p.name.lower()
        if any(h in rel.lower() for h in hints):
            rep.add("CRITICAL", "local.ioc_name", f"既知の悪性モデルと同名のファイルがあります: {rel}", target=rel)
        head = _read_head(p, 8)

        # GGUF
        if name.endswith(".gguf") or head[:4] == b"GGUF":
            bump("gguf")
            gguf_paths.append(str(p))
            findings, info = check_file(str(p), show_template=show_template, tail_scan_limit=tail_limit)
            for f in findings:
                f.target = rel
            rep.extend([f for f in findings if f.check != "gguf.summary"])
            if info and not info.metadata.get("split.no", 0):
                t = info.metadata.get("tokenizer.chat_template")
                if isinstance(t, str):
                    tpl_by_file[rel] = t
            continue

        # safetensors
        if name.endswith(".safetensors"):
            bump("safetensors")
            rep.extend(check_safetensors(p, rel))
            continue
        if name.endswith(".safetensors.index.json"):
            rep.extend(check_safetensors_index(p, root, rel))
            continue

        # pickle 形式
        if name.endswith(PICKLE_EXT):
            bump("pickle")
            r = scan_pickle_file(str(p))
            if r.dangerous:
                rep.add("CRITICAL", "local.pickle_danger", f"pickle が危険な関数を呼び出します: {rel}",
                        "読み込んだ時点でコードが実行されます。torch.load や transformers で開かないでください。",
                        r.dangerous[:20], rel)
            elif r.unknown:
                rep.add("WARN", "local.pickle_unknown", f"pickle が重みでは普通使わない関数を呼び出します: {rel}",
                        "正規の場合もあります。safetensors 版があればそちらを使ってください。", r.unknown[:20], rel)
            elif r.streams:
                rep.add("INFO", "local.pickle_ok", f"pickle に危険な呼び出しなし: {rel}",
                        f"pickle {r.streams} 個、呼び出し先 {len(set(r.imports))} 種類", target=rel)
            if r.errors and not r.streams:
                rep.add("WARN", "local.pickle_unreadable", f"pickle を解析できません: {rel}", "; ".join(r.errors[:3]),
                        target=rel)
            continue

        # テンプレートのファイル
        if name.endswith(".jinja"):
            bump("template")
            t = _text(p)
            if t:
                tpl_by_file[rel] = t
                rep.extend(_retarget(template_findings({rel: t}, rel, show_template), rel))
            continue
        if name in ("tokenizer_config.json", "chat_template.json", "config.json", "processor_config.json",
                    "generation_config.json"):
            bump("config")
            _check_json_config(p, rel, rep, tpl_by_file, show_template)
            continue

        # README / Modelfile
        if name in ("readme.md", "readme", "model_card.md"):
            t = _text(p) or ""
            hits = scan_text(t, README_PATTERNS, conditional=False)
            if hits:
                sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in hits) else "WARN"
                rep.add(sev, "local.readme", f"README に不自然な指示があります: {rel}",
                        evidence=[f"L{h.line} {h.desc}: {h.snippet}" for h in hits], target=rel)
            m = re.search(r"^#\s+(.+)$", t, re.M)
            rep.extend(closed_model_findings([m.group(1)] if m else [], rel))
            continue
        if name == "modelfile" or name.endswith(".modelfile"):
            bump("modelfile")
            _check_modelfile(p, rel, root, rep)
            continue

        # 同梱のコード
        if name.endswith(".py"):
            bump("python")
            t = _text(p) or ""
            hits = [h for h in scan_text(t, CODE_PATTERNS + HOST_PATTERNS, conditional=False)
                    if h.severity in ("WARN", "CRITICAL")]
            if hits:
                sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in hits) else "WARN"
                rep.add(sev, "local.code", f"同梱の Python に要確認の処理があります: {rel}",
                        "trust_remote_code=True で読み込むと、このコードがそのまま実行されます。",
                        [f"L{h.line} {h.desc}: {h.snippet}" for h in hits][:20], rel)
            continue

        # 想定外のファイル
        kind = MAGIC.get(head[:4]) or MAGIC.get(head[:2])
        if kind == MAGIC[b"MZ"]:
            # "MZ" は偶然一致しやすいので PE ヘッダーまで確かめる
            from .gguf_check import _pe_ok
            data = _read_head(p, 4096)
            kind = kind if _pe_ok(data, 0) else None
        if name.endswith(LIB_EXT):
            libs.append(rel)
        elif kind:
            exes.append(f"{rel}  [{kind}]")
        elif name.endswith(SCRIPT_EXT):
            scripts.append(p)
        elif name.endswith(ARCHIVE_EXT) or head[:4] == b"PK\x03\x04":
            archives.append(rel)

    if exes:
        rep.add("CRITICAL", "local.executable", f"モデルフォルダに実行ファイルが {len(exes)} 件あります",
                "モデルの配布物に実行ファイルは通常含まれません。実行しないでください。", exes[:20])
    if libs:
        rep.add("WARN", "local.native_lib", f"ネイティブライブラリが {len(libs)} 件あります",
                "カスタムカーネルなど正規の場合もありますが、読み込まれると任意のコードが動きます。", libs[:20])
    for sp in scripts:
        rel = _rel(sp, root)
        t = _text(sp) or ""
        hits = [h for h in scan_text(t, COMMAND_PATTERNS, conditional=False) if h.severity == "CRITICAL"]
        rep.add("CRITICAL" if hits else "WARN", "local.script",
                f"スクリプトがあります: {rel}",
                "モデルの配布物にスクリプトは通常含まれません。" + ("危険なコマンドを含みます。" if hits else "中身を確認してください。"),
                [f"L{h.line} {h.desc}: {h.snippet}" for h in hits][:10], rel)
    if archives:
        rep.add("WARN", "local.archive", f"圧縮ファイルが {len(archives)} 件あります（中身は未検査）",
                "展開してから local で再検査してください。", archives[:20])

    # ---- まとめての検査 ----
    rep.extend(split_set_findings(gguf_paths))
    uniq = {}
    for rel, t in tpl_by_file.items():
        uniq.setdefault(hash(t.strip()), []).append(rel)
    if len(uniq) > 1:
        rep.add("WARN", "local.template_mismatch", "フォルダ内でチャットテンプレートが食い違っています",
                "どれか1つだけ差し替えられている可能性があります。使われる方を確認してください。",
                [", ".join(v) for v in uniq.values()])
    rep.extend(closed_model_findings([root.name], str(root)))

    summary = " / ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "対象ファイルなし"
    rep.add("INFO", "local.summary", "概要", f"ファイル {len(files)} 件（{summary}）、リンク {len(links)} 件")
    if not any(f.severity in ("WARN", "CRITICAL") for f in rep.findings):
        rep.add("OK", "local.clean", "既知の手口に当てはまるものは見つかりませんでした")
    return rep


def _retarget(findings: list[Finding], rel: str) -> list[Finding]:
    for f in findings:
        f.target = rel
    return findings


def _check_json_config(p: Path, rel: str, rep: Report, tpl_by_file: dict, show_template: bool) -> None:
    try:
        data = json.loads(_text(p) or "{}")
    except ValueError:
        rep.add("WARN", "local.config_invalid", f"JSON を解析できません: {rel}", target=rel)
        return
    if not isinstance(data, dict):
        return
    tpl = data.get("chat_template")
    templates: dict[str, str] = {}
    if isinstance(tpl, str):
        templates[f"{rel}:chat_template"] = tpl
    elif isinstance(tpl, list):
        for i, t in enumerate(tpl):
            if isinstance(t, dict) and isinstance(t.get("template"), str):
                templates[f"{rel}:chat_template[{t.get('name', i)}]"] = t["template"]
    if templates:
        first = next(iter(templates.values()))
        tpl_by_file[rel] = first
        rep.extend(_retarget(template_findings(templates, rel, show_template), rel))
    auto_map = data.get("auto_map")
    if isinstance(auto_map, dict) and auto_map:
        vals = []
        for k, v in auto_map.items():
            vals += [f"{k}: {x}" for x in (v if isinstance(v, list) else [v]) if x]
        remote = [x for x in vals if "--" in x]  # "owner/repo--module.Class" は別リポジトリのコード
        rep.add("WARN", "local.remote_code",
                f"trust_remote_code が必要な設定です: {rel}",
                "読み込むと同梱（または別リポジトリ）の Python が実行されます。local.code の結果と、"
                "コードの出どころを確認してください。" + ("別リポジトリのコードを参照しています。" if remote else ""),
                vals[:20], rel)
    for k in ("_name_or_path", "name_or_path", "model_name"):
        v = data.get(k)
        if isinstance(v, str):
            rep.extend(closed_model_findings([v], rel))


def _check_modelfile(p: Path, rel: str, root: Path, rep: Report) -> None:
    t = _text(p) or ""
    hits = [h for h in scan_text(t, COMMAND_PATTERNS) if h.severity in ("WARN", "CRITICAL")]
    if hits:
        sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in hits) else "WARN"
        rep.add(sev, "local.modelfile", f"Modelfile に要確認の記述があります: {rel}",
                "SYSTEM や TEMPLATE は Ollama で読み込むと、GGUF のテンプレートと同じように効きます。",
                [f"L{h.line} {h.desc}: {h.snippet}" for h in hits], rel)
    for m in re.finditer(r"^\s*(FROM|ADAPTER)\s+(\S+)", t, re.M | re.I):
        ref = m.group(2)
        if ref.startswith(("./", "../", "/", "~")) or ref.lower().endswith((".gguf", ".bin", ".safetensors")):
            target = (p.parent / os.path.expanduser(ref)).resolve()
            if root.resolve() not in target.parents:
                rep.add("WARN", "local.modelfile", f"Modelfile の {m.group(1)} がフォルダの外を指しています: {rel}",
                        "検査したフォルダ外のモデルが読み込まれます。そちらも検査してください。",
                        [f"{m.group(1)} {ref} → {target}"], rel)

