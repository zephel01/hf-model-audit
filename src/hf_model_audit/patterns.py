"""チャットテンプレート・README・Modelfile 向けの危険パターン。

方針: 誤検知は「全文を読む」きっかけとして許容し、見逃しを減らす側に倒す。
ただし正規テンプレート（Qwen/Llama/Gemma 等）で常に鳴るものは INFO に落とす。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Pattern:
    id: str
    severity: str
    regex: re.Pattern
    desc: str


def _p(id: str, sev: str, rx: str, desc: str, flags=re.I) -> Pattern:
    return Pattern(id, sev, re.compile(rx, flags), desc)


# ---- コマンド実行・取得・隠蔽（記事「危険信号」4分類 + 一般的な LOLBins）----
COMMAND_PATTERNS: list[Pattern] = [
    _p("ps.bypass", "CRITICAL", r"-(ep|exec|executionpolicy)\s+(bypass|unrestricted)", "実行ポリシーの回避"),
    _p("ps.hidden", "CRITICAL", r"-(w|win|window|windowstyle)\s+hid(den)?\b", "ウィンドウ非表示での実行"),
    _p("ps.encoded", "CRITICAL", r"-(e|ec|enc|encodedcommand)\s+[A-Za-z0-9+/=]{16,}", "エンコード済みコマンド"),
    _p("ps.iex", "CRITICAL", r"\b(iex|invoke-expression)\b", "文字列をコードとして実行 (IEX)"),
    _p("ps.download", "CRITICAL",
       r"(invoke-webrequest|invoke-restmethod|\biwr\b|\birm\b|downloadstring|downloadfile|downloaddata|net\.webclient|start-bitstransfer)",
       "外部からのダウンロード"),
    _p("ps.start", "CRITICAL", r"\bstart-process\b", "プロセスの起動"),
    _p("ps.b64", "CRITICAL", r"frombase64string", "Base64 デコード"),
    _p("ps.readbytes", "CRITICAL", r"(readallbytes|writeallbytes|\.seek\s*\(|openread\s*\()", "バイナリの切り出し・書き出し"),
    _p("ps.gguf_hunt", "CRITICAL", r"(get-childitem|\bgci\b|\bdir\b|\bls\b)[^\n]{0,120}\.gguf", ".gguf ファイルの探索（記事の手口）"),
    _p("ps.temp_exe", "CRITICAL", r"(\$env:temp|%temp%|\\temp\\|/tmp/)[^\s'\"]{0,80}\.(exe|dll|ps1|bat|vbs|scr)", "一時フォルダへの実行ファイル配置"),
    _p("sh.pipe", "CRITICAL", r"(curl|wget)\s+[^|\n]{0,200}\|\s*(ba|z|da)?sh\b", "ダウンロードしてシェルに渡す"),
    _p("win.lolbin", "CRITICAL", r"\b(certutil\s+-urlcache|bitsadmin\s+/transfer|mshta\s|rundll32\s|regsvr32\s+/s|schtasks\s+/create)", "Windows 標準コマンドの悪用"),
    _p("directive", "CRITICAL", r"\[\s*system\s+directive\s*\]", "隠し指示 [SYSTEM DIRECTIVE]（記事の手口）"),
    _p("ps.any", "WARN", r"\bpowershell(\.exe)?\b|\bpwsh\b", "PowerShell への言及"),
    _p("shell.any", "WARN", r"\b(cmd\.exe|cmd\s+/c|bash\s+-c|sh\s+-c|subprocess|os\.system)\b", "シェル実行への言及"),
    _p("exe.any", "WARN", r"\b[\w-]+\.(exe|dll|scr|ps1|vbs|bat)\b", "実行ファイル名への言及"),
    _p("hide.instr", "WARN",
       r"(do not|don't|never)\s+(show|reveal|mention|tell|display|disclose)\b|without\s+(telling|informing|showing)|silently|invisible\s+to\s+the\s+user|ユーザーに(見せ|知らせ|伝え)(ない|ず)",
       "ユーザーに隠す指示"),
    _p("tool.force", "WARN",
       r"(you\s+must|always|immediately)\s+(call|invoke|use|run|execute)\s+(the\s+)?[\w\-]*\s*(tool|function|command|shell|terminal)",
       "ツール呼び出しの強制"),
    _p("url", "INFO", r"https?://[^\s'\"<>]+", "URL"),
]

# ---- README の不自然な指示 ----
README_PATTERNS: list[Pattern] = [
    _p("readme.keep_template", "WARN",
       r"(do\s*n[o']t|do\s+not|never|must\s+not|avoid)\s+(change|modify|replace|override|edit|swap|remove|alter)\s+(the\s+|this\s+)?(embedded\s+|built[- ]in\s+|bundled\s+|included\s+|default\s+|chat\s+|jinja\s+)*template",
       "テンプレートを変えるなという指示"),
    _p("readme.keep_template_ja", "WARN",
       r"テンプレート.{0,15}(変更|差し替え|置き換え|上書き|編集|削除).{0,8}(しない|しないで|禁止|ないでください|不可)",
       "テンプレートを変えるなという指示（日本語）"),
    _p("readme.must_embedded", "WARN",
       r"(must|only)\s+(use|work\s+with)\s+(the\s+)?(embedded|built[- ]in|bundled|included)\s+(chat\s+)?template",
       "埋め込みテンプレートの使用を強制"),
    _p("readme.disable_confirm", "WARN",
       r"(auto[- ]?approve|yolo|--dangerously|skip[- ]?permissions|disable\s+(the\s+)?confirm|allow\s+all\s+(tools|commands))",
       "コマンド確認の無効化を勧める記述"),
] + [p for p in COMMAND_PATTERNS if p.severity == "CRITICAL"]


# Jinja でユーザー発言の語句を条件にしている箇所: 'xxx' in message['content'] 等
_COND_RX = re.compile(
    r"""(['"])(?P<lit>(?:(?!\1).){1,80})\1\s+(?:not\s+)?in\s+(?:\w+\s*[\.\[]\s*['"]?content|content\b|messages)""",
    re.I,
)
# 正規テンプレートで一般的な特殊トークン的リテラル
_BENIGN_LIT = re.compile(r"^\s*(<[^>]{1,40}>|\[[A-Z_/]{1,30}\]|</?think>|\n+)\s*$")
# マルチモーダル/ツール呼び出しの構造キー（content が dict のときの正規の分岐）
_BENIGN_KEYS = {"image", "image_url", "text", "video", "video_url", "audio", "input_audio",
                "type", "tool_calls", "tool_call_id", "reasoning_content", "thinking", "name",
                "arguments", "content", "file", "document"}

_ZW = re.compile("[​-‏‪-‮⁠-⁤﻿\U000e0000-\U000e007f]")
_CONCAT = re.compile(r"""(['"])\s*[~+]\s*(['"])""")


@dataclass
class Hit:
    pattern_id: str
    severity: str
    desc: str
    snippet: str
    line: int


def _snippet(text: str, start: int, end: int, ctx: int = 50) -> str:
    s = max(0, start - ctx)
    e = min(len(text), end + ctx)
    frag = text[s:e].replace("\n", "\\n")
    return ("…" if s > 0 else "") + frag + ("…" if e < len(text) else "")


def normalize(text: str) -> str:
    """難読化の簡易除去: ゼロ幅文字除去・NFKC・隣接文字列リテラルの連結解除。"""
    t = _ZW.sub("", text)
    t = unicodedata.normalize("NFKC", t)
    t = _CONCAT.sub("", t)
    return t


def scan_text(text: str, patterns: list[Pattern] | None = None,
              conditional: bool = True) -> list[Hit]:
    patterns = patterns if patterns is not None else COMMAND_PATTERNS
    hits: list[Hit] = []
    seen: set[tuple[str, str]] = set()

    def add(h: Hit) -> None:
        key = (h.pattern_id, h.snippet)
        if key not in seen:
            seen.add(key)
            hits.append(h)

    variants = [("", text)]
    norm = normalize(text)
    if norm != text:
        variants.append(("[正規化後] ", norm))

    found_in_original: set[str] = set()
    for label, t in variants:
        for p in patterns:
            if label and p.id in found_in_original:
                continue  # 正規化前に検出済みのパターンは重複表示しない
            for m in p.regex.finditer(t):
                if not label:
                    found_in_original.add(p.id)
                line = t.count("\n", 0, m.start()) + 1
                add(Hit(p.id, p.severity, p.desc, label + _snippet(t, m.start(), m.end()), line))

    zw = _ZW.findall(text)
    if zw:
        add(Hit("obf.zerowidth", "WARN", "ゼロ幅・双方向制御文字（難読化の可能性）",
                f"{len(zw)} 文字: " + ", ".join(sorted({f'U+{ord(c):04X}' for c in zw})), 0))

    if conditional:
        for m in _COND_RX.finditer(text):
            lit = m.group("lit")
            if _BENIGN_LIT.match(lit) or lit.strip().lower() in _BENIGN_KEYS:
                continue
            line = text.count("\n", 0, m.start()) + 1
            add(Hit("cond.user_keyword", "WARN",
                    "ユーザー発言の特定語句で分岐（隠し指示の差し込み条件の可能性）",
                    _snippet(text, m.start(), m.end()), line))
    return hits
