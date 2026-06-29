"""A 股板块/交易所目录名（与 data/cn_equity/1d 下子文件夹一致）。"""
from __future__ import annotations

from pathlib import Path

from config.user_prefs import get_meta_dir
from storage.paths import kline_period_root

BOARDS = ("上交所", "深交所", "创业板", "科创板", "北交所")

_CODE_BOARD_CACHE: dict[str, str] | None = None


def infer_board(code: str) -> str:
    """按代码推断板块（与常见 A 股规则一致）。"""
    c = str(code).strip()
    if c.startswith("688") or c.startswith("689"):
        return "科创板"
    if c.startswith("920") or (c.startswith("92") and len(c) >= 6):
        return "北交所"
    if c.startswith("300") or c.startswith("301"):
        return "创业板"
    if c.startswith("6"):
        return "上交所"
    if c.startswith("0"):
        return "深交所"
    return "深交所"


def _scan_code_board_map(period: str = "1d") -> dict[str, str]:
    root = kline_period_root(market="cn_equity", period=period)
    out: dict[str, str] = {}
    for board in BOARDS:
        d = root / board
        if not d.is_dir():
            continue
        for p in d.glob("*.parquet"):
            out[p.stem] = board
    return out


def refresh_board_cache(period: str = "1d") -> None:
    global _CODE_BOARD_CACHE
    _CODE_BOARD_CACHE = _scan_code_board_map(period)


def board_for_code(code: str, *, period: str = "1d", refresh: bool = False) -> str:
    """优先读磁盘实际位置，否则按代码推断。"""
    global _CODE_BOARD_CACHE
    if refresh or _CODE_BOARD_CACHE is None:
        refresh_board_cache(period)
    return _CODE_BOARD_CACHE.get(code) or infer_board(code)


def parquet_path(code: str, *, period: str = "1d", market: str = "cn_equity") -> Path:
    board = board_for_code(code, period=period)
    return kline_period_root(market=market, period=period) / board / f"{code}.parquet"


def csv_path(code: str, *, period: str = "1d", market: str = "cn_equity") -> Path:
    from config.settings import CSV_SUBDIR

    board = board_for_code(code, period=period)
    return kline_period_root(market=market, period=period) / CSV_SUBDIR / board / f"{code}.csv"


def meta_path(code: str, *, period: str = "1d", market: str = "cn_equity") -> Path:
    board = board_for_code(code, period=period)
    return get_meta_dir() / board / f"{market}_{period}_{code}.json"
