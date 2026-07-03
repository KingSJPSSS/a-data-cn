"""K 线数据库查看面板。"""
from __future__ import annotations

import threading
from collections import Counter

import customtkinter as ctk

from config.periods import period_label_to_id
from gui import theme as T
from gui.widgets import setup_inventory_tree
from storage.display_zh import SOURCE_ZH
from pipeline.pool import load_pool, refresh_pool_cache
from storage.inventory import build_inventory_display_rows, collect_db_stats, status_row_tag
from storage.meta_cache import get_meta_index, invalidate_meta_cache


class DatabasePanel(ctk.CTkFrame):
    """库存概览 + 明细表。"""

    def __init__(self, master, *, toolbar: ctk.CTkFrame | None = None, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.period_var = ctk.StringVar(value="日线")
        self.search_var = ctk.StringVar(value="")
        self.only_alert_var = ctk.BooleanVar(value=False)
        self._rows: list[list] = []
        self._loading = False
        self._stale = True
        self._cache: dict[str, dict] = {}
        self._load_gen = 0
        self._render_gen = 0
        self._render_after_id: str | None = None
        self._pending_rows: list[list] | None = None
        self._summary_vars: dict[str, ctk.StringVar] = {}
        self._build(toolbar)
        self.search_var.trace_add("write", lambda *_: self._apply_filter())
        self.after(80, self.refresh)

    def attach_toolbar(self, parent: ctk.CTkFrame) -> None:
        """把 K线数据库 / 周期切换 / 刷新 / 筛选 放进同一行工具栏。"""
        ctk.CTkCheckBox(
            parent,
            text="只看停牌/退市/需修复",
            variable=self.only_alert_var,
            command=self._apply_filter,
            font=T.FONT_UI_SM,
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(parent, text="刷新", width=64, command=lambda: self.refresh(force=True)).pack(
            side="right", padx=(8, 0)
        )
        self._period_seg = ctk.CTkSegmentedButton(
            parent,
            values=("日线", "1m"),
            variable=self.period_var,
            command=self._on_period,
            font=T.FONT_UI,
            width=168,
            height=34,
        )
        self._period_seg.pack(side="right", padx=(8, 0))
        ctk.CTkLabel(parent, text="K线数据库", font=T.FONT_SECTION, text_color=T.TEXT).pack(
            side="right", padx=(16, 8)
        )

    def _build(self, toolbar: ctk.CTkFrame | None) -> None:
        if toolbar is not None:
            self.attach_toolbar(toolbar)

        self.summary_row = ctk.CTkFrame(self, fg_color="transparent")
        self.summary_row.pack(fill="x", pady=(0, 8))
        self.summary_labels: dict[str, ctk.CTkLabel] = {}
        cards: list[tuple[str, str]] = (
            ("count", "已入库/股票池"),
            ("last", "最后日期"),
            ("source", "数据来源"),
            ("special", "停牌/退市"),
        )
        for col, (key, title) in enumerate(cards):
            self.summary_row.grid_columnconfigure(col, weight=1, uniform="summary")
            card = T.card(self.summary_row)
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 0, 6))
            card.grid_columnconfigure(0, weight=1)
            var = ctk.StringVar(value="—")
            self._summary_vars[key] = var
            val = ctk.CTkLabel(
                card,
                textvariable=var,
                font=("Microsoft YaHei UI", 14, "bold"),
                text_color=T.ACCENT_BRIGHT,
                anchor="w",
                width=200,
                height=28,
                fg_color="transparent",
            )
            val.grid(row=0, column=0, sticky="ew", padx=10, pady=(6, 0))
            ctk.CTkLabel(card, text=title, font=T.FONT_UI_SM, text_color=T.TEXT_DIM, anchor="w").grid(
                row=1, column=0, sticky="ew", padx=10, pady=(0, 6)
            )
            self.summary_labels[key] = val

        search_card = T.card(self)
        search_card.pack(fill="x", pady=(0, 8))
        self.search_entry = ctk.CTkEntry(
            search_card,
            textvariable=self.search_var,
            placeholder_text="搜索代码",
            height=32,
            fg_color=T.INPUT_BG,
            border_width=0,
        )
        self.search_entry.pack(fill="x", padx=10, pady=8)

        table_card = T.card(self)
        table_card.pack(fill="both", expand=True)
        tree_frame = ctk.CTkFrame(table_card, fg_color=T.SURFACE, corner_radius=8)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=10)
        self.tree = setup_inventory_tree(tree_frame)

    def _on_period(self, _value: str) -> None:
        self._render_gen += 1
        self._cancel_tree_render()
        self._set_summary_loading()
        period = period_label_to_id(self.period_var.get())
        if not self._stale and period in self._cache:
            self._apply_payload(self._cache[period], render_async=True)
            return
        self.refresh(force=False)

    def _set_summary_loading(self) -> None:
        for key, var in self._summary_vars.items():
            var.set("…")

    def _cancel_tree_render(self) -> None:
        if self._render_after_id:
            self.after_cancel(self._render_after_id)
            self._render_after_id = None
        self._pending_rows = None
        self.tree.delete(*self.tree.get_children())

    @staticmethod
    def _fmt_summary_last(text: str) -> str:
        s = str(text or "—").strip()
        if s == "—":
            return s
        if " " in s:
            date_part, time_part = s.split(" ", 1)
            return f"{date_part} {time_part[:5]}"
        return s[:10]

    @staticmethod
    def _fmt_summary_source(text: str) -> str:
        s = str(text or "—").strip()
        if s in ("通达信本地", "通达信在线", "通达信派生", "通达信", "mootdx"):
            return "通达信"
        if "TickFlow" in s:
            return "TickFlow"
        if "腾讯" in s:
            return "腾讯"
        return s if len(s) <= 8 else f"{s[:7]}…"

    def _update_summary(self, stats: dict, source_zh: str) -> None:
        self._summary_vars["count"].set(str(stats.get("ov_count", "—")))
        self._summary_vars["last"].set(self._fmt_summary_last(str(stats.get("ov_end", "—"))))
        self._summary_vars["source"].set(self._fmt_summary_source(source_zh))
        self._summary_vars["special"].set(str(stats.get("停牌退市", "0")))

    def mark_stale(self) -> None:
        self._load_gen += 1
        self._stale = True
        self._cache.clear()
        invalidate_meta_cache()

    def refresh(self, *, force: bool = False) -> None:
        period = period_label_to_id(self.period_var.get())
        if not force and not self._stale and period in self._cache:
            self._apply_payload(self._cache[period], render_async=True)
            return
        if self._loading:
            return
        self._loading = True
        gen = self._load_gen

        def work() -> None:
            try:
                refresh_pool_cache()
                pool = load_pool()
                idx = get_meta_index(period, force=force)
                idx_1d = idx if period == "1d" else get_meta_index("1d", force=force)
                stats = collect_db_stats(idx, period=period, pool=pool, idx_1d=idx_1d)
                src_counter = Counter(str(r.get("source") or "") for r in idx.values())
                top_src = src_counter.most_common(1)[0][0] if src_counter else ""
                source_zh = SOURCE_ZH.get(top_src, top_src or "—")
                rows = build_inventory_display_rows(
                    pool, period=period, meta_index=idx, idx_1d=idx_1d
                )
                payload = {
                    "period": period,
                    "stats": stats,
                    "source_zh": source_zh,
                    "rows": rows,
                }
            except Exception as e:
                payload = {"period": period, "error": str(e)}
            self.after(0, lambda: self._finish_load(gen, payload))

        threading.Thread(target=work, daemon=True).start()
        if force:
            self._preload_other_period(period)

    def _preload_other_period(self, current: str) -> None:
        other = "1m" if current == "1d" else "1d"
        if other in self._cache and not self._stale:
            return

        def work() -> None:
            try:
                pool = load_pool()
                idx = get_meta_index(other, force=False)
                idx_1d = idx if other == "1d" else get_meta_index("1d", force=False)
                stats = collect_db_stats(idx, period=other, pool=pool, idx_1d=idx_1d)
                src_counter = Counter(str(r.get("source") or "") for r in idx.values())
                top_src = src_counter.most_common(1)[0][0] if src_counter else ""
                source_zh = SOURCE_ZH.get(top_src, top_src or "—")
                rows = build_inventory_display_rows(
                    pool, period=other, meta_index=idx, idx_1d=idx_1d
                )
                payload = {
                    "period": other,
                    "stats": stats,
                    "source_zh": source_zh,
                    "rows": rows,
                }
                self.after(0, lambda: self._store_cache(payload))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _finish_load(self, gen: int, payload: dict) -> None:
        if gen != self._load_gen:
            return
        self._loading = False
        if not payload.get("error"):
            self._store_cache(payload)
            self._stale = False
        period = payload.get("period") or period_label_to_id(self.period_var.get())
        if period == period_label_to_id(self.period_var.get()):
            self._apply_payload(payload, render_async=False)
        self._preload_other_period(period)

    def _store_cache(self, payload: dict) -> None:
        period = payload.get("period")
        if period and not payload.get("error"):
            self._cache[str(period)] = payload

    def _apply_payload(self, payload: dict, *, render_async: bool) -> None:
        if payload.get("error"):
            for var in self._summary_vars.values():
                var.set("—")
            self._rows = []
            self._cancel_tree_render()
            return
        stats = payload["stats"]
        self._update_summary(stats, str(payload.get("source_zh", "—")))
        self._rows = payload.get("rows") or []
        self._apply_filter(render_async=render_async)

    def _apply_filter(self, *, render_async: bool = False) -> None:
        q = self.search_var.get().strip()
        rows = self._rows
        if self.only_alert_var.get():
            rows = [
                r
                for r in rows
                if str(r[6])
                in ("停牌", "已退市", "已变更代码", "需修复", "需更新", "失败")
            ]
        if q:
            q = q.upper()
            rows = [r for r in rows if q in str(r[0]).upper() or q in str(r[1]).upper()]
        self._render_tree(rows, async_batch=render_async)

    def _render_tree(self, rows: list[list], *, async_batch: bool = False) -> None:
        gen = self._render_gen
        self._cancel_tree_render()
        if not rows:
            return
        if not async_batch or len(rows) <= 400:
            for row in rows:
                if gen != self._render_gen:
                    return
                tag = status_row_tag(str(row[6]))
                self.tree.insert("", "end", values=row, tags=(tag,))
            return
        self._pending_rows = rows
        self._render_batch(0, gen)

    def _render_batch(self, start: int, gen: int) -> None:
        if gen != self._render_gen:
            return
        rows = getattr(self, "_pending_rows", None) or []
        chunk = 250
        end = min(start + chunk, len(rows))
        for row in rows[start:end]:
            tag = status_row_tag(str(row[6]))
            self.tree.insert("", "end", values=row, tags=(tag,))
        if end < len(rows):
            self._render_after_id = self.after(1, lambda: self._render_batch(end, gen))
        else:
            self._pending_rows = None
            self._render_after_id = None
