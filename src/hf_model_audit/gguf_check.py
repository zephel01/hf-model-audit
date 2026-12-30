"""GGUF ファイル（ローカル/リモート）の検査。"""
from __future__ import annotations

import hashlib
import math
import os
import re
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
            out.append(Finding("INFO", "gguf.template.url", f"テンプレート {key} の参考情報（URL など）",
                               evidence=[f"{h.desc}: {h.snippet}" for h in by_sev["INFO"]], target=target))
        if not hits:
            out.append(Finding("OK", "gguf.template.clean",
                               f"テンプレート {key}: 危険パターンなし",
                               f"長さ {len(tpl)} 文字, sha256 {digest}…", target=target))
        if show_template:
            out.append(Finding("INFO", "gguf.template.full", f"テンプレート全文: {key}",
                               tpl, target=target))
    return out


# 重みが公式に公開されていないモデルの名前（2026-12: 「流出した Gemini」をうたうトレントが出回った）
_CLOSED_MODEL = re.compile(
    r"(?<![a-z])(gemini|claude|gpt[-_ ]?4(\.\d|o|-turbo)?|gpt[-_ ]?5(\.\d)?)(?![a-z])", re.I)
_LEAK_WORD = re.compile(r"(?<![a-z])(leak(ed)?|stolen|exfil)(?![a-z])|流出|リーク", re.I)
_SAFE_OPEN = re.compile(r"gemma|gpt[-_ ]?oss|gpt[-_ ]?2|gpt[-_ ]?j|gpt[-_ ]?neo|openai-gpt", re.I)
# 公開モデルを土台にした蒸留・ファインチューン（例: Qwen3-8B-Claude-Opus-Distill）は対象外
_OPEN_BASE = re.compile(
    r"qwen|llama|mistral|mixtral|gemma|deepseek|glm|phi-?\d|granite|hermes|olmo|smollm|falcon|yi-|internlm|minimax|kimi|distill",
    re.I)


def closed_model_findings(names: list[str], target: str) -> list[Finding]:
    """公式の重みがないモデル名・流出をうたう名前を WARN にする（悪性の証拠ではない）。"""
    ev = []
    for n in names:
        if not n:
            continue
        m = _CLOSED_MODEL.search(n)
        if m and not _SAFE_OPEN.search(n) and not _OPEN_BASE.search(n):
            ev.append(f"{n}  [公式の重みが公開されていないモデル名: {m.group(0)}]")
        elif _LEAK_WORD.search(n):
            ev.append(f"{n}  [流出・盗用をうたう名前]")
    if not ev:
        return []
    return [Finding("WARN", "gguf.claims_closed_model",
                    "公式に重みが公開されていないモデル、または流出品を名乗っています",
                    "本物かどうか確かめる方法がなく、配布元も追えません。中身の検査が OK でも、"
                    "重みに学習で埋め込まれた仕掛けは静的検査では分かりません。使う理由がなければ避けてください。",
                    ev, target)]


def duplicate_findings(info: GGUFInfo, target: str) -> list[Finding]:
    out: list[Finding] = []
    for k, vals in info.duplicates.items():
        sensitive = k.startswith(("tokenizer.", "general.architecture")) or k.endswith(".chat_template")
        differ = len({repr(v) for v in vals}) > 1
        sev = "CRITICAL" if sensitive and differ else "WARN"
        out.append(Finding(sev, "gguf.duplicate_key",
                           f"メタデータキー {k} が {len(vals)} 回出てきます",
                           "正規の変換ツールは同じキーを2回書きません。読み込むソフトによって最初の値・最後の値のどちらを使うかが"
                           "分かれるため、検査をすり抜ける細工に使えます。"
                           + ("値も異なります。" if differ else ""),
                           [f"{i}番目: {repr(v)[:160]}" for i, v in enumerate(vals, 1)], target))
    return out


def split_findings(info: GGUFInfo, target: str) -> list[Finding]:
    """分割 GGUF の2つ目以降にテンプレートがあれば WARN（通常は1つ目だけに入る）。"""
    no = info.metadata.get("split.no")
    if isinstance(no, int) and no > 0 and info.chat_templates:
        return [Finding("WARN", "gguf.split_template",
                        f"分割ファイルの {no + 1} 番目にチャットテンプレートがあります",
                        "llama.cpp の分割ツールはテンプレートを1つ目にだけ書きます。後から足された可能性があります。",
                        list(info.chat_templates), target)]
    return []


_SPLIT_NAME = re.compile(r"^(?P<base>.+)-(?P<no>\d{5})-of-(?P<count>\d{5})\.gguf$", re.I)


def split_set_findings(paths: list[str]) -> list[Finding]:
    """フォルダ内の分割 GGUF の欠け・ずれ（大量の分割ファイルを配るトレント向け）。"""
    groups: dict[tuple[str, int], set[int]] = {}
    for p in paths:
        m = _SPLIT_NAME.match(os.path.basename(p))
        if m:
            key = (os.path.join(os.path.dirname(p), m.group("base")), int(m.group("count")))
            groups.setdefault(key, set()).add(int(m.group("no")))
    out: list[Finding] = []
    bases: dict[str, list[int]] = {}
    for (base, count), nos in sorted(groups.items()):
        bases.setdefault(base, []).append(count)
        missing = sorted(set(range(1, count + 1)) - nos)
        extra = sorted(n for n in nos if n < 1 or n > count)
        if missing or extra:
            out.append(Finding("WARN", "gguf.split_incomplete",
                               f"分割 GGUF がそろっていません: {os.path.basename(base)}（{count} 分割）",
                               "ダウンロード途中か、配布物の一部が差し替え・追加されている可能性があります。",
                               ([f"欠け: {missing[:20]}"] if missing else []) + ([f"範囲外: {extra[:20]}"] if extra else []),
                               base))
    for base, counts in bases.items():
        if len(counts) > 1:
            out.append(Finding("WARN", "gguf.split_incomplete",
                               f"同じモデルに分割数の違うファイルが混ざっています: {os.path.basename(base)}",
                               "分割し直した版が混在しています。どちらが正しい配布物か確認してください。",
                               [f"{c} 分割" for c in sorted(counts)], base))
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
    out += duplicate_findings(info, target)
    out += split_findings(info, target)
    names = [str(info.metadata.get(k, "")) for k in ("general.name", "general.basename", "general.finetune")]
    out += closed_model_findings(names + [os.path.basename(target)], target)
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
