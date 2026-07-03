# A_data — 交接文档（v2）

> **仓库**：https://github.com/KingSJPSSS/a-data-cn  
> **最后更新**：2026-07-03  
> **启动**：双击 `启动.bat` 或 `python -m gui`

---

## 一、项目是什么

**A股数据台 v2**：通达信 vipdoc 为主 → Parquet 落盘 → CustomTkinter 单页 GUI（K 线库 + 全量/更新）。

- 日线 + 1 分钟，沪深京全市场
- 智能全量：已最新跳过 / 有问题修复 / 缺数据增量或首次
- 备用源仅在 TDX 本地+在线失败时启用

---

## 二、配置（无硬编码个人路径）

| 项 | 配置位置 |
|----|----------|
| K 线数据目录 | `data/user_prefs.json` → `data_dir` |
| 通达信安装目录 | `data/user_prefs.json` → `tdxdir` 或环境变量 `TDXDIR` |
| 索引/meta 缓存 | 项目内 `data/meta/`（gitignore，不提交） |
| 体检报告 | `data/logs/quality_latest.txt` |

复制 `data/user_prefs.json.example` 为 `data/user_prefs.json` 后修改。

---

## 三、模块分工

| 目录 | 职责 |
|------|------|
| `pipeline/` | 全量计划、落盘、一键更新 |
| `sources/` | vipdoc 读取、备用源、在线同步 |
| `validate/` | 质量门禁、退市探测 |
| `storage/` | Parquet、库存表、特殊状态 |
| `gui/` | 桌面界面 |

---

## 四、命令行

```bat
.venv\Scripts\python.exe -m pipeline.import_job
.venv\Scripts\python.exe -c "from pipeline.update_job import run_update; run_update()"
```
