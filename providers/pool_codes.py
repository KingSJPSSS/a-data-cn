"""A 股全市场代码池（TickFlow + 本地缓存）。"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path

from config.user_prefs import get_meta_dir
from providers import tickflow_provider

logger = logging.getLogger(__name__)


def _cache_path() -> Path:
    return get_meta_dir() / "pool_CN_Equity_A.json"


def list_cn_equity_a(*, on_status: Callable[[str], None] | None = None) -> list[str]:
    if on_status:
        on_status("请求 TickFlow 股票池…")

    codes = tickflow_provider.list_pool("CN_Equity_A")
    if codes:
        meta_dir = get_meta_dir()
        meta_dir.mkdir(parents=True, exist_ok=True)
        _cache_path().write_text(json.dumps(codes, ensure_ascii=False), encoding="utf-8")
        if on_status:
            on_status(f"已获取 {len(codes)} 只")
        return codes

    cache_path = _cache_path()
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, list) and cached:
                if on_status:
                    on_status(f"TickFlow 不可用，使用缓存 {len(cached)} 只")
                return [str(c) for c in cached]
        except Exception as e:
            logger.warning("读取股票池缓存失败: %s", e)

    from storage.kline_store import KlineStore

    local = sorted(KlineStore(period="1d").list_codes())
    if local:
        if on_status:
            on_status(f"TickFlow 不可用，改用本地日线库 {len(local)} 只")
        return local

    if on_status:
        on_status("获取股票池失败（TickFlow / 缓存 / 本地日线均无代码）")
    return []


def list_cn_equity_a_with_wait(
    *,
    should_stop: Callable[[], bool],
    on_status: Callable[[str], None],
    poll_sec: float = 1.0,
) -> list[str]:
    """在后台线程拉取列表，主线程定时更新状态（避免长时间无反馈）。"""
    import threading

    result: list[str] = []
    err: list[BaseException] = []

    def _run():
        try:
            result.extend(list_cn_equity_a(on_status=on_status))
        except Exception as e:
            err.append(e)

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    t0 = time.time()
    while t.is_alive():
        if should_stop():
            on_status("已取消拉取列表")
            return []
        on_status(f"拉取股票列表… {int(time.time() - t0)}s")
        time.sleep(poll_sec)
    t.join()
    if err:
        on_status(f"列表异常: {err[0]}")
    return result
