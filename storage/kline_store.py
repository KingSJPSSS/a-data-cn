"""K 线本地存储：Parquet（主） + CSV；按交易所/板块分子目录。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from config.settings import ADJUST, CSV_COLUMNS, CSV_SUBDIR
from config.user_prefs import get_meta_dir
from storage.paths import kline_period_root
from storage.board import BOARDS, board_for_code, csv_path as board_csv_path, meta_path as board_meta_path
from storage.board import parquet_path as board_parquet_path
from storage.date_util import format_bar_date, normalize_date_series, normalize_minute_date_series
from storage.kline_normalize import normalize_daily_df, normalize_minute_df
from providers.minute_bars import ALL_MINUTE_PERIODS
from storage.trade_status import apply_known_to_meta, preserve_meta_fields, trim_to_last_trade


def merge_kline_frames(
    old: pd.DataFrame | None,
    new: pd.DataFrame,
    *,
    minute: bool = False,
) -> pd.DataFrame:
    """合并新旧 K 线：按 date 排序，同键保留后者（新数据覆盖旧值）。"""
    if old is None or len(old) == 0:
        return new.copy()
    if new is None or len(new) == 0:
        return old.copy()
    out = pd.concat([old, new], ignore_index=True)
    if "date" in out.columns:
        out = out.copy()
        norm = normalize_minute_date_series if minute else normalize_date_series
        out["date"] = norm(out["date"])
    out = (
        out.sort_values("date")
        .drop_duplicates(subset=["date"], keep="last")
        .reset_index(drop=True)
    )
    if "date" in out.columns:
        out = out[out["date"].notna() & (out["date"].astype(str).str.strip() != "")].reset_index(
            drop=True
        )
    return out


class KlineStore:
    def __init__(self, market: str = "cn_equity", period: str = "1d"):
        self.market = market
        self.period = period
        self.root = kline_period_root(market=market, period=period)
        self.csv_root = self.root / CSV_SUBDIR
        self.root.mkdir(parents=True, exist_ok=True)
        self.csv_root.mkdir(parents=True, exist_ok=True)
        for board in BOARDS:
            (self.root / board).mkdir(parents=True, exist_ok=True)
            (self.csv_root / board).mkdir(parents=True, exist_ok=True)
        get_meta_dir().mkdir(parents=True, exist_ok=True)

    def _board(self, code: str) -> str:
        return board_for_code(code, period=self.period)

    def path_parquet(self, code: str) -> Path:
        return board_parquet_path(code, period=self.period, market=self.market)

    def path_csv(self, code: str) -> Path:
        return board_csv_path(code, period=self.period, market=self.market)

    def meta_path(self, code: str) -> Path:
        return board_meta_path(code, period=self.period, market=self.market)

    def _resolve_parquet(self, code: str) -> Path | None:
        p = self.path_parquet(code)
        if p.exists():
            return p
        legacy = self.root / f"{code}.parquet"
        if legacy.exists():
            return legacy
        for board in BOARDS:
            p2 = self.root / board / f"{code}.parquet"
            if p2.exists():
                return p2
        return None

    def _resolve_csv(self, code: str) -> Path | None:
        p = self.path_csv(code)
        if p.exists():
            return p
        legacy = self.csv_root / f"{code}.csv"
        if legacy.exists():
            return legacy
        for board in BOARDS:
            p2 = self.csv_root / board / f"{code}.csv"
            if p2.exists():
                return p2
        return None

    @staticmethod
    def _df_for_csv(df: pd.DataFrame) -> pd.DataFrame:
        cols = [c for c in CSV_COLUMNS if c in df.columns]
        return df[cols].copy()

    def write_csv(self, code: str, df: pd.DataFrame) -> Path:
        p = self.path_csv(code)
        p.parent.mkdir(parents=True, exist_ok=True)
        out = self._df_for_csv(df)
        out.to_csv(p, index=False, encoding="utf-8-sig")
        return p

    def save(
        self,
        code: str,
        df: pd.DataFrame,
        source: str,
        *,
        write_csv: bool = True,
        merge: bool = True,
    ) -> Path:
        p = self.path_parquet(code)
        p.parent.mkdir(parents=True, exist_ok=True)
        minute = self.period in ALL_MINUTE_PERIODS
        if merge:
            existing = self.load(code)
            df = merge_kline_frames(existing, df, minute=minute)
        else:
            df = df.copy()
            if "date" in df.columns:
                norm = normalize_minute_date_series if minute else normalize_date_series
                df["date"] = norm(df["date"])
            df = df.sort_values("date").drop_duplicates(subset=["date"], keep="last")
        df = trim_to_last_trade(code, df)
        if self.period == "1d":
            normalized = normalize_daily_df(df, source)
            if normalized is not None:
                df = normalized
        elif self.period in ALL_MINUTE_PERIODS:
            normalized = normalize_minute_df(df, source)
            if normalized is not None:
                df = normalized
        if "date" in df.columns:
            df = df.copy()
            norm = normalize_minute_date_series if minute else normalize_date_series
            df["date"] = norm(df["date"])
        df.to_parquet(p, index=False)

        csv_p: Path | None = None
        if write_csv:
            csv_p = self.write_csv(code, df)

        board = self._board(code)
        mp = self.meta_path(code)
        old_meta: dict | None = None
        if mp.exists():
            try:
                old_meta = json.loads(mp.read_text(encoding="utf-8"))
            except Exception:
                old_meta = None
        meta = {
            "code": code,
            "board": board,
            "market": self.market,
            "period": self.period,
            "adjust": ADJUST,
            "source": source,
            "rows": len(df),
            "start": format_bar_date(df["date"].iloc[0]) if len(df) else None,
            "end": format_bar_date(df["date"].iloc[-1]) if len(df) else None,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "file_path": str(p.resolve()),
            "csv_path": str(csv_p.resolve()) if csv_p else None,
        }
        meta = preserve_meta_fields(old_meta, meta)
        meta = apply_known_to_meta(code, meta)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        # 删除旧平铺 meta
        legacy_meta = get_meta_dir() / f"{self.market}_{self.period}_{code}.json"
        if legacy_meta.exists() and legacy_meta.resolve() != mp.resolve():
            legacy_meta.unlink(missing_ok=True)
        return p

    def export_csv_from_parquet(self, code: str) -> Path | None:
        df = self.load(code)
        if df is None:
            return None
        csv_p = self.write_csv(code, df)
        mp = self.meta_path(code)
        if not mp.exists():
            legacy = get_meta_dir() / f"{self.market}_{self.period}_{code}.json"
            if legacy.exists():
                mp = legacy
        if mp.exists():
            meta = json.loads(mp.read_text(encoding="utf-8"))
            meta["csv_path"] = str(csv_p.resolve())
            meta["board"] = self._board(code)
            meta["updated_at"] = datetime.now().isoformat(timespec="seconds")
            dest = self.meta_path(code)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return csv_p

    def export_all_csv(self) -> tuple[int, int]:
        codes = self.list_codes()
        ok = 0
        for code in codes:
            if self.export_csv_from_parquet(code):
                ok += 1
        return ok, len(codes)

    def get_record(self, code: str) -> dict | None:
        mp = self.meta_path(code)
        if not mp.exists():
            legacy = get_meta_dir() / f"{self.market}_{self.period}_{code}.json"
            if legacy.exists():
                mp = legacy
        if mp.exists():
            rec = json.loads(mp.read_text(encoding="utf-8"))
            pq = self._resolve_parquet(code)
            cp = self._resolve_csv(code)
            if pq:
                rec["file_path"] = str(pq.resolve())
            if cp:
                rec["csv_path"] = str(cp.resolve())
            rec.setdefault("board", self._board(code))
            return rec
        pq = self._resolve_parquet(code)
        if not pq:
            return None
        df = pd.read_parquet(pq)
        cp = self._resolve_csv(code)
        return {
            "code": code,
            "board": self._board(code),
            "market": self.market,
            "period": self.period,
            "rows": len(df),
            "start": format_bar_date(df["date"].iloc[0]) if len(df) else None,
            "end": format_bar_date(df["date"].iloc[-1]) if len(df) else None,
            "file_path": str(pq.resolve()),
            "csv_path": str(cp.resolve()) if cp else None,
            "source": "?",
            "adjust": ADJUST,
        }

    def load(self, code: str, *, prefer: str = "parquet") -> pd.DataFrame | None:
        if prefer == "csv":
            cp = self._resolve_csv(code)
            if cp:
                return pd.read_csv(cp, encoding="utf-8-sig")
        pq = self._resolve_parquet(code)
        if pq:
            return pd.read_parquet(pq)
        cp = self._resolve_csv(code)
        if cp:
            return pd.read_csv(cp, encoding="utf-8-sig")
        return None

    def list_codes(self) -> list[str]:
        codes: set[str] = set()
        for board in BOARDS:
            codes |= {p.stem for p in (self.root / board).glob("*.parquet")}
            codes |= {p.stem for p in (self.csv_root / board).glob("*.csv")}
        codes |= {p.stem for p in self.root.glob("*.parquet")}
        codes |= {p.stem for p in self.csv_root.glob("*.csv")}
        return sorted(codes)

    def summary(self) -> list[dict]:
        out = []
        for code in self.list_codes():
            rec = self.get_record(code)
            if rec:
                out.append(rec)
            else:
                out.append({"code": code, "rows": "?", "source": "?"})
        return out


ParquetStore = KlineStore
