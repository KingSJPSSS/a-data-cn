"""分钟线：探测 mootdx 上游周期、拉取、1 分钟合成（参考 TqSdk dur_sec 思路）。"""
from __future__ import annotations

import logging
from datetime import date
from functools import lru_cache
from typing import Literal

import pandas as pd

from config.user_prefs import minute_use_mootdx, minute_use_vipdoc
from providers.a_stock_provider import MAX_MINUTE_BARS
from providers.symbols import normalize_code
from providers.tdx_vipdoc import fetch_minute_vipdoc, has_local_minute, resolve_tdxdir

logger = logging.getLogger(__name__)

MinutePeriod = Literal["1m", "5m", "15m", "30m", "60m"]

# mootdx frequency 字符串
MOOTDX_FREQ: dict[MinutePeriod, str] = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "60m": "1h",
}

RESAMPLE_RULE: dict[MinutePeriod, str] = {
    "1m": "1min",
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "60m": "60min",
}

PERIOD_LABELS: dict[MinutePeriod, str] = {
    "1m": "1 分钟",
    "5m": "5 分钟",
    "15m": "15 分钟",
    "30m": "30 分钟",
    "60m": "60 分钟",
}

ALL_MINUTE_PERIODS: list[MinutePeriod] = ["1m", "5m", "15m", "30m", "60m"]
DERIVED_MINUTE_PERIODS: tuple[MinutePeriod, ...] = ("5m", "15m", "30m", "60m")


def _client():
    from mootdx.quotes import Quotes

    return Quotes.factory(market="std", multithread=True, heartbeat=True)


def _fetch_native_impl(
    code: str, freq: str, *, bars: int = 800, full: bool = False
) -> pd.DataFrame | None:
    c = normalize_code(code)
    page_size = 800
    target = 20000 if full else min(max(bars, 1), MAX_MINUTE_BARS)
    chunks: list[pd.DataFrame] = []
    start_pos = 0
    client = _client()
    while start_pos < target:
        batch = min(page_size, target - start_pos)
        df = client.bars(symbol=c, frequency=freq, start=start_pos, offset=batch)
        if df is None or len(df) == 0:
            break
        chunks.append(df)
        got = len(df)
        start_pos += got
        if got < batch:
            break
    if not chunks:
        return None
    raw = pd.concat(chunks, ignore_index=True)
    dt = pd.to_datetime(raw["datetime"])
    out = pd.DataFrame(
        {
            "date": dt.dt.strftime("%Y-%m-%d %H:%M:%S"),
            "open": raw["open"],
            "high": raw["high"],
            "low": raw["low"],
            "close": raw["close"],
            "volume": raw["vol"],
        }
    )
    return out.drop_duplicates(subset=["date"], keep="last").sort_values("date")


def _fetch_native(code: str, freq: str, *, bars: int = 800, full: bool = False) -> pd.DataFrame | None:
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout

    from config.settings import MOOTDX_FETCH_TIMEOUT
    from jobs.rate_control import mootdx_gate

    mootdx_gate.wait()
    timeout = max(15.0, float(MOOTDX_FETCH_TIMEOUT))
    with ThreadPoolExecutor(max_workers=1) as ex:
        fut = ex.submit(_fetch_native_impl, code, freq, bars=bars, full=full)
        try:
            return fut.result(timeout=timeout)
        except FuturesTimeout:
            logger.warning("mootdx 拉取超时 %s %s (>%ss)", code, freq, int(timeout))
            return None
        except Exception as e:
            logger.warning("mootdx 拉取失败 %s %s: %s", code, freq, e)
            return None


def _filter_range(
    df: pd.DataFrame,
    *,
    start_date: date | None,
    end_date: date | None,
    bars: int | None,
    full: bool,
) -> pd.DataFrame:
    out = df
    if start_date or end_date:
        dts = pd.to_datetime(out["date"])
        if start_date:
            out = out[dts >= pd.Timestamp(start_date)]
        if end_date:
            out = out[dts <= pd.Timestamp(end_date) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)]
    elif not full and bars and bars < len(out):
        out = out.iloc[-bars:]
    return out.reset_index(drop=True)


def resample_from_1m(df: pd.DataFrame, period: MinutePeriod) -> pd.DataFrame:
    """由 1m OHLCV 聚合更高周期（左闭左标，与常见行情软件一致）。"""
    if period == "1m":
        return df
    if df is None or len(df) == 0:
        return df
    tmp = df.copy()
    tmp["_dt"] = pd.to_datetime(tmp["date"], errors="coerce")
    tmp = tmp.dropna(subset=["_dt"]).set_index("_dt").sort_index()
    if len(tmp) == 0:
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    rule = RESAMPLE_RULE[period]
    agg = tmp.resample(rule, label="left", closed="left").agg(
        {
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        }
    )
    agg = agg.dropna(subset=["open"]).reset_index()
    agg["date"] = agg["_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
    out = agg[["date", "open", "high", "low", "close", "volume"]]
    for col in ("open", "high", "low", "close", "volume"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.dropna(subset=["close"])


@lru_cache(maxsize=128)
def probe_upstream_periods(code: str) -> dict[str, str]:
    """
    探测分钟周期来源。
    返回值：period -> '本地vipdoc' | '上游' | '1分钟合成'
    """
    c = normalize_code(code)
    out: dict[str, str] = {}

    if resolve_tdxdir() is not None:
        for p in ALL_MINUTE_PERIODS:
            if has_local_minute(c, p):  # type: ignore[arg-type]
                if p in ("1m", "5m"):
                    out[p] = "本地vipdoc"
                elif has_local_minute(c, "1m"):
                    out[p] = "本地1m合成"
                else:
                    out[p] = "—"
            else:
                out[p] = "—"
        if any(v.startswith("本地") for v in out.values()):
            return out

    native: set[str] = set()
    try:
        client = _client()
        for period, freq in MOOTDX_FREQ.items():
            try:
                df = client.bars(symbol=c, frequency=freq, start=0, offset=3)
                if df is not None and len(df) > 0:
                    native.add(period)
            except Exception:
                continue
    except Exception:
        pass

    for p in ALL_MINUTE_PERIODS:
        out[p] = "上游" if p in native else "1分钟合成"
    if "1m" not in native and native:
        out["1m"] = "1分钟合成"
    return out


def fetch_minute_bars(
    code: str,
    period: MinutePeriod = "1m",
    *,
    bars: int = 800,
    full: bool = False,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[pd.DataFrame | None, str | None]:
    """拉取分钟 K；优先本地 vipdoc，否则在线 mootdx / 1 分钟合成。"""
    probe = probe_upstream_periods(code)

    if (
        minute_use_vipdoc()
        and resolve_tdxdir() is not None
        and probe.get(period, "").startswith("本地")
    ):
        df_local = fetch_minute_vipdoc(
            code,
            period,
            start_date=start_date,
            end_date=end_date,
            bars=bars,
            full=full,
        )
        if df_local is not None and len(df_local) > 0:
            df_local = df_local.copy()
            tag = "vipdoc" if period in ("1m", "5m") else "vipdoc_1m合成"
            df_local["source"] = tag
            return df_local, tag

    if not minute_use_mootdx():
        return None, None

    source_tag = "mootdx"

    if probe.get(period) == "上游":
        df = _fetch_native(code, MOOTDX_FREQ[period], bars=bars, full=full)
        if df is not None and len(df) > 0:
            df = _filter_range(df, start_date=start_date, end_date=end_date, bars=bars, full=full)
            if len(df) > 0:
                df["source"] = source_tag
                return df, source_tag

    # 合成路径：先拉 1m
    need = bars
    if period != "1m":
        mult = {"5m": 5, "15m": 15, "30m": 30, "60m": 60}[period]
        need = min(MAX_MINUTE_BARS, bars * mult) if not full else MAX_MINUTE_BARS
    df1 = _fetch_native(code, "1m", bars=need, full=full)
    if df1 is None or len(df1) == 0:
        return None, None
    df1 = _filter_range(df1, start_date=start_date, end_date=end_date, bars=need, full=full)
    if len(df1) == 0:
        return None, None
    out = resample_from_1m(df1, period)
    if not full and bars and len(out) > bars:
        out = out.iloc[-bars:]
    out = out.copy()
    out["source"] = "mootdx_1m合成" if period != "1m" else "mootdx"
    tag = "mootdx_1m合成" if period != "1m" else "mootdx"
    return out.reset_index(drop=True), tag
