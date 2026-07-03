"""从 1m 派生 5/15/30/60 分钟。"""
from __future__ import annotations

import pandas as pd

RULES = {"5m": "5min", "15m": "15min", "30m": "30min", "60m": "60min"}


def resample_from_1m(df: pd.DataFrame | None, period: str) -> pd.DataFrame | None:
    if df is None or df.empty or period not in RULES:
        return None
    tmp = df.copy()
    tmp["dt"] = pd.to_datetime(tmp["date"], errors="coerce")
    tmp = tmp.dropna(subset=["dt"]).set_index("dt")
    agg = (
        tmp.resample(RULES[period], label="left", closed="left")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        .dropna(subset=["close"])
    )
    if agg.empty:
        return None
    out = agg.reset_index()
    out["date"] = out["dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
    out["source"] = df["source"].iloc[0] if "source" in df.columns else "tdx_vipdoc"
    out["adjust"] = df["adjust"].iloc[0] if "adjust" in df.columns else "tdx_native"
    return out[["date", "open", "high", "low", "close", "volume", "source", "adjust"]]
