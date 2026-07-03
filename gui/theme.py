"""漆墨行情台 — GUI 主题。"""
from __future__ import annotations

import customtkinter as ctk

BG_DEEP = "#08090c"
BG = "#0e1016"
SURFACE = "#141820"
SURFACE2 = "#1c222e"
BORDER = "#2a3140"
INPUT_BG = "#1a1e2b"
TEXT = "#f0ebe4"
TEXT_DIM = "#9aa3b2"
ACCENT = "#d4a574"
ACCENT_BRIGHT = "#e8c49a"
FONT_UI = ("Microsoft YaHei UI", 13)
FONT_UI_SM = ("Microsoft YaHei UI", 12)
FONT_TITLE = ("Microsoft YaHei UI", 15, "bold")
FONT_SECTION = ("Microsoft YaHei UI", 11, "bold")
FONT_TABLE = ("Microsoft YaHei UI", 11)
FONT_TABLE_HEAD = ("Microsoft YaHei UI", 10, "bold")
INPUT_BORDER = BORDER


def apply_app_theme() -> None:
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")


def card(parent, **kw) -> ctk.CTkFrame:
    return ctk.CTkFrame(
        parent,
        fg_color=SURFACE,
        border_color=BORDER,
        border_width=1,
        corner_radius=12,
        **kw,
    )
