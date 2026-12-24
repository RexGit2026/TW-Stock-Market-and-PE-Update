# -*- coding: utf-8 -*-
"""
上市櫃試算儀表板 V11 — 歷史波動率與分市場 Beta(1Y) 計算引擎
特色：
  1. 透過 Yahoo Spark 批次 API (20 檔/批、10 執行緒併發) 高速取得全市場 ~1,970 檔與 ^TWII 近 1 年日收盤價。
  2. 年化波動率：
     - HV(1Y)%：近 1 年 (最多 250 交易日) 日報酬年化標準差 (ddof=1, * sqrt(252) * 100)
     - HV(60D)%：近 60 交易日日報酬年化標準差 (ddof=1, * sqrt(252) * 100)
  3. Beta(1Y)：
     - 上市股：對加權指數 (^TWII) 近 1 年日報酬計算 Cov(r_i, r_m) / Var(r_m)
     - 上櫃股：對「上櫃全體市值加權指數」近 1 年日報酬序列計算 Cov(r_i, r_m) / Var(r_m)
  4. 每日自動快取於 cache/risk_metrics_cache.json，盤中即時更新零負擔。
Producer : Rex
"""

import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import requests

from constants import HEADERS, TZ_TW, now_tw

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "cache")
RISK_CACHE_PATH = os.path.join(CACHE_DIR, "risk_metrics_cache.json")


def _ensure_cache_dir() -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)


def _fetch_spark_batch(symbols: List[str], timeout: float = 10.0) -> Dict[str, Dict[str, float]]:
    """呼叫 Yahoo v8/finance/spark 批次取得近 1 年日收盤序列 {sym: {YYYY-MM-DD: close}}。"""
    if not symbols:
        return {}
    url = f"https://query1.finance.yahoo.com/v8/finance/spark?symbols={','.join(symbols)}&range=1y&interval=1d"
    out: Dict[str, Dict[str, float]] = {}
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout, verify=False)
        if r.status_code != 200:
            return out
        data = r.json()
        if not isinstance(data, dict):
            return out
        for sym, payload in data.items():
            if not isinstance(payload, dict):
                continue
            ts_list = payload.get("timestamp") or []
            cl_list = payload.get("close") or []
            series: Dict[str, float] = {}
            for ts, cl in zip(ts_list, cl_list):
                if ts is None or cl is None:
                    continue
                try:
                    fv = float(cl)
                    if fv <= 0 or math.isnan(fv) or math.isinf(fv):
                        continue
                    d_str = datetime.fromtimestamp(float(ts), tz=TZ_TW).strftime("%Y-%m-%d")
                    series[d_str] = fv
                except Exception:
                    continue
            if len(series) >= 15:
                out[sym] = series
    except Exception:
        pass
    return out


def _series_to_returns(close_map: Dict[str, float]) -> Dict[str, float]:
    """將 {date: close} 轉為日簡單報酬率 {date: ret}。"""
    dates = sorted(close_map.keys())
    rets: Dict[str, float] = {}
    for i in range(1, len(dates)):
        d_prev, d_curr = dates[i - 1], dates[i]
        c_prev, c_curr = close_map[d_prev], close_map[d_curr]
        if c_prev > 0 and c_curr > 0:
            r = (c_curr - c_prev) / c_prev
            if -0.95 < r < 5.0:
                rets[d_curr] = r
    return rets


def _build_tpex_mcap_returns(
    tpex_records: List[Dict[str, Any]],
    closes_by_sym: Dict[str, Dict[str, float]],
) -> Dict[str, float]:
    """以所有有效上櫃普通股建立近 1 年「上櫃市值加權指數」日報酬序列。"""
    all_dates_set = set()
    active_items: List[Tuple[float, Dict[str, float]]] = []
    for r in tpex_records:
        sh = float(r.get("shares") or 0.0)
        if sh <= 0:
            continue
        sym = f"{r['code']}.TWO"
        cmap = closes_by_sym.get(sym)
        if cmap and len(cmap) >= 20:
            active_items.append((sh, cmap))
            all_dates_set.update(cmap.keys())

    sorted_dates = sorted(all_dates_set)
    tpex_rets: Dict[str, float] = {}
    if len(sorted_dates) < 30 or len(active_items) < 50:
        return tpex_rets

    for i in range(1, len(sorted_dates)):
        d_prev, d_curr = sorted_dates[i - 1], sorted_dates[i]
        num = 0.0
        den = 0.0
        cnt = 0
        for sh, cmap in active_items:
            cp = cmap.get(d_prev)
            cc = cmap.get(d_curr)
            if cp and cc and cp > 0 and cc > 0:
                # 排除異常跳價 (>50% 單日跳空，多半為未還原分割)
                if abs((cc - cp) / cp) <= 0.45:
                    den += cp * sh
                    num += cc * sh
                    cnt += 1
        if cnt >= 150 and den > 0:
            tpex_rets[d_curr] = (num / den) - 1.0
    return tpex_rets


def _calc_hv(rets_sorted_vals: List[float], window: int, min_obs: int) -> Optional[float]:
    if len(rets_sorted_vals) < min_obs:
        return None
    sub = np.array(rets_sorted_vals[-window:], dtype=float)
    std_val = float(np.std(sub, ddof=1))
    if math.isnan(std_val) or math.isinf(std_val):
        return None
    return round(std_val * math.sqrt(252.0) * 100.0, 2)


def _calc_beta(
    stock_rets: Dict[str, float],
    bench_rets: Dict[str, float],
    min_obs: int = 30,
) -> Optional[float]:
    common = sorted(set(stock_rets.keys()) & set(bench_rets.keys()))
    if len(common) < min_obs:
        return None
    rs = np.array([stock_rets[d] for d in common], dtype=float)
    rm = np.array([bench_rets[d] for d in common], dtype=float)
    var_m = float(np.var(rm, ddof=1))
    if var_m <= 1e-12:
        return None
    cov = float(np.cov(rs, rm, ddof=1)[0, 1])
    beta = cov / var_m
    if math.isnan(beta) or math.isinf(beta):
        return None
    return round(beta, 4)


def _load_risk_cache() -> Optional[Tuple[Dict[str, Dict[str, Any]], str]]:
    if not os.path.exists(RISK_CACHE_PATH):
        return None
    try:
        with open(RISK_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        today_str = now_tw().strftime("%Y-%m-%d")
        metrics = data.get("metrics")
        if data.get("cache_date") == today_str and isinstance(metrics, dict) and len(metrics) >= 1200:
            return metrics, str(data.get("timestamp") or today_str)
    except Exception:
        pass
    return None


def _save_risk_cache(metrics: Dict[str, Dict[str, Any]], timestamp: str) -> None:
    _ensure_cache_dir()
    try:
        with open(RISK_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "cache_date": now_tw().strftime("%Y-%m-%d"),
                    "timestamp": timestamp,
                    "metrics": metrics,
                },
                f,
                ensure_ascii=False,
            )
    except Exception:
        pass


def fetch_and_compute_risk_metrics(records: List[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], str]:
    """平行抓取近 1 年日收盤並計算 HV(1Y)%、HV(60D)%、分市場 Beta(1Y)。"""
    t0 = time.monotonic()
    print("[風險指標] 平行抓取近 1 年日收盤價以計算 HV(1Y)、HV(60D) 與分市場 Beta(1Y)...")

    sym_list: List[str] = ["^TWII"]
    for r in records:
        cd = str(r.get("code") or "").strip()
        if not cd:
            continue
        sfx = ".TWO" if r.get("market") == "上櫃" else ".TW"
        sym_list.append(f"{cd}{sfx}")

    batches = [sym_list[i : i + 20] for i in range(0, len(sym_list), 20)]
    closes_by_sym: Dict[str, Dict[str, float]] = {}

    with ThreadPoolExecutor(max_workers=10) as pool:
        futs = {pool.submit(_fetch_spark_batch, b, 10.0): b for b in batches}
        failed_batches: List[List[str]] = []
        for fut in as_completed(futs):
            res = fut.result()
            if res:
                closes_by_sym.update(res)
            else:
                failed_batches.append(futs[fut])

    # 對失敗批次重試一次（拆成較小批次提高成功率）
    if failed_batches:
        retry_syms = [s for b in failed_batches for s in b]
        retry_batches = [retry_syms[i : i + 10] for i in range(0, len(retry_syms), 10)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            for res in pool.map(lambda b: _fetch_spark_batch(b, 12.0), retry_batches):
                if res:
                    closes_by_sym.update(res)

    twii_rets = _series_to_returns(closes_by_sym.get("^TWII", {}))
    tpex_records = [r for r in records if r.get("market") == "上櫃"]
    tpex_bench_rets = _build_tpex_mcap_returns(tpex_records, closes_by_sym)

    metrics: Dict[str, Dict[str, Any]] = {}
    cnt_hv1y = 0
    cnt_beta_tw = 0
    cnt_beta_tp = 0

    for r in records:
        mkt = r.get("market", "上市")
        code = str(r.get("code") or "").strip()
        sym = f"{code}.TWO" if mkt == "上櫃" else f"{code}.TW"
        cmap = closes_by_sym.get(sym)
        if not cmap:
            continue
        s_rets = _series_to_returns(cmap)
        sorted_vals = [s_rets[d] for d in sorted(s_rets.keys())]
        hv_1y = _calc_hv(sorted_vals, window=250, min_obs=20)
        hv_60d = _calc_hv(sorted_vals, window=60, min_obs=15)
        bench = tpex_bench_rets if mkt == "上櫃" else twii_rets
        beta = _calc_beta(s_rets, bench, min_obs=30)

        if hv_1y is not None:
            cnt_hv1y += 1
        if beta is not None:
            if mkt == "上櫃":
                cnt_beta_tp += 1
            else:
                cnt_beta_tw += 1

        metrics[f"{mkt}_{code}"] = {
            "hv_1y": hv_1y,
            "hv_60d": hv_60d,
            "beta": beta,
        }

    elapsed = round(time.monotonic() - t0, 2)
    ts = now_tw().strftime("%Y-%m-%d %H:%M:%S")
    print(
        f"[風險指標] 完成 ({elapsed:.2f}s)：HV(1Y) {cnt_hv1y}/{len(records)} 檔｜"
        f"上市 Beta(^TWII) {cnt_beta_tw} 檔｜上櫃 Beta(自建市值指數) {cnt_beta_tp} 檔"
    )
    if len(metrics) >= 1000:
        _save_risk_cache(metrics, ts)
    return metrics, ts


def apply_risk_metrics(records: List[Dict[str, Any]], metrics: Dict[str, Dict[str, Any]]) -> None:
    """將風險指標字典合併寫入個股列表 (in-place)。"""
    for r in records:
        key = f"{r.get('market', '上市')}_{r.get('code', '')}"
        m = metrics.get(key)
        if not m:
            continue
        if m.get("hv_1y") is not None:
            r["hv_1y"] = m["hv_1y"]
        if m.get("hv_60d") is not None:
            r["hv_60d"] = m["hv_60d"]
        if m.get("beta") is not None:
            r["beta"] = m["beta"]


def fetch_or_load_risk_metrics(
    records: List[Dict[str, Any]],
    force_refresh: bool = False,
) -> Tuple[Dict[str, Dict[str, Any]], str, bool]:
    if not force_refresh:
        cached = _load_risk_cache()
        if cached is not None:
            metrics, ts = cached
            print(f"[快取] 已秒載今日風險指標快取（{ts}）：{len(metrics)} 檔")
            return metrics, ts, True
    metrics, ts = fetch_and_compute_risk_metrics(records)
    return metrics, ts, False
