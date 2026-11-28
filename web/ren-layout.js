import { calibration, containsPoint, curtainRails, footprint, homeFrame, referencePlan, roomAt, rooms } from './plan.js';

// Saved coordinates are centimetres in the mirrored home. X is right and Z is down on the plan.
export const width = calibration.size[0] * 100, depth = calibration.size[1] * 100, ceiling = 270;
export const itemLimit = 1000;
export const round = value => Math.round(value * 10) / 10;
export const clamp = (v, min, max) => Math.min(max, Math.max(min, v));
export const dimensions = item => [item.l, item.w, item.h].map(round).join(' × ');
export const roomOf = item => roomAt(item.x / 100, item.z / 100)?.name || '户型外';
export const freshId = () => globalThis.crypto?.randomUUID?.() || 'p-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
const homeX = x => round((homeFrame.offsetX + x * homeFrame.scaleX) * 100);
const cm = x => round(x * 100);
const polygon = footprint.map(([x,z]) => [cm(x),cm(z)]);
export const roomMeasures = rooms.map(room => {
  const p = room.polygon.map(([x,z]) => [cm(x),cm(z)]);
  const xs = p.map(v => v[0]), zs = p.map(v => v[1]);
  const edges = p.map(([x,z],i) => {
    const next = p[(i+1) % p.length];
    return round(Math.hypot(x - next[0], z - next[1]));
  });
  const area = Math.abs(p.reduce((sum,[x,z],i) => {
    const [u,v] = p[(i+1) % p.length];
    return sum + x*v - z*u;
  }, 0)) / 20000;
  return { id:room.id, name:room.name, p, x:cm(room.label[0]), z:cm(room.label[1]),
    l:round(Math.max(...xs)-Math.min(...xs)), w:round(Math.max(...zs)-Math.min(...zs)), h:ceiling, area, edges };
});

function wallPiece(wall, a, b, kind, index) {
  const alongX = wall.axis === 'x';
  const x = homeX(alongX ? (a+b)/2 : wall.at), z = cm(alongX ? wall.at : (a+b)/2);
  return { name:kind + ' ' + index, kind, x, z, a: alongX ? 0 : 90,
    l:cm(b-a), w:cm(wall.width), h:kind === '窗洞' ? 143 : kind === '门洞' ? 210 : ceiling,
    base:kind === '窗洞' ? 85 : 0 };
}
export const wallPieces = [];
const numbers = new Map();
for (const wall of referencePlan.walls) {
  let cursor = wall.a;
  function add(a,b,kind) {
    if (a >= b) return;
    const n = (numbers.get(kind) || 0) + 1;
    numbers.set(kind,n);
    wallPieces.push(wallPiece(wall,a,b,kind,n));
  }
  for (const gap of wall.gaps) {
    add(cursor,gap.a,wall.outer ? '外墙' : '内墙');
    add(gap.a,gap.b,gap.kind === 'door' ? '门洞' : '窗洞');
    cursor = gap.b;
  }
  add(cursor,wall.b,wall.outer ? '外墙' : '内墙');
}
export const rails = Object.entries(curtainRails).map(([id,[x,z,w]]) => ({
  name:rooms.find(r => r.id === id).name + '窗帘', x:homeX(x+w/2), z:cm(z), a:0,
  l:cm(w), w:9.7, h:68, base:4, note:'横向为安装跨度，帘布按开合收拢。高度取剖切模型。'
}));

export function bounds(item) {
  const sideways = item.a % 180 !== 0;
  const dx = (sideways ? item.w : item.l) / 2, dz = (sideways ? item.l : item.w) / 2;
  return { left:item.x-dx, right:item.x+dx, top:item.z-dz, bottom:item.z+dz };
}
function overlaps(a, b) {
  return Math.min(a.right,b.right) - Math.max(a.left,b.left) > .15 &&
    Math.min(a.bottom,b.bottom) - Math.max(a.top,b.top) > .15;
}
// Partition at all outline corners so a box spanning a re-entrant corner cannot pass a four-corner test.
const xs = [...new Set(polygon.map(p => p[0]))].sort((a,b)=>a-b);
const zs = [...new Set(polygon.map(p => p[1]))].sort((a,b)=>a-b);
const cutouts = [];
for (let i=1; i<xs.length; i++) for (let j=1; j<zs.length; j++) {
  if (!containsPoint(polygon, (xs[i-1]+xs[i])/2, (zs[j-1]+zs[j])/2)) {
    cutouts.push({ left:xs[i-1],right:xs[i],top:zs[j-1],bottom:zs[j] });
  }
}
export function conflicts(item, items, kit) {
  const r = bounds(item), warnings = [];
  if (r.left < -.05 || r.top < -.05 || r.right > width+.05 || r.bottom > depth+.05 || cutouts.some(b=>overlaps(r,b))) warnings.push('超出户型轮廓');
  if (item.h+item.base > ceiling+.05) warnings.push('高于估算墙高');
  const hits = wallPieces.filter(w => overlaps(r,bounds(w)));
  if (hits.some(w=>w.kind === '门洞' && item.base < w.h)) warnings.push('占用门洞');
  if (hits.some(w=>w.kind !== '门洞' || item.base+item.h > w.h)) warnings.push('与墙体或窗位相交');
  const isRug = i => kit.templates.get(i.template)?.kind === 'rug';
  const intersects = i => Math.min(item.base+item.h,i.base+i.h) - Math.max(item.base,i.base) > .5 && overlaps(r,bounds(i));
  if (!isRug(item)) {
    const blockers = [...items.filter(i=>i.id !== item.id && !isRug(i)), ...kit.fixed].filter(intersects);
    if (blockers.length) warnings.push('与' + blockers.map(i=>i.name).join('、') + '重叠');
  }
  return warnings;
}

export const originalItems = kit => [...kit.templates.values()].map(t => ({...t.item}));
export const newBox = (room, n) => ({id:freshId(), template:null, name:'占位物件 ' + n,
  x:room.x, z:room.z, a:0, l:100, w:60, h:75, base:0});
export function position(item, x, z) {
  item.x = round(clamp(x, 0, width));
  item.z = round(clamp(z, 0, depth));
}
const fileType = 'julong-a1-renovation';
export function packPreset(name,items) { return {type:fileType, version:1, name, items}; }
export function unpackPreset(raw,kit) {
  if (!raw || raw.type !== fileType || raw.version !== 1 || !Array.isArray(raw.items) ||
      raw.items.length > itemLimit || typeof raw.name !== 'string' || !raw.name.trim() || raw.name.length > 60) throw Error('无法识别这份装修预设');
  const seen = new Set();
  const items = raw.items.map(i => {
    if (!i || typeof i.id !== 'string' || !/^[\w-]{1,100}$/.test(i.id) || seen.has(i.id) ||
        !(i.template === null || kit.templates.has(i.template)) || typeof i.name !== 'string' || !i.name.trim() || i.name.length>60 ||
        ![0,90,180,270].includes(i.a)) throw Error('预设中的物件信息无效');
    for (const [key,min,max] of [['l',.1,2000],['w',.1,2000],['h',.1,2000],['x',0,width],['z',0,depth],['base',0,2000]]) {
      if (!Number.isFinite(i[key]) || i[key]<min-.001 || i[key]>max+.001) throw Error('预设中的尺寸或位置超出范围');
    }
    seen.add(i.id);
    const {id,template,name,x,z,a,l,w,h,base} = i;
    return {id,template,name:name.trim(),x,z,a,l,w,h,base};
  });
  return packPreset(raw.name.trim(),items);
}
