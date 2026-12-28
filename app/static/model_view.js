"use strict";
// Local viewer for workshop, comparison, pinned copies and room terminals. One worker per open
// model. Never queue more than one redraw while the worker is busy.
window.modelPreview=(canvas,{reset,info,pick,ready=()=>{},hologram=false})=>{
  // This module also runs on the isolated terminal, without desk or project APIs.
  function element(tag,text,cls){
    const node=document.createElement(tag);
    if(cls)node.className=cls;
    if(text!=null)node.textContent=text;
    return node;
  }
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
    const b=element("button",text);b.type="button";b.onclick=handler;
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
  if(box.classList.contains("compactModel"))button("Oben","Draufsicht",()=>{
    if(!source)return;
    orient();turn=roll=0;tilt=Math.PI/2;render();
  });
  if(!reset)reset=button("⤢","Ansicht zurücksetzen",home);
  else{reset.textContent="⤢";reset.title="Ansicht zurücksetzen";reset.setAttribute("aria-label",reset.title);bar.append(reset);}
  reset.onclick=home;
  const clamp=(n,lo,hi)=>Math.min(hi,Math.max(lo,n));
  function orient(){
    turn=axis===1?.43:-.67;
    tilt=axis===2?-.34:.52;
    roll=dimension!=null?0:axis===2?1.33:axis===1?-2.6:0;
    if(hologram){turn=-.51;tilt=.32;roll=0;}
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
  function switchMode(next,animate=true,position){
    if(!source||next==="expanded"&&source.length<2)return;
    cancelAnimationFrame(tween);
    mode=next;
    for(const [key,b] of buttons)b.setAttribute("aria-pressed",String(key===mode));
    controls.hidden=mode==="mounted";
    axes.hidden=mode!=="expanded";
    amount.setAttribute("aria-label",mode==="cut"?"Schnitttiefe":"Abstand der Bauteile");
    amount.value=position??(mode==="cut"?50:100);
    level.textContent=amount.value+" %";
    const start=performance.now(),from=explode,to=mode==="expanded"?amount.valueAsNumber/100:0;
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
    const accent=hologram?[80,230,255]:getComputedStyle(document.body).getPropertyValue("--ring-light").split(",").map(Number);
    worker.postMessage({parts:initial?source:undefined,part:selected,coord:dimension,turn,tilt,roll,zoom,pan,hologram,
      axis,explode,accent,section:mode==="cut"?amount.valueAsNumber/100:null,width:canvas.width,height:canvas.height});
    initial=false;
  }
  function clear(){
    cancelAnimationFrame(tween);window.removeEventListener("ringpalette",render);
    worker?.terminate();worker=source=frame=gesture=null;pending=queued=false;
    pointers.clear();canvas.hidden=bar.hidden=controls.hidden=true;
    ready(false);
    ctx.clearRect(0,0,canvas.width,canvas.height);
  }
  function capture(){
    if(!source||!frame||pending)return null;
    return {parts:source,part:selected,mode,axis,position:amount.valueAsNumber,turn,tilt,roll,zoom,pan:[...pan]};
  }
  function draw(parts,part,coord=null,saved){
    if(source===parts){
      selected=part;dimension=coord;render();return;
    }
    clear();
    source=parts;selected=part;dimension=coord;initial=true;
    canvas.hidden=bar.hidden=false;
    const spread=[0,1,2].map(j=>{
      const values=parts.map(p=>p.mesh||p.plan?(p.lower[j]+p.upper[j])/2:p.at[j]);
      return Math.max(...values)-Math.min(...values);
    });
    axis=spread[2]===Math.max(...spread)?2:spread.indexOf(Math.max(...spread));
    if(hologram)axis=2;
    if(saved)axis=saved.axis;
    axes.value=String(axis);orient();
    if(saved)({turn,tilt,roll,zoom,pan}=saved);
    const split=buttons.get("expanded");
    split.disabled=parts.length<2;
    split.title=split.disabled?"Nur ein Körper vorhanden":"Explosionsansicht";
    function unavailable(){
      clear();info.setAttribute("role","alert");info.dataset.state="error";info.textContent="3D-Vorschau nicht verfügbar. Ansicht erneut öffnen.";
    }
    try{worker=new Worker("/model.js");}catch{unavailable();return;}
    const job=worker;
    worker.onmessage=e=>{if(worker===job){if(e.data.unavailable)unavailable();else paint(e);}};
    worker.onerror=()=>{
      if(worker!==job)return;
      unavailable();
    };
    window.addEventListener("ringpalette",render);
    switchMode(saved?.mode||"mounted",false,saved?.position);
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
  return {draw,clear,capture};
};
// No file access. Only the supplied, read-only geometry lives in this view.
window.compactModel=(host,data)=>{
  const box=document.createElement("div"),select=document.createElement("select");
  const info=document.createElement("small"),canvas=document.createElement("canvas");
  box.className="compactModel";
  canvas.width=960;canvas.height=480;canvas.tabIndex=0;
  canvas.setAttribute("aria-label","3D-Modell");
  select.setAttribute("aria-label","Bauteil");
  data.parts.forEach((p,i)=>select.add(new Option(p.name,i)));
  select.selectedIndex=data.part??0;
  info.setAttribute("role","status");
  info.dataset.state="loading";info.textContent="Bereite Modell vor …";
  box.append(select,canvas);host.append(box);
  const number=new Intl.NumberFormat("de-DE",{maximumFractionDigits:3});
  const viewer=window.modelPreview(canvas,{info,pick:i=>{select.selectedIndex=i;select.onchange();},
    ready:ok=>{
      box.setAttribute("aria-busy",String(!ok&&!canvas.hidden));
      if(!ok)return;
      const p=data.parts[select.selectedIndex];
      const sizes=p.mesh?p.upper.map((v,i)=>v-p.lower[i]):p.size||[p.diameter,p.height];
      const caption=(p.size||p.mesh?"":"Ø ")+sizes.map(n=>number.format(n)).join(" × ")+" mm";
      if(info.textContent!==caption){info.dataset.state="";info.textContent=caption;}
    }});
  box.append(info);
  select.onchange=()=>viewer.draw(data.parts,select.selectedIndex);
  viewer.draw(data.parts,select.selectedIndex,null,data.mode?data:undefined);
  return ()=>{viewer.clear();box.remove();};
};
