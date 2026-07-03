"""可复用 GUI 组件。"""
from __future__ import annotations

from tkinter import ttk

from gui import theme as T

DISPLAY_COLS = ["股票代码", "名称", "数据起始", "数据末根", "K线根数", "数据源", "状态"]

_TREE_STYLE = "Inv.Treeview"
_style_ready = False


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


def setup_inventory_tree(parent) -> ttk.Treeview:
    _ensure_tree_style()
    tree = ttk.Treeview(parent, columns=DISPLAY_COLS, show="headings", style=_TREE_STYLE)
    widths = {
        "股票代码": 88,
        "名称": 100,
        "数据起始": 110,
        "数据末根": 140,
        "K线根数": 72,
        "数据源": 100,
        "状态": 88,
    }
    for col in DISPLAY_COLS:
        tree.heading(col, text=col)
        tree.column(col, width=widths.get(col, 80), anchor="w", stretch=col in ("名称", "数据末根"))
    tree.tag_configure("special", foreground="#ff6b6b")
    tree.tag_configure("suspended", foreground="#e6b84d")
    tree.tag_configure("warn", foreground="#e6b84d")
    tree.tag_configure("alert", foreground="#ff8787")
    tree.tag_configure("dim", foreground=T.TEXT_DIM)
    tree.tag_configure("normal", foreground=T.TEXT)
    scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.grid(row=0, column=0, sticky="nsew")
    scroll.grid(row=0, column=1, sticky="ns")
    parent.grid_columnconfigure(0, weight=1)
    parent.grid_rowconfigure(0, weight=1)
    return tree
