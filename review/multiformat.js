"use strict";

const {cases,candidate} = JSON.parse(document.getElementById("cases").textContent);
const get = id => document.getElementById(id);
const formats = {DOCX:"DOCX", PDF:"PDF", XLSX:"XLSX", TXT:"TXT", MD:"Markdown", CSV:"CSV", Audio:"音频"};
const roles = {heading:"标题", paragraph:"正文", table:"表格", gfm_table:"表格", html_table:"HTML 表格",
  record:"记录", figure:"图片", image:"图片", caption:"图注", comment:"批注", footnote:"脚注",
  list:"列表", list_item:"列表项", blockquote:"引用", alert:"警示块", metadata:"元数据",
  front_matter:"元数据", code:"代码块", break:"分页标记", field_group:"字段组",
  verbatim:"原样文本", definitions:"引用定义", html_distribution_note:"折叠区块",
  html_block:"HTML 区块", template_token:"模板行", transcript:"转写片段",
  speaker:"说话人活动", drawing:"图表", markup:"标记区块"};
const panels = {source:get("source"), output:get("output")};
const anchors = {source:new Map(),output:new Map()};
const LEAD = 34;
let current, active, sourceMode, outputMode, player, waveform, playUntil;
let blocksById = new Map();
let sourceFlow, outputFlow, sourceRows, floatingBoxes, sourceElements, outputElements;
let ignored = {};
let view = "whole";
let gtMode = "code", selectedIssue = null;
let downloads = [];
let measureFrame = 0, scrollFrame = 0, pendingSide;
let geometry = {source:new Map(),output:new Map()};
let alignment = [];

function el(tag,text,cls) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}
function button(label, handler, pressed) {
  const control = el("button",label);
  control.type="button";
  control.onclick=handler;
  if (pressed != null) control.setAttribute("aria-pressed",String(pressed));
  return control;
}
function option(select,value,text) {
  const entry=el("option",text);
  entry.value=value;
  select.append(entry);
}
function clock(seconds) {
  const ms=Math.round(seconds*1000);
  return String(Math.floor(ms/60000)).padStart(2,"0")+":"+(ms%60000/1000).toFixed(3).padStart(6,"0");
}
function locLabel(loc) {
  if (!loc) return "整份原文";
  if (loc.time) return clock(loc.time[0])+"–"+clock(loc.time[1])+(loc.speaker?" · "+loc.speaker:"");
  if (loc.page) return "第 "+loc.page+" 页";
  if (loc.sheet) return loc.sheet+(loc.address||loc.range?" · "+(loc.address||loc.range):"");
  if (loc.table) return "表 "+loc.table+(loc.row?" · 行 "+loc.row+" 列 "+loc.column:"");
  if (loc.paragraph) return "段落 "+loc.paragraph;
  if (loc.annotation != null) return "注释 "+loc.annotation;
  if (loc.record) return "记录 "+loc.record+(loc.lines?" · 第 "+loc.lines[0]+
    (loc.lines[1]!==loc.lines[0]?"–"+loc.lines[1]:"")+" 行":"");
  if (loc.lines) return "第 "+loc.lines[0]+(loc.lines[1]!==loc.lines[0]?"–"+loc.lines[1]:"")+" 行";
  return "原文";
}
function label(block) { return roles[block.kind] || block.kind; }
function tone(block) {
  if (block.kind.includes("table") || block.kind==="record") return "table";
  if (["figure","image"].includes(block.kind)) return "figure";
  if (block.loc.time) return "audio";
  if (["footnote","comment","metadata","front_matter","definitions"].includes(block.kind)) return "note";
  return "text";
}
function blockBadge(block) { return el("span","B"+block.number,"box-id"); }

function attachMark(side,block,element,useAnchor=true) {
  const marked=side==="source"?sourceElements:outputElements;
  if (!marked.has(block.id)) marked.set(block.id,[]);
  marked.get(block.id).push(element);
  if (useAnchor) {
    if (!anchors[side].has(block.id)) anchors[side].set(block.id,[]);
    anchors[side].get(block.id).push(element);
  }
}
function sourceBox(block,cls="") {
  const mark=button(null,()=>selectBlock(block));
  mark.className="source-box "+cls;
  mark.dataset.block=block.id;
  mark.dataset.tone=tone(block);
  mark.setAttribute("aria-label", "B"+block.number+" "+label(block)+" "+locLabel(block.loc));
  mark.append(blockBadge(block));
  return mark;
}
function rowsText(flow,lines,cls) {
  return lines.map((text,index)=>{
    const row=el("div",null,cls);
    row.append(el("span",index+1,"line"),el("span",text.replaceAll("\f","␌")||" ","value"));
    flow.append(row);
    return row;
  });
}
function renderWordPages() {
  const pages=el("div",null,"document-pages");
  current.source.pages.forEach((entry,index)=>{
    const item=el("div");
    const page=el("div",null,"paper");
    const image=el("img");
    page.dataset.page=String(index+1);
    if (entry.width && entry.height) page.style.aspectRatio=entry.width+" / "+entry.height;
    image.src=entry.image;
    image.alt=current.name+"，第 "+(index+1)+" 页";
    image.addEventListener("load",scheduleMeasure);
    page.append(image);
    for (const block of current.blocks) {
      for (const position of block.boxes || []) {
        if (position.page!==index+1) continue;
        const [x0,y0,x1,y1]=position.box;
        const mark=sourceBox(block);
        mark.style.left=(100*x0)+"%";
        mark.style.top=(100*y0)+"%";
        mark.style.width=(100*(x1-x0))+"%";
        mark.style.height=(100*(y1-y0))+"%";
        page.append(mark);
        attachMark("source",block,mark);
      }
    }
    item.append(page,el("p","第 "+(index+1)+" 页","page-number"));
    pages.append(item);
  });
  sourceFlow.append(pages);
}
function sheetRange(loc) {
  const address=loc.address||loc.range;
  if (!address) return null;
  const point=value=>{
    const match=/^([A-Z]+)(\d+)$/i.exec(value);
    if (!match) return null;
    return [[...match[1].toUpperCase()].reduce((n,c)=>n*26+c.charCodeAt(0)-64,0),Number(match[2])];
  };
  const [first,last=first]=address.split(":");
  const a=point(first), b=point(last);
  return a&&b?[...a,...b]:null;
}
function renderSheets() {
  sourceFlow.classList.add("workbook-source");
  for (const sheet of current.source.sheets) {
    const area=el("section",null,"worksheet-source");
    area.append(el("h3",sheet.name));
    const body=el("div");
    body.innerHTML=sheet.html;
    area.append(body);
    sourceFlow.append(area);
    for (const element of body.querySelectorAll("[data-cell],[data-drawing-cell]")) {
      const loc={sheet:sheet.name,address:element.dataset.cell||element.dataset.drawingCell};
      const graphic=Boolean(element.dataset.drawingCell);
      if (graphic) element.alt=element.dataset.label||"原件嵌图";
      sourceRows.push({element,loc,bounds:sheetRange(loc),graphic});
    }
  }
}
function renderGrid() {
  const grid=el("div",null,"csv-frame table-wrap"), table=el("table"), body=el("tbody");
  current.source.grid.forEach((values,index)=>{
    const row=el("tr");
    const tag=index===0?"th":"td";
    row.append(el(tag,index+1));
    values.forEach(cell=>row.append(el(tag,cell)));
    sourceRows.push({element:row,loc:{record:index+1}});
    body.append(row);
  });
  table.append(body);
  grid.append(table);
  sourceFlow.append(grid);
}
function rowMatches(row,block) {
  const a=row.loc, b=block.loc;
  if (a.sheet || b.sheet) {
    if (a.sheet!==b.sheet || row.graphic!==Boolean(block.image)) return false;
    const x=row.bounds, y=block.bounds;
    return !x||!y||x[0]<=y[2]&&x[2]>=y[0]&&x[1]<=y[3]&&x[3]>=y[1];
  }
  if (a.record) return a.record===b.record;
  if (a.lines && b.lines) return a.lines[0]<=b.lines[1] && a.lines[1]>=b.lines[0];
  if (b.annotation!=null) return a.annotation===b.annotation && a.part===b.part;
  if (b.paragraph && a.paragraph===b.paragraph) return true;
  if (b.table) return a.table===b.table && (!b.row || (a.row===b.row && a.column===b.column));
  return false;
}
function addRowBoxes() {
  const overlay=el("div",null,"source-layer");
  for (const block of current.blocks) {
    const rows=sourceRows.filter(row=>rowMatches(row,block)).map(row=>row.element);
    if (!rows.length) continue;
    const mark=sourceBox(block,block.loc.sheet?"sheet-box":"line-box");
    floatingBoxes.push({mark,rows});
    overlay.append(mark);
    attachMark("source",block,mark);
  }
  sourceFlow.append(overlay);
}
function layoutRowBoxes() {
  if (!floatingBoxes.length) return;
  const body=sourceFlow.getBoundingClientRect();
  for (const {mark,rows} of floatingBoxes) {
    const first=rows[0].getBoundingClientRect(), last=rows[rows.length-1].getBoundingClientRect();
    if (mark.classList.contains("sheet-box")) {
      const boxes=rows.map(row=>row.getBoundingClientRect());
      const x=Math.min(...boxes.map(box=>box.left)), y=Math.min(...boxes.map(box=>box.top));
      mark.style.left=(x-body.left)+"px";
      mark.style.top=(y-body.top)+"px";
      mark.style.width=(Math.max(...boxes.map(box=>box.right))-x)+"px";
      mark.style.height=(Math.max(...boxes.map(box=>box.bottom))-y)+"px";
    } else {
      mark.style.left="5px";
      mark.style.width=Math.max(0,body.width-11)+"px";
      mark.style.top=(first.top-body.top+0.5)+"px";
      mark.style.height=Math.max(1,last.bottom-first.top-1)+"px";
    }
  }
}
function drawWave() {
  if (!waveform || !player) return;
  const ctx=waveform.getContext("2d"), {width,height}=waveform;
  const duration=current.source.duration || 1;
  ctx.clearRect(0,0,width,height);
  if (selectedIssue?.loc?.time) {
    const [start,end]=selectedIssue.loc.time;
    ctx.fillStyle="#f1c9a5";
    ctx.fillRect(width*start/duration,0,width*(end-start)/duration,height);
  }
  ctx.fillStyle="#427d6f";
  const step=width/current.source.wave.length;
  current.source.wave.forEach((power,i)=>{
    const length=Math.max(1.5,Math.sqrt(power)*height*.88);
    ctx.fillRect(i*step,(height-length)/2,Math.max(1,step-.5),length);
  });
  ctx.fillStyle="#973d47";
  ctx.fillRect(width*player.currentTime/duration,0,2,height);
}
function renderAudio() {
  const top=el("div",null,"audio-sticky");
  const audio=el("audio"), canvas=el("canvas",null,"wave");
  player=audio;
  waveform=canvas;
  audio.controls=true;
  audio.preload="metadata";
  audio.src=current.original;
  canvas.width=960;
  canvas.height=152;
  canvas.setAttribute("aria-label","原始音频波形");
  canvas.onclick=event=>{
    const box=canvas.getBoundingClientRect();
    audio.currentTime=current.source.duration*Math.max(0,Math.min(1,(event.clientX-box.left)/box.width));
    playUntil=null;
    drawWave();
  };
  const track=el("div",null,"wave-wrap");
  track.append(canvas);
  const info=el("div",null,"audio-info");
  const time=el("span");
  time.id="audio-time";
  const play=button("播放选中片段",()=>seekAudio(true));
  play.id="play-clip";
  play.className="play";
  info.append(time,play);
  top.append(audio,track,info);
  sourceFlow.append(top);
  const list=el("div",null,"audio-list");
  const visible=current.blocks.filter(block=>view==="partition" || block.kind==="transcript");
  for (const block of visible) {
    const row=button(null,()=>selectBlock(block));
    row.className="audio-region";
    row.dataset.tone=tone(block);
    row.dataset.block=block.id;
    row.append(blockBadge(block),el("strong",label(block)),el("span",locLabel(block.loc)));
    list.append(row);
    attachMark("source",block,row);
    if (block.kind==="transcript") {
      const marker=sourceBox(block);
      const [begin,end]=block.loc.time;
      const length=current.source.duration;
      marker.style.left=(100*begin/length)+"%";
      marker.style.width=(100*(end-begin)/length)+"%";
      marker.style.height="100%";
      track.append(marker);
      attachMark("source",block,marker,false);
    }
  }
  sourceFlow.append(list);
  audio.addEventListener("loadedmetadata",drawWave);
  audio.addEventListener("timeupdate",()=>{
    if (playUntil!=null && audio.currentTime>=playUntil) {
      audio.pause();
      playUntil=null;
    }
    drawWave();
  });
  drawWave();
}
function seekAudio(play=false) {
  const span=selectedIssue?.loc?.time || active?.loc.time;
  if (!player || !span) return;
  const [begin,end]=span;
  player.currentTime=begin;
  playUntil=play&&end>begin?end:null;
  if (play) player.play().catch(()=>{});
  else player.pause();
  drawWave();
}
function renderSource(preserveTime=false) {
  const seconds=preserveTime && player?player.currentTime:0;
  if (player) player.pause();
  player=waveform=null;
  playUntil=null;
  const panel=panels.source;
  anchors.source.clear();
  sourceElements=new Map();
  sourceRows=[];
  floatingBoxes=[];
  sourceFlow=el("div",null,"source-body");
  panel.replaceChildren(sourceFlow);
  if (current.format==="Audio") {
    renderAudio();
    if (seconds) player.currentTime=seconds;
  } else if (sourceMode==="pages") renderWordPages();
  else {
    if (sourceMode==="sheets") renderSheets();
    else if (sourceMode==="grid") renderGrid();
    else if (sourceMode==="native") {
      sourceFlow.classList.add("boxed-text");
      for (const entry of current.source.entries) {
        const row=el("div",null,"source-row native");
        row.append(el("span",locLabel(entry.loc),"line"),el("span",entry.text || " ","value"));
        for (const block of current.blocks.filter(item=>item.image&&rowMatches({loc:entry.loc},item))) {
          const img=el("img",null,"native-image");
          img.src=block.image;
          img.alt="原件嵌图";
          img.addEventListener("load",scheduleMeasure);
          row.append(img);
        }
        sourceRows.push({element:row,loc:entry.loc});
        sourceFlow.append(row);
      }
    } else {
      sourceFlow.classList.add("boxed-text");
      if (current.format==="TXT") sourceFlow.classList.add("fixed-lines");
      sourceRows=rowsText(sourceFlow,current.source.lines,"source-row").map(
        (element,index)=>({element,loc:{lines:[index+1,index+1]}}));
    }
    addRowBoxes();
  }
  const modes=get("source-modes");
  modes.replaceChildren();
  const options=current.format==="DOCX"&&current.source.pages?[["pages","版式预览"],["native","结构定位"]]:
    current.format==="CSV"?[["grid","表格"],["lines","原始文本"]]:[];
  for (const [value,text] of options) modes.append(button(text,()=>{
    sourceMode=value;
    renderViews();
    if (active) align(active);
  },value===sourceMode));
}
function marker(child) {
  if (child.matches("a[id]:not([href])")) return child;
  if (child.matches("p") && !child.textContent.trim()) return child.querySelector("a[id]:not([href])");
  return null;
}
function indexPreview(container) {
  const groups=new Map();
  let destination;
  for (const child of container.children) {
    const mark=marker(child);
    if (mark) {
      destination=[];
      groups.set(mark.id,destination);
      child.classList.add("render-marker");
    } else if (destination) destination.push(child);
  }
  return groups;
}
function previewEntries(container) {
  const byMarker=indexPreview(container);
  const result=new Map();
  const rows=current.format==="CSV"?[...container.querySelectorAll("table tr")]:[];
  for (const block of current.blocks) {
    let elements;
    if (current.format==="CSV") elements=rows[block.loc.record-1]?[rows[block.loc.record-1]]:[];
    else if (current.format==="MD") {
      elements=[];
      const range=block.output_lines;
      if (range) for (const [id,group] of byMarker) {
        const line=Number(id.replace(/^md-line-/,""));
        if (line>=range[0] && line<=range[1]) elements.push(...group);
      }
    } else {
      elements=byMarker.get(block.id)||[];
      if (!elements.length && block.loc.parent_table) {
        const parent=byMarker.get("table-"+block.loc.parent_table)||[];
        const actual=parent.flatMap(element=>[...element.querySelectorAll("table")]);
        if (actual.length) elements=[actual[0]];
      }
    }
    if (elements.length) result.set(block.id,elements);
  }
  return result;
}
function clickOutput(block,element) {
  element.addEventListener("click",event=>{
    if (event.target.closest("a,button,summary")) return;
    if (window.getSelection()?.toString()) return;
    event.stopPropagation();
    selectBlock(block);
  });
}
function buildTable(block) {
  const box=el("div",null,"block-table"), table=el("table"), body=el("tbody");
  if (block.cells) {
    const row=el("tr");
    block.cells.forEach(text=>row.append(el(block.loc.record===1?"th":"td",text)));
    body.append(row);
  } else {
    const rows=Array.from({length:block.table.rows},()=>el("tr"));
    for (const cell of block.table.cells) {
      const item=el(cell.r<block.table.headers?"th":"td",cell.text);
      if (cell.rs>1) item.rowSpan=cell.rs;
      if (cell.cs>1) item.colSpan=cell.cs;
      rows[cell.r]?.append(item);
    }
    body.append(...rows);
  }
  table.append(body);
  box.append(table);
  return box;
}
function renderPartition() {
  outputFlow.className="block-cards";
  const originals=el("article");
  originals.innerHTML=current.rendered;
  const rendered=previewEntries(originals);
  for (const block of current.blocks) {
    const card=el("article",null,"block-card");
    card.tabIndex=0;
    card.dataset.block=block.id;
    card.dataset.kind=block.kind;
    card.dataset.tone=tone(block);
    card.setAttribute("aria-label","B"+block.number+" "+label(block)+" "+locLabel(block.loc));
    card.addEventListener("keydown",event=>{
      if (event.key==="Enter" || event.key===" ") {
        event.preventDefault();
        selectBlock(block);
      }
    });
    clickOutput(block,card);
    const heading=el("div",null,"block-head");
    heading.append(blockBadge(block),el("strong",label(block)),el("small",locLabel(block.loc)));
    card.append(heading);
    if (block.table || block.cells) card.append(buildTable(block));
    else if (block.image) {
      const picture=el("img");
      picture.src=block.image;
      picture.alt=label(block);
      picture.addEventListener("load",scheduleMeasure);
      card.append(picture);
      if (block.text) card.append(el("p",block.text,"block-copy"));
    } else if (block.kind==="figure" && rendered.has(block.id)) {
      const pictures=rendered.get(block.id).flatMap(node=>[...node.querySelectorAll("img")]);
      pictures.forEach(picture=>card.append(picture.cloneNode(true)));
      if (block.text) card.append(el("p",block.text,"block-copy"));
    } else if (block.text) card.append(el("pre",block.text,"block-copy"));
    outputFlow.append(card);
    attachMark("output",block,card);
  }
}
function renderOutput() {
  anchors.output.clear();
  outputElements=new Map();
  outputFlow=el("article");
  panels.output.replaceChildren(outputFlow);
  if (view==="partition") renderPartition();
  else if (outputMode==="code") {
    const lines=rowsText(outputFlow,current.markdown.split(/\r\n|\r|\n/),"code-row");
    for (const block of current.blocks) {
      const range=block.output_lines;
      if (!range) continue;
      for (const line of lines.slice(range[0]-1,range[1])) {
        attachMark("output",block,line);
        line.dataset.block=block.id;
        clickOutput(block,line);
      }
    }
  } else {
    outputFlow.className="rendered";
    outputFlow.innerHTML=current.rendered;
    outputFlow.querySelectorAll("img").forEach(image=>image.addEventListener("load",scheduleMeasure));
    const entries=previewEntries(outputFlow);
    for (const block of current.blocks) {
      for (const element of entries.get(block.id)||[]) {
        attachMark("output",block,element);
        element.dataset.block=block.id;
        clickOutput(block,element);
      }
    }
  }
  get("output-title").textContent=view==="whole"?"最终 Markdown":"解析区块";
  get("output-modes").hidden=view==="partition";
  get("preview").setAttribute("aria-pressed",String(outputMode==="preview"));
  get("code").setAttribute("aria-pressed",String(outputMode==="code"));
}
function renderGT() {
  if (player) player.pause();
  player=waveform=null;
  anchors.source.clear();
  anchors.output.clear();
  sourceElements=new Map();
  outputElements=new Map();
  floatingBoxes=[];
  sourceFlow=el("article");
  outputFlow=el("article");
  panels.source.replaceChildren(sourceFlow);
  panels.output.replaceChildren(outputFlow);
  panels.source.scrollTop=panels.output.scrollTop=0;
  get("source-modes").replaceChildren();
  get("source-location").textContent="GT Markdown";
  get("output-location").textContent=gtMode==="code"?"与左侧按差异行同步":"最终 Markdown 预览";
  if (gtMode==="preview") {
    sourceFlow.className=outputFlow.className="rendered";
    sourceFlow.innerHTML=current.gt_rendered;
    outputFlow.innerHTML=current.rendered;
    return;
  }
  sourceFlow.className=outputFlow.className="gt-code";
  const expected=current.gt_markdown.split(/\r\n|\r|\n/), actual=current.markdown.split(/\r\n|\r|\n/);
  const paired = (panel,lines,index,end,style) => {
    const exists=index<end;
    const row=el("div",null,"gt-row "+style);
    row.append(el("span",exists?index+1:"","line"),el("span",exists?lines[index]:"","value"));
    panel.append(row);
  };
  for (const [tag,a,b,c,d] of current.alignment) {
    for (let i=0;i<Math.max(b-a,d-c);i++) {
      paired(sourceFlow,expected,a+i,b,tag==="equal"?"":"gt-expected");
      paired(outputFlow,actual,c+i,d,tag==="equal"?"":"gt-actual");
    }
  }
}
function paint() {
  if (view==="gt") return;
  const id=active?.id;
  for (const side of [sourceElements,outputElements]) {
    for (const [key,elements] of side) {
      for (const element of elements) element.classList.toggle("aligned",key===id);
    }
  }
  get("block-select").value=id||"";
  get("source-location").textContent=active?"B"+active.number+" · "+label(active)+" · "+locLabel(active.loc):"整份原文";
  get("output-location").textContent=active && anchors.output.has(id) ?
    "B"+active.number+" · "+label(active) : active && view==="whole" ? "该区块可在结构化 JSON 中查看" : "";
  if (player) {
    const loc=selectedIssue?.loc?.time?selectedIssue.loc:active?.loc;
    get("audio-time").textContent=loc?.time?locLabel(loc):"选择区块以定位";
    get("play-clip").disabled=!loc?.time;
  }
}
function sideHeight(side) { return Math.max(0,panels[side].scrollHeight-panels[side].clientHeight); }
function contentPosition(side, element) {
  const panel=panels[side], box=element.getBoundingClientRect();
  const top=box.top-panel.getBoundingClientRect().top+panel.scrollTop;
  return {top,bottom:top+Math.max(box.height,1)};
}
function stickyLead(side) {
  return side==="source" && player ? (panels.source.querySelector(".audio-sticky")?.offsetHeight||0)+18 : LEAD;
}
function measure() {
  layoutRowBoxes();
  for (const side of ["source","output"]) {
    panels[side].style.setProperty("--tail",Math.max(0,panels[side].clientHeight-stickyLead(side)-25)+"px");
    geometry[side]=new Map();
    for (const [id,elements] of anchors[side]) {
      geometry[side].set(id,elements.map(element=>contentPosition(side,element))
        .sort((a,b)=>a.top-b.top));
    }
  }
  const sourceMax=sideHeight("source"), outputMax=sideHeight("output");
  const candidates=[[0,0],[sourceMax,outputMax]];
  const leadSource=stickyLead("source"), leadOutput=stickyLead("output");
  for (const [id,source] of geometry.source) {
    const target=geometry.output.get(id);
    if (!target?.length) continue;
    candidates.push([Math.max(0,source[0].top-leadSource),Math.max(0,target[0].top-leadOutput)]);
    if (source.length>1) {
      const targetStart=target[0].top, targetEnd=Math.max(...target.map(x=>x.bottom));
      const sourceStart=source[0].top, sourceEnd=source[source.length-1].bottom;
      for (const part of source.slice(1)) {
        const ratio=(part.top-sourceStart)/Math.max(sourceEnd-sourceStart,1);
        candidates.push([Math.max(0,part.top-leadSource),Math.max(0,targetStart+ratio*(targetEnd-targetStart)-leadOutput)]);
      }
    }
  }
  candidates.sort((a,b)=>a[0]-b[0] || a[1]-b[1]);
  alignment=[];
  for (const item of candidates) {
    const previous=alignment[alignment.length-1];
    if (item[0]>sourceMax || item[1]>outputMax) continue;
    if (!previous || (item[0]>previous[0]+0.5 && item[1]>previous[1]+0.5)) alignment.push(item);
  }
  if (alignment.length===1 && sourceMax && outputMax) alignment.push([sourceMax,outputMax]);
}
function scheduleMeasure() {
  if (measureFrame) return;
  measureFrame=requestAnimationFrame(()=>{
    measureFrame=0;
    measure();
  });
}
function writeScroll(side,top) {
  top=Math.min(sideHeight(side),Math.max(0,top));
  if (Math.abs(panels[side].scrollTop-top)<1) return;
  ignored[side]=top;
  panels[side].scrollTop=top;
}
function align(block) {
  measure();
  for (const side of ["source","output"]) {
    const range=geometry[side].get(block.id)?.[0];
    if (range) writeScroll(side,range.top-stickyLead(side));
  }
  const element=anchors.source.get(block.id)?.[0];
  if (element && block.loc.sheet) {
    const box=element.getBoundingClientRect(), panel=panels.source.getBoundingClientRect();
    if (box.left<panel.left || box.right>panel.right) {
      panels.source.scrollLeft+=box.left-panel.left-22;
    }
  }
}
function mapScroll(side,position) {
  const a=side==="source"?0:1, b=1-a;
  for (let i=1;i<alignment.length;i++) {
    if (position<=alignment[i][a]) {
      const first=alignment[i-1],last=alignment[i];
      const fraction=Math.max(0,Math.min(1,(position-first[a])/Math.max(last[a]-first[a],1)));
      return first[b]+fraction*(last[b]-first[b]);
    }
  }
  return alignment[alignment.length-1]?.[b]||0;
}
function blockAt(side) {
  const origin=panels[side].scrollTop+stickyLead(side)+6;
  let best=null;
  for (const [id,ranges] of geometry[side]) for (const range of ranges) {
    if (!anchors[side==="source"?"output":"source"].has(id)) continue;
    const distance=origin<range.top?range.top-origin:origin>range.bottom?origin-range.bottom:0;
    const size=range.bottom-range.top;
    if (!best || distance<best.distance || (distance===best.distance && size<best.size)) {
      best={id,distance,size};
    }
  }
  return best?blocksById.get(best.id):null;
}
function scrollFrom(side) {
  const top=panels[side].scrollTop;
  if (ignored[side]!=null) {
    const previous=ignored[side];
    delete ignored[side];
    if (Math.abs(previous-top)<2) return;
  }
  if (view==="gt") {
    if (gtMode==="code" && get("sync").checked) writeScroll(side==="source"?"output":"source",top);
    return;
  }
  pendingSide=side;
  if (scrollFrame) return;
  scrollFrame=requestAnimationFrame(()=>{
    scrollFrame=0;
    const from=pendingSide, to=from==="source"?"output":"source";
    if (get("sync").checked) writeScroll(to,mapScroll(from,panels[from].scrollTop));
    const block=blockAt(from);
    if (block && active?.id!==block.id) {
      active=block;
      selectedIssue=null;
      panels.source.querySelector(".issue-cue")?.remove();
      paint();
    }
  });
}
function selectBlock(block,issue=null) {
  active=block;
  selectedIssue=issue;
  panels.source.querySelector(".issue-cue")?.remove();
  if (current.format==="DOCX" && sourceMode==="pages" && !anchors.source.has(block.id)) {
    sourceMode="native";
    renderViews();
  }
  if (view==="whole" && !anchors.output.has(block.id) && block.output_lines && outputMode!=="code") {
    outputMode="code";
    renderViews();
  }
  paint();
  align(block);
  seekAudio();
}
const resize=new ResizeObserver(scheduleMeasure);
function renderViews(preserveTime=true) {
  if (scrollFrame) cancelAnimationFrame(scrollFrame);
  if (measureFrame) cancelAnimationFrame(measureFrame);
  scrollFrame=measureFrame=0;
  ignored={};
  resize.disconnect();
  if (view==="gt") {
    renderGT();
    get("preview").setAttribute("aria-pressed",String(gtMode==="preview"));
    get("code").setAttribute("aria-pressed",String(gtMode==="code"));
    return;
  }
  renderSource(preserveTime);
  renderOutput();
  for (const element of [panels.source,panels.output,sourceFlow,outputFlow]) resize.observe(element);
  paint();
  scheduleMeasure();
}
function setView(mode) {
  view=mode;
  get("compare").dataset.view=mode;
  for (const name of ["whole","partition","gt"]) get(name).setAttribute("aria-pressed",String(name===mode));
  get("source-title").textContent=mode==="gt"?"GT Markdown":"原始文档";
  get("output-title").textContent=mode==="partition"?"解析区块":"最终 Markdown";
  get("download-original").hidden=mode==="gt";
  get("download-gt").hidden=mode!=="gt";
  get("block-select").disabled=mode==="gt";
  get("output-modes").hidden=mode==="partition";
  get("sync").disabled=mode==="gt" && gtMode==="preview";
  if (mode==="partition" && current.format==="DOCX") sourceMode="native";
  renderViews();
  if (active && mode!=="gt") align(active);
}
function chooseCase(item) {
  if (!item) return;
  current=item;
  current.blocks.forEach((block,index)=>{
    block.number=index+1;
    if (block.loc.sheet) block.bounds=sheetRange(block.loc);
  });
  blocksById=new Map(current.blocks.map(block=>[block.id,block]));
  active=null;
  selectedIssue=null;
  sourceMode=item.format==="XLSX"?"sheets":item.source.pages?"pages":
    item.format==="DOCX"?"native":item.format==="CSV"?"grid":"lines";
  outputMode="preview";
  get("name").textContent=item.name;
  get("sample-size").textContent=item.blocks.length+" 个区块 · "+item.seconds.toFixed(2)+" 秒";
  get("download-original").href=item.original;
  get("download-original").download=item.name;
  downloads.forEach(url=>URL.revokeObjectURL(url));
  downloads=[item.markdown,item.gt_markdown].map(content=>
    URL.createObjectURL(new Blob([content],{type:"text/markdown;charset=utf-8"})));
  get("download-md").href=downloads[0];
  get("download-md").download=item.name+".md";
  get("download-json").href=item.exports.graph;
  get("download-json").download=item.name+".json";
  const picker=get("block-select");
  picker.replaceChildren();
  option(picker,"","选择区块");
  for (const block of item.blocks) option(picker,block.id,"B"+block.number+" "+label(block)+" · "+locLabel(block.loc));
  get("download-gt").href=downloads[1];
  get("download-gt").download=item.name+".gt.md";
  renderReviewDetails();
  setView(view);
  active=item.blocks.find(block=>anchors.source.has(block.id)&&anchors.output.has(block.id))||null;
  paint();
  writeScroll("source",0);
  writeScroll("output",0);
}
function chooseFormat(preferred=null) {
  const selector=get("sample");
  const available=cases.filter(item=>item.format===get("format").value && item.split===get("split").value);
  selector.replaceChildren();
  available.forEach(item=>option(selector,item.id,item.name));
  const chosen=available.find(item=>item.id===preferred)||available[0];
  if (chosen) selector.value=chosen.id;
  chooseCase(chosen);
}

function showIssueBox(loc) {
  if (loc?.page && loc.bbox && loc.width && loc.height) {
    const page=[...panels.source.querySelectorAll(".paper")].find(item=>Number(item.dataset.page)===loc.page);
    if (!page) return;
    const mark=el("div",null,"issue-cue");
    const [x0,y0,x1,y1]=loc.bbox;
    mark.style.left=(100*x0/loc.width)+"%";
    mark.style.top=(100*y0/loc.height)+"%";
    mark.style.width=(100*(x1-x0)/loc.width)+"%";
    mark.style.height=(100*(y1-y0)/loc.height)+"%";
    page.append(mark);
    writeScroll("source",contentPosition("source",mark).top-LEAD);
  }
}
function reviewIssue(issue,trigger) {
  const explicit=blocksById.get(issue.node);
  const fallback=issue.loc && (issue.loc.lines||issue.loc.sheet)
    ? current.blocks.find(block=>rowMatches({loc:issue.loc,bounds:sheetRange(issue.loc),graphic:false},block)) : null;
  setView("partition");
  if (explicit||fallback) selectBlock(explicit||fallback,issue);
  else {
    active=null;
    selectedIssue=issue;
    paint();
    seekAudio();
  }
  showIssueBox(issue.loc);
  get("compare").scrollIntoView({block:"start"});
  for (const button of get("issue-list").children) button.removeAttribute("aria-current");
  trigger.setAttribute("aria-current","true");
  const detail=get("issue-detail");
  detail.hidden=false;
  detail.replaceChildren(el("h3",issue.title));
  const body=el("div",null,"compare");
  for (const [name,value] of [["GT",issue.expected],["解析结果",issue.actual]]) {
    const section=el("section");
    section.append(el("strong",name),el("pre",String(value??"未检出")));
    body.append(section);
  }
  detail.append(body);
}
function renderReviewDetails() {
  get("download-assessment").href=current.exports.assessment;
  const target=get("metrics");
  target.replaceChildren();
  for (const item of current.metrics) {
    const score=item.value==null?"—":(100*item.value).toFixed(1)+"%";
    const card=el("div",null,"metric-tile");
    card.append(el("span",item.label),el("strong",score),el("small",
      item.matched==null?item.num+" / "+item.den:"匹配 "+item.matched+" · 输出 "+item.predicted+" · GT "+item.expected));
    target.append(card);
  }
  const list=get("issue-list");
  list.replaceChildren();
  get("issue-detail").hidden=true;
  get("issue-count").textContent=current.issues.length+" 项";
  for (const issue of current.issues) {
    const trigger=button(null,()=>reviewIssue(issue,trigger));
    trigger.append(el("span",issue.kind,"issue-kind"),el("span",issue.title),el("small",locLabel(issue.loc)));
    list.append(trigger);
  }
  if (!current.issues.length) list.textContent="已标注项未发现差异。";
}

const availableFormats=[...new Set(cases.map(item=>item.format))];
get("collection-size").textContent=availableFormats.length+" 种格式 · "+cases.length+" 份样本";
get("collection-size").title="解析配置 "+candidate;
availableFormats.forEach(format=>option(get("format"),format,formats[format]));
get("format").onchange=()=>chooseFormat();
get("split").onchange=()=>chooseFormat();
get("sample").onchange=()=>chooseCase(cases.find(item=>item.id===get("sample").value));
get("block-select").onchange=event=>{
  const block=blocksById.get(event.target.value);
  if (block) selectBlock(block);
};
for (const name of ["whole","partition","gt"]) get(name).onclick=()=>setView(name);
for (const name of ["preview","code"]) get(name).onclick=()=>{
  if (view==="gt") gtMode=name;
  else outputMode=name;
  setView(view);
};
for (const side of ["source","output"]) panels[side].addEventListener("scroll",()=>scrollFrom(side),{passive:true});
get("sync").onchange=()=>{
  if (get("sync").checked && view==="gt") writeScroll("output",panels.source.scrollTop);
  else if (get("sync").checked && active) align(active);
};
const query=new URLSearchParams(location.search);
const requested=cases.find(item=>item.id===query.get("sample"));
if (requested) {
  get("split").value=requested.split;
  get("format").value=requested.format;
}
chooseFormat(requested?.id);
