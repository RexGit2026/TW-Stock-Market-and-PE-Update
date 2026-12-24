/* ==========================================================================
   storage.js — watchlists.json 同步 + localStorage 降級 + 磁碟快取 API
   ========================================================================== */
(function (root) {
  'use strict';
  const VT = (root.ValTerm = root.ValTerm || {});

  const KEYS = {
    WATCHLISTS: 'valterm_watchlists_v5',
    THEME: 'valterm_theme_v5_v11',
    SETTINGS: 'valterm_settings_v5',
    TOKEN: 'tw_pe_finmind_token_v2',
    BRIDGE_URL: 'tw_pe_python_bridge_url_v1',
    LEGACY_CUSTOM: 'tw_pe_custom_list_v2',
  };

  function safeJsonParse(raw, fallback) {
    try {
      const v = JSON.parse(raw);
      return v === null || v === undefined ? fallback : v;
    } catch {
      return fallback;
    }
  }

  function sanitizeWatchlistsData(data) {
    if (!data || !Array.isArray(data.groups) || !data.groups.length) return null;
    const groups = data.groups
      .filter(g => g && g.id && g.name)
      .map(g => ({
        id: String(g.id),
        name: String(g.name).trim() || '未命名股群',
        icon: String(g.icon || (g.builtin ? '📊' : '⭐')),
        builtin: Boolean(g.builtin),
        description: String(g.description || ''),
        stocks: Array.isArray(g.stocks)
          ? g.stocks.filter(s => s && s.id).map(VT.normalizeStockItem)
          : [],
      }));
    if (!groups.length) return null;
    const activeExists = groups.some(g => g.id === data.activeGroupId);
    const activeGroupId = activeExists ? data.activeGroupId : groups[0].id;
    const validIds = new Set(groups.map(g => g.id));
    let selectedGroupIds = Array.isArray(data.selectedGroupIds)
      ? [...new Set(data.selectedGroupIds.map(String).filter(id => validIds.has(id)))]
      : [];
    if (!selectedGroupIds.length) {
      selectedGroupIds = [activeGroupId];
    }
    const finalActiveId = selectedGroupIds.includes(activeGroupId) ? activeGroupId : selectedGroupIds[0];
    return {
      version: 1,
      activeGroupId: finalActiveId,
      selectedGroupIds,
      updatedAt: data.updatedAt || new Date().toISOString(),
      groups,
    };
  }

  function readLegacyCustomList() {
    const arr = safeJsonParse(localStorage.getItem(KEYS.LEGACY_CUSTOM) || '[]', []);
    return Array.isArray(arr) ? arr : [];
  }

  function loadTheme() {
    const saved = localStorage.getItem(KEYS.THEME);
    return saved === 'dark' ? 'dark' : 'light';
  }

  function saveTheme(theme) {
    try {
      localStorage.setItem(KEYS.THEME, theme === 'light' ? 'light' : 'dark');
    } catch {}
  }

  function loadSettings() {
    const defaults = {
      cacheTtlHours: 24,
      fetchDelay: 250,
      dsPrice: true,
      dsFin: false,
      sidebarCollapsed: false,
      subPanelOpen: true,
    };
    const saved = safeJsonParse(localStorage.getItem(KEYS.SETTINGS) || '{}', {});
    return { ...defaults, ...(saved && typeof saved === 'object' ? saved : {}) };
  }

  function saveSettings(settings) {
    try {
      localStorage.setItem(KEYS.SETTINGS, JSON.stringify(settings));
    } catch {}
  }

  function loadToken() {
    return localStorage.getItem(KEYS.TOKEN) || '';
  }

  function saveToken(token) {
    try {
      localStorage.setItem(KEYS.TOKEN, String(token || '').trim());
    } catch {}
  }

  function loadBridgeUrl() {
    if (root.location && /^https?:$/.test(root.location.protocol)) {
      return `${root.location.protocol}//${root.location.host}`;
    }
    const saved = localStorage.getItem(KEYS.BRIDGE_URL);
    if (saved) return saved.trim().replace(/\/+$/, '');
    return 'http://127.0.0.1:8765';
  }

  function saveBridgeUrl(url) {
    try {
      localStorage.setItem(KEYS.BRIDGE_URL, String(url || '').trim().replace(/\/+$/, ''));
    } catch {}
  }

  function saveWatchlistsLocal(watchlistsData) {
    try {
      localStorage.setItem(KEYS.WATCHLISTS, JSON.stringify(watchlistsData));
    } catch {}
  }

  function loadWatchlistsLocal() {
    const parsed = safeJsonParse(localStorage.getItem(KEYS.WATCHLISTS) || 'null', null);
    const clean = sanitizeWatchlistsData(parsed);
    if (clean) return clean;
    const created = VT.createDefaultWatchlists(readLegacyCustomList());
    saveWatchlistsLocal(created);
    return created;
  }

  async function saveWatchlistsRemote(watchlistsData, bridgeUrl) {
    const res = await fetch(`${bridgeUrl}/api/pe_trend/watchlists`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(watchlistsData),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  }

  async function loadWatchlists(bridgeUrl, bridgeOnline, capabilities = []) {
    const supportsFile = bridgeOnline && capabilities.includes('watchlists');
    if (supportsFile) {
      try {
        const res = await fetch(`${bridgeUrl}/api/pe_trend/watchlists`);
        if (res.ok) {
          const json = await res.json();
          if (json.exists && json.data) {
            const clean = sanitizeWatchlistsData(json.data);
            if (clean) {
              saveWatchlistsLocal(clean);
              return { data: clean, source: 'file' };
            }
          }
          // 檔案尚未建立：優先沿用本機 localStorage（含舊版遷移），再寫回 watchlists.json
          const initial = loadWatchlistsLocal();
          await saveWatchlistsRemote(initial, bridgeUrl).catch(() => {});
          return { data: initial, source: 'file' };
        }
      } catch {
        // 降級 localStorage
      }
    }
    return { data: loadWatchlistsLocal(), source: 'local' };
  }

  let _wlSaveTimer = null;
  function persistWatchlists(watchlistsData, bridgeUrl, bridgeOnline, capabilities = [], onResult = null) {
    watchlistsData.updatedAt = new Date().toISOString();
    saveWatchlistsLocal(watchlistsData);
    const supportsFile = bridgeOnline && capabilities.includes('watchlists');
    if (!supportsFile) {
      if (onResult) onResult('local');
      return;
    }
    clearTimeout(_wlSaveTimer);
    _wlSaveTimer = setTimeout(async () => {
      try {
        await saveWatchlistsRemote(watchlistsData, bridgeUrl);
        if (onResult) onResult('file');
      } catch {
        if (onResult) onResult('local_err');
      }
    }, 180);
  }

  async function fetchCacheIndex(bridgeUrl) {
    const res = await fetch(`${bridgeUrl}/api/pe_trend/cache/index`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const json = await res.json();
    return json.items || {};
  }

  async function fetchCacheBatch(bridgeUrl, ids) {
    if (!ids || !ids.length) return {};
    const res = await fetch(`${bridgeUrl}/api/pe_trend/cache/batch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const json = await res.json();
    return json.data || {};
  }

  async function saveStockToDiskCache(bridgeUrl, stock, records, quarterlyEps = []) {
    const sid = encodeURIComponent(stock.id);
    const payload = {
      stock_id: stock.id,
      stock_name: stock.name,
      sub_industry: stock.sub,
      market: VT.getMarket(stock.id),
      updated_at: new Date().toISOString(),
      records,
      quarterly_eps: quarterlyEps,
    };
    const res = await fetch(`${bridgeUrl}/api/pe_trend/cache/${sid}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  }

  async function clearDiskCache(bridgeUrl, stockId = null) {
    const qs = stockId ? `?id=${encodeURIComponent(stockId)}` : '';
    const res = await fetch(`${bridgeUrl}/api/pe_trend/cache${qs}`, { method: 'DELETE' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  }

  VT.STORAGE_KEYS = KEYS;
  VT.sanitizeWatchlistsData = sanitizeWatchlistsData;
  VT.loadTheme = loadTheme;
  VT.saveTheme = saveTheme;
  VT.loadSettings = loadSettings;
  VT.saveSettings = saveSettings;
  VT.loadToken = loadToken;
  VT.saveToken = saveToken;
  VT.loadBridgeUrl = loadBridgeUrl;
  VT.saveBridgeUrl = saveBridgeUrl;
  VT.loadWatchlists = loadWatchlists;
  VT.persistWatchlists = persistWatchlists;
  VT.saveWatchlistsRemote = saveWatchlistsRemote;
  VT.fetchCacheIndex = fetchCacheIndex;
  VT.fetchCacheBatch = fetchCacheBatch;
  VT.saveStockToDiskCache = saveStockToDiskCache;
  VT.clearDiskCache = clearDiskCache;
})(window);
