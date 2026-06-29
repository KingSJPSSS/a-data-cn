"""K 线日期规范化（展示 / 入库）。"""
from __future__ import annotations

import pandas as pd


def format_bar_date(val) -> str:
    """meta 或表格中的 date → YYYY-MM-DD（或带时间的分钟线）。"""
    if val is None:
        return "—"
    s = str(val).strip()
    if not s or s == "—":
        return "—"
    if s.isdigit():
        ts = int(s)
        if ts > 1_000_000_000_000:
            ts //= 1000
        if ts > 1_000_000_000:
            return pd.to_datetime(ts, unit="s").strftime("%Y-%m-%d")
    try:
        dt = pd.to_datetime(s, errors="coerce")
        if pd.isna(dt):
            return s
        if dt.hour == 0 and dt.minute == 0 and dt.second == 0:
            return dt.strftime("%Y-%m-%d")
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return s


def series_to_datetimes(series: pd.Series) -> pd.Series:
    """将 date 列解析为 datetime（支持 YYYY-MM-DD 与秒级 Unix 字符串/数值）。"""
    raw = series.astype(str).str.strip()
    num = pd.to_numeric(raw, errors="coerce")
    dt = pd.to_datetime(num, unit="s", errors="coerce")
    if dt.isna().mean() > 0.5:
        dt = pd.to_datetime(raw, errors="coerce")
    return dt


def normalize_date_series(series: pd.Series) -> pd.Series:
    """将 date 列统一为可存储的字符串（秒级时间戳或杂乱格式 → 标准日期）。"""
    dt = series_to_datetimes(series)
    if dt.isna().all():
        return series.astype(str).str.strip()
    return dt.dt.strftime("%Y-%m-%d")
