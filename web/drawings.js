import { calibration, homeFrame, referencePlan, rooms } from './plan.js';

function element(parent, tag, attributes) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  parent.append(node);
  return node;
}
const points = (polygon) => polygon.map((p) => p.join(',')).join(' ');
const line = (g, x1, y1, x2, y2, attrs = {}) => element(g, 'line', { x1, y1, x2, y2, ...attrs });
const rect = (g, x, y, width, height, attrs = {}) => element(g, 'rect', { x, y, width, height, ...attrs });

export function drawWall(layer, wall) {
  const transform = wall.axis === 'x' ? 'translate(0,' + wall.at + ')' : 'matrix(0 1 1 0 ' + wall.at + ' 0)';
  const g = element(layer, 'g', { transform });
  const solid = (a, b) => line(g, a, 0, b, 0, { stroke: '#3e4952', 'stroke-width': wall.width });
  let start = wall.a;
  for (const gap of wall.gaps) {
    const { a, b } = gap;
    solid(start, a);
    if (gap.kind === 'window') {
      rect(g, a, -wall.width / 2, b - a, wall.width, { fill: '#eff6f8', stroke: '#6d8794' });
      line(g, a, 0, b, 0);
      line(g, (a + b) / 2, -wall.width / 2, (a + b) / 2, wall.width / 2);
    } else {
      const hinge = gap.hinge === 'a' ? a : b;
      const closed = gap.hinge === 'a' ? b : a;
      const r = b - a, open = gap.sign * r;
      const sweep = (closed - hinge) * open > 0 ? 1 : 0;
      element(g, 'path', {
        d: 'M ' + closed + ' 0 A ' + r + ' ' + r + ' 0 0 ' + sweep + ' ' + hinge + ' ' + open,
        fill: 'none', stroke: '#89959d',
      });
      line(g, hinge, 0, hinge, open, { stroke: '#45525d', 'stroke-width': 0.045 });
    }
    start = b;
  }
  solid(start, wall.b);
}

export function drawFurniture(layer, [, kind, x, z, angle, w, d]) {
  const g = element(layer, 'g', { transform: 'translate(' + x + ' ' + z + ') rotate(' + -angle + ')' });
  if (kind === 'plant' || kind === 'stool') {
    element(g, 'ellipse', { cx: 0, cy: 0, rx: w / 2, ry: d / 2 });
    return;
  }
  rect(g, -w / 2, -d / 2, w, d, { rx: kind === 'toilet' ? 0.17 : 0.025 });
  if (['bed', 'daybed'].includes(kind)) {
    rect(g, -w * 0.35, -d * 0.43, w * 0.70, d * 0.19, { rx: 0.065 });
    line(g, -w / 2, -d * 0.12, w / 2, -d * 0.12);
  } else if (['sofa', 'chair', 'lounge'].includes(kind)) {
    line(g, -w / 2, -d * 0.30, w / 2, -d * 0.30);
    if (kind === 'sofa') for (const i of [-1, 1]) line(g, i * w / 6, -d * 0.30, i * w / 6, d / 2);
  } else if (kind === 'hob') {
    for (const dx of [-w / 4, w / 4]) element(g, 'circle', { cx: dx, cy: 0, r: d * 0.29 });
  } else if (kind === 'sink' || kind === 'vanity') {
    rect(g, -w * 0.34, -d * 0.31, w * 0.68, d * 0.62, { rx: 0.05 });
  }
}

function dimension(layer, x, z, length, value, vertical = false) {
  const g = element(layer, 'g', { transform: 'translate(' + x + ' ' + z + ')' + (vertical ? ' rotate(-90)' : '') });
  line(g, 0, 0, length, 0);
  for (const t of [0, length]) line(g, t - 0.06, 0.09, t + 0.06, -0.09);
  element(g, 'text', { x: length / 2, y: -0.11, 'text-anchor': 'middle', stroke: 'none', fill: '#485664', 'font-size': 0.24 }).textContent = value;
}

function homeDrawing(container) {
  const svg = element(container, 'svg', {
    'data-sheet': 'home', viewBox: '-1.0 -0.88 11.4 10.96', width: 912, height: 877,
    'aria-label': '聚龙湾 A1 实户镜像尺寸图', 'font-family': 'Microsoft YaHei, sans-serif',
  });
  element(svg, 'title', {}).textContent = '聚龙湾 A1 边户 · 实户镜像图';
  const trace = element(svg, 'g', {
    transform: 'translate(' + homeFrame.offsetX + ' 0) scale(' + homeFrame.scaleX + ' 1)',
    'stroke-linejoin': 'round', 'stroke-width': 0.018,
  });
  for (const [x, z, w, d] of referencePlan.ledges) {
    rect(trace, x - w / 2, z - d / 2, w, d, { fill: '#f6f7f7', stroke: '#86949d' });
  }
  element(trace, 'polygon', { points: points(referencePlan.footprint), fill: '#fff' });
  const fixtures = element(trace, 'g', { fill: '#f0f2f2', stroke: '#a2abb1' });
  for (const fixture of referencePlan.furniture) drawFurniture(fixtures, fixture);
  const linework = element(trace, 'g', { stroke: '#758895' });
  for (const wall of referencePlan.walls) drawWall(linework, wall);

  // Text is laid out directly in home coordinates so glyphs and dimensions read normally.
  const dims = element(svg, 'g', { stroke: '#8e9ba5', 'stroke-width': 0.018 });
  dimension(dims, 0, -0.44, calibration.size[0], '9.40 m');
  dimension(dims, -0.46, 7.85, 7.85, '7.85 m', true);
  dimension(dims, 10.04, 8.85, 8.85, '8.85 m', true);
  for (const [x, width] of [[0.2, 3.05], [3.35, 2.45], [6.0, 3.2]]) {
    dimension(dims, x, 9.76, width, width.toFixed(2) + ' m');
  }
  const labels = element(svg, 'g', {
    'font-size': 0.31, 'text-anchor': 'middle', 'dominant-baseline': 'central',
    fill: '#2e3b47', stroke: 'white', 'stroke-width': 0.11, 'paint-order': 'stroke',
  });
  for (const room of rooms) {
    element(labels, 'text', { x: room.label[0], y: room.label[1] }).textContent = room.name;
  }
  return svg;
}

export function drawings(container, onRoom) {
  const home = homeDrawing(container);
  const source = element(container, 'svg', {
    'data-sheet': 'source', viewBox: '0 0 640 592', 'aria-label': 'A1 参考原图，与实户左右相反',
  });
  const referenceImage = element(source, 'image', { width: 640, height: 592 });
  const [x0, z0] = calibration.origin, [x1, z1] = calibration.end, [w, d] = calibration.size;
  const shapes = [];
  for (const [sheet, layout] of [[home, rooms], [source, referencePlan.rooms]]) {
    for (const room of layout) {
      const pointsOnSheet = sheet === home ? room.polygon : room.polygon.map(([x, z]) =>
        [x0 + x * (x1 - x0) / w, z0 + z * (z1 - z0) / d]);
      const shape = element(sheet, 'polygon', {
        points: points(pointsOnSheet), 'data-room': room.id, fill: 'transparent',
        stroke: 'none', 'stroke-width': sheet === home ? 0.024 : 1,
      });
      shape.addEventListener('click', () => onRoom(room.id));
      shapes.push(shape);
    }
  }
  return {
    show(view) {
      if (view === 'source' && !referenceImage.hasAttribute('href')) {
        referenceImage.setAttribute('href', '/floorplan.png');
      }
      home.toggleAttribute('hidden', view !== 'plan');
      source.toggleAttribute('hidden', view !== 'source');
    },
    select(id) {
      for (const shape of shapes) {
        const active = shape.dataset.room === id;
        shape.setAttribute('fill', active ? 'rgba(66,96,204,.12)' : 'transparent');
        shape.setAttribute('stroke', active ? '#7289d0' : 'none');
      }
    },
  };
}
