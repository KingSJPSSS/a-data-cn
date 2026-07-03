"""后台增量：通达信在线协议补数据（无需开 TDX 界面）。"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta

import pandas as pd

from core.schema import from_tdx_ohlc, merge_frames
from core.symbols import is_bse, normalize_code
from sources.tdx_reader import resolve_tdxdir
from storage.kline_store import KlineStore
from validate.gate import gate_daily, gate_minute

logger = logging.getLogger(__name__)

MOOTDX_INTERVAL = 0.15
_HQ_SERVER_CACHE: tuple[str, int] | None = None
_DEFAULT_HQ: tuple[tuple[str, int], ...] = (
    ("218.6.170.47", 7709),
    ("123.125.108.14", 7709),
    ("180.153.18.170", 7709),
)


def _pick_hq_server() -> tuple[str, int] | None:
    """选通达信 HQ 服务器（缓存；勿每次全量测速）。"""
    global _HQ_SERVER_CACHE
    if _HQ_SERVER_CACHE:
        return _HQ_SERVER_CACHE
    try:
        import json

        from mootdx.utils import get_config_path

        cfg_path = get_config_path("config.json")
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            hq = (cfg.get("BESTIP") or {}).get("HQ")
            if isinstance(hq, (list, tuple)) and len(hq) >= 2:
                _HQ_SERVER_CACHE = (str(hq[0]), int(hq[1]))
                return _HQ_SERVER_CACHE
    except Exception:
        pass
    try:
        from pytdx.hq import TdxHq_API
    except ImportError:
        return None
    api = TdxHq_API()
    for host, port in _DEFAULT_HQ:
        try:
            if api.connect(host, port):
                api.disconnect()
                _HQ_SERVER_CACHE = (host, port)
                return _HQ_SERVER_CACHE
        except Exception:
            continue
    return None


def _tdx_running() -> bool:
    try:
        import psutil

        for p in psutil.process_iter(["name"]):
            n = (p.info.get("name") or "").lower()
            if n in ("tdxw.exe", "tdx.exe", "new_tdx.exe"):
                return True
    except Exception:
        pass
    return False


def _last_bar_date(store: KlineStore, code: str) -> date | None:
    rec = store.get_record(code)
    if not rec:
        return None
    end = str(rec.get("end") or "")[:10]
    try:
        return date.fromisoformat(end)
    except ValueError:
        return None


def _fetch_online_minute(code: str, *, bars: int = 800) -> pd.DataFrame | None:
    from mootdx.quotes import Quotes

    c = normalize_code(code)
    if is_bse(c):
        try:
            from pytdx.hq import TdxHq_API
        except ImportError:
            logger.warning("北交所 1m 在线：未安装 pytdx，跳过（pip install pytdx）")
            return None
        try:
            server = _pick_hq_server()
            if not server:
                logger.warning("北交所 1m 在线：无法连接通达信服务器")
                return None
            api = TdxHq_API()
            if not api.connect(server[0], server[1]):
                return None
            try:
                data = api.get_security_bars(7, 2, c, 0, bars)
            finally:
                api.disconnect()
            if not data:
                return None
            df = api.to_df(data)
            return from_tdx_ohlc(df, minute=True, source="tdx_online")
        except Exception as e:
            logger.warning("北交所 1m 在线失败 %s: %s", c, e)
            return None
    client = Quotes.factory(market="std")
    try:
        raw = client.minute(symbol=c, frequency=1)
    except Exception:
        return None
    return from_tdx_ohlc(raw, minute=True, source="tdx_online")


def _fetch_online_daily(code: str, *, bars: int = 800) -> pd.DataFrame | None:
    from mootdx.quotes import Quotes

    c = normalize_code(code)
    if is_bse(c):
        return None
    client = Quotes.factory(market="std")
    try:
        raw = client.bars(symbol=c, frequency=9, offset=bars)
    except Exception:
        return None
    return from_tdx_ohlc(raw, minute=False, source="tdx_online")


def sync_codes(
    codes: list[str],
    *,
    period: str = "1d",
    on_log: callable | None = None,
) -> dict:
    """仅补本地末根之后的数据；TDX 在线优先。"""
    stats = {"ok": 0, "skip": 0, "fail": 0}
    if _tdx_running() and on_log:
        on_log("提示：通达信正在运行，在线同步继续；若读 vipdoc 失败请先关闭 TDX")
    store = KlineStore(period=period)
    for i, code in enumerate(codes):
        c = normalize_code(code)
        last = _last_bar_date(store, c)
        if period == "1d":
            df_new = _fetch_online_daily(c)
            gate = gate_daily
        else:
            df_new = _fetch_online_minute(c)
            gate = lambda cc, dd: gate_minute(cc, dd, full_import=False)
        if df_new is None or df_new.empty:
            stats["fail"] += 1
            continue
        if last:
            dts = pd.to_datetime(df_new["date"], errors="coerce")
            df_new = df_new.loc[dts.dt.date > last].copy()
        if df_new.empty:
            stats["skip"] += 1
            continue
        g = gate(c, df_new)
        if not g.ok:
            stats["fail"] += 1
            continue
        old = store.load(c)
        merged = merge_frames(old, df_new, tdx_wins=True)
        store.save(c, merged, "tdx_online", merge=False)
        stats["ok"] += 1
        time.sleep(MOOTDX_INTERVAL)
        if on_log and (i + 1) % 100 == 0:
            on_log(f"同步 {period} {i+1}/{len(codes)}")
    return stats
