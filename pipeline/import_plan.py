"""全量下载前的逐只判定：跳过 / 补全 / 修复 / 首次下载。"""
from __future__ import annotations

import time
from typing import Literal

from core.symbols import normalize_code
from sources.tdx_reader import vipdoc_mtime_index
from storage.trade_status import inventory_status, known_record
from validate.health import is_minute_record_healthy

ImportAction = Literal["skip", "update", "full", "repair"]

ACTION_ZH = {
    "skip": "跳过",
    "update": "补全",
    "full": "首次",
    "repair": "修复",
}


def classify_import_action(
    code: str,
    period: str,
    rec: dict | None,
    state: dict,
    *,
    mtime_idx: dict[str, float],
) -> tuple[ImportAction, str]:
    """判定单只股票在当前周期应执行的操作（纯内存，不逐只查盘）。"""
    c = normalize_code(code)
    known = known_record(c)
    if known and known.get("trade_status") in ("delisted", "code_changed"):
        return "skip", "已知退市/变码"

    has_file = rec is not None and int(rec.get("rows") or 0) > 0
    mt = mtime_idx.get(c, 0.0)

    if not has_file:
        if mt <= 0:
            return "skip", "通达信无源"
        return "full", "无本地数据"

    rec_copy = dict(rec)
    rec_copy.setdefault("code", c)

    if period == "1m" and not is_minute_record_healthy(rec_copy, c):
        return "repair", "1分钟质量异常"

    st = inventory_status(rec_copy, True, period=period)
    if st == "需修复":
        return "repair", "数据需修复"

    if st == "需更新":
        return "update", "末根落后需补"

    if st == "停牌":
        if mt <= 0:
            return "skip", "停牌且无源"
        key = f"{period}:{c}"
        prev = state.get(key, {})
        if prev.get("mtime") == mt and prev.get("gate_ok"):
            return "skip", "停牌无新文件"
        return "update", "停牌但有新文件"

    if st == "已完成":
        if mt <= 0:
            return "skip", "无通达信源"
        key = f"{period}:{c}"
        prev = state.get(key, {})
        if prev.get("mtime") == mt and prev.get("gate_ok"):
            return "skip", "已最新无问题"
        if prev and prev.get("mtime") != mt:
            return "update", "通达信文件有更新"
        if prev and not prev.get("gate_ok"):
            return "repair", "上次入库未通过"
        return "skip", "已最新无问题"

    if st == "未下载":
        return "full", "无本地数据"

    return "update", st


def plan_pool_actions(
    pool: list[str],
    period: str,
    meta_index: dict[str, dict],
    state: dict,
) -> tuple[dict[ImportAction, list[str]], float, str]:
    """
    返回 (分桶, 耗时秒, 来源说明)。
    来源：memory=内存扫描；cache=计划缓存命中。
    """
    t0 = time.perf_counter()
    mtime_idx = vipdoc_mtime_index(minute=(period != "1d"))
    buckets: dict[ImportAction, list[str]] = {
        "skip": [],
        "update": [],
        "full": [],
        "repair": [],
    }
    for code in pool:
        action, _ = classify_import_action(
            code,
            period,
            meta_index.get(code),
            state,
            mtime_idx=mtime_idx,
        )
        buckets[action].append(normalize_code(code))
    elapsed = time.perf_counter() - t0
    return buckets, elapsed, "memory"
