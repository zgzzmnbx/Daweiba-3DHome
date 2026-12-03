import { rooms } from './plan.js';
import { icon, hydrateIcons } from './icons.js';
import { createViewer } from './viewer.js';
import { drawings } from './drawings.js';
import { createTurntable } from './turntable.js';
import { createOutdoor } from './outdoor.js';
import { createMonitor } from './monitor.js';
import { createMijiaSettings } from './settings.js';
import { createVehiclePanel } from './vehicle-ui.js';

const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const getRoom = (id) => rooms.find((r) => r.id === id);
const types = {
  light: '灯光',
  cover: '窗帘',
  climate: '空调',
  humidifier: '加湿器',
  switch: '插座',
  camera: '摄像机',
  speaker: '音箱',
  router: '路由器',
  sensor: '传感器',
};
const expandedDevices = new Set();
let focusedDeviceId = null;
let pinsUserTouched = false;
let anchorPickState = null;
const pinOverrideKey = 'julong.sandbox.pinOverrides.v1';
let pinOverrides = {};
try {
  const rawOverrides = localStorage.getItem(pinOverrideKey);
  if (rawOverrides) {
    const parsed = JSON.parse(rawOverrides);
    if (parsed && typeof parsed === 'object') pinOverrides = parsed;
  }
} catch { /* Storage may be blocked in a private session. */ }
function savePinOverrides() {
  try {
    localStorage.setItem(pinOverrideKey, JSON.stringify(pinOverrides));
  } catch { /* Storage may be blocked. */ }
}
function resolvedDevices(list = data?.devices || []) {
  if (!list.length || data?.provider === 'mijia') return list;
  return list.map((d) => {
    const ov = pinOverrides[d.id];
    if (!ov) return d;
    return {
      ...d,
      ...(typeof ov.pin === 'boolean' ? { pin: ov.pin } : {}),
      ...(ov.anchor !== undefined ? { anchor: ov.anchor } : {}),
    };
  });
}
const initialView = new URLSearchParams(location.search).get('view');
const isOrbitView = mode => mode === 'iso' || mode === 'exploded';
let data = null,
  activeRoom = 'living',
  viewer = null,
  view = ['exploded', 'top', 'plan', 'source'].includes(initialView) ? initialView : 'iso',
  labels = false,
  full = false,
  pins = false;
let renovation = null, openingRenovation = false;
const narrowLayout = matchMedia('(max-width: 900px) and (orientation: portrait), (max-width: 620px)');
const panelButtons = [...document.querySelectorAll('[data-panel]')];
let activePanel = null,
  clean = false,
  busy = false,
  epoch = 0,
  networkFailed = false,
  sceneId = '',
  receipts = null,
  sceneError = '',
  timer;
let pollRunning = false;
const finishKey = 'julong.sandbox.finish';
const timeKey = 'julong.sandbox.time';
const themeKey = 'julong.sandbox.theme';
function readChoice(param, key, choices) {
  const explicit = new URLSearchParams(location.search).get(param);
  if (choices.includes(explicit)) return explicit;
  try {
    const stored = localStorage.getItem(key);
    if (choices.includes(stored)) return stored;
  } catch { /* Storage may be blocked in a private session. */ }
  return choices[0];
}
let finish = readChoice('style', finishKey, ['clay', 'studio']);
let time = readChoice('time', timeKey, ['day', 'night']);
const themeSelect = $('theme-select');
themeSelect.value = readChoice('theme', themeKey, ['classic', 'cyber']);
document.body.dataset.theme = themeSelect.value;
themeSelect.addEventListener('change', () => {
  document.body.dataset.theme = themeSelect.value;
  rememberAppearance(themeKey, themeSelect.value);
});

const turnKey = 'julong.sandbox.autoTurn';
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const pointersDown = new Set();
const textEditor = 'input[type="search"], input[type="text"], input[type="number"], textarea, [contenteditable="true"]';
let turnChoice = null;
try { turnChoice = localStorage.getItem(turnKey); } catch { /* Use the system preference. */ }
function autoTurnEnabled() {
  if (turnChoice === 'on' || turnChoice === 'off') return turnChoice === 'on';
  return !reducedMotion.matches;
}
const turntable = createTurntable({
  readAngle: () => viewer.azimuth(),
  setAngle: angle => viewer.rotateTo(angle),
  available: () => viewer && isOrbitView(view) && !renovation?.active && !anchorPickState && !document.hidden && !pointersDown.size && !$('workspace').hasAttribute('data-monitor-overlay') &&
    !$('details').open && !$('mijia-settings').open && !$('monitor-settings-dialog')?.open && !$('outdoor-card').hasAttribute('data-open') && !document.activeElement?.matches(textEditor),
  automatic: autoTurnEnabled,
  reducedMotion: () => reducedMotion.matches,
});
function refreshTurnControl(immediate = false) {
  $('auto-turn').setAttribute('aria-pressed', String(autoTurnEnabled()));
  if (immediate && autoTurnEnabled()) turntable.start();
  else turntable.activity();
}
reducedMotion.addEventListener('change', () => refreshTurnControl());

function rememberAppearance(key, value) {
  const url = new URL(location.href);
  url.searchParams.set('style', finish);
  url.searchParams.set('time', time);
  if (key === themeKey) url.searchParams.set('theme', value);
  history.replaceState(history.state, '', url);
  try { localStorage.setItem(key, value); } catch { /* The link still records both choices. */ }
}

hydrateIcons();
const outdoor = createOutdoor(sky => viewer?.setWeather(sky), () => turntable.activity());
const monitor = createMonitor(() => turntable.activity(), {
  onSaved: () => sync(true),
  onNotice: notice,
  onOpenSettings: () => outdoor.close(),
});
const mijiaSettings = createMijiaSettings({
  rooms,
  icon,
  onSaved: () => sync(true),
  onNotice: notice,
  onActivity: () => turntable.activity(),
  onPickAnchor: startAnchorPick,
});
const vehiclePanel = createVehiclePanel({
  onFocusVehicle: () => viewer?.focusVehicle(),
  onNotice: notice,
  onUpdated: (snap) => {
    if (snap) {
      if (data) data.vehicle = snap;
      viewer?.updateVehicle(snap);
    }
    sync(true);
  },
  onActivity: () => turntable.activity(),
});
for (const room of rooms) {
  $('room-select').add(new Option(room.name, room.id));
  const shortcut = document.createElement('button');
  shortcut.type = 'button';
  shortcut.dataset.roomShortcut = room.id;
  shortcut.setAttribute('aria-label', '进入' + room.name);
  shortcut.title = room.name;
  shortcut.innerHTML = icon(room.icon) + '<span>' + esc(room.name) + '</span>';
  $('room-shortcuts').append(shortcut);
}
$('filter-room').add(new Option('全部房间', ''));
for (const r of rooms) $('filter-room').add(new Option(r.name, r.id));
const sheets = drawings($('source-plan'), openRoom);

function notice(text) {
  clearTimeout(timer);
  $('toast').textContent = text;
  timer = setTimeout(() => ($('toast').textContent = ''), 3600);
}
function stateText(d) {
  if (!d.bound) return '未绑定';
  if (!d.online) return '离线或未知';
  if (d.kind === 'sensor') return (d.value ?? '—') + (d.unit || '');
  if (d.kind === 'cover') {
    const motion = { opening: '正在打开', closing: '正在关闭' };
    if (motion[d.state]) return motion[d.state];
    if (typeof d.value === 'number')
      return d.value === 0 ? '已合拢' : d.value === 100 ? '已全开' : '部分打开';
    return d.on ? '已打开' : '已合拢';
  }
  if (d.kind === 'climate' && d.on)
    return (
      {
        cool: '制冷中',
        heat: '制热中',
        fan_only: '送风中',
        dry: '除湿中',
        auto: '自动模式',
        heat_cool: '自动模式',
      }[d.state] || '已开启'
    );
  if (d.kind === 'humidifier') {
    if (!d.on) return '已关闭';
    const base = d.modeLabel || d.modes?.find((m) => m.value === d.mode)?.label || '已开启';
    return d.waterShortage === true ? base + ' · 缺水' : base;
  }
  if (d.on == null && (d.kind === 'speaker' || d.kind === 'router')) return d.online ? '在线' : '离线或未知';
  return d.on ? '已开启' : '已关闭';
}
function statusDetail(d) {
  if (d.kind === 'humidifier' && d.online) {
    const parts = [stateText(d)];
    if (d.on && d.value != null && d.cap.includes('level')) parts.push('目标 ' + d.value + (d.unit || '%'));
    if (d.humidity != null) parts.push('当前 ' + d.humidity + '%');
    return parts.join(' · ');
  }
  if ((d.kind === 'router' || d.kind === 'speaker') && d.online && d.metrics?.length) {
    const extra = d.metrics
      .slice(0, 2)
      .map((m) => m.label + ' ' + m.value + (m.unit || ''))
      .join(' · ');
    return extra ? stateText(d) + ' · ' + extra : stateText(d);
  }
  const show =
    d.online &&
    d.value != null &&
    (d.kind === 'cover' || ((d.kind === 'light' || d.kind === 'climate') && d.on && d.cap.includes('level')));
  return stateText(d) + (show ? ' · ' + d.value + (d.unit || '') : '');
}
function selectRoom(id) {
  if (!getRoom(id)) return;
  if (id !== activeRoom) {
    $('room-devices').scrollTop = 0;
    if (focusedDeviceId && data?.devices?.find((d) => d.id === focusedDeviceId)?.room !== id) {
      focusedDeviceId = null;
      viewer?.setFocusedDevice(null);
    }
  }
  activeRoom = id;
  $('room-select').value = id;
  for (const button of $('room-shortcuts').children) {
    button.setAttribute('aria-pressed', String(button.dataset.roomShortcut === id));
  }
  sheets.select(id);
  viewer?.select(id);
  renderRoom();
}
function openRoom(id) {
  selectRoom(id);
  if (!clean) setPanel('room-panel');
}
function openVehicle() {
  if (!clean) setPanel('vehicle-panel');
}
function showAppearance() {
  for (const button of $('finish-selector').children) {
    button.setAttribute('aria-pressed', String(button.dataset.finish === finish));
    button.disabled = !viewer;
  }
  const night = time === 'night';
  $('workspace').dataset.time = time;
  $('night-toggle').setAttribute('aria-pressed', String(night));
  $('night-toggle').disabled = !viewer;
  viewer?.setFinish(finish, night);
}
function setView(mode) {
  view = mode;
  for (const el of document.querySelectorAll('[data-view]'))
    el.setAttribute('aria-pressed', String(el.dataset.view === mode));
  const flat = mode === 'plan' || mode === 'source';
  sheets.show(mode);
  $('source-plan').hidden = !flat;
  $('canvas-mount').hidden = flat;
  $('labels').hidden = flat;
  $('finish-selector').hidden = flat;
  $('night-toggle').hidden = flat;
  $('focus-room').hidden = flat;
  $('focus-room').disabled = !viewer;
  $('vehicle-focus').hidden = flat;
  $('vehicle-focus').disabled = !viewer;
  $('workspace').classList.toggle('flat', flat);
  $('spread-control').hidden = mode !== 'exploded' || !viewer;
  for (const el of document.querySelectorAll('.camera-tools button:not(#clean-enter, #fullscreen-toggle)')) el.disabled = flat || !viewer;
  $('turntable-controls').hidden = !isOrbitView(mode) || !viewer;
  const touch = matchMedia('(pointer: coarse)').matches;
  const gesture = touch ? '单指旋转 · 双指平移和缩放' : '左键旋转 · 右键平移 · 滚轮缩放';
  $('gesture-text').textContent = {
    iso: gesture, exploded: gesture, top: touch ? '双指平移和缩放' : '右键平移 · 滚轮缩放',
    plan: '点选实户图切换房间', source: '参考原图 · 与实户左右相反',
  }[mode];
  viewer?.setMode(mode);
  refreshTurnControl();
}
function fallback() {
  viewer = null;
  for (const el of document.querySelectorAll('[data-view]'))
    if (isOrbitView(el.dataset.view) || el.dataset.view === 'top') el.disabled = true;
  $('model-status').hidden = true;
  $('vehicle-focus').disabled = true;
  setView('plan');
  $('gesture-text').textContent = '三维不可用 · 点选实户图切换房间';
  renovation?.viewerChanged();
}
async function initViewer() {
  try {
    viewer = await createViewer($('canvas-mount'), $('labels'), $('model-frame'), openRoom, focusDevice, fallback, notice, openVehicle);
    viewer.setWeather(outdoor.sky());
    $('model-status').hidden = true;
    showAppearance();
    viewer.select(activeRoom);
    viewer.setPins(pins);
    viewer.setFocusedDevice(focusedDeviceId);
    viewer.update(resolvedDevices());
    viewer.updateVehicle(data?.vehicle || null);
    viewer.setVehicleSelected(activePanel === 'vehicle-panel');
    setView(view);
    renovation?.viewerChanged();
  } catch (error) {
    console.warn('三维视图未能加载', error);
    fallback();
  }
}
async function openRenovation() {
  if (openingRenovation || renovation?.active) return;
  openingRenovation = true;
  try {
    if (!renovation) {
      const { createRenovation } = await import('./renovation.js');
      renovation = createRenovation(() => viewer, notice, closeRenovation);
    }
    outdoor.close();
    setDirectory(false);
    renovation.open();
    turntable.activity();
  } catch (error) {
    console.warn('装修模式未能打开', error);
    renovation?.close();
    notice('装修模式加载失败，请重试');
  } finally {
    openingRenovation = false;
  }
}
function closeRenovation() {
  if (!renovation?.active) return;
  renovation.close();
  const target = $('ren-enter').getClientRects().length ? $('ren-enter') : $('tools-toggle');
  target.focus({ preventScroll:true });
  turntable.activity();
}
function focusDevice(id) {
  const list = resolvedDevices();
  const device = list.find((item) => item.id === id);
  if (!device) return;
  focusedDeviceId = id;
  expandedDevices.add(id);
  if (device.did) {
    for (const sib of list) {
      if (sib.did === device.did) expandedDevices.add(sib.id);
    }
  }
  openRoom(device.room);
  viewer?.setFocusedDevice(id);
  const card = $('room-devices').querySelector('[data-slot="' + id + '"]');
  if (!card) return;
  card.tabIndex = -1;
  card.focus({ preventScroll: true });
  card.scrollIntoView({ block: 'center', inline: 'nearest' });
}

function setAnchorHeightPreset(mode) {
  for (const btn of $('anchor-picker').querySelectorAll('[data-anchor-height]')) {
    btn.setAttribute('aria-pressed', String(btn.dataset.anchorHeight === mode));
  }
}

function startAnchorPick(opts) {
  if (!viewer) {
    notice('当前为平面视图，无法设置 3D 锚点');
    opts?.onCancel?.();
    return;
  }
  outdoor.close();
  if (anchorPickState) stopAnchorPick(true);
  if (view === 'plan' || view === 'source') setView('iso');
  if (clean) setClean(false);
  setDirectory(false);
  setTools(false);
  anchorPickState = { ...opts, heightMode: 'auto' };
  $('anchor-picker-label').textContent = '点击沙盘为「' + (opts.name || '设备') + '」设定锚点（可旋转视角）';
  setAnchorHeightPreset('auto');
  $('anchor-picker').hidden = false;
  viewer.beginAnchorPick({
    initialAnchor: opts.anchor || null,
    heightMode: 'auto',
    onPick(coords) {
      const done = anchorPickState?.onDone;
      anchorPickState = null;
      $('anchor-picker').hidden = true;
      done?.(coords);
    },
    onCancel() {
      const cancel = anchorPickState?.onCancel;
      anchorPickState = null;
      $('anchor-picker').hidden = true;
      cancel?.();
    },
  });
  turntable.activity(true);
}

function stopAnchorPick(notify = true) {
  if (!anchorPickState) return;
  const active = anchorPickState;
  anchorPickState = null;
  $('anchor-picker').hidden = true;
  viewer?.cancelAnchorPick(false);
  if (notify) active.onCancel?.();
  turntable.activity();
}

async function persistDeviceAnchor(deviceId, anchor) {
  const target = resolvedDevices().find((d) => d.id === deviceId);
  const label = target?.name || '设备';
  if (data?.provider === 'mijia') {
    try {
      const res = await fetch('/api/mijia/pin', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
        body: JSON.stringify({ id: deviceId, ...(anchor ? { pin: true } : {}), anchor }),
      });
      if (res.status === 401) {
        location.reload();
        return;
      }
      const body = await res.json();
      if (!res.ok) throw Error(body.error || '保存沙盘锚点失败');
      if (anchor && !pins) {
        pins = true;
        pinsUserTouched = true;
        $('hotspots-button').setAttribute('aria-pressed', 'true');
        viewer?.setPins(true);
      }
      await sync(true);
      notice(anchor ? `已保存「${label}」3D 锚点` : `已恢复「${label}」默认锚点`);
    } catch (err) {
      notice(err.message || '保存沙盘锚点失败');
    }
    return;
  }
  const prev = pinOverrides[deviceId] || {};
  if (anchor) {
    pinOverrides[deviceId] = { ...prev, pin: true, anchor };
  } else {
    const next = { ...prev };
    delete next.anchor;
    if (Object.keys(next).length) pinOverrides[deviceId] = next;
    else delete pinOverrides[deviceId];
  }
  savePinOverrides();
  if (anchor && !pins) {
    pins = true;
    pinsUserTouched = true;
    $('hotspots-button').setAttribute('aria-pressed', 'true');
    viewer?.setPins(true);
  }
  renderRoom();
  viewer?.update(resolvedDevices());
  notice(anchor ? `已保存「${label}」3D 锚点` : `已恢复「${label}」默认锚点`);
}
function setPanel(id, focus = false) {
  const previous = activePanel;
  activePanel = id;
  if (id) $('workspace').dataset.panel = id;
  else delete $('workspace').dataset.panel;
  $('panel-host').hidden = !id;
  for (const button of panelButtons) {
    const open = button.dataset.panel === id;
    $(button.dataset.panel).hidden = !open;
    button.setAttribute('aria-expanded', String(open));
  }
  if (id === 'inventory') renderInventory();
  if (id === 'vehicle-panel') vehiclePanel.load();
  viewer?.setVehicleSelected(id === 'vehicle-panel');
  if (focus && id) $(id).querySelector('h2').focus({ preventScroll: true });
  else if (focus && previous) panelButtons.find((b) => b.dataset.panel === previous)?.focus({ preventScroll: true });
}
function setDirectory(open) {
  $('directory-toggle').setAttribute('aria-expanded', String(open));
  $('directory-card').hidden = !open;
}
function setTools(open) {
  $('tools-toggle').setAttribute('aria-expanded', String(open));
}
const compactToolbar = matchMedia('(max-width: 1239px)');
compactToolbar.addEventListener('change', () => setTools(false));

if (!('focusGroup' in HTMLElement.prototype)) {
  const toolbar = $('sandbox-toolbar');
  const controls = [...toolbar.querySelectorAll('button, select')];
  const visible = () => controls.filter(el => !el.disabled && el.getClientRects().length);
  let current;
  function tabStop(target) {
    const items = visible();
    current = items.includes(target) ? target : items[0];
    controls.forEach(el => { el.tabIndex = el === current ? 0 : -1; });
  }
  toolbar.addEventListener('focusin', e => tabStop(e.target));
  toolbar.addEventListener('keydown', e => {
    if (e.target.tagName === 'SELECT' || e.altKey || e.ctrlKey || e.metaKey ||
        !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
    const items = visible(), index = items.indexOf(e.target);
    if (index < 0) return;
    const step = e.key === 'ArrowRight' ? 1 : -1;
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1 :
      (index + step + items.length) % items.length;
    e.preventDefault();
    items[next].focus();
  });
  new MutationObserver(() => tabStop(current)).observe(toolbar, {
    subtree:true, attributes:true, attributeFilter:['disabled','hidden','aria-expanded'],
  });
  compactToolbar.addEventListener('change', () => tabStop(current));
  tabStop();
}
function setClean(on) {
  clean = on;
  if (on) outdoor.close();
  setDirectory(false);
  setTools(false);
  $('workspace').classList.toggle('clean', on);
  $('clean-exit').hidden = !on;
  const target = on ? 'clean-exit' : $('tools-toggle').getClientRects().length ? 'tools-toggle' : 'clean-enter';
  $(target).focus({ preventScroll: true });
}
function isNativeFullscreen() {
  return Boolean(document.fullscreenElement || document.webkitFullscreenElement);
}
function isFullscreenActive() {
  return isNativeFullscreen() || document.documentElement.classList.contains('pseudo-fullscreen');
}
function syncFullscreen() {
  const btn = $('fullscreen-toggle');
  if (!btn) return;
  const active = isFullscreenActive();
  btn.setAttribute('aria-pressed', String(active));
  btn.setAttribute('aria-label', active ? '退出全屏' : '全屏模式');
  btn.title = active ? '退出全屏' : '全屏模式';
  const ic = btn.querySelector('i[data-icon]');
  if (ic) {
    ic.dataset.icon = active ? 'fullscreenExit' : 'fullscreen';
    ic.innerHTML = icon(ic.dataset.icon);
  }
}
async function toggleFullscreen() {
  const root = document.documentElement;
  if (isFullscreenActive()) {
    if (isNativeFullscreen()) {
      try {
        await (document.exitFullscreen?.() || document.webkitExitFullscreen?.());
      } catch { /* Keep syncing state. */ }
    }
    if (root.classList.contains('pseudo-fullscreen')) {
      root.classList.remove('pseudo-fullscreen');
      setClean(false);
    }
    syncFullscreen();
    return;
  }
  const request = root.requestFullscreen || root.webkitRequestFullscreen;
  const canNative = document.fullscreenEnabled ?? document.webkitFullscreenEnabled ?? Boolean(request);
  if (canNative && request) {
    try {
      await request.call(root);
      syncFullscreen();
      return;
    } catch {
      /* Fallback to pseudo-fullscreen when browser denies native fullscreen. */
    }
  }
  root.classList.add('pseudo-fullscreen');
  setClean(true);
  syncFullscreen();
  notice('已进入全屏净览模式（按 Esc 退出）');
}
document.addEventListener('fullscreenchange', syncFullscreen);
document.addEventListener('webkitfullscreenchange', syncFullscreen);

function commandButton(d, action, label, content, extra = '') {
  const disabled = busy || networkFailed || !d.online || !d.cap.includes(action);
  return (
    '<button data-device="' +
    d.id +
    '" data-action="' +
    action +
    '" aria-label="' +
    esc(label) +
    '" ' +
    extra +
    (disabled ? ' disabled' : '') +
    '>' +
    content +
    '</button>'
  );
}
function renderControlItem(d, ctrl) {
  const ctrlDisabled = busy || networkFailed || !d.online || (ctrl.requiresOn && !d.on);
  if (ctrl.type === 'bool') {
    const active = !!ctrl.value;
    return (
      '<div class="prop-row"><span>' +
      esc(ctrl.label) +
      '</span><button type="button" class="prop-toggle" data-device="' +
      esc(d.id) +
      '" data-action="set_prop" data-prop="' +
      esc(ctrl.id) +
      '" data-prop-type="bool" data-value="' +
      (!active) +
      '" aria-pressed="' +
      active +
      '" aria-label="' +
      esc(d.name + ctrl.label) +
      '"' +
      (ctrlDisabled ? ' disabled' : '') +
      '>' +
      (active ? '已开' : '已关') +
      '</button></div>'
    );
  }
  if (ctrl.type === 'enum') {
    const pills = (ctrl.options || [])
      .map(
        (opt) =>
          '<button type="button" data-device="' +
          esc(d.id) +
          '" data-action="set_prop" data-prop="' +
          esc(ctrl.id) +
          '" data-prop-type="enum" data-value="' +
          esc(opt.value) +
          '"' +
          (ctrl.readable === false ? ' data-write-only="1"' : '') +
          ' aria-pressed="' +
          (ctrl.readable !== false && ctrl.value === opt.value) +
          '" aria-label="' +
          esc(d.name + ctrl.label + opt.label) +
          '"' +
          (ctrlDisabled ? ' disabled' : '') +
          '>' +
          esc(opt.label) +
          '</button>',
      )
      .join('');
    return '<div class="prop-row enum"><span>' + esc(ctrl.label) + '</span><div class="prop-pills">' + pills + '</div></div>';
  }
  if (ctrl.type === 'range') {
    const cid = 'prop-' + d.id + '-' + ctrl.id;
    const known = Number.isFinite(ctrl.value),
      val = known ? ctrl.value : ctrl.min;
    const unit = ctrl.unit || '';
    const amount = ((val - ctrl.min) * 100) / (ctrl.max - ctrl.min);
    return (
      '<div class="prop-range"><div class="range-row"><label for="' +
      esc(cid) +
      '">' +
      esc(ctrl.label) +
      '</label><output for="' +
      esc(cid) +
      '">' +
      (known ? esc(val + unit) : '—') +
      '</output></div><input id="' +
      esc(cid) +
      '" type="range" min="' +
      ctrl.min +
      '" max="' +
      ctrl.max +
      '" step="' +
      ctrl.step +
      '" value="' +
      val +
      '" data-device="' +
      esc(d.id) +
      '" data-prop="' +
      esc(ctrl.id) +
      '" data-unit="' +
      esc(unit) +
      '" aria-label="' +
      esc(d.name + ctrl.label) +
      '" style="--amount:' +
      amount +
      '%"' +
      (ctrlDisabled ? ' disabled' : '') +
      '></div>'
    );
  }
  return '';
}
function renderDeviceExtras(d) {
  const parts = [];
  if (d.online && d.metrics?.length) {
    parts.push(
      '<div class="device-meta">' +
        d.metrics.map((m) => '<span>' + esc(m.label + ' ' + m.value + (m.unit || '')) + '</span>').join('') +
        '</div>',
    );
  }
  if (d.controls?.length) {
    const html = d.controls.map((c) => renderControlItem(d, c)).join('');
    if (d.controls.length <= 4) {
      parts.push('<div class="device-extras">' + html + '</div>');
    } else {
      const open = expandedDevices.has(d.id);
      parts.push(
        '<details class="device-more" data-more-key="' +
          esc(d.id) +
          '"' +
          (open ? ' open' : '') +
          '><summary>更多设置（' +
          d.controls.length +
          ' 项）</summary><div class="device-more-body">' +
          html +
          '</div></details>',
      );
    }
  }
  return parts.join('');
}
function deviceCard(d, { grouped = false, groupName = '' } = {}) {
  let head = '',
    control = '';
  if (d.cap.includes('on') || d.cap.includes('off')) {
    head = commandButton(
      d,
      d.on ? 'off' : 'on',
      d.name + '开关',
      '',
      'class="toggle" role="switch" aria-checked="' + !!d.on + '" ',
    );
  }
  if (d.cap.includes('level') && (d.kind === 'light' || d.kind === 'cover')) {
    const text = d.kind === 'light' ? '亮度' : '打开比例',
      id = 'level-' + d.id;
    const known = typeof d.value === 'number',
      value = known ? d.value : d.min;
    const unit = esc(d.unit || '%');
    control =
      '<div class="range-row"><label for="' +
      id +
      '">' +
      text +
      '</label><output for="' +
      id +
      '">' +
      (known ? value + unit : '—') +
      '</output></div>' +
      '<input id="' +
      id +
      '" type="range" min="' +
      d.min +
      '" max="' +
      d.max +
      '" step="' +
      d.step +
      '" value="' +
      value +
      '" data-device="' +
      d.id +
      '" data-unit="' +
      unit +
      '" aria-label="' +
      esc(d.name + text) +
      '" style="--amount:' +
      ((value - d.min) * 100) / (d.max - d.min) +
      '%" ' +
      (busy || networkFailed ? 'disabled' : '') +
      '>';
  } else if (d.kind === 'cover' && (d.cap.includes('open') || d.cap.includes('close'))) {
    head =
      '<span class="cover-buttons">' +
      commandButton(d, 'open', d.name + '打开', '打开') +
      commandButton(d, 'close', d.name + '合拢', '合拢') +
      '</span>';
  } else if (d.kind === 'climate' && d.cap.includes('level')) {
    const unit = esc(d.unit),
      known = Number.isFinite(d.value);
    const tempButton = (sign, label) => {
      const value = known ? Number((d.value + sign * d.step).toFixed(2)) : d.min;
      const disabled = busy || networkFailed || !d.on || !known || value < d.min || value > d.max;
      return (
        '<button data-device="' +
        d.id +
        '" data-action="level" data-value="' +
        value +
        '" aria-label="' +
        esc(d.name + label) +
        '" ' +
        (disabled ? 'disabled' : '') +
        '>' +
        icon(sign > 0 ? 'plus' : 'minus') +
        '</button>'
      );
    };
    if (known)
      control =
        '<div class="temp-row">设定温度<span class="temp-controls">' +
        tempButton(-1, '降温') +
        '<b>' +
        d.value +
        ' ' +
        unit +
        '</b>' +
        tempButton(1, '升温') +
        '</span></div>';
    else
      control =
        '<label class="temp-row">设定温度 <input aria-label="' +
        esc(d.name + '设定温度') +
        '" data-device="' +
        d.id +
        '" type="number" min="' +
        d.min +
        '" max="' +
        d.max +
        '" step="' +
        d.step +
        '" ' +
        (busy || networkFailed || !d.on ? 'disabled' : '') +
        '> ' +
        unit +
        '</label>';
  } else if (d.kind === 'humidifier') {
    const parts = [];
    if (d.cap.includes('mode') && d.modes?.length) {
      const modeDisabled = busy || networkFailed || !d.online || !d.on;
      const pills = d.modes
        .map(
          (opt) =>
            '<button type="button" data-device="' +
            d.id +
            '" data-action="mode" data-value="' +
            opt.value +
            '" aria-pressed="' +
            (d.mode === opt.value) +
            '" aria-label="' +
            esc(d.name + '风量' + opt.label) +
            '"' +
            (modeDisabled ? ' disabled' : '') +
            '>' +
            esc(opt.label) +
            '</button>',
        )
        .join('');
      parts.push('<div class="mode-row"><span>风量</span><div class="mode-pills">' + pills + '</div></div>');
    }
    if (d.cap.includes('level')) {
      const id = 'level-' + d.id;
      const known = Number.isFinite(d.value),
        value = known ? d.value : d.min;
      const unit = esc(d.unit || '%');
      parts.push(
        '<div class="range-row"><label for="' +
          id +
          '">目标湿度</label><output for="' +
          id +
          '">' +
          (known ? value + unit : '—') +
          '</output></div>' +
          '<input id="' +
          id +
          '" type="range" min="' +
          d.min +
          '" max="' +
          d.max +
          '" step="' +
          d.step +
          '" value="' +
          value +
          '" data-device="' +
          d.id +
          '" data-unit="' +
          unit +
          '" aria-label="' +
          esc(d.name + '目标湿度') +
          '" style="--amount:' +
          ((value - d.min) * 100) / (d.max - d.min) +
          '%" ' +
          (busy || networkFailed || !d.online || !d.on ? 'disabled' : '') +
          '>',
      );
    }
    const auxButtons = [];
    if (d.cap.includes('indicator_on')) {
      auxButtons.push(
        commandButton(
          d,
          d.indicator ? 'indicator_off' : 'indicator_on',
          d.name + '指示灯',
          '指示灯',
          'type="button" aria-pressed="' + !!d.indicator + '" ',
        ),
      );
    }
    if (d.cap.includes('alarm_on')) {
      auxButtons.push(
        commandButton(
          d,
          d.alarm ? 'alarm_off' : 'alarm_on',
          d.name + '提示音',
          '提示音',
          'type="button" aria-pressed="' + !!d.alarm + '" ',
        ),
      );
    }
    if (auxButtons.length) {
      parts.push('<div class="aux-row"><span>附加</span><div class="aux-pills">' + auxButtons.join('') + '</div></div>');
    }
    if (d.online) {
      const meta = [];
      if (d.waterShortage === true) meta.push('<span class="meta-warn">缺水提醒</span>');
      if (Number.isFinite(d.humidity)) meta.push('<span>湿度 ' + d.humidity + '%</span>');
      if (Number.isFinite(d.temperature)) meta.push('<span>温度 ' + d.temperature + '°C</span>');
      if (Number.isFinite(d.waterLevel)) meta.push('<span>水位 ' + d.waterLevel + '%</span>');
      if (Number.isFinite(d.filterLife)) meta.push('<span>滤芯 ' + d.filterLife + '%</span>');
      if (meta.length) parts.push('<div class="device-meta">' + meta.join('') + '</div>');
    }
    control = parts.join('');
  }
  const extraHtml = renderDeviceExtras(d);
  const hasCustomAnchor = Array.isArray(d.anchor) && d.anchor.length === 3;
  const anchorButton = d.bound
    ? '<button type="button" class="device-anchor-btn' +
      (hasCustomAnchor ? ' has-anchor' : '') +
      '" data-place-anchor="' +
      esc(d.id) +
      '" title="' +
      (hasCustomAnchor ? '已设置自定义 3D 锚点，点击修改' : '在 3D 沙盘设置标签锚点') +
      '" aria-label="设置' +
      esc(d.name) +
      '沙盘锚点">' +
      icon('pin') +
      '</button>'
    : '';
  let titleText = d.name;
  if (grouped && groupName && titleText.startsWith(groupName + ' · ')) {
    titleText = titleText.slice(groupName.length + 3);
  }
  const focusedCls = d.id === focusedDeviceId ? ' is-focused' : '';
  return (
    '<article class="device' +
    focusedCls +
    '" data-slot="' +
    d.id +
    '"><div class="device-top"><span class="device-icon ' +
    d.kind +
    '">' +
    icon(d.kind) +
    '</span><div class="device-title"><strong>' +
    esc(titleText) +
    '</strong><small>' +
    esc(stateText(d)) +
    '</small></div>' +
    anchorButton +
    head +
    '</div>' +
    control +
    extraHtml +
    '</article>'
  );
}
function renderRoomDevicesHtml(devices) {
  if (!devices.length) {
    if (data.provider !== 'mijia') return '';
    return (
      '<div class="room-empty"><p>当前房间尚未映射米家设备。</p><button type="button" class="secondary" data-open-mijia-settings>' +
      icon('settings') +
      '配置米家设备映射</button></div>'
    );
  }
  const groups = [];
  const byDid = new Map();
  for (const d of devices) {
    const gk = d.did || d.id;
    let g = byDid.get(gk);
    if (!g) {
      g = { key: gk, items: [] };
      byDid.set(gk, g);
      groups.push(g);
    }
    g.items.push(d);
  }
  return groups
    .map((g) => {
      g.items.sort((a, b) => (a.kind === 'sensor' ? 1 : 0) - (b.kind === 'sensor' ? 1 : 0));
      const lead = g.items[0];
      const groupName = lead.deviceName || String(lead.name || '').split(' · ')[0] || lead.name;
      if (g.items.length === 1) return deviceCard(lead);
      const groupFocused = g.items.some((d) => d.id === focusedDeviceId);
      return (
        '<section class="device-group' +
        (groupFocused ? ' is-focused' : '') +
        '" data-did="' +
        esc(g.key) +
        '"><header class="device-group-head"><strong>' +
        esc(groupName) +
        '</strong><span>' +
        g.items.length +
        ' 项</span></header>' +
        g.items.map((d) => deviceCard(d, { grouped: true, groupName })).join('') +
        '</section>'
      );
    })
    .join('');
}
function renderRoom() {
  const room = getRoom(activeRoom);
  $('room-name').textContent = room.name;
  $('room-symbol').innerHTML = icon(room.icon);
  if (!data) return;
  const devices = resolvedDevices().filter((d) => d.room === activeRoom && (data.provider !== 'mijia' || d.bound));
  const physicalCount = new Set(devices.map((d) => d.did || d.id)).size;
  $('room-meta').textContent =
    data.provider === 'mijia'
      ? (physicalCount < devices.length ? `${physicalCount} 台（${devices.length} 项）` : `${devices.length} 台已映射`)
      : data.mode === 'live'
        ? devices.filter((d) => d.bound).length + ' 台已绑定'
        : '共 ' + devices.length + ' 台设备';
  const focus = document.activeElement;
  const keep = focus?.closest('#room-devices')
    ? {
        id: focus.dataset.device,
        action: focus.dataset.action,
        tag: focus.tagName,
        value: focus.dataset.value,
        label: focus.getAttribute('aria-label'),
      }
    : null;
  $('room-devices').innerHTML = renderRoomDevicesHtml(devices);
  if (keep) {
    const next = [...$('room-devices').querySelectorAll('input,button')].find(
      (el) =>
        el.dataset.device === keep.id &&
        el.tagName === keep.tag &&
        el.getAttribute('aria-label') === keep.label,
    );
    if (next && !next.disabled) next.focus({ preventScroll: true });
  }
}
function renderScenes() {
  $('scene-grid').innerHTML = (data?.scenes || [])
    .map(
      (s) =>
        '<button class="scene-card" data-scene="' +
        s.id +
        '" aria-label="查看' +
        esc(s.name) +
        '场景"><span class="scene-icon">' +
        icon(s.icon) +
        '</span><span class="scene-copy"><strong>' +
        esc(s.name) +
        '</strong><small>' +
        esc(s.note) +
        '</small></span><span class="scene-go">' +
        icon('right') +
        '</span></button>',
    )
    .join('');
}
function renderInventory() {
  const query = $('filter-query').value.trim().toLowerCase(),
    room = $('filter-room').value;
  const devices = (data?.devices || [])
    .filter(
      (d) =>
        (data?.provider !== 'mijia' || d.bound) &&
        (!room || d.room === room) &&
        [d.name, d.deviceName || '', getRoom(d.room).name, types[d.kind] || ''].some((s) =>
          s.toLowerCase().includes(query),
        ),
    )
    .sort((a, b) => {
      const ka = a.did || a.id;
      const kb = b.did || b.id;
      if (ka === kb) return (a.kind === 'sensor' ? 1 : 0) - (b.kind === 'sensor' ? 1 : 0);
      return 0;
    });
  $('filter-count').textContent = devices.length + ' 项';
  $('empty-list').hidden = devices.length > 0;
  $('inventory-rows').innerHTML = devices
    .map(
      (d) =>
        '<tr><td><div><span class="device-icon ' +
        d.kind +
        '">' +
        icon(d.kind) +
        '</span>' +
        esc(d.name) +
        '</div></td><td>' +
        getRoom(d.room).name +
        '</td><td>' +
        esc(statusDetail(d)) +
        '</td><td><button class="locate" data-locate="' +
        d.id +
        '" aria-label="定位' +
        esc(d.name) +
        '">' +
        icon('pin') +
        '</button></td></tr>',
    )
    .join('');
}

function showConnection() {
  sceneId = '';
  $('dialog-title').textContent = '家庭连接';
  const live = data?.mode === 'live';
  const mijia = live && data?.provider === 'mijia';
  $('dialog-body').innerHTML = !data
    ? '<p>尚未取得家庭数据，请稍后再同步。</p>'
    : live
      ? '<p>当前使用' +
        (mijia ? '米家直连' : ' Home Assistant ') +
        '接入的小米家庭。已绑定 ' +
        data.devices.filter((d) => d.bound).length +
        ' 台设备，当前在线 ' +
        data.devices.filter((d) => d.online).length +
        ' 台。</p><p>设备映射由服务端配置。面板每 8 秒同步一次，也可以手动同步。</p>'
      : '<p>这里控制的是演示设备。打开同一入口的访客共享灯光、窗帘和场景状态。</p><p>接入自家设备时，可按项目 README 在本机配置 Home Assistant 的小米集成。</p>';
  if (networkFailed || data?.error) {
    const p = document.createElement('p');
    p.className = 'err';
    p.textContent = data?.error || '控制台连接中断';
    $('dialog-body').append(p);
  }
  $('dialog-actions').innerHTML =
    (data?.auth_required ? '<button class="secondary" data-dialog-action="logout">锁定退出</button>' : '') +
    (mijia ? '<button class="secondary" data-dialog-action="mijia-settings">' + icon('settings') + '设备映射设置</button>' : '') +
    '<button class="primary" data-dialog-action="refresh">同步状态</button>';
  if (!$('details').open) { outdoor.close(); $('details').showModal(); }
}
function actionText(d, action, value) {
  if (action === 'mode') {
    const label = d.modes?.find((m) => m.value === value)?.label ?? value;
    return '风量 ' + label;
  }
  if (action === 'set_prop' && value && typeof value === 'object') {
    const ctrl = d.controls?.find((c) => c.id === value.prop);
    const label = ctrl?.label || value.prop || '设置';
    if (ctrl?.type === 'bool') return label + (value.value ? ' 开启' : ' 关闭');
    if (ctrl?.type === 'enum') {
      const opt = ctrl.options?.find((o) => o.value === value.value);
      return label + ' ' + (opt ? opt.label : value.value);
    }
    return label + ' ' + value.value + (ctrl?.unit || '');
  }
  if (action === 'level') {
    const label =
      d.kind === 'light'
        ? '亮度 '
        : d.kind === 'cover'
          ? '打开比例 '
          : d.kind === 'humidifier'
            ? '目标湿度 '
            : '设定温度 ';
    return label + value + (d.unit || (d.kind === 'climate' ? '' : '%'));
  }
  return {
    on: '开启',
    off: '关闭',
    open: '打开',
    close: '合拢',
    indicator_on: '开启指示灯',
    indicator_off: '关闭指示灯',
    alarm_on: '开启提示音',
    alarm_off: '关闭提示音',
  }[action];
}
function renderSceneDialog() {
  const s = data.scenes.find((s) => s.id === sceneId);
  if (!s) return;
  $('dialog-title').textContent = s.name + '场景';
  let available = !networkFailed && data.connected;
  const rows = s.steps
    .map(([id, action, value], index) => {
      const d = data.devices.find((d) => d.id === id),
        r = receipts?.[index];
      const ok =
        d?.online && d.cap.includes(action) && (action !== 'level' || (value >= d.min && value <= d.max));
      if (!ok) available = false;
      const info = r
        ? r.message
        : !ok
          ? !d?.bound
            ? '尚未绑定'
            : !d.online
              ? '设备离线'
              : '能力不匹配'
          : '';
      return (
        '<li><b>' +
        esc(d.name) +
        '</b><span>' +
        esc(actionText(d, action, value)) +
        (info ? '<small class="receipt ' + (r ? r.status : 'failed') + '">' + esc(info) + '</small>' : '') +
        '</span></li>'
      );
    })
    .join('');
  $('dialog-body').innerHTML =
    '<p>' +
    esc(s.note) +
    '</p><ul class="scene-steps">' +
    rows +
    '</ul>' +
    (sceneError ? '<p class="err">' + esc(sceneError) + '</p>' : '');
  $('dialog-actions').innerHTML =
    '<button class="secondary" data-dialog-action="close">' +
    (receipts ? '完成' : '关闭') +
    '</button>' +
    (receipts
      ? ''
      : '<button class="primary" data-dialog-action="run" ' +
        (busy || !available ? 'disabled' : '') +
        '>' +
        icon('play') +
        (busy ? '执行中…' : '执行场景') +
        '</button>');
  if (!$('details').open) { outdoor.close(); $('details').showModal(); }
}
function paintConnectivity() {
  const ok = !networkFailed && !!data?.connected;
  $('room-settings').hidden = $('inventory-settings').hidden = data?.provider !== 'mijia';
  $('connection').classList.toggle('disconnected', !ok);
  $('connection').dataset.mode = data?.mode || '';
  $('mode-name').textContent = networkFailed
    ? '连接中断'
    : data?.mode === 'live'
      ? '小米家庭'
      : data
        ? '演示家庭'
        : '连接中';
  const error = networkFailed ? '控制台连接中断，正在重试。' : data?.error || '';
  $('connection-error').hidden = !error;
  $('connection-error').textContent = error;
  const t = data ? new Date(data.synced * 1000).toLocaleTimeString('zh-CN', { hour12: false }) : '';
  $('sync-text').textContent = ok ? '已同步 ' + t : networkFailed ? '等待重新连接' : '等待家庭连接';
  $('sync-text').parentElement.classList.toggle('off', !ok);
}
async function sync(force = false) {
  if (!force && (busy || pollRunning || document.hidden)) return;
  const seq = ++epoch;
  pollRunning = true;
  try {
    const start = performance.now();
    const res = await fetch('/api/home', { cache: 'no-store' });
    if (res.status === 401) {
      location.reload();
      return;
    }
    if (!res.ok) throw Error();
    const next = await res.json();
    if (seq !== epoch) return;
    const changed = networkFailed || JSON.stringify(data?.devices) !== JSON.stringify(next.devices);
    const vehicleChanged = networkFailed || JSON.stringify(data?.vehicle) !== JSON.stringify(next.vehicle);
    const first = !data;
    data = next;
    networkFailed = false;
    monitor.receive(next, performance.now() - start);
    if (first) renderScenes();
    if (data.provider === 'mijia' && !pinsUserTouched && !pins && data.devices.some((d) => d.bound && d.pin)) {
      pins = true;
      $('hotspots-button').setAttribute('aria-pressed', 'true');
      viewer?.setPins(true);
    }
    if (vehicleChanged || force) {
      viewer?.updateVehicle(next.vehicle || null);
      vehiclePanel.setSummary(next.vehicle || null);
    }
    if (changed || force) {
      $('metric-device-label').textContent = data.mode === 'live' ? '已绑定' : '设备';
      $('metric-devices').textContent = data.devices.filter((d) => d.bound).length;
      $('metric-on').textContent = data.connected
        ? data.devices.filter((d) => d.online && d.on === true && d.kind !== 'cover').length
        : '—';
      $('metric-on').parentElement.title = '已开启的灯光、空调、加湿器和插座';
      renderRoom();
      viewer?.update(resolvedDevices());
      if (activePanel === 'inventory') renderInventory();
      if (sceneId && $('details').open && !busy) renderSceneDialog();
    }
  } catch {
    if (seq !== epoch) return;
    networkFailed = true;
    monitor.disconnect();
    $('metric-on').textContent = '—';
    renderRoom();
    if (sceneId && $('details').open) renderSceneDialog();
  } finally {
    if (seq === epoch) {
      pollRunning = false;
      paintConnectivity();
    }
  }
}
async function dispatch(path, payload) {
  if (busy || networkFailed || !data?.connected) return;
  busy = true;
  epoch++;
  pollRunning = false;
  renderRoom();
  if (sceneId && $('details').open) renderSceneDialog();
  try {
    const res = await fetch('/api/' + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
      body: JSON.stringify(payload),
    });
    if (res.status === 401) {
      location.reload();
      return;
    }
    const result = await res.json();
    if (!res.ok) throw Error(result.error || '操作失败');
    if (path === 'scene') {
      receipts = result.receipts;
      const ok = receipts.filter((r) => r.status === 'confirmed').length;
      notice('场景已确认 ' + ok + ' / ' + receipts.length + ' 项');
    } else notice(result.receipts[0].message);
  } catch (error) {
    const message = error instanceof TypeError ? '连接中断，请同步后核对设备状态' : error.message;
    notice(message);
    if (path === 'scene') sceneError = message;
  } finally {
    busy = false;
    await sync(true);
    renderRoom();
    if (sceneId && $('details').open) renderSceneDialog();
  }
}

$('room-select').addEventListener('change', (e) => selectRoom(e.target.value));
$('filter-room').addEventListener('change', renderInventory);
$('filter-query').addEventListener('input', renderInventory);
$('spread-amount').addEventListener('input', e => {
  const value = e.target.valueAsNumber;
  $('spread-control').querySelector('output').value = value + '%';
  viewer?.setSeparation(value / 100);
});
$('room-devices').addEventListener(
  'toggle',
  (e) => {
    if (!e.target.classList?.contains('device-more')) return;
    const key = e.target.dataset.moreKey;
    if (!key) return;
    if (e.target.open) expandedDevices.add(key);
    else expandedDevices.delete(key);
  },
  true,
);
$('room-devices').addEventListener('input', (e) => {
  if (e.target.type !== 'range') return;
  const el = e.target;
  el.style.setProperty('--amount', ((+el.value - el.min) * 100) / (el.max - el.min) + '%');
  const out = el.closest('.device')?.querySelector('output[for="' + el.id + '"]') || el.closest('.device')?.querySelector('output');
  if (out) out.textContent = el.value + (el.dataset.unit ?? '%');
});
$('room-devices').addEventListener('change', (e) => {
  const el = e.target;
  if (!el.matches('input[data-device]') || !el.value || !el.validity.valid) return;
  if (el.dataset.prop) {
    dispatch('command', {
      id: el.dataset.device,
      action: 'set_prop',
      value: { prop: el.dataset.prop, value: Number(el.value) },
    });
  } else {
    dispatch('command', { id: el.dataset.device, action: 'level', value: Number(el.value) });
  }
});
// Watch the whole workspace: hovering a card, holding a touch, or editing a field takes priority.
const captureInput = { capture: true, passive: true };
function isStepButton(event) {
  return !!event.target.closest?.('[data-turn]');
}
window.addEventListener('pointerdown', e => {
  pointersDown.add(e.pointerId);
  turntable.activity(isStepButton(e));
}, captureInput);
window.addEventListener('pointermove', e => {
  if (e.pointerType === 'mouse' && !e.buttons) pointersDown.delete(e.pointerId);
  turntable.activity(true);
}, captureInput);
for (const name of ['pointerup', 'pointercancel']) window.addEventListener(name, e => {
  pointersDown.delete(e.pointerId);
  turntable.activity(true);
}, captureInput);
window.addEventListener('wheel', () => turntable.activity(), captureInput);
for (const name of ['keydown', 'keyup']) window.addEventListener(name, e => {
  turntable.activity(isStepButton(e));
}, captureInput);
for (const name of ['focusin', 'focusout']) document.addEventListener(name, e => {
  if (e.target.matches(textEditor)) queueMicrotask(() => turntable.activity());
});
for (const id of ['details', 'mijia-settings', 'monitor-settings-dialog']) {
  const el = $(id);
  if (el) new MutationObserver(() => turntable.activity()).observe(el, { attributes: true, attributeFilter: ['open'] });
}
function resumeAfterBlur() {
  pointersDown.clear();
  turntable.activity();
}
window.addEventListener('blur', resumeAfterBlur);
document.addEventListener('visibilitychange', resumeAfterBlur);

document.addEventListener('click', (e) => {
  turntable.activity(isStepButton(e));
  if (!e.target.closest('.directory') && !$('directory-card').hidden) setDirectory(false);
  if (!e.target.closest('.tools-region') && $('tools-toggle').getAttribute('aria-expanded') === 'true') setTools(false);
  const b = e.target.closest('button');
  if (!b || b.disabled) return;
  if (renovation?.active) return;
  if (b.dataset.panel) setPanel(b.dataset.panel === activePanel ? null : b.dataset.panel, true);
  else if (b.hasAttribute('data-close-panel')) setPanel(null, true);
  else if (b.id === 'directory-toggle') setDirectory($('directory-card').hidden);
  else if (b.id === 'tools-toggle') setTools(b.getAttribute('aria-expanded') !== 'true');
  else if (b.id === 'ren-enter') openRenovation();
  else if (b.id === 'clean-enter' || b.id === 'clean-exit') setClean(!clean);
  else if (b.id === 'fullscreen-toggle') toggleFullscreen();
  else if (b.dataset.view) {
    setView(b.dataset.view);
    const url = new URL(location.href);
    if (view === 'iso') url.searchParams.delete('view');
    else url.searchParams.set('view', view);
    history.replaceState(history.state, '', url);
  }
  else if (b.dataset.finish) {
    finish = b.dataset.finish;
    showAppearance();
    rememberAppearance(finishKey, finish);
  } else if (b.id === 'night-toggle') {
    time = time === 'night' ? 'day' : 'night';
    showAppearance();
    rememberAppearance(timeKey, time);
  } else if (b.id === 'focus-room') {
    viewer?.focusRoom();
  } else if (b.dataset.roomShortcut) {
    setDirectory(false);
    openRoom(b.dataset.roomShortcut);
    $('room-panel-title').focus({ preventScroll: true });
  } else if (b.dataset.locate) {
    focusDevice(b.dataset.locate);
  } else if (b.dataset.placeAnchor) {
    const dev = resolvedDevices().find((item) => item.id === b.dataset.placeAnchor);
    if (!dev) return;
    startAnchorPick({
      id: dev.id,
      name: dev.name,
      room: dev.room,
      kind: dev.kind,
      anchor: dev.anchor || null,
      onDone(anchor) {
        persistDeviceAnchor(dev.id, anchor);
      },
    });
  } else if (b.dataset.anchorHeight && anchorPickState) {
    anchorPickState.heightMode = b.dataset.anchorHeight;
    setAnchorHeightPreset(anchorPickState.heightMode);
    viewer?.setAnchorHeightMode(anchorPickState.heightMode);
  } else if (b.id === 'anchor-reset' && anchorPickState) {
    const active = anchorPickState;
    anchorPickState = null;
    $('anchor-picker').hidden = true;
    viewer?.cancelAnchorPick(false);
    active.onDone?.(null);
  } else if (b.id === 'anchor-cancel' && anchorPickState) {
    stopAnchorPick(true);
  } else if (b.dataset.device) {
    if (b.dataset.action === 'mode' && b.getAttribute('aria-pressed') === 'true') return;
    if (b.dataset.action === 'set_prop') {
      if (b.dataset.propType === 'enum' && b.getAttribute('aria-pressed') === 'true' && !b.dataset.writeOnly) return;
      let val = null;
      if (b.dataset.propType === 'bool') val = b.dataset.value === 'true';
      else if (b.dataset.propType === 'enum') {
        const raw = b.dataset.value ?? '';
        val = /^-?\d+$/.test(raw) ? Number(raw) : raw;
      }
      dispatch('command', {
        id: b.dataset.device,
        action: 'set_prop',
        value: { prop: b.dataset.prop, value: val },
      });
      return;
    }
    dispatch('command', {
      id: b.dataset.device,
      action: b.dataset.action,
      value: b.hasAttribute('data-value') ? Number(b.dataset.value) : null,
    });
  } else if (b.dataset.scene && !busy) {
    sceneId = b.dataset.scene;
    receipts = null;
    sceneError = '';
    renderSceneDialog();
  } else if (b.dataset.dialogAction === 'close') $('details').close();
  else if (b.dataset.dialogAction === 'logout') {
    fetch('/api/auth/logout', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
      body: '{}',
    }).finally(() => location.reload());
  } else if (b.dataset.dialogAction === 'mijia-settings') {
    outdoor.close();
    $('details').close();
    mijiaSettings.open($('connection'));
  } else if (b.id === 'room-settings' || b.id === 'inventory-settings' || b.hasAttribute('data-open-mijia-settings')) {
    outdoor.close();
    mijiaSettings.open(b);
  } else if (b.dataset.dialogAction === 'refresh') {
    sync(true).then(() => {
      if ($('details').open && !sceneId) showConnection();
    });
  } else if (b.dataset.dialogAction === 'run' && sceneId) dispatch('scene', { id: sceneId });
  else if (b.id === 'connection') showConnection();
  else if (b.id === 'refresh')
    sync(true).then(() =>
      notice(networkFailed || !data?.connected ? '未能同步，请检查连接' : '设备状态已同步'),
    );
  else if (b.id === 'zoom-in') viewer?.zoom(1.18);
  else if (b.id === 'zoom-out') viewer?.zoom(1 / 1.18);
  else if (b.id === 'reset-view') viewer?.reset();
  else if (b.dataset.turn) turntable.step(Number(b.dataset.turn));
  else if (b.id === 'auto-turn') {
    const next = !autoTurnEnabled();
    turnChoice = next ? 'on' : 'off';
    try { localStorage.setItem(turnKey, turnChoice); } catch { /* Keep the choice for this visit. */ }
    refreshTurnControl(next);
  } else if (b.id === 'hotspots-button') {
    pins = !pins;
    pinsUserTouched = true;
    b.setAttribute('aria-pressed', String(pins));
    viewer?.setPins(pins);
  } else if (b.id === 'height-button') {
    full = !full;
    b.setAttribute('aria-pressed', String(full));
    viewer?.setFull(full);
  } else if (b.id === 'labels-button') {
    labels = !labels;
    b.setAttribute('aria-pressed', String(labels));
    viewer?.setLabels(labels);
  }
});
document.addEventListener('keydown', (event) => {
  if (renovation?.active) {
    if (event.key === 'Escape' && event.target.type !== 'search') closeRenovation();
    return;
  }
  if (event.key === 'Escape' && anchorPickState) {
    stopAnchorPick(true);
    return;
  }
  if (event.key !== 'Escape' || $('details').open || $('mijia-settings').open || $('monitor-settings-dialog')?.open || $('outdoor-card').hasAttribute('data-open')) return;
  if (document.documentElement.classList.contains('pseudo-fullscreen')) {
    document.documentElement.classList.remove('pseudo-fullscreen');
    setClean(false);
    syncFullscreen();
  } else if (clean) setClean(false);
  else if (!$('directory-card').hidden) {
    setDirectory(false);
    $('directory-toggle').focus();
  } else if ($('tools-toggle').getAttribute('aria-expanded') === 'true') {
    setTools(false);
    $('tools-toggle').focus();
  } else if (activePanel) setPanel(null, true);
});
narrowLayout.addEventListener('change', () => setDirectory(false));
$('details').addEventListener('close', () => {
  sceneId = '';
});
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) sync();
});
selectRoom(activeRoom);
setPanel(narrowLayout.matches ? null : 'room-panel');
showAppearance();
setView(view);
sync(true);
initViewer();
if (new URLSearchParams(location.search).get('mode') === 'renovation') openRenovation();
setInterval(() => sync(), 8000);
