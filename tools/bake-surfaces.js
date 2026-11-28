// Offline artwork in reference-plan metres. The apartment mirrors the UVs
// with its geometry at runtime, so openings and their baked shade stay paired.
import * as T from 'three';
import { referencePlan } from '/plan.js';
import { buildFurnishings, buildWallFixtures, makeWalls, spans } from '/model.js';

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
  const tones = ['#dbc7af', '#ddcab2', '#dcc8af', '#dac6ad'];
  ctx.fillStyle = '#c9b59e';
  ctx.fillRect(0, 0, 10, 10);
  const width = 0.30, length = 2.12;
  for (let row = 0; row * width < 10; row++) {
    for (let col = -1; col * length < 10; col++) {
      const x = col * length + ((row * 3) % 5) * length / 5;
      ctx.fillStyle = tones[(row + (col + 1) * 3) % tones.length];
      ctx.fillRect(x + 0.004, row * width + 0.004, length - 0.004, width - 0.004);
    }
  }
}

function tile(ctx, room) {
  const warm = room.id === 'entry', size = room.id === 'bath' ? 0.60 : 0.78;
  const tones = warm ? ['#dfd3c2', '#e1d5c4'] : ['#cbd3cd', '#cfd5cf'];
  ctx.save();
  ctx.clip(polygon(room.polygon));
  ctx.fillStyle = warm ? '#c8bdaf' : '#b5c0ba';
  ctx.fillRect(0, 0, 10, 10);
  for (let row = 0; row * size < 10; row++) {
    for (let column = 0; column * size < 10; column++) {
      ctx.fillStyle = tones[(row * 5 + column * 7 + row * column) % tones.length];
      ctx.fillRect(column * size + 0.004, row * size + 0.004, size - 0.006, size - 0.006);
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
  solids.add(makeWalls(false), buildFurnishings(), buildWallFixtures());
  scene.add(solids);
  scene.overrideMaterial = new T.MeshBasicMaterial({ color: 0x5d6064 });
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

function floor(occlusion, clay) {
  const ctx = surface(clay ? 1024 : 1536);
  const px = ctx.canvas.width / 10;
  ctx.fillStyle = clay ? '#ecebea' : '#ddcab2';
  ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
  if (!clay) {
    ctx.save();
    ctx.scale(px, px);
    ctx.clip(polygon(referencePlan.footprint));
    wood(ctx);
    for (const room of referencePlan.rooms) if (room.floor === 'tile') tile(ctx, room);
    ctx.restore();
  }
  if (!occlusion) {
    ctx.scale(px, px);
    ctx.clip(polygon(referencePlan.footprint));
    ctx.fillStyle = clay ? '#bcc0bf' : '#b3a797';
    for (const wall of referencePlan.walls) {
      spans(wall, (start, end) => {
        const w = wall.width * 0.65;
        if (wall.axis === 'x') ctx.fillRect(start, wall.at - w / 2, end - start, w);
        else ctx.fillRect(wall.at - w / 2, start, w, end - start);
      });
    }
    return ctx.canvas;
  }
  ctx.globalCompositeOperation = 'multiply';
  ctx.globalAlpha = clay ? 0.45 : 0.51;
  ctx.filter = 'blur(3px)';
  ctx.drawImage(occlusion, 0, 0, ctx.canvas.width, ctx.canvas.height);
  return ctx.canvas;
}

export function bakeSurfaces() {
  const occlusion = ambientOcclusion();
  return {
    'a1-floor-clay.webp': floor(occlusion, true).toDataURL('image/webp', 0.94),
    'a1-floor-cel.webp': floor(occlusion, false).toDataURL('image/webp', 0.94),
    'a1-floor-open-clay.webp': floor(null, true).toDataURL('image/webp', 0.94),
    'a1-floor-open-cel.webp': floor(null, false).toDataURL('image/webp', 0.94),
  };
}
