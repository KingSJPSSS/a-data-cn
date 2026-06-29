"""a-stock-data 同源逻辑 — 降级备用（百度日 K / mootdx）。"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd
import requests

from config.settings import ADJUST
from providers.symbols import normalize_code

logger = logging.getLogger(__name__)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def fetch_daily_baidu(code: str) -> pd.DataFrame | None:
    """百度股市通日 K（备用 1）。"""
    c = normalize_code(code)
    url = "https://finance.pae.baidu.com/selfselect/getstockquotation"
    params = {
        "all": "1",
        "isStock": "true",
        "newFormat": "1",
        "group": "quotation_kline_ab",
        "finClientType": "pc",
        "code": c,
        "ktype": "1",
    }
    headers = {
        "User-Agent": UA,
        "Accept": "application/vnd.finance-web.v1+json",
        "Origin": "https://gushitong.baidu.com",
        "Referer": "https://gushitong.baidu.com/",
    }
    try:
        r = requests.get(url, params=params, headers=headers, timeout=15)
        d = r.json()
        md = d.get("Result", {}).get("newMarketData", {})
        keys = md.get("keys", [])
        raw = md.get("marketData", "")
        if not raw:
            return None
        rows = []
        for line in raw.split(";"):
            if not line.strip():
                continue
            parts = line.split(",")
            if len(parts) < 6:
                continue
            row = dict(zip(keys, parts)) if keys else {}
            if not row:
                row = {
                    "date": parts[0],
                    "open": parts[1],
                    "close": parts[2],
                    "high": parts[3],
                    "low": parts[4],
                    "volume": parts[5],
                }
            rows.append(row)
        if not rows:
            return None
        df = pd.DataFrame(rows)
        time_col = next((k for k in df.columns if "time" in k.lower()), df.columns[0])
        df = df.rename(
            columns={
                time_col: "date",
                "open": "open",
                "close": "close",
                "high": "high",
                "low": "low",
                "volume": "volume",
            }
        )
        for col in ("open", "high", "low", "close", "volume"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        from storage.date_util import normalize_date_series

        df["date"] = normalize_date_series(df["date"])
        df["source"] = "baidu"
        df["adjust"] = "eastmoney_style"  # 百度展示通常与东财一致
        keep = [c for c in ("date", "open", "high", "low", "close", "volume", "source", "adjust") if c in df.columns]
        return df[keep].dropna(subset=["close"])
    except Exception as e:
        logger.warning("百度日K %s 失败: %s", c, e)
        return None


def fetch_daily_mootdx(code: str, offset: int = 800) -> pd.DataFrame | None:
    """mootdx 日 K（备用 2）。"""
    c = normalize_code(code)
    try:
        from mootdx.quotes import Quotes

        client = Quotes.factory(market="std", multithread=True, heartbeat=True)
        df = client.bars(symbol=c, frequency=9, offset=offset)
        if df is None or len(df) == 0:
            return None
        out = pd.DataFrame(
            {
                "date": pd.to_datetime(df["datetime"]).dt.strftime("%Y-%m-%d"),
                "open": df["open"],
                "high": df["high"],
                "low": df["low"],
                "close": df["close"],
                "volume": df["vol"],
            }
        )
        out["source"] = "mootdx"
        out["adjust"] = ADJUST
        return out
    except Exception as e:
        logger.warning("mootdx 日K %s 失败: %s", c, e)
        return None


def fetch_daily(code: str) -> pd.DataFrame | None:
    """a-stock 降级链：百度 → mootdx。"""
    df = fetch_daily_baidu(code)
    if df is not None and len(df) > 0:
        return df
    return fetch_daily_mootdx(code)


def fetch_minute_mootdx(
    code: str,
    *,
    bars: int = 800,
    full: bool = False,
    start_date: date | None = None,
    end_date: date | None = None,
) -> pd.DataFrame | None:
    """
    1 分钟 K（mootdx；TickFlow 免费档无分钟线）。
    start 从最新往历史翻页，每页最多 800 根。
    """
    c = normalize_code(code)
    page_size = 800
    target = 20000 if full else min(max(bars, 1), MAX_MINUTE_BARS)
    chunks: list[pd.DataFrame] = []
    start_pos = 0

    try:
        from mootdx.quotes import Quotes

        client = Quotes.factory(market="std", multithread=True, heartbeat=True)
        while start_pos < target:
            batch = min(page_size, target - start_pos)
            df = client.bars(symbol=c, frequency="1m", start=start_pos, offset=batch)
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
        out = out.drop_duplicates(subset=["date"], keep="last").sort_values("date")

        if start_date or end_date:
            dts = pd.to_datetime(out["date"])
            if start_date:
                out = out[dts >= pd.Timestamp(start_date)]
            if end_date:
                out = out[dts <= pd.Timestamp(end_date) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)]
        elif not full and bars < len(out):
            out = out.iloc[-bars:]

        if len(out) == 0:
            return None
        out["source"] = "mootdx"
        out["adjust"] = ADJUST
        return out.reset_index(drop=True)
    except Exception as e:
        logger.warning("mootdx 分钟K %s 失败: %s", c, e)
        return None


# 分钟线单次分页上限；全量/最近 N 根会多页拼接
MAX_MINUTE_BARS = 10000
