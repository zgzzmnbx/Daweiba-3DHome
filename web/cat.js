import * as T from 'three';
import { GLTFLoader } from './vendor/three/GLTFLoader.js';
import { homeFrame, rooms, roomAt } from './plan.js';

const toWorldX = (rx) => homeFrame.offsetX + homeFrame.scaleX * rx;
const toRefX = (wx) => (wx - homeFrame.offsetX) / homeFrame.scaleX;
const toWorld = ([rx, rz]) => [toWorldX(rx), rz];

const REF_NODES = {
  living_north: [1.12, 4.95],
  living_rug: [1.85, 5.25],
  living_west_mid: [1.00, 6.00],
  living_west_south: [1.00, 7.15],
  balcony_entry: [1.15, 7.85],
  balcony_sun: [1.95, 8.25],
  balcony_east: [2.42, 8.20],
  dining_west: [1.02, 4.05],
  dining_nw: [1.02, 2.85],
  dining_mid: [1.95, 4.15],
  hall_west: [3.65, 4.15],
  hall_bath: [5.00, 4.15],
  hall_bed: [5.46, 4.15],
  hall_east: [6.68, 4.15],
  entry_south: [1.15, 2.15],
  entry_mid: [1.18, 1.38],
  kitchen_entry: [1.95, 1.55],
  kitchen_mid: [2.75, 1.55],
  kitchen_south: [2.55, 2.00],
  door_bath: [5.00, 3.57],
  bath_in: [5.00, 3.12],
  bath_mid: [4.95, 2.40],
  door_study: [6.69, 3.57],
  study_in: [6.72, 3.08],
  study_mid: [7.45, 3.08],
  door_bedroom: [5.46, 4.73],
  bedroom_in: [5.46, 5.35],
  bedroom_mid: [5.45, 6.15],
  door_master: [6.68, 4.73],
  master_in: [6.68, 5.25],
  master_mid: [6.55, 6.20],
  master_south: [6.65, 7.30],
  master_foot: [7.75, 7.35],
};

const EDGES = [
  ['living_north', 'living_rug'],
  ['living_north', 'living_west_mid'],
  ['living_west_mid', 'living_west_south'],
  ['living_west_south', 'balcony_entry'],
  ['balcony_entry', 'balcony_sun'],
  ['balcony_sun', 'balcony_east'],
  ['living_north', 'dining_west'],
  ['dining_west', 'dining_nw'],
  ['dining_west', 'dining_mid'],
  ['dining_nw', 'entry_south'],
  ['entry_south', 'entry_mid'],
  ['entry_mid', 'kitchen_entry'],
  ['kitchen_entry', 'kitchen_mid'],
  ['kitchen_mid', 'kitchen_south'],
  ['dining_mid', 'hall_west'],
  ['hall_west', 'hall_bath'],
  ['hall_bath', 'hall_bed'],
  ['hall_bed', 'hall_east'],
  ['hall_bath', 'door_bath'],
  ['door_bath', 'bath_in'],
  ['bath_in', 'bath_mid'],
  ['hall_east', 'door_study'],
  ['door_study', 'study_in'],
  ['study_in', 'study_mid'],
  ['hall_bed', 'door_bedroom'],
  ['door_bedroom', 'bedroom_in'],
  ['bedroom_in', 'bedroom_mid'],
  ['hall_east', 'door_master'],
  ['door_master', 'master_in'],
  ['master_in', 'master_mid'],
  ['master_mid', 'master_south'],
  ['master_south', 'master_foot'],
];

const DESTINATIONS = [
  'living_north',
  'living_rug',
  'living_west_south',
  'balcony_sun',
  'balcony_east',
  'dining_nw',
  'dining_mid',
  'entry_mid',
  'kitchen_mid',
  'kitchen_south',
  'bath_mid',
  'study_in',
  'study_mid',
  'bedroom_in',
  'bedroom_mid',
  'master_mid',
  'master_foot',
];

const WORLD_NODES = Object.fromEntries(
  Object.entries(REF_NODES).map(([id, pt]) => [id, toWorld(pt)]),
);

export const catGraph = {
  nodes: REF_NODES,
  worldNodes: WORLD_NODES,
  edges: EDGES,
};

const ADJACENCY = Object.fromEntries(Object.keys(REF_NODES).map((k) => [k, []]));
for (const [a, b] of EDGES) {
  ADJACENCY[a].push(b);
  ADJACENCY[b].push(a);
}

function findPath(start, goal) {
  if (start === goal) return [start];
  const prev = new Map([[start, null]]);
  const queue = [start];
  while (queue.length) {
    const cur = queue.shift();
    if (cur === goal) break;
    for (const next of ADJACENCY[cur]) {
      if (!prev.has(next)) {
        prev.set(next, cur);
        queue.push(next);
      }
    }
  }
  if (!prev.has(goal)) return [start];
  const path = [];
  for (let cur = goal; cur !== null; cur = prev.get(cur)) path.push(cur);
  return path.reverse();
}

const srgb = (hex) => new T.Color().setHex(hex).convertSRGBToLinear();
const C_SEAL = srgb(0x37241c);
const C_SEAL_EAR = srgb(0x33211a);
const C_INNER_EAR = srgb(0x9b7868);
const C_NOSE = srgb(0x4f312c);
const C_PUPIL = srgb(0x151923);
const C_EYE_BLUE = srgb(0x46aeff);
const C_WHISKER = srgb(0xf5efe6);
const C_MOUTH_PINK = srgb(0xde707e);
const C_PAW = srgb(0x36241c);
const C_CREAM = srgb(0xf2e5d2);
const C_BODY = srgb(0xf3e7d5);
const C_BACK_LATTE = srgb(0xe2ceb4);
const C_BELLY = srgb(0xfaf2e6);
const C_TAIL_BASE = srgb(0x6e5140);

const clamp01 = (v) => Math.max(0, Math.min(1, v));
const smoothstep = (e0, e1, x) => {
  const t = clamp01((x - e0) / (e1 - e0));
  return t * t * (3 - 2 * t);
};

function paintSiameseColors(mesh) {
  const geo = mesh.geometry;
  const pos = geo.attributes.position;
  const uv = geo.attributes.uv;
  const skinIndex = geo.attributes.skinIndex;
  const skinWeight = geo.attributes.skinWeight;
  const bones = mesh.skeleton?.bones || [];
  const colors = new Float32Array(pos.count * 3);
  const c = new T.Color();

  for (let i = 0; i < pos.count; i++) {
    let boneName = '';
    if (skinIndex && skinWeight && bones.length) {
      let bestW = -1;
      for (let k = 0; k < 4; k++) {
        const w = skinWeight.getComponent(i, k);
        if (w > bestW) {
          bestW = w;
          boneName = bones[skinIndex.getComponent(i, k)]?.name || '';
        }
      }
    }
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    const u = uv ? uv.getX(i) : 0;
    const v = uv ? uv.getY(i) : 0;

    if (boneName.startsWith('eye.')) {
      if (u >= 0.875) c.copy(C_PUPIL);
      else if (u >= 0.375 && u < 0.5) c.copy(C_EYE_BLUE);
      else c.copy(C_SEAL);
    } else if (boneName.startsWith('ear.')) {
      if (u >= 0.625 && u < 0.75) c.copy(C_INNER_EAR);
      else c.copy(C_SEAL_EAR);
    } else if (boneName === 'head_018' || boneName === 'mouth_021') {
      if (u >= 0.75 && u < 0.875 && v < 0.5) {
        c.copy(C_WHISKER);
      } else if (u >= 0.75 && u < 0.875 && v >= 0.66) {
        c.copy(C_MOUTH_PINK);
      } else if (boneName === 'head_018' && u >= 0.625 && u < 0.75) {
        c.copy(C_NOSE);
      } else {
        const r = Math.hypot(x / 0.78, (y - 2.68) / 0.62, Math.max(0, 2.22 - z) / 0.82);
        c.copy(C_SEAL).lerp(C_CREAM, smoothstep(0.58, 1.08, r));
      }
    } else if (boneName.startsWith('foot.') || boneName.startsWith('leg.')) {
      c.copy(C_PAW).lerp(C_CREAM, smoothstep(0.45, 0.95, y));
    } else if (boneName.startsWith('tail')) {
      c.copy(C_TAIL_BASE).lerp(C_SEAL_EAR, smoothstep(-1.33, -1.75, z));
    } else {
      c.copy(C_BODY);
      if (y > 1.85) c.lerp(C_BACK_LATTE, smoothstep(1.85, 2.32, y) * 0.65);
      else if (y < 1.35) c.lerp(C_BELLY, smoothstep(1.35, 0.88, y) * 0.45);
    }

    colors[i * 3] = c.r;
    colors[i * 3 + 1] = c.g;
    colors[i * 3 + 2] = c.b;
  }

  geo.setAttribute('color', new T.BufferAttribute(colors, 3));
}

function makeShadowDisk() {
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createRadialGradient(32, 32, 4, 32, 32, 30);
  grad.addColorStop(0, 'rgba(22, 24, 32, 0.34)');
  grad.addColorStop(0.55, 'rgba(22, 24, 32, 0.14)');
  grad.addColorStop(1, 'rgba(22, 24, 32, 0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 64);
  const map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  const mat = new T.MeshBasicMaterial({ map, transparent: true, depthWrite: false, opacity: 0.72 });
  const mesh = new T.Mesh(new T.PlaneGeometry(0.42, 0.58), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = 0.008;
  mesh.raycast = () => {};
  return mesh;
}

function skinnedWorldBounds(object) {
  object.updateMatrixWorld(true);
  const box = new T.Box3();
  const v = new T.Vector3();
  object.traverse((child) => {
    if (!child.isMesh || !child.geometry?.attributes?.position) return;
    const pos = child.geometry.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i);
      if (child.isSkinnedMesh) child.applyBoneTransform(i, v);
      v.applyMatrix4(child.matrixWorld);
      box.expandByPoint(v);
    }
  });
  return box;
}

const roomLabel = (id) => rooms.find((r) => r.id === id)?.name || '家里';
const shortestAngle = (from, to) => {
  let diff = ((to - from + Math.PI) % (Math.PI * 2)) - Math.PI;
  if (diff < -Math.PI) diff += Math.PI * 2;
  return from + diff;
};

export function createSiameseCat({ lightMaterial, lightBands, onReady = () => {} }) {
  const root = new T.Group();
  root.name = 'siamese-cat-root';
  const walker = new T.Group();
  const rig = new T.Group();
  const shadow = makeShadowDisk();
  walker.add(shadow, rig);
  root.add(walker);

  const startId = 'living_north';
  const [startX, startZ] = WORLD_NODES[startId];
  walker.position.set(startX, 0, startZ);
  walker.rotation.y = Math.atan2(
    WORLD_NODES.living_rug[0] - startX,
    WORLD_NODES.living_rug[1] - startZ,
  );

  let ready = false;
  let visible = true;
  let mixer = null;
  let walkAction = null;
  let headBone = null;
  const tailBones = [];
  const restQuats = new Map();
  const materials = [];

  let mode = 'idle';
  let currentNode = startId;
  let targetNode = startId;
  let path = [];
  let pathStep = 0;
  let segProgress = 0;
  let walkWeight = 0;
  let idleRemaining = 3.2;
  let petRemaining = 0;
  let clockPhase = 0;
  let lastNow = null;
  let rigBaseY = 0;
  let finishStyle = 'clay';
  let isNight = false;

  const currentPos = new T.Vector3(startX, 0, startZ);
  const segStart = new T.Vector3();
  const segEnd = new T.Vector3();

  function applyThemeTone() {
    const shade = isNight ? 0.92 : finishStyle === 'clay' ? 0.98 : 1.0;
    for (const mat of materials) mat.color.setScalar(shade);
    shadow.material.opacity = isNight ? 0.36 : finishStyle === 'clay' ? 0.62 : 0.72;
  }

  function pickNextDestination() {
    const curRoom = roomAt(currentPos.x, currentPos.z)?.id;
    const otherRooms = DESTINATIONS.filter(
      (id) => id !== currentNode && roomAt(...WORLD_NODES[id])?.id !== curRoom,
    );
    const pool = otherRooms.length ? otherRooms : DESTINATIONS.filter((id) => id !== currentNode);
    const choice = pool[Math.floor(Math.random() * pool.length)];
    targetNode = choice;
    path = findPath(currentNode, choice);
    pathStep = 0;
    segProgress = 0;
    mode = path.length > 1 ? 'walk' : 'idle';
    if (mode === 'idle') idleRemaining = 2.4;
  }

  const gltfLoader = new GLTFLoader();
  gltfLoader.load(
    '/assets/siamese-cat.glb',
    (gltf) => {
      const model = gltf.scene;
      model.traverse((obj) => {
        if (obj.isBone) {
          if (obj.name === 'head_018') headBone = obj;
          if (obj.name.startsWith('tail')) tailBones.push(obj);
          restQuats.set(obj, obj.quaternion.clone());
        }
        if (obj.isMesh) {
          if (obj.isSkinnedMesh) paintSiameseColors(obj);
          const mat = new T.MeshToonMaterial({
            color: 0xffffff,
            vertexColors: !!obj.geometry?.attributes?.color,
            gradientMap: lightBands,
          });
          lightMaterial(mat);
          materials.push(mat);
          obj.material = mat;
          obj.castShadow = false;
          obj.receiveShadow = true;
          obj.layers.enable(1);
          obj.layers.enable(2);
        }
      });

      rig.add(model);

      // Measure posed rest bounds & head->tail axis inside walker frame.
      walker.updateMatrixWorld(true);
      if (headBone && tailBones.length) {
        const hp = new T.Vector3();
        const tp = new T.Vector3();
        headBone.getWorldPosition(hp);
        tailBones[0].getWorldPosition(tp);
        walker.worldToLocal(hp);
        walker.worldToLocal(tp);
        const fx = hp.x - tp.x;
        const fz = hp.z - tp.z;
        if (Math.hypot(fx, fz) > 1e-4) {
          rig.rotation.y = -Math.atan2(fx, fz);
        }
      }

      const rawBox = skinnedWorldBounds(rig);
      const rawSize = rawBox.getSize(new T.Vector3());
      const scale = rawSize.y > 1e-4 ? 0.38 / rawSize.y : 0.1;
      rig.scale.setScalar(scale);
      walker.updateMatrixWorld(true);

      const scaledBox = skinnedWorldBounds(rig);
      const center = scaledBox.getCenter(new T.Vector3());
      const worldOffset = new T.Vector3(
        walker.position.x - center.x,
        -scaledBox.min.y + 0.006,
        walker.position.z - center.z,
      );
      // Offset rig locally inside walker (accounting for walker rotation).
      const invRot = walker.quaternion.clone().invert();
      worldOffset.applyQuaternion(invRot);
      rig.position.add(worldOffset);
      rigBaseY = rig.position.y;

      if (gltf.animations?.length) {
        mixer = new T.AnimationMixer(model);
        walkAction = mixer.clipAction(gltf.animations[0]);
        walkAction.play();
        walkAction.setEffectiveWeight(0);
        walkAction.timeScale = 1.08;
      }

      applyThemeTone();
      ready = true;
      onReady();
    },
    undefined,
    (err) => {
      console.warn('暹罗小猫模型加载失败', err);
    },
  );

  function update(now, animate) {
    if (!ready || !visible) {
      lastNow = now;
      return;
    }
    if (lastNow === null) lastNow = now;
    const rawDt = Math.max(0, (now - lastNow) / 1000);
    lastNow = now;
    const dt = animate ? Math.min(0.05, rawDt) : 0;

    if (dt > 0) {
      clockPhase += dt;
      if (petRemaining > 0) petRemaining = Math.max(0, petRemaining - dt);

      if (mode === 'idle') {
        idleRemaining -= dt;
        if (idleRemaining <= 0) pickNextDestination();
      } else if (mode === 'walk') {
        const aId = path[pathStep];
        const bId = path[pathStep + 1];
        if (!aId || !bId) {
          mode = 'idle';
          idleRemaining = 2.6 + Math.random() * 2.4;
        } else {
          const [ax, az] = WORLD_NODES[aId];
          const [bx, bz] = WORLD_NODES[bId];
          segStart.set(ax, 0, az);
          segEnd.set(bx, 0, bz);
          const dist = Math.max(0.01, segStart.distanceTo(segEnd));
          const cornerSlow = pathStep === path.length - 2 && segProgress > 0.7 ? 0.72 : 1;
          segProgress += (0.42 * cornerSlow * dt) / dist;

          if (segProgress >= 1) {
            currentNode = bId;
            currentPos.copy(segEnd);
            pathStep += 1;
            segProgress = 0;
            if (pathStep >= path.length - 1) {
              mode = 'idle';
              idleRemaining = 2.8 + Math.random() * 2.7;
            }
          } else {
            currentPos.lerpVectors(segStart, segEnd, segProgress);
          }

          walker.position.x = currentPos.x;
          walker.position.z = currentPos.z;
          const desiredYaw = Math.atan2(bx - ax, bz - az);
          const nextYaw = shortestAngle(walker.rotation.y, desiredYaw);
          walker.rotation.y += (nextYaw - walker.rotation.y) * Math.min(1, dt * 8.5);
        }
      }

      const targetWeight = mode === 'walk' ? 1 : 0;
      walkWeight += (targetWeight - walkWeight) * Math.min(1, dt * 7);
      if (walkAction && mixer) {
        walkAction.setEffectiveWeight(walkWeight);
        walkAction.paused = walkWeight < 0.01;
        if (!walkAction.paused) mixer.update(dt);
      }

      // Gentle idle tail sway, curious head tilt, subtle breathing, and pet hop.
      const idleFactor = 1 - walkWeight;
      const idleBlend = smoothstep(0.3, 1.0, idleFactor);
      const tmpQuat = new T.Quaternion();
      const tmpEuler = new T.Euler();
      if (headBone && restQuats.has(headBone) && idleBlend > 0.001) {
        tmpQuat.copy(restQuats.get(headBone)).multiply(
          new T.Quaternion().setFromEuler(
            tmpEuler.set(0.04 * Math.sin(clockPhase * 1.4), 0.18 * Math.sin(clockPhase * 0.9), 0),
          ),
        );
        headBone.quaternion.slerp(tmpQuat, idleBlend);
      }
      if (idleBlend > 0.001) {
        tailBones.forEach((bone, idx) => {
          const rest = restQuats.get(bone);
          if (!rest) return;
          tmpQuat.copy(rest).multiply(
            new T.Quaternion().setFromEuler(
              tmpEuler.set(
                0.05 * Math.sin(clockPhase * 2.1 + idx * 0.4),
                0.16 * Math.sin(clockPhase * 2.6 + idx * 0.55),
                0,
              ),
            ),
          );
          bone.quaternion.slerp(tmpQuat, idleBlend);
        });
      }

      const breathe = 1 + 0.014 * Math.sin(clockPhase * 2.3) * idleFactor;
      rig.scale.y = rig.scale.x * breathe;
      const hop = petRemaining > 0 ? Math.sin((petRemaining / 0.45) * Math.PI) * 0.12 : 0;
      rig.position.y = rigBaseY + hop;
    }
  }

  function status() {
    const room = roomAt(currentPos.x, currentPos.z);
    return {
      ready,
      visible,
      mode,
      room: room?.id || null,
      roomName: room?.name || '家里',
      world: [Number(currentPos.x.toFixed(3)), Number(walker.position.y.toFixed(3)), Number(currentPos.z.toFixed(3))],
      ref: [Number(toRefX(currentPos.x).toFixed(3)), Number(currentPos.z.toFixed(3))],
      node: currentNode,
      targetNode,
      yaw: Number(walker.rotation.y.toFixed(3)),
      walkWeight: Number(walkWeight.toFixed(3)),
      idleRemaining: Number(idleRemaining.toFixed(3)),
    };
  }

  const api = {
    root,
    pickTarget: rig,
    setVisible(v) {
      visible = v;
      root.visible = v;
    },
    setFinish(style, night) {
      finishStyle = style;
      isNight = night;
      applyThemeTone();
    },
    update,
    isAnimating() {
      return ready && visible;
    },
    pet() {
      petRemaining = 0.45;
      const room = roomAt(currentPos.x, currentPos.z);
      const name = roomLabel(room?.id);
      return mode === 'walk'
        ? `暹罗小猫正在「${name}」散步 · 喵~`
        : `暹罗小猫正在「${name}」小憩 · 喵~`;
    },
    status,
  };

  if (typeof window !== 'undefined') window.__catDebug = status;
  return api;
}
