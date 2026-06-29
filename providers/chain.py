"""多源降级：按用户偏好顺序尝试 TickFlow / a-stock / 东财。"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import pandas as pd

from config.user_prefs import enabled_daily_chain, is_source_enabled
from providers import a_stock_provider, eastmoney_provider, tickflow_provider
from providers.kline_request import KlineRequest, filter_df_by_range
from providers.symbols import normalize_code

logger = logging.getLogger(__name__)


@dataclass
class FetchResult:
    code: str
    df: pd.DataFrame | None
    source: str | None
    error: str | None = None
    request_desc: str = ""


class KlineChain:
    ORDER = ("tickflow", "a_stock", "eastmoney")

    @classmethod
    def _chain(cls) -> list[str]:
        return enabled_daily_chain()

    @classmethod
    def _apply_range(cls, df: pd.DataFrame | None, req: KlineRequest) -> pd.DataFrame | None:
        if df is None:
            return None
        if req.mode == "range":
            s, e = req.resolved_dates()
            df = filter_df_by_range(df, s, e)
        elif req.mode == "count" and req.period == "1d":
            df = df.tail(req.effective_count())
        return df if df is not None and len(df) > 0 else None

    @classmethod
    def _try_tickflow(cls, req: KlineRequest, c: str, desc: str) -> FetchResult | None:
        if not is_source_enabled("tickflow"):
            return None
        if req.mode == "full":
            df, pages = tickflow_provider.fetch_kline_paginated(c, req.period)
            if df is not None and len(df) > 0:
                return FetchResult(
                    c, df, "tickflow", request_desc=f"{desc} · {pages} 次请求"
                )
        df = tickflow_provider.fetch_kline(req)
        df = cls._apply_range(df, req)
        if df is not None and len(df) > 0:
            return FetchResult(c, df, "tickflow", request_desc=desc)
        return None

    @classmethod
    def _try_a_stock(cls, req: KlineRequest, c: str, desc: str) -> FetchResult | None:
        if not is_source_enabled("a_stock"):
            return None
        df = a_stock_provider.fetch_daily(c)
        df = cls._apply_range(df, req)
        if df is not None and len(df) > 0:
            src = df["source"].iloc[0] if "source" in df.columns else "a_stock"
            return FetchResult(c, df, src, request_desc=desc)
        return None

    @classmethod
    def _try_eastmoney(cls, req: KlineRequest, c: str, desc: str) -> FetchResult | None:
        if not is_source_enabled("eastmoney"):
            return None
        count = 100000 if req.mode == "full" else req.effective_count()
        df = eastmoney_provider.fetch_daily(c, limit=count)
        df = cls._apply_range(df, req)
        if df is not None and len(df) > 0:
            return FetchResult(c, df, "eastmoney", request_desc=desc)
        return None

    _FETCHERS: dict[str, str] = {
        "tickflow": "_try_tickflow",
        "a_stock": "_try_a_stock",
        "eastmoney": "_try_eastmoney",
    }

    @classmethod
    def fetch(cls, req: KlineRequest) -> FetchResult:
        c = normalize_code(req.code)
        req = KlineRequest(
            code=c,
            period=req.period,
            mode=req.mode,
            count=req.count,
            start_date=req.start_date,
            end_date=req.end_date,
        )
        desc = req.describe()

        if req.period in ("1w", "1M"):
            if not is_source_enabled("tickflow"):
                return FetchResult(
                    c,
                    None,
                    None,
                    error=f"{req.period} 仅 TickFlow 支持，但已在设置中禁用",
                    request_desc=desc,
                )
            df = tickflow_provider.fetch_kline(req)
            df = cls._apply_range(df, req)
            if df is not None and len(df) > 0:
                return FetchResult(c, df, "tickflow", request_desc=desc)
            return FetchResult(
                c,
                None,
                None,
                error=f"{req.period} 仅 TickFlow 支持，拉取失败",
                request_desc=desc,
            )

        for src_id in cls._chain():
            method_name = cls._FETCHERS.get(src_id)
            if not method_name:
                continue
            hit = getattr(cls, method_name)(req, c, desc)
            if hit is not None:
                return hit

        return FetchResult(c, None, None, error="全部数据源失败（请检查设置中的源开关）", request_desc=desc)

    @classmethod
    def fetch_daily(cls, code: str, count: int = 10000) -> FetchResult:
        return cls.fetch(KlineRequest(code=code, period="1d", mode="count", count=count))

    @classmethod
    def fetch_daily_batch(cls, codes: list[str], count: int = 10000) -> dict[str, FetchResult]:
        results: dict[str, FetchResult] = {}
        normalized = [normalize_code(c) for c in codes]
        if is_source_enabled("tickflow"):
            batch_hit = tickflow_provider.fetch_daily_batch(normalized, count=count)
            for c in normalized:
                if c in batch_hit:
                    results[c] = FetchResult(c, batch_hit[c], "tickflow")
        missing = [c for c in normalized if c not in results]
        for c in missing:
            results[c] = cls.fetch_daily(c, count=count)
        return results


def fetch_daily_kline(code: str, count: int = 10000) -> FetchResult:
    return KlineChain.fetch_daily(code, count=count)


def fetch_kline(req: KlineRequest) -> FetchResult:
    return KlineChain.fetch(req)
