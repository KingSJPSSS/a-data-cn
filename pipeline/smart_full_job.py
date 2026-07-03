"""智能全量：逐只检查 → 跳过 / 补全(同更新) / 修复 / 首次下载。"""
from __future__ import annotations

import time
from collections.abc import Callable

from config.user_prefs import init_from_disk
from pipeline.import_job import _load_state, run_import
from pipeline.import_plan import ACTION_ZH, plan_pool_actions
from pipeline.job_control import should_cancel
from pipeline.plan_cache import load_plan_cache, save_plan_cache
from pipeline.pool import load_pool, refresh_pool_cache
from sources.probe import probe_tdx
from sources.tdx_sync import sync_codes
from storage.display_zh import PERIOD_ZH
from storage.meta_cache import get_meta_index, invalidate_meta_cache
from validate.audit import audit_period, format_summary, save_audit

LogFn = Callable[[str], None]
ProgressFn = Callable[[int, int, str], None]


def run_smart_full(
    *,
    on_log: LogFn | None = None,
    on_progress: ProgressFn | None = None,
) -> dict:
    """
    全量下载四档逻辑（日线 + 1 分钟，沪深京同一股票池）：
    1. 已最新且无问题 → 跳过
    2. 有问题 → 修复（强制重导）
    3. 不是最新 → 补全（1m 先在线增量，再 vipdoc 落盘，同「更新」）
    4. 完全没有数据 → 首次全量下载
    """
    init_from_disk()
    refresh_pool_cache()
    log = on_log or (lambda _m: None)
    prog = on_progress or (lambda _d, _t, _m: None)

    pool = load_pool()
    state = _load_state()
    result: dict = {
        "ok": 0,
        "skip": 0,
        "fail": 0,
        "periods": {},
        "plan": {},
        "cancelled": False,
    }

    tdx_p = probe_tdx()
    t_all = time.perf_counter()
    log("全量下载：先检查每只票，再决定跳过/补全/修复/首次下载")
    log(f"股票池 {len(pool)} 只 · 日线 + 1 分钟 · 沪深京")
    log(f"通达信 vipdoc：{'就绪' if tdx_p.get('ok') else '异常'} · {tdx_p.get('hint', '')}")

    for period in ("1d", "1m"):
        if should_cancel():
            result["cancelled"] = True
            break

        period_zh = PERIOD_ZH.get(period, period)
        idx = get_meta_index(period, force=False)

        t_plan = time.perf_counter()
        cached = load_plan_cache(pool, period, state)
        if cached is not None:
            buckets = cached
            plan_sec = time.perf_counter() - t_plan
            plan_src = "缓存"
        else:
            buckets, plan_sec, _src = plan_pool_actions(pool, period, idx, state)
            save_plan_cache(pool, period, state, buckets)
            plan_src = "扫描"

        result["plan"][period] = {k: len(v) for k, v in buckets.items()}
        need_work = (
            len(buckets["update"]) + len(buckets["full"]) + len(buckets["repair"])
        )

        log(
            f"[{period_zh}] 检查完成（{plan_src} {plan_sec:.2f}s）· "
            f"跳过 {len(buckets['skip'])} · "
            f"补全 {len(buckets['update'])} · "
            f"修复 {len(buckets['repair'])} · "
            f"首次 {len(buckets['full'])}"
        )
        if need_work == 0:
            log(f"[{period_zh}] 全部已最新，无需下载")

        pstats = {"ok": 0, "skip": len(buckets["skip"]), "fail": 0, "total": len(pool)}

        if period == "1m":
            need_online = buckets["update"] + buckets["repair"] + buckets["full"]
            if need_online and not should_cancel():
                log(f"[{period_zh}] 在线补后续 {len(need_online)} 只…")
                try:
                    sync = sync_codes(need_online, period="1m", on_log=log)
                    log(
                        f"[{period_zh}] 在线补量：成功 {sync['ok']} "
                        f"跳过 {sync['skip']} 失败 {sync['fail']}"
                    )
                except Exception as e:
                    log(f"[{period_zh}] 在线补量异常（已跳过，落盘时走备用源）: {e}")
                invalidate_meta_cache("1m")
                idx = get_meta_index("1m", force=True)

        for action in ("repair", "full", "update"):
            if should_cancel():
                result["cancelled"] = True
                break
            codes = buckets[action]
            if not codes:
                continue
            tag = ACTION_ZH[action]
            log(f"[{period_zh}] {tag} {len(codes)} 只…")

            def _wrap_progress(d: int, t: int, m: str, *, _tag=tag, _pz=period_zh) -> None:
                prog(d, t, f"[{_pz}·{_tag}] {m}")

            r = run_import(
                periods=[period],
                codes=codes,
                skip_unchanged=False,
                force_replace=(action == "repair"),
                on_progress=_wrap_progress,
            )
            pstats["ok"] += r.get("ok", 0)
            pstats["fail"] += r.get("fail", 0)
            result["ok"] += r.get("ok", 0)
            result["fail"] += r.get("fail", 0)
            if r.get("cancelled"):
                result["cancelled"] = True
                break

        result["skip"] += pstats["skip"]
        result["periods"][period] = pstats
        prog(len(pool), len(pool), f"[{period_zh}] 完成")

        if result["cancelled"]:
            break

    if not result["cancelled"]:
        invalidate_meta_cache()
        reports = [audit_period(p, pool) for p in ("1d", "1m")]
        save_audit(reports)
        result["audit"] = format_summary(reports)
        log("—— 数据质量检测 ——")
        log(result["audit"])

    total_sec = time.perf_counter() - t_all
    work_total = sum(
        (result.get("plan") or {}).get(p, {}).get("update", 0)
        + (result.get("plan") or {}).get(p, {}).get("full", 0)
        + (result.get("plan") or {}).get(p, {}).get("repair", 0)
        for p in ("1d", "1m")
    )
    if work_total == 0 and not result.get("cancelled"):
        log(f"本次无需下载，检查总耗时 {total_sec:.1f}s")
    else:
        log(f"本次总耗时 {total_sec:.1f}s（含实际下载）")

    return result
