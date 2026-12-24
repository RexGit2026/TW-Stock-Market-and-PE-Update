# -*- coding: utf-8 -*-
"""
上市櫃試算儀表板 V11 — 共用常數、台股漲跌停計算與基礎工具
Producer : Rex
"""

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TZ_TW = timezone(timedelta(hours=8))
DEFAULT_PORT = 8765
HISTORY_MAX_POINTS = 600
APP_VERSION = "v11_etf_ui_risk"

# 證交所 / 櫃買中心標準產業代碼對照表
INDUSTRY_CODE_MAP: Dict[str, str] = {
    "01": "水泥工業", "02": "食品工業", "03": "塑膠工業", "04": "紡織纖維",
    "05": "電機機械", "06": "電器電纜", "07": "化學生技醫療", "08": "玻璃陶瓷",
    "09": "造紙工業", "10": "鋼鐵工業", "11": "橡膠工業", "12": "汽車工業",
    "13": "電子工業", "14": "建材營造", "15": "航運業", "16": "觀光餐旅",
    "17": "金融保險", "18": "貿易百貨", "19": "綜合", "20": "其他",
    "21": "化學工業", "22": "生技醫療", "23": "油電燃氣", "24": "半導體",
    "25": "電腦及週邊設備", "26": "光電", "27": "通信網路", "28": "電子零組件",
    "29": "電子通路", "30": "資訊服務", "31": "其他電子", "32": "文化創意",
    "33": "農業科技", "34": "電子商務", "35": "綠能環保", "36": "數位雲端",
    "37": "運動休閒", "38": "居家生活", "39": "其他", "80": "管理股票",
}

# 13 個漲跌幅區間定義：(key, UI顯示標籤, Excel對照鍵, 說明, 方向)
INTERVAL_DEFS: List[Tuple[str, str, str, str, str]] = [
    ("limit_down", "跌停", "跌停", "觸及當日跌停價（含跌逾10%）", "down"),
    ("m10_m8", "-10% ~ -8%", "-10%~-8%", "-10% < 漲跌幅 <= -8%（非跌停）", "down"),
    ("m8_m6", "-8% ~ -6%", "-8%~-6%", "-8% < 漲跌幅 <= -6%", "down"),
    ("m6_m4", "-6% ~ -4%", "-6%~-4%", "-6% < 漲跌幅 <= -4%", "down"),
    ("m4_m2", "-4% ~ -2%", "-4%~-2%", "-4% < 漲跌幅 <= -2%", "down"),
    ("m2_0", "-2% ~ 0%", "-2%~0%", "-2% < 漲跌幅 < 0%", "down"),
    ("flat", "平盤 (0%)", "平盤(0%)", "漲跌幅 = 0.00%", "flat"),
    ("0_p2", "0% ~ +2%", "0%~+2%", "0% < 漲跌幅 < +2%", "up"),
    ("p2_p4", "+2% ~ +4%", "+2%~+4%", "+2% <= 漲跌幅 < +4%", "up"),
    ("p4_p6", "+4% ~ +6%", "+4%~+6%", "+4% <= 漲跌幅 < +6%", "up"),
    ("p6_p8", "+6% ~ +8%", "+6%~+8%", "+6% <= 漲跌幅 < +8%", "up"),
    ("p8_p10", "+8% ~ +10%", "+8%~+10%", "+8% <= 漲跌幅 < +10%（非漲停）", "up"),
    ("limit_up", "漲停", "漲停", "觸及當日漲停價（含漲逾10%）", "up"),
]

INTERVAL_KEY_TO_EXCEL: Dict[str, str] = {k: ex_k for k, _, ex_k, _, _ in INTERVAL_DEFS}

HEADERS: Dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
}


def now_tw() -> datetime:
    return datetime.now(TZ_TW)


def is_tw_trading_hours(dt: Optional[datetime] = None) -> bool:
    """判斷目前是否位於台股一般交易時段（週一至週五 08:55 ~ 13:36）。"""
    t = dt or now_tw()
    if t.weekday() >= 5:
        return False
    hm = t.hour * 100 + t.minute
    return 855 <= hm <= 1336


def safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        return None if (math.isnan(v) or math.isinf(v)) else v
    s = (
        str(val)
        .strip()
        .replace(",", "")
        .replace("%", "")
        .replace("新台幣", "")
        .replace("NT$", "")
        .replace("元", "")
        .replace("股", "")
        .replace("＋", "+")
        .replace("－", "-")
        .replace("—", "-")
        .strip()
    )
    if s.startswith("X"):
        s = s[1:].strip()
    if not s or s in ("--", "-", "---", "N/A", "nan", "None", "除息", "除權", "除權息"):
        return None
    try:
        v = float(s)
        return None if (math.isnan(v) or math.isinf(v)) else v
    except ValueError:
        return None


def is_common_stock(code: str) -> bool:
    """篩選台灣上市/上櫃普通股（4碼數字且非 0 開頭，排除 ETF/權證/特別股/TDR）。"""
    return bool(re.match(r"^[1-9][0-9]{3}$", str(code or "").strip()))


def normalize_industry(raw_ind: Any) -> str:
    s = str(raw_ind or "").strip()
    if not s:
        return "其他"
    if s in INDUSTRY_CODE_MAP.values():
        return s
    code2 = s.zfill(2) if s.isdigit() and len(s) <= 2 else ""
    if code2 and code2 in INDUSTRY_CODE_MAP:
        return INDUSTRY_CODE_MAP[code2]
    for prefix in ("上市", "上櫃"):
        if s.startswith(prefix) and len(s) > len(prefix):
            s = s[len(prefix):].strip()
    return s or "其他"


def parse_roc_or_iso_date(d_str: Any) -> str:
    s = str(d_str or "").strip()
    m = re.match(r"^(\d{3})[/\-](\d{1,2})[/\-](\d{1,2})$", s)
    if m:
        y = int(m.group(1)) + 1911
        return f"{y:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m_roc7 = re.match(r"^(\d{3})(\d{2})(\d{2})$", s)
    if m_roc7:
        y = int(m_roc7.group(1)) + 1911
        return f"{y:04d}-{m_roc7.group(2)}-{m_roc7.group(3)}"
    m2 = re.match(r"^(\d{4})[/\-]?(\d{2})[/\-]?(\d{2})$", s)
    if m2:
        return f"{m2.group(1)}-{m2.group(2)}-{m2.group(3)}"
    return s


def get_tick_size(price: float) -> float:
    if price < 10:
        return 0.01
    if price < 50:
        return 0.05
    if price < 100:
        return 0.10
    if price < 500:
        return 0.50
    if price < 1000:
        return 1.00
    return 5.00


def calc_limit_prices(prev_close: float) -> Tuple[Optional[float], Optional[float]]:
    """依台股 Tick Size 計算當日參考跌停價與漲停價。"""
    if prev_close <= 0:
        return None, None
    raw_up = prev_close * 1.10
    tick_up = get_tick_size(raw_up)
    limit_up = math.floor((raw_up + 1e-9) / tick_up) * tick_up
    tick_up2 = get_tick_size(limit_up)
    if tick_up2 < tick_up:
        limit_up = math.floor((raw_up + 1e-9) / tick_up2) * tick_up2

    raw_down = max(0.01, prev_close * 0.90)
    tick_down = get_tick_size(raw_down)
    limit_down = math.ceil((raw_down - 1e-9) / tick_down) * tick_down
    return round(limit_down, 4), round(limit_up, 4)


def classify_interval(
    price: float,
    prev_close: float,
    limit_down: Optional[float] = None,
    limit_up: Optional[float] = None,
) -> Tuple[Optional[str], Optional[float]]:
    """判定個股所屬漲跌幅區間（優先採用交易所官方即時回傳的漲跌停價，輔以 Tick Size 計算）。"""
    if price is None or prev_close is None or price <= 0 or prev_close <= 0:
        return None, None
    pct = (price - prev_close) / prev_close * 100.0

    eff_down = limit_down if (limit_down and limit_down > 0) else None
    eff_up = limit_up if (limit_up and limit_up > 0) else None
    if eff_down is None or eff_up is None:
        calc_down, calc_up = calc_limit_prices(prev_close)
        if eff_down is None:
            eff_down = calc_down
        if eff_up is None:
            eff_up = calc_up

    if eff_down is not None and price <= eff_down + 1e-6:
        return "limit_down", pct
    if eff_up is not None and price >= eff_up - 1e-6:
        return "limit_up", pct
    if pct == 0.0 or abs(price - prev_close) < 1e-6:
        return "flat", 0.0
    if -10.0 < pct <= -8.0:
        return "m10_m8", pct
    if -8.0 < pct <= -6.0:
        return "m8_m6", pct
    if -6.0 < pct <= -4.0:
        return "m6_m4", pct
    if -4.0 < pct <= -2.0:
        return "m4_m2", pct
    if -2.0 < pct < 0.0:
        return "m2_0", pct
    if 0.0 < pct < 2.0:
        return "0_p2", pct
    if 2.0 <= pct < 4.0:
        return "p2_p4", pct
    if 4.0 <= pct < 6.0:
        return "p4_p6", pct
    if 6.0 <= pct < 8.0:
        return "p6_p8", pct
    if 8.0 <= pct < 10.0:
        return "p8_p10", pct
    return ("limit_up" if pct > 0 else "limit_down"), pct


def fetch_json_safe(
    url: str,
    timeout: float = 15.0,
    headers: Optional[Dict[str, str]] = None,
    session: Optional[requests.Session] = None,
) -> Any:
    """安全抓取 JSON（優先 verify=True，遇到 SSL 憑證問題自動 fallback verify=False）。"""
    hdrs = headers or HEADERS
    getter = session.get if session is not None else requests.get
    try:
        r = getter(url, headers=hdrs, timeout=timeout, verify=True)
        r.raise_for_status()
        return r.json()
    except requests.exceptions.SSLError:
        r = getter(url, headers=hdrs, timeout=timeout, verify=False)
        r.raise_for_status()
        return r.json()


def make_stock_record(
    market: str,
    code: str,
    name: str = "",
    industry: str = "其他",
    shares: float = 0.0,
    price: float = 0.0,
    prev_p: float = 0.0,
    **kwargs: Any,
) -> Dict[str, Any]:
    """建立符合 V11 統一規格的個股資料字典（新增 cash_div, div_period, hv_1y, hv_60d）。"""
    return {
        "market": market,
        "code": str(code).strip(),
        "name": str(name or "").strip(),
        "industry": normalize_industry(industry),
        "shares": float(shares or 0.0),
        "price": float(price or 0.0),
        "prev_p": float(prev_p or 0.0),
        "limit_up": float(kwargs.get("limit_up") or 0.0),
        "limit_down": float(kwargs.get("limit_down") or 0.0),
        "vol": float(kwargs.get("vol") or 0.0),
        "amount_yi": float(kwargs.get("amount_yi") or 0.0),
        "trade_time": str(kwargs.get("trade_time") or ""),
        "avg_p": kwargs.get("avg_p"),
        "rev_m": str(kwargs.get("rev_m") or ""),
        "rev": kwargs.get("rev"),
        "rev_mom": kwargs.get("rev_mom"),
        "rev_yoy": kwargs.get("rev_yoy"),
        "gm": kwargs.get("gm"),
        "opm": kwargs.get("opm"),
        "fin_q": str(kwargs.get("fin_q") or ""),
        "eps_q": float(kwargs.get("eps_q") or 0.0),
        "eps_acc": kwargs.get("eps_acc"),
        "eps_4q": float(kwargs.get("eps_4q") or 0.0),
        "cash_div": kwargs.get("cash_div"),
        "div_period": str(kwargs.get("div_period") or ""),
        "div_y": kwargs.get("div_y"),
        "hv_1y": kwargs.get("hv_1y"),
        "hv_60d": kwargs.get("hv_60d"),
        "beta": kwargs.get("beta"),
        "sim_p": kwargs.get("sim_p"),
        "custom_ntm_eps": kwargs.get("custom_ntm_eps"),
    }


def make_empty_indices(ref_date: str = "") -> Dict[str, Any]:
    return {
        "date": ref_date or now_tw().strftime("%Y-%m-%d"),
        "twse_index": 0.0,
        "twse_change": 0.0,
        "twse_prev_index": 0.0,
        "twse_pct": 0.0,
        "twse_amount_yi": 0.0,
        "tpex_index": 0.0,
        "tpex_change": 0.0,
        "tpex_prev_index": 0.0,
        "tpex_pct": 0.0,
        "tpex_amount_yi": 0.0,
    }
