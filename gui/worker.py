"""后台下载线程。"""
from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from typing import Callable

from jobs.download_service import (
    BatchDownloadResult,
    CodeDownloadResult,
    download_codes,
    download_pool_full,
)
from providers.kline_request import KlineRequest


@dataclass
class JobEvent:
    kind: str  # log | progress | done
    message: str = ""
    done: int = 0
    total: int = 0
    result: BatchDownloadResult | None = None


class DownloadWorker:
    def __init__(
        self,
        *,
        pool: bool,
        codes: list[str],
        req: KlineRequest,
        full_history: bool,
        skip_existing: bool,
    ):
        self.pool = pool
        self.codes = codes
        self.req = req
        self.full_history = full_history
        self.skip_existing = skip_existing
        self.events: queue.Queue[JobEvent] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def request_stop(self) -> None:
        self._stop.set()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        def should_stop() -> bool:
            return self._stop.is_set()

        def on_progress(done: int, total: int, label: str, one: CodeDownloadResult | None) -> None:
            if one and not one.skipped:
                if one.ok:
                    if done % 25 == 0 or done == total:
                        tail = f" · 末根 {one.end}" if one.end else ""
                        msg = f"[{done}/{total}] {one.code} · 成功 {one.rows} 行{tail}"
                        self.events.put(JobEvent("log", msg))
                else:
                    msg = f"[{done}/{total}] 失败 {one.code}: {one.error or '未知'}"
                    self.events.put(JobEvent("log", msg))
            self.events.put(JobEvent("progress", done=done, total=total, message=label))

        try:
            if self.pool:
                def on_status(msg: str) -> None:
                    if msg:
                        self.events.put(JobEvent("log", msg))

                result = download_pool_full(
                    period=self.req.period,
                    skip_existing=self.skip_existing,
                    should_stop=should_stop,
                    on_progress=on_progress,
                    on_status=on_status,
                )
            else:

                def on_status_custom(msg: str) -> None:
                    if msg:
                        self.events.put(JobEvent("log", msg))

                result = download_codes(
                    self.codes,
                    self.req,
                    full_history=self.full_history,
                    skip_existing=self.skip_existing,
                    should_stop=should_stop,
                    on_progress=on_progress,
                    on_status=on_status_custom,
                )
            self.events.put(JobEvent("done", result=result))
        except Exception as e:
            self.events.put(JobEvent("log", f"任务异常: {e}"))
            self.events.put(JobEvent("done", result=None))
