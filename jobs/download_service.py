"""单只/批量下载服务（含全量分页与增量合并）。"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd

from config.settings import (
    ADJUST,
    BATCH_SIZE,
    BATCH_SLEEP_SEC,
    DEFAULT_DAILY_COUNT,
    DERIVE_MINUTE_FROM_1M,
    INCREMENTAL_BAR_COUNT,
    MINUTE_SUBMIT_INTERVAL,
    MINUTE_WORKERS,
)
from jobs.rate_control import ConcurrencyLimiter
from config.user_prefs import is_source_enabled
from providers.chain import KlineChain
from providers.kline_request import KlineRequest, parse_date_text
from providers.minute_bars import (
    ALL_MINUTE_PERIODS,
    DERIVED_MINUTE_PERIODS,
    MinutePeriod,
    fetch_minute_bars,
    resample_from_1m,
)
from providers import tickflow_provider
from providers.symbols import normalize_code
from storage.kline_store import KlineStore
from storage.meta_cache import invalidate_meta_cache

logger = logging.getLogger(__name__)





@dataclass

class CodeDownloadResult:

    code: str

    ok: bool

    rows: int = 0

    start: str | None = None

    end: str | None = None

    source: str | None = None

    file_path: str | None = None

    csv_path: str | None = None

    error: str | None = None

    pages: int = 0

    skipped: bool = False





@dataclass

class BatchDownloadResult:

    total: int

    ok: int

    fail: int

    skipped: int = 0

    stopped: bool = False

    details: list[CodeDownloadResult] = field(default_factory=list)





ProgressFn = Callable[[int, int, str, CodeDownloadResult | None], None]
StopFn = Callable[[], bool]
StatusFn = Callable[[str], None]


def _format_eta(seconds: float) -> str:
    if seconds <= 0 or seconds != seconds:  # nan
        return "—"
    s = int(seconds)
    if s < 60:
        return f"约{s}秒"
    if s < 3600:
        return f"约{s // 60}分"
    h, m = divmod(s, 3600)
    if m:
        return f"约{h}小时{m}分"
    return f"约{h}小时"


def _minute_progress_label(
    *,
    done: int,
    total: int,
    ok: int,
    fail: int,
    elapsed_sec: float,
    phase: str = "",
    extra: str = "",
) -> str:
    pct = (done / total * 100) if total else 0.0
    speed = (done / elapsed_sec * 60) if elapsed_sec > 0.5 else 0.0
    remain = max(total - done, 0)
    if done > 0 and elapsed_sec > 0:
        eta = _format_eta(remain / (done / elapsed_sec))
    else:
        eta = "—"
    parts = [
        f"1m {done}/{total} ({pct:.1f}%)",
        f"成功 {ok} 失败 {fail}",
        f"{speed:.1f}只/分",
        f"剩余 {eta}",
    ]
    if phase:
        parts.insert(0, phase)
    if extra:
        parts.append(extra)
    return " · ".join(parts)


def _result_from_record(
    code: str,
    *,
    ok: bool = True,
    skipped: bool = False,
    error: str | None = None,
    rec: dict | None = None,
) -> CodeDownloadResult:
    res = CodeDownloadResult(code=code, ok=ok, skipped=skipped, error=error)
    if rec:
        res.rows = int(rec.get("rows") or 0)
        res.start = rec.get("start")
        res.end = rec.get("end")
        res.source = rec.get("source")
        res.file_path = rec.get("file_path")
        res.csv_path = rec.get("csv_path")
    return res


def _classify_daily_codes(
    store: KlineStore,
    codes: list[str],
    *,
    skip_existing: bool,
) -> tuple[list[str], list[tuple[str, date]], list[str]]:
    """(已最新跳过, 需增量, 需全量)。"""
    skipped: list[str] = []
    incremental: list[tuple[str, date]] = []
    full_list: list[str] = []
    for code in codes:
        if skip_existing and _local_complete(store, code):
            rec = store.get_record(code)
            if _is_daily_up_to_date(rec):
                skipped.append(code)
                continue
            last_end = _meta_end_date(rec)
            if last_end is not None:
                incremental.append((code, last_end))
                continue
            skipped.append(code)
        else:
            full_list.append(code)
    return skipped, incremental, full_list


def _save_daily_df(
    store: KlineStore,
    code: str,
    df,
    source: str,
    *,
    write_csv: bool,
) -> CodeDownloadResult:
    store.save(code, df, source, write_csv=write_csv, merge=True)
    rec = store.get_record(code)
    return _result_from_record(code, ok=True, rec=rec)


def _meta_end_date(rec: dict | None) -> date | None:
    if not rec:
        return None
    end = rec.get("end")
    if not end or str(end).strip() in ("", "—"):
        return None
    return parse_date_text(str(end))


def _is_daily_up_to_date(rec: dict | None) -> bool:
    """日 K：meta.end 已达今天则视为无需补拉。"""
    end = _meta_end_date(rec)
    if end is None:
        return False
    return end >= date.today()


def _meta_end_datetime(rec: dict | None) -> datetime | None:
    if not rec:
        return None
    end = rec.get("end")
    if not end or str(end).strip() in ("", "—"):
        return None
    try:
        ts = pd.to_datetime(str(end))
        if pd.isna(ts):
            return None
        return ts.to_pydatetime()
    except Exception:
        d = parse_date_text(str(end))
        if d is None:
            return None
        return datetime.combine(d, datetime.min.time())


def _is_minute_up_to_date(rec: dict | None) -> bool:
    """1m：meta 末根日期已达今天则视为无需补拉（与日线一致）。"""
    end = _meta_end_datetime(rec)
    if end is None:
        return False
    return end.date() >= date.today()


def _incremental_daily_request(code: str, period: str, last_end: date) -> KlineRequest:
    start = last_end + timedelta(days=1)
    end = date.today()
    if start > end:
        start = end
    return KlineRequest(
        code=code,
        period=period,  # type: ignore[arg-type]
        mode="range",
        start_date=start,
        end_date=end,
    )


def _incremental_minute_request(code: str, last_end: datetime) -> KlineRequest:
    """从本地末根所在交易日起拉取，merge 去重后叠加新 K 线。"""
    start = last_end.date()
    end = date.today()
    if start > end:
        start = end
    return KlineRequest(
        code=code,
        period="1m",
        mode="range",
        start_date=start,
        end_date=end,
    )


def _local_complete(store: KlineStore, code: str) -> bool:

    """仅当 meta 有有效行数且 Parquet 非空时才视为已有。"""

    rec = store.get_record(code)

    if not rec or not int(rec.get("rows") or 0):

        return False

    pq = store._resolve_parquet(code)

    if pq is None or not pq.exists():

        return False

    try:

        return pq.stat().st_size > 64

    except OSError:

        return False





def _derive_minute_periods_from_1m(
    code: str,
    df1,
    source: str,
    *,
    write_csv: bool,
) -> list[str]:
    """从 1m 派生更高周期并落盘，返回已写入的周期列表。"""
    base = df1.drop(columns=["source", "adjust"], errors="ignore")
    src_tag = source or "mootdx"
    written: list[str] = []
    for p in DERIVED_MINUTE_PERIODS:
        derived = resample_from_1m(base, p)  # type: ignore[arg-type]
        if derived is None or len(derived) == 0:
            continue
        derived = derived.copy()
        derived["source"] = f"{src_tag}_1m派生"
        derived["adjust"] = ADJUST
        st = KlineStore(period=p)
        st.save(code, derived, derived["source"].iloc[0], write_csv=write_csv, merge=True)
        written.append(p)
    return written


def _download_one_minute(
    store: KlineStore,
    req: KlineRequest,
    *,
    full_history: bool = False,
    write_csv: bool = True,
    incremental: bool = False,
) -> CodeDownloadResult:
    code = normalize_code(req.code)
    period: MinutePeriod = (
        req.period if req.period in ALL_MINUTE_PERIODS else "1m"  # type: ignore[assignment]
    )
    res = CodeDownloadResult(code=code, ok=False)
    if period != "1m":
        period = "1m"

    if full_history or req.mode == "full":
        df, src = fetch_minute_bars(code, "1m", full=True)
    elif req.mode == "range":
        s, e = req.resolved_dates()
        df, src = fetch_minute_bars(
            code, "1m", full=True, start_date=s, end_date=e
        )
    else:
        count = req.effective_count()
        df, src = fetch_minute_bars(code, "1m", bars=count)

    if df is None or len(df) == 0:
        if incremental:
            rec = store.get_record(code)
            res.ok = True
            res.skipped = True
            if rec:
                res.rows = int(rec.get("rows") or 0)
                res.start = rec.get("start")
                res.end = rec.get("end")
                res.source = rec.get("source")
                res.file_path = rec.get("file_path")
                res.csv_path = rec.get("csv_path")
            return res
        res.error = "分钟线下载失败（本地 vipdoc 与在线 mootdx 均无数据）"
        return res

    path = store.save(code, df, src or "mootdx", write_csv=write_csv, merge=True)

    if DERIVE_MINUTE_FROM_1M:
        merged = store.load(code)
        base = merged if merged is not None and len(merged) > 0 else df
        written = _derive_minute_periods_from_1m(
            code, base, src or "mootdx", write_csv=write_csv
        )
        if not written:
            logger.warning("%s 1m 派生周期均未生成有效 K 线", code)

    res.ok = True
    res.file_path = str(path)
    res.source = src
    rec = store.get_record(code)
    if rec:
        res.rows = int(rec.get("rows") or 0)
        res.start = rec.get("start")
        res.end = rec.get("end")
        res.csv_path = rec.get("csv_path")
    else:
        res.rows = len(df)
        res.start = str(df["date"].iloc[0])
        res.end = str(df["date"].iloc[-1])
    res.pages = 1
    return res





def _download_one(
    store: KlineStore,
    req: KlineRequest,
    *,
    full_history: bool = False,
    write_csv: bool = True,
    incremental: bool = False,
) -> CodeDownloadResult:

    code = normalize_code(req.code)

    res = CodeDownloadResult(code=code, ok=False)



    if req.period in ALL_MINUTE_PERIODS:

        return _download_one_minute(store, req, full_history=full_history, write_csv=write_csv)



    if full_history or req.mode == "full":

        df, pages = tickflow_provider.fetch_kline_paginated(code, req.period)

        source = "tickflow"

        if df is None or len(df) == 0:

            fr = KlineChain.fetch(req)

            df, source, err = fr.df, fr.source, fr.error

            pages = 1 if df is not None else 0

            if df is None:

                res.error = err or "下载失败"

                return res

        res.pages = pages

    else:

        fr = KlineChain.fetch(req)

        df, source = fr.df, fr.source

        if df is None:
            if incremental:
                rec = store.get_record(code)
                res.ok = True
                res.skipped = True
                if rec:
                    res.rows = int(rec.get("rows") or 0)
                    res.start = rec.get("start")
                    res.end = rec.get("end")
                    res.source = rec.get("source")
                    res.file_path = rec.get("file_path")
                    res.csv_path = rec.get("csv_path")
                return res
            res.error = fr.error or "下载失败"
            return res

        res.pages = 1

    if incremental and (df is None or len(df) == 0):
        rec = store.get_record(code)
        res.ok = True
        res.skipped = True
        if rec:
            res.rows = int(rec.get("rows") or 0)
            res.start = rec.get("start")
            res.end = rec.get("end")
            res.source = rec.get("source")
            res.file_path = rec.get("file_path")
            res.csv_path = rec.get("csv_path")
        return res

    path = store.save(code, df, source or "未知", write_csv=write_csv, merge=True)

    res.ok = True
    res.file_path = str(path)
    res.source = source
    rec = store.get_record(code)
    if rec:
        res.rows = int(rec.get("rows") or 0)
        res.start = rec.get("start")
        res.end = rec.get("end")
        res.csv_path = rec.get("csv_path")
    else:
        res.rows = len(df)
        res.start = str(df["date"].iloc[0])
        res.end = str(df["date"].iloc[-1])

    return res





def _scan_existing_minute_codes(store: KlineStore) -> set[str]:
    """一次扫描 1m 目录，避免全市场逐只读 meta/stat。"""
    from storage.board import BOARDS

    existing: set[str] = set()
    for board in BOARDS:
        board_dir = store.root / board
        if not board_dir.is_dir():
            continue
        for pq in board_dir.glob("*.parquet"):
            try:
                if pq.stat().st_size > 64:
                    existing.add(pq.stem)
            except OSError:
                continue
    for pq in store.root.glob("*.parquet"):
        try:
            if pq.stat().st_size > 64:
                existing.add(pq.stem)
        except OSError:
            continue
    return existing


def _classify_minute_codes(
    store: KlineStore,
    codes: list[str],
    *,
    skip_existing: bool,
    on_status: StatusFn | None = None,
) -> tuple[list[str], list[tuple[str, datetime]], list[str]]:
    """(已最新跳过, 需增量, 需全量) — 与日线分类逻辑一致。"""
    if not skip_existing:
        return [], [], list(codes)
    if on_status:
        on_status("分类本地 1m：跳过 / 增量 / 全量…")
    existing = _scan_existing_minute_codes(store)
    skipped: list[str] = []
    incremental: list[tuple[str, datetime]] = []
    full_list: list[str] = []
    for code in codes:
        if code not in existing:
            full_list.append(code)
            continue
        if not _local_complete(store, code):
            full_list.append(code)
            continue
        rec = store.get_record(code)
        if _is_minute_up_to_date(rec):
            skipped.append(code)
            continue
        last_end = _meta_end_datetime(rec)
        if last_end is not None:
            incremental.append((code, last_end))
            continue
        full_list.append(code)
    if on_status:
        on_status(
            f"分类完成：跳过 {len(skipped)} · 增量 {len(incremental)} · 全量 {len(full_list)}"
        )
    return skipped, incremental, full_list


def _download_codes_minute(
    codes: list[str],
    req_template: KlineRequest,
    *,
    full_history: bool = False,
    write_csv: bool = True,
    skip_existing: bool = False,
    should_stop: StopFn | None = None,
    on_progress: ProgressFn | None = None,
    on_status: StatusFn | None = None,
) -> BatchDownloadResult:
    """1 分钟下载：有限并发 + API 间隔；成功后自动派生 5/15/30/60。"""
    store = KlineStore(period="1m")
    skipped_codes, incremental_list, full_list = _classify_minute_codes(
        store, codes, skip_existing=skip_existing, on_status=on_status
    )
    # (code, last_end) — last_end 为 None 表示全量
    work_items: list[tuple[str, datetime | None]] = [
        (code, last_end) for code, last_end in incremental_list
    ] + [(code, None) for code in full_list]
    details: list[CodeDownloadResult] = []
    ok = fail = 0
    skipped = len(skipped_codes)
    stopped = False
    total = len(codes)
    done = len(skipped_codes)
    progress_lock = threading.Lock()

    if skipped_codes and on_status:
        on_status(f"跳过已最新 1m：{skipped} 只")
    if incremental_list and on_status:
        on_status(f"增量补 1m：{len(incremental_list)} 只（自末根日起 merge）")
    if full_list and on_status:
        on_status(f"全量拉 1m：{len(full_list)} 只（本地无文件）")
    if work_items and on_status:
        on_status(f"开始下载：共 {len(work_items)} 只…")

    start_ts = time.monotonic()
    last_status_log_at = 0.0

    def _emit_progress(*, phase: str = "", extra: str = "") -> None:
        if not on_progress:
            return
        on_progress(
            done,
            total,
            _minute_progress_label(
                done=done,
                total=total,
                ok=ok,
                fail=fail,
                elapsed_sec=time.monotonic() - start_ts,
                phase=phase,
                extra=extra,
            ),
            None,
        )

    def _maybe_status_log() -> None:
        nonlocal last_status_log_at
        if not on_status or done <= len(skipped_codes):
            return
        now = time.monotonic()
        downloaded = done - len(skipped_codes)
        if downloaded > 0 and (
            now - last_status_log_at >= 30
            or downloaded % 100 == 0
        ):
            last_status_log_at = now
            on_status(
                _minute_progress_label(
                    done=done,
                    total=total,
                    ok=ok,
                    fail=fail,
                    elapsed_sec=now - start_ts,
                    phase="进度",
                )
            )

    if on_progress and skipped_codes:
        _emit_progress(phase="已跳过", extra=f"{skipped} 只")

    def _tick(code: str, one: CodeDownloadResult) -> None:
        nonlocal done
        with progress_lock:
            done += 1
            d = done
        extra = code
        if one.ok and not one.skipped and one.rows:
            extra = f"{code} · {one.rows}行"
        elif not one.ok:
            extra = f"失败 {code}"
        if on_progress:
            on_progress(
                d,
                total,
                _minute_progress_label(
                    done=d,
                    total=total,
                    ok=ok,
                    fail=fail,
                    elapsed_sec=time.monotonic() - start_ts,
                    extra=extra,
                ),
                one,
            )
        _maybe_status_log()

    def _count(one: CodeDownloadResult) -> None:
        nonlocal ok, fail, skipped
        if one.ok:
            if one.skipped:
                skipped += 1
            else:
                ok += 1
        else:
            fail += 1

    def _work(code: str, last_end: datetime | None) -> CodeDownloadResult:
        if last_end is not None:
            req = _incremental_minute_request(code, last_end)
            with ConcurrencyLimiter(MINUTE_WORKERS):
                return _download_one_minute(
                    store,
                    req,
                    full_history=False,
                    write_csv=write_csv,
                    incremental=True,
                )
        req = KlineRequest(
            code=code,
            period="1m",
            mode="full",
            count=req_template.count,
            start_date=req_template.start_date,
            end_date=req_template.end_date,
        )
        with ConcurrencyLimiter(MINUTE_WORKERS):
            return _download_one_minute(
                store, req, full_history=True, write_csv=write_csv
            )

    if work_items and not stopped:
        with ThreadPoolExecutor(max_workers=MINUTE_WORKERS) as pool:
            futures = {}
            queued = 0
            for code, last_end in work_items:
                if should_stop and should_stop():
                    stopped = True
                    break
                futures[pool.submit(_work, code, last_end)] = code
                queued += 1
                if on_progress and (
                    queued == 1
                    or queued % 50 == 0
                    or queued == len(work_items)
                ):
                    inflight = min(queued, MINUTE_WORKERS)
                    on_progress(
                        done,
                        total,
                        _minute_progress_label(
                            done=done,
                            total=total,
                            ok=ok,
                            fail=fail,
                            elapsed_sec=time.monotonic() - start_ts,
                            phase="提交队列",
                            extra=f"{queued}/{len(work_items)} · 并发 {inflight}",
                        ),
                        None,
                    )
                if MINUTE_SUBMIT_INTERVAL > 0:
                    time.sleep(MINUTE_SUBMIT_INTERVAL)
            for fut in as_completed(futures):
                if should_stop and should_stop():
                    stopped = True
                    pool.shutdown(wait=False, cancel_futures=True)
                    break
                code = futures[fut]
                try:
                    one = fut.result()
                except Exception as e:
                    one = CodeDownloadResult(code=code, ok=False, error=str(e))
                details.append(one)
                _count(one)
                _tick(code, one)

    return BatchDownloadResult(
        total=total,
        ok=ok,
        fail=fail,
        skipped=skipped,
        stopped=stopped,
        details=details,
    )


def _download_codes_sequential(
    codes: list[str],
    req_template: KlineRequest,
    *,
    full_history: bool = False,
    write_csv: bool = True,
    skip_existing: bool = False,
    should_stop: StopFn | None = None,
    on_progress: ProgressFn | None = None,
) -> BatchDownloadResult:
    """非日 K / 非 1m 批量路径（保留兼容）。"""
    store = KlineStore(period=req_template.period)
    details: list[CodeDownloadResult] = []
    ok = fail = skipped = 0
    stopped = False

    for i, code in enumerate(codes):
        if should_stop and should_stop():
            stopped = True
            break

        if skip_existing and _local_complete(store, code):
            rec = store.get_record(code)
            if req_template.period == "1d" and not _is_daily_up_to_date(rec):
                last_end = _meta_end_date(rec)
                if last_end is not None:
                    inc_req = _incremental_daily_request(
                        code, req_template.period, last_end
                    )
                    one = _download_one(
                        store,
                        inc_req,
                        full_history=False,
                        write_csv=write_csv,
                        incremental=True,
                    )
                    details.append(one)
                    if one.ok:
                        if one.skipped:
                            skipped += 1
                        else:
                            ok += 1
                    else:
                        fail += 1
                    if on_progress:
                        tag = f"跳过 {code}" if one.skipped else f"增量 {code}"
                        on_progress(i + 1, len(codes), tag, one)
                    time.sleep(0.05)
                    continue
            one = CodeDownloadResult(code=code, ok=True, skipped=True)
            details.append(one)
            skipped += 1
            if on_progress:
                on_progress(i + 1, len(codes), f"跳过 {code}", one)
            continue

        req = KlineRequest(
            code=code,
            period=req_template.period,
            mode=req_template.mode,
            count=req_template.count,
            start_date=req_template.start_date,
            end_date=req_template.end_date,
        )
        one = _download_one(store, req, full_history=full_history, write_csv=write_csv)
        details.append(one)
        if one.ok:
            ok += 1
        else:
            fail += 1
        if on_progress:
            on_progress(i + 1, len(codes), f"正在下载 {code}", one)
        time.sleep(0.05)

    return BatchDownloadResult(
        total=len(codes),
        ok=ok,
        fail=fail,
        skipped=skipped,
        stopped=stopped,
        details=details,
    )


def _download_codes_daily(
    codes: list[str],
    req_template: KlineRequest,
    *,
    full_history: bool = False,
    write_csv: bool = True,
    skip_existing: bool = False,
    should_stop: StopFn | None = None,
    on_progress: ProgressFn | None = None,
) -> BatchDownloadResult:
    """日 K 批量路径：TickFlow /klines/batch + 单只回退。"""
    store = KlineStore(period=req_template.period)
    period = req_template.period
    skipped_codes, incremental, full_list = _classify_daily_codes(
        store, codes, skip_existing=skip_existing
    )
    details: list[CodeDownloadResult] = []
    ok = fail = skipped = 0
    stopped = False
    total = len(codes)
    done = 0
    use_batch = is_source_enabled("tickflow")

    def _tick(code: str, one: CodeDownloadResult, label: str) -> None:
        nonlocal done
        done += 1
        if on_progress:
            on_progress(done, total, label, one)

    def _count(one: CodeDownloadResult) -> None:
        nonlocal ok, fail, skipped
        if one.ok:
            if one.skipped:
                skipped += 1
            else:
                ok += 1
        else:
            fail += 1

    for code in skipped_codes:
        if should_stop and should_stop():
            stopped = True
            break
        one = _result_from_record(code, ok=True, skipped=True, rec=store.get_record(code))
        details.append(one)
        _count(one)
        _tick(code, one, f"跳过 {code}")

    def _process_batch(
        batch_codes: list[str],
        *,
        count: int,
        tag: str,
        allow_full_fallback: bool,
        last_ends: dict[str, date] | None = None,
    ) -> None:
        nonlocal stopped
        if not batch_codes:
            return
        if use_batch:
            hit = tickflow_provider.fetch_daily_batch(
                batch_codes, count=count, period=period
            )
        else:
            hit = {}
        for code in batch_codes:
            if should_stop and should_stop():
                stopped = True
                return
            df = hit.get(code)
            if df is not None and len(df) > 0:
                one = _save_daily_df(store, code, df, "tickflow", write_csv=write_csv)
            elif allow_full_fallback and full_history:
                req = KlineRequest(code=code, period=period, mode="full")  # type: ignore[arg-type]
                one = _download_one(
                    store, req, full_history=True, write_csv=write_csv
                )
            else:
                last_end = (last_ends or {}).get(code) or _meta_end_date(
                    store.get_record(code)
                )
                if last_end is None:
                    one = _result_from_record(code, ok=True, skipped=True)
                else:
                    inc_req = _incremental_daily_request(code, period, last_end)
                    one = _download_one(
                        store,
                        inc_req,
                        full_history=False,
                        write_csv=write_csv,
                        incremental=True,
                    )
            details.append(one)
            _count(one)
            lbl = f"跳过 {code}" if one.skipped else f"{tag} {code}"
            _tick(code, one, lbl)

    for i in range(0, len(incremental), BATCH_SIZE):
        if should_stop and should_stop():
            stopped = True
            break
        chunk = incremental[i : i + BATCH_SIZE]
        chunk_codes = [c for c, _ in chunk]
        last_ends = {c: d for c, d in chunk}
        _process_batch(
            chunk_codes,
            count=INCREMENTAL_BAR_COUNT,
            tag="增量",
            allow_full_fallback=False,
            last_ends=last_ends,
        )
        if stopped:
            break
        if use_batch and i + BATCH_SIZE < len(incremental):
            time.sleep(BATCH_SLEEP_SEC)

    full_count = DEFAULT_DAILY_COUNT if full_history else req_template.effective_count()
    for i in range(0, len(full_list), BATCH_SIZE):
        if should_stop and should_stop():
            stopped = True
            break
        chunk = full_list[i : i + BATCH_SIZE]
        _process_batch(
            chunk,
            count=full_count,
            tag="下载",
            allow_full_fallback=True,
        )
        if stopped:
            break
        if use_batch and i + BATCH_SIZE < len(full_list):
            time.sleep(BATCH_SLEEP_SEC)

    return BatchDownloadResult(
        total=total,
        ok=ok,
        fail=fail,
        skipped=skipped,
        stopped=stopped,
        details=details,
    )


def download_codes(
    codes: list[str],
    req_template: KlineRequest,
    *,
    full_history: bool = False,
    write_csv: bool = True,
    skip_existing: bool = False,
    should_stop: StopFn | None = None,
    on_progress: ProgressFn | None = None,
    on_status: StatusFn | None = None,
) -> BatchDownloadResult:
    codes = list(dict.fromkeys(normalize_code(c) for c in codes if normalize_code(c)))
    if req_template.period == "1d":
        result = _download_codes_daily(
            codes,
            req_template,
            full_history=full_history,
            write_csv=write_csv,
            skip_existing=skip_existing,
            should_stop=should_stop,
            on_progress=on_progress,
        )
    elif req_template.period == "1m":
        result = _download_codes_minute(
            codes,
            req_template,
            full_history=full_history,
            write_csv=write_csv,
            skip_existing=skip_existing,
            should_stop=should_stop,
            on_progress=on_progress,
            on_status=on_status,
        )
    else:
        result = _download_codes_sequential(
            codes,
            req_template,
            full_history=full_history,
            write_csv=write_csv,
            skip_existing=skip_existing,
            should_stop=should_stop,
            on_progress=on_progress,
        )

    invalidate_meta_cache(req_template.period)
    if req_template.period == "1m" and DERIVE_MINUTE_FROM_1M:
        for p in DERIVED_MINUTE_PERIODS:
            invalidate_meta_cache(p)
    try:
        from providers.minute_bars import probe_upstream_periods

        probe_upstream_periods.cache_clear()
    except Exception:
        pass
    return result


def download_pool_full(
    pool_id: str = "CN_Equity_A",
    *,
    period: str = "1d",
    skip_existing: bool = False,
    should_stop: StopFn | None = None,
    on_progress: ProgressFn | None = None,
    on_status: StatusFn | None = None,
) -> BatchDownloadResult:
    """全市场任务：自动解析代码列表（TickFlow → 缓存 → 本地日线库），再按周期批量下载。"""
    from providers.pool_codes import list_cn_equity_a

    codes = list_cn_equity_a(on_status=on_status)
    if not codes:
        return BatchDownloadResult(total=0, ok=0, fail=0, skipped=0, details=[])

    if on_status:
        pl = "日线" if period == "1d" else period
        on_status(f"共 {len(codes)} 只 · 开始全市场 {pl} 下载…")

    req = KlineRequest(code=codes[0], period=period, mode="full")  # type: ignore[arg-type]
    write_csv = period != "1d"
    return download_codes(
        codes,
        req,
        full_history=True,
        write_csv=write_csv,
        skip_existing=skip_existing,
        should_stop=should_stop,
        on_progress=on_progress,
        on_status=on_status,
    )

