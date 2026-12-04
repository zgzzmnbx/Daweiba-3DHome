import * as T from 'three';
import { GLTFLoader } from './vendor/three/GLTFLoader.js';

export const VEHICLE_POSITION = [11.30, -0.309, 4.85];
export const VEHICLE_ANCHOR = [11.30, 1.24, 4.85];
export const VEHICLE_FOCUS_TARGET = [11.30, 0.35, 4.85];

const CLAY_TONES = {
  p7_body_paint: 0xf0f1f3,
  p7_glass: 0xc8ced4,
  p7_wheel_white: 0xf6f7f9,
  p7_wheel_dark: 0x6c7078,
  p7_alloy: 0xb4b7bc,
  p7_rubber: 0x555860,
  p7_trim: 0xc2c5ca,
  p7_cabin: 0xd6d8dc,
  p7_caliper: 0x9ea2a8,
  p7_lamp_front: 0xf6f7f9,
  p7_lamp_rear: 0xd2d4d8,
};

const STUDIO_TONES = {
  p7_body_paint: 0x2b6b73,
  p7_glass: 0x273440,
  p7_wheel_white: 0xf0f3f6,
  p7_wheel_dark: 0x1b1e24,
  p7_alloy: 0xc2c8d0,
  p7_rubber: 0x23252a,
  p7_trim: 0x2c3038,
  p7_cabin: 0x363b44,
  p7_caliper: 0xe86a24,
  p7_lamp_front: 0xeef4ff,
  p7_lamp_rear: 0xaa1d24,
};

function makeBeamTexture(rgb) {
  const canvas = document.createElement('canvas');
  canvas.width = 128;
  canvas.height = 128;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createRadialGradient(64, 64, 4, 64, 64, 62);
  grad.addColorStop(0, `rgba(${rgb}, 0.42)`);
  grad.addColorStop(0.5, `rgba(${rgb}, 0.14)`);
  grad.addColorStop(1, `rgba(${rgb}, 0)`);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new T.CanvasTexture(canvas);
  tex.colorSpace = T.SRGBColorSpace;
  return tex;
}

export function createVehicle3D({ lightBands, onReady = () => {} } = {}) {
  const root = new T.Group();
  root.position.set(...VEHICLE_POSITION);

  const pickTarget = new T.Group();
  root.add(pickTarget);

  const selectionRingMat = new T.MeshBasicMaterial({
    color: 0x5ff5e6,
    transparent: true,
    opacity: 0.72,
    side: T.DoubleSide,
    depthWrite: false,
  });
  const selectionRing = new T.Mesh(new T.RingGeometry(1.18, 1.25, 48), selectionRingMat);
  selectionRing.rotation.x = -Math.PI / 2;
  selectionRing.position.set(0, 0.008, 0);
  selectionRing.visible = false;
  selectionRing.raycast = () => {};
  root.add(selectionRing);

  const frontBeam = new T.Mesh(
    new T.PlaneGeometry(2.3, 1.9),
    new T.MeshBasicMaterial({
      map: makeBeamTexture('238, 245, 255'),
      transparent: true,
      depthWrite: false,
    }),
  );
  frontBeam.rotation.x = -Math.PI / 2;
  frontBeam.position.set(0, 0.008, 2.75);
  frontBeam.visible = false;
  frontBeam.raycast = () => {};

  const rearBeam = new T.Mesh(
    new T.PlaneGeometry(2.1, 1.45),
    new T.MeshBasicMaterial({
      map: makeBeamTexture('255, 68, 72'),
      transparent: true,
      depthWrite: false,
    }),
  );
  rearBeam.rotation.x = -Math.PI / 2;
  rearBeam.position.set(0, 0.008, -2.72);
  rearBeam.visible = false;
  rearBeam.raycast = () => {};

  root.add(frontBeam, rearBeam);

  let finishStyle = 'clay';
  let isNight = false;
  let isCharging = false;
  let isSelected = false;
  let visible = true;

  const bucketMaterials = new Map();

  function getOrCreateMaterial(bucket) {
    if (bucketMaterials.has(bucket)) return bucketMaterials.get(bucket);
    let mat;
    if (bucket === 'p7_glass') {
      mat = new T.MeshStandardMaterial({
        color: CLAY_TONES.p7_glass,
        roughness: 0.14,
        metalness: 0.12,
        transparent: true,
        opacity: 0.55,
        depthWrite: false,
      });
    } else if (bucket === 'p7_lamp_front' || bucket === 'p7_lamp_rear') {
      mat = new T.MeshStandardMaterial({
        color: CLAY_TONES[bucket],
        roughness: 0.22,
        metalness: 0.05,
        emissive: 0x000000,
        emissiveIntensity: 0,
      });
    } else {
      mat = new T.MeshToonMaterial({
        color: CLAY_TONES[bucket] ?? 0xd5d7dc,
        gradientMap: lightBands || null,
      });
    }
    bucketMaterials.set(bucket, mat);
    return mat;
  }

  function applyAppearance() {
    const studio = finishStyle === 'studio';
    const palette = studio ? STUDIO_TONES : CLAY_TONES;
    const lampsLit = isNight || isCharging;

    for (const [bucket, mat] of bucketMaterials) {
      const hex = palette[bucket];
      if (hex !== undefined) mat.color.setHex(hex);
      if (bucket === 'p7_glass') {
        mat.opacity = studio ? 0.52 : 0.55;
      } else if (bucket === 'p7_lamp_front') {
        if (lampsLit) {
          mat.emissive.setHex(studio ? 0xf2f7ff : 0xdbe8ff);
          mat.emissiveIntensity = studio ? 0.95 : 0.65;
        } else {
          mat.emissive.setHex(studio ? 0x222933 : 0x000000);
          mat.emissiveIntensity = studio ? 0.12 : 0;
        }
      } else if (bucket === 'p7_lamp_rear') {
        if (lampsLit) {
          mat.emissive.setHex(studio ? 0xff2b36 : 0xd85b5b);
          mat.emissiveIntensity = studio ? 0.95 : 0.55;
        } else {
          mat.emissive.setHex(studio ? 0x280608 : 0x000000);
          mat.emissiveIntensity = studio ? 0.12 : 0;
        }
      }
    }

    frontBeam.visible = visible && lampsLit;
    rearBeam.visible = visible && lampsLit;
    selectionRingMat.color.setHex(studio ? 0x5ff5e6 : 0x7b75c9);
    selectionRing.visible = visible && isSelected;
  }

  const loader = new GLTFLoader();
  const ready = new Promise((resolve, reject) => {
    loader.load(
      '/assets/xpeng-p7-e29.glb',
      (gltf) => {
        const model = gltf.scene;
        model.traverse((obj) => {
          if (!obj.isMesh) return;
          const bucket =
            obj.name && obj.name.startsWith('p7_')
              ? obj.name
              : obj.material?.name && obj.material.name.startsWith('p7_')
                ? obj.material.name
                : 'p7_trim';
          const mat = getOrCreateMaterial(bucket);
          obj.material = mat;
          const opaque = bucket !== 'p7_glass';
          obj.castShadow = opaque;
          obj.receiveShadow = opaque;
          if (opaque) {
            obj.layers.enable(1);
            obj.layers.enable(2);
          }
        });
        pickTarget.add(model);
        applyAppearance();
        onReady();
        resolve();
      },
      undefined,
      (err) => {
        console.warn('小鹏 P7 三维模型加载失败', err);
        reject(err);
      },
    );
  });

  return {
    root,
    pickTarget,
    anchor: VEHICLE_ANCHOR,
    focusTarget: VEHICLE_FOCUS_TARGET,
    ready,
    setVisible(v) {
      visible = Boolean(v);
      root.visible = visible;
      applyAppearance();
    },
    setFinish(style, night) {
      finishStyle = style === 'studio' ? 'studio' : 'clay';
      isNight = Boolean(night);
      applyAppearance();
    },
    setTelemetry(vehicle) {
      isCharging = Boolean(vehicle && vehicle.configured && vehicle.charging === true);
      applyAppearance();
    },
    setSelected(selected) {
      isSelected = Boolean(selected);
      applyAppearance();
    },
  };
}
