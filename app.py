# -*- coding: utf-8 -*-
"""
台灣上市 (TWSE) 與上櫃 (TPEx) 獨立大盤指數、PE 情境試算與盤中即時漲跌家數整合儀表板 V11
啟動方式：
  1. 雙擊 `啟動上市櫃即時儀表板.bat`
  2. 在 Spyder 開啟本檔按 F5
  3. 命令列：`python app.py [--port 8765] [--force-refresh] [--no-browser]`
Producer : Rex
"""

import argparse
import signal
import socket
import sys
import threading
import time
import webbrowser
from typing import Optional

import requests

from constants import DEFAULT_PORT, is_tw_trading_hours
from excel_exporter import save_model_workbook
from live_quotes import update_intraday_quotes
from market_data import load_or_fetch_baseline
from server import APP_STATE, DEFAULT_XLSX_PATH, ReusableHTTPServer, V11APIHandler

_SERVER_INSTANCE: Optional[ReusableHTTPServer] = None
_STOP_EVENT = threading.Event()


def _is_interactive_kernel() -> bool:
    return bool(getattr(sys, "ps1", None)) or ("ipykernel" in sys.modules)


def _is_port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _shutdown_existing_servers(preferred_port: int) -> None:
    global _SERVER_INSTANCE
    if _SERVER_INSTANCE is not None:
        try:
            _SERVER_INSTANCE.shutdown()
            _SERVER_INSTANCE.server_close()
        except Exception:
            pass
        _SERVER_INSTANCE = None

    for p in range(preferred_port, preferred_port + 10):
        try:
            r = requests.get(f"http://127.0.0.1:{p}/api/health", timeout=0.3)
            if r.status_code == 200:
                requests.get(f"http://127.0.0.1:{p}/api/shutdown", timeout=0.5)
                deadline = time.time() + 2.5
                while _is_port_in_use(p) and time.time() < deadline:
                    time.sleep(0.1)
        except Exception:
            pass


def start_server(preferred_port: int = DEFAULT_PORT) -> int:
    global _SERVER_INSTANCE
    _shutdown_existing_servers(preferred_port)

    srv = None
    for port in range(preferred_port, preferred_port + 20):
        if _is_port_in_use(port):
            continue
        try:
            srv = ReusableHTTPServer(("127.0.0.1", port), V11APIHandler)
            break
        except OSError:
            continue
    if srv is None:
        srv = ReusableHTTPServer(("127.0.0.1", 0), V11APIHandler)

    srv.on_shutdown = _STOP_EVENT.set
    active_port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _SERVER_INSTANCE = srv
    return active_port


def _background_intraday_recorder(interval_sec: int = 30) -> None:
    while not _STOP_EVENT.wait(interval_sec):
        if not is_tw_trading_hours():
            continue
        try:
            APP_STATE.run_live_update(engine="auto")
        except Exception:
            pass


def main() -> None:
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="上市櫃大盤指數、PE 情境試算與盤中即時監控整合儀表板 V11")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"監聽埠號（預設 {DEFAULT_PORT}）")
    parser.add_argument("--no-browser", action="store_true", help="啟動時不自動開啟瀏覽器")
    parser.add_argument("--force-refresh", action="store_true", help="忽略今日快取，強制重抓完整基本面與風險指標")
    parser.add_argument("--out-xlsx", type=str, default=DEFAULT_XLSX_PATH, help="啟動時輸出的預設 Excel 路徑")
    args, _ = parser.parse_known_args()

    print("============================================================")
    print(" 上市櫃試算與盤中即時監控整合儀表板 V11 | Producer : Rex")
    print("============================================================")

    records, indices, fund_ts, risk_ts, from_cache = load_or_fetch_baseline(force_refresh=args.force_refresh)

    print("[即時引擎] 啟動三引擎同步全市場即時報價與加權／櫃買指數...")
    meta, merged_idx = update_intraday_quotes(records, base_indices=indices, preferred_engine="auto")
    print(f"[即時引擎] -> {meta['note']}")
    print(
        f"[指數] 上市加權：{merged_idx['twse_index']:,.2f} ({merged_idx['twse_change']:+.2f}, {merged_idx['twse_pct']:+.2f}%)"
        f"｜上櫃櫃買：{merged_idx['tpex_index']:,.2f} ({merged_idx['tpex_change']:+.2f}, {merged_idx['tpex_pct']:+.2f}%)"
    )

    with APP_STATE.data_lock:
        APP_STATE.records = records
        APP_STATE.indices = merged_idx
        APP_STATE.meta = meta
        APP_STATE.fund_timestamp = fund_ts
        APP_STATE.risk_timestamp = risk_ts
        APP_STATE.history_store.record(records, meta, merged_idx)

    if not from_cache or args.force_refresh:
        try:
            saved = save_model_workbook(args.out_xlsx, records, indices=merged_idx, meta=meta)
            print(f"[Excel] 已產出報表級模型：{saved}")
        except Exception as e:
            print(f"[Excel] 產出略過：{e}")

    _STOP_EVENT.clear()
    threading.Thread(target=_background_intraday_recorder, args=(30,), daemon=True).start()
    active_port = start_server(preferred_port=args.port)
    url = f"http://127.0.0.1:{active_port}/"
    print(f"[開啟] 整合儀表板位址：{url}")
    print("============================================================")

    if not args.no_browser:
        webbrowser.open(url)

    if not _is_interactive_kernel():
        print("[執行中] 伺服器持續運行中（盤中自動更新並記錄騰落走勢）。按 Ctrl+C 可停止...")

        def _handle_sigint(signum, frame):
            _STOP_EVENT.set()
            if _SERVER_INSTANCE is not None:
                threading.Thread(target=_SERVER_INSTANCE.shutdown, daemon=True).start()
            print("\n[停止] 伺服器已安全關閉。")
            sys.exit(0)

        signal.signal(signal.SIGINT, _handle_sigint)
        try:
            while not _STOP_EVENT.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            _handle_sigint(None, None)


if __name__ == "__main__":
    main()
