"""漆墨行情台 — GUI 主题（对齐原 Web 配色）。"""
from __future__ import annotations

import customtkinter as ctk

# 色板
BG_DEEP = "#08090c"
BG = "#0e1016"
SURFACE = "#141820"
SURFACE2 = "#1c222e"
BORDER = "#2a3140"
INPUT_BG = "#1a1e2b"
INPUT_BORDER = "#2a3140"
TEXT = "#f0ebe4"
TEXT_DIM = "#9aa3b2"
ACCENT = "#d4a574"
ACCENT_BRIGHT = "#e8c49a"
UP = "#e85d5d"
DOWN = "#3dad7a"
WARN = "#e6b84d"

FONT_UI = ("Microsoft YaHei UI", 13)
FONT_UI_SM = ("Microsoft YaHei UI", 12)
FONT_UI_XS = ("Microsoft YaHei UI", 11)
FONT_MONO = ("Consolas", 11)
FONT_MONO_SM = ("Consolas", 10)
FONT_TABLE = ("Microsoft YaHei UI", 11)
FONT_TABLE_HEAD = ("Microsoft YaHei UI", 10, "bold")
FONT_TITLE = ("Microsoft YaHei UI", 15, "bold")
FONT_SECTION = ("Microsoft YaHei UI", 11, "bold")


def apply_app_theme() -> None:
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")
    ctk.set_widget_scaling(1.0)


def textbox(parent, **kw) -> ctk.CTkTextbox:
    opts = {
        "fg_color": INPUT_BG,
        "border_color": INPUT_BORDER,
        "border_width": 1,
        "corner_radius": 8,
        "text_color": TEXT,
    }
    opts.update(kw)
    return ctk.CTkTextbox(parent, **opts)


def card(parent, **kw) -> ctk.CTkFrame:
    return ctk.CTkFrame(
        parent,
        fg_color=SURFACE,
        border_color=BORDER,
        border_width=1,
        corner_radius=12,
        **kw,
    )


def section_title(parent, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(
        parent,
        text=text.upper(),
        font=FONT_SECTION,
        text_color=ACCENT,
        anchor="w",
    )


def action_bar(parent, **kw) -> ctk.CTkFrame:
    """右侧工具条容器（清空 / 刷新 / 显示全部 等统一风格）。"""
    return ctk.CTkFrame(
        parent,
        fg_color=SURFACE2,
        border_color=BORDER,
        border_width=1,
        corner_radius=8,
        **kw,
    )


def action_btn(parent, text: str, command, *, width: int = 72, **kw) -> ctk.CTkButton:
    opts = {
        "width": width,
        "height": 28,
        "font": FONT_UI_SM,
        "fg_color": INPUT_BG,
        "hover_color": BORDER,
        "border_color": INPUT_BORDER,
        "border_width": 1,
        "text_color": TEXT,
        "corner_radius": 6,
        "command": command,
    }
    opts.update(kw)
    return ctk.CTkButton(parent, text=text, **opts)


def action_check(parent, text: str, variable, command=None, **kw) -> ctk.CTkCheckBox:
    opts = {
        "text": text,
        "variable": variable,
        "command": command,
        "font": FONT_UI_SM,
        "text_color": TEXT,
        "fg_color": INPUT_BG,
        "hover_color": BORDER,
        "border_color": INPUT_BORDER,
        "border_width": 1,
        "corner_radius": 6,
    }
    opts.update(kw)
    return ctk.CTkCheckBox(parent, **opts)


def seg(parent, values: list[str], variable: ctk.StringVar, command=None, **kw) -> ctk.CTkSegmentedButton:
    opts = {
        "font": FONT_UI_SM,
        "fg_color": INPUT_BG,
        "unselected_color": INPUT_BG,
        "unselected_hover_color": SURFACE2,
        "selected_color": "#1f538d",
        "selected_hover_color": "#2563a8",
        "text_color": TEXT,
    }
    opts.update(kw)
    return ctk.CTkSegmentedButton(
        parent,
        values=values,
        variable=variable,
        command=command,
        **opts,
    )
