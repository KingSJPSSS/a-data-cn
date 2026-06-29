"""标的代码格式转换。"""
import re

_SUFFIX_MAP = {
    "sh": "SH",
    "sz": "SZ",
    "bj": "BJ",
    "hk": "HK",
    "us": "US",
}


def normalize_code(raw: str) -> str:
    """任意输入 → 6 位数字（A股）或原样（带后缀的海外）。"""
    s = raw.strip().upper()
    s = s.replace(".SH", "").replace(".SZ", "").replace(".BJ", "")
    s = re.sub(r"^(SH|SZ|BJ)", "", s)
    m = re.search(r"\d{6}", s)
    if m:
        return m.group(0)
    return s


def parse_codes_from_text(raw: str) -> list[str]:
    """从任意文本按出现顺序提取不重复的 6 位股票代码。"""
    seen: set[str] = set()
    out: list[str] = []
    for m in re.finditer(r"\d{6}", raw):
        code = m.group(0)
        if code not in seen:
            seen.add(code)
            out.append(code)
    return out


def to_tickflow_symbol(code: str) -> str:
    """6 位 A 股代码 → TickFlow 格式 600519.SH。"""
    c = normalize_code(code)
    if "." in c:
        return c
    if c.startswith(("6", "9")):
        return f"{c}.SH"
    if c.startswith("8"):
        return f"{c}.BJ"
    return f"{c}.SZ"


def from_tickflow_symbol(symbol: str) -> str:
    """600519.SH → 600519。"""
    return symbol.split(".")[0] if "." in symbol else symbol


def eastmoney_secid(code: str) -> str:
    c = normalize_code(code)
    if c.startswith(("6", "9")):
        return f"1.{c}"
    if c.startswith("8"):
        return f"0.{c}"
    return f"0.{c}"
