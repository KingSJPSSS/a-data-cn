"""一键更新：Probe → 同步 → 落盘 → 体检。"""
from __future__ import annotations

import logging
from collections.abc import Callable

from config.user_prefs import init_from_disk
from pipeline.import_job import run_import
from pipeline.job_control import should_cancel
from pipeline.pool import load_pool
from sources.probe import probe_tdx, choose_daily_mode
from sources.tdx_sync import sync_codes
from storage.meta_cache import invalidate_meta_cache
from validate.audit import audit_period, format_summary, save_audit

logger = logging.getLogger(__name__)
LogFn = Callable[[str], None]
ProgressFn = Callable[[str, int, int], None]


def run_update(
    *,
    daily: bool = True,
    minute: bool = True,
    on_log: LogFn | None = None,
    on_progress: ProgressFn | None = None,
) -> dict:
    init_from_disk()
    log = on_log or (lambda m: None)
    prog = on_progress or (lambda _p, _c, _t: None)
    result: dict = {"cancelled": False}

    if should_cancel():
        result["cancelled"] = True
        return result

    tdx_p = probe_tdx()
    log(f"通达信 vipdoc：{'就绪' if tdx_p.get('ok') else '异常'} · {tdx_p.get('hint','')}")
    if tdx_p.get("sample_bj_1m"):
        log(f"抽样：沪1m={tdx_p.get('sample_sh_1m')} 根，北920992={tdx_p.get('sample_bj_1m')} 根")

    pool = load_pool()
    if not pool:
        pool = __import__("sources.tdx_reader", fromlist=["list_vipdoc_codes"]).list_vipdoc_codes(
            minute=False
        )
    log(f"股票池 {len(pool)} 只 · 更新=日线+1分钟增量补后续")

    def _phase_from_log(m: str) -> str:
        if not m.startswith("["):
            return "更新"
        end = m.find("]")
        tag = m[1:end] if end > 1 else ""
        if "日线" in tag:
            return "日线"
        if "分钟" in tag or tag.strip() == "1m":
            return "1分钟"
        return "更新"

    def _import_prog(d, t, m):
        log(m)
        if t > 0:
            prog(_phase_from_log(m), d, t)

    if daily:
        if should_cancel():
            result["cancelled"] = True
            return result
        mode = choose_daily_mode()
        log(f"日线模式：{mode}")
        if mode == "tdx_vipdoc":
            r = run_import(
                periods=["1d"],
                codes=pool,
                skip_unchanged=True,
                on_progress=_import_prog,
            )
            result["daily_import"] = r
            log(f"日线落盘：成功 {r['ok']} 跳过 {r['skip']} 失败 {r['fail']}")
        else:
            log("TDX 不可用，启用备用源（TickFlow/BaoStock）— 后续版本补全")
            r = run_import(periods=["1d"], codes=pool, skip_unchanged=False, on_progress=_import_prog)
            result["daily_import"] = r
        if r.get("cancelled"):
            result["cancelled"] = True
            log("更新已停止")
            return result

    if minute:
        if should_cancel():
            result["cancelled"] = True
            return result
        log("1分钟：在线增量同步…")
        sync = sync_codes(pool, period="1m", on_log=log)
        result["minute_sync"] = sync
        log(f"1m 在线补量：成功 {sync['ok']} 跳过 {sync['skip']} 失败 {sync['fail']}")
        if should_cancel():
            result["cancelled"] = True
            log("更新已停止")
            return result
        log("1分钟：vipdoc 落盘…")
        r = run_import(periods=["1m"], codes=pool, skip_unchanged=True, on_progress=_import_prog)
        result["minute_import"] = r
        log(f"1m 落盘：成功 {r['ok']} 跳过 {r['skip']} 失败 {r['fail']}")
        if r.get("cancelled"):
            result["cancelled"] = True
            log("更新已停止")
            return result

    invalidate_meta_cache()
    reports = []
    if daily:
        reports.append(audit_period("1d", pool))
    if minute:
        reports.append(audit_period("1m", pool))
    save_audit(reports)
    summary = format_summary(reports)
    result["audit"] = summary
    log("—— 数据质量检测 ——")
    log(summary)
    log("完整报告：data/logs/quality_latest.txt")
    return result
