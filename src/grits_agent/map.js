"use strict";

// The drawing surface uses web map coordinates for navigation only. Projects keep WGS84 geometry.
function areaPicker(t, changed) {
  const $ = id => document.getElementById(id);
  const canvas = $("areaMap"), ctx = canvas.getContext("2d");
  const inputs = ["west","south","east","north"].map($);
  const clamp = (x,min,max) => Math.max(min,Math.min(x,max));
  const radians = Math.PI/180;
  const round = n => Number(n.toFixed(7));
  let width=0, height=0, zoom=10, cx=0, cy=0, polar=false, draw=true, locked=false;
  let bounds=null, polygon=null, background=null, drag;
  const size = () => 256 * 2**zoom;
  const project = ([lon,lat]) => [(lon+180)/360,polar ? (90-lat)/360 :
    .5-Math.asinh(Math.tan(clamp(lat,-85.05112878,85.05112878)*radians))/(2*Math.PI)];
  const screen = p => {
    const [x,y]=project(p);
    return [(x-cx)*size()+width/2,(y-cy)*size()+height/2];
  };
  const geo = (x,y) => {
    const a=(x-width/2)/size()+cx, b=(y-height/2)/size()+cy;
    return [round(clamp(a*360-180,-180,180)),round(polar ? clamp(90-b*360,-90,90) :
      Math.atan(Math.sinh((.5-b)*2*Math.PI))/radians)];
  };
  const bbox = points => {
    let w=180,e=-180,s=90,n=-90;
    for (const [x,y] of points) {
      w=Math.min(w,x); e=Math.max(e,x); s=Math.min(s,y); n=Math.max(n,y);
    }
    return [w,s,e,n];
  };
  function rings(data) {
    switch(data.type) {
      case "FeatureCollection": return data.features.flatMap(rings);
      case "Feature": return rings(data.geometry);
      case "Polygon": return data.coordinates;
      case "MultiPolygon": return data.coordinates.flat();
      default: throw new Error("geometry");
    }
  }
  function valid(box) {
    const [w,s,e,n]=box;
    return box.length===4 && box.every(Number.isFinite) && w>=-180 && w<e && e<=180 && s>=-90 && s<n && n<=90 && e-w<=180;
  }
  function fit() {
    if (!bounds || width<=85 || height<=85) return;
    const [w,s,e,n]=bounds;
    polar=s < -85 || n > 85;
    $("osm").disabled=polar;
    if (polar) $("osm").checked=false;
    const [a,b]=project([w,s]), [c,d]=project([e,n]);
    cx=(a+c)/2; cy=(b+d)/2;
    zoom=clamp(Math.floor(Math.log2(Math.min((width-85)/(c-a),(height-85)/(b-d))/256)),1,22);
    redraw();
  }
  function basemap() {
    const layer=$("tiles"), online=$("osm").checked && !polar;
    $("credit").hidden=!online;
    if (!online) {
      layer.replaceChildren();
      if (background && !polar) {
        const [a,b,d]=background.corners.map(screen);
        const r=background.raster;
        ctx.save();
        ctx.transform((b[0]-a[0])/r.width,(b[1]-a[1])/r.width,
          (d[0]-a[0])/r.height,(d[1]-a[1])/r.height,a[0],a[1]);
        ctx.globalAlpha=.86;
        ctx.imageSmoothingEnabled=false;
        ctx.drawImage(r,0,0);
        ctx.restore();
      }
      return;
    }
    // Request only the visible tiles, after navigation stops. The browser owns the cache.
    const z=Math.min(19,zoom), count=2**z, step=size()/count;
    const left=cx*count-width/(2*step), top=cy*count-height/(2*step);
    const old=new Map(Array.from(layer.children,img=>[img.dataset.id,img]));
    for (let x=Math.max(0,Math.floor(left));x<Math.min(count,left+width/step);x++) {
      for (let y=Math.max(0,Math.floor(top));y<Math.min(count,top+height/step);y++) {
        const id=z+"/"+x+"/"+y;
        let img=old.get(id);
        if (!img && !drag) {
          img=document.createElement("img");
          img.alt="";
          img.dataset.id=id;
          img.src="https://tile.openstreetmap.org/"+id+".png";
          layer.appendChild(img);
        }
        if (img) {
          img.style.cssText="left:"+Math.round((x-left)*step)+"px;top:"+Math.round((y-top)*step)+
            "px;width:"+step+"px;height:"+step+"px";
        }
        old.delete(id);
      }
    }
    old.forEach(img=>img.remove());
  }
  function grid() {
    const delta=360/size()*110;
    const pow=10**Math.floor(Math.log10(delta));
    const spacing=[1,2,5,10].find(x=>x*pow>=delta)*pow;
    const [west,north]=geo(0,0),[east,south]=geo(width,height);
    ctx.font='11px Consolas,monospace'; ctx.lineWidth=1;
    ctx.fillStyle="#9aadb8"; ctx.strokeStyle="#819aac29";
    if (!$("osm").checked) {
      ctx.save();
      if (background) {ctx.shadowColor="#0b0e13"; ctx.shadowBlur=4;ctx.fillStyle="#f0f5ff";}
      ctx.beginPath();
      for (let a=Math.ceil(west/spacing)*spacing;a<east;a+=spacing) {
        const x=Math.round(screen([a,0])[0])+.5;
        ctx.moveTo(x,0); ctx.lineTo(x,height);
        if (x>38 && x<width-55) ctx.fillText(round(a)+"°",x+4,18);
      }
      for (let a=Math.ceil(south/spacing)*spacing;a<north;a+=spacing) {
        const y=Math.round(screen([0,a])[1])+.5;
        ctx.moveTo(0,y); ctx.lineTo(width,y);
        if (y>60 && y<height-35) ctx.fillText(round(a)+"°",8,y-5);
      }
      ctx.stroke();ctx.restore();
    }
    const lat=geo(width/2,height/2)[1];
    const metres=40075016.686*Math.cos(lat*radians)/size();
    const value=metres*75, unit=10**Math.floor(Math.log10(value));
    const scale=[5,2,1].find(x=>x*unit<=value)*unit;
    $("scale").style.minWidth=Math.round(scale/metres)+"px";
    $("scale").textContent=scale>=1000 ? round(scale/1000)+" km" : round(scale)+" m";
    $("scale").hidden=polar;
  }
  function redraw() {
    if (!bounds || width<=0 || height<=0 || $("transfer").hidden) return;
    ctx.clearRect(0,0,width,height);
    basemap();
    grid();
    $("baseName").textContent=$("osm").checked ? "OpenStreetMap" :
      (background && !polar ? background.name : t("Coordinate grid","经纬网")+" · WGS84");
    const [w,s,e,n]=bounds;
    const [x,y]=screen([w,n]), [a,b]=screen([e,s]);
    ctx.beginPath();
    if (!polygon) ctx.rect(x,y,a-x,b-y);
    else for (const ring of rings(polygon)) {
      ring.forEach((p,i)=>i ? ctx.lineTo(...screen(p)) : ctx.moveTo(...screen(p)));
      ctx.closePath();
    }
    ctx.fillStyle="#55dca51a"; ctx.fill("evenodd");
    ctx.lineWidth=3; ctx.strokeStyle="#113e39"; ctx.stroke();
    ctx.lineWidth=1.6; ctx.strokeStyle="#6bffbf"; ctx.stroke();
    if (!polygon) {
      ctx.fillStyle="#adffdc";
      for (const u of [x,a]) for (const v of [y,b]) ctx.fillRect(u-3,v-3,6,6);
    }
    const km=(e-w)*111.32*Math.cos((s+n)*radians/2);
    const length=v=>v<1 ? Math.round(v*1000)+" m" : Number(v.toPrecision(3))+" km";
    $("geoInfo").textContent="WGS84  ·  ≈ "+length(km)+" × "+length((n-s)*111.32);
  }
  function resize() {
    const before=width, oldHeight=height, ratio=Math.min(devicePixelRatio||1,3);
    width=canvas.clientWidth; height=canvas.clientHeight;
    canvas.width=Math.round(width*ratio); canvas.height=Math.round(height*ratio);
    ctx.setTransform(ratio,0,0,ratio,0,0);
    if (width>0 && (width!==before || oldHeight!==height)) fit(); else redraw();
  }
  function mode(value) {
    draw=value;
    canvas.style.cursor=draw ? "crosshair" : "grab";
    $("draw").setAttribute("aria-pressed",String(draw));
    $("pan").setAttribute("aria-pressed",String(!draw));
  }
  function set(data, name="") {
    const box=Array.isArray(data) ? data : bbox(rings(data).flat());
    if (!valid(box)) throw new Error("geometry");
    bounds=box;
    polygon=Array.isArray(data) ? null : data;
    $("fileFields").hidden=!polygon;
    $("coords").hidden=Boolean(polygon);
    $("fileName").textContent=name;
    inputs.forEach((el,i)=>el.value=bounds[i]);
    mode(!polygon && !locked);
    fit();
  }
  function zoomBy(d,x=width/2,y=height/2) {
    const before=size();
    zoom=clamp(zoom+d,1,22);
    cx+=(x-width/2)*(1/before-1/size());
    cy+=(y-height/2)*(1/before-1/size());
    redraw();
  }
  $("draw").onclick=()=>mode(true);
  $("pan").onclick=()=>mode(false);
  $("plus").onclick=()=>zoomBy(1);
  $("minus").onclick=()=>zoomBy(-1);
  $("fit").onclick=fit;
  $("osm").onchange=redraw;
  $("rect").onclick=()=>{set(bounds);changed();};
  for (const input of inputs) input.onchange=()=>{
    const values=inputs.map(i=>i.valueAsNumber);
    if (valid(values)) { set(values); changed(); }
  };
  canvas.onpointerdown=e=>{
    if (e.button!==0 || drag) return;
    canvas.setPointerCapture(e.pointerId);
    drag={id:e.pointerId, x:e.offsetX,y:e.offsetY, cx,cy, start:geo(e.offsetX,e.offsetY),bounds,polygon,draw:draw&&!locked};
  };
  canvas.onpointermove=e=>{
    if (drag?.id!==e.pointerId) return;
    if (drag.draw) {
      const next=bbox([drag.start,geo(e.offsetX,e.offsetY)]);
      if (!valid(next)) return;
      polygon=null; bounds=next;
    } else {
      cx=clamp(drag.cx+(drag.x-e.offsetX)/size(),0,1);
      cy=clamp(drag.cy+(drag.y-e.offsetY)/size(),0,1);
    }
    redraw();
  };
  canvas.onpointerup=e=>{
    if (drag?.id!==e.pointerId) return;
    const start=drag;
    drag=null;
    if (start.draw) {
      if (Math.abs(e.offsetX-start.x)>3 && Math.abs(e.offsetY-start.y)>3 && bounds!==start.bounds) {
        inputs.forEach((el,i)=>el.value=bounds[i]);
        $("fileFields").hidden=true; $("coords").hidden=false;
        changed();
      } else { bounds=start.bounds; polygon=start.polygon; }
    }
    redraw();
  };
  canvas.onpointercancel=()=>{if (drag) {bounds=drag.bounds; polygon=drag.polygon; drag=null; redraw();}};
  canvas.onwheel=e=>{
    if (e.ctrlKey || e.metaKey || drag) return;
    e.preventDefault();
    zoomBy(e.deltaY<0?1:-1,e.offsetX,e.offsetY);
  };
  canvas.onkeydown=e=>{
    if (["+","=","-"].includes(e.key)) zoomBy(e.key==="-"?-1:1);
    if (!e.key.startsWith("Arrow")) return;
    e.preventDefault();
    cx+=((e.key==="ArrowRight")-(e.key==="ArrowLeft"))*50/size();
    cy+=((e.key==="ArrowDown")-(e.key==="ArrowUp"))*50/size();
    redraw();
  };
  new ResizeObserver(resize).observe(canvas);
  return {
    set, redraw,
    context(layer){background=layer; redraw();},
    lock(value){
      locked=value;
      $("draw").disabled=value;
      for (const el of [...inputs,$("rect"),$("feature"),$("useCurrent"),$("loadFile")]) el.disabled=value;
      mode(!locked && !polygon);
    },
    value(){
      if (polygon) return polygon;
      const box=inputs.map(i=>i.valueAsNumber);
      if (!valid(box)) throw new Error("geometry");
      return box;
    }
  };
}
