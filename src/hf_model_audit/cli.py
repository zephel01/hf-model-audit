"""コマンドライン入口。"""
from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .report import EXIT_ERROR, Report, render_json, render_text

_SIZE_UNITS = {"k": 1 << 10, "m": 1 << 20, "g": 1 << 30}


def _size(s: str) -> int:
    s = s.strip().lower().rstrip("b")
    if s and s[-1] in _SIZE_UNITS:
        return int(float(s[:-1]) * _SIZE_UNITS[s[-1]])
    return int(s)


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--json", action="store_true", help="JSON で出力")
    p.add_argument("-v", "--verbose", action="store_true", help="INFO も全て表示")
    p.add_argument("--no-color", action="store_true", help="色を付けない")
    p.add_argument("--ioc", action="append", metavar="FILE", help="追加の IOC JSON（複数可）")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="hf-model-audit",
        description="Hugging Face / GGUF モデルの入手前・入手後・端末側チェック（読み取り専用）",
        epilog="終了コード: 0=OK, 1=WARN, 2=CRITICAL, 3=エラー",
    )
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("repo", help="入手前: HF リポジトリを検査（GGUF はヘッダーだけ取得）")
    r.add_argument("repo", help="owner/name または https://huggingface.co/owner/name")
    r.add_argument("--revision", default="main")
    r.add_argument("--max-gguf", type=int, default=6, help="ヘッダー検査する GGUF 数（0=全件, 既定 6）")
    r.add_argument("--tail-limit", type=_size, default=64 << 20,
                   help="リモートで走査する末尾データ量の上限（既定 64M）")
    r.add_argument("--no-base", action="store_true", help="元モデルとのテンプレート比較をしない")
    r.add_argument("--show-template", action="store_true", help="テンプレート全文と差分を表示")
    r.add_argument("--trusted", action="append", metavar="FILE", help="追加の許可リスト JSON")
    _common(r)

    g = sub.add_parser("gguf", help="入手後: ローカル GGUF を検査")
    g.add_argument("files", nargs="+")
    g.add_argument("--show-template", action="store_true", help="テンプレート全文を表示")
    g.add_argument("--tail-limit", type=_size, default=None, help="末尾データ走査の上限（既定: 全体）")
    _common(g)

    s = sub.add_parser("scan-dir", help="フォルダ内の GGUF をまとめて検査")
    s.add_argument("dirs", nargs="+")
    s.add_argument("--tail-limit", type=_size, default=None)
    _common(s)

    lo = sub.add_parser("local", help="入手後: ダウンロード済みのモデルフォルダを丸ごと検査（HF 以外の入手元も可）")
    lo.add_argument("folders", nargs="+", help="モデルフォルダ（HF キャッシュの snapshots/<rev> も可）")
    lo.add_argument("--show-template", action="store_true", help="テンプレート全文を表示")
    lo.add_argument("--tail-limit", type=_size, default=None, help="GGUF / safetensors の末尾データ走査の上限")
    _common(lo)

    t = sub.add_parser("template-diff", help="テンプレートを元モデルと比較")
    t.add_argument("target", help="GGUF ファイル / .jinja / HF リポジトリ")
    t.add_argument("--base", required=True, help="比較元: HF リポジトリ（例 Qwen/Qwen3-1.7B）またはファイル")
    _common(t)

    h = sub.add_parser("host", help="端末側: 手元のモデルと既知の痕跡を確認（読み取りのみ）")
    h.add_argument("--root", action="append", help="探索するフォルダ（既定: ホーム + 既知のモデル置き場）")
    h.add_argument("--no-walk", action="store_true", help="ホーム全体を歩かず既知のモデル置き場だけ見る")
    h.add_argument("--deep", action="store_true", help="見つけた GGUF すべてを gguf 検査する")
    h.add_argument("--tail-limit", type=_size, default=512 << 20)
    h.add_argument("--history", action="store_true",
                   help="シェル履歴（zsh / bash / fish / PowerShell）も検査する。該当行だけを表示")
    _common(h)
    return ap


def _normalize_repo(s: str) -> str:
    s = s.strip()
    for pre in ("https://huggingface.co/", "http://huggingface.co/", "hf.co/", "huggingface.co/"):
        if s.startswith(pre):
            s = s[len(pre):]
    parts = [p for p in s.split("/") if p]
    if len(parts) < 2:
        raise SystemExit(f"リポジトリ名は owner/name 形式で指定してください: {s}")
    return "/".join(parts[:2])


def _progress(args):
    if args.json or not sys.stderr.isatty():
        return None
    return lambda msg: print(f"  … {msg}", file=sys.stderr, flush=True)


def _emit(reports: list[Report], args) -> int:
    if args.json:
        render_json(reports if len(reports) > 1 else reports[0])
    else:
        for r in reports:
            render_text(r, color=False if args.no_color else None, verbose=args.verbose)
            if len(reports) > 1:
                print()
    return max(r.exit_code() for r in reports) if reports else 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "repo":
            from .repo_check import check_repo
            rep = check_repo(_normalize_repo(args.repo), revision=args.revision,
                             max_gguf=args.max_gguf, tail_limit=args.tail_limit,
                             compare_base=not args.no_base, show_template=args.show_template,
                             ioc_extra=args.ioc, trusted_extra=args.trusted,
                             progress=_progress(args))
            if args.show_template:
                args.verbose = True
            return _emit([rep], args)

        if args.cmd in ("gguf", "scan-dir"):
            from .config import load_ioc
            from .gguf_check import check_file
            if args.cmd == "gguf":
                files = args.files
            else:
                from .host_check import find_gguf
                from pathlib import Path
                files = [str(p) for p in find_gguf([Path(d) for d in args.dirs])]
                if not files:
                    print("GGUF ファイルが見つかりません", file=sys.stderr)
                    return 0
            hints = [h.lower() for h in load_ioc(args.ioc).get("filename_hints", [])]
            reports = []
            for f in files:
                rep = Report("gguf", os.path.abspath(f))
                findings, _ = check_file(f, show_template=getattr(args, "show_template", False),
                                         tail_scan_limit=args.tail_limit)
                rep.extend(findings)
                if any(h in os.path.basename(f).lower() for h in hints):
                    rep.add("CRITICAL", "gguf.ioc_name", "既知の悪性モデルと同名です")
                reports.append(rep)
            if args.cmd == "scan-dir":
                from .gguf_check import split_set_findings
                sf = split_set_findings(files)
                if sf:
                    srep = Report("scan-dir", ", ".join(args.dirs))
                    srep.extend(sf)
                    reports.append(srep)
            if getattr(args, "show_template", False):
                args.verbose = True
            return _emit(reports, args)

        if args.cmd == "local":
            from .local_check import check_local
            reports = [check_local(f, show_template=args.show_template, tail_limit=args.tail_limit,
                                   ioc_extra=args.ioc) for f in args.folders]
            if args.show_template:
                args.verbose = True
            return _emit(reports, args)

        if args.cmd == "template-diff":
            from .hfapi import HFClient
            from .template_diff import compare, resolve_template
            client = HFClient()
            tgt, tl = resolve_template(args.target, client)
            base, bl = resolve_template(args.base, client)
            rep = Report("template-diff", f"{tl} vs {bl}")
            if not tgt or not base:
                rep.add("WARN", "template.missing", "テンプレートを取得できません",
                        f"target: {'OK' if tgt else 'なし'} / base: {'OK' if base else 'なし'}")
            else:
                rep.extend(compare(tgt, base, tl, bl))
            args.verbose = True
            return _emit([rep], args)

        if args.cmd == "host":
            from .host_check import check_host
            rep = check_host(args.root, deep=args.deep, walk_home=not args.no_walk,
                             tail_limit=args.tail_limit, ioc_extra=args.ioc,
                             history=args.history)
            return _emit([rep], args)
    except KeyboardInterrupt:
        return EXIT_ERROR
    except BrokenPipeError:  # `| head` などで出力先が閉じられた
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass
        return EXIT_ERROR
    except Exception as e:  # noqa: BLE001
        from .hfapi import HFError
        if isinstance(e, HFError):
            print(f"エラー: {e}", file=sys.stderr)
            return EXIT_ERROR
        raise
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
