/* ==========================================================================
   watchlists-ui.js — 左側股群側邊欄、股群與名單管理中心 Modal、單股快速編輯
   ========================================================================== */
(function (root) {
  'use strict';
  const VT = (root.ValTerm = root.ValTerm || {});

  let _editingGroupId = null;
  let _selectedStockIds = new Set();
  let _parsedImportStocks = [];
  let _quickEditStockRef = null;

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function ensureSelectedGroupIds(state) {
    const groups = state.watchlists?.groups || [];
    if (!groups.length) return [];
    const validIds = new Set(groups.map(g => g.id));
    let ids = Array.isArray(state.watchlists.selectedGroupIds)
      ? [...new Set(state.watchlists.selectedGroupIds.filter(id => validIds.has(id)))]
      : [];
    if (!ids.length) {
      const fallback = validIds.has(state.watchlists.activeGroupId) ? state.watchlists.activeGroupId : groups[0].id;
      ids = [fallback];
    }
    state.watchlists.selectedGroupIds = ids;
    if (!ids.includes(state.watchlists.activeGroupId)) {
      state.watchlists.activeGroupId = ids[0];
    }
    return ids;
  }

  function getSelectedGroups(state) {
    const ids = ensureSelectedGroupIds(state);
    const idSet = new Set(ids);
    return (state.watchlists?.groups || []).filter(g => idSet.has(g.id));
  }

  function getSelectedStocks(state) {
    const selected = getSelectedGroups(state);
    const seen = new Set();
    const merged = [];
    selected.forEach(g => {
      g.stocks.forEach(s => {
        if (!seen.has(s.id)) {
          seen.add(s.id);
          merged.push(s);
        }
      });
    });
    return merged;
  }

  function getActiveGroup(state) {
    const groups = state.watchlists?.groups || [];
    const ids = ensureSelectedGroupIds(state);
    return groups.find(g => g.id === state.watchlists.activeGroupId)
      || groups.find(g => g.id === ids[0])
      || groups[0]
      || null;
  }

  function getEditingGroup(state) {
    const groups = state.watchlists?.groups || [];
    return groups.find(g => g.id === _editingGroupId) || getActiveGroup(state);
  }

  function renderSidebarGroups(state) {
    const listBox = document.getElementById('sidebar-group-checklist');
    const activePill = document.getElementById('header-active-group-pill');
    const statsEl = document.getElementById('sidebar-group-stats');
    const quickInp = document.getElementById('quick-ticker-input');
    const selectAllBtn = document.getElementById('btn-sidebar-select-all-groups');
    const groups = state.watchlists?.groups || [];
    const selectedIds = new Set(ensureSelectedGroupIds(state));
    const selectedGroups = groups.filter(g => selectedIds.has(g.id));
    const mergedStocks = getSelectedStocks(state);
    const primary = getActiveGroup(state);

    if (listBox) {
      listBox.innerHTML = groups.map(g => {
        const isChecked = selectedIds.has(g.id);
        const isPrimary = primary && g.id === primary.id;
        return `
          <div data-gid="${escapeHtml(g.id)}" class="group flex items-center justify-between gap-1.5 px-2 py-1 rounded-lg cursor-pointer transition text-[11px] border ${isChecked ? 'chip-active' : 'chip-idle'}" title="${escapeHtml(g.description || g.name)}（單擊複選，雙擊僅選此組）">
            <label class="flex items-center gap-1.5 min-w-0 flex-1 cursor-pointer pointer-events-none">
              <input type="checkbox" ${isChecked ? 'checked' : ''} tabindex="-1" class="w-3.5 h-3.5 rounded shrink-0">
              <span class="truncate">${escapeHtml(g.icon)} ${escapeHtml(g.name)}</span>
              ${isPrimary && selectedGroups.length > 1 ? '<span class="text-[9px] px-1 rounded badge-indigo shrink-0" title="快速新增將加入此股群">主</span>' : ''}
            </label>
            <div class="flex items-center gap-1 shrink-0">
              <span class="num text-[10px] opacity-80">${g.stocks.length}</span>
              <button type="button" data-only-gid="${escapeHtml(g.id)}" class="hidden group-hover:inline-block px-1 rounded text-[9px] surface-btn" title="僅選此股群">僅</button>
            </div>
          </div>
        `;
      }).join('');

      listBox.querySelectorAll('[data-gid]').forEach(row => {
        row.addEventListener('click', e => {
          const onlyBtn = e.target.closest('button[data-only-gid]');
          if (onlyBtn) {
            e.stopPropagation();
            VT.selectOnlyGroup(onlyBtn.dataset.onlyGid);
            return;
          }
          VT.toggleGroupSelection(row.dataset.gid);
        });
        row.addEventListener('dblclick', () => {
          VT.selectOnlyGroup(row.dataset.gid);
        });
      });
    }

    if (selectAllBtn) {
      const allSelected = groups.length > 0 && selectedIds.size === groups.length;
      selectAllBtn.textContent = allSelected ? '僅留主組' : '全選';
      selectAllBtn.title = allSelected ? '恢復僅選主要股群' : '一鍵全選所有股群';
    }

    if (activePill) {
      if (selectedGroups.length === 1) {
        activePill.textContent = `${selectedGroups[0].icon} ${selectedGroups[0].name} (${mergedStocks.length})`;
      } else {
        activePill.textContent = `已複選 ${selectedGroups.length} 組 (合併 ${mergedStocks.length} 檔)`;
      }
    }

    if (statsEl) {
      const twCnt = mergedStocks.filter(s => !VT.isUSStock(s.id)).length;
      const usCnt = mergedStocks.length - twCnt;
      statsEl.textContent = `TW ${twCnt} / US ${usCnt}`;
    }

    if (quickInp && primary) {
      quickInp.placeholder = selectedGroups.length > 1
        ? `加入至「${primary.name}」(主)...`
        : '加入代號 (2308, NVDA, TSM)';
    }
  }

  function renderSidebarStockList(rows, state) {
    const box = document.getElementById('sidebar-stock-list');
    const cntEl = document.getElementById('sidebar-list-count');
    if (!box) return;

    if (cntEl) cntEl.textContent = `顯示 ${rows.length} 檔`;

    if (!rows.length) {
      box.innerHTML = `
        <div class="p-6 text-center space-y-2 text-xs text-faint">
          <div>目前條件下沒有個股</div>
          <div class="text-[11px]">可在上方輸入代號快速加入，或點「🗂 管理」批次匯入名單。</div>
        </div>
      `;
      return;
    }

    box.innerHTML = rows.map(r => {
      const isSel = r.id === state.selectedStockId;
      const isUs = VT.isUSStock(r.id);
      const srcDot = r.source === 'daily'
        ? '<span class="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" title="逐日快取"></span>'
        : r.source === 'snapshot'
          ? '<span class="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0" title="基準快照"></span>'
          : r.source === 'csv'
            ? '<span class="w-1.5 h-1.5 rounded-full bg-cyan-400 shrink-0" title="CSV 匯入"></span>'
            : '<span class="w-1.5 h-1.5 rounded-full bg-slate-400 shrink-0" title="待抓取"></span>';

      const pctColor = r.pePct === null ? 'text-faint' : (r.pePct < 25 ? 'text-emerald-500' : r.pePct <= 75 ? 'text-amber-500' : 'text-rose-500');
      const noteMark = r.note ? `<span class="text-[10px] text-amber-500 ml-0.5" title="${escapeHtml(r.note)}">●</span>` : '';

      return `
        <div data-sid="${escapeHtml(r.id)}" class="sidebar-stock-row group px-3 py-2 cursor-pointer flex items-center justify-between gap-2 transition ${isSel ? 'row-active' : 'row-hover'}">
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-1.5">
              ${srcDot}
              <span class="text-[10px] px-1 rounded font-mono ${isUs ? 'badge-warn' : 'badge-accent'}">${isUs ? 'US' : 'TW'}</span>
              <span class="text-xs font-bold text-main num">${escapeHtml(r.id)}</span>
              ${noteMark}
            </div>
            <div class="text-[11px] text-muted truncate mt-0.5">${escapeHtml(r.name)}</div>
          </div>
          <div class="flex items-center gap-1 shrink-0">
            <div class="text-right num">
              <div class="text-xs font-semibold text-main">${r.latestPe !== null ? `${VT.fmtNum(r.latestPe, 1)}x` : '—'}</div>
              <div class="text-[10px] ${pctColor}">${r.pePct !== null ? `${VT.fmtNum(r.pePct, 0)}%` : '待抓'}</div>
            </div>
            <div class="row-quick-actions flex flex-col gap-0.5 ml-0.5">
              <button type="button" data-action="fetch" data-sid="${escapeHtml(r.id)}" class="px-1 rounded text-[10px] hover:bg-cyan-500/20 text-accent" title="抓取此股">⚡</button>
              <button type="button" data-action="edit" data-sid="${escapeHtml(r.id)}" class="px-1 rounded text-[10px] hover:bg-slate-500/20 text-muted" title="編輯名稱/備註">✎</button>
            </div>
          </div>
        </div>
      `;
    }).join('');

    box.querySelectorAll('.sidebar-stock-row').forEach(el => {
      el.addEventListener('click', e => {
        const btn = e.target.closest('button[data-action]');
        const sid = el.dataset.sid;
        if (btn) {
          e.stopPropagation();
          const action = btn.dataset.action;
          const stock = getSelectedStocks(state).find(s => s.id === sid);
          if (!stock) return;
          if (action === 'fetch') {
            state.selectedStockId = sid;
            VT.runBatchFetch([stock], state, { force: true });
          } else if (action === 'edit') {
            openStockEditModal(stock, state);
          }
          return;
        }
        state.selectedStockId = sid;
        VT.renderAll();
        // 窄螢幕選完自動收合抽屜
        if (root.innerWidth < 1024) {
          document.getElementById('app-sidebar')?.classList.add('collapsed');
          document.getElementById('sidebar-backdrop')?.classList.remove('open');
        }
      });
    });
  }

  /* ===================== 股群與名單管理中心 Modal ===================== */
  function openWatchlistManager(state, initialTab = 'stocks') {
    const modal = document.getElementById('watchlist-manager-modal');
    if (!modal) return;
    _editingGroupId = getActiveGroup(state)?.id || state.watchlists.groups[0]?.id;
    _selectedStockIds.clear();
    modal.classList.remove('hidden');
    switchManagerSubTab(initialTab);
    renderManagerModal(state);
  }

  function closeWatchlistManager() {
    document.getElementById('watchlist-manager-modal')?.classList.add('hidden');
    VT.renderSubIndustryChips(true);
    VT.renderAll();
  }

  function switchManagerSubTab(tabName) {
    document.querySelectorAll('.wl-subtab-btn').forEach(btn => {
      const act = btn.dataset.wltab === tabName;
      btn.className = `wl-subtab-btn px-3 py-1 rounded text-xs ${act ? 'tab-active' : 'tab-idle'}`;
    });
    document.getElementById('wl-tab-stocks')?.classList.toggle('hidden', tabName !== 'stocks');
    document.getElementById('wl-tab-import')?.classList.toggle('hidden', tabName !== 'import');
  }

  function renderManagerModal(state) {
    const groups = state.watchlists.groups;
    const g = getEditingGroup(state);
    if (!g) return;
    _editingGroupId = g.id;

    // 左欄：股群清單
    const listEl = document.getElementById('wl-group-list');
    listEl.innerHTML = groups.map((grp, idx) => {
      const act = grp.id === g.id;
      return `
        <div data-wlgid="${escapeHtml(grp.id)}" class="flex items-center justify-between gap-1 px-2.5 py-2 rounded-lg cursor-pointer transition text-xs ${act ? 'row-active border border-cyan-500/40' : 'row-hover border border-transparent'}">
          <div class="min-w-0 flex-1">
            <div class="font-semibold text-main truncate">${escapeHtml(grp.icon)} ${escapeHtml(grp.name)}</div>
            <div class="text-[10px] text-faint flex items-center gap-1.5 mt-0.5">
              <span class="num">${grp.stocks.length} 檔</span>
              <span>${grp.builtin ? '預設' : '自訂'}</span>
            </div>
          </div>
          <div class="flex flex-col gap-0.5 shrink-0">
            <button type="button" data-move="up" data-idx="${idx}" ${idx === 0 ? 'disabled' : ''} class="px-1 text-[9px] text-faint hover:text-main disabled:opacity-25">▲</button>
            <button type="button" data-move="down" data-idx="${idx}" ${idx === groups.length - 1 ? 'disabled' : ''} class="px-1 text-[9px] text-faint hover:text-main disabled:opacity-25">▼</button>
          </div>
        </div>
      `;
    }).join('');

    listEl.querySelectorAll('[data-wlgid]').forEach(el => {
      el.addEventListener('click', e => {
        const moveBtn = e.target.closest('button[data-move]');
        if (moveBtn) {
          e.stopPropagation();
          const idx = Number(moveBtn.dataset.idx);
          const swapIdx = moveBtn.dataset.move === 'up' ? idx - 1 : idx + 1;
          if (swapIdx >= 0 && swapIdx < groups.length) {
            const tmp = groups[idx];
            groups[idx] = groups[swapIdx];
            groups[swapIdx] = tmp;
            VT.saveWatchlistsState();
            renderManagerModal(state);
          }
          return;
        }
        _editingGroupId = el.dataset.wlgid;
        _selectedStockIds.clear();
        renderManagerModal(state);
      });
    });

    // 右欄：群組資訊
    document.getElementById('wl-edit-icon').value = g.icon || '⭐';
    document.getElementById('wl-edit-name').value = g.name;
    document.getElementById('wl-edit-desc').value = g.description || '';
    const typeBadge = document.getElementById('wl-edit-type-badge');
    typeBadge.textContent = g.builtin ? '內建預設 (可自由編輯)' : '自訂股群';
    typeBadge.className = `text-[10px] px-2 py-0.5 rounded shrink-0 ${g.builtin ? 'badge-indigo' : 'badge-accent'}`;
    document.getElementById('wl-stock-count').textContent = String(g.stocks.length);

    // 批次目標股群下拉
    const targetSel = document.getElementById('wl-batch-target-group');
    const others = groups.filter(x => x.id !== g.id);
    targetSel.innerHTML = others.length
      ? others.map(x => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.icon)} ${escapeHtml(x.name)}</option>`).join('')
      : '<option value="">(尚無其他股群)</option>';

    // 標的表格
    const tbody = document.getElementById('wl-stocks-tbody');
    if (!g.stocks.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="px-4 py-10 text-center text-faint">此股群目前為空，請切換至「📥 批次匯入名單」或從其他股群複製標的過來。</td></tr>';
    } else {
      tbody.innerHTML = g.stocks.map(s => {
        const isUs = VT.isUSStock(s.id);
        const checked = _selectedStockIds.has(s.id);
        return `
          <tr data-sid="${escapeHtml(s.id)}" class="row-hover">
            <td class="px-3 py-1.5"><input type="checkbox" class="wl-row-chk w-3.5 h-3.5 rounded" data-sid="${escapeHtml(s.id)}" ${checked ? 'checked' : ''}></td>
            <td class="px-2 py-1.5 font-bold text-accent num whitespace-nowrap">${escapeHtml(s.id)}</td>
            <td class="px-2 py-1.5"><span class="text-[10px] px-1 rounded font-mono ${isUs ? 'badge-warn' : 'badge-accent'}">${isUs ? 'US' : 'TW'}</span></td>
            <td class="px-2 py-1.5"><input type="text" data-field="name" data-sid="${escapeHtml(s.id)}" value="${escapeHtml(s.name)}" class="wl-inline-inp surface-input w-full rounded px-1.5 py-1 text-xs"></td>
            <td class="px-2 py-1.5"><input type="text" data-field="sub" data-sid="${escapeHtml(s.id)}" value="${escapeHtml(s.sub)}" class="wl-inline-inp surface-input w-full rounded px-1.5 py-1 text-xs"></td>
            <td class="px-2 py-1.5"><input type="text" data-field="note" data-sid="${escapeHtml(s.id)}" value="${escapeHtml(s.note || '')}" placeholder="備註..." class="wl-inline-inp surface-input w-full rounded px-1.5 py-1 text-xs"></td>
            <td class="px-2 py-1.5 text-center"><button type="button" data-del-sid="${escapeHtml(s.id)}" class="px-1.5 py-0.5 rounded hover:bg-rose-500/20 text-faint hover:text-rose-500">✕</button></td>
          </tr>
        `;
      }).join('');

      tbody.querySelectorAll('.wl-row-chk').forEach(chk => {
        chk.addEventListener('change', () => {
          if (chk.checked) _selectedStockIds.add(chk.dataset.sid);
          else _selectedStockIds.delete(chk.dataset.sid);
          syncBatchButtons(g);
        });
      });

      tbody.querySelectorAll('.wl-inline-inp').forEach(inp => {
        inp.addEventListener('change', () => {
          const item = g.stocks.find(x => x.id === inp.dataset.sid);
          if (!item) return;
          item[inp.dataset.field] = inp.value.trim();
          if (inp.dataset.field === 'name' && item.name) item.needsInfo = false;
          VT.saveWatchlistsState();
        });
      });

      tbody.querySelectorAll('[data-del-sid]').forEach(btn => {
        btn.addEventListener('click', () => {
          const sid = btn.dataset.delSid;
          g.stocks = g.stocks.filter(x => x.id !== sid);
          _selectedStockIds.delete(sid);
          VT.saveWatchlistsState();
          renderManagerModal(state);
        });
      });
    }

    syncBatchButtons(g);
  }

  function syncBatchButtons(g) {
    const cnt = _selectedStockIds.size;
    const allChk = document.getElementById('wl-select-all');
    const selLabel = document.getElementById('wl-selected-count');
    const btnCopy = document.getElementById('btn-wl-batch-copy');
    const btnMove = document.getElementById('btn-wl-batch-move');
    const btnRem = document.getElementById('btn-wl-batch-remove');
    const hasTarget = Boolean(document.getElementById('wl-batch-target-group')?.value);

    if (selLabel) selLabel.textContent = `已選 ${cnt} 檔`;
    if (allChk) allChk.checked = g.stocks.length > 0 && cnt === g.stocks.length;
    if (btnCopy) btnCopy.disabled = cnt === 0 || !hasTarget;
    if (btnMove) btnMove.disabled = cnt === 0 || !hasTarget;
    if (btnRem) btnRem.disabled = cnt === 0;
  }

  function createNewGroup(state, customName = null, initialStocks = []) {
    const id = `custom_${Date.now()}_${Math.floor(Math.random() * 1000)}`;
    const newGrp = {
      id,
      name: customName || `自訂股群 ${state.watchlists.groups.filter(g => !g.builtin).length + 1}`,
      icon: '⭐',
      builtin: false,
      description: '台美股自訂觀察清單',
      stocks: initialStocks.map(VT.normalizeStockItem),
    };
    state.watchlists.groups.push(newGrp);
    state.watchlists.activeGroupId = id;
    state.watchlists.selectedGroupIds = [id];
    _editingGroupId = id;
    VT.saveWatchlistsState();
    return newGrp;
  }

  /* ===================== 單股快速編輯 Modal ===================== */
  function openStockEditModal(stock, state) {
    const modal = document.getElementById('stock-edit-modal');
    if (!modal || !stock) return;
    _quickEditStockRef = stock;
    document.getElementById('se-modal-title').textContent = `編輯 ${stock.id}（${VT.isUSStock(stock.id) ? '美股' : '台股'}）`;
    document.getElementById('se-input-name').value = stock.name || '';
    document.getElementById('se-input-sub').value = stock.sub || '';
    document.getElementById('se-input-note').value = stock.note || '';

    const active = getActiveGroup(state);
    const others = state.watchlists.groups.filter(g => !active || g.id !== active.id);
    const box = document.getElementById('se-copy-groups');
    box.innerHTML = others.length
      ? others.map(g => {
          const already = g.stocks.some(s => s.id === stock.id);
          return `
            <label class="flex items-center justify-between gap-2 text-xs text-sub cursor-pointer py-0.5">
              <span class="flex items-center gap-2">
                <input type="checkbox" class="se-copy-chk w-3.5 h-3.5 rounded" value="${escapeHtml(g.id)}" ${already ? 'checked disabled' : ''}>
                <span>${escapeHtml(g.icon)} ${escapeHtml(g.name)}</span>
              </span>
              ${already ? '<span class="text-[10px] text-faint">已包含</span>' : ''}
            </label>
          `;
        }).join('')
      : '<div class="text-[11px] text-faint">無其他股群可複製</div>';

    modal.classList.remove('hidden');
  }

  function closeStockEditModal() {
    document.getElementById('stock-edit-modal')?.classList.add('hidden');
    _quickEditStockRef = null;
  }

  function updateImportPreview(state) {
    const raw = document.getElementById('wl-import-textarea')?.value || '';
    const parsed = VT.parseStockListText(raw, state.infoCache);
    _parsedImportStocks = parsed;
    document.getElementById('wl-import-parse-count').textContent = `已辨識 ${parsed.length} 檔`;
    document.getElementById('btn-wl-confirm-import').disabled = !parsed.length;
    const preview = document.getElementById('wl-import-preview');
    preview.innerHTML = parsed.length
      ? parsed.map(s => {
          const isUs = VT.isUSStock(s.id);
          return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded surface-card text-[11px]"><span class="text-[9px] px-1 rounded font-mono ${isUs ? 'badge-warn' : 'badge-accent'}">${isUs ? 'US' : 'TW'}</span><span class="num font-bold text-main">${escapeHtml(s.id)}</span><span class="text-muted">${escapeHtml(s.needsInfo && !isUs ? '自動補名' : s.name)}</span></span>`;
        }).join('')
      : '尚未輸入名單...';
  }

  function initWatchlistsUI(state) {
    // 側邊欄全選 / 僅留主組
    document.getElementById('btn-sidebar-select-all-groups')?.addEventListener('click', () => {
      const groups = state.watchlists?.groups || [];
      const selectedIds = ensureSelectedGroupIds(state);
      if (selectedIds.length === groups.length && groups.length > 1) {
        VT.selectOnlyGroup(state.watchlists.activeGroupId || groups[0].id);
      } else {
        VT.selectAllGroups();
      }
    });

    // 快速新增股群
    document.getElementById('btn-sidebar-new-group')?.addEventListener('click', () => {
      const grp = createNewGroup(state);
      openWatchlistManager(state, 'stocks');
      VT.showToast(`已建立新股群「${grp.name}」`, 'success');
    });

    document.getElementById('btn-open-watchlist-manager')?.addEventListener('click', () => {
      openWatchlistManager(state, 'stocks');
    });

    document.getElementById('btn-close-wl-modal')?.addEventListener('click', closeWatchlistManager);
    document.getElementById('btn-wl-done')?.addEventListener('click', closeWatchlistManager);

    document.querySelectorAll('.wl-subtab-btn').forEach(btn => {
      btn.addEventListener('click', () => switchManagerSubTab(btn.dataset.wltab));
    });

    document.getElementById('btn-wl-create-group')?.addEventListener('click', () => {
      const grp = createNewGroup(state);
      _selectedStockIds.clear();
      renderManagerModal(state);
      document.getElementById('wl-edit-name')?.focus();
      VT.showToast(`已新增「${grp.name}」`, 'success');
    });

    document.getElementById('btn-wl-save-meta')?.addEventListener('click', () => {
      const g = getEditingGroup(state);
      if (!g) return;
      g.icon = document.getElementById('wl-edit-icon').value || '⭐';
      g.name = document.getElementById('wl-edit-name').value.trim() || g.name;
      g.description = document.getElementById('wl-edit-desc').value.trim();
      VT.saveWatchlistsState();
      renderManagerModal(state);
      renderSidebarGroups(state);
      VT.showToast('已更新股群資訊', 'success');
    });

    document.getElementById('btn-wl-dup-group')?.addEventListener('click', () => {
      const g = getEditingGroup(state);
      if (!g) return;
      const copy = createNewGroup(state, `${g.name} (副本)`, g.stocks.map(s => ({ ...s })));
      copy.icon = g.icon;
      copy.description = g.description;
      VT.saveWatchlistsState();
      _selectedStockIds.clear();
      renderManagerModal(state);
      VT.showToast(`已複製為「${copy.name}」`, 'success');
    });

    document.getElementById('btn-wl-del-group')?.addEventListener('click', () => {
      const g = getEditingGroup(state);
      if (!g) return;
      if (state.watchlists.groups.length <= 1) {
        return VT.showToast('至少需保留一個股群', 'warn');
      }
      if (!confirm(`確定要刪除股群「${g.name}」嗎？（此動作不會刪除磁碟快取資料）`)) return;
      state.watchlists.groups = state.watchlists.groups.filter(x => x.id !== g.id);
      ensureSelectedGroupIds(state);
      _editingGroupId = state.watchlists.activeGroupId;
      _selectedStockIds.clear();
      VT.saveWatchlistsState();
      renderManagerModal(state);
      VT.showToast(`已刪除股群「${g.name}」`, 'info');
    });

    document.getElementById('btn-wl-restore-defaults')?.addEventListener('click', () => {
      if (!confirm('將還原 4 組內建預設股群為原始清單（您自建的股群會完整保留），確定繼續？')) return;
      const customGroups = state.watchlists.groups.filter(g => !g.builtin);
      state.watchlists.groups = [...VT.buildBuiltinGroups(), ...customGroups];
      ensureSelectedGroupIds(state);
      _editingGroupId = state.watchlists.activeGroupId;
      _selectedStockIds.clear();
      VT.saveWatchlistsState();
      renderManagerModal(state);
      VT.showToast('已還原內建 4 組預設股群（自訂股群已保留）', 'success');
    });

    document.getElementById('btn-wl-export-csv')?.addEventListener('click', () => {
      const g = getEditingGroup(state);
      const res = VT.exportWatchlistCSV(g);
      if (res.ok) VT.showToast(`已匯出「${g.name}」(${res.count} 檔)`, 'success');
      else VT.showToast(res.msg, 'warn');
    });

    document.getElementById('btn-wl-export-json')?.addEventListener('click', () => {
      VT.downloadFile(
        `watchlists_backup_${new Date().toISOString().slice(0, 10)}.json`,
        JSON.stringify(state.watchlists, null, 2),
        'application/json;charset=utf-8;'
      );
      VT.showToast('已匯出全部股群 JSON 備份', 'success');
    });

    document.getElementById('wl-import-json-input')?.addEventListener('change', e => {
      const file = e.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = ev => {
        try {
          const parsed = JSON.parse(String(ev.target.result));
          const clean = VT.sanitizeWatchlistsData(parsed);
          if (!clean) throw new Error('JSON 結構不符');
          state.watchlists = clean;
          _editingGroupId = clean.activeGroupId;
          _selectedStockIds.clear();
          VT.saveWatchlistsState();
          renderManagerModal(state);
          VT.showToast(`已還原 ${clean.groups.length} 個股群`, 'success');
        } catch (err) {
          VT.showToast(`JSON 匯入失敗：${err.message}`, 'error');
        }
      };
      reader.readAsText(file, 'utf-8');
      e.target.value = '';
    });

    // 全選與批次複製／搬移／移除
    document.getElementById('wl-select-all')?.addEventListener('change', e => {
      const g = getEditingGroup(state);
      if (!g) return;
      if (e.target.checked) g.stocks.forEach(s => _selectedStockIds.add(s.id));
      else _selectedStockIds.clear();
      renderManagerModal(state);
    });

    const handleBatchTransfer = (removeFromSource) => {
      const g = getEditingGroup(state);
      const targetId = document.getElementById('wl-batch-target-group')?.value;
      const target = state.watchlists.groups.find(x => x.id === targetId);
      if (!g || !target || !_selectedStockIds.size) return;
      const exist = new Set(target.stocks.map(s => s.id));
      let added = 0;
      g.stocks.forEach(s => {
        if (_selectedStockIds.has(s.id) && !exist.has(s.id)) {
          target.stocks.push({ ...s });
          exist.add(s.id);
          added++;
        }
      });
      if (removeFromSource) {
        g.stocks = g.stocks.filter(s => !_selectedStockIds.has(s.id));
      }
      _selectedStockIds.clear();
      VT.saveWatchlistsState();
      renderManagerModal(state);
      VT.showToast(`已${removeFromSource ? '搬移' : '複製'} ${added} 檔至「${target.name}」`, 'success');
    };

    document.getElementById('btn-wl-batch-copy')?.addEventListener('click', () => handleBatchTransfer(false));
    document.getElementById('btn-wl-batch-move')?.addEventListener('click', () => handleBatchTransfer(true));
    document.getElementById('btn-wl-batch-remove')?.addEventListener('click', () => {
      const g = getEditingGroup(state);
      if (!g || !_selectedStockIds.size) return;
      const cnt = _selectedStockIds.size;
      g.stocks = g.stocks.filter(s => !_selectedStockIds.has(s.id));
      _selectedStockIds.clear();
      VT.saveWatchlistsState();
      renderManagerModal(state);
      VT.showToast(`已從「${g.name}」移除 ${cnt} 檔`, 'info');
    });

    // 批次匯入名單子分頁
    document.getElementById('wl-import-textarea')?.addEventListener('input', () => updateImportPreview(state));
    document.getElementById('btn-wl-fill-sample')?.addEventListener('click', () => {
      document.getElementById('wl-import-textarea').value = '2330, 台積電, 晶圓代工, 核心持股\n2308, 台達電, 電子零組件\nNVDA, 輝達 NVIDIA, 美股 AI晶片/GPU\nAAPL MSFT AVGO TSM PLTR';
      updateImportPreview(state);
    });
    document.getElementById('btn-download-template')?.addEventListener('click', () => {
      VT.downloadFile(
        'stock_list_template.csv',
        '代號,名稱,次產業,備註\n2330,台積電,晶圓代工,核心持股\n2308,台達電,電子零組件,\nNVDA,輝達 NVIDIA,美股 AI晶片/GPU,\nAAPL,蘋果 Apple,美股 消費電子,\nTSM,,,\n'
      );
      VT.showToast('已下載台美股混合範本 CSV', 'success');
    });
    document.getElementById('wl-import-file-input')?.addEventListener('change', e => {
      const file = e.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = ev => {
        document.getElementById('wl-import-textarea').value = VT.decodeTextBuffer(ev.target.result);
        updateImportPreview(state);
        VT.showToast(`已讀取「${file.name}」`, 'info');
      };
      reader.readAsArrayBuffer(file);
      e.target.value = '';
    });
    document.querySelectorAll('input[name="wl-import-mode"]').forEach(r => {
      r.addEventListener('change', () => {
        const isNew = document.querySelector('input[name="wl-import-mode"]:checked')?.value === 'new_group';
        document.getElementById('wl-import-new-name')?.classList.toggle('hidden', !isNew);
      });
    });

    document.getElementById('btn-wl-confirm-import')?.addEventListener('click', () => {
      if (!_parsedImportStocks.length) return;
      const mode = document.querySelector('input[name="wl-import-mode"]:checked')?.value || 'append';
      const autoFetch = Boolean(document.getElementById('wl-import-autofetch')?.checked);
      let targetGroup = getEditingGroup(state);

      if (mode === 'new_group') {
        const name = document.getElementById('wl-import-new-name').value.trim() || `匯入股群 ${new Date().toLocaleDateString('zh-TW')}`;
        targetGroup = createNewGroup(state, name, _parsedImportStocks.map(s => ({ ...s })));
      } else if (mode === 'replace' && targetGroup) {
        targetGroup.stocks = _parsedImportStocks.map(s => ({ ...s }));
      } else if (targetGroup) {
        const exist = new Set(targetGroup.stocks.map(s => s.id));
        _parsedImportStocks.forEach(s => {
          if (!exist.has(s.id)) {
            targetGroup.stocks.push({ ...s });
            exist.add(s.id);
          }
        });
      }

      const importedCopy = [..._parsedImportStocks];
      document.getElementById('wl-import-textarea').value = '';
      updateImportPreview(state);
      VT.saveWatchlistsState();
      renderManagerModal(state);
      switchManagerSubTab('stocks');
      VT.showToast(`已匯入 ${importedCopy.length} 檔至「${targetGroup.name}」`, 'success');

      if (autoFetch) {
        state.watchlists.activeGroupId = targetGroup.id;
        state.watchlists.selectedGroupIds = [targetGroup.id];
        closeWatchlistManager();
        VT.runBatchFetch(targetGroup.stocks, state, { force: false });
      }
    });

    // 單股快速編輯 Modal
    document.getElementById('btn-se-close')?.addEventListener('click', closeStockEditModal);
    document.getElementById('btn-se-cancel')?.addEventListener('click', closeStockEditModal);
    document.getElementById('btn-se-save')?.addEventListener('click', () => {
      if (!_quickEditStockRef) return;
      const savedId = _quickEditStockRef.id;
      const nextName = document.getElementById('se-input-name').value.trim() || savedId;
      const nextSub = document.getElementById('se-input-sub').value.trim() || '自訂匯入';
      const nextNote = document.getElementById('se-input-note').value.trim();

      // 同步更新目前勾選的所有股群中同代號個股
      getSelectedGroups(state).forEach(g => {
        const hit = g.stocks.find(s => s.id === savedId);
        if (hit) {
          hit.name = nextName;
          hit.sub = nextSub;
          hit.note = nextNote;
          hit.needsInfo = false;
        }
      });
      _quickEditStockRef.name = nextName;
      _quickEditStockRef.sub = nextSub;
      _quickEditStockRef.note = nextNote;
      _quickEditStockRef.needsInfo = false;

      let copied = 0;
      document.querySelectorAll('.se-copy-chk:checked:not(:disabled)').forEach(chk => {
        const g = state.watchlists.groups.find(x => x.id === chk.value);
        if (g && !g.stocks.some(s => s.id === savedId)) {
          g.stocks.push({ ..._quickEditStockRef });
          copied++;
        }
      });

      VT.saveWatchlistsState();
      closeStockEditModal();
      VT.renderSubIndustryChips(false);
      VT.renderAll();
      VT.showToast(`已儲存 ${savedId} 資訊${copied ? `並複製至 ${copied} 個股群` : ''}`, 'success');
    });
  }

  VT.ensureSelectedGroupIds = ensureSelectedGroupIds;
  VT.getSelectedGroups = getSelectedGroups;
  VT.getSelectedStocks = getSelectedStocks;
  VT.getActiveGroup = getActiveGroup;
  VT.renderSidebarGroups = renderSidebarGroups;
  VT.renderSidebarStockList = renderSidebarStockList;
  VT.openWatchlistManager = openWatchlistManager;
  VT.openStockEditModal = openStockEditModal;
  VT.initWatchlistsUI = initWatchlistsUI;
})(window);
