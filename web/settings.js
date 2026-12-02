const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );

const KIND_LABELS = {
  light: '灯光',
  cover: '窗帘',
  climate: '空调',
  humidifier: '加湿器',
  switch: '插座/开关',
  camera: '摄像机',
  speaker: '音箱',
  router: '路由器',
  sensor: '传感器',
};

export function createMijiaSettings({ rooms, icon, onSaved, onNotice, onActivity, onPickAnchor }) {
  const dialog = $('mijia-settings');
  const listEl = $('settings-list');
  const statusEl = $('settings-status');
  const summaryEl = $('settings-summary');
  const queryEl = $('settings-query');
  const filterEl = $('settings-filter');
  const syncBtn = $('settings-sync');
  const saveBtn = $('settings-save');
  const cancelBtn = $('settings-cancel');

  let items = [];
  let roomOptions = rooms;
  let syncedAt = 0;
  let busy = false;
  let opener = null;
  let pickingKey = null;

  function setStatus(text, isErr = false) {
    statusEl.textContent = text || '';
    statusEl.className = 'settings-status' + (isErr ? ' err' : '');
  }

  function sortItems(list) {
    return [...list].sort((a, b) => {
      const score = (x) => (x.enabled ? 0 : x.supported ? (x.online ? 1 : 2) : 3);
      const diff = score(a) - score(b);
      if (diff) return diff;
      return `${a.mijia_room}|${a.default_name}`.localeCompare(`${b.mijia_room}|${b.default_name}`, 'zh-CN');
    });
  }

  function applyServerSettings(payload, preserveEdits = false) {
    const edits = preserveEdits
      ? new Map(items.filter((x) => x.supported).map((x) => [x.key, x]))
      : null;
    if (Array.isArray(payload?.rooms) && payload.rooms.length) roomOptions = payload.rooms;
    syncedAt = payload?.synced_at || 0;
    items = sortItems(
      (payload?.items || []).map((raw) => {
        const prev = edits?.get(raw.key);
        if (!raw.supported) return { ...raw };
        return {
          ...raw,
          enabled: prev ? prev.enabled : !!raw.enabled,
          mapped_name: prev ? prev.mapped_name : raw.mapped_name || raw.default_name,
          mapped_room: prev ? prev.mapped_room : raw.mapped_room || roomOptions[0]?.id || 'living',
          mapped_kind: prev ? prev.mapped_kind : raw.mapped_kind || raw.kind,
          mapped_pin: prev
            ? prev.mapped_pin
            : typeof raw.mapped_pin === 'boolean'
              ? raw.mapped_pin
              : raw.kind !== 'sensor',
          mapped_anchor: prev
            ? prev.mapped_anchor
            : Array.isArray(raw.mapped_anchor)
              ? [...raw.mapped_anchor]
              : null,
        };
      }),
    );
    updateSummary();
    renderList();
  }

  function updateSummary() {
    const usable = items.filter((x) => x.supported);
    const enabled = usable.filter((x) => x.enabled);
    const online = usable.filter((x) => x.online);
    const stamp = syncedAt
      ? ' · 目录同步于 ' + new Date(syncedAt * 1000).toLocaleTimeString('zh-CN', { hour12: false })
      : '';
    summaryEl.textContent = `已启用 ${enabled.length} / 可用 ${usable.length} 项（在线 ${online.length}）${stamp}`;
  }

  function filteredItems() {
    const q = queryEl.value.trim().toLowerCase();
    const mode = filterEl.value;
    return items.filter((item) => {
      if (mode === 'usable' && !item.supported) return false;
      if (mode === 'online' && (!item.supported || !item.online)) return false;
      if (mode === 'enabled' && !item.enabled) return false;
      if (!q) return true;
      return [
        item.default_name,
        item.device_name,
        item.mapped_name,
        item.model,
        item.mijia_room,
        item.home,
      ].some((s) => String(s || '').toLowerCase().includes(q));
    });
  }

  function groupItems(list) {
    const map = new Map();
    for (const item of list) {
      let g = map.get(item.did);
      if (!g) {
        g = {
          did: item.did,
          device_name: item.device_name || item.default_name || item.did,
          model: item.model || '',
          home: item.home || '',
          mijia_room: item.mijia_room || '',
          online: !!item.online,
          device_note: item.device_note || '',
          items: [],
        };
        map.set(item.did, g);
      }
      g.online = g.online || !!item.online;
      if (!g.device_note && item.device_note) g.device_note = item.device_note;
      g.items.push(item);
    }
    const groups = [...map.values()];
    for (const g of groups) {
      g.items.sort((a, b) => {
        if (!!a.supported !== !!b.supported) return a.supported ? -1 : 1;
        const ak = a.kind === 'sensor' ? 1 : 0;
        const bk = b.kind === 'sensor' ? 1 : 0;
        if (ak !== bk) return ak - bk;
        return String(a.default_name || '').localeCompare(String(b.default_name || ''), 'zh-CN');
      });
    }
    const groupScore = (g) => {
      if (g.items.some((x) => x.enabled)) return 0;
      if (g.items.some((x) => x.supported && x.online)) return 1;
      if (g.items.some((x) => x.supported)) return 2;
      return 3;
    };
    return groups.sort((a, b) => {
      const diff = groupScore(a) - groupScore(b);
      if (diff) return diff;
      return `${a.mijia_room}|${a.device_name}`.localeCompare(`${b.mijia_room}|${b.device_name}`, 'zh-CN');
    });
  }

  function renderList() {
    const visible = filteredItems();
    if (!visible.length) {
      listEl.innerHTML = '<p class="settings-empty">没有符合条件的米家设备。</p>';
      return;
    }
    const groups = groupItems(visible);
    listEl.innerHTML = groups
      .map((group) => {
        const statusDot = `<span class="setting-dot ${group.online ? 'on' : 'off'}"></span>${group.online ? '在线' : '离线'}`;
        const place =
          group.home && group.home !== group.mijia_room
            ? `${group.home} · ${group.mijia_room}`
            : group.mijia_room;
        const supportedInGroup = items.filter((x) => x.did === group.did && x.supported);
        const sharedRooms = new Set(supportedInGroup.map((x) => x.mapped_room));
        const sharedRoom = sharedRooms.size === 1 ? [...sharedRooms][0] : '';
        const batchRoomSelect = supportedInGroup.length
          ? `<select class="group-room" data-did="${esc(group.did)}" aria-label="整组设置${esc(group.device_name)}房间">` +
            (!sharedRoom ? '<option value="" selected disabled>混合房间</option>' : '') +
            roomOptions
              .map(
                (r) =>
                  `<option value="${esc(r.id)}"${r.id === sharedRoom ? ' selected' : ''}>${esc(r.name)}</option>`,
              )
              .join('') +
            `</select>`
          : '';
        const rowsHtml = group.items
          .map((item) => {
            if (!item.supported) {
              return (
                `<div class="setting-row unsupported">` +
                `<div class="setting-meta">` +
                `<strong>${esc(item.default_name)}</strong>` +
                `<small>${esc(item.reason || '暂不支持')}</small>` +
                `</div></div>`
              );
            }
            const roomSelect = roomOptions
              .map(
                (r) =>
                  `<option value="${esc(r.id)}"${r.id === item.mapped_room ? ' selected' : ''}>${esc(r.name)}</option>`,
              )
              .join('');
            const kindControl =
              item.allowed_kinds.length > 1
                ? `<select class="setting-kind" data-key="${esc(item.key)}" aria-label="选择${esc(item.default_name)}在沙盘中的类型">` +
                  item.allowed_kinds
                    .map(
                      (k) =>
                        `<option value="${esc(k)}"${k === item.mapped_kind ? ' selected' : ''}>${esc(KIND_LABELS[k] || k)}</option>`,
                    )
                    .join('') +
                  `</select>`
                : `<span class="setting-kind-badge">${esc(KIND_LABELS[item.mapped_kind] || item.mapped_kind)}</span>`;
            const capList = item.cap_labels || [];
            const fullCaps = capList.join(' · ');
            const shortCaps =
              capList.length > 8 ? capList.slice(0, 8).join(' · ') + ` … 等共 ${capList.length} 项` : fullCaps;
            const pinPressed = item.mapped_pin ? 'true' : 'false';
            const hasAnchor = Array.isArray(item.mapped_anchor) && item.mapped_anchor.length === 3;
            const anchorText = hasAnchor ? '已定锚' : '设锚点';
            const anchorTitle = hasAnchor
              ? `已定 3D 锚点 (${item.mapped_anchor.map((n) => Number(n).toFixed(2)).join(', ')})，点击重设`
              : '在 3D 沙盘上点选标签锚点';
            return (
              `<div class="setting-row" data-key="${esc(item.key)}" data-did="${esc(item.did)}" data-enabled="${item.enabled}">` +
              `<label class="setting-check" title="勾选以映射到主页面菜单">` +
              `<input type="checkbox" class="setting-toggle" data-key="${esc(item.key)}"${item.enabled ? ' checked' : ''} aria-label="启用${esc(item.default_name)}" />` +
              `</label>` +
              `<div class="setting-body">` +
              `<div class="setting-fields">` +
              `<input type="text" class="setting-name" data-key="${esc(item.key)}" maxlength="60" value="${esc(item.mapped_name)}" placeholder="主页面显示名称" aria-label="${esc(item.default_name)}显示名称" />` +
              `<select class="setting-room" data-key="${esc(item.key)}" aria-label="${esc(item.default_name)}所属房间">${roomSelect}</select>` +
              kindControl +
              `<button type="button" class="setting-pin" data-key="${esc(item.key)}" aria-pressed="${pinPressed}" title="是否在 3D 沙盘显示该设备标签" aria-label="沙盘标签开关 ${esc(item.default_name)}">${icon('pin')}<span>标签</span></button>` +
              `<button type="button" class="setting-anchor${hasAnchor ? ' has-anchor' : ''}" data-key="${esc(item.key)}" title="${esc(anchorTitle)}" aria-label="设置${esc(item.default_name)}沙盘锚点">${anchorText}</button>` +
              (hasAnchor
                ? `<button type="button" class="setting-anchor-clear" data-key="${esc(item.key)}" title="恢复默认锚点" aria-label="恢复${esc(item.default_name)}默认锚点">↺</button>`
                : '') +
              `</div>` +
              (shortCaps ? `<small class="setting-sub" title="${esc(fullCaps)}">${esc(shortCaps)}</small>` : '') +
              `</div></div>`
            );
          })
          .join('');
        return (
          `<section class="setting-group" data-did="${esc(group.did)}">` +
          `<div class="setting-group-head">` +
          `<div class="setting-group-title">` +
          `<strong>${esc(group.device_name)}</strong>` +
          `<small>${statusDot} · ${esc(place)}${group.model ? ` · <code>${esc(group.model)}</code>` : ''}` +
          (group.device_note ? ` · <span class="setting-note">${esc(group.device_note)}</span>` : '') +
          `</small>` +
          `</div>` +
          batchRoomSelect +
          `</div>` +
          `<div class="setting-group-rows">${rowsHtml}</div>` +
          `</section>`
        );
      })
      .join('');
  }

  function setBusy(next) {
    busy = next;
    syncBtn.disabled = next;
    saveBtn.disabled = next;
    cancelBtn.disabled = next;
  }

  async function load() {
    setBusy(true);
    setStatus('正在读取米家设备目录…');
    try {
      const res = await fetch('/api/mijia/settings', { cache: 'no-store' });
      if (res.status === 401) {
        location.reload();
        return;
      }
      const body = await res.json();
      if (!res.ok) throw Error(body.error || '读取米家设置失败');
      applyServerSettings(body, false);
      setStatus('');
    } catch (err) {
      setStatus(err.message || '读取米家设置失败', true);
    } finally {
      setBusy(false);
    }
  }

  async function syncDevices() {
    if (busy) return;
    setBusy(true);
    setStatus('正在从米家云端同步设备与规格…');
    try {
      const res = await fetch('/api/mijia/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
        body: '{}',
      });
      if (res.status === 401) {
        location.reload();
        return;
      }
      const body = await res.json();
      if (!res.ok) throw Error(body.error || '同步米家设备失败');
      applyServerSettings(body, true);
      const count = new Set(items.map((x) => x.did)).size;
      setStatus(`已同步米家设备（共 ${count} 台），勾选后点击“保存并生效”即可显示在主面板。`);
    } catch (err) {
      setStatus(err.message || '同步米家设备失败', true);
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (busy) return;
    const enabled = items.filter((x) => x.supported && x.enabled);
    for (const item of enabled) {
      const name = String(item.mapped_name || '').trim();
      if (!name || name.length > 60) {
        setStatus(`“${item.default_name}” 的显示名称不能为空且不超过 60 字`, true);
        return;
      }
    }
    setBusy(true);
    setStatus('正在保存并应用设备映射…');
    try {
      const payload = enabled.map((item) => ({
        key: item.key,
        enabled: true,
        name: String(item.mapped_name).trim(),
        room: item.mapped_room,
        kind: item.mapped_kind,
        pin: Boolean(item.mapped_pin),
        anchor: Array.isArray(item.mapped_anchor) ? item.mapped_anchor : null,
      }));
      const res = await fetch('/api/mijia/mappings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
        body: JSON.stringify({ items: payload }),
      });
      if (res.status === 401) {
        location.reload();
        return;
      }
      const body = await res.json();
      if (!res.ok) throw Error(body.error || '保存设备映射失败');
      applyServerSettings(body.settings, false);
      dialog.close();
      onNotice?.(`已保存 ${body.count} 项设备映射`);
      await onSaved?.();
    } catch (err) {
      setStatus(err.message || '保存设备映射失败', true);
    } finally {
      setBusy(false);
    }
  }

  listEl.addEventListener('change', (e) => {
    if (e.target.classList.contains('group-room')) {
      const did = e.target.dataset.did;
      const room = e.target.value;
      if (!did || !room) return;
      for (const item of items) {
        if (item.did === did && item.supported) item.mapped_room = room;
      }
      const groupEl = e.target.closest('.setting-group');
      groupEl?.querySelectorAll('.setting-room').forEach((sel) => {
        sel.value = room;
      });
      return;
    }
    const key = e.target.dataset.key;
    if (!key) return;
    const item = items.find((x) => x.key === key);
    if (!item) return;
    if (e.target.classList.contains('setting-toggle')) {
      item.enabled = e.target.checked;
      e.target.closest('.setting-row')?.setAttribute('data-enabled', String(item.enabled));
      updateSummary();
    } else if (e.target.classList.contains('setting-room')) {
      item.mapped_room = e.target.value;
      const groupEl = e.target.closest('.setting-group');
      const batchSel = groupEl?.querySelector('.group-room');
      if (batchSel) {
        const roomsInGroup = new Set(items.filter((x) => x.did === item.did && x.supported).map((x) => x.mapped_room));
        const shared = roomsInGroup.size === 1 ? [...roomsInGroup][0] : '';
        if (shared) {
          batchSel.querySelector('option[value=""]')?.remove();
          batchSel.value = shared;
        } else {
          if (!batchSel.querySelector('option[value=""]')) {
            const opt = document.createElement('option');
            opt.value = '';
            opt.textContent = '混合房间';
            opt.disabled = true;
            batchSel.prepend(opt);
          }
          batchSel.value = '';
        }
      }
    } else if (e.target.classList.contains('setting-kind')) {
      item.mapped_kind = e.target.value;
    }
  });

  listEl.addEventListener('input', (e) => {
    if (!e.target.classList.contains('setting-name')) return;
    const item = items.find((x) => x.key === e.target.dataset.key);
    if (item) item.mapped_name = e.target.value;
  });

  listEl.addEventListener('click', (e) => {
    const pinBtn = e.target.closest('.setting-pin');
    if (pinBtn) {
      const item = items.find((x) => x.key === pinBtn.dataset.key);
      if (!item) return;
      item.mapped_pin = !item.mapped_pin;
      pinBtn.setAttribute('aria-pressed', String(item.mapped_pin));
      if (item.mapped_pin && !item.enabled) {
        item.enabled = true;
        const row = pinBtn.closest('.setting-row');
        row?.setAttribute('data-enabled', 'true');
        const toggle = row?.querySelector('.setting-toggle');
        if (toggle) toggle.checked = true;
        updateSummary();
      }
      return;
    }

    const clearBtn = e.target.closest('.setting-anchor-clear');
    if (clearBtn) {
      const item = items.find((x) => x.key === clearBtn.dataset.key);
      if (!item) return;
      item.mapped_anchor = null;
      renderList();
      setStatus(`已清除「${item.mapped_name || item.default_name}」自定义锚点，点击“保存并生效”应用。`);
      return;
    }

    const anchorBtn = e.target.closest('.setting-anchor');
    if (anchorBtn) {
      const item = items.find((x) => x.key === anchorBtn.dataset.key);
      if (!item || !onPickAnchor) return;
      pickingKey = item.key;
      const restore = () => {
        // Reopen on the next task so the canvas click / Escape key that ended picking
        // does not immediately light-dismiss `<dialog closedby="any">`.
        setTimeout(() => {
          pickingKey = null;
          if (!dialog.open) dialog.showModal();
          onActivity?.();
        }, 0);
      };
      if (dialog.open) dialog.close();
      onPickAnchor({
        key: item.key,
        id: item.mapped_id || item.key,
        name: item.mapped_name || item.default_name,
        room: item.mapped_room,
        kind: item.mapped_kind,
        anchor: item.mapped_anchor,
        onDone(anchor) {
          item.mapped_anchor = Array.isArray(anchor) ? [...anchor] : null;
          if (anchor) {
            item.mapped_pin = true;
            item.enabled = true;
          }
          restore();
          updateSummary();
          renderList();
          setStatus(
            anchor
              ? `已更新「${item.mapped_name || item.default_name}」3D 锚点，点击“保存并生效”应用`
              : `已恢复「${item.mapped_name || item.default_name}」默认锚点，点击“保存并生效”应用`,
          );
        },
        onCancel() {
          restore();
        },
      });
    }
  });

  queryEl.addEventListener('input', renderList);
  filterEl.addEventListener('change', renderList);
  syncBtn.addEventListener('click', syncDevices);
  saveBtn.addEventListener('click', save);
  cancelBtn.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    if (pickingKey) return;
    onActivity?.();
    if (opener && opener.isConnected && !opener.hidden) opener.focus({ preventScroll: true });
    opener = null;
  });

  return {
    open(trigger = null) {
      opener = trigger;
      queryEl.value = '';
      filterEl.value = 'usable';
      if (!dialog.open) dialog.showModal();
      onActivity?.();
      load();
    },
  };
}
