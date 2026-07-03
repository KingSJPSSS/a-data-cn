"""Meta / 库存索引缓存（按目录 mtime 失效，避免每次全量扫描）。"""
from __future__ import annotations

import json
from pathlib import Path

from config.user_prefs import get_meta_dir
from storage.board import BOARDS
from storage.paths import kline_period_root

_MEM: dict[str, tuple[tuple, dict]] = {}
_SIG_MEM: dict[str, tuple] = {}


def _cache_dir() -> Path:
    return get_meta_dir() / "_cache"


def _iter_meta_files(period: str):
    """只扫各板块目录，避免 rglob 整棵 meta 树（含 _cache）。"""
    prefix = f"cn_equity_{period}_"
    meta_dir = get_meta_dir()
    if not meta_dir.exists():
        return
    for board in BOARDS:
        d = meta_dir / board
        if not d.is_dir():
            continue
        yield from d.glob(f"{prefix}*.json")


def _sig(period: str) -> tuple:
    cached = _SIG_MEM.get(period)
    if cached is not None:
        return cached

    latest = 0.0
    count = 0
    for fp in _iter_meta_files(period):
        try:
            latest = max(latest, fp.stat().st_mtime)
            count += 1
        except OSError:
            pass

    root = kline_period_root(market="cn_equity", period=period)
    root_mtime = 0.0
    if root.exists():
        try:
            for board in BOARDS:
                d = root / board
                if d.is_dir():
                    root_mtime = max(root_mtime, d.stat().st_mtime)
        except OSError:
            pass

    sig = (period, count, latest, root_mtime)
    _SIG_MEM[period] = sig
    return sig


def _load_raw(period: str) -> dict[str, dict]:
    prefix = f"cn_equity_{period}_"
    out: dict[str, dict] = {}
    for fp in _iter_meta_files(period):
        code = fp.stem.replace(prefix, "")
        try:
            rec = json.loads(fp.read_text(encoding="utf-8"))
            rec.setdefault("code", code)
            out[code] = rec
        except Exception:
            continue
    return out


def _disk_path(period: str) -> Path:
    cache = _cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    return cache / f"index_{period}.json"


def meta_index_sig(period: str) -> tuple:
    """供计划缓存等模块判断 meta 是否变化。"""
    return _sig(period)


def get_meta_index(period: str = "1d", *, force: bool = False) -> dict[str, dict]:
    sig = _sig(period)
    if not force and period in _MEM and _MEM[period][0] == sig:
        return _MEM[period][1]

    disk = _disk_path(period)
    if not force and disk.exists():
        try:
            payload = json.loads(disk.read_text(encoding="utf-8"))
            if payload.get("sig") == list(sig):
                idx = payload.get("data") or {}
                _MEM[period] = (sig, idx)
                return idx
        except Exception:
            pass

    idx = _load_raw(period)
    _MEM[period] = (sig, idx)
    try:
        disk.write_text(
            json.dumps({"sig": list(sig), "data": idx}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass
    return idx


def invalidate_meta_cache(period: str | None = None) -> None:
    from pipeline.plan_cache import invalidate_plan_cache
    from sources.tdx_reader import invalidate_vipdoc_mtime_cache

    invalidate_vipdoc_mtime_cache()
    if period is None:
        invalidate_plan_cache(None)
    else:
        invalidate_plan_cache(period)
    if period is None:
        _MEM.clear()
        _SIG_MEM.clear()
        cache = _cache_dir()
        if cache.exists():
            for fp in cache.glob("index_*.json"):
                fp.unlink(missing_ok=True)
        return
    _MEM.pop(period, None)
    _SIG_MEM.pop(period, None)
    _disk_path(period).unlink(missing_ok=True)
