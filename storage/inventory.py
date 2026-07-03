"""本地数据库存货清单（类似天勤数据工具表格）。"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from providers.instrument_info import lookup_names
from providers.kline_request import parse_date_text
from storage.display_zh import ADJUST_ZH, PERIOD_ZH, SOURCE_ZH
from storage.kline_store import KlineStore


from storage.trade_status import STATUS_ZH, inventory_status as _inventory_status, known_record


from storage.date_util import format_bar_date
from storage.meta_cache import get_meta_index

STATUS_SORT_ORDER = {
    "已完成": 0,
    "需更新": 1,
    "需修复": 2,
    "失败": 3,
    "未下载": 4,
    "停牌": 5,
    "已变更代码": 6,
    "已退市": 7,
}


def unified_trade_display(code: str, idx_1d: dict[str, dict] | None) -> str | None:
    """跨周期一致：退市/变码/停牌（以日线末根为准，避免 1m 仍显示已完成）。"""
    known = known_record(code)
    if known and known.get("trade_status") in ("delisted", "code_changed"):
        return STATUS_ZH.get(str(known["trade_status"]), str(known["trade_status"]))
    if not idx_1d:
        return None
    rec_d = idx_1d.get(code)
    has_d = rec_d is not None and int(rec_d.get("rows") or 0) > 0
    if not has_d:
        return None
    rec_copy = dict(rec_d)
    rec_copy.setdefault("code", code)
    st_d = _inventory_status(rec_copy, True, period="1d")
    if st_d in ("停牌", "已退市", "已变更代码"):
        return st_d
    return None


def display_status(
    rec: dict | None,
    code: str,
    has_file: bool,
    *,
    period: str,
    failed: bool,
    idx_1d: dict[str, dict] | None = None,
) -> str:
    unified = unified_trade_display(code, idx_1d)
    if unified:
        return unified
    if failed and not has_file:
        return "失败"
    if not has_file:
        return "未下载"
    return _inventory_status(rec, True, period=period)


def status_sort_key(status: str) -> tuple[int, str]:
    return (STATUS_SORT_ORDER.get(status, 99), status)


def status_row_tag(status: str) -> str:
    if status in ("已退市", "已变更代码"):
        return "special"
    if status == "停牌":
        return "suspended"
    if status in ("需修复", "失败"):
        return "alert"
    if status == "需更新":
        return "warn"
    if status == "未下载":
        return "dim"
    return "normal"


def _load_meta_index(period: str = "1d") -> dict[str, dict]:
    """兼容旧调用；走 meta 缓存。"""
    return get_meta_index(period)


def inventory_summary_fast(period: str = "1d", meta_index: dict[str, dict] | None = None) -> dict[str, int]:
    """仅从 meta 统计，不拉股票名称、不建大表。"""
    idx = meta_index if meta_index is not None else _load_meta_index(period)
    return inventory_summary_from_index(idx, period=period)


def inventory_summary_from_index(idx: dict[str, dict], *, period: str = "1d") -> dict[str, int]:
    stats = {
        "共": len(idx),
        "已完成": 0,
        "需更新": 0,
        "需修复": 0,
        "未下载": 0,
        "失败": 0,
        "停牌": 0,
        "特殊": 0,
    }
    for rec in idx.values():
        st = _inventory_status(rec, int(rec.get("rows") or 0) > 0, period=period)
        stats[st] = stats.get(st, 0) + 1
        if st in ("停牌", "已退市", "已变更代码"):
            stats["特殊"] = stats.get("特殊", 0) + 1
    return stats


def count_downloaded_in_pool(pool: list[str], idx: dict[str, dict]) -> int:
    return sum(
        1
        for c in pool
        if c in idx and int(idx[c].get("rows") or 0) > 0
    )


def count_special_in_pool(
    pool: list[str],
    idx: dict[str, dict],
    *,
    period: str,
    idx_1d: dict[str, dict] | None = None,
) -> int:
    """停牌/退市/变码：日线与 1m 顶栏数字一致。"""
    del period, idx  # 计数只看统一规则 + idx_1d
    idx_1d = idx_1d or {}
    return sum(1 for c in pool if unified_trade_display(c, idx_1d) is not None)


def collect_db_stats(
    idx: dict[str, dict],
    *,
    period: str = "1d",
    pool: list[str] | None = None,
    idx_1d: dict[str, dict] | None = None,
) -> dict[str, str]:
    """数据库页顶栏：按统一股票池统计。"""
    from pipeline.pool import load_pool

    pool = pool or load_pool()
    if idx_1d is None and period == "1d":
        idx_1d = idx
    elif idx_1d is None:
        idx_1d = get_meta_index("1d")
    stats = inventory_summary_from_index(idx, period=period)
    g_end: str | None = None
    for c in pool:
        rec = idx.get(c)
        if not rec:
            continue
        ee = format_bar_date(rec.get("end"))
        if ee != "—" and (g_end is None or ee > g_end):
            g_end = ee
    downloaded = count_downloaded_in_pool(pool, idx)
    special = count_special_in_pool(pool, idx, period=period, idx_1d=idx_1d)
    return {
        "ov_count": f"{downloaded}/{len(pool)}",
        "ov_pool": str(len(pool)),
        "ov_end": g_end or "—",
        "已完成": str(stats.get("已完成", 0)),
        "需更新": str(stats.get("需更新", 0)),
        "需修复": str(stats.get("需修复", 0)),
        "未下载": str(len(pool) - downloaded),
        "失败": str(stats.get("失败", 0)),
        "停牌退市": str(special),
    }


DISPLAY_ROW_COLS = (
    "股票代码",
    "名称",
    "数据起始",
    "数据末根",
    "K线根数",
    "数据源",
    "状态",
)


def build_inventory_display_rows(
    codes: list[str],
    *,
    period: str = "1d",
    failed: list[str] | None = None,
    meta_index: dict[str, dict],
    idx_1d: dict[str, dict] | None = None,
    names: dict[str, str] | None = None,
) -> list[list]:
    """生成数据库表格行（无 DataFrame / iterrows 开销）。"""
    if not codes:
        return []
    on_disk = meta_index
    failed_set = set(failed or [])
    all_codes = list(dict.fromkeys(codes))
    name_map = names if names is not None else lookup_names(all_codes)
    period_zh = PERIOD_ZH.get(period, period)
    rows: list[list] = []
    for code in sorted(all_codes):
        rec = on_disk.get(code)
        has_file = rec is not None and int(rec.get("rows") or 0) > 0
        known = known_record(code)
        if idx_1d is None and period == "1d":
            idx_1d_use = meta_index
        else:
            idx_1d_use = idx_1d
        status = display_status(
            rec,
            code,
            has_file,
            period=period,
            failed=code in failed_set,
            idx_1d=idx_1d_use,
        )
        name = name_map.get(code) or (rec.get("display_name") if rec else "") or "—"
        if known and known.get("display_name") and name in ("—", ""):
            name = known["display_name"]
        elif known and known.get("status_note") and status in ("已退市", "已变更代码", "停牌"):
            name = f"{name} · {known['status_note'][:18]}"
        rows.append(
            [
                code,
                name,
                format_bar_date(rec.get("start")) if rec else "—",
                format_bar_date(rec.get("end")) if rec else (known.get("last_trade") if known else "—"),
                rec.get("rows") if rec else "—",
                SOURCE_ZH.get(rec.get("source", ""), rec.get("source", "—")) if rec else "—",
                status,
            ]
        )
    rows.sort(key=lambda r: (status_sort_key(str(r[6])), str(r[0])))
    return rows


def build_inventory_table(
    codes: list[str] | None = None,
    *,
    period: str = "1d",
    failed: list[str] | None = None,
    meta_index: dict[str, dict] | None = None,
) -> pd.DataFrame:
    """生成库存表。codes 为空时不展开全市场（由调用方控制）。"""
    on_disk = meta_index if meta_index is not None else _load_meta_index(period)
    failed_set = set(failed or [])

    if codes:
        all_codes = list(dict.fromkeys(codes))
    else:
        all_codes = []

    if not all_codes:
        return pd.DataFrame(
            columns=[
                "股票代码", "名称", "周期", "数据起始", "数据末根",
                "K线根数", "复权", "数据源", "状态", "Parquet", "CSV文件",
            ]
        )

    names = lookup_names(all_codes)
    rows = []
    for code in sorted(all_codes):
        rec = on_disk.get(code)
        has_file = rec is not None and int(rec.get("rows") or 0) > 0
        if code in failed_set and not has_file:
            status = "失败"
        elif has_file:
            status = _inventory_status(rec, True, period=period)
        else:
            status = "未下载"

        rows.append(
            {
                "股票代码": code,
                "名称": names.get(code) or (rec.get("display_name") if rec else "") or "—",
                "周期": PERIOD_ZH.get(period, period),
                "数据起始": format_bar_date(rec.get("start")) if rec else "—",
                "数据末根": format_bar_date(rec.get("end")) if rec else "—",
                "K线根数": rec.get("rows") if rec else "—",
                "复权": ADJUST_ZH.get(rec.get("adjust", ""), rec.get("adjust", "—")) if rec else "—",
                "数据源": SOURCE_ZH.get(rec.get("source", ""), rec.get("source", "—")) if rec else "—",
                "状态": status,
                "Parquet": rec.get("file_path", "—") if rec else "—",
                "CSV文件": rec.get("csv_path", "—") if rec else "—",
            }
        )

    return pd.DataFrame(rows)


def inventory_stats(df: pd.DataFrame) -> dict[str, int]:
    if df.empty:
        return {"共": 0, "已完成": 0, "需更新": 0, "未下载": 0, "失败": 0}
    s = df["状态"].value_counts().to_dict()
    return {
        "共": len(df),
        "已完成": s.get("已完成", 0),
        "需更新": s.get("需更新", 0),
        "未下载": s.get("未下载", 0),
        "失败": s.get("失败", 0),
    }
