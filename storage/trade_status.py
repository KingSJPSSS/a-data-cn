"""退市 / 代码变更等特殊交易状态（库存展示与增量下载）。"""
from __future__ import annotations

from datetime import date

import pandas as pd

from providers.kline_request import parse_date_text
from storage.date_util import format_bar_date, normalize_date_series

# 已知：代码停用或已退市（末根以公告为准）
KNOWN_SPECIAL: dict[str, dict[str, str]] = {
    "000022": {
        "trade_status": "code_changed",
        "display_name": "深赤湾A→001872",
        "successor_code": "001872",
        "last_trade": "2018-12-20",
        "status_note": "2018-12-26 起改用 001872 招商港口",
    },
    "000003": {
        "trade_status": "delisted",
        "display_name": "PT金田A(已退市)",
        "last_trade": "2002-06-14",
        "status_note": "2002年退市",
    },
    "000015": {
        "trade_status": "delisted",
        "display_name": "PT中浩A(已退市)",
        "last_trade": "2001-06-08",
        "status_note": "2001年退市",
    },
    "000023": {
        "trade_status": "delisted",
        "display_name": "*ST深天(已退市)",
        "last_trade": "2024-07-23",
        "status_note": "2024-09-02 摘牌（市值退市）",
    },
}

STATUS_ZH = {
    "delisted": "已退市",
    "code_changed": "已变更代码",
    "suspended": "停牌",
}

# 末根早于今天超过该天数 → 停牌（仍上市但长期无成交）
SUSPEND_STALE_DAYS = 15
# 末根早于今天超过该天数 → 需更新（可能仅落后几个交易日）
UPDATE_STALE_DAYS = 5


def known_record(code: str) -> dict[str, str] | None:
    c = str(code).strip().zfill(6) if str(code).strip().isdigit() else str(code).strip()
    return KNOWN_SPECIAL.get(c)


def apply_known_to_meta(code: str, meta: dict) -> dict:
    """把已知特殊状态写入 meta（不覆盖已有 trade_status）。"""
    known = known_record(code)
    if not known:
        return meta
    out = dict(meta)
    for key, val in known.items():
        if key == "last_trade":
            continue
        out.setdefault(key, val)
    return out


def preserve_meta_fields(old: dict | None, new: dict) -> dict:
    if not old:
        return new
    out = dict(new)
    for key in ("trade_status", "display_name", "successor_code", "status_note"):
        if key in old and key not in out:
            out[key] = old[key]
    return out


def max_bar_date(df: pd.DataFrame | None) -> date | None:
    if df is None or len(df) == 0 or "date" not in df.columns:
        return None
    cleaned = normalize_date_series(df["date"].dropna())
    cleaned = cleaned[cleaned.notna() & (cleaned.astype(str).str.strip() != "")]
    if len(cleaned) == 0:
        return None
    return parse_date_text(str(cleaned.iloc[-1]))


def batch_has_new_bars(df: pd.DataFrame | None, last_end: date | None) -> bool:
    """TickFlow 批量返回的是 count 窗口，末根未超过本地末根则不算增量。"""
    if df is None or len(df) == 0:
        return False
    if last_end is None:
        return True
    batch_end = max_bar_date(df)
    return batch_end is not None and batch_end > last_end


def inventory_status(rec: dict | None, has_file: bool, *, period: str = "1d") -> str:
    if not has_file:
        return "未下载"
    if not rec:
        return "未下载"
    code = str(rec.get("code") or "")
    known = known_record(code)
    trade_status = rec.get("trade_status") or (known or {}).get("trade_status")
    if trade_status in STATUS_ZH:
        return STATUS_ZH[trade_status]
    if period == "1m":
        try:
            from validate.health import is_minute_record_healthy

            if not is_minute_record_healthy(rec, code):
                return "需修复"
        except Exception:
            pass
    end_str = rec.get("end")
    if not end_str:
        return "已完成"
    end_d = parse_date_text(format_bar_date(end_str))
    if end_d is None:
        return "已完成"
    stale = (date.today() - end_d).days
    if stale >= SUSPEND_STALE_DAYS:
        return "停牌"
    if stale >= UPDATE_STALE_DAYS:
        return "需更新"
    return "已完成"


def trim_to_last_trade(code: str, df: pd.DataFrame) -> pd.DataFrame:
    known = known_record(code)
    if not known or "last_trade" not in known:
        return df
    cutoff = known["last_trade"]
    if "date" not in df.columns:
        return df
    out = df.copy()
    out["date"] = normalize_date_series(out["date"])
    return out[out["date"].astype(str) <= cutoff].reset_index(drop=True)
