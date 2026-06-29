"""Meta / 库存索引缓存（按目录 mtime 失效，避免每次全量扫描）。"""
from __future__ import annotations

import json
from pathlib import Path

from config.user_prefs import get_meta_dir
from storage.paths import kline_period_root

_MEM: dict[str, tuple[tuple, dict]] = {}


def _cache_dir() -> Path:
    return get_meta_dir() / "_cache"


def _sig(period: str) -> tuple:
    prefix = f"cn_equity_{period}_"
    meta_dir = get_meta_dir()
    latest = 0.0
    count = 0
    if meta_dir.exists():
        for fp in meta_dir.rglob(f"{prefix}*.json"):
            try:
                latest = max(latest, fp.stat().st_mtime)
                count += 1
            except OSError:
                pass
    root = kline_period_root(market="cn_equity", period=period)
    root_mtime = 0.0
    if root.exists():
        try:
            for fp in root.rglob("*"):
                if fp.is_file():
                    root_mtime = max(root_mtime, fp.stat().st_mtime)
        except OSError:
            pass
    return (period, count, latest, root_mtime)


def _load_raw(period: str) -> dict[str, dict]:
    prefix = f"cn_equity_{period}_"
    out: dict[str, dict] = {}
    meta_dir = get_meta_dir()
    if not meta_dir.exists():
        return out
    for fp in meta_dir.rglob(f"{prefix}*.json"):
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
    if period is None:
        _MEM.clear()
        cache = _cache_dir()
        if cache.exists():
            for fp in cache.glob("index_*.json"):
                fp.unlink(missing_ok=True)
        return
    _MEM.pop(period, None)
    _disk_path(period).unlink(missing_ok=True)
