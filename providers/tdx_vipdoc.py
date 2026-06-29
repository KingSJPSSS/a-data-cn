"""通达信本地 vipdoc 读取（mootdx Reader）。"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import pandas as pd

from config.settings import TDXDIR
from providers.symbols import normalize_code

CSV_COLS = ["date", "open", "high", "low", "close", "volume"]


def resolve_tdxdir() -> Path | None:
    raw = os.environ.get("TDXDIR") or TDXDIR
    if not raw:
        return None
    p = Path(str(raw))
    return p if p.is_dir() else None


@lru_cache(maxsize=1)
def vipdoc_summary() -> dict:
    """扫描 vipdoc 目录，供 UI 展示本地数据是否就绪。"""
    root = resolve_tdxdir()
    if root is None:
        return {
            "configured": False,
            "path": str(TDXDIR or ""),
            "ready": False,
            "lday_files": 0,
            "minline_files": 0,
            "hint": "未配置或目录不存在",
        }
    vipdoc = root / "vipdoc"
    lday = minline = 0
    if vipdoc.is_dir():
        for market in ("sh", "sz", "bj"):
            for sub, counter in (("lday", "lday"), ("minline", "minline")):
                d = vipdoc / market / sub
                if d.is_dir():
                    n = sum(1 for _ in d.glob("*"))
                    if counter == "lday":
                        lday += n
                    else:
                        minline += n
    ready = lday > 0 or minline > 0
    hint = "已就绪" if ready else "目录存在，请在通达信执行「盘后数据下载」"
    return {
        "configured": True,
        "path": str(root),
        "ready": ready,
        "lday_files": lday,
        "minline_files": minline,
        "hint": hint,
    }


def _reader():
    root = resolve_tdxdir()
    if root is None:
        return None
    from mootdx.reader import Reader

    return Reader.factory(market="std", tdxdir=str(root))


def _to_standard(raw: pd.DataFrame | None, *, daily: bool = False) -> pd.DataFrame | None:
    if raw is None:
        return None
    if not isinstance(raw, pd.DataFrame) or raw.empty:
        return None

    df = raw.copy()
    if "datetime" in df.columns:
        dt = pd.to_datetime(df["datetime"])
    elif "date" in df.columns:
        dt = pd.to_datetime(df["date"])
    elif isinstance(df.index, pd.DatetimeIndex):
        dt = pd.to_datetime(df.index)
        df = df.reset_index(drop=True)
    else:
        first = df.columns[0]
        dt = pd.to_datetime(df[first])
        df = df.drop(columns=[first], errors="ignore")

    fmt = "%Y-%m-%d" if daily else "%Y-%m-%d %H:%M:%S"
    out = pd.DataFrame(
        {
            "date": dt.dt.strftime(fmt),
            "open": df["open"],
            "high": df["high"],
            "low": df["low"],
            "close": df["close"],
            "volume": df["volume"] if "volume" in df.columns else df.get("vol", 0),
        }
    )
    return out.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)


def has_local_minute(code: str, period: str) -> bool:
    r = _reader()
    if r is None:
        return False
    c = normalize_code(code)
    if period == "5m":
        return r.find_path(symbol=c, subdir="fzline", suffix=["lc5", "5"]) is not None
    if period == "1m":
        return r.find_path(symbol=c, subdir="minline", suffix=["lc1", "1"]) is not None
    return r.find_path(symbol=c, subdir="minline", suffix=["lc1", "1"]) is not None


def fetch_daily_vipdoc(code: str) -> pd.DataFrame | None:
    r = _reader()
    if r is None:
        return None
    try:
        raw = r.daily(symbol=normalize_code(code))
    except Exception:
        return None
    return _to_standard(raw, daily=True)


def fetch_minute_vipdoc(
    code: str,
    period: str,
    *,
    start_date=None,
    end_date=None,
    bars: int | None = None,
    full: bool = False,
) -> pd.DataFrame | None:
    r = _reader()
    if r is None:
        return None
    c = normalize_code(code)
    try:
        if period == "5m" and has_local_minute(c, "5m"):
            raw = r.minute(c, suffix=5)
            df = _to_standard(raw)
        else:
            raw = r.minute(c, suffix=1)
            df = _to_standard(raw)
            if df is not None and period != "1m":
                from providers.minute_bars import resample_from_1m

                df = resample_from_1m(df, period)  # type: ignore[arg-type]
    except Exception:
        return None

    if df is None or len(df) == 0:
        return None

    if start_date or end_date:
        dts = pd.to_datetime(df["date"])
        if start_date:
            df = df[dts >= pd.Timestamp(start_date)]
        if end_date:
            df = df[dts <= pd.Timestamp(end_date) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)]
    elif not full and bars and bars < len(df):
        df = df.iloc[-bars:]

    return df.reset_index(drop=True) if len(df) else None
