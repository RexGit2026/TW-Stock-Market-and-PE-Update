# -*- coding: utf-8 -*-
"""
台美股 PE 趨勢模組 — 統一 HTTP 路由處理器（掛載於 V11 server.py）
負責處理 /pe_trend/* 靜態子頁與 /api/pe_trend/* REST API。
"""

import mimetypes
import os
from typing import Callable, Dict, Optional
from urllib.parse import unquote

from . import PE_TREND_VERSION
from .cache_store import (
    clear_disk_cache,
    list_disk_cache_index,
    read_batch_disk_cache,
    read_disk_cache,
    sanitize_stock_id,
    write_disk_cache,
)
from .config import PE_TREND_WEB_DIR, START_DATE, STATIC_MIME_MAP
from .tw_fetcher import query_tw_ticker
from .us_fetcher import clear_memory_cache, get_memory_cache_count, query_us_ticker
from .watchlists_store import has_watchlists_file, load_watchlists, save_watchlists

V11LookupFn = Optional[Callable[[str], Optional[Dict[str, str]]]]


def _serve_static(handler, url_path: str) -> None:
    if url_path == "/pe_trend":
        handler.send_response(301)
        handler.send_header("Location", "/pe_trend/")
        handler.send_header("Content-Length", "0")
        handler.send_header("Connection", "close")
        handler.end_headers()
        handler.close_connection = True
        return

    rel = unquote(url_path[len("/pe_trend/"):]).lstrip("/")
    if "\x00" in rel:
        handler._send_json({"status": "error", "msg": "禁止存取"}, status=403)
        return
    if rel == "":
        rel = "index.html"

    web_root = os.path.realpath(PE_TREND_WEB_DIR)
    target = os.path.realpath(os.path.join(web_root, rel))
    if target != web_root and not target.startswith(web_root + os.sep):
        handler._send_json({"status": "error", "msg": "禁止存取上層目錄"}, status=403)
        return
    if not os.path.isfile(target):
        handler._send_json({"status": "error", "msg": f"找不到檔案: {rel}"}, status=404)
        return

    ext = os.path.splitext(target)[1].lower()
    mime = STATIC_MIME_MAP.get(ext) or mimetypes.guess_type(target)[0] or "application/octet-stream"
    with open(target, "rb") as f:
        content = f.read()
    handler._send_bytes(content, status=200, content_type=mime)


def _parse_float(raw: str, default: float) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def handle_get(handler, path: str, qs: dict, v11_lookup: V11LookupFn = None) -> bool:
    if path == "/pe_trend" or path.startswith("/pe_trend/"):
        _serve_static(handler, path)
        return True

    if not path.startswith("/api/pe_trend/"):
        return False

    if path == "/api/pe_trend/health":
        handler._send_json({
            "status": "ok",
            "service": "PETrendModule",
            "version": PE_TREND_VERSION,
            "cached_count": get_memory_cache_count(),
            "cached_disk_count": len(list_disk_cache_index()),
            "has_watchlists_file": has_watchlists_file(),
            "capabilities": ["watchlists", "disk_cache", "us_fetch", "tw_fetch"],
        }, 200)
        return True

    if path == "/api/pe_trend/watchlists":
        data = load_watchlists()
        if data is None:
            handler._send_json({"status": "ok", "exists": False, "data": None}, 200)
        else:
            handler._send_json({"status": "ok", "exists": True, "data": data}, 200)
        return True

    if path == "/api/pe_trend/cache/index":
        handler._send_json({"status": "ok", "items": list_disk_cache_index()}, 200)
        return True

    if path.startswith("/api/pe_trend/cache/"):
        sid_raw = path[len("/api/pe_trend/cache/"):]
        sid = sanitize_stock_id(sid_raw)
        if not sid:
            handler._send_json({"status": "error", "msg": "無效的股票代號"}, 400)
            return True
        data = read_disk_cache(sid)
        if data is None:
            handler._send_json({"status": "error", "msg": f"找不到 {sid} 的快取"}, 404)
            return True
        handler._send_json({"status": "ok", "data": data}, 200)
        return True

    if path == "/api/pe_trend/fetch_us":
        tickers_raw = (qs.get("ticker") or qs.get("tickers") or [""])[0]
        start_date = (qs.get("start_date") or [START_DATE])[0] or START_DATE
        force = (qs.get("force") or ["0"])[0] == "1"
        max_age_hours = _parse_float((qs.get("max_age_hours") or ["24"])[0], 24.0)
        tickers = [t.strip().upper() for t in tickers_raw.split(",") if t.strip()]
        if not tickers:
            handler._send_json({"status": "error", "msg": "缺少 ticker 參數"}, 400)
            return True
        if len(tickers) == 1:
            try:
                payload = query_us_ticker(tickers[0], start_date=start_date, force=force, max_age_hours=max_age_hours)
                handler._send_json(payload, 200)
            except Exception as exc:
                handler._send_json({"status": "error", "stock_id": tickers[0], "msg": str(exc)}, 404)
            return True
        results, errors = [], []
        for tk in tickers:
            try:
                results.append(query_us_ticker(tk, start_date=start_date, force=force, max_age_hours=max_age_hours))
            except Exception as exc:
                errors.append({"stock_id": tk, "msg": str(exc)})
        handler._send_json({"status": "ok", "results": results, "errors": errors}, 200)
        return True

    if path == "/api/pe_trend/fetch_tw":
        sid_raw = (qs.get("stock_id") or qs.get("code") or [""])[0].strip()
        if not sid_raw:
            handler._send_json({"status": "error", "msg": "缺少 stock_id 參數"}, 400)
            return True
        start_date = (qs.get("start_date") or [START_DATE])[0] or START_DATE
        need_price = (qs.get("need_price") or ["1"])[0] != "0"
        need_fin = (qs.get("need_fin") or ["0"])[0] == "1"
        force = (qs.get("force") or ["0"])[0] == "1"
        needs_info = (qs.get("needs_info") or ["0"])[0] == "1"
        max_age_hours = _parse_float((qs.get("max_age_hours") or ["24"])[0], 24.0)
        stock_name = (qs.get("stock_name") or [""])[0]
        sub_industry = (qs.get("sub_industry") or [""])[0]
        token = str(handler.headers.get("X-FinMind-Token") or (qs.get("token") or [""])[0] or "").strip()
        v11_meta = v11_lookup(sid_raw) if callable(v11_lookup) else None
        try:
            payload = query_tw_ticker(
                stock_id=sid_raw,
                token=token,
                start_date=start_date,
                need_price=need_price,
                need_fin=need_fin,
                force=force,
                max_age_hours=max_age_hours,
                stock_name=stock_name,
                sub_industry=sub_industry,
                needs_info=needs_info,
                v11_meta=v11_meta,
            )
            handler._send_json(payload, 200)
        except RuntimeError as exc:
            msg = str(exc)
            status_code = 429 if "上限" in msg else 502
            handler._send_json({"status": "error", "stock_id": sid_raw, "msg": msg}, status_code)
        except ValueError as exc:
            handler._send_json({"status": "error", "stock_id": sid_raw, "msg": str(exc)}, 404)
        except Exception as exc:
            handler._send_json({"status": "error", "stock_id": sid_raw, "msg": str(exc)}, 500)
        return True

    handler._send_json({"status": "error", "msg": f"未知 API 路徑: {path}"}, 404)
    return True


def handle_post(handler, path: str) -> bool:
    if not path.startswith("/api/pe_trend/"):
        return False
    if path == "/api/pe_trend/cache/batch":
        body = handler._read_json_body()
        ids = body.get("ids") if isinstance(body, dict) else None
        if not isinstance(ids, list):
            handler._send_json({"status": "error", "msg": "ids 必須為陣列"}, 400)
            return True
        handler._send_json({"status": "ok", "data": read_batch_disk_cache(ids)}, 200)
        return True
    handler._send_json({"status": "error", "msg": f"未知 POST 路徑: {path}"}, 404)
    return True


def handle_put(handler, path: str) -> bool:
    if not path.startswith("/api/pe_trend/"):
        return False
    if path == "/api/pe_trend/watchlists":
        body = handler._read_json_body()
        try:
            res = save_watchlists(body)
            handler._send_json({"status": "ok", **res}, 200)
        except ValueError as exc:
            handler._send_json({"status": "error", "msg": str(exc)}, 400)
        except Exception as exc:
            handler._send_json({"status": "error", "msg": f"寫入 watchlists.json 失敗：{exc}"}, 500)
        return True

    if path.startswith("/api/pe_trend/cache/"):
        sid_raw = path[len("/api/pe_trend/cache/"):]
        sid = sanitize_stock_id(sid_raw)
        if not sid:
            handler._send_json({"status": "error", "msg": "無效的股票代號"}, 400)
            return True
        body = handler._read_json_body()
        if not isinstance(body, dict) or not isinstance(body.get("records"), list):
            handler._send_json({"status": "error", "msg": "格式錯誤：缺少 records 陣列"}, 400)
            return True
        try:
            saved = write_disk_cache(sid, body)
            clear_memory_cache(sid)
            handler._send_json({
                "status": "ok",
                "stock_id": sid,
                "count": len(saved["records"]),
                "updated_at": saved["updated_at"],
            }, 200)
        except Exception as exc:
            handler._send_json({"status": "error", "msg": f"寫入快取失敗：{exc}"}, 500)
        return True

    handler._send_json({"status": "error", "msg": f"未知 PUT 路徑: {path}"}, 404)
    return True


def handle_delete(handler, path: str, qs: dict) -> bool:
    if not path.startswith("/api/pe_trend/"):
        return False
    if path == "/api/pe_trend/cache":
        raw_id = (qs.get("id") or [""])[0].strip() or None
        try:
            removed = clear_disk_cache(raw_id)
            clear_memory_cache(raw_id)
            handler._send_json({"status": "ok", "removed": removed}, 200)
        except ValueError as exc:
            handler._send_json({"status": "error", "msg": str(exc)}, 400)
        return True
    handler._send_json({"status": "error", "msg": f"未知 DELETE 路徑: {path}"}, 404)
    return True
