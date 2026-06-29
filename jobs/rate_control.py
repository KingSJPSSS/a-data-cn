"""下载 API 频控：进程内最小调用间隔 + 并发上限（线程安全）。"""
from __future__ import annotations

import threading
import time


class IntervalGate:
    """同一类 API 共享的最小间隔闸门。"""

    def __init__(self, interval_sec: float) -> None:
        self._interval = max(0.0, float(interval_sec))
        self._lock = threading.Lock()
        self._next_at = 0.0

    def wait(self) -> None:
        if self._interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            if now < self._next_at:
                time.sleep(self._next_at - now)
            self._next_at = time.monotonic() + self._interval


class ConcurrencyLimiter:
    """限制同时进行的下载任务数。"""

    def __init__(self, max_workers: int) -> None:
        self._sem = threading.Semaphore(max(1, int(max_workers)))

    def __enter__(self):
        self._sem.acquire()
        return self

    def __exit__(self, *args):
        self._sem.release()


def _build_gates() -> IntervalGate:
    from config.settings import MOOTDX_MIN_INTERVAL

    return IntervalGate(MOOTDX_MIN_INTERVAL)


mootdx_gate = _build_gates()
