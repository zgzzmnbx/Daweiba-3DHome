import * as T from 'three';
import { RoundedBoxGeometry } from './vendor/three/RoundedBoxGeometry.js';
import { homeFrame, referencePlan } from './plan.js';

const { footprint, furniture, rooms, walls } = referencePlan;

const geometries = {
  block: new T.BoxGeometry(1, 1, 1),
  eased: new RoundedBoxGeometry(1, 1, 1, 2, 0.035),
  cushion: new RoundedBoxGeometry(1, 1, 1, 3, 0.13),
  ball: new T.SphereGeometry(0.5, 14, 10),
  drum: new T.CylinderGeometry(0.5, 0.5, 1, 32),
  pot: new T.CylinderGeometry(0.5, 0.36, 1, 20),
};
const palette = {
  chalk: 0xf7eedc,
  porcelain: 0xf2f1e7,
  cut: 0x71827e,
  linen: 0x82a59b,
  denim: 0x91a6ba,
  pillow: 0xf4e6d4,
  edge: 0xa0aaa3,
  ash: 0xa57e61,
  stone: 0xd3d6cc,
  body: 0xe1c29b,
  metal: 0x61777b,
  glass: 0xa1cccd,
  display: 0x354b55,
  leaf: 0x669477,
  shoot: 0xa4b672,
  jade: 0x437a70,
  paper: 0xf9f3e2,
  book: 0xc67c58,
  rug: 0xf5ece1,
  inner: 0x7d9798,
};

// The ramp stores linear irradiance. Nearest filtering keeps the painted
// bands distinct even on rounded upholstery and foliage.
const lightBands = new T.DataTexture(new Uint8Array([12, 12, 36, 82, 150, 217, 248, 255]), 8, 1, T.RedFormat);
lightBands.magFilter = lightBands.minFilter = T.NearestFilter;
lightBands.needsUpdate = true;
const paint = (color, map = null) => new T.MeshToonMaterial({ color, map, gradientMap: lightBands });
const materials = Object.fromEntries(
  Object.entries(palette).map(([key, color]) => [key, paint(color)]),
);
// These printed marks use apartment-space metres. Instancing, camera zoom
// and a change from plan to axonometric view preserve their scale on the part.
function printFinish(key, mark) {
  const material = materials[key];
  material.customProgramCacheKey = () => key;
  material.onBeforeCompile = (shader) => {
    shader.vertexShader = 'varying vec3 paperPos;\n' + shader.vertexShader.replace(
      '#include <project_vertex>',
      `#include <project_vertex>
       vec4 inkPoint = vec4(transformed, 1.);
       #ifdef USE_INSTANCING
         inkPoint = instanceMatrix * inkPoint;
       #endif
       paperPos = (modelMatrix * inkPoint).xyz;`,
    );
    shader.fragmentShader = 'varying vec3 paperPos;\n' +
      shader.fragmentShader.replace('#include <color_fragment>', '#include <color_fragment>\n' + mark);
  };
}
printFinish('cut', `
  float cutPhase = (paperPos.x + paperPos.z) * 8.;
  float fw = max(fwidth(cutPhase), .001);
  float hatch = (1.-smoothstep(.06, .06+fw, abs(fract(cutPhase)-.5))) * (1.-smoothstep(.3,.65,fw));
  diffuseColor.rgb *= 1.-.30*hatch;
`);
printFinish('glass', `
  float panePhase = dot(paperPos, vec3(1.9,-1.37,1.9));
  float f = fract(panePhase), fw = min(.08, max(fwidth(panePhase), .002));
  float reflection = smoothstep(.21-fw,.21+fw,f) - smoothstep(.35-fw,.35+fw,f)
                   + smoothstep(.42-fw,.42+fw,f) - smoothstep(.45-fw,.45+fw,f);
  diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.89,.96,.95), reflection*.47);
`);
// BoxGeometry's third material is its upward face. The section fill stops
// exactly at wall openings and disappears when the full elevation is shown.
materials.cutWall = [materials.chalk, materials.chalk, materials.cut, materials.chalk, materials.chalk, materials.chalk];
const radians = T.MathUtils.degToRad;
const axisY = new T.Vector3(0, 1, 0);

// Store repeated components as instances, including their parent transforms.
class Parts {
  constructor(finishes = materials) {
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
  finish() {
    const group = new T.Group();
    for (const { type, finish, transforms } of this.batches.values()) {
      const mesh = new T.InstancedMesh(geometries[type], this.finishes[finish], transforms.length);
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

function slab(points, bottom, depth, color, bevel) {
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
  const mesh = new T.Mesh(geometry, paint(color));
  mesh.position.y = bottom;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function spans(wall, solid, opening) {
  let start = wall.a;
  for (const gap of wall.gaps) {
    if (gap.a > start) solid(start, gap.a);
    opening?.(gap);
    start = gap.b;
  }
  if (start < wall.b) solid(start, wall.b);
}

function bakedTexture(loader, name, flipY) {
  const tex = loader.load(new URL('./assets/' + name, import.meta.url).href);
  tex.flipY = flipY;
  tex.colorSpace = T.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

export function makeWalls(full) {
  const parts = new Parts();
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
          beam(a, b, sill + 0.028, top - sill - 0.03, 0.028, 'glass');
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

function furnish(parts, kind, w, d, room) {
  const put = (...args) => parts.part(...args);
  const box = (mat, x, y, z, ww, hh, dd, ...rot) => put('eased', mat, x, y, z, ww, hh, dd, ...rot);
  const soft = (mat, x, y, z, ww, hh, dd, ...rot) => put('cushion', mat, x, y, z, ww, hh, dd, ...rot);
  const cylinder = (mat, x, y, z, diam, h, ...rot) => put('drum', mat, x, y, z, diam, h, diam, ...rot);
  const legs = (h, inset = 0.08) => {
    for (const x of [-w / 2 + inset, w / 2 - inset])
      for (const z of [-d / 2 + inset, d / 2 - inset]) box('ash', x, h / 2, z, 0.042, h, 0.042);
  };
  switch (kind) {
    case 'rug':
      box('rug', 0, 0.014, 0, w, 0.022, d);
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
        put('pot', 'paper', 0, h + 0.31, 0, 0.23, 0.19, 0.23, 180);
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

function ledges(parts) {
  for (const [x, z, w, d] of referencePlan.ledges) {
    parts.part('block', 'edge', x, -0.08, z, w, 0.11, d);
    for (const side of [-1, 1])
      parts.part('block', 'chalk', x + side * (w / 2 - 0.025), 0.08, z, 0.05, 0.24, d);
    parts.part('block', 'chalk', x, 0.08, z + d / 2 - 0.025, w, 0.24, 0.05);
    if (w < 0.4) continue;
    const unitW = Math.min(w * 0.77, 0.9),
      unitD = Math.min(d * 0.62, 0.52);
    parts.part('eased', 'body', x, 0.25, z, unitW, 0.49, unitD);
    parts.part('eased', 'ash', x, 0.27, z + unitD / 2, unitW * 0.84, 0.31, 0.021);
    for (let i = 0; i < 6; i++)
      parts.part('block', 'chalk', x, 0.14 + i * 0.05, z + unitD / 2 + 0.015, unitW * 0.85, 0.016, 0.018);
  }
  // Glazed folding partition at the kitchen entrance, shown stacked open.
  for (let i = 0; i < 3; i++)
    parts.part('eased', 'glass', 3.03 + i * 0.13, 0.34, 2.12, 0.2, 0.65, 0.031, 0, i % 2 ? 40 : -40);
}

function curtain(x, z, width) {
  const parts = new Parts();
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
  g.addColorStop(0, 'rgba(255,222,146,.94)');
  g.addColorStop(0.53, 'rgba(255,225,165,.46)');
  g.addColorStop(1, 'rgba(255,235,191,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new T.CanvasTexture(canvas);
  tex.colorSpace = T.SRGBColorSpace;
  return tex;
}

export function buildFurnishings(rugMaterial = materials.rug) {
  const parts = new Parts({ ...materials, rug: rugMaterial });
  for (const [room, kind, x, z, angle, w, d] of furniture)
    parts.at(x, 0, z, angle, () => furnish(parts, kind, w, d, room));
  for (const [x, z, angle] of [
    [0.28, 5.18, 90],
    [9.12, 5.09, -90],
  ]) {
    parts.at(x, 0.7, z, angle, () => {
      parts.part('cushion', 'chalk', 0, 0.13, 0, 0.81, 0.24, 0.2);
      parts.part('eased', 'ash', 0, 0.058, 0.092, 0.68, 0.028, 0.014);
      parts.part('eased', 'glass', 0.28, 0.15, 0.1, 0.075, 0.022, 0.01);
    });
  }
  ledges(parts);
  return parts.finish();
}

export function buildApartment(manager) {
  const root = new T.Group();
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
  root.add(penumbra);
  root.add(slab(footprint, -0.26, 0.19, 0x899e9d, 0.044), slab(footprint, -0.083, 0.06, 0xe4d7b9, 0.025));
  const mat = paint(0xffffff, bakedTexture(loader, 'a1-floor-cel.webp', false));
  for (const room of rooms) root.add(horizontalSurface(room.polygon, 0.004, mat));
  root.add(buildFurnishings(paint(0xffffff, bakedTexture(loader, 'woven-rug.webp', true))));
  const cut = makeWalls(false),
    full = makeWalls(true);
  full.visible = false;
  root.add(cut, full);
  const curtains = { living: curtain(0.67, 8.61, 2.36), master: curtain(7.55, 7.61, 1.44) };
  Object.values(curtains).forEach((c) => {
    c.set(65);
    root.add(c.left, c.right);
  });
  const mask = glowTexture(),
    glows = {};
  for (const room of rooms) {
    const [x, z] = room.label;
    const light = new T.Mesh(
      new T.PlaneGeometry(room.id === 'living' ? 2.8 : 1.7, room.id === 'living' ? 2.8 : 1.7),
      new T.MeshBasicMaterial({ map: mask, transparent: true, depthWrite: false, opacity: 0 }),
    );
    light.rotation.x = -Math.PI / 2;
    light.position.set(x, 0.033, z);
    light.renderOrder = 2;
    root.add(light);
    glows[room.id] = light;
  }
  return {
    root,
    setFull(value) {
      cut.visible = !value;
      full.visible = value;
    },
    update(devices) {
      for (const [room, glow] of Object.entries(glows)) {
        const lamp = devices.find((d) => d.room === room && d.kind === 'light');
        glow.material.opacity = lamp?.online && lamp.on ? 0.14 + (0.27 * (lamp.value ?? 100)) / 100 : 0;
      }
      for (const [room, drape] of Object.entries(curtains)) {
        const d = devices.find((d) => d.room === room && d.kind === 'cover');
        const known = d?.online && typeof d.value === 'number';
        drape.left.visible = drape.right.visible = known;
        if (known) drape.set(d.value);
      }
    },
  };
}
