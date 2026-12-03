const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const value = n => Number.isFinite(n) ? String(n) : '—';
const rate = n => Number.isFinite(n) ? n.toLocaleString('zh-CN', { maximumFractionDigits: 1 }) : '—';
const speedRate = n => Number.isFinite(n) ? n.toLocaleString('zh-CN', { maximumFractionDigits: n > 0 && n < 1 ? 2 : 1 }) : '—';
const formatBytes = b => {
  if (!Number.isFinite(b) || b < 0) return '';
  const tib = 1024 ** 4, gib = 1024 ** 3, mib = 1024 ** 2;
  if (b >= tib) return (b / tib).toFixed(2) + ' TiB';
  if (b >= gib) return (b / gib).toFixed(b >= 100 * gib ? 0 : 1) + ' GiB';
  return Math.round(b / mib) + ' MiB';
};
const clock = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
const timeOf = sec => clock.format(sec * 1000);
const palette = ['var(--signal)', 'var(--wire)', 'var(--meter-other)'];
const wide = matchMedia('(min-width: 1160px) and (min-height: 650px)');

function topScale(numbers) {
  const high = Math.max(1, ...numbers.filter(Number.isFinite));
  const power = 10 ** Math.floor(Math.log10(high));
  return ([1, 2, 5, 10].find(n => n >= high / power) || 10) * power;
}

// Each cubic stays inside its two observations. Gaps and outages start a new path.
function waveform(samples, now, windowSeconds, width, height, peak) {
  let line = '', area = '', segment = '', first, last, previousTime;
  const end = () => {
    if (!segment) return;
    line += segment + (first[0] === last[0] ? 'h.1' : '');
    area += segment + 'L' + last[0] + ',' + height + 'H' + first[0] + 'Z';
    segment = '';
  };
  for (const [stamp, magnitude] of samples) {
    if (stamp < now - windowSeconds || stamp > now + 5) continue;
    if (!Number.isFinite(magnitude)) { end(); last = null; continue; }
    if (stamp - previousTime > 90) end();
    const x = Math.min(width - 2, Math.max(2, 2 + (stamp - now + windowSeconds) / windowSeconds * (width - 4)));
    const y = height - 2 - Math.min(1, magnitude / peak) * (height - 4);
    const next = [Number(x.toFixed(2)), Number(y.toFixed(2))];
    if (!segment) { first = next; segment = 'M' + next; }
    else {
      const mid = ((last[0] + next[0]) / 2).toFixed(2);
      segment += 'C' + mid + ',' + last[1] + ' ' + mid + ',' + next[1] + ' ' + next;
    }
    last = next; previousTime = stamp;
  }
  end();
  return { line, area, last };
}

function marker(id, point) {
  const el = $(id);
  el.setAttribute('visibility', point ? 'visible' : 'hidden');
  if (point) { el.setAttribute('cx', point[0]); el.setAttribute('cy', point[1]); }
}

function plot(net, rtts, lastRtt) {
  const { download, upload } = net.history;
  const peak = topScale([...download, ...upload].map(p => p[1]));
  const args = [net.time, net.window, 260, 66, peak];
  const down = waveform(download, ...args), up = waveform(upload, ...args);
  $('wan-down-line').setAttribute('d', down.line);
  $('wan-up-line').setAttribute('d', up.line);
  $('wan-area').setAttribute('d', down.area);
  marker('wan-down-point', down.last); marker('wan-up-point', up.last);
  $('wan-peak').textContent = '0–' + peak + ' Mbit/s';
  $('wan-plot').setAttribute('aria-label', '近五分钟网络流量，当前下载 ' + speedRate(net.download) + '，上传 ' + speedRate(net.upload) + ' Mbit/s');
  $('monitor-mini-line').setAttribute('d', waveform(download, net.time, net.window, 48, 16, peak).line);
  const now = Date.now() / 1000;
  const span = Math.max(8, Math.min(net.window, now - (rtts[0]?.[0] ?? now)));
  $('response-line').setAttribute('d', waveform(rtts, now, span, 80, 20, topScale(rtts.map(p => p[1]))).line);
  $('panel-rtt').textContent = lastRtt == null ? '—' : lastRtt + ' ms';
}

function resources(net, devices, connected, provider) {
  const c = net.clients;
  for (const key of ['total', 'wifi', 'wired', 'other']) $('clients-' + key).textContent = value(c[key]);
  let end = 0;
  const arcs = ['wifi', 'wired', 'other'].flatMap((key, i) => {
    if (!c.total || !c[key]) return [];
    const start = end; end += c[key] / c.total * 100;
    return [palette[i] + ' ' + start + '% ' + end + '%'];
  });
  const ring = $('clients-ring');
  ring.style.background = arcs.length ? 'conic-gradient(from -90deg,' + arcs.join(',') + ')' : '';
  ring.setAttribute('aria-label', '接入终端 ' + value(c.total) + ' 台，无线 ' + value(c.wifi) + '，有线 ' + value(c.wired) + '，未分类 ' + value(c.other));
  const nasMeta = $('nas-meta');
  if (nasMeta) {
    nasMeta.textContent = net.nas?.model
      ? net.nas.model + (Number.isFinite(net.nas.temperature) ? ' · ' + net.nas.temperature + '°C' : '')
      : 'NAS';
  }
  const meters = document.createDocumentFragment();
  for (const v of net.volumes) {
    const row = document.createElement('div'), label = document.createElement('div');
    const name = document.createElement('span'), percent = document.createElement('b'), meter = document.createElement('meter');
    row.className = 'nas-volume'; label.className = 'nas-label';
    row.toggleAttribute('data-high', v.alert || v.percent >= 85);
    name.textContent = v.host + ' · ' + v.volume;
    percent.textContent = v.percent == null ? '待采样' : (v.alert ? '△ ' : '') + rate(v.percent) + '%';
    meter.min = 0; meter.max = 100; meter.value = v.percent ?? 0;
    meter.hidden = v.percent == null;
    meter.setAttribute('aria-label', name.textContent + '使用率');
    const tip = [];
    if (Number.isFinite(v.used_bytes) && Number.isFinite(v.total_bytes) && v.total_bytes > 0) {
      tip.push(`已用 ${formatBytes(v.used_bytes)} / ${formatBytes(v.total_bytes)}（剩余 ${formatBytes(Math.max(0, v.total_bytes - v.used_bytes))}）`);
    }
    tip.push(v.time ? '最近记录 ' + timeOf(v.time) + (v.alert ? ' · 容量提醒' : '') : '尚无有效读数');
    row.title = tip.join(' · ');
    label.append(name, percent); row.append(label, meter); meters.append(row);
  }
  if (!net.volumes.length) {
    const empty = document.createElement('span'); empty.className = 'nas-empty'; empty.textContent = '存储卷未绑定'; meters.append(empty);
  }
  $('nas-meters').replaceChildren(meters);
  const bound = devices.filter(d=>d.bound);
  $('fleet-count').textContent = (connected ? bound.filter(d=>d.online).length : '—') + ' / ' + bound.length;
  const strip = provider === 'mijia' && bound.length ? bound : devices;
  $('fleet-strip').replaceChildren(...strip.map(d => {
    const bit = document.createElement('i');
    bit.dataset.state = !d.bound || !connected ? 'unknown' : d.online ? 'online' : 'offline';
    bit.title = d.name + ' · ' + ({ unknown:'未知', online:'在线', offline:'离线' })[bit.dataset.state];
    return bit;
  }));
}

function logRow(item, animate) {
  const row = document.createElement('li'), when = document.createElement('time'), topic = document.createElement('b'), content = document.createElement('span');
  row.dataset.key = item.key; row.dataset.level = item.level; row.dataset.topic = item.topic;
  if (animate) row.className = 'arrived';
  when.dateTime = new Date(item.time * 1000).toISOString();
  when.textContent = timeOf(item.time); topic.textContent = item.topic; content.textContent = item.text;
  row.append(when, topic, content); return row;
}

export function createMonitor(activity, { onSaved, onNotice, onOpenSettings } = {}) {
  const workspace = $('workspace'), aside = $('monitoring'), trigger = $('monitor-toggle'), scroll = $('log-scroll');
  const explicit = new URLSearchParams(location.search).get('monitor');
  let wideOpen = true, smallOpen = false;
  try { wideOpen = localStorage.getItem('julong.monitor.wide') !== 'off'; } catch { /* Private session. */ }
  if (explicit === 'open' || explicit === 'compact') {
    if (wide.matches) wideOpen = explicit === 'open'; else smallOpen = explicit === 'open';
  }
  let current, open, lost = false, following = true, frozen = [], browserEvents = [], clientId = 0, rtts = [];
  function events() {
    const server = (current?.monitor?.events || []).map(e => ({ ...e, key: current.monitor.stream + '-' + e.id }));
    return [...server, ...browserEvents].sort((a,b)=>a.time-b.time).slice(-100);
  }
  function drawLog(rebuild = false) {
    if (!open || !following && !rebuild) return;
    const filter = $('log-filter').value;
    const items = (following ? events() : frozen).filter(e => filter === 'all' || e.topic === filter || e.level === filter);
    const list = $('log-lines');
    if (!items.length) {
      const li = document.createElement('li'); li.className = 'log-empty';
      li.textContent = filter === 'warn' ? '当前没有告警记录' : filter === 'CTRL' ? '尚无设备动作' : '等待采样…';
      list.replaceChildren(li); return;
    }
    const firstKey = items[0].key;
    if (!rebuild) while (list.firstChild && list.firstChild.dataset.key !== firstKey) list.firstChild.remove();
    if (rebuild || [...list.children].some((li,i)=>li.dataset.key !== items[i]?.key)) list.replaceChildren();
    const existing = list.children.length;
    for (const item of items.slice(existing)) list.append(logRow(item, !!existing));
    scroll.scrollTop = scroll.scrollHeight;
  }
  function follow(on) {
    if (on === following) return;
    if (!on) frozen = events();
    following = on;
    $('event-card').toggleAttribute('data-paused', !on);
    $('log-follow').textContent = on ? '暂停滚动' : '继续滚动';
    if (on) drawLog(true);
  }
  $('log-follow').addEventListener('click', () => follow(!following));
  $('log-filter').addEventListener('change', () => drawLog(true));
  scroll.addEventListener('scroll', () => {
    if (following && scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop > 4) follow(false);
  }, { passive: true });
  new ResizeObserver(() => {
    if (open && following) scroll.scrollTop = scroll.scrollHeight;
  }).observe(scroll);
  function show() {
    if (!current?.monitor) return;
    const net = current.monitor;
    const cfgBtn = $('monitor-settings');
    if (cfgBtn) cfgBtn.hidden = current.provider !== 'mijia';
    $('monitor-source').textContent = net.source === 'demo'
      ? '演示数据'
      : current.provider === 'mijia'
        ? (net.router?.name ? '小米路由器 · ' + net.router.name : '实户 · 米家直连')
        : net.configured ? '实户 · HA' : '实户 · 未配置';
    $('monitor-stamp').textContent = timeOf(net.time);
    $('monitor-stamp').dateTime = new Date(net.time * 1000).toISOString();
    const status = lost || !current.connected ? 'stale' : net.wan;
    aside.toggleAttribute('data-stale', status === 'stale');
    $('wan-state').dataset.status = status;
    $('wan-state').textContent = 'WAN · ' + ({ online:'已连接', offline:'已断开', unbound:'未绑定', unknown:'待采样', stale:'同步中断' })[status];
    $('net-down').textContent = speedRate(net.download); $('net-up').textContent = speedRate(net.upload);
    plot(net, rtts, lost ? null : rtts.at(-1)?.[1]);
    if (open) { resources(net, current.devices, current.connected && !lost, current.provider); drawLog(); }
  }
  function layout(focus = false) {
    open = wide.matches ? wideOpen : smallOpen;
    workspace.dataset.monitor = open ? 'open' : 'compact';
    workspace.toggleAttribute('data-monitor-overlay', open && !wide.matches);
    aside.hidden = !open; trigger.hidden = open;
    trigger.setAttribute('aria-expanded', String(open));
    if (focus) (open ? $('monitor-close') : trigger).focus({ preventScroll: true });
    show();
    if (open) drawLog(true);
    activity();
  }
  function toggle(on, focus = true) {
    if (wide.matches) {
      wideOpen = on;
      try { localStorage.setItem('julong.monitor.wide', on ? 'on' : 'off'); } catch { /* Private session. */ }
    } else smallOpen = on;
    layout(focus);
  }
  $('monitor-close').addEventListener('click', () => toggle(false));
  trigger.addEventListener('click', () => toggle(true));
  wide.addEventListener('change', () => layout());
  document.addEventListener('keydown', e => {
    if (
      e.key === 'Escape' &&
      open &&
      !wide.matches &&
      !$('details').open &&
      !$('mijia-settings')?.open &&
      !$('monitor-settings-dialog')?.open &&
      !$('outdoor-card').hasAttribute('data-open')
    ) {
      e.stopImmediatePropagation(); toggle(false);
    }
  }, true);

  const cfgBtn = $('monitor-settings');
  const dlg = $('monitor-settings-dialog');
  const routerList = $('monitor-router-list');
  const cfgStatus = $('monitor-settings-status');
  const cfgSync = $('monitor-settings-sync');
  const cfgSave = $('monitor-settings-save');
  const cfgCancel = $('monitor-settings-cancel');
  let selectedDid = '';
  let routerBusy = false;

  function setCfgStatus(text, isErr = false) {
    if (!cfgStatus) return;
    cfgStatus.textContent = text || '';
    cfgStatus.className = 'settings-status' + (isErr ? ' err' : '');
  }
  function setCfgBusy(next) {
    routerBusy = next;
    if (cfgSync) cfgSync.disabled = next;
    if (cfgSave) cfgSave.disabled = next;
    if (cfgCancel) cfgCancel.disabled = next;
  }
  function renderRouters(payload) {
    if (!routerList) return;
    selectedDid = payload?.router_did || '';
    const routers = payload?.routers || [];
    const cards = [
      `<label class="router-option" data-selected="${selectedDid === ''}">` +
      `<input type="radio" name="monitor-router" value=""${selectedDid === '' ? ' checked' : ''}>` +
      `<div class="router-option-body"><strong>不绑定路由器</strong><small>仅保留米家设备在线总览与操作日志</small></div></label>`,
      ...routers.map(r => {
        const active = selectedDid === r.did;
        const place = r.home && r.mijia_room && r.home !== r.mijia_room ? `${r.home} · ${r.mijia_room}` : (r.mijia_room || r.home || '米家账号');
        const caps = (r.caps || []).map(c => `<span>${esc(c)}</span>`).join('');
        return (
          `<label class="router-option" data-selected="${active}">` +
          `<input type="radio" name="monitor-router" value="${esc(r.did)}"${active ? ' checked' : ''}>` +
          `<div class="router-option-body">` +
          `<strong><span class="setting-dot ${r.online ? 'on' : 'off'}"></span>${esc(r.name)}</strong>` +
          `<small>${r.online ? '在线' : '离线'} · ${esc(place)}${r.model ? ` · <code>${esc(r.model)}</code>` : ''}</small>` +
          (caps ? `<div class="router-caps">${caps}</div>` : '') +
          `</div></label>`
        );
      }),
    ];
    if (!routers.length) {
      cards.push('<p class="settings-empty">未在当前米家账号中发现支持速率监测的小米路由器，可点“同步路由器列表”重试。</p>');
    }
    routerList.innerHTML = cards.join('');
  }
  async function loadRouterSettings() {
    setCfgBusy(true);
    setCfgStatus('正在读取小米路由器列表…');
    try {
      const res = await fetch('/api/mijia/monitor', { cache: 'no-store' });
      if (res.status === 401) { location.reload(); return; }
      const body = await res.json();
      if (!res.ok) throw Error(body.error || '读取家庭网络设置失败');
      renderRouters(body);
      setCfgStatus(body.routers?.length ? '选择绑定一台路由器即可实时显示网速与接入终端。' : '');
    } catch (err) {
      setCfgStatus(err.message || '读取家庭网络设置失败', true);
    } finally {
      setCfgBusy(false);
    }
  }
  if (cfgBtn && dlg) {
    cfgBtn.addEventListener('click', () => {
      onOpenSettings?.();
      if (!dlg.open) dlg.showModal();
      activity?.();
      loadRouterSettings();
    });
    routerList.addEventListener('change', e => {
      if (e.target.name !== 'monitor-router') return;
      selectedDid = e.target.value;
      for (const el of routerList.querySelectorAll('.router-option')) {
        const input = el.querySelector('input[type="radio"]');
        el.dataset.selected = String(!!input?.checked);
      }
    });
    cfgSync.addEventListener('click', async () => {
      if (routerBusy) return;
      setCfgBusy(true);
      setCfgStatus('正在从米家云端同步路由器列表…');
      try {
        const res = await fetch('/api/mijia/sync', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
          body: '{}',
        });
        if (res.status === 401) { location.reload(); return; }
        const body = await res.json();
        if (!res.ok) throw Error(body.error || '同步路由器失败');
        await loadRouterSettings();
      } catch (err) {
        setCfgStatus(err.message || '同步路由器失败', true);
        setCfgBusy(false);
      }
    });
    cfgSave.addEventListener('click', async () => {
      if (routerBusy) return;
      setCfgBusy(true);
      setCfgStatus('正在保存家庭网络数据源…');
      try {
        const res = await fetch('/api/mijia/monitor', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
          body: JSON.stringify({ router_did: selectedDid }),
        });
        if (res.status === 401) { location.reload(); return; }
        const body = await res.json();
        if (!res.ok) throw Error(body.error || '保存家庭网络设置失败');
        dlg.close();
        const bound = (body.routers || []).find(r => r.did === body.router_did);
        onNotice?.(bound ? `已将家庭网络绑定至「${bound.name}」` : '已解除家庭网络路由器绑定');
        await onSaved?.();
      } catch (err) {
        setCfgStatus(err.message || '保存家庭网络设置失败', true);
      } finally {
        setCfgBusy(false);
      }
    });
    cfgCancel.addEventListener('click', () => dlg.close());
    dlg.addEventListener('close', () => {
      activity?.();
      if (cfgBtn.isConnected && !cfgBtn.hidden) cfgBtn.focus({ preventScroll: true });
    });
  }
  function browserLog(text, level) {
    browserEvents.push({ key: 'browser-' + ++clientId, time: Date.now()/1000, level, topic:'WEB', text });
    browserEvents = browserEvents.slice(-16);
  }
  layout();
  return {
    receive(home, ms) {
      if (lost) browserLog('面板连接恢复', 'ok');
      lost = false; current = home;
      const now = Date.now()/1000;
      rtts = rtts.filter(([t])=>t >= now-300).slice(-95);
      rtts.push([now, Math.round(ms)]);
      show();
    },
    disconnect() {
      if (!lost) { browserLog('面板连接中断，等待重新采样', 'warn'); rtts.push([Date.now()/1000, null]); }
      lost = true;
      if (current) show();
      else {
        $('wan-state').textContent = 'WAN · 等待面板连接';
        $('monitor-source').textContent = '同步中断'; drawLog();
      }
    },
  };
}
