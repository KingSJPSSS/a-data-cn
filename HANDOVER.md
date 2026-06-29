# A_data — 对话交接文档

> **项目根目录**：克隆后的 `A_data/` 目录  
> **最后更新**：2026-06-29（开源版）  
> **启动**：双击 `启动.bat` 或 `python -m gui`

---

## 一、项目是什么

**A股本地数据台**：多源 Provider 降级 → Parquet + CSV 落盘 → **CustomTkinter 桌面 GUI**（下载 / 数据库 / 设置）。

- 不拷贝整个 `a-stock-data` 仓库；逻辑在 `providers/`。
- 免费优先；TickFlow 仅用免费档（盘后日 K）。
- 复权：`forward_additive`（与东财/同花顺差值前复权一致）。

---

## 二、已实现功能

### 2.1 日 K（主线）

| 项 | 说明 |
|----|------|
| 标的池 | TickFlow `CN_Equity_A`，约 **5517** 只 |
| 降级链 | 可配置：TickFlow → 百度/mootdx → 东财（`config/user_prefs.py`） |
| 存储 | `data/cn_equity/1d/{板块}/{code}.parquet` + CSV + meta JSON |

### 2.2 分钟 K

| 项 | 说明 |
|----|------|
| 下载周期 | GUI 仅 **日线**、**1m**；1m 成功后自动派生 5/15/30/60 |
| 数据库查看 | 日线 + 1m + 派生的 5/15/30/60 |
| 优先级 | 本地 vipdoc → mootdx 在线 |
| 加速 | 日 K：TickFlow 批量；1m：有限并发 + API 间隔（见 `config/settings.py`） |
| 深度 | 免费源约 **2～3 个月 1m**；vipdoc 实测约 **100 交易日** |
| 每月维护 | 与日线相同：**跳过已最新 / 末根日起增量 merge / 新票全量**，逐月叠长本地 1m |

### 2.3 桌面 GUI

| 页 | 要点 |
|----|------|
| 下载 | 周期仅日线/1m；全市场自动取代码列表；1m 自动派生更高周期 |
| 数据库 | 库存表、F5 刷新、显示全部、搜索排序、右键强制下载；**内存快照缓存** |
| 设置 | 数据源表格（已接入 + a-stock 技能库参考）、连通性检测、数据目录 |

---

## 三、关键实测结论

### 通达信 vipdoc

- 路径：通过环境变量 `TDXDIR` 配置（见 `.env.example`）
- **1 分钟仅约 100 天**（客户端盘后下载限制），不能当长历史唯一来源

### TickFlow 免费

- **仅有盘后日 K**；无分钟、无实时

---

## 四、目录与关键文件

```
A_data/
├── 启动.bat
├── config/
│   ├── settings.py       # TDXDIR、批量参数
│   └── user_prefs.py     # 数据目录、源开关（持久化）
├── providers/
│   ├── chain.py            # 日 K 降级（读 user_prefs）
│   ├── minute_bars.py
│   ├── sources_catalog.py  # 设置页数据源目录
│   └── tickflow / a_stock / eastmoney / tdx_vipdoc …
├── storage/
│   ├── kline_store.py
│   ├── meta_cache.py
│   └── inventory.py
├── jobs/download_service.py  # GUI 下载唯一入口
├── gui/
│   ├── app.py
│   ├── worker.py
│   └── pages/  download_page | database_page | settings_page
├── core/library_stats.py
├── scripts/migrate_meta_by_board.py  # 一次性 meta 迁移
├── docs/provider_matrix.md
└── data/                   # 本地数据（gitignore）
```

**已移除（勿再找）**：Streamlit `web/`、`.streamlit/`、`jobs/download_daily.py`（由 `download_service` 替代）、项目内复制的 frontend-design skill。

---

## 五、数据流

```text
GUI 下载页 → gui/worker.py → jobs/download_service.py
    ├─ 日 K → providers/chain.py（TickFlow → 百度 → 东财）
    └─ 分钟 → providers/minute_bars.py（vipdoc → mootdx → 合成）
         ↓
storage/kline_store.py → Parquet + meta + CSV
```

---

## 六、待办（可选）

1. 分钟深度：UI 明确提示免费源上限（增量维护已实现，仍受上游单次深度限制）
2. 扩展数据：将 `sources_catalog` 中「技能库」源逐步接入（研报、龙虎榜等）
3. 数据库表分页（>5000 行渲染优化）

---

## 七、依赖

```
customtkinter, pandas, pyarrow, requests, tickflow, mootdx
```

见 `requirements.txt`（**不含 streamlit**）。

---

## 八、决策记录

1. **UI**：CustomTkinter 桌面，非 Web
2. **免费主线**：TickFlow 日 K + mootdx 分钟
3. **存储**：Parquet 主存 + 自动 CSV
4. **jiaoyi 其他项目**与 A_data **无代码依赖**；a-stock-data 为技能库参考

---

*新对话请先读本文件 + 用户最新需求。*
