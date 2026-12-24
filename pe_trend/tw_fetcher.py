# -*- coding: utf-8 -*-
"""
台美股 PE 趨勢模組 — 台股 FinMind v4 後端代理與尾部增量更新引擎
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import requests

from .cache_store import (
    is_cache_fresh,
    read_disk_cache,
    sanitize_stock_id,
    slice_records_by_start,
    write_disk_cache,
)
from .config import FINMIND_API_URL, START_DATE


def _to_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return None if num != num else num
    except (TypeError, ValueError):
        return None


def _shift_date_str(date_str: str, days: int) -> str:
    try:
        d = date.fromisoformat(str(date_str)[:10])
        return (d + timedelta(days=days)).isoformat()
    except ValueError:
        return START_DATE


def call_finmind(
    dataset: str,
    stock_id: str,
    token: str = "",
    start_date: Optional[str] = START_DATE,
    timeout: int = 25,
) -> List[dict]:
    params: Dict[str, str] = {"dataset": dataset, "data_id": stock_id}
    if start_date:
        params["start_date"] = start_date
    if token:
        params["token"] = token.strip()

    resp = requests.get(FINMIND_API_URL, params=params, timeout=timeout)
    if resp.status_code in (402, 429):
        raise RuntimeError("FinMind API 已達免費請求上限，請稍後再試或於設定抽屜填入 Token。")
    if resp.status_code != 200:
        raise RuntimeError(f"FinMind HTTP {resp.status_code} ({dataset})")
    data = resp.json()
    status = data.get("status")
    if status and status != 200:
        raise RuntimeError(data.get("msg") or f"FinMind 狀態碼 {status}")
    rows = data.get("data")
    return rows if isinstance(rows, list) else []


def query_tw_ticker(
    stock_id: str,
    token: str = "",
    start_date: str = START_DATE,
    need_price: bool = True,
    need_fin: bool = False,
    force: bool = False,
    max_age_hours: float = 24.0,
    stock_name: str = "",
    sub_industry: str = "",
    needs_info: bool = False,
    v11_meta: Optional[Dict[str, str]] = None,
) -> dict:
    sid = sanitize_stock_id(stock_id)
    if not sid:
        raise ValueError(f"無效的台股代號：{stock_id}")

    disk = read_disk_cache(sid)
    existing_records = disk.get("records") if disk and isinstance(disk.get("records"), list) else []
    existing_q_eps = disk.get("quarterly_eps") if disk and isinstance(disk.get("quarterly_eps"), list) else []
    existing_has_close = any((_to_float(r.get("close")) or 0) > 0 for r in existing_records if isinstance(r, dict))
    existing_has_fin = len(existing_q_eps) > 0
    latest_date = existing_records[-1].get("date") if existing_records and isinstance(existing_records[-1], dict) else None

    if not force and disk and existing_records:
        if (
            is_cache_fresh(disk.get("updated_at"), max_age_hours, latest_date, "TW")
            and (not need_price or existing_has_close)
            and (not need_fin or existing_has_fin)
        ):
            return {
                "status": "ok",
                "stock_id": sid,
                "stock_name": disk.get("stock_name") or stock_name or sid,
                "sub_industry": disk.get("sub_industry") or sub_industry or "自訂匯入",
                "market": "TW",
                "updated_at": disk.get("updated_at"),
                "records": slice_records_by_start(existing_records, start_date),
                "quarterly_eps": existing_q_eps,
                "from_cache": True,
                "meta_updated": False,
            }

    resolved_name = (disk.get("stock_name") if disk else "") or stock_name or sid
    resolved_sub = (disk.get("sub_industry") if disk else "") or sub_industry or "自訂匯入"
    meta_updated = False

    # 優先從 V11 主記憶體取得名稱與產業別，省下 TaiwanStockInfo API 額度
    if v11_meta:
        v_name = str(v11_meta.get("name") or "").strip()
        v_ind = str(v11_meta.get("industry") or "").strip()
        if v_name and (needs_info or resolved_name == sid or resolved_name.startswith("台股 ")):
            resolved_name = v_name
            meta_updated = True
        if v_ind and resolved_sub in ("", "自訂匯入", "未分類"):
            resolved_sub = v_ind
            meta_updated = True
        if v_name:
            needs_info = False

    if needs_info or resolved_name == sid or resolved_name.startswith("台股 "):
        try:
            info_rows = call_finmind("TaiwanStockInfo", sid, token=token, start_date=None, timeout=15)
            if info_rows:
                first = info_rows[0]
                if first.get("stock_name"):
                    resolved_name = str(first["stock_name"]).strip()
                    meta_updated = True
                if first.get("industry_category") and resolved_sub in ("", "自訂匯入", "未分類"):
                    resolved_sub = str(first["industry_category"]).strip()
                    meta_updated = True
        except Exception:
            pass

    can_tail_update = (
        not force
        and len(existing_records) > 0
        and (not need_price or existing_has_close)
        and (not need_fin or existing_has_fin)
        and bool(latest_date)
    )
    req_start = _shift_date_str(str(latest_date), -7) if can_tail_update else START_DATE

    per_rows = call_finmind("TaiwanStockPER", sid, token=token, start_date=req_start)
    if not per_rows and not can_tail_update:
        raise ValueError(f"FinMind 查無 {sid} 的本益比 (TaiwanStockPER) 歷史資料。")

    price_map: Dict[str, float] = {}
    if need_price:
        price_rows = call_finmind("TaiwanStockPrice", sid, token=token, start_date=req_start)
        for pr in price_rows:
            d_str = str(pr.get("date") or "").strip()
            c_val = _to_float(pr.get("close"))
            if d_str and c_val is not None and c_val > 0:
                price_map[d_str] = c_val

    incoming: List[dict] = []
    for r in per_rows:
        d_str = str(r.get("date") or "").strip()
        if not d_str:
            continue
        per_val = _to_float(r.get("PER"))
        pbr_val = _to_float(r.get("PBR"))
        yld_val = _to_float(r.get("dividend_yield"))
        close_val = price_map.get(d_str)
        ttm_eps = round(close_val / per_val, 4) if (close_val is not None and per_val is not None and per_val > 0) else None
        incoming.append({
            "date": d_str,
            "close": round(close_val, 2) if close_val is not None else None,
            "PER": round(per_val, 2) if per_val is not None else 0.0,
            "PBR": round(pbr_val, 2) if pbr_val is not None else 0.0,
            "dividend_yield": round(yld_val, 2) if yld_val is not None else None,
            "ttm_eps": ttm_eps,
        })

    if can_tail_update:
        by_date: Dict[str, dict] = {
            str(r["date"]): dict(r)
            for r in existing_records
            if isinstance(r, dict) and r.get("date")
        }
        for rec in incoming:
            d_str = rec["date"]
            prev = by_date.get(d_str)
            close_val = rec["close"] if rec["close"] is not None else (_to_float(prev.get("close")) if prev else None)
            per_val = rec["PER"]
            ttm_eps = round(close_val / per_val, 4) if (close_val is not None and per_val and per_val > 0) else rec["ttm_eps"]
            by_date[d_str] = {**rec, "close": round(close_val, 2) if close_val is not None else None, "ttm_eps": ttm_eps}
        merged_records = [by_date[k] for k in sorted(by_date.keys())]
    else:
        merged_records = sorted(incoming, key=lambda x: x["date"])

    q_eps_list = list(existing_q_eps)
    if need_fin and (force or not existing_has_fin):
        try:
            fin_rows = call_finmind("TaiwanStockFinancialStatements", sid, token=token, start_date=START_DATE)
            parsed_eps = []
            for fr in fin_rows:
                if fr.get("type") != "EPS":
                    continue
                d_str = str(fr.get("date") or "").strip()
                val = _to_float(fr.get("value"))
                if d_str and val is not None:
                    parsed_eps.append({"date": d_str, "year": int(d_str[:4]), "eps": val})
            q_eps_list = sorted(parsed_eps, key=lambda x: x["date"])
        except Exception:
            pass

    now_iso = datetime.now(timezone.utc).isoformat()
    saved = write_disk_cache(sid, {
        "stock_id": sid,
        "stock_name": resolved_name,
        "sub_industry": resolved_sub,
        "market": "TW",
        "updated_at": now_iso,
        "records": merged_records,
        "quarterly_eps": q_eps_list,
    })
    return {
        "status": "ok",
        **saved,
        "records": slice_records_by_start(saved["records"], start_date),
        "from_cache": False,
        "meta_updated": meta_updated,
        "tail_updated": can_tail_update,
    }
