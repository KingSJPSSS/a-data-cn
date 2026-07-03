"""用户偏好（数据源顺序、数据目录）持久化。"""
from __future__ import annotations

import json
import os
from pathlib import Path

from config.settings import DATA_DIR as DEFAULT_DATA_DIR
from config.settings import ROOT

_PREFS_FILE = ROOT / "data" / "user_prefs.json"
_PROJECT_DATA = ROOT / "data"

_DATA_DIR: Path | None = None

DEFAULT_DAILY_ORDER = ["tickflow", "mootdx", "eastmoney", "baidu"]
# 默认纯在线 1m（mootdx），不读本地通达信 vipdoc
DEFAULT_MINUTE_ORDER = ["mootdx"]


def _migrate_daily_chain(chain: list[str] | None) -> list[str]:
    """旧版 a_stock（百度+mootdx 捆绑）→ 分拆为 mootdx + baidu（末位）。"""
    if not chain:
        return list(DEFAULT_DAILY_ORDER)
    out: list[str] = []
    for s in chain:
        if s == "a_stock":
            if "mootdx" not in chain and "mootdx" not in out:
                out.append("mootdx")
            if "baidu" not in chain and "baidu" not in out:
                out.append("baidu")
            continue
        if s not in out:
            out.append(s)
    if "baidu" in out:
        out.remove("baidu")
        out.append("baidu")
    return out or list(DEFAULT_DAILY_ORDER)


def prefs_path() -> Path:
    return _PREFS_FILE


def get_data_dir() -> Path:
    """K 线 Parquet/CSV 根目录（可指向外部盘，仅存放行情数据）。"""
    if _DATA_DIR is not None:
        return _DATA_DIR
    return DEFAULT_DATA_DIR


def get_meta_dir() -> Path:
    """索引与缓存始终在项目 data/meta，不写入外部数据盘。"""
    return _PROJECT_DATA / "meta"


def get_log_dir() -> Path:
    """运行日志始终在项目 data/logs。"""
    return _PROJECT_DATA / "logs"


def load_prefs() -> dict:
    if not _PREFS_FILE.exists():
        return _default_prefs()
    try:
        raw = json.loads(_PREFS_FILE.read_text(encoding="utf-8"))
        base = _default_prefs()
        base.update({k: raw[k] for k in raw if k in base})
        base["daily_chain"] = _migrate_daily_chain(base.get("daily_chain"))
        base = _migrate_minute_prefs(base, raw)
        return base
    except Exception:
        return _default_prefs()


def _migrate_minute_prefs(base: dict, raw: dict | None = None) -> dict:
    """旧版 minute_chain 含 tdx_vipdoc → 默认改为纯在线。"""
    if raw is not None and "minute_online_only" in raw:
        return base
    base["minute_online_only"] = True
    chain = list(base.get("minute_chain") or DEFAULT_MINUTE_ORDER)
    chain = [s for s in chain if s != "tdx_vipdoc"]
    base["minute_chain"] = chain or list(DEFAULT_MINUTE_ORDER)
    disabled = set(base.get("disabled_sources") or [])
    if "tdx_vipdoc" not in disabled:
        disabled.add("tdx_vipdoc")
    base["disabled_sources"] = sorted(disabled)
    return base


def _default_prefs() -> dict:
    return {
        "data_dir": str(DEFAULT_DATA_DIR),
        "tdxdir": "",
        "primary_source": "tdx_vipdoc",
        "minute_online_only": False,
        "disabled_sources": [],
        "fallback_daily": ["baostock", "tickflow", "baidu"],
        "fallback_minute": ["tdx_online"],
        "daily_chain": list(DEFAULT_DAILY_ORDER),
        "minute_chain": ["tdx_vipdoc"],
    }


def save_prefs(prefs: dict) -> None:
    _PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)
    _PREFS_FILE.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")


def apply_data_dir(path: str | Path) -> Path:
    global _DATA_DIR
    p = Path(path).resolve()
    p.mkdir(parents=True, exist_ok=True)
    get_meta_dir().mkdir(parents=True, exist_ok=True)
    get_log_dir().mkdir(parents=True, exist_ok=True)
    _DATA_DIR = p
    _patch_settings_paths(p)
    _reset_path_caches()
    return p


def _reset_path_caches() -> None:
    from providers.instrument_info import invalidate_name_cache
    from storage.board import refresh_board_cache
    from storage.meta_cache import invalidate_meta_cache

    invalidate_meta_cache()
    invalidate_name_cache()
    refresh_board_cache()


def _patch_settings_paths(data_dir: Path) -> None:
    import config.settings as S

    S.DATA_DIR = data_dir
    S.META_DIR = get_meta_dir()
    S.LOG_DIR = get_log_dir()


def init_from_disk() -> dict:
    """启动时加载偏好并同步 config.settings 路径。"""
    prefs = load_prefs()
    apply_data_dir(prefs["data_dir"])
    tdx = prefs.get("tdxdir") or os.environ.get("TDXDIR")
    if tdx:
        os.environ["TDXDIR"] = str(tdx)
        import config.settings as S

        S.TDXDIR = str(tdx)
    return prefs


def is_source_enabled(source_id: str, prefs: dict | None = None) -> bool:
    p = prefs or load_prefs()
    disabled = set(p.get("disabled_sources") or [])
    if source_id == "baidu" and "a_stock" in disabled:
        return False
    return source_id not in disabled


def enabled_daily_chain(prefs: dict | None = None) -> list[str]:
    p = prefs or load_prefs()
    disabled = set(p.get("disabled_sources") or [])
    order = _migrate_daily_chain(p.get("daily_chain"))
    order = [s for s in order if s not in disabled]
    return order or list(DEFAULT_DAILY_ORDER)


def minute_online_only(prefs: dict | None = None) -> bool:
    """True = 1m 仅 mootdx 在线，不读本地通达信 vipdoc。"""
    p = prefs or load_prefs()
    return bool(p.get("minute_online_only", True))


def minute_use_vipdoc(prefs: dict | None = None) -> bool:
    p = prefs or load_prefs()
    if minute_online_only(p):
        return False
    if not is_source_enabled("tdx_vipdoc", p):
        return False
    return "tdx_vipdoc" in (p.get("minute_chain") or DEFAULT_MINUTE_ORDER)


def minute_use_mootdx(prefs: dict | None = None) -> bool:
    p = prefs or load_prefs()
    if not is_source_enabled("mootdx", p) and not is_source_enabled("a_stock", p):
        return False
    chain = p.get("minute_chain") or DEFAULT_MINUTE_ORDER
    return "mootdx" in chain or "a_stock" in chain
