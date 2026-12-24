# -*- coding: utf-8 -*-
"""
上市櫃試算儀表板 V11 — 基本面分層快取、股利彙總與官方盤後資料擷取引擎
新增：
  1. TWSE t187ap45_L & MOPS t187ap45_O.csv 現金股利抓取：
     - 合併「盈餘分配現金 + 法定盈餘公積現金 + 資本公積現金」
     - 自動偵測季配／半年配／年配：季配自動加總最近 4 季、半年配加總最近 2 期，並標註股利期別
  2. 整合 risk_metrics.py（每日快取 HV(1Y)、HV(60D)、分市場 Beta(1Y)）
Producer : Rex
"""

import io
import json
import os
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests

from constants import (
    HEADERS,
    fetch_json_safe,
    is_common_stock,
    make_empty_indices,
    make_stock_record,
    normalize_industry,
    now_tw,
    parse_roc_or_iso_date,
    safe_float,
)
from risk_metrics import apply_risk_metrics, fetch_or_load_risk_metrics

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "cache")
FUND_CACHE_PATH = os.path.join(CACHE_DIR, "fundamentals_cache.json")
SHARES_CACHE_PATH = os.path.join(CACHE_DIR, "shares_industry_cache.json")


def _ensure_cache_dir() -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)


def _extract_par_value(row: Dict[str, Any]) -> float:
    for k, v in row.items():
        ks = str(k)
        if "面額" in ks or "ParValue" in ks:
            m = re.search(r"([0-9]+(?:\.[0-9]+)?)", str(v or ""))
            if m:
                pv = safe_float(m.group(1))
                if pv and 0.01 <= pv <= 1000:
                    return pv
    return 10.0


def _extract_shares_from_row(row: Dict[str, Any]) -> float:
    direct_keys = (
        "已發行普通股數或TDR原股發行股數",
        "已發行普通股數或TDR原股發行股數(股)",
        "已發行普通股數",
        "IssueShares",
        "IssuedCommonStockShares",
        "IssuedCommonStockSharesorTDR",
        "IssuedShares",
        "CommonStockShares",
    )
    for k in direct_keys:
        if k in row:
            val = safe_float(row.get(k))
            if val and val > 0:
                return val
    for k, v in row.items():
        ks = str(k)
        if ("已發行普通股" in ks or "IssuedCommonStock" in ks) and "私募" not in ks:
            val = safe_float(v)
            if val and val > 0:
                return val

    par_val = _extract_par_value(row)
    cap_keys = (
        "實收資本額",
        "實收資本額(元)",
        "Paidin.Capital.NTDollars",
        "PaidInCapital",
        "PaidinCapital",
        "Capital",
        "股本",
    )
    for ck in cap_keys:
        if ck in row:
            cap = safe_float(row.get(ck))
            if cap and cap > 0:
                return (cap / par_val) if cap > 1e6 else (cap * 1000.0 / par_val)
    for k, v in row.items():
        ks = str(k)
        if "實收資本額" in ks or "PaidInCapital" in ks or "PaidinCapital" in ks or "Paidin.Capital" in ks:
            cap = safe_float(v)
            if cap and cap > 0:
                return (cap / par_val) if cap > 1e6 else (cap * 1000.0 / par_val)
    return 0.0


def _extract_income_fields(row: Dict[str, Any]) -> Tuple[str, str, Optional[float]]:
    yr = ""
    qt = ""
    eps_val: Optional[float] = None

    for yk in ("Year", "年度", "ReportingYear", "DataYear", "會計年度", "資料年度"):
        if yk in row and str(row.get(yk) or "").strip():
            yr = str(row.get(yk)).strip()
            break
    if not yr:
        for k, v in row.items():
            ks = str(k)
            if ("Year" in ks or "年度" in ks) and "YoY" not in ks and "去年" not in ks:
                s = str(v or "").strip()
                if s:
                    yr = s
                    break

    for qk in ("Quarter", "季別", "Season", "ReportingQuarter", "期別", "季"):
        if qk in row and str(row.get(qk) or "").strip():
            qt = str(row.get(qk)).strip()
            break
    if not qt:
        for k, v in row.items():
            ks = str(k)
            if "Quarter" in ks or "Season" in ks or "季別" in ks or "期別" in ks:
                s = str(v or "").strip()
                if s:
                    qt = s
                    break

    if qt:
        m_q = re.search(r"([1-4])", qt)
        if m_q:
            qt = m_q.group(1)

    for ek in ("BasicEarningsPerShare", "基本每股盈餘（元）", "基本每股盈餘(元)", "基本每股盈餘"):
        if ek in row:
            eps_val = safe_float(row.get(ek))
            if eps_val is not None:
                break
    if eps_val is None:
        for k, v in row.items():
            ks = str(k)
            if "BasicEarningsPerShare" in ks or "基本每股盈餘" in ks:
                eps_val = safe_float(v)
                if eps_val is not None:
                    break

    return yr, qt, eps_val


def _parse_roc7_date(s: str) -> Optional[date]:
    m = re.match(r"^(\d{3})(\d{2})(\d{2})$", str(s or "").strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _parse_period_span_days(period_str: str) -> Optional[int]:
    """解析股利所屬期間如 '1140101~1141231' 回傳天數。"""
    s = str(period_str or "").strip()
    parts = re.split(r"[~～\-]", s)
    if len(parts) == 2:
        d1 = _parse_roc7_date(parts[0].strip())
        d2 = _parse_roc7_date(parts[1].strip())
        if d1 and d2 and d2 >= d1:
            return (d2 - d1).days + 1
    return None


def _aggregate_dividend_rows(rows: List[Dict[str, Any]]) -> Dict[str, Tuple[float, str]]:
    """
    彙總 t187ap45 股利分派資料：
    - 季配：去重後加總最近 4 季現金股利
    - 半年配：去重後加總最近 2 期現金股利
    - 年配：取最新年度現金股利
    回傳 {code: (cash_div_ntd, div_period_label)}。
    """
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        raw_c = str(row.get("公司代號") or "").strip()
        if raw_c.endswith(".0"):
            raw_c = raw_c[:-2]
        if not is_common_stock(raw_c):
            continue
        yr_raw = safe_float(row.get("股利年度"))
        if not yr_raw or yr_raw <= 0:
            continue
        yr = int(yr_raw)
        freq_str = str(row.get("股利所屬年(季)度") or "").strip()
        period_str = str(row.get("股利所屬期間") or "").strip()
        p_raw = str(row.get("期別") or "1").strip()
        if p_raw.endswith(".0"):
            p_raw = p_raw[:-2]
        p_num = int(safe_float(p_raw) or 1)
        span_days = _parse_period_span_days(period_str)
        board_dt = str(row.get("董事會（擬議）股利分派日") or "").strip()
        if board_dt.endswith(".0"):
            board_dt = board_dt[:-2]
        rep_dt = str(row.get("出表日期") or "").strip()
        if rep_dt.endswith(".0"):
            rep_dt = rep_dt[:-2]
        status_str = str(row.get("決議（擬議）進度") or "").strip()
        # 股東會確認優先於董事會擬議
        status_rank = 2 if ("確認" in status_str or "通過" in status_str) else 1

        c1 = safe_float(row.get("股東配發-盈餘分配之現金股利(元/股)")) or 0.0
        c2 = safe_float(row.get("股東配發-法定盈餘公積發放之現金(元/股)")) or 0.0
        c3 = safe_float(row.get("股東配發-資本公積發放之現金(元/股)")) or 0.0
        cash_total = round(c1 + c2 + c3, 6)

        # 偵測配息頻率：Q / H / Y
        if "季" in freq_str or (span_days is not None and span_days <= 105):
            freq = "Q"
            # 若為第 1..4 季，優先從期間推算季別
            sub_idx = p_num if 1 <= p_num <= 4 else 1
            if "1" in freq_str and "Q" in freq_str.upper():
                sub_idx = 1
            elif span_days is not None and "~" in period_str:
                d_end = _parse_roc7_date(period_str.split("~")[1].strip())
                if d_end:
                    sub_idx = (d_end.month - 1) // 3 + 1
                    yr = d_end.year - 1911
        elif "半" in freq_str or (span_days is not None and 120 <= span_days <= 215):
            freq = "H"
            sub_idx = 1 if ("上" in freq_str or p_num == 1) else 2
            if span_days is not None and "~" in period_str:
                d_end = _parse_roc7_date(period_str.split("~")[1].strip())
                if d_end:
                    sub_idx = 1 if d_end.month <= 6 else 2
                    yr = d_end.year - 1911
        else:
            freq = "Y"
            sub_idx = 1

        grouped[raw_c].append({
            "yr": yr,
            "sub": sub_idx,
            "freq": freq,
            "cash": cash_total,
            "status_rank": status_rank,
            "board_dt": board_dt,
            "rep_dt": rep_dt,
        })

    result: Dict[str, Tuple[float, str]] = {}
    for code, items in grouped.items():
        # 按最新期間決定該公司現行配息頻率
        items.sort(key=lambda x: (x["yr"], x["sub"], x["board_dt"], x["status_rank"], x["rep_dt"]), reverse=True)
        main_freq = items[0]["freq"]

        # 去重同一 (yr, sub)
        dedup: Dict[Tuple[int, int], Dict[str, Any]] = {}
        for it in items:
            if it["freq"] != main_freq:
                continue
            k = (it["yr"], it["sub"])
            prev = dedup.get(k)
            if prev is None or (it["status_rank"], it["board_dt"], it["rep_dt"]) > (prev["status_rank"], prev["board_dt"], prev["rep_dt"]):
                dedup[k] = it

        ordered = sorted(dedup.values(), key=lambda x: (x["yr"], x["sub"]), reverse=True)
        if not ordered:
            continue

        if main_freq == "Q":
            top = ordered[:4]
            total_cash = round(sum(x["cash"] for x in top), 4)
            oldest, newest = top[-1], top[0]
            if len(top) == 1:
                lbl = f"{newest['yr']}Q{newest['sub']}"
            elif oldest["yr"] == newest["yr"]:
                lbl = f"{newest['yr']}Q{oldest['sub']}~Q{newest['sub']}(近{len(top)}季)"
            else:
                lbl = f"{oldest['yr']}Q{oldest['sub']}~{newest['yr']}Q{newest['sub']}(近{len(top)}季)"
            result[code] = (total_cash, lbl)
        elif main_freq == "H":
            top = ordered[:2]
            total_cash = round(sum(x["cash"] for x in top), 4)
            oldest, newest = top[-1], top[0]
            tag = lambda x: f"{x['yr']}{'上' if x['sub'] == 1 else '下'}"
            if len(top) == 1:
                lbl = f"{tag(newest)}(半年)"
            elif oldest["yr"] == newest["yr"]:
                lbl = f"{newest['yr']}上下半年(近2期)"
            else:
                lbl = f"{tag(oldest)}~{tag(newest)}(近2期)"
            result[code] = (total_cash, lbl)
        else:
            newest = ordered[0]
            result[code] = (round(newest["cash"], 4), f"{newest['yr']}年度")

    return result


def load_shares_industry_cache() -> Dict[str, Dict[str, Any]]:
    cache: Dict[str, Dict[str, Any]] = {}
    if os.path.exists(SHARES_CACHE_PATH):
        try:
            with open(SHARES_CACHE_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                cache.update(raw)
        except Exception:
            pass

    parent_dir = os.path.dirname(BASE_DIR)
    for sib in ("上市櫃試算儀表板 V10", "上市櫃試算儀表板 V9"):
        p = os.path.join(parent_dir, sib, "cache", "shares_industry_cache.json")
        if not os.path.exists(p):
            p = os.path.join(parent_dir, sib, "shares_industry_cache.json")
        if len(cache) < 1200 and os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        if isinstance(v, dict) and (safe_float(v.get("shares")) or 0) > 0:
                            if k not in cache or (safe_float(cache[k].get("shares")) or 0) <= 0:
                                cache[k] = {
                                    "shares": float(v["shares"]),
                                    "industry": normalize_industry(v.get("industry")),
                                    "name": str(v.get("name") or ""),
                                }
            except Exception:
                pass
    return cache


def save_shares_industry_cache(records: List[Dict[str, Any]]) -> None:
    _ensure_cache_dir()
    cache = load_shares_industry_cache()
    updated = False
    for r in records:
        mkt = str(r.get("market") or "").strip()
        code = str(r.get("code") or "").strip()
        sh = safe_float(r.get("shares")) or 0.0
        if mkt and code and sh > 0:
            key = f"{mkt}_{code}"
            prev = cache.get(key) or {}
            ind = normalize_industry(r.get("industry") or prev.get("industry") or "其他")
            nm = str(r.get("name") or prev.get("name") or "")
            if sh != prev.get("shares") or ind != prev.get("industry") or (nm and nm != prev.get("name")):
                cache[key] = {"shares": sh, "industry": ind, "name": nm}
                updated = True
    if updated or not os.path.exists(SHARES_CACHE_PATH):
        try:
            with open(SHARES_CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False)
        except Exception:
            pass


def fetch_eod_indices() -> Dict[str, Any]:
    res = make_empty_indices()
    twse_idx: Optional[float] = None
    twse_chg: Optional[float] = None
    twse_date = ""
    twse_amt_yi = 0.0
    tpex_idx: Optional[float] = None
    tpex_chg: Optional[float] = None
    tpex_date = ""

    try:
        mi = fetch_json_safe(
            "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?response=json&type=IND",
            timeout=12,
        )
        if isinstance(mi, dict):
            raw_d = mi.get("date", "")
            for tbl in mi.get("tables", []):
                for row in tbl.get("data", []):
                    if len(row) >= 4 and "發行量加權股價指數" in str(row[0]):
                        c_val = safe_float(row[1])
                        dir_html = str(row[2])
                        diff_val = safe_float(row[3])
                        if c_val and c_val > 1000:
                            twse_idx = c_val
                            twse_date = parse_roc_or_iso_date(raw_d)
                            if diff_val is not None:
                                sign = -1.0 if ("-" in dir_html or "green" in dir_html.lower()) else 1.0
                                twse_chg = round(sign * abs(diff_val), 2)
                            break
                if twse_idx:
                    break
    except Exception:
        pass

    if twse_idx is None:
        try:
            fmt_list = fetch_json_safe("https://openapi.twse.com.tw/v1/exchangeReport/FMTQIK", timeout=12)
            if isinstance(fmt_list, list) and fmt_list:
                last_row = fmt_list[-1]
                c_val = safe_float(last_row.get("TAIEX"))
                chg_val = safe_float(last_row.get("Change"))
                tv = safe_float(last_row.get("TradeValue"))
                if c_val and c_val > 1000:
                    twse_idx = c_val
                    twse_chg = chg_val
                    twse_date = parse_roc_or_iso_date(last_row.get("Date", ""))
                    if tv and tv > 0:
                        twse_amt_yi = round(tv / 1e8, 2)
        except Exception:
            pass

    try:
        tpex_list = fetch_json_safe("https://www.tpex.org.tw/openapi/v1/tpex_index", timeout=12)
        if isinstance(tpex_list, list) and tpex_list:
            last_row = tpex_list[-1]
            c_val = safe_float(last_row.get("Close", last_row.get("收盤指數")))
            chg_val = safe_float(last_row.get("Change", last_row.get("NetChange", last_row.get("漲跌"))))
            if c_val and c_val > 50:
                tpex_idx = c_val
                tpex_date = parse_roc_or_iso_date(last_row.get("Date", last_row.get("日期", "")))
                if chg_val is not None:
                    tpex_chg = chg_val
                elif len(tpex_list) >= 2:
                    prev_c = safe_float(tpex_list[-2].get("Close", tpex_list[-2].get("收盤指數")))
                    if prev_c and prev_c > 50:
                        tpex_chg = round(c_val - prev_c, 2)
    except Exception:
        pass

    if twse_idx:
        chg = twse_chg or 0.0
        prev = round(twse_idx - chg, 2)
        res["twse_index"] = round(twse_idx, 2)
        res["twse_change"] = round(chg, 2)
        res["twse_prev_index"] = prev
        res["twse_pct"] = round((chg / prev * 100.0) if prev > 0 else 0.0, 2)
        res["twse_amount_yi"] = twse_amt_yi
    if tpex_idx:
        chg = tpex_chg or 0.0
        prev = round(tpex_idx - chg, 2)
        res["tpex_index"] = round(tpex_idx, 2)
        res["tpex_change"] = round(chg, 2)
        res["tpex_prev_index"] = prev
        res["tpex_pct"] = round((chg / prev * 100.0) if prev > 0 else 0.0, 2)

    res["date"] = twse_date or tpex_date or now_tw().strftime("%Y-%m-%d")
    return res


def _safe_fetch_list(url: str, timeout: float = 15.0) -> List[Dict[str, Any]]:
    try:
        data = fetch_json_safe(url, timeout=timeout)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _safe_fetch_json(url: str, timeout: float = 18.0) -> Any:
    try:
        return fetch_json_safe(url, timeout=timeout)
    except Exception:
        return None


def _safe_fetch_csv_rows(url: str, timeout: float = 18.0, encoding: str = "utf-8-sig") -> List[Dict[str, Any]]:
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout, verify=False)
        if r.status_code == 200 and len(r.content) > 300:
            df = pd.read_csv(io.BytesIO(r.content), dtype=str, encoding=encoding)
            return df.to_dict(orient="records")
    except Exception:
        pass
    return []


def fetch_fundamentals_and_eod() -> Tuple[List[Dict[str, Any]], Dict[str, Any], str]:
    """平行抓取 TWSE / TPEx / MOPS 基本面、月營收 YoY/MoM、現金股利與股利期別。"""
    print("[基本面] 平行抓取 TWSE / TPEx / MOPS 基本面、財報 EPS 與股利分派資料...")
    si_cache = load_shares_industry_cache()

    twse_inc_eps = ["t187ap06_L_ci", "t187ap06_L_basi", "t187ap06_L_fh", "t187ap06_L_ins", "t187ap06_L_bd"]
    tpex_inc_eps = ["mopsfin_t187ap06_O_ci", "mopsfin_t187ap06_O_basi", "mopsfin_t187ap06_O_fh", "mopsfin_t187ap06_O_ins", "mopsfin_t187ap06_O_bd"]

    with ThreadPoolExecutor(max_workers=10) as pool:
        f_idx = pool.submit(fetch_eod_indices)
        f_tw_basic = pool.submit(_safe_fetch_list, "https://openapi.twse.com.tw/v1/opendata/t187ap03_L")
        f_tw_mi = pool.submit(_safe_fetch_json, "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?response=json&type=ALLBUT0999")
        f_tw_rev = pool.submit(_safe_fetch_list, "https://openapi.twse.com.tw/v1/opendata/t187ap05_L")
        f_tw_val = pool.submit(_safe_fetch_list, "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL")
        f_tw_div = pool.submit(_safe_fetch_list, "https://openapi.twse.com.tw/v1/opendata/t187ap45_L", 22.0)
        f_tw_incs = [pool.submit(_safe_fetch_list, f"https://openapi.twse.com.tw/v1/opendata/{ep}") for ep in twse_inc_eps]

        f_tp_basic = pool.submit(_safe_fetch_list, "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O")
        f_tp_rwd = pool.submit(_safe_fetch_json, "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?type=EW&response=json")
        f_tp_rev = pool.submit(_safe_fetch_list, "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O")
        f_tp_val = pool.submit(_safe_fetch_list, "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis")
        f_tp_div = pool.submit(_safe_fetch_csv_rows, "https://mopsfin.twse.com.tw/opendata/t187ap45_O.csv", 22.0, "utf-8-sig")
        f_tp_incs = [pool.submit(_safe_fetch_list, f"https://www.tpex.org.tw/openapi/v1/{ep}") for ep in tpex_inc_eps]

        indices = f_idx.result()
        tw_basic = f_tw_basic.result()
        tw_mi = f_tw_mi.result()
        tw_rev = f_tw_rev.result()
        tw_val = f_tw_val.result()
        tw_div_rows = f_tw_div.result()
        tw_incs = [f.result() for f in f_tw_incs]

        tp_basic = f_tp_basic.result()
        tp_rwd = f_tp_rwd.result()
        tp_rev = f_tp_rev.result()
        tp_val = f_tp_val.result()
        tp_div_rows = f_tp_div.result()
        tp_incs = [f.result() for f in f_tp_incs]

    # ---------- 1. TWSE ----------
    twse: Dict[str, Dict[str, Any]] = {}
    for row in tw_basic:
        code = str(row.get("公司代號", "")).strip()
        if not is_common_stock(code):
            continue
        ind_name = normalize_industry(row.get("產業別"))
        sh = _extract_shares_from_row(row)
        if sh <= 0:
            sh = safe_float((si_cache.get(f"上市_{code}") or {}).get("shares")) or 0.0
        twse[code] = make_stock_record(
            market="上市",
            code=code,
            name=str(row.get("公司簡稱", "")).strip(),
            industry=ind_name,
            shares=sh,
        )

    tw_quotes_loaded = 0
    if isinstance(tw_mi, dict) and tw_mi.get("stat") == "OK":
        for tbl in tw_mi.get("tables", []):
            fields = [str(x).strip() for x in tbl.get("fields", [])]
            if "證券代號" in fields and "收盤價" in fields:
                i_code = fields.index("證券代號")
                i_name = fields.index("證券名稱") if "證券名稱" in fields else 1
                i_vol = fields.index("成交股數") if "成交股數" in fields else -1
                i_amt = fields.index("成交金額") if "成交金額" in fields else -1
                i_close = fields.index("收盤價")
                i_dir = fields.index("漲跌(+/-)") if "漲跌(+/-)" in fields else -1
                i_diff = fields.index("漲跌價差") if "漲跌價差" in fields else -1
                for row in tbl.get("data", []):
                    if len(row) <= i_close:
                        continue
                    code = str(row[i_code]).strip()
                    if not is_common_stock(code):
                        continue
                    close_p = safe_float(row[i_close])
                    diff_val = safe_float(row[i_diff]) if (i_diff != -1 and len(row) > i_diff) else 0.0
                    dir_str = str(row[i_dir]) if (i_dir != -1 and len(row) > i_dir) else ""
                    sign = -1.0 if ("-" in dir_str or "green" in dir_str.lower()) else (1.0 if ("+" in dir_str or "red" in dir_str.lower()) else 0.0)
                    change_p = sign * abs(diff_val or 0.0)
                    vol_sh = safe_float(row[i_vol]) if (i_vol != -1 and len(row) > i_vol) else None
                    amt_ntd = safe_float(row[i_amt]) if (i_amt != -1 and len(row) > i_amt) else None
                    if code not in twse:
                        c_info = si_cache.get(f"上市_{code}") or {}
                        twse[code] = make_stock_record(
                            market="上市",
                            code=code,
                            name=str(row[i_name]).strip(),
                            industry=c_info.get("industry", "其他"),
                            shares=safe_float(c_info.get("shares")) or 0.0,
                        )
                    if close_p and close_p > 0:
                        twse[code]["price"] = close_p
                        twse[code]["prev_p"] = round(close_p - change_p, 4)
                        tw_quotes_loaded += 1
                    if vol_sh is not None:
                        twse[code]["vol"] = round(vol_sh / 1000.0, 2)
                    if amt_ntd is not None:
                        twse[code]["amount_yi"] = round(amt_ntd / 1e8, 4)
                break

    if tw_quotes_loaded < 500:
        for row in _safe_fetch_list("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"):
            code = str(row.get("Code", "")).strip()
            if not is_common_stock(code):
                continue
            close_p = safe_float(row.get("ClosingPrice"))
            chg_p = safe_float(row.get("Change")) or 0.0
            vol_sh = safe_float(row.get("TradeVolume"))
            amt_ntd = safe_float(row.get("TradeValue"))
            if code not in twse:
                c_info = si_cache.get(f"上市_{code}") or {}
                twse[code] = make_stock_record(
                    market="上市",
                    code=code,
                    name=str(row.get("Name", "")).strip(),
                    industry=c_info.get("industry", "其他"),
                    shares=safe_float(c_info.get("shares")) or 0.0,
                )
            if close_p and close_p > 0:
                twse[code]["price"] = close_p
                twse[code]["prev_p"] = round(close_p - chg_p, 4)
                tw_quotes_loaded += 1
            if vol_sh is not None:
                twse[code]["vol"] = round(vol_sh / 1000.0, 2)
            if amt_ntd is not None:
                twse[code]["amount_yi"] = round(amt_ntd / 1e8, 4)

    for row in tw_rev:
        code = str(row.get("公司代號", "")).strip()
        if code in twse:
            twse[code]["rev_m"] = str(row.get("資料年月", "")).strip()
            rev_k = safe_float(row.get("營業收入-當月營收"))
            if rev_k is not None:
                twse[code]["rev"] = round(rev_k / 1000.0, 2)
            twse[code]["rev_mom"] = safe_float(row.get("營業收入-上月比較增減(%)"))
            twse[code]["rev_yoy"] = safe_float(row.get("營業收入-去年同月增減(%)"))

    for row in tw_val:
        code = str(row.get("Code", "")).strip()
        if code in twse:
            pe = safe_float(row.get("PEratio"))
            dy = safe_float(row.get("DividendYield"))
            twse[code]["div_y"] = dy
            if pe and pe > 0 and twse[code]["price"] > 0:
                twse[code]["eps_4q"] = round(twse[code]["price"] / pe, 2)

    tw_div_map = _aggregate_dividend_rows(tw_div_rows)
    for code, (cd_val, dp_lbl) in tw_div_map.items():
        if code in twse:
            twse[code]["cash_div"] = cd_val
            twse[code]["div_period"] = dp_lbl

    for inc_list in tw_incs:
        for row in inc_list:
            code = str(row.get("公司代號", row.get("SecuritiesCompanyCode", ""))).strip()
            if code in twse:
                yr, qt, eps_val = _extract_income_fields(row)
                if yr and qt:
                    twse[code]["fin_q"] = f"{yr}/Q{qt}"
                if eps_val is not None:
                    twse[code]["eps_acc"] = eps_val
                    q_int = int(qt) if qt.isdigit() else 1
                    twse[code]["eps_q"] = round(eps_val / max(q_int, 1), 2)
                    if twse[code]["eps_4q"] == 0:
                        twse[code]["eps_4q"] = round(eps_val * (4.0 / max(q_int, 1)), 2)

    # ---------- 2. TPEx ----------
    tpex: Dict[str, Dict[str, Any]] = {}
    for row in tp_basic:
        code = str(row.get("SecuritiesCompanyCode", row.get("公司代號", ""))).strip()
        if not is_common_stock(code):
            continue
        ind_name = normalize_industry(
            row.get("SecuritiesIndustryCode", row.get("產業別", row.get("SubIndustry")))
        )
        sh = _extract_shares_from_row(row)
        if sh <= 0:
            c_info = si_cache.get(f"上櫃_{code}") or {}
            sh = safe_float(c_info.get("shares")) or 0.0
            if ind_name == "其他" and c_info.get("industry"):
                ind_name = normalize_industry(c_info["industry"])
        tpex[code] = make_stock_record(
            market="上櫃",
            code=code,
            name=str(row.get("CompanyAbbreviation", row.get("公司簡稱", row.get("CompanyName", "")))).strip(),
            industry=ind_name,
            shares=sh,
        )

    missing_tp_sh = sum(1 for s in tpex.values() if s["shares"] <= 0)
    if len(tpex) == 0 or missing_tp_sh > 15:
        for row_dict in _safe_fetch_csv_rows("https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv"):
            code = str(row_dict.get("公司代號", "")).strip()
            if not is_common_stock(code):
                continue
            sh = _extract_shares_from_row(row_dict)
            ind_name = normalize_industry(row_dict.get("產業別"))
            if code not in tpex:
                tpex[code] = make_stock_record(
                    market="上櫃",
                    code=code,
                    name=str(row_dict.get("公司簡稱", "")).strip(),
                    industry=ind_name,
                    shares=sh,
                )
            elif tpex[code]["shares"] <= 0 and sh > 0:
                tpex[code]["shares"] = sh
                if tpex[code]["industry"] == "其他" and ind_name != "其他":
                    tpex[code]["industry"] = ind_name

    for code, rec in tpex.items():
        if rec["shares"] <= 0:
            c_info = si_cache.get(f"上櫃_{code}") or {}
            if (safe_float(c_info.get("shares")) or 0) > 0:
                rec["shares"] = float(c_info["shares"])
                if rec["industry"] == "其他" and c_info.get("industry"):
                    rec["industry"] = normalize_industry(c_info["industry"])

    tp_quotes_loaded = 0
    if isinstance(tp_rwd, dict):
        for tbl in tp_rwd.get("tables", []):
            fields = [str(x).strip() for x in tbl.get("fields", [])]
            if "代號" in fields and "收盤" in fields:
                i_code = fields.index("代號")
                i_name = fields.index("名稱") if "名稱" in fields else 1
                i_close = fields.index("收盤")
                i_chg = fields.index("漲跌") if "漲跌" in fields else -1
                i_avg = fields.index("均價") if "均價" in fields else -1
                i_vol = fields.index("成交股數") if "成交股數" in fields else -1
                i_amt = fields.index("成交金額(元)") if "成交金額(元)" in fields else (fields.index("成交金額") if "成交金額" in fields else -1)
                for row in tbl.get("data", []):
                    if len(row) <= i_close:
                        continue
                    code = str(row[i_code]).strip()
                    if not is_common_stock(code):
                        continue
                    if code not in tpex:
                        c_info = si_cache.get(f"上櫃_{code}") or {}
                        tpex[code] = make_stock_record(
                            market="上櫃",
                            code=code,
                            name=str(row[i_name]).strip(),
                            industry=c_info.get("industry", "其他"),
                            shares=safe_float(c_info.get("shares")) or 0.0,
                        )
                    close_p = safe_float(row[i_close])
                    chg_p = safe_float(row[i_chg]) if (i_chg != -1 and len(row) > i_chg) else 0.0
                    avg_p = safe_float(row[i_avg]) if (i_avg != -1 and len(row) > i_avg) else None
                    vol_sh = safe_float(row[i_vol]) if (i_vol != -1 and len(row) > i_vol) else None
                    amt_ntd = safe_float(row[i_amt]) if (i_amt != -1 and len(row) > i_amt) else None
                    if close_p and close_p > 0:
                        tpex[code]["price"] = close_p
                        tpex[code]["prev_p"] = round(close_p - (chg_p or 0.0), 4)
                        tp_quotes_loaded += 1
                    if avg_p and avg_p > 0:
                        tpex[code]["avg_p"] = avg_p
                    if vol_sh is not None:
                        tpex[code]["vol"] = round(vol_sh / 1000.0, 2)
                    if amt_ntd is not None:
                        tpex[code]["amount_yi"] = round(amt_ntd / 1e8, 4)
                break

    if tp_quotes_loaded < 400:
        for row in _safe_fetch_list("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"):
            code = str(row.get("SecuritiesCompanyCode", row.get("代號", ""))).strip()
            if not is_common_stock(code):
                continue
            if code not in tpex:
                c_info = si_cache.get(f"上櫃_{code}") or {}
                tpex[code] = make_stock_record(
                    market="上櫃",
                    code=code,
                    name=str(row.get("CompanyName", row.get("名稱", ""))).strip(),
                    industry=c_info.get("industry", "其他"),
                    shares=safe_float(c_info.get("shares")) or 0.0,
                )
            close_p = safe_float(row.get("Close", row.get("收盤")))
            chg_p = safe_float(row.get("Change", row.get("漲跌"))) or 0.0
            vol_sh = safe_float(row.get("TradingShares", row.get("成交股數")))
            amt_ntd = safe_float(row.get("TransactionAmount", row.get("成交金額(元)")))
            if close_p and close_p > 0:
                tpex[code]["price"] = close_p
                tpex[code]["prev_p"] = round(close_p - chg_p, 4)
                tp_quotes_loaded += 1
            if vol_sh is not None:
                tpex[code]["vol"] = round(vol_sh / 1000.0, 2)
            if amt_ntd is not None:
                tpex[code]["amount_yi"] = round(amt_ntd / 1e8, 4)

    for row in tp_rev:
        code = str(row.get("SecuritiesCompanyCode", row.get("公司代號", ""))).strip()
        if code in tpex:
            tpex[code]["rev_m"] = str(row.get("YearMonth", row.get("資料年月", ""))).strip()
            rev_k = safe_float(row.get("MonthlyOperatingRevenue", row.get("營業收入-當月營收")))
            if rev_k is not None:
                tpex[code]["rev"] = round(rev_k / 1000.0, 2)
            tpex[code]["rev_mom"] = safe_float(row.get("MoM", row.get("營業收入-上月比較增減(%)")))
            tpex[code]["rev_yoy"] = safe_float(row.get("YoY", row.get("營業收入-去年同月增減(%)")))

    tp_div_map = _aggregate_dividend_rows(tp_div_rows)
    for code, (cd_val, dp_lbl) in tp_div_map.items():
        if code in tpex:
            tpex[code]["cash_div"] = cd_val
            tpex[code]["div_period"] = dp_lbl

    for row in tp_val:
        code = str(row.get("SecuritiesCompanyCode", row.get("公司代號", ""))).strip()
        if code in tpex:
            pe = safe_float(row.get("PriceEarningRatio", row.get("PEratio", row.get("本益比"))))
            dy = safe_float(row.get("DividendYield", row.get("YieldRatio", row.get("殖利率(%)", row.get("殖利率")))))
            dps = safe_float(row.get("DividendPerShare"))
            if dy is not None:
                tpex[code]["div_y"] = dy
            if pe and pe > 0 and tpex[code]["price"] > 0:
                tpex[code]["eps_4q"] = round(tpex[code]["price"] / pe, 2)
            if tpex[code]["cash_div"] is None and dps is not None:
                tpex[code]["cash_div"] = round(dps, 4)
                tpex[code]["div_period"] = "近年度(櫃買)"

    for inc_list in tp_incs:
        for row in inc_list:
            code = str(row.get("SecuritiesCompanyCode", row.get("公司代號", ""))).strip()
            if code in tpex:
                yr, qt, eps_val = _extract_income_fields(row)
                if yr and qt:
                    tpex[code]["fin_q"] = f"{yr}/Q{qt}"
                if eps_val is not None:
                    tpex[code]["eps_acc"] = eps_val
                    q_int = int(qt) if qt.isdigit() else 1
                    tpex[code]["eps_q"] = round(eps_val / max(q_int, 1), 2)
                    if tpex[code]["eps_4q"] == 0:
                        tpex[code]["eps_4q"] = round(eps_val * (4.0 / max(q_int, 1)), 2)

    missing_fin_q = sum(1 for s in tpex.values() if s["price"] > 0 and not s["fin_q"])
    if missing_fin_q > 20:
        csv_eps = ["t187ap06_O_ci", "t187ap06_O_basi", "t187ap06_O_fh", "t187ap06_O_ins", "t187ap06_O_bd"]
        with ThreadPoolExecutor(max_workers=5) as pool:
            csv_results = list(
                pool.map(lambda ep: _safe_fetch_csv_rows(f"https://mopsfin.twse.com.tw/opendata/{ep}.csv"), csv_eps)
            )
        for rows in csv_results:
            for row_dict in rows:
                code = str(row_dict.get("公司代號", row_dict.get("SecuritiesCompanyCode", ""))).strip()
                if code in tpex:
                    yr, qt, eps_val = _extract_income_fields(row_dict)
                    if yr and qt:
                        tpex[code]["fin_q"] = f"{yr}/Q{qt}"
                    eff_eps = eps_val if eps_val is not None else tpex[code]["eps_acc"]
                    if eff_eps is not None:
                        tpex[code]["eps_acc"] = eff_eps
                        q_int = int(qt) if qt.isdigit() else 1
                        tpex[code]["eps_q"] = round(eff_eps / max(q_int, 1), 2)
                        if tpex[code]["eps_4q"] == 0:
                            tpex[code]["eps_4q"] = round(eff_eps * (4.0 / max(q_int, 1)), 2)

    merged = [r for r in list(twse.values()) + list(tpex.values()) if r["price"] > 0]
    merged.sort(key=lambda x: x["price"] * x["shares"], reverse=True)
    save_shares_industry_cache(merged)

    tw_n = sum(1 for r in merged if r["market"] == "上市")
    tp_n = sum(1 for r in merged if r["market"] == "上櫃")
    tw_sh = sum(1 for r in merged if r["market"] == "上市" and r["shares"] > 0)
    tp_sh = sum(1 for r in merged if r["market"] == "上櫃" and r["shares"] > 0)
    div_n = sum(1 for r in merged if r.get("cash_div") is not None)
    print(f"[基本面] 完成：上市 {tw_n} 檔 (股本 {tw_sh})｜上櫃 {tp_n} 檔 (股本 {tp_sh})｜含股利 {div_n} 檔")

    fund_ts = now_tw().strftime("%Y-%m-%d %H:%M:%S")
    _save_fundamentals_cache(merged, indices, fund_ts)
    return merged, indices, fund_ts


def _save_fundamentals_cache(records: List[Dict[str, Any]], indices: Dict[str, Any], timestamp: str) -> None:
    _ensure_cache_dir()
    payload = {
        "cache_date": now_tw().strftime("%Y-%m-%d"),
        "timestamp": timestamp,
        "indices": indices,
        "records": records,
    }
    try:
        with open(FUND_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
    except Exception:
        pass


def _load_fundamentals_cache_if_fresh() -> Optional[Tuple[List[Dict[str, Any]], Dict[str, Any], str]]:
    if not os.path.exists(FUND_CACHE_PATH):
        return None
    try:
        with open(FUND_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        today_str = now_tw().strftime("%Y-%m-%d")
        recs = data.get("records")
        idx = data.get("indices") or make_empty_indices()
        if data.get("cache_date") == today_str and isinstance(recs, list) and len(recs) >= 1200:
            tw_sh = sum(1 for r in recs if r.get("market") == "上市" and (r.get("shares") or 0) > 0)
            tp_sh = sum(1 for r in recs if r.get("market") == "上櫃" and (r.get("shares") or 0) > 0)
            has_div = sum(1 for r in recs if r.get("cash_div") is not None)
            if tw_sh >= 800 and tp_sh >= 600 and has_div >= 500:
                return recs, idx, str(data.get("timestamp") or today_str)
    except Exception:
        pass
    return None


def load_or_fetch_baseline(
    force_refresh: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], str, str, bool]:
    """
    載入每日基本面快取與每日風險指標快取（若跨日或 force_refresh=True 則重新抓取）。
    回傳 (records, indices, fund_timestamp, risk_timestamp, from_cache)。
    """
    from_cache = False
    if not force_refresh:
        cached = _load_fundamentals_cache_if_fresh()
        if cached is not None:
            recs, idx, fund_ts = cached
            from_cache = True
            print(f"[快取] 已秒載今日基本面快取（{fund_ts}）：{len(recs)} 檔")
        else:
            recs, idx, fund_ts = fetch_fundamentals_and_eod()
    else:
        recs, idx, fund_ts = fetch_fundamentals_and_eod()

    risk_map, risk_ts, _ = fetch_or_load_risk_metrics(recs, force_refresh=force_refresh)
    apply_risk_metrics(recs, risk_map)
    return recs, idx, fund_ts, risk_ts, from_cache
