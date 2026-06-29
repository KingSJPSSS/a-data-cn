"""TickFlow 免费服务 — HTTP 直连。"""
from __future__ import annotations

import logging
import time

import pandas as pd
import requests

from config.settings import ADJUST, TICKFLOW_FREE_BASE
from providers.kline_request import MAX_BARS, KlineRequest, date_to_ms
from providers.symbols import from_tickflow_symbol, to_tickflow_symbol

logger = logging.getLogger(__name__)
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "A_data/1.0"})


def _get(path: str, params: dict, *, retries: int = 4) -> dict | None:
    url = f"{TICKFLOW_FREE_BASE.rstrip('/')}{path}"
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            r = SESSION.get(url, params=params, timeout=90)
            if r.status_code == 429:
                wait = min(2.0 * (2**attempt), 30.0)
                logger.warning("TickFlow 429，%ss 后重试 (%s)", wait, path)
                time.sleep(wait)
                continue
            r.raise_for_status()
            body = r.json()
            if body.get("code") not in (0, None) and body.get("success") is False:
                logger.warning("TickFlow API error: %s", body)
                return None
            return body.get("data")
        except Exception as e:
            last_err = e
            if attempt + 1 < retries:
                time.sleep(min(1.5 * (attempt + 1), 8.0))
                continue
            logger.warning("TickFlow HTTP %s 失败: %s", path, e)
    if last_err is not None and retries <= 1:
        logger.warning("TickFlow HTTP %s 失败: %s", path, last_err)
    return None


def _compact_to_df(data: dict, source: str = "tickflow") -> pd.DataFrame | None:
    if not data or not data.get("timestamp"):
        return None
    n = len(data["timestamp"])
    dates = [pd.to_datetime(ts, unit="ms").strftime("%Y-%m-%d") for ts in data["timestamp"]]
    df = pd.DataFrame(
        {
            "date": dates,
            "open": data.get("open", [None] * n),
            "high": data.get("high", [None] * n),
            "low": data.get("low", [None] * n),
            "close": data.get("close", [None] * n),
            "volume": data.get("volume", [None] * n),
        }
    )
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["source"] = source
    df["adjust"] = ADJUST
    return df.dropna(subset=["close"])


def _merge_dfs(dfs: list[pd.DataFrame]) -> pd.DataFrame:
    out = pd.concat(dfs, ignore_index=True)
    out = out.sort_values("date").drop_duplicates(subset=["date"], keep="last")
    return out.reset_index(drop=True)


def fetch_kline_paginated(
    code: str,
    period: str = "1d",
    *,
    max_rounds: int = 30,
    sleep_sec: float = 0.08,
) -> tuple[pd.DataFrame | None, int]:
    """
    全量分页：每次最多 MAX_BARS 根，用 end_time 向更早历史翻页，直到拿完或无法再取。
    返回 (DataFrame, 请求次数)。
    """
    sym = to_tickflow_symbol(code)
    chunks: list[pd.DataFrame] = []
    end_time_ms: int | None = None

    for _ in range(max_rounds):
        params: dict = {
            "symbol": sym,
            "period": period,
            "adjust": ADJUST,
            "count": MAX_BARS,
        }
        if end_time_ms is not None:
            params["end_time"] = end_time_ms

        data = _get("/v1/klines", params)
        if not data or not data.get("timestamp"):
            break

        df = _compact_to_df(data)
        if df is None or len(df) == 0:
            break

        chunks.append(df)
        ts_list = data["timestamp"]
        earliest_ms = int(min(ts_list))

        if len(ts_list) < MAX_BARS:
            break
        if end_time_ms is not None and earliest_ms >= end_time_ms:
            break

        end_time_ms = earliest_ms - 1
        time.sleep(sleep_sec)

    if not chunks:
        return None, 0
    return _merge_dfs(chunks), len(chunks)


def fetch_kline(req: KlineRequest) -> pd.DataFrame | None:
    if req.mode == "full":
        df, _ = fetch_kline_paginated(req.code, req.period)
        return df

    sym = to_tickflow_symbol(req.code)
    params: dict = {"symbol": sym, "period": req.period, "adjust": ADJUST}
    if req.mode == "range" and req.start_date and req.end_date:
        params["start_time"] = date_to_ms(req.start_date)
        params["end_time"] = date_to_ms(req.end_date, end=True)
    else:
        params["count"] = req.effective_count()
    data = _get("/v1/klines", params)
    return _compact_to_df(data) if data else None


def fetch_daily(code: str, count: int = 10000) -> pd.DataFrame | None:
    return fetch_kline(KlineRequest(code=code, period="1d", mode="count", count=count))


def fetch_daily_batch(codes: list[str], count: int = 10000, period: str = "1d") -> dict[str, pd.DataFrame]:
    from providers.symbols import normalize_code as nc

    symbols = [to_tickflow_symbol(c) for c in codes]
    sym_to_code = {to_tickflow_symbol(c): nc(c) for c in codes}
    out: dict[str, pd.DataFrame] = {}
    if not symbols:
        return out
    data = _get(
        "/v1/klines/batch",
        {"symbols": ",".join(symbols), "period": period, "count": count, "adjust": ADJUST},
    )
    if not data or not isinstance(data, dict):
        return out
    for sym, kline in data.items():
        if isinstance(kline, dict) and kline.get("error"):
            continue
        code = sym_to_code.get(sym, from_tickflow_symbol(sym))
        df = _compact_to_df(kline)
        if df is not None and len(df) > 0:
            out[code] = df
    return out


def list_pool(pool_id: str = "CN_Equity_A") -> list[str]:
    data = _get(f"/v1/universes/{pool_id}", {})
    if not data:
        return []
    syms = data.get("symbols") if isinstance(data, dict) else []
    return [from_tickflow_symbol(str(s)) for s in syms]


def supports_minute() -> bool:
    return False
