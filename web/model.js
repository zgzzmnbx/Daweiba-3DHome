import * as T from 'three';
import { RoundedBoxGeometry } from './vendor/three/RoundedBoxGeometry.js';
import { curtainRails, homeFrame, referencePlan } from './plan.js';
import { createRoomLighting } from './room-lights.js';

const { footprint, furniture, rooms, walls } = referencePlan;
export const layerRise = { floor: 0, furniture: 4.6, shell: 9.2 };

const geometries = {
  block: new T.BoxGeometry(1, 1, 1),
  eased: new RoundedBoxGeometry(1, 1, 1, 2, 0.035),
  cushion: new RoundedBoxGeometry(1, 1, 1, 3, 0.13),
  ball: new T.SphereGeometry(0.5, 14, 10),
  drum: new T.CylinderGeometry(0.5, 0.5, 1, 32),
  pot: new T.CylinderGeometry(0.5, 0.36, 1, 20),
  shade: new T.LatheGeometry([
    [0.465, -0.46], [0.5, -0.42], [0.49, -0.31], [0.45, -0.14], [0.36, 0.03],
    [0.24, 0.18], [0.13, 0.29], [0.10, 0.44], [0, 0.44],
  ].map(([r, y]) => new T.Vector2(r, y)), 32),
};
const finishes = {
  chalk:     { clay: 0xf8f7f4, studio: 0xf5eddf },
  porcelain: { clay: 0xfafaf9, studio: 0xf7f6f1 },
  cut:       { clay: 0xc5c6c5, studio: 0x939487 },
  linen:     { clay: 0xe5e5e4, studio: 0x587080 },
  denim:     { clay: 0xd9dadb, studio: 0x93a79a },
  pillow:    { clay: 0xf2f0ee, studio: 0xeee2d2 },
  edge:      { clay: 0xcacbca, studio: 0xaaaca3 },
  ash:       { clay: 0xd1d1d0, studio: 0x865f49 },
  stone:     { clay: 0xe7e7e5, studio: 0xe1dcd0 },
  body:      { clay: 0xe6e5e2, studio: 0xc89b73 },
  metal:     { clay: 0xa5a8ab, studio: 0x676765 },
  glass:     { clay: 0xd7dce0, studio: 0xb5cbca },
  windowPane: { clay: 0xd7dce0, studio: 0xa6bfcb },
  brass:     { clay: 0xdad6d0, studio: 0xaf885b },
  opal:      { clay: 0xfaf9f6, studio: 0xffe5bc },
  display:   { clay: 0xa5a8ab, studio: 0x303b48 },
  leaf:      { clay: 0xd5d6d4, studio: 0x648573 },
  shoot:     { clay: 0xe4e4e0, studio: 0x98aa83 },
  jade:      { clay: 0xbfc2bf, studio: 0x45675b },
  paper:     { clay: 0xf6f6f4, studio: 0xfcf2e4 },
  book:      { clay: 0xd8d7d5, studio: 0xbd7451 },
  rug:       { clay: 0xdeddd9, studio: 0xc1b29d },
  rugField:  { clay: 0xeae9e6, studio: 0xe0d4c2 },
  inner:     { clay: 0xb8babc, studio: 0x525c60 },
  plinth:    { clay: 0xb6b8ba, studio: 0x858782 },
  floorLip:  { clay: 0xe2e1df, studio: 0xd9c8b2 },
};

// Flat pools of light describe curved upholstery; the surface itself stays smooth.
export const lightBands = new T.DataTexture(new Uint8Array([18, 18, 42, 72, 125, 181, 225, 251]), 8, 1, T.RedFormat);
lightBands.magFilter = lightBands.minFilter = T.NearestFilter;
lightBands.needsUpdate = true;
const paint = (color, map = null) => new T.MeshToonMaterial({ color, map, gradientMap: lightBands });
function makeMaterials() {
  const materials = Object.fromEntries(Object.entries(finishes).map(([name, tones]) => [name, paint(tones.clay)]));
  const { chalk, cut } = materials;
  materials.cutWall = [chalk, chalk, cut, chalk, chalk, chalk];
  return materials;
}
const radians = T.MathUtils.degToRad;
const axisY = new T.Vector3(0, 1, 0);

// Store repeated components as instances, including their parent transforms.
class Parts {
  constructor(finishes) {
    this.finishes = finishes;
    this.batches = new Map();
    this.frame = new T.Matrix4();
  }
  at(x, y, z, angle, build) {
    const saved = this.frame;
    this.frame = saved
      .clone()
      .multiply(new T.Matrix4().makeTranslation(x, y, z))
      .multiply(new T.Matrix4().makeRotationY(radians(angle)));
    build();
    this.frame = saved;
  }
  part(type, finish, x, y, z, w, h, d, rx = 0, ry = 0, rz = 0) {
    const key = type + '/' + finish;
    if (!this.batches.has(key)) this.batches.set(key, { type, finish, transforms: [] });
    const q = new T.Quaternion().setFromEuler(new T.Euler(radians(rx), radians(ry), radians(rz)));
    const local = new T.Matrix4().compose(new T.Vector3(x, y, z), q, new T.Vector3(w, h, d));
    this.batches.get(key).transforms.push(this.frame.clone().multiply(local));
  }
  bounds() {
    const box = new T.Box3(), vertex = new T.Vector3();
    for (const { type, transforms } of this.batches.values()) {
      const points = geometries[type].attributes.position;
      for (const matrix of transforms) {
        for (let i = 0; i < points.count; i++) box.expandByPoint(vertex.fromBufferAttribute(points, i).applyMatrix4(matrix));
      }
    }
    return box;
  }
  finish(materials = this.finishes) {
    const group = new T.Group();
    for (const { type, finish, transforms } of this.batches.values()) {
      const mesh = new T.InstancedMesh(geometries[type], materials[finish], transforms.length);
      transforms.forEach((matrix, i) => mesh.setMatrixAt(i, matrix));
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.computeBoundingSphere();
      group.add(mesh);
    }
    return group;
  }
}

export function horizontalSurface(points, y, material) {
  const vectors = points.map(([x, z]) => new T.Vector2(x, z));
  const faces = T.ShapeUtils.triangulateShape(vectors, []);
  const positions = [],
    uv = [];
  for (const face of faces) {
    const [a, b, c] = face.map((i) => vectors[i]);
    if ((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x) > 0) face.reverse();
    for (const i of face) {
      const [x, z] = points[i];
      positions.push(x, y, z);
      uv.push(x / 10, z / 10);
    }
  }
  const geo = new T.BufferGeometry();
  geo.setAttribute('position', new T.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new T.Float32BufferAttribute(uv, 2));
  geo.computeVertexNormals();
  const mesh = new T.Mesh(geo, material);
  mesh.receiveShadow = true;
  return mesh;
}

function slab(points, bottom, depth, material, bevel) {
  const shape = new T.Shape(points.map(([x, z]) => new T.Vector2(x, -z)));
  const geometry = new T.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelSegments: 3,
    steps: 1,
    bevelSize: bevel,
    bevelThickness: bevel,
    curveSegments: 1,
  });
  geometry.rotateX(-Math.PI / 2);
  const mesh = new T.Mesh(geometry, material);
  mesh.position.y = bottom;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

export function spans(wall, solid, opening) {
  let start = wall.a;
  for (const gap of wall.gaps) {
    if (gap.a > start) solid(start, gap.a);
    opening?.(gap);
    start = gap.b;
  }
  if (start < wall.b) solid(start, wall.b);
}

function bakedFloor(loader, name) {
  const tex = loader.load(new URL('./assets/' + name, import.meta.url).href);
  tex.flipY = false;
  tex.colorSpace = T.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

export function makeWalls(full, materials = makeMaterials()) {
  const parts = new Parts(materials);
  for (const w of walls) {
    const height = full ? 2.7 : w.outer ? 0.78 : 0.92;
    const beam = (a, b, base, h, thick, finish = 'chalk') => {
      const m = (a + b) / 2,
        x = w.axis === 'x' ? m : w.at,
        z = w.axis === 'x' ? w.at : m;
      parts.part(
        'block',
        finish,
        x,
        base + h / 2,
        z,
        w.axis === 'x' ? b - a : thick,
        h,
        w.axis === 'x' ? thick : b - a,
      );
    };
    spans(
      w,
      (a, b) => {
        beam(a, b, 0, height, w.width, full ? 'chalk' : 'cutWall');
        beam(a, b, 0.015, 0.065, w.width + 0.013, 'edge');
      },
      (gap) => {
        const { a, b } = gap;
        if (gap.kind === 'window') {
          const sill = full ? 0.85 : 0.28,
            top = full ? 2.28 : 0.7;
          beam(a, b, 0, sill, w.width);
          beam(a, b, sill - 0.012, 0.035, w.width + 0.055, 'edge');
          beam(a, b, sill + 0.028, top - sill - 0.03, 0.028, 'windowPane');
          for (const t of [a + 0.02, (a + b) / 2, b - 0.02])
            beam(t - 0.015, t + 0.015, sill, top - sill, 0.056, 'chalk');
          beam(a, b, top - 0.025, 0.035, 0.065, 'edge');
          if (full) beam(a, b, top, 2.7 - top, w.width);
        } else {
          const dh = full ? 2.06 : 0.52,
            hinge = gap.hinge === 'a' ? a : b,
            length = b - a - 0.035;
          const x = w.axis === 'x' ? hinge : w.at,
            z = w.axis === 'x' ? w.at : hinge;
          const angle = w.axis === 'x' ? gap.sign * (gap.hinge === 'a' ? 7 : -7) : 90;
          parts.at(x, 0, z, angle, () => {
            const dir = gap.sign;
            parts.part('eased', 'body', 0, dh / 2, (dir * length) / 2, 0.042, dh, length);
            parts.part(
              'drum',
              'metal',
              0.032,
              dh * 0.57,
              dir * (length - 0.09),
              0.055,
              0.033,
              0.055,
              0,
              0,
              90,
            );
          });
          if (full) beam(a, b, 2.1, 0.6, w.width);
        }
      },
    );
  }
  return parts.finish();
}

function furnish(parts, kind, w, d, room, emitters, withPendant = true) {
  const put = (...args) => parts.part(...args);
  const box = (mat, x, y, z, ww, hh, dd, ...rot) => put('eased', mat, x, y, z, ww, hh, dd, ...rot);
  const soft = (mat, x, y, z, ww, hh, dd, ...rot) => put('cushion', mat, x, y, z, ww, hh, dd, ...rot);
  const cylinder = (mat, x, y, z, diam, h, ...rot) => put('drum', mat, x, y, z, diam, h, diam, ...rot);
  const emitter = (x, y, z, size) => {
    emitters.push({ room, position: new T.Vector3(x, y, z).applyMatrix4(parts.frame), size });
  };
  function pendant() {
    cylinder('brass', 0, 2.24, 0, 0.12, 0.032);
    cylinder('metal', 0, 1.98, 0, 0.013, 0.50);
    put('shade', 'brass', 0, 1.65, 0, 0.47, 0.24, 0.47);
    put('ball', 'opal', 0, 1.545, 0, 0.44, 0.09, 0.44);
    emitter(0, 1.54, 0, 0.83);
  }
  const legs = (h, inset = 0.08) => {
    for (const x of [-w / 2 + inset, w / 2 - inset])
      for (const z of [-d / 2 + inset, d / 2 - inset]) box('ash', x, h / 2, z, 0.042, h, 0.042);
  };
  switch (kind) {
    case 'pendant':
      pendant();
      break;
    case 'rug':
      box('rug', 0, 0.014, 0, w, 0.022, d);
      box('rugField', 0, 0.025, 0, w - 0.055, 0.006, d - 0.055);
      break;
    case 'sofa':
    case 'lounge': {
      const count = kind === 'sofa' ? 3 : 1;
      legs(0.17);
      soft('linen', 0, 0.26, 0, w, 0.25, d);
      soft('linen', 0, 0.55, -d * 0.4, w - 0.1, 0.52, 0.2, -7);
      for (const side of [-1, 1]) soft('linen', side * (w / 2 - 0.075), 0.42, 0.025, 0.15, 0.37, d - 0.07);
      const width = (w - 0.3) / count;
      for (let i = 0; i < count; i++) {
        const x = -w / 2 + 0.15 + (i + 0.5) * width;
        soft(kind === 'sofa' ? 'linen' : 'pillow', x, 0.42, 0.06, width - 0.014, 0.16, d - 0.26);
        soft('linen', x, 0.59, -d * 0.27, width - 0.022, 0.32, 0.16, -10);
      }
      if (count > 1) {
        soft('book', -w * 0.33, 0.59, -0.06, 0.31, 0.27, 0.14, -16, 4, -13);
        soft('paper', w * 0.32, 0.59, -0.06, 0.29, 0.27, 0.14, -12, -5, 11);
        const throwX = w * 0.18;
        soft('pillow', throwX, 0.508, d * 0.17, 0.30, 0.018, d * 0.47);
        soft('pillow', throwX, 0.425, d * 0.39, 0.30, 0.17, 0.035);
        box('book', throwX, 0.519, d * 0.29, 0.292, 0.004, 0.027);
      }
      break;
    }
    case 'coffee':
    case 'table':
    case 'desk':
    case 'bench': {
      const h = { coffee: 0.34, table: 0.74, desk: 0.73, bench: 0.47 }[kind];
      legs(h);
      box(kind === 'coffee' ? 'stone' : 'body', 0, h, 0, w, 0.07, d);
      if (kind === 'coffee') {
        box('book', 0.06, h + 0.061, -0.17, 0.26, 0.044, 0.31, 0, 9);
        box('paper', 0.05, h + 0.089, -0.17, 0.24, 0.015, 0.29, 0, 9);
        cylinder('ash', -0.13, h + 0.085, 0.29, 0.12, 0.09);
      }
      if (kind === 'table') {
        if (withPendant) pendant();
        box('linen', 0, h + 0.04, 0, w * 0.32, 0.009, d * 0.92);
        for (const side of [-1, 1]) {
          cylinder('porcelain', side * w * 0.28, h + 0.052, -d * 0.18, 0.19, 0.017);
          cylinder('porcelain', side * w * 0.28, h + 0.052, d * 0.2, 0.19, 0.017);
        }
        put('pot', 'book', 0, h + 0.105, 0.04, 0.13, 0.12, 0.13);
        cylinder('jade', 0.018, h + 0.23, 0.04, 0.016, 0.19, 0, 0, -11);
        put('ball', 'shoot', 0.059, h + 0.27, 0.045, 0.065, 0.14, 0.036, 0, 17, -42);
        put('ball', 'leaf', -0.012, h + 0.235, 0.044, 0.075, 0.11, 0.037, -8, 0, 48);
      }
      if (kind === 'desk' && w > 1) {
        const lx = -w * 0.30;
        cylinder('brass', lx, h + 0.055, 0.06, 0.19, 0.036);
        cylinder('metal', lx, h + 0.20, 0.06, 0.022, 0.30);
        box('brass', lx + 0.055, h + 0.35, 0.06, 0.14, 0.023, 0.027);
        put('shade', 'brass', lx + 0.113, h + 0.318, 0.07, 0.21, 0.13, 0.21);
        put('ball', 'opal', lx + 0.113, h + 0.265, 0.07, 0.18, 0.045, 0.18);
        emitter(lx + 0.113, h + 0.265, 0.07, 0.44);
        box('metal', 0, h + 0.075, -0.02, 0.24, 0.05, 0.12);
        box('ash', 0, h + 0.16, -0.03, 0.06, 0.14, 0.05);
        box('edge', 0, h + 0.39, -0.07, 0.63, 0.4, 0.035);
        box('display', 0, h + 0.39, -0.049, 0.58, 0.35, 0.008);
        box('ash', 0, h + 0.046, 0.12, 0.37, 0.015, 0.13);
      }
      if (kind === 'bench') soft('linen', 0, h + 0.06, 0, w - 0.06, 0.075, d - 0.04);
      break;
    }
    case 'chair':
    case 'stool':
      legs(0.42, 0.07);
      soft('linen', 0, 0.43, 0, w, 0.1, d);
      if (kind === 'chair') {
        box('ash', -w * 0.37, 0.57, -d * 0.4, 0.04, 0.3, 0.04);
        box('ash', w * 0.37, 0.57, -d * 0.4, 0.04, 0.3, 0.04);
        soft('body', 0, 0.7, -d * 0.42, w, 0.22, 0.075, -6);
      }
      break;
    case 'bed':
    case 'daybed': {
      const h = kind === 'daybed' ? 0.25 : 0.32;
      soft('edge', 0, h / 2, 0, w, h, d);
      soft('paper', 0, h + 0.095, 0, w - 0.035, 0.2, d - 0.04);
      soft('body', 0, h + 0.43, -d / 2 + 0.025, w + 0.045, 0.64, 0.105);
      const n = w > 1.5 ? 2 : 1;
      for (let i = 0; i < n; i++)
        soft(
          'pillow',
          (i - (n - 1) / 2) * w * 0.47,
          h + 0.229,
          -d * 0.32,
          w * (n === 1 ? 0.73 : 0.42),
          0.13,
          d * 0.21,
          5,
          0,
          i === 0 ? 2 : -2,
        );
      const duvet = room === 'bedroom' ? 'denim' : 'linen';
      soft(duvet, 0, h + 0.218, d * 0.14, w - 0.04, 0.115, d * 0.65);
      soft('pillow', 0, h + 0.276, -d * 0.10, w - 0.045, 0.045, d * 0.12);
      box(room === 'master' ? 'book' : 'paper', 0, h + 0.282, d * 0.34, w - 0.048, 0.018, d * 0.12);
      for (const end of [0.306, 0.374]) box('pillow', 0, h + 0.293, d * end, w - 0.06, 0.003, 0.014);
      break;
    }
    case 'shelf': {
      for (const x of [-1, 1]) box('body', x * (w / 2 - 0.018), 0.36, 0, 0.036, 0.72, d);
      box('edge', 0, 0.36, -d * 0.47, w, 0.69, 0.028);
      for (const y of [0.08, 0.38, 0.71]) box('body', 0, y, 0, w, 0.04, d);
      for (const y of [0.10, 0.40]) {
        for (let i = 0; i < 9; i++) {
          const height = 0.18 + (i % 3) * 0.035;
          box(['book', 'denim', 'paper', 'jade'][i % 4], -w * 0.41 + i * 0.073,
              y + height / 2, 0.025, 0.055, height, d * 0.69);
        }
      }
      break;
    }
    case 'wardrobe':
    case 'counter':
    case 'side':
    case 'media':
    case 'vanity': {
      const h = { wardrobe: 1.03, counter: 0.85, side: 0.43, media: 0.46, vanity: 0.73 }[kind];
      box('ash', 0, 0.041, 0, w - 0.075, 0.08, d - 0.035);
      box('body', 0, h / 2 + 0.035, 0, w, h - 0.07, d);
      box(kind === 'counter' || kind === 'vanity' ? 'stone' : 'chalk', 0, h, 0, w + 0.013, 0.056, d + 0.02);
      const count = Math.max(1, Math.round(w / 0.5));
      for (let i = 0; i < count; i++) {
        const dx = ((i + 0.5) * w) / count - w / 2;
        box('chalk', dx, h * 0.51, d * 0.5 + 0.004, w / count - 0.015, h - 0.13, 0.023);
        box('metal', dx, h * 0.76, d * 0.5 + 0.021, Math.min((w / count) * 0.31, 0.18), 0.014, 0.015);
      }
      if (kind === 'media') {
        box('ash', 0, h + 0.06, 0, 0.45, 0.04, 0.18);
        box('metal', 0, h + 0.13, 0, 0.07, 0.16, 0.04);
        box('display', 0, h + 0.48, -0.01, w * 0.8, 0.71, 0.042);
        box('inner', 0, h + 0.48, 0.016, w * 0.77, 0.665, 0.009);
      }
      if (kind === 'vanity') {
        soft('chalk', 0, h + 0.06, 0, w * 0.7, 0.1, d * 0.75);
        soft('ash', 0, h + 0.115, 0, w * 0.51, 0.016, d * 0.5);
      }
      if (kind === 'side' && w > 0.45) {
        cylinder('edge', 0, h + 0.05, 0, 0.16, 0.05);
        cylinder('metal', 0, h + 0.15, 0, 0.032, 0.2);
        put('pot', 'opal', 0, h + 0.31, 0, 0.23, 0.19, 0.23, 180);
        cylinder('brass', 0, h + 0.409, 0, 0.067, 0.014);
        emitter(0, h + 0.31, 0, 0.56);
      }
      break;
    }
    case 'fridge':
      box('edge', 0, 0.7, 0, w, 1.4, d);
      box('porcelain', 0, 0.95, d * 0.49, w - 0.025, 0.86, 0.055);
      box('porcelain', 0, 0.292, d * 0.49, w - 0.025, 0.4, 0.055);
      box('metal', w * 0.34, 0.9, d * 0.55, 0.025, 0.23, 0.025);
      break;
    case 'sink':
      soft('metal', 0, 0.889, 0, w, 0.029, d);
      soft('inner', 0, 0.91, 0, w * 0.77, 0.017, d * 0.73);
      cylinder('metal', 0, 0.996, -d * 0.38, 0.027, 0.2);
      box('metal', 0, 1.084, -d * 0.18, 0.027, 0.026, 0.17);
      break;
    case 'hob':
      box('ash', 0, 0.888, 0, w, 0.025, d);
      for (const x of [-w * 0.25, w * 0.25]) {
        cylinder('display', x, 0.908, 0, 0.21, 0.013);
        cylinder('ash', x, 0.92, 0, 0.12, 0.012);
      }
      break;
    case 'toilet':
      put('pot', 'porcelain', 0, 0.17, 0.02, w * 0.66, 0.32, d * 0.64);
      soft('chalk', 0, 0.37, 0.06, w, 0.18, d * 0.78);
      soft('porcelain', 0, 0.47, 0.065, w * 0.88, 0.055, d * 0.66);
      soft('chalk', 0, 0.53, -d * 0.37, w * 0.9, 0.46, 0.14);
      break;
    case 'shower':
      box('stone', 0, 0.048, 0, w, 0.08, d);
      cylinder('metal', 0, 0.093, 0.12, 0.1, 0.015);
      box('glass', w * 0.47, 0.44, 0, 0.019, 0.76, d * 0.92);
      cylinder('metal', -0.2, 0.49, -d * 0.41, 0.027, 0.86);
      box('metal', -0.2, 0.92, -d * 0.26, 0.025, 0.026, 0.29);
      cylinder('ash', -0.2, 0.91, -0.1, 0.13, 0.02);
      break;
    case 'washer':
      box('porcelain', 0, 0.422, 0, w, 0.84, d);
      cylinder('edge', 0, 0.4, d * 0.5, 0.44, 0.042, 90);
      cylinder('glass', 0, 0.4, d * 0.54, 0.33, 0.025, 90);
      box('metal', -0.12, 0.72, d * 0.51, 0.18, 0.052, 0.02);
      break;
    case 'plant':
      put('pot', 'book', 0, 0.16, 0, w * 0.69, 0.32, d * 0.69);
      for (let i = 0; i < 9; i++) {
        const a = i * 2.4;
        cylinder('jade', 0.055 * Math.sin(a), 0.43, 0.055 * Math.cos(a), 0.016, 0.30,
                 23 * Math.cos(a), 0, -23 * Math.sin(a));
        put(
          'ball',
          ['leaf', 'shoot', 'jade'][i % 3],
          0.12 * Math.sin(a),
          0.54 + (i % 3) * 0.085,
          0.12 * Math.cos(a),
          0.14,
          0.39,
          0.09,
          26 * Math.cos(a),
          i * 41,
          -28 * Math.sin(a),
        );
      }
      break;
  }
}

function eachFixedFixture(visit) {
  for (const [x, z, angle] of [[0.28, 5.18, 90], [9.12, 5.09, -90]]) {
    visit('壁挂空调', x, z, angle, parts => {
      parts.part('cushion', 'chalk', 0, 0.83, 0, 0.81, 0.24, 0.2);
      parts.part('eased', 'ash', 0, 0.758, 0.092, 0.68, 0.028, 0.014);
      parts.part('eased', 'glass', 0.28, 0.85, 0.1, 0.075, 0.022, 0.01);
    });
  }
  for (const [cx, cz, w, d] of referencePlan.ledges) {
    visit('窗外设备平台', cx, cz, 0, parts => {
      parts.part('block', 'edge', 0, -0.08, 0, w, 0.11, d);
      for (const side of [-1, 1])
        parts.part('block', 'chalk', side * (w / 2 - 0.025), 0.08, 0, 0.05, 0.24, d);
      parts.part('block', 'chalk', 0, 0.08, d / 2 - 0.025, w, 0.24, 0.05);
    });
    if (w < 0.4) continue;
    visit('空调室外机', cx, cz, 0, parts => {
      const unitW = Math.min(w * 0.77, 0.9), unitD = Math.min(d * 0.62, 0.52);
      parts.part('eased', 'body', 0, 0.25, 0, unitW, 0.49, unitD);
      parts.part('eased', 'ash', 0, 0.27, unitD / 2, unitW * 0.84, 0.31, 0.021);
      for (let i = 0; i < 6; i++)
        parts.part('block', 'chalk', 0, 0.14 + i * 0.05, unitD / 2 + 0.015, unitW * 0.85, 0.016, 0.018);
    });
  }
  // Glazed folding partition at the kitchen entrance, shown stacked open.
  visit('厨房折叠隔断（收起）', 3.16, 2.12, 0, parts => {
    for (let i = -1; i <= 1; i++)
      parts.part('eased', 'glass', i * 0.13, 0.34, 0, 0.2, 0.65, 0.031, 0, i === 0 ? 40 : -40);
  });
}

function curtain(x, z, width, materials) {
  const parts = new Parts(materials);
  for (let i = 0; i < 12; i++)
    parts.part(
      'cushion',
      i % 2 ? 'paper' : 'pillow',
      (i + 0.5) / 12,
      0.35,
      Math.cos(i * Math.PI) * 0.016,
      0.106,
      0.68,
      0.065,
    );
  const left = parts.finish(),
    right = left.clone();
  left.position.set(x, 0.03, z);
  right.position.set(x + width, 0.03, z);
  return {
    left,
    right,
    set(position) {
      const side = width * (0.49 - (0.405 * position) / 100);
      left.scale.x = side;
      // Keep a positive determinant for correctly lit instanced geometry.
      right.scale.x = side;
      right.quaternion.setFromAxisAngle(axisY, Math.PI);
    },
  };
}

function glowTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const ctx = canvas.getContext('2d'),
    g = ctx.createRadialGradient(64, 64, 0, 64, 64, 63);
  g.addColorStop(0, 'rgba(255,255,255,.94)');
  g.addColorStop(0.53, 'rgba(255,255,255,.46)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new T.CanvasTexture(canvas);
  tex.colorSpace = T.SRGBColorSpace;
  return tex;
}

export function buildFurnishings(materials = makeMaterials()) {
  const parts = new Parts(materials);
  const emitters = [];
  for (const [room, kind, x, z, angle, w, d] of furniture)
    parts.at(x, 0, z, angle, () => furnish(parts, kind, w, d, room, emitters));
  const group = parts.finish();
  group.userData.emitters = emitters;
  return group;
}

export function buildWallFixtures(materials = makeMaterials()) {
  const parts = new Parts(materials);
  eachFixedFixture((name, x, z, angle, draw) => parts.at(x, 0, z, angle, () => draw(parts)));
  return parts.finish();
}

const furnitureNames = {
  rug: '地毯', sofa: '三人沙发', lounge: '休闲椅', coffee: '茶几组合', media: '电视柜组合', side: '边几',
  table: '餐桌组合', pendant: '餐吊灯', chair: '椅子', bench: '换鞋凳', counter: '橱柜', sink: '水槽龙头',
  hob: '灶具', fridge: '冰箱', toilet: '坐便器', vanity: '浴室柜', shower: '淋浴区',
  desk: '书桌', daybed: '榻榻米', shelf: '书架', bed: '床', wardrobe: '衣柜', stool: '圆凳', washer: '洗衣机', plant: '盆栽',
};
let renovationKit;
export function getRenovationKit() {
  if (renovationKit) return renovationKit;
  const templates = new Map(), fixed = [], counts = new Map();
  const cm = n => Math.round(n * 1000) / 10;
  function measure(x, z, a, parts) {
    const bounds = parts.bounds(), center = bounds.getCenter(new T.Vector3()), size = bounds.getSize(new T.Vector3());
    const at = center.clone().applyAxisAngle(axisY, radians(a));
    return { center, bottom: bounds.min.y, size, values: {
      x: cm(homeFrame.offsetX + homeFrame.scaleX * (x + at.x)), z: cm(z + at.z), a: (a + 360) % 360,
      l: cm(size.x), w: cm(size.z), h: cm(size.y), base: cm(bounds.min.y),
    } };
  }
  function register(room, kind, x, z, a, w, d) {
    const key = room + '-' + kind, ordinal = (counts.get(key) || 0) + 1;
    counts.set(key, ordinal);
    const id = key + '-' + ordinal, parts = new Parts();
    furnish(parts, kind, w, d, room, [], false);
    const { center, bottom, size, values } = measure(x, z, a, parts);
    let name = furnitureNames[kind];
    if (kind === 'side' && w > .45) name = '边几与台灯';
    if (kind === 'desk' && w > 1) name = '书桌与电脑';
    const item = { id, template: id, name: name + (ordinal > 1 ? ' ' + ordinal : ''), ...values };
    templates.set(id, { item, kind, room, create(materials) {
      const geometry = parts.finish(materials);
      geometry.position.set(-center.x, -bottom, -center.z);
      const group = new T.Group();
      group.add(geometry);
      return group;
    }, size });
  }
  for (const row of furniture) {
    register(...row);
    if (row[1] === 'table') register(row[0], 'pendant', ...row.slice(2));
  }
  eachFixedFixture((name, x, z, a, draw) => {
    const parts = new Parts();
    draw(parts);
    fixed.push({ name, ...measure(x, z, a, parts).values });
  });
  renovationKit = { templates, fixed };
  return renovationKit;
}

export function buildApartment(manager) {
  const root = new T.Group();
  const layers = { floor: new T.Group(), furniture: new T.Group(), shell: new T.Group() };
  root.add(...Object.values(layers));
  const materials = makeMaterials(), interior = makeMaterials();
  const lighting = createRoomLighting();
  for (const name of Object.keys(finishes)) {
    const emission = name === 'windowPane' ? 0.85 : name === 'opal' ? 2.1 : 0;
    const layer = name === 'plinth' || name === 'floorLip' ? layers.floor : layers.shell;
    lighting.apply(materials[name], emission, layer.position);
    lighting.apply(interior[name], emission, layers.furniture.position);
  }
  const loader = new T.TextureLoader(manager);
  // Reflect at the apartment root so hinges, asymmetric furniture, animated
  // curtain panels and their shadows all inherit the same handedness.
  root.position.x = homeFrame.offsetX;
  root.scale.x = homeFrame.scaleX;
  // Two soft impressions of the actual footprint anchor the cutaway to the
  // white ground. UVs here also run from the top-left of the source plan.
  const shadowCanvas = document.createElement('canvas');
  shadowCanvas.width = shadowCanvas.height = 512;
  const ctx = shadowCanvas.getContext('2d');
  const shadowPath = new Path2D();
  footprint.forEach(([x, z], i) =>
    i
      ? shadowPath.lineTo((x + 1.38) * 40, (z + 1.42) * 40)
      : shadowPath.moveTo((x + 1.38) * 40, (z + 1.42) * 40),
  );
  shadowPath.closePath();
  ctx.fillStyle = '#596571';
  ctx.globalAlpha = 0.18;
  ctx.filter = 'blur(8px)';
  ctx.fill(shadowPath);
  ctx.globalAlpha = 0.12;
  ctx.filter = 'blur(2.5px)';
  ctx.fill(shadowPath);
  const shadowMap = new T.CanvasTexture(shadowCanvas);
  shadowMap.colorSpace = T.SRGBColorSpace;
  const penumbra = new T.Mesh(
    new T.PlaneGeometry(12.8, 12.8),
    new T.MeshBasicMaterial({ map: shadowMap, transparent: true, depthWrite: false }),
  );
  penumbra.rotation.x = -Math.PI / 2;
  penumbra.position.set(5.12, -0.318, 5.12);
  penumbra.raycast = () => {};
  layers.floor.add(penumbra, slab(footprint, -0.26, 0.19, materials.plinth, 0.044), slab(footprint, -0.083, 0.06, materials.floorLip, 0.025));
  const floors = {
    clay: bakedFloor(loader, 'a1-floor-clay.webp'),
    studio: bakedFloor(loader, 'a1-floor-cel.webp'),
  };
  const floorMaterial = paint(0xffffff, floors.clay);
  const bareFloors = {
    clay: bakedFloor(loader, 'a1-floor-open-clay.webp'),
    studio: bakedFloor(loader, 'a1-floor-open-cel.webp'),
  };
  const bareMap = { value: bareFloors.clay }, bareMix = { value: 0 };
  lighting.apply(floorMaterial);
  const lightFloor = floorMaterial.onBeforeCompile;
  floorMaterial.onBeforeCompile = shader => {
    lightFloor(shader);
    Object.assign(shader.uniforms, { bareMap, bareMix });
    shader.fragmentShader = 'uniform sampler2D bareMap;\nuniform float bareMix;\n' + shader.fragmentShader.replace(
      '#include <map_fragment>', `#include <map_fragment>
      diffuseColor.rgb = mix(diffuseColor.rgb, texture2D(bareMap, vMapUv).rgb, bareMix);`);
  };
  floorMaterial.customProgramCacheKey = () => 'julong-open-floor-v1';
  for (const room of rooms) layers.floor.add(horizontalSurface(room.polygon, 0.004, floorMaterial));
  const furnishings = buildFurnishings(interior);
  layers.furniture.add(furnishings);
  const cut = makeWalls(false, materials),
    full = makeWalls(true, materials);
  full.visible = false;
  layers.shell.add(cut, full, buildWallFixtures(materials));
  const curtains = Object.fromEntries(Object.entries(curtainRails).map(([room, args]) => [room, curtain(...args, materials)]));
  Object.values(curtains).forEach((c) => {
    c.set(65);
    layers.shell.add(c.left, c.right);
  });
  const mask = glowTexture(),
    glows = {};
  const halos = furnishings.userData.emitters.map(({ room, position, size }) => {
    const halo = new T.Sprite(new T.SpriteMaterial({
      map: mask, color: 0xffbe79, blending: T.AdditiveBlending, depthWrite: false, opacity: 0,
    }));
    halo.position.copy(position);
    halo.scale.setScalar(size);
    halo.raycast = () => {};
    halo.renderOrder = 3;
    layers.furniture.add(halo);
    return { room, halo };
  });
  for (const room of rooms) {
    const [x, z] = room.label;
    const light = new T.Mesh(
      new T.PlaneGeometry(room.id === 'living' ? 2.8 : 1.7, room.id === 'living' ? 2.8 : 1.7),
      new T.MeshBasicMaterial({ map: mask, transparent: true, depthWrite: false, opacity: 0 }),
    );
    light.rotation.x = -Math.PI / 2;
    light.position.set(x, 0.033, z);
    light.renderOrder = 2;
    light.raycast = () => {};
    layers.floor.add(light);
    glows[room.id] = light;
  }
  let editing = false, separation = 0;
  return {
    root,
    interior,
    lightMaterial(material, emission = 0, layerOffset) {
      lighting.apply(material, emission, layerOffset);
    },
    setEditing(value) {
      editing = value;
      layers.furniture.visible = !value;
      bareMix.value = value ? 1 : T.MathUtils.smoothstep(separation, 0, 0.36);
    },
    setSpread(fraction) {
      separation = fraction;
      layers.furniture.position.y = layerRise.furniture * fraction;
      layers.shell.position.y = layerRise.shell * fraction;
      bareMix.value = editing ? 1 : T.MathUtils.smoothstep(fraction, 0, 0.36);
    },
    setNight(on) {
      lighting.setNight(on);
      for (const glow of Object.values(glows)) glow.visible = !on;
      for (const { halo } of halos) halo.visible = on;
    },
    setFinish(style) {
      floorMaterial.map = floors[style];
      bareMap.value = bareFloors[style];
      for (const [key, tones] of Object.entries(finishes)) {
        materials[key].color.setHex(tones[style]);
        interior[key].color.setHex(tones[style]);
      }
      for (const glow of Object.values(glows)) glow.material.color.setHex(style === 'clay' ? 0xfff7ed : 0xffdeab);
    },
    setFull(value) {
      cut.visible = !value;
      full.visible = value;
    },
    update(devices) {
      lighting.update(devices);
      for (const { room, halo } of halos) halo.material.opacity = 0.31 * lighting.power(room);
      for (const [room, glow] of Object.entries(glows)) {
        const lights = devices.filter((d) => d.room === room && d.kind === 'light' && d.online && d.on);
        const level = lights.reduce((best, d) => Math.max(best, d.value ?? 100), 0);
        glow.material.opacity = lights.length ? 0.14 + (0.27 * level) / 100 : 0;
      }
      for (const [room, drape] of Object.entries(curtains)) {
        const d = devices.find((d) => d.room === room && d.kind === 'cover' && d.bound)
          || devices.find((d) => d.room === room && d.kind === 'cover');
        const known = d?.online && typeof d.value === 'number';
        drape.left.visible = drape.right.visible = known;
        if (known) drape.set(d.value);
      }
    },
  };
}
