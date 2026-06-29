"""本地库汇总指标（GUI / CLI 共用）。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from storage.board import BOARDS
from storage.kline_store import KlineStore
from storage.date_util import format_bar_date
from storage.meta_cache import get_meta_index

_STORAGE_CACHE: dict[str, tuple[tuple, float]] = {}


def _iter_data_files(store: KlineStore):
    for board in BOARDS:
        yield from (store.root / board).glob("*.parquet")
        yield from (store.csv_root / board).glob("*.csv")
    yield from store.root.glob("*.parquet")
    yield from store.csv_root.glob("*.csv")


def _storage_sig(period: str) -> tuple:
    root = KlineStore(period=period).root
    latest = 0.0
    count = 0
    if root.exists():
        for fp in root.rglob("*"):
            if fp.is_file():
                try:
                    latest = max(latest, fp.stat().st_mtime)
                    count += 1
                except OSError:
                    pass
    return (period, count, latest)


def _storage_bytes(period: str) -> float:
    sig = _storage_sig(period)
    if period in _STORAGE_CACHE and _STORAGE_CACHE[period][0] == sig:
        return _STORAGE_CACHE[period][1]
    store = KlineStore(period=period)
    total = sum(p.stat().st_size for p in _iter_data_files(store))
    _STORAGE_CACHE[period] = (sig, total)
    return total


def _overview_from_meta(period: str) -> tuple[int, str | None, str | None, str | None]:
    idx = get_meta_index(period)
    count = len(idx)
    g_start: str | None = None
    g_end: str | None = None
    last_at: str | None = None
    for rec in idx.values():
        s, e = rec.get("start"), rec.get("end")
        if s:
            ss = format_bar_date(s)
            if ss != "—" and (g_start is None or ss < g_start):
                g_start = ss
        if e:
            ee = format_bar_date(e)
            if ee != "—" and (g_end is None or ee > g_end):
                g_end = ee
        if ua := rec.get("updated_at"):
            if last_at is None or ua > last_at:
                last_at = ua
    return count, g_start, g_end, last_at


def library_overview(period: str = "1d") -> dict:
    store = KlineStore(period=period)
    count, g_start, g_end, last_at = _overview_from_meta(period)
    if count == 0:
        count = len(store.list_codes())
    total_bytes = _storage_bytes(period)

    last_display = "—"
    if last_at:
        try:
            last_display = datetime.fromisoformat(last_at).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            last_display = last_at[:16]

    return {
        "count": count,
        "start": g_start or "—",
        "end": g_end or "—",
        "range": f"{g_start or '—'} ~ {g_end or '—'}",
        "last_sync": last_display,
        "storage_mb": round(total_bytes / 1024 / 1024, 2),
        "data_dir": str(Path(store.root).resolve()),
    }
