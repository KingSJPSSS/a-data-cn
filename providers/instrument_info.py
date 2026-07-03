"""名称缓存（精简）。"""
from __future__ import annotations

import json
from pathlib import Path

from config.user_prefs import get_meta_dir
from core.symbols import normalize_code

_mem: dict[str, str] | None = None


def _cache_path() -> Path:
    return get_meta_dir() / "_cache" / "stock_names.json"


def lookup_names(codes: list[str]) -> dict[str, str]:
    global _mem
    if _mem is None:
        _mem = {}
        if _cache_path().exists():
            try:
                raw = json.loads(_cache_path().read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    _mem = {normalize_code(k): str(v) for k, v in raw.items() if v}
            except Exception:
                _mem = {}
    return {normalize_code(c): _mem.get(normalize_code(c), "") for c in codes}


def invalidate_name_cache() -> None:
    global _mem
    _mem = None
