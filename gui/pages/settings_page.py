"""设置页 — 数据源表格、连通性、数据目录。"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

import customtkinter as ctk
from tkinter import filedialog

from config.settings import (
    ADJUST,
    BATCH_SIZE,
    BATCH_SLEEP_SEC,
    MINUTE_SUBMIT_INTERVAL,
    MINUTE_WORKERS,
    MOOTDX_MIN_INTERVAL,
    TDXDIR,
    TICKFLOW_FREE_BASE,
)
from config.user_prefs import (
    DEFAULT_DAILY_ORDER,
    DEFAULT_MINUTE_ORDER,
    apply_data_dir,
    get_data_dir,
    load_prefs,
    save_prefs,
)
from gui import theme as T
from gui.widgets import setup_sources_tree
from providers.sources_catalog import (
    CATALOG_BY_ID,
    SOURCE_CATALOG,
    SOURCE_CATALOG_INTEGRATED,
    SOURCE_CATALOG_REFERENCE,
    SourceSpec,
)
from providers.tdx_vipdoc import vipdoc_summary
from storage.display_zh import ADJUST_ZH
from storage.meta_cache import invalidate_meta_cache

if TYPE_CHECKING:
    from gui.app import DataApp

_MINUTE_IDS = frozenset({"tdx_vipdoc", "mootdx", "a_stock"})


class SettingsPage(ctk.CTkFrame):
    def __init__(self, master, app: DataApp):
        super().__init__(master, fg_color=T.BG_DEEP, corner_radius=0)
        self.app = app
        self._prefs = load_prefs()
        self._enabled: dict[str, bool] = {}
        self._checking = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="设置", font=T.FONT_TITLE, text_color=T.TEXT).grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )

        self._scroll = ctk.CTkScrollableFrame(self, fg_color=T.BG_DEEP)
        self._scroll.grid(row=1, column=0, sticky="nsew")
        self._scroll.grid_columnconfigure(0, weight=1)

        path_card = T.card(self._scroll)
        path_card.pack(fill="x", pady=(0, 8))
        T.section_title(path_card, "数据库保存路径").pack(anchor="w", padx=14, pady=(12, 6))
        prow = ctk.CTkFrame(path_card, fg_color="transparent")
        prow.pack(fill="x", padx=14, pady=(0, 4))
        self.path_var = ctk.StringVar(value=self._prefs.get("data_dir", ""))
        ctk.CTkEntry(
            prow,
            textvariable=self.path_var,
            height=28,
            font=T.FONT_UI_XS,
            fg_color=T.INPUT_BG,
            border_color=T.INPUT_BORDER,
            border_width=0,
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            prow, text="浏览…", width=64, height=28, font=T.FONT_UI_XS, command=self._browse_dir
        ).pack(side="left", padx=(0, 4))
        ctk.CTkButton(
            prow,
            text="保存路径",
            width=80,
            height=28,
            font=T.FONT_UI_XS,
            command=self._save_path,
        ).pack(side="left")
        ctk.CTkLabel(
            path_card,
            text="仅 K 线数据存于此路径（如 1d/1m/5m）；meta、日志、配置保留在项目 data 目录。",
            font=T.FONT_UI_XS,
            text_color=T.TEXT_DIM,
            anchor="w",
        ).pack(anchor="w", padx=14, pady=(0, 10))

        src_card = T.card(self._scroll)
        src_card.pack(fill="x", pady=(0, 8))
        head = ctk.CTkFrame(src_card, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(12, 4))
        T.section_title(head, "数据源").pack(side="left")
        ctk.CTkLabel(
            head,
            text=f"已接入 {len(SOURCE_CATALOG_INTEGRATED)} · 技能库 {len(SOURCE_CATALOG_REFERENCE)}",
            font=T.FONT_UI_XS,
            text_color=T.TEXT_DIM,
        ).pack(side="left", padx=(10, 0))
        ctk.CTkButton(
            head,
            text="全部检测",
            width=76,
            height=24,
            font=T.FONT_UI_XS,
            command=self._check_all,
        ).pack(side="right", padx=(4, 0))
        ctk.CTkButton(
            head,
            text="保存源设置",
            width=84,
            height=24,
            font=T.FONT_UI_XS,
            command=self._save_sources,
        ).pack(side="right")

        table_wrap = ctk.CTkFrame(src_card, fg_color=T.SURFACE, corner_radius=8, height=320)
        table_wrap.pack(fill="x", padx=12, pady=(0, 4))
        table_wrap.pack_propagate(False)
        table_wrap.grid_columnconfigure(0, weight=1)
        table_wrap.grid_rowconfigure(0, weight=1)
        self.tree = setup_sources_tree(table_wrap, height=13)
        self.tree.bind("<Button-1>", self._on_tree_click)

        hint = ctk.CTkLabel(
            src_card,
            text=(
                "「已接入」可勾选参与 K 线下载；「技能库」来自 a-stock-data，未写入下载链，可点「检测」。"
            ),
            font=T.FONT_UI_XS,
            text_color=T.TEXT_DIM,
            anchor="w",
            justify="left",
            wraplength=880,
        )
        hint.pack(anchor="w", padx=14, pady=(2, 10))

        cfg_card = T.card(self._scroll)
        cfg_card.pack(fill="x", pady=(0, 16))
        T.section_title(cfg_card, "其他").pack(anchor="w", padx=14, pady=(12, 6))
        vd = vipdoc_summary()
        vipdoc_state = "已就绪" if vd["ready"] else ("已配置" if vd["configured"] else "未配置")
        for label, val in [
            ("复权", ADJUST_ZH.get(ADJUST, ADJUST)),
            ("当前数据目录", str(get_data_dir())),
            ("通达信", f"{TDXDIR}（{vipdoc_state}）"),
            ("TickFlow", TICKFLOW_FREE_BASE),
            ("日K批量", f"{BATCH_SIZE} 只 / 批间 {BATCH_SLEEP_SEC}s"),
            ("1m并发", f"{MINUTE_WORKERS} 路 · 提交 {MINUTE_SUBMIT_INTERVAL}s"),
            ("mootdx间隔", f"{MOOTDX_MIN_INTERVAL}s"),
        ]:
            row = ctk.CTkFrame(cfg_card, fg_color="transparent")
            row.pack(fill="x", padx=14, pady=1)
            ctk.CTkLabel(
                row,
                text=label,
                font=T.FONT_UI_XS,
                text_color=T.TEXT_DIM,
                width=96,
                anchor="w",
            ).pack(side="left")
            ctk.CTkLabel(
                row, text=val, font=T.FONT_MONO_SM, text_color=T.TEXT, anchor="w"
            ).pack(side="left", fill="x", expand=True)
        ctk.CTkFrame(cfg_card, height=8, fg_color="transparent").pack()

        self._reload_table()

    def _reload_table(self) -> None:
        disabled = set(self._prefs.get("disabled_sources") or [])
        self.tree.delete(*self.tree.get_children())
        self._enabled.clear()

        def _insert_section(title: str) -> None:
            self.tree.insert(
                "",
                "end",
                iid=f"__sep_{title}",
                values=("", f"— {title} —", "", "", "", "", "", "", "", ""),
                tags=("sep",),
            )

        _insert_section("K 线下载（本程序已接入）")
        for spec in SOURCE_CATALOG_INTEGRATED:
            self._insert_spec_row(spec, disabled)

        _insert_section("扩展数据（a-stock-data 技能库 · 未接入下载）")
        for spec in SOURCE_CATALOG_REFERENCE:
            self._insert_spec_row(spec, disabled)

    def _insert_spec_row(self, spec: SourceSpec, disabled: set[str]) -> None:
        if spec.integrated:
            on = spec.id not in disabled
            self._enabled[spec.id] = on
            on_txt = "☑" if on else "☐"
            wired = "已接入"
            tags = ()
        else:
            on_txt = "—"
            wired = "技能库"
            tags = ("ref",)
        self.tree.insert(
            "",
            "end",
            iid=spec.id,
            values=(
                on_txt,
                spec.name,
                spec.periods,
                spec.time_range,
                spec.limit,
                spec.pricing,
                wired,
                spec.role,
                "—",
                "检测",
            ),
            tags=tags,
        )

    def _on_tree_click(self, event) -> None:
        col = self.tree.identify_column(event.x)
        iid = self.tree.identify_row(event.y)
        if not iid or iid.startswith("__sep_"):
            return
        spec = CATALOG_BY_ID.get(iid)
        if spec is None:
            return
        if col == "#1" and spec.integrated:
            self._enabled[spec.id] = not self._enabled.get(spec.id, True)
            self.tree.set(iid, "on", "☑" if self._enabled[spec.id] else "☐")
            return
        if col == "#10":
            self._check_one(spec, iid)

    def _browse_dir(self) -> None:
        d = filedialog.askdirectory(title="选择数据库保存目录")
        if d:
            self.path_var.set(d)

    def _save_path(self) -> None:
        p = self.path_var.get().strip()
        if not p:
            return
        apply_data_dir(p)
        self._prefs["data_dir"] = str(Path(p).resolve())
        save_prefs(self._prefs)
        invalidate_meta_cache()
        self.app.mark_database_stale()

    def _collect_disabled(self) -> list[str]:
        disabled: list[str] = []
        for spec in SOURCE_CATALOG_INTEGRATED:
            if not self._enabled.get(spec.id, True):
                disabled.append(spec.id)
        return disabled

    def _save_sources(self) -> None:
        disabled = self._collect_disabled()
        daily = [s for s in DEFAULT_DAILY_ORDER if s not in disabled]
        minute = [s for s in DEFAULT_MINUTE_ORDER if s not in disabled]
        self._prefs["disabled_sources"] = disabled
        self._prefs["daily_chain"] = daily or list(DEFAULT_DAILY_ORDER)
        self._prefs["minute_chain"] = minute or list(DEFAULT_MINUTE_ORDER)
        save_prefs(self._prefs)
        self.app.mark_database_stale()

    def _set_status(self, iid: str, text: str, ok: bool | None) -> None:
        try:
            self.tree.set(iid, "status", text[:10])
        except Exception:
            pass

    def _check_one(self, spec: SourceSpec, iid: str, *, period: str = "1d") -> None:
        self._set_status(iid, "…", None)

        def work() -> None:
            period_use = "1m" if spec.id in _MINUTE_IDS and spec.id != "tencent" else period
            ok, msg = spec.check(period_use)
            self.after(0, lambda: self._set_status(iid, msg, ok))

        threading.Thread(target=work, daemon=True).start()

    def _check_all(self) -> None:
        if self._checking:
            return
        self._checking = True
        for iid in self.tree.get_children():
            if iid.startswith("__sep_"):
                continue
            self._set_status(iid, "…", None)

        def work() -> None:
            for spec in SOURCE_CATALOG:
                ok, msg = spec.check("1m" if spec.id in ("mootdx", "tdx_vipdoc") else "1d")
                self.after(0, lambda s=spec.id, m=msg: self._set_status(s, m, ok))
            self.after(0, lambda: setattr(self, "_checking", False))

        threading.Thread(target=work, daemon=True).start()

    def on_show(self) -> None:
        self._prefs = load_prefs()
        self.path_var.set(str(get_data_dir()))
        disabled = set(self._prefs.get("disabled_sources") or [])
        for iid in self.tree.get_children():
            if iid.startswith("__sep_"):
                continue
            spec = CATALOG_BY_ID.get(iid)
            if spec is None or not spec.integrated:
                continue
            on = spec.id not in disabled
            self._enabled[spec.id] = on
            self.tree.set(iid, "on", "☑" if on else "☐")
