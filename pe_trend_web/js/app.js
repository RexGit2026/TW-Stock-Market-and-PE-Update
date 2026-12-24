/* ==========================================================================
   app.js — 主控制器：全域狀態、KPI、總表、熱力矩陣、主題切換與啟動流程
   ========================================================================== */
(function (root) {
  'use strict';
  const VT = (root.ValTerm = root.ValTerm || {});

  const state = {
    theme: 'light',
    settings: {},
    watchlists: VT.createDefaultWatchlists(),
    watchlistStorageSource: 'local',

    marketFilter: 'all', // 'all' | 'TW' | 'US'
    selectedSubs: new Set(),
    sidebarQuery: '',
    tableQuery: '',

    startYear: 2007,
    endYear: 2026,
    capValue: 150,
    noCap: false,

    c1Tab: 'range',
    rangeBarMode: 'full',
    scatterX: 'pePct',
    scatterY: 'latestYield',
    c2Tab: 'peband',
    matrixMetric: 'pe',
    sortCol: 'pePct',
    sortDir: 'asc',
    selectedStockId: '2330',

    navStockId: null,
    navSeriesLen: 0,
    navStartIdx: 0,
    navEndIdx: 0,
    navRecalcStats: true,
    navActivePreset: '1',
    navDragging: null,
    navRafId: null,
    navCurrentStockRow: null,
    scenarioInputs: {},

    rawSeries: {},
    quarterlyEps: {},
    csvOverrides: {},
    infoCache: {},
    cacheIndex: {},
    cachedDiskCount: 0,

    charts: { c1: null, c2: null },
    isFetching: false,
    abortController: null,

    pythonBridgeUrl: 'http://127.0.0.1:8765',
    pythonBridgeOnline: false,
    pythonBridgeVersion: '',
    pythonCapabilities: [],
  };

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    if (!container) return;
    const clsMap = {
      success: 'badge-positive',
      warn: 'badge-warn',
      error: 'badge-danger',
      info: 'badge-accent',
    };
    const el = document.createElement('div');
    el.className = `toast-item pointer-events-auto surface-modal px-3.5 py-2.5 rounded-xl text-xs font-medium ${clsMap[type] || clsMap.info}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => {
      el.classList.add('opacity-0', 'translate-x-4');
      setTimeout(() => el.remove(), 280);
    }, 3600);
  }

  function applyTheme(theme) {
    state.theme = theme === 'light' ? 'light' : 'dark';
    const html = document.documentElement;
    html.classList.toggle('dark', state.theme === 'dark');
    html.classList.toggle('light', state.theme === 'light');
    const icon = document.getElementById('theme-toggle-icon');
    if (icon) icon.textContent = state.theme === 'dark' ? '☀️' : '🌙';
    VT.saveTheme(state.theme);
  }

  function saveWatchlistsState() {
    VT.persistWatchlists(
      state.watchlists,
      state.pythonBridgeUrl,
      state.pythonBridgeOnline,
      state.pythonCapabilities,
      result => {
        state.watchlistStorageSource = result === 'file' ? 'file' : 'local';
        VT.updateBridgeStatusUI(state);
      }
    );
  }

  async function hydrateSelectedGroupsCache() {
    if (!state.pythonBridgeOnline || !state.pythonCapabilities.includes('disk_cache')) return 0;
    const ids = VT.getSelectedStocks(state).map(s => s.id);
    if (!ids.length) return 0;
    const loaded = await VT.hydrateStocksFromDiskCache(state, ids);
    if (loaded > 0) renderAll();
    return loaded;
  }

  async function switchActiveGroup(groupId) {
    await selectOnlyGroup(groupId);
  }

  async function selectOnlyGroup(groupId) {
    if (!state.watchlists.groups.some(g => g.id === groupId)) return;
    state.watchlists.activeGroupId = groupId;
    state.watchlists.selectedGroupIds = [groupId];
    saveWatchlistsState();
    renderSubIndustryChips(true);
    renderAll();
    await hydrateSelectedGroupsCache();
  }

  async function toggleGroupSelection(groupId) {
    if (!state.watchlists.groups.some(g => g.id === groupId)) return;
    const current = VT.ensureSelectedGroupIds(state);
    if (current.includes(groupId)) {
      if (current.length <= 1) {
        showToast('至少需保留一個股群', 'warn');
        return;
      }
      state.watchlists.selectedGroupIds = current.filter(id => id !== groupId);
      if (state.watchlists.activeGroupId === groupId) {
        state.watchlists.activeGroupId = state.watchlists.selectedGroupIds[0];
      }
    } else {
      state.watchlists.selectedGroupIds = [...current, groupId];
    }
    saveWatchlistsState();
    renderSubIndustryChips(true);
    renderAll();
    await hydrateSelectedGroupsCache();
  }

  async function selectAllGroups() {
    const groups = state.watchlists?.groups || [];
    if (!groups.length) return;
    state.watchlists.selectedGroupIds = groups.map(g => g.id);
    if (!state.watchlists.selectedGroupIds.includes(state.watchlists.activeGroupId)) {
      state.watchlists.activeGroupId = groups[0].id;
    }
    saveWatchlistsState();
    renderSubIndustryChips(true);
    renderAll();
    await hydrateSelectedGroupsCache();
  }

  function getActiveStocks() {
    return VT.getSelectedStocks(state);
  }

  function getFilteredStats() {
    const sq = state.sidebarQuery.trim().toLowerCase();
    const tq = state.tableQuery.trim().toLowerCase();
    const rows = getActiveStocks()
      .filter(s => state.marketFilter === 'all' || VT.getMarket(s.id) === state.marketFilter)
      .filter(s => state.selectedSubs.size === 0 || state.selectedSubs.has(s.sub))
      .filter(s => {
        if (!sq && !tq) return true;
        const hay = `${s.id} ${s.name} ${s.sub} ${s.note || ''}`.toLowerCase();
        return (!sq || hay.includes(sq)) && (!tq || hay.includes(tq));
      })
      .map(s => VT.computeStockStats(s, state));

    const col = state.sortCol;
    const dir = state.sortDir === 'asc' ? 1 : -1;
    rows.sort((a, b) => {
      if (a.hasData !== b.hasData) return a.hasData ? -1 : 1;
      const va = a[col];
      const vb = b[col];
      if (va === null || va === undefined) return 1;
      if (vb === null || vb === undefined) return -1;
      if (typeof va === 'string') return va.localeCompare(vb, 'zh-Hant') * dir;
      return (va - vb) * dir;
    });
    return rows;
  }

  function getSidebarRows() {
    const sq = state.sidebarQuery.trim().toLowerCase();
    return getActiveStocks()
      .filter(s => state.marketFilter === 'all' || VT.getMarket(s.id) === state.marketFilter)
      .filter(s => !sq || `${s.id} ${s.name} ${s.sub} ${s.note || ''}`.toLowerCase().includes(sq))
      .map(s => VT.computeStockStats(s, state));
  }

  function updateDataModeBadge() {
    const badge = document.getElementById('data-mode-badge');
    if (!badge) return;
    const dailyCnt = Object.keys(state.rawSeries).length;
    if (dailyCnt > 0) {
      badge.className = 'hidden md:inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium badge-positive';
      badge.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>逐日模式 (${dailyCnt}檔)`;
    } else {
      badge.className = 'hidden md:inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium badge-warn';
      badge.innerHTML = '<span class="w-1.5 h-1.5 rounded-full bg-amber-400"></span>基準快照 (2026/11)';
    }
  }

  function renderSubIndustryChips(reset = false) {
    const list = getActiveStocks().filter(s => state.marketFilter === 'all' || VT.getMarket(s.id) === state.marketFilter);
    const subs = [...new Set(list.map(s => s.sub))];
    if (reset || state.selectedSubs.size === 0) {
      state.selectedSubs = new Set(subs);
    } else {
      const next = new Set(subs.filter(s => state.selectedSubs.has(s)));
      state.selectedSubs = next.size ? next : new Set(subs);
    }

    const summary = document.getElementById('sub-filter-summary');
    if (summary) {
      summary.textContent = state.selectedSubs.size === subs.length ? '全部' : `${state.selectedSubs.size}/${subs.length}`;
    }

    const box = document.getElementById('sub-industry-chips');
    if (!box) return;
    box.innerHTML = '';
    if (!subs.length) {
      box.innerHTML = '<span class="text-[11px] text-faint">尚無標的</span>';
      return;
    }
    subs.forEach(sub => {
      const active = state.selectedSubs.has(sub);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `px-2 py-0.5 rounded-md text-[11px] transition ${active ? 'chip-active' : 'chip-idle'}`;
      btn.textContent = sub;
      btn.addEventListener('click', () => {
        if (state.selectedSubs.has(sub)) {
          if (state.selectedSubs.size > 1) state.selectedSubs.delete(sub);
          else showToast('至少需保留一個次產業分類', 'warn');
        } else {
          state.selectedSubs.add(sub);
        }
        renderSubIndustryChips(false);
        renderAll();
      });
      box.appendChild(btn);
    });
  }

  function renderKPIs(rows) {
    const valid = rows.filter(r => r.hasData);
    const dailyCnt = valid.filter(r => r.source === 'daily').length;
    const twCnt = rows.filter(r => r.market === 'TW').length;
    const usCnt = rows.length - twCnt;

    document.getElementById('kpi-count').textContent = `${valid.length} / ${rows.length} 檔`;
    document.getElementById('kpi-count-sub').textContent = `TW ${twCnt}・US ${usCnt}・逐日 ${dailyCnt} 檔`;

    const pes = valid.map(r => r.latestPe).filter(v => v !== null).sort((a, b) => a - b);
    const pbrs = valid.map(r => r.latestPbr).filter(v => v !== null).sort((a, b) => a - b);
    const ylds = valid.map(r => r.latestYield).filter(v => v !== null).sort((a, b) => a - b);
    const lowPeCnt = valid.filter(r => r.pePct !== null && r.pePct < 25).length;

    document.getElementById('kpi-med-pe').textContent = pes.length ? `${VT.fmtNum(VT.calcQuantile(pes, 0.5))}x` : '—';
    document.getElementById('kpi-mean-pe').textContent = pes.length ? `平均 ${VT.fmtNum(VT.calcMean(pes))}x` : '—';
    document.getElementById('kpi-med-pbr').textContent = pbrs.length ? `${VT.fmtNum(VT.calcQuantile(pbrs, 0.5))}x` : '—';
    document.getElementById('kpi-mean-pbr').textContent = pbrs.length ? `平均 ${VT.fmtNum(VT.calcMean(pbrs))}x` : '—';
    document.getElementById('kpi-med-yield').textContent = ylds.length ? `${VT.fmtNum(VT.calcQuantile(ylds, 0.5))}%` : '—';
    document.getElementById('kpi-mean-yield').textContent = ylds.length ? `平均 ${VT.fmtNum(VT.calcMean(ylds))}%` : '—';
    document.getElementById('kpi-low-pe-count').textContent = `${lowPeCnt} 檔`;
    document.getElementById('kpi-low-pe-pct').textContent = valid.length ? `佔有效標的 ${((lowPeCnt / valid.length) * 100).toFixed(1)}%` : '—';
  }

  function renderTable(rows) {
    const tbody = document.getElementById('valuation-table-body');
    if (!tbody) return;
    tbody.innerHTML = '';

    document.querySelectorAll('.sortable-th').forEach(th => {
      const icon = th.querySelector('.sort-icon');
      if (th.dataset.sort === state.sortCol) {
        icon.textContent = state.sortDir === 'asc' ? '▲' : '▼';
        icon.className = 'sort-icon text-accent ml-1';
      } else {
        icon.textContent = '';
      }
    });

    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="13" class="px-4 py-10 text-center text-faint">無符合篩選條件的標的。</td></tr>';
      return;
    }

    rows.forEach(r => {
      const isSel = r.id === state.selectedStockId;
      const isUs = r.market === 'US';
      const tr = document.createElement('tr');
      tr.className = `cursor-pointer transition ${isSel ? 'row-active' : 'row-hover'}`;

      let pctHtml = '<span class="text-faint">—</span>';
      if (r.pePct !== null) {
        const badgeCls = r.pePct < 25 ? 'badge-positive' : r.pePct <= 75 ? 'badge-warn' : 'badge-danger';
        const badgeTxt = r.pePct < 25 ? '低檔' : r.pePct <= 75 ? '中段' : '高檔';
        pctHtml = `<div class="inline-flex items-center justify-end gap-1.5"><span class="num font-semibold text-main">${VT.fmtNum(r.pePct, 1)}%</span><span class="px-1.5 py-0.5 rounded text-[10px] font-medium ${badgeCls}">${badgeTxt}</span></div>`;
      }

      let srcHtml = '<span class="px-1.5 py-0.5 rounded text-[10px] badge-neutral">待抓</span>';
      if (r.source === 'daily') srcHtml = '<span class="px-1.5 py-0.5 rounded text-[10px] badge-positive">逐日</span>';
      else if (r.source === 'snapshot') srcHtml = '<span class="px-1.5 py-0.5 rounded text-[10px] badge-warn">快照</span>';
      else if (r.source === 'csv') srcHtml = '<span class="px-1.5 py-0.5 rounded text-[10px] badge-accent">CSV</span>';

      const noteDot = r.note ? `<span class="text-[10px] text-amber-500 ml-1" title="備註：${escapeHtml(r.note)}">●</span>` : '';

      tr.innerHTML = `
        <td class="px-3 py-2 whitespace-nowrap"><span class="text-[9px] px-1 rounded font-mono mr-1 ${isUs ? 'badge-warn' : 'badge-accent'}">${isUs ? 'US' : 'TW'}</span><span class="font-semibold text-accent num">${escapeHtml(r.id)}</span></td>
        <td class="px-3 py-2 font-medium text-main whitespace-nowrap">${escapeHtml(r.name)}${noteDot}</td>
        <td class="px-3 py-2 text-muted whitespace-nowrap">${escapeHtml(r.sub)}</td>
        <td class="px-3 py-2 text-right font-semibold text-main num">${VT.fmtNum(r.latestClose, isUs ? 2 : 1)}</td>
        <td class="px-3 py-2 text-right text-emerald-500 num">${VT.fmtNum(r.ttmEps)}</td>
        <td class="px-3 py-2 text-right font-bold text-accent num">${VT.fmtNum(r.latestPe)}</td>
        <td class="px-3 py-2 text-right text-sub num">${VT.fmtNum(r.medianPe)}</td>
        <td class="px-3 py-2 text-right whitespace-nowrap">${pctHtml}</td>
        <td class="px-3 py-2 text-right text-amber-500 num">${VT.fmtNum(r.latestPbr)}</td>
        <td class="px-3 py-2 text-right text-muted num">${VT.fmtNum(r.medianPbr)}</td>
        <td class="px-3 py-2 text-right text-emerald-500 num">${VT.fmtNum(r.latestYield)}</td>
        <td class="px-3 py-2 whitespace-nowrap">${srcHtml}</td>
        <td class="px-3 py-2 text-center whitespace-nowrap">
          <button type="button" data-act="fetch" class="p-1 rounded hover:bg-cyan-500/20 text-accent transition" title="強制抓取此股">⚡</button>
          <button type="button" data-act="edit" class="p-1 rounded hover:bg-slate-500/20 text-muted hover:text-main transition" title="編輯名稱/備註">✎</button>
          <button type="button" data-act="del" class="p-1 rounded hover:bg-rose-500/20 text-faint hover:text-rose-500 transition" title="自此股群移除">✕</button>
        </td>
      `;

      tr.addEventListener('click', e => {
        const btn = e.target.closest('button[data-act]');
        const origStock = getActiveStocks().find(s => s.id === r.id);
        if (btn && origStock) {
          e.stopPropagation();
          const act = btn.dataset.act;
          if (act === 'fetch') {
            state.selectedStockId = r.id;
            VT.runBatchFetch([origStock], state, { force: true });
          } else if (act === 'edit') {
            VT.openStockEditModal(origStock, state);
          } else if (act === 'del') {
            const removedFrom = [];
            VT.getSelectedGroups(state).forEach(g => {
              const before = g.stocks.length;
              g.stocks = g.stocks.filter(s => s.id !== r.id);
              if (g.stocks.length < before) removedFrom.push(g.name);
            });
            saveWatchlistsState();
            renderSubIndustryChips(false);
            renderAll();
            showToast(`已自「${removedFrom.join('、')}」移除 ${r.id}`, 'info');
          }
          return;
        }
        state.selectedStockId = r.id;
        renderAll();
      });

      tbody.appendChild(tr);
    });
  }

  function renderMatrix(rows) {
    const metric = state.matrixMetric;
    const dailyRows = rows.filter(r => r.source === 'daily' && r.yearly && Object.keys(r.yearly[metric] || {}).length > 0);
    const emptyEl = document.getElementById('matrix-empty-state');
    const wrapEl = document.getElementById('matrix-table-wrapper');
    if (!emptyEl || !wrapEl) return;

    if (!dailyRows.length) {
      emptyEl.classList.remove('hidden');
      wrapEl.classList.add('hidden');
      return;
    }

    emptyEl.classList.add('hidden');
    wrapEl.classList.remove('hidden');

    const years = [];
    for (let y = state.startYear; y <= state.endYear; y++) years.push(y);

    document.getElementById('matrix-thead').innerHTML = `
      <tr>
        <th class="sticky left-0 z-10 sticky-th px-3 py-2 text-left text-sub border-r border-theme min-w-[130px]">個股</th>
        ${years.map(y => `<th class="px-2 py-2 text-right font-medium">${y}</th>`).join('')}
      </tr>
    `;

    const highIsGood = metric === 'yield' || metric === 'eps';
    const decimals = metric === 'close' ? 0 : 1;
    const tbody = document.getElementById('matrix-tbody');
    tbody.innerHTML = '';

    dailyRows.forEach(r => {
      const yrMap = r.yearly[metric] || {};
      const rowVals = years.map(y => yrMap[y]).filter(v => v !== undefined && v !== null).sort((a, b) => a - b);
      const tr = document.createElement('tr');
      tr.className = 'row-hover';

      let cells = `
        <td class="sticky left-0 z-10 sticky-td px-3 py-2 text-left border-r border-theme whitespace-nowrap">
          <span class="text-accent font-semibold">${escapeHtml(r.id)}</span>
          <span class="text-main ml-1 font-sans">${escapeHtml(r.name)}</span>
        </td>
      `;

      years.forEach(y => {
        const val = yrMap[y];
        if (val === undefined || val === null) {
          cells += '<td class="px-2 py-2 hm-empty">—</td>';
        } else {
          const pct = VT.calcPercentileRank(rowVals, val);
          const score = highIsGood ? 100 - pct : pct;
          let cls = 'hm-mid';
          if (score <= 20) cls = 'hm-low-2';
          else if (score <= 35) cls = 'hm-low-1';
          else if (score >= 80) cls = 'hm-high-2';
          else if (score >= 65) cls = 'hm-high-1';
          cells += `<td class="px-2 py-2 ${cls}" title="${y}年: ${VT.fmtNum(val, 2)}">${VT.fmtNum(val, decimals)}</td>`;
        }
      });

      tr.innerHTML = cells;
      tbody.appendChild(tr);
    });
  }

  function renderAll() {
    updateDataModeBadge();
    VT.updateBridgeStatusUI(state);
    VT.renderSidebarGroups(state);
    const sidebarRows = getSidebarRows();
    const rows = getFilteredStats();
    let target = rows.find(r => r.id === state.selectedStockId) || rows.find(r => r.hasData) || rows[0];
    if (target) state.selectedStockId = target.id;

    VT.renderSidebarStockList(sidebarRows, state);
    renderKPIs(rows);
    renderTable(rows);
    VT.renderChartOne(rows, state, stock => {
      state.selectedStockId = stock.id;
      renderAll();
    });
    if (target) VT.renderChartTwo(target, state, false);
    renderMatrix(rows);
  }

  function toggleSidebar(forceCollapse = null) {
    const sb = document.getElementById('app-sidebar');
    const bd = document.getElementById('sidebar-backdrop');
    if (!sb) return;
    const isCollapsed = forceCollapse !== null ? forceCollapse : !sb.classList.contains('collapsed');
    sb.classList.toggle('collapsed', isCollapsed);
    if (root.innerWidth < 1024 && bd) {
      bd.classList.toggle('open', !isCollapsed);
    }
    state.settings.sidebarCollapsed = isCollapsed;
    VT.saveSettings(state.settings);
    setTimeout(() => {
      if (state.navCurrentStockRow?.series?.length && state.c2Tab !== 'scenario') {
        VT.renderNavSparkline(state.navCurrentStockRow, state);
      }
    }, 220);
  }

  function openSettingsDrawer() {
    document.getElementById('settings-drawer')?.classList.remove('hidden');
    requestAnimationFrame(() => document.getElementById('settings-drawer')?.classList.add('open'));
  }

  function closeSettingsDrawer() {
    const dr = document.getElementById('settings-drawer');
    dr?.classList.remove('open');
    setTimeout(() => dr?.classList.add('hidden'), 220);
  }

  function handleCSVDataImport(file) {
    const reader = new FileReader();
    reader.onload = async e => {
      try {
        const text = VT.decodeTextBuffer(e.target.result);
        const res = VT.parseDataCSVText(text);
        const grp = VT.getActiveGroup(state);

        if (res.kind === 'daily') {
          const ids = Object.keys(res.grouped);
          for (const id of ids) {
            res.grouped[id].sort((a, b) => a.date.localeCompare(b.date));
            state.rawSeries[id] = res.grouped[id];
            let stockObj = grp ? grp.stocks.find(s => s.id === id) : null;
            if (grp && !stockObj) {
              const b = VT.lookupStockMeta(id);
              stockObj = { id, name: res.meta[id].name || b?.name || id, sub: res.meta[id].sub || b?.sub || 'CSV 還原', note: '' };
              grp.stocks.push(stockObj);
            }
            if (state.pythonBridgeOnline && state.pythonCapabilities.includes('disk_cache') && stockObj) {
              const cacheRecords = res.grouped[id].map(p => ({
                date: p.date,
                close: p.close,
                PER: p.per,
                PBR: p.pbr,
                dividend_yield: p.yield,
                ttm_eps: p.ttmEps,
              }));
              VT.saveStockToDiskCache(state.pythonBridgeUrl, stockObj, cacheRecords, state.quarterlyEps[id] || []).catch(() => {});
            }
          }
          saveWatchlistsState();
          renderSubIndustryChips(true);
          renderAll();
          showToast(`成功還原 ${ids.length} 檔逐日數據（${res.total.toLocaleString()} 筆）`, 'success');
        } else {
          Object.keys(res.overrides).forEach(id => {
            state.csvOverrides[id] = res.overrides[id];
            if (grp && !grp.stocks.some(s => s.id === id)) {
              grp.stocks.push({ id, name: res.meta[id].name || id, sub: res.meta[id].sub || 'CSV 匯入', note: '' });
            }
          });
          saveWatchlistsState();
          renderSubIndustryChips(true);
          renderAll();
          showToast(`成功匯入 ${res.total} 檔估值摘要 CSV`, 'success');
        }
      } catch (err) {
        showToast(`匯入失敗：${err.message}`, 'error');
      }
    };
    reader.readAsArrayBuffer(file);
  }

  function bindEvents() {
    // 側邊欄與抽屜
    document.getElementById('btn-toggle-sidebar')?.addEventListener('click', () => toggleSidebar());
    document.getElementById('sidebar-backdrop')?.addEventListener('click', () => toggleSidebar(true));
    document.getElementById('btn-open-settings')?.addEventListener('click', openSettingsDrawer);
    document.getElementById('btn-close-settings')?.addEventListener('click', closeSettingsDrawer);
    document.getElementById('settings-drawer-backdrop')?.addEventListener('click', closeSettingsDrawer);

    // 主題切換
    document.getElementById('btn-theme-toggle')?.addEventListener('click', () => {
      applyTheme(state.theme === 'dark' ? 'light' : 'dark');
      renderAll();
    });

    // 市場篩選 & 搜尋
    document.querySelectorAll('.market-filter-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        state.marketFilter = btn.dataset.market;
        document.querySelectorAll('.market-filter-btn').forEach(b => {
          b.className = `market-filter-btn py-1 rounded text-[11px] transition ${b.dataset.market === state.marketFilter ? 'tab-active' : 'tab-idle'}`;
        });
        renderSubIndustryChips(true);
        renderAll();
      });
    });

    document.getElementById('sidebar-search')?.addEventListener('input', e => {
      state.sidebarQuery = e.target.value;
      renderAll();
    });
    document.getElementById('table-search')?.addEventListener('input', e => {
      state.tableQuery = e.target.value;
      renderAll();
    });

    // 快速加入代號
    const doQuickAdd = () => {
      const inp = document.getElementById('quick-ticker-input');
      const parsed = VT.parseStockListText(inp.value, state.infoCache);
      if (!parsed.length) return showToast('請輸入有效台股或美股代號（如 2308, NVDA）', 'warn');
      const grp = VT.getActiveGroup(state);
      if (!grp) return;
      const exist = new Set(grp.stocks.map(s => s.id));
      const added = [];
      parsed.forEach(s => {
        if (!exist.has(s.id)) {
          grp.stocks.push(s);
          exist.add(s.id);
          added.push(s);
        }
      });
      saveWatchlistsState();
      inp.value = '';
      state.selectedStockId = parsed[0].id;
      renderSubIndustryChips(true);
      renderAll();
      showToast(added.length ? `已加入 ${added.length} 檔至「${grp.name}」` : '代號已存在於目前股群', 'success');
      VT.runBatchFetch(parsed, state, { force: false });
    };
    document.getElementById('btn-quick-add')?.addEventListener('click', doQuickAdd);
    document.getElementById('quick-ticker-input')?.addEventListener('keydown', e => {
      if (e.key === 'Enter') doQuickAdd();
    });

    // 次產業面板摺疊／全選／反選
    document.getElementById('btn-toggle-sub-bar')?.addEventListener('click', () => {
      const p = document.getElementById('sub-industry-panel');
      p?.classList.toggle('hidden');
      state.settings.subPanelOpen = !p?.classList.contains('hidden');
      VT.saveSettings(state.settings);
    });
    document.getElementById('btn-sub-all')?.addEventListener('click', () => {
      state.selectedSubs = new Set(getActiveStocks().map(s => s.sub));
      renderSubIndustryChips(false);
      renderAll();
    });
    document.getElementById('btn-sub-invert')?.addEventListener('click', () => {
      const subs = [...new Set(getActiveStocks().map(s => s.sub))];
      const next = new Set(subs.filter(s => !state.selectedSubs.has(s)));
      if (!next.size) return showToast('反選後無次產業', 'warn');
      state.selectedSubs = next;
      renderSubIndustryChips(false);
      renderAll();
    });

    // 年份與 PE 上限
    const startSel = document.getElementById('start-year');
    const endSel = document.getElementById('end-year');
    for (let y = 2007; y <= 2026; y++) {
      startSel.add(new Option(String(y), String(y)));
      endSel.add(new Option(String(y), String(y)));
    }
    startSel.value = '2007';
    endSel.value = '2026';
    startSel.addEventListener('change', () => {
      const v = Number(startSel.value);
      if (v > state.endYear) { startSel.value = String(state.startYear); return showToast('起始年份不可大於結束年份', 'warn'); }
      state.startYear = v;
      renderAll();
    });
    endSel.addEventListener('change', () => {
      const v = Number(endSel.value);
      if (v < state.startYear) { endSel.value = String(state.endYear); return showToast('結束年份不可小於起始年份', 'warn'); }
      state.endYear = v;
      renderAll();
    });

    const capSlider = document.getElementById('filter-cap-slider');
    const noCapChk = document.getElementById('filter-no-cap');
    const capLabel = document.getElementById('filter-cap-label');
    const syncCap = () => {
      state.noCap = noCapChk.checked;
      state.capValue = Number(capSlider.value);
      capSlider.disabled = state.noCap;
      capSlider.classList.toggle('opacity-40', state.noCap);
      capLabel.textContent = state.noCap ? '不設上限' : `≤ ${state.capValue}x`;
      renderAll();
    };
    capSlider.addEventListener('input', syncCap);
    noCapChk.addEventListener('change', syncCap);

    // 抓取控制
    const getFilteredOriginals = () => {
      const ids = new Set(getFilteredStats().map(r => r.id));
      return getActiveStocks().filter(s => ids.has(s.id));
    };
    document.getElementById('btn-fetch-incremental')?.addEventListener('click', () => VT.runBatchFetch(getFilteredOriginals(), state, { force: false }));
    document.getElementById('btn-matrix-fetch-cta')?.addEventListener('click', () => VT.runBatchFetch(getFilteredOriginals(), state, { force: false }));
    document.getElementById('btn-fetch-force')?.addEventListener('click', () => VT.runBatchFetch(getFilteredOriginals(), state, { force: true }));
    document.getElementById('btn-stop-fetch')?.addEventListener('click', () => {
      if (state.isFetching && state.abortController) {
        state.isFetching = false;
        state.abortController.abort();
      }
    });

    const fetchSelected = () => {
      const stock = getActiveStocks().find(s => s.id === state.selectedStockId);
      if (!stock) return showToast('請先點選任一個股', 'warn');
      VT.runBatchFetch([stock], state, { force: true });
    };
    document.getElementById('btn-fetch-single')?.addEventListener('click', fetchSelected);
    document.getElementById('btn-notice-fetch-single')?.addEventListener('click', fetchSelected);
    document.getElementById('btn-edit-selected-stock')?.addEventListener('click', () => {
      const stock = getActiveStocks().find(s => s.id === state.selectedStockId);
      if (stock) VT.openStockEditModal(stock, state);
    });

    // 圖表一頁籤
    document.querySelectorAll('.c1-tab-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        state.c1Tab = btn.dataset.c1tab;
        document.querySelectorAll('.c1-tab-btn').forEach(b => {
          b.className = `c1-tab-btn px-2.5 py-1 rounded-md text-xs transition ${b.dataset.c1tab === state.c1Tab ? 'tab-active' : 'tab-idle'}`;
        });
        document.getElementById('c1-range-controls').classList.toggle('hidden', state.c1Tab !== 'range');
        document.getElementById('c1-scatter-controls').classList.toggle('hidden', state.c1Tab !== 'scatter');
        VT.renderChartOne(getFilteredStats(), state, s => { state.selectedStockId = s.id; renderAll(); });
      });
    });
    document.querySelectorAll('.range-mode-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        state.rangeBarMode = btn.dataset.range;
        document.querySelectorAll('.range-mode-btn').forEach(b => {
          b.className = `range-mode-btn px-2 py-0.5 rounded ${b.dataset.range === state.rangeBarMode ? 'tab-active' : 'tab-idle'}`;
        });
        VT.renderChartOne(getFilteredStats(), state, s => { state.selectedStockId = s.id; renderAll(); });
      });
    });
    document.getElementById('scatter-x')?.addEventListener('change', e => { state.scatterX = e.target.value; renderAll(); });
    document.getElementById('scatter-y')?.addEventListener('change', e => { state.scatterY = e.target.value; renderAll(); });

    // 圖表二頁籤（含 PE 情境試算）
    document.querySelectorAll('.c2-tab-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        state.c2Tab = btn.dataset.c2tab;
        document.querySelectorAll('.c2-tab-btn').forEach(b => {
          b.className = `c2-tab-btn px-2.5 py-1 rounded text-xs transition ${b.dataset.c2tab === state.c2Tab ? 'tab-active' : 'tab-idle'}`;
        });
        const rows = getFilteredStats();
        const target = rows.find(r => r.id === state.selectedStockId) || rows[0];
        if (target) VT.renderChartTwo(target, state, false);
      });
    });

    // 表格排序 & 熱力矩陣
    document.querySelectorAll('.sortable-th').forEach(th => {
      th.addEventListener('click', () => {
        const col = th.dataset.sort;
        if (state.sortCol === col) state.sortDir = state.sortDir === 'asc' ? 'desc' : 'asc';
        else { state.sortCol = col; state.sortDir = 'asc'; }
        renderAll();
      });
    });
    document.getElementById('matrix-metric-select')?.addEventListener('change', e => {
      state.matrixMetric = e.target.value;
      renderMatrix(getFilteredStats());
    });
    document.getElementById('btn-export-matrix')?.addEventListener('click', () => {
      const res = VT.exportMatrixCSV(getFilteredStats(), state);
      showToast(res.ok ? `已匯出年度矩陣 CSV (${res.metric})` : res.msg, res.ok ? 'success' : 'warn');
    });

    // 設定抽屜欄位
    const tokenEl = document.getElementById('finmind-token');
    tokenEl.addEventListener('change', () => {
      VT.saveToken(tokenEl.value);
      showToast('FinMind Token 已記憶於本機瀏覽器', 'info');
    });
    document.getElementById('fetch-delay')?.addEventListener('change', e => {
      state.settings.fetchDelay = Math.max(80, Number(e.target.value) || 250);
      VT.saveSettings(state.settings);
    });
    document.getElementById('ds-toggle-price')?.addEventListener('change', e => {
      state.settings.dsPrice = e.target.checked;
      VT.saveSettings(state.settings);
    });
    document.getElementById('ds-toggle-fin')?.addEventListener('change', e => {
      state.settings.dsFin = e.target.checked;
      VT.saveSettings(state.settings);
    });
    document.getElementById('cache-ttl-select')?.addEventListener('change', e => {
      state.settings.cacheTtlHours = Number(e.target.value);
      VT.saveSettings(state.settings);
      showToast('已更新快取有效期限', 'info');
    });

    const bridgeInp = document.getElementById('python-bridge-url');
    bridgeInp.addEventListener('change', () => {
      const val = bridgeInp.value.trim().replace(/\/+$/, '') || root.location.origin;
      bridgeInp.value = val;
      state.pythonBridgeUrl = val;
      VT.saveBridgeUrl(val);
      VT.checkPythonBridge(state, false, onBridgeConnected);
    });
    document.getElementById('btn-test-bridge')?.addEventListener('click', () => VT.checkPythonBridge(state, false, onBridgeConnected));
    document.getElementById('python-bridge-badge')?.addEventListener('click', () => VT.checkPythonBridge(state, false, onBridgeConnected));

    document.getElementById('btn-refresh-cache-index')?.addEventListener('click', async () => {
      await VT.refreshCacheIndex(state);
      const ids = VT.getSelectedStocks(state).map(s => s.id);
      const loaded = ids.length ? await VT.hydrateStocksFromDiskCache(state, ids) : 0;
      renderAll();
      showToast(`已重整快取索引，回填 ${loaded} 檔逐日資料`, 'success');
    });
    document.getElementById('btn-clear-disk-cache')?.addEventListener('click', async () => {
      if (!state.pythonBridgeOnline || !state.pythonCapabilities.includes('disk_cache')) {
        return showToast('本機 Python 引擎未連線，無法清除磁碟快取', 'warn');
      }
      if (!confirm('確定要清除 cache/ 資料夾中的所有磁碟快取嗎？')) return;
      try {
        const res = await VT.clearDiskCache(state.pythonBridgeUrl);
        state.cacheIndex = {};
        state.cachedDiskCount = 0;
        state.rawSeries = {};
        state.quarterlyEps = {};
        renderAll();
        showToast(`已清除 ${res.removed ?? 0} 檔磁碟快取`, 'success');
      } catch (err) {
        showToast(`清除失敗：${err.message}`, 'error');
      }
    });

    // CSV 備份與還原
    document.getElementById('btn-export-summary')?.addEventListener('click', () => {
      const res = VT.exportSummaryCSV(getFilteredStats(), state);
      showToast(res.ok ? `已匯出 ${res.count} 檔統計摘要 CSV` : res.msg, res.ok ? 'success' : 'warn');
    });
    document.getElementById('btn-export-raw')?.addEventListener('click', () => {
      const res = VT.exportRawDailyCSV(state);
      showToast(res.ok ? `已備份 ${res.stockCount} 檔（${res.rowCount.toLocaleString()} 筆）` : res.msg, res.ok ? 'success' : 'warn');
    });
    document.getElementById('csv-data-import-input')?.addEventListener('change', e => {
      if (e.target.files?.[0]) handleCSVDataImport(e.target.files[0]);
      e.target.value = '';
    });
    document.getElementById('btn-reset-all')?.addEventListener('click', () => {
      if (state.isFetching && state.abortController) state.abortController.abort();
      state.rawSeries = {};
      state.quarterlyEps = {};
      state.csvOverrides = {};
      renderSubIndustryChips(true);
      renderAll();
      showToast('已重置記憶體回基準快照（磁碟快取未刪除）', 'info');
    });
  }

  async function onBridgeConnected() {
    const wlRes = await VT.loadWatchlists(state.pythonBridgeUrl, state.pythonBridgeOnline, state.pythonCapabilities);
    state.watchlists = wlRes.data;
    state.watchlistStorageSource = wlRes.source;
    await VT.refreshCacheIndex(state);
    renderSubIndustryChips(true);
    renderAll();
    await hydrateSelectedGroupsCache();
  }

  async function focusExternalStock(payload) {
    const code = String(payload?.code || '').trim().toUpperCase();
    if (!code) return;
    const extName = String(payload?.name || '').trim();
    const extInd = String(payload?.industry || '').trim();

    let foundStock = getActiveStocks().find(s => s.id === code);
    if (!foundStock) {
      const otherGroup = (state.watchlists?.groups || []).find(g => (g.stocks || []).some(s => s.id === code));
      if (otherGroup) {
        const selected = VT.ensureSelectedGroupIds(state);
        if (!selected.includes(otherGroup.id)) {
          state.watchlists.selectedGroupIds = [...selected, otherGroup.id];
          saveWatchlistsState();
        }
        foundStock = otherGroup.stocks.find(s => s.id === code);
      } else {
        const grp = VT.getActiveGroup(state);
        if (grp) {
          const meta = VT.lookupStockMeta(code);
          foundStock = {
            id: code,
            name: extName || meta?.name || code,
            sub: extInd || meta?.sub || (VT.isUSStock(code) ? '美股自訂' : '自訂匯入'),
            note: '',
            needsInfo: !(extName || meta?.name),
          };
          grp.stocks.push(foundStock);
          saveWatchlistsState();
        }
      }
    }

    const mkt = VT.getMarket(code);
    if (state.marketFilter !== 'all' && state.marketFilter !== mkt) {
      state.marketFilter = 'all';
      document.querySelectorAll('.market-filter-btn').forEach(b => {
        b.className = `market-filter-btn py-1 rounded text-[11px] transition ${b.dataset.market === 'all' ? 'tab-active' : 'tab-idle'}`;
      });
    }
    state.sidebarQuery = '';
    state.tableQuery = '';
    const sbSearch = document.getElementById('sidebar-search');
    const tbSearch = document.getElementById('table-search');
    if (sbSearch) sbSearch.value = '';
    if (tbSearch) tbSearch.value = '';

    renderSubIndustryChips(true);
    if (foundStock && foundStock.sub) state.selectedSubs.add(foundStock.sub);
    state.selectedStockId = code;
    state.c2Tab = 'peband';
    document.querySelectorAll('.c2-tab-btn').forEach(b => {
      b.className = `c2-tab-btn px-2.5 py-1 rounded text-xs transition ${b.dataset.c2tab === 'peband' ? 'tab-active' : 'tab-idle'}`;
    });
    renderAll();

    if (!state.rawSeries[code] || !state.rawSeries[code].length) {
      if (state.pythonBridgeOnline && state.pythonCapabilities.includes('disk_cache')) {
        const loaded = await VT.hydrateStocksFromDiskCache(state, [code]);
        if (loaded > 0) {
          renderAll();
          return;
        }
      }
      if (foundStock && !state.isFetching) {
        VT.runBatchFetch([foundStock], state, { force: false });
      }
    }
  }

  root.addEventListener('message', ev => {
    if (ev.origin !== root.location.origin) return;
    if (ev.data && ev.data.type === 'FOCUS_STOCK') {
      focusExternalStock(ev.data);
    }
  });

  async function init() {
    // 1. 主題與設定還原
    applyTheme(VT.loadTheme());
    state.settings = VT.loadSettings();
    state.pythonBridgeUrl = VT.loadBridgeUrl();

    document.getElementById('finmind-token').value = VT.loadToken();
    document.getElementById('python-bridge-url').value = state.pythonBridgeUrl;
    document.getElementById('fetch-delay').value = String(state.settings.fetchDelay);
    document.getElementById('ds-toggle-price').checked = Boolean(state.settings.dsPrice);
    document.getElementById('ds-toggle-fin').checked = Boolean(state.settings.dsFin);
    document.getElementById('cache-ttl-select').value = String(state.settings.cacheTtlHours);

    if (state.settings.sidebarCollapsed && root.innerWidth >= 1024) {
      document.getElementById('app-sidebar')?.classList.add('collapsed');
    } else if (root.innerWidth < 1024) {
      document.getElementById('app-sidebar')?.classList.add('collapsed');
    }
    if (!state.settings.subPanelOpen) {
      document.getElementById('sub-industry-panel')?.classList.add('hidden');
    }

    // 2. 綁定事件
    bindEvents();
    VT.initWatchlistsUI(state);
    VT.initTimeNavigatorEvents(state);

    // 3. 偵測 V11 整合後端並載入名單（離線自動降級 localStorage）
    await VT.checkPythonBridge(state, true);
    const wlRes = await VT.loadWatchlists(state.pythonBridgeUrl, state.pythonBridgeOnline, state.pythonCapabilities);
    state.watchlists = wlRes.data;
    state.watchlistStorageSource = wlRes.source;

    renderSubIndustryChips(true);
    renderAll();

    // 4. 若已連線且支援磁碟快取，自動回填目前勾選股群的逐日資料
    if (state.pythonBridgeOnline && state.pythonCapabilities.includes('disk_cache')) {
      await VT.refreshCacheIndex(state);
      const loaded = await hydrateSelectedGroupsCache();
      if (loaded > 0) {
        showToast(`已從本機快取載入 ${loaded} 檔逐日歷史資料`, 'success');
      }
    }

    // 5. 通知父視窗（V11 主殼）PE 趨勢子頁已就緒
    if (root.parent && root.parent !== root) {
      try {
        root.parent.postMessage({ type: 'PE_TREND_READY' }, root.location.origin);
      } catch {}
    }

    // 6. 背景偵測重連
    setInterval(() => {
      if (!state.pythonBridgeOnline) {
        VT.checkPythonBridge(state, true, onBridgeConnected);
      }
    }, 5000);
  }

  VT.showToast = showToast;
  VT.saveWatchlistsState = saveWatchlistsState;
  VT.switchActiveGroup = switchActiveGroup;
  VT.selectOnlyGroup = selectOnlyGroup;
  VT.toggleGroupSelection = toggleGroupSelection;
  VT.selectAllGroups = selectAllGroups;
  VT.renderSubIndustryChips = renderSubIndustryChips;
  VT.renderAll = renderAll;

  root.addEventListener('DOMContentLoaded', init);
})(window);
