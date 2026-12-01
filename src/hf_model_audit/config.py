"""IOC と許可リストの読み込み（同梱データ + ユーザー追加ファイルをマージ）。"""
from __future__ import annotations

import json
from importlib import resources
from typing import Any


def _load_builtin(name: str) -> dict[str, Any]:
    return json.loads(resources.files("hf_model_audit.data").joinpath(name).read_text("utf-8"))


def _merge(base: dict[str, Any], extra_paths: list[str] | None) -> dict[str, Any]:
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in base.items()}
    for p in extra_paths or []:
        with open(p, encoding="utf-8") as f:
            add = json.load(f)
        for k, v in add.items():
            if isinstance(v, list):
                cur = out.setdefault(k, [])
                cur.extend(x for x in v if x not in cur)
    return out


def load_ioc(extra: list[str] | None = None) -> dict[str, Any]:
    return _merge(_load_builtin("ioc.json"), extra)


def load_trusted(extra: list[str] | None = None) -> dict[str, Any]:
    return _merge(_load_builtin("trusted_authors.json"), extra)


def lower_set(items) -> set[str]:
    return {str(x).lower() for x in items}
