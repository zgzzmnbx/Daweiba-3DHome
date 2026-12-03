import { icon } from './icons.js';

const $ = id => document.getElementById(id);
const dayMs = 86400000;
const chinaTime = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const modes = ['live', 'clear', 'rain', 'snow'];
const nameOf = { clear: '晴景', rain: '下雨', snow: '下雪', mixed: '雨夹雪' };
const shortDay = iso => iso.slice(5).replace('-', '/');
const dayInChina = now => new Date(now + 8 * 3600000).toISOString().slice(0, 10);
const ahead = n => n === 0 ? '今天' : n === 1 ? '明天' : n + '天后';
const clock = seconds => chinaTime.format(seconds * 1000);
const degrees = n => Number.isFinite(n) ? Math.round(n) + '°' : '—';

function nextEvents(calendar, today) {
  const start = Date.parse(today);
  const events = (calendar?.events || []).filter(e => e.end >= today).map(e => ({
    ...e, inDays: Math.max(0, Math.round((Date.parse(e.start) - start) / dayMs)),
  }));
  return events.sort((a, b) => a.inDays - b.inDays || a.start.localeCompare(b.start)).slice(0, 3);
}

function fillAir(type, strength) {
  const layer = document.querySelector('.rain-air');
  const key = type + strength;
  if (layer.dataset.particles === key) return;
  layer.dataset.particles = key;
  const fragment = document.createDocumentFragment();
  let seed = 137;
  function random() { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }
  const count = type === 'clear' ? 0 : (type === 'rain' ? 46 : 36) + strength * 23;
  for (let i = 0; i < count; i++) {
    const flake = type === 'snow' || (type === 'mixed' && i % 2 === 0);
    const p = document.createElement('i'), z = random(), seconds = flake ? 13 - z * 7 : 1.8 - z * .86;
    p.className = flake ? 'flake' : 'drop';
    const vars = { x: (random() * 113 - 2) + '%', alpha: (.19 + z * (flake ? .68 : .48)).toFixed(2),
      size: (flake ? 1.9 + z * 4.7 : .8 + z * .7) + 'px', length: (9 + z * 16) + 'px',
      fall: seconds + 's', offset: (-random() * seconds) + 's', sway: (12 + random() * 45) + 'px', back: (-12 + random() * 16) + 'px' };
    for (const [k, v] of Object.entries(vars)) p.style.setProperty('--' + k, v);
    fragment.append(p);
  }
  layer.replaceChildren(fragment);
}

export function createOutdoor(changeSky, interaction) {
  const workspace = $('workspace'), card = $('outdoor-card'), trigger = $('outdoor-toggle');
  const requested = new URLSearchParams(location.search).get('weather');
  let mode = modes.includes(requested) ? requested : 'live';
  let weather, calendar, calendarOffline = false, sky = 'clear';
  let weatherTimer, calendarTimer, autoHideTimer = 0, gettingWeather = false, gettingCalendar = false;

  function cancelAutoHide() {
    clearTimeout(autoHideTimer);
    autoHideTimer = 0;
  }
  function hideCard() {
    cancelAutoHide();
    if (!card.hasAttribute('data-open')) return;
    if ('hidePopover' in card) {
      try { card.hidePopover(); } catch { toggle(false); }
    } else toggle(false);
  }
  function scheduleAutoHide(ms = 2200) {
    if (!card.hasAttribute('data-open') || autoHideTimer) return;
    autoHideTimer = setTimeout(hideCard, ms);
  }

  function appearance() {
    const current = weather?.current;
    sky = mode === 'live' ? (weather?.status === 'fresh' ? current?.effect : null) || 'clear' : mode;
    const strength = mode === 'live' ? current?.strength || 1 : 2;
    workspace.dataset.weather = sky;
    fillAir(sky, strength);
    changeSky(sky);
    for (const b of card.querySelectorAll('[data-sky]')) b.setAttribute('aria-pressed', String(b.dataset.sky === mode));
    $('weather-mode-note').textContent = mode !== 'live' ? nameOf[mode] + '预览' :
      weather?.status === 'fresh' ? '跟随' + $('outside-place').textContent : '等待有效实况';
    $('outside-preview').hidden = mode === 'live';
    if (mode !== 'live') $('outside-preview').textContent = nameOf[mode] + '预览';
    trigger.title = mode === 'live' ? '查看' + $('outside-place').textContent + '天气与节日' : nameOf[mode] + '预览 · 查看当地实况';
  }

  function showWeather() {
    const current = weather?.current, stale = weather?.status === 'stale';
    if (weather?.location) {
      $('outdoor-title').textContent = weather.location;
      $('outside-place').textContent = weather.location === '天津市滨海新区' ? '滨海新区' : weather.location;
    }
    const glyph = !current ? 'cloud' : ['snow', 'mixed'].includes(current.effect) ? 'snow' :
      current.effect === 'rain' ? 'rain' : current.label.startsWith('晴') ? 'sun' : 'cloud';
    $('outside-icon').innerHTML = $('current-symbol').innerHTML = icon(glyph);
    $('outside-temp').textContent = (stale ? '上次 ' : '') + degrees(current?.temperature);
    $('current-temp').textContent = Number.isFinite(current?.temperature) ? current.temperature + '°' : '—';
    $('current-description').textContent = current ? (stale ? '上次天气 · ' : '') + current.label : '暂无天气';
    const metrics = [];
    if (Number.isFinite(current?.low) && Number.isFinite(current?.high)) metrics.push(degrees(current.low) + ' / ' + degrees(current.high));
    if (Number.isFinite(current?.wind)) metrics.push('风速 ' + current.wind + ' km/h');
    $('current-range').textContent = metrics.join(' · ');
    if (current) {
      const validDay = shortDay(dayInChina(current.time * 1000));
      const fetchedDay = shortDay(dayInChina(weather.retrieved * 1000));
      $('weather-stamp').textContent = ' · ' + validDay + ' ' + clock(current.time) + ' 有效 · ' +
        (stale || fetchedDay !== validDay ? fetchedDay + ' ' : '') + clock(weather.retrieved) + ' 取得' + (stale ? ' · 待更新' : '');
    } else $('weather-stamp').textContent = ' · 暂未取得，稍后重试';
    const graph = $('hourly-rain'), hours = current?.hours || [];
    $('precipitation-forecast').hidden = !hours.length;
    graph.replaceChildren();
    const max = Math.max(1, ...hours.map(h => h.mm || 0));
    for (const h of hours) {
      const li = document.createElement('li'), at = document.createElement('time'), bar = document.createElement('i'), value = document.createElement('b');
      at.textContent = clock(h.time).slice(0, 2) + '时';
      bar.style.height = (h.mm == null ? 0 : Math.max(1, h.mm / max * 13)) + 'px';
      value.textContent = h.mm ?? '—';
      li.append(at, bar, value); graph.append(li);
    }
    appearance();
  }

  function showCalendar() {
    const today = calendar && !calendarOffline ? calendar.today : dayInChina(Date.now());
    const events = nextEvents(calendar, today), list = $('holiday-list'), source = $('holiday-source');
    $('calendar-date').textContent = shortDay(today) + ' · 北京时间';
    list.replaceChildren();
    for (const e of events) {
      const li = document.createElement('li'), name = document.createElement('b'), range = document.createElement('span'), distance = document.createElement('em');
      name.textContent = e.name + ({ holiday: '假期', work: '补班', festival: '' })[e.kind];
      range.textContent = shortDay(e.start) + (e.end !== e.start ? '–' + shortDay(e.end) : '');
      distance.textContent = ahead(e.inDays); li.append(name, range, distance); list.append(li);
    }
    const first = events[0];
    $('outside-next').hidden = !first;
    if (first) $('outside-next').textContent = first.name + ({ work: '补班', holiday: '假期', festival: '' })[first.kind] + ' · ' + ahead(first.inDays);
    source.replaceChildren();
    const sources = calendar?.sources || [];
    for (const y of sources) {
      if (source.childNodes.length) source.append(' · ');
      const link = document.createElement(y.papers.length ? 'a' : 'span');
      if (y.papers.length) { link.href = y.papers[0]; link.target = '_blank'; link.rel = 'noreferrer'; }
      const state = y.status === 'fresh' ? '' : y.status === 'unavailable' ? '待同步' : '存档';
      link.textContent = y.year + ' 放假安排' + (state ? '（' + state + '）' : '');
      source.append(link);
    }
    if (calendar?.lunarSource) {
      if (source.childNodes.length) source.append(' · ');
      const link = document.createElement('a');
      link.href = calendar.lunarSource; link.target = '_blank'; link.rel = 'noreferrer';
      link.textContent = calendar.lunarComplete ? '农历' : '农历（待同步）';
      source.append(link);
    }
    if (calendarOffline || !sources.length) source.append(source.childNodes.length ? ' · 假期同步待恢复' : '假期同步待恢复');
  }

  async function load(path) {
    const response = await fetch(path, { cache: 'no-store' });
    if (!response.ok) throw new Error('outdoor service unavailable');
    return response.json();
  }
  async function syncWeather() {
    if (document.hidden || gettingWeather) return;
    gettingWeather = true; clearTimeout(weatherTimer);
    try { weather = await load('/api/weather'); }
    catch { weather = { ...weather, status: weather?.current ? 'stale' : 'unavailable' }; }
    finally { gettingWeather = false; }
    showWeather();
    weatherTimer = setTimeout(syncWeather, weather.status === 'fresh' ? 300000 : 90000);
  }
  async function syncCalendar() {
    if (document.hidden || gettingCalendar) return;
    gettingCalendar = true; clearTimeout(calendarTimer);
    try { calendar = await load('/api/holidays'); calendarOffline = false; }
    catch { calendarOffline = true; }
    finally { gettingCalendar = false; }
    showCalendar();
    const toMidnight = dayMs - (Date.now() + 8 * 3600000) % dayMs;
    const interval = !calendarOffline && calendar?.sources.every(s => s.status === 'fresh') ? 6 * 3600000 : 600000;
    calendarTimer = setTimeout(syncCalendar, Math.min(interval, toMidnight + 200));
  }
  function placeCard() {
    const box = trigger.getBoundingClientRect(), w = Math.min(310, innerWidth - 20);
    const left = Math.max(10, Math.min(box.left, innerWidth - w - 10));
    const top = Math.max(8, Math.min(box.bottom + 6, innerHeight - 360));
    card.style.setProperty('--weather-left', left + 'px');
    card.style.setProperty('--weather-top', top + 'px');
  }
  function toggle(open) {
    if (!open) cancelAutoHide();
    card.toggleAttribute('data-open', open);
    trigger.setAttribute('aria-expanded', String(open));
    if (open) placeCard();
    interaction();
  }
  if ('showPopover' in card) {
    card.addEventListener('beforetoggle', e => toggle(e.newState === 'open'));
  } else {
    trigger.addEventListener('click', () => toggle(!card.hasAttribute('data-open')));
    $('outdoor-close').addEventListener('click', () => { toggle(false); trigger.focus(); });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && card.hasAttribute('data-open')) { toggle(false); trigger.focus(); e.stopImmediatePropagation(); }
    }, true);
  }
  window.addEventListener('pointerdown', e => {
    if (card.hasAttribute('data-open') && !card.contains(e.target) && !trigger.contains(e.target)) hideCard();
  }, { capture: true, passive: true });
  window.addEventListener('wheel', e => {
    if (card.hasAttribute('data-open') && !card.contains(e.target)) hideCard();
  }, { capture: true, passive: true });
  card.addEventListener('pointerenter', cancelAutoHide);
  trigger.addEventListener('pointerenter', cancelAutoHide);
  card.addEventListener('pointerleave', e => {
    if (e.pointerType === 'mouse' && card.hasAttribute('data-open') && (!e.relatedTarget || !trigger.contains(e.relatedTarget))) {
      scheduleAutoHide(2200);
    }
  });
  window.addEventListener('pointermove', e => {
    if (e.pointerType !== 'mouse' || !card.hasAttribute('data-open')) return;
    if (card.contains(e.target) || trigger.contains(e.target)) cancelAutoHide();
    else scheduleAutoHide(2200);
  }, { passive: true });
  window.addEventListener('blur', hideCard);
  window.addEventListener('resize', () => { if (card.hasAttribute('data-open')) placeCard(); });
  card.addEventListener('click', e => {
    const b = e.target.closest('[data-sky]');
    if (!b) return;
    mode = b.dataset.sky;
    const url = new URL(location.href);
    if (mode === 'live') url.searchParams.delete('weather'); else url.searchParams.set('weather', mode);
    history.replaceState(history.state, '', url);
    appearance();
  });
  document.addEventListener('visibilitychange', () => {
    document.querySelector('.rain-air').toggleAttribute('data-paused', document.hidden);
    if (document.hidden) { clearTimeout(weatherTimer); clearTimeout(calendarTimer); }
    else { syncWeather(); syncCalendar(); }
  });
  window.addEventListener('online', () => { syncWeather(); syncCalendar(); });
  appearance();
  syncWeather();
  syncCalendar();
  return { sky: () => sky, close: hideCard };
}
