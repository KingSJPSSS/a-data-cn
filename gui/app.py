"""A股数据台 — 桌面 GUI 主壳（CustomTkinter）。"""
from __future__ import annotations

import sys
from pathlib import Path

import customtkinter as ctk

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.user_prefs import init_from_disk
from gui import theme as T
from gui.pages import DatabasePage, DownloadPage, SettingsPage
from gui.worker import DownloadWorker, JobEvent
from providers.kline_request import KlineRequest, MAX_BARS

NAV_ITEMS = ("下载", "数据库", "设置")


class DataApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        T.apply_app_theme()
        self.title("A股数据台")
        self.geometry("1180x820")
        self.minsize(1000, 700)
        self.configure(fg_color=T.BG_DEEP)

        self._nav = ctk.StringVar(value="下载")
        self._worker = None
        self._failed: list[str] = []
        self._watch_codes: list[str] = []
        self._nav_btns: dict[str, ctk.CTkButton] = {}
        self._current_page = ""

        self._build_shell()
        self.show_page("下载")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._poll_worker)

    def _build_shell(self) -> None:
        side = ctk.CTkFrame(self, width=200, fg_color=T.BG, corner_radius=0)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        ctk.CTkLabel(
            side,
            text="A股数据台",
            font=("Microsoft YaHei UI", 14, "bold"),
            text_color=T.ACCENT,
        ).pack(anchor="w", padx=18, pady=(22, 18))

        for name in NAV_ITEMS:
            btn = ctk.CTkButton(
                side,
                text=name,
                anchor="w",
                fg_color="transparent",
                text_color=T.TEXT,
                hover_color=T.SURFACE2,
                command=lambda n=name: self.show_page(n),
            )
            btn.pack(fill="x", padx=10, pady=3)
            self._nav_btns[name] = btn

        self.body = ctk.CTkFrame(self, fg_color=T.BG_DEEP, corner_radius=0)
        self.body.pack(side="left", fill="both", expand=True)
        self.body.grid_rowconfigure(0, weight=1)
        self.body.grid_columnconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {
            "下载": DownloadPage(self.body, self),
            "数据库": DatabasePage(self.body, self),
            "设置": SettingsPage(self.body, self),
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

    def show_page(self, name: str) -> None:
        if name == self._current_page:
            return
        prev = self._current_page
        if prev:
            prev_page = self.pages.get(prev)
            if prev_page is not None and hasattr(prev_page, "on_hide"):
                prev_page.on_hide()
        self._current_page = name
        self._nav.set(name)
        for n, btn in self._nav_btns.items():
            if n == name:
                btn.configure(fg_color=T.SURFACE2, text_color=T.ACCENT)
            else:
                btn.configure(fg_color="transparent", text_color=T.TEXT)
        for n, page in self.pages.items():
            if n == name:
                page.grid(row=0, column=0, sticky="nsew")
            else:
                page.grid_remove()
        self.pages[name].tkraise()
        frame = self.pages[name]
        if hasattr(frame, "on_show"):
            self.after_idle(frame.on_show)

    def mark_database_stale(self) -> None:
        db: DatabasePage = self.pages["数据库"]  # type: ignore[assignment]
        db.mark_stale()

    def refresh_database(self) -> None:
        """下载/更新结束后标记过期；若正在看数据库页则立即重载。"""
        db: DatabasePage = self.pages["数据库"]  # type: ignore[assignment]
        db.mark_stale()
        if self._current_page == "数据库":
            db.refresh_all(force_meta=True, force_reload=True)

    def start_download(
        self,
        *,
        pool: bool = False,
        codes: list[str] | None = None,
        req: KlineRequest | None = None,
        period: str = "1d",
        skip_existing: bool = True,
    ) -> bool:
        """启动后台下载；返回 False 表示已有任务在跑。"""
        if self._worker and self._worker.is_running():
            return False
        dl: DownloadPage = self.pages["下载"]  # type: ignore[assignment]
        code_list = list(dict.fromkeys(codes or []))
        if not pool and not code_list:
            return False
        if not pool:
            self._watch_codes = code_list
        if req is None:
            req = KlineRequest(code=code_list[0] if code_list else "000001", period=period, mode="full")  # type: ignore[arg-type]
        full_history = req.mode == "full"
        if pool:
            label = "全市场全量" if period == "1d" else "全市场1m"
        elif not skip_existing:
            label = f"强制下载 {len(code_list)} 只"
        else:
            label = f"自定义 {len(code_list)} 只"
        self._worker = DownloadWorker(
            pool=pool,
            codes=code_list,
            req=req,
            full_history=full_history,
            skip_existing=skip_existing,
        )
        dl.clear_log()
        dl.append_log(f"{label} · 周期 {period} · 已开始…")
        dl._set_running(True)
        dl.prog_frame.pack(fill="x", pady=(8, 0))
        dl.prog.set(0)
        self._worker.start()
        return True

    def start_force_download(self, codes: list[str], period: str) -> bool:
        code0 = codes[0] if codes else "000001"
        req = KlineRequest(code=code0, period=period, mode="full")  # type: ignore[arg-type]
        return self.start_download(codes=codes, req=req, period=period, skip_existing=False)

    def _poll_worker(self) -> None:
        dl: DownloadPage = self.pages["下载"]  # type: ignore[assignment]
        while self._worker:
            try:
                ev: JobEvent = self._worker.events.get_nowait()
            except Exception:
                break
            if ev.kind == "log" and ev.message:
                dl.append_log(ev.message)
            elif ev.kind == "progress":
                dl.set_progress(ev.done, ev.total, ev.message)
            elif ev.kind == "done":
                dl.on_job_done(ev.result)
                self._worker = None
                self.refresh_database()
        self.after(200, self._poll_worker)

    def _on_close(self) -> None:
        if self._worker and self._worker.is_running():
            self._worker.request_stop()
        self.destroy()


def main() -> None:
    init_from_disk()
    app = DataApp()
    app.mainloop()


if __name__ == "__main__":
    main()
