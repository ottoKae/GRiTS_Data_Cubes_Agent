"use strict";
function mountViewer(data) {
const $ = id => document.getElementById(id);
const scope = new AbortController();
const views = data.views;
const number = x => x.toLocaleString("en-US", {maximumFractionDigits:3, useGrouping:false});
const count = x => x.toLocaleString("en-US");
const mon = d => Number(d.slice(0,4))*12 + Number(d.slice(5,7))-1;
const firstMonth = mon(data.start);
const month = i => Math.floor(i/12)+"-"+String(i%12+1).padStart(2,"0");
const nameFor = key => key.toUpperCase().replace("LANDSAT","Landsat").replace("."," · ");
const unit = key => data.series[key].unit === "1" ? "" : data.series[key].unit.replace("cm-2 sr-1","cm⁻² sr⁻¹");
const time = stamp => stamp.slice(0,10)+(stamp.slice(11,19) === "00:00:00" && !current?.key.startsWith("era5.") ? "" : " "+stamp.slice(11,19));
const stamp = s => Date.parse(s);
const start = stamp(data.start), end = stamp(data.end_exclusive);
let zh = document.documentElement.lang === "zh";
const t = (en,cn) => zh ? cn : en;
const write = (id,s) => { $(id).textContent = s; };
const node = (parent, tag, text) => {
  const el = document.createElement(tag);
  el.textContent = text;
  parent.appendChild(el);
  return el;
};
let current, index, monthOnly, chartX, hover;
const valid = row => row[1] !== null;
const selected = () => current && monthOnly === undefined ? current.rows[index] : undefined;
const activeMonth = () => monthOnly ?? (current ? mon(current.rows[index][0]) : undefined);
const states = Object.fromEntries(Object.keys(data.series).map(key => [key,new Uint8Array(data.months)]));
for (const v of views) {
  v.times = v.rows.map(row => stamp(row[0]));
  for (const row of v.rows) {
    const i = mon(row[0])-firstMonth;
    states[v.key][i] = Math.max(states[v.key][i],valid(row) ? 2 : 1);
  }
}
function labels() {
  document.documentElement.lang = zh ? "zh" : "en";
  const strings = {
    local:["Offline snapshot","本地快照"], aboutQc:["Coverage & quality","覆盖与质控口径"], lang:["中文","English"], tag:["Synthetic data","模拟数据"],
    mapTitle:["Spatial view","空间分布"], timeline:["Time series","时间序列"],
    valueLabel:["Spatial median","区域中位数"], rateLabel:["Valid share","有效比例"], validLabel:["Valid / selected","有效 / 选中"],
    bad:["Rejected","未通过"], out:["Uncovered","未覆盖"], calendarTitle:["Monthly coverage","逐月覆盖"],
    accepted:["Has a value","有合格值"], failed:["QC only","仅未通过"], missing:["No label","无记录"],
    emptyTitle:["No registered observations yet","项目尚无登记记录"],
    emptyText:["Build from local archives or review a download.","可从本机归档建库，或预览可下载的数据。"],
    emptyNext:["",""]
  };
  for (const [key, pair] of Object.entries(strings)) write(key,t(...pair));
  for (const [key, pair] of Object.entries({
    prev:["Previous observation","上一条观测"],next:["Next observation","下一条观测"],
    variable:["Variable","变量"],partition:["Grid or partition","原生网格或分区"],
    scrub:["Select observation","选择观测"],download:["Export selected series as CSV","导出当前序列为 CSV"],
    map:["Local grid preview, north up","原生网格预览，北向上"],plot:["Observation values. Use arrow keys to navigate.","观测值，使用方向键浏览。"]
  })) {
    $(key).title = t(...pair);
    $(key).setAttribute("aria-label",t(...pair));
  }
  write("title",data.name);
  $("tag").hidden = !data.synthetic;
  write("interval", data.start+" – "+new Date(end-86400000).toISOString().slice(0,10)+" UTC");
  const [w,s,e,n] = data.bounds;
  write("extent", ((w+e)/2).toFixed(4)+"°, "+((s+n)/2).toFixed(4)+"°");
  $("extent").title = t("Bounds · ","范围 · ")+data.bounds.join(", ");
  $("totals").replaceChildren();
  for (const [value,label] of [
    [Object.keys(data.series).length,t("Variables","变量")], [data.months,t("Months","月份")],
    [views.reduce((n,v) => n+v.rows.length,0),t("Records","记录")],
    [views.reduce((n,v) => n+v.rows.filter(valid).length,0),t("Accepted","通过质控")]
  ]) {
    const el = node($("totals"),"div","");
    node(el,"strong",count(value));
    node(el,"small",label);
  }
  const b = data.budget ?? {};
  const held = b.held_bytes ? t(" · held "," · 预留 ")+number(b.held_bytes/1048576)+" MiB" : "";
  write("budget", data.synthetic ? t("Synthetic observations","模拟观测") :
    !b.limit_mib && !b.charged_bytes ? t("Local cube","本机立方体") :
    t("Product transfers · remaining ","产品传输剩余 ")+number(b.remaining_bytes/1048576)+" / "+b.limit_mib+" MiB"+held);
  const recent = data.catalogue;
  write("snapshot",(recent && recent.remote_checked ?
    t("Last preview ","上次预览 ")+recent.checked_utc.slice(0,10)+" · "+recent.jobs_for_review+t(" jobs · "," 项任务 · ")+
    (recent.incomplete_jobs ? recent.incomplete_jobs+t(" incomplete · "," 项未完成检索 · ") : "") : "")+
    t("Created ","生成于 ")+data.created_utc.slice(0,19).replace("T"," ")+" UTC");
  write("caption",t(
    "Each cell covers one UTC label month across all grids. A value requires ≥80% valid centres in one grid. An empty month does not imply a missing acquisition.",
    "各网格按 UTC 标签月汇总。单个网格内有效中心占比达到 80% 才计算中位数。无记录的月份不一定存在漏采。"));
  $("play").disabled = !current || current.rows.length < 2;
  play(false);
  $("download").disabled = !current;
  for (const id of ["layers","metrics","product","plot","when","readout"]) $(id).hidden = !current;
  $("scrub").parentNode.hidden = !current;
  $("empty").hidden = Boolean(current);
  $("variable").replaceChildren();
  for (const key of new Set(views.map(v => v.key))) node($("variable"),"option",nameFor(key)).value = key;
  if (current) options();
  matrix();
  render();
}
function options() {
  play(false);
  $("play").disabled=current.rows.length<2;
  $("variable").value = current.key;
  const select = $("partition");
  select.replaceChildren();
  views.forEach((v,i) => {
    if (v.key !== current.key) return;
    const text = [v.track || v.tile, v.phase, v.processing,v.timeliness,
      v.grid.crs, v.region_id.slice(0,5)+"/"+v.grid_id.slice(0,5), v.synthetic ? t("Synthetic","模拟") : ""
    ].filter(Boolean).join(" · ");
    node(select,"option",text).value = i;
    if (v === current) select.value = i;
  });
  select.hidden = select.options.length < 2;
  $("scrub").max = current.rows.length-1;
  const meta = data.series[current.key];
  const support = {
    month_label:t("Monthly","逐月"), scene_month:t("Per scene","逐景"),
    full_month:t("Monthly composite","月合成"), full_year:t("Annual composite","年合成"),
    day:t("Daily","逐日"), hour:t("Hourly","逐小时")
  };
  const hours = meta.expected_hours ? " · "+count(meta.labelled_hours)+" / "+count(meta.expected_hours)+
    t(" labelled hours"," 小时有记录") : "";
  write("product", [meta.product, unit(current.key), support[meta.support]+hours,
      current.phase, current.track || current.tile].filter(Boolean).join("   /   "));
}
function matrix() {
  const box = $("matrix");
  const last = firstMonth+data.months-1;
  const width = Math.max(box.clientWidth-8,260+data.months*6);
  const step = Math.max(1,Math.ceil(65*data.months/((width-245)*12)));
  box.replaceChildren();
  for (const key of ["",...Object.keys(states)]) {
    const line = node(box,"div","");
    line.className = "matrixRow";
    line.style.minWidth = width+"px";
    if (!key) line.id = "years";
    const label = node(line,key && states[key].some(Boolean) ? "button" : "span",key ? nameFor(key) : "");
    label.style.textAlign = "left";
    if (key) {
      label.dataset.key = key;
      label.onclick = () => { if (states[key].some(Boolean)) change(key); };
    }
    const cells = node(line,"div","");
    let prior = -Infinity;
    for (let m = firstMonth;m <= last;m++) {
      const january = (m % 12 === 0 && m !== firstMonth);
      if (!key) {
        const mark = node(cells,"i","");
        if ((width-266)/data.months>=60) {
          mark.textContent = month(m);
        } else if ((january || m === firstMonth) && (m-prior)>=12*step && (last-m+1)*(width-245)/data.months > 38) {
          mark.textContent = Math.floor(m/12);
          prior = m;
        }
        if (january) mark.className = "year";
      } else {
        const state = states[key][m-firstMonth];
        const cell = node(cells,"button","");
        cell.className = "cell "+["absent","rejected","ok"][state]+(january?" year":"");
        cell.dataset.month = m;
        cell.title = nameFor(key)+" · "+month(m)+" · "+$(["missing","failed","accepted"][state]).textContent;
        cell.setAttribute("aria-label",cell.title);
        cell.onclick = () => change(key,m);
        cell.disabled = !states[key].some(Boolean);
        cell.tabIndex = m===firstMonth ? 0 : -1;
        cell.onkeydown = e => {
          if (!["ArrowLeft","ArrowRight"].includes(e.key)) return;
          e.preventDefault(); e.stopPropagation();
          const next=e.key==="ArrowLeft"?cell.previousElementSibling:cell.nextElementSibling;
          if (next) { cell.tabIndex=-1; next.tabIndex=0; next.focus(); }
        };
      }
    }
    node(line,"span",key ? states[key].filter(x => x===2).length+" / "+data.months : t("Pass / all","合格月"));
  }
}
function change(key,m) {
  const candidates = views.filter(v => v.key === key);
  current = candidates.find(v => v.rows.some(r => mon(r[0])===m && valid(r))) ||
    candidates.find(v => v.rows.some(r => mon(r[0])===m)) || candidates[0];
  options();
  choose(m);
}
function choose(m) {
  const items = current.rows;
  const matches = row => m===undefined || mon(row[0])===m;
  const found = [r=>valid(r)&&r[5],valid,r=>r[5],()=>true].map(f=>items.findLastIndex(r => matches(r) && f(r)));
  const i = found.find(j => j >= 0);
  hover = undefined;
  monthOnly = i===undefined ? m : undefined;
  index = i ?? Math.max(0,items.findLastIndex(r => mon(r[0]) < m));
  render();
}
function move(i) {
  monthOnly = hover = undefined;
  index = Math.max(0,Math.min(current.rows.length-1,i));
  render();
}
function shift(offset) {
  if (monthOnly === undefined) return move(index+offset);
  const i = offset<0 ? current.rows.findLastIndex(r=>mon(r[0])<monthOnly) :
    current.rows.findIndex(r=>mon(r[0])>monthOnly);
  if (i>=0) move(i);
}
function canvas(id) {
  const c = $(id), w=c.clientWidth, h=c.clientHeight;
  const ratio = Math.min(3,window.devicePixelRatio || 1);
  c.width = Math.round(w*ratio);
  c.height = Math.round(h*ratio);
  const ctx = c.getContext("2d");
  ctx.scale(ratio,ratio);
  ctx.font = '12px "Segoe UI",sans-serif';
  ctx.textBaseline = "middle";
  return [ctx,w,h];
}
function line(ctx,x,y,x2,y2,color,width=1) {
  ctx.beginPath();
  ctx.moveTo(x,y); ctx.lineTo(x2,y2);
  ctx.strokeStyle=color; ctx.lineWidth=width; ctx.stroke();
}
function palette() {
  const key = current.key;
  if (key.endsWith(".ndvi")) return ["#0b3770","#246497","#b5bbab","#f1cf81","#add171","#4ab581","#138477","#155052"];
  if (key.startsWith("s1.")) return ["#111f40","#31486d","#5997ac","#97d1cc","#e5f3db"];
  return ["#292b56","#535686","#367f9c","#58bdbb","#fcda88","#fc9e55","#db5d4c"];
}
function pixels(row) {
  const stops = palette();
  const colors = stops.map(hex => [1,3,5].map(pos => parseInt(hex.slice(pos,pos+2),16)));
  const lookup = [[0,0,0],[51,69,85],[128,112,132]];
  for (let i=0;i<253;i++) {
    const x = i*(colors.length-1)/252;
    const a = Math.floor(x), b = Math.ceil(x);
    lookup.push(colors[a].map((v,k) => v+(colors[b][k]-v)*(x-a)));
  }
  const raster = document.createElement("canvas");
  raster.width = current.preview.width;
  raster.height = current.preview.height;
  const ctx = raster.getContext("2d"), image = ctx.createImageData(raster.width,raster.height);
  const bytes = atob(row[5]);
  for (let i=0;i<bytes.length;i++) {
    const code = bytes.charCodeAt(i);
    if (!code) continue;
    image.data.set(lookup[code],4*i);
    image.data[4*i+3]=255;
  }
  ctx.putImageData(image,0,0);
  return raster;
}
function drawMap() {
  const row = selected(), [ctx,w,h] = canvas("map");
  const frame = current?.grid;
  const [x0,y0,x1,y1] = frame ? frame.bounds : data.bounds;
  const geographic = !frame || frame.crs==="EPSG:4326";
  const factor = geographic ? Math.cos((y1+y0)*Math.PI/360) : 1;
  const ratio = factor*(x1-x0)/(y1-y0);
  const width = Math.min(w-18,(h-18)*ratio), height = width/ratio;
  const x=(w-width)/2, y=(h-height)/2;
  for (let a=0;a<w;a+=30) line(ctx,a,0,a,h,"#1c252b");
  for (let b=0;b<h;b+=30) line(ctx,0,b,w,b,"#1c252b");
  if (row?.[5]) {
    ctx.imageSmoothingEnabled=false;
    ctx.drawImage(pixels(row),x,y,width,height);
  }
  ctx.save();
  ctx.beginPath(); ctx.rect(x-.5,y-.5,width+1,height+1); ctx.clip();
  ctx.beginPath();
  for (const ring of current?.outline ?? data.outline) {
    ring.forEach(([u,v],i) => i ? ctx.lineTo(x+u*width,y+v*height) : ctx.moveTo(x+u*width,y+v*height));
    ctx.closePath();
  }
  ctx.lineWidth=1.2;
  ctx.strokeStyle="#bcebf1";
  ctx.stroke();
  if (!row?.[5]) {
    ctx.fillStyle="#25617b60";ctx.fill("evenodd");
  }
  ctx.restore();
  if (!row?.[5]) {
    const msg = !current ? t("Project boundary","项目边界") : row ?
      t("No preview for this observation","该时刻未嵌入地图预览") : t("No label this month","本月无记录");
    const mw=ctx.measureText(msg).width;
    ctx.fillStyle="#0b2030ef";
    ctx.fillRect((w-mw)/2-10,h/2-16,mw+20,32);
    ctx.fillStyle="#c9e1ed"; ctx.textAlign="center"; ctx.fillText(msg,w/2,h/2);
  }
  $("legend").hidden = !row?.[5];
  $("color").hidden = !current?.scale;
  if (!frame) {
    write("grid","WGS84 · EPSG:4326");
    return;
  }
  if (current.scale) {
    const [lo,hi]=current.scale;
    write("low", number(lo));
    write("high", number(hi)+" "+unit(current.key));
    $("ramp").style.background = "linear-gradient(to right,"+palette().join(",")+")";
  }
  const scale = geographic ? Number(frame.step.toPrecision(5))+"°" : number(frame.step)+" m";
  const stride = current.preview.stride;
  const section = frame.scope==="region" ? "" : t(" · grid intersection"," · 格网交集");
  write("grid",frame.crs+" · "+scale+" · "+frame.width+" × "+frame.height+section+
    (stride>1 ? t(" · preview stride "," · 预览步长 ")+stride : ""));
}
function dot(ctx,x,y,r,color) {
  ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fillStyle=color;ctx.fill();
}
function connect(a,b) {
  if (!a || !valid(a) || !valid(b) || a[0]===b[0]) return false;
  const support = data.series[current.key].support;
  if (support==="full_year") return mon(b[0])-mon(a[0])===12;
  if (support==="hour" || support==="day") return (stamp(b[0])-stamp(a[0])) <= (support==="hour"?3600000:86400000);
  return mon(b[0])-mon(a[0])<=1;
}
function drawPlot() {
  if (!current) return;
  const [ctx,w,h]=canvas("plot");
  const rows=current.rows, vals=rows.filter(valid).map(r=>r[1]);
  const left=50, right=w-15, top=17, bottom=h-35;
  const x = utc => left + (right-left)*(utc-start)/(end-start);
  chartX = x;
  let min = vals.length ? vals.reduce((a,b)=>Math.min(a,b)) : 0;
  let max = vals.length ? vals.reduce((a,b)=>Math.max(a,b)) : 1;
  const pad = 0.1*(max-min) || Math.max(.1,Math.abs(max)*.01);
  min-=pad; max+=pad;
  const y = v => bottom-(bottom-top)*(v-min)/(max-min);
  const base = "#2b353d";
  ctx.fillStyle = "#a0acb7";
  ctx.textAlign="right";
  for (let j=0;j<=4;j++) {
    const v=min+(max-min)*j/4;
    line(ctx,left,y(v),right,y(v),base);
    if (vals.length) ctx.fillText(number(Number(v.toPrecision(3))),left-7,y(v),43);
  }
  const span = data.months, available = Math.max(2,Math.floor((right-left)/61));
  let prior = -200;
  ctx.textAlign="left";
  if (span===1) {
    for (let j=0;j<available;j++) {
      const utc=start+j*(end-start)/available;
      ctx.fillText(new Date(utc).toISOString().slice(end-start<available*86400000 ? 11:5,end-start<available*86400000 ? 16:10),x(utc),h-12);
    }
  } else {
    const step = Math.ceil(span/available);
    for (let j=0;j<span;j++) {
      const m = firstMonth+j;
      if (j && (span>24 ? (m%12) : (j%step))) continue;
      const a = x(Math.max(start,stamp(month(m)+"-01")));
      if (a-prior < (span>24 ? 42:55) || right-a < (span>24 ? 23:40)) continue;
      prior = a;
      line(ctx,a,top,a,bottom,base);
      ctx.fillText(span>24 ? String(Math.floor(m/12)) : month(m),a,h-12);
    }
  }
  const xs=current.times.map(x);
  ctx.beginPath();
  for (let i=1;i<rows.length;i++) {
    if (connect(rows[i-1],rows[i])) {
      ctx.moveTo(xs[i-1],y(rows[i-1][1]));
      ctx.lineTo(xs[i],y(rows[i][1]));
    }
  }
  ctx.lineWidth=1.8; ctx.strokeStyle="#3cc59b"; ctx.stroke();
  rows.forEach((row,i)=>{
    if (valid(row)) dot(ctx,xs[i],y(row[1]),rows.length>220?1.4:2.8,"#55d8ae");
    else line(ctx,xs[i],bottom+2,xs[i],bottom+8,"#ffb573",3);
  });
  if (!vals.length) {
    ctx.fillStyle="#ffce96";ctx.textAlign="center";
    ctx.fillText(t("No observations passed QC","没有通过质控的观测"),(left+right)/2,h/2);
  }
  const chosen=selected();
  const x0=chosen?xs[index]:x(Math.max(start,stamp(month(monthOnly)+"-01")));
  line(ctx,x0,top-5,x0,bottom+9,"#8dcfc2");
  if (chosen && valid(chosen)) {
    dot(ctx,x0,y(chosen[1]),6,"#f2fcff");
    dot(ctx,x0,y(chosen[1]),4,"#168b85");
  }
  if (hover !== undefined) {
    const row=rows[hover];
    const a=xs[hover];
    line(ctx,a,top,a,bottom,"#aec8d3");
    const msg = time(row[0])+" · "+(valid(row) ? number(row[1]) : t("QC rejected","未通过质控"));
    const size=ctx.measureText(msg).width;
    const px=Math.min(w-size-19,Math.max(a-size/2-9,0));
    ctx.fillStyle="#303c48";ctx.fillRect(px,1,size+18,25);
    ctx.fillStyle="white";ctx.textAlign="left";ctx.fillText(msg,px+9,13);
  }
}
function share(row) {
  if (!row || !row[4]) return "—";
  const percent=100*row[2]/row[4];
  if (percent>99.9 && percent<100) return ">99.9%";
  if (percent>0 && percent<0.1) return "<0.1%";
  if (percent>79.9 && percent<80) return "<80%";
  return number(Math.round(10*percent)/10)+"%";
}
function render() {
  drawMap();
  if (!current) return;
  const row=selected();
  const label=current.key;
  const selectedMonth=activeMonth();
  const caption = row ? time(row[0])+" UTC" : month(selectedMonth);
  write("date",caption);
  write("mapTitle",nameFor(label)+"  ·  "+caption.slice(0,10));
  write("value",row && valid(row) ? number(row[1]) : "—");
  write("rate",share(row));
  write("valid",row ? count(row[2])+" / "+count(row[4]) : "—");
  write("quality",row ? (valid(row) ? t("Accepted","已通过") : t("Below 80%","低于 80%"))+
    " · "+count(row[3])+t(" covered"," 已覆盖") : t("No record","无记录"));
  $("quality").style.color = row && !valid(row) ? "#ffb573" : "";
  $("scrub").value=index;
  $("scrub").setAttribute("aria-valuetext",caption);
  $("prev").disabled = row ? index===0 : mon(current.rows[0][0])>=selectedMonth;
  $("next").disabled = row ? index===current.rows.length-1 : mon(current.rows.at(-1)[0])<=selectedMonth;
  const n=current.rows.filter(valid).length;
  const viewsCount = current.rows.filter(r=>r[5]).length;
  write("readout",count(n)+" / "+count(current.rows.length)+t(" passed"," 条合格")+
    (viewsCount<current.rows.length ? " · "+count(viewsCount)+t(" previews"," 张预览") : "")+
    (n<current.rows.length ? t(" · Orange ticks: QC failures"," · 橙线标记未通过质控的观测") : ""));
  for (const el of $("matrix").querySelectorAll(".selected,.current")) el.classList.remove("selected","current");
  const line = Array.from($("matrix").querySelectorAll("[data-key]")).find(el=>el.dataset.key===label);
  if (line) {
    line.classList.add("selected");
    const cell=line.parentNode.querySelectorAll(".cell")[selectedMonth-firstMonth];
    if (cell) {
      cell.classList.add("current");
      const parent=$("matrix");
      const rect=parent.getBoundingClientRect(), loc=cell.getBoundingClientRect();
      if (loc.right>rect.right-3 || loc.left<line.getBoundingClientRect().right+6) {
        parent.scrollLeft+=loc.left-rect.left-parent.clientWidth*.62;
      }
    }
  }
  drawPlot();
}
function nearest(event) {
  const target = event.clientX-$("plot").getBoundingClientRect().left;
  let i=0, j=current.rows.length-1;
  while (i<j) {
    const m=(i+j)>>1;
    if (chartX(current.times[m])<target) i=m+1;
    else j=m;
  }
  return i && Math.abs(chartX(current.times[i-1])-target)<Math.abs(chartX(current.times[i])-target) ? i-1:i;
}
function download() {
  const safe = value => {
    const text=String(value??"");
    const guard=typeof value==="string" && /^[=+\-@]/.test(text.trimStart()) ? "'" : "";
    return '"'+guard+text.replaceAll('"','""')+'"';
  };
  const v=current;
  const lines=["stamp,variable,value,unit,valid,covered,total,region_id,grid_id,scope,tile,track,phase,processing,timeliness,synthetic,support,crs,step,step_unit"];
  for (const [date,value,good,covered,total] of v.rows) {
    lines.push([date,v.key,value,data.series[v.key].unit,good,covered,total,v.region_id,v.grid_id,
      v.grid.scope,v.tile,v.track,v.phase,v.processing,v.timeliness,v.synthetic,
      data.series[v.key].support,v.grid.crs,v.grid.step,v.grid.crs==="EPSG:4326"?"degree":"m"].map(safe).join(","));
  }
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob([lines.join("\r\n")+"\r\n"],{type:"text/csv;charset=utf-8"}));
  link.download="grits-"+v.key+"-"+v.grid_id+".csv";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
$("lang").onclick = () => { zh=!zh; labels(); };
$("download").onclick=download;
$("prev").onclick=()=>shift(-1);
$("next").onclick=()=>shift(1);
$("variable").onchange=e=>change(e.target.value);
$("partition").onchange=e=>{current=views[Number(e.target.value)];options();choose();};
$("scrub").oninput=e=>move(Number(e.target.value));
$("plot").onclick=e=>move(nearest(e));
$("plot").onpointermove=e=>{ if (e.pointerType==="mouse") { hover=nearest(e); drawPlot(); } };
$("plot").onpointerleave=()=>{hover=undefined;drawPlot();};
document.addEventListener("keydown",e=>{
  if (!$("workspace").offsetWidth || !current || ["SELECT","INPUT","TEXTAREA"].includes(e.target.tagName) || e.metaKey || e.altKey || e.ctrlKey) return;
  if (e.key==="ArrowLeft" || e.key==="ArrowRight") {
    e.preventDefault();
    shift(e.key==="ArrowLeft" ? -1 : 1);
  }
},{signal:scope.signal});
let timer;
function play(enable) {
  clearInterval(timer);
  timer = enable ? setInterval(() => {
    if (index === current.rows.length-1) play(false);
    else move(index+1);
  },700) : null;
  write("play",timer ? "Ⅱ" : "▶");
  $("play").setAttribute("aria-pressed",String(Boolean(timer)));
  $("play").title=timer ? t("Pause","暂停") : t("Play observations","播放观测");
  $("play").setAttribute("aria-label",$("play").title);
}
$("play").onclick=()=>{
  if (!timer && index===current.rows.length-1) move(0);
  play(!timer);
};
const observer=new ResizeObserver(()=>{
  if (!$("workspace").offsetWidth) return play(false);
  matrix(); render();
});
observer.observe($("workspace"));
if (views.length) {
  current=views.find(v=>v.key==="s2.ndvi" && v.rows.some(valid)) || views.find(v=>v.rows.some(valid)) || views[0];
  index=0;
}
labels();
if (current) choose();
return {
  background(){
    const row=selected();
    if (!row?.[5] || current.synthetic || data.synthetic) return null;
    return {raster:pixels(row), corners:current.corners, name:nameFor(current.key)+" · "+row[0].slice(0,10)};
  },
  dispose(){clearInterval(timer);observer.disconnect();scope.abort();},
  language(cn){ zh=cn; labels(); }
};
}
