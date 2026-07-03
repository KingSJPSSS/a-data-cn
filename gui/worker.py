"""后台任务线程。"""
from __future__ import annotations

import queue
import threading

from pipeline.job_control import clear_cancel


class JobWorker(threading.Thread):
    def __init__(self, *, kind: str, queue: queue.Queue):
        super().__init__(daemon=True)
        self.kind = kind
        self.q = queue

    def _log(self, msg: str) -> None:
        self.q.put(msg)

    def _progress(self, phase: str, current: int, total: int) -> None:
        self.q.put(f"__PROGRESS__|{phase}|{current}|{total}")

    def _phase_from_msg(self, m: str) -> str:
        if not m.startswith("["):
            return "全量"
        end = m.find("]")
        tag = m[1:end] if end > 1 else ""
        if "日线" in tag:
            return "日线"
        if "分钟" in tag or tag.strip() == "1m":
            return "1分钟"
        return tag or "全量"

    def run(self) -> None:
        clear_cancel()
        try:
            if self.kind == "full":
                from pipeline.smart_full_job import run_smart_full

                def prog(d, t, m):
                    self._log(m)
                    if t > 0:
                        self._progress(self._phase_from_msg(m), d, t)

                r = run_smart_full(on_log=self._log, on_progress=prog)
                if r.get("cancelled"):
                    self._log("全量已停止（部分已完成，可点刷新查看）")
                else:
                    for p, ps in (r.get("periods") or {}).items():
                        label = "日线" if p == "1d" else "1分钟"
                        plan = (r.get("plan") or {}).get(p, {})
                        self._log(
                            f"{label}：跳过 {ps.get('skip', 0)} · "
                            f"补全 {plan.get('update', 0)} · "
                            f"修复 {plan.get('repair', 0)} · "
                            f"首次 {plan.get('full', 0)} · "
                            f"成功 {ps.get('ok', 0)} 失败 {ps.get('fail', 0)}"
                        )
                    if r.get("audit"):
                        self._log(r["audit"])
            else:
                from pipeline.update_job import run_update

                run_update(daily=True, minute=True, on_log=self._log, on_progress=self._progress)
        except Exception as e:
            self._log(f"任务异常: {e}")
        finally:
            self.q.put("__DONE__")
