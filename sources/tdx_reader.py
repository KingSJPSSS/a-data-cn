"""读取通达信 vipdoc（修复北交所 bj920 路径）。"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
from tdxpy.reader import TdxLCMinBarReader, TdxMinBarReader
from mootdx.contrib.compat import MooTdxDailyBarReader

from config.settings import TDXDIR
from core.schema import from_tdx_ohlc
from core.symbols import is_bse, is_cn_equity_a, normalize_code, vipdoc_market, vipdoc_symbol


def resolve_tdxdir() -> Path | None:
    raw = os.environ.get("TDXDIR") or TDXDIR
    p = Path(str(raw))
    return p if p.is_dir() else None


def vipdoc_file(code: str, *, kind: str) -> Path | None:
    """kind: lday | minline | fzline"""
    root = resolve_tdxdir()
    if root is None:
        return None
    c = normalize_code(code)
    market = vipdoc_market(c)
    sym = vipdoc_symbol(c)
    if kind == "lday":
        p = root / "vipdoc" / market / "lday" / f"{sym}.day"
    elif kind == "fzline":
        p = root / "vipdoc" / market / "fzline" / f"{sym}.lc5"
    else:
        p = root / "vipdoc" / market / "minline" / f"{sym}.lc1"
    return p if p.is_file() else None


@lru_cache(maxsize=1)
def vipdoc_summary() -> dict:
    root = resolve_tdxdir()
    if root is None:
        return {"ready": False, "path": str(TDXDIR), "hint": "通达信目录不存在"}
    counts = {}
    for m in ("sh", "sz", "bj"):
        for sub in ("lday", "minline"):
            d = root / "vipdoc" / m / sub
            counts[f"{m}_{sub}"] = sum(1 for _ in d.glob("*")) if d.is_dir() else 0
    ready = counts.get("sh_minline", 0) > 0 or counts.get("sz_minline", 0) > 0
    return {
        "ready": ready,
        "path": str(root),
        "counts": counts,
        "hint": "已就绪" if ready else "请在通达信执行盘后数据下载",
    }


_VIPDOC_MT: dict[bool, tuple[tuple, dict[str, float]]] = {}


def _vipdoc_dir_sig(*, minute: bool) -> tuple:
    root = resolve_tdxdir()
    if root is None:
        return ("missing", minute)
    sub = "minline" if minute else "lday"
    parts: list[tuple] = []
    for market in ("sh", "sz", "bj"):
        d = root / "vipdoc" / market / sub
        if not d.is_dir():
            parts.append((market, 0.0, 0))
            continue
        try:
            parts.append((market, d.stat().st_mtime, sum(1 for _ in d.iterdir())))
        except OSError:
            parts.append((market, 0.0, 0))
    return (minute, tuple(parts))


def vipdoc_mtime_index(*, minute: bool = False, force: bool = False) -> dict[str, float]:
    """一次扫描 vipdoc 目录，缓存 code→mtime（避免逐只 stat）。"""
    sig = _vipdoc_dir_sig(minute=minute)
    cached = _VIPDOC_MT.get(minute)
    if not force and cached and cached[0] == sig:
        return cached[1]

    root = resolve_tdxdir()
    out: dict[str, float] = {}
    if root is None:
        _VIPDOC_MT[minute] = (sig, out)
        return out

    sub = "minline" if minute else "lday"
    for market, prefix_len in (("sh", 2), ("sz", 2), ("bj", 2)):
        d = root / "vipdoc" / market / sub
        if not d.is_dir():
            continue
        for fp in d.iterdir():
            if not fp.is_file():
                continue
            stem = fp.stem.lower()
            if len(stem) <= prefix_len:
                continue
            code = stem[prefix_len:]
            if len(code) != 6 or not code.isdigit():
                continue
            if not is_cn_equity_a(code):
                continue
            if market == "bj" and not is_bse(code):
                continue
            if market != "bj" and is_bse(code):
                continue
            try:
                out[code] = fp.stat().st_mtime
            except OSError:
                pass

    _VIPDOC_MT[minute] = (sig, out)
    return out


def invalidate_vipdoc_mtime_cache() -> None:
    _VIPDOC_MT.clear()


def list_vipdoc_codes(*, minute: bool = False) -> list[str]:
    return sorted(vipdoc_mtime_index(minute=minute).keys())


def _read_daily_file(fp: Path) -> pd.DataFrame | None:
    reader = MooTdxDailyBarReader()
    try:
        if fp.stem.lower().startswith("bj"):
            coef = reader.SECURITY_COEFFICIENT["SZ_A_STOCK"]
            rows = [reader._df_convert(row, coef) for row in reader.parse_data_by_file(str(fp))]
            if not rows:
                return None
            df = pd.DataFrame(
                rows,
                columns=["date", "open", "high", "low", "close", "amount", "volume"],
            )
            df.index = pd.to_datetime(df.date, errors="coerce")
            return df[["open", "high", "low", "close", "amount", "volume"]]
        return reader.get_df(str(fp))
    except Exception:
        return None


def fetch_daily(code: str) -> pd.DataFrame | None:
    fp = vipdoc_file(code, kind="lday")
    if fp is None:
        return None
    raw = _read_daily_file(fp)
    return from_tdx_ohlc(raw, minute=False, source="tdx_vipdoc")


def fetch_minute(code: str, period: str = "1m") -> pd.DataFrame | None:
    if period != "1m":
        from sources.minute_resample import resample_from_1m

        base = fetch_minute(code, "1m")
        return resample_from_1m(base, period) if base is not None else None
    fp = vipdoc_file(code, kind="minline")
    if fp is None:
        return None
    try:
        reader = TdxLCMinBarReader() if fp.suffix.lower() == ".lc1" else TdxMinBarReader()
        raw = reader.get_df(str(fp))
    except Exception:
        return None
    return from_tdx_ohlc(raw, minute=True, source="tdx_vipdoc")


def file_mtime(code: str, *, minute: bool) -> float:
    return vipdoc_mtime_index(minute=minute).get(normalize_code(code), 0.0)
