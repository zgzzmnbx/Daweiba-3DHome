import * as T from 'three';
import { footprint } from './plan.js';
import { layerRise } from './model.js';

// The dashed plumb lines pass through the same four corners of the mirrored plan at every height.
export function createAssemblyGuides(scene, overlay) {
  const corners = [footprint[0], footprint[3], footprint[4], footprint[7]];
  const ends = corners.flatMap(([x, z]) => [x, 0.04, z, x, layerRise.shell, z]);
  const geometry = new T.BufferGeometry();
  geometry.setAttribute('position', new T.Float32BufferAttribute(ends, 3));
  const guides = new T.LineSegments(geometry, new T.LineDashedMaterial({
    color: 0xb5a181, dashSize: 0.13, gapSize: 0.12, transparent: true, opacity: 0.52, depthWrite: false,
  }));
  guides.computeLineDistances();
  guides.visible = false;
  scene.add(guides);
  const notes = [['shell', '墙体门窗', 0.45], ['furniture', '家具陈设', 0.35], ['floor', '地坪底座', -0.08]]
    .map(([layer, name, offset]) => {
      const el = document.createElement('span');
      el.className = 'layer-note';
      el.textContent = name;
      el.hidden = true;
      overlay.append(el);
      return { el, rise: layerRise[layer], offset };
    });
  const point = new T.Vector3();
  return {
    spread(value) {
      guides.visible = value > 0.035;
      guides.scale.y = value;
    },
    project(value, camera, width, height, safe) {
      let anchor = corners[0], rightmost = -Infinity;
      if (value > 0.28) {
        for (const corner of corners) {
          point.set(corner[0], 0, corner[1]).project(camera);
          if (point.x > rightmost) { rightmost = point.x; anchor = corner; }
        }
      }
      for (const { el, rise, offset } of notes) {
        el.hidden = value <= 0.28;
        if (el.hidden) continue;
        point.set(anchor[0], rise * value + offset, anchor[1]).project(camera);
        const x = (point.x + 1) * width / 2, y = (1 - point.y) * height / 2;
        el.hidden = x < safe.x || x > safe.right - 3 || y < safe.y + 8 || y > safe.bottom - 8;
        if (el.hidden) continue;
        const left = Math.min(x + 28, safe.right - 64);
        el.style.left = left + 'px';
        el.style.top = y + 'px';
        el.style.setProperty('--leader', Math.max(0, left - x - 2) + 'px');
      }
    },
  };
}
