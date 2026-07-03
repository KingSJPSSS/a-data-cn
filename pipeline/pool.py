"""股票池（仅沪深京 A 股正股）。"""
from __future__ import annotations

import json

from config.user_prefs import get_meta_dir
from core.symbols import is_cn_equity_a, normalize_code
from sources.tdx_reader import list_vipdoc_codes

_POOL_FILE = "pool_CN_Equity_A.json"


def _pool_path():
    return get_meta_dir() / _POOL_FILE


def pool_path():
    return _pool_path()


def refresh_pool_cache() -> list[str]:
    """从通达信 vipdoc 汇总 A 股正股池（排除基金/债券/ETF）。"""
    daily = {normalize_code(c) for c in list_vipdoc_codes(minute=False) if is_cn_equity_a(c)}
    minute = {normalize_code(c) for c in list_vipdoc_codes(minute=True) if is_cn_equity_a(c)}
    pool = sorted(daily | minute)
    p = _pool_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        try:
            old = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(old, list) and old == pool:
                return pool
        except Exception:
            pass
    p.write_text(json.dumps(pool, ensure_ascii=False, indent=2), encoding="utf-8")
    return pool


def load_pool() -> list[str]:
    refresh_pool_cache()
    cache = _pool_path()
    if cache.exists():
        try:
            raw = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(raw, list) and raw:
                return sorted({normalize_code(c) for c in raw if is_cn_equity_a(c)})
        except Exception:
            pass
    return refresh_pool_cache()
