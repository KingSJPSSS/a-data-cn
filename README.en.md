## Language / 语言

[中文 README](README.md) | English summary below

**A_data v2** is a desktop workbench for China A-share K-line data:

- **Primary source**: Tongdaxin (TDX) local vipdoc + online protocol
- **Fallback**: baostock, TickFlow, Baidu, mootdx, Tencent (when TDX fails)
- **Storage**: Parquet + CSV under a path you configure
- **GUI**: CustomTkinter — smart full download, update, K-line inventory

Copy `data/user_prefs.json.example` to `data/user_prefs.json` and set `tdxdir` + `data_dir` before first run.

See [README.md](README.md) for setup (Chinese).
