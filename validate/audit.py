"""任务后 Audit。"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from config.user_prefs import get_log_dir, get_meta_dir
from core.symbols import is_bse, normalize_code
from storage.meta_cache import get_meta_index


@dataclass
class AuditIssue:
    code: str
    period: str
    level: str
    message: str


@dataclass
class AuditReport:
    period: str
    checked: int = 0
    ok: int = 0
    warn: int = 0
    error: int = 0
    issues: list[AuditIssue] = field(default_factory=list)


def _parse_days(end_val, start_val) -> int | None:
    if not end_val or not start_val:
        return None
    try:
        from datetime import date

        e = date.fromisoformat(str(end_val)[:10])
        s = date.fromisoformat(str(start_val)[:10])
        return (e - s).days
    except ValueError:
        return None


def audit_period(period: str, codes: list[str] | None = None) -> AuditReport:
    idx = get_meta_index(period, force=True)
    pool = codes or sorted(idx.keys())
    rep = AuditReport(period=period)
    for code in pool:
        rep.checked += 1
        rec = idx.get(code)
        if not rec or int(rec.get("rows") or 0) <= 0:
            rep.error += 1
            rep.issues.append(AuditIssue(code, period, "error", "无本地数据"))
            continue
        rows = int(rec.get("rows") or 0)
        end = str(rec.get("end") or "")
        start = str(rec.get("start") or "")
        src = str(rec.get("source") or "")
        if period == "1m":
            if " " not in end or ":" not in end:
                rep.error += 1
                rep.issues.append(AuditIssue(code, period, "error", "末根无时分秒"))
                continue
            if is_bse(code) and "tencent" in src and rows < 3000:
                rep.error += 1
                rep.issues.append(AuditIssue(code, period, "error", f"北交所浅历史 {rows} 根"))
                continue
            if rows < 3000 and not is_bse(code):
                rep.warn += 1
                rep.issues.append(AuditIssue(code, period, "warn", f"1m 根数偏少 {rows}"))
                continue
        else:
            span = _parse_days(end, start)
            if span is not None and span < 200 and not is_bse(code):
                rep.warn += 1
                rep.issues.append(AuditIssue(code, period, "warn", f"日线历史偏短 {span} 天"))
                continue
        rep.ok += 1
    rep.error = sum(1 for i in rep.issues if i.level == "error")
    rep.warn = sum(1 for i in rep.issues if i.level == "warn")
    return rep


def save_audit(reports: list[AuditReport]) -> Path:
    log_dir = get_log_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "quality_latest.txt"
    lines = ["—— 数据质量检测 ——"]
    repair: list[dict] = []
    for r in reports:
        lines.append(f"{r.period}：检查 {r.checked} · 正常 {r.ok} · 告警 {r.warn} · 异常 {r.error}")
        for iss in r.issues[:30]:
            tag = "异常" if iss.level == "error" else "告警"
            lines.append(f"  [{tag}] {iss.code} · {iss.message}")
            if iss.level == "error":
                repair.append({"code": iss.code, "period": iss.period, "message": iss.message})
        if len(r.issues) > 30:
            lines.append(f"  … 另有 {len(r.issues) - 30} 条")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (log_dir / "repair_queue.json").write_text(
        json.dumps(repair, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path


def format_summary(reports: list[AuditReport]) -> str:
    return "\n".join(
        f"{r.period}：正常 {r.ok} / {r.checked}，告警 {r.warn}，异常 {r.error}" for r in reports
    )
