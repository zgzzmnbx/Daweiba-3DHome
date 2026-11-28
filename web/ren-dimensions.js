export function svgEl(parent, tag, attrs = {}, text) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key,value] of Object.entries(attrs)) el.setAttribute(key,value);
  if (text != null) el.textContent = text;
  parent.append(el);
  return el;
}

// Draw extension lines from the measured points, with architectural ticks at the dimension line.
export function dimensionLine(layer, start, end, offset, text, tick = .068, axis) {
  const [sx,sy] = start, [ex,ey] = end, [ox,oy] = offset;
  const a = [sx+ox, sy+oy], b = [ex+ox, ey+oy];
  const length = Math.hypot(ex-sx,ey-sy);
  if (length < 1e-7) return;
  const dx = (ex-sx)/length, dy = (ey-sy)/length;
  const n = Math.hypot(ox,oy) || 1, nx = ox/n, ny = oy/n;
  const span = (x,y,u,v) => 'M'+x+','+y+'L'+u+','+v;
  const extension = (x,y,p) => span(x+nx*tick*.45,y+ny*tick*.45,p[0]+nx*tick*.85,p[1]+ny*tick*.85);
  const slash = ([x,y]) => span(x+(-dx+dy)*tick,y+(-dy-dx)*tick,x+(dx-dy)*tick,y+(dy+dx)*tick);
  const group = svgEl(layer,'g',{class:'ren-dimension',...(axis?{'data-dimension':axis}:{})});
  svgEl(group,'path',{d:extension(sx,sy,a)+extension(ex,ey,b)+
    span(a[0]-dx*tick,a[1]-dy*tick,b[0]+dx*tick,b[1]+dy*tick)+slash(a)+slash(b)});
  const angle = Math.atan2(dy,dx)*180/Math.PI;
  const x = (a[0]+b[0])/2+nx*tick*2.15, y = (a[1]+b[1])/2+ny*tick*2.15;
  const rotation = angle > 90 ? angle-180 : angle <= -90 ? angle+180 : angle;
  svgEl(group,'text',{transform:'translate('+x+' '+y+') rotate('+rotation+')'},text);
  return [x,y];
}

export function drawElevation(svg, item) {
  svg.replaceChildren();
  // The elevation shares the same scale on both axes. Width is read on the plan.
  const scale = Math.min(143/item.l,80/item.h);
  const l = item.l*scale, h = item.h*scale, left = 101-l/2, ground = 99;
  const top = ground-h;
  svgEl(svg,'path',{class:'ren-ground',d:'M16,99H191'});
  svgEl(svg,'rect',{x:left,y:top,width:l,height:h,class:'ren-elevation-body'});
  dimensionLine(svg,[left,ground],[left+l,ground],[0,22],'长 '+item.l+' cm',3,'length');
  dimensionLine(svg,[left+l,top],[left+l,ground],[24,0],'高 '+item.h+' cm',3,'height');
}
