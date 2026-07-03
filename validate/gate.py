"""入库前 Gate。"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core.schema import trading_days_covered
from core.symbols import is_bse, normalize_code

MINUTE_MIN_DAYS_HS = 20
MINUTE_MIN_DAYS_BSE = 15
MINUTE_MIN_ROWS = 3000


@dataclass
class GateResult:
    ok: bool
    reason: str = ""


def gate_daily(code: str, df: pd.DataFrame | None) -> GateResult:
    if df is None or df.empty:
        return GateResult(False, "无数据")
    if df["close"].isna().any():
        return GateResult(False, "close 含空")
    if "high" in df.columns and "low" in df.columns:
        if (df["high"] < df["low"]).any():
            return GateResult(False, "高低价倒挂")
    return GateResult(True)


def gate_minute(
    code: str,
    df: pd.DataFrame | None,
    *,
    full_import: bool = False,
    allow_shallow_vipdoc: bool = False,
) -> GateResult:
    if df is None or df.empty:
        return GateResult(False, "无数据")
    c = normalize_code(code)
    src = str(df["source"].iloc[0]) if "source" in df.columns and len(df) else ""
    dates = df["date"].astype(str)
    if not dates.str.contains(":").any():
        return GateResult(False, "分钟 date 无时分秒")
    rows = len(df)
    if "tencent" in src and rows < 240:
        return GateResult(False, "腾讯仅当日分时，不足以入库")
    days = trading_days_covered(df, minute=True)
    if is_bse(c):
        if "tencent" in src and days < 5:
            return GateResult(False, "北交所腾讯浅历史")
        if full_import and not allow_shallow_vipdoc:
            if days < MINUTE_MIN_DAYS_BSE and rows < MINUTE_MIN_ROWS:
                return GateResult(False, f"北交所 1m 覆盖仅 {days} 日")
    else:
        if full_import and not allow_shallow_vipdoc:
            if days < MINUTE_MIN_DAYS_HS and rows < MINUTE_MIN_ROWS:
                return GateResult(False, f"1m 覆盖仅 {days} 日")
    if (df["high"] < df["low"]).any():
        return GateResult(False, "高低价倒挂")
    return GateResult(True)
