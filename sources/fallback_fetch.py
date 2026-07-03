"""通达信失败后按 user_prefs 走备用源（TickFlow / mootdx / 百度 / 腾讯）。"""
from __future__ import annotations

import logging
import time

import pandas as pd
import requests

from config.settings import ADJUST, TICKFLOW_FREE_BASE
from config.user_prefs import load_prefs
from core.schema import from_tdx_ohlc
from core.symbols import is_bse, normalize_code
from sources.tdx_reader import vipdoc_file

logger = logging.getLogger(__name__)
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": _UA})


def tdx_local_hint(code: str, *, minute: bool) -> str:
    """说明通达信本地 vipdoc 是否有文件。"""
    kind = "minline" if minute else "lday"
    fp = vipdoc_file(code, kind=kind)
    if fp is None:
        return "通达信本地:无文件"
    return "通达信本地:有文件但读取/校验失败"


def _to_tickflow_symbol(code: str) -> str:
    c = normalize_code(code)
    if is_bse(c):
        return f"{c}.BJ"
    if c.startswith(("6", "9")):
        return f"{c}.SH"
    return f"{c}.SZ"


def _fetch_tickflow_daily(code: str) -> pd.DataFrame | None:
    sym = _to_tickflow_symbol(code)
    params = {"symbol": sym, "period": "1d", "adjust": ADJUST, "count": 10000}
    url = f"{TICKFLOW_FREE_BASE.rstrip('/')}/v1/klines"
    try:
        r = _SESSION.get(url, params=params, timeout=90)
        r.raise_for_status()
        data = r.json().get("data")
        if not data or not data.get("timestamp"):
            return None
        n = len(data["timestamp"])
        df = pd.DataFrame(
            {
                "date": [
                    pd.to_datetime(ts, unit="ms").strftime("%Y-%m-%d")
                    for ts in data["timestamp"]
                ],
                "open": data.get("open", [None] * n),
                "high": data.get("high", [None] * n),
                "low": data.get("low", [None] * n),
                "close": data.get("close", [None] * n),
                "volume": data.get("volume", [None] * n),
            }
        )
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df["source"] = "tickflow"
        df["adjust"] = ADJUST
        return df.dropna(subset=["close"])
    except Exception as e:
        if "400" not in str(e):
            logger.warning("TickFlow 日线 %s: %s", code, e)
        return None


def _fetch_mootdx_daily(code: str) -> pd.DataFrame | None:
    if is_bse(normalize_code(code)):
        return None
    try:
        from mootdx.quotes import Quotes

        raw = Quotes.factory(market="std").bars(symbol=normalize_code(code), frequency=9, offset=8000)
        return from_tdx_ohlc(raw, minute=False, source="mootdx")
    except Exception as e:
        logger.warning("mootdx 日线 %s: %s", code, e)
        return None


def _fetch_baidu_daily(code: str) -> pd.DataFrame | None:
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
        "User-Agent": _UA,
        "Accept": "application/vnd.finance-web.v1+json",
        "Origin": "https://gushitong.baidu.com",
        "Referer": "https://gushitong.baidu.com/",
    }
    try:
        r = _SESSION.get(url, params=params, headers=headers, timeout=15)
        d = r.json()
        if str(d.get("ResultCode", "0")) not in ("0", "0.0"):
            return None
        raw = d.get("Result")
        result = raw[0] if isinstance(raw, list) and raw else raw if isinstance(raw, dict) else None
        if not result:
            return None
        md = result.get("newMarketData") or {}
        raw_lines = md.get("marketData") or ""
        if not raw_lines:
            return None
        rows = []
        for line in raw_lines.split(";"):
            if not line.strip():
                continue
            parts = line.split(",")
            if len(parts) < 6:
                continue
            rows.append(
                {
                    "date": parts[1],
                    "open": parts[2],
                    "close": parts[3],
                    "volume": parts[4],
                    "high": parts[5],
                    "low": parts[6] if len(parts) > 6 else parts[5],
                }
            )
        if not rows:
            return None
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df["source"] = "baidu"
        df["adjust"] = ADJUST
        return df.dropna(subset=["close"])
    except Exception as e:
        logger.warning("百度日线 %s: %s", code, e)
        return None


def _fetch_baostock_daily(code: str) -> pd.DataFrame | None:
    try:
        import baostock as bs
    except ImportError:
        return None
    c = normalize_code(code)
    prefix = "sh." if c.startswith(("6", "9")) else "sz."
    try:
        lg = bs.login()
        if lg.error_code != "0":
            return None
        rs = bs.query_history_k_data_plus(
            prefix + c,
            "date,open,high,low,close,volume",
            frequency="d",
            adjustflag="3",
        )
        rows = []
        while rs.error_code == "0" and rs.next():
            rows.append(rs.get_row_data())
        bs.logout()
        if not rows:
            return None
        df = pd.DataFrame(rows, columns=rs.fields)
        df = df.rename(columns={"date": "date"})
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df["source"] = "baostock"
        df["adjust"] = ADJUST
        return df.dropna(subset=["close"])
    except Exception as e:
        logger.warning("BaoStock 日线 %s: %s", code, e)
        try:
            bs.logout()
        except Exception:
            pass
        return None


_DAILY_FETCHERS = {
    "tickflow": _fetch_tickflow_daily,
    "mootdx": _fetch_mootdx_daily,
    "tdx_online": _fetch_mootdx_daily,
    "baidu": _fetch_baidu_daily,
    "baostock": _fetch_baostock_daily,
}


def _fallback_daily_order() -> list[str]:
    p = load_prefs()
    order = list(p.get("fallback_daily") or ["tickflow", "mootdx", "baidu"])
    if "mootdx" not in order and "tdx_online" not in order:
        order.insert(0, "mootdx")
    return order


def fetch_daily_fallback(code: str) -> tuple[pd.DataFrame | None, str, str]:
    """返回 (df, source, 尝试说明)。"""
    tried: list[str] = []
    for src in _fallback_daily_order():
        fn = _DAILY_FETCHERS.get(src)
        if fn is None:
            continue
        tried.append(src)
        df = fn(code)
        if df is not None and len(df) > 0:
            return df, str(df["source"].iloc[0]), f"备用{src}成功"
        time.sleep(0.05)
    return None, "", f"备用源均无数据({','.join(tried) or '未配置'})"


def _fetch_mootdx_minute(code: str) -> pd.DataFrame | None:
    try:
        from mootdx.quotes import Quotes

        c = normalize_code(code)
        if is_bse(c):
            return None
        raw = Quotes.factory(market="std").minute(symbol=c, frequency=1)
        return from_tdx_ohlc(raw, minute=True, source="mootdx")
    except Exception as e:
        logger.warning("mootdx 1m %s: %s", code, e)
        return None


def _fetch_tencent_minute(code: str) -> pd.DataFrame | None:
    c = normalize_code(code)
    sym = f"bj{c}" if is_bse(c) else (f"sh{c}" if c.startswith(("6", "9")) else f"sz{c}")
    url = "https://web.ifzq.gtimg.cn/appstock/app/minute/query"
    try:
        r = _SESSION.get(url, params={"code": sym}, timeout=15)
        payload = r.json()
        node = (payload.get("data") or {}).get(sym) or {}
        block = node.get("data") or {}
        rows = block.get("data") or []
        day = str(block.get("date") or "")
        if not rows or len(day) != 8:
            return None
        y, m, d = int(day[:4]), int(day[4:6]), int(day[6:8])
        out_rows = []
        for line in rows:
            parts = str(line).split()
            if len(parts) < 3:
                continue
            hm = parts[0].zfill(4)
            ts = f"{y:04d}-{m:02d}-{d:02d} {hm[:2]}:{hm[2:]}:00"
            px = float(parts[1])
            out_rows.append(
                {
                    "date": ts,
                    "open": px,
                    "high": px,
                    "low": px,
                    "close": px,
                    "volume": float(parts[2]),
                }
            )
        if not out_rows:
            return None
        df = pd.DataFrame(out_rows)
        df["source"] = "tencent"
        df["adjust"] = ADJUST
        return df.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
    except Exception as e:
        logger.warning("腾讯1m %s: %s", code, e)
        return None


_MINUTE_FETCHERS = {
    "tdx_online": _fetch_mootdx_minute,
    "mootdx": _fetch_mootdx_minute,
    "tencent": _fetch_tencent_minute,
}


def _fallback_minute_order() -> list[str]:
    p = load_prefs()
    order = list(p.get("fallback_minute") or ["tdx_online", "mootdx", "tencent"])
    out: list[str] = []
    for s in order:
        if s not in out:
            out.append(s)
    if "mootdx" not in out:
        out.insert(0, "mootdx")
    if "tencent" not in out:
        out.append("tencent")
    return out


def fetch_minute_fallback(code: str) -> tuple[pd.DataFrame | None, str, str]:
    tried: list[str] = []
    for src in _fallback_minute_order():
        fn = _MINUTE_FETCHERS.get(src)
        if fn is None:
            continue
        tried.append(src)
        df = fn(code)
        if df is not None and len(df) > 0:
            return df, str(df["source"].iloc[0]), f"备用{src}成功"
        time.sleep(0.05)
    return None, "", f"备用源均无数据({','.join(tried) or '未配置'})"
