"""数据源目录 — 已接入 K 线下载 + 技能库扩展（展示/检测）。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from providers.kline_request import MAX_BARS


@dataclass(frozen=True)
class SourceSpec:
    id: str
    name: str
    periods: str
    time_range: str
    limit: str
    pricing: str
    role: str
    category: str = "K线下载"
    integrated: bool = True
    note: str = ""
    check_daily: Callable[[], tuple[bool, str]] | None = None
    check_minute: Callable[[], tuple[bool, str]] | None = None

    def check(self, period: str = "1d") -> tuple[bool, str]:
        if not self.integrated and self.check_daily is None and self.check_minute is None:
            return False, "未接入"
        if period in ("1m", "5m", "15m", "30m", "60m"):
            fn = self.check_minute or self.check_daily
        else:
            fn = self.check_daily or self.check_minute
        if fn is None:
            return False, "—"
        try:
            return fn()
        except Exception as e:
            return False, str(e)[:40]


def _check_tickflow() -> tuple[bool, str]:
    from providers import tickflow_provider

    df = tickflow_provider.fetch_daily("600519", count=3)
    return (df is not None and len(df) > 0, "正常" if df is not None and len(df) else "无数据")


def _check_tencent() -> tuple[bool, str]:
    import urllib.request

    url = "https://qt.gtimg.cn/q=sh600519"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    body = urllib.request.urlopen(req, timeout=8).read().decode("gbk", errors="ignore")
    return ("600519" in body or "贵州茅台" in body, "正常" if "600519" in body else "异常")


def _check_baidu() -> tuple[bool, str]:
    from providers.a_stock_provider import fetch_daily_baidu

    df = fetch_daily_baidu("600519")
    return (df is not None and len(df) > 0, "正常" if df is not None and len(df) else "无数据")


def _check_mootdx() -> tuple[bool, str]:
    from providers.a_stock_provider import fetch_daily_mootdx

    df = fetch_daily_mootdx("600519", offset=5)
    return (df is not None and len(df) > 0, "正常" if df is not None and len(df) else "无数据")


def _check_eastmoney() -> tuple[bool, str]:
    from providers.eastmoney_provider import fetch_daily

    df = fetch_daily("600519", limit=5)
    return (df is not None and len(df) > 0, "正常" if df is not None and len(df) else "无数据")


def _check_tdx() -> tuple[bool, str]:
    from providers.tdx_vipdoc import vipdoc_summary

    vd = vipdoc_summary()
    if vd["ready"]:
        return True, "本地就绪"
    if vd["configured"]:
        return False, "已配置无数据"
    return False, "未配置路径"


def _check_http(url: str, needle: str) -> tuple[bool, str]:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    body = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", errors="ignore")
    ok = needle in body
    return ok, "正常" if ok else "异常"


def _check_cls() -> tuple[bool, str]:
    return _check_http("https://www.cls.cn/telegraph", "cls")


def _check_cninfo() -> tuple[bool, str]:
    return _check_http("https://www.cninfo.com.cn/new/index", "cninfo")


# —— 本程序已接入（参与 K 线下载降级）——
SOURCE_CATALOG_INTEGRATED: list[SourceSpec] = [
    SourceSpec(
        "tickflow",
        "TickFlow 免费 API",
        "日/周/月",
        "约 1990 年至今",
        f"单次 ≤{MAX_BARS} 根，全量分页",
        "免费",
        "日 K 主力",
        "K线下载",
        True,
        "",
        _check_tickflow,
        None,
    ),
    SourceSpec(
        "a_stock",
        "百度股市通",
        "日线",
        "较长历史",
        f"约 {MAX_BARS} 根/次",
        "免费",
        "日 K 降级-1",
        "K线下载",
        True,
        "与 mootdx 日 K 同组开关",
        _check_baidu,
        None,
    ),
    SourceSpec(
        "mootdx",
        "mootdx 在线",
        "日线、分钟",
        "依赖通达信 7709",
        f"分页约 {MAX_BARS} 根",
        "免费",
        "日 K 降级-2 / 分钟",
        "K线下载",
        True,
        "",
        _check_mootdx,
        _check_mootdx,
    ),
    SourceSpec(
        "eastmoney",
        "东方财富 push2his",
        "日线",
        "数年级别",
        "约 120 根/次",
        "免费",
        "日 K 末级降级",
        "K线下载",
        True,
        "",
        _check_eastmoney,
        None,
    ),
    SourceSpec(
        "tencent",
        "腾讯行情 qt.gtimg",
        "名称、报价",
        "—",
        "名称/报价",
        "免费",
        "名称元数据",
        "K线下载",
        True,
        "",
        _check_tencent,
        None,
    ),
    SourceSpec(
        "tdx_vipdoc",
        "通达信 vipdoc 本地",
        "1m 及衍生",
        "本地文件范围",
        "本地全量",
        "免费",
        "分钟本地优先",
        "K线下载",
        True,
        "",
        None,
        _check_tdx,
    ),
]

# —— a-stock-data 技能库 / 其他项目曾用，本程序尚未接入下载 ——
SOURCE_CATALOG_REFERENCE: list[SourceSpec] = [
    SourceSpec(
        "mootdx_quote",
        "mootdx 五档盘口",
        "实时",
        "当日",
        "TCP 7709",
        "免费",
        "盘口/逐笔",
        "行情扩展",
        False,
        "a-stock-data 技能",
        None,
        None,
    ),
    SourceSpec(
        "tencent_valuation",
        "腾讯财经估值",
        "PE/PB/市值",
        "实时",
        "单股查询",
        "免费",
        "估值字段",
        "行情扩展",
        False,
        "a-stock-data 技能",
        _check_tencent,
        None,
    ),
    SourceSpec(
        "ths_hot",
        "同花顺强势股",
        "题材/热点",
        "当日",
        "榜单",
        "免费",
        "信号-热点",
        "信号层",
        False,
        "a-stock-data 技能",
        lambda: _check_http("https://basic.10jqka.com.cn", "10jqka"),
        None,
    ),
    SourceSpec(
        "ths_northbound",
        "同花顺北向资金",
        "分钟流向",
        "当日+缓存",
        "沪/深股通",
        "免费",
        "信号-北向",
        "信号层",
        False,
        "a-stock-data 技能",
        None,
        None,
    ),
    SourceSpec(
        "eastmoney_fundflow",
        "东财个股资金流",
        "分钟级",
        "近期",
        "push2",
        "免费",
        "资金面",
        "资金面",
        False,
        "a-stock-data 技能",
        lambda: _check_http("https://push2.eastmoney.com", "eastmoney"),
        None,
    ),
    SourceSpec(
        "eastmoney_datacenter",
        "东财数据中心",
        "龙虎榜/解禁/两融等",
        "报表级",
        "datacenter-web",
        "免费",
        "datacenter",
        "信号/资金",
        False,
        "a-stock-data 技能",
        lambda: _check_http(
            "https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_DAILYBILLBOARD_DETAILSNEW",
            "result",
        ),
        None,
    ),
    SourceSpec(
        "eastmoney_news",
        "东财个股新闻",
        "新闻",
        "近期",
        "search-api",
        "免费",
        "新闻层",
        "新闻层",
        False,
        "a-stock-data 技能",
        lambda: _check_http("https://search-api-web.eastmoney.com", "eastmoney"),
        None,
    ),
    SourceSpec(
        "cls_telegraph",
        "财联社电报",
        "7×24 快讯",
        "实时",
        "全市场",
        "免费",
        "新闻层",
        "新闻层",
        False,
        "a-stock-data 技能",
        _check_cls,
        None,
    ),
    SourceSpec(
        "cninfo",
        "巨潮资讯 cninfo",
        "公告全文",
        "历史",
        "检索+下载",
        "免费",
        "公告层",
        "公告层",
        False,
        "a-stock-data 技能",
        _check_cninfo,
        None,
    ),
    SourceSpec(
        "sina_finance",
        "新浪财报三表",
        "资产负债表等",
        "季报",
        "quotes.sina.cn",
        "免费",
        "基础数据",
        "基础数据",
        False,
        "a-stock-data 技能",
        lambda: _check_http("https://quotes.sina.cn", "sina"),
        None,
    ),
    SourceSpec(
        "eastmoney_report",
        "东财研报 reportapi",
        "研报+PDF",
        "数年",
        "需分页",
        "免费",
        "研报层",
        "研报层",
        False,
        "a-stock-data 技能",
        lambda: _check_http("https://reportapi.eastmoney.com", "eastmoney"),
        None,
    ),
    SourceSpec(
        "iwencai",
        "同花顺问财",
        "NL 语义检索",
        "—",
        "需 API Key",
        "付费/申请",
        "研报语义",
        "研报层",
        False,
        "a-stock-data 技能",
        None,
        None,
    ),
    SourceSpec(
        "mootdx_finance",
        "mootdx 财务/F10",
        "季报/公司资料",
        "历史季报",
        "TCP",
        "免费",
        "基础数据",
        "基础数据",
        False,
        "a-stock-data 技能",
        _check_mootdx,
        None,
    ),
]

SOURCE_CATALOG: list[SourceSpec] = SOURCE_CATALOG_INTEGRATED + SOURCE_CATALOG_REFERENCE
CATALOG_BY_ID = {s.id: s for s in SOURCE_CATALOG}
