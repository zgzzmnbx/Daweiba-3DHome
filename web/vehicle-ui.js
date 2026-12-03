import { icon } from './icons.js';

const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );

const stampFmt = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

function formatStamp(sec) {
  if (!Number.isFinite(sec)) return '—';
  return stampFmt.format(sec * 1000);
}

function formatAge(sec) {
  if (!Number.isFinite(sec)) return '';
  if (sec < 60) return '刚刚';
  if (sec < 3600) return `${Math.floor(sec / 60)} 分钟前`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} 小时前`;
  return `${Math.floor(sec / 86400)} 天前`;
}

function statusMeta(v) {
  if (!v || !v.configured) return { label: '待首次对表', tone: 'warn' };
  if (v.mode === 'demo' || v.source === 'demo') return { label: '演示数据', tone: 'neutral' };
  if (v.stale) return { label: '数据已过期', tone: 'warn' };
  if (v.charging === true) return { label: `充电中 · ${v.source_label || '实车'}`, tone: 'charging' };
  return { label: `已同步 · ${v.source_label || '实车'}`, tone: 'ok' };
}

async function copyText(text, onNotice, okLabel) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.append(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    onNotice(okLabel);
  } catch {
    onNotice('复制失败，请手动选中复制');
  }
}

export function createVehiclePanel({
  onFocusVehicle = () => {},
  onNotice = () => {},
  onUpdated = () => {},
  onActivity = () => {},
} = {}) {
  const container = $('vehicle-body');
  let current = null;
  let revealedToken = '';
  let loading = false;
  let saving = false;
  let formSeeded = false;

  function formControls() {
    return {
      soc: $('veh-input-soc'),
      range: $('veh-input-range'),
      power: $('veh-input-power'),
      charging: $('veh-input-charging'),
      locked: $('veh-input-locked'),
      location: $('veh-input-location'),
      note: $('veh-input-note'),
    };
  }

  function syncFormInputs(v) {
    const f = formControls();
    if (!f.soc || document.activeElement?.closest('#vehicle-calibrate-form')) return;
    f.soc.value = v?.soc != null ? String(v.soc) : '';
    f.range.value = v?.range_km != null ? String(v.range_km) : '';
    f.power.value = v?.charge_power_kw != null ? String(v.charge_power_kw) : '';
    f.charging.checked = v?.charging === true;
    f.locked.checked = v?.locked !== false;
    f.location.value = v?.location || '';
    f.note.value = '';
    formSeeded = true;
  }

  function render() {
    if (!container) return;
    const v = current;
    const meta = statusMeta(v);
    const socNum = Number.isFinite(v?.soc) ? v.soc : null;
    const rangeNum = Number.isFinite(v?.range_km) ? v.range_km : null;

    const chargingText = !v?.configured
      ? '—'
      : v.charging === true
        ? `充电中${Number.isFinite(v.charge_power_kw) ? ` · ${v.charge_power_kw} kW` : ''}`
        : v.charging === false
          ? '未充电'
          : '—';
    const lockedText = !v?.configured || v.locked == null ? '—' : v.locked ? '已落锁' : '已解锁';
    const cabinParts = [];
    if (Number.isFinite(v?.cabin_temp)) cabinParts.push(`${v.cabin_temp}°C`);
    if (v?.ac_on != null) cabinParts.push(v.ac_on ? '空调开' : '空调关');
    const cabinText = cabinParts.length ? cabinParts.join(' · ') : '—';
    const sampleText = v?.sampled_at
      ? `${formatStamp(v.sampled_at)} (${formatAge(v.age_seconds)})`
      : '尚未采样';

    const history = Array.isArray(v?.history) ? v.history.slice(0, 8) : [];
    const historyHtml = history.length
      ? history
          .map((item) => {
            const leftVals = [];
            if (item.soc != null) leftVals.push(`${item.soc}%`);
            if (item.range_km != null) leftVals.push(`${item.range_km} km`);
            const deltas = [];
            if (Number.isFinite(item.soc_delta) && item.soc_delta !== 0) {
              deltas.push(`${item.soc_delta > 0 ? '+' : ''}${item.soc_delta}%`);
            }
            if (Number.isFinite(item.range_delta) && item.range_delta !== 0) {
              deltas.push(`${item.range_delta > 0 ? '+' : ''}${item.range_delta} km`);
            }
            const sign =
              Number.isFinite(item.soc_delta) && item.soc_delta !== 0
                ? item.soc_delta > 0
                  ? 'up'
                  : 'down'
                : 'flat';
            return (
              `<li class="vehicle-history-item">` +
              `<div class="vehicle-history-left">` +
              `<strong>${esc(leftVals.join(' · ') || '状态更新')}</strong>` +
              `<small>${esc(formatStamp(item.sampled_at))} · ${esc(item.source_label || item.source || '记录')}${item.location ? ' · ' + esc(item.location) : ''}</small>` +
              `</div>` +
              `<span class="vehicle-delta" data-sign="${sign}">${esc(deltas.join(' / ') || '首次')}</span>` +
              `</li>`
            );
          })
          .join('')
      : '<li class="vehicle-hint">暂无历史对表记录。</li>';

    const endpoint = `${location.origin}/api/vehicle`;
    const jsonSample = '{"soc":82,"range_km":672,"charging":false,"locked":true,"source":"phone_shortcut"}';
    const textSample = '{"text":"%evtprm3","source":"phone_notify"}';

    const tokenStatusText = v?.token_configured
      ? `已配置（${esc(v.token_prefix || 'jlw_veh_…')}）`
      : '尚未生成令牌';

    const calOpen = !v?.configured;

    container.innerHTML =
      `<div class="vehicle-hero">` +
      `<div class="vehicle-head-row">` +
      `<span class="vehicle-model">${esc(v?.model || '第二代 P7 (E29)')} · ${esc(v?.paint || '星瀚绿')}</span>` +
      `<span class="vehicle-badge" data-tone="${meta.tone}">${esc(meta.label)}</span>` +
      `</div>` +
      `<div class="vehicle-soc-row">` +
      `<span class="vehicle-soc-val">${socNum != null ? `${socNum}%` : '—'}</span>` +
      `<span class="vehicle-range-val">${rangeNum != null ? `${rangeNum} km` : '续航 —'}</span>` +
      `</div>` +
      `<meter class="vehicle-soc-meter" min="0" max="100" value="${socNum ?? 0}" data-low="${socNum != null && socNum <= 20}"></meter>` +
      `<div class="vehicle-grid">` +
      `<div class="vehicle-stat"><span>充电状态</span><b>${esc(chargingText)}</b></div>` +
      `<div class="vehicle-stat"><span>门锁</span><b>${esc(lockedText)}</b></div>` +
      `<div class="vehicle-stat"><span>车内 / 空调</span><b>${esc(cabinText)}</b></div>` +
      `<div class="vehicle-stat"><span>采样时间</span><b title="${esc(sampleText)}">${esc(sampleText)}</b></div>` +
      `</div>` +
      (v?.location || v?.note
        ? `<div class="vehicle-meta-note">${v.location ? '位置：' + esc(v.location) : ''}${v.location && v.note ? ' · ' : ''}${v.note ? esc(v.note) : ''}</div>`
        : '') +
      `</div>` +
      `<details id="vehicle-calibrate-box" class="vehicle-section"${calOpen ? ' open' : ''}>` +
      `<summary>快速实车对表</summary>` +
      `<form id="vehicle-calibrate-form" class="vehicle-section-body">` +
      `<div class="vehicle-form-grid">` +
      `<label class="vehicle-field">电量 (%)<input id="veh-input-soc" type="number" min="0" max="100" step="0.1" placeholder="82"></label>` +
      `<label class="vehicle-field">续航 (km)<input id="veh-input-range" type="number" min="0" max="1200" step="1" placeholder="672"></label>` +
      `<label class="vehicle-field">充电功率 (kW)<input id="veh-input-power" type="number" min="0" max="600" step="0.1" placeholder="可选"></label>` +
      `<label class="vehicle-field">停放位置<input id="veh-input-location" type="text" maxlength="40" placeholder="聚龙湾地库"></label>` +
      `<label class="vehicle-field full">备注<input id="veh-input-note" type="text" maxlength="120" placeholder="如：原车仪表对表"></label>` +
      `</div>` +
      `<div class="vehicle-flags">` +
      `<label><input id="veh-input-charging" type="checkbox"> 正在充电</label>` +
      `<label><input id="veh-input-locked" type="checkbox" checked> 已落锁</label>` +
      `</div>` +
      `<button id="veh-save-btn" type="submit" class="vehicle-primary"${saving ? ' disabled' : ''}>${saving ? '保存中…' : '保存对表读数'}</button>` +
      `</form>` +
      `</details>` +
      `<details id="vehicle-history-box" class="vehicle-section">` +
      `<summary>对表记录 (${history.length})</summary>` +
      `<div class="vehicle-section-body"><ul class="vehicle-history-list">${historyHtml}</ul></div>` +
      `</details>` +
      `<details id="vehicle-api-box" class="vehicle-section">` +
      `<summary>手机推送 / 副账号接口</summary>` +
      `<div class="vehicle-section-body">` +
      `<div class="vehicle-btn-row">` +
      `<span class="vehicle-hint">推送令牌：${tokenStatusText}</span>` +
      `<button id="veh-rotate-token" type="button" class="vehicle-secondary">${v?.token_configured ? '重置推送令牌' : '生成推送令牌'}</button>` +
      `</div>` +
      (revealedToken
        ? `<div class="vehicle-token-box">` +
          `<span class="vehicle-hint">明文仅展示这一次，请立即复制到手机自动化规则：</span>` +
          `<code>${esc(revealedToken)}</code>` +
          `<button id="veh-copy-token" type="button" class="vehicle-secondary">${icon('copy')}复制令牌</button>` +
          `</div>`
        : '') +
      `<div class="vehicle-code-row"><code>${esc(endpoint)}</code><button id="veh-copy-url" type="button" class="vehicle-secondary">${icon('copy')}地址</button></div>` +
      `<div class="vehicle-code-row"><code>${esc(jsonSample)}</code><button id="veh-copy-json" type="button" class="vehicle-secondary">${icon('copy')}JSON</button></div>` +
      `<div class="vehicle-code-row"><code>${esc(textSample)}</code><button id="veh-copy-text" type="button" class="vehicle-secondary">${icon('copy')}通知文本</button></div>` +
      `<p class="vehicle-hint">Tasker / MacroDroid 连断车载蓝牙或收到小鹏通知即带 X-Vehicle-Token 请求头 POST 上报；后续小鹏分享副账号桥接直接复用同一接口。</p>` +
      `</div>` +
      `</details>`;

    syncFormInputs(v);
  }

  async function load() {
    if (loading) return;
    loading = true;
    try {
      const res = await fetch('/api/vehicle', { cache: 'no-store' });
      if (res.status === 401) {
        location.reload();
        return;
      }
      if (!res.ok) throw Error('读取车况失败');
      current = await res.json();
      render();
      onUpdated(current);
    } catch (err) {
      onNotice(err.message || '读取车况失败');
    } finally {
      loading = false;
    }
  }

  async function saveCalibration(e) {
    e.preventDefault();
    if (saving) return;
    const f = formControls();
    const payload = { source: 'manual' };
    if (f.soc.value !== '') payload.soc = Number(f.soc.value);
    if (f.range.value !== '') payload.range_km = Number(f.range.value);
    if (f.power.value !== '') payload.charge_power_kw = Number(f.power.value);
    payload.charging = Boolean(f.charging.checked);
    payload.locked = Boolean(f.locked.checked);
    if (f.location.value.trim()) payload.location = f.location.value.trim();
    if (f.note.value.trim()) payload.note = f.note.value.trim();

    if (payload.soc == null && payload.range_km == null && !payload.location) {
      onNotice('请至少填写电量或续航读数');
      return;
    }

    saving = true;
    const btn = $('veh-save-btn');
    if (btn) btn.disabled = true;
    try {
      const res = await fetch('/api/vehicle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
        body: JSON.stringify(payload),
      });
      if (res.status === 401) {
        location.reload();
        return;
      }
      const body = await res.json();
      if (!res.ok) throw Error(body.error || '保存对表读数失败');
      current = body;
      formSeeded = false;
      render();
      onUpdated(current);
      onNotice('已保存小鹏 P7 实车对表读数');
    } catch (err) {
      onNotice(err.message || '保存对表读数失败');
    } finally {
      saving = false;
      const b = $('veh-save-btn');
      if (b) b.disabled = false;
    }
  }

  async function rotateToken() {
    try {
      const res = await fetch('/api/vehicle/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
        body: '{}',
      });
      if (res.status === 401) {
        location.reload();
        return;
      }
      const body = await res.json();
      if (!res.ok) throw Error(body.error || '生成推送令牌失败');
      revealedToken = body.token || '';
      await load();
      const apiBox = $('vehicle-api-box');
      if (apiBox) apiBox.open = true;
      onNotice('已生成车况推送令牌，请及时复制');
    } catch (err) {
      onNotice(err.message || '生成推送令牌失败');
    }
  }

  $('vehicle-focus')?.addEventListener('click', () => {
    onActivity();
    onFocusVehicle();
  });
  $('vehicle-refresh')?.addEventListener('click', () => {
    onActivity();
    load();
  });

  container?.addEventListener('submit', (e) => {
    if (e.target.id === 'vehicle-calibrate-form') {
      onActivity();
      saveCalibration(e);
    }
  });

  container?.addEventListener('click', (e) => {
    const btn = e.target.closest('button');
    if (!btn) return;
    onActivity();
    if (btn.id === 'veh-rotate-token') rotateToken();
    else if (btn.id === 'veh-copy-token' && revealedToken) copyText(revealedToken, onNotice, '已复制推送令牌');
    else if (btn.id === 'veh-copy-url') copyText(`${location.origin}/api/vehicle`, onNotice, '已复制推送地址');
    else if (btn.id === 'veh-copy-json') {
      copyText(
        '{"soc":82,"range_km":672,"charging":false,"locked":true,"source":"phone_shortcut"}',
        onNotice,
        '已复制 JSON 模板',
      );
    } else if (btn.id === 'veh-copy-text') {
      copyText('{"text":"%evtprm3","source":"phone_notify"}', onNotice, '已复制通知文本模板');
    }
  });

  return {
    setSummary(summary) {
      if (!summary) return;
      const merged = current ? { ...current, ...summary } : summary;
      const openState = {
        cal: $('vehicle-calibrate-box')?.open,
        hist: $('vehicle-history-box')?.open,
        api: $('vehicle-api-box')?.open,
      };
      const editing = Boolean(document.activeElement?.closest('#vehicle-panel'));
      current = merged;
      if (!editing || !formSeeded) {
        render();
        if (openState.cal !== undefined && $('vehicle-calibrate-box')) $('vehicle-calibrate-box').open = openState.cal;
        if (openState.hist !== undefined && $('vehicle-history-box')) $('vehicle-history-box').open = openState.hist;
        if (openState.api !== undefined && $('vehicle-api-box')) $('vehicle-api-box').open = openState.api;
      }
    },
    load,
  };
}
