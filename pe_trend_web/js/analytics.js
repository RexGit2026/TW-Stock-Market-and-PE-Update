/* ==========================================================================
   analytics.js — 估值統計計算、PE 情境試算矩陣、名單解析與 CSV 匯入匯出
   ========================================================================== */
(function (root) {
  'use strict';
  const VT = (root.ValTerm = root.ValTerm || {});

  function fmtNum(val, decimals = 2) {
    if (val === null || val === undefined || val === '' || Number.isNaN(Number(val))) return '—';
    return Number(val).toFixed(decimals);
  }

  function fmtSignedPct(val, decimals = 1) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
    const n = Number(val);
    return `${n >= 0 ? '+' : ''}${n.toFixed(decimals)}%`;
  }

  function calcMean(arr) {
    if (!arr || !arr.length) return null;
    let sum = 0;
    for (let i = 0; i < arr.length; i++) sum += arr[i];
    return sum / arr.length;
  }

  function calcQuantile(sortedArr, q) {
    if (!sortedArr || !sortedArr.length) return null;
    const pos = (sortedArr.length - 1) * q;
    const base = Math.floor(pos);
    const rest = pos - base;
    if (sortedArr[base + 1] !== undefined) {
      return sortedArr[base] + rest * (sortedArr[base + 1] - sortedArr[base]);
    }
    return sortedArr[base];
  }

  function calcPercentileRank(sortedArr, val) {
    if (!sortedArr || !sortedArr.length || val === null || val === undefined || Number.isNaN(val)) return null;
    let count = 0;
    for (let i = 0; i < sortedArr.length; i++) {
      if (sortedArr[i] <= val) count++;
      else break;
    }
    return (count / sortedArr.length) * 100;
  }

  function downsampleSeries(series, maxPts = 340) {
    if (!series || series.length <= maxPts) return series || [];
    const step = Math.ceil(series.length / maxPts);
    const out = series.filter((_, i) => i % step === 0);
    if (out[out.length - 1] !== series[series.length - 1]) out.push(series[series.length - 1]);
    return out;
  }

  function computeStockStats(stock, state) {
    const id = stock.id;
    const market = VT.getMarket(id);

    if (state.rawSeries[id] && state.rawSeries[id].length > 0) {
      const inRange = state.rawSeries[id].filter(pt => pt.year >= state.startYear && pt.year <= state.endYear);
      if (!inRange.length) {
        return { ...stock, market, hasData: false, source: 'daily', startDate: '—', endDate: '—', series: null, yearly: null, quarterlyEps: [] };
      }

      const latestPt = inRange[inRange.length - 1];
      const validPePts = inRange.filter(pt => pt.per > 0 && (state.noCap || pt.per <= state.capValue));
      const peVals = validPePts.map(pt => pt.per);
      const peSorted = [...peVals].sort((a, b) => a - b);

      const validPbrPts = inRange.filter(pt => pt.pbr > 0);
      const pbrSorted = validPbrPts.map(pt => pt.pbr).sort((a, b) => a - b);
      const validYieldPts = inRange.filter(pt => pt.yield !== null && pt.yield >= 0);

      const latestPe = validPePts.length ? validPePts[validPePts.length - 1].per : (latestPt.per > 0 ? latestPt.per : null);
      const latestPbr = validPbrPts.length ? validPbrPts[validPbrPts.length - 1].pbr : null;
      const latestYield = validYieldPts.length ? validYieldPts[validYieldPts.length - 1].yield : null;

      let latestClose = null;
      let ttmEps = null;
      for (let i = inRange.length - 1; i >= 0; i--) {
        if (latestClose === null && inRange[i].close > 0) latestClose = inRange[i].close;
        if (ttmEps === null && inRange[i].ttmEps !== null && !Number.isNaN(inRange[i].ttmEps)) ttmEps = inRange[i].ttmEps;
        if (latestClose !== null && ttmEps !== null) break;
      }

      const p10Pe = calcQuantile(peSorted, 0.10);
      const p25Pe = calcQuantile(peSorted, 0.25);
      const medianPe = calcQuantile(peSorted, 0.50);
      const p75Pe = calcQuantile(peSorted, 0.75);
      const p90Pe = calcQuantile(peSorted, 0.90);
      const meanPe = calcMean(peVals);
      const lowPe = peSorted.length ? peSorted[0] : null;
      const highPe = peSorted.length ? peSorted[peSorted.length - 1] : null;
      const pePct = calcPercentileRank(peSorted, latestPe);
      const medianPbr = calcQuantile(pbrSorted, 0.50);
      const pbrPct = calcPercentileRank(pbrSorted, latestPbr);

      const yearly = { pe: {}, pbr: {}, yield: {}, eps: {}, close: {} };
      const byYear = {};
      for (const pt of inRange) {
        if (!byYear[pt.year]) byYear[pt.year] = { pe: [], pbr: [], yield: [], eps: [], close: [] };
        if (pt.per > 0 && (state.noCap || pt.per <= state.capValue)) byYear[pt.year].pe.push(pt.per);
        if (pt.pbr > 0) byYear[pt.year].pbr.push(pt.pbr);
        if (pt.yield !== null && pt.yield >= 0) byYear[pt.year].yield.push(pt.yield);
        if (pt.ttmEps !== null && !Number.isNaN(pt.ttmEps)) byYear[pt.year].eps.push(pt.ttmEps);
        if (pt.close > 0) byYear[pt.year].close.push(pt.close);
      }
      for (const yr of Object.keys(byYear)) {
        const b = byYear[yr];
        if (b.pe.length) yearly.pe[yr] = calcQuantile(b.pe.sort((a, c) => a - c), 0.5);
        if (b.pbr.length) yearly.pbr[yr] = calcQuantile(b.pbr.sort((a, c) => a - c), 0.5);
        if (b.yield.length) yearly.yield[yr] = calcMean(b.yield);
        if (b.eps.length) yearly.eps[yr] = calcMean(b.eps);
        if (b.close.length) yearly.close[yr] = calcMean(b.close);
      }

      return {
        ...stock,
        market,
        hasData: true,
        source: 'daily',
        startDate: inRange[0].date,
        endDate: latestPt.date,
        latestClose,
        ttmEps,
        latestPe,
        meanPe,
        medianPe,
        p10Pe,
        p25Pe,
        p75Pe,
        p90Pe,
        lowPe,
        highPe,
        pePct,
        latestPbr,
        medianPbr,
        pbrPct,
        latestYield,
        series: inRange,
        yearly,
        quarterlyEps: state.quarterlyEps[id] || [],
      };
    }

    if (state.csvOverrides[id]) {
      return { ...stock, market, hasData: true, source: 'csv', ...state.csvOverrides[id], series: null, yearly: null, quarterlyEps: [] };
    }

    const s = VT.SNAPSHOT_DATA[id];
    if (s) {
      const ttmEps = s.pe > 0 ? s.close / s.pe : null;
      const span = Math.max(0.01, s.highPe - s.lowPe);
      const pePct = Math.max(0, Math.min(100, ((s.pe - s.lowPe) / span) * 100));
      const p25Pe = s.lowPe + (s.meanPe - s.lowPe) * 0.5;
      const p75Pe = s.meanPe + (s.highPe - s.meanPe) * 0.5;
      const pbrPct = Math.max(0, Math.min(100, (s.pbr / (s.medPbr * 2)) * 100));
      return {
        ...stock,
        market,
        hasData: true,
        source: 'snapshot',
        startDate: s.startDate,
        endDate: '2026-11-29',
        latestClose: s.close,
        ttmEps,
        latestPe: s.pe,
        meanPe: s.meanPe,
        medianPe: s.meanPe,
        p10Pe: s.lowPe,
        p25Pe,
        p75Pe,
        p90Pe: s.highPe,
        lowPe: s.lowPe,
        highPe: s.highPe,
        pePct,
        latestPbr: s.pbr,
        medianPbr: s.medPbr,
        pbrPct,
        latestYield: s.yield,
        series: null,
        yearly: null,
        quarterlyEps: [],
      };
    }

    return {
      ...stock, market, hasData: false, source: 'none', startDate: '—', endDate: '—',
      latestClose: null, ttmEps: null, latestPe: null, meanPe: null, medianPe: null,
      p10Pe: null, p25Pe: null, p75Pe: null, p90Pe: null, lowPe: null, highPe: null, pePct: null,
      latestPbr: null, medianPbr: null, pbrPct: null, latestYield: null, series: null, yearly: null, quarterlyEps: [],
    };
  }

  function computeRangeStats(slice, fallbackRow, state) {
    if (!state.navRecalcStats) {
      return {
        p10Pe: fallbackRow.p10Pe,
        p25Pe: fallbackRow.p25Pe,
        medianPe: fallbackRow.medianPe,
        meanPe: fallbackRow.meanPe,
        p75Pe: fallbackRow.p75Pe,
        p90Pe: fallbackRow.p90Pe,
        pePct: fallbackRow.pePct,
        latestClose: fallbackRow.latestClose,
        ttmEps: fallbackRow.ttmEps,
        latestPe: fallbackRow.latestPe,
        latestPbr: fallbackRow.latestPbr,
        latestYield: fallbackRow.latestYield,
      };
    }

    const validPePts = slice.filter(pt => pt.per > 0 && (state.noCap || pt.per <= state.capValue));
    const peVals = validPePts.map(pt => pt.per);
    const peSorted = [...peVals].sort((a, b) => a - b);
    const latestPe = validPePts.length ? validPePts[validPePts.length - 1].per : null;

    let latestClose = null, ttmEps = null, latestPbr = null, latestYield = null;
    for (let i = slice.length - 1; i >= 0; i--) {
      if (latestClose === null && slice[i].close > 0) latestClose = slice[i].close;
      if (ttmEps === null && slice[i].ttmEps !== null && !Number.isNaN(slice[i].ttmEps)) ttmEps = slice[i].ttmEps;
      if (latestPbr === null && slice[i].pbr > 0) latestPbr = slice[i].pbr;
      if (latestYield === null && slice[i].yield !== null && slice[i].yield >= 0) latestYield = slice[i].yield;
      if (latestClose !== null && ttmEps !== null && latestPbr !== null && latestYield !== null) break;
    }

    return {
      p10Pe: calcQuantile(peSorted, 0.10),
      p25Pe: calcQuantile(peSorted, 0.25),
      medianPe: calcQuantile(peSorted, 0.50),
      meanPe: calcMean(peVals),
      p75Pe: calcQuantile(peSorted, 0.75),
      p90Pe: calcQuantile(peSorted, 0.90),
      pePct: calcPercentileRank(peSorted, latestPe),
      latestClose,
      ttmEps,
      latestPe,
      latestPbr,
      latestYield,
    };
  }

  /**
   * PE 情境試算引擎：計算悲觀／合理／樂觀目標價、現價位置與 3x5 EPS×PE 敏感度矩陣
   */
  function computePeScenarios(params) {
    const latestClose = Number(params.latestClose) > 0 ? Number(params.latestClose) : null;
    const forwardEps = Number(params.forwardEps);
    const bearPe = Number(params.bearPe) > 0 ? Number(params.bearPe) : 10;
    const basePe = Number(params.basePe) > 0 ? Number(params.basePe) : 15;
    const bullPe = Number(params.bullPe) > 0 ? Number(params.bullPe) : 20;
    const hasEps = Number.isFinite(forwardEps) && forwardEps > 0;

    const buildCard = (key, label, pe) => {
      const targetPrice = hasEps ? forwardEps * pe : null;
      const upsidePct = targetPrice !== null && latestClose ? ((targetPrice / latestClose) - 1) * 100 : null;
      return { key, label, pe, targetPrice, upsidePct };
    };

    const bear = buildCard('bear', '悲觀情境', bearPe);
    const base = buildCard('base', '合理情境', basePe);
    const bull = buildCard('bull', '樂觀情境', bullPe);

    let pricePositionPct = 50;
    let positionStatus = 'inside';
    if (latestClose && bear.targetPrice !== null && bull.targetPrice !== null && bull.targetPrice > bear.targetPrice) {
      const rawPct = ((latestClose - bear.targetPrice) / (bull.targetPrice - bear.targetPrice)) * 100;
      if (rawPct < 0) positionStatus = 'below';
      else if (rawPct > 100) positionStatus = 'above';
      pricePositionPct = Math.max(0, Math.min(100, rawPct));
    }

    const peCols = [
      bearPe,
      (bearPe + basePe) / 2,
      basePe,
      (basePe + bullPe) / 2,
      bullPe,
    ];
    const epsFactors = [
      { label: '-15%', factor: 0.85 },
      { label: '預估基準', factor: 1.0 },
      { label: '+15%', factor: 1.15 },
    ];

    const sensitivityMatrix = epsFactors.map(row => {
      const eps = hasEps ? forwardEps * row.factor : null;
      return {
        label: row.label,
        factor: row.factor,
        eps,
        cells: peCols.map(pe => {
          const targetPrice = eps !== null ? eps * pe : null;
          const upsidePct = targetPrice !== null && latestClose ? ((targetPrice / latestClose) - 1) * 100 : null;
          return { pe, targetPrice, upsidePct };
        }),
      };
    });

    return {
      latestClose,
      forwardEps: hasEps ? forwardEps : null,
      bear,
      base,
      bull,
      pricePositionPct,
      positionStatus,
      peCols,
      sensitivityMatrix,
    };
  }

  function decodeTextBuffer(buf) {
    try { return new TextDecoder('utf-8', { fatal: true }).decode(buf); }
    catch {
      try { return new TextDecoder('big5').decode(buf); }
      catch { return new TextDecoder('utf-8').decode(buf); }
    }
  }

  function parseStockListText(raw, infoCache = {}) {
    const text = String(raw || '').replace(/^\uFEFF/, '').trim();
    if (!text) return [];
    const lines = text.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
    const map = new Map();
    const twCodeRe = /^\d{4,6}[A-Za-z]?$/;
    const usCodeRe = /^[A-Za-z]{1,6}([.-][A-Za-z]{1,2})?$/;
    const reservedWords = new Set(['TICKER', 'SYMBOL', 'STOCK', 'CODE', 'NAME', 'ID', 'PER', 'PBR', 'EPS', 'DATE', 'CLOSE', 'YIELD', 'NOTE']);

    const isValidTicker = t => {
      const u = t.toUpperCase();
      if (reservedWords.has(u)) return false;
      return twCodeRe.test(u) || usCodeRe.test(u);
    };

    const pushCode = (code, inName, inSub, inNote) => {
      if (map.has(code)) return;
      const b = VT.lookupStockMeta(code);
      const c = infoCache[code];
      const isUs = VT.isUSStock(code);
      map.set(code, {
        id: code,
        name: inName || b?.name || c?.name || (isUs ? code : `台股 ${code}`),
        sub: inSub || b?.sub || c?.sub || (isUs ? '美股自訂' : '自訂匯入'),
        note: inNote || '',
        needsInfo: !inName && !b && !c,
      });
    };

    lines.forEach((line, idx) => {
      const first = line.split(/[\t,，\s]+/)[0]?.replace(/^"|"$/g, '').trim() || '';
      if (idx === 0 && !isValidTicker(first) && /(代號|代碼|股號|stock|ticker|symbol|id|名稱)/i.test(line)) return;

      const sepTokens = line.split(/[\t,，;；]+/).map(t => t.replace(/^"|"$/g, '').trim()).filter(Boolean);
      const spTokens = line.split(/\s+/).map(t => t.replace(/^"|"$/g, '').trim()).filter(Boolean);

      if (sepTokens.length > 1 && sepTokens.every(t => isValidTicker(t))) {
        sepTokens.forEach(c => pushCode(c.toUpperCase(), '', '', ''));
        return;
      }
      if (sepTokens.length === 1 && spTokens.length > 1 && spTokens.every(t => isValidTicker(t))) {
        spTokens.forEach(c => pushCode(c.toUpperCase(), '', '', ''));
        return;
      }
      const cols = sepTokens.length >= 2 ? sepTokens : spTokens;
      if (cols.length && isValidTicker(cols[0])) {
        pushCode(
          cols[0].toUpperCase(),
          cols[1] && !isValidTicker(cols[1]) ? cols[1] : '',
          cols[2] || '',
          cols[3] || ''
        );
      }
    });
    return Array.from(map.values());
  }

  function downloadFile(filename, content, mimeType = 'text/csv;charset=utf-8;') {
    const prefix = mimeType.includes('csv') ? '\uFEFF' : '';
    const blob = new Blob([prefix + content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  function csvEsc(val) {
    const s = String(val ?? '');
    if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
    return s;
  }

  function exportSummaryCSV(rows, state) {
    const valid = rows.filter(r => r.hasData);
    if (!valid.length) return { ok: false, msg: '目前無有效資料可匯出' };
    const headers = ['代號', '市場', '名稱', '次產業', '備註', '來源', '收盤價', '推算TTM_EPS', '最新PE', '平均PE', '中位數PE', 'P25_PE', 'P75_PE', 'PE分位(%)', '最新PBR', '中位數PBR', '最新殖利率(%)'];
    const lines = [headers.join(',')];
    valid.forEach(r => {
      lines.push([
        r.id, r.market, csvEsc(r.name), csvEsc(r.sub), csvEsc(r.note || ''), r.source,
        fmtNum(r.latestClose), fmtNum(r.ttmEps), fmtNum(r.latestPe), fmtNum(r.meanPe), fmtNum(r.medianPe),
        fmtNum(r.p25Pe), fmtNum(r.p75Pe), fmtNum(r.pePct, 1), fmtNum(r.latestPbr), fmtNum(r.medianPbr), fmtNum(r.latestYield)
      ].join(','));
    });
    downloadFile(`valuation_summary_${state.startYear}_${state.endYear}.csv`, lines.join('\n'));
    return { ok: true, count: valid.length };
  }

  function exportRawDailyCSV(state) {
    const ids = Object.keys(state.rawSeries);
    if (!ids.length) return { ok: false, msg: '尚未抓取任何逐日原始數據' };
    const metaMap = new Map();
    (state.watchlists?.groups || []).forEach(g => g.stocks.forEach(s => { if (!metaMap.has(s.id)) metaMap.set(s.id, s); }));
    const lines = ['date,stock_id,stock_name,sub_industry,close,PER,PBR,dividend_yield,ttm_eps'];
    let cnt = 0;
    ids.forEach(id => {
      const m = metaMap.get(id) || VT.lookupStockMeta(id) || { name: state.infoCache[id]?.name || id, sub: state.infoCache[id]?.sub || '自訂匯入' };
      state.rawSeries[id].forEach(p => {
        lines.push(`${p.date},${id},${csvEsc(m.name)},${csvEsc(m.sub)},${p.close ?? ''},${p.per},${p.pbr},${p.yield ?? ''},${p.ttmEps !== null ? p.ttmEps.toFixed(4) : ''}`);
        cnt++;
      });
    });
    downloadFile(`valuation_raw_daily_${new Date().toISOString().slice(0, 10)}.csv`, lines.join('\n'));
    return { ok: true, stockCount: ids.length, rowCount: cnt };
  }

  function exportMatrixCSV(rows, state) {
    const metric = state.matrixMetric;
    const dailyRows = rows.filter(r => r.source === 'daily' && r.yearly && Object.keys(r.yearly[metric] || {}).length > 0);
    if (!dailyRows.length) return { ok: false, msg: '請先抓取逐日資料後再匯出年度矩陣' };
    const years = [];
    for (let y = state.startYear; y <= state.endYear; y++) years.push(y);
    const lines = [['代號', '名稱', '次產業', ...years].join(',')];
    dailyRows.forEach(r => {
      const m = r.yearly[metric] || {};
      lines.push([r.id, csvEsc(r.name), csvEsc(r.sub), ...years.map(y => (m[y] !== undefined ? fmtNum(m[y]) : ''))].join(','));
    });
    downloadFile(`yearly_matrix_${metric}_${state.startYear}_${state.endYear}.csv`, lines.join('\n'));
    return { ok: true, metric };
  }

  function exportWatchlistCSV(group) {
    if (!group || !group.stocks.length) return { ok: false, msg: '此股群尚無標的' };
    const lines = ['代號,名稱,次產業,備註'];
    group.stocks.forEach(s => {
      lines.push([s.id, csvEsc(s.name), csvEsc(s.sub), csvEsc(s.note || '')].join(','));
    });
    const safeName = group.name.replace(/[\\/:*?"<>|]/g, '_');
    downloadFile(`watchlist_${safeName}.csv`, lines.join('\n'));
    return { ok: true, count: group.stocks.length };
  }

  function parseCsvRow(line) {
    const result = [];
    let cur = '';
    let inQuotes = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (ch === '"') {
        if (inQuotes && line[i + 1] === '"') {
          cur += '"';
          i++;
        } else {
          inQuotes = !inQuotes;
        }
      } else if (ch === ',' && !inQuotes) {
        result.push(cur.trim());
        cur = '';
      } else {
        cur += ch;
      }
    }
    result.push(cur.trim());
    return result;
  }

  function parseDataCSVText(rawText) {
    const text = String(rawText || '').replace(/^\uFEFF/, '');
    const lines = text.split(/\r?\n/).filter(l => l.trim());
    if (lines.length < 2) throw new Error('CSV 內容不足');
    const headers = parseCsvRow(lines[0]);
    const lh = headers.map(h => h.toLowerCase());

    const iDate = lh.indexOf('date');
    const iSid = lh.findIndex(h => h === 'stock_id' || h === '代號');
    const iPer = lh.findIndex(h => h === 'per' || h === 'pe');

    if (iDate !== -1 && iSid !== -1 && iPer !== -1) {
      const iClose = lh.indexOf('close');
      const iPbr = lh.indexOf('pbr');
      const iYld = lh.findIndex(h => h === 'dividend_yield' || h === 'yield');
      const iEps = lh.indexOf('ttm_eps');
      const iName = lh.findIndex(h => h === 'stock_name' || h === '名稱');
      const iSub = lh.findIndex(h => h === 'sub_industry' || h === '次產業');

      const grouped = {};
      const meta = {};
      let total = 0;
      for (let i = 1; i < lines.length; i++) {
        const c = parseCsvRow(lines[i]);
        const date = c[iDate], id = String(c[iSid] || '').toUpperCase(), per = parseFloat(c[iPer]);
        if (!date || !id || Number.isNaN(per)) continue;
        const close = iClose !== -1 && c[iClose] !== '' ? parseFloat(c[iClose]) : null;
        const pbr = iPbr !== -1 && c[iPbr] !== '' ? parseFloat(c[iPbr]) : 0;
        const yld = iYld !== -1 && c[iYld] !== '' ? parseFloat(c[iYld]) : null;
        let ttmEps = iEps !== -1 && c[iEps] !== '' ? parseFloat(c[iEps]) : null;
        if (ttmEps === null && close > 0 && per > 0) ttmEps = close / per;
        if (!grouped[id]) grouped[id] = [];
        grouped[id].push({ date, year: Number(date.slice(0, 4)), close, per, pbr: Number.isNaN(pbr) ? 0 : pbr, yield: Number.isNaN(yld) ? null : yld, ttmEps });
        if (!meta[id]) meta[id] = { name: iName !== -1 ? c[iName] : '', sub: iSub !== -1 ? c[iSub] : '' };
        total++;
      }
      if (!Object.keys(grouped).length) throw new Error('未解析出有效逐日記錄');
      return { kind: 'daily', grouped, meta, total };
    }

    const iId = headers.findIndex(h => h.includes('代號'));
    const iPe = headers.findIndex(h => h.includes('最新PE') || h.includes('最新 PE'));
    if (iId === -1 || iPe === -1) {
      throw new Error('無法辨識欄位；若要匯入個股名單請至「🗂 管理 → 批次匯入名單」。');
    }
    const findIdx = kw => headers.findIndex(h => h.includes(kw));
    const iN = findIdx('名稱'), iS = findIdx('次產業'), iCl = findIdx('收盤'), iEp = findIdx('EPS'),
      iMn = findIdx('平均PE'), iMd = findIdx('中位數PE'), iP25 = findIdx('P25'), iP75 = findIdx('P75'),
      iPct = findIdx('分位'), iPb = findIdx('最新PBR'), iMpb = findIdx('中位數PBR'), iYd = findIdx('殖利率');

    const overrides = {};
    const meta = {};
    for (let i = 1; i < lines.length; i++) {
      const c = parseCsvRow(lines[i]);
      const id = String(c[iId] || '').toUpperCase(), latestPe = parseFloat(c[iPe]);
      if (!id || Number.isNaN(latestPe)) continue;
      const numOr = (idx, fallback = null) => (idx !== -1 && !Number.isNaN(parseFloat(c[idx])) ? parseFloat(c[idx]) : fallback);
      const medianPe = numOr(iMd, numOr(iMn, latestPe));
      const p25Pe = numOr(iP25, medianPe * 0.75);
      const p75Pe = numOr(iP75, medianPe * 1.25);
      const latestClose = numOr(iCl, null);
      const ttmEps = numOr(iEp, latestClose && latestPe > 0 ? latestClose / latestPe : null);
      const latestPbr = numOr(iPb, null);
      const medianPbr = numOr(iMpb, latestPbr);

      overrides[id] = {
        startDate: '2007-01-01', endDate: 'CSV 匯入',
        latestClose, ttmEps, latestPe, meanPe: numOr(iMn, medianPe), medianPe,
        p10Pe: p25Pe * 0.85, p25Pe, p75Pe, p90Pe: p75Pe * 1.15, lowPe: p25Pe * 0.8, highPe: p75Pe * 1.2,
        pePct: numOr(iPct, 50), latestPbr, medianPbr, pbrPct: 50, latestYield: numOr(iYd, null),
      };
      meta[id] = { name: (iN !== -1 && c[iN]) ? c[iN] : '', sub: (iS !== -1 && c[iS]) ? c[iS] : '' };
    }
    return { kind: 'summary', overrides, meta, total: Object.keys(overrides).length };
  }

  VT.fmtNum = fmtNum;
  VT.fmtSignedPct = fmtSignedPct;
  VT.calcMean = calcMean;
  VT.calcQuantile = calcQuantile;
  VT.calcPercentileRank = calcPercentileRank;
  VT.downsampleSeries = downsampleSeries;
  VT.computeStockStats = computeStockStats;
  VT.computeRangeStats = computeRangeStats;
  VT.computePeScenarios = computePeScenarios;
  VT.decodeTextBuffer = decodeTextBuffer;
  VT.parseStockListText = parseStockListText;
  VT.downloadFile = downloadFile;
  VT.exportSummaryCSV = exportSummaryCSV;
  VT.exportRawDailyCSV = exportRawDailyCSV;
  VT.exportMatrixCSV = exportMatrixCSV;
  VT.exportWatchlistCSV = exportWatchlistCSV;
  VT.parseDataCSVText = parseDataCSVText;
})(window);
