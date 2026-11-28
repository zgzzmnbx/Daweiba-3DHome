import * as T from 'three';
import { homeFrame } from './plan.js';
import { getRenovationKit } from './model.js';
import { dimensions, roomMeasures } from './ren-layout.js';
import { dimensionLine, svgEl } from './ren-dimensions.js';

export function createRenovationScene(apartment, mount, camera, tags, actions, redraw) {
  const kit = getRenovationKit(), group = new T.Group(), nodes = new Map();
  const box = new T.BoxGeometry(1,1,1), edges = new T.EdgesGeometry(box);
  const hitMaterial = new T.MeshBasicMaterial({visible:false});
  function highlight(color) {
    return {
      fill:new T.MeshBasicMaterial({color, transparent:true, opacity:.15, depthWrite:false}),
      edge:new T.LineBasicMaterial({color, transparent:true, opacity:.94, depthTest:false, depthWrite:false}),
    };
  }
  const accent = mount.closest('#workspace').dataset.time === 'night' ? 0xe3c594 : 0xa9a7ff;
  const normal = highlight(accent), selectedStyle = highlight(accent), danger = highlight(0xf4a197);
  selectedStyle.fill.opacity = .22;
  function make(item) {
    const part = new T.Group(), template = kit.templates.get(item.template);
    const model = template?.create(apartment.interior);
    if (model) {
      model.traverse(o => { if (o.isMesh) { o.layers.enable(1); o.layers.enable(2); } });
      part.add(model);
    }
    const hull = new T.Mesh(box, hitMaterial), fill = new T.Mesh(box, normal.fill);
    const rim = new T.LineSegments(edges,normal.edge);
    hull.position.y = fill.position.y = rim.position.y = .5;
    rim.renderOrder = 6; fill.renderOrder = 4;
    hull.userData.layoutId = item.id;
    const envelope = new T.Group();
    envelope.add(hull,fill,rim); part.add(envelope); group.add(part);
    return {part,model,envelope,hull,fill,rim,template};
  }
  function remove(n) {
    group.remove(n.part);
    n.model?.traverse(o=>{ if (o.isInstancedMesh) o.dispose(); });
  }
  apartment.root.add(group);
  const ray = new T.Raycaster(), floor = new T.Plane(new T.Vector3(0,1,0),0);
  function cast(e) {
    const r = mount.getBoundingClientRect();
    ray.setFromCamera(new T.Vector2(2*(e.clientX-r.left)/r.width-1, 1-2*(e.clientY-r.top)/r.height),camera);
  }
  let drag = null, markers = [], pickedItem = null;
  function down(e) {
    if (e.button || !e.isPrimary || e.target.tagName !== 'CANVAS') return;
    cast(e);
    group.updateWorldMatrix(true,true);
    const hits = ray.intersectObjects([...nodes.values()].map(n=>n.hull),false);
    const id = hits[0]?.object.userData.layoutId;
    const point = ray.ray.intersectPlane(floor,new T.Vector3());
    if (!id || !point) return;
    e.stopImmediatePropagation(); e.preventDefault();
    actions.select(id);
    const item = actions.selected();
    drag = {id:e.pointerId, start:[e.clientX,e.clientY], x:item.x, z:item.z, at:point, moved:false};
    mount.setPointerCapture(e.pointerId);
    mount.classList.add('ren-grabbing');
  }
  function move(e) {
    if (!drag || drag.id !== e.pointerId) return;
    e.stopImmediatePropagation();
    if (!drag.moved && Math.hypot(e.clientX-drag.start[0],e.clientY-drag.start[1]) < 4) return;
    if (!drag.moved) { actions.startMove(); drag.moved = true; }
    cast(e);
    const p = ray.ray.intersectPlane(floor,new T.Vector3());
    if (p) actions.move(drag.x+(p.x-drag.at.x)*100, drag.z+(p.z-drag.at.z)*100);
  }
  function end(e) {
    if (!drag || e.pointerId !== drag.id) return;
    e.stopImmediatePropagation();
    const id = drag.id, moved = drag.moved;
    drag = null; mount.classList.remove('ren-grabbing');
    if (mount.hasPointerCapture(id)) mount.releasePointerCapture(id);
    if (moved) actions.endMove();
  }
  const listeners = [['pointerdown',down],['pointermove',move],['pointerup',end],['pointercancel',end],['lostpointercapture',end]];
  for (const [type,fn] of listeners) mount.addEventListener(type,fn,true);
  const vector = new T.Vector3(), labels = new Map();
  const paper = svgEl(tags,'svg',{class:'ren-3d-dimensions', 'aria-hidden':'true'});
  function projectDimensions(w,h,safe) {
    paper.replaceChildren();
    if (!pickedItem || !nodes.has(pickedItem.id)) return [];
    const {part} = nodes.get(pickedItem.id), {l,w:width,h:height} = pickedItem;
    const halfL=l/200, halfW=width/200, top=height/100;
    part.updateWorldMatrix(true,false);
    function project(x,y,z) {
      vector.set(x,y,z).applyMatrix4(part.matrixWorld).project(camera);
      return [(vector.x+1)*w/2,(1-vector.y)*h/2];
    }
    const [x,y] = project(0,top/2,0);
    if (x<safe.left || x>safe.right || y<safe.top || y>safe.bottom) return [];
    const localEye=part.worldToLocal(camera.position.clone());
    const nearZ=Math.sign(localEye.z||1)*halfW, nearX=Math.sign(localEye.x||1)*halfL;
    const farX=-nearX, farZ=-nearZ;
    const lengthA=project(-halfL,0,nearZ), lengthB=project(halfL,0,nearZ);
    const widthA=project(farX,0,-halfW), widthB=project(farX,0,halfW);
    const heightA=project(nearX,top,farZ), heightB=project(nearX,0,farZ);
    function push(a,b,amount) {
      const dx=(a[0]+b[0])/2-x, dy=(a[1]+b[1])/2-y, d=Math.hypot(dx,dy)||1;
      return [dx/d*amount,dy/d*amount];
    }
    const gap = w<500?16:24;
    return [
      dimensionLine(paper,lengthA,lengthB,push(lengthA,lengthB,gap),'长 '+l+' cm',3,'length'),
      dimensionLine(paper,widthA,widthB,push(widthA,widthB,gap),'宽 '+width+' cm',3,'width'),
      dimensionLine(paper,heightA,heightB,[heightA[0]<x?-gap:gap,0],'高 '+height+' cm',3,'height'),
    ].filter(Boolean);
  }
  return {
    sync(items, selected, marks, warning) {
      pickedItem = items.find(item=>item.id===selected);
      const ids = new Set(items.map(i=>i.id));
      for (const [id,n] of nodes) if (!ids.has(id)) { remove(n); nodes.delete(id); }
      for (const item of items) {
        let n = nodes.get(item.id);
        if (n && n.template !== kit.templates.get(item.template)) { remove(n); nodes.delete(item.id); n = null; }
        if (!n) { n = make(item); nodes.set(item.id,n); }
        n.part.position.set((item.x/100-homeFrame.offsetX)/homeFrame.scaleX,item.base/100,item.z/100);
        n.part.rotation.y = T.MathUtils.degToRad(item.a);
        n.envelope.scale.set(item.l/100,item.h/100,item.w/100);
        if (n.model) n.model.scale.copy(n.envelope.scale).divide(n.template.size);
        const picked = item.id === selected;
        const ink = picked ? (warning ? danger : selectedStyle) : normal;
        n.fill.visible = n.rim.visible = picked || !n.model;
        n.fill.material = ink.fill; n.rim.material = ink.edge;
      }
      markers = [];
      if (marks === 'rooms') for (const r of roomMeasures) markers.push({
        key:'room-'+r.id, x:r.x, z:r.z, y:30, name:r.name, size:(r.l/100).toFixed(2)+' × '+(r.w/100).toFixed(2)+' m',
      });
      for (const i of items) if (i.id === selected || marks === 'items') markers.push({
        key:'item-'+i.id, x:i.x, z:i.z, y:i.base+i.h+9, name:i.name, size:dimensions(i)+' cm', selected:i.id===selected
      });
      const keys = new Set(markers.map(m=>m.key));
      for (const [key,el] of labels) if (!keys.has(key)) { el.remove(); labels.delete(key); }
      for (const m of markers) {
        let el = labels.get(m.key);
        if (!el) {
          el = document.createElement('span'); el.className = 'ren-tag';
          el.append(document.createElement('b'),document.createElement('small')); tags.append(el); labels.set(m.key,el);
        }
        el.firstChild.textContent = m.name; el.lastChild.textContent = m.size;
        el.classList.toggle('picked',!!m.selected); el.dataset.mark = m.key;
      }
      redraw();
    },
    project(w,h,safe) {
      if (!safe) return;
      const measurements = projectDimensions(w,h,safe);
      for (const m of markers) {
        vector.set(m.x/100,m.y/100,m.z/100).project(camera);
        const x=(vector.x+1)*w/2, y=(1-vector.y)*h/2, el=labels.get(m.key);
        const coversMeasure = !m.selected && measurements.some(([mx,my])=>Math.abs(mx-x)<54 && Math.abs(my-(y-10))<25);
        el.hidden=coversMeasure || x<safe.left+14 || x>safe.right-14 || y<safe.top+10 || y>safe.bottom-5;
        if (!el.hidden) el.style.transform='translate('+x+'px,'+y+'px) translate(-50%,-100%)';
      }
    },
    dispose() {
      for (const [type,fn] of listeners) mount.removeEventListener(type,fn,true);
      if (drag) end({pointerId:drag.id,stopImmediatePropagation(){}});
      tags.replaceChildren();
      for (const n of nodes.values()) remove(n);
      apartment.root.remove(group); edges.dispose(); box.dispose(); hitMaterial.dispose();
      for (const style of [selectedStyle,normal,danger]) { style.fill.dispose(); style.edge.dispose(); }
    }
  };
}
