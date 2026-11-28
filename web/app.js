import { rooms } from './plan.js';
import { icon, hydrateIcons } from './icons.js';
import { createViewer } from './viewer.js';
import { drawings } from './drawings.js';
import { createTurntable } from './turntable.js';
import { createOutdoor } from './outdoor.js';
import { createMonitor } from './monitor.js';

const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const getRoom = (id) => rooms.find((r) => r.id === id);
const types = { light: '灯光', cover: '窗帘', climate: '空调', switch: '插座', sensor: '传感器' };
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
  available: () => viewer && isOrbitView(view) && !renovation?.active && !document.hidden && !pointersDown.size && !$('workspace').hasAttribute('data-monitor-overlay') &&
    !$('details').open && !$('outdoor-card').hasAttribute('data-open') && !document.activeElement?.matches(textEditor),
  automatic: autoTurnEnabled,
  reducedMotion: () => reducedMotion.matches,
});
function refreshTurnControl() {
  $('auto-turn').setAttribute('aria-pressed', String(autoTurnEnabled()));
  turntable.activity();
}
reducedMotion.addEventListener('change', refreshTurnControl);

function rememberAppearance(key, value) {
  const url = new URL(location.href);
  url.searchParams.set('style', finish);
  url.searchParams.set('time', time);
  if (key === themeKey) url.searchParams.set('theme', value);
  history.replaceState(history.state, '', url);
  try { localStorage.setItem(key, value); } catch { /* The link still records both choices. */ }
}

hydrateIcons();
const monitor = createMonitor(() => turntable.activity());
const outdoor = createOutdoor(sky => viewer?.setWeather(sky), () => turntable.activity());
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
  return d.on ? '已开启' : '已关闭';
}
function statusDetail(d) {
  const show =
    d.online &&
    d.value != null &&
    (d.kind === 'cover' || ((d.kind === 'light' || d.kind === 'climate') && d.on && d.cap.includes('level')));
  return stateText(d) + (show ? ' · ' + d.value + (d.unit || '') : '');
}
function selectRoom(id) {
  if (!getRoom(id)) return;
  if (id !== activeRoom) $('room-devices').scrollTop = 0;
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
  $('workspace').classList.toggle('flat', flat);
  $('spread-control').hidden = mode !== 'exploded' || !viewer;
  for (const el of document.querySelectorAll('.camera-tools button:not(#clean-enter)')) el.disabled = flat || !viewer;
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
  setView('plan');
  $('gesture-text').textContent = '三维不可用 · 点选实户图切换房间';
  renovation?.viewerChanged();
}
async function initViewer() {
  try {
    viewer = await createViewer($('canvas-mount'), $('labels'), $('model-frame'), openRoom, focusDevice, fallback);
    viewer.setWeather(outdoor.sky());
    $('model-status').hidden = true;
    showAppearance();
    viewer.select(activeRoom);
    viewer.update(data?.devices || []);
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
    const weather = $('outdoor-card');
    if (weather.hasAttribute('data-open')) {
      if (weather.hidePopover) weather.hidePopover();
      else $('outdoor-close').click();
    }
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
  const device = data?.devices.find((item) => item.id === id);
  if (!device) return;
  openRoom(device.room);
  const card = $('room-devices').querySelector('[data-slot="' + id + '"]');
  if (!card) return;
  card.tabIndex = -1;
  card.focus({ preventScroll: true });
  card.scrollIntoView({ block: 'nearest', inline: 'nearest' });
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
  setDirectory(false);
  setTools(false);
  $('workspace').classList.toggle('clean', on);
  $('clean-exit').hidden = !on;
  const target = on ? 'clean-exit' : $('tools-toggle').getClientRects().length ? 'tools-toggle' : 'clean-enter';
  $(target).focus({ preventScroll: true });
}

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
function deviceCard(d) {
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
    control =
      '<div class="range-row"><label for="' +
      id +
      '">' +
      text +
      '</label><output for="' +
      id +
      '">' +
      (known ? value + '%' : '—') +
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
  }
  return (
    '<article class="device" data-slot="' +
    d.id +
    '"><div class="device-top"><span class="device-icon ' +
    d.kind +
    '">' +
    icon(d.kind) +
    '</span><div class="device-title"><strong>' +
    esc(d.name) +
    '</strong><small>' +
    esc(stateText(d)) +
    '</small></div>' +
    head +
    '</div>' +
    control +
    '</article>'
  );
}
function renderRoom() {
  const room = getRoom(activeRoom);
  $('room-name').textContent = room.name;
  $('room-symbol').innerHTML = icon(room.icon);
  if (!data) return;
  const devices = data.devices.filter((d) => d.room === activeRoom);
  $('room-meta').textContent =
    data.mode === 'live'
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
  $('room-devices').innerHTML = devices.map(deviceCard).join('');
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
  const devices = (data?.devices || []).filter(
    (d) =>
      (!room || d.room === room) &&
      [d.name, getRoom(d.room).name, types[d.kind]].some((s) => s.toLowerCase().includes(query)),
  );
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
  $('dialog-body').innerHTML = !data
    ? '<p>尚未取得家庭数据，请稍后再同步。</p>'
    : live
      ? '<p>当前使用 Home Assistant 接入的小米家庭。已绑定 ' +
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
  $('dialog-actions').innerHTML = '<button class="primary" data-dialog-action="refresh">同步状态</button>';
  if (!$('details').open) $('details').showModal();
}
function actionText(d, action, value) {
  if (action === 'level')
    return (
      (d.kind === 'light' ? '亮度 ' : d.kind === 'cover' ? '打开比例 ' : '设定温度 ') +
      value +
      (d.unit || (d.kind === 'climate' ? '' : '%'))
    );
  return { on: '开启', off: '关闭', open: '打开', close: '合拢' }[action];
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
  if (!$('details').open) $('details').showModal();
}
function paintConnectivity() {
  const ok = !networkFailed && !!data?.connected;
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
    if (!res.ok) throw Error();
    const next = await res.json();
    if (seq !== epoch) return;
    const changed = networkFailed || JSON.stringify(data?.devices) !== JSON.stringify(next.devices);
    const first = !data;
    data = next;
    networkFailed = false;
    monitor.receive(next, performance.now() - start);
    if (first) renderScenes();
    if (changed || force) {
      $('metric-device-label').textContent = data.mode === 'live' ? '已绑定' : '设备';
      $('metric-devices').textContent = data.devices.filter((d) => d.bound).length;
      $('metric-on').textContent = data.connected
        ? data.devices.filter((d) => d.online && d.on === true && d.kind !== 'cover').length
        : '—';
      $('metric-on').parentElement.title = '已开启的灯光、空调和插座';
      renderRoom();
      viewer?.update(data.devices);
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
$('room-devices').addEventListener('input', (e) => {
  if (e.target.type !== 'range') return;
  const el = e.target;
  el.style.setProperty('--amount', ((+el.value - el.min) * 100) / (el.max - el.min) + '%');
  el.closest('.device').querySelector('output').textContent = el.value + '%';
});
$('room-devices').addEventListener('change', (e) => {
  const el = e.target;
  if (!el.matches('input[data-device]') || !el.value || !el.validity.valid) return;
  dispatch('command', { id: el.dataset.device, action: 'level', value: Number(el.value) });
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
new MutationObserver(() => turntable.activity()).observe($('details'), { attributes: true, attributeFilter: ['open'] });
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
  } else if (b.dataset.device)
    dispatch('command', {
      id: b.dataset.device,
      action: b.dataset.action,
      value: b.hasAttribute('data-value') ? Number(b.dataset.value) : null,
    });
  else if (b.dataset.scene && !busy) {
    sceneId = b.dataset.scene;
    receipts = null;
    sceneError = '';
    renderSceneDialog();
  } else if (b.dataset.dialogAction === 'close') $('details').close();
  else if (b.dataset.dialogAction === 'refresh') {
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
    turnChoice = autoTurnEnabled() ? 'off' : 'on';
    try { localStorage.setItem(turnKey, turnChoice); } catch { /* Keep the choice for this visit. */ }
    refreshTurnControl();
  } else if (b.id === 'hotspots-button') {
    pins = !pins;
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
  if (event.key !== 'Escape' || $('details').open || $('outdoor-card').hasAttribute('data-open')) return;
  if (clean) setClean(false);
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
