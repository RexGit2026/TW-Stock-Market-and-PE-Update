# -*- coding: utf-8 -*-
"""
台美股 PE 趨勢模組 — 美股資料抓取引擎 (Yahoo Finance v8 + SEC EDGAR XBRL)
"""

import threading
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import pandas as pd
import requests

from .cache_store import (
    is_cache_fresh,
    read_disk_cache,
    sanitize_stock_id,
    slice_records_by_start,
    write_disk_cache,
)
from .config import EXTENDED_US_NAMES, SEC_HEADERS, START_DATE, YAHOO_HEADERS

_SEC_TITLE_MAP: Dict[str, str] = {}
_CIK_MAP_CACHE: Optional[Dict[str, str]] = None
_CIK_LOCK = threading.Lock()
_STOCK_DATA_CACHE: Dict[str, dict] = {}
_CACHE_LOCK = threading.Lock()


def get_memory_cache_count() -> int:
    with _CACHE_LOCK:
        return len(_STOCK_DATA_CACHE)


def clear_memory_cache(stock_id: Optional[str] = None) -> None:
    with _CACHE_LOCK:
        if stock_id:
            sid = sanitize_stock_id(stock_id)
            if not sid:
                return
            for k in [key for key in _STOCK_DATA_CACHE if key.startswith(f"{sid}:")]:
                del _STOCK_DATA_CACHE[k]
        else:
            _STOCK_DATA_CACHE.clear()


def fetch_sec_cik_map() -> Dict[str, str]:
    url = "https://www.sec.gov/files/company_tickers.json"
    resp = requests.get(url, headers=SEC_HEADERS, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    cik_map: Dict[str, str] = {}
    title_map: Dict[str, str] = {}
    for item in data.values():
        ticker = str(item.get("ticker", "")).upper().strip()
        cik = str(item.get("cik_str", "")).zfill(10)
        title = str(item.get("title", "")).strip()
        if ticker:
            cik_map[ticker] = cik
            if title:
                title_map[ticker] = title
    _SEC_TITLE_MAP.clear()
    _SEC_TITLE_MAP.update(title_map)
    return cik_map


def get_cached_cik_map() -> Dict[str, str]:
    global _CIK_MAP_CACHE
    with _CIK_LOCK:
        if _CIK_MAP_CACHE is None:
            _CIK_MAP_CACHE = fetch_sec_cik_map()
        return _CIK_MAP_CACHE


def fetch_sec_company_facts(cik10: str) -> Optional[dict]:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
    try:
        resp = requests.get(url, headers=SEC_HEADERS, timeout=25)
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception:
        return None


def get_future_split_factor(filed_dt: pd.Timestamp, splits: pd.Series) -> float:
    if splits.empty:
        return 1.0
    later = splits[splits.index > filed_dt]
    if later.empty:
        return 1.0
    return float(later.prod())


def extract_sec_facts_df(
    facts_json: dict,
    tag_candidates: List[Tuple[str, str]],
    unit_key: str,
    valid_forms: Tuple[str, ...] = ("10-Q", "10-K", "10-Q/A", "10-K/A", "20-F"),
) -> pd.DataFrame:
    facts_root = facts_json.get("facts", {})
    rows = []
    for taxonomy, tag in tag_candidates:
        tag_obj = facts_root.get(taxonomy, {}).get(tag)
        if not tag_obj:
            continue
        unit_records = tag_obj.get("units", {}).get(unit_key, [])
        if not unit_records:
            continue
        for rec in unit_records:
            form = str(rec.get("form", ""))
            if valid_forms and form not in valid_forms:
                continue
            val = rec.get("val")
            end = rec.get("end")
            filed = rec.get("filed")
            if val is None or not end or not filed:
                continue
            rows.append({
                "start": rec.get("start"),
                "end": pd.to_datetime(end),
                "filed": pd.to_datetime(filed),
                "val": float(val),
                "form": form,
                "priority": tag_candidates.index((taxonomy, tag)),
            })
    if not rows:
        return pd.DataFrame()
    out_df = pd.DataFrame(rows)
    out_df["end"] = pd.to_datetime(out_df["end"]).astype("datetime64[ns]")
    out_df["filed"] = pd.to_datetime(out_df["filed"]).astype("datetime64[ns]")
    return out_df


def build_ttm_eps_series(facts_json: dict, splits: pd.Series) -> pd.DataFrame:
    eps_tags = [
        ("us-gaap", "EarningsPerShareDiluted"),
        ("us-gaap", "EarningsPerShareBasic"),
        ("ifrs-full", "DilutedEarningsLossPerShare"),
        ("ifrs-full", "BasicEarningsLossPerShare"),
    ]
    df = extract_sec_facts_df(facts_json, eps_tags, "USD/shares")
    if df.empty or df["start"].isna().all():
        return pd.DataFrame(columns=["filed", "ttm_eps"])

    df = df.dropna(subset=["start"]).copy()
    df["start"] = pd.to_datetime(df["start"]).astype("datetime64[ns]")
    df["days"] = (df["end"] - df["start"]).dt.days
    df["adj_val"] = [
        v / get_future_split_factor(f, splits)
        for v, f in zip(df["val"], df["filed"])
    ]
    df = df.sort_values(["priority", "filed"], ascending=[True, True])
    df = df.drop_duplicates(subset=["start", "end"], keep="last")

    q_df = df[(df["days"] >= 70) & (df["days"] <= 115)].copy()
    a_df = df[(df["days"] >= 340) & (df["days"] <= 385)].copy()

    if q_df.empty and not a_df.empty:
        out = a_df[["filed", "adj_val"]].rename(columns={"adj_val": "ttm_eps"})
        return out.sort_values("filed").drop_duplicates(subset=["filed"], keep="last")
    if q_df.empty:
        return pd.DataFrame(columns=["filed", "ttm_eps"])

    q_records = q_df[["end", "filed", "adj_val"]].to_dict("records")
    existing_q_ends = set(q_df["end"])

    for _, a_row in a_df.iterrows():
        a_end = a_row["end"]
        has_q4 = any(abs((qe - a_end).days) <= 15 for qe in existing_q_ends)
        if has_q4:
            continue
        prev_3q = q_df[
            (q_df["end"] < a_end - pd.Timedelta(days=45))
            & (q_df["end"] >= a_end - pd.Timedelta(days=320))
        ].sort_values("end").tail(3)
        if len(prev_3q) == 3:
            q4_val = a_row["adj_val"] - prev_3q["adj_val"].sum()
            q_records.append({"end": a_end, "filed": a_row["filed"], "adj_val": q4_val})
            existing_q_ends.add(a_end)

    all_q = pd.DataFrame(q_records)
    all_q = all_q.sort_values(["end", "filed"]).drop_duplicates(subset=["end"], keep="last")
    all_q = all_q.sort_values("end").reset_index(drop=True)
    all_q["ttm_eps"] = all_q["adj_val"].rolling(window=4, min_periods=4).sum()
    ttm_df = all_q.dropna(subset=["ttm_eps"])[["filed", "ttm_eps"]].copy()

    if not a_df.empty and not ttm_df.empty:
        earliest_ttm = ttm_df["filed"].min()
        early_a = a_df[a_df["filed"] < earliest_ttm][["filed", "adj_val"]].rename(columns={"adj_val": "ttm_eps"})
        if not early_a.empty:
            ttm_df = pd.concat([early_a, ttm_df], ignore_index=True)

    return ttm_df.sort_values("filed").drop_duplicates(subset=["filed"], keep="last")


def build_bvps_series(facts_json: dict, splits: pd.Series) -> pd.DataFrame:
    eq_tags = [
        ("us-gaap", "StockholdersEquity"),
        ("us-gaap", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
        ("ifrs-full", "EquityAttributableToOwnersOfParent"),
        ("ifrs-full", "Equity"),
    ]
    sh_tags = [
        ("dei", "EntityCommonStockSharesOutstanding"),
        ("us-gaap", "CommonStockSharesOutstanding"),
        ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"),
    ]

    eq_df = extract_sec_facts_df(facts_json, eq_tags, "USD")
    sh_df = extract_sec_facts_df(facts_json, sh_tags, "shares")
    if eq_df.empty or sh_df.empty:
        return pd.DataFrame(columns=["filed", "bvps"])

    eq_df = eq_df.sort_values(["priority", "filed"]).drop_duplicates(subset=["end"], keep="last").sort_values("filed")
    sh_df = sh_df.sort_values(["priority", "filed"]).drop_duplicates(subset=["end"], keep="last").sort_values("filed")
    sh_df["adj_shares"] = [v * get_future_split_factor(f, splits) for v, f in zip(sh_df["val"], sh_df["filed"])]

    merged = pd.merge_asof(
        eq_df[["filed", "val"]].rename(columns={"val": "equity"}).sort_values("filed"),
        sh_df[["filed", "adj_shares"]].sort_values("filed"),
        on="filed",
        direction="nearest",
        tolerance=pd.Timedelta(days=60),
    ).dropna(subset=["equity", "adj_shares"])

    merged = merged[merged["adj_shares"] > 0].copy()
    merged["bvps"] = merged["equity"] / merged["adj_shares"]
    return merged[["filed", "bvps"]].sort_values("filed").drop_duplicates(subset=["filed"], keep="last")


def _unix_to_ny_date(ts_list: List[int]) -> pd.DatetimeIndex:
    dt = pd.to_datetime(ts_list, unit="s", utc=True)
    try:
        dt = dt.tz_convert("America/New_York")
    except Exception:
        pass
    return dt.tz_localize(None).normalize().astype("datetime64[ns]")


def fetch_yahoo_history(ticker: str, start_date: str = "2006-01-01") -> Tuple[pd.DataFrame, pd.Series]:
    period1 = int(pd.Timestamp(start_date, tz="UTC").timestamp())
    period2 = int(time.time())
    params = {
        "period1": period1,
        "period2": period2,
        "interval": "1d",
        "events": "div,splits",
        "includeAdjustedClose": "true",
    }

    data = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/{ticker}"
        try:
            resp = requests.get(url, params=params, headers=YAHOO_HEADERS, timeout=20)
            if resp.status_code == 200:
                data = resp.json()
                break
        except Exception:
            continue

    if not data:
        return pd.DataFrame(), pd.Series(dtype=float)

    results = data.get("chart", {}).get("result") or []
    if not results:
        return pd.DataFrame(), pd.Series(dtype=float)

    res = results[0]
    timestamps = res.get("timestamp") or []
    quotes = (res.get("indicators", {}).get("quote") or [{}])[0]
    closes = quotes.get("close") or []
    if not timestamps or not closes:
        return pd.DataFrame(), pd.Series(dtype=float)

    dates = _unix_to_ny_date(timestamps)
    hist = pd.DataFrame({"Close": closes}, index=dates)
    hist["Close"] = pd.to_numeric(hist["Close"], errors="coerce")
    hist = hist.dropna(subset=["Close"])
    hist = hist[~hist.index.duplicated(keep="last")].sort_index()

    events = res.get("events") or {}
    div_dict = events.get("dividends") or {}
    if div_dict:
        div_dates = _unix_to_ny_date([int(v["date"]) for v in div_dict.values()])
        div_vals = [float(v.get("amount", 0.0)) for v in div_dict.values()]
        div_series = pd.Series(div_vals, index=div_dates).groupby(level=0).sum()
        combined_idx = hist.index.union(div_series.index).sort_values()
        ttm_div = div_series.reindex(combined_idx, fill_value=0.0).rolling("365D").sum()
        hist["ttm_div"] = ttm_div.reindex(hist.index).fillna(0.0)
    else:
        hist["ttm_div"] = 0.0

    hist["dividend_yield"] = (hist["ttm_div"] / hist["Close"] * 100.0).where(hist["Close"] > 0, 0.0)

    split_dict = events.get("splits") or {}
    if split_dict:
        sp_dates = _unix_to_ny_date([int(v["date"]) for v in split_dict.values()])
        sp_ratios = [
            float(v["numerator"]) / float(v["denominator"])
            for v in split_dict.values()
            if float(v.get("denominator", 0) or 0) > 0
        ]
        splits = pd.Series(sp_ratios, index=sp_dates[:len(sp_ratios)]).groupby(level=0).prod().sort_index()
        splits = splits[splits > 0]
    else:
        splits = pd.Series(dtype=float)

    return hist, splits


def process_us_stock(
    ticker: str,
    stock_name: str,
    sub_industry: str,
    cik_map: Dict[str, str],
) -> Optional[pd.DataFrame]:
    clean_name = stock_name.replace(",", " ").strip()
    clean_sub = sub_industry.replace(",", " ").strip()

    hist, splits = fetch_yahoo_history(ticker, start_date="2006-01-01")
    if hist.empty:
        return None
    time.sleep(0.15)

    cik10 = cik_map.get(ticker.upper())
    ttm_df = pd.DataFrame(columns=["filed", "ttm_eps"])
    bvps_df = pd.DataFrame(columns=["filed", "bvps"])

    if cik10:
        facts_json = fetch_sec_company_facts(cik10)
        if facts_json:
            ttm_df = build_ttm_eps_series(facts_json, splits)
            bvps_df = build_bvps_series(facts_json, splits)
        time.sleep(0.1)

    daily = pd.DataFrame({
        "date": pd.to_datetime(hist.index).astype("datetime64[ns]"),
        "close": hist["Close"].values,
        "dividend_yield": hist["dividend_yield"].values,
    }).sort_values("date")

    if not ttm_df.empty:
        ttm_merge = ttm_df.rename(columns={"filed": "date"}).copy()
        ttm_merge["date"] = pd.to_datetime(ttm_merge["date"]).astype("datetime64[ns]")
        daily = pd.merge_asof(daily, ttm_merge.sort_values("date"), on="date", direction="backward")
    else:
        daily["ttm_eps"] = float("nan")

    if not bvps_df.empty:
        bvps_merge = bvps_df.rename(columns={"filed": "date"}).copy()
        bvps_merge["date"] = pd.to_datetime(bvps_merge["date"]).astype("datetime64[ns]")
        daily = pd.merge_asof(daily, bvps_merge.sort_values("date"), on="date", direction="backward")
    else:
        daily["bvps"] = float("nan")

    daily = daily[daily["date"] >= pd.to_datetime(START_DATE)].copy()
    daily = daily[daily["close"] > 0].copy()
    daily["PER"] = (daily["close"] / daily["ttm_eps"]).where(daily["ttm_eps"] > 0, 0.0)
    daily["PBR"] = (daily["close"] / daily["bvps"]).where(daily["bvps"] > 0, 0.0)

    return pd.DataFrame({
        "date": daily["date"].dt.strftime("%Y-%m-%d"),
        "stock_id": ticker.upper(),
        "stock_name": clean_name,
        "sub_industry": clean_sub,
        "close": daily["close"].round(2),
        "PER": daily["PER"].fillna(0.0).round(2),
        "PBR": daily["PBR"].fillna(0.0).round(2),
        "dividend_yield": daily["dividend_yield"].fillna(0.0).round(2),
        "ttm_eps": daily["ttm_eps"].apply(lambda x: f"{x:.4f}" if pd.notna(x) else ""),
    })


def query_us_ticker(
    ticker: str,
    start_date: str = START_DATE,
    force: bool = False,
    max_age_hours: float = 24.0,
) -> dict:
    tk = sanitize_stock_id(ticker)
    if not tk:
        raise ValueError(f"無效的美股代號：{ticker}")
    cache_key = f"{tk}:{start_date}"

    if not force:
        with _CACHE_LOCK:
            if cache_key in _STOCK_DATA_CACHE:
                cached = _STOCK_DATA_CACHE[cache_key]
                mem_recs = cached.get("records") or []
                mem_latest = mem_recs[-1].get("date") if mem_recs and isinstance(mem_recs[-1], dict) else None
                if is_cache_fresh(cached.get("updated_at"), max_age_hours, mem_latest, "US"):
                    return {**cached, "status": "ok", "from_cache": True}

        disk = read_disk_cache(tk)
        disk_recs = disk.get("records") if disk and isinstance(disk.get("records"), list) else []
        disk_latest = disk_recs[-1].get("date") if disk_recs and isinstance(disk_recs[-1], dict) else None
        if disk and disk_recs and is_cache_fresh(disk.get("updated_at"), max_age_hours, disk_latest, "US"):
            recs = slice_records_by_start(disk_recs, start_date)
            if recs:
                payload = {
                    "status": "ok",
                    "stock_id": tk,
                    "stock_name": disk.get("stock_name") or tk,
                    "sub_industry": disk.get("sub_industry") or "美股自訂",
                    "market": "US",
                    "updated_at": disk.get("updated_at"),
                    "records": recs,
                    "quarterly_eps": disk.get("quarterly_eps") or [],
                    "from_cache": True,
                }
                with _CACHE_LOCK:
                    _STOCK_DATA_CACHE[cache_key] = payload
                return payload

    cik_map = get_cached_cik_map()
    sec_title = _SEC_TITLE_MAP.get(tk)
    default_name = sec_title if sec_title else tk
    name, sub = EXTENDED_US_NAMES.get(tk, (default_name, "美股自訂"))
    df = process_us_stock(tk, name, sub, cik_map)
    if df is None or df.empty:
        raise ValueError(f"無法取得 {tk} 的有效股價或財報資料，請確認美股代號是否正確。")

    all_records = []
    for row in df.itertuples(index=False):
        eps_val = float(row.ttm_eps) if row.ttm_eps != "" else None
        all_records.append({
            "date": row.date,
            "close": float(row.close),
            "PER": float(row.PER),
            "PBR": float(row.PBR),
            "dividend_yield": float(row.dividend_yield),
            "ttm_eps": eps_val,
        })

    now_iso = datetime.now(timezone.utc).isoformat()
    full_payload = {
        "stock_id": tk,
        "stock_name": name,
        "sub_industry": sub,
        "market": "US",
        "updated_at": now_iso,
        "records": all_records,
        "quarterly_eps": [],
    }
    try:
        write_disk_cache(tk, full_payload)
    except Exception:
        pass

    sliced = slice_records_by_start(all_records, start_date) if (start_date and start_date != START_DATE) else all_records
    payload = {
        "status": "ok",
        **full_payload,
        "records": sliced,
        "from_cache": False,
    }
    with _CACHE_LOCK:
        _STOCK_DATA_CACHE[cache_key] = payload
    return payload
