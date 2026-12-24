# -*- coding: utf-8 -*-
"""
上市櫃試算儀表板 V11 — 報表級 Excel 匯出引擎 (openpyxl)
核心升級：
  1. 全面採用程式化欄位對照表 DETAIL_COLS（46 欄 A:AT），徹底消除硬編碼跨表座標錯位風險。
  2. S1 / S2 / LTM / NTM / Q*4 命名調整，並完整移除 Q3 情境B。
  3. 新增 6 項財務／風險欄位（僅匯出於 Excel）：營收MoM%、股利期別、現金股利(元)、殖利率%、年化波動率(1Y)%、年化波動率(60D)%、Beta(1Y)。
  4. 產業別彙總新增「即時影響上市/上櫃點數」動態公式欄。
  5. 情境試算總表底部加入 5 行名詞與情境說明。
  6. 保留微軟正黑體、CJK 欄寬自適應、凍結窗格、篩選、紅漲綠跌條件格式、3 張原生 Excel 圖表與橫向列印版面。
Producer : Rex
"""

import io
from typing import Any, Dict, List, Optional

import openpyxl
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from constants import INTERVAL_DEFS, now_tw, safe_float

FONT_NAME = "微軟正黑體"

# 程式化 46 欄對照表（1-indexed）
DETAIL_COLS: Dict[str, int] = {
    "market": 1,         # A
    "code": 2,           # B
    "name": 3,           # C
    "industry": 4,       # D
    "vol": 5,            # E
    "price": 6,          # F
    "prev_p": 7,         # G
    "rev_m": 8,          # H
    "rev": 9,            # I
    "rev_mom": 10,       # J  [NEW]
    "rev_yoy": 11,       # K
    "fin_q": 12,         # L
    "eps_q": 13,         # M
    "eps_4q": 14,        # N
    "div_period": 15,    # O  [NEW]
    "cash_div": 16,      # P  [NEW]
    "div_y": 17,         # Q  [NEW]
    "hv_1y": 18,         # R  [NEW]
    "hv_60d": 19,        # S  [NEW]
    "beta": 20,          # T  [Beta(1Y)]
    "shares": 21,        # U
    "mcap": 22,          # V
    "prev_mcap": 23,     # W
    "weight": 24,        # X
    "pt_per_dollar": 25, # Y
    "s1_price": 26,      # Z  [S1等比例目標價]
    "s2_inp": 27,        # AA [S2輸入:自訂模擬股價]
    "s2_price": 28,      # AB [S2模擬後股價]
    "s2_mcap": 29,       # AC [S2模擬後市值(元)]
    "s2_weight": 30,     # AD [S2模擬後權重]
    "s2_wdiff": 31,      # AE [S2權重變化]
    "custom_ntm": 32,    # AF
    "ntm_eps": 33,       # AG
    "q4_eps": 34,        # AH [Q*4 EPS]
    "pe_cur_ltm": 35,    # AI
    "pe_cur_ntm": 36,    # AJ
    "pe_cur_q4": 37,     # AK
    "pe_s1_ltm": 38,     # AL
    "pe_s1_ntm": 39,     # AM
    "pe_s1_q4": 40,      # AN
    "pe_s2_ltm": 41,     # AO
    "pe_s2_ntm": 42,     # AP
    "pe_s2_q4": 43,      # AQ
    "chg_pct": 44,       # AR
    "bucket": 45,        # AS
    "amount_yi": 46,     # AT
}


def CL(key: str) -> str:
    """回傳指定邏輯欄位對應之 Excel 欄位英文字母。"""
    return get_column_letter(DETAIL_COLS[key])


def _cjk_display_len(text: Any) -> float:
    return sum(2.0 if ord(ch) > 127 else 1.05 for ch in str(text or ""))


def _make_styles() -> Dict[str, Any]:
    thin = Side(border_style="thin", color="CBD5E1")
    med_navy = Side(border_style="medium", color="1B365D")
    dbl = Side(border_style="double", color="111827")
    return {
        "title_font": Font(name=FONT_NAME, size=13, bold=True, color="FFFFFF"),
        "meta_font": Font(name=FONT_NAME, size=9, italic=True, color="334155"),
        "sec_font": Font(name=FONT_NAME, size=10, bold=True, color="1B365D"),
        "sec_tpex_font": Font(name=FONT_NAME, size=10, bold=True, color="831843"),
        "hdr_font": Font(name=FONT_NAME, size=10, bold=True, color="FFFFFF"),
        "reg_font": Font(name=FONT_NAME, size=10, color="1F2937"),
        "bold_font": Font(name=FONT_NAME, size=10, bold=True, color="111827"),
        "inp_font": Font(name=FONT_NAME, size=10, bold=True, color="0000FF"),
        "note_font": Font(name=FONT_NAME, size=9, italic=True, color="475569"),
        "up_font": Font(name=FONT_NAME, size=10, bold=True, color="DC2626"),
        "down_font": Font(name=FONT_NAME, size=10, bold=True, color="16A34A"),
        "lu_font": Font(name=FONT_NAME, size=10, bold=True, color="991B1B"),
        "ld_font": Font(name=FONT_NAME, size=10, bold=True, color="166534"),
        "navy_fill": PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid"),
        "teal_fill": PatternFill(start_color="0F4C5C", end_color="0F4C5C", fill_type="solid"),
        "tpex_fill": PatternFill(start_color="831843", end_color="831843", fill_type="solid"),
        "purple_fill": PatternFill(start_color="3B2F63", end_color="3B2F63", fill_type="solid"),
        "risk_fill": PatternFill(start_color="334155", end_color="334155", fill_type="solid"),
        "buy_fill": PatternFill(start_color="DC2626", end_color="DC2626", fill_type="solid"),
        "sell_fill": PatternFill(start_color="15803D", end_color="15803D", fill_type="solid"),
        "meta_fill": PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid"),
        "sub_fill": PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid"),
        "sub_tpex_fill": PatternFill(start_color="FCE7F3", end_color="FCE7F3", fill_type="solid"),
        "inp_fill": PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid"),
        "zebra_fill": PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid"),
        "total_fill": PatternFill(start_color="E5E7EB", end_color="E5E7EB", fill_type="solid"),
        "pe_top_fill": PatternFill(start_color="EDE9FE", end_color="EDE9FE", fill_type="solid"),
        "down_fill": PatternFill(start_color="F0FDF4", end_color="F0FDF4", fill_type="solid"),
        "ld_fill": PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
        "flat_fill": PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid"),
        "up_fill": PatternFill(start_color="FEF2F2", end_color="FEF2F2", fill_type="solid"),
        "lu_fill": PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
        "grid": Border(left=thin, right=thin, top=thin, bottom=thin),
        "tot_bdr": Border(top=thin, bottom=dbl, left=thin, right=thin),
        "sec_bdr": Border(top=med_navy, bottom=thin, left=thin, right=thin),
        "align_ctr": Alignment(horizontal="center", vertical="center"),
        "align_right": Alignment(horizontal="right", vertical="center"),
        "align_left": Alignment(horizontal="left", vertical="center"),
        "align_hdr": Alignment(horizontal="center", vertical="center", wrap_text=True),
    }


def _auto_fit_columns(
    ws,
    min_w: float = 10.0,
    max_w: float = 34.0,
    fixed_widths: Optional[Dict[int, float]] = None,
    header_row: int = 2,
    sample_limit: int = 80,
) -> None:
    merged_skip = set()
    for rng in ws.merged_cells.ranges:
        if rng.min_col != rng.max_col:
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    merged_skip.add((r, c))

    max_col = ws.max_column
    max_row = min(ws.max_row, header_row + sample_limit)
    for col_idx in range(1, max_col + 1):
        if fixed_widths and col_idx in fixed_widths:
            ws.column_dimensions[get_column_letter(col_idx)].width = fixed_widths[col_idx]
            continue
        best = min_w
        for r_idx in range(1, max_row + 1):
            if (r_idx, col_idx) in merged_skip:
                continue
            cell = ws.cell(r_idx, col_idx)
            v = cell.value
            if v is None:
                continue
            sv = str(v)
            if sv.startswith("="):
                nfmt = str(cell.number_format or "")
                est = 16.0 if ("#,##0" in nfmt and "0.00" not in nfmt) else (11.5 if "%" in nfmt else 11.0)
                if est > best:
                    best = est
                continue
            line_max = max(_cjk_display_len(ln) for ln in sv.split("\n")) + 2.5
            if line_max > best:
                best = line_max
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_w, round(best, 1))


def _apply_print_setup(ws, title_rows: str = "1:2", landscape: bool = True) -> None:
    ws.views.sheetView[0].showGridLines = True
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE if landscape else ws.ORIENTATION_PORTRAIT
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.35
    ws.page_margins.right = 0.35
    ws.page_margins.top = 0.45
    ws.page_margins.bottom = 0.45
    if title_rows:
        ws.print_title_rows = title_rows


def _populate_market_detail_sheet(
    ws_d,
    records: List[Dict[str, Any]],
    market_label: str,
    summary_col_letter: str,
    styles: Dict[str, Any],
) -> int:
    """建立 46 欄 (A:AT) 個股明細工作表（移除 Q3B，新增 MoM%、股利、波動率與分市場 Beta(1Y)）。"""
    beta_lbl = "Beta(1Y vs 加權)" if market_label == "上市" else "Beta(1Y vs 櫃買)"
    headers_d = [
        "市場別", "代碼", "商品", "產業別", "總量(張)", "成交", "昨收",
        "營收月份", "營收(百萬)", "營收MoM%", "營收年增率%",
        "財報期別", "盈餘(單)", "盈餘(4)",
        "股利期別", "現金股利(元)", "殖利率%",
        "年化波動率(1Y)%", "年化波動率(60D)%", beta_lbl,
        "發行股數(股)", "當日市值(元)", "昨日市值(元)", f"{market_label}權重比",
        f"每漲1元影響{market_label}點數",
        "S1等比例目標價",
        "S2輸入:自訂模擬股價", "S2模擬後股價", "S2模擬後市值(元)", f"S2模擬後{market_label}權重", "S2權重變化",
        "自訂NTM EPS(選填)", "NTM EPS(YoY推估)", "Q*4 EPS(近季×4)",
        "目前 LTM PE", "目前 NTM PE", "目前 Q*4 PE",
        "S1 LTM PE", "S1 NTM PE", "S1 Q*4 PE",
        "S2 LTM PE", "S2 NTM PE", "S2 Q*4 PE",
        "當日漲跌幅%", "漲跌幅間隔", "成交額(億)",
    ]
    assert len(headers_d) == 46, "Headers length must match DETAIL_COLS"

    n = len(records)
    r_start = 3
    r_end = r_start + n - 1
    sc = summary_col_letter

    c_sh = CL("shares")
    c_mc = CL("mcap")
    c_pmc = CL("prev_mcap")
    c_wt = CL("weight")
    c_s1p = CL("s1_price")
    c_s2mc = CL("s2_mcap")
    c_s2w = CL("s2_weight")
    c_s2wd = CL("s2_wdiff")
    c_eps4 = CL("eps_4q")
    c_ntm = CL("ntm_eps")
    c_q4 = CL("q4_eps")
    c_amt = CL("amount_yi")
    c_vol = CL("vol")
    c_p = CL("price")
    c_pp = CL("prev_p")
    c_yoy = CL("rev_yoy")
    c_epsq = CL("eps_q")
    c_s2i = CL("s2_inp")
    c_s2p = CL("s2_price")
    c_cntm = CL("custom_ntm")
    c_chg = CL("chg_pct")

    ws_d.cell(1, DETAIL_COLS["market"], f"{market_label}合計").alignment = Alignment(horizontal="center", vertical="center")
    ws_d.cell(1, DETAIL_COLS["code"], f'=COUNTA(B{r_start}:B{r_end})&" 檔"' if n > 0 else "0 檔").alignment = Alignment(horizontal="center", vertical="center")

    if n > 0:
        sum_specs = [
            ("vol", "#,##0"),
            ("shares", "#,##0"),
            ("mcap", "#,##0"),
            ("prev_mcap", "#,##0"),
            ("weight", "0.00%"),
            ("s2_mcap", "#,##0"),
            ("s2_weight", "0.00%"),
            ("s2_wdiff", "+0.00%;-0.00%;0.00%"),
            ("amount_yi", "#,##0.00"),
        ]
        for key, nfmt in sum_specs:
            cc = DETAIL_COLS[key]
            cl = get_column_letter(cc)
            cell = ws_d.cell(1, cc, f"=SUM({cl}{r_start}:{cl}{r_end})")
            cell.number_format = nfmt
            cell.alignment = Alignment(horizontal="right", vertical="center")

        ws_d.cell(1, DETAIL_COLS["q4_eps"], f"{market_label}整體PE →").alignment = Alignment(horizontal="right", vertical="center")
        agg_pe_r1 = {
            DETAIL_COLS["pe_cur_ltm"]: f'=IFERROR({c_mc}1/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_eps4}{r_start}:{c_eps4}{r_end}),"N/A")',
            DETAIL_COLS["pe_cur_ntm"]: f'=IFERROR({c_mc}1/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_ntm}{r_start}:{c_ntm}{r_end}),"N/A")',
            DETAIL_COLS["pe_cur_q4"]: f'=IFERROR({c_mc}1/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_q4}{r_start}:{c_q4}{r_end}),"N/A")',
            DETAIL_COLS["pe_s1_ltm"]: f'=IFERROR(SUMPRODUCT({c_s1p}{r_start}:{c_s1p}{r_end},{c_sh}{r_start}:{c_sh}{r_end})/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_eps4}{r_start}:{c_eps4}{r_end}),"N/A")',
            DETAIL_COLS["pe_s1_ntm"]: f'=IFERROR(SUMPRODUCT({c_s1p}{r_start}:{c_s1p}{r_end},{c_sh}{r_start}:{c_sh}{r_end})/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_ntm}{r_start}:{c_ntm}{r_end}),"N/A")',
            DETAIL_COLS["pe_s1_q4"]: f'=IFERROR(SUMPRODUCT({c_s1p}{r_start}:{c_s1p}{r_end},{c_sh}{r_start}:{c_sh}{r_end})/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_q4}{r_start}:{c_q4}{r_end}),"N/A")',
            DETAIL_COLS["pe_s2_ltm"]: f'=IFERROR({c_s2mc}1/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_eps4}{r_start}:{c_eps4}{r_end}),"N/A")',
            DETAIL_COLS["pe_s2_ntm"]: f'=IFERROR({c_s2mc}1/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_ntm}{r_start}:{c_ntm}{r_end}),"N/A")',
            DETAIL_COLS["pe_s2_q4"]: f'=IFERROR({c_s2mc}1/SUMPRODUCT({c_sh}{r_start}:{c_sh}{r_end},{c_q4}{r_start}:{c_q4}{r_end}),"N/A")',
        }
    else:
        ws_d.cell(1, DETAIL_COLS["q4_eps"], f"{market_label}整體PE →").alignment = Alignment(horizontal="right", vertical="center")
        agg_pe_r1 = {DETAIL_COLS[k]: "N/A" for k in ("pe_cur_ltm", "pe_cur_ntm", "pe_cur_q4", "pe_s1_ltm", "pe_s1_ntm", "pe_s1_q4", "pe_s2_ltm", "pe_s2_ntm", "pe_s2_q4")}

    for c_i in range(1, len(headers_d) + 1):
        cell = ws_d.cell(1, c_i)
        if c_i in agg_pe_r1:
            cell.value = agg_pe_r1[c_i]
            cell.fill = styles["pe_top_fill"]
            cell.number_format = '#,##0.00"x"'
            cell.alignment = Alignment(horizontal="right", vertical="center")
        else:
            cell.fill = styles["total_fill"]
        cell.font = styles["bold_font"]
        cell.border = styles["tot_bdr"]
    ws_d.row_dimensions[1].height = 24

    base_fill = styles["navy_fill"] if market_label == "上市" else styles["tpex_fill"]
    for c_i, h in enumerate(headers_d, start=1):
        cell = ws_d.cell(2, c_i, h)
        cell.font = styles["hdr_font"]
        if c_i <= 14 or c_i >= 44:
            cell.fill = base_fill
        elif c_i <= 20:
            cell.fill = styles["risk_fill"]
        elif c_i <= 31:
            cell.fill = styles["teal_fill"]
        else:
            cell.fill = styles["purple_fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = styles["grid"]
    ws_d.row_dimensions[2].height = 36

    center_cols = {1, 2, 3, 4, 8, 12, 15, 45}
    for idx, rec in enumerate(records):
        r = r_start + idx
        r_fill = styles["zebra_fill"] if r % 2 == 0 else None
        raw_vals = [
            rec.get("market", market_label), rec.get("code", ""), rec.get("name", ""),
            rec.get("industry", "其他"), rec.get("vol", 0), rec.get("price", 0),
            rec.get("prev_p", 0), rec.get("rev_m", ""), rec.get("rev"),
            rec.get("rev_mom"), rec.get("rev_yoy"),
            rec.get("fin_q", ""), rec.get("eps_q", 0), rec.get("eps_4q", 0),
            rec.get("div_period", ""), rec.get("cash_div"), rec.get("div_y"),
            rec.get("hv_1y"), rec.get("hv_60d"), rec.get("beta"),
            rec.get("shares", 0),
        ]
        for c_i, v in enumerate(raw_vals, start=1):
            c = ws_d.cell(r, c_i, v)
            c.font = styles["inp_font"] if c_i == DETAIL_COLS["shares"] else styles["reg_font"]
            if r_fill:
                c.fill = r_fill
            c.border = styles["grid"]
            if c_i in center_cols:
                c.alignment = styles["align_ctr"]
            else:
                c.alignment = styles["align_right"]
                if c_i in (DETAIL_COLS["vol"], DETAIL_COLS["shares"]):
                    c.number_format = "#,##0"
                elif c_i == DETAIL_COLS["beta"]:
                    c.number_format = "0.0000"
                elif c_i in (DETAIL_COLS["rev_mom"], DETAIL_COLS["rev_yoy"]):
                    c.number_format = "+0.00;-0.00;0.00"
                else:
                    c.number_format = "#,##0.00"

        sim_p_val = safe_float(rec.get("sim_p"))
        custom_eps_val = safe_float(rec.get("custom_ntm_eps"))
        amt_val = safe_float(rec.get("amount_yi")) or 0.0

        formulas_map = {
            DETAIL_COLS["mcap"]: (f"=IFERROR({c_p}{r}*{c_sh}{r},0)", "#,##0"),
            DETAIL_COLS["prev_mcap"]: (f"=IFERROR({c_pp}{r}*{c_sh}{r},0)", "#,##0"),
            DETAIL_COLS["weight"]: (f"=IFERROR({c_mc}{r}/${c_mc}$1,0)", "0.0000%"),
            DETAIL_COLS["pt_per_dollar"]: (f"=IFERROR((1*{c_sh}{r})/情境試算總表!${sc}$5*100,0)", "0.0000"),
            DETAIL_COLS["s1_price"]: (f"=IFERROR({c_p}{r}*(情境試算總表!${sc}$14/情境試算總表!${sc}$9),0)", "#,##0.00"),
            DETAIL_COLS["s2_inp"]: (sim_p_val, "#,##0.00"),
            DETAIL_COLS["s2_price"]: (f"=IF(ISNUMBER({c_s2i}{r}),{c_s2i}{r},{c_p}{r})", "#,##0.00"),
            DETAIL_COLS["s2_mcap"]: (f"=IFERROR({c_s2p}{r}*{c_sh}{r},0)", "#,##0"),
            DETAIL_COLS["s2_weight"]: (f"=IFERROR({c_s2mc}{r}/${c_s2mc}$1,0)", "0.0000%"),
            DETAIL_COLS["s2_wdiff"]: (f"={c_s2w}{r}-{c_wt}{r}", "+0.0000%;-0.0000%;0.0000%"),
            DETAIL_COLS["custom_ntm"]: (custom_eps_val, "#,##0.00"),
            DETAIL_COLS["ntm_eps"]: (
                f"=IF(ISNUMBER({c_cntm}{r}),{c_cntm}{r},IFERROR({c_eps4}{r}*(1+MIN(MAX(IF(ISNUMBER({c_yoy}{r}),{c_yoy}{r}/100,0),情境試算總表!${sc}$26),情境試算總表!${sc}$25)),{c_eps4}{r}))",
                "#,##0.00",
            ),
            DETAIL_COLS["q4_eps"]: (f"=IFERROR({c_epsq}{r}*4,0)", "#,##0.00"),
            DETAIL_COLS["pe_cur_ltm"]: (f'=IF({c_eps4}{r}>0,{c_p}{r}/{c_eps4}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["pe_cur_ntm"]: (f'=IF({c_ntm}{r}>0,{c_p}{r}/{c_ntm}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["pe_cur_q4"]: (f'=IF({c_q4}{r}>0,{c_p}{r}/{c_q4}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["pe_s1_ltm"]: (f'=IF({c_eps4}{r}>0,{c_s1p}{r}/{c_eps4}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["pe_s1_ntm"]: (f'=IF({c_ntm}{r}>0,{c_s1p}{r}/{c_ntm}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["pe_s1_q4"]: (f'=IF({c_q4}{r}>0,{c_s1p}{r}/{c_q4}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["pe_s2_ltm"]: (f'=IF({c_eps4}{r}>0,{c_s2p}{r}/{c_eps4}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["pe_s2_ntm"]: (f'=IF({c_ntm}{r}>0,{c_s2p}{r}/{c_ntm}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["pe_s2_q4"]: (f'=IF({c_q4}{r}>0,{c_s2p}{r}/{c_q4}{r},"N/A")', "#,##0.00"),
            DETAIL_COLS["chg_pct"]: (f"=IF({c_pp}{r}>0,({c_p}{r}-{c_pp}{r})/{c_pp}{r},0)", "+0.00%;-0.00%;0.00%"),
            DETAIL_COLS["bucket"]: (
                f'=IF({c_pp}{r}<=0,"平盤(0%)",'
                f'IF({c_p}{r}<=-INT(-ROUND({c_pp}{r}*0.9/IF({c_pp}{r}*0.9<10,0.01,IF({c_pp}{r}*0.9<50,0.05,IF({c_pp}{r}*0.9<100,0.1,IF({c_pp}{r}*0.9<500,0.5,IF({c_pp}{r}*0.9<1000,1,5))))),6))*IF({c_pp}{r}*0.9<10,0.01,IF({c_pp}{r}*0.9<50,0.05,IF({c_pp}{r}*0.9<100,0.1,IF({c_pp}{r}*0.9<500,0.5,IF({c_pp}{r}*0.9<1000,1,5)))))+0.0001,"跌停",'
                f'IF({c_p}{r}>=INT(ROUND({c_pp}{r}*1.1/IF({c_pp}{r}*1.1<10,0.01,IF({c_pp}{r}*1.1<50,0.05,IF({c_pp}{r}*1.1<100,0.1,IF({c_pp}{r}*1.1<500,0.5,IF({c_pp}{r}*1.1<1000,1,5))))),6))*IF({c_pp}{r}*1.1<10,0.01,IF({c_pp}{r}*1.1<50,0.05,IF({c_pp}{r}*1.1<100,0.1,IF({c_pp}{r}*1.1<500,0.5,IF({c_pp}{r}*1.1<1000,1,5)))))-0.0001,"漲停",'
                f'IF({c_chg}{r}<=-0.08,"-10%~-8%",'
                f'IF({c_chg}{r}<=-0.06,"-8%~-6%",'
                f'IF({c_chg}{r}<=-0.04,"-6%~-4%",'
                f'IF({c_chg}{r}<=-0.02,"-4%~-2%",'
                f'IF({c_chg}{r}<0,"-2%~0%",'
                f'IF({c_chg}{r}=0,"平盤(0%)",'
                f'IF({c_chg}{r}<0.02,"0%~+2%",'
                f'IF({c_chg}{r}<0.04,"+2%~+4%",'
                f'IF({c_chg}{r}<0.06,"+4%~+6%",'
                f'IF({c_chg}{r}<0.08,"+6%~+8%","+8%~+10%")))))))))))))',
                "@",
            ),
            DETAIL_COLS["amount_yi"]: (round(amt_val, 4), "#,##0.00"),
        }
        for c_i, (f_val, n_fmt) in formulas_map.items():
            c = ws_d.cell(r, c_i, f_val)
            c.number_format = n_fmt
            c.border = styles["grid"]
            c.alignment = styles["align_ctr"] if c_i == DETAIL_COLS["bucket"] else styles["align_right"]
            if c_i in (DETAIL_COLS["s2_inp"], DETAIL_COLS["custom_ntm"]):
                c.font = styles["inp_font"]
                c.fill = styles["inp_fill"]
            else:
                c.font = styles["reg_font"]
                if r_fill:
                    c.fill = r_fill
        ws_d.row_dimensions[r].height = 19

    # 條件格式：台股紅漲綠跌
    if n > 0:
        for key in ("chg_pct", "s2_wdiff", "rev_mom", "rev_yoy"):
            col_l = CL(key)
            rng = f"{col_l}{r_start}:{col_l}{r_end}"
            ws_d.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["0"], font=styles["up_font"]))
            ws_d.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"], font=styles["down_font"]))
        b_col = CL("bucket")
        ws_d.conditional_formatting.add(
            f"{b_col}{r_start}:{b_col}{r_end}",
            CellIsRule(operator="equal", formula=['"漲停"'], fill=styles["lu_fill"], font=styles["lu_font"]),
        )
        ws_d.conditional_formatting.add(
            f"{b_col}{r_start}:{b_col}{r_end}",
            CellIsRule(operator="equal", formula=['"跌停"'], fill=styles["ld_fill"], font=styles["ld_font"]),
        )

    ws_d.freeze_panes = "E3"
    if n > 0:
        ws_d.auto_filter.ref = f"A2:{CL('amount_yi')}{r_end}"
    _auto_fit_columns(
        ws_d,
        min_w=10.5,
        max_w=24.0,
        fixed_widths={
            1: 9.0, 2: 9.0, 3: 13.0, 4: 15.0,
            DETAIL_COLS["div_period"]: 19.0,
            DETAIL_COLS["shares"]: 17.0,
            DETAIL_COLS["mcap"]: 18.0,
            DETAIL_COLS["prev_mcap"]: 18.0,
            DETAIL_COLS["s2_mcap"]: 18.0,
            DETAIL_COLS["bucket"]: 13.0,
            DETAIL_COLS["amount_yi"]: 12.5,
        },
        header_row=2,
        sample_limit=60,
    )
    _apply_print_setup(ws_d, title_rows="1:2", landscape=True)
    return n


def _populate_market_industry_sheet(
    ws_i,
    records: List[Dict[str, Any]],
    market_label: str,
    detail_sheet_name: str,
    summary_col_letter: str,
    styles: Dict[str, Any],
    data_date: str = "",
) -> None:
    """建立 13 欄 (A:M) 產業彙總工作表（含「即時漲跌幅%」與「即時影響上市/上櫃點數」動態公式）。"""
    ws_i.merge_cells("A1:M1")
    ws_i["A1"] = f"【{market_label}】產業別市值權重、即時漲跌幅、即時影響大盤點數與 LTM / NTM / Q*4 PE 結構總覽（資料日期：{data_date or now_tw().strftime('%Y-%m-%d')}｜Producer : Rex）"
    ws_i["A1"].font = styles["title_font"]
    ws_i["A1"].fill = styles["navy_fill"] if market_label == "上市" else styles["tpex_fill"]
    ws_i["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_i.row_dimensions[1].height = 30

    ind_headers = [
        "產業別", "家數", "當日總市值(億)", f"佔{market_label}權重比",
        "即時漲跌幅%",
        f"即時影響{market_label}點數",
        "S2模擬後市值(億)", f"S2模擬後{market_label}權重",
        "LTM 總盈餘(億)", "產業 LTM PE", "產業 NTM PE", "產業 Q*4 PE", "S1 LTM PE",
    ]
    for c_i, h in enumerate(ind_headers, start=1):
        c = ws_i.cell(2, c_i, h)
        c.font = styles["hdr_font"]
        c.fill = styles["teal_fill"]
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = styles["grid"]
    ws_i.row_dimensions[2].height = 28

    n = len(records)
    if n == 0:
        ws_i.cell(3, 1, f"目前無{market_label}資料").font = styles["reg_font"]
        _auto_fit_columns(ws_i, min_w=13.0, max_w=24.0)
        return

    ind_mcap: Dict[str, float] = {}
    for rec in records:
        ind_name = rec.get("industry", "其他") or "其他"
        ind_mcap[ind_name] = ind_mcap.get(ind_name, 0.0) + float(rec.get("price") or 0) * float(rec.get("shares") or 0)
    industries = sorted(ind_mcap.keys(), key=lambda k: ind_mcap[k], reverse=True)

    r_start = 3
    r_end = r_start + n - 1
    sc = summary_col_letter
    ind_rng = f"{detail_sheet_name}!${CL('industry')}${r_start}:${CL('industry')}${r_end}"
    mcap_rng = f"{detail_sheet_name}!${CL('mcap')}${r_start}:${CL('mcap')}${r_end}"
    pmcap_rng = f"{detail_sheet_name}!${CL('prev_mcap')}${r_start}:${CL('prev_mcap')}${r_end}"
    sim_mcap_rng = f"{detail_sheet_name}!${CL('s2_mcap')}${r_start}:${CL('s2_mcap')}${r_end}"
    sh_rng = f"{detail_sheet_name}!${CL('shares')}${r_start}:${CL('shares')}${r_end}"
    ltm_rng = f"{detail_sheet_name}!${CL('eps_4q')}${r_start}:${CL('eps_4q')}${r_end}"
    ntm_rng = f"{detail_sheet_name}!${CL('ntm_eps')}${r_start}:${CL('ntm_eps')}${r_end}"
    q4_rng = f"{detail_sheet_name}!${CL('q4_eps')}${r_start}:${CL('q4_eps')}${r_end}"
    s1_p_rng = f"{detail_sheet_name}!${CL('s1_price')}${r_start}:${CL('s1_price')}${r_end}"

    r_itot = 3 + len(industries)
    for idx, ind_name in enumerate(industries):
        r = 3 + idx
        r_fill = styles["zebra_fill"] if r % 2 == 0 else None
        ws_i.cell(r, 1, ind_name).alignment = Alignment(horizontal="center", vertical="center")
        ws_i.cell(r, 2, f"=COUNTIF({ind_rng},A{r})").number_format = "#,##0"
        ws_i.cell(r, 3, f"=SUMIFS({mcap_rng},{ind_rng},A{r})/100000000").number_format = "#,##0.00"
        ws_i.cell(r, 4, f"=IFERROR(C{r}/$C${r_itot},0)").number_format = "0.00%"
        ws_i.cell(r, 5, f"=IFERROR((SUMIFS({mcap_rng},{ind_rng},A{r})-SUMIFS({pmcap_rng},{ind_rng},A{r}))/SUMIFS({pmcap_rng},{ind_rng},A{r}),0)").number_format = "+0.00%;-0.00%;0.00%"
        ws_i.cell(r, 6, f"=IFERROR(SUMPRODUCT(--({ind_rng}=A{r}),{mcap_rng}-{pmcap_rng})/情境試算總表!${sc}$5*100,0)").number_format = "+#,##0.00;-#,##0.00;0.00"
        ws_i.cell(r, 7, f"=SUMIFS({sim_mcap_rng},{ind_rng},A{r})/100000000").number_format = "#,##0.00"
        ws_i.cell(r, 8, f"=IFERROR(G{r}/$G${r_itot},0)").number_format = "0.00%"
        ws_i.cell(r, 9, f"=SUMPRODUCT(--({ind_rng}=A{r}),{sh_rng},{ltm_rng})/100000000").number_format = "#,##0.00"
        ws_i.cell(r, 10, f'=IFERROR((C{r}*100000000)/SUMPRODUCT(--({ind_rng}=A{r}),{sh_rng},{ltm_rng}),"N/A")').number_format = '#,##0.00"x"'
        ws_i.cell(r, 11, f'=IFERROR((C{r}*100000000)/SUMPRODUCT(--({ind_rng}=A{r}),{sh_rng},{ntm_rng}),"N/A")').number_format = '#,##0.00"x"'
        ws_i.cell(r, 12, f'=IFERROR((C{r}*100000000)/SUMPRODUCT(--({ind_rng}=A{r}),{sh_rng},{q4_rng}),"N/A")').number_format = '#,##0.00"x"'
        ws_i.cell(r, 13, f'=IFERROR(SUMPRODUCT(--({ind_rng}=A{r}),{sh_rng},{s1_p_rng})/SUMPRODUCT(--({ind_rng}=A{r}),{sh_rng},{ltm_rng}),"N/A")').number_format = '#,##0.00"x"'
        for c_i in range(1, 14):
            cell = ws_i.cell(r, c_i)
            cell.font = styles["bold_font"] if c_i in (1, 4, 5, 6) else styles["reg_font"]
            if r_fill:
                cell.fill = r_fill
            cell.border = styles["grid"]
            if c_i >= 2:
                cell.alignment = Alignment(horizontal="right", vertical="center")
        ws_i.row_dimensions[r].height = 20

    ws_i.cell(r_itot, 1, f"{market_label}合計 / 整體").alignment = Alignment(horizontal="center", vertical="center")
    ws_i.cell(r_itot, 2, f"=SUM(B3:B{r_itot-1})").number_format = "#,##0"
    ws_i.cell(r_itot, 3, f"=SUM(C3:C{r_itot-1})").number_format = "#,##0.00"
    ws_i.cell(r_itot, 4, f"=SUM(D3:D{r_itot-1})").number_format = "0.00%"
    ws_i.cell(r_itot, 5, f"=IFERROR(({detail_sheet_name}!{CL('mcap')}1-{detail_sheet_name}!{CL('prev_mcap')}1)/{detail_sheet_name}!{CL('prev_mcap')}1,0)").number_format = "+0.00%;-0.00%;0.00%"
    ws_i.cell(r_itot, 6, f"=SUM(F3:F{r_itot-1})").number_format = "+#,##0.00;-#,##0.00;0.00"
    ws_i.cell(r_itot, 7, f"=SUM(G3:G{r_itot-1})").number_format = "#,##0.00"
    ws_i.cell(r_itot, 8, f"=SUM(H3:H{r_itot-1})").number_format = "0.00%"
    ws_i.cell(r_itot, 9, f"=SUM(I3:I{r_itot-1})").number_format = "#,##0.00"
    ws_i.cell(r_itot, 10, f"={detail_sheet_name}!{CL('pe_cur_ltm')}1").number_format = '#,##0.00"x"'
    ws_i.cell(r_itot, 11, f"={detail_sheet_name}!{CL('pe_cur_ntm')}1").number_format = '#,##0.00"x"'
    ws_i.cell(r_itot, 12, f"={detail_sheet_name}!{CL('pe_cur_q4')}1").number_format = '#,##0.00"x"'
    ws_i.cell(r_itot, 13, f"={detail_sheet_name}!{CL('pe_s1_ltm')}1").number_format = '#,##0.00"x"'
    for c_i in range(1, 14):
        cell = ws_i.cell(r_itot, c_i)
        cell.font = styles["bold_font"]
        cell.fill = styles["total_fill"]
        cell.border = styles["tot_bdr"]
        if c_i >= 2:
            cell.alignment = Alignment(horizontal="right", vertical="center")
    ws_i.row_dimensions[r_itot].height = 24

    for cf_col in ("E", "F"):
        ws_i.conditional_formatting.add(f"{cf_col}3:{cf_col}{r_itot}", CellIsRule(operator="greaterThan", formula=["0"], font=styles["up_font"]))
        ws_i.conditional_formatting.add(f"{cf_col}3:{cf_col}{r_itot}", CellIsRule(operator="lessThan", formula=["0"], font=styles["down_font"]))

    top_end = min(17, r_itot - 1)
    if top_end >= 3:
        chart = BarChart()
        chart.type = "col"
        chart.style = 10
        chart.title = f"【{market_label}】前 15 大產業佔{market_label}市值權重 (%)"
        chart.y_axis.title = "市值權重 (%)"
        chart.y_axis.number_format = "0.0%"
        chart.legend = None
        chart.add_data(Reference(ws_i, min_col=4, min_row=2, max_row=top_end), titles_from_data=True)
        chart.set_categories(Reference(ws_i, min_col=1, min_row=3, max_row=top_end))
        chart.series[0].graphicalProperties.solidFill = "1B365D" if market_label == "上市" else "831843"
        chart.width = 27
        chart.height = 12
        ws_i.add_chart(chart, f"A{r_itot + 2}")

    ws_i.freeze_panes = "B3"
    ws_i.auto_filter.ref = f"A2:M{r_itot - 1}"
    _auto_fit_columns(ws_i, min_w=13.5, max_w=24.0, fixed_widths={1: 18.0, 5: 13.5, 6: 17.5})
    _apply_print_setup(ws_i, title_rows="1:2", landscape=True)


def _populate_market_breadth_sheet(
    ws_b,
    twse_count: int,
    tpex_count: int,
    styles: Dict[str, Any],
) -> None:
    ws_b.merge_cells("A1:N1")
    ws_b["A1"] = "市場漲跌家數與市值權重分布（從跌停到漲停，每 2% 間隔｜上市 / 上櫃 / 上市+上櫃）｜Producer : Rex"
    ws_b["A1"].font = styles["title_font"]
    ws_b["A1"].fill = styles["navy_fill"]
    ws_b["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_b.row_dimensions[1].height = 30

    ws_b.merge_cells("A2:B2")
    ws_b["A2"] = "漲跌幅區間 (每 2%)"
    ws_b.merge_cells("C2:F2")
    ws_b["C2"] = "a. 上市股 (TWSE)"
    ws_b.merge_cells("G2:J2")
    ws_b["G2"] = "b. 上櫃股 (TPEx)"
    ws_b.merge_cells("K2:N2")
    ws_b["K2"] = "c. 上市 + 上櫃 (全市場合計)"

    grp_fills = {
        1: styles["navy_fill"], 2: styles["navy_fill"],
        3: styles["navy_fill"], 4: styles["navy_fill"], 5: styles["navy_fill"], 6: styles["navy_fill"],
        7: styles["tpex_fill"], 8: styles["tpex_fill"], 9: styles["tpex_fill"], 10: styles["tpex_fill"],
        11: styles["teal_fill"], 12: styles["teal_fill"], 13: styles["teal_fill"], 14: styles["teal_fill"],
    }
    for c_i in range(1, 15):
        c = ws_b.cell(2, c_i)
        c.font = styles["hdr_font"]
        c.fill = grp_fills[c_i]
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = styles["grid"]
    ws_b.row_dimensions[2].height = 24

    sub_headers = [
        "漲跌幅間隔", "區間定義說明",
        "上市家數", "上市家數佔比%", "上市總市值(億)", "上市市值權重%",
        "上櫃家數", "上櫃家數佔比%", "上櫃總市值(億)", "上櫃市值權重%",
        "合計家數", "合計家數佔比%", "合計總市值(億)", "全市場權重%",
    ]
    for c_i, h in enumerate(sub_headers, start=1):
        c = ws_b.cell(3, c_i, h)
        c.font = styles["hdr_font"]
        c.fill = grp_fills[c_i]
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = styles["grid"]
    ws_b.row_dimensions[3].height = 28

    b_col = CL("bucket")
    m_col = CL("mcap")
    twse_end = 2 + twse_count
    tpex_end = 2 + tpex_count
    r_tot = 4 + len(INTERVAL_DEFS)  # Row 17

    for idx, (_, _, ex_lbl, b_desc, side) in enumerate(INTERVAL_DEFS):
        r = 4 + idx
        row_fill = (
            styles["ld_fill"] if idx == 0 else
            styles["lu_fill"] if idx == len(INTERVAL_DEFS) - 1 else
            styles["down_fill"] if side == "down" else
            styles["up_fill"] if side == "up" else
            styles["flat_fill"]
        )
        ws_b.cell(r, 1, ex_lbl).alignment = Alignment(horizontal="center", vertical="center")
        ws_b.cell(r, 2, b_desc).alignment = Alignment(horizontal="left", vertical="center")

        if twse_count > 0:
            ws_b.cell(r, 3, f"=COUNTIF(上市個股明細!${b_col}$3:${b_col}${twse_end},$A{r})")
            ws_b.cell(r, 5, f"=SUMIFS(上市個股明細!${m_col}$3:${m_col}${twse_end},上市個股明細!${b_col}$3:${b_col}${twse_end},$A{r})/100000000")
        else:
            ws_b.cell(r, 3, 0)
            ws_b.cell(r, 5, 0)
        ws_b.cell(r, 4, f"=IFERROR(C{r}/$C${r_tot},0)")
        ws_b.cell(r, 6, f"=IFERROR(E{r}/$E${r_tot},0)")

        if tpex_count > 0:
            ws_b.cell(r, 7, f"=COUNTIF(上櫃個股明細!${b_col}$3:${b_col}${tpex_end},$A{r})")
            ws_b.cell(r, 9, f"=SUMIFS(上櫃個股明細!${m_col}$3:${m_col}${tpex_end},上櫃個股明細!${b_col}$3:${b_col}${tpex_end},$A{r})/100000000")
        else:
            ws_b.cell(r, 7, 0)
            ws_b.cell(r, 9, 0)
        ws_b.cell(r, 8, f"=IFERROR(G{r}/$G${r_tot},0)")
        ws_b.cell(r, 10, f"=IFERROR(I{r}/$I${r_tot},0)")

        ws_b.cell(r, 11, f"=C{r}+G{r}")
        ws_b.cell(r, 12, f"=IFERROR(K{r}/$K${r_tot},0)")
        ws_b.cell(r, 13, f"=E{r}+I{r}")
        ws_b.cell(r, 14, f"=IFERROR(M{r}/$M${r_tot},0)")

        for c_i in range(1, 15):
            cell = ws_b.cell(r, c_i)
            cell.font = styles["bold_font"] if c_i in (1, 3, 6, 7, 10, 11, 14) else styles["reg_font"]
            cell.fill = row_fill
            cell.border = styles["grid"]
            if c_i in (3, 7, 11):
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif c_i in (5, 9, 13):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif c_i in (4, 6, 8, 10, 12, 14):
                cell.number_format = "0.00%"
                cell.alignment = Alignment(horizontal="right", vertical="center")
        ws_b.row_dimensions[r].height = 20

    ws_b.cell(r_tot, 1, "全市場合計").alignment = Alignment(horizontal="center", vertical="center")
    ws_b.cell(r_tot, 2, "跌停至漲停全部 13 區間加總").alignment = Alignment(horizontal="left", vertical="center")
    for c_sum in range(3, 15):
        col_l = get_column_letter(c_sum)
        ws_b.cell(r_tot, c_sum, f"=SUM({col_l}4:{col_l}{r_tot-1})")
    for c_i in range(1, 15):
        cell = ws_b.cell(r_tot, c_i)
        cell.font = styles["bold_font"]
        cell.fill = styles["total_fill"]
        cell.border = styles["tot_bdr"]
        if c_i in (3, 7, 11):
            cell.number_format = "#,##0"
            cell.alignment = Alignment(horizontal="right", vertical="center")
        elif c_i in (5, 9, 13):
            cell.number_format = "#,##0.00"
            cell.alignment = Alignment(horizontal="right", vertical="center")
        elif c_i in (4, 6, 8, 10, 12, 14):
            cell.number_format = "0.00%"
            cell.alignment = Alignment(horizontal="right", vertical="center")
    ws_b.row_dimensions[r_tot].height = 24

    for sr, slbl, sdesc, r_s, r_e, sfill in [
        (19, "下跌總計(含跌停)", "跌停至 -2%~0% 加總", 4, 9, styles["down_fill"]),
        (20, "平盤總計(0%)", "漲跌幅 = 0% 個股", 10, 10, styles["flat_fill"]),
        (21, "上漲總計(含漲停)", "0%~+2% 至漲停 加總", 11, 16, styles["up_fill"]),
    ]:
        ws_b.cell(sr, 1, slbl).alignment = Alignment(horizontal="center", vertical="center")
        ws_b.cell(sr, 2, sdesc).alignment = Alignment(horizontal="left", vertical="center")
        for c_sum in range(3, 15):
            col_l = get_column_letter(c_sum)
            ws_b.cell(sr, c_sum, f"=SUM({col_l}{r_s}:{col_l}{r_e})")
        for c_i in range(1, 15):
            cell = ws_b.cell(sr, c_i)
            cell.font = styles["bold_font"]
            cell.fill = sfill
            cell.border = styles["grid"]
            if c_i in (3, 7, 11):
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif c_i in (5, 9, 13):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif c_i in (4, 6, 8, 10, 12, 14):
                cell.number_format = "0.00%"
                cell.alignment = Alignment(horizontal="right", vertical="center")
        ws_b.row_dimensions[sr].height = 21

    bar_chart = BarChart()
    bar_chart.type = "col"
    bar_chart.style = 10
    bar_chart.title = "全市場漲跌家數分布與市值權重對照（上市 + 上櫃）"
    bar_chart.y_axis.title = "家數 (檔)"
    bar_chart.x_axis.title = "漲跌幅區間"
    bar_chart.add_data(Reference(ws_b, min_col=11, min_row=3, max_row=16), titles_from_data=True)
    bar_chart.set_categories(Reference(ws_b, min_col=1, min_row=4, max_row=16))
    bar_chart.series[0].graphicalProperties.solidFill = "0F4C5C"
    bar_chart.width = 28
    bar_chart.height = 13

    line_chart = LineChart()
    line_chart.add_data(Reference(ws_b, min_col=14, min_row=3, max_row=16), titles_from_data=True)
    line_chart.y_axis.axId = 200
    line_chart.y_axis.title = "市值權重 (%)"
    line_chart.y_axis.number_format = "0.0%"
    line_chart.y_axis.crosses = "max"
    line_chart.y_axis.majorGridlines = None
    line_chart.series[0].graphicalProperties.line.solidFill = "DC2626"
    line_chart.series[0].graphicalProperties.line.width = 26000
    line_chart.series[0].marker.symbol = "circle"
    line_chart.series[0].marker.size = 6
    bar_chart += line_chart
    ws_b.add_chart(bar_chart, "A23")

    _auto_fit_columns(ws_b, fixed_widths={1: 18, 2: 30, 3: 11, 4: 13.5, 5: 16, 6: 13.5, 7: 11, 8: 13.5, 9: 16, 10: 13.5, 11: 11, 12: 13.5, 13: 16, 14: 13.5})
    ws_b.freeze_panes = "C4"
    _apply_print_setup(ws_b, title_rows="1:3", landscape=True)


def build_model_workbook(
    records: List[Dict[str, Any]],
    indices: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> openpyxl.Workbook:
    wb = openpyxl.Workbook()
    ws_s = wb.active
    ws_s.title = "情境試算總表"
    ws_breadth = wb.create_sheet(title="市場漲跌家數分布")
    ws_twse = wb.create_sheet(title="上市個股明細")
    ws_tpex = wb.create_sheet(title="上櫃個股明細")
    ws_i_twse = wb.create_sheet(title="上市產業彙總")
    ws_i_tpex = wb.create_sheet(title="上櫃產業彙總")

    styles = _make_styles()
    idx_info = indices or {}
    p_info = params or {}
    m_info = meta or {}

    data_date = str(idx_info.get("date") or m_info.get("trade_date") or now_tw().strftime("%Y-%m-%d"))
    upd_time = str(m_info.get("trade_time") or now_tw().strftime("%H:%M:%S"))
    mode_tag = "盤中即時" if m_info.get("mode") == "intraday" else ("最新快照" if m_info.get("mode") == "live_after" else "盤後收盤")
    engine_tag = str(m_info.get("engine") or "auto")

    twse_records = [r for r in records if r.get("market", "上市") == "上市"]
    tpex_records = [r for r in records if r.get("market") == "上櫃"]

    _populate_market_detail_sheet(ws_twse, twse_records, "上市", "B", styles)
    _populate_market_detail_sheet(ws_tpex, tpex_records, "上櫃", "F", styles)
    _populate_market_breadth_sheet(ws_breadth, len(twse_records), len(tpex_records), styles)
    _populate_market_industry_sheet(ws_i_twse, twse_records, "上市", "上市個股明細", "B", styles, data_date=data_date)
    _populate_market_industry_sheet(ws_i_tpex, tpex_records, "上櫃", "上櫃個股明細", "F", styles, data_date=data_date)

    # Sheet 1: 情境試算總表（A:C 上市 / E:G 上櫃，S1 / S2 / LTM / NTM / Q*4）
    ws_s.merge_cells("A1:G1")
    ws_s["A1"] = "台灣上市 (TWSE) 與上櫃 (TPEx) 獨立大盤指數、權重與 LTM/NTM/Q*4 PE 情境試算總表｜Producer : Rex"
    ws_s["A1"].font = styles["title_font"]
    ws_s["A1"].fill = styles["navy_fill"]
    ws_s["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_s.row_dimensions[1].height = 30

    ws_s.merge_cells("A2:G2")
    ws_s["A2"] = (
        f"資料日期：{data_date}　|　行情時間：{upd_time}　|　報價模式：{mode_tag} ({engine_tag})　|　"
        f"上市 {len(twse_records)} 檔 / 上櫃 {len(tpex_records)} 檔"
    )
    ws_s["A2"].font = styles["meta_font"]
    ws_s["A2"].fill = styles["meta_fill"]
    ws_s["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_s.row_dimensions[2].height = 20

    cap_dec = safe_float(p_info.get("cap"))
    cap_dec = 0.50 if cap_dec is None else (cap_dec / 100.0 if cap_dec > 5 else cap_dec)
    floor_dec = safe_float(p_info.get("floor"))
    floor_dec = -0.30 if floor_dec is None else (floor_dec / 100.0 if floor_dec < -5 else floor_dec)

    def build_market_panel(col_lbl: int, col_val: int, col_note: int, mkt_name: str, sheet_name: str, def_idx: float, def_tgt: float, sub_fill_obj, sec_font_obj) -> None:
        c_let = get_column_letter(col_val)
        rows_spec = [
            (3, f"【{mkt_name}】大盤指數與基值計算 (獨立體系)", None, None, False, ""),
            (4, f"當日實際{mkt_name}指數 (手動輸入)", def_idx, "#,##0.00", True, f"請輸入當日{mkt_name}點數"),
            (5, f"推算{mkt_name}發行量基值 (元)", f"={c_let}6/{c_let}4*100", "#,##0", False, "當日總市值 ÷ 實際指數 × 100"),
            (6, f"{mkt_name}當日總發行市值 (元)", f"={sheet_name}!{CL('mcap')}1", "#,##0", False, f"連結 {sheet_name}!{CL('mcap')}1"),
            (7, f"{mkt_name}昨日總發行市值 (元)", f"={sheet_name}!{CL('prev_mcap')}1", "#,##0", False, f"連結 {sheet_name}!{CL('prev_mcap')}1"),
            (8, f"{mkt_name}當日漲跌幅 (%)", f"=({c_let}6-{c_let}7)/{c_let}7", "+0.00%;-0.00%;0.00%", False, ""),
            (9, f"計算當日{mkt_name}指數 (點)", f"=({c_let}6/{c_let}5)*100", "#,##0.00", False, ""),
            (10, f"計算昨日{mkt_name}指數 (點)", f"=({c_let}7/{c_let}5)*100", "#,##0.00", False, ""),
            (11, f"{mkt_name}當日漲跌點數 (點)", f"={c_let}9-{c_let}10", "+#,##0.00;-#,##0.00;0.00", False, ""),
            (13, f"【{mkt_name}】S1 情境：設定目標指數 (等比例調整股價)", None, None, False, ""),
            (14, f"S1 目標{mkt_name}指數 (手動輸入)", def_tgt, "#,##0.00", True, f"僅影響{mkt_name}個股 S1 目標價"),
            (15, f"S1 目標變動點數 (點)", f"={c_let}14-{c_let}9", "+#,##0.00;-#,##0.00;0.00", False, ""),
            (16, f"S1 目標變動幅度 (%)", f"=({c_let}14-{c_let}9)/{c_let}9", "+0.00%;-0.00%;0.00%", False, ""),
            (18, f"【{mkt_name}】S2 情境：自訂個股股價試算", None, None, False, ""),
            (19, f"S2 模擬後新總市值 (元)", f"={sheet_name}!{CL('s2_mcap')}1", "#,##0", False, f"連結 {sheet_name}!{CL('s2_mcap')}1"),
            (20, f"S2 模擬後新指數 (點)", f"=({c_let}19/{c_let}5)*100", "#,##0.00", False, ""),
            (21, f"S2 變動點數 (點)", f"={c_let}20-{c_let}9", "+#,##0.00;-#,##0.00;0.00", False, ""),
            (22, f"S2 變動幅度 (%)", f"=({c_let}20-{c_let}9)/{c_let}9", "+0.00%;-0.00%;0.00%", False, ""),
            (24, f"【{mkt_name}】NTM EPS 成長率上下限參數", None, None, False, ""),
            (25, "NTM 成長率上限 Cap", cap_dec, "0.0%", True, "預設 +50%"),
            (26, "NTM 成長率下限 Floor", floor_dec, "0.0%", True, "預設 -30%"),
            (28, f"【{mkt_name}】整體 PE 總覽 (市值加權總和法)", None, None, False, ""),
            (29, f"目前 LTM PE", f"={sheet_name}!{CL('pe_cur_ltm')}1", '#,##0.00"x"', False, ""),
            (30, f"目前 NTM PE", f"={sheet_name}!{CL('pe_cur_ntm')}1", '#,##0.00"x"', False, ""),
            (31, f"目前 Q*4 PE", f"={sheet_name}!{CL('pe_cur_q4')}1", '#,##0.00"x"', False, ""),
            (32, f"S1 LTM PE", f"={sheet_name}!{CL('pe_s1_ltm')}1", '#,##0.00"x"', False, ""),
            (33, f"S1 NTM PE", f"={sheet_name}!{CL('pe_s1_ntm')}1", '#,##0.00"x"', False, ""),
            (34, f"S1 Q*4 PE", f"={sheet_name}!{CL('pe_s1_q4')}1", '#,##0.00"x"', False, ""),
            (35, f"S2 LTM PE", f"={sheet_name}!{CL('pe_s2_ltm')}1", '#,##0.00"x"', False, ""),
            (36, f"S2 NTM PE", f"={sheet_name}!{CL('pe_s2_ntm')}1", '#,##0.00"x"', False, ""),
            (37, f"S2 Q*4 PE", f"={sheet_name}!{CL('pe_s2_q4')}1", '#,##0.00"x"', False, ""),
        ]
        for r, lbl, val, fmt, is_inp, note in rows_spec:
            if val is None:
                ws_s.merge_cells(start_row=r, start_column=col_lbl, end_row=r, end_column=col_note)
                sec_c = ws_s.cell(r, col_lbl, lbl)
                sec_c.font = sec_font_obj
                sec_c.fill = sub_fill_obj
                sec_c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
                for cc in range(col_lbl, col_note + 1):
                    ws_s.cell(r, cc).border = styles["sec_bdr"]
                ws_s.row_dimensions[r].height = 23
            else:
                c1 = ws_s.cell(r, col_lbl, lbl)
                c2 = ws_s.cell(r, col_val, val)
                c3 = ws_s.cell(r, col_note, note)
                c1.font = styles["bold_font"] if is_inp else styles["reg_font"]
                c2.font = styles["inp_font"] if is_inp else styles["bold_font"]
                c3.font = styles["note_font"]
                if is_inp:
                    c2.fill = styles["inp_fill"]
                c2.number_format = fmt
                c2.alignment = Alignment(horizontal="right", vertical="center")
                c1.alignment = Alignment(horizontal="left", vertical="center")
                c3.alignment = Alignment(horizontal="left", vertical="center")
                c1.border = c2.border = c3.border = styles["grid"]
                ws_s.row_dimensions[r].height = 20

        for cr in (8, 11, 15, 16, 21, 22):
            addr = f"{c_let}{cr}"
            ws_s.conditional_formatting.add(addr, CellIsRule(operator="greaterThan", formula=["0"], font=styles["up_font"]))
            ws_s.conditional_formatting.add(addr, CellIsRule(operator="lessThan", formula=["0"], font=styles["down_font"]))

    twse_def_idx = safe_float(p_info.get("twse_actual_idx")) or safe_float(idx_info.get("twse_index")) or 1.0
    twse_def_tgt = safe_float(p_info.get("twse_target_idx")) or round(twse_def_idx * 1.04, 0)
    tpex_def_idx = safe_float(p_info.get("tpex_actual_idx")) or safe_float(idx_info.get("tpex_index")) or 1.0
    tpex_def_tgt = safe_float(p_info.get("tpex_target_idx")) or round(tpex_def_idx * 1.04, 0)

    build_market_panel(1, 2, 3, "上市 (TWSE)", "上市個股明細", twse_def_idx, twse_def_tgt, styles["sub_fill"], styles["sec_font"])
    build_market_panel(5, 6, 7, "上櫃 (TPEx)", "上櫃個股明細", tpex_def_idx, tpex_def_tgt, styles["sub_tpex_fill"], styles["sec_tpex_font"])

    # 官方參考對照（Rows 39-42）
    for r, lbl, tw_v, tp_v, fmt in [
        (39, "REF", None, None, None),
        (40, "官方指數漲跌點數 (點)", safe_float(idx_info.get("twse_change")) or 0.0, safe_float(idx_info.get("tpex_change")) or 0.0, "+#,##0.00;-#,##0.00;0.00"),
        (41, "官方指數漲跌幅 (%)", (safe_float(idx_info.get("twse_pct")) or 0.0) / 100.0, (safe_float(idx_info.get("tpex_pct")) or 0.0) / 100.0, "+0.00%;-0.00%;0.00%"),
        (42, "官方市場成交金額 (億元)", safe_float(idx_info.get("twse_amount_yi")) or 0.0, safe_float(idx_info.get("tpex_amount_yi")) or 0.0, "#,##0.00"),
    ]:
        if tw_v is None:
            ws_s.merge_cells(f"A{r}:C{r}")
            ws_s.merge_cells(f"E{r}:G{r}")
            ws_s.cell(r, 1, "【上市 (TWSE)】官方參考值").font = styles["sec_font"]
            ws_s.cell(r, 1).fill = styles["sub_fill"]
            ws_s.cell(r, 5, "【上櫃 (TPEx)】官方參考值").font = styles["sec_tpex_font"]
            ws_s.cell(r, 5).fill = styles["sub_tpex_fill"]
            for cc in (1, 2, 3, 5, 6, 7):
                ws_s.cell(r, cc).border = styles["sec_bdr"]
        else:
            ws_s.cell(r, 1, lbl).font = styles["reg_font"]
            c_tw = ws_s.cell(r, 2, tw_v); c_tw.font = styles["bold_font"]; c_tw.number_format = fmt; c_tw.alignment = Alignment(horizontal="right", vertical="center")
            ws_s.cell(r, 3, "來自官方/即時行情").font = styles["note_font"]
            ws_s.cell(r, 5, lbl).font = styles["reg_font"]
            c_tp = ws_s.cell(r, 6, tp_v); c_tp.font = styles["bold_font"]; c_tp.number_format = fmt; c_tp.alignment = Alignment(horizontal="right", vertical="center")
            ws_s.cell(r, 7, "來自官方/即時行情").font = styles["note_font"]
            for cc in (1, 2, 3, 5, 6, 7):
                ws_s.cell(r, cc).border = styles["grid"]
            if r in (40, 41):
                for addr in (f"B{r}", f"F{r}"):
                    ws_s.conditional_formatting.add(addr, CellIsRule(operator="greaterThan", formula=["0"], font=styles["up_font"]))
                    ws_s.conditional_formatting.add(addr, CellIsRule(operator="lessThan", formula=["0"], font=styles["down_font"]))

    # 名詞與情境說明（Rows 44-49）
    ws_s.merge_cells("A44:G44")
    ws_s["A44"] = "【名詞與情境定義說明】"
    ws_s["A44"].font = styles["sec_font"]
    ws_s["A44"].fill = styles["meta_fill"]
    for cc in range(1, 8):
        ws_s.cell(44, cc).border = styles["sec_bdr"]
    glossary_lines = [
        "S1 : 自行假定大盤指數, 個股依等比例調整股價",
        "S2 : 自行假定個股股價後, 大盤指數及個股權重因應調整",
        "LTM (Last 12 Mon)",
        "NTM (Next 12 Mon)",
        "Q*4 (以最近單季推未來EPS)",
    ]
    for i, line in enumerate(glossary_lines):
        rr = 45 + i
        ws_s.merge_cells(f"A{rr}:G{rr}")
        cell = ws_s.cell(rr, 1, line)
        cell.font = styles["reg_font"]
        cell.fill = styles["zebra_fill"]
        cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        for cc in range(1, 8):
            ws_s.cell(rr, cc).border = styles["grid"]
        ws_s.row_dimensions[rr].height = 19

    _auto_fit_columns(ws_s, fixed_widths={1: 36, 2: 20, 3: 24, 4: 4, 5: 36, 6: 20, 7: 24})
    ws_s.freeze_panes = "A3"
    _apply_print_setup(ws_s, title_rows="1:2", landscape=True)
    return wb


def build_model_workbook_bytes(
    records: List[Dict[str, Any]],
    indices: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> bytes:
    wb = build_model_workbook(records, indices=indices, params=params, meta=meta)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def save_model_workbook(
    output_path: str,
    records: List[Dict[str, Any]],
    indices: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> str:
    wb = build_model_workbook(records, indices=indices, params=params, meta=meta)
    wb.save(output_path)
    return output_path


def build_branch_workbook_bytes(d: Dict[str, Any]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    code = str(d.get("code") or "STOCK")
    name = str(d.get("name") or code)
    days = int(d.get("days") or 1)
    ws.title = f"{code}_分點買賣超"[:31]
    styles = _make_styles()

    ws.merge_cells("A1:O1")
    ws["A1"] = f"{name} ({code}) 券商分點買賣超 TOP 15 分析｜區間：{d.get('date_range', '')}（累計 {days} 天）｜Producer : Rex"
    ws["A1"].font = styles["title_font"]
    ws["A1"].fill = styles["navy_fill"]
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 30

    kpi_items = [
        ("股價", safe_float(d.get("price")) or 0.0, "#,##0.00"),
        ("漲跌", safe_float(d.get("change")) or 0.0, "+#,##0.00;-#,##0.00;0.00"),
        ("漲幅%", (safe_float(d.get("change_pct")) or 0.0) / 100.0, "+0.00%;-0.00%;0.00%"),
        ("成交量(張)", safe_float(d.get("vol_lots")) or 0.0, "#,##0"),
        ("TOP15淨差額(張)", safe_float(d.get("net_diff_lots")) or 0.0, "+#,##0;-#,##0;0"),
        ("主力集中度%", (safe_float(d.get("concentration_pct")) or 0.0) / 100.0, "+0.00%;-0.00%;0.00%"),
    ]
    col = 1
    for lbl, val, fmt in kpi_items:
        cl = ws.cell(2, col, lbl)
        cv = ws.cell(2, col + 1, val)
        cl.font = styles["bold_font"]; cl.fill = styles["meta_fill"]; cl.alignment = Alignment(horizontal="center", vertical="center")
        cv.font = styles["bold_font"]; cv.fill = styles["zebra_fill"]; cv.number_format = fmt; cv.alignment = Alignment(horizontal="right", vertical="center")
        cl.border = cv.border = styles["grid"]
        if lbl in ("漲跌", "漲幅%", "TOP15淨差額(張)", "主力集中度%"):
            cv.font = styles["up_font"] if val > 0 else (styles["down_font"] if val < 0 else styles["bold_font"])
        col += 2
    for cc in range(col, 16):
        ws.cell(2, cc).fill = styles["meta_fill"]
        ws.cell(2, cc).border = styles["grid"]
    ws.row_dimensions[2].height = 24

    headers = [
        "排名", "買超分點名稱", "買進張數", "賣出張數", "買超張數", "買超金額(萬)", "買超佔比%",
        "",
        "排名", "賣超分點名稱", "買進張數", "賣出張數", "賣超張數", "賣超金額(萬)", "賣超佔比%",
    ]
    for c_i, h in enumerate(headers, start=1):
        c = ws.cell(4, c_i, h)
        if c_i <= 7:
            c.fill = styles["buy_fill"]; c.font = styles["hdr_font"]
        elif c_i >= 9:
            c.fill = styles["sell_fill"]; c.font = styles["hdr_font"]
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = styles["grid"] if c_i != 8 else Border()
    ws.row_dimensions[4].height = 26

    buys = d.get("buy_branches") or []
    sells = d.get("sell_branches") or []
    max_len = max(len(buys), len(sells), 1)
    for i in range(max_len):
        r = 5 + i
        b = buys[i] if i < len(buys) else None
        s = sells[i] if i < len(sells) else None
        r_fill = styles["zebra_fill"] if r % 2 == 0 else None
        if b:
            for c_i, v, fmt, aln, fnt in [
                (1, i + 1, "0", "center", styles["reg_font"]),
                (2, b.get("branch", ""), "@", "left", styles["bold_font"]),
                (3, safe_float(b.get("buy_lots")) or 0, "#,##0", "right", styles["reg_font"]),
                (4, safe_float(b.get("sell_lots")) or 0, "#,##0", "right", styles["reg_font"]),
                (5, safe_float(b.get("net_lots")) or 0, "+#,##0;-#,##0;0", "right", styles["up_font"]),
                (6, safe_float(b.get("net_amt_wan")) or 0, "#,##0.0", "right", styles["up_font"]),
                (7, (safe_float(b.get("pct")) or 0) / 100.0, "0.00%", "right", styles["reg_font"]),
            ]:
                cell = ws.cell(r, c_i, v)
                cell.number_format = fmt; cell.alignment = Alignment(horizontal=aln, vertical="center")
                cell.font = fnt; cell.border = styles["grid"]
                if r_fill: cell.fill = r_fill
        if s:
            for c_i, v, fmt, aln, fnt in [
                (9, i + 1, "0", "center", styles["reg_font"]),
                (10, s.get("branch", ""), "@", "left", styles["bold_font"]),
                (11, safe_float(s.get("buy_lots")) or 0, "#,##0", "right", styles["reg_font"]),
                (12, safe_float(s.get("sell_lots")) or 0, "#,##0", "right", styles["reg_font"]),
                (13, safe_float(s.get("net_lots")) or 0, "+#,##0;-#,##0;0", "right", styles["down_font"]),
                (14, safe_float(s.get("net_amt_wan")) or 0, "#,##0.0", "right", styles["down_font"]),
                (15, (safe_float(s.get("pct")) or 0) / 100.0, "0.00%", "right", styles["reg_font"]),
            ]:
                cell = ws.cell(r, c_i, v)
                cell.number_format = fmt; cell.alignment = Alignment(horizontal=aln, vertical="center")
                cell.font = fnt; cell.border = styles["grid"]
                if r_fill: cell.fill = r_fill
        ws.row_dimensions[r].height = 20

    ws.freeze_panes = "A5"
    _auto_fit_columns(ws, fixed_widths={1: 7, 2: 20, 3: 12, 4: 12, 5: 13, 6: 14, 7: 11, 8: 3, 9: 7, 10: 20, 11: 12, 12: 12, 13: 13, 14: 14, 15: 11})
    _apply_print_setup(ws, title_rows="1:4", landscape=True)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
