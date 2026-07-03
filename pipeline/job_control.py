"""后台任务取消控制。"""
from __future__ import annotations

import threading

_cancel = threading.Event()


def clear_cancel() -> None:
    _cancel.clear()


def request_cancel() -> None:
    _cancel.set()


def should_cancel() -> bool:
    return _cancel.is_set()
