# -*- coding: utf-8 -*-
"""
上市櫃試算儀表板 V10 — 個股券商分點買賣超 TOP 15 分析模組
支援上市 TWSE & 上櫃 TPEx，1/3/5/10/20/60 天累計，內建 5 分鐘快取與 HiStock 備援。
Producer : Rex
"""

import datetime
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from constants import HEADERS, TZ_TW, safe_float

_BRANCH_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_BRANCH_CACHE_TTL = 300.0


def _compute_branch_date_window(end_date_str: str, days: int) -> Tuple[str, str, str, str]:
    now_dt = datetime.datetime.now(TZ_TW).date()
    end_dt = now_dt
    s = str(end_date_str or "").strip().replace("/", "-")
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m:
        try:
            end_dt = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            end_dt = now_dt
    while end_dt.weekday() >= 5:
        end_dt -= datetime.timedelta(days=1)

    d_cnt = max(1, min(int(days or 1), 120))
    if d_cnt == 1:
        start_dt = end_dt
    else:
        start_dt = end_dt
        rem = d_cnt - 1
        while rem > 0:
            start_dt -= datetime.timedelta(days=1)
            if start_dt.weekday() < 5:
                rem -= 1

    return (
        start_dt.strftime("%Y-%m-%d"),
        end_dt.strftime("%Y-%m-%d"),
        f"{start_dt.year}-{start_dt.month}-{start_dt.day}",
        f"{end_dt.year}-{end_dt.month}-{end_dt.day}",
    )


def _parse_moneydj_branch_html(html_text: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    date_range_str = ""
    m_rng = re.search(r"(\d{4}/\d{1,2}/\d{1,2}\s*[~～-]\s*\d{4}/\d{1,2}/\d{1,2})", html_text)
    if m_rng:
        date_range_str = m_rng.group(1).strip()

    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, flags=re.IGNORECASE | re.DOTALL)
    buy_list: List[Dict[str, Any]] = []
    sell_list: List[Dict[str, Any]] = []

    def _clean_cell(c_html: str) -> str:
        t = re.sub(r"<[^>]+>", "", c_html)
        return t.replace("&nbsp;", " ").replace(",", "").replace("%", "").strip()

    skip_words = ("券商", "分點", "合計", "買超", "賣超", "總計")
    for r_html in rows:
        cells_raw = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r_html, flags=re.IGNORECASE | re.DOTALL)
        if len(cells_raw) < 5:
            continue
        cells = [_clean_cell(c) for c in cells_raw]

        if len(cells) >= 10:
            b_name, b_buy, b_sell, b_net, b_pct = (
                cells[0], safe_float(cells[1]), safe_float(cells[2]), safe_float(cells[3]), safe_float(cells[4])
            )
            if b_name and not any(k in b_name for k in skip_words) and b_buy is not None and b_sell is not None and b_net is not None and b_net > 0:
                buy_list.append({
                    "branch": b_name,
                    "buy_lots": round(b_buy, 0),
                    "sell_lots": round(b_sell, 0),
                    "net_lots": round(b_net, 0),
                    "pct": round(abs(b_pct or 0.0), 2),
                })

            s_name, s_buy, s_sell, s_net, s_pct = (
                cells[5], safe_float(cells[6]), safe_float(cells[7]), safe_float(cells[8]), safe_float(cells[9])
            )
            if s_name and not any(k in s_name for k in skip_words) and s_buy is not None and s_sell is not None and s_net is not None and s_net != 0:
                sell_list.append({
                    "branch": s_name,
                    "buy_lots": round(s_buy, 0),
                    "sell_lots": round(s_sell, 0),
                    "net_lots": -abs(round(s_net, 0)),
                    "pct": round(abs(s_pct or 0.0), 2),
                })
        else:
            name, b_v, s_v, n_v, p_v = (
                cells[0], safe_float(cells[1]), safe_float(cells[2]), safe_float(cells[3]), safe_float(cells[4])
            )
            if name and not any(k in name for k in skip_words) and b_v is not None and s_v is not None and n_v is not None:
                item = {
                    "branch": name,
                    "buy_lots": round(b_v, 0),
                    "sell_lots": round(s_v, 0),
                    "net_lots": round(n_v, 0),
                    "pct": round(abs(p_v or 0.0), 2),
                }
                if n_v > 0:
                    buy_list.append(item)
                elif n_v < 0:
                    sell_list.append(item)

    buy_list.sort(key=lambda x: x["net_lots"], reverse=True)
    sell_list.sort(key=lambda x: x["net_lots"])
    return buy_list[:15], sell_list[:15], date_range_str


def _fetch_histock_branch_fallback(code: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    url = f"https://histock.tw/stock/branch.aspx?no={code}"
    resp = requests.get(url, headers=HEADERS, timeout=12, verify=False)
    if resp.status_code != 200:
        return [], [], ""
    html_text = resp.text
    m_d = re.search(r"(\d{4}/\d{2}/\d{2})", html_text)
    date_str = m_d.group(1) if m_d else ""
    buy_list, sell_list, _ = _parse_moneydj_branch_html(html_text)
    return buy_list, sell_list, date_str


def fetch_stock_branch_analysis(
    code: str,
    date_str: str = "",
    days: int = 1,
    stock_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    clean_code = str(code or "").strip()
    if not clean_code:
        return {"status": "error", "message": "請輸入有效的股票代號"}

    d_days = max(1, min(int(days or 1), 120))
    start_iso, end_iso, start_mdj, end_mdj = _compute_branch_date_window(date_str, d_days)
    cache_key = f"{clean_code}_{end_iso}_{d_days}"

    now_ts = time.time()
    cached = _BRANCH_CACHE.get(cache_key)
    if cached and (now_ts - cached[0]) < _BRANCH_CACHE_TTL:
        return cached[1]

    meta = dict(stock_meta or {})
    stock_name = str(meta.get("name") or clean_code).strip()
    market_name = str(meta.get("market") or "上市").strip()
    price = float(meta.get("price") or 0.0)
    prev_p = float(meta.get("prev_p") or price or 0.0)
    vol_lots = float(meta.get("vol") or 0.0)
    change_p = round(price - prev_p, 2) if (price > 0 and prev_p > 0) else 0.0
    change_pct = round((change_p / prev_p) * 100.0, 2) if prev_p > 0 else 0.0

    buy_top15: List[Dict[str, Any]] = []
    sell_top15: List[Dict[str, Any]] = []
    reported_range = f"{start_iso.replace('-', '/')} ~ {end_iso.replace('-', '/')}"
    source_used = ""

    mirrors = [
        f"https://fubon-ebrokerdj.fbs.com.tw/z/zc/zco/zco.djhtm?a={clean_code}&e={start_mdj}&f={end_mdj}",
        f"https://just2.entrust.com.tw/z/zc/zco/zco.djhtm?a={clean_code}&e={start_mdj}&f={end_mdj}",
        f"https://kgieworld.moneydj.com/z/zc/zco/zco.djhtm?a={clean_code}&e={start_mdj}&f={end_mdj}",
        f"https://www.moneydj.com/z/zc/zco/zco.djhtm?a={clean_code}&e={start_mdj}&f={end_mdj}",
    ]
    for m_url in mirrors:
        try:
            resp = requests.get(m_url, headers=HEADERS, timeout=10, verify=False)
            if resp.status_code == 200 and len(resp.content) > 1000:
                txt_cp950 = resp.content.decode("cp950", errors="ignore")
                txt_utf8 = resp.content.decode("utf-8", errors="ignore")
                txt = txt_cp950 if ("買超" in txt_cp950 or "券商" in txt_cp950) else txt_utf8
                b_l, s_l, rng_s = _parse_moneydj_branch_html(txt)
                if len(b_l) >= 3 or len(s_l) >= 3:
                    buy_top15, sell_top15 = b_l, s_l
                    if rng_s:
                        reported_range = rng_s
                    source_used = "TWSE/TPEx 券商分點日報"
                    break
        except Exception:
            continue

    if not buy_top15 and not sell_top15:
        try:
            b_l, s_l, d_s = _fetch_histock_branch_fallback(clean_code)
            if len(b_l) >= 3 or len(s_l) >= 3:
                buy_top15, sell_top15 = b_l, s_l
                if d_s:
                    reported_range = d_s
                source_used = "HiStock 分點備援"
        except Exception:
            pass

    if not buy_top15 and not sell_top15:
        return {
            "status": "error",
            "message": f"查無 {clean_code}（{end_iso}，累計 {d_days} 天）之券商分點買賣超明細（可能為非交易日或尚未公布盤後分點資料）",
        }

    if vol_lots <= 0 and buy_top15 and buy_top15[0].get("pct", 0) > 0:
        vol_lots = round(buy_top15[0]["net_lots"] / (buy_top15[0]["pct"] / 100.0), 0)
    elif vol_lots > 0:
        for item in buy_top15:
            if item.get("pct", 0) <= 0:
                item["pct"] = round((item["net_lots"] / vol_lots) * 100.0, 2)
        for item in sell_top15:
            if item.get("pct", 0) <= 0:
                item["pct"] = round((abs(item["net_lots"]) / vol_lots) * 100.0, 2)

    unit_factor_wan = (price * 0.1) if price > 0 else 0.0
    for item in buy_top15 + sell_top15:
        item["buy_amt_wan"] = round(item["buy_lots"] * unit_factor_wan, 1)
        item["sell_amt_wan"] = round(item["sell_lots"] * unit_factor_wan, 1)
        item["net_amt_wan"] = round(item["net_lots"] * unit_factor_wan, 1)

    top15_buy_lots = round(sum(x["net_lots"] for x in buy_top15), 0)
    top15_sell_lots = round(sum(x["net_lots"] for x in sell_top15), 0)
    net_diff_lots = round(top15_buy_lots + top15_sell_lots, 0)

    period_vol_lots = vol_lots
    if buy_top15 and buy_top15[0].get("pct", 0) > 0:
        est_vol = round(buy_top15[0]["net_lots"] / (buy_top15[0]["pct"] / 100.0), 0)
        if est_vol > period_vol_lots or d_days > 1:
            period_vol_lots = est_vol

    concentration_pct = round((net_diff_lots / period_vol_lots) * 100.0, 2) if period_vol_lots > 0 else 0.0

    result_obj = {
        "status": "ok",
        "code": clean_code,
        "name": stock_name,
        "market": market_name,
        "date": end_iso,
        "days": d_days,
        "date_range": reported_range,
        "source": source_used,
        "price": price,
        "prev_p": prev_p,
        "change": change_p,
        "change_pct": change_pct,
        "vol_lots": period_vol_lots,
        "top15_buy_lots": top15_buy_lots,
        "top15_sell_lots": top15_sell_lots,
        "net_diff_lots": net_diff_lots,
        "top15_buy_amt_wan": round(top15_buy_lots * unit_factor_wan, 1),
        "top15_sell_amt_wan": round(top15_sell_lots * unit_factor_wan, 1),
        "net_diff_amt_wan": round(net_diff_lots * unit_factor_wan, 1),
        "concentration_pct": concentration_pct,
        "buy_branches": buy_top15,
        "sell_branches": sell_top15,
    }
    _BRANCH_CACHE[cache_key] = (now_ts, result_obj)
    return result_obj
