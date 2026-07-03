"""全量下载计划缓存（只存需动手的票，跳过的不写盘）。"""
from __future__ import annotations

import json
from pathlib import Path

from config.user_prefs import get_meta_dir
from pipeline.pool import pool_path
from sources.tdx_reader import _vipdoc_dir_sig
from storage.meta_cache import meta_index_sig

_CACHE_NAME = "plan_{period}.json"


def _cache_path(period: str) -> Path:
    d = get_meta_dir() / "_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d / _CACHE_NAME.format(period=period)


def _json_sig(parts: list) -> list:
    """统一 JSON 读写后的签名比较。"""
    out: list = []
    for x in parts:
        if isinstance(x, dict):
            out.append({k: _json_sig([v])[0] for k, v in x.items()})
        elif isinstance(x, (list, tuple)):
            out.append([_json_sig([y])[0] if isinstance(y, (list, tuple)) else y for y in x])
        else:
            out.append(x)
    return out


def plan_cache_signature(pool: list[str], period: str, state: dict) -> list:
    pp = pool_path()
    pool_part = (pp.stat().st_mtime if pp.exists() else 0.0, len(pool))
    sp = get_meta_dir() / "_cache" / "import_state.json"
    state_mtime = sp.stat().st_mtime if sp.exists() else 0.0
    vd = _vipdoc_dir_sig(minute=period != "1d")
    vipdoc_part = [vd[0], [list(x) for x in vd[1]]]
    raw = [
        *pool_part,
        *list(meta_index_sig(period)),
        vipdoc_part,
        state_mtime,
        len(state),
    ]
    return _json_sig(raw)


def _sig_equal(a: list, b: list) -> bool:
    return _json_sig(a) == _json_sig(b)


def load_plan_cache(
    pool: list[str],
    period: str,
    state: dict,
) -> dict[str, list[str]] | None:
    path = _cache_path(period)
    if not path.exists():
        return None
    sig = plan_cache_signature(pool, period, state)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not _sig_equal(payload.get("sig") or [], sig):
        return None
    work = payload.get("work") or {}
    skip_n = int(payload.get("skip_count") or 0)
    pool_set = set(pool)
    buckets = {
        "update": [c for c in work.get("update") or [] if c in pool_set],
        "full": [c for c in work.get("full") or [] if c in pool_set],
        "repair": [c for c in work.get("repair") or [] if c in pool_set],
        "skip": [],
    }
    touched = set(buckets["update"]) | set(buckets["full"]) | set(buckets["repair"])
    buckets["skip"] = [c for c in pool if c not in touched]
    if skip_n and len(buckets["skip"]) != skip_n:
        return None
    return buckets


def save_plan_cache(
    pool: list[str],
    period: str,
    state: dict,
    buckets: dict[str, list[str]],
) -> None:
    sig = plan_cache_signature(pool, period, state)
    work = {
        "update": buckets.get("update") or [],
        "full": buckets.get("full") or [],
        "repair": buckets.get("repair") or [],
    }
    payload = {
        "sig": sig,
        "work": work,
        "skip_count": len(buckets.get("skip") or []),
    }
    try:
        _cache_path(period).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def invalidate_plan_cache(period: str | None = None) -> None:
    cache = get_meta_dir() / "_cache"
    if not cache.exists():
        return
    if period is None:
        for fp in cache.glob("plan_*.json"):
            fp.unlink(missing_ok=True)
        return
    _cache_path(period).unlink(missing_ok=True)
