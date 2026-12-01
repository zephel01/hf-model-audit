"""GGUF ファイル（ローカル/リモート）の検査。"""
from __future__ import annotations

import hashlib
import math
import os
import struct

from .ggufparse import GGUFInfo, GGUFParseError, Source, parse
from .patterns import COMMAND_PATTERNS, scan_text
from .report import Finding

# 末尾データとして許容する上限（アラインメント分のパディング以内）
SCAN_CHUNK = 4 << 20

# (名前, シグネチャ, 判定関数) -- 判定関数は (buf, idx) -> bool で偽陽性を抑える
def _pe_ok(buf: bytes, i: int) -> bool:
    if i + 0x40 > len(buf):
        return True  # 判定材料不足: 疑わしい側に倒す
    lfanew = struct.unpack_from("<I", buf, i + 0x3C)[0]
    if not (0x40 <= lfanew <= 0x1000):
        return False
    j = i + lfanew
    if j + 4 > len(buf):
        return True
    return buf[j:j + 4] == b"PE\0\0"


def _elf_ok(buf: bytes, i: int) -> bool:
    return i + 6 <= len(buf) and buf[i + 4] in (1, 2) and buf[i + 5] in (1, 2)


def _always(buf: bytes, i: int) -> bool:
    return True


SIGNATURES: list[tuple[str, bytes, object, str]] = [
    ("Windows 実行ファイル (PE)", b"MZ", _pe_ok, "CRITICAL"),
    ("Linux 実行ファイル (ELF)", b"\x7fELF", _elf_ok, "CRITICAL"),
    ("macOS 実行ファイル (Mach-O 64)", b"\xcf\xfa\xed\xfe", _always, "CRITICAL"),
    ("macOS 実行ファイル (Mach-O 32)", b"\xce\xfa\xed\xfe", _always, "CRITICAL"),
    ("macOS Universal Binary", b"\xca\xfe\xba\xbe", _always, "CRITICAL"),
    ("ZIP 圧縮", b"PK\x03\x04", _always, "CRITICAL"),
    ("gzip 圧縮", b"\x1f\x8b\x08", _always, "CRITICAL"),
    ("7z 圧縮", b"7z\xbc\xaf\x27\x1c", _always, "CRITICAL"),
    ("xz 圧縮", b"\xfd7zXZ\x00", _always, "CRITICAL"),
    ("zstd 圧縮", b"\x28\xb5\x2f\xfd", _always, "CRITICAL"),
    ("CAB 圧縮", b"MSCF\x00\x00\x00\x00", _always, "CRITICAL"),
    ("RAR 圧縮", b"Rar!\x1a\x07", _always, "CRITICAL"),
    ("シェルスクリプト", b"#!/", _always, "CRITICAL"),
    ("PowerShell 文字列", b"powershell", _always, "CRITICAL"),
    ("別の GGUF", b"GGUF", _always, "WARN"),
]


def _entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in counts if c)


def scan_region(src: Source, start: int, length: int, max_bytes: int | None = None) -> dict:
    """[start, start+length) を全体走査し、シグネチャ・先頭非ゼロ位置・エントロピーを返す。"""
    limit = length if max_bytes is None else min(length, max_bytes)
    found: list[tuple[str, int, str]] = []
    first_nonzero: int | None = None
    sample = b""
    sha = hashlib.sha256()
    overlap = 16
    pos = 0
    prev_tail = b""
    while pos < limit:
        n = min(SCAN_CHUNK, limit - pos)
        chunk = src.read(start + pos, n)
        if not chunk:
            break
        sha.update(chunk)
        buf = prev_tail + chunk
        base = pos - len(prev_tail)
        if first_nonzero is None:
            stripped = chunk.lstrip(b"\x00")
            if stripped:
                first_nonzero = pos + (len(chunk) - len(stripped))
                sample = stripped[:65536]
        low = buf.lower()
        for name, sig, ok, sev in SIGNATURES:
            hay = low if sig == b"powershell" else buf
            i = hay.find(sig)
            while i != -1:
                abs_off = base + i
                if i + len(sig) > len(prev_tail) and ok(buf, i):  # 重複検出を避ける
                    if not any(f[0] == name for f in found):
                        found.append((name, abs_off, sev))
                    break
                i = hay.find(sig, i + 1)
        prev_tail = chunk[-overlap:]
        pos += len(chunk)
    return {
        "scanned": pos,
        "truncated": pos < length,
        "signatures": found,
        "first_nonzero": first_nonzero,
        "entropy_sample": round(_entropy(sample), 2) if sample else 0.0,
        "sha256": sha.hexdigest() if pos == length else None,
    }


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024  # type: ignore[assignment]
    return str(n)


def template_findings(templates: dict[str, str], target: str,
                      show_template: bool = False) -> list[Finding]:
    out: list[Finding] = []
    if not templates:
        out.append(Finding("INFO", "gguf.template.none", "チャットテンプレートが埋め込まれていません",
                           "実行側（llama.cpp/Ollama 等）の既定テンプレートが使われます。", target=target))
        return out
    for key, tpl in templates.items():
        digest = hashlib.sha256(tpl.encode()).hexdigest()[:16]
        hits = scan_text(tpl, COMMAND_PATTERNS)
        by_sev: dict[str, list] = {}
        for h in hits:
            by_sev.setdefault(h.severity, []).append(h)
        if "CRITICAL" in by_sev:
            out.append(Finding("CRITICAL", "gguf.template.danger",
                               f"テンプレート {key} に危険なコマンド/指示があります",
                               f"長さ {len(tpl)} 文字, sha256 {digest}…",
                               [f"L{h.line} {h.desc}: {h.snippet}" for h in by_sev["CRITICAL"]],
                               target))
        if "WARN" in by_sev:
            out.append(Finding("WARN", "gguf.template.suspicious",
                               f"テンプレート {key} に要確認の記述があります",
                               "正規のテンプレートでも出ることがあります。前後を読んで判断してください。",
                               [f"L{h.line} {h.desc}: {h.snippet}" for h in by_sev["WARN"]],
                               target))
        if "INFO" in by_sev:
            out.append(Finding("INFO", "gguf.template.url", f"テンプレート {key} に URL があります",
                               evidence=[h.snippet for h in by_sev["INFO"]], target=target))
        if not hits:
            out.append(Finding("OK", "gguf.template.clean",
                               f"テンプレート {key}: 危険パターンなし",
                               f"長さ {len(tpl)} 文字, sha256 {digest}…", target=target))
        if show_template:
            out.append(Finding("INFO", "gguf.template.full", f"テンプレート全文: {key}",
                               tpl, target=target))
    return out


def metadata_findings(info: GGUFInfo, target: str) -> list[Finding]:
    """テンプレート以外の文字列メタデータにコマンド等が紛れていないか。"""
    out: list[Finding] = []
    for k, v in info.metadata.items():
        if not isinstance(v, str) or k.startswith("tokenizer.chat_template"):
            continue
        hits = [h for h in scan_text(v, COMMAND_PATTERNS, conditional=False)
                if h.severity in ("CRITICAL", "WARN") and h.pattern_id not in ("exe.any",)]
        if hits:
            sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in hits) else "WARN"
            out.append(Finding(sev, "gguf.metadata.suspicious",
                               f"メタデータ {k} に要確認の記述があります",
                               evidence=[f"{h.desc}: {h.snippet}" for h in hits], target=target))
    return out


def structure_findings(info: GGUFInfo, src: Source, target: str,
                       tail_scan_limit: int | None = None) -> list[Finding]:
    out: list[Finding] = []
    if info.unknown_types:
        out.append(Finding("WARN", "gguf.unknown_type",
                           "未知のテンソル型があるため末尾データを計算できません",
                           "ツールの型表が古い可能性があります。gguf-dump でも確認してください。",
                           info.unknown_types[:10], target))
        return out

    for t in info.tensors:
        if t.offset % info.alignment:
            out.append(Finding("WARN", "gguf.misaligned",
                               f"テンソル {t.name} のオフセットがアラインメント境界にありません",
                               target=target))
            break
    ov = info.overlaps()
    if ov:
        out.append(Finding("WARN", "gguf.overlap", "テンソル領域が重なっています", evidence=ov[:10],
                           target=target))

    for g_off, g_len in info.gaps():
        res = scan_region(src, g_off, g_len, tail_scan_limit)
        sev = "CRITICAL" if res["signatures"] else "WARN"
        out.append(Finding(sev, "gguf.gap",
                           f"テンソルの間に {_fmt_size(g_len)} の未使用領域があります (offset {g_off})",
                           "正規の変換ツールはアラインメント以上の隙間を作りません。",
                           [f"{n} @ +{o}" for n, o, _ in res["signatures"]], target))

    data_end = info.data_end
    assert data_end is not None
    trailing = info.file_size - data_end
    if trailing < 0:
        out.append(Finding("WARN", "gguf.truncated",
                           f"ファイルがテンソル定義より {_fmt_size(-trailing)} 短いです",
                           "ダウンロード途中か、ヘッダーが改ざんされている可能性があります。", target=target))
        return out
    if trailing == 0:
        out.append(Finding("OK", "gguf.trailing.none", "末尾の余分なデータなし",
                           f"テンソル終端 = ファイルサイズ = {info.file_size:,} bytes", target=target))
        return out

    res = scan_region(src, data_end, trailing, tail_scan_limit)
    ev = [f"範囲: {data_end:,} 〜 {info.file_size:,} ({trailing:,} bytes)"]
    if res["first_nonzero"] is not None and res["first_nonzero"] > 0:
        ev.append(f"先頭 {res['first_nonzero']:,} bytes はゼロ埋め（末尾だけを見る検査を回避する詰め物の可能性）")
    for name, off, _ in res["signatures"]:
        ev.append(f"{name} を検出 @ 末尾領域 +{off:,} (ファイル offset {data_end + off:,})")
    if res["entropy_sample"]:
        ev.append(f"エントロピー {res['entropy_sample']} bits/byte（7.9 以上は圧縮/暗号化データの可能性）")
    if res["truncated"]:
        ev.append(f"走査は先頭 {_fmt_size(res['scanned'])} まで（--tail-limit で拡大可）")
    if res["sha256"]:
        ev.append(f"末尾領域 sha256: {res['sha256']}")

    if res["signatures"] and any(s[2] == "CRITICAL" for s in res["signatures"]):
        out.append(Finding("CRITICAL", "gguf.trailing.payload",
                           f"テンソルの後ろに {_fmt_size(trailing)} の余分なデータ（実行ファイル/圧縮データ）があります",
                           "記事の Mir2k 系と同じ手口です。このファイルは使わず削除を検討してください。",
                           ev, target))
    elif res["first_nonzero"] is None:
        sev = "WARN" if trailing > 4096 else "INFO"
        out.append(Finding(sev, "gguf.trailing.zeros",
                           f"テンソルの後ろに {_fmt_size(trailing)} のゼロ埋めがあります", evidence=ev,
                           target=target))
    else:
        out.append(Finding("CRITICAL" if trailing > 64 * 1024 else "WARN", "gguf.trailing.unknown",
                           f"テンソルの後ろに {_fmt_size(trailing)} の正体不明なデータがあります",
                           "正規の GGUF はテンソル終端でファイルが終わります。", ev, target))
    return out


def check_source(src: Source, target: str, show_template: bool = False,
                 tail_scan_limit: int | None = None) -> tuple[list[Finding], GGUFInfo | None]:
    try:
        info = parse(src)
    except GGUFParseError as e:
        return [Finding("WARN", "gguf.parse_error", "GGUF として解析できません", str(e), target=target)], None
    out: list[Finding] = [Finding(
        "INFO", "gguf.summary", "概要",
        f"GGUF v{info.version} / tensors {info.n_tensors} / kv {info.n_kv} / "
        f"arch {info.metadata.get('general.architecture', '?')} / "
        f"name {info.metadata.get('general.name', '?')} / size {_fmt_size(info.file_size)}",
        target=target)]
    out += template_findings(info.chat_templates, target, show_template)
    out += metadata_findings(info, target)
    out += structure_findings(info, src, target, tail_scan_limit)
    return out, info


def check_file(path: str, show_template: bool = False,
               tail_scan_limit: int | None = None) -> tuple[list[Finding], GGUFInfo | None]:
    from .ggufparse import FileSource
    target = os.path.abspath(path)
    try:
        with FileSource(path) as src:
            return check_source(src, target, show_template, tail_scan_limit)
    except OSError as e:
        return [Finding("WARN", "gguf.io_error", "ファイルを読めません", str(e), target=target)], None
