"""查询上市/退市状态（多源无 K 线时辅助判定）。"""
from __future__ import annotations

import logging

import requests

from core.symbols import normalize_code
from storage.trade_status import known_record

logger = logging.getLogger(__name__)
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def explain_no_data(code: str, *, minute: bool) -> str:
    """多源无数据时，给出比「可能已退市」更具体的说明。"""
    known = known_record(code)
    if known:
        note = known.get("status_note") or known.get("display_name") or ""
        st = known.get("trade_status", "")
        if st == "delisted":
            return f"已确认退市 · {note}"
        if st == "code_changed":
            return f"已变更代码 · {note}"
        return f"特殊状态 · {note}"

    status = _probe_eastmoney_status(code)
    period = "1分钟" if minute else "日线"
    if status == "delisted":
        return f"东财显示已退市/摘牌（{period}各源无历史属正常）"
    if status == "suspended":
        return f"东财显示停牌（{period}可能暂无新 K 线）"
    if status == "normal":
        return f"仍在上市，但{period}各源均无足够历史（请在通达信补下盘后数据）"
    return f"各源均无{period}数据，未能自动确认是否退市（建议查交易所公告）"


def _probe_eastmoney_status(code: str) -> str:
    """返回 delisted / suspended / normal / unknown。"""
    c = normalize_code(code)
    if c.startswith("920"):
        secid = f"0.{c}"
    elif c.startswith("6"):
        secid = f"1.{c}"
    else:
        secid = f"0.{c}"
    url = "https://push2.eastmoney.com/api/qt/stock/get"
    params = {"secid": secid, "fields": "f58", "ut": "fa5fd1943c7b386f172d6893dbfba10b"}
    try:
        r = requests.get(url, params=params, headers={"User-Agent": _UA}, timeout=8)
        data = (r.json().get("data") or {})
        name = str(data.get("f58") or "")
        if any(x in name for x in ("退市", "退", "PT", "终止")):
            return "delisted"
        if "停牌" in name:
            return "suspended"
        if name and name not in ("-", "None"):
            return "normal"
    except Exception as e:
        logger.debug("东财状态 %s: %s", c, e)
    return "unknown"
