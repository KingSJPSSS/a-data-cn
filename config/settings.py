"""A_data 全局配置。"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 通达信安装目录（本地 vipdoc）；请设置环境变量 TDXDIR 或 data/user_prefs.json
TDXDIR = os.environ.get("TDXDIR", "")
DATA_DIR = ROOT / "data"
META_DIR = DATA_DIR / "meta"
LOG_DIR = DATA_DIR / "logs"
CSV_SUBDIR = "csv"

# 落盘统一口径：与通达信 vipdoc 一致
ADJUST = "tdx_native"

# TickFlow 免费服务
TICKFLOW_FREE_BASE = "https://free-api.tickflow.org"

# 批量下载默认参数（TickFlow 免费档有频控，批量过大易 429）
DEFAULT_DAILY_COUNT = 10000
BATCH_SIZE = 20
BATCH_SLEEP_SEC = 0.55
INCREMENTAL_BAR_COUNT = 120

# 分钟线下载并发（mootdx 易限流，不宜过大）
MINUTE_WORKERS = 4
MINUTE_SUBMIT_INTERVAL = 0.06
MOOTDX_MIN_INTERVAL = 0.14
MOOTDX_FETCH_TIMEOUT = 90
EASTMONEY_MIN_INTERVAL = 0.35

# 下载 1 分钟时，从同一份 1m 数据派生 5/15/30/60 并分别落盘（Parquet + CSV）
DERIVE_MINUTE_FROM_1M = True

# 导出 CSV 列（便于 Excel / 回测工具读取）
CSV_COLUMNS = ["date", "open", "high", "low", "close", "volume"]

MARKETS = {
    "cn_equity": {"label": "A股", "pool": "CN_Equity_A"},
    "us_equity": {"label": "美股(备用)", "pool": "US_Equity"},
    "hk_equity": {"label": "港股(备用)", "pool": "HK_Equity"},
}
