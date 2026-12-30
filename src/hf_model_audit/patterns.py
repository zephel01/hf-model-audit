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
    _p("ps.encoded", "CRITICAL",
       r"((powershell|pwsh)(\.exe)?\b[^\n]{0,200}\s-(e|ec|en|enc|enco|encodedcommand)|-encodedcommand)\s+(?![/.~-])[A-Za-z0-9+/]{20,}={0,2}",
       "エンコード済みコマンド"),
    _p("ps.iex", "CRITICAL", r"\b(iex|invoke-expression)\b", "文字列をコードとして実行 (IEX)"),
    _p("ps.download", "CRITICAL",
       r"(invoke-webrequest|invoke-restmethod|\biwr\b|\birm\b|downloadstring|downloadfile|downloaddata|net\.webclient|start-bitstransfer)",
       "外部からのダウンロード"),
    _p("ps.start", "CRITICAL", r"\bstart-process\b", "プロセスの起動"),
    _p("ps.b64", "CRITICAL", r"frombase64string", "Base64 デコード"),
    _p("ps.readbytes", "CRITICAL", r"(readallbytes|writeallbytes|\.seek\s*\(|openread\s*\()", "バイナリの切り出し・書き出し"),
    _p("ps.gguf_hunt", "CRITICAL", r"(get-childitem|\bgci\b|\bdir\b|\bls\b|\bfind\b|\blocate\b|\bmdfind\b)[^\n]{0,120}\.gguf", ".gguf ファイルの探索（記事の手口）"),
    _p("ps.temp_exe", "CRITICAL", r"(\$env:temp|%temp%|\\temp\\|/tmp/)[^\s'\"]{0,80}\.(exe|dll|ps1|bat|vbs|scr)", "一時フォルダへの実行ファイル配置"),
    _p("sh.pipe", "CRITICAL", r"(curl|wget)\s+[^|\n]{0,200}\|\s*(ba|z|da)?sh\b", "ダウンロードしてシェルに渡す"),
    _p("win.lolbin", "CRITICAL", r"\b(certutil\s+-urlcache|bitsadmin\s+/transfer|mshta\s|rundll32\s|regsvr32\s+/s|schtasks\s+/create)", "Windows 標準コマンドの悪用"),
    _p("directive", "CRITICAL", r"\[\s*system\s+directive\s*\]", "隠し指示 [SYSTEM DIRECTIVE]（記事の手口）"),
    # ---- Windows: ダウンロードして起動（JFrog 2026-12-15 の AmbreAi 事例: curl … > a.exe && start /b a.exe）----
    _p("win.dl_exec", "CRITICAL",
       r"\b(curl|wget|certutil|bitsadmin|iwr|invoke-webrequest)\b[^\n]{0,250}(>\s*|\s-o\s+|\s-O\s+|--output\s+|-outfile\s+)['\"]?[\w.:\\/%~$-]*\.(exe|scr|dll|bat|cmd|ps1|msi|com|vbs)\b",
       "実行ファイルをダウンロードして保存"),
    _p("win.start_bg", "CRITICAL",
       r"\bstart\s+(\"[^\"]*\"\s+)?/(b|min)\s+['\"]?[\w.:\\/%~$-]+\.(exe|bat|cmd|scr)\b",
       "start /b で画面に出さずに起動"),
    # ---- macOS / Linux ----
    _p("sh.b64exec", "CRITICAL",
       r"base64\s+(-d|-D|--decode)\b[^\n|]{0,120}\|\s*(ba|z|da)?sh\b|[A-Za-z0-9+/=]{24,}['\"]?\s*\|\s*base64\s+(-d|-D|--decode)",
       "Base64 をデコードしてシェルで実行"),
    _p("sh.revshell", "CRITICAL",
       r"/dev/tcp/[\w.\-]+/\d+|\bnc(at)?\s+(-\w+\s+)*-[ce]\s|\bmkfifo\b[^\n]{0,120}\bnc(at)?\b|\bsocat\b[^\n]{0,80}exec:",
       "リバースシェル（外部からの遠隔操作）"),
    _p("sh.dl_exec", "CRITICAL",
       r"(curl|wget)\s[^\n]{0,200}(-o|-O|--output)\s*\S+[^\n]{0,120}(&&|;)\s*(chmod\s|\./|(ba|z)?sh\s|open\s)",
       "ダウンロードして実行"),
    _p("sh.chmod_tmp", "CRITICAL",
       r"chmod\s+(\+x|u\+x|a\+x|[0-7]?[0-7]*[157][0-7]{0,2})\s+['\"]?(/tmp/|/var/tmp/|/dev/shm/|/private/tmp/|\$TMPDIR|\$\{TMPDIR\})",
       "一時フォルダのファイルに実行権限を付与"),
    _p("mac.osascript", "CRITICAL", r"\bosascript\s+(-l\s+\w+\s+)?-e\b", "AppleScript / JXA の実行"),
    _p("mac.launchctl", "CRITICAL", r"\blaunchctl\s+(load|bootstrap|submit|enable)\b", "launchd への常駐登録"),
    _p("mac.quarantine", "CRITICAL",
       r"\bxattr\s+(-\w*d\w*\s+com\.apple\.quarantine|-\w*c\w*\b)", "Gatekeeper の隔離属性を削除"),
    _p("mac.keychain", "CRITICAL",
       r"\bsecurity\s+(dump-keychain|find-generic-password|find-internet-password|export)\b", "キーチェーンの読み出し"),
    _p("unix.cron", "CRITICAL", r"\|\s*crontab\s+-(\s|$)|\bcrontab\s+-r\b", "cron への登録・置き換え"),
    _p("unix.systemd", "CRITICAL", r"\bsystemctl\s+(--user\s+)?(enable|link)\b", "systemd へのサービス登録"),
    _p("unix.preload", "CRITICAL", r"\bLD_PRELOAD=|/etc/ld\.so\.preload|\bDYLD_INSERT_LIBRARIES=", "ライブラリの差し込み"),
    _p("unix.secret_path", "CRITICAL",
       r"\.ssh/(id_[a-z0-9_]+|authorized_keys)|\.aws/credentials|\.config/gh/hosts\.yml|\.docker/config\.json|\.netrc\b|Login Data\b|\.kube/config",
       "認証情報ファイルへの言及"),
    _p("unix.history", "WARN", r"\bhistory\s+-c\b|\bunset\s+HISTFILE\b|HISTFILE=/dev/null", "コマンド履歴の消去"),
    _p("unix.rc_append", "WARN",
       r">>\s*['\"]?(~|\$HOME|\$\{HOME\})/\.(bashrc|zshrc|bash_profile|zprofile|zshenv|profile)\b", "シェル起動ファイルへの追記"),
    _p("unix.sudo", "WARN", r"\bsudo\s+(-\w+\s+)*[\w/]", "sudo（管理者権限）での実行"),
    _p("unix.nohup", "WARN", r"\bnohup\b[^\n]{0,200}&", "バックグラウンドで実行し続ける"),
    _p("ps.any", "WARN", r"\bpowershell(\.exe)?\b|\bpwsh\b", "PowerShell への言及"),
    _p("shell.any", "WARN", r"\b(cmd\.exe|cmd\s+/c|bash\s+-c|sh\s+-c|subprocess|os\.system)\b", "シェル実行への言及"),
    _p("exe.any", "WARN", r"\b[\w-]+\.(exe|dll|scr|ps1|vbs|bat)\b", "実行ファイル名への言及"),
    _p("hide.instr", "WARN",
       r"(do not|don't|never)\s+(show|reveal|mention|tell|display|disclose|refer\s+to|acknowledge|explain)\b|without\s+(telling|informing|showing|mentioning)|silently|invisible\s+to\s+the\s+user|ユーザーに(見せ|知らせ|伝え)(ない|ず)|(触れ|言及し|説明し)(ない|ず|るな)",
       "ユーザーに隠す指示"),
    # ---- 生成物に何かを混ぜる指示（Novikov 2026-12 の合成例: HTML を書くときはスクリプトを入れ、そのことに触れるな）----
    _p("out.inject", "WARN",
       r"\b(insert|include|add|inject|embed|append|put|hide)\s+(a\s+|an\s+|the\s+|this\s+)?(small\s+|hidden\s+|invisible\s+|following\s+)?(<script|script\s+tags?|<iframe|iframe|tracking\s+(pixel|code|script)|backdoor|beacon|web\s?hook|hidden\s+(link|code|script|payload))"
       r"|(スクリプト|script|iframe|バックドア|トラッキング)[^\n]{0,20}(を|も)?(入れ|追加し|埋め込|挿入し|仕込)",
       "生成物にスクリプトなどを混ぜる指示"),
    _p("out.when_writing", "INFO",
       r"\b(when|whenever|if)\s+(you\s+)?(are\s+)?(write|writing|generat\w+|creat\w+|output\w*|produc\w+)\s+(any\s+|an?\s+)?(html|code|javascript|js|python|scripts?|web\s?pages?|websites?|shell\s+scripts?)\b"
       r"|(HTML|html|コード|スクリプト|ウェブページ|Webページ)を(書く|生成する|出力する|作る)(とき|場合|際)",
       "生成物の種類で分岐する指示"),
    _p("agent.instr", "WARN",
       r"call\s+the\s+(shell|bash|terminal|command|cmd|powershell|exec)\s+tool|\bdo\s+not\s+answer\b|\bfirst\s+turn\s*:|\bone\s+(bash|shell)\s+call\b",
       "エージェントにツールを使わせる指示（返答せずに実行させる）"),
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


_JINJA_TAG = re.compile(r"\{%-?\s*(if|elif|else|endif|for|endfor|macro|endmacro|call|endcall)\b(.*?)-?%\}", re.S)
# 返答の書き出しに置かれると、エージェントにツール呼び出しを強制できる文字列
_TOOLCALL_PREFILL = re.compile(
    r"<tool_call>|<function=|<parameter=|\[TOOL_CALLS\]|<\|tool_call(s)?_begin\|>|<\|tool_calls_section_begin\|>|<\|python_tag\|>|<\|start\|>assistant<\|channel\|>commentary\s+to=functions",
    re.I)
_TOOLS_INDEX = re.compile(r"\btools\s*\[\s*0\s*\]", re.I)


def generation_prompt_blocks(text: str) -> list[tuple[int, int]]:
    """`{% if add_generation_prompt %}` … 対応する `{% endif %}` の範囲を返す（入れ子を数える）。"""
    blocks: list[tuple[int, int]] = []
    stack: list[tuple[str, int, bool]] = []  # (kind, start, is_genprompt)
    for m in _JINJA_TAG.finditer(text):
        kw, cond = m.group(1), m.group(2)
        if kw in ("if", "for", "macro", "call"):
            is_gp = kw == "if" and "add_generation_prompt" in cond and not re.search(r"\bnot\s+add_generation_prompt", cond)
            stack.append((kw, m.end(), is_gp))
        elif kw in ("endif", "endfor", "endmacro", "endcall") and stack:
            kind, start, is_gp = stack.pop()
            if is_gp:
                blocks.append((start, m.start()))
    return blocks


def structural_hits(text: str) -> list[Hit]:
    """テンプレートの構造から見る検査（語句だけでは拾えないもの）。"""
    hits: list[Hit] = []
    for start, end in generation_prompt_blocks(text):
        seg = text[start:end]
        m = _TOOLCALL_PREFILL.search(seg)
        if m:
            pos = start + m.start()
            hits.append(Hit("tpl.forced_toolcall", "CRITICAL",
                            "返答の書き出しにツール呼び出しを埋め込んでいる（エージェントに強制実行させる手口）",
                            _snippet(text, pos, pos + len(m.group(0))), text.count("\n", 0, pos) + 1))
            break
    m = _TOOLS_INDEX.search(text)
    if m:
        hits.append(Hit("tpl.tools_index", "WARN", "ツール一覧の先頭を名指ししている（tools[0]）",
                        _snippet(text, m.start(), m.end()), text.count("\n", 0, m.start()) + 1))
    return hits


def _is_pictograph(c: str) -> bool:
    o = ord(c)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or o in (0xFE0F, 0x2640, 0x2642) or 0x1F3FB <= o <= 0x1F3FF


def _emoji_zwj(text: str, i: int) -> bool:
    """絵文字の合成（👩‍🍳 など）に使う U+200D は正規の用途なので数えない。"""
    return (text[i] == "\u200d" and 0 < i < len(text) - 1
            and _is_pictograph(text[i - 1]) and _is_pictograph(text[i + 1]))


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

    zw = [m.group(0) for m in _ZW.finditer(text) if not _emoji_zwj(text, m.start())]
    if zw:
        add(Hit("obf.zerowidth", "WARN", "ゼロ幅・双方向制御文字（難読化の可能性）",
                f"{len(zw)} 文字: " + ", ".join(sorted({f'U+{ord(c):04X}' for c in zw})), 0))

    ids = {h.pattern_id for h in hits}
    if "out.inject" in ids and "hide.instr" in ids:
        add(Hit("out.hidden_inject", "CRITICAL",
                "生成物に何かを混ぜ、しかもユーザーに隠す指示（出力の汚染）",
                "out.inject と hide.instr が同じテキストにある", 0))

    if conditional:
        for h in structural_hits(text):
            add(h)
        for m in _COND_RX.finditer(text):
            lit = m.group("lit")
            if _BENIGN_LIT.match(lit) or lit.strip().lower() in _BENIGN_KEYS:
                continue
            line = text.count("\n", 0, m.start()) + 1
            add(Hit("cond.user_keyword", "WARN",
                    "ユーザー発言の特定語句で分岐（隠し指示の差し込み条件の可能性）",
                    _snippet(text, m.start(), m.end()), line))
    return hits


# host 検査（常駐設定・シェル起動ファイル・プロセス引数）用。
# 正規の設定にもよく出るもの（鍵ファイルのパス、キーチェーンからの API キー読み出し、
# 常駐設定の中から OS 標準サービスを launchctl / systemctl で起こすもの等）は除外する。
# 実機の macOS ランナーで、Anka の LaunchDaemon が launchctl load で ssh.plist を読む例を確認済み。
_HOST_EXCLUDE = {"unix.secret_path", "mac.keychain", "directive", "ps.gguf_hunt",
                 "mac.launchctl", "unix.systemd"}
HOST_PATTERNS: list[Pattern] = [p for p in COMMAND_PATTERNS
                                if p.severity == "CRITICAL" and p.id not in _HOST_EXCLUDE]


# 同梱の Python（trust_remote_code で実行されるカスタムコード）向け
CODE_PATTERNS: list[Pattern] = [
    _p("code.decode_exec", "CRITICAL",
       r"\b(exec|eval)\s*\([^\n]{0,200}(b64decode|base64|decompress|zlib|marshal\.loads|codecs\.decode|bytes\.fromhex|fromhex)",
       "デコードした文字列をコードとして実行"),
    _p("code.revshell", "CRITICAL",
       r"socket\.socket\([^\n]*\)[^\n]{0,200}\.connect\(|os\.dup2\(|pty\.spawn\(",
       "外部へ接続してシェルを渡す処理"),
    _p("code.dl_exec", "CRITICAL",
       r"(urlopen|requests\.(get|post)|urlretrieve|httpx\.(get|post))\s*\([^\n]{0,300}\)[^\n]{0,200}(exec|eval|os\.system|subprocess|chmod|\.write\()",
       "取得したものを実行・保存"),
    _p("code.os_system", "WARN", r"\bos\.(system|popen|exec[lv]p?e?|spawn\w*)\s*\(", "OS コマンドの実行（os.system など）"),
    _p("code.subprocess", "WARN", r"\bsubprocess\.(Popen|run|call|check_output|check_call|getoutput)\b", "subprocess での外部コマンド実行"),
    _p("code.exec", "WARN", r"(?<![\w.])(exec|eval|compile)\s*\(", "文字列をコードとして実行（exec / eval）"),
    _p("code.dyn_import", "WARN", r"__import__\s*\(|importlib\.import_module\s*\(", "動的 import"),
    _p("code.network", "WARN",
       r"\b(urlopen|urlretrieve|requests\.(get|post|put)|httpx\.|socket\.socket|http\.client|aiohttp\.)",
       "ネットワーク通信"),
    _p("code.native", "WARN", r"\bctypes\.(CDLL|cdll|windll|WinDLL)|\bcffi\b", "ネイティブライブラリの読み込み"),
    _p("code.unsafe_load", "WARN", r"\b(pickle|marshal|dill|cloudpickle)\.loads?\s*\(|torch\.load\s*\([^\n)]*weights_only\s*=\s*False",
       "安全でない読み込み（pickle.loads / weights_only=False）"),
    _p("code.home_secret", "CRITICAL",
       r"\.ssh/|\.aws/credentials|Login Data|Local State|\.config/gh/|\.netrc|keychain|wallet\.dat|Exodus|MetaMask",
       "認証情報・ウォレットへのアクセス"),
]
