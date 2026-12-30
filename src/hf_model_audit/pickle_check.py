"""pickle の静的検査（標準ライブラリの pickletools だけを使い、読み込み・実行はしない）。

pickle は読み込むと任意のコードを実行できる形式。モデル配布では PyTorch の
.bin / .pt / .pth / .ckpt で今も使われている。ここでは命令列を読むだけで、
どのモジュールの何を呼び出そうとしているか（GLOBAL / STACK_GLOBAL）を取り出し、
危険なものを判定する。
"""
from __future__ import annotations

import io
import pickletools
import zipfile
from dataclasses import dataclass, field

MAX_PICKLES_PER_STREAM = 6        # 旧形式の torch.save は複数の pickle を連結している
MAX_PICKLE_BYTES = 256 << 20      # 1つの pickle として読む上限

# 呼ばれたら即アウトのもの（module, name）。name が "*" はモジュール全体
DANGEROUS: dict[str, set[str]] = {
    "os": {"*"}, "posix": {"*"}, "nt": {"*"}, "subprocess": {"*"}, "pty": {"*"},
    "socket": {"*"}, "runpy": {"*"}, "importlib": {"*"}, "shutil": {"*"}, "sys": {"*"},
    "webbrowser": {"*"}, "ctypes": {"*"}, "marshal": {"*"}, "code": {"*"}, "commands": {"*"},
    "requests": {"*"}, "urllib": {"*"}, "urllib.request": {"*"}, "http.client": {"*"},
    "httplib": {"*"}, "aiohttp": {"*"}, "asyncio.subprocess": {"*"}, "multiprocessing": {"*"},
    "pickle": {"loads", "load", "_loads", "_load"}, "_pickle": {"loads", "load"},
    "builtins": {"eval", "exec", "compile", "open", "__import__", "getattr", "setattr", "delattr",
                 "globals", "locals", "vars", "input", "breakpoint", "help"},
    "__builtin__": {"eval", "exec", "compile", "open", "__import__", "getattr", "execfile", "file"},
    "types": {"CodeType", "FunctionType"}, "operator": {"attrgetter", "methodcaller"},
    "functools": {"partial"}, "torch.hub": {"*"}, "torch.jit": {"load"},
    "numpy.testing._private.utils": {"*"}, "pip": {"*"}, "distutils": {"*"},
}

# モデルの重みで普通に出てくるもの（これ以外は「未知」として WARN）
SAFE_PREFIXES = (
    "torch._utils.", "torch.storage.", "torch.nn.parameter.", "torch._tensor.",
    "collections.OrderedDict", "collections.defaultdict",
    "numpy.core.multiarray._reconstruct", "numpy._core.multiarray._reconstruct",
    "numpy.core.multiarray.scalar", "numpy._core.multiarray.scalar",
    "numpy.dtype", "numpy.ndarray", "numpy.dtypes.",
    "_codecs.encode", "builtins.set", "builtins.frozenset", "builtins.slice", "builtins.bytearray",
    "builtins.complex", "builtins.float", "builtins.int", "builtins.list", "builtins.dict",
    "builtins.tuple", "builtins.object", "builtins.bool", "builtins.str",
    "__builtin__.set", "torch.device", "torch.Size", "torch.dtype",
)
_TORCH_SCALAR_TYPES = ("Storage", "float", "bfloat16", "half", "int", "long", "uint8", "int8", "bool",
                       "double", "complex", "float8")


@dataclass
class PickleResult:
    imports: list[str] = field(default_factory=list)   # "module.name"
    dangerous: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    streams: int = 0
    errors: list[str] = field(default_factory=list)


def classify(ref: str) -> str:
    """'danger' / 'safe' / 'unknown'"""
    mod, _, name = ref.rpartition(".")
    for m, names in DANGEROUS.items():
        if mod == m or mod.startswith(m + "."):
            if "*" in names or name in names:
                return "danger"
    if ref.startswith(SAFE_PREFIXES):
        return "safe"
    if mod == "torch" and any(name.endswith(t) or name.startswith(t) for t in _TORCH_SCALAR_TYPES):
        return "safe"
    return "unknown"


def _imports_from_stream(f: io.BufferedIOBase, res: PickleResult) -> None:
    """1つのバイト列から、連結された pickle を順に読み、呼び出し先を集める。"""
    for _ in range(MAX_PICKLES_PER_STREAM):
        head = f.read(1)
        if not head:
            return
        f.seek(-1, io.SEEK_CUR)
        if head != b"\x80" and head not in (b"(", b"c", b"}", b"]"):
            return  # pickle ではない（旧形式 torch の後ろはテンソルの生データ）
        start = f.tell()
        strings: list[str] = []
        memo: dict[int, str] = {}
        last_str: str | None = None
        try:
            for op, arg, _pos in pickletools.genops(f):
                name = op.name
                if name in ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "BINUNICODE8",
                            "SHORT_BINSTRING", "BINSTRING", "STRING"):
                    last_str = arg if isinstance(arg, str) else str(arg)
                    strings.append(last_str)
                elif name == "MEMOIZE":
                    if last_str is not None:
                        memo[len(memo)] = last_str
                elif name in ("BINPUT", "LONG_BINPUT", "PUT"):
                    if last_str is not None:
                        memo[int(arg)] = last_str
                elif name in ("BINGET", "LONG_BINGET", "GET"):
                    v = memo.get(int(arg))
                    if v is not None:
                        strings.append(v)
                        last_str = v
                elif name == "GLOBAL":
                    mod, _, attr = str(arg).partition(" ")
                    res.imports.append(f"{mod}.{attr}")
                elif name == "STACK_GLOBAL":
                    if len(strings) >= 2:
                        res.imports.append(f"{strings[-2]}.{strings[-1]}")
                    else:
                        res.imports.append("?.? (STACK_GLOBAL の引数を特定できない)")
                elif name == "INST":
                    mod, _, attr = str(arg).partition(" ")
                    res.imports.append(f"{mod}.{attr}")
                if f.tell() - start > MAX_PICKLE_BYTES:
                    res.errors.append("pickle が大きすぎるため途中まで")
                    return
        except Exception as e:  # noqa: BLE001 - 壊れた / 想定外の pickle
            res.errors.append(f"{type(e).__name__}: {e}"[:200])
            return
        res.streams += 1


def scan_pickle_file(path: str) -> PickleResult:
    res = PickleResult()
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    if info.filename.endswith((".pkl", ".pickle")) or info.filename.endswith("/data.pkl"):
                        with z.open(info) as zf:
                            data = zf.read(MAX_PICKLE_BYTES + 1)
                        _imports_from_stream(io.BytesIO(data), res)
        else:
            with open(path, "rb") as f:
                _imports_from_stream(f, res)
    except (OSError, zipfile.BadZipFile) as e:
        res.errors.append(f"{type(e).__name__}: {e}"[:200])
    seen: set[str] = set()
    for ref in res.imports:
        if ref in seen:
            continue
        seen.add(ref)
        c = classify(ref)
        if c == "danger":
            res.dangerous.append(ref)
        elif c == "unknown":
            res.unknown.append(ref)
    return res
