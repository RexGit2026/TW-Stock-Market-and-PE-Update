/* ==========================================================================
   charts.js — 深淺雙主題 Chart.js 4 圖表、時間區間 Navigator 與 PE 情境試算面板
   ========================================================================== */
(function (root) {
  'use strict';
  const VT = (root.ValTerm = root.ValTerm || {});

  const METRIC_LABELS = {
    latestPe: '最新 PE (x)',
    pePct: 'PE 歷史分位 (%)',
    latestPbr: '最新 PBR (x)',
    pbrPct: 'PBR 歷史分位 (%)',
    latestYield: '現金殖利率 (%)',
    ttmEps: '推算 TTM EPS',
  };

  function getChartPalette(theme) {
    const light = theme === 'light';
    return {
      isLight: light,
      grid: light ? 'rgba(148, 163, 184, 0.28)' : 'rgba(51, 65, 85, 0.45)',
      tick: light ? '#475569' : '#94a3b8',
      tickLabel: light ? '#1e293b' : '#e2e8f0',
      legend: light ? '#334155' : '#cbd5e1',
      tooltipBg: light ? 'rgba(255, 255, 255, 0.97)' : 'rgba(15, 23, 42, 0.97)',
      tooltipBorder: light ? '#cbd5e1' : '#334155',
      tooltipTitle: light ? '#0f172a' : '#f1f5f9',
      tooltipBody: light ? '#334155' : '#e2e8f0',
      priceLine: light ? '#0f172a' : '#f8fafc',
      pointBorder: light ? '#ffffff' : '#0b1120',
      rangeBarBg: light ? 'rgba(100, 116, 139, 0.22)' : 'rgba(148, 163, 184, 0.22)',
      rangeBarBorder: light ? 'rgba(71, 85, 105, 0.45)' : 'rgba(148, 163, 184, 0.45)',
      medianDiamond: light ? '#0284c7' : '#22d3ee',
      selectedDot: light ? '#0f172a' : '#ffffff',
      peLine: light ? '#0284c7' : '#06b6d4',
      peFill: light ? 'rgba(2, 132, 199, 0.12)' : 'rgba(6, 182, 212, 0.13)',
      pbrLine: light ? '#d97706' : '#f59e0b',
      pbrFill: light ? 'rgba(217, 119, 6, 0.11)' : 'rgba(245, 158, 11, 0.11)',
      yieldLine: light ? '#059669' : '#10b981',
    };
  }

  function renderChartOne(rows, state, onSelectStock) {
    const canvas = document.getElementById('chartOneCanvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (state.charts.c1) state.charts.c1.destroy();
    const pal = getChartPalette(state.theme);

    if (state.c1Tab === 'range') {
      const valid = rows.filter(r => r.hasData && r.latestPe !== null && r.lowPe !== null && r.highPe !== null);
      const h = Math.max(280, valid.length * 25 + 48);
      document.getElementById('c1-canvas-wrap').style.height = `${h}px`;

      const labels = valid.map(r => `${r.id} ${r.name}`);
      const isIQR = state.rangeBarMode === 'iqr';
      const bars = valid.map(r => (isIQR ? [r.p25Pe, r.p75Pe] : [r.lowPe, r.highPe]));
      const medPts = valid.map((r, i) => ({ x: r.medianPe ?? r.meanPe, y: labels[i] }));
      const latestPts = valid.map((r, i) => ({ x: r.latestPe, y: labels[i] }));
      const dotColors = valid.map(r => (r.pePct < 25 ? '#10b981' : r.pePct <= 75 ? '#f59e0b' : '#f43f5e'));

      state.charts.c1 = new Chart(ctx, {
        type: 'bar',
        data: {
          labels,
          datasets: [
            {
              type: 'bar',
              label: isIQR ? 'P25～P75 區間' : '歷史最低～最高區間',
              data: bars,
              backgroundColor: pal.rangeBarBg,
              borderColor: pal.rangeBarBorder,
              borderWidth: 1,
              borderRadius: 4,
              borderSkipped: false,
              barThickness: 8,
              order: 3,
            },
            {
              type: 'scatter',
              label: '中位數 PE',
              data: medPts,
              backgroundColor: pal.medianDiamond,
              borderColor: pal.pointBorder,
              borderWidth: 1.5,
              pointStyle: 'rectRot',
              pointRadius: 5,
              order: 2,
            },
            {
              type: 'scatter',
              label: '最新 PE',
              data: latestPts,
              backgroundColor: dotColors,
              borderColor: pal.pointBorder,
              borderWidth: 1.5,
              pointRadius: 5.5,
              pointHoverRadius: 7.5,
              order: 1,
            },
          ],
        },
        options: {
          indexAxis: 'y',
          responsive: true,
          maintainAspectRatio: false,
          onClick: (_, els) => {
            if (els.length && valid[els[0].index]) onSelectStock(valid[els[0].index]);
          },
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: pal.tooltipBg,
              borderColor: pal.tooltipBorder,
              titleColor: pal.tooltipTitle,
              bodyColor: pal.tooltipBody,
              borderWidth: 1,
              callbacks: {
                title: items => items[0]?.label || '',
                label: c => {
                  const r = valid[c.dataIndex];
                  if (!r) return '';
                  if (c.datasetIndex === 0) {
                    return isIQR
                      ? `P25～P75: ${VT.fmtNum(r.p25Pe)}x ～ ${VT.fmtNum(r.p75Pe)}x`
                      : `低～高: ${VT.fmtNum(r.lowPe)}x ～ ${VT.fmtNum(r.highPe)}x`;
                  }
                  if (c.datasetIndex === 1) return `中位數 PE: ${VT.fmtNum(r.medianPe)}x`;
                  return `最新 PE: ${VT.fmtNum(r.latestPe)}x (分位 ${VT.fmtNum(r.pePct, 1)}%)`;
                },
              },
            },
          },
          scales: {
            x: {
              grid: { color: pal.grid },
              ticks: { color: pal.tick, font: { family: 'JetBrains Mono', size: 10 }, callback: v => `${v}x` },
            },
            y: {
              grid: { display: false },
              ticks: { color: pal.tickLabel, font: { size: 11 } },
            },
          },
        },
      });
    } else {
      document.getElementById('c1-canvas-wrap').style.height = '410px';
      const xKey = state.scatterX;
      const yKey = state.scatterY;
      const valid = rows.filter(r => r.hasData && r[xKey] !== null && r[yKey] !== null && !Number.isNaN(r[xKey]) && !Number.isNaN(r[yKey]));
      const points = valid.map(r => ({ x: r[xKey], y: r[yKey], stock: r }));
      const colors = valid.map(r => (r.id === state.selectedStockId ? pal.selectedDot : r.pePct < 25 ? '#10b981' : r.pePct <= 75 ? '#f59e0b' : '#f43f5e'));
      const radii = valid.map(r => (r.id === state.selectedStockId ? 8 : 6));

      state.charts.c1 = new Chart(ctx, {
        type: 'scatter',
        data: {
          datasets: [{
            label: '個股分布',
            data: points,
            backgroundColor: colors,
            borderColor: pal.pointBorder,
            borderWidth: 1.5,
            pointRadius: radii,
            pointHoverRadius: 9,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          onClick: (_, els) => {
            if (els.length && points[els[0].index]?.stock) onSelectStock(points[els[0].index].stock);
          },
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: pal.tooltipBg,
              borderColor: pal.tooltipBorder,
              titleColor: pal.tooltipTitle,
              bodyColor: pal.tooltipBody,
              borderWidth: 1,
              callbacks: {
                title: items => {
                  const st = items[0]?.raw?.stock;
                  return st ? `${st.id} ${st.name} (${st.sub})` : '';
                },
                label: c => {
                  const st = c.raw.stock;
                  return [
                    `${METRIC_LABELS[xKey]}: ${VT.fmtNum(st[xKey])}`,
                    `${METRIC_LABELS[yKey]}: ${VT.fmtNum(st[yKey])}`,
                    `最新 PE: ${VT.fmtNum(st.latestPe)}x | PBR: ${VT.fmtNum(st.latestPbr)}x | 殖利率: ${VT.fmtNum(st.latestYield)}%`,
                  ];
                },
              },
            },
          },
          scales: {
            x: {
              title: { display: true, text: METRIC_LABELS[xKey], color: pal.tick, font: { size: 11 } },
              grid: { color: pal.grid },
              ticks: { color: pal.tick, font: { family: 'JetBrains Mono', size: 10 } },
            },
            y: {
              title: { display: true, text: METRIC_LABELS[yKey], color: pal.tick, font: { size: 11 } },
              grid: { color: pal.grid },
              ticks: { color: pal.tick, font: { family: 'JetBrains Mono', size: 10 } },
            },
          },
        },
      });
    }
  }

  function updateNavPresetButtons(state) {
    document.querySelectorAll('.nav-preset-btn').forEach(btn => {
      const active = btn.dataset.preset === state.navActivePreset;
      btn.className = active
        ? 'nav-preset-btn px-2 py-0.5 rounded text-[11px] num tab-active'
        : 'nav-preset-btn px-2 py-0.5 rounded text-[11px] num surface-btn';
    });
  }

  function updateNavigatorOverlay(series, state) {
    if (!series || series.length < 2) return;
    const maxIdx = series.length - 1;
    const leftPct = (state.navStartIdx / maxIdx) * 100;
    const rightPct = (state.navEndIdx / maxIdx) * 100;
    const widthPct = Math.max(0.5, rightPct - leftPct);

    document.getElementById('nav-mask-left').style.width = `${leftPct}%`;
    document.getElementById('nav-mask-right').style.width = `${Math.max(0, 100 - rightPct)}%`;
    const winEl = document.getElementById('nav-window');
    winEl.style.left = `${leftPct}%`;
    winEl.style.width = `${widthPct}%`;

    const startDate = series[state.navStartIdx]?.date || '—';
    const endDate = series[state.navEndIdx]?.date || '—';
    const count = state.navEndIdx - state.navStartIdx + 1;
    document.getElementById('nav-range-label').textContent = `${startDate} ~ ${endDate} (${count.toLocaleString()}日)`;
    updateNavPresetButtons(state);
  }

  function renderNavSparkline(stockRow, state) {
    const canvas = document.getElementById('nav-sparkline');
    const track = document.getElementById('nav-track');
    if (!canvas || !track || !stockRow?.series?.length) return;
    const pal = getChartPalette(state.theme);

    const dpr = root.devicePixelRatio || 1;
    const w = Math.max(100, track.clientWidth);
    const h = Math.max(32, track.clientHeight);
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }

    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const sampled = VT.downsampleSeries(stockRow.series, Math.min(300, Math.floor(w)));
    let strokeColor = pal.peLine;
    let fillColor = pal.peFill;

    const values = sampled.map(p => {
      if (state.c2Tab === 'peband') {
        strokeColor = pal.tick;
        fillColor = pal.rangeBarBg;
        return p.close > 0 ? p.close : null;
      }
      if (state.c2Tab === 'pbryield') {
        strokeColor = pal.pbrLine;
        fillColor = pal.pbrFill;
        return p.pbr > 0 ? p.pbr : null;
      }
      if (state.c2Tab === 'eps') {
        strokeColor = pal.yieldLine;
        fillColor = 'rgba(16, 185, 129, 0.14)';
        return p.ttmEps !== null && !Number.isNaN(p.ttmEps) ? p.ttmEps : null;
      }
      return (p.per > 0 && (state.noCap || p.per <= state.capValue)) ? p.per : null;
    });

    const validVals = values.filter(v => v !== null);
    if (validVals.length < 2) return;

    const minV = Math.min(...validVals);
    const maxV = Math.max(...validVals);
    const span = maxV - minV || 1;
    const padY = 4;
    const usableH = h - padY * 2;

    ctx.beginPath();
    let started = false;
    let firstX = 0;
    let lastX = 0;
    for (let i = 0; i < values.length; i++) {
      const v = values[i];
      if (v === null) continue;
      const x = (i / Math.max(1, values.length - 1)) * w;
      const y = padY + (1 - (v - minV) / span) * usableH;
      if (!started) { ctx.moveTo(x, y); firstX = x; started = true; }
      else ctx.lineTo(x, y);
      lastX = x;
    }
    ctx.strokeStyle = strokeColor;
    ctx.lineWidth = 1.25;
    ctx.stroke();

    ctx.lineTo(lastX, h);
    ctx.lineTo(firstX, h);
    ctx.closePath();
    ctx.fillStyle = fillColor;
    ctx.fill();
  }

  function getScenarioInputState(stockRow, state) {
    if (!state.scenarioInputs) state.scenarioInputs = {};
    const existing = state.scenarioInputs[stockRow.id];
    if (existing) return existing;

    const baseEps = Number(stockRow.ttmEps) > 0 ? Number(stockRow.ttmEps) : 10;
    const med = Number(stockRow.medianPe ?? stockRow.meanPe ?? stockRow.latestPe) || 15;
    const bear = Number(stockRow.p25Pe ?? stockRow.lowPe ?? med * 0.78) || Math.max(1, med * 0.75);
    const bull = Number(stockRow.p75Pe ?? stockRow.highPe ?? med * 1.25) || med * 1.25;

    const created = {
      epsGrowthPct: 0,
      forwardEps: Number(baseEps.toFixed(2)),
      bearPe: Number(bear.toFixed(1)),
      basePe: Number(med.toFixed(1)),
      bullPe: Number(bull.toFixed(1)),
    };
    state.scenarioInputs[stockRow.id] = created;
    return created;
  }

  function renderScenarioPanel(stockRow, state) {
    const panel = document.getElementById('pe-scenario-panel');
    if (!panel) return;
    const unit = VT.getCurrencyUnit(stockRow.id);
    const priceDec = VT.isUSStock(stockRow.id) ? 2 : 1;
    const cfg = getScenarioInputState(stockRow, state);
    const baseEps = Number(stockRow.ttmEps) > 0 ? Number(stockRow.ttmEps) : null;

    const result = VT.computePeScenarios({
      latestClose: stockRow.latestClose,
      forwardEps: cfg.forwardEps,
      bearPe: cfg.bearPe,
      basePe: cfg.basePe,
      bullPe: cfg.bullPe,
    });

    const cardTone = key => {
      if (key === 'bear') return { cls: 'badge-danger', txt: 'text-rose-500' };
      if (key === 'bull') return { cls: 'badge-positive', txt: 'text-emerald-500' };
      return { cls: 'badge-accent', txt: 'text-accent' };
    };

    const rulerStatusText = result.positionStatus === 'below'
      ? '現價低於悲觀目標區（安全邊際極高）'
      : result.positionStatus === 'above'
        ? '現價高於樂觀目標區（估值偏貴）'
        : '現價位於悲觀～樂觀區間內';

    const matrixCellCls = upside => {
      if (upside === null) return 'hm-empty';
      if (upside >= 20) return 'hm-low-2';
      if (upside >= 5) return 'hm-low-1';
      if (upside <= -20) return 'hm-high-2';
      if (upside <= -5) return 'hm-high-1';
      return 'hm-mid';
    };

    panel.innerHTML = `
      <div class="surface-panel rounded-xl p-3 space-y-2.5">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="text-xs font-semibold text-main">預估 EPS 與 PE 倍數情境參數</div>
          <div class="flex items-center gap-1.5 text-[11px]">
            <button type="button" data-sc-preset="iqr" class="surface-btn px-2 py-0.5 rounded">P25/中位/P75</button>
            <button type="button" data-sc-preset="wide" class="surface-btn px-2 py-0.5 rounded">P10/中位/P90</button>
            <button type="button" data-sc-preset="reset" class="surface-btn px-2 py-0.5 rounded">重設</button>
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div class="space-y-1">
            <div class="flex items-center justify-between text-[11px]">
              <span class="text-muted">EPS 成長率假設</span>
              <span id="sc-growth-label" class="font-bold text-accent num">${VT.fmtSignedPct(cfg.epsGrowthPct, 0)}</span>
            </div>
            <input id="sc-growth-slider" type="range" min="-50" max="100" step="1" value="${cfg.epsGrowthPct}" class="w-full h-1.5 rounded-lg cursor-pointer">
            <div class="flex items-center justify-between text-[10px] text-faint num">
              <span>基準 TTM: ${baseEps ? `${VT.fmtNum(baseEps, 2)} ${unit}` : '無'}</span>
              <span>−50% ～ +100%</span>
            </div>
          </div>

          <div>
            <label class="block text-[11px] text-muted mb-1">預估 EPS (${unit} / 股)</label>
            <input id="sc-forward-eps" type="number" step="0.1" min="0.01" value="${cfg.forwardEps}" class="surface-input w-full rounded-lg px-2.5 py-1.5 text-xs font-semibold num">
          </div>
        </div>

        <div class="grid grid-cols-3 gap-2 text-xs">
          <div>
            <label class="block text-[10px] text-rose-500 font-semibold mb-1">悲觀 PE (x)</label>
            <input id="sc-bear-pe" type="number" step="0.5" min="1" value="${cfg.bearPe}" class="surface-input w-full rounded-lg px-2 py-1 text-xs num">
          </div>
          <div>
            <label class="block text-[10px] text-accent font-semibold mb-1">合理 PE (x)</label>
            <input id="sc-base-pe" type="number" step="0.5" min="1" value="${cfg.basePe}" class="surface-input w-full rounded-lg px-2 py-1 text-xs num">
          </div>
          <div>
            <label class="block text-[10px] text-emerald-500 font-semibold mb-1">樂觀 PE (x)</label>
            <input id="sc-bull-pe" type="number" step="0.5" min="1" value="${cfg.bullPe}" class="surface-input w-full rounded-lg px-2 py-1 text-xs num">
          </div>
        </div>
      </div>

      <!-- 三情境目標價卡片 -->
      <div class="grid grid-cols-3 gap-2.5">
        ${[result.bear, result.base, result.bull].map(c => {
          const t = cardTone(c.key);
          const upCls = c.upsidePct === null ? 'text-faint' : (c.upsidePct >= 0 ? 'text-emerald-500' : 'text-rose-500');
          return `
            <div class="surface-panel rounded-xl p-2.5 text-center space-y-1">
              <div class="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-semibold ${t.cls}">${c.label} ${VT.fmtNum(c.pe, 1)}x</div>
              <div class="text-base sm:text-lg font-bold text-main num">${c.targetPrice !== null ? VT.fmtNum(c.targetPrice, priceDec) : '—'}</div>
              <div class="text-[11px] font-semibold num ${upCls}">
                ${c.upsidePct !== null ? `潛在 ${VT.fmtSignedPct(c.upsidePct, 1)}` : '缺少基準價'}
              </div>
            </div>
          `;
        }).join('')}
      </div>

      <!-- 現價位置尺規 -->
      <div class="surface-panel rounded-xl p-3 space-y-1.5">
        <div class="flex items-center justify-between text-[11px]">
          <span class="text-muted">目前股價：<strong class="text-main num">${result.latestClose !== null ? `${VT.fmtNum(result.latestClose, priceDec)} ${unit}` : '—'}</strong></span>
          <span class="text-faint">${rulerStatusText}</span>
        </div>
        <div class="relative h-2.5 rounded-full bg-gradient-to-r from-emerald-500/40 via-amber-400/40 to-rose-500/40">
          <div class="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-cyan-400 border-2 border-white shadow" style="left: ${result.pricePositionPct}%;"></div>
        </div>
        <div class="flex items-center justify-between text-[10px] text-faint num">
          <span>悲觀 ${result.bear.targetPrice !== null ? VT.fmtNum(result.bear.targetPrice, priceDec) : '—'}</span>
          <span>合理 ${result.base.targetPrice !== null ? VT.fmtNum(result.base.targetPrice, priceDec) : '—'}</span>
          <span>樂觀 ${result.bull.targetPrice !== null ? VT.fmtNum(result.bull.targetPrice, priceDec) : '—'}</span>
        </div>
      </div>

      <!-- 3x5 EPS × PE 敏感度矩陣 -->
      <div class="surface-panel rounded-xl overflow-hidden">
        <div class="px-3 py-1.5 border-b border-theme text-[11px] font-semibold text-sub flex items-center justify-between">
          <span>EPS × PE 目標價敏感度矩陣 (${unit})</span>
          <span class="text-[10px] font-normal text-faint">括號為相對現價漲跌幅</span>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full text-right border-collapse text-[11px] num">
            <thead>
              <tr class="border-b border-theme text-muted">
                <th class="px-2 py-1.5 text-left font-sans">EPS 假設</th>
                ${result.peCols.map(pe => `<th class="px-2 py-1.5">${VT.fmtNum(pe, 1)}x</th>`).join('')}
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-500/15">
              ${result.sensitivityMatrix.map(row => `
                <tr>
                  <td class="px-2 py-1.5 text-left text-sub whitespace-nowrap">
                    <span class="font-sans font-medium">${row.label}</span>
                    <span class="text-faint ml-1">(${row.eps !== null ? VT.fmtNum(row.eps, 2) : '—'})</span>
                  </td>
                  ${row.cells.map(cell => `
                    <td class="px-2 py-1.5 ${matrixCellCls(cell.upsidePct)}">
                      <div>${cell.targetPrice !== null ? VT.fmtNum(cell.targetPrice, priceDec) : '—'}</div>
                      <div class="text-[9px] opacity-85">${cell.upsidePct !== null ? VT.fmtSignedPct(cell.upsidePct, 1) : ''}</div>
                    </td>
                  `).join('')}
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    const rerenderKeepFocus = (focusId) => {
      renderScenarioPanel(stockRow, state);
      if (focusId) {
        const el = document.getElementById(focusId);
        if (el) {
          el.focus();
          if (el.type === 'number' && el.setSelectionRange) {
            try { el.setSelectionRange(el.value.length, el.value.length); } catch {}
          }
        }
      }
    };

    const gSlider = panel.querySelector('#sc-growth-slider');
    const fEpsInp = panel.querySelector('#sc-forward-eps');
    const bearInp = panel.querySelector('#sc-bear-pe');
    const baseInp = panel.querySelector('#sc-base-pe');
    const bullInp = panel.querySelector('#sc-bull-pe');

    if (gSlider) {
      gSlider.addEventListener('input', () => {
        const g = Number(gSlider.value);
        cfg.epsGrowthPct = g;
        if (baseEps) cfg.forwardEps = Number((baseEps * (1 + g / 100)).toFixed(2));
        rerenderKeepFocus('sc-growth-slider');
      });
    }
    if (fEpsInp) {
      fEpsInp.addEventListener('change', () => {
        const v = Number(fEpsInp.value);
        if (v > 0) {
          cfg.forwardEps = v;
          if (baseEps) cfg.epsGrowthPct = Math.round(((v / baseEps) - 1) * 100);
          renderScenarioPanel(stockRow, state);
        }
      });
    }
    if (bearInp) bearInp.addEventListener('change', () => { cfg.bearPe = Math.max(1, Number(bearInp.value) || 1); renderScenarioPanel(stockRow, state); });
    if (baseInp) baseInp.addEventListener('change', () => { cfg.basePe = Math.max(1, Number(baseInp.value) || 1); renderScenarioPanel(stockRow, state); });
    if (bullInp) bullInp.addEventListener('change', () => { cfg.bullPe = Math.max(1, Number(bullInp.value) || 1); renderScenarioPanel(stockRow, state); });

    panel.querySelectorAll('[data-sc-preset]').forEach(btn => {
      btn.addEventListener('click', () => {
        const mode = btn.dataset.scPreset;
        if (mode === 'reset') {
          delete state.scenarioInputs[stockRow.id];
        } else if (mode === 'iqr') {
          const med = Number(stockRow.medianPe ?? stockRow.meanPe ?? stockRow.latestPe) || 15;
          cfg.bearPe = Number((stockRow.p25Pe ?? med * 0.78).toFixed(1));
          cfg.basePe = Number(med.toFixed(1));
          cfg.bullPe = Number((stockRow.p75Pe ?? med * 1.25).toFixed(1));
        } else if (mode === 'wide') {
          const med = Number(stockRow.medianPe ?? stockRow.meanPe ?? stockRow.latestPe) || 15;
          cfg.bearPe = Number((stockRow.p10Pe ?? stockRow.lowPe ?? med * 0.65).toFixed(1));
          cfg.basePe = Number(med.toFixed(1));
          cfg.bullPe = Number((stockRow.p90Pe ?? stockRow.highPe ?? med * 1.4).toFixed(1));
        }
        renderScenarioPanel(stockRow, state);
      });
    });
  }

  function renderChartTwo(stockRow, state, isDragging = false) {
    const titleEl = document.getElementById('detail-title');
    const marketBadge = document.getElementById('detail-market-badge');
    const subBadge = document.getElementById('detail-sub-badge');
    const srcBadge = document.getElementById('detail-src-badge');
    const subEl = document.getElementById('detail-subtitle');
    const noteLine = document.getElementById('detail-note-line');
    const noticeEl = document.getElementById('detail-notice');
    const noticeTxt = document.getElementById('detail-notice-text');
    const canvasWrap = document.getElementById('chart-two-canvas-wrap');
    const scenarioPanel = document.getElementById('pe-scenario-panel');
    const navWrap = document.getElementById('time-navigator-wrap');

    if (!stockRow) return;
    state.navCurrentStockRow = stockRow;
    const isUs = VT.isUSStock(stockRow.id);
    const unit = VT.getCurrencyUnit(stockRow.id);
    const priceDec = isUs ? 2 : 1;

    titleEl.textContent = `${stockRow.id} ${stockRow.name}`;
    marketBadge.textContent = isUs ? 'US' : 'TW';
    marketBadge.className = `text-[10px] px-1.5 py-0.5 rounded font-mono font-semibold ${isUs ? 'badge-warn' : 'badge-accent'}`;
    subBadge.textContent = stockRow.sub;
    srcBadge.textContent = stockRow.source === 'daily' ? '逐日即時' : stockRow.source === 'csv' ? 'CSV' : stockRow.source === 'snapshot' ? '快照' : '待抓';
    srcBadge.className = stockRow.source === 'daily'
      ? 'text-[10px] px-2 py-0.5 rounded badge-positive'
      : stockRow.source === 'none'
        ? 'text-[10px] px-2 py-0.5 rounded badge-neutral'
        : 'text-[10px] px-2 py-0.5 rounded badge-warn';

    if (stockRow.note) {
      noteLine.textContent = `備註：${stockRow.note}`;
      noteLine.classList.remove('hidden');
    } else {
      noteLine.classList.add('hidden');
    }

    const updateSummaryStrip = statsObj => {
      document.getElementById('ds-close').textContent = statsObj.latestClose !== null ? VT.fmtNum(statsObj.latestClose, priceDec) : '—';
      document.getElementById('ds-eps').textContent = statsObj.ttmEps !== null ? `${VT.fmtNum(statsObj.ttmEps)} ${unit}` : '—';
      document.getElementById('ds-pe').textContent = statsObj.latestPe !== null ? `${VT.fmtNum(statsObj.latestPe)}x` : '—';
      document.getElementById('ds-pe-pct').textContent = statsObj.pePct !== null ? `${VT.fmtNum(statsObj.pePct, 1)}%` : '—';
      document.getElementById('ds-pbr').textContent = statsObj.latestPbr !== null ? `${VT.fmtNum(statsObj.latestPbr)}x` : '—';
      document.getElementById('ds-yield').textContent = statsObj.latestYield !== null ? `${VT.fmtNum(statsObj.latestYield)}%` : '—';
    };

    if (state.charts.c2) {
      state.charts.c2.destroy();
      state.charts.c2 = null;
    }

    // 第 5 分頁：PE 情境試算面板
    if (state.c2Tab === 'scenario') {
      canvasWrap.classList.add('hidden');
      navWrap.classList.add('hidden');
      noticeEl.classList.add('hidden');
      scenarioPanel.classList.remove('hidden');
      subEl.textContent = `情境試算基準：${stockRow.source === 'daily' ? stockRow.endDate : '基準快照'}・可調整預估 EPS 與三情境 PE 倍數`;
      updateSummaryStrip(stockRow);
      renderScenarioPanel(stockRow, state);
      return;
    }

    canvasWrap.classList.remove('hidden');
    scenarioPanel.classList.add('hidden');

    const pal = getChartPalette(state.theme);
    const ctx = document.getElementById('chartTwoCanvas').getContext('2d');
    const hasSeries = stockRow.series && stockRow.series.length > 0;
    const hasPrice = hasSeries && stockRow.series.some(p => p.close > 0);

    if (!hasSeries) {
      navWrap.classList.add('hidden');
      updateSummaryStrip(stockRow);
      noticeEl.classList.remove('hidden');
      noticeTxt.textContent = isUs
        ? '目前為美股快照模式；啟動 Python 引擎並點擊「立即抓取」，即可載入 Yahoo + SEC 逐日走勢與河流圖。'
        : '目前為快照模式；點擊「立即抓取」抓取 FinMind 逐日資料，即可解鎖本益比河流圖與時間區間滑桿。';
      subEl.textContent = `快照區間：${stockRow.startDate} ～ ${stockRow.endDate}`;

      const dataArr = stockRow.hasData
        ? [stockRow.lowPe, stockRow.p25Pe, stockRow.medianPe, stockRow.p75Pe, stockRow.highPe, stockRow.latestPe]
        : [0, 0, 0, 0, 0, 0];

      state.charts.c2 = new Chart(ctx, {
        type: 'bar',
        data: {
          labels: ['歷史低緣', 'P25', '中位數 PE', 'P75', '歷史高緣', '最新 PE'],
          datasets: [{
            data: dataArr,
            backgroundColor: ['rgba(16,185,129,0.45)', 'rgba(6,182,212,0.45)', 'rgba(99,102,241,0.55)', 'rgba(245,158,11,0.45)', 'rgba(244,63,94,0.45)', pal.peLine],
            borderColor: ['#10b981', '#06b6d4', '#818cf8', '#f59e0b', '#f43f5e', pal.peLine],
            borderWidth: 1.5,
            borderRadius: 6,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: pal.tooltipBg,
              borderColor: pal.tooltipBorder,
              titleColor: pal.tooltipTitle,
              bodyColor: pal.tooltipBody,
              borderWidth: 1,
            },
          },
          scales: {
            x: { grid: { display: false }, ticks: { color: pal.tickLabel, font: { size: 11 } } },
            y: { grid: { color: pal.grid }, ticks: { color: pal.tick, font: { family: 'JetBrains Mono', size: 10 }, callback: v => `${v}x` } },
          },
        },
      });
      return;
    }

    navWrap.classList.remove('hidden');
    const fullSeries = stockRow.series;
    const maxIdx = fullSeries.length - 1;
    if (state.navStockId !== stockRow.id || state.navSeriesLen !== fullSeries.length) {
      state.navStockId = stockRow.id;
      state.navSeriesLen = fullSeries.length;
      const preset = (state.navActivePreset && state.navActivePreset !== 'custom') ? state.navActivePreset : '1';
      const range = computePresetRange(fullSeries, preset);
      state.navStartIdx = range.startIdx;
      state.navEndIdx = range.endIdx;
      state.navActivePreset = preset;
    } else {
      state.navStartIdx = Math.max(0, Math.min(state.navStartIdx, maxIdx));
      state.navEndIdx = Math.max(state.navStartIdx, Math.min(state.navEndIdx, maxIdx));
    }

    updateNavigatorOverlay(fullSeries, state);
    if (!isDragging) renderNavSparkline(stockRow, state);

    const visibleSeries = fullSeries.slice(state.navStartIdx, state.navEndIdx + 1);
    const stats = VT.computeRangeStats(visibleSeries, stockRow, state);
    updateSummaryStrip(stats);

    const sampled = VT.downsampleSeries(visibleSeries, 340);
    const labels = sampled.map(p => p.date);
    const visStartDate = visibleSeries[0].date;
    const visEndDate = visibleSeries[visibleSeries.length - 1].date;
    subEl.textContent = `顯示區間：${visStartDate} ～ ${visEndDate}（${visibleSeries.length.toLocaleString()} / ${fullSeries.length.toLocaleString()} 交易日）`;

    const commonX = {
      grid: { color: pal.grid },
      ticks: {
        color: pal.tick,
        maxTicksLimit: 8,
        font: { family: 'JetBrains Mono', size: 10 },
        callback: function (v) { const l = this.getLabelForValue(v); return l ? l.slice(0, 7) : ''; },
      },
    };
    const commonTooltip = {
      backgroundColor: pal.tooltipBg,
      borderColor: pal.tooltipBorder,
      titleColor: pal.tooltipTitle,
      bodyColor: pal.tooltipBody,
      borderWidth: 1,
    };
    const commonLegend = {
      position: 'top',
      labels: { color: pal.legend, boxWidth: 10, font: { size: 10, family: 'JetBrains Mono' } },
    };

    if (state.c2Tab === 'peband') {
      if (!hasPrice) {
        noticeEl.classList.remove('hidden');
        noticeTxt.textContent = '尚未抓取每日收盤價（TaiwanStockPrice），請至設定抽屜勾選後重新抓取以繪製河流圖。';
      } else {
        noticeEl.classList.add('hidden');
      }
      const mults = [
        { label: `P90 (${VT.fmtNum(stats.p90Pe, 1)}x)`, val: stats.p90Pe, color: 'rgba(244, 63, 94, 0.78)', fillBg: 'rgba(244, 63, 94, 0.09)' },
        { label: `P75 (${VT.fmtNum(stats.p75Pe, 1)}x)`, val: stats.p75Pe, color: 'rgba(245, 158, 11, 0.8)', fillBg: 'rgba(245, 158, 11, 0.09)' },
        { label: `中位數 (${VT.fmtNum(stats.medianPe, 1)}x)`, val: stats.medianPe, color: 'rgba(99, 102, 241, 0.9)', fillBg: 'rgba(99, 102, 241, 0.08)' },
        { label: `P25 (${VT.fmtNum(stats.p25Pe, 1)}x)`, val: stats.p25Pe, color: 'rgba(6, 182, 212, 0.85)', fillBg: 'rgba(6, 182, 212, 0.09)' },
        { label: `P10 (${VT.fmtNum(stats.p10Pe, 1)}x)`, val: stats.p10Pe, color: 'rgba(16, 185, 129, 0.88)', fillBg: false },
      ];
      const datasets = [
        {
          label: `收盤價 (${unit})`,
          data: sampled.map(p => p.close),
          borderColor: pal.priceLine,
          borderWidth: 2,
          pointRadius: 0,
          pointHoverRadius: 4,
          spanGaps: true,
          order: 0,
        },
        ...mults.map((m, idx) => ({
          label: m.label,
          data: sampled.map(p => (p.ttmEps !== null && m.val !== null ? Number((p.ttmEps * m.val).toFixed(2)) : null)),
          borderColor: m.color,
          backgroundColor: m.fillBg || 'transparent',
          borderWidth: 1.2,
          borderDash: idx === 2 ? [] : [4, 3],
          fill: idx < 4 ? '+1' : false,
          pointRadius: 0,
          spanGaps: true,
          order: idx + 1,
        })),
      ];
      state.charts.c2 = new Chart(ctx, {
        type: 'line',
        data: { labels, datasets },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          interaction: { mode: 'index', intersect: false },
          plugins: {
            legend: commonLegend,
            tooltip: { ...commonTooltip, callbacks: { label: c => `${c.dataset.label}: ${VT.fmtNum(c.parsed.y, 2)} ${unit}` } },
          },
          scales: {
            x: commonX,
            y: { grid: { color: pal.grid }, ticks: { color: pal.tick, font: { family: 'JetBrains Mono', size: 10 } } },
          },
        },
      });
      return;
    }

    noticeEl.classList.add('hidden');

    if (state.c2Tab === 'pehist') {
      const makeRef = v => labels.map(() => v);
      const datasets = [
        { label: '逐日 PE (左軸)', data: sampled.map(p => (p.per > 0 && (state.noCap || p.per <= state.capValue) ? p.per : null)), borderColor: pal.peLine, backgroundColor: pal.peFill, borderWidth: 1.8, fill: true, pointRadius: 0, spanGaps: true, yAxisID: 'yPe', order: 2 },
        { label: `P75 (${VT.fmtNum(stats.p75Pe)}x)`, data: makeRef(stats.p75Pe), borderColor: 'rgba(244,63,94,0.8)', borderWidth: 1.2, borderDash: [5, 4], pointRadius: 0, yAxisID: 'yPe', order: 3 },
        { label: `Mean (${VT.fmtNum(stats.meanPe)}x)`, data: makeRef(stats.meanPe), borderColor: 'rgba(245,158,11,0.9)', borderWidth: 1.3, borderDash: [3, 3], pointRadius: 0, yAxisID: 'yPe', order: 4 },
        { label: `Median (${VT.fmtNum(stats.medianPe)}x)`, data: makeRef(stats.medianPe), borderColor: 'rgba(99,102,241,0.95)', borderWidth: 1.5, pointRadius: 0, yAxisID: 'yPe', order: 5 },
        { label: `P25 (${VT.fmtNum(stats.p25Pe)}x)`, data: makeRef(stats.p25Pe), borderColor: 'rgba(16,185,129,0.85)', borderWidth: 1.2, borderDash: [5, 4], pointRadius: 0, yAxisID: 'yPe', order: 6 },
      ];
      if (hasPrice) {
        datasets.unshift({
          label: `收盤價 (${unit}, 右軸)`,
          data: sampled.map(p => (p.close > 0 ? p.close : null)),
          borderColor: pal.priceLine,
          borderWidth: 1.7,
          pointRadius: 0,
          spanGaps: true,
          yAxisID: 'yPrice',
          order: 1,
        });
      }
      const scales = {
        x: commonX,
        yPe: { type: 'linear', position: 'left', grid: { color: pal.grid }, ticks: { color: pal.peLine, font: { family: 'JetBrains Mono', size: 10 }, callback: v => `${v}x` } },
      };
      if (hasPrice) {
        scales.yPrice = { type: 'linear', position: 'right', grid: { drawOnChartArea: false }, ticks: { color: pal.tickLabel, font: { family: 'JetBrains Mono', size: 10 } } };
      }
      state.charts.c2 = new Chart(ctx, {
        type: 'line',
        data: { labels, datasets },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          interaction: { mode: 'index', intersect: false },
          plugins: {
            legend: commonLegend,
            tooltip: {
              ...commonTooltip,
              callbacks: {
                label: c => c.dataset.yAxisID === 'yPrice'
                  ? `${c.dataset.label}: ${VT.fmtNum(c.parsed.y, priceDec)} ${unit}`
                  : `${c.dataset.label}: ${VT.fmtNum(c.parsed.y)}x`,
              },
            },
          },
          scales,
        },
      });
      return;
    }

    if (state.c2Tab === 'pbryield') {
      state.charts.c2 = new Chart(ctx, {
        type: 'line',
        data: {
          labels,
          datasets: [
            { label: 'PBR (左軸)', data: sampled.map(p => (p.pbr > 0 ? p.pbr : null)), borderColor: pal.pbrLine, backgroundColor: pal.pbrFill, borderWidth: 1.8, fill: true, pointRadius: 0, spanGaps: true, yAxisID: 'yPbr' },
            { label: '現金殖利率 % (右軸)', data: sampled.map(p => (p.yield !== null ? p.yield : null)), borderColor: pal.yieldLine, borderWidth: 1.6, pointRadius: 0, spanGaps: true, yAxisID: 'yYield' },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          interaction: { mode: 'index', intersect: false },
          plugins: { legend: commonLegend, tooltip: commonTooltip },
          scales: {
            x: commonX,
            yPbr: { type: 'linear', position: 'left', grid: { color: pal.grid }, ticks: { color: pal.pbrLine, font: { family: 'JetBrains Mono', size: 10 }, callback: v => `${v}x` } },
            yYield: { type: 'linear', position: 'right', grid: { drawOnChartArea: false }, ticks: { color: pal.yieldLine, font: { family: 'JetBrains Mono', size: 10 }, callback: v => `${v}%` } },
          },
        },
      });
      return;
    }

    // TTM EPS 與單季財報
    const qEps = (stockRow.quarterlyEps || []).filter(q => q.date >= visStartDate && q.date <= visEndDate);
    if (!hasPrice && !qEps.length) {
      noticeEl.classList.remove('hidden');
      noticeTxt.textContent = '尚無 TTM EPS 或單季財報 EPS，請至設定抽屜勾選 TaiwanStockPrice 或 FinancialStatements 後抓取。';
    }
    const dateSet = new Set(labels);
    qEps.forEach(q => dateSet.add(q.date));
    const mergedDates = Array.from(dateSet).sort((a, b) => a.localeCompare(b));
    const ttmMap = new Map(sampled.map(p => [p.date, p.ttmEps]));
    const closeMap = new Map(sampled.map(p => [p.date, p.close]));
    const qMap = new Map(qEps.map(q => [q.date, q.eps]));

    const datasets = [{
      type: 'line',
      label: `TTM EPS (${unit}, 左軸)`,
      data: mergedDates.map(d => (ttmMap.has(d) ? ttmMap.get(d) : null)),
      borderColor: pal.peLine,
      backgroundColor: pal.peFill,
      borderWidth: 2,
      fill: true,
      pointRadius: 0,
      spanGaps: true,
      yAxisID: 'yEps',
      order: 2,
    }];
    if (hasPrice) {
      datasets.unshift({
        type: 'line',
        label: `收盤價 (${unit}, 右軸)`,
        data: mergedDates.map(d => (closeMap.has(d) && closeMap.get(d) > 0 ? closeMap.get(d) : null)),
        borderColor: pal.priceLine,
        borderWidth: 1.7,
        pointRadius: 0,
        spanGaps: true,
        yAxisID: 'yPrice',
        order: 1,
      });
    }
    if (qEps.length > 0) {
      const qData = mergedDates.map(d => (qMap.has(d) ? qMap.get(d) : null));
      datasets.push({
        type: 'bar',
        label: `單季實際 EPS (${unit}, 左軸)`,
        data: qData,
        backgroundColor: qData.map(v => (v !== null && v < 0 ? 'rgba(244, 63, 94, 0.85)' : 'rgba(16, 185, 129, 0.78)')),
        barThickness: 6,
        yAxisID: 'yEps',
        order: 3,
      });
    }
    const epsScales = {
      x: commonX,
      yEps: { type: 'linear', position: 'left', grid: { color: c => (c.tick.value === 0 ? 'rgba(244,63,94,0.55)' : pal.grid) }, ticks: { color: pal.peLine, font: { family: 'JetBrains Mono', size: 10 } } },
    };
    if (hasPrice) {
      epsScales.yPrice = { type: 'linear', position: 'right', grid: { drawOnChartArea: false }, ticks: { color: pal.tickLabel, font: { family: 'JetBrains Mono', size: 10 } } };
    }
    state.charts.c2 = new Chart(ctx, {
      data: { labels: mergedDates, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: commonLegend,
          tooltip: {
            ...commonTooltip,
            callbacks: {
              label: c => `${c.dataset.label}: ${VT.fmtNum(c.parsed.y, c.dataset.yAxisID === 'yPrice' ? priceDec : 2)} ${unit}`,
            },
          },
        },
        scales: epsScales,
      },
    });
  }

  function computePresetRange(series, preset) {
    const maxIdx = series.length - 1;
    if (preset === 'all') {
      return { startIdx: 0, endIdx: maxIdx };
    }
    const years = Number(preset) || 1;
    const endDate = new Date(series[maxIdx].date);
    const target = new Date(endDate);
    target.setFullYear(target.getFullYear() - years);
    const targetStr = target.toISOString().slice(0, 10);
    let idx = series.findIndex(p => p.date >= targetStr);
    if (idx === -1) idx = 0;
    return {
      startIdx: Math.min(idx, Math.max(0, maxIdx - 5)),
      endIdx: maxIdx,
    };
  }

  function applyNavPreset(preset, state) {
    const stockRow = state.navCurrentStockRow;
    if (!stockRow?.series?.length) return;
    const range = computePresetRange(stockRow.series, preset);
    state.navStartIdx = range.startIdx;
    state.navEndIdx = range.endIdx;
    state.navActivePreset = preset;
    renderChartTwo(stockRow, state, false);
  }

  function initTimeNavigatorEvents(state) {
    const track = document.getElementById('nav-track');
    const winEl = document.getElementById('nav-window');
    const handleL = document.getElementById('nav-handle-left');
    const handleR = document.getElementById('nav-handle-right');
    const recalcChk = document.getElementById('nav-recalc-stats');

    const startDrag = (mode, e) => {
      const row = state.navCurrentStockRow;
      if (!row?.series || row.series.length < 2) return;
      e.preventDefault();
      e.stopPropagation();
      const rect = track.getBoundingClientRect();
      state.navDragging = {
        mode,
        startX: e.clientX,
        origStart: state.navStartIdx,
        origEnd: state.navEndIdx,
        trackWidth: Math.max(1, rect.width),
        maxIdx: row.series.length - 1,
      };
    };

    handleL.addEventListener('pointerdown', e => startDrag('left', e));
    handleR.addEventListener('pointerdown', e => startDrag('right', e));
    winEl.addEventListener('pointerdown', e => {
      if (e.target.closest('#nav-handle-left') || e.target.closest('#nav-handle-right')) return;
      startDrag('pan', e);
    });
    track.addEventListener('pointerdown', e => {
      if (e.target.closest('#nav-window')) return;
      const row = state.navCurrentStockRow;
      if (!row?.series || row.series.length < 2) return;
      const rect = track.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
      const maxIdx = row.series.length - 1;
      const span = state.navEndIdx - state.navStartIdx;
      let nextStart = Math.round(ratio * maxIdx - span / 2);
      nextStart = Math.max(0, Math.min(maxIdx - span, nextStart));
      state.navStartIdx = nextStart;
      state.navEndIdx = nextStart + span;
      state.navActivePreset = 'custom';
      renderChartTwo(row, state, true);
    });
    track.addEventListener('dblclick', () => applyNavPreset('all', state));

    root.addEventListener('pointermove', e => {
      const drag = state.navDragging;
      if (!drag) return;
      const row = state.navCurrentStockRow;
      if (!row?.series?.length) return;
      const deltaIdx = Math.round(((e.clientX - drag.startX) / drag.trackWidth) * drag.maxIdx);
      const minGap = Math.min(10, Math.max(1, Math.floor(drag.maxIdx * 0.01)));
      let nextStart = drag.origStart;
      let nextEnd = drag.origEnd;
      if (drag.mode === 'left') nextStart = Math.max(0, Math.min(drag.origEnd - minGap, drag.origStart + deltaIdx));
      else if (drag.mode === 'right') nextEnd = Math.min(drag.maxIdx, Math.max(drag.origStart + minGap, drag.origEnd + deltaIdx));
      else if (drag.mode === 'pan') {
        const span = drag.origEnd - drag.origStart;
        nextStart = Math.max(0, Math.min(drag.maxIdx - span, drag.origStart + deltaIdx));
        nextEnd = nextStart + span;
      }
      if (nextStart === state.navStartIdx && nextEnd === state.navEndIdx) return;
      state.navStartIdx = nextStart;
      state.navEndIdx = nextEnd;
      state.navActivePreset = (nextStart === 0 && nextEnd === drag.maxIdx) ? 'all' : 'custom';
      if (!state.navRafId) {
        state.navRafId = requestAnimationFrame(() => {
          state.navRafId = null;
          renderChartTwo(row, state, true);
        });
      }
    });

    const stopDrag = () => { state.navDragging = null; };
    root.addEventListener('pointerup', stopDrag);
    root.addEventListener('pointercancel', stopDrag);

    document.querySelectorAll('.nav-preset-btn').forEach(btn => {
      btn.addEventListener('click', () => applyNavPreset(btn.dataset.preset, state));
    });
    recalcChk.addEventListener('change', () => {
      state.navRecalcStats = recalcChk.checked;
      if (state.navCurrentStockRow) renderChartTwo(state.navCurrentStockRow, state, false);
    });
    root.addEventListener('resize', () => {
      if (state.navCurrentStockRow?.series?.length && state.c2Tab !== 'scenario') {
        renderNavSparkline(state.navCurrentStockRow, state);
      }
    });
  }

  VT.renderChartOne = renderChartOne;
  VT.renderChartTwo = renderChartTwo;
  VT.renderNavSparkline = renderNavSparkline;
  VT.initTimeNavigatorEvents = initTimeNavigatorEvents;
})(window);
