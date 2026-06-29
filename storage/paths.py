"""K 线路径解析。

A 股自定义数据目录（用户可在设置页指定任意盘符路径）使用扁平结构：
  {data_dir}/{period}/{板块}/{code}.parquet

项目内置 data 目录仍使用旧结构：
  {data_dir}/cn_equity/{period}/{板块}/{code}.parquet
"""
from __future__ import annotations

from pathlib import Path

from config.settings import ROOT
from config.user_prefs import get_data_dir


def uses_flat_cn_layout() -> bool:
    """自定义 A 股数据根目录时使用扁平周期目录。"""
    return get_data_dir().resolve() != (ROOT / "data").resolve()


def kline_period_root(*, market: str = "cn_equity", period: str = "1d") -> Path:
    base = get_data_dir()
    if market != "cn_equity":
        return base / market / period
    if uses_flat_cn_layout():
        return base / period
    return base / market / period
