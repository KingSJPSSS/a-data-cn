# A股数据台 v2

通达信 vipdoc 为唯一数据标准。K 线落盘目录在 `data/user_prefs.json` 中配置（可参考 `data/user_prefs.json.example`）。

## 快速开始

```bash
git clone https://github.com/KingSJPSSS/a-data-cn.git
cd a-data-cn
python -m venv .venv
.venv\Scripts\activate   # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp data/user_prefs.json.example data/user_prefs.json
# 编辑 user_prefs.json：填入通达信目录与 K 线保存路径
```

双击 **`启动.bat`**，或：

```bash
python -m gui
```

## 日常用法

1. 通达信 → 盘后数据下载 → **沪深京日线 + 1 分钟**
2. 本工具 → **全量下载**（智能跳过已最新）或 **更新**

- 后台用通达信在线协议补数据（无需打开通达信界面）
- 读 vipdoc 落 Parquet，失败时走备用源
- 自动体检 → `data/logs/quality_latest.txt`

## 目录结构

```
A_data/
├── 启动.bat / launcher.ps1
├── config/           设置与用户偏好
├── core/             代码规范、合并逻辑
├── pipeline/         全量/更新/落盘任务
├── sources/          通达信读取、备用源、在线同步
├── storage/          Parquet、meta、库存展示
├── validate/         质量门禁、退市探测
├── gui/              桌面界面
├── providers/        名称查询等兼容层
└── docs/             方案与数据源说明
```

## 配置

| 方式 | 说明 |
|------|------|
| `data/user_prefs.json` | `data_dir` K 线根目录；`tdxdir` 通达信安装目录 |
| `.env` | 可选：`TDXDIR=C:\new_tdx` |
| 环境变量 | `TDXDIR` 覆盖通达信路径 |

首次运行若不存在 `user_prefs.json`，会使用项目内 `data/` 作为默认数据目录。

## 许可证

MIT — 见 [LICENSE](LICENSE)
