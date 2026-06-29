"""日 K 拉取请求参数（试拉 / 批量共用）。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

import pandas as pd

Period = Literal["1d", "1w", "1M", "1m", "5m", "15m", "30m", "60m"]
Mode = Literal["count", "range", "full"]

# TickFlow 单次最多 10000 根
MAX_BARS = 10000

PERIOD_LABELS = {
    "1d": "日线",
    "1w": "周线",
    "1M": "月线",
    "1m": "1 分钟",
    "5m": "5 分钟",
    "15m": "15 分钟",
    "30m": "30 分钟",
    "60m": "60 分钟",
}

MODE_LABELS = {
    "count": "按根数",
    "range": "按日期范围",
    "full": "全量拉取",
}

RANGE_PRESETS = {
    "近 1 个月": 30,
    "近 3 个月": 90,
    "近 6 个月": 180,
    "近 1 年": 365,
    "近 3 年": 365 * 3,
    "近 5 年": 365 * 5,
    "近 10 年": 365 * 10,
}


@dataclass
class KlineRequest:
    code: str
    period: Period = "1d"
    mode: Mode = "count"
    count: int = 120
    start_date: date | None = None
    end_date: date | None = None

    def effective_count(self) -> int:
        if self.mode == "full":
            return MAX_BARS
        if self.mode == "count":
            return min(max(self.count, 1), MAX_BARS)
        return MAX_BARS

    def resolved_dates(self) -> tuple[date | None, date | None]:
        today = date.today()
        if self.mode == "count":
            return None, None
        if self.mode == "full":
            return None, today
        return self.start_date, self.end_date or today

    def describe(self) -> str:
        pl = PERIOD_LABELS.get(self.period, self.period)
        if self.mode == "count":
            return f"{pl} · 最近 {self.count} 根"
        if self.mode == "full":
            return f"{pl} · 全量（自动分页直至最早历史）"
        s, e = self.resolved_dates()
        return f"{pl} · {s} ~ {e}"


def date_to_ms(d: date, *, end: bool = False) -> int:
    dt = datetime.combine(d, datetime.max.time() if end else datetime.min.time())
    return int(dt.timestamp() * 1000)


def filter_df_by_range(df: pd.DataFrame, start: date | None, end: date | None) -> pd.DataFrame:
    if df is None or len(df) == 0 or "date" not in df.columns:
        return df
    from storage.date_util import series_to_datetimes

    out = df.copy()
    out["_d"] = series_to_datetimes(out["date"])
    if start is not None:
        out = out[out["_d"] >= pd.Timestamp(start)]
    if end is not None:
        out = out[out["_d"] <= pd.Timestamp(end)]
    out = out.dropna(subset=["_d"])
    return out.drop(columns=["_d"], errors="ignore")


def preset_to_dates(preset: str, end: date | None = None) -> tuple[date, date]:
    end = end or date.today()
    days = RANGE_PRESETS.get(preset, 365)
    start = end - timedelta(days=days)
    return start, end


def parse_date_text(text: str) -> date | None:
    """解析 YYYY-MM-DD / YYYY/MM/DD / YYYYMMDD。"""
    s = (text or "").strip()
    if not s:
        return None
    s = s.replace("/", "-").replace(".", "-")
    if len(s) == 8 and s.isdigit():
        s = f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    try:
        ts = pd.to_datetime(s, errors="coerce")
        if pd.isna(ts):
            return None
        return ts.date()
    except Exception:
        return None


def max_span_days(period: str) -> int:
    """按周期估算「约 MAX_BARS 根」对应的日历跨度（用于截断用户输入范围）。"""
    if period == "1d":
        return int(MAX_BARS * 1.45)
    bars_per_day = {"1m": 240, "5m": 48, "15m": 16, "30m": 8, "60m": 4}.get(period, 240)
    return max(30, int(MAX_BARS / max(bars_per_day, 1)) + 10)


def build_request_from_dates(
    code: str,
    period: str,
    start_text: str,
    end_text: str,
) -> tuple[KlineRequest, str]:
    """
    根据用户输入构造下载请求。
    起止皆空 → 全量；超出约 MAX_BARS 根时自动把起始日往前收至可下载上限。
    返回 (request, 说明文案)。
    """
    start = parse_date_text(start_text)
    end = parse_date_text(end_text)
    notes: list[str] = []

    if start is None and end is None:
        return (
            KlineRequest(code=code, period=period, mode="full"),  # type: ignore[arg-type]
            "起止留空 → 全量历史",
        )

    if end is None:
        end = date.today()
        if end_text.strip():
            return (
                KlineRequest(code=code, period=period, mode="count", count=MAX_BARS),
                "结束日期无效，已按最近 10000 根处理",
            )

    if start is None:
        span = max_span_days(period)
        start = end - timedelta(days=span - 1)
        notes.append(f"未填起始 → 自 {start} 起（约 {MAX_BARS} 根上限）")

    if start > end:
        start, end = end, start
        notes.append("起止已对调")

    span_days = (end - start).days + 1
    limit_days = max_span_days(period)
    if span_days > limit_days:
        start = end - timedelta(days=limit_days - 1)
        notes.append(f"范围超出约 {MAX_BARS} 根，起始已调整为 {start}")

    req = KlineRequest(
        code=code,
        period=period,  # type: ignore[arg-type]
        mode="range",
        start_date=start,
        end_date=end,
    )
    note = "；".join(notes) if notes else req.describe()
    return req, note
