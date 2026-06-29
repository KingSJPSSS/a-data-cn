# A_data — A股数据工作台

独立项目：多源 Provider 降级链 → 本地 Parquet/CSV → **CustomTkinter 桌面 GUI**（下载 / 数据库 / 设置）。

## 快速开始

```bash
git clone https://github.com/KingSJPSSS/a-data-cn.git
cd a-data-cn
python -m venv .venv
.venv\Scripts\activate   # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # 可选：配置通达信本地数据目录
```

双击 **`启动.bat`**，或：

```bash
python -m gui
```

## 功能概览

| 模块 | 说明 |
|------|------|
| **下载** | 指定代码 / 全市场全量；日 K 与分钟；时间范围可选 |
| **数据库** | 库存表、搜索、排序、强制下载；内存缓存，切换页签不重复扫盘 |
| **设置** | 数据源开关与连通性检测、数据库保存路径 |

## 数据源（日 K 降级链）

TickFlow 免费 → 百度股市通 → mootdx → 东财（可在设置页开关）。

分钟线：本地 vipdoc → mootdx 在线 → 1 分钟合成更高周期。

扩展数据源（研报、龙虎榜、新闻等）见 `providers/sources_catalog.py` 中「技能库参考」条目，尚未接入下载。

## 目录结构

```
A_data/
├── 启动.bat
├── config/           settings.py, user_prefs.py
├── providers/        各数据源 + chain + sources_catalog
├── storage/          kline_store, meta_cache, inventory
├── jobs/             download_service.py（GUI/CLI 共用）
├── gui/              app.py, pages/, worker.py
├── core/             library_stats（无 UI 依赖）
├── scripts/          一次性维护脚本
├── docs/             provider_matrix.md
├── data/             本地数据（gitignore）
└── HANDOVER.md       交接与实测结论
```

## 配置

- 复权：`forward_additive`（与东财展示一致）
- 通达信：`config/settings.py` 中 `TDXDIR` 或环境变量
- 用户偏好：`data/user_prefs.json`（数据目录、源开关）

详见 `HANDOVER.md` 与 `docs/provider_matrix.md`。

## 许可证

MIT — 见 [LICENSE](LICENSE)
