"""日期解析（storage 层依赖）。"""
from __future__ import annotations

from datetime import date

import pandas as pd


def parse_date_text(text: str) -> date | None:
    s = (text or "").strip()
    if not s or s in ("—", "nan", "NaT", "None"):
        return None
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        try:
            return date(int(s[0:4]), int(s[5:7]), int(s[8:10]))
        except ValueError:
            pass
    if s.isdigit():
        ts = int(s)
        if ts > 1_000_000_000_000:
            ts //= 1000
        if ts > 1_000_000_000:
            return pd.to_datetime(ts, unit="s").date()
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
