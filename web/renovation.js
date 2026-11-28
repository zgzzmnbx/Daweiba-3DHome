import { getRenovationKit } from './model.js';
import { createRenovationPlan } from './ren-plan.js';
import { createRenovationScene } from './ren-scene.js';
import { drawElevation, svgEl } from './ren-dimensions.js';
import { conflicts, dimensions, freshId, itemLimit, newBox, originalItems, packPreset, position, rails, roomMeasures,
  roomOf, round, unpackPreset, wallPieces } from './ren-layout.js';

const $ = id => document.getElementById('ren-' + id);
const prefix='julong.a1.renovation.v1.', library=prefix+'preset.', draftKey=prefix+'draft';
const axes={l:'长',w:'宽',h:'高'};
const clone = items => items.map(i=>({...i}));

export function createRenovation(getViewer, notice, leave) {
  const kit=getRenovationKit(), shell=document.getElementById('renovation'), workspace=document.getElementById('workspace');
  const fixed=[...kit.fixed, ...rails, ...wallPieces];
  let active=false, view='plan', scene=null, wantsThree=true, choice='', revision='', dirty=false;
  let items=[], selected='', inspected=null, tab='edit', history=[], editingField=null, frame=0, changedOnDisk=false;
  let libraryNames=new Map(), currentRoom='living';
  const item=()=>items.find(i=>i.id===selected);
  const marks=()=>$('marks').value;
  const actions={
    select(id){ select(id); if (view==='three') $('stage').focus({preventScroll:true}); },
    selected:item,
    startMove:checkpoint,
    move(x,z){ const i=item(); if (!i) return; position(i,x,z); dirty=true; update(false); },
    endMove(){ roster(); persist(); announce(item()?.name+' · '+(item()?roomOf(item()):'')); },
    inspectRoom(id){ inspect(roomMeasures.find(r=>r.id===id)); },
  };
  const plan=createRenovationPlan($('plan'),kit,actions);
  function announce(text) { $('live').textContent=text || ''; }
  function nextName(){
    let n=1; while ([...libraryNames.values()].includes('方案 '+n)) n++;
    return '方案 '+n;
  }
  function readLibrary() {
    const names=new Map();
    try {
      for (let i=0;i<localStorage.length;i++) {
        const key=localStorage.key(i);
        if (!key?.startsWith(library)) continue;
        try {
          const rec=JSON.parse(localStorage.getItem(key));
          if (rec?.data?.version===1 && typeof rec.data.name==='string') names.set(key.slice(library.length),rec.data.name);
        } catch { /* An incomplete file must not hide other presets. */ }
      }
    } catch { /* Editing and file transfer are still available. */ }
    libraryNames=names;
    $('presets').replaceChildren(new Option('原始布置',''));
    for (const [id,name] of [...names].sort((a,b)=>a[1].localeCompare(b[1],'zh-CN'))) $('presets').add(new Option(name,id));
    $('presets').value=choice;
  }
  function readSaved(id) {
    const rec=JSON.parse(localStorage.getItem(library+id));
    return {revision:rec.revision, data:unpackPreset(rec.data,kit)};
  }
  function persist() {
    if (!active) return;
    try { sessionStorage.setItem(draftKey,JSON.stringify({choice,revision,dirty,selected,data:packPreset($('preset-name').value.trim()||nextName(),items)})); }
    catch { /* A manual save or export is independent of the tab's draft. */ }
  }
  function resetSelection() {
    selected=items.find(i=>kit.templates.get(i.template)?.kind==='sofa')?.id || items[0]?.id || '';
    inspected=null; history=[]; editingField=null; changedOnDisk=false;
  }
  function load(id) {
    const rec=id?readSaved(id):null;
    items=rec?rec.data.items:originalItems(kit); choice=id; revision=rec?.revision || ''; dirty=false;
    $('preset-name').value=rec?.data.name || nextName(); resetSelection(); $('presets').value=id;
  }
  function restore() {
    readLibrary(); load('');
    try {
      const draft=JSON.parse(sessionStorage.getItem(draftKey));
      if (draft && (draft.dirty || !draft.choice || libraryNames.has(draft.choice))) {
        if (!draft.dirty && draft.choice) load(draft.choice);
        else {
          const data=unpackPreset(draft.data,kit);
          items=data.items; choice=libraryNames.has(draft.choice)?draft.choice:'';
          revision=draft.revision || ''; dirty=!!draft.dirty; $('preset-name').value=data.name; resetSelection();
        }
        if (items.some(i=>i.id===draft.selected)) selected=draft.selected;
      } else {
        const last=localStorage.getItem(prefix+'last');
        if (last && libraryNames.has(last)) load(last);
      }
    } catch { /* Original layout is always available. */ }
    $('presets').value=choice;
  }
  function save() {
    const name=$('preset-name').value.trim();
    if (!name || name==='原始布置') {
      $('files').open=true; $('preset-name').focus(); return notice('请为这套预设取一个名称');
    }
    try {
      readLibrary();
      const overwrite=choice && libraryNames.get(choice)===name;
      if ([...libraryNames].some(([id,title])=>title===name && (!overwrite || id!==choice))) return notice('已有同名预设，请换一个名称');
      if (overwrite && readSaved(choice).revision!==revision) return notice('此预设已在其他窗口更新，请改名另存');
      const id=overwrite?choice:freshId(), next=freshId(), data=packPreset(name,items);
      localStorage.setItem(library+id,JSON.stringify({revision:next,data}));
      choice=id; revision=next; dirty=false; changedOnDisk=false; history=[];
      try { localStorage.setItem(prefix+'last',id); } catch { /* The named preset was saved. */ }
      readLibrary(); persist(); update(); notice('已保存「'+name+'」');
    } catch { notice('浏览器未能保存。可在预设名称与文件中导出方案。'); }
  }
  function checkpoint() {
    history.push({items:clone(items),selected,dirty}); if(history.length>40) history.shift();
  }
  function roster() {
    const groups=new Map();
    for (const i of items) {
      const name=roomOf(i);
      if (!groups.has(name)) { const g=document.createElement('optgroup'); g.label=name; groups.set(name,g); }
      groups.get(name).append(new Option(i.name,i.id));
    }
    $('items').replaceChildren(...groups.values()); $('items').value=selected;
  }
  function select(id) {
    if (!items.some(i=>i.id===id)) return;
    selected=id; inspected=null; editingField=null;
    switchTab('edit'); $('items').value=id; update(); persist();
  }
  function act(change) {
    checkpoint(); change(); dirty=true; inspected=null; editingField=null; switchTab('edit');
    roster(); update(); persist();
  }
  function undo() {
    const prior=history.pop(); if (!prior) return;
    ({items,selected,dirty}=prior); inspected=null; editingField=null; roster(); update(); persist(); announce('已撤销上一步');
  }
  function setValue(el,v,force=false) {
    if (force || el!==document.activeElement || el.type==='range') el.value=v;
  }
  function update(force=true) {
    const i=item(), warnings=i?conflicts(i,items,kit):[];
    $('properties').hidden=!i; $('undo').disabled=!history.length;
    $('add').disabled=$('copy').disabled=items.length>=itemLimit;
    $('save-state').textContent=changedOnDisk?'其他窗口已更新':dirty?'未保存':choice?'已保存':'原始布置';
    $('save-state').toggleAttribute('data-dirty',dirty||changedOnDisk);
    if (i) {
      setValue($('name'),i.name,force);
      for (const key of Object.keys(axes)) {
        const slider=$('slide-'+key);
        slider.max=Math.max(key==='h'?300:420,Math.ceil(i[key]/50)*50);
        setValue(slider,i[key]); setValue($('num-'+key),i[key],force);
      }
      for (const k of ['x','z','base']) setValue($(k),i[k],force);
      $('room').textContent=roomOf(i)+' · '+i.a+'°';
      $('fit').textContent=warnings.join(' · ') || '未见占位冲突';
      $('fit').toggleAttribute('data-warning',!!warnings.length);
    }
    cancelAnimationFrame(frame);
    if (!active) return;
    frame=requestAnimationFrame(()=>{
      if (!active) return;
      if (i && $('profile').open) drawElevation($('elevation'),i);
      if (view==='three' && scene) scene.updateLayout(items,selected,marks(),!!warnings.length);
      else plan.sync(items,selected,marks(),!!warnings.length,inspected);
    });
  }
  function switchTab(next) {
    tab=next;
    $('editor').hidden=tab!=='edit'; $('measures').hidden=tab!=='sizes';
    $('edit-tab').setAttribute('aria-pressed',String(tab==='edit')); $('size-tab').setAttribute('aria-pressed',String(tab==='sizes'));
    if (tab==='sizes') measureList();
  }
  function setView(next,explicit=true) {
    if (explicit) wantsThree=next==='three';
    const viewer=getViewer();
    view=next==='three' && viewer?'three':'plan';
    $('profile').open=view==='plan';
    workspace.dataset.renview=view;
    $('plan').toggleAttribute('hidden',view!=='plan');
    $('tags').hidden=view!=='three';
    $('three').disabled=!viewer;
    $('three').setAttribute('aria-pressed',String(view==='three')); $('flat').setAttribute('aria-pressed',String(view==='plan'));
    if (scene && scene!==viewer) { const old=scene; scene=null; old.endLayout(); }
    if (view==='three' && !scene) {
      viewer.beginLayout($('stage'),(apartment,mount,camera,redraw)=>createRenovationScene(apartment,mount,camera,$('tags'),actions,redraw));
      scene=viewer;
    } else if (view==='plan' && scene) { const old=scene; scene=null; old.endLayout(); }
    scene?.resizeLayout();
    update();
  }
  function inspect(target) {
    if (!target) return;
    inspected=target; selected=''; if(target.p) currentRoom=target.id;
    setView('plan'); switchTab('sizes');
    const detail=$('measure-detail'); detail.hidden=false;
    const title=document.createElement('strong'), info=document.createElement('p');
    title.textContent=target.name;
    info.textContent=target.p
      ? '图面包络 '+target.l+' × '+target.w+' cm · 面积 '+target.area.toFixed(2)+' m² · 估算墙高 '+target.h+' cm。各边 '+target.edges.join(' / ')+' cm。'
      : '长 × 宽 × 高 '+dimensions(target)+' cm · '+(target.note || '固定构件，尺寸取自模型。');
    detail.replaceChildren(title,info); update();
    const elevation = svgEl(detail,'svg',{viewBox:'0 0 235 139',class:'ren-measure-elevation',role:'img','aria-label':target.name+'长高立面图'});
    drawElevation(elevation,target);
  }
  function measureList() {
    const out=document.createDocumentFragment(), term=$('search').value.trim().toLowerCase();
    const sections=[['房间 · 包络 / 面积',roomMeasures],['家具与占位 · 长 × 宽 × 高',items],['固定构件 · 长 × 宽 × 高',fixed]];
    for (const [name,rows] of sections) {
      const heading=document.createElement('h4'); heading.textContent=name;
      let found=false;
      for (const r of rows) {
        const location=r.p?'':roomOf(r);
        if (!(name+r.name+location).toLowerCase().includes(term)) continue;
        if (!found) {out.append(heading); found=true;}
        const b=document.createElement('button'), text=document.createElement('span'), measure=document.createElement('small');
        text.textContent=r.name+(r.template!==undefined?' · '+location:'');
        measure.textContent=r.p?(r.l/100).toFixed(2)+' × '+(r.w/100).toFixed(2)+' m · '+r.area.toFixed(2)+' m²':dimensions(r)+' cm';
        b.append(text,measure); b.onclick=()=>r.template!==undefined?select(r.id):inspect(r); out.append(b);
      }
    }
    if (!out.childNodes.length) out.append('没有匹配的尺寸记录');
    $('list').replaceChildren(out);
  }
  function editNumber(key,input) {
    const i=item(), value=input.valueAsNumber; if (!i || !input.validity.valid || !Number.isFinite(value) || value===i[key]) return;
    if (editingField!==input) { checkpoint(); editingField=input; }
    i[key]=round(value); dirty=true; update(false);
  }
  function bindNumber(key,el) {
    el.addEventListener('input',()=>editNumber(key,el));
    const finish=()=>{if (!item()) return; editingField=null; update(); roster(); persist();};
    el.addEventListener('change',finish); el.addEventListener('blur',()=>{if(el.value==='' || !el.validity.valid) finish();});
    el.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();el.blur();}});
  }
  for (const [key,label] of Object.entries(axes)) {
    const row=document.createElement('div'), text=document.createElement('label');
    row.className='ren-axis'; text.textContent=label; text.htmlFor='ren-num-'+key;
    const slider=document.createElement('input'), num=document.createElement('input');
    slider.type='range'; num.type='number'; slider.id='ren-slide-'+key; num.id='ren-num-'+key;
    for (const el of [slider,num]) {el.min=.1; el.step=.1; el.max=2000; bindNumber(key,el);}
    num.setAttribute('aria-label',label+'度，厘米'); slider.setAttribute('aria-label','滑动调节'+label+'度');
    row.append(text,slider,num); $('sizes').append(row);
  }
  for (const k of ['x','z','base']) bindNumber(k,$(k));
  $('name').addEventListener('change',()=>{
    const i=item(), name=$('name').value.trim(); if (!i) return;
    if (name && name!==i.name) act(()=>{i.name=name;}); else update();
  });
  $('items').onchange=()=>select($('items').value);
  $('add').onclick=()=>act(()=>{
    const r=roomMeasures.find(r=>r.name===roomOf(item()||{x:-1,z:-1})) || roomMeasures.find(r=>r.id===currentRoom) || roomMeasures[0];
    let n=1; while(items.some(i=>i.name==='占位物件 '+n)) n++;
    const i=newBox(r,n); items.push(i); selected=i.id;
  });
  $('copy').onclick=()=>{const i=item(); if(i) act(()=>{
    const copy={...i,id:freshId(),name:(i.name.slice(0,55)+' 副本')}; position(copy,i.x+20,i.z+20); items.push(copy); selected=copy.id;
  });};
  $('delete').onclick=()=>{const i=item(); if(i) act(()=>{items=items.filter(v=>v!==i); selected=items[0]?.id||'';});};
  $('turn').onclick=()=>{const i=item(); if(i) act(()=>{i.a=(i.a+90)%360;});};
  $('undo').onclick=undo;
  $('edit-tab').onclick=()=>{inspected=null; if(!item()) selected=items[0]?.id||''; switchTab('edit'); roster(); update();};
  $('size-tab').onclick=()=>{switchTab('sizes');};
  $('search').oninput=measureList;
  $('profile').addEventListener('toggle',()=>update(false));
  $('flat').onclick=()=>setView('plan'); $('three').onclick=()=>{inspected=null;setView('three');};
  $('marks').onchange=()=>update();
  $('plus').onclick=()=>(scene||plan).zoom(1.18); $('minus').onclick=()=>(scene||plan).zoom(1/1.18); $('reset').onclick=()=>(scene||plan).reset();
  $('stage').addEventListener('keydown',e=>{
    if (!item() || !['ren-stage','ren-plan'].includes(e.target.id)) return;
    const d={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key]; if (!d) return;
    e.preventDefault(); const step=e.shiftKey?10:1,i=item(); act(()=>position(i,i.x+d[0]*step,i.z+d[1]*step));
    announce(i.name+' · '+roomOf(i)+'，横向 '+i.x+'，纵向 '+i.z+' 厘米');
  });
  $('save').onclick=save;
  $('preset-name').oninput=persist;
  $('presets').onchange=()=>{
    const id=$('presets').value;
    if(dirty && !window.confirm('当前修改尚未保存。切换到所选布置？')) { $('presets').value=choice; return; }
    try { load(id); try {localStorage.setItem(prefix+'last',id);} catch {} roster(); switchTab('edit'); update(); persist(); }
    catch { $('presets').value=choice; notice('无法读取该预设'); }
  };
  $('export').onclick=()=>{
    const name=$('preset-name').value.trim()||nextName(), a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([JSON.stringify(packPreset(name,items),null,2)],{type:'application/json'}));
    a.download=name.replace(/[\\/:*?"<>|]/g,'_')+'.json'; a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  };
  $('import').onclick=()=>$('file').click();
  $('file').onchange=async()=>{
    const file=$('file').files[0]; $('file').value=''; if(!file) return;
    try {
      if (file.size>2000000) throw Error('方案文件过大');
      const incoming=unpackPreset(JSON.parse(await file.text()),kit);
      if (!active || (dirty && !window.confirm('用导入的方案替换当前草稿？'))) return;
      items=incoming.items; choice=revision=''; resetSelection(); dirty=true;
      $('preset-name').value=[...libraryNames.values()].includes(incoming.name)?incoming.name.slice(0,54)+'（导入）':incoming.name;
      readLibrary(); roster(); switchTab('edit'); update(); persist(); notice('方案已导入，点保存预设即可留在此浏览器');
    } catch(e) { notice(e instanceof SyntaxError?'方案文件不是有效的 JSON':e.message); }
  };
  $('collapse').onclick=()=>{
    const folded=$('panel').toggleAttribute('data-folded');
    $('collapse').textContent=folded?'展开':'收起'; $('collapse').setAttribute('aria-label',folded?'展开装修面板':'收起装修面板');
    $('collapse').setAttribute('aria-expanded',String(!folded));
  };
  window.addEventListener('storage',e=>{
    if (!active || (e.key!==null && !e.key.startsWith(library))) return;
    readLibrary(); if (choice && (!e.key || e.key===library+choice)) changedOnDisk=true; update();
  });
  window.addEventListener('pagehide',persist);
  $('exit').onclick=leave;
  return {
    get active(){return active;},
    open(){
      if(active) return;
      active=true; shell.hidden=false; workspace.setAttribute('data-renovating',''); document.querySelector('.hud').inert=true;
      restore(); roster(); switchTab('edit'); wantsThree=true; setView('three',false);
      $('exit').focus({preventScroll:true});
    },
    close(){
      if(!active) return;
      persist(); active=false; cancelAnimationFrame(frame); workspace.removeAttribute('data-renovating'); delete workspace.dataset.renview;
      if(scene){const old=scene;scene=null;old.endLayout();} shell.hidden=true; document.querySelector('.hud').inert=false;
    },
    viewerChanged(){ if(active) setView(wantsThree?'three':'plan',false); },
  };
}
