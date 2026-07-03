"""各数据源日 K → 统一落盘格式（列、日期、无效行）。"""
from __future__ import annotations

from datetime import date

import pandas as pd

from config.settings import ADJUST
from storage.date_util import normalize_date_series, normalize_minute_date_series
from providers.kline_request import parse_date_text

DAILY_COLUMNS = ("date", "open", "high", "low", "close", "volume", "source", "adjust")
MINUTE_COLUMNS = DAILY_COLUMNS

_SOURCE_ADJUST = {
    "tdx_vipdoc": ADJUST,
    "tdx_online": ADJUST,
    "tickflow": ADJUST,
    "mootdx": ADJUST,
    "eastmoney": "forward_em",
    "baidu": "eastmoney_style",
}


def normalize_daily_df(df: pd.DataFrame | None, source: str) -> pd.DataFrame | None:
    """统一日线 schema，丢弃无效/未来日期。"""
    if df is None or len(df) == 0:
        return None
    out = df.copy()
    if "date" not in out.columns:
        return None
    out["date"] = normalize_date_series(out["date"])
    out = out[out["date"].notna() & (out["date"].astype(str).str.strip() != "")]
    today = date.today()
    keep_mask = []
    for d in out["date"]:
        parsed = parse_date_text(str(d))
        keep_mask.append(parsed is not None and parsed <= today)
    out = out[keep_mask]
    if len(out) == 0:
        return None
    for col in ("open", "high", "low", "close", "volume"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    out["source"] = source
    out["adjust"] = _SOURCE_ADJUST.get(source, ADJUST)
    out = out.dropna(subset=["close"])
    out = (
        out.sort_values("date")
        .drop_duplicates(subset=["date"], keep="last")
        .reset_index(drop=True)
    )
    cols = [c for c in DAILY_COLUMNS if c in out.columns]
    return out[cols]


def normalize_minute_df(df: pd.DataFrame | None, source: str) -> pd.DataFrame | None:
    """统一分钟 K schema（date 含时分秒），丢弃无效/未来 bar。"""
    if df is None or len(df) == 0:
        return None
    out = df.copy()
    if "date" not in out.columns:
        return None
    out["date"] = normalize_minute_date_series(out["date"])
    out = out[out["date"].notna() & (out["date"].astype(str).str.strip() != "")]
    now = pd.Timestamp.now()
    dts = pd.to_datetime(out["date"], errors="coerce")
    out = out.loc[dts.notna() & (dts <= now)].copy()
    if len(out) == 0:
        return None
    for col in ("open", "high", "low", "close", "volume"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    out["source"] = source
    out["adjust"] = _SOURCE_ADJUST.get(source.split("_")[0], ADJUST)
    out = out.dropna(subset=["close"])
    out = (
        out.sort_values("date")
        .drop_duplicates(subset=["date"], keep="last")
        .reset_index(drop=True)
    )
    cols = [c for c in MINUTE_COLUMNS if c in out.columns]
    return out[cols]
