/* ==========================================================================
   fetcher.js — 精簡版雙市場後端代理資料擷取與磁碟快取回填
   交易日新鮮度、FinMind 增量補抓與磁碟存檔皆已收斂至後端 pe_trend/ 單一真相。
   ========================================================================== */
(function (root) {
  'use strict';
  const VT = (root.ValTerm = root.ValTerm || {});

  const sleep = ms => new Promise(r => setTimeout(r, ms));

  function updateBridgeStatusUI(state) {
    const badge = document.getElementById('python-bridge-badge');
    const drawerBadge = document.getElementById('drawer-bridge-status');
    const drawerCacheCount = document.getElementById('drawer-cache-count');
    const storageStatus = document.getElementById('watchlist-storage-status');

    const diskCnt = Object.keys(state.cacheIndex || {}).length || state.cachedDiskCount || 0;
    if (drawerCacheCount) drawerCacheCount.textContent = `${diskCnt} 檔`;

    if (badge) {
      if (state.pythonBridgeOnline) {
        badge.className = 'inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium badge-positive hover:opacity-90 transition shrink-0';
        badge.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span><span class="hidden sm:inline">Python 已連線 (${diskCnt} 快取)</span><span class="sm:hidden">已連線</span>`;
      } else {
        badge.className = 'inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium badge-neutral hover:opacity-90 transition shrink-0';
        badge.innerHTML = '<span class="w-1.5 h-1.5 rounded-full bg-slate-400"></span><span class="hidden sm:inline">V11 後端離線</span><span class="sm:hidden">離線</span>';
      }
    }

    if (drawerBadge) {
      if (state.pythonBridgeOnline) {
        drawerBadge.className = 'text-[10px] px-2 py-0.5 rounded badge-positive';
        drawerBadge.textContent = `已整合 v${state.pythonBridgeVersion || '5.1'}`;
      } else {
        drawerBadge.className = 'text-[10px] px-2 py-0.5 rounded badge-warn';
        drawerBadge.textContent = '未連線';
      }
    }

    if (storageStatus) {
      storageStatus.textContent = state.watchlistStorageSource === 'file'
        ? '儲存：watchlists.json'
        : '儲存：localStorage (離線)';
    }
  }

  async function checkPythonBridge(state, silent = true, onReconnect = null) {
    const inp = document.getElementById('python-bridge-url');
    const baseUrl = (inp?.value || state.pythonBridgeUrl || root.location.origin).trim().replace(/\/+$/, '');
    state.pythonBridgeUrl = baseUrl;

    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 2000);
    try {
      const res = await fetch(`${baseUrl}/api/pe_trend/health`, { signal: ctrl.signal, cache: 'no-store' });
      clearTimeout(timer);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      if (json.status !== 'ok' || json.service !== 'PETrendModule') {
        state.pythonBridgeOnline = false;
        state.pythonCapabilities = [];
        updateBridgeStatusUI(state);
        if (!silent) {
          VT.showToast(`偵測到 ${baseUrl} 並非 V11 PE 趨勢模組服務，請確認主伺服器是否已更新並重新啟動。`, 'error');
        }
        return false;
      }

      const wasOffline = !state.pythonBridgeOnline;
      state.pythonBridgeOnline = true;
      state.pythonBridgeVersion = json.version || '5.1';
      state.pythonCapabilities = Array.isArray(json.capabilities) ? json.capabilities : ['us_fetch', 'tw_fetch'];
      state.cachedDiskCount = Number(json.cached_disk_count || 0);
      updateBridgeStatusUI(state);

      if (wasOffline && onReconnect) await onReconnect();
      if (!silent || wasOffline) {
        VT.showToast(`已連線至 V11 整合後端引擎 (${baseUrl})`, 'success');
      }
      return true;
    } catch {
      clearTimeout(timer);
      state.pythonBridgeOnline = false;
      state.pythonCapabilities = [];
      updateBridgeStatusUI(state);
      if (!silent) {
        VT.showToast('尚未偵測到 V11 後端服務，請重新執行「啟動上市櫃即時儀表板.bat」。', 'warn');
      }
      return false;
    }
  }

  function mapRawRecords(records) {
    return (records || [])
      .filter(r => r && r.date)
      .map(r => ({
        date: r.date,
        year: Number(String(r.date).slice(0, 4)),
        close: r.close !== null && r.close !== undefined && r.close !== '' ? Number(r.close) : null,
        per: Number(r.PER ?? r.per) || 0,
        pbr: Number(r.PBR ?? r.pbr) || 0,
        yield: (r.dividend_yield ?? r.yield) !== null && (r.dividend_yield ?? r.yield) !== undefined && (r.dividend_yield ?? r.yield) !== ''
          ? Number(r.dividend_yield ?? r.yield)
          : null,
        ttmEps: (r.ttm_eps ?? r.ttmEps) !== null && (r.ttm_eps ?? r.ttmEps) !== undefined && (r.ttm_eps ?? r.ttmEps) !== ''
          ? Number(r.ttm_eps ?? r.ttmEps)
          : null,
      }))
      .sort((a, b) => a.date.localeCompare(b.date));
  }

  async function refreshCacheIndex(state) {
    if (!state.pythonBridgeOnline || !state.pythonCapabilities.includes('disk_cache')) return {};
    try {
      const items = await VT.fetchCacheIndex(state.pythonBridgeUrl);
      state.cacheIndex = items;
      state.cachedDiskCount = Object.keys(items).length;
      updateBridgeStatusUI(state);
      return items;
    } catch {
      return state.cacheIndex || {};
    }
  }

  async function hydrateStocksFromDiskCache(state, stockIds) {
    if (!state.pythonBridgeOnline || !state.pythonCapabilities.includes('disk_cache')) return 0;
    const needIds = (stockIds || []).filter(id =>
      state.cacheIndex[id] && (!state.rawSeries[id] || !state.rawSeries[id].length)
    );
    if (!needIds.length) return 0;
    try {
      const dataMap = await VT.fetchCacheBatch(state.pythonBridgeUrl, needIds);
      let loaded = 0;
      Object.keys(dataMap).forEach(id => {
        const item = dataMap[id];
        if (item && Array.isArray(item.records) && item.records.length > 0) {
          state.rawSeries[id] = mapRawRecords(item.records);
          if (Array.isArray(item.quarterly_eps) && item.quarterly_eps.length) {
            state.quarterlyEps[id] = item.quarterly_eps;
          }
          loaded++;
        }
      });
      return loaded;
    } catch {
      return 0;
    }
  }

  function _applyFetchedPayload(stock, json, market, state) {
    const rows = json.records || [];
    if (!rows.length) return { ok: false, fromCache: false };

    let metaUpdated = false;
    if (json.stock_name && (stock.needsInfo || stock.name === stock.id || String(stock.name).startsWith('台股 '))) {
      stock.name = json.stock_name;
      if (json.sub_industry && (stock.sub === '自訂匯入' || stock.sub === '美股自訂' || stock.sub === '未分類')) {
        stock.sub = json.sub_industry;
      }
      stock.needsInfo = false;
      metaUpdated = true;
    }

    state.rawSeries[stock.id] = mapRawRecords(rows);
    if (Array.isArray(json.quarterly_eps) && json.quarterly_eps.length) {
      state.quarterlyEps[stock.id] = json.quarterly_eps;
    }
    state.cacheIndex[stock.id] = {
      stock_id: stock.id,
      stock_name: stock.name,
      sub_industry: stock.sub,
      market,
      updated_at: json.updated_at || new Date().toISOString(),
      count: rows.length,
      latest_date: rows[rows.length - 1]?.date || null,
    };

    if (metaUpdated && VT.saveWatchlistsState) {
      VT.saveWatchlistsState();
    }
    return { ok: true, fromCache: Boolean(json.from_cache) };
  }

  async function fetchUSStockFromPython(stock, signal, onStep, force, state) {
    onStep(force ? '後端強制重抓 (Yahoo + SEC)' : '後端增量 / 快取 (Yahoo + SEC)');
    const params = new URLSearchParams({
      ticker: stock.id,
      start_date: '2007-01-01',
      force: force ? '1' : '0',
      max_age_hours: String(state.settings.cacheTtlHours ?? 24),
    });
    const res = await fetch(`${state.pythonBridgeUrl}/api/pe_trend/fetch_us?${params.toString()}`, { signal });
    const json = await res.json();
    if (!res.ok || json.status !== 'ok') {
      throw new Error(json.msg || `美股查詢失敗 (HTTP ${res.status})`);
    }
    return _applyFetchedPayload(stock, json, 'US', state);
  }

  async function fetchTWStockFromPython(stock, token, signal, onStep, force, state) {
    const needPrice = Boolean(document.getElementById('ds-toggle-price')?.checked);
    const needFin = Boolean(document.getElementById('ds-toggle-fin')?.checked);
    onStep(force ? '後端強制重抓 (FinMind)' : '後端增量 / 快取 (FinMind)');
    const params = new URLSearchParams({
      stock_id: stock.id,
      start_date: '2007-01-01',
      need_price: needPrice ? '1' : '0',
      need_fin: needFin ? '1' : '0',
      force: force ? '1' : '0',
      max_age_hours: String(state.settings.cacheTtlHours ?? 24),
      needs_info: stock.needsInfo ? '1' : '0',
      stock_name: stock.name || '',
      sub_industry: stock.sub || '',
    });
    const headers = token ? { 'X-FinMind-Token': token } : {};
    const res = await fetch(`${state.pythonBridgeUrl}/api/pe_trend/fetch_tw?${params.toString()}`, { signal, headers });
    const json = await res.json();
    if (!res.ok || json.status !== 'ok') {
      throw new Error(json.msg || `台股查詢失敗 (HTTP ${res.status})`);
    }
    return _applyFetchedPayload(stock, json, 'TW', state);
  }

  async function runBatchFetch(targetList, state, options = {}) {
    const force = Boolean(options.force);
    if (state.isFetching) return VT.showToast('已有抓取任務正在執行中', 'warn');
    if (!targetList || !targetList.length) return VT.showToast('目前沒有可抓取的標的', 'warn');

    const alive = await checkPythonBridge(state, true);
    if (!alive) {
      return VT.showToast('無法連線至 V11 整合後端引擎，請確認伺服器運作中。', 'error');
    }

    const queue = [...targetList];
    state.isFetching = true;
    state.abortController = new AbortController();

    const token = (document.getElementById('finmind-token')?.value || '').trim();
    const delayMs = Math.max(80, Number(document.getElementById('fetch-delay')?.value) || 250);
    const btnInc = document.getElementById('btn-fetch-incremental');
    const btnForce = document.getElementById('btn-fetch-force');
    const btnStop = document.getElementById('btn-stop-fetch');
    const strip = document.getElementById('fetch-progress-strip');
    const statusEl = document.getElementById('fetch-status-text');
    const counterEl = document.getElementById('fetch-counter-text');
    const barEl = document.getElementById('fetch-progress-bar');

    strip?.classList.remove('hidden');
    if (btnInc) btnInc.disabled = true;
    if (btnForce) btnForce.disabled = true;
    if (btnStop) btnStop.disabled = false;

    let ok = 0;
    let skipped = 0;
    let fail = 0;
    let stopped = false;

    for (let i = 0; i < queue.length; i++) {
      if (!state.isFetching) {
        stopped = true;
        break;
      }
      const stock = queue[i];
      const pct = Math.round((i / queue.length) * 100);
      if (counterEl) counterEl.textContent = `${pct}%`;
      if (barEl) barEl.style.width = `${pct}%`;

      try {
        const result = VT.isUSStock(stock.id)
          ? await fetchUSStockFromPython(stock, state.abortController.signal, ds => {
              if (statusEl) statusEl.textContent = `(${i + 1}/${queue.length}) 抓取 ${stock.id} ${stock.name} → ${ds}`;
            }, force, state)
          : await fetchTWStockFromPython(stock, token, state.abortController.signal, ds => {
              if (statusEl) statusEl.textContent = `(${i + 1}/${queue.length}) 抓取 ${stock.id} ${stock.name} → ${ds}`;
            }, force, state);

        if (result.ok) {
          if (result.fromCache) skipped++;
          else ok++;
        } else {
          fail++;
        }
        updateBridgeStatusUI(state);
        VT.renderSubIndustryChips(false);
        VT.renderAll();

        if (!result.fromCache && i < queue.length - 1 && state.isFetching) {
          await sleep(delayMs);
        }
      } catch (err) {
        if (err.name === 'AbortError') {
          stopped = true;
          if (statusEl) statusEl.textContent = `已停止抓取（更新 ${ok} 檔，快取 ${skipped} 檔，失敗 ${fail} 檔）。`;
          break;
        }
        fail++;
        if (String(err.message).includes('上限')) {
          stopped = true;
          if (statusEl) statusEl.textContent = err.message;
          VT.showToast(err.message, 'warn');
          break;
        }
        if (err instanceof TypeError && String(err.message).includes('Failed to fetch')) {
          stopped = true;
          if (statusEl) statusEl.textContent = '連線中斷：無法連上 V11 後端引擎。';
          VT.showToast('無法連線至 V11 後端引擎，請檢查伺服器狀態。', 'error');
          break;
        }
      }
    }

    if (!stopped) {
      if (counterEl) counterEl.textContent = '100%';
      if (barEl) barEl.style.width = '100%';
      const skipMsg = skipped > 0 ? `，命中快取 ${skipped} 檔` : '';
      const msg = (ok === 0 && skipped > 0 && fail === 0)
        ? `全部 ${skipped} 檔皆為有效快取，免重抓（如需強制更新請點「↻ 重抓」）。`
        : `抓取完成：更新 ${ok} 檔${skipMsg}${fail ? `，失敗 ${fail} 檔` : ''}`;
      if (statusEl) statusEl.textContent = msg;
      VT.showToast(msg, fail > 0 && ok === 0 ? 'warn' : (ok > 0 ? 'success' : 'info'));
      setTimeout(() => {
        if (!state.isFetching && strip) strip.classList.add('hidden');
      }, 4500);
    }

    state.isFetching = false;
    state.abortController = null;
    if (btnInc) btnInc.disabled = false;
    if (btnForce) btnForce.disabled = false;
    if (btnStop) btnStop.disabled = true;
    updateBridgeStatusUI(state);
    VT.renderAll();
  }

  VT.updateBridgeStatusUI = updateBridgeStatusUI;
  VT.checkPythonBridge = checkPythonBridge;
  VT.refreshCacheIndex = refreshCacheIndex;
  VT.hydrateStocksFromDiskCache = hydrateStocksFromDiskCache;
  VT.runBatchFetch = runBatchFetch;
})(window);
