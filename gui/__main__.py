"""A股数据台 v2 GUI。"""
from __future__ import annotations

import customtkinter as ctk

from gui.theme import apply_app_theme
from config.user_prefs import init_from_disk


def main() -> None:
    init_from_disk()
    apply_app_theme()
    from gui.app import DataApp

    app = DataApp()
    app.mainloop()


if __name__ == "__main__":
    main()
