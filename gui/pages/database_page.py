"""数据库页 — 库存查询。"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING

import tkinter as tk
import customtkinter as ctk

from core.library_stats import library_overview
from gui import theme as T
from gui.widgets import DISPLAY_COLS, setup_inventory_tree
from providers.instrument_info import lookup_names
from config.periods import DATABASE_PERIOD_CHOICES, period_label_to_id
from providers.symbols import normalize_code, parse_codes_from_text
from storage.date_util import format_bar_date
from storage.inventory import build_inventory_table, inventory_summary_fast
from storage.meta_cache import get_meta_index

if TYPE_CHECKING:
    from gui.app import DataApp

STAT_ITEMS = (
    ("ov_count", "已下载"),
    ("ov_end", "最新 K 线"),
    ("已完成", "已完成"),
    ("需更新", "需更新"),
    ("未下载", "未下载"),
    ("失败", "失败"),
)

_STATUS_ORDER = {"已完成": 0, "需更新": 1, "未下载": 2, "失败": 3}


@dataclass
class _InventorySnapshot:
    """内存快照：切换页签/周期时直接恢复，避免重复扫盘。"""

    period: str
    show_all: bool
    meta_index: dict[str, dict]
    default_rows: list[list]
    full_rows: list[list]
    stats: dict[str, str]


class DatabasePage(ctk.CTkFrame):
    def __init__(self, master, app: DataApp):
        super().__init__(master, fg_color=T.BG_DEEP, corner_radius=0)
        self.app = app
        self.period_var = ctk.StringVar(value="日线")
        self.show_all_var = ctk.BooleanVar(value=True)
        self.search_var = ctk.StringVar(value="")
        self._default_rows: list[list] = []
        self._full_rows: list[list] = []
        self._meta_index: dict[str, dict] = {}
        self._name_cache: dict[str, str] | None = None
        self._stale = True
        self._snapshots: dict[tuple[str, bool], _InventorySnapshot] = {}
        self._refreshing = False
        self._load_gen = 0
        self._loaded_period: str | None = None
        self._sort_col: str | None = "股票代码"
        self._sort_reverse = False
        self._last_render_fp: tuple | None = None
        self._search_after_id: str | None = None
        self._visible = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.grid(row=0, column=0, sticky="nsew")
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(4, weight=1)

        root.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(root, text="数据库", font=T.FONT_TITLE, text_color=T.TEXT).grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )

        toolbar = ctk.CTkFrame(root, fg_color="transparent")
        toolbar.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        period_values = list(DATABASE_PERIOD_CHOICES)
        T.seg(toolbar, period_values, self.period_var, command=self._on_period_change).pack(
            side="left"
        )
        T.action_btn(
            toolbar,
            "刷新 F5",
            lambda: self.refresh_all(force_meta=True, force_reload=True),
            width=80,
        ).pack(side="left", padx=(10, 6))
        T.action_check(
            toolbar, "显示全部", self.show_all_var, command=self._on_show_all_change
        ).pack(side="left")

        search_row = T.card(root)
        search_row.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        self.search_entry = ctk.CTkEntry(
            search_row,
            textvariable=self.search_var,
            placeholder_text="搜索代码、名称或 6 位数字",
            height=32,
            fg_color=T.INPUT_BG,
            border_color=T.INPUT_BORDER,
            border_width=0,
        )
        self.search_entry.pack(fill="x", padx=10, pady=8)
        self.search_var.trace_add("write", lambda *_: self._schedule_search())

        self.stats_row = ctk.CTkFrame(root, fg_color="transparent")
        self.stats_row.grid(row=3, column=0, sticky="ew", pady=(0, 6))
        self.stat_labels: dict[str, ctk.CTkLabel] = {}
        for key, title in STAT_ITEMS:
            f = T.card(self.stats_row)
            f.pack(side="left", fill="x", expand=True, padx=(0, 4))
            lb = ctk.CTkLabel(
                f, text="—", font=("Microsoft YaHei UI", 15, "bold"), text_color=T.ACCENT_BRIGHT
            )
            lb.pack(anchor="w", padx=8, pady=(5, 0))
            ctk.CTkLabel(f, text=title, font=T.FONT_UI_SM, text_color=T.TEXT_DIM).pack(
                anchor="w", padx=8, pady=(0, 5)
            )
            self.stat_labels[key] = lb

        inv_card = T.card(root)
        inv_card.grid(row=4, column=0, sticky="nsew")
        inv_card.grid_columnconfigure(0, weight=1)
        inv_card.grid_rowconfigure(0, weight=1)

        tree_frame = ctk.CTkFrame(inv_card, fg_color=T.SURFACE, corner_radius=8, border_width=0)
        tree_frame.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)
        tree_frame.grid_columnconfigure(0, weight=1)
        tree_frame.grid_rowconfigure(0, weight=1)
        self.tree = setup_inventory_tree(tree_frame)
        for col in DISPLAY_COLS:
            self.tree.heading(col, command=lambda c=col: self._on_sort_column(c))
        self._update_sort_headings()
        self._ctx_menu = tk.Menu(self, tearoff=0)
        self._ctx_menu.add_command(label="下载", command=self._download_selected)
        self.tree.bind("<Button-3>", self._on_tree_context)
        self.tree.bind("<Control-Button-1>", self._on_tree_ctrl_click)
        self.tree.bind("<Shift-Button-1>", self._on_tree_shift_click)

        self._status_label = ctk.CTkLabel(
            inv_card, text="", font=T.FONT_UI_SM, text_color=T.TEXT_DIM, anchor="w"
        )
        self._status_label.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        self.bind("<F5>", lambda _e: self.refresh_all(force_meta=True, force_reload=True))

    def _schedule_search(self) -> None:
        if self._search_after_id is not None:
            self.after_cancel(self._search_after_id)
        self._search_after_id = self.after(250, self._debounced_search)

    def _debounced_search(self) -> None:
        self._search_after_id = None
        self._apply_search(force=True)

    def _render_fingerprint(self) -> tuple:
        return (
            self._cache_key(),
            self._sort_col,
            self._sort_reverse,
            self.search_var.get().strip(),
        )

    def _tree_needs_rerender(self) -> bool:
        if not self.tree.get_children():
            return True
        if self._last_render_fp != self._render_fingerprint():
            return True
        try:
            return len(self.tree.get_children()) != len(self._rows_for_display())
        except Exception:
            return True

    def on_hide(self) -> None:
        self._visible = False
        self._load_gen += 1
        if self._search_after_id is not None:
            self.after_cancel(self._search_after_id)
            self._search_after_id = None

    def mark_stale(self) -> None:
        """下载/更新/改路径后调用，下次才重新扫库。"""
        self._stale = True
        self._snapshots.clear()

    def refresh_if_stale(self) -> None:
        if self._stale:
            self.refresh_all(force_meta=True, force_reload=True)

    def _cache_key(self) -> tuple[str, bool]:
        return self._active_period(), bool(self.show_all_var.get())

    def _active_period(self) -> str:
        return period_label_to_id(self.period_var.get())

    def _on_period_change(self, _choice: str) -> None:
        self._try_restore_or_load()

    def _on_show_all_change(self) -> None:
        self._try_restore_or_load()

    def _try_restore_or_load(self) -> None:
        if not self._stale and self._restore_from_cache_if_any():
            return
        self.refresh_all()

    def _cell_sort_key(self, col: str, row: list) -> tuple:
        idx = DISPLAY_COLS.index(col)
        raw = str(row[idx]) if idx < len(row) else ""
        if raw in ("", "—"):
            return (1, "")
        if col in ("数据起始", "数据末根"):
            return (0, format_bar_date(raw))
        if col == "K线根数":
            try:
                return (0, int(float(raw)))
            except ValueError:
                return (1, 0)
        if col == "股票代码":
            return (0, raw.zfill(6))
        if col == "状态":
            return (0, _STATUS_ORDER.get(raw, 9), raw)
        return (0, raw)

    def _sort_rows(self, rows: list[list]) -> list[list]:
        if not self._sort_col or not rows:
            return rows
        col = self._sort_col
        return sorted(
            rows,
            key=lambda r: self._cell_sort_key(col, r),
            reverse=self._sort_reverse,
        )

    def _update_sort_headings(self) -> None:
        for col in DISPLAY_COLS:
            text = col
            if col == self._sort_col:
                text += " ▼" if self._sort_reverse else " ▲"
            self.tree.heading(col, text=text)

    def _on_sort_column(self, col: str) -> None:
        if self._sort_col == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_col = col
            self._sort_reverse = col in ("数据末根", "K线根数", "数据起始")
        self._update_sort_headings()
        self._apply_search(force=True)

    def _on_tree_ctrl_click(self, event) -> str:
        """Ctrl+左键：切换单行选中（不弹出菜单）。"""
        iid = self.tree.identify_row(event.y)
        if not iid:
            return "break"
        sel = list(self.tree.selection())
        if iid in sel:
            sel = [x for x in sel if x != iid]
        else:
            sel.append(iid)
        self.tree.selection_set(sel)
        self.tree.focus(iid)
        return "break"

    def _on_tree_shift_click(self, event) -> str | None:
        """Shift+左键：范围选中。"""
        iid = self.tree.identify_row(event.y)
        if not iid:
            return "break"
        cur = list(self.tree.selection())
        if not cur:
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            return "break"
        children = list(self.tree.get_children())
        if iid not in children:
            return "break"
        anchor = cur[0]
        if anchor not in children:
            anchor = iid
        a, b = children.index(anchor), children.index(iid)
        lo, hi = (a, b) if a <= b else (b, a)
        self.tree.selection_set(children[lo : hi + 1])
        self.tree.focus(iid)
        return "break"

    def _on_tree_context(self, event) -> None:
        iid = self.tree.identify_row(event.y)
        if iid and iid not in self.tree.selection():
            self.tree.selection_set(iid)
        if not self.tree.selection():
            return
        try:
            self._ctx_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._ctx_menu.grab_release()

    def _selected_codes(self) -> list[str]:
        codes: list[str] = []
        for iid in self.tree.selection():
            vals = self.tree.item(iid, "values")
            if vals:
                codes.append(normalize_code(str(vals[0])))
        return list(dict.fromkeys(codes))

    def _download_selected(self) -> None:
        codes = self._selected_codes()
        if not codes:
            return
        period = self._active_period()
        dl = self.app.pages["下载"]  # type: ignore[attr-defined]
        if self.app.start_force_download(codes, period):
            self.app._watch_codes = codes
            self.app.show_page("下载")
            dl.append_log(f"已从数据库下载 {len(codes)} 只（忽略本地已有）")
        else:
            self.app.show_page("下载")
            dl.append_log("已有下载任务在运行，请先停止")

    def _ensure_name_cache(self) -> dict[str, str]:
        if self._name_cache is None:
            self._name_cache = lookup_names(list(self._meta_index.keys()))
        return self._name_cache

    def _matches_query(self, code: str, name: str, q: str) -> bool:
        if not q:
            return True
        q = q.strip().lower()
        code_l = code.lower()
        name_l = (name or "").lower()
        if q in code_l or (name_l and q in name_l):
            return True
        for c in parse_codes_from_text(q):
            if c == normalize_code(code) or c in code_l:
                return True
        return False

    def _codes_for_search(self, q: str) -> list[str]:
        q = q.strip()
        if not q or not self._meta_index:
            return []
        names = self._ensure_name_cache()
        hits: list[str] = []
        for code in self._meta_index:
            if self._matches_query(code, names.get(code, ""), q):
                hits.append(code)
        return hits

    def _rows_for_codes(self, codes: list[str]) -> list[list]:
        if not codes:
            return []
        df = build_inventory_table(
            codes,
            period=self._active_period(),
            failed=self.app._failed,
            meta_index=self._meta_index,
        )
        if df.empty:
            return []
        show = df[DISPLAY_COLS] if all(c in df.columns for c in DISPLAY_COLS) else df
        return [list(row[c] for c in DISPLAY_COLS) for _, row in show.iterrows()]

    def _rows_for_display(self) -> list[list]:
        q = self.search_var.get().strip()
        if self.show_all_var.get():
            rows = self._full_rows
            if q:
                rows = [r for r in rows if self._matches_query(str(r[0]), str(r[1]), q)]
        elif q:
            rows = self._rows_for_codes(self._codes_for_search(q))
        else:
            rows = self._default_rows
        return self._sort_rows(rows)

    def _apply_search(self, *, force: bool = False) -> None:
        if not force and not self._tree_needs_rerender():
            n = len(self.tree.get_children())
            self._status_label.configure(text=f"共 {n} 行")
            return
        rows = self._rows_for_display()
        gen = self._load_gen
        self.tree.delete(*self.tree.get_children())
        if not rows:
            self._last_render_fp = self._render_fingerprint()
            self._status_label.configure(text="")
            return
        if len(rows) > 400:
            self._status_label.configure(text=f"渲染 {len(rows)} 行…")
        self._insert_rows_batched(gen, rows, 0)

    def _insert_rows_batched(self, gen: int, rows: list[list], start: int) -> None:
        if gen != self._load_gen or not self._visible:
            return
        batch = 400
        end = min(start + batch, len(rows))
        for i in range(start, end):
            self.tree.insert("", "end", values=rows[i])
        if end < len(rows):
            self.after(1, lambda: self._insert_rows_batched(gen, rows, end))
        else:
            self._last_render_fp = self._render_fingerprint()
            self._status_label.configure(text=f"共 {len(rows)} 行")

    def _collect_stats(self, period: str) -> dict[str, str]:
        ov = library_overview(period=period)
        stats = inventory_summary_fast(period=period)
        out = {"ov_count": str(ov["count"]), "ov_end": ov["end"]}
        for k in ("已完成", "需更新", "未下载", "失败"):
            out[k] = str(stats.get(k, 0))
        return out

    def _apply_stats(self, stats: dict[str, str]) -> None:
        for k, v in stats.items():
            if k in self.stat_labels:
                self.stat_labels[k].configure(text=v)

    def _update_stats(self) -> None:
        self._apply_stats(self._collect_stats(self._active_period()))

    def _save_snapshot(
        self,
        period: str,
        show_all: bool,
        meta: dict,
        default_rows: list[list],
        full_rows: list[list],
        stats: dict[str, str],
    ) -> None:
        self._snapshots[(period, show_all)] = _InventorySnapshot(
            period=period,
            show_all=show_all,
            meta_index=meta,
            default_rows=default_rows,
            full_rows=full_rows,
            stats=stats,
        )
        self._stale = False

    def _restore_from_cache_if_any(self) -> bool:
        key = self._cache_key()
        snap = self._snapshots.get(key)
        if snap is None:
            return False
        self._restore_snapshot(snap)
        return True

    def _restore_snapshot(self, snap: _InventorySnapshot) -> None:
        self._meta_index = snap.meta_index
        self._default_rows = snap.default_rows
        self._full_rows = snap.full_rows
        self._loaded_period = snap.period
        self._name_cache = None
        self._apply_stats(snap.stats)
        if self._tree_needs_rerender():
            self._load_gen += 1
            self._apply_search(force=True)
        else:
            n = len(self.tree.get_children())
            self._status_label.configure(text=f"共 {n} 行")

    def _build_inventory_payload(
        self, period: str, force_meta: bool
    ) -> tuple[dict, list[list], list[list], list[str]]:
        meta = get_meta_index(period, force=force_meta)
        watch = list(dict.fromkeys(self.app._watch_codes))
        default_rows = self._rows_for_codes_with_meta(watch, meta, period)
        if self.show_all_var.get():
            codes_all = sorted(meta.keys())
            full_rows = self._rows_for_codes_with_meta(codes_all, meta, period)
        else:
            codes_all = []
            full_rows = []
        return meta, default_rows, full_rows, codes_all

    def _rows_for_codes_with_meta(
        self, codes: list[str], meta: dict[str, dict], period: str
    ) -> list[list]:
        if not codes:
            return []
        df = build_inventory_table(
            codes,
            period=period,
            failed=self.app._failed,
            meta_index=meta,
        )
        if df.empty:
            return []
        show = df[DISPLAY_COLS] if all(c in df.columns for c in DISPLAY_COLS) else df
        return [list(row[c] for c in DISPLAY_COLS) for _, row in show.iterrows()]

    def _apply_inventory_result(
        self,
        gen: int,
        period: str,
        show_all: bool,
        meta: dict,
        default_rows: list[list],
        full_rows: list[list],
        codes_all: list[str],
        stats: dict[str, str],
    ) -> None:
        if gen != self._load_gen:
            return
        self._meta_index = meta
        self._loaded_period = period
        self._name_cache = None
        self._default_rows = default_rows
        self._full_rows = full_rows
        self._save_snapshot(period, show_all, meta, default_rows, full_rows, stats)
        self._apply_stats(stats)
        self._apply_search()
        self._backfill_missing_names(codes_all)
        self._refreshing = False

    def _backfill_missing_names(self, codes: list[str]) -> None:
        if not codes:
            return
        cached = lookup_names(codes)
        missing = [c for c in codes if not cached.get(c)]
        if not missing:
            return
        missing = missing[:80]
        from providers.instrument_info import ensure_names_async

        def _done() -> None:
            self._name_cache = None
            if self._visible:
                self.after(0, lambda: self._apply_search(force=True))

        ensure_names_async(missing, on_done=_done)

    def refresh_all(self, *, force_meta: bool = False, force_reload: bool = False) -> None:
        if self._refreshing:
            return
        if not force_reload and not force_meta and not self._stale:
            if self._restore_from_cache_if_any():
                return
        if force_reload or force_meta:
            self._snapshots.pop(self._cache_key(), None)
        period = self._active_period()
        show_all = bool(self.show_all_var.get())
        force_scan = force_meta or force_reload or self._stale
        self._refreshing = True
        self._load_gen += 1
        gen = self._load_gen
        self._status_label.configure(text="加载库存…")
        self.tree.delete(*self.tree.get_children())

        def work() -> None:
            try:
                meta, default_rows, full_rows, codes_all = self._build_inventory_payload(
                    period, force_scan
                )
                stats = self._collect_stats(period)
                self.after(
                    0,
                    lambda: self._apply_inventory_result(
                        gen,
                        period,
                        show_all,
                        meta,
                        default_rows,
                        full_rows,
                        codes_all if show_all else [],
                        stats,
                    ),
                )
            except Exception as e:
                self.after(
                    0,
                    lambda: self._on_refresh_error(gen, str(e)),
                )

        threading.Thread(target=work, daemon=True).start()

    def _on_refresh_error(self, gen: int, msg: str) -> None:
        if gen != self._load_gen:
            return
        self._refreshing = False
        self._status_label.configure(text=f"加载失败: {msg[:60]}")

    def on_show(self) -> None:
        self._visible = True
        if not self._stale and self._restore_from_cache_if_any():
            return
        if not self._refreshing:
            self.after_idle(
                lambda: self.refresh_all(
                    force_meta=self._stale,
                    force_reload=self._stale,
                )
            )
