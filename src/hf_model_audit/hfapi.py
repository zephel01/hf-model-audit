"""Hugging Face Hub への読み取り専用アクセス（標準ライブラリのみ）。"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import __version__

HF_ENDPOINT = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
UA = f"hf-model-audit/{__version__} (+https://github.com/zephel01/hf-model-audit)"


class HFError(Exception):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


def _token() -> str | None:
    tok = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if tok:
        return tok.strip()
    path = os.path.join(os.environ.get("HF_HOME", os.path.expanduser("~/.cache/huggingface")), "token")
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


class HFClient:
    def __init__(self, endpoint: str = HF_ENDPOINT, token: str | None = None,
                 timeout: float = 30.0, max_retries: int = 4, opener=None):
        self.endpoint = endpoint
        self.token = token if token is not None else _token()
        self.timeout = timeout
        self.max_retries = max_retries
        self._open = opener or urllib.request.urlopen

    # ---- low level ----
    def _request(self, url: str, headers: dict[str, str] | None = None) -> tuple[int, dict, bytes]:
        h = {"User-Agent": UA}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        h.update(headers or {})
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(url, headers=h)
            try:
                with self._open(req, timeout=self.timeout) as r:
                    return r.status, dict(r.headers), r.read()
            except urllib.error.HTTPError as e:
                body = e.read() if hasattr(e, "read") else b""
                if e.code in (429, 502, 503, 504) and attempt < self.max_retries:
                    wait = 5.0
                    try:
                        wait = float(json.loads(body).get("retryAfter", wait))
                    except Exception:
                        ra = e.headers.get("Retry-After") if e.headers else None
                        if ra and ra.isdigit():
                            wait = float(ra)
                    time.sleep(min(wait + 1, 60))
                    continue
                msg = body[:300].decode("utf-8", "replace")
                if e.code == 429:
                    msg += "  (レート制限: HF_TOKEN を設定すると緩和されます)"
                raise HFError(f"HTTP {e.code}: {url} {msg}", e.code) from None
            except urllib.error.URLError as e:
                if attempt < self.max_retries:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise HFError(f"接続できません: {url} ({e.reason})") from None
        raise HFError(f"リトライ上限: {url}")

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.endpoint}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params, doseq=True)
        _, _, body = self._request(url)
        return json.loads(body)

    def get_text(self, repo: str, filename: str, revision: str = "main") -> str | None:
        url = f"{self.endpoint}/{repo}/raw/{urllib.parse.quote(revision, safe='')}/{urllib.parse.quote(filename)}"
        try:
            _, _, body = self._request(url)
        except HFError as e:
            if e.status in (404, 401, 403):
                return None
            raise
        return body.decode("utf-8", "replace")

    def get_range(self, repo: str, filename: str, start: int, end: int,
                  revision: str = "main") -> bytes:
        url = (f"{self.endpoint}/{repo}/resolve/{urllib.parse.quote(revision, safe='')}/"
               f"{urllib.parse.quote(filename)}")
        status, _, body = self._request(url, {"Range": f"bytes={start}-{end - 1}"})
        if status != 206 and len(body) != end - start:
            # Range 非対応のサーバーが全体を返した場合は切り出す（巨大ファイルでは起きない想定）
            body = body[start:end]
        return body

    # ---- endpoints ----
    def model_info(self, repo: str) -> dict:
        return self.get_json(f"/api/models/{repo}", {"blobs": "true", "securityStatus": "true"})

    def tree(self, repo: str, revision: str = "main") -> list[dict]:
        out: list[dict] = []
        cursor_path = f"/api/models/{repo}/tree/{urllib.parse.quote(revision, safe='')}"
        data = self.get_json(cursor_path, {"expand": "true", "recursive": "true"})
        if isinstance(data, list):
            out.extend(data)
        return out

    def commits(self, repo: str, revision: str = "main") -> list[dict]:
        data = self.get_json(f"/api/models/{repo}/commits/{urllib.parse.quote(revision, safe='')}")
        return data if isinstance(data, list) else []

    def author_overview(self, author: str) -> tuple[str, dict | None]:
        for kind in ("users", "organizations"):
            try:
                return kind, self.get_json(f"/api/{kind}/{author}/overview")
            except HFError as e:
                if e.status == 404:
                    continue
                raise
        return "unknown", None

    def author_models(self, author: str, limit: int = 200) -> list[dict]:
        data = self.get_json("/api/models", {"author": author, "limit": limit, "full": "true",
                                             "sort": "createdAt", "direction": -1})
        return data if isinstance(data, list) else []


class HTTPRangeSource:
    """ggufparse.Source 互換。必要な範囲だけ Range で取得しキャッシュする。"""

    BLOCK = 2 << 20

    def __init__(self, client: HFClient, repo: str, filename: str, size: int,
                 revision: str = "main", max_fetch: int = 256 << 20):
        self.client = client
        self.repo = repo
        self.filename = filename
        self.size = size
        self.revision = revision
        self.max_fetch = max_fetch
        self.fetched = 0
        self._cache: dict[int, bytes] = {}

    def _block(self, idx: int) -> bytes:
        if idx not in self._cache:
            start = idx * self.BLOCK
            end = min(self.size, start + self.BLOCK)
            if self.fetched + (end - start) > self.max_fetch:
                raise HFError(f"リモート取得量の上限 {self.max_fetch >> 20}MB を超えます")
            data = self.client.get_range(self.repo, self.filename, start, end, self.revision)
            self.fetched += len(data)
            self._cache[idx] = data
        return self._cache[idx]

    def read(self, offset: int, n: int) -> bytes:
        n = max(0, min(n, self.size - offset))
        out = bytearray()
        pos = offset
        while pos < offset + n:
            idx = pos // self.BLOCK
            blk = self._block(idx)
            rel = pos - idx * self.BLOCK
            take = min(len(blk) - rel, offset + n - pos)
            if take <= 0:
                break
            out += blk[rel:rel + take]
            pos += take
        return bytes(out)
