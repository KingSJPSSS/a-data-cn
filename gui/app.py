"""主窗口。"""
from __future__ import annotations

import queue

import customtkinter as ctk

from gui import theme as T
from gui.db_panel import DatabasePanel
from gui.worker import JobWorker
from pipeline.job_control import request_cancel


class DataApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("A股数据台")
        self.geometry("980x720")
        self.minsize(860, 620)
        self.configure(fg_color=T.BG_DEEP)
        self._worker: JobWorker | None = None
        self._queue: queue.Queue = queue.Queue()
        self._busy = False
        self._build()
        self.after(200, self._poll)

    def _build(self) -> None:
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=16, pady=16)
        root.grid_rowconfigure(1, weight=1)
        root.grid_columnconfigure(0, weight=1)

        toolbar = ctk.CTkFrame(root, fg_color="transparent")
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ctk.CTkLabel(toolbar, text="A股数据台", font=T.FONT_TITLE, text_color=T.TEXT).pack(
            side="left", padx=(0, 12)
        )
        self._btn_full = ctk.CTkButton(
            toolbar,
            text="全量下载",
            command=self._start_full,
            width=96,
            height=34,
        )
        self._btn_full.pack(side="left", padx=(0, 6))
        self._btn_update = ctk.CTkButton(
            toolbar,
            text="更新",
            command=self._start_update,
            width=72,
            height=34,
            fg_color="#2d6a4f",
            hover_color="#40916c",
        )
        self._btn_update.pack(side="left", padx=(0, 6))
        self._btn_stop = ctk.CTkButton(
            toolbar,
            text="停止",
            command=self._stop_job,
            width=72,
            height=34,
            fg_color="#9b2226",
            hover_color="#bb3e03",
            state="disabled",
        )
        self._btn_stop.pack(side="left")

        body = ctk.CTkFrame(root, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=3)
        body.grid_rowconfigure(2, weight=1)
        body.grid_columnconfigure(0, weight=1)

        self.db_panel = DatabasePanel(body, toolbar=toolbar)
        self.db_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 8))

        progress_row = ctk.CTkFrame(body, fg_color="transparent")
        progress_row.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        progress_row.grid_columnconfigure(1, weight=1)
        self._status_var = ctk.StringVar(value="空闲")
        ctk.CTkLabel(
            progress_row,
            textvariable=self._status_var,
            font=T.FONT_UI_SM,
            text_color=T.TEXT_DIM,
            width=88,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self._progress = ctk.CTkProgressBar(progress_row, height=14)
        self._progress.grid(row=0, column=1, sticky="ew")
        self._progress.set(0)
        self._pct_var = ctk.StringVar(value="")
        ctk.CTkLabel(
            progress_row,
            textvariable=self._pct_var,
            font=T.FONT_UI_SM,
            text_color=T.TEXT_DIM,
            width=56,
            anchor="e",
        ).grid(row=0, column=2, sticky="e", padx=(8, 0))

        self._log = ctk.CTkTextbox(
            body,
            fg_color=T.INPUT_BG,
            text_color=T.TEXT,
            font=("Consolas", 11),
            height=120,
        )
        self._log.grid(row=2, column=0, sticky="nsew")

    def _append(self, msg: str) -> None:
        self._log.insert("end", msg + "\n")
        self._log.see("end")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self._btn_full.configure(state=state)
        self._btn_update.configure(state=state)
        self._btn_stop.configure(state="normal" if busy else "disabled")
        if not busy:
            self._status_var.set("空闲")
            self._pct_var.set("")
            self._progress.set(0)

    def _update_progress(self, phase: str, current: int, total: int) -> None:
        if total <= 0:
            return
        ratio = min(1.0, max(0.0, current / total))
        self._progress.set(ratio)
        pct = int(ratio * 100)
        self._status_var.set(f"运行中 · {phase}")
        self._pct_var.set(f"{pct}%")

    def _start_full(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._set_busy(True)
        self._status_var.set("运行中 · 全量")
        self._append("全量下载开始（智能检查：跳过/补全/修复/首次）…")
        self._worker = JobWorker(kind="full", queue=self._queue)
        self._worker.start()

    def _start_update(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._set_busy(True)
        self._status_var.set("运行中 · 更新")
        self._append("更新开始（日线+1分钟增量）…")
        self._worker = JobWorker(kind="update", queue=self._queue)
        self._worker.start()

    def _stop_job(self) -> None:
        if not self._busy:
            return
        request_cancel()
        self._status_var.set("正在停止…")
        self._append("已请求停止，当前这只处理完就停…")

    def _poll(self) -> None:
        try:
            while True:
                msg = self._queue.get_nowait()
                if msg == "__DONE__":
                    self._set_busy(False)
                    self.db_panel.mark_stale()
                    self.db_panel.refresh(force=True)
                elif isinstance(msg, str) and msg.startswith("__PROGRESS__|"):
                    parts = msg.split("|")
                    if len(parts) >= 4:
                        phase, cur, tot = parts[1], int(parts[2]), int(parts[3])
                        self._update_progress(phase, cur, tot)
                else:
                    self._append(str(msg))
        except queue.Empty:
            pass
        self.after(200, self._poll)


if __name__ == "__main__":
    DataApp().mainloop()
