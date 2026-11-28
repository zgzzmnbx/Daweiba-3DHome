import { rooms, roomAt, footprint, anchors } from './plan.js';
import { icon } from './icons.js';

export async function createViewer(mount, labelLayer, frame, onRoom, onDevice, onLoss) {
  const [T, { OrbitControls }, { buildApartment, horizontalSurface, layerRise }, { createInkPass }, { createExhibit }, { createAssemblyGuides }] = await Promise.all([
    import('three'),
    import('./vendor/three/OrbitControls.js'),
    import('./model.js'),
    import('./ink.js'),
    import('./exhibit.js'),
    import('./assembly.js'),
  ]);
  const renderer = new T.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' });
  renderer.setClearColor(0xf5f6f8, 0);
  renderer.shadowMap.enabled = true;
  // Filter shadow depth moments before shading so close-up fabric stays smooth.
  renderer.shadowMap.type = T.VSMShadowMap;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  renderer.outputColorSpace = T.SRGBColorSpace;
  const canvas = renderer.domElement;
  canvas.setAttribute('aria-label', '聚龙湾 A1 三维户型，左键旋转，右键平移，滚轮缩放');
  mount.append(canvas);
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera(-8, 8, 6, -6, 0.1, 110);
  const control = new OrbitControls(camera, mount);
  // A primary click on a projected button belongs to the button. Right-drag can begin on it or the model.
  labelLayer.addEventListener('pointerdown', e => { if (e.button !== 2) e.stopPropagation(); });
  control.enablePan = true;
  control.screenSpacePanning = true;
  control.enableDamping = false;
  control.minZoom = 0.62;
  control.maxZoom = 3.25;
  control.minPolarAngle = 0.006;
  control.maxPolarAngle = Math.PI * 0.435;
  control.rotateSpeed = 0.65;
  control.zoomSpeed = 0.8;
  control.touches.TWO = T.TOUCH.DOLLY_PAN;
  const sky = new T.HemisphereLight(0xe9f2ff, 0xb5c5d1, 1.55);
  const sun = new T.DirectionalLight(0xfff2dd, 1.83);
  sun.position.set(-3.4, 13.8, 10.2);
  sun.target.position.set(4.7, 0, 4.4);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -8.5, right: 8.5, top: 8.5, bottom: -8.5, near: 0.2, far: 34 });
  const shadowSize = window.matchMedia('(max-width: 600px)').matches ? 1024 : 2048;
  sun.shadow.mapSize.set(shadowSize, shadowSize);
  sun.shadow.radius = 3;
  sun.shadow.blurSamples = 6;
  sun.shadow.bias = -0.0002;
  sun.shadow.normalBias = 0.012;
  const fill = new T.DirectionalLight(0xbdcfdc, 0.31);
  fill.position.set(9, 6, -7);
  scene.add(sky, sun, sun.target, fill);
  const textures = new T.LoadingManager();
  const loaded = new Promise((resolve, reject) => {
    textures.onLoad = resolve;
    textures.onError = (url) => reject(new Error('沙盘贴图未能加载 ' + url));
  });
  const apartment = buildApartment(textures);
  await loaded;
  scene.add(apartment.root);
  const ink = createInkPass(renderer, scene, camera, apartment.root);
  const exhibit = createExhibit(renderer);
  scene.add(exhibit.root);
  const guides = createAssemblyGuides(scene, labelLayer);
  let edit = null, editFrame = null, prior = null;
  apartment.root.traverse(object => {
    if (object.isMesh && !object.material.transparent) object.layers.enable(2);
  });
  for (const light of [sky, sun, fill]) light.layers.enable(2);
  const ground = new T.Mesh(
    new T.PlaneGeometry(160, 160),
    new T.ShadowMaterial({ color: 0x111319, opacity: 0.35, depthWrite: false }),
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = -0.710;
  ground.receiveShadow = true;
  scene.add(ground);
  const material = new T.MeshBasicMaterial({
    color: 0x9f98dc,
    transparent: true,
    opacity: 0.045,
    depthWrite: false,
  });
  let selectedSurface,
    outline,
    activeId = 'living',
    showAll = false,
    fullWalls = false,
    portraitAngle = false,
    mode = 'iso',
    shown = true,
    request = 0,
    width = 0,
    height = 0;
  const labels = new Map();
  let showDevices = false;
  const devicePins = new Map();
  for (const room of rooms) {
    const label = document.createElement('button');
    label.className = 'map-label';
    label.type = 'button';
    label.textContent = room.name;
    label.setAttribute('aria-label', '选择' + room.name);
    label.addEventListener('click', () => onRoom(room.id));
    labelLayer.append(label);
    labels.set(room.id, label);
  }
  const projected = new T.Vector3(),
    center = new T.Vector3(4.67, -0.30, 4.35);
  const fullCenterY = 0.78;
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let safeArea, spread = 0, desiredSpread = 1, foldFrame = 0, movingPose = false, assembledPose = null;
  let travelFrame = 0;
  function stopTravel() {
    cancelAnimationFrame(travelFrame);
    travelFrame = 0;
  }
  function focusRoom() {
    if (!shown) return;
    stopTravel();
    movingPose = false;
    const room = rooms.find(r => r.id === activeId);
    const safe = frame.getBoundingClientRect();
    const lift = layerRise.furniture * spread;
    const extent = new T.Box3();
    for (const [x, z] of room.polygon) {
      for (const y of [lift, lift + (fullWalls ? 2.7 : 1.1)]) {
        extent.expandByPoint(new T.Vector3(x, y, z).applyMatrix4(camera.matrixWorldInverse));
      }
    }
    const span = extent.getSize(new T.Vector3()), unit = (camera.right - camera.left) / width;
    const zoom = T.MathUtils.clamp(0.80 * unit * Math.min(safe.width / span.x, safe.height / span.y), 1.35, 2.85);
    const from = control.target.clone(), offset = camera.position.clone().sub(from);
    const destination = new T.Vector3(room.label[0], lift + (fullWalls ? 1.0 : 0.43), room.label[1]);
    const initialZoom = camera.zoom, start = performance.now();
    const duration = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 460;
    function move(now) {
      const progress = duration ? Math.min(1, (now - start) / duration) : 1;
      const smooth = progress * progress * (3 - 2 * progress);
      control.target.lerpVectors(from, destination, smooth);
      camera.position.copy(control.target).add(offset);
      camera.zoom = T.MathUtils.lerp(initialZoom, zoom, smooth);
      camera.updateProjectionMatrix();
      control.update();
      redraw();
      travelFrame = progress < 1 ? requestAnimationFrame(move) : 0;
    }
    move(start);
  }
  function paint() {
    request = 0;
    if (!shown || document.hidden || width < 2 || height < 2) return;
    exhibit.reflect(scene, camera, width, height);
    renderer.render(scene, camera);
    ink.draw();
    if (edit) { edit.project(width,height,safeArea); return; }
    guides.project(spread, camera, width, height, safeArea);
    for (const room of rooms) {
      const label = labels.get(room.id),
        selected = room.id === activeId;
      projected.set(room.label[0], mode === 'top' ? 0.15 : 0.86 + layerRise.furniture * spread, room.label[1]).project(camera);
      const x = ((projected.x + 1) * width) / 2,
        y = ((1 - projected.y) * height) / 2;
      label.hidden = (!showAll && !selected) || x < 20 || x > width - 20 || y < 9 || y > height - 8;
      label.classList.toggle('selected', selected);
      label.style.left = x + 'px';
      label.style.top = y + 'px';
    }
    for (const { el, device } of devicePins.values()) {
      el.hidden = !showDevices || device.room !== activeId || !device.bound;
      if (el.hidden) continue;
      projected.fromArray(anchors[device.id]);
      projected.y += (device.kind === 'cover' || device.kind === 'climate' ? layerRise.shell : layerRise.furniture) * spread;
      projected.project(camera);
      const x = ((projected.x + 1) * width) / 2,
        y = ((1 - projected.y) * height) / 2;
      el.hidden = x < 12 || x > width - 12 || y < 12 || y > height - 12;
      el.style.left = x + 'px';
      el.style.top = y + 'px';
    }
  }
  function redraw() {
    if (!request && shown && !document.hidden) request = requestAnimationFrame(paint);
  }
  function resize() {
    const r = mount.getBoundingClientRect();
    const safe = (editFrame || frame).getBoundingClientRect();
    if (!r.width || !r.height || safe.width < 1 || safe.height < 1) return;
    if (r.width !== width || r.height !== height) {
      width = r.width;
      height = r.height;
      // Limit both full-screen render targets while keeping the linework continuous.
      const density = Math.min(2, Math.max(1.5, window.devicePixelRatio || 1), Math.sqrt(2400000 / (width * height)));
      renderer.setDrawingBufferSize(width, height, density);
      ink.resize(width, height);
    }
    safeArea = new DOMRect(safe.left - r.left, safe.top - r.top, safe.width, safe.height);
    frameCamera();
    redraw();
  }
  function frameCamera() {
    if (!safeArea) return;
    const safe = safeArea;
    const vertical = (mode === 'top' ? 10.72 : fullWalls ? 11.4 : portraitAngle ? 11.9 : 10.45) + 5.35 * spread;
    const horizontal = mode === 'top' ? 11.18 : portraitAngle ? 13.2 : 15.35;
    const unit = Math.max(vertical / safe.height, horizontal / safe.width);
    const halfW = width * unit / 2, halfH = height * unit / 2;
    Object.assign(camera, { left: -halfW, right: halfW, top: halfH, bottom: -halfH });
    // Render the whole background, but compose the apartment in the visible space between cards.
    // A view offset (in canvas coordinates) keeps the framing stable as OrbitControls changes zoom.
    const offsetX = (width - safe.width) / 2 - safe.x;
    const offsetY = (height - safe.height) / 2 - safe.y;
    camera.setViewOffset(width, height, offsetX, offsetY, width, height);
  }
  function setSpread(value) {
    if (value === spread) return;
    spread = value;
    apartment.setSpread(value);
    guides.spread(value);
    sun.shadow.intensity = 1 - 0.82 * T.MathUtils.smoothstep(value, 0, 0.5);
    ground.material.opacity = 0.35 - 0.22 * value;
    renderer.shadowMap.needsUpdate = true;
    frameCamera();
    redraw();
  }
  function cameraPose() {
    return { target: control.target.clone(), orbit: new T.Spherical().setFromVector3(camera.position.clone().sub(control.target)), zoom: camera.zoom };
  }
  function explodedPose(angle, amount) {
    const target = center.clone();
    target.y = (fullWalls ? fullCenterY : 0.23) + layerRise.shell * amount / 2;
    return { target, orbit: new T.Spherical(27, T.MathUtils.degToRad(70), angle), zoom: 1 };
  }
  const orbit = new T.Spherical();
  function placeCamera(from, to, t) {
    const a = from.orbit, b = to.orbit;
    const turn = Math.atan2(Math.sin(b.theta - a.theta), Math.cos(b.theta - a.theta));
    orbit.set(T.MathUtils.lerp(a.radius, b.radius, t), T.MathUtils.lerp(a.phi, b.phi, t), a.theta + turn * t);
    control.target.lerpVectors(from.target, to.target, t);
    camera.position.setFromSpherical(orbit).add(control.target);
    camera.zoom = T.MathUtils.lerp(from.zoom, to.zoom, t);
    camera.updateProjectionMatrix();
    control.update();
  }
  function stopFold() {
    cancelAnimationFrame(foldFrame);
    foldFrame = 0;
    movingPose = false;
  }
  function fold(end, destination) {
    stopFold();
    const initial = spread, from = cameraPose(), start = performance.now();
    movingPose = true;
    function step(now) {
      const t = reduceMotion.matches ? 1 : Math.min(1, (now - start) / 600);
      const ease = t * t * (3 - 2 * t);
      setSpread(T.MathUtils.lerp(initial, end, ease));
      if (movingPose) placeCamera(from, destination, ease);
      redraw();
      foldFrame = t < 1 ? requestAnimationFrame(step) : 0;
      if (t === 1) movingPose = false;
    }
    step(start);
  }
  function reset() {
    stopTravel();
    stopFold();
    setSpread(mode === 'exploded' ? desiredSpread : 0);
    control.target.copy(center);
    if (fullWalls && mode === 'iso') control.target.y = fullCenterY;
    portraitAngle = mount.clientWidth < mount.clientHeight;
    if (mode === 'exploded') {
      const home = explodedPose(Math.atan2(10.8, 17.5), desiredSpread);
      placeCamera(home, home, 1);
      resize();
      return;
    }
    const eye = mode === 'top' ? new T.Vector3(0, 26, 0.002)
      : portraitAngle ? new T.Vector3(2.4, 22, 10.4) : new T.Vector3(10.8, 14.9, 17.5);
    camera.up.set(0, 1, 0);
    camera.position.copy(control.target).add(eye);
    if (mode === 'top') camera.up.set(0, 0, -1);
    camera.lookAt(control.target);
    camera.zoom = 1;
    control.enableRotate = mode !== 'top';
    // OrbitControls uses a Y-up polar frame. Keep the north edge of the drawing
    // at the top by using a tiny +Z offset for the overhead view.
    camera.up.set(0, 1, 0);
    control.update();
    camera.updateProjectionMatrix();
    resize();
  }
  function select(id) {
    if (activeId !== id) stopTravel();
    activeId = id;
    if (selectedSurface) {
      scene.remove(selectedSurface, outline);
      selectedSurface.geometry.dispose();
      outline.geometry.dispose();
      outline.material.dispose();
    }
    const points = rooms.find((r) => r.id === id)?.polygon || footprint;
    selectedSurface = horizontalSurface(points, 0.031, material);
    selectedSurface.receiveShadow = false;
    selectedSurface.renderOrder = 1;
    const xyz = points.map(([x, z]) => new T.Vector3(x, 0.044, z));
    outline = new T.LineLoop(
      new T.BufferGeometry().setFromPoints(xyz),
      new T.LineBasicMaterial({ color: 0x958bbd, transparent: true, opacity: 0.46 }),
    );
    scene.add(selectedSurface, outline);
    redraw();
  }
  control.addEventListener('change', redraw);
  control.addEventListener('start', () => { stopTravel(); movingPose = false; });
  const ray = new T.Raycaster(),
    hitPlane = new T.Plane(new T.Vector3(0, 1, 0), 0);
  let down = null,
    touchedMultiple = false;
  mount.addEventListener('pointerdown', (e) => {
    if (down) {
      touchedMultiple = true;
      return;
    }
    down = { x: e.clientX, y: e.clientY, id: e.pointerId, button: e.button };
    touchedMultiple = false;
  });
  mount.addEventListener('pointercancel', () => {
    down = null;
  });
  mount.addEventListener('pointermove', (e) => {
    if (down && down.id === e.pointerId && Math.hypot(e.clientX - down.x, e.clientY - down.y) >= 5)
      down.moved = true;
  });
  mount.addEventListener('pointerup', (e) => {
    if (!down || down.id !== e.pointerId) return;
    const click =
      !down.moved &&
      !touchedMultiple &&
      Math.hypot(e.clientX - down.x, e.clientY - down.y) < 5 &&
      down.button === 0 && e.button === 0;
    down = null;
    if (!click || edit) return;
    const r = canvas.getBoundingClientRect();
    ray.setFromCamera(
      new T.Vector2((2 * (e.clientX - r.left)) / r.width - 1, 1 - (2 * (e.clientY - r.top)) / r.height),
      camera,
    );
    const candidates = apartment.root.children.filter((x) => x.visible);
    const hit = ray.intersectObjects(candidates, true).find((h) => {
      for (let obj = h.object; obj; obj = obj.parent) if (!obj.visible) return false;
      return true;
    });
    const point = hit?.point || (mode !== 'exploded' && ray.ray.intersectPlane(hitPlane, new T.Vector3()));
    const room = point && roomAt(point.x, point.z);
    if (room) onRoom(room.id);
  });
  canvas.addEventListener('webglcontextlost', (e) => {
    e.preventDefault();
    stopTravel();
    stopFold();
    shown = false;
    onLoss();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stopTravel();
    else redraw();
  });
  const layout = new ResizeObserver(resize);
  layout.observe(mount);
  layout.observe(frame);
  reset();
  select(activeId);
  return {
    beginLayout(safe, createScene) {
      if (edit) return;
      prior = {mode,shown,pose:cameraPose(),spread,fullWalls,portraitAngle,assembledPose};
      stopTravel(); stopFold();
      mode = 'iso'; shown = true; fullWalls = false; editFrame = safe;
      apartment.setFull(false); apartment.setEditing(true); setSpread(0);
      selectedSurface.visible = outline.visible = false;
      edit = createScene(apartment,mount,camera,redraw);
      layout.observe(safe); reset(); renderer.shadowMap.needsUpdate = true; redraw();
    },
    updateLayout(items,selected,marks,warning) {
      if (!edit) return;
      edit.sync(items,selected,marks,warning);
      renderer.shadowMap.needsUpdate = true;
    },
    resizeLayout: resize,
    endLayout() {
      if (!edit) return;
      const current = edit; edit = null; current.dispose(); layout.unobserve(editFrame); editFrame = null;
      ({mode,shown,fullWalls,portraitAngle,assembledPose} = prior);
      apartment.setEditing(false); apartment.setFull(fullWalls); setSpread(prior.spread);
      selectedSurface.visible = outline.visible = true; control.enableRotate = mode !== 'top';
      placeCamera(prior.pose,prior.pose,1); prior = null;
      renderer.shadowMap.needsUpdate = true; resize(); redraw();
    },
    select,
    reset,
    focusRoom,
    setWeather(weather) {
      if (exhibit.setWeather(weather)) redraw();
    },
    azimuth: () => control.getAzimuthalAngle(),
    rotateTo(angle) {
      stopTravel();
      movingPose = false;
      const target = control.target;
      const radius = Math.hypot(camera.position.x - target.x, camera.position.z - target.z);
      camera.position.x = target.x + radius * Math.sin(angle);
      camera.position.z = target.z + radius * Math.cos(angle);
      control.update();
      // Paint in this animation frame so input stops the camera at the last visible bearing.
      cancelAnimationFrame(request);
      paint();
    },
    setFinish(style, night = false) {
      apartment.setFinish(style);
      apartment.setNight(night);
      ink.setFinish(style, night);
      exhibit.setNight(night);
      const clay = style === 'clay';
      sky.color.setHex(night ? 0x96aacd : clay ? 0xf3f5fa : 0xf3f3f8);
      sky.groundColor.setHex(night ? 0x514862 : clay ? 0xb9bcc2 : 0xc0b8af);
      sky.intensity = night ? 0.55 : clay ? 1.48 : 1.33;
      sun.color.setHex(night ? 0x94aee0 : clay ? 0xfffcf7 : 0xffedda);
      sun.intensity = night ? 0.57 : clay ? 1.74 : 1.92;
      fill.color.setHex(night ? 0xa29cce : clay ? 0xdae1ed : 0xc7d9ed);
      fill.intensity = night ? 0.26 : 0.31;
      material.opacity = night ? 0.025 : 0.045;
      redraw();
    },
    setLabels(v) {
      showAll = v;
      redraw();
    },
    setPins(v) {
      showDevices = v;
      redraw();
    },
    setMode(v) {
      stopTravel();
      if (v === mode && shown) return;
      const previous = mode;
      shown = v === 'iso' || v === 'top' || v === 'exploded';
      mode = v;
      if (v === 'exploded') {
        if (previous !== 'iso') {
          mode = 'iso';
          reset();
          mode = v;
        }
        if (!foldFrame || !assembledPose) assembledPose = cameraPose();
        control.enableRotate = true;
        fold(desiredSpread, explodedPose(assembledPose.orbit.theta, desiredSpread));
      } else if (v === 'iso' && previous === 'exploded' && assembledPose) {
        fold(0, assembledPose);
      } else if (shown) {
        assembledPose = null;
        reset();
      } else {
        stopFold();
        assembledPose = null;
        setSpread(0);
        labels.forEach(el => { el.hidden = true; });
      }
    },
    setSeparation(value) {
      desiredSpread = T.MathUtils.clamp(value, 0, 1);
      if (mode !== 'exploded') return;
      stopTravel();
      stopFold();
      const shift = (desiredSpread - spread) * layerRise.shell / 2;
      control.target.y += shift;
      camera.position.y += shift;
      control.update();
      setSpread(desiredSpread);
    },
    setFull(v) {
      if (v === fullWalls) return;
      stopTravel();
      fullWalls = v;
      apartment.setFull(v);
      renderer.shadowMap.needsUpdate = true;
      if (mode === 'iso' || mode === 'exploded') {
        movingPose = false;
        const delta = (v ? 1 : -1) * (fullCenterY - center.y);
        camera.position.y += delta;
        control.target.y += delta;
        control.update();
      }
      resize();
    },
    zoom(factor) {
      stopTravel();
      movingPose = false;
      camera.zoom = T.MathUtils.clamp(camera.zoom * factor, control.minZoom, control.maxZoom);
      camera.updateProjectionMatrix();
      redraw();
    },
    update(devices) {
      apartment.update(devices);
      renderer.shadowMap.needsUpdate = true;
      for (const device of devices) {
        if (!anchors[device.id]) continue;
        let pin = devicePins.get(device.id);
        if (!pin) {
          const el = document.createElement('button');
          el.className = 'device-pin';
          el.type = 'button';
          el.hidden = true;
          el.innerHTML = icon(device.kind);
          el.setAttribute('aria-label', '定位' + device.name);
          el.addEventListener('click', () => onDevice(device.id));
          labelLayer.append(el);
          pin = { el, device };
          devicePins.set(device.id, pin);
        }
        pin.device = device;
        pin.el.classList.toggle('on', device.online && !!device.on);
        pin.el.title =
          device.name +
          ' · ' +
          (!device.online
            ? '离线'
            : device.kind === 'sensor'
              ? (device.value ?? '—') + device.unit
              : device.on
                ? '已开启'
                : '已关闭');
      }
      redraw();
    },
  };
}
