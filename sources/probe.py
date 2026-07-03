"""源探测：仅当 TDX 不可用时启用备用。"""
from __future__ import annotations

import logging

from sources.tdx_reader import fetch_daily, fetch_minute, resolve_tdxdir, vipdoc_summary

logger = logging.getLogger(__name__)


def probe_tdx() -> dict:
    s = vipdoc_summary()
    s["tdxdir"] = str(resolve_tdxdir() or "")
    s["ok"] = bool(s.get("ready"))
    if s["ok"]:
        d = fetch_daily("600000")
        m = fetch_minute("600000", "1m")
        s["sample_sh_daily"] = len(d) if d is not None else 0
        s["sample_sh_1m"] = len(m) if m is not None else 0
        b = fetch_minute("920992", "1m")
        s["sample_bj_1m"] = len(b) if b is not None else 0
        s["ok"] = (s["sample_sh_1m"] or 0) > 1000
    return s


def probe_fallback_daily() -> dict:
    """BaoStock / TickFlow 仅在 TDX 失败时调用。"""
    out = {"baostock": False, "tickflow": False}
    try:
        import baostock as bs

        lg = bs.login()
        out["baostock"] = lg.error_code == "0"
        bs.logout()
    except Exception:
        pass
    try:
        import requests

        from config.settings import TICKFLOW_FREE_BASE

        r = requests.get(f"{TICKFLOW_FREE_BASE}/health", timeout=5)
        out["tickflow"] = r.status_code < 500
    except Exception:
        pass
    return out


def choose_daily_mode() -> str:
    p = probe_tdx()
    if p.get("ok"):
        return "tdx_vipdoc"
    fb = probe_fallback_daily()
    if fb.get("tickflow"):
        return "tickflow"
    if fb.get("baostock"):
        return "baostock"
    return "tdx_vipdoc"
