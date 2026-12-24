# -*- coding: utf-8 -*-
"""
上市櫃試算儀表板 V11 — 市場漲跌家數與市值權重分布統計引擎
新增：明細聯動中每檔個股「對所屬大盤指數影響點數 (impact_pts)」計算。
Producer : Rex
"""

import time
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

from constants import (
    HISTORY_MAX_POINTS,
    INTERVAL_DEFS,
    classify_interval,
    normalize_industry,
    now_tw,
)


def get_available_industries(records: List[Dict[str, Any]]) -> List[str]:
    return sorted({
        normalize_industry(r.get("industry"))
        for r in records
        if str(r.get("industry") or "").strip()
    })


def filter_by_industry(records: List[Dict[str, Any]], industry: str) -> List[Dict[str, Any]]:
    ind = str(industry or "").strip()
    if not ind or ind in ("ALL", "全部", "全部產業"):
        return records
    return [r for r in records if normalize_industry(r.get("industry")) == ind]


def _effective_price(r: Dict[str, Any], price_basis: str = "ACTUAL") -> float:
    if price_basis == "SIM":
        sim_p = r.get("sim_p")
        if sim_p is not None and sim_p != "":
            try:
                v = float(sim_p)
                if v > 0:
                    return v
            except (TypeError, ValueError):
                pass
    return max(0.0, float(r.get("price") or 0.0))


def _calc_weight_base(price: float, shares: float, use_price_fallback: bool) -> float:
    if shares > 0:
        return price * shares
    if use_price_fallback:
        return price
    return 0.0


def summarize_scope(records: List[Dict[str, Any]], price_basis: str = "ACTUAL") -> Dict[str, Any]:
    buckets = {
        key: {
            "key": key,
            "interval": label,
            "excel_key": excel_key,
            "desc": desc,
            "side": side,
            "count": 0,
            "mcap": 0.0,
            "w_base": 0.0,
            "amt_yi": 0.0,
        }
        for key, label, excel_key, desc, side in INTERVAL_DEFS
    }

    valid_recs: List[Tuple[str, float, Dict[str, Any]]] = []
    real_mcap_sum = 0.0
    total_amt_yi = 0.0

    for r in records:
        price = _effective_price(r, price_basis)
        prev_p = float(r.get("prev_p") or 0.0)
        shares = max(0.0, float(r.get("shares") or 0.0))
        if price <= 0 or prev_p <= 0:
            continue
        lim_d = r.get("limit_down") if price_basis == "ACTUAL" else None
        lim_u = r.get("limit_up") if price_basis == "ACTUAL" else None
        key, _ = classify_interval(price, prev_p, limit_down=lim_d, limit_up=lim_u)
        if key is None or key not in buckets:
            continue
        real_mcap_sum += price * shares
        total_amt_yi += max(0.0, float(r.get("amount_yi") or 0.0))
        valid_recs.append((key, price, r))

    use_price_fallback = real_mcap_sum <= 0.0 and len(valid_recs) > 0
    total_w_base = 0.0

    for key, price, r in valid_recs:
        shares = max(0.0, float(r.get("shares") or 0.0))
        mcap = price * shares
        w_base = _calc_weight_base(price, shares, use_price_fallback)
        buckets[key]["count"] += 1
        buckets[key]["mcap"] += mcap
        buckets[key]["w_base"] += w_base
        buckets[key]["amt_yi"] += max(0.0, float(r.get("amount_yi") or 0.0))
        total_w_base += w_base

    total_count = len(valid_recs)
    rows: List[Dict[str, Any]] = []
    for key, label, excel_key, desc, side in INTERVAL_DEFS:
        b = buckets[key]
        cnt_pct = (b["count"] / total_count * 100.0) if total_count > 0 else 0.0
        w_pct = (b["w_base"] / total_w_base * 100.0) if total_w_base > 0 else 0.0
        rows.append({
            "key": key,
            "interval": label,
            "excel_key": excel_key,
            "desc": desc,
            "side": side,
            "count": b["count"],
            "count_share_pct": round(cnt_pct, 2),
            "mcap_yi": round(b["mcap"] / 1e8, 2),
            "weight_pct": round(w_pct, 2),
            "amount_yi": round(b["amt_yi"], 2),
        })

    down_rows = rows[0:6]
    flat_row = rows[6]
    up_rows = rows[7:13]

    down_cnt = sum(x["count"] for x in down_rows)
    up_cnt = sum(x["count"] for x in up_rows)
    flat_cnt = flat_row["count"]

    down_mcap_yi = round(sum(x["mcap_yi"] for x in down_rows), 2)
    up_mcap_yi = round(sum(x["mcap_yi"] for x in up_rows), 2)
    flat_mcap_yi = flat_row["mcap_yi"]

    down_w = round(sum(x["weight_pct"] for x in down_rows), 2)
    up_w = round(sum(x["weight_pct"] for x in up_rows), 2)
    flat_w = flat_row["weight_pct"]

    summary = {
        "total_count": total_count,
        "total_mcap_yi": round(real_mcap_sum / 1e8, 2),
        "total_amount_yi": round(total_amt_yi, 2),
        "price_weight_proxy": use_price_fallback,
        "up_count": up_cnt,
        "up_count_pct": round((up_cnt / total_count * 100.0) if total_count else 0.0, 2),
        "up_mcap_yi": up_mcap_yi,
        "up_weight_pct": up_w,
        "flat_count": flat_cnt,
        "flat_count_pct": round((flat_cnt / total_count * 100.0) if total_count else 0.0, 2),
        "flat_mcap_yi": flat_mcap_yi,
        "flat_weight_pct": flat_w,
        "down_count": down_cnt,
        "down_count_pct": round((down_cnt / total_count * 100.0) if total_count else 0.0, 2),
        "down_mcap_yi": down_mcap_yi,
        "down_weight_pct": down_w,
        "limit_up_count": rows[12]["count"],
        "limit_down_count": rows[0]["count"],
        "net_adv_dec": up_cnt - down_cnt,
        "net_weight_spread_pct": round(up_w - down_w, 2),
    }
    return {"summary": summary, "intervals": rows}


class IntradayHistoryStore:
    def __init__(self, maxlen: int = HISTORY_MAX_POINTS):
        self._points: deque = deque(maxlen=maxlen)
        self._last_ts: float = 0.0
        self._current_date: str = ""

    def record(self, records: List[Dict[str, Any]], meta: Dict[str, Any], indices: Dict[str, Any]) -> None:
        if not records:
            return
        t_date = str(meta.get("trade_date") or indices.get("date") or now_tw().strftime("%Y-%m-%d"))
        if self._current_date and t_date != self._current_date:
            self._points.clear()
            self._last_ts = 0.0
        self._current_date = t_date

        now_ts = time.time()
        if self._points and (now_ts - self._last_ts) < 8.0:
            return

        twse_s = summarize_scope([r for r in records if r.get("market") == "上市"])["summary"]
        tpex_s = summarize_scope([r for r in records if r.get("market") == "上櫃"])["summary"]
        all_s = summarize_scope(records)["summary"]

        label_time = meta.get("trade_time") or now_tw().strftime("%H:%M:%S")
        self._points.append({
            "time": now_tw().strftime("%H:%M:%S"),
            "trade_time": label_time,
            "a_twse": {
                "up": twse_s["up_count"],
                "down": twse_s["down_count"],
                "net": twse_s["net_adv_dec"],
                "w_spread": twse_s["net_weight_spread_pct"],
                "index": indices.get("twse_index"),
            },
            "b_tpex": {
                "up": tpex_s["up_count"],
                "down": tpex_s["down_count"],
                "net": tpex_s["net_adv_dec"],
                "w_spread": tpex_s["net_weight_spread_pct"],
                "index": indices.get("tpex_index"),
            },
            "c_all": {
                "up": all_s["up_count"],
                "down": all_s["down_count"],
                "net": all_s["net_adv_dec"],
                "w_spread": all_s["net_weight_spread_pct"],
                "index": indices.get("twse_index"),
            },
        })
        self._last_ts = now_ts

    def list_points(self) -> List[Dict[str, Any]]:
        return list(self._points)

    def __len__(self) -> int:
        return len(self._points)


def build_breadth_payload(
    records: List[Dict[str, Any]],
    meta: Dict[str, Any],
    indices: Optional[Dict[str, Any]] = None,
    history: Optional[List[Dict[str, Any]]] = None,
    price_basis: str = "ACTUAL",
) -> Dict[str, Any]:
    all_industries = get_available_industries(records)
    twse_recs = [r for r in records if r.get("market") == "上市"]
    tpex_recs = [r for r in records if r.get("market") == "上櫃"]

    by_industry: Dict[str, Any] = {}
    industry_counts: Dict[str, int] = {}
    for ind in all_industries:
        ind_recs = filter_by_industry(records, ind)
        industry_counts[ind] = len(ind_recs)
        ind_twse = [r for r in ind_recs if r.get("market") == "上市"]
        ind_tpex = [r for r in ind_recs if r.get("market") == "上櫃"]
        by_industry[ind] = {
            "a_twse": {"label": f"a. 上市股 ({ind})", **summarize_scope(ind_twse, price_basis)},
            "b_tpex": {"label": f"b. 上櫃股 ({ind})", **summarize_scope(ind_tpex, price_basis)},
            "c_all": {"label": f"c. 上市+上櫃 ({ind})", **summarize_scope(ind_twse + ind_tpex, price_basis)},
        }

    return {
        "generated_at": now_tw().strftime("%Y-%m-%d %H:%M:%S"),
        "price_basis": price_basis,
        "meta": meta,
        "indices": indices or {},
        "history": history if history is not None else [],
        "industries": all_industries,
        "industry_counts": industry_counts,
        "by_industry": by_industry,
        "scopes": {
            "a_twse": {"label": "a. 上市股 (TWSE)", **summarize_scope(twse_recs, price_basis)},
            "b_tpex": {"label": "b. 上櫃股 (TPEx)", **summarize_scope(tpex_recs, price_basis)},
            "c_all": {"label": "c. 上市 + 上櫃 (全市場)", **summarize_scope(twse_recs + tpex_recs, price_basis)},
        },
    }


def query_interval_stocks(
    records: List[Dict[str, Any]],
    interval_key: str,
    scope: str = "c_all",
    industry: str = "ALL",
    price_basis: str = "ACTUAL",
    indices: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    # 先以全體上市 / 上櫃市值計算各自市場基值，用於計算每檔個股對所屬大盤影響點數
    idx_info = indices or {}
    twse_idx = float(idx_info.get("twse_index") or 0.0)
    tpex_idx = float(idx_info.get("tpex_index") or 0.0)
    twse_tot_mcap = sum(
        _effective_price(r, "ACTUAL") * max(0.0, float(r.get("shares") or 0.0))
        for r in records
        if r.get("market") != "上櫃"
    )
    tpex_tot_mcap = sum(
        _effective_price(r, "ACTUAL") * max(0.0, float(r.get("shares") or 0.0))
        for r in records
        if r.get("market") == "上櫃"
    )
    twse_base = (twse_tot_mcap / twse_idx * 100.0) if (twse_idx > 0 and twse_tot_mcap > 0) else 0.0
    tpex_base = (tpex_tot_mcap / tpex_idx * 100.0) if (tpex_idx > 0 and tpex_tot_mcap > 0) else 0.0

    scoped_ind = filter_by_industry(records, industry)
    if scope in ("a_twse", "TWSE", "上市"):
        pool = [r for r in scoped_ind if r.get("market") == "上市"]
    elif scope in ("b_tpex", "TPEX", "上櫃"):
        pool = [r for r in scoped_ind if r.get("market") == "上櫃"]
    else:
        pool = scoped_ind

    valid_pool: List[Tuple[float, Dict[str, Any]]] = []
    real_tot = 0.0
    for r in pool:
        p = _effective_price(r, price_basis)
        prev_p = float(r.get("prev_p") or 0.0)
        if p > 0 and prev_p > 0:
            real_tot += p * max(0.0, float(r.get("shares") or 0.0))
            valid_pool.append((p, r))

    use_fb = real_tot <= 0.0 and len(valid_pool) > 0
    total_w_base = sum(_calc_weight_base(p, max(0.0, float(r.get("shares") or 0.0)), use_fb) for p, r in valid_pool)

    matched: List[Dict[str, Any]] = []
    for p, r in valid_pool:
        prev_p = float(r.get("prev_p") or 0.0)
        lim_d = r.get("limit_down") if price_basis == "ACTUAL" else None
        lim_u = r.get("limit_up") if price_basis == "ACTUAL" else None
        k, pct = classify_interval(p, prev_p, limit_down=lim_d, limit_up=lim_u)
        if (interval_key == "ALL" or k == interval_key) and pct is not None:
            shares = max(0.0, float(r.get("shares") or 0.0))
            mcap = p * shares
            w_base = _calc_weight_base(p, shares, use_fb)
            mkt_name = r.get("market", "上市")
            mkt_base = tpex_base if mkt_name == "上櫃" else twse_base
            impact_pts = ((p - prev_p) * shares / mkt_base * 100.0) if mkt_base > 0 else 0.0
            matched.append({
                "market": mkt_name,
                "code": str(r.get("code", "")),
                "name": str(r.get("name", "")),
                "industry": normalize_industry(r.get("industry")),
                "price": p,
                "prev_p": prev_p,
                "change": round(p - prev_p, 2),
                "pct": round(pct, 2),
                "vol": round(float(r.get("vol") or 0.0), 0),
                "amount_yi": round(float(r.get("amount_yi") or 0.0), 2),
                "mcap_yi": round(mcap / 1e8, 2),
                "weight_pct": round((w_base / total_w_base * 100.0) if total_w_base > 0 else 0.0, 4),
                "impact_pts": round(impact_pts, 3),
                "trade_time": str(r.get("trade_time") or ""),
            })

    matched.sort(key=lambda x: x["weight_pct"], reverse=True)
    return matched
