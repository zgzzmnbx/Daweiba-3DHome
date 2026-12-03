import * as T from 'three';
import { RoundedBoxGeometry } from './vendor/three/RoundedBoxGeometry.js';
import { calibration } from './plan.js';

const plateY = -0.309;
const width = calibration.size[0] + 1.22, depth = calibration.size[1] + 1.26;
const cx = calibration.size[0] / 2, cz = calibration.size[1] / 2;
const bayMinX = 9.96, bayMaxX = 12.62;
const bayW = bayMaxX - bayMinX, bayD = 6.20;
const bayCx = (bayMinX + bayMaxX) / 2, bayCz = 4.85;
const carCx = 11.30, carCz = 4.85;

function scalePlate() {
  const canvas = document.createElement('canvas');
  canvas.width = 600;
  canvas.height = 76;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#d4bd90';
  ctx.font = '24px Consolas, monospace';
  for (let tick = 0; tick <= 20; tick++) {
    const x = 25 + tick * 25;
    const major = tick % 10 === 0;
    ctx.fillRect(x, 39, 2, major ? 26 : tick % 5 === 0 ? 17 : 9);
    if (major) ctx.fillText(tick === 20 ? '2 m' : String(tick / 10), x - 4, 31);
  }
  ctx.fillRect(25, 39, 502, 2);
  const map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  map.anisotropy = 4;
  // Five hundred texels span two real metres on the plinth.
  const scale = new T.Mesh(new T.PlaneGeometry(2.4, 0.304),
    new T.MeshBasicMaterial({ map, transparent: true, depthWrite: false }));
  scale.rotation.x = -Math.PI / 2;
  scale.position.set(2.0, plateY + 0.007, cz + depth / 2 - 0.26);
  return scale;
}

function parkingLines() {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 600;
  const ctx = canvas.getContext('2d');
  ctx.strokeStyle = 'rgba(212, 189, 144, 0.42)';
  ctx.lineWidth = 3;
  ctx.setLineDash([12, 10]);
  ctx.strokeRect(18, 28, 220, 544);
  ctx.setLineDash([]);
  ctx.fillStyle = 'rgba(212, 189, 144, 0.50)';
  ctx.font = '600 18px Consolas, monospace';
  ctx.textAlign = 'center';
  ctx.fillText('E29 · P7', 128, 558);
  const map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  map.anisotropy = 4;
  const plate = new T.Mesh(
    new T.PlaneGeometry(bayW - 0.22, bayD - 0.28),
    new T.MeshBasicMaterial({ map, transparent: true, depthWrite: false }),
  );
  plate.rotation.x = -Math.PI / 2;
  plate.position.set(carCx, plateY + 0.004, carCz);
  plate.raycast = () => {};
  return plate;
}

export function createExhibit(renderer) {
  const root = new T.Group();
  const bayGroup = new T.Group();
  root.add(bayGroup);

  function addTier(parent, w, h, d, x, y, z, color, metalness, emissive) {
    const material = new T.MeshStandardMaterial({ color, metalness, roughness: 0.48, emissive });
    const mesh = new T.Mesh(new RoundedBoxGeometry(w, h, d, 2, Math.min(0.05, h * 0.32)), material);
    mesh.position.set(x, y, z);
    mesh.receiveShadow = mesh.castShadow = true;
    parent.add(mesh);
  }
  function tier(w, h, d, y, color, metalness, emissive) {
    addTier(root, w, h, d, cx, y, cz, color, metalness, emissive);
  }
  function bayTier(w, h, d, y, color, metalness, emissive) {
    addTier(bayGroup, w, h, d, bayCx, y, bayCz, color, metalness, emissive);
  }

  tier(width - 0.16, 0.14, depth - 0.16, -0.637, 0x2b2831, 0.29, 0x11101a);
  tier(width + 0.025, 0.043, depth + 0.025, -0.549, 0xab8c65, 0.42, 0x40301e);
  tier(width, 0.20, depth, -0.43, 0x3b3d47, 0.32, 0x151622);
  tier(width - 0.04, 0.023, depth - 0.04, plateY - 0.0115, 0x575965, 0.22, 0x1c1e29);
  root.add(scalePlate());

  bayTier(bayW - 0.16, 0.14, bayD - 0.16, -0.637, 0x2b2831, 0.29, 0x11101a);
  bayTier(bayW + 0.02, 0.043, bayD + 0.02, -0.549, 0xab8c65, 0.42, 0x40301e);
  bayTier(bayW, 0.20, bayD, -0.43, 0x3b3d47, 0.32, 0x151622);
  bayTier(bayW - 0.04, 0.023, bayD - 0.04, plateY - 0.0115, 0x575965, 0.22, 0x1c1e29);
  bayGroup.add(parkingLines());

  const chargeRingMat = new T.MeshBasicMaterial({
    color: 0x6b7180,
    transparent: true,
    opacity: 0.16,
    side: T.DoubleSide,
    depthWrite: false,
  });
  const chargeRing = new T.Mesh(new T.RingGeometry(0.92, 0.99, 48), chargeRingMat);
  chargeRing.rotation.x = -Math.PI / 2;
  chargeRing.position.set(carCx, plateY + 0.005, carCz);
  chargeRing.raycast = () => {};
  bayGroup.add(chargeRing);

  // Reflections are drawn only on the exposed upper plate. Refresh them when
  // the camera, house or light changes. Ambient rain never schedules WebGL frames.
  const target = new T.WebGLRenderTarget(1, 1, { minFilter: T.LinearFilter, magFilter: T.LinearFilter });
  const mirrorCamera = new T.OrthographicCamera();
  const projection = new T.Matrix4();
  const bias = new T.Matrix4().set(
    0.5,0,0,0.5, 0,0.5,0,0.5, 0,0,0.5,0.5, 0,0,0,1,
  );
  const wetMaterial = new T.ShaderMaterial({
    uniforms: { reflected: { value: target.texture }, mirrorProjection: { value: projection }, daylight: { value: 1 } },
    vertexShader: `
      uniform mat4 mirrorProjection;
      varying vec4 reflectedUV;
      varying vec3 point;
      void main() {
        vec4 world = modelMatrix * vec4(position,1.0);
        point = world.xyz;
        reflectedUV = mirrorProjection * world;
        gl_Position = projectionMatrix * viewMatrix * world;
      }`,
    fragmentShader: `
      uniform sampler2D reflected;
      uniform float daylight;
      varying vec4 reflectedUV;
      varying vec3 point;
      void main() {
        vec2 uv = reflectedUV.xy / reflectedUV.w;
        float ripple = sin(point.x * 12.0 + point.z * 29.0 + 1.3 * sin(point.x * 5.0));
        uv.y += 0.0011 * ripple;
        vec3 mirror = texture2D(reflected, uv).rgb * 0.50;
        mirror += texture2D(reflected, uv + vec2(0.001,0.002)).rgb * 0.25;
        mirror += texture2D(reflected, uv - vec2(0.001,0.002)).rgb * 0.25;
        vec3 eye = normalize(cameraPosition - point);
        float grazing = 1.0 - max(eye.y, 0.0);
        vec3 slate = mix(vec3(0.015,0.021,0.035), vec3(0.064,0.081,0.105), daylight);
        gl_FragColor = vec4(slate + mirror * (0.28 + 0.42 * grazing), 1.0);
        #include <colorspace_fragment>
      }`,
  });
  const wet = new T.Mesh(new T.PlaneGeometry(width - 0.10, depth - 0.10), wetMaterial);
  wet.rotation.x = -Math.PI / 2;
  wet.position.set(cx, plateY + 0.002, cz);
  wet.visible = false;
  root.add(wet);

  const wetBay = new T.Mesh(new T.PlaneGeometry(bayW - 0.12, bayD - 0.10), wetMaterial);
  wetBay.rotation.x = -Math.PI / 2;
  wetBay.position.set(bayCx, plateY + 0.002, bayCz);
  wetBay.visible = false;
  bayGroup.add(wetBay);

  // Only the exposed plinth collects snow; the cutaway's interior floors sit above it.
  const crust = new T.PlaneGeometry(width - 0.10, depth - 0.10, 46, 40);
  crust.rotateX(-Math.PI / 2);
  const pos = crust.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), z = pos.getZ(i);
    const ruler = Math.abs(x + cx - 2) < 1.3 && z > depth / 2 - 0.5;
    const drift = (1 + Math.sin(.9 * x + .7 * z)) * (1 + Math.cos(1.7 * z - .4 * x));
    pos.setY(i, ruler ? 0 : .008 + drift * .014);
  }
  crust.computeVertexNormals();
  const snowMat = new T.MeshStandardMaterial({ color: 0xe1ebf1, roughness: .94, emissive: 0x283444 });
  const snow = new T.Mesh(crust, snowMat);
  snow.position.set(cx, plateY + .003, cz);
  snow.receiveShadow = true;
  snow.visible = false;
  root.add(snow);

  const bayCrust = new T.PlaneGeometry(bayW - 0.12, bayD - 0.10, 14, 24);
  bayCrust.rotateX(-Math.PI / 2);
  const bayPos = bayCrust.attributes.position;
  for (let i = 0; i < bayPos.count; i++) {
    const x = bayPos.getX(i), z = bayPos.getZ(i);
    const drift = (1 + Math.sin(.8 * x + .9 * z)) * (1 + Math.cos(1.4 * z - .5 * x));
    bayPos.setY(i, .007 + drift * .011);
  }
  bayCrust.computeVertexNormals();
  const snowBay = new T.Mesh(bayCrust, snowMat);
  snowBay.position.set(bayCx, plateY + .003, bayCz);
  snowBay.receiveShadow = true;
  snowBay.visible = false;
  bayGroup.add(snowBay);

  let weather = 'clear';
  const direction = new T.Vector3(), up = new T.Vector3(0, 1, 0);
  return {
    root,
    setBayVisible(v) {
      bayGroup.visible = Boolean(v);
    },
    setVehicleCharging(on) {
      chargeRingMat.color.setHex(on ? 0x49edda : 0x6b7180);
      chargeRingMat.opacity = on ? 0.58 : 0.16;
    },
    setNight(on) {
      wetMaterial.uniforms.daylight.value = on ? 0 : 1;
      snowMat.color.setHex(on ? 0xd9e4ef : 0xe1ebf1);
      snowMat.emissive.setHex(on ? 0x667381 : 0x283444);
    },
    setWeather(value) {
      if (weather === value) return false;
      weather = value;
      const isWet = value === 'rain' || value === 'mixed';
      wet.visible = isWet;
      wetBay.visible = isWet;
      snow.visible = value === 'snow';
      snowBay.visible = value === 'snow';
      return true;
    },
    reflect(scene, camera, widthPx, heightPx) {
      if (!wet.visible) return;
      const scale = Math.min(0.48, 660 / Math.max(widthPx, heightPx));
      target.setSize(Math.max(1, Math.round(widthPx * scale)), Math.max(1, Math.round(heightPx * scale)));
      mirrorCamera.copy(camera, false);
      mirrorCamera.position.y = 2 * wet.position.y - camera.position.y;
      camera.getWorldDirection(direction).reflect(up).add(mirrorCamera.position);
      mirrorCamera.up.copy(camera.up).reflect(up);
      mirrorCamera.lookAt(direction);
      mirrorCamera.updateMatrixWorld();
      projection.copy(bias).multiply(mirrorCamera.projectionMatrix).multiply(mirrorCamera.matrixWorldInverse);
      // Layer 2 contains just the opaque apartment/vehicle and lights, so the
      // support, controls, ground shadows and reflection surface cannot reflect themselves.
      mirrorCamera.layers.set(2);
      const previous = renderer.getRenderTarget();
      const dirtyShadows = renderer.shadowMap.needsUpdate;
      renderer.setRenderTarget(target);
      renderer.render(scene, mirrorCamera);
      renderer.setRenderTarget(previous);
      renderer.shadowMap.needsUpdate = dirtyShadows;
    },
  };
}
