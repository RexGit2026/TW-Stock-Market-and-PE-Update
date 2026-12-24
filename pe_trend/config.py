# -*- coding: utf-8 -*-
"""
台美股 PE 趨勢模組 — 路徑、常數、HTTP 標頭與預設美股對照表
"""

import os
from typing import Dict, Tuple

V11_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PE_TREND_WEB_DIR = os.path.join(V11_BASE_DIR, "pe_trend_web")
PE_TREND_CACHE_DIR = os.path.join(V11_BASE_DIR, "cache", "pe_trend")
WATCHLISTS_PATH = os.path.join(V11_BASE_DIR, "watchlists.json")

START_DATE = "2007-01-01"
FINMIND_API_URL = "https://api.finmindtrade.com/api/v4/data"

STATIC_MIME_MAP: Dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
}

SEC_HEADERS: Dict[str, str] = {
    "User-Agent": "USValuationDashboard/1.0 (contact@example.com)",
    "Accept-Encoding": "gzip, deflate",
}

YAHOO_HEADERS: Dict[str, str] = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "application/json",
}

DEFAULT_US_STOCKS: Dict[str, Tuple[str, str]] = {
    "NVDA":  ("輝達 NVIDIA", "美股 AI晶片/GPU"),
    "AAPL":  ("蘋果 Apple", "美股 消費電子"),
    "MSFT":  ("微軟 Microsoft", "美股 雲端軟體"),
    "AVGO":  ("博通 Broadcom", "美股 網通/ASIC"),
    "AMD":   ("超微 AMD", "美股 CPU/GPU"),
    "QCOM":  ("高通 Qualcomm", "美股 手機SoC"),
    "TXN":   ("德州儀器 TI", "美股 類比IC"),
    "INTC":  ("英特爾 Intel", "美股 IDM/晶圓"),
    "MU":    ("美光 Micron", "美股 記憶體"),
    "GOOGL": ("Alphabet", "美股 雲端/廣告"),
}

EXTENDED_US_NAMES: Dict[str, Tuple[str, str]] = {
    **DEFAULT_US_STOCKS,
    "TSM":   ("台積電 ADR", "美股 晶圓代工"),
    "TSLA":  ("特斯拉 Tesla", "美股 電動車/AI"),
    "META":  ("Meta Platforms", "美股 社群/AI"),
    "AMZN":  ("亞馬遜 Amazon", "美股 雲端/電商"),
    "ASML":  ("艾司摩爾 ASML", "美股 半導體設備"),
    "ARM":   ("安謀 Arm", "美股 矽智財IP"),
    "AMAT":  ("應用材料 AMAT", "美股 半導體設備"),
    "LRCX":  ("科林研發 Lam", "美股 半導體設備"),
    "KLAC":  ("科磊 KLA", "美股 半導體設備"),
    "ORCL":  ("甲骨文 Oracle", "美股 企業軟體"),
    "CRM":   ("Salesforce", "美股 企業軟體"),
    "ADBE":  ("Adobe", "美股 創意軟體"),
    "NFLX":  ("網飛 Netflix", "美股 串流影音"),
    "COST":  ("好市多 Costco", "美股 零售消費"),
    "LLY":   ("禮來 Eli Lilly", "美股 生技製藥"),
}
