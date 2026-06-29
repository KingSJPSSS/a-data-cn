"""频控闸门单元测试。"""
from __future__ import annotations

import time

from jobs.rate_control import IntervalGate


def test_interval_gate_enforces_spacing():
    gate = IntervalGate(0.05)
    t0 = time.perf_counter()
    gate.wait()
    gate.wait()
    assert time.perf_counter() - t0 >= 0.04
