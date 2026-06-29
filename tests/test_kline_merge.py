"""K 线本地合并与增量逻辑单元测试。"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from config.user_prefs import apply_data_dir
from jobs.download_service import (
    _incremental_daily_request,
    _is_daily_up_to_date,
    _meta_end_date,
)
from storage.kline_store import KlineStore, merge_kline_frames


@pytest.fixture
def tmp_store(tmp_path):
    apply_data_dir(tmp_path)
    return KlineStore(period="1d")


def _sample_df(dates: list[str], close_base: float = 10.0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": dates,
            "open": close_base,
            "high": close_base + 1,
            "low": close_base - 1,
            "close": close_base,
            "volume": 1000.0,
        }
    )


def test_merge_kline_frames_unions_and_dedupes():
    old = _sample_df(["2024-01-02", "2024-01-03"], 10.0)
    new = _sample_df(["2024-01-03", "2024-01-04"], 20.0)
    out = merge_kline_frames(old, new)
    assert list(out["date"]) == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert out.loc[out["date"] == "2024-01-03", "close"].iloc[0] == 20.0


def test_save_merge_preserves_older_bars(tmp_store: KlineStore):
    code = "600519"
    tmp_store.save(code, _sample_df(["2024-01-02", "2024-01-03"]), "test", merge=False)
    tmp_store.save(code, _sample_df(["2024-01-03", "2024-01-04"], 20.0), "test", merge=True)
    loaded = tmp_store.load(code)
    assert loaded is not None
    assert list(loaded["date"]) == ["2024-01-02", "2024-01-03", "2024-01-04"]


def test_save_without_merge_overwrites(tmp_store: KlineStore):
    code = "600519"
    tmp_store.save(code, _sample_df(["2024-01-02", "2024-01-03"]), "test", merge=False)
    tmp_store.save(code, _sample_df(["2024-01-04"], 99.0), "test", merge=False)
    loaded = tmp_store.load(code)
    assert loaded is not None
    assert list(loaded["date"]) == ["2024-01-04"]


def test_meta_end_date_parses_record():
    rec = {"end": "2024-06-01"}
    assert _meta_end_date(rec) == date(2024, 6, 1)


def test_is_daily_up_to_date():
    today = date.today()
    assert _is_daily_up_to_date({"end": today.isoformat()}) is True
    assert _is_daily_up_to_date({"end": (today - timedelta(days=5)).isoformat()}) is False


def test_incremental_daily_request():
    last = date(2024, 6, 1)
    req = _incremental_daily_request("600519", "1d", last)
    assert req.mode == "range"
    assert req.start_date == date(2024, 6, 2)
    assert req.end_date == date.today()


def test_resample_from_1m_ohlc():
    from providers.minute_bars import resample_from_1m

    df = _sample_df(
        ["2024-01-02 09:31:00", "2024-01-02 09:32:00", "2024-01-02 09:33:00"],
        10.0,
    )
    df["date"] = [
        "2024-01-02 09:31:00",
        "2024-01-02 09:32:00",
        "2024-01-02 09:33:00",
    ]
    out = resample_from_1m(df, "5m")
    assert len(out) >= 1
    assert out["high"].iloc[0] >= out["low"].iloc[0]


def test_filter_df_by_range_parses_unix_date_strings():
    from providers.kline_request import filter_df_by_range
    from storage.date_util import normalize_date_series

    df = pd.DataFrame(
        {
            "date": ["1513094400", "1777219200"],
            "close": [1.0, 2.0],
        }
    )
    assert normalize_date_series(df["date"]).tolist() == ["2017-12-12", "2026-04-26"]
    out = filter_df_by_range(df, date(2026, 4, 20), date(2026, 5, 27))
    assert len(out) == 1
    assert out["date"].iloc[0] == "1777219200" or str(out["date"].iloc[0]).startswith("2026")
