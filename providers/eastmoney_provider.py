"""东财 HTTP — 第三备用源（日 K 前复权 fqt=1）。"""
from __future__ import annotations

import logging

import pandas as pd
import requests

from providers.symbols import eastmoney_secid, normalize_code

logger = logging.getLogger(__name__)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def fetch_daily(code: str, limit: int = 10000) -> pd.DataFrame | None:
    """东财日 K，fqt=1 前复权（与行情软件展示一致）。"""
    c = normalize_code(code)
    secid = eastmoney_secid(c)
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": 101,
        "fqt": 1,
        "end": "20500101",
        "lmt": limit,
    }
    headers = {
        "User-Agent": UA,
        "Referer": "https://quote.eastmoney.com/",
    }
    try:
        r = requests.get(url, params=params, headers=headers, timeout=15)
        lines = r.json().get("data", {}).get("klines", [])
        if not lines:
            return None
        rows = []
        for line in lines:
            p = line.split(",")
            if len(p) < 6:
                continue
            rows.append(
                {
                    "date": p[0],
                    "open": float(p[1]),
                    "close": float(p[2]),
                    "high": float(p[3]),
                    "low": float(p[4]),
                    "volume": float(p[5]),
                }
            )
        df = pd.DataFrame(rows)
        df["source"] = "eastmoney"
        df["adjust"] = "forward_em"  # 东财前复权
        return df
    except Exception as e:
        logger.warning("东财日K %s 失败: %s", c, e)
        return None
