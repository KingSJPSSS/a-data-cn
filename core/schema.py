"""通达信 vipdoc → 统一落盘标准。"""
from __future__ import annotations

from datetime import date

import pandas as pd

CANONICAL_COLS = ("date", "open", "high", "low", "close", "volume", "source", "adjust")
ADJUST_TDX = "tdx_native"


def _dt_index_to_str(dt: pd.DatetimeIndex, *, minute: bool) -> pd.Series:
    fmt = "%Y-%m-%d %H:%M:%S" if minute else "%Y-%m-%d"
    return pd.Series(dt.strftime(fmt))


def from_tdx_ohlc(raw: pd.DataFrame | None, *, minute: bool, source: str = "tdx_vipdoc") -> pd.DataFrame | None:
    """mootdx/tdxpy Reader 输出 → 标准 DataFrame。"""
    if raw is None or not isinstance(raw, pd.DataFrame) or raw.empty:
        return None

    df = raw.copy()
    if isinstance(df.index, pd.DatetimeIndex):
        vol_col = df["volume"] if "volume" in df.columns else df.get("vol", 0)
        out = pd.DataFrame(
            {
                "date": _dt_index_to_str(df.index, minute=minute).values,
                "open": pd.to_numeric(df["open"].values, errors="coerce"),
                "high": pd.to_numeric(df["high"].values, errors="coerce"),
                "low": pd.to_numeric(df["low"].values, errors="coerce"),
                "close": pd.to_numeric(df["close"].values, errors="coerce"),
                "volume": pd.to_numeric(vol_col.values if hasattr(vol_col, "values") else vol_col, errors="coerce"),
            }
        )
    elif "datetime" in df.columns:
        dt = pd.to_datetime(df["datetime"], errors="coerce")
        fmt = "%Y-%m-%d %H:%M:%S" if minute else "%Y-%m-%d"
        out = pd.DataFrame(
            {
                "date": dt.dt.strftime(fmt),
                "open": pd.to_numeric(df["open"], errors="coerce"),
                "high": pd.to_numeric(df["high"], errors="coerce"),
                "low": pd.to_numeric(df["low"], errors="coerce"),
                "close": pd.to_numeric(df["close"], errors="coerce"),
                "volume": pd.to_numeric(df.get("volume", df.get("vol", 0)), errors="coerce"),
            }
        )
    else:
        return None

    out["source"] = source
    out["adjust"] = ADJUST_TDX
    out = out.dropna(subset=["close"])
    out = out[out["date"].astype(str).str.strip() != ""]
    today = pd.Timestamp.now()
    dts = pd.to_datetime(out["date"], errors="coerce")
    out = out.loc[dts.notna() & (dts <= today)].copy()
    if out.empty:
        return None
    out = out.sort_values("date").drop_duplicates(subset=["date"], keep="last").reset_index(drop=True)
    return out[list(CANONICAL_COLS)]


def merge_frames(
    old: pd.DataFrame | None,
    new: pd.DataFrame,
    *,
    tdx_wins: bool = True,
) -> pd.DataFrame:
    """合并：重叠 date 默认保留 new（TDX）。"""
    if old is None or old.empty:
        return new.copy()
    if new is None or new.empty:
        return old.copy()
    combined = pd.concat([old, new], ignore_index=True)
    keep = "last" if tdx_wins else "first"
    return (
        combined.sort_values("date")
        .drop_duplicates(subset=["date"], keep=keep)
        .reset_index(drop=True)
    )


def trading_days_covered(df: pd.DataFrame, *, minute: bool) -> int:
    if df is None or df.empty:
        return 0
    s = df["date"].astype(str)
    if minute:
        return s.str[:10].nunique()
    return len(s)
