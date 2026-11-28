import { homeFrame, referencePlan } from './plan.js';
import { drawFurniture, drawWall } from './drawings.js';
import { clamp, dimensions, roomMeasures } from './ren-layout.js';
import { dimensionLine, svgEl } from './ren-dimensions.js';
function label(parent,x,z,title,size,cls='') {
  const g = svgEl(parent,'g',{class:'rp-label '+cls,transform:'translate('+x+' '+z+')'});
  svgEl(g,'text',{y:'-.025'},title);
  if (size) svgEl(g,'text',{y:'.19',class:'rp-value'},size);
}
function measureItem(layer,item) {
  const l=item.l/200, w=item.w/200, a=item.a*Math.PI/180, cos=Math.cos(a), sin=Math.sin(a);
  const rotate=(x,z)=>[x*cos-z*sin,x*sin+z*cos];
  const point=(x,z)=>{const [u,v]=rotate(x,z); return [item.x/100+u,item.z/100+v];};
  dimensionLine(layer,point(-l,-w),point(l,-w),rotate(0,-.25),'长 '+item.l+' cm',.043,'length');
  dimensionLine(layer,point(l,-w),point(l,w),rotate(.28,0),'宽 '+item.w+' cm',.043,'width');
}
export function createRenovationPlan(svg,kit,actions) {
  const house=svgEl(svg,'g',{'class':'rp-rooms'});
  for (const r of roomMeasures) svgEl(house,'polygon',{
    points:r.p.map(([x,z])=>[x/100,z/100].join(',')).join(' '),'data-room-id':r.id,
  });
  const wallLayer=svgEl(svg,'g',{class:'rp-walls',transform:'translate('+homeFrame.offsetX+' 0) scale('+homeFrame.scaleX+' 1)','stroke-width':.014,stroke:'#88a6b6'});
  for (const w of referencePlan.walls) drawWall(wallLayer,w);
  const fixtures=svgEl(svg,'g',{class:'rp-fixtures'});
  for (const f of kit.fixed) {
    svgEl(fixtures,'rect',{transform:'translate('+f.x/100+' '+f.z/100+') rotate('+f.a+')',
      x:-f.l/200,y:-f.w/200,width:f.l/100,height:f.w/100});
  }
  const exterior=svgEl(svg,'g',{class:'rp-dim'});
  dimensionLine(exterior,[0,0],[9.4,0],[0,-.43],'9.40 m',.052);
  dimensionLine(exterior,[0,0],[0,8.85],[-.44,0],'8.85 m',.052);
  const pieces=svgEl(svg,'g'), overlay=svgEl(svg,'g',{class:'rp-overlays'});
  let zoom=1, cx=4.7, cz=4.425, drag=null;
  function view() {
    const w=11.15/zoom,h=10.45/zoom;
    svg.setAttribute('viewBox',[cx-w/2,cz-h/2,w,h].join(' '));
  }
  function point(e) {
    const matrix=svg.getScreenCTM();
    return matrix && new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());
  }
  function scale(factor, anchor) {
    const next=clamp(zoom*factor,.75,4), ratio=zoom/next;
    if (anchor) { cx=anchor.x+(cx-anchor.x)*ratio; cz=anchor.y+(cz-anchor.y)*ratio; }
    zoom=next; view();
  }
  svg.addEventListener('wheel',e=>{e.preventDefault(); scale(e.deltaY<0?1.12:1/1.12,point(e));},{passive:false});
  svg.addEventListener('contextmenu',e=>e.preventDefault());
  svg.addEventListener('pointerdown',e=>{
    if (drag || !e.isPrimary || (e.button!==0 && e.button!==2)) return;
    const at=point(e); if (!at) return;
    const id=e.button===0 && e.target.closest('[data-item-id]')?.dataset.itemId;
    if (id) actions.select(id);
    const item=id && actions.selected();
    drag={pid:e.pointerId,at,sx:e.clientX,sy:e.clientY,id,room:e.target.closest('[data-room-id]')?.dataset.roomId,
      x:item?.x,z:item?.z,moved:false};
    svg.setPointerCapture(e.pointerId); e.preventDefault(); svg.focus({preventScroll:true});
  });
  svg.addEventListener('pointermove',e=>{
    if (!drag || drag.pid!==e.pointerId) return;
    if (!drag.moved && Math.hypot(e.clientX-drag.sx,e.clientY-drag.sy)<4) return;
    if (!drag.moved && drag.id) actions.startMove();
    drag.moved=true;
    const coords=point(e);
    if (!coords) return;
    if (drag.id) actions.move(drag.x+(coords.x-drag.at.x)*100,drag.z+(coords.y-drag.at.y)*100);
    else {
      cx=clamp(cx+drag.at.x-coords.x,-1,10.4);
      cz=clamp(cz+drag.at.y-coords.y,-1,9.85); view();
    }
  });
  const end=e=>{
    if (!drag || drag.pid!==e.pointerId) return;
    const {id,moved,room,pid}=drag; drag=null;
    if (svg.hasPointerCapture(pid)) svg.releasePointerCapture(pid);
    if (id && moved) actions.endMove();
    else if (!id && !moved && room && e.type==='pointerup' && e.button===0) actions.inspectRoom(room);
  };
  for (const type of ['pointerup','pointercancel','lostpointercapture']) svg.addEventListener(type,end);
  view();
  return {
    zoom:factor=>scale(factor), reset(){cx=4.7;cz=4.425;zoom=1;view();},
    sync(items, selected, marks, warning, inspected) {
      pieces.replaceChildren(); overlay.replaceChildren();
      const sorted=[...items].sort((a,b)=>a.base+a.h-b.base-b.h);
      for (const i of sorted) {
        const picked=i.id===selected;
        const node=svgEl(pieces,'g',{class:'rp-item'+(!i.template?' added':'')+(picked?' picked':'')+(picked && warning?' conflict':''),
          transform:'translate('+i.x/100+' '+i.z/100+') rotate('+i.a+') scale(-1 1)','data-item-id':i.id});
        svgEl(node,'title',{},i.name+' · '+dimensions(i)+' cm');
        const l=i.l/100,w=i.w/100;
        svgEl(node,'rect',{x:-l/2,y:-w/2,width:l,height:w,rx:.018,class:'rp-foot'});
        const kind=kit.templates.get(i.template)?.kind;
        if (kind) drawFurniture(node,['',kind,0,0,0,l,w]);
      }
      for (const r of roomMeasures) {
        if (marks==='rooms' || inspected?.id===r.id) {
          label(overlay,r.x/100,r.z/100,r.name,(r.l/100).toFixed(2)+' × '+(r.w/100).toFixed(2)+' m');
        }
      }
      for (const i of items) {
        if (i.id===selected) label(overlay,i.x/100,i.z/100,i.name,'','picked');
        else if (marks==='items') label(overlay,i.x/100,i.z/100,i.name,dimensions(i)+' cm');
      }
      const measurements = svgEl(overlay,'g',{class:'rp-measurements'});
      const picked = items.find(i=>i.id===selected);
      if (picked) measureItem(measurements,picked);
      if (inspected?.p) {
        svgEl(overlay,'polygon',{points:inspected.p.map(([x,z])=>x/100+','+z/100).join(' '),class:'rp-inspected'});
        const signedArea = inspected.p.reduce((sum,[x,z],i)=>{
          const [u,v]=inspected.p[(i+1)%inspected.p.length];
          return sum+x*v-z*u;
        },0);
        const side = signedArea>0?-1:1;
        inspected.p.forEach(([x,z],i)=>{
          const [u,v]=inspected.p[(i+1)%inspected.p.length], edge=inspected.edges[i];
          const offset=side*.21/edge;
          dimensionLine(measurements,[x/100,z/100],[u/100,v/100],[(z-v)*offset,(u-x)*offset],edge+' cm',.036,'room-edge');
        });
      } else if (inspected) {
        const f=inspected;
        svgEl(overlay,'rect',{transform:'translate('+f.x/100+' '+f.z/100+') rotate('+f.a+')',x:-f.l/200,y:-f.w/200,
          width:f.l/100,height:f.w/100,class:'rp-inspected'});
        label(overlay,f.x/100,f.z/100,f.name,dimensions(f)+' cm','picked');
        measureItem(measurements,f);
      }
    }
  };
}
