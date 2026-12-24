# -*- coding: utf-8 -*-
"""
上市櫃試算儀表板 V10 — 三引擎毫秒級盤中即時報價核心
完整移植並強化自 `市場漲跌家數/market_breadth_live.py`：
  1. 主引擎 (WantGoo 全市場單次快照)：~0.15s 一次同步上市 + 上櫃全市場與加權/櫃買指數（含官方漲跌停價）
  2. 備援引擎 (Cnyes 鉅亨網併發)：多執行緒每批 100 檔快速覆蓋
  3. 官方引擎 (TWSE/TPEx MIS)：含 fibest.jsp Cookie 暖機、t00/o00 大盤指數解析、漲跌停單邊五檔鎖死處理
Producer : Rex
"""

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

from constants import (
    HEADERS,
    TZ_TW,
    fetch_json_safe,
    is_tw_trading_hours,
    make_empty_indices,
    now_tw,
    safe_float,
)


def _ms_to_tw_time(ms_val: Any) -> Tuple[str, str]:
    v = safe_float(ms_val)
    if not v or v <= 0:
        return "", ""
    if v > 1e11:
        v = v / 1000.0
    try:
        dt = datetime.fromtimestamp(v, tz=TZ_TW)
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S")
    except Exception:
        return "", ""


def _parse_mis_price(it: Dict[str, Any]) -> Tuple[Optional[float], Optional[float], float, float]:
    """
    解析證交所 MIS 報價：
    - 一般成交價 z
    - 無新成交時五檔買賣中間價
    - 漲停鎖死（僅存買盤 b1）或跌停鎖死（僅存賣盤 a1）的單邊五檔價
    """
    y = safe_float(it.get("y"))
    u = safe_float(it.get("u")) or 0.0
    w = safe_float(it.get("w")) or 0.0
    z = safe_float(it.get("z"))
    if z and z > 0:
        return z, y, w, u

    b_raw = str(it.get("b", "")).split("_")[0]
    a_raw = str(it.get("a", "")).split("_")[0]
    b1, a1 = safe_float(b_raw), safe_float(a_raw)

    if b1 and b1 > 0 and (not a1 or a1 <= 0):
        return b1, y, w, u
    if a1 and a1 > 0 and (not b1 or b1 <= 0):
        return a1, y, w, u
    if b1 and a1 and b1 > 0 and a1 > 0:
        return round((b1 + a1) / 2.0, 4), y, w, u

    o = safe_float(it.get("o"))
    if o and o > 0:
        return o, y, w, u
    return (y if (y and y > 0) else None), y, w, u


def _engine_wantgoo(records: List[Dict[str, Any]]) -> Tuple[int, Set[str], Dict[str, Any], str, str]:
    """主引擎：玩股網全市場單一請求快照（~0.15 秒取得上市 + 上櫃 + 加權/櫃買指數）。"""
    url = "https://www.wantgoo.com/investrue/all-quote-info"
    hdrs = {**HEADERS, "Referer": "https://www.wantgoo.com/"}
    data = fetch_json_safe(url, timeout=8.0, headers=hdrs)
    if not isinstance(data, list) or len(data) < 500:
        raise ValueError("WantGoo 回傳資料筆數不足")

    code_to_rec = {str(r["code"]).strip(): r for r in records}
    updated_codes: Set[str] = set()
    live_idx: Dict[str, Any] = {}
    max_ts = 0.0

    for item in data:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id", "")).strip()
        if not sid:
            continue

        # 同步擷取加權指數 (0000) 與櫃買指數 (TWO)
        if sid in ("0000", "TWO"):
            c_val = safe_float(item.get("close")) or 0.0
            p_val = safe_float(item.get("flat")) or safe_float(item.get("previousClose")) or 0.0
            if c_val > 0 and p_val > 0:
                chg = round(c_val - p_val, 2)
                pct = round((chg / p_val) * 100.0, 2)
                amt_m = safe_float(item.get("millionAmount")) or 0.0
                if sid == "0000":
                    live_idx["twse_index"] = round(c_val, 2)
                    live_idx["twse_prev_index"] = round(p_val, 2)
                    live_idx["twse_change"] = chg
                    live_idx["twse_pct"] = pct
                    live_idx["twse_amount_yi"] = round(amt_m / 100.0, 2)
                else:
                    live_idx["tpex_index"] = round(c_val, 2)
                    live_idx["tpex_prev_index"] = round(p_val, 2)
                    live_idx["tpex_change"] = chg
                    live_idx["tpex_pct"] = pct
                    live_idx["tpex_amount_yi"] = round(amt_m / 100.0, 2)
            ts_v = safe_float(item.get("time")) or 0.0
            if ts_v > max_ts:
                max_ts = ts_v
            continue

        rec = code_to_rec.get(sid)
        if rec is None:
            continue

        flat_p = safe_float(item.get("flat")) or safe_float(item.get("previousClose"))
        close_p = safe_float(item.get("close"))
        if (not close_p or close_p <= 0) and flat_p and flat_p > 0:
            close_p = flat_p
        if not close_p or close_p <= 0:
            continue

        rec["price"] = round(close_p, 4)
        if flat_p and flat_p > 0:
            rec["prev_p"] = round(flat_p, 4)

        ceil_p = safe_float(item.get("ceil")) or 0.0
        floor_p = safe_float(item.get("floor")) or 0.0
        if ceil_p > 0:
            rec["limit_up"] = round(ceil_p, 4)
        if floor_p > 0:
            rec["limit_down"] = round(floor_p, 4)

        vol = safe_float(item.get("volume"))
        if vol is not None and vol >= 0:
            rec["vol"] = round(vol, 2)

        amt_m = safe_float(item.get("millionAmount"))
        if amt_m is not None and amt_m >= 0:
            rec["amount_yi"] = round(amt_m / 100.0, 4)

        ts_v = safe_float(item.get("time")) or 0.0
        if ts_v > max_ts:
            max_ts = ts_v
        _, t_hms = _ms_to_tw_time(ts_v)
        if t_hms:
            rec["trade_time"] = t_hms

        updated_codes.add(sid)

    t_date, t_hms = _ms_to_tw_time(max_ts)
    if t_date:
        live_idx["date"] = t_date
    return len(updated_codes), updated_codes, live_idx, t_date, t_hms


def _engine_cnyes(
    records: List[Dict[str, Any]],
    target_codes: Optional[Set[str]] = None,
) -> Tuple[int, Set[str], str, str]:
    """備援引擎：鉅亨網 Cnyes 報價 API（每批 100 檔，8 執行緒併發）。"""
    code_to_rec = {str(r["code"]).strip(): r for r in records}
    codes = sorted(target_codes) if target_codes is not None else sorted(code_to_rec.keys())
    if not codes:
        return 0, set(), "", ""

    batches = [codes[i : i + 100] for i in range(0, len(codes), 100)]
    updated_codes: Set[str] = set()
    max_ts = 0.0

    def _fetch_batch(batch: List[str]) -> List[Dict[str, Any]]:
        syms = ",".join(f"TWS:{c}:STOCK" for c in batch)
        url = f"https://ws.api.cnyes.com/ws/api/v1/quote/quotes/{syms}?column=A"
        try:
            jd = fetch_json_safe(url, timeout=6.0)
            return jd.get("data", []) if isinstance(jd, dict) else []
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_fetch_batch, b) for b in batches]
        for fut in as_completed(futs):
            for it in fut.result() or []:
                if not isinstance(it, dict):
                    continue
                code = str(it.get("200010", "")).strip()
                rec = code_to_rec.get(code)
                if rec is None:
                    continue
                price = safe_float(it.get("6"))
                chg = safe_float(it.get("11"))
                if not price or price <= 0:
                    continue
                rec["price"] = round(price, 4)
                if chg is not None:
                    prev_p = round(price - chg, 4)
                    if prev_p > 0:
                        rec["prev_p"] = prev_p
                vol = safe_float(it.get("800001"))
                if vol is not None and vol >= 0:
                    rec["vol"] = round(vol, 2)
                ts_v = safe_float(it.get("200007")) or 0.0
                if ts_v > max_ts:
                    max_ts = ts_v
                _, t_hms = _ms_to_tw_time(ts_v)
                if t_hms:
                    rec["trade_time"] = t_hms
                updated_codes.add(code)

    t_date, t_hms = _ms_to_tw_time(max_ts)
    return len(updated_codes), updated_codes, t_date, t_hms


def _engine_mis(
    records: List[Dict[str, Any]],
    target_codes: Optional[Set[str]] = None,
    max_budget_sec: float = 25.0,
    batch_size: int = 80,
    include_indices: bool = True,
) -> Tuple[int, Set[str], Dict[str, Any], str, str]:
    """
    官方補齊／直連引擎：證交所 & 櫃買中心官方 MIS 系統。
    - 預先訪問 fibest.jsp 取得 Session Cookie
    - 將 tse_t00.tw / otc_o00.tw 納入主迴圈實際解析
    """
    t0 = time.monotonic()
    code_to_rec = {str(r["code"]).strip(): r for r in records}
    pool_recs = (
        [code_to_rec[c] for c in target_codes if c in code_to_rec]
        if target_codes is not None
        else list(records)
    )
    pool_recs.sort(key=lambda r: float(r.get("price") or 0) * max(float(r.get("shares") or 0), 1.0), reverse=True)

    sess = requests.Session()
    mis_headers = {
        "User-Agent": HEADERS["User-Agent"],
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://mis.twse.com.tw/stock/fibest.jsp",
        "X-Requested-With": "XMLHttpRequest",
    }
    try:
        sess.get("https://mis.twse.com.tw/stock/fibest.jsp", headers=HEADERS, timeout=3.0, verify=False)
    except Exception:
        pass

    updated_codes: Set[str] = set()
    live_idx: Dict[str, Any] = {}
    latest_time = ""
    latest_date = ""

    ex_keys = [f"{'tse' if r.get('market') == '上市' else 'otc'}_{r['code']}.tw" for r in pool_recs]
    if include_indices or target_codes is None:
        ex_keys = ["tse_t00.tw", "otc_o00.tw"] + ex_keys

    for i in range(0, len(ex_keys), batch_size):
        if (time.monotonic() - t0) > max_budget_sec:
            break
        chunk = ex_keys[i : i + batch_size]
        ts_ms = int(time.time() * 1000)
        url = (
            "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
            f"?ex_ch={'|'.join(chunk)}&json=1&delay=0&_={ts_ms}"
        )
        try:
            r = sess.get(url, headers=mis_headers, timeout=4.5, verify=False)
            items = r.json().get("msgArray", []) if r.status_code == 200 else []
        except Exception:
            items = []

        for it in items:
            code = str(it.get("c", "")).strip()
            if code in ("t00", "o00"):
                z = safe_float(it.get("z")) or safe_float(it.get("o"))
                y = safe_float(it.get("y"))
                if z and y and z > 0 and y > 0:
                    chg = round(z - y, 2)
                    pct = round((chg / y) * 100.0, 2)
                    if code == "t00":
                        live_idx["twse_index"] = round(z, 2)
                        live_idx["twse_prev_index"] = round(y, 2)
                        live_idx["twse_change"] = chg
                        live_idx["twse_pct"] = pct
                    else:
                        live_idx["tpex_index"] = round(z, 2)
                        live_idx["tpex_prev_index"] = round(y, 2)
                        live_idx["tpex_change"] = chg
                        live_idx["tpex_pct"] = pct
                d_str = str(it.get("d", "")).strip()
                if len(d_str) == 8:
                    latest_date = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}"
                    live_idx["date"] = latest_date
                continue

            rec = code_to_rec.get(code)
            if rec is None:
                continue
            rt_p, rt_y, rt_w, rt_u = _parse_mis_price(it)
            if rt_y and rt_y > 0:
                rec["prev_p"] = round(rt_y, 4)
            if rt_u > 0:
                rec["limit_up"] = round(rt_u, 4)
            if rt_w > 0:
                rec["limit_down"] = round(rt_w, 4)
            if rt_p and rt_p > 0:
                rec["price"] = round(rt_p, 4)
                vol = safe_float(it.get("v"))
                if vol is not None and vol >= 0:
                    rec["vol"] = round(vol, 2)
                t_str = str(it.get("t", "")).strip()
                d_str = str(it.get("d", "")).strip()
                if t_str:
                    rec["trade_time"] = t_str
                    if t_str > latest_time:
                        latest_time = t_str
                if len(d_str) == 8:
                    latest_date = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}"
                updated_codes.add(code)

        if i + batch_size < len(ex_keys):
            time.sleep(0.15)

    return len(updated_codes), updated_codes, live_idx, latest_date, latest_time


def _fetch_mis_indices_only() -> Dict[str, Any]:
    """僅抓一次官方 tse_t00 / otc_o00 大盤指數（輕量備援）。"""
    out: Dict[str, Any] = {}
    try:
        r = requests.get(
            "https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=tse_t00.tw|otc_o00.tw&json=1&delay=0",
            headers={**HEADERS, "Referer": "https://mis.twse.com.tw/stock/fibest.jsp"},
            timeout=3.5,
            verify=False,
        )
        items = r.json().get("msgArray", []) if r.status_code == 200 else []
        for it in items:
            c_id = str(it.get("c", "")).strip()
            z = safe_float(it.get("z")) or safe_float(it.get("o"))
            y = safe_float(it.get("y"))
            if z and y and z > 0 and y > 0:
                chg = round(z - y, 2)
                pct = round((chg / y) * 100.0, 2)
                if c_id == "t00":
                    out["twse_index"] = round(z, 2)
                    out["twse_prev_index"] = round(y, 2)
                    out["twse_change"] = chg
                    out["twse_pct"] = pct
                elif c_id == "o00":
                    out["tpex_index"] = round(z, 2)
                    out["tpex_prev_index"] = round(y, 2)
                    out["tpex_change"] = chg
                    out["tpex_pct"] = pct
            d_str = str(it.get("d", "")).strip()
            if len(d_str) == 8:
                out["date"] = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}"
    except Exception:
        pass
    return out


def update_intraday_quotes(
    records: List[Dict[str, Any]],
    base_indices: Optional[Dict[str, Any]] = None,
    preferred_engine: str = "auto",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    協調三引擎完成全市場盤中即時更新（同步更新 records in-place）。
    回傳 (meta, merged_indices)。
    """
    t0 = time.monotonic()
    merged_idx = make_empty_indices()
    if isinstance(base_indices, dict):
        merged_idx.update({k: v for k, v in base_indices.items() if v is not None})

    if not records:
        return {
            "engine": "none",
            "live_updated_count": 0,
            "total_count": 0,
            "live_elapsed_sec": 0.0,
            "trade_time": "",
            "trade_date": merged_idx.get("date", ""),
            "is_trading_hours": is_tw_trading_hours(),
            "mode": "close",
            "note": "無基準股票清單",
        }, merged_idx

    all_codes = {str(r["code"]).strip() for r in records}
    updated_codes: Set[str] = set()
    live_idx: Dict[str, Any] = {}
    trade_date = ""
    trade_time = ""
    parts: List[str] = []
    used_engine = preferred_engine

    # 1) 主引擎：WantGoo 全市場單次快照 (~0.15s)
    if preferred_engine == "auto":
        try:
            wg_n, wg_set, wg_idx, td, tt = _engine_wantgoo(records)
            if wg_n >= int(len(all_codes) * 0.7):
                updated_codes |= wg_set
                live_idx.update(wg_idx)
                trade_date = td or trade_date
                trade_time = tt or trade_time
                used_engine = "wantgoo"
                parts.append(f"即時快照 {wg_n}")
        except Exception as e:
            print(f"[即時引擎] WantGoo 主引擎異常，自動切換備援：{e}")

    # 2) 備援引擎：Cnyes 鉅亨網
    if preferred_engine == "cnyes" or (preferred_engine == "auto" and len(updated_codes) < int(len(all_codes) * 0.7)):
        try:
            missing_cn = None if preferred_engine == "cnyes" else (all_codes - updated_codes)
            cn_n, cn_set, td, tt = _engine_cnyes(records, target_codes=missing_cn)
            if cn_n > 0:
                updated_codes |= cn_set
                trade_date = td or trade_date
                trade_time = tt or trade_time
                used_engine = "cnyes" if used_engine != "wantgoo" else "wantgoo+cnyes"
                parts.append(f"Cnyes {cn_n}")
        except Exception as e:
            print(f"[即時引擎] Cnyes 備援引擎異常：{e}")

    # 3) 官方 MIS 補齊／直連
    missing_after = all_codes - updated_codes
    if preferred_engine == "mis":
        mis_n, mis_set, mis_idx, td, tt = _engine_mis(
            records, target_codes=None, max_budget_sec=25.0, batch_size=80, include_indices=True
        )
        updated_codes |= mis_set
        live_idx.update(mis_idx)
        trade_date = td or trade_date
        trade_time = tt or trade_time
        used_engine = "mis"
        parts.append(f"官方MIS {mis_n}")
    elif missing_after and len(missing_after) <= 250:
        need_idx = not (live_idx.get("twse_index") and live_idx.get("tpex_index"))
        mis_n, mis_set, mis_idx, td, tt = _engine_mis(
            records,
            target_codes=missing_after,
            max_budget_sec=4.5,
            batch_size=80,
            include_indices=need_idx,
        )
        if mis_n > 0:
            updated_codes |= mis_set
            trade_date = trade_date or td
            trade_time = trade_time or tt
            parts.append(f"MIS補齊 {mis_n}")
        if mis_idx:
            for k, v in mis_idx.items():
                if v and not live_idx.get(k):
                    live_idx[k] = v

    if not (live_idx.get("twse_index") and live_idx.get("tpex_index")):
        fallback_idx = _fetch_mis_indices_only()
        for k, v in fallback_idx.items():
            if v and not live_idx.get(k):
                live_idx[k] = v

    # 安全合併即時指數至基準指數（避免遺漏欄位被覆蓋成 0）
    for k, v in live_idx.items():
        if v is None:
            continue
        if isinstance(v, (int, float)) and v == 0 and k.endswith(("_index", "_prev_index", "_amount_yi")):
            continue
        merged_idx[k] = v

    elapsed = round(time.monotonic() - t0, 2)
    trading_now = is_tw_trading_hours()
    if not trade_time and updated_codes:
        trade_time = now_tw().strftime("%H:%M:%S")

    engine_tag = " + ".join(parts) if parts else "沿用基準收盤價"
    note = f"已更新 {len(updated_codes)}/{len(records)} 檔（{engine_tag}，耗時 {elapsed:.2f}s）"
    mode_str = "intraday" if (updated_codes and trading_now) else ("live_after" if updated_codes else "close")

    meta = {
        "engine": used_engine,
        "live_updated_count": len(updated_codes),
        "total_count": len(records),
        "live_elapsed_sec": elapsed,
        "trade_time": trade_time,
        "trade_date": trade_date or merged_idx.get("date") or now_tw().strftime("%Y-%m-%d"),
        "is_trading_hours": trading_now,
        "mode": mode_str,
        "note": note,
    }
    return meta, merged_idx
