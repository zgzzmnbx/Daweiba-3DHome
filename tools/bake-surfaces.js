// Offline artwork in reference-plan metres. The apartment mirrors the UVs
// with its geometry at runtime, so openings and their baked shade stay paired.
import * as T from 'three';
import { referencePlan } from '/plan.js';
import { buildFurnishings, makeWalls } from '/model.js';

function surface(size) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  return canvas.getContext('2d');
}

function polygon(points) {
  const path = new Path2D();
  path.moveTo(...points[0]);
  for (const point of points.slice(1)) path.lineTo(...point);
  path.closePath();
  return path;
}

function wood(ctx) {
  const tones = ['#ddc8a8', '#e6d3b5', '#e3ceb0', '#ddc5a5', '#e9d7bc'];
  let seed = 347;
  const random = () => ((seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296);
  ctx.fillStyle = '#b9a388';
  ctx.fillRect(0, 0, 10, 10);
  for (let row = 0; row < 44; row++) {
    const z = row * 0.23;
    for (let x = -1.6 + (row % 3) * 0.53; x < 10; x += 1.6) {
      ctx.fillStyle = tones[Math.floor(random() * tones.length)];
      ctx.fillRect(x + 0.006, z + 0.006, 1.593, 0.223);
      const left = x + 0.08 + random() * 0.54;
      const y = z + 0.045 + random() * 0.12;
      ctx.strokeStyle = 'rgba(131,98,70,.30)';
      ctx.lineWidth = 0.005;
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.bezierCurveTo(left + 0.19, y - 0.024, left + 0.32, y + 0.023, left + 0.56, y);
      ctx.stroke();
    }
  }
}

function tile(ctx, room) {
  const warm = room.id === 'entry', size = room.id === 'bath' ? 0.34 : 0.53;
  const tones = warm ? ['#e1d1b8', '#e8dbc5', '#e6d7bd'] : ['#cbdad6', '#d6e0d9', '#d0dcd8'];
  ctx.save();
  ctx.clip(polygon(room.polygon));
  ctx.fillStyle = warm ? '#bcae99' : '#a6bbb7';
  ctx.fillRect(0, 0, 10, 10);
  for (let row = 0; row * size < 10; row++) {
    for (let column = 0; column * size < 10; column++) {
      ctx.fillStyle = tones[(row * 5 + column * 7 + row * column) % tones.length];
      ctx.fillRect(column * size + 0.006, row * size + 0.006, size - 0.011, size - 0.011);
    }
  }
  ctx.restore();
}

// Each sheared orthographic silhouette is the shadow of the actual static
// meshes for one sky direction. Average the samples in floor coordinates.
// Curtains and device light pools belong exclusively to the live renderer.
function ambientOcclusion() {
  const size = 768, count = 64;
  const average = surface(size);
  const renderer = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setSize(size, size, false);
  renderer.setClearColor(0xffffff);
  const scene = new T.Scene();
  const solids = new T.Group();
  solids.matrixAutoUpdate = false;
  solids.add(makeWalls(false), buildFurnishings());
  scene.add(solids);
  scene.overrideMaterial = new T.MeshBasicMaterial({ color: 0x52616a });
  const camera = new T.OrthographicCamera(-5, 5, 5, -5, 0.1, 20);
  camera.position.set(5, 10, 5);
  camera.up.set(0, 0, -1);
  camera.lookAt(5, 0, 5);
  for (let i = 0; i < count; i++) {
    const radius = 0.90 * Math.sqrt((i + 0.5) / count);
    const angle = i * Math.PI * (3 - Math.sqrt(5));
    solids.matrix.set(1, radius * Math.cos(angle), 0, 0,
      0, 1, 0, 0, 0, radius * Math.sin(angle), 1, 0, 0, 0, 0, 1);
    solids.matrixWorldNeedsUpdate = true;
    renderer.render(scene, camera);
    average.globalAlpha = 1 / (i + 1);
    average.drawImage(renderer.domElement, 0, 0);
  }
  renderer.dispose();
  return average.canvas;
}

function floor() {
  const ctx = surface(1536);
  const px = ctx.canvas.width / 10;
  ctx.fillStyle = '#e4d4ba';
  ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
  ctx.save();
  ctx.scale(px, px);
  ctx.clip(polygon(referencePlan.footprint));
  wood(ctx);
  for (const room of referencePlan.rooms) if (room.floor === 'tile') tile(ctx, room);
  ctx.restore();
  ctx.globalCompositeOperation = 'multiply';
  ctx.globalAlpha = 0.57;
  ctx.filter = 'blur(2px)';
  ctx.drawImage(ambientOcclusion(), 0, 0, ctx.canvas.width, ctx.canvas.height);
  return ctx.canvas;
}

function rug() {
  const ctx = surface(512);
  ctx.fillStyle = '#dbc6a8';
  ctx.fillRect(0, 0, 512, 512);
  for (const [margin, width, ink] of [[10, 4, '#817f70'], [22, 8, '#a46d53'], [36, 2, '#fbecd1'], [48, 3, '#91846e']]) {
    ctx.lineWidth = width;
    ctx.strokeStyle = ink;
    ctx.strokeRect(margin, margin, 512 - 2 * margin, 512 - 2 * margin);
  }
  for (const x of [130, 256, 382]) {
    for (const y of [122, 256, 390]) {
      ctx.save();
      ctx.translate(x, y);
      ctx.scale(1.15, 0.85);
      ctx.rotate(Math.PI / 4);
      ctx.strokeStyle = '#9a8269';
      ctx.lineWidth = 3;
      ctx.strokeRect(-21, -21, 42, 42);
      ctx.fillStyle = '#ab775a';
      ctx.fillRect(-6, -6, 12, 12);
      ctx.restore();
    }
  }
  ctx.fillStyle = 'rgba(255,246,219,.22)';
  for (let i = 1; i < 512; i += 4) ctx.fillRect(0, i, 512, 1);
  return ctx.canvas;
}

export function bakeSurfaces() {
  return {
    'a1-floor-cel.webp': floor().toDataURL('image/webp', 0.94),
    'woven-rug.webp': rug().toDataURL('image/webp', 0.94),
  };
}
