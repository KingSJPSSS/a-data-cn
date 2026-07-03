"""K 线日期规范化（展示 / 入库）。"""
from __future__ import annotations

import pandas as pd


def format_bar_date(val) -> str:
    """meta 或表格中的 date → YYYY-MM-DD（或带时间的分钟线）。"""
    if val is None:
        return "—"
    s = str(val).strip()
    if not s or s in ("—", "nan", "NaT", "None"):
        return "—"
    # 已是标准日期/时间字符串（占 meta 绝大多数）——避免逐行 pd.to_datetime
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        if len(s) == 10:
            return s
        if " " in s or "T" in s:
            return s.replace("T", " ")[:19]
        return s[:10]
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
    """将 date 列统一为 YYYY-MM-DD（支持标准日期字符串与 Unix 秒级时间戳混存）。"""
    raw = series.astype(str).str.strip()
    raw = raw.replace({"": pd.NA, "nan": pd.NA, "None": pd.NA, "NaT": pd.NA})
    dt = pd.to_datetime(raw, errors="coerce")
    num = pd.to_numeric(raw, errors="coerce")
    dt_num = pd.to_datetime(num, unit="s", errors="coerce")
    out = dt.fillna(dt_num)
    if out.isna().all():
        return raw
    return out.dt.strftime("%Y-%m-%d")


def normalize_minute_date_series(series: pd.Series) -> pd.Series:
    """分钟 K date 列：保留 YYYY-MM-DD HH:MM:SS，禁止截成纯日期。"""
    raw = series.astype(str).str.strip()
    raw = raw.replace({"": pd.NA, "nan": pd.NA, "None": pd.NA, "NaT": pd.NA})
    dt = pd.to_datetime(raw, errors="coerce")
    num = pd.to_numeric(raw, errors="coerce")
    dt_num = pd.to_datetime(num, unit="s", errors="coerce")
    out = dt.fillna(dt_num)
    if out.isna().all():
        return raw
    return out.dt.strftime("%Y-%m-%d %H:%M:%S")
