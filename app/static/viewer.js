"use strict";
// Shared viewer for workshop and dimension comparison. One worker per open
// model. Never queue more than one redraw while the worker is busy.
window.modelPreview=(canvas,{reset,info,pick,ready=()=>{}})=>{
  const ctx=canvas.getContext("2d"),box=canvas.parentElement;
  const reduced=matchMedia("(prefers-reduced-motion: reduce)");
  const pointers=new Map(),bar=element("div",undefined,"modelBar");
  const controls=element("div",undefined,"modelOptions");
  box.classList.add("modelStage");box.append(bar,controls);
  const title="Ziehen oder Pfeiltasten zum Drehen · Mausrad, zwei Finger oder + / − zum Zoomen · Umschalt + Ziehen zum Verschieben · 0 zum Einpassen";
  canvas.title=title;canvas.setAttribute("aria-description",title);
  let worker,source,frame,selected,dimension,turn,tilt,roll,zoom,pan,axis;
  let mode="mounted",explode=0,tween=0,pending=false,queued=false,initial=false,gesture=null;
  const buttons=new Map();
  function button(text,label,handler){
    const b=actionButton(text,handler);
    b.title=label;b.setAttribute("aria-label",label);bar.append(b);
    return b;
  }
  for(const [key,name] of [["mounted","Montiert"],["expanded","Zerlegt"],["cut","Schnitt"]]){
    buttons.set(key,button(name,name,()=>switchMode(key)));
  }
  const axes=element("select");
  axes.setAttribute("aria-label","Explosionsachse");
  for(const [i,name] of ["X","Y","Z"].entries())axes.add(new Option("Achse "+name,i));
  const amount=element("input"),level=element("output");
  amount.type="range";amount.min=0;amount.max=100;
  controls.append(axes,amount,level);
  axes.onchange=()=>{axis=Number(axes.value);orient();render();};
  amount.oninput=()=>{
    cancelAnimationFrame(tween);
    if(mode==="expanded")explode=amount.valueAsNumber/100;
    level.textContent=amount.value+" %";render();
  };
  button("−","Verkleinern",()=>magnify(1/1.2));
  button("+","Vergrößern",()=>magnify(1.2));
  button("↶","Nach links drehen",()=>move(-.28,0));
  button("↷","Nach rechts drehen",()=>move(.28,0));
  if(!reset)reset=button("⤢","Ansicht zurücksetzen",home);
  else{reset.textContent="⤢";reset.title="Ansicht zurücksetzen";reset.setAttribute("aria-label",reset.title);bar.append(reset);}
  reset.onclick=home;
  const clamp=(n,lo,hi)=>Math.min(hi,Math.max(lo,n));
  function orient(){
    turn=axis===1?.43:-.67;
    tilt=axis===2?-.34:.52;
    roll=dimension!=null?0:axis===2?1.33:axis===1?-2.6:0;
    zoom=1;pan=[0,0];
  }
  function home(){if(source){orient();render();}}
  function move(x,y){
    turn+=x;tilt+=y;render();
  }
  function magnify(ratio){
    if(!source)return;
    zoom=clamp(zoom*ratio,.35,8);
    render();
  }
  function switchMode(next,animate=true){
    if(!source||next==="expanded"&&source.length<2)return;
    cancelAnimationFrame(tween);
    mode=next;
    for(const [key,b] of buttons)b.setAttribute("aria-pressed",String(key===mode));
    controls.hidden=mode==="mounted";
    axes.hidden=mode!=="expanded";
    amount.setAttribute("aria-label",mode==="cut"?"Schnitttiefe":"Abstand der Bauteile");
    amount.value=mode==="cut"?50:100;
    level.textContent=amount.value+" %";
    const start=performance.now(),from=explode,to=mode==="expanded"?1:0;
    function tick(now){
      const t=animate&&!reduced.matches&&from!==to?clamp((now-start)/430,0,1):1;
      explode=from+(to-from)*t*t*(3-2*t);
      if(t<1)tween=requestAnimationFrame(tick);
      render();
    }
    tick(start);
  }
  function paint({data}){
    pending=false;
    const {width:w,height:h,image,line,accent,centres}=data;
    if(!source)return;
    frame=data;
    ctx.clearRect(0,0,w,h);
    const tint="rgb("+accent+")";
    ctx.save();
    if(data.explode){
      ctx.setLineDash([6,9]);ctx.strokeStyle=tint;ctx.globalAlpha=.6;ctx.lineWidth=1.6;
      ctx.beginPath();
      for(const p of centres)ctx.lineTo(...p);
      ctx.stroke();ctx.setLineDash([]);ctx.globalAlpha=1;
    }
    const layer=document.createElement("canvas");layer.width=w;layer.height=h;
    layer.getContext("2d").putImageData(new ImageData(image,w,h),0,0);
    ctx.shadowColor="rgba("+accent+",.23)";ctx.shadowBlur=22;ctx.drawImage(layer,0,0);
    if(data.callout){
      const {x,y,label}=data.callout;
      const sign=x>w*.65?-1:1;
      ctx.shadowBlur=4;ctx.strokeStyle=tint;ctx.fillStyle=tint;ctx.lineWidth=2;
      ctx.beginPath();ctx.arc(x,y,4,0,Math.PI*2);ctx.fill();
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x+sign*36,y+36);ctx.lineTo(x+sign*86,y+36);ctx.stroke();
      ctx.font="500 28px system-ui";ctx.textAlign=sign>0?"left":"right";
      ctx.fillText(label,x+sign*98,y+46);
    }
    if(line){
      ctx.beginPath();ctx.moveTo(...line[0]);ctx.lineTo(...line[1]);
      ctx.lineWidth=3.5;ctx.strokeStyle="#ffbf52";ctx.shadowColor="#ff9200";ctx.shadowBlur=14;ctx.stroke();
      for(const p of line){
        ctx.fillStyle="#ffe0a2";ctx.beginPath();ctx.arc(...p,5,0,Math.PI*2);ctx.fill();
      }
    }
    ctx.restore();
    if(queued)render();
    else ready(true);
  }
  function render(){
    if(!source)return;
    if(pending){queued=true;return;}
    pending=true;queued=false;ready(false);
    const accent=getComputedStyle(document.body).getPropertyValue("--ring-light").split(",").map(Number);
    worker.postMessage({parts:initial?source:undefined,part:selected,coord:dimension,turn,tilt,roll,zoom,pan,
      axis,explode,accent,section:mode==="cut"?amount.valueAsNumber/100:null,width:canvas.width,height:canvas.height});
    initial=false;
  }
  let tintChange;
  const palette=new MutationObserver(()=>{
    clearTimeout(tintChange);
    tintChange=setTimeout(render,reduced.matches?0:560);
  });
  function clear(){
    cancelAnimationFrame(tween);clearTimeout(tintChange);palette.disconnect();
    worker?.terminate();worker=source=frame=gesture=null;pending=queued=false;
    pointers.clear();ready(false);
    canvas.hidden=bar.hidden=controls.hidden=true;
    ctx.clearRect(0,0,canvas.width,canvas.height);
  }
  function draw(parts,part,coord=null){
    if(source===parts){
      selected=part;dimension=coord;render();return;
    }
    clear();
    source=parts;selected=part;dimension=coord;initial=true;
    canvas.hidden=bar.hidden=false;
    const spread=[0,1,2].map(j=>{
      const values=parts.map(p=>p.mesh?(p.lower[j]+p.upper[j])/2:p.at[j]);
      return Math.max(...values)-Math.min(...values);
    });
    axis=spread[2]===Math.max(...spread)?2:spread.indexOf(Math.max(...spread));
    axes.value=String(axis);orient();
    const split=buttons.get("expanded");
    split.disabled=parts.length<2;
    split.title=split.disabled?"Nur ein Körper vorhanden":"Explosionsansicht";
    worker=new Worker("/model.js");
    const job=worker;
    worker.onmessage=e=>{if(worker===job)paint(e);};
    worker.onerror=()=>{
      if(worker!==job)return;
      clear();info.textContent="Die 3D-Vorschau ist nicht verfügbar.";
    };
    palette.observe($("main"),{attributes:true,attributeFilter:["data-operating-mode"]});
    switchMode("mounted",false);
  }
  function hit(e){
    if(!frame||pending)return;
    const rect=canvas.getBoundingClientRect();
    const x=Math.floor((e.clientX-rect.left)*canvas.width/rect.width);
    const y=Math.floor((e.clientY-rect.top)*canvas.height/rect.height);
    if(x<0||y<0||x>=canvas.width||y>=canvas.height)return;
    const id=frame.ids[y*canvas.width+x];
    if(id!==255)pick(id);
  }
  const point=e=>[e.clientX,e.clientY];
  function distance(){
    const [a,b]=pointers.values();
    return Math.max(1,Math.hypot(a[0]-b[0],a[1]-b[1]));
  }
  canvas.onpointerdown=e=>{
    if(!source||e.button>1||pointers.size>=2)return;
    canvas.setPointerCapture(e.pointerId);pointers.set(e.pointerId,point(e));
    gesture=pointers.size===1?{start:point(e),drag:false}:null;
  };
  canvas.onpointermove=e=>{
    const prev=pointers.get(e.pointerId);
    if(!prev)return;
    if(pointers.size===2){
      const d=distance();pointers.set(e.pointerId,point(e));magnify(distance()/d);return;
    }
    if(!gesture)return;
    const x=e.clientX-prev[0],y=e.clientY-prev[1];
    if(!gesture.drag&&Math.hypot(x,y)<4)return;
    gesture.drag=true;pointers.set(e.pointerId,point(e));
    if(e.shiftKey||e.buttons===4){
      pan=[clamp(pan[0]+x/canvas.clientWidth,-2,2),clamp(pan[1]+y/canvas.clientHeight,-2,2)];
      render();
    }else move((x*Math.cos(roll)+y*Math.sin(roll))*.01,(y*Math.cos(roll)-x*Math.sin(roll))*.01);
  };
  canvas.onpointerup=e=>{
    if(pointers.has(e.pointerId)&&gesture&&!gesture.drag)hit(e);
    pointers.delete(e.pointerId);gesture=null;
  };
  canvas.onpointercancel=canvas.onlostpointercapture=e=>{pointers.delete(e.pointerId);gesture=null;};
  canvas.addEventListener("wheel",e=>{
    if(!source||e.ctrlKey)return;
    e.preventDefault();magnify(Math.exp(-clamp(e.deltaY,-150,150)*.002));
  },{passive:false});
  canvas.ondblclick=home;
  canvas.onkeydown=e=>{
    const d={ArrowLeft:[-.12,0],ArrowRight:[.12,0],ArrowUp:[0,.12],ArrowDown:[0,-.12]}[e.key];
    if(d)move(...d);
    else if(["+","=","-"].includes(e.key))magnify(e.key==="-"?1/1.2:1.2);
    else if(e.key==="0"||e.key==="Home")home();
    else return;
    e.preventDefault();
  };
  clear();
  return {draw,clear};
};
// Workshop reads the current file, never writes a twin or changes a source.
// The linked comparison remains separate and can only open with verified targets.
window.studioUI=({sendAction,show,measures})=>{
  const files=$("studioFile"),select=$("studioPart"),canvas=$("studioView"),info=$("studioInfo");
  const download=$("studioSave"),compare=$("studioCompare");
  const viewer=window.modelPreview(canvas,{info,pick:i=>{select.selectedIndex=i;choose();},
    ready:ok=>{download.disabled=!ok;}});
  let model,version=0,scope;
  const number=new Intl.NumberFormat("de-DE",{maximumFractionDigits:3});
  function clearScene(){
    version++;model=null;viewer.clear();$("studioData").hidden=true;
    info.textContent="";select.replaceChildren();$("studioSizes").replaceChildren();
  }
  function leave(){
    clearScene();scope=null;files.replaceChildren();$("studio").hidden=true;
    $("studioProject").textContent="";
  }
  function choose(){
    if(!model)return;
    const i=select.selectedIndex,p=model.parts[i],sizes=$("studioSizes");
    $("studioCount").textContent="Bauteil  "+(i+1)+" / "+model.parts.length;
    sizes.replaceChildren();
    function line(name,size){
      const row=element("div");
      row.append(element("dt",name),element("dd",number.format(size)+" mm"));sizes.append(row);
    }
    if(p.mesh||p.size){
      const dims=p.size||p.upper.map((n,j)=>n-p.lower[j]);
      dims.forEach((v,j)=>line(["Breite","Tiefe","Höhe"][j],v));
    }else{
      line("Außen-Ø",p.diameter);line("Höhe",p.height);
      const bore=p.holes.find(h=>!h.x&&!h.y);
      if(bore)line("Bohrung",bore.diameter);
    }
    viewer.draw(model.parts,i);
  }
  async function load(){
    clearScene();
    const mark=version,path=files.value;
    if(!scope||!path)return;
    info.textContent="Bereite Modell vor …";
    try{
      const data=await sendAction("partner",{verb:"previewModel",value:{...scope,path}},()=>mark===version);
      if(mark!==version||path!==files.value)return;
      model=data;
      const source=/\.stl$/i.test(path)?"STL · Netze, Einheit mm angenommen":
        /\.ste?p$/i.test(path)?"STEP · Hüllmaße":/\.fcstd$/i.test(path)?"B1-Metadaten · Grundkörper":"Grundkörper";
      info.textContent=source+(data.targets?" · Stand "+data.rev:"");
      select.replaceChildren(...data.parts.map((p,i)=>new Option(p.name,i)));
      compare.hidden=!data.targets;
      $("studioData").hidden=false;
      choose();
    }catch{
      if(mark===version)info.textContent="Keine Vorschau. Format, Dateistand und Freigabe prüfen. Für STEP und STL muss der lokale Anwendungsdienst bereit sein.";
    }
  }
  const rank=path=>["fcstd","scad","step","stp","stl","json"].indexOf(path.split(".").pop().toLowerCase());
  const allowed=s=>s.partner?.available&&!s.initiative.stopped&&!$("dimensionNav").hidden&&
       Math.min(s.policy.tools.cad,s.policy.tools.files)>=2;
  const accepts=(s,path)=>allowed(s)&&rank(path)>=0;
  async function enter(s,preferred){
    const previous=preferred||files.value;
    leave();
    if(!allowed(s))return;
    const linked=s.partner.rows.filter(r=>r.path&&r.unit==="mm"&&/ · X$/.test(r.name)).map(r=>r.path);
    let candidates=s.files.filter(f=>rank(f)>=0);
    scope={rev:s.partner.rev,epoch:s.policy.epoch};
    if(candidates.some(f=>/\.(json|scad)$/i.test(f))){
      const mark=version;
      try{
        const catalog=await sendAction("partner",{verb:"modelCatalog",value:scope},()=>mark===version);
        if(mark!==version)return;
        const allowedPaths=new Set(catalog.paths);
        candidates=candidates.filter(f=>allowedPaths.has(f));
      }catch{return;}
    }
    candidates.sort((a,b)=>rank(a)-rank(b));
    const paths=[...new Set([...linked,...candidates])];
    if(preferred&&accepts(s,preferred)&&!paths.includes(preferred))paths.push(preferred);
    if(!paths.length)return;
    $("studioProject").textContent=s.project;
    files.replaceChildren(...paths.map(p=>new Option(p,p)));
    if(paths.includes(previous))files.value=previous;
    $("studio").hidden=false;
    load();
  }
  files.onchange=load;select.onchange=choose;
  compare.onclick=()=>{if(model?.targets){measures.prefer(files.value);show("dimensions");}};
  download.onclick=()=>{
    if(!model||download.disabled)return;
    const mark=version,out=element("canvas"),g=out.getContext("2d");
    out.width=canvas.width;out.height=canvas.height+98;
    g.fillStyle="#030b14";g.fillRect(0,0,out.width,out.height);g.drawImage(canvas,0,0);
    g.font="600 22px system-ui";g.fillStyle=getComputedStyle($("main")).getPropertyValue("--a");
    g.fillText("J A R V I S     /     "+$("studioProject").textContent+"     /     "+files.value,38,out.height-62,out.width-76);
    g.fillStyle="#ebf6ff";g.font="23px system-ui";
    const state=$("studio").querySelector('[aria-pressed="true"]').textContent;
    g.fillText(select.selectedOptions[0].textContent+"    ·    "+state+"    ·    "+info.textContent,38,out.height-24,out.width-76);
    out.toBlob(blob=>{
      if(!blob||mark!==version)return;
      const link=element("a");link.download="JARVIS-Modell.png";
      link.href=URL.createObjectURL(blob);link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000);
    });
  };
  return {enter,leave,accepts};
};
