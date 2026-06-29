"""1m 增量分类与请求（与日线维护策略一致）。"""
from __future__ import annotations

from datetime import date, datetime

from jobs.download_service import (
    _incremental_minute_request,
    _is_minute_up_to_date,
    _meta_end_datetime,
)
from providers.kline_request import KlineRequest


def test_meta_end_datetime_parses_minute_string():
    rec = {"end": "2026-05-20 15:00:00"}
    dt = _meta_end_datetime(rec)
    assert dt is not None
    assert dt.year == 2026 and dt.month == 5 and dt.day == 20


def test_minute_up_to_date_when_end_is_today():
    today = date.today().strftime("%Y-%m-%d 15:00:00")
    assert _is_minute_up_to_date({"end": today}) is True


def test_minute_not_up_to_date_when_end_is_old():
    assert _is_minute_up_to_date({"end": "2020-01-02 15:00:00"}) is False


def test_incremental_minute_request_from_last_end():
    req = _incremental_minute_request(
        "600000", datetime(2026, 5, 20, 15, 0, 0)
    )
    assert isinstance(req, KlineRequest)
    assert req.period == "1m"
    assert req.mode == "range"
    assert req.start_date == date(2026, 5, 20)
    assert req.end_date == date.today()
