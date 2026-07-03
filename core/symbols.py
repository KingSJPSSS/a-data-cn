"""代码与市场前缀（含北交所 920）。"""
from __future__ import annotations

import re

BOARDS = ("上交所", "深交所", "创业板", "科创板", "北交所")

# 通达信 vipdoc 里混有的指数/基准（不是 A 股正股）
_INDEX_CODES = frozenset(
    {
        "000016",
        "000300",
        "000687",
        "000689",
        "000847",
        "000905",
        "000852",
        "000986",
        "000991",
        "000992",
        "399001",
        "399006",
        "399005",
        "399300",
        "399330",
        "399550",
    }
)


def normalize_code(raw: str) -> str:
    s = str(raw).strip().upper()
    s = s.replace(".SH", "").replace(".SZ", "").replace(".BJ", "")
    s = re.sub(r"^(SH|SZ|BJ)", "", s)
    m = re.search(r"\d{6}", s)
    return m.group(0) if m else s


def is_bse(code: str) -> bool:
    c = normalize_code(code)
    return c.startswith("920") or (c.startswith("92") and len(c) >= 6) or c.startswith("8")


def is_cn_equity_a(code: str) -> bool:
    """沪深京 A 股正股（排除基金、债券、ETF、B 股等）。"""
    c = normalize_code(code)
    if len(c) != 6 or not c.isdigit():
        return False
    if c in _INDEX_CODES:
        return False
    if c.startswith("920"):
        return True
    if c.startswith(("600", "601", "602", "603", "605", "688", "689")):
        return True
    if c.startswith(("000", "001", "002", "003", "300", "301")):
        return True
    return False


def infer_board(code: str) -> str:
    c = normalize_code(code)
    if c.startswith("688") or c.startswith("689"):
        return "科创板"
    if is_bse(c):
        return "北交所"
    if c.startswith("300") or c.startswith("301"):
        return "创业板"
    if c.startswith("6"):
        return "上交所"
    if c.startswith("0"):
        return "深交所"
    return "深交所"


def vipdoc_market(code: str) -> str:
    c = normalize_code(code)
    if is_bse(c):
        return "bj"
    if c.startswith("6") or (c.startswith("9") and not is_bse(c)):
        return "sh"
    return "sz"


def vipdoc_symbol(code: str) -> str:
    c = normalize_code(code)
    return f"{vipdoc_market(c)}{c}"
