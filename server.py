# -*- coding: utf-8 -*-
"""
上市櫃試算儀表板 V11 — 本機 HTTP API 伺服器
Producer : Rex
"""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote, urlparse

from branch_analysis import fetch_stock_branch_analysis
from breadth_engine import IntradayHistoryStore, build_breadth_payload, query_interval_stocks
from constants import APP_VERSION, make_empty_indices, now_tw
from excel_exporter import build_branch_workbook_bytes, build_model_workbook_bytes, save_model_workbook
from live_quotes import update_intraday_quotes
from market_data import load_or_fetch_baseline
from pe_trend import router as pe_trend_router

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HTML_PATH = os.path.join(BASE_DIR, "dashboard.html")
DEFAULT_XLSX_PATH = os.path.join(BASE_DIR, "上市櫃_大盤指數與PE情境試算模型_V11.xlsx")


class AppState:
    def __init__(self) -> None:
        self.records: List[Dict[str, Any]] = []
        self.indices: Dict[str, Any] = make_empty_indices()
        self.meta: Dict[str, Any] = {
            "engine": "init",
            "live_updated_count": 0,
            "total_count": 0,
            "live_elapsed_sec": 0.0,
            "trade_time": "",
            "trade_date": now_tw().strftime("%Y-%m-%d"),
            "is_trading_hours": False,
            "mode": "close",
            "note": "尚未載入",
        }
        self.fund_timestamp: str = ""
        self.risk_timestamp: str = ""
        self.history_store = IntradayHistoryStore()
        self.data_lock = threading.Lock()
        self.fetch_lock = threading.Lock()

    def build_snapshot(self, price_basis: str = "ACTUAL") -> Dict[str, Any]:
        with self.data_lock:
            recs = [dict(r) for r in self.records]
            idx = dict(self.indices)
            meta = dict(self.meta)
            fund_ts = self.fund_timestamp
            risk_ts = self.risk_timestamp
            hist = self.history_store.list_points()
        breadth = build_breadth_payload(recs, meta, indices=idx, history=hist, price_basis=price_basis)
        return {
            "status": "ok",
            "version": APP_VERSION,
            "timestamp": now_tw().strftime("%Y-%m-%d %H:%M:%S"),
            "fund_timestamp": fund_ts,
            "risk_timestamp": risk_ts,
            "count": len(recs),
            "twse_count": sum(1 for r in recs if r.get("market") == "上市"),
            "tpex_count": sum(1 for r in recs if r.get("market") == "上櫃"),
            "indices": idx,
            "meta": meta,
            "records": recs,
            "breadth": breadth,
        }

    def run_live_update(self, engine: str = "auto") -> Dict[str, Any]:
        if not self.fetch_lock.acquire(blocking=False):
            snap = self.build_snapshot()
            snap["meta"]["note"] = "即時同步進行中，沿用最新快照"
            return snap
        try:
            with self.data_lock:
                recs_copy = [dict(r) for r in self.records]
                idx_copy = dict(self.indices)
            new_meta, new_idx = update_intraday_quotes(recs_copy, base_indices=idx_copy, preferred_engine=engine)
            with self.data_lock:
                self.records = recs_copy
                self.indices = new_idx
                self.meta = new_meta
                self.history_store.record(recs_copy, new_meta, new_idx)
            return self.build_snapshot()
        finally:
            self.fetch_lock.release()

    def run_full_refresh(self, force_fundamentals: bool = True) -> Dict[str, Any]:
        with self.fetch_lock:
            recs, idx, fund_ts, risk_ts, _ = load_or_fetch_baseline(force_refresh=force_fundamentals)
            meta, merged_idx = update_intraday_quotes(recs, base_indices=idx, preferred_engine="auto")
            with self.data_lock:
                self.records = recs
                self.indices = merged_idx
                self.meta = meta
                self.fund_timestamp = fund_ts
                self.risk_timestamp = risk_ts
                self.history_store.record(recs, meta, merged_idx)
            try:
                save_model_workbook(DEFAULT_XLSX_PATH, recs, indices=merged_idx, meta=meta)
            except Exception as e:
                print(f"[警告] 背景更新預設 Excel 檔略過：{e}")
            return self.build_snapshot()


APP_STATE = AppState()


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    daemon_threads = True
    on_shutdown = None


class V11APIHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        pass

    def log_error(self, format, *args):
        pass

    def _send_bytes(
        self,
        body: bytes,
        status: int = 200,
        content_type: str = "application/json; charset=utf-8",
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-FinMind-Token")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()
        self.close_connection = True

    def _send_json(self, obj: Dict[str, Any], status: int = 200) -> None:
        self._send_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"), status=status)

    def _read_json_body(self) -> Dict[str, Any]:
        cl = int(self.headers.get("Content-Length") or "0")
        if cl <= 0:
            return {}
        chunks: List[bytes] = []
        remaining = cl
        while remaining > 0:
            chunk = self.rfile.read(remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _lookup_v11_stock_meta(self, code: str) -> Optional[Dict[str, str]]:
        target = str(code or "").strip().upper()
        if not target:
            return None
        with APP_STATE.data_lock:
            for r in APP_STATE.records:
                if str(r.get("code", "")).strip().upper() == target:
                    return {
                        "name": str(r.get("name") or "").strip(),
                        "industry": str(r.get("industry") or "").strip(),
                    }
        return None

    def do_OPTIONS(self):
        self._send_bytes(b"", status=204)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if pe_trend_router.handle_get(self, path, qs, v11_lookup=self._lookup_v11_stock_meta):
                return

            if path in ("/", "/index.html"):
                if os.path.exists(HTML_PATH):
                    with open(HTML_PATH, "rb") as f:
                        self._send_bytes(f.read(), 200, "text/html; charset=utf-8")
                else:
                    self._send_bytes("找不到 dashboard.html".encode("utf-8"), 404, "text/plain; charset=utf-8")

            elif path == "/api/health":
                with APP_STATE.data_lock:
                    res = {
                        "status": "ok",
                        "version": APP_VERSION,
                        "count": len(APP_STATE.records),
                        "twse_count": sum(1 for r in APP_STATE.records if r.get("market") == "上市"),
                        "tpex_count": sum(1 for r in APP_STATE.records if r.get("market") == "上櫃"),
                        "fund_timestamp": APP_STATE.fund_timestamp,
                        "risk_timestamp": APP_STATE.risk_timestamp,
                        "meta": dict(APP_STATE.meta),
                        "history_points": len(APP_STATE.history_store),
                    }
                self._send_json(res, 200)

            elif path == "/api/snapshot":
                basis = (qs.get("basis") or ["ACTUAL"])[0].upper()
                self._send_json(APP_STATE.build_snapshot(price_basis=basis), 200)

            elif path == "/api/live":
                engine = (qs.get("engine") or ["auto"])[0].lower()
                if engine not in ("auto", "cnyes", "mis"):
                    engine = "auto"
                self._send_json(APP_STATE.run_live_update(engine=engine), 200)

            elif path == "/api/breadth_stocks":
                interval_key = (qs.get("interval") or ["ALL"])[0]
                scope = (qs.get("scope") or ["c_all"])[0]
                industry = (qs.get("industry") or ["ALL"])[0]
                basis = (qs.get("basis") or ["ACTUAL"])[0].upper()
                with APP_STATE.data_lock:
                    recs_copy = [dict(r) for r in APP_STATE.records]
                    idx_copy = dict(APP_STATE.indices)
                stocks = query_interval_stocks(
                    recs_copy,
                    interval_key=interval_key,
                    scope=scope,
                    industry=industry,
                    price_basis=basis,
                    indices=idx_copy,
                )
                self._send_json({"status": "ok", "stocks": stocks}, 200)

            elif path == "/api/branch":
                b_code = (qs.get("code") or ["2330"])[0]
                b_date = (qs.get("date") or [""])[0]
                b_days = int((qs.get("days") or ["1"])[0] or 1)
                meta_match = None
                with APP_STATE.data_lock:
                    for r in APP_STATE.records:
                        if str(r.get("code", "")).strip() == str(b_code).strip():
                            meta_match = dict(r)
                            break
                res = fetch_stock_branch_analysis(b_code, date_str=b_date, days=b_days, stock_meta=meta_match)
                self._send_json(res, 200)

            elif path == "/api/shutdown":
                self._send_json({"status": "shutting_down"}, 200)
                srv = self.server

                def _stop_server() -> None:
                    try:
                        srv.shutdown()
                    finally:
                        try:
                            srv.server_close()
                        except Exception:
                            pass
                        cb = getattr(srv, "on_shutdown", None)
                        if callable(cb):
                            try:
                                cb()
                            except Exception:
                                pass

                threading.Thread(target=_stop_server, daemon=True).start()

            else:
                self._send_json({"status": "not_found"}, 404)
        except Exception as e:
            self._send_json({"status": "error", "message": str(e)}, 500)

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if pe_trend_router.handle_put(self, path):
                return
            self._send_json({"status": "not_found"}, 404)
        except Exception as e:
            self._send_json({"status": "error", "message": str(e)}, 500)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if pe_trend_router.handle_delete(self, path, qs):
                return
            self._send_json({"status": "not_found"}, 404)
        except Exception as e:
            self._send_json({"status": "error", "message": str(e)}, 500)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if pe_trend_router.handle_post(self, path):
                return

            if path == "/api/refresh_fundamentals":
                print("\n[API] 收到重抓基本面＋風險指標請求，正在更新...")
                snap = APP_STATE.run_full_refresh(force_fundamentals=True)
                print(f"[API] 重抓完成：共 {snap['count']} 檔（上市 {snap['twse_count']} / 上櫃 {snap['tpex_count']}）")
                self._send_json(snap, 200)

            elif path == "/api/export_excel":
                body = self._read_json_body()
                with APP_STATE.data_lock:
                    if isinstance(body.get("records"), list) and body.get("records"):
                        recs = body.get("records")
                    else:
                        recs = [dict(r) for r in APP_STATE.records]
                        overrides = body.get("overrides")
                        if isinstance(overrides, dict) and overrides:
                            for r in recs:
                                key = f"{r.get('market', '上市')}_{str(r.get('code', '')).strip()}"
                                ov = overrides.get(key)
                                if isinstance(ov, dict):
                                    if "sim_p" in ov:
                                        r["sim_p"] = ov["sim_p"]
                                    if "custom_ntm_eps" in ov:
                                        r["custom_ntm_eps"] = ov["custom_ntm_eps"]
                    idx = body.get("indices") if isinstance(body.get("indices"), dict) and body.get("indices") else dict(APP_STATE.indices)
                    meta = body.get("meta") if isinstance(body.get("meta"), dict) and body.get("meta") else dict(APP_STATE.meta)
                params = body.get("params") if isinstance(body.get("params"), dict) else {}
                xlsx_bytes = build_model_workbook_bytes(recs, indices=idx, params=params, meta=meta)
                date_tag = str(idx.get("date") or now_tw().strftime("%Y-%m-%d")).replace("-", "")
                fname = f"上市櫃_大盤指數與PE情境試算模型_V11_{date_tag}.xlsx"
                self._send_bytes(
                    xlsx_bytes,
                    200,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    extra_headers={
                        "Content-Disposition": f"attachment; filename=\"twse_tpex_pe_model_v11_{date_tag}.xlsx\"; filename*=UTF-8''{quote(fname)}",
                    },
                )

            elif path == "/api/export_branch_excel":
                body = self._read_json_body()
                branch_data = body.get("branch_data") if isinstance(body.get("branch_data"), dict) else body
                xlsx_bytes = build_branch_workbook_bytes(branch_data)
                code = str(branch_data.get("code") or "STOCK")
                name = str(branch_data.get("name") or code)
                days = int(branch_data.get("days") or 1)
                fname = f"{code}_{name}_分點買賣超_{days}日.xlsx"
                self._send_bytes(
                    xlsx_bytes,
                    200,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    extra_headers={
                        "Content-Disposition": f"attachment; filename=\"{code}_branch_{days}d.xlsx\"; filename*=UTF-8''{quote(fname)}",
                    },
                )

            else:
                self._send_json({"status": "not_found"}, 404)
        except Exception as e:
            self._send_json({"status": "error", "message": str(e)}, 500)

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if pe_trend_router.handle_put(self, path):
                return
            self._send_json({"status": "not_found"}, 404)
        except Exception as e:
            self._send_json({"status": "error", "message": str(e)}, 500)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if pe_trend_router.handle_delete(self, path, qs):
                return
            self._send_json({"status": "not_found"}, 404)
        except Exception as e:
            self._send_json({"status": "error", "message": str(e)}, 500)
