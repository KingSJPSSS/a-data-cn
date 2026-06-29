"""数据下载页 — 任务表单 + 日志。"""
from __future__ import annotations

from typing import TYPE_CHECKING

import customtkinter as ctk

from config.periods import DOWNLOAD_PERIOD_CHOICES, period_label_to_id
from gui import theme as T
from jobs.download_service import BatchDownloadResult
from providers.instrument_info import ensure_names_async
from providers.kline_request import MAX_BARS, build_request_from_dates
from providers.minute_bars import DERIVED_MINUTE_PERIODS
from providers.symbols import parse_codes_from_text

if TYPE_CHECKING:
    from gui.app import DataApp


class DownloadPage(ctk.CTkFrame):
    def __init__(self, master, app: DataApp):
        super().__init__(master, fg_color=T.BG_DEEP, corner_radius=0)
        self.app = app
        self.period_var = ctk.StringVar(value="日线")
        self.start_date_var = ctk.StringVar(value="")
        self.end_date_var = ctk.StringVar(value="")

        ctk.CTkLabel(self, text="数据下载", font=T.FONT_TITLE, text_color=T.TEXT).pack(
            anchor="w", pady=(0, 8)
        )

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=1)

        self._build_form(body)
        self._build_log(body)

        self.prog_frame = T.card(self)
        self.prog_label = ctk.CTkLabel(
            self.prog_frame, text="", font=T.FONT_UI_SM, text_color=T.TEXT_DIM
        )
        self.prog_label.pack(anchor="w", padx=12, pady=(6, 0))
        self.prog = ctk.CTkProgressBar(self.prog_frame, progress_color=T.ACCENT)
        self.prog.pack(fill="x", padx=12, pady=(4, 10))
        self.prog.set(0)
        self.prog_frame.pack_forget()

    def _build_form(self, parent) -> None:
        box = T.card(parent)
        box.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        box.grid_columnconfigure(1, weight=1)

        pad = {"padx": 12}
        T.section_title(box, "下载任务").grid(row=0, column=0, columnspan=2, sticky="w", pady=(10, 6), **pad)

        ctk.CTkLabel(box, text="周期", font=T.FONT_UI_SM, text_color=T.TEXT_DIM).grid(
            row=1, column=0, columnspan=2, sticky="w", **pad
        )
        T.seg(box, list(DOWNLOAD_PERIOD_CHOICES), self.period_var).grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=(0, 6), **pad
        )
        ctk.CTkLabel(
            box,
            text="选 1m：只拉 1 分钟，自动派生 5/15/30/60 并写入各周期目录",
            font=T.FONT_UI_SM,
            text_color=T.TEXT_DIM,
            anchor="w",
            wraplength=720,
            justify="left",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 6), **pad)

        ctk.CTkLabel(box, text="股票代码", font=T.FONT_UI_SM, text_color=T.TEXT_DIM).grid(
            row=4, column=0, columnspan=2, sticky="w", **pad
        )
        self.codes_box = T.textbox(box, height=88, font=T.FONT_MONO)
        self.codes_box.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(0, 6), **pad)

        ctk.CTkLabel(box, text="时间范围", font=T.FONT_UI_SM, text_color=T.TEXT_DIM).grid(
            row=6, column=0, columnspan=2, sticky="w", **pad
        )
        range_row = ctk.CTkFrame(box, fg_color="transparent")
        range_row.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(0, 4), **pad)
        range_row.grid_columnconfigure(1, weight=1)
        range_row.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(range_row, text="起始", font=T.FONT_UI_SM, text_color=T.TEXT_DIM).grid(
            row=0, column=0, padx=(0, 6)
        )
        ctk.CTkEntry(
            range_row,
            textvariable=self.start_date_var,
            placeholder_text="如 2020-01-01，留空见说明",
            fg_color=T.INPUT_BG,
            border_color=T.INPUT_BORDER,
        ).grid(row=0, column=1, sticky="ew", padx=(0, 12))

        ctk.CTkLabel(range_row, text="结束", font=T.FONT_UI_SM, text_color=T.TEXT_DIM).grid(
            row=0, column=2, padx=(0, 6)
        )
        ctk.CTkEntry(
            range_row,
            textvariable=self.end_date_var,
            placeholder_text="如 2026-05-25，留空=今天",
            fg_color=T.INPUT_BG,
            border_color=T.INPUT_BORDER,
        ).grid(row=0, column=3, sticky="ew")

        ctk.CTkLabel(
            box,
            text=f"起止皆空=全量历史；单次约最多 {MAX_BARS} 根，超出自动截断到可下载范围",
            font=T.FONT_UI_SM,
            text_color=T.TEXT_DIM,
            anchor="w",
            wraplength=720,
            justify="left",
        ).grid(row=8, column=0, columnspan=2, sticky="w", pady=(0, 6), **pad)

        btn_row = ctk.CTkFrame(box, fg_color="transparent")
        btn_row.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(0, 10), **pad)
        for i in range(3):
            btn_row.grid_columnconfigure(i, weight=1)
        self.btn_download = ctk.CTkButton(
            btn_row,
            text="下载",
            fg_color=T.SURFACE2,
            hover_color=T.BORDER,
            command=lambda: self._start(pool=False),
        )
        self.btn_download.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.btn_pool = ctk.CTkButton(
            btn_row,
            text="全量下载",
            fg_color=T.ACCENT,
            hover_color="#a8844f",
            text_color="#1a1408",
            command=lambda: self._start(pool=True),
        )
        self.btn_pool.grid(row=0, column=1, sticky="ew", padx=4)
        self.btn_stop = ctk.CTkButton(
            btn_row,
            text="停止",
            fg_color=T.SURFACE2,
            command=self._stop_download,
            state="disabled",
        )
        self.btn_stop.grid(row=0, column=2, sticky="ew", padx=(4, 0))

    def _build_log(self, parent) -> None:
        box = T.card(parent)
        box.grid(row=1, column=0, sticky="nsew")
        box.grid_rowconfigure(1, weight=1)
        box.grid_columnconfigure(0, weight=1)

        head = ctk.CTkFrame(box, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        T.section_title(head, "日志").pack(side="left")
        ctk.CTkButton(head, text="清空", width=56, height=24, command=self.clear_log).pack(side="right")

        self.log_box = T.textbox(box, font=T.FONT_MONO, wrap="none")
        self.log_box.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 10))

    def _active_period(self) -> str:
        return period_label_to_id(self.period_var.get())

    def _parse_codes(self) -> list[str]:
        return parse_codes_from_text(self.codes_box.get("1.0", "end"))

    def _build_req(self, code: str, period: str):
        return build_request_from_dates(
            code,
            period,
            self.start_date_var.get(),
            self.end_date_var.get(),
        )

    def _start(self, *, pool: bool) -> None:
        codes = self._parse_codes()
        if not pool and not codes:
            self.append_log("未识别到股票代码（输入中需包含 6 位数字）")
            return
        period = self._active_period()
        code0 = codes[0] if codes else "000001"

        if pool:
            from providers.kline_request import KlineRequest

            req = KlineRequest(code=code0, period=period, mode="full")  # type: ignore[arg-type]
            if period == "1d":
                range_note = "全市场：自动取股票列表，按日线全量（忽略时间范围）"
            else:
                range_note = (
                    "全市场：自动取股票列表；已有 1m 且末根≥今天则跳过，"
                    "否则自末根日起增量 merge，新票全量；并派生 5/15/30/60"
                )
        else:
            req, range_note = self._build_req(code0, period)

        if self.app.start_download(pool=pool, codes=codes, req=req, period=period, skip_existing=True):
            self.append_log(f"时间范围: {req.describe()}")
            if range_note:
                self.append_log(range_note)
            if pool and period == "1d":
                from config.settings import BATCH_SIZE, BATCH_SLEEP_SEC

                self.append_log(
                    f"加速：日 K 每批 {BATCH_SIZE} 只（批间约 {BATCH_SLEEP_SEC}s），全市场仅写 Parquet"
                )
            elif pool and period == "1m":
                from config.settings import (
                    DERIVE_MINUTE_FROM_1M,
                    MINUTE_SUBMIT_INTERVAL,
                    MINUTE_WORKERS,
                    MOOTDX_MIN_INTERVAL,
                )

                self.append_log("无需输入代码；列表获取失败时会用本地日线库存代码")
                if DERIVE_MINUTE_FROM_1M:
                    self.append_log(
                        "每只：1m → 自动派生 "
                        + "/".join(DERIVED_MINUTE_PERIODS)
                        + "（Parquet + CSV）"
                    )
                self.append_log(
                    f"加速：1m 并发 {MINUTE_WORKERS} · 提交 {MINUTE_SUBMIT_INTERVAL}s · "
                    f"API 间隔 {MOOTDX_MIN_INTERVAL}s"
                )
            elif period == "1m":
                from config.settings import (
                    DERIVE_MINUTE_FROM_1M,
                    MINUTE_SUBMIT_INTERVAL,
                    MINUTE_WORKERS,
                    MOOTDX_MIN_INTERVAL,
                )

                if DERIVE_MINUTE_FROM_1M:
                    self.append_log(
                        "1m 下载后自动派生 "
                        + "/".join(DERIVED_MINUTE_PERIODS)
                        + "（各周期 Parquet + CSV）"
                    )
                self.append_log(
                    f"加速：1m 并发 {MINUTE_WORKERS} · 提交间隔 {MINUTE_SUBMIT_INTERVAL}s · "
                    f"API 间隔 {MOOTDX_MIN_INTERVAL}s"
                )
            return
        self.append_log("已有下载任务在运行，请先停止")

    def _set_running(self, running: bool) -> None:
        state = "disabled" if running else "normal"
        self.btn_download.configure(state=state)
        self.btn_pool.configure(state=state)
        self.btn_stop.configure(state="normal" if running else "disabled")

    def _stop_download(self) -> None:
        if self.app._worker:
            self.app._worker.request_stop()
            self.append_log("正在停止…")

    def clear_log(self) -> None:
        self.log_box.delete("1.0", "end")

    def append_log(self, line: str) -> None:
        self.log_box.insert("end", line + "\n")
        self.log_box.see("end")

    def set_progress(self, done: int, total: int, msg: str) -> None:
        if total > 0:
            pct = done / total
            self.prog.set(pct)
            pct_s = f"{pct * 100:.1f}%"
            self.prog_label.configure(text=f"{msg}  ·  {done}/{total} ({pct_s})")
        else:
            self.prog.set(0)
            self.prog_label.configure(text=msg)

    def on_job_done(self, result: BatchDownloadResult | None) -> None:
        self._set_running(False)
        if result:
            self.append_log(
                f"完成 · 成功 {result.ok} · 跳过 {result.skipped} · 失败 {result.fail}"
                + (" · 已中止" if result.stopped else "")
            )
            for d in result.details:
                if d.ok and not d.skipped and d.end:
                    self.append_log(f"  {d.code} 末根 {d.end} · {d.rows} 行")
            self.append_log("提示：末根日期以数据源最新交易日为准。")
            self.app._failed = [d.code for d in result.details if not d.ok and not d.skipped]
            ok_codes = [d.code for d in result.details if d.ok]
            self.app.mark_database_stale()
            if ok_codes:
                self.append_log(f"正在缓存 {len(ok_codes)} 只股票名称…")
                app = self.app

                def _after_names() -> None:
                    app.after(0, app.refresh_database)

                ensure_names_async(ok_codes, on_done=_after_names)
            return
        self.app.mark_database_stale()
