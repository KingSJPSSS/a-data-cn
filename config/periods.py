"""周期常量：下载页仅日线+1m；数据库页可查看派生周期。"""
from __future__ import annotations

DERIVED_MINUTE_PERIODS = ("5m", "15m", "30m", "60m")

# GUI 下载页可选周期
DOWNLOAD_PERIOD_CHOICES = ("日线", "1m")

# 数据库库存查看（含 1m 派生的 5/15/30/60）
DATABASE_PERIOD_CHOICES = ("日线", "1m", *DERIVED_MINUTE_PERIODS)

PERIOD_ID_MAP: dict[str, str] = {
    "日线": "1d",
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "60m": "60m",
}

PERIOD_LABEL_MAP: dict[str, str] = {v: k for k, v in PERIOD_ID_MAP.items()}


def period_label_to_id(label: str) -> str:
    return PERIOD_ID_MAP.get(label, label)


def period_id_to_label(period_id: str) -> str:
    return PERIOD_LABEL_MAP.get(period_id, period_id)
