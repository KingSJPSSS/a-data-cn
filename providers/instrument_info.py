"""股票名称等元数据（腾讯行情 + 本地缓存）。

展示库存时只读缓存；下载成功后对新增代码调用 ensure_names 写入缓存。
"""
from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

from config.user_prefs import get_meta_dir
from providers.symbols import normalize_code
from storage.board import infer_board

_CHUNK = 80
_mem_cache: dict[str, str] | None = None
_fetch_lock = threading.Lock()


def _cache_file() -> Path:
    return get_meta_dir() / "_cache" / "stock_names.json"


def invalidate_name_cache() -> None:
    global _mem_cache
    _mem_cache = None


def _prefix(code: str) -> str:
    c = normalize_code(code)
    board = infer_board(c)
    if board in ("上交所", "科创板"):
        return f"sh{c}"
    if board == "北交所":
        return f"bj{c}"
    return f"sz{c}"


def _load_cache() -> dict[str, str]:
    global _mem_cache
    if _mem_cache is not None:
        return _mem_cache
    _mem_cache = {}
    if _cache_file().exists():
        try:
            raw = json.loads(_cache_file().read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                _mem_cache = {normalize_code(k): str(v) for k, v in raw.items() if v}
        except Exception:
            _mem_cache = {}
    return _mem_cache


def _save_cache(cache: dict[str, str]) -> None:
    global _mem_cache
    _mem_cache = cache
    cache_file = _cache_file()
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(
        json.dumps(cache, ensure_ascii=False, indent=0),
        encoding="utf-8",
    )


def lookup_names(codes: list[str]) -> dict[str, str]:
    """仅从本地缓存读取名称，不访问网络。"""
    if not codes:
        return {}
    cache = _load_cache()
    return {normalize_code(c): cache.get(normalize_code(c), "") for c in codes}


def _fetch_remote_batch(codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    prefixed = [_prefix(c) for c in codes]
    url = "https://qt.gtimg.cn/q=" + ",".join(prefixed)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        resp = urllib.request.urlopen(req, timeout=12)
        data = resp.read().decode("gbk", errors="ignore")
    except Exception:
        return {}

    out: dict[str, str] = {}
    for line in data.strip().split(";"):
        if not line.strip() or "=" not in line or '"' not in line:
            continue
        key = line.split("=")[0].split("_")[-1]
        vals = line.split('"')[1].split("~")
        if len(vals) < 2:
            continue
        code = key[2:] if len(key) > 2 else key
        name = vals[1].strip()
        if name:
            out[normalize_code(code)] = name
    return out


def ensure_names(codes: list[str]) -> dict[str, str]:
    """拉取缓存中尚不存在的名称并写入本地（下载完成后调用）。"""
    if not codes:
        return {}

    norm = list(dict.fromkeys(normalize_code(c) for c in codes))
    with _fetch_lock:
        cache = _load_cache()
        missing = [c for c in norm if c not in cache or not cache.get(c)]
        if missing:
            updated = dict(cache)
            for i in range(0, len(missing), _CHUNK):
                batch = missing[i : i + _CHUNK]
                updated.update(_fetch_remote_batch(batch))
            _save_cache(updated)
            cache = updated

    return {c: cache.get(c, "") for c in norm}


def ensure_names_async(codes: list[str], on_done=None) -> None:
    """后台拉取名称；完成后可选回调 on_done()。"""

    def work() -> None:
        try:
            ensure_names(codes)
        finally:
            if on_done:
                on_done()

    threading.Thread(target=work, daemon=True).start()


def fetch_names(codes: list[str], *, refresh: bool = False) -> dict[str, str]:
    """兼容旧接口：refresh=False 只读缓存，refresh=True 强制重拉。"""
    if refresh:
        return ensure_names(codes)
    return lookup_names(codes)


def fetch_name(code: str) -> str:
    return lookup_names([code]).get(normalize_code(code), "")
