"""入手前チェック: Hugging Face リポジトリを読み取り専用 API で調べる。

記事チェックリスト「入手前」1〜5 に対応:
  1. 配布元が公式か、実績ある量子化作者か
  2. 作者アカウントが新しすぎないか / 未発表名の空リポジトリを並べていないか
  3. ダウンロード数・いいねを判断材料にしない（表示のみ・スコア外）
  4. README の不自然な指示
  5. 公開後にテンプレートや GGUF だけを差し替えたコミット
さらに GGUF をダウンロードせず HTTP Range でヘッダーだけ取得し、
テンプレート検査と「テンソル終端 vs ファイルサイズ」の比較を行う。
"""
from __future__ import annotations

import hashlib
import posixpath
from datetime import datetime, timedelta, timezone

from .config import load_ioc, load_trusted, lower_set
from .gguf_check import check_source
from .hfapi import HFClient, HFError, HTTPRangeSource
from .patterns import COMMAND_PATTERNS, README_PATTERNS, scan_text
from .report import Report
from .template_diff import compare, template_from_hf

TEMPLATE_FILES = {"chat_template.jinja", "chat_template.json", "tokenizer_config.json",
                  "template", "modelfile", "params"}
EMPTY_REPO_FILES = {".gitattributes", "readme.md"}
NEW_ACCOUNT_DAYS = 30
REPLACE_GRACE = timedelta(hours=24)


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_template_file(path: str) -> bool:
    base = posixpath.basename(path).lower()
    return base in TEMPLATE_FILES or base.endswith(".jinja")


def check_repo(repo: str, client: HFClient | None = None, *, revision: str = "main",
               max_gguf: int = 6, tail_limit: int = 64 << 20, compare_base: bool = True,
               show_template: bool = False, ioc_extra=None, trusted_extra=None,
               now: datetime | None = None, progress=None) -> Report:
    client = client or HFClient()
    log = progress or (lambda msg: None)
    now = now or _now()
    rep = Report("repo", repo)
    ioc = load_ioc(ioc_extra)
    trusted = load_trusted(trusted_extra)
    author = repo.split("/")[0]

    # ---- IOC ----
    if repo.lower() in lower_set(ioc.get("hf_repos", [])):
        rep.add("CRITICAL", "repo.ioc", "既知の悪性リポジトリです",
                "公開されたセキュリティ報告（Malspark・Corgea・JFrog など）のマルウェア配布リポジトリと一致しました。")
    elif author.lower() in lower_set(ioc.get("hf_authors", [])):
        rep.add("CRITICAL", "repo.ioc_author", "既知の悪性作者のリポジトリです", f"作者: {author}")

    # ---- model info ----
    log("リポジトリ情報を取得中…")
    try:
        info = client.model_info(repo)
    except HFError as e:
        if e.status in (401, 403, 404, 410):
            rep.add("WARN", "repo.unavailable", "リポジトリ情報を取得できません",
                    f"{e} — 削除・無効化・非公開化された可能性があります。")
        else:
            rep.add("WARN", "repo.api_error", "API エラー", str(e))
        return rep
    if info.get("disabled"):
        rep.add("CRITICAL", "repo.disabled", "Hugging Face によって無効化されたリポジトリです",
                "規約違反やマルウェアで無効化されることがあります。使用しないでください。")

    created = _dt(info.get("createdAt"))
    rep.add("INFO", "repo.summary", "概要",
            f"作成 {info.get('createdAt', '?')} / 最終更新 {info.get('lastModified', '?')} / "
            f"base_model {((info.get('cardData') or {}).get('base_model'))}")

    from .gguf_check import closed_model_findings
    rep.extend(closed_model_findings([repo], repo))

    # ---- 1. 配布元 ----
    official = lower_set(trusted.get("official", []))
    quant = lower_set(trusted.get("quantizers", []))
    is_trusted = author.lower() in official or author.lower() in quant
    if author.lower() in official:
        rep.add("OK", "repo.author_trusted", f"公式の配布元です ({author})")
    elif author.lower() in quant:
        rep.add("OK", "repo.author_trusted", f"実績ある量子化作者です ({author})",
                "許可リストに載っていても、なりすましや乗っ取りの可能性はゼロではありません。")
    else:
        rep.add("WARN", "repo.author_unknown", f"許可リストにない作者です ({author})",
                "公式・実績ある量子化作者の配布物で代替できないか確認してください。")

    # ---- 2. 作者アカウント ----
    log(f"作者 {author} の履歴を確認中…")
    try:
        kind, ov = client.author_overview(author)
        models = client.author_models(author)
    except HFError as e:
        rep.add("WARN", "repo.author_api", "作者情報を取得できません", str(e))
        kind, ov, models = "unknown", None, []
    if ov is not None:
        n_models = ov.get("numModels", len(models))
        acc_created = _dt(ov.get("createdAt"))
        dates = [d for d in (_dt(m.get("createdAt")) for m in models) if d]
        oldest = min(dates) if dates else None
        approx = False
        if acc_created is None and oldest is not None and len(models) < 200:
            acc_created, approx = oldest, True
        if acc_created:
            age = (now - acc_created).days
            label = "最古のリポジトリから推定" if approx else "アカウント作成日"
            if age < NEW_ACCOUNT_DAYS:
                rep.add("WARN", "repo.author_new", f"作者の活動歴が {age} 日しかありません",
                        f"{label}: {acc_created.date()} / 公開モデル {n_models} 件")
            else:
                rep.add("OK", "repo.author_age", f"作者の活動歴 {age} 日",
                        f"{label}: {acc_created.date()} / 公開モデル {n_models} 件 ({kind})")
        empty = [m["id"] for m in models
                 if {s.get("rfilename", "").lower() for s in m.get("siblings") or []} <= EMPTY_REPO_FILES]
        if created and dates:
            burst = [m for m in models
                     if (d := _dt(m.get("createdAt"))) and abs(d - created) <= timedelta(hours=48)]
        else:
            burst = []
        if len(empty) >= 3:
            rep.add("WARN", "repo.author_empty_repos",
                    f"中身のない空リポジトリが {len(empty)} 件あります",
                    "記事の Mir2k は未発表モデル名の空リポジトリを並べていました。", empty[:20])
        if len(burst) >= 8:
            rep.add("WARN", "repo.author_burst",
                    f"このリポジトリの前後48時間に {len(burst)} 件のリポジトリが作られています",
                    evidence=[m["id"] for m in burst][:20])

    # ---- 3. 人気指標（判定に使わない）----
    rep.add("INFO", "repo.popularity",
            f"ダウンロード {info.get('downloads', '?')} / いいね {info.get('likes', '?')}",
            "参考値です。マルウェア入りでも数千回ダウンロードされていました。安全の判断材料にしないでください。")

    # HF 側スキャン（参考）
    sec = info.get("securityRepoStatus") or {}
    if sec:
        issues = sec.get("filesWithIssues") or []
        rep.add("INFO", "repo.hf_scan",
                f"Hugging Face のスキャン: {'完了' if sec.get('scansDone') else '未完了'} / 指摘ファイル {len(issues)} 件",
                "記事の事例ではウイルス対策もpickleスキャナーも警告しませんでした。参考程度に。",
                [f"{i.get('path', '?')}: {i.get('level', '')}" for i in issues if isinstance(i, dict)])

    # ---- 4. README ----
    readme = client.get_text(repo, "README.md", revision)
    if readme:
        hits = scan_text(readme, README_PATTERNS, conditional=False)
        if hits:
            sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in hits) else "WARN"
            rep.add(sev, "repo.readme", "README に不自然な指示があります",
                    "記事の timdedid 系は README で「埋め込みテンプレートを差し替えるな」と書いていました。",
                    [f"L{h.line} {h.desc}: {h.snippet}" for h in hits])
        else:
            rep.add("OK", "repo.readme", "README に不自然な指示なし")
    else:
        rep.add("INFO", "repo.readme_missing", "README がありません")

    # ---- 5. 公開後の差し替え ----
    log("コミット履歴を確認中…")
    try:
        tree = client.tree(repo, revision)
        commits = client.commits(repo, revision)
    except HFError as e:
        rep.add("WARN", "repo.tree_api", "ファイル一覧/コミット履歴を取得できません", str(e))
        tree, commits = [], []
    files = [t for t in tree if t.get("type") == "file"]
    commit_dates = [d for d in (_dt(c.get("date")) for c in commits) if d]
    first = min(commit_dates + ([created] if created else [])) if (commit_dates or created) else None
    order = [c.get("id") for c in commits]  # 新しい順
    watch = [f for f in files if f["path"].lower().endswith(".gguf") or _is_template_file(f["path"])]
    by_commit: dict[str, list[dict]] = {}
    for f in watch:
        lc = (f.get("lastCommit") or {}).get("id")
        if lc and lc in order and order.index(lc) + 1 < len(order):
            by_commit.setdefault(lc, []).append(f)
    replaced: list[str] = []
    late: list[str] = []
    for cid, fs in list(by_commit.items())[:10]:
        parent = order[order.index(cid) + 1]
        try:
            ptree = {t["path"]: t for t in client.tree(repo, parent)}
        except HFError:
            continue
        for f in fs:
            old = ptree.get(f["path"])
            if old is None:
                continue
            old_id = (old.get("lfs") or {}).get("oid") or old.get("oid")
            new_id = (f.get("lfs") or {}).get("oid") or f.get("oid")
            if old_id == new_id:
                continue
            d = _dt((f.get("lastCommit") or {}).get("date"))
            line = (f"{f['path']}: {(f.get('lastCommit') or {}).get('date', '?')} "
                    f"「{(f.get('lastCommit') or {}).get('title', '')}」で中身を差し替え")
            replaced.append(line)
            if first and d and d - first > REPLACE_GRACE:
                late.append(line)
    if late and is_trusted:
        rep.add("INFO", "repo.replaced_after_publish",
                f"公開後に GGUF/テンプレートの差し替えが {len(late)} 件あります（許可リストの作者）",
                "量子化作者はテンプレート修正などで再アップロードすることがよくあります。コミット内容は確認してください。",
                late)
    elif late:
        rep.add("WARN", "repo.replaced_after_publish",
                "公開後にテンプレート/GGUF の中身が差し替えられています",
                "記事の Mir2k は公開2〜4日後にテンプレートを書き換えていました。差し替え理由を確認してください。",
                late)
    elif replaced:
        rep.add("INFO", "repo.replaced_early", "公開直後（24時間以内）の差し替えがあります", evidence=replaced)
    elif watch:
        rep.add("OK", "repo.no_replacement", "公開後のテンプレート/GGUF 差し替えは見つかりません",
                f"確認したコミット {len(commits)} 件")

    # ---- 公開後の GGUF 構成の作り直し（例: 12分割 → 9分割）----
    if len(order) >= 2:
        first_sha = order[-1]
        first_date = _dt((commits[-1] or {}).get("date"))
        try:
            first_tree = client.tree(repo, first_sha)
        except HFError:
            first_tree = []
        old = {t["path"] for t in first_tree if t.get("type") == "file" and t["path"].lower().endswith(".gguf")}
        new = {f["path"] for f in files if f["path"].lower().endswith(".gguf")}
        removed, added = sorted(old - new), sorted(new - old)
        late_add = [f["path"] for f in files if f["path"] in added
                    and (d := _dt((f.get("lastCommit") or {}).get("date"))) and first_date
                    and d - first_date > REPLACE_GRACE]
        if removed and late_add:
            rep.add("INFO" if is_trusted else "WARN", "repo.gguf_restructured",
                    f"公開後に GGUF の構成が作り直されています（{len(old)} ファイル → {len(new)} ファイル）",
                    "分割し直しや差し替えで、中身やテンプレートが変わることがあります。"
                    "JFrog が報告した AmbreAi の事例は、公開8日後に12分割を9分割に作り直していました。",
                    [f"削除: {p}" for p in removed[:10]] + [f"追加: {p}" for p in late_add[:10]])

    # ---- Ollama の Modelfile（SYSTEM / TEMPLATE）----
    modelfiles = [f["path"] for f in files
                  if posixpath.basename(f["path"]).lower() in ("modelfile",)
                  or f["path"].lower().endswith(".modelfile")]
    for mf in modelfiles[:5]:
        text = client.get_text(repo, mf, revision)
        if not text:
            continue
        hits = [h for h in scan_text(text, COMMAND_PATTERNS) if h.severity in ("WARN", "CRITICAL")]
        if hits:
            sev = "CRITICAL" if any(h.severity == "CRITICAL" for h in hits) else "WARN"
            rep.add(sev, "repo.modelfile", f"Ollama の Modelfile に要確認の記述があります: {mf}",
                    "SYSTEM や TEMPLATE は Ollama で読み込むと、GGUF のテンプレートと同じように効きます。",
                    [f"L{h.line} {h.desc}: {h.snippet}" for h in hits])
        else:
            rep.add("OK", "repo.modelfile", f"Modelfile に危険パターンなし: {mf}")

    # ---- GGUF をヘッダーだけ取得して検査 ----
    ggufs = sorted([f for f in files if f["path"].lower().endswith(".gguf")],
                   key=lambda f: (f.get("lfs") or {}).get("size", f.get("size", 0)))
    api_tpl = (info.get("gguf") or {}).get("chat_template")
    if not ggufs and isinstance(api_tpl, str) and api_tpl:
        # ファイル一覧が取れない（無効化・権限）場合でも、API が返すテンプレートは検査する
        from .gguf_check import template_findings
        rep.extend(template_findings({"tokenizer.chat_template (API)": api_tpl}, f"{repo} (API)", show_template))
    if not ggufs:
        rep.add("INFO", "repo.no_gguf", "GGUF ファイルがありません（GGUF 以外の形式は本ツールの対象外です）")
    selected = ggufs if max_gguf <= 0 or len(ggufs) <= max_gguf else \
        ggufs[: max_gguf // 2] + ggufs[-(max_gguf - max_gguf // 2):]
    if len(selected) < len(ggufs):
        rep.add("INFO", "repo.gguf_sampled",
                f"GGUF {len(ggufs)} 件のうち {len(selected)} 件を検査（--max-gguf 0 で全件）")
    tpl_hashes: dict[str, list[str]] = {}
    first_tpl: str | None = None
    for f in selected:
        size = (f.get("lfs") or {}).get("size", f.get("size", 0))
        src = HTTPRangeSource(client, repo, f["path"], size, revision)
        label = f"{repo}/{f['path']}"
        log(f"GGUF ヘッダーを取得中: {f['path']}")
        try:
            findings, ginfo = check_source(src, label, show_template, tail_limit)
        except HFError as e:
            rep.add("WARN", "repo.gguf_fetch", f"GGUF ヘッダーを取得できません: {f['path']}", str(e))
            continue
        rep.extend(findings)
        if ginfo:
            t = ginfo.metadata.get("tokenizer.chat_template")
            if isinstance(t, str) and not ginfo.metadata.get("split.no", 0):
                tpl_hashes.setdefault(hashlib.sha256(t.encode()).hexdigest()[:12], []).append(f["path"])
                first_tpl = first_tpl or t
        rep.extra.setdefault("remote_bytes_fetched", 0)
        rep.extra["remote_bytes_fetched"] += src.fetched
    if len(tpl_hashes) > 1:
        rep.add("WARN", "repo.template_mismatch", "同じリポジトリ内で GGUF ごとにテンプレートが異なります",
                "一部ファイルだけ差し替えられている可能性があります。",
                [f"{h}: {', '.join(p)}" for h, p in tpl_hashes.items()])

    # ---- 元モデルとのテンプレート差分 ----
    base = (info.get("cardData") or {}).get("base_model")
    if isinstance(base, list):
        base = base[0] if base else None
    if compare_base and base and first_tpl:
        try:
            btpl, blabel = template_from_hf(client, base)
        except HFError as e:
            btpl, blabel = None, str(e)
        if btpl:
            rep.extend(compare(first_tpl, btpl, repo, blabel, show_diff=show_template))
        else:
            rep.add("INFO", "repo.base_template", f"元モデル {base} のテンプレートを取得できません", blabel)
    return rep
