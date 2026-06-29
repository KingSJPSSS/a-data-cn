"""可复用 GUI 组件。"""
from __future__ import annotations

import customtkinter as ctk
from tkinter import ttk

from gui import theme as T

DISPLAY_COLS = ["股票代码", "名称", "数据起始", "数据末根", "K线根数", "数据源", "状态"]

_TREE_STYLE = "Inv.Treeview"
_SOURCES_TREE_STYLE = "Src.Treeview"
_style_ready = False
_sources_style_ready = False


def _ensure_tree_style() -> None:
    global _style_ready
    if _style_ready:
        return
    _style_ready = True
    style = ttk.Style()
    style.theme_use("clam")
    style.configure(
        _TREE_STYLE,
        background=T.SURFACE,
        foreground=T.TEXT,
        fieldbackground=T.SURFACE,
        borderwidth=0,
        relief="flat",
        rowheight=28,
        font=T.FONT_UI_SM,
    )
    style.configure(
        f"{_TREE_STYLE}.Heading",
        background=T.SURFACE,
        foreground=T.ACCENT,
        borderwidth=0,
        relief="flat",
        font=T.FONT_SECTION,
    )
    style.layout(_TREE_STYLE, [("Treeview.treearea", {"sticky": "nswe"})])
    style.map(
        _TREE_STYLE,
        background=[("selected", T.SURFACE2)],
        foreground=[("selected", T.ACCENT_BRIGHT)],
    )


def _ensure_sources_tree_style() -> None:
    global _sources_style_ready
    if _sources_style_ready:
        return
    _sources_style_ready = True
    _ensure_tree_style()
    style = ttk.Style()
    style.configure(
        _SOURCES_TREE_STYLE,
        background=T.SURFACE,
        foreground=T.TEXT,
        fieldbackground=T.SURFACE,
        borderwidth=0,
        relief="flat",
        rowheight=22,
        font=T.FONT_TABLE,
    )
    style.configure(
        f"{_SOURCES_TREE_STYLE}.Heading",
        background=T.SURFACE,
        foreground=T.ACCENT,
        borderwidth=0,
        relief="flat",
        font=T.FONT_TABLE_HEAD,
    )
    style.layout(_SOURCES_TREE_STYLE, [("Treeview.treearea", {"sticky": "nswe"})])
    style.map(
        _SOURCES_TREE_STYLE,
        background=[("selected", T.SURFACE2)],
        foreground=[("selected", T.ACCENT_BRIGHT)],
    )


def _bind_mousewheel(tree: ttk.Treeview, *widgets) -> None:
    def _scroll(event) -> None:
        if event.delta:
            tree.yview_scroll(int(-event.delta / 120), "units")
        elif event.num == 4:
            tree.yview_scroll(-8, "units")
        elif event.num == 5:
            tree.yview_scroll(8, "units")

    def _bind(_event=None) -> None:
        for w in widgets:
            w.bind_all("<MouseWheel>", _scroll, add="+")
            w.bind_all("<Button-4>", _scroll, add="+")
            w.bind_all("<Button-5>", _scroll, add="+")

    def _unbind(_event=None) -> None:
        for w in widgets:
            w.unbind_all("<MouseWheel>")
            w.unbind_all("<Button-4>")
            w.unbind_all("<Button-5>")

    for w in widgets:
        w.bind("<Enter>", _bind)
        w.bind("<Leave>", _unbind)


def setup_inventory_tree(parent) -> ttk.Treeview:
    """表格 + 右侧一体式滚动条。"""
    _ensure_tree_style()
    parent.grid_columnconfigure(0, weight=1)
    parent.grid_rowconfigure(0, weight=1)

    tree = ttk.Treeview(
        parent,
        columns=DISPLAY_COLS,
        show="headings",
        style=_TREE_STYLE,
        selectmode="extended",
    )
    tree.grid(row=0, column=0, sticky="nsew", padx=(10, 2), pady=10)

    scrollbar = ctk.CTkScrollbar(
        parent,
        orientation="vertical",
        command=tree.yview,
        width=16,
        fg_color=T.SURFACE,
        button_color=T.SURFACE2,
        button_hover_color=T.ACCENT,
        border_spacing=2,
        corner_radius=8,
    )
    scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 8), pady=10)
    tree.configure(yscrollcommand=scrollbar.set)

    for col in DISPLAY_COLS:
        tree.heading(col, text=col)
        w = 120 if col in ("名称", "数据起始", "数据末根") else 88
        tree.column(col, width=w, anchor="center" if col != "名称" else "w")

    _bind_mousewheel(tree, parent, scrollbar)
    return tree


SOURCE_TABLE_COLS = [
    ("on", "启用", 36, "center"),
    ("name", "数据源", 152, "w"),
    ("periods", "周期", 64, "center"),
    ("range", "时间范围", 176, "w"),
    ("limit", "限制", 96, "w"),
    ("price", "费用", 44, "center"),
    ("wired", "接入", 48, "center"),
    ("role", "角色", 92, "w"),
    ("status", "连通性", 64, "center"),
    ("act", "操作", 44, "center"),
]


def setup_sources_tree(parent, *, height: int = 14) -> ttk.Treeview:
    """设置页数据源表格（列对齐、紧凑字号）。"""
    _ensure_sources_tree_style()
    parent.grid_columnconfigure(0, weight=1)
    parent.grid_rowconfigure(0, weight=1)
    col_ids = [c[0] for c in SOURCE_TABLE_COLS]
    tree = ttk.Treeview(
        parent,
        columns=col_ids,
        show="headings",
        style=_SOURCES_TREE_STYLE,
        selectmode="browse",
        height=height,
    )
    tree.grid(row=0, column=0, sticky="nsew", padx=(8, 2), pady=8)
    scrollbar = ctk.CTkScrollbar(
        parent,
        orientation="vertical",
        command=tree.yview,
        width=16,
        fg_color=T.SURFACE,
        button_color=T.SURFACE2,
        button_hover_color=T.ACCENT,
        border_spacing=2,
        corner_radius=8,
    )
    scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 8), pady=8)
    tree.configure(yscrollcommand=scrollbar.set)
    for cid, title, width, anchor in SOURCE_TABLE_COLS:
        tree.heading(cid, text=title)
        tree.column(cid, width=width, minwidth=width, anchor=anchor, stretch=False)
    tree.column("name", stretch=True)
    tree.column("range", stretch=True)
    tree.tag_configure("ref", foreground=T.TEXT_DIM)
    tree.tag_configure("sep", foreground=T.ACCENT)
    _bind_mousewheel(tree, parent, scrollbar)
    return tree
