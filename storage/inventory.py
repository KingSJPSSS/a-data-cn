"""本地数据库存货清单（类似天勤数据工具表格）。"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from providers.instrument_info import lookup_names
from storage.display_zh import ADJUST_ZH, PERIOD_ZH, SOURCE_ZH
from storage.kline_store import KlineStore


def _status(end_str: str | None, has_file: bool) -> str:
    if not has_file:
        return "未下载"
    if not end_str:
        return "已完成"
    try:
        end_d = pd.to_datetime(format_bar_date(end_str)).date()
    except Exception:
        return "已完成"
    if end_d < date.today() - timedelta(days=5):
        return "需更新"
    return "已完成"


from storage.date_util import format_bar_date
from storage.meta_cache import get_meta_index


def _load_meta_index(period: str = "1d") -> dict[str, dict]:
    """兼容旧调用；走 meta 缓存。"""
    return get_meta_index(period)


def inventory_summary_fast(period: str = "1d") -> dict[str, int]:
    """仅从 meta 统计，不拉股票名称、不建大表。"""
    idx = _load_meta_index(period)
    stats = {"共": len(idx), "已完成": 0, "需更新": 0, "未下载": 0, "失败": 0}
    for rec in idx.values():
        st = _status(rec.get("end"), int(rec.get("rows") or 0) > 0)
        stats[st] = stats.get(st, 0) + 1
    return stats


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
            status = _status(rec.get("end"), True)
        else:
            status = "未下载"

        rows.append(
            {
                "股票代码": code,
                "名称": names.get(code) or "—",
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
