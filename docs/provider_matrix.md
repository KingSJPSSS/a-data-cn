# Provider 矩阵

## 批量日 K（回测底库）

| 优先级 | Provider | 条件 | 复权 |
|--------|----------|------|------|
| 1 | TickFlow `free()` | 默认，可设置关闭 | `forward_additive` |
| 2 | mootdx 通达信 | TickFlow 失败 | `forward_additive` |
| 3 | 东财 push2his | mootdx 失败 | `fqt=1` 前复权 |
| 4 | 百度股市通 | 全部失败（末级） | 东财风格 |

配置：`data/user_prefs.json` → `daily_chain` / `disabled_sources`。

## 分钟 K

| 优先级 | 源 | 免费 | 说明 |
|--------|-----|------|------|
| 1 | **mootdx 在线** | ✅ | 默认唯一源；约 2～3 个月 1m/次 |
| 2 | 1m 合成 | ✅ | 5m/15m/30m/60m |
| — | 本地 vipdoc | 默认关 | `minute_online_only: true` 时不读 TDX |
| — | TickFlow | ❌ | 需付费完整服务 |

## 扩展数据（技能库参考，未接入 GUI 下载）

见 `providers/sources_catalog.py` 中 `SOURCE_CATALOG_REFERENCE`：同花顺热点/北向、东财 datacenter、财联社、巨潮、新浪财报、问财等。  
完整 HTTP 示例在 `~/.cursor/skills/a-stock-data/SKILL.md`。

## 海外（备用）

| 市场 | 免费 TickFlow | 建议 |
|------|---------------|------|
| US / HK | ❌ | 付费 TickFlow 或 yfinance 抽查 |
