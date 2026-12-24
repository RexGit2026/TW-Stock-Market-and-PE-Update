# -*- coding: utf-8 -*-
"""
台美股 PE 趨勢模組 — 磁碟快取、原子寫入與單一真相交易日新鮮度判定
"""

import json
import os
import re
import threading
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from .config import PE_TREND_CACHE_DIR

_FILE_LOCK = threading.Lock()


def sanitize_stock_id(raw: str) -> Optional[str]:
    if not raw:
        return None
    s = str(raw).strip().upper()
    if ".." in s or "/" in s or "\\" in s:
        return None
    if not re.match(r"^[A-Z0-9._-]{1,20}$", s):
        return None
    return s


def infer_market(stock_id: str) -> str:
    sid = str(stock_id or "").strip().upper()
    return "US" if re.match(r"^[A-Z]{1,6}([.-][A-Z]{1,2})?$", sid) else "TW"


def atomic_write_json(path: str, payload: dict) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp.{threading.get_ident()}"
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    with _FILE_LOCK:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(raw)
        os.replace(tmp_path, path)


def read_json_file(path: str) -> Optional[dict]:
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _cache_file_path(stock_id: str) -> Optional[str]:
    sid = sanitize_stock_id(stock_id)
    if not sid:
        return None
    os.makedirs(PE_TREND_CACHE_DIR, exist_ok=True)
    target = os.path.realpath(os.path.join(PE_TREND_CACHE_DIR, f"{sid}.json"))
    cache_root = os.path.realpath(PE_TREND_CACHE_DIR)
    if not target.startswith(cache_root + os.sep):
        return None
    return target


def _shift_to_prev_weekday(d: date) -> date:
    prev = d - timedelta(days=1)
    while prev.weekday() >= 5:
        prev -= timedelta(days=1)
    return prev


def _last_weekday_on_or_before(d: date) -> date:
    cur = d
    while cur.weekday() >= 5:
        cur -= timedelta(days=1)
    return cur


def _get_ny_now(now_utc: datetime) -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return now_utc.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return now_utc.astimezone(timezone(timedelta(hours=-5)))


def get_expected_latest_trading_date(market: str = "US", now_utc: Optional[datetime] = None) -> str:
    ref_utc = now_utc.astimezone(timezone.utc) if now_utc else datetime.now(timezone.utc)
    if str(market).upper() == "TW":
        local_dt = ref_utc.astimezone(timezone(timedelta(hours=8)))
        if local_dt.weekday() < 5:
            if (local_dt.hour, local_dt.minute) >= (18, 30):
                return local_dt.date().isoformat()
            return _shift_to_prev_weekday(local_dt.date()).isoformat()
        return _last_weekday_on_or_before(local_dt.date()).isoformat()

    ny_dt = _get_ny_now(ref_utc)
    if ny_dt.weekday() < 5:
        if (ny_dt.hour, ny_dt.minute) >= (17, 0):
            return ny_dt.date().isoformat()
        return _shift_to_prev_weekday(ny_dt.date()).isoformat()
    return _last_weekday_on_or_before(ny_dt.date()).isoformat()


def is_cache_fresh(
    updated_at_iso: Optional[str],
    max_age_hours: float,
    latest_date: Optional[str] = None,
    market: str = "US",
    now_utc: Optional[datetime] = None,
) -> bool:
    if max_age_hours is None or max_age_hours <= 0:
        return True
    if not updated_at_iso:
        return False
    try:
        s = str(updated_at_iso).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ref_utc = now_utc.astimezone(timezone.utc) if now_utc else datetime.now(timezone.utc)
        age_sec = (ref_utc - dt.astimezone(timezone.utc)).total_seconds()
        if age_sec > max_age_hours * 3600.0:
            return False
        if latest_date:
            expected = get_expected_latest_trading_date(market, ref_utc)
            if str(latest_date) >= expected:
                return True
            # 若落後預期最新交易日：2 小時內冷卻（避免休市重複打 API），超過 2 小時即補抓
            return age_sec < 2 * 3600.0
        return True
    except Exception:
        return False


def slice_records_by_start(records: list, start_date: str) -> list:
    if not start_date:
        return records
    return [r for r in records if isinstance(r, dict) and str(r.get("date", "")) >= start_date]


def read_disk_cache(stock_id: str) -> Optional[dict]:
    path = _cache_file_path(stock_id)
    if not path:
        return None
    return read_json_file(path)


def write_disk_cache(stock_id: str, payload: dict) -> dict:
    sid = sanitize_stock_id(stock_id)
    if not sid:
        raise ValueError(f"無效的股票代號: {stock_id}")
    path = _cache_file_path(sid)
    if not path:
        raise ValueError(f"無效的快取路徑: {stock_id}")
    records = payload.get("records") if isinstance(payload.get("records"), list) else []
    quarterly_eps = payload.get("quarterly_eps") if isinstance(payload.get("quarterly_eps"), list) else []
    market = payload.get("market") or infer_market(sid)
    normalized = {
        "stock_id": sid,
        "stock_name": str(payload.get("stock_name") or sid),
        "sub_industry": str(payload.get("sub_industry") or ("美股自訂" if market == "US" else "自訂匯入")),
        "market": market,
        "updated_at": str(payload.get("updated_at") or datetime.now(timezone.utc).isoformat()),
        "records": records,
        "quarterly_eps": quarterly_eps,
    }
    atomic_write_json(path, normalized)
    return normalized


def read_batch_disk_cache(ids: List[str]) -> Dict[str, dict]:
    data: Dict[str, dict] = {}
    for raw_id in ids:
        sid = sanitize_stock_id(raw_id)
        if not sid:
            continue
        cached = read_disk_cache(sid)
        if cached:
            data[sid] = cached
    return data


def list_disk_cache_index() -> Dict[str, dict]:
    if not os.path.isdir(PE_TREND_CACHE_DIR):
        return {}
    index: Dict[str, dict] = {}
    for fn in os.listdir(PE_TREND_CACHE_DIR):
        if not fn.lower().endswith(".json"):
            continue
        full = os.path.join(PE_TREND_CACHE_DIR, fn)
        data = read_json_file(full)
        if not isinstance(data, dict):
            continue
        sid = sanitize_stock_id(data.get("stock_id") or fn[:-5])
        if not sid:
            continue
        records = data.get("records") if isinstance(data.get("records"), list) else []
        latest_date = records[-1].get("date") if records and isinstance(records[-1], dict) else None
        index[sid] = {
            "stock_id": sid,
            "stock_name": data.get("stock_name") or sid,
            "sub_industry": data.get("sub_industry") or "",
            "market": data.get("market") or infer_market(sid),
            "updated_at": data.get("updated_at"),
            "count": len(records),
            "latest_date": latest_date,
        }
    return index


def clear_disk_cache(stock_id: Optional[str] = None) -> int:
    removed = 0
    if stock_id:
        sid = sanitize_stock_id(stock_id)
        if not sid:
            raise ValueError("無效的股票代號")
        cpath = _cache_file_path(sid)
        if cpath and os.path.isfile(cpath):
            os.remove(cpath)
            removed = 1
        return removed

    if os.path.isdir(PE_TREND_CACHE_DIR):
        for fn in os.listdir(PE_TREND_CACHE_DIR):
            if fn.lower().endswith(".json"):
                try:
                    os.remove(os.path.join(PE_TREND_CACHE_DIR, fn))
                    removed += 1
                except Exception:
                    pass
    return removed
