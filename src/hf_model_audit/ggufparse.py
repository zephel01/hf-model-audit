"""依存なしの最小 GGUF パーサー。

ローカルファイルと HTTP Range の両方から、ヘッダー・メタデータ・テンソル情報だけを読む。
テンソル本体は読まないため、数十GBのモデルでも数MBの読み込みで済む。
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any, Protocol

GGUF_MAGIC = b"GGUF"
DEFAULT_ALIGNMENT = 32

# type id -> (name, block_size, type_size)  (llama.cpp gguf-py 0.19 の GGML_QUANT_SIZES と同一)
GGML_TYPES: dict[int, tuple[str, int, int]] = {
    0: ("F32", 1, 4), 1: ("F16", 1, 2), 2: ("Q4_0", 32, 18), 3: ("Q4_1", 32, 20),
    6: ("Q5_0", 32, 22), 7: ("Q5_1", 32, 24), 8: ("Q8_0", 32, 34), 9: ("Q8_1", 32, 40),
    10: ("Q2_K", 256, 84), 11: ("Q3_K", 256, 110), 12: ("Q4_K", 256, 144),
    13: ("Q5_K", 256, 176), 14: ("Q6_K", 256, 210), 15: ("Q8_K", 256, 292),
    16: ("IQ2_XXS", 256, 66), 17: ("IQ2_XS", 256, 74), 18: ("IQ3_XXS", 256, 98),
    19: ("IQ1_S", 256, 50), 20: ("IQ4_NL", 32, 18), 21: ("IQ3_S", 256, 110),
    22: ("IQ2_S", 256, 82), 23: ("IQ4_XS", 256, 136), 24: ("I8", 1, 1),
    25: ("I16", 1, 2), 26: ("I32", 1, 4), 27: ("I64", 1, 8), 28: ("F64", 1, 8),
    29: ("IQ1_M", 256, 56), 30: ("BF16", 1, 2), 34: ("TQ1_0", 256, 54),
    35: ("TQ2_0", 256, 66), 39: ("MXFP4", 32, 17), 40: ("NVFP4", 64, 36),
    41: ("Q1_0", 128, 18),
}

# GGUF value types
T_UINT8, T_INT8, T_UINT16, T_INT16, T_UINT32, T_INT32, T_FLOAT32, T_BOOL, \
    T_STRING, T_ARRAY, T_UINT64, T_INT64, T_FLOAT64 = range(13)
_SCALAR_FMT = {
    T_UINT8: "<B", T_INT8: "<b", T_UINT16: "<H", T_INT16: "<h", T_UINT32: "<I",
    T_INT32: "<i", T_FLOAT32: "<f", T_BOOL: "<?", T_UINT64: "<Q", T_INT64: "<q",
    T_FLOAT64: "<d",
}

MAX_STRING = 64 * 1024 * 1024      # 1文字列の上限（破損/悪意ある長さ指定の防止）
MAX_ARRAY = 1 << 28
MAX_KV = 1 << 20
MAX_TENSORS = 1 << 22
KEEP_ARRAY_ITEMS = 0               # 配列の中身は保持しない（語彙など巨大なため）


class GGUFParseError(Exception):
    pass


class Source(Protocol):
    size: int

    def read(self, offset: int, n: int) -> bytes: ...


class FileSource:
    def __init__(self, path: str):
        import os
        self.path = path
        self.size = os.path.getsize(path)
        self._f = open(path, "rb")

    def read(self, offset: int, n: int) -> bytes:
        self._f.seek(offset)
        return self._f.read(n)

    def close(self) -> None:
        self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class BytesSource:
    def __init__(self, data: bytes):
        self.data = data
        self.size = len(data)

    def read(self, offset: int, n: int) -> bytes:
        return self.data[offset:offset + n]


@dataclass
class TensorInfo:
    name: str
    dims: tuple[int, ...]
    type_id: int
    offset: int  # data section からの相対位置

    @property
    def type_name(self) -> str:
        t = GGML_TYPES.get(self.type_id)
        return t[0] if t else f"UNKNOWN({self.type_id})"

    @property
    def n_elements(self) -> int:
        n = 1
        for d in self.dims:
            n *= d
        return n

    @property
    def nbytes(self) -> int | None:
        t = GGML_TYPES.get(self.type_id)
        if not t:
            return None
        _, blk, tsz = t
        return self.n_elements // blk * tsz


@dataclass
class GGUFInfo:
    version: int
    n_tensors: int
    n_kv: int
    metadata: dict[str, Any]
    array_lengths: dict[str, int]
    tensors: list[TensorInfo]
    header_end: int
    alignment: int
    data_start: int
    file_size: int
    unknown_types: list[str] = field(default_factory=list)
    # 同じキーが複数回出てきた場合の全値（出現順）。metadata には最初の値を残す。
    # 読み込むソフトによって最初の値・最後の値・読み込み拒否と扱いが分かれるため、全値を検査する
    duplicates: dict[str, list[Any]] = field(default_factory=dict)

    @property
    def chat_templates(self) -> dict[str, str]:
        out = {k: v for k, v in self.metadata.items()
               if k.startswith("tokenizer.chat_template") and isinstance(v, str)}
        # 重複したテンプレートキーは、2つ目以降も検査対象に含める
        for k, vals in self.duplicates.items():
            if not k.startswith("tokenizer.chat_template"):
                continue
            for i, v in enumerate(vals[1:], start=2):
                if isinstance(v, str):
                    out[f"{k} [重複{i}]"] = v
        return out

    @property
    def data_end(self) -> int | None:
        """テンソルデータの終端（アラインメント込み）。不明型があれば None。"""
        if self.unknown_types:
            return None
        end = self.data_start
        for t in self.tensors:
            nb = t.nbytes
            assert nb is not None
            end = max(end, self.data_start + t.offset + nb)
        return align(end, self.alignment)

    @property
    def trailing_bytes(self) -> int | None:
        de = self.data_end
        if de is None:
            return None
        return self.file_size - de

    def gaps(self) -> list[tuple[int, int]]:
        """テンソル間の、アラインメントを超える隙間 (絶対オフセット, 長さ)。"""
        out: list[tuple[int, int]] = []
        if self.unknown_types:
            return out
        spans = sorted((t.offset, t.offset + (t.nbytes or 0)) for t in self.tensors)
        prev_end = 0
        for start, end in spans:
            gap = start - prev_end
            if gap >= self.alignment:
                out.append((self.data_start + prev_end, gap))
            prev_end = max(prev_end, end)
        return out

    def overlaps(self) -> list[str]:
        spans = sorted((t.offset, t.offset + (t.nbytes or 0), t.name) for t in self.tensors)
        out = []
        for a, b in zip(spans, spans[1:]):
            if b[0] < a[1]:
                out.append(f"{a[2]} と {b[2]}")
        return out


def align(x: int, a: int) -> int:
    return (x + a - 1) // a * a if a > 0 else x


class _Cursor:
    """Source を順読みするための、チャンク単位バッファ付きカーソル。"""

    def __init__(self, src: Source, chunk: int = 1 << 20):
        self.src = src
        self.pos = 0
        self.chunk = chunk
        self._buf = b""
        self._buf_start = 0

    def _ensure(self, n: int) -> None:
        if self.pos + n > self.src.size:
            raise GGUFParseError(f"ファイル終端を超えて読もうとしました (pos={self.pos}, n={n})")
        rel = self.pos - self._buf_start
        if 0 <= rel and rel + n <= len(self._buf):
            return
        want = max(n, self.chunk)
        self._buf = self.src.read(self.pos, want)
        self._buf_start = self.pos
        if len(self._buf) < n:
            raise GGUFParseError("読み込みが途中で切れました")

    def take(self, n: int) -> bytes:
        self._ensure(n)
        rel = self.pos - self._buf_start
        b = self._buf[rel:rel + n]
        self.pos += n
        return b

    def skip(self, n: int) -> None:
        if self.pos + n > self.src.size:
            raise GGUFParseError("ファイル終端を超えるスキップ")
        self.pos += n

    def unpack(self, fmt: str):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def string(self, keep: bool = True) -> str | None:
        n = self.unpack("<Q")
        if n > MAX_STRING:
            raise GGUFParseError(f"文字列長が異常です ({n} bytes)")
        if not keep:
            self.skip(n)
            return None
        return self.take(n).decode("utf-8", errors="replace")


def _read_value(cur: _Cursor, vtype: int, key: str, array_lengths: dict[str, int]):
    if vtype in _SCALAR_FMT:
        return cur.unpack(_SCALAR_FMT[vtype])
    if vtype == T_STRING:
        return cur.string()
    if vtype == T_ARRAY:
        etype = cur.unpack("<I")
        count = cur.unpack("<Q")
        if count > MAX_ARRAY:
            raise GGUFParseError(f"配列長が異常です ({key}: {count})")
        array_lengths[key] = count
        if etype in _SCALAR_FMT:
            cur.skip(struct.calcsize(_SCALAR_FMT[etype]) * count)
        elif etype == T_STRING:
            for _ in range(count):
                cur.string(keep=False)
        elif etype == T_ARRAY:
            raise GGUFParseError(f"入れ子配列には未対応です ({key})")
        else:
            raise GGUFParseError(f"不明な配列要素型 {etype} ({key})")
        return None
    raise GGUFParseError(f"不明な値型 {vtype} ({key})")


def parse(src: Source) -> GGUFInfo:
    cur = _Cursor(src)
    magic = cur.take(4)
    if magic != GGUF_MAGIC:
        raise GGUFParseError(f"GGUF ではありません (magic={magic!r})")
    version = cur.unpack("<I")
    if version < 2:
        raise GGUFParseError(f"GGUF v{version} は未対応です（v2 以降のみ）")
    n_tensors = cur.unpack("<Q")
    n_kv = cur.unpack("<Q")
    if n_kv > MAX_KV or n_tensors > MAX_TENSORS:
        raise GGUFParseError(f"ヘッダー値が異常です (n_kv={n_kv}, n_tensors={n_tensors})")

    metadata: dict[str, Any] = {}
    duplicates: dict[str, list[Any]] = {}
    array_lengths: dict[str, int] = {}
    for _ in range(n_kv):
        key = cur.string()
        vtype = cur.unpack("<I")
        value = _read_value(cur, vtype, key, array_lengths)
        if key in metadata:
            duplicates.setdefault(key, [metadata[key]]).append(value)
        else:
            metadata[key] = value

    tensors: list[TensorInfo] = []
    unknown: list[str] = []
    for _ in range(n_tensors):
        name = cur.string()
        nd = cur.unpack("<I")
        if nd > 8:
            raise GGUFParseError(f"次元数が異常です ({name}: {nd})")
        dims = tuple(cur.unpack("<Q") for _ in range(nd))
        tid = cur.unpack("<I")
        off = cur.unpack("<Q")
        ti = TensorInfo(name, dims, tid, off)
        if tid not in GGML_TYPES:
            unknown.append(f"{name}:{tid}")
        tensors.append(ti)

    header_end = cur.pos
    alignment = metadata.get("general.alignment", DEFAULT_ALIGNMENT)
    if not isinstance(alignment, int) or alignment <= 0 or alignment & (alignment - 1):
        alignment = DEFAULT_ALIGNMENT
    data_start = align(header_end, alignment)
    return GGUFInfo(version, n_tensors, n_kv, metadata, array_lengths, tensors,
                    header_end, alignment, data_start, src.size, unknown, duplicates)


def parse_file(path: str) -> GGUFInfo:
    with FileSource(path) as s:
        return parse(s)
