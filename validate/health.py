"""分钟线健康判定（库存状态用）。"""
from __future__ import annotations

from core.symbols import is_bse, normalize_code

MINUTE_ROWS_HS = 5000
MINUTE_ROWS_BSE = 3000


def is_minute_record_healthy(rec: dict | None, code: str) -> bool:
    if not rec or int(rec.get("rows") or 0) <= 0:
        return False
    rows = int(rec.get("rows") or 0)
    end = str(rec.get("end") or "")
    src = str(rec.get("source") or "")
    if " " not in end or ":" not in end:
        return False
    if is_bse(normalize_code(code)):
        if "tencent" in src and rows < MINUTE_ROWS_BSE:
            return False
        return rows >= MINUTE_ROWS_BSE
    return rows >= MINUTE_ROWS_HS
