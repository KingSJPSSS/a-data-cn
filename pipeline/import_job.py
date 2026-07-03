"""vipdoc → Parquet 落盘。"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

from config.user_prefs import get_meta_dir, init_from_disk
from core.schema import merge_frames
from core.symbols import is_bse, normalize_code
from pipeline.pool import load_pool, refresh_pool_cache
from sources.tdx_reader import fetch_daily, fetch_minute, file_mtime
from storage.display_zh import PERIOD_ZH
from storage.kline_store import KlineStore
from storage.meta_cache import invalidate_meta_cache
from pipeline.job_control import should_cancel
from validate.audit import AuditReport, audit_period, format_summary, save_audit
from validate.gate import gate_daily, gate_minute

logger = logging.getLogger(__name__)
ProgressFn = Callable[[int, int, str], None]

DERIVED = ("5m", "15m", "30m", "60m")
STATE_FILE = "import_state.json"


def _load_state() -> dict:
    p = get_meta_dir() / "_cache" / STATE_FILE
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_state(state: dict) -> None:
    p = get_meta_dir() / "_cache" / STATE_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _should_skip(code: str, period: str, state: dict) -> bool:
    key = f"{period}:{code}"
    mt = file_mtime(code, minute=(period != "1d"))
    if mt <= 0:
        return False
    prev = state.get(key, {})
    if prev.get("mtime") == mt and prev.get("gate_ok"):
        store = KlineStore(period=period)
        if store.path_parquet(code).exists():
            return True
    return False


def _import_one(
    code: str,
    period: str,
    *,
    replace_bse_1m: bool = True,
    force_replace: bool = False,
) -> tuple[bool, str]:
    from sources.fallback_fetch import (
        fetch_daily_fallback,
        fetch_minute_fallback,
        tdx_local_hint,
    )
    from validate.listing_probe import explain_no_data

    c = normalize_code(code)
    from storage.trade_status import known_record

    known = known_record(c)
    if known and known.get("trade_status") in ("delisted", "code_changed"):
        return False, explain_no_data(c, minute=(period != "1d"))

    if period == "1d":
        df = fetch_daily(c)
        source = "tdx_vipdoc"
        if df is None or df.empty:
            local = tdx_local_hint(c, minute=False)
            df, fb_src, fb_msg = fetch_daily_fallback(c)
            if df is None or df.empty:
                return False, f"{local}; {fb_msg}; {explain_no_data(c, minute=False)}"
            source = fb_src
        else:
            g = gate_daily(c, df)
            if not g.ok:
                local = tdx_local_hint(c, minute=False)
                df2, fb_src, fb_msg = fetch_daily_fallback(c)
                if df2 is None or df2.empty:
                    return False, f"{local}; 校验:{g.reason}; {fb_msg}"
                df, source = df2, fb_src
        g = gate_daily(c, df)
        if not g.ok:
            return False, f"校验失败:{g.reason} source={source}"
        store = KlineStore(period="1d")
        old = store.load(c)
        if force_replace or is_bse(c):
            merged = df
        else:
            merged = merge_frames(old, df, tdx_wins=True) if old is not None else df
        store.save(c, merged, source, merge=False)
        return True, f"rows={len(merged)} source={source}"

    df = fetch_minute(c, "1m")
    source = "tdx_vipdoc"
    use_loose_gate = False
    if df is not None and not df.empty:
        if not gate_minute(c, df, full_import=True).ok:
            if gate_minute(c, df, full_import=False, allow_shallow_vipdoc=True).ok:
                use_loose_gate = True
            else:
                df = None
    if df is None or df.empty:
        local = tdx_local_hint(c, minute=True)
        df, fb_src, fb_msg = fetch_minute_fallback(c)
        if df is None or df.empty:
            return False, f"{local}; {fb_msg}; {explain_no_data(c, minute=True)}"
        source = fb_src
        use_loose_gate = source == "tencent"
    g = gate_minute(
        c,
        df,
        full_import=not use_loose_gate and source not in ("tencent",),
        allow_shallow_vipdoc=use_loose_gate or source == "tdx_vipdoc",
    )
    if not g.ok:
        return False, f"校验失败:{g.reason} source={source}"
    store = KlineStore(period="1m")
    old = store.load(c)
    if force_replace or (is_bse(c) and replace_bse_1m):
        merged = df
    else:
        merged = merge_frames(old, df, tdx_wins=True) if old is not None else df
    store.save(c, merged, source, merge=False)
    for p in DERIVED:
        dfp = fetch_minute(c, p) if source == "tdx_vipdoc" else None
        if dfp is not None and not dfp.empty:
            KlineStore(period=p).save(c, dfp, "tdx_vipdoc_1m派生", merge=False)
    return True, f"rows={len(merged)} source={source}"


def run_import(
    *,
    periods: list[str] | None = None,
    codes: list[str] | None = None,
    on_progress: ProgressFn | None = None,
    skip_unchanged: bool = True,
    force_replace: bool = False,
) -> dict:
    init_from_disk()
    refresh_pool_cache()
    want = periods or ["1d", "1m"]
    state = _load_state()
    stats: dict = {
        "ok": 0,
        "skip": 0,
        "fail": 0,
        "errors": [],
        "periods": {},
        "cancelled": False,
    }
    pool = load_pool()

    for period in want:
        if should_cancel():
            stats["cancelled"] = True
            break
        period_zh = PERIOD_ZH.get(period, period)
        codes_pool = [normalize_code(c) for c in codes] if codes else pool
        total = len(codes_pool)
        pstats = {"ok": 0, "skip": 0, "fail": 0, "total": total}
        if on_progress:
            on_progress(0, total, f"[{period_zh}] 开始 · 共 {total} 只")
        for i, code in enumerate(codes_pool):
            if should_cancel():
                stats["cancelled"] = True
                if on_progress:
                    on_progress(i, total, f"[{period_zh}] 已停止（{i}/{total}）")
                break
            if skip_unchanged and _should_skip(code, period, state):
                stats["skip"] += 1
                pstats["skip"] += 1
                if on_progress and (i + 1) % 20 == 0:
                    on_progress(i + 1, total, f"[{period_zh}] 跳过 {code}")
                continue
            try:
                ok, msg = _import_one(code, period, force_replace=force_replace)
            except Exception as e:
                ok, msg = False, str(e)
            key = f"{period}:{code}"
            state[key] = {
                "mtime": file_mtime(code, minute=(period != "1d")),
                "gate_ok": ok,
                "msg": msg,
            }
            if ok:
                stats["ok"] += 1
                pstats["ok"] += 1
            else:
                stats["fail"] += 1
                pstats["fail"] += 1
                stats["errors"].append(f"{code}/{period}: {msg}")
            if on_progress and (
                (i + 1) % 20 == 0 or i + 1 == total or not ok
            ):
                on_progress(i + 1, total, f"[{period_zh}] {code} {msg}")
            if (i + 1) % 200 == 0:
                _save_state(state)
        invalidate_meta_cache(period)
        stats["periods"][period] = pstats
        if on_progress:
            on_progress(
                total,
                total,
                f"[{period_zh}] 完成 · 成功 {pstats['ok']} 跳过 {pstats['skip']} 失败 {pstats['fail']}",
            )
        if stats["cancelled"]:
            break

    _save_state(state)
    if not stats["cancelled"]:
        reports = [audit_period(p) for p in want if p in stats.get("periods", {})]
        if reports:
            save_audit(reports)
            stats["audit"] = format_summary(reports)
    return stats


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    def prog(d, t, m):
        print(f"[{d}/{t}] {m}")

    r = run_import(on_progress=prog)
    print(r)
