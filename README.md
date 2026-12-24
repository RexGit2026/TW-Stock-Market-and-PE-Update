# 台灣上市櫃 (TWSE / TPEx) 獨立大盤指數、權重與 PE 情境試算儀表板 V11

結合 **本機輕量 Python API 後端** 與 **ETF Analyzer 風格側邊欄前端介面** 的台股盤中即時監控、估值試算與台美股歷史 PE 趨勢終端。支援上市（TWSE）與上櫃（TPEx）完全獨立計算大盤基值、市值權重、產業結構與 LTM / NTM / Q*4 本益比情境試算，一鍵匯出含動態公式、條件格式與原生圖表的 **6 工作表、46 欄報表級 Excel 模型**，並內建**台美股自 2007 年以來全維度歷史估值終端（第 6 項功能）**。

## 主要功能（6 大側邊欄分頁）

1. **獨立大盤指數與 PE 試算**
   - 上市加權指數與上櫃櫃買指數獨立推算發行量基值、當日漲跌點數與漲跌幅。
   - 支援 **S1**（目標指數等比例調整）與 **S2**（自訂個股模擬價）即時重算大盤與整體 PE。
   - 可調整 NTM EPS 成長率上下限（Cap / Floor）與檢視產業篩選 PE。
2. **市場漲跌家數與市值權重分布**
   - 整合三引擎毫秒級報價（WantGoo → Cnyes → TWSE/TPEx MIS），呈現跌停至漲停 13 個漲跌幅區間（每 2% 一格）。
   - 支援上市、上櫃、上市+上櫃三種統計口徑與產業篩選，區間對照表可折疊。
   - 點擊長條圖或表格即可展開個股明細聯動（含**個股影響大盤點數**與一鍵跳轉分點／PE 趨勢），另提供盤中騰落走勢圖。
3. **個股分點買賣超分析**
   - 查詢上市櫃個股 1 / 3 / 5 / 10 / 20 / 60 日買超與賣超 TOP 15 券商分點。
   - 支援「張數 / 金額(萬)」切換與一鍵匯出美化分點 Excel 報表。
4. **產業別市值權重與 PE 結構**
   - 獨立呈現上市或上櫃各產業家數、總市值、佔市場權重比、**即時漲跌幅%**、**即時影響大盤(點)**、S2 模擬後權重變化與 LTM / NTM / Q*4 / S1 / S2 PE。
   - **全欄位表頭點擊排序**（圖表固定維持前 15 大市值權重產業）；點擊任一產業列可跳轉至分頁 5 自動篩選。
5. **上市櫃個股明細與即時試算表**
   - 支援市場別、產業別、關鍵字、漲跌區間與盈餘條件篩選，以及多欄排序。
   - 可直接輸入個股 S2 模擬股價與自訂 NTM EPS，即時連動全儀表板與匯出報表；每列提供「分點」與「PE趨勢」快捷跳轉。
6. **台美股 PE 趨勢（整合版 v5.1）**
   - 同源嵌入於 V11 單一伺服器（`/pe_trend/`），預設淺色主題與主儀表板一致（保留深／淺色一鍵切換）。
   - 支援台股（後端代理 FinMind v4 尾部增量補抓）與美股（Yahoo Finance v8 + SEC EDGAR XBRL）自 2007 年以來逐日 PE / PBR / 殖利率 / TTM EPS 歷史分析。
   - 內建 PE 區間比較、多維散點圖、河流圖、PE 情境試算面板、雙滑塊時間軸 Navigator、股群管理中心與 2007–2026 年度熱力矩陣；`watchlists.json` 持久化並自動快取至 `cache/pe_trend/`。

## 情境與名詞定義

- **S1**：自行假定大盤指數，個股依等比例調整股價
- **S2**：自行假定個股股價後，大盤指數及個股權重因應調整
- **LTM**：Last 12 Mon（近四季合計 EPS）
- **NTM**：Next 12 Mon（以營收 YoY 搭配 Cap/Floor 推估，或使用自訂 NTM EPS）
- **Q*4**：以最近單季 EPS 推估未來年化 EPS（近單季 × 4）

## 專案目錄結構

```text
├── app.py                     # 啟動入口、埠號管理與盤中背景紀錄
├── server.py                  # 本機 HTTP API 伺服器（支援優雅關機、輕量匯出與路由掛載）
├── constants.py               # 共用常數、13 漲跌區間定義與工具函式
├── market_data.py             # TWSE / TPEx / MOPS 基本面與現金股利抓取與快取
├── live_quotes.py             # WantGoo / Cnyes / MIS 三引擎即時報價同步
├── risk_metrics.py            # Yahoo Spark 1Y/60D 年化波動率與分市場 Beta(1Y)
├── breadth_engine.py          # 漲跌家數分布、影響點數與盤中騰落歷程
├── branch_analysis.py         # 券商分點買賣超 TOP 15 分析
├── excel_exporter.py          # openpyxl 6 工作表 46 欄報表級 Excel 匯出引擎
├── dashboard.html             # 單頁式前端主殼（Tab 1~5 + Tab 6 懶載入）
├── watchlists.json            # 台美股 PE 趨勢股群名單持久化檔案
├── pe_trend/                  # 台美股 PE 趨勢後端模組化套件
│   ├── __init__.py            # 套件版本與入口匯出
│   ├── config.py              # 路徑、常數、標頭與預設美股對照表
│   ├── cache_store.py         # 原子磁碟快取與單一真相交易日新鮮度引擎
│   ├── watchlists_store.py    # watchlists.json 讀寫與驗證
│   ├── us_fetcher.py          # Yahoo Finance v8 + SEC EDGAR XBRL 美股引擎
│   ├── tw_fetcher.py          # FinMind v4 台股後端代理與尾部增量更新引擎
│   └── router.py              # /pe_trend/* 與 /api/pe_trend/* 統一路由
├── pe_trend_web/              # 台美股 PE 趨勢前端子應用（Tailwind + Chart.js 4）
│   ├── index.html
│   ├── styles.css
│   └── js/                    # catalog / storage / analytics / fetcher / charts / watchlists-ui / app
├── 啟動上市櫃即時儀表板.bat    # Windows 一鍵啟動腳本
├── requirements.txt           # Python 套件相依清單
├── .gitignore                 # 排除快取（含 cache/pe_trend/）、暫存檔與產出 Excel
└── LICENSE                    # MIT 授權條款
```

## 快速開始

### 環境需求
- Python 3.10+（推薦 Anaconda）
- 安裝相依套件：

```bash
pip install -r requirements.txt
```

### 啟動方式
- **Windows 雙擊啟動**：直接執行 `啟動上市櫃即時儀表板.bat`
- **命令列啟動**：

```bash
python app.py
# 常用參數：--port 8765 --no-browser --force-refresh
```

- **Spyder**：開啟 `app.py` 按 `F5`

啟動後瀏覽器會自動開啟 `http://127.0.0.1:8765/`（單一埠號同時服務主儀表板與第 6 項台美股 PE 趨勢）。

## 主要本機 API 端點

### 大盤 / 漲跌 / 分點 / Excel
| 方法 | 路徑 | 說明 |
|---|---|---|
| `GET` | `/api/health` | 主伺服器健康狀態與快取時間戳 |
| `GET` | `/api/snapshot` | 取得目前全市場快照、指數與騰落分布 |
| `GET` | `/api/live?engine=auto` | 觸發即時報價更新（`auto` / `cnyes` / `mis`） |
| `GET` | `/api/breadth_stocks` | 查詢指定漲跌區間與產業之個股清單 |
| `GET` | `/api/branch` | 查詢個股券商分點買賣超 TOP 15 |
| `POST` | `/api/refresh_fundamentals` | 忽略當日快取，強制重抓基本面與風險指標 |
| `POST` | `/api/export_excel` | 匯出 6 工作表報表級 `.xlsx`（支援輕量 `overrides`） |
| `POST` | `/api/export_branch_excel` | 匯出美化個股分點 `.xlsx` |
| `GET` | `/api/shutdown` | 優雅關閉伺服器並釋放監聽埠 |

### 台美股 PE 趨勢（第 6 項模組）
| 方法 | 路徑 | 說明 |
|---|---|---|
| `GET` | `/pe_trend/` | 同源提供 PE 趨勢前端子應用（`301` 導向補尾斜線） |
| `GET` | `/api/pe_trend/health` | 模組健康狀態、快取數與支援能力 |
| `GET` / `PUT` | `/api/pe_trend/watchlists` | 讀取／原子寫入 `watchlists.json` |
| `GET` | `/api/pe_trend/cache/index` | 列出 `cache/pe_trend/` 索引摘要 |
| `POST` | `/api/pe_trend/cache/batch` | 批次讀取多檔逐日快取 |
| `GET` / `PUT` | `/api/pe_trend/cache/<id>` | 讀取／寫入單檔快取（支援 CSV 還原） |
| `DELETE` | `/api/pe_trend/cache[?id=...]` | 清除單檔或全部磁碟與記憶體快取 |
| `GET` | `/api/pe_trend/fetch_us` | 抓取美股逐日歷史估值（Yahoo v8 + SEC EDGAR） |
| `GET` | `/api/pe_trend/fetch_tw` | 透過後端代理抓取台股 FinMind 逐日資料（Token 由 `X-FinMind-Token` Header 傳遞） |

## 匯出 Excel 模型說明（6 工作表）

1. **情境試算總表**：上市／上櫃雙欄獨立試算總表、官方參考對照與名詞說明。
2. **市場漲跌家數分布**：13 區間家數／市值權重動態公式與雙軸原生圖表。
3. **上市個股明細**（46 欄 `A:AT`）：含營收 MoM%、股利期別、現金股利(元)、殖利率%、HV(1Y)、HV(60D)、Beta(1Y vs 加權) 與 S1/S2/PE 動態公式。
4. **上櫃個股明細**（46 欄 `A:AT`）：同上（Beta 基準為櫃買市值加權指數）。
5. **上市產業彙總**（13 欄 `A:M`）：含**即時漲跌幅%**、**即時影響上市點數**、S2 模擬後權重與前 15 大產業長條圖。
6. **上櫃產業彙總**（13 欄 `A:M`）：同上。

## 資料來源與免責聲明

資料取自 TWSE、TPEx、MOPS、FinMind、Yahoo Finance、SEC EDGAR 等公開資訊與行情介面，僅供研究、試算與資訊整理用途，不構成任何投資建議；盤中報價與基本面快取可能因來源網站調整或休市而有差異，請以交易所官方公告為準。

## License

本專案採用 [MIT License](LICENSE) 授權。
