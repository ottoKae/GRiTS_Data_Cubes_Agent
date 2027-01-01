"use strict";

const $ = id => document.getElementById(id);
let zh = document.documentElement.lang === "zh";
const t = (en,cn) => zh ? cn : en;
const write = (id,value) => { $(id).textContent=value; };
const show = (id,active) => { $(id).hidden=!active; };
const node = (parent,tag,text,cls="") => {
  const el=document.createElement(tag);
  el.textContent=text;
  el.className=cls;
  parent.appendChild(el);
  return el;
};
const day=(s,offset=0)=>new Date(Date.parse(s)+offset*86400000).toISOString().slice(0,10);
const range = item => item.start+" – "+day(item.end,-1);
const sourceNames = {s1:"S1",s2:"S2",landsat:"Landsat",hls:"HLS",ntl:"NTL",s3:"S3",era5:"ERA5",scl:"SCL"};
const sourcesOf = variables => [...new Set(variables.map(k=>k.split(".")[0]))];
const names = variables => sourcesOf(variables).map(k=>sourceNames[k]).join(" · ");
const mib = bytes => Number((bytes/1048576).toFixed(3)).toLocaleString("en-US")+" MiB";
const sizeOf = bytes => bytes==null ? t("By range","分块读取") : mib(bytes);
const token=location.hash.slice(1) || sessionStorage.getItem("session");
if (location.hash) {
  history.replaceState(null,"","/");
  sessionStorage.setItem("session",token);
  sessionStorage.removeItem("work");
}
let catalog, item, viewer, currentData, currentJob, mode="plan", archives=[], preview, completed;
let dirty=false;
let selected=new Set(["s2.ndvi"]), version=0, geoData;
const available = () => catalog?.items || [];
const isMobile = () => matchMedia("(max-width:1010px)").matches;
const errors={
  session:["Reopen the session link from your terminal.","请从启动窗口重新打开会话链接。"],
  network:["Reconnect to the local Explorer service.","请检查本机 Explorer 是否正在运行。"],
  failed:["Check the local project, selected dates and provider settings.","请检查本地项目、日期与数据源配置。"],
  view:["This cube could not be verified. Refresh the library.","立方体验证失败，请刷新本机目录。"],
  download:["Transfer stopped. Check the project and its remaining budget before retrying.","下载已停止。请检查项目与剩余额度后再试。"],
  dependency:["Install the required reader extras.","请先安装对应的数据读取组件。"],
  disabled:["Tool setup is disabled for this session.","本次会话未启用工具安装。"],
  form:["Check the project name, dates, variables and tile.","请检查项目名称、日期、变量和格网编号。"],
  geometry:["Use a WGS84 rectangle or polygon. Split dateline crossings.","请输入有效的 WGS84 范围或多边形，跨日期变更线区域请拆分。"],
  readonly:["Choose a writable project.","请选择可写项目。"],
  picker:["Use --catalog-root to add a directory on this machine.","可通过 --catalog-root 指定本机目录。"],
  changed:["Refresh the library and select again.","目录内容已变动，请刷新后重新选择。"],
  busy:["Another task is running.","已有任务在运行。"],
  expired:["Refresh the preview before downloading.","请重新查询目录后再下载。"],
  folder:["Choose an existing local folder.","请选择已有的本机目录。"],
  size:["Choose a GeoJSON file under 32 MiB.","请选择 32 MiB 以内的 GeoJSON 文件。"],
  large:["Use a smaller area or shorter time range. Use Project for large batches.","请缩小选区或缩短日期范围。大批量处理可使用 Project。"],
  limit:["Check the transfer limit.","请检查本次额度。"],
  selection:["Select at least one job.","请至少选择一个任务。"],
  companion:["For S2, select a matching SCL archive.","S2 需要配套的 SCL 归档。"],
  archive:["Choose a compatible native archive.","请选择兼容的原生归档。"],
  monthly:["Select whole calendar months for S1 or HLS.","S1 或 HLS 需要选择完整自然月。"],
  variables:["Choose at least one variable.","请至少选择一个变量。"],
  install:["Check the provider installation in the terminal.","请在启动窗口检查工具安装状态。"]
};
function fail(e,fallback) {
  const key=e.message==="failed" && fallback ? fallback : e.message;
  write("reason",t(...(errors[key]||errors.failed)));
  show("message",true);
}
$("dismiss").onclick=()=>show("message",false);
async function api(action,args={}) {
  if (!token) throw new Error("session");
  let response;
  try {
    response=await fetch("/api/"+action,{method:"POST", headers:{"Content-Type":"application/json",
      "X-GRiTS-Session":token}, body:JSON.stringify(args)});
  } catch {throw new Error("network");}
  const result=await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
function ask(title,text,ok,fn) {
  write("confirmTitle",title); write("decision",text); write("proceed",ok);
  $("proceed").onclick=()=>{$("confirm").close();fn();};
  $("confirm").showModal();
}
$("cancel").onclick=()=>$("confirm").close();

function localPage(local) {
  show("collection",local); show("transfer",!local);
  $("browse").setAttribute("aria-pressed",String(local));
  $("acquire").setAttribute("aria-pressed",String(!local));
  if (local) $("osm").checked=false;
  if (!local && !preview && !currentJob && !completed) {
    picker.context(viewer?.background() || null);
    if (!dirty && viewer && !currentData.synthetic) picker.set(currentData.bounds);
  }
  window.scrollTo(0,0);
}
function list() {
  const query=$("filter").value.toLowerCase().trim();
  const visible=available().filter(i=>[i.name,i.start,i.end,...i.variables].join(" ").toLowerCase().includes(query));
  write("itemCount",visible.length);
  const box=$("items"); box.replaceChildren();
  for (const [kind,en,cn] of [["project","Projects","项目"],["region","Regions","已登记区域"],
      ["point","Points","点位"],["archive","Native archives","原生归档"]]) {
    const rows=visible.filter(i=>i.kind===kind);
    if (!rows.length) continue;
    node(box,"h3",t(en,cn));
    for (const entry of rows) {
      const b=node(box,"button","");
      b.dataset.item=entry.id;
      b.setAttribute("aria-current",String(entry.id===item?.id));
      if (entry.synthetic) node(b,"em",t("Demo","模拟"));
      const title=kind==="point" ? sourceNames[entry.source]+" · "+entry.point.lon+"°, "+entry.point.lat+"°" : entry.name;
      node(b,"strong",title);
      const subtitle=kind==="archive" ? entry.variables.join(" · ") || "SCL" : range(entry);
      node(b,"small",subtitle);
      if (kind!=="archive" && kind!=="point") node(b,"small",names(entry.variables));
      b.title=title+" · "+subtitle+" · "+entry.variables.join(", ");
      b.onclick=()=>openItem(entry);
    }
  }
  if (!visible.length) node(box,"p",t("No results","暂无条目"),"note");
  show("skipped",catalog.skipped>0);
  write("skipped",catalog.skipped+t(" unreadable inputs"," 项无法读取"));
}
function archivePanel(entry) {
  const box=node($("view"),"section","","panel");
  node(box,"h2",entry.name);
  const source=entry.source==="scl" ? "s2" : entry.source;
  const candidates=available().filter(i=>i.kind==="archive" && i.source===(source==="s2"?"scl":source));
  const primary=entry.source==="scl" ? available().filter(i=>i.kind==="archive" && i.source==="s2") : [entry];
  node(box,"p",t("Build a local subset for the area and dates you choose.","按选区与日期提取本地子集。"),"note");
  const select=(rows,label)=>{
    const wrap=node(box,"label",label);
    const el=node(wrap,"select","");
    rows.forEach(i=>node(el,"option",i.name).value=i.id);
    return el;
  };
  const data=select(primary,sourceNames[source]);
  const quality=source==="s2" ? select(candidates,"SCL") : null;
  if (entry.source==="scl") quality.value=entry.id;
  node(box,"p",primary.map(i=>i.variables.join(" · ")).join(", "),"note");
  const grids=currentData?.grids||[];
  const dates=node(box,"div","");
  if (grids.length) {
    node(dates,"p",t("Catalogue range · UTC","目录时段 · UTC"),"note");
    const table=node(dates,"table",""), head=node(table,"tr","");
    for (const heading of [t("Grid or track","格网或轨道"),t("From","起始日"),t("Through","截至日"),t("Entries","目录条数")])
      node(head,"th",heading);
    grids.forEach((grid,index)=>{
      const row=node(table,"tr","");
      const label=node(node(row,"td",""),"label","","switch");
      const radio=node(label,"input","");
      radio.type="radio"; radio.name="slot"; radio.value=index; radio.checked=index===0;
      node(label,"span",grid.label);
      for (const value of [grid.start,grid.last,grid.count]) node(row,"td",value);
    });
  }
  const btn=node(box,"button",t("Choose area & dates","选择区域与日期"),"primary");
  if (!primary.length || (quality && !candidates.length)) {
    btn.disabled=true;
    node(box,"p",t(...errors.companion));
  }
  btn.onclick=()=>{
    if (currentJob) return fail(new Error("busy"));
    const input=primary.find(i=>i.id===data.value);
    reset("build");
    archives=[input,...(quality?[candidates.find(i=>i.id===quality.value)]:[])];
    selected=new Set(input.variables); $("projectName").value=input.name.slice(0,128);
    const grid=grids[dates.querySelector("input:checked")?.value];
    $("tile").value=grid?.tile||"";
    $("track").value=grid?.track||"";
    if (grid) {
      $("since").value=grid.start; $("until").value=grid.last;
      if (grid.bounds) {
        try {
          const [w,s,e,n]=grid.bounds;
          dirty=true;
          picker.set([w,s,e,n]);
          if (e-w>.16||n-s>.16)
            write("fileNote",t("Grid extent shown. Draw a smaller area to build.","当前为格网范围。框选较小区域即可建库。"));
        } catch { fail(new Error("geometry")); }
      }
    }
    sourceList(); localPage(false);
  };
}
function pointPanel(data) {
  const box=node($("view"),"section","","panel");
  node(box,"h2",t("Native point","原生点位")+" · "+data.point.lon+"°, "+data.point.lat+"°");
  for (const [key,info] of Object.entries(data.observations)) {
    node(box,"p",[key,info.unit,info.support].join(" · "));
    const table=node(box,"table","");
    const head=node(table,"tr","");
    for (const col of ["UTC",t("Value","观测值"),t("Valid / total","合格 / 总数")]) node(head,"th",col);
    for (const [date,val,valid,total] of info.rows) {
      const row=node(table,"tr","");
      node(row,"td",date); node(row,"td",val==null?"—":Number(val.toPrecision(7))); node(row,"td",valid+" / "+total);
    }
  }
}
async function openItem(entry) {
  const stamp=++version;
  if (viewer) viewer.dispose();
  viewer=currentData=null;
  $("view").replaceChildren();
  item=entry;
  list();
  show("message",false);
  show("blank",!item); show("loading",Boolean(item));
  show("reuse",false); show("gaps",false); show("useCurrent",false);
  write("location",t("Library","本机目录"));
  if (!item) return;
  if (isMobile()) $("collection").classList.add("fold");
  try {
    const data=await api("view",{key:entry.id});
    if (stamp!==version) return;
    currentData=data;
    if (entry.kind==="archive") return archivePanel(entry);
    if (entry.kind==="point") return pointPanel(data);
    $("view").appendChild($("viewer").content.cloneNode(true));
    viewer=mountViewer(data);
    show("useCurrent",!data.synthetic);
    show("reuse",!data.synthetic);
    show("gaps",entry.writable && !data.synthetic && data.budget?.remaining_bytes>=1048576);
  } catch(e) {
    if (stamp===version) {
      if (entry.kind==="archive") archivePanel(entry);
      fail(e,"view");
    }
  } finally {
    if (stamp===version) show("loading",false);
  }
}
async function refresh(pick=false,select=null,reload=true) {
  $("refresh").disabled=$("pick").disabled=$("folder").disabled=$("openFolder").disabled=true;
  try {
    const before=new Set(available().map(i=>i.id));
    catalog=await api(pick?"pick":"catalog");
    list();
    if (!currentJob && !preview) sourceList();
    if (!reload) return;
    const entry=available().find(i=>i.id===select) || (pick && available().find(i=>!before.has(i.id))) ||
      available().find(i=>i.id===item?.id) ||
      available().find(i=>i.kind==="project" && !i.synthetic) || available()[0];
    await openItem(entry);
  } catch(e) {show("loading",false); fail(e);}
  finally {$("refresh").disabled=$("pick").disabled=$("folder").disabled=$("openFolder").disabled=false;}
}
$("filter").oninput=list;
$("refresh").onclick=()=>refresh();
$("folder").onclick=$("pick").onclick=$("openFolder").onclick=()=>refresh(true);
$("toggleShelf").onclick=()=>$("collection").classList.toggle("fold");
$("browse").onclick=()=>localPage(true);
$("acquire").onclick=$("startDownload").onclick=()=>localPage(false);
$("demo").onclick=()=>run("demo",{});

const picker=areaPicker(t,()=>{dirty=true;geoData=null;write("fileNote","");});
function missingReader(s) {
  const extra=mode==="build" && ["s1","s2"].includes(s) ? "native" : s;
  return (mode==="build" || ["s3","ntl"].includes(s)) && catalog.missing_readers.includes(extra) ? extra : null;
}
function explainSelection() {
  const sources=sourcesOf([...selected]);
  const monthly=sources.some(k=>["s1","hls"].includes(k));
  show("months",mode==="plan" && monthly);
  show("gridOptions",sources.some(k=>["s1","s2","hls","landsat"].includes(k)));
  $("track").parentNode.hidden=!sources.includes("s1");
  write("chosen",[...selected].map(k=>k.split(".")[1].toUpperCase()).filter((v,i,a)=>a.indexOf(v)===i).join(" · "));
  const box=$("requirements");
  const expanded=box.querySelector("details")?.open;
  box.replaceChildren();
  const missing=sources.map(missingReader).filter(Boolean);
  $("search").disabled=mode==="build" && Boolean(missing.length);
  if (missing.length) {
    node(box,"div",t("Reader extras needed · ","需安装读取扩展 · ")+"["+missing.join(", ")+"]");
  }
  if (mode==="plan") {
    if (sources.some(k=>["s1","hls","ntl"].includes(k))) {
      node(box,"div",t("Earthdata Login · local netrc","Earthdata Login · 本机 netrc"));
    }
    const pending=catalog.providers.filter(p=>sources.includes(p.id) && p.state!=="current");
    let group=box;
    if (pending.length>1) {
      group=node(box,"details","");
      node(group,"summary",t("Provider setup","准备下载工具")+" · "+pending.length);
      group.open=expanded || Boolean(preview);
    }
    for (const p of pending) {
      const s=p.id;
      const row=node(group,"div",sourceNames[s]+" "+p.version+" · ");
      if (catalog.allow_install && p.state!=="incomplete") {
        const btn=node(row,"button",t("Set up","准备工具"));
        btn.type="button";
        btn.disabled=Boolean(currentJob);
        btn.onclick=()=>ask(t("Set up a local provider","准备本机下载工具"),
          sourceNames[s]+" · "+p.version+"\n"+p.target+"\n"+
          t("Install this pinned version and its dependencies in a separate environment. Software traffic is outside the product limit.",
          "将在本机独立环境安装此固定版本和依赖。软件流量单独计算。"),
          t("Install","确认安装"),()=>run("install",{source:s,revision:p.target.split("+")[0]}));
      } else node(row,"code",p.state==="incomplete" ? "grits update "+s : "grits install "+s+" --apply");
    }
  }
  if (mode==="plan") {
    const existing=preview && available().some(i=>i.id===preview.item.id);
    write("jobTitle",existing?t("Project gaps","项目缺口"):t("New download","新建下载"));
  }
  write("destination",t("Library · ","本机目录 · ")+catalog.destination+(preview?.item.directory?" / "+preview.item.directory:""));
}
function sourceList() {
  if (!catalog) return;
  const controls=$("sources"), list=$("variables");
  controls.replaceChildren(); list.replaceChildren();
  for (const [s,name] of Object.entries(sourceNames)) {
    if (s==="scl" || (mode==="build" && archives[0]?.source!==s)) continue;
    const active=sourcesOf([...selected]).includes(s);
    const b=node(controls,"button",name);
    b.type="button"; b.dataset.source=s;
    b.setAttribute("aria-pressed",String(active));
    b.title=catalog.variables[catalog.defaults[s][0]][0];
    b.disabled=mode==="build";
    b.onclick=()=>{
      if (active) selected=new Set([...selected].filter(k=>k.split(".")[0]!==s));
      else catalog.defaults[s].forEach(k=>selected.add(k));
      sourceList();
    };
    if (!active && mode!=="build") continue;
    const keys=mode==="build"?archives[0].variables:Object.keys(catalog.variables).filter(k=>k.startsWith(s+"."));
    for (const k of keys) {
      const label=node(list,"label","","switch");
      const check=node(label,"input","");
      check.type="checkbox"; check.checked=selected.has(k);
      check.onchange=()=>{
        if (check.checked) selected.add(k); else selected.delete(k);
        if (mode==="plan" && !sourcesOf([...selected]).includes(s)) sourceList();
        else explainSelection();
      };
      node(label,"span",k);
      label.title=catalog.variables[k].join(" · ");
    }
  }
  explainSelection();
}
$("variablesToggle").onclick=()=>$("variables").hidden=!$("variables").hidden;
function lock(editing) {
  $("fields").disabled=!editing;
  picker.lock(!editing);
  show("search",editing); show("newDownload",editing && mode==="build");
  $("back").disabled=Boolean(currentJob);
}
function reset(next="plan") {
  if (currentJob) return;
  $("transfer").classList.remove("resume");
  mode=next; preview=completed=null; dirty=false;write("fileNote",""); archives=[];
  for (const id of ["status","checkout","review","again","openResult","message"]) show(id,false);
  show("request",true);
  show("ceiling",next==="plan"); $("cap").required=next==="plan";
  lock(true);
  if (next==="plan") {
    selected=new Set(["s2.ndvi"]);
    $("projectName").value=t("My cube","我的立方体");
    $("tile").value=$("track").value="";
    sourceList();
  }
  labels();
}
async function reuse() {
  if (currentJob || !item || !viewer) return;
  const chosen=item;
  try {
    const area=await api("boundary",{key:chosen.id});
    if (chosen!==item) return;
    reset();
    $("projectName").value=chosen.name.slice(0,110)+" · "+t("New","新项目");
    $("feature").hidden=true; geoData=null;
    dirty=true; picker.set(area,chosen.name);
    localPage(false);
    explainSelection();
  } catch(e) {fail(e);}
}
$("reuse").onclick=$("useCurrent").onclick=reuse;
$("loadFile").onclick=()=>$("geoFile").click();
function feature() {
  if (!geoData) return;
  const index=$("feature").value;
  const data=index==="" ? geoData : {...geoData,features:[geoData.features[Number(index)]]};
  picker.set(data,$("fileName").textContent);
  dirty=true;
}
$("geoFile").onchange=async e=>{
  const file=e.target.files[0]; if (!file) return;
  e.target.value="";
  try {
    if (file.size>32*1048576) throw new Error("size");
    const body=JSON.parse(await file.text());
    if (currentJob || preview || completed) return;
    if (Array.isArray(body)) throw new Error("geometry");
    picker.set(body,file.name);
    const select=$("feature");
    select.replaceChildren();
    node(select,"option",t("All polygons","全部多边形")).value="";
    if (body.type==="FeatureCollection") body.features.forEach((f,i)=>{
      const keys=f.properties || {};
      const label=keys.name??keys.NAME??keys.NAME_1??keys.adcode??f.id??i+1;
      node(select,"option",String(label).slice(0,90)).value=String(i);
    });
    show("feature",select.options.length>2);
    geoData=body; dirty=true; write("fileNote","");
    show("message",false);
  } catch(err) {fail(new Error(err.message==="size"?"size":"geometry"));}
};
$("feature").onchange=()=>{try{feature();}catch{fail(new Error("geometry"));}};
function params() {
  const start=$("since").value, end=day($("until").value,1);
  if (start>=end || end.length!==10) throw new Error("form");
  if (!selected.size) throw new Error("variables");
  const keys=[...selected];
  if (mode==="plan" && sourcesOf(keys).some(s=>s==="s1"||s==="hls") &&
    (!start.endsWith("-01")||!end.endsWith("-01"))) throw new Error("monthly");
  const opts={name:$("projectName").value.trim(),area:picker.value(),start,end,
    variables:keys,budget_mib:mode==="plan"?$("cap").valueAsNumber:0};
  if (!$("gridOptions").hidden && $("tile").value) opts.tile=$("tile").value.trim().toUpperCase();
  if (sourcesOf(keys).includes("s1") && $("track").value) opts.track=$("track").value.trim().toUpperCase();
  return opts;
}
$("request").onsubmit=e=>{
  e.preventDefault();
  try {
    const args={params:params()};
    if (mode==="build") args.archives=archives.map(i=>i.id);
    run(mode,args);
  } catch(err) {fail(err);}
};
$("gaps").onclick=async ()=>{
  if (currentJob || !item) return;
  const chosen=item;
  try {
    const area=await api("boundary",{key:chosen.id});
    if (chosen!==item) return;
    reset();
    $("feature").hidden=true; geoData=null;
    dirty=true; picker.set(area,chosen.name);
    selected=new Set(chosen.variables);
    $("projectName").value=chosen.name;
    $("since").value=chosen.start; $("until").value=day(chosen.end,-1);
    $("cap").value=currentData.budget.limit_mib;
    $("tile").value=chosen.tile||""; $("track").value=chosen.track||"";
    sourceList(); localPage(false);
    run("plan",{key:chosen.id});
  } catch(e) {fail(e);}
};

const messages={
  no_matches:["No matches","无匹配数据"],incomplete:["Catalogue incomplete","目录未查全"],
  select_tile:["Choose a tile","请选择格网"],select_track:["Choose an orbit","请选择轨道"],
  review_partial_month:["Select a full month","请选择整月"],
  whole_months_required_for_download:["Choose whole months","请按整月选择"],
  review_spatial_coverage:["Check the local spatial coverage","请检查本机空间覆盖"],
  no_centres:["No cell centres inside area","选区内没有格网中心"],
  check_sizes:["Size unavailable","缺少文件大小"],review_source_coverage:["Check coverage","请检查数据覆盖"]
};
function selection() {
  const keys=Array.from($("jobs").querySelectorAll("input:checked"),i=>i.value);
  return preview.jobs.filter(j=>keys.includes(j.job_id));
}
function checkout() {
  const jobs=selection();
  const left=preview.budget.remaining_bytes;
  const minimum=jobs.reduce((n,j)=>n+Math.max(1,j.minimum_mib||1),0);
  $("max").max=Math.floor(left/1048576);
  $("max").min=Math.max(1,minimum);
  const missing=jobs.some(j=>missingReader(j.source)||catalog.providers.find(p=>p.id===j.source)?.state!=="current");
  $("order").disabled=Boolean(currentJob)||!jobs.length||!$("max").validity.valid||missing;
  write("selectedJobs",jobs.length+t(" selected"," 项已选"));
  const estimated=jobs.every(j=>j.estimated_bytes!=null)?jobs.reduce((n,j)=>n+j.estimated_bytes,0):null;
  write("estimate",estimated===null?t("Size varies by block","按实际分块计量"):t("Estimated ","预计 ")+mib(estimated));
  write("remaining",t("Project balance ","项目剩余 ")+mib(left)+
    (missing?t(" · Set up the provider first"," · 请先准备下载工具"):minimum>1?t(" · Minimum "," · 至少 ")+minimum+" MiB":""));
}
function review(result,preserve=false) {
  const checked=preserve?selection().map(j=>j.job_id):[];
  preview=result;
  show("review",true); show("checkout",result.jobs.some(job=>job.job_id));
  write("checked",result.checked.slice(0,19).replace("T"," ")+" UTC · "+result.jobs.length+t(" results"," 条结果"));
  const box=$("jobs");
  box.replaceChildren();
  for (const j of result.jobs) {
    const row=node(box,"label","");
    const mark=node(row,"input","");
    mark.type="checkbox"; mark.disabled=!j.job_id;
    mark.value=j.job_id||"";
    mark.checked=Boolean(j.job_id) && (!preserve || checked.includes(j.job_id));
    mark.onchange=checkout;
    const meta=node(row,"div","");
    node(meta,"strong",[j.product,j.track||j.tile,j.source_grid?.join(", ")].filter(Boolean).join(" · "));
    node(meta,"small",j.start+" – "+day(j.end_exclusive,-1)+" UTC");
    const details=node(meta,"details","");
    node(details,"summary",j.variables.join(", "));
    const scope=j.subset_bounds||j.bounds;
    if (scope) node(details,"small","WGS84 · "+scope.map(n=>Number(n.toFixed(6))).join(", "));
    if (j.catalogue) node(details,"small",j.catalogue);
    if (j.orbits?.length) node(details,"small",j.orbits.join(", "));
    if (j.requires) node(details,"small",j.requires);
    if (j.job_id) node(details,"small","ID · "+j.job_id);
    const state=messages[j.next]||messages[j.status];
    const right=node(row,"span","","estimate");
    node(right,"span",state?t(...state):j.candidates+t(" candidates"," 个候选"));
    if (j.job_id) node(right,"small",sizeOf(j.estimated_bytes));
    if (j.next==="select_tile" || j.next==="select_track") {
      const fix=node(right,"button",t("Set grid","指定格网"),"subtle");
      fix.type="button";
      fix.onclick=e=>{
        e.preventDefault();
        if (currentJob) return;
        $("back").click();
        $("gridOptions").open=true;
        if (j.tile) $("tile").value=j.tile;
        if (j.orbits?.length===1 && j.tile) $("track").value=j.tile+"_"+j.orbits[0];
        $("tracks").replaceChildren();
        for (const orbit of j.orbits||[]) node($("tracks"),"option","").value=($("tile").value||"")+"_"+orbit;
        $(j.next==="select_tile"?"tile":"track").focus();
      };
    }
  }
  const notes=result.notes.filter(key=>messages[key]).map(key=>t(...messages[key]));
  if (!result.jobs.length && !notes.length) notes.push(t("No open download windows.","本次没有可下载的窗口。"));
  write("notes",notes.join(" · "));
  if (!preserve) $("max").value=Math.floor(result.budget.remaining_bytes/1048576);
  checkout();
}
$("max").oninput=checkout;
$("back").onclick=()=>{
  preview=null;
  show("review",false); show("checkout",false); show("status",false);
  lock(true); explainSelection();
  window.scrollTo(0,0);
};
$("order").onclick=()=>{
  if (currentJob || !preview || !selection().length || !$("max").reportValidity()) return;
  const cap=$("max").valueAsNumber;
  const ids=selection().map(j=>j.job_id);
  const ticket=preview.ticket;
  const body=[preview.item.name,range(preview.item)+" UTC",
    [...new Set(selection().map(j=>j.product))].join(" · "),
    ids.length+t(" jobs, up to "," 项任务，合计上限 ")+cap+" MiB",
    t("Covers product bytes. Metadata and connection overhead are separate.","额度计入产品数据。目录查询和连接开销另计。")];
  ask(t("Confirm download","确认下载"),body.join("\n"),t("Download & build","下载并建库"),
    ()=>run("download",{ticket,jobs:ids,cap}));
};
$("newDownload").onclick=$("again").onclick=()=>reset();
$("openResult").onclick=()=>{
  const entry=completed.item;
  reset(); $("filter").value="";
  localPage(true); openItem(entry);
};
const stages={
  demo:["Building the demo","生成模拟数据"],plan:["Searching catalogues","查询目录"],
  install:["Setting up provider","准备工具"],build:["Reading local archives","读取本机归档"],
  download:["Downloading and registering","下载并登记"]
};
$("stop").onclick=async()=>{
  try {
    const work=JSON.parse(sessionStorage.getItem("work"));
    if (work) await api("stop",{id:work.id});
    $("stop").disabled=true;
  } catch(err){fail(err);}
};
function running(action,seconds=0,poll={}) {
  show("status",true); show("spinner",true); show("openResult",false); show("again",false);
  write("resultTitle",t(...stages[action]));
  const a=poll.activity;
  show("stop",Boolean(a && a.done+1<a.total));
  $("stop").disabled=Boolean(poll.stopping);
  const info=a ? [sourceNames[a.source],(a.done+1)+" / "+a.total,mib(a.charged_bytes)+t(" charged"," 已计入额度")] : [];
  write("resultInfo",[...info,seconds+" s"].join(" · "));
}
function resultInfo(result) {
  completed=result;
  show("stop",false);
  if (result.stopped) {
    show("request",false); show("review",false); show("checkout",false);
    show("spinner",false);show("openResult",true);show("again",true);
    write("resultTitle",t("Transfer stopped","下载已停止"));
    write("resultInfo",[result.item.name,t("Charged or held ","计入或预留 ")+mib(result.budget.charged_bytes),
      t("Remaining ","剩余 ")+mib(result.budget.remaining_bytes),
      t("Check project receipts before retrying.","重试前请检查项目回执。")].join("\n"));
    return;
  }
  const count=result.jobs ? result.jobs.reduce((n,j)=>n+j.records,0) : result.records;
  const text=result.jobs?[mib(result.charged_bytes)+t(" charged"," 已计入额度"),
    t("Remaining ","剩余 ")+mib(result.budget.remaining_bytes)]:[];
  text.unshift(result.item.name+" · "+count+t(" records"," 条记录"));
  show("request",false); show("review",false); show("checkout",false);
  show("spinner",false); show("openResult",true); show("again",true);
  write("resultTitle",count?t("Cube registered","立方体已登记"):t("No new records","没有新增记录"));
  write("resultInfo",text.join("\n"));
}
async function run(action,args,restore=null) {
  if (currentJob) return fail(new Error("busy"));
  currentJob=action;
  $("reuse").disabled=$("gaps").disabled=true;
  show("message",false); show("active",true);
  if (action==="demo") {show("blank",false);show("loading",true);}
  else {
    // A reloaded tab knows the job ID, but its form still contains defaults.
    $("transfer").classList.toggle("resume",Boolean(restore));
    lock(false); show("checkout",false); running(action);
    for (const el of $("jobs").querySelectorAll("input")) el.disabled=true;
    for (const el of $("requirements").querySelectorAll("button")) el.disabled=true;
  }
  try {
    const task=restore||await api(action,args);
    sessionStorage.setItem("work",JSON.stringify(task));
    let poll;
    do {
      await new Promise(resolve=>setTimeout(resolve,poll?700:150));
      poll=await api("progress",{id:task.id});
      if (action!=="demo") running(action,poll.elapsed,poll);
    } while (!("result" in poll));
    const result=poll.result;
    sessionStorage.removeItem("work");
    if (action==="demo") {
      $("filter").value="";
      await refresh(false,result.id);
      return;
    }
    await refresh(false,null,false);
    currentJob=null;
    if (action==="plan" || action==="install") $("transfer").classList.remove("resume");
    if (action==="plan") {
      if (restore) {
        const entry=result.item;
        picker.set(result.area,entry.name);
        selected=new Set(entry.variables);
        $("projectName").value=entry.name; $("since").value=entry.start; $("until").value=day(entry.end,-1);
        $("tile").value=entry.tile||""; $("track").value=entry.track||"";
        $("cap").value=result.budget.limit_mib; sourceList();
      }
      show("status",false);
      review(result);
      lock(false); explainSelection();
      if (!$("transfer").hidden) $("review").scrollIntoView({block:"nearest"});
    } else if (action==="install") {
      show("status",false); lock(!preview); explainSelection();
      if (preview) review(preview,true);
    } else {
      resultInfo(result);
    }
  } catch(err) {
    if (err.message!=="network") sessionStorage.removeItem("work");
    if (action!=="demo") await refresh(false,null,false);
    currentJob=null;
    if (action==="demo") {show("blank",true);show("loading",false);}
    else {
      $("transfer").classList.remove("resume");
      show("status",false);
      if (action==="install" && preview) {review(preview,true);lock(false);}
      else {preview=null; show("review",false);show("checkout",false);lock(true);}
      explainSelection();
    }
    fail(err,action);
  } finally {
    currentJob=null; show("active",false);
    $("reuse").disabled=$("gaps").disabled=false;
  }
}
function labels() {
  document.documentElement.lang=zh?"zh":"en";
  for (const el of document.querySelectorAll("[data-zh]")) {
    if (!el.dataset.en) el.dataset.en=el.textContent;
    el.textContent=t(el.dataset.en,el.dataset.zh);
  }
  write("language",t("中文","English"));
  for (const [id,pair] of Object.entries({
    filter:["Filter cubes, sources or dates","搜索名称、数据源、日期"],refresh:["Refresh","刷新"],
    pick:["Add a local folder","添加本机目录"],toggleShelf:["Toggle library","展开或收起目录"],
    plus:["Zoom in","放大"],minus:["Zoom out","缩小"],fit:["Fit area","缩放至选区"],
    dismiss:["Dismiss","关闭"],feature:["Administrative area","行政区"],
    osm:["Request visible map tiles from OpenStreetMap","向 OpenStreetMap 请求当前视野的地图瓦片"],
    areaMap:["Draw a rectangle, or pan and zoom","框选矩形或平移缩放"]
  })) {$(id).title=t(...pair);$(id).setAttribute("aria-label",t(...pair));}
  $("filter").placeholder=$("filter").title;
  $("cap").placeholder=t("Set a limit","请设置上限");
  write("location",t("Library","本机目录"));
  if (mode==="build") {
    write("jobTitle",t("Local subset","本地子集")); write("search",t("Build offline","离线建库"));
  }
  if (catalog) {
    list(); explainSelection();
    if (viewer) viewer.language(zh);
    else if (item?.kind==="point" && currentData) {$("view").replaceChildren();pointPanel(currentData);}
    else if (item?.kind==="archive") {$("view").replaceChildren();archivePanel(item);}
    if (completed) resultInfo(completed);
    else if (preview && !currentJob) review(preview,true);
    picker.redraw();
  }
}
$("language").onclick=()=>{
  const defaultName=$("projectName").value===t("My cube","我的立方体") && !$("fields").disabled;
  zh=!zh;
  if (defaultName) $("projectName").value=t("My cube","我的立方体");
  labels();
};
async function start() {
  labels();
  if (isMobile()) $("collection").classList.add("fold");
  const monthStart=new Date().toISOString().slice(0,8)+"01";
  $("until").value=day(monthStart,-1);
  $("since").value=$("until").value.slice(0,8)+"01";
  $("projectName").value=t("My cube","我的立方体");
  $("cap").placeholder=t("Set a limit","请设置上限");
  await refresh();
  picker.set(currentData?.bounds&&!currentData.synthetic?currentData.bounds:[113.96,22.49,114.01,22.54]);
  const task=JSON.parse(sessionStorage.getItem("work")||"null");
  if (task && stages[task.action]) {
    if (task.action!=="demo") localPage(false);
    await run(task.action,{},task);
  }
}
start().catch(fail);
