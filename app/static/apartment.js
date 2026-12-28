"use strict";
window.apartmentUI=({panel,bind,house,gallery})=>{
  const canvas=$("apCanvas"),stage=$("apStage"),select=$("roomFocus"),place=$("apPlace");
  const controls={items:"Möbel",devices:"Geräte",lights:"Licht",temperature:"Temperatur",humidity:"Feuchte",presence:"Anwesenheit",vacuum:"Sauger"};
  const show={items:true,devices:true,lights:true,temperature:false,humidity:false,presence:false,vacuum:false};
  const fields={x:"apX",y:"apY",z:"apZ",size:"apWidth",angle:"apAngle"};
  let model=null,mode="sketch",focus=false,angle=0,tilt=0,pan=[0,0],zoom=1;
  let generation=0,worker=null,ready=false,busy=false,pending=false,transform=null,frame=0;
  let live=null,geometry=null,clock,request,load,warning="",deviceKey="";
  const pointers=new Map();
  let hits=null;
  const root=$("apartment");
  function resize(){
    if(!enabled())return;
    const full=document.fullscreenElement===root;
    const top=full?0:root.getBoundingClientRect().top-panel.getBoundingClientRect().top+panel.scrollTop;
    const bars=Array.from(root.children).reduce((n,el)=>n+(el!==stage?el.getBoundingClientRect().height:0),0);
    const space=(full?innerHeight-30:panel.clientHeight)-top-bars-8;
    const size=Math.max(Math.min(295,innerHeight*.45),Math.floor(space));
    if(stage.style.height!==size+"px")stage.style.height=size+"px";
  }
  $("apFull").onclick=async()=>{
    try{
      if(document.fullscreenElement===root)await document.exitFullscreen();
      else await root.requestFullscreen();
    }catch{setText("apNote","Vollbild ist in diesem Browser gesperrt.");}
  };
  document.addEventListener("fullscreenchange",()=>{
    const full=document.fullscreenElement===root;
    $("apFull").title=full?"Vollbild beenden":"Vollbild";
    $("apFull").setAttribute("aria-label",$("apFull").title);
    resize();
  });
  const sizes=new ResizeObserver(resize);
  for(const el of [panel,root.firstElementChild,$("apLayers"),$("apRobotPanel"),$("apNote")])sizes.observe(el);
  const viewing=()=>panel.open&&panel.dataset.section==="rooms"&&model&&!document.hidden;
  const room=()=>model?.rooms.find(r=>r.name===select.value);
  const localRows=()=>live?.devices.filter(d=>d.room===select.value)||[];
  const enabled=()=>viewing()&&model.enabled&&mode!=="sketch";
  const setText=(id,text)=>{$(id).textContent=text;};
  const pressed=(e,on)=>e.setAttribute("aria-pressed",String(on));
  const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));
  function fit(){
    angle=mode==="3d"?.24:0;tilt=mode==="3d"?.84:Math.PI/2;pan=[0,0];zoom=1;
    draw();
  }
  function stop(){
    ++generation;clearTimeout(clock);request?.abort();load?.abort();request=load=null;
    worker?.terminate();worker=null;ready=busy=pending=false;live=geometry=transform=hits=null;
    pointers.clear();delete canvas.dataset.frame;canvas.width=1;$("apLabels").replaceChildren();
    $("apReadings").replaceChildren();$("apRobot").replaceChildren();$("apDevice").replaceChildren();
    for(const id of Object.values(fields))$(id).value="";
    place.hidden=true;place.open=false;warning=deviceKey="";
    for(const id of ["apNote","apSize","apTrace"])setText(id,"");
  }
  function reset(){
    if(document.fullscreenElement===root)document.exitFullscreen().catch(()=>{});
    stop();model=null;focus=false;mode="sketch";$("apartment").hidden=true;
    $("apTurn").value="auto";
  }
  function render(s){
    const floor=s.house?.rooms?.length?s.house.rooms:s.nodes?.floor?s.nodes.rooms:[];
    if($("roomStudio").hidden||!floor?.length){
      reset();$("apartment").hidden=$("roomStudio").hidden;
      for(const id of ["apStage","apLayers","apRobotPanel"])$(id).hidden=true;
      $("apPlan").parentElement.parentElement.hidden=true;
      return;
    }
    const key=JSON.stringify([s.project,s.policy?.epoch,s.house?.level,s.house?.hasScene,floor]);
    if(model?.key!==key){
      reset();
      model={key,project:s.project,rooms:floor,enabled:!!s.house?.level,imported:!!s.house?.hasScene};
      mode=model.imported?"3d":"sketch";fit();
    }
    $("apartment").hidden=false;
    $("apPlan").parentElement.parentElement.hidden=!model.enabled;
    enter(panel.dataset.section);
  }
  function enter(id){
    if(id!=="rooms"||!viewing()){stop();return;}
    if(!room())focus=false;
    refresh();
    if(enabled()&&!worker&&!load)start();
  }
  function switchMode(next){
    if(!model?.enabled)return;
    mode=next;
    if(next==="sketch"){if(document.fullscreenElement===root)document.exitFullscreen();stop();focus=false;}
    fit();enter("rooms");
  }
  function openRoom(p,name){
    if(!viewing()||p!==model.project||!model.enabled)return;
    if(name){
      if(!model.rooms.some(r=>r.name===name))return;
      select.value=name;select.dispatchEvent(new Event("change"));
    }
    focus=!!name;switchMode("3d");
    $("apartment").scrollIntoView({block:"nearest"});
  }
  async function get(query,ctrl){
    const path=new URLSearchParams({project:model.project,...query});
    const response=await api("desk?"+path,undefined,ctrl.signal);
    return response.json();
  }
  function fallback(){
    switchMode("sketch");
    setText("apNote","3D-Ansicht nicht verfügbar. Freigabe und Browser prüfen.");
  }
  async function start(){
    const mark=generation;
    load=new AbortController();
    const timeout=setTimeout(()=>{if(mark===generation)load?.abort();},14000);
    try{
      const data=await get({apartment:"geometry"},load);
      if(mark!==generation||!enabled())return;
      if(data.project!==model.project)throw Error();
      geometry={basis:data.basis,id:data.scene?.id,imported:!!data.scene,outdated:data.outdated};
      const painter=worker=new Worker("/apartment_render.js");
      painter.onerror=()=>{if(mark===generation)fallback();};
      painter.onmessage=({data})=>{
        if(mark!==generation||!enabled()){data.image?.close();return;}
        if(data.failed){fallback();return;}
        if(data.ready){ready=true;draw();return;}
        busy=false;
        if(data.frame===frame){
          canvas.width=data.image.width;canvas.height=data.image.height;
          canvas.getContext("2d").drawImage(data.image,0,0);
          transform=data.transform;hits=data.hits;labels();canvas.dataset.frame=String(frame);
        }
        data.image.close();
        if(pending)draw();
      };
      painter.postMessage({scene:data.scene});poll();
    }catch(error){
      if(generation!==mark)return;
      if(error.reason==="apartmentUnavailable"){reset();$("roomStudio").hidden=true;return;}
      fallback();
    }
    finally{clearTimeout(timeout);if(generation===mark)load=null;}
  }
  async function poll(){
    clearTimeout(clock);
    if(!enabled()||!geometry)return;
    request?.abort();
    const ctrl=request=new AbortController(),mark=generation;
    const timeout=setTimeout(()=>ctrl.abort(),9000);
    const query={apartment:"live",lights:show.lights?"1":"0"};
    if(show.vacuum&&$("apRobot").value){
      query.robot=$("apRobot").value;query.turn=$("apTurn").value;
    }
    let retry=false,changed=true;
    try{
      const result=await get(query,ctrl);
      if(mark!==generation||ctrl!==request||!enabled())return;
      if(result.project!==model.project||result.basis!==geometry.basis){reset();$("roomStudio").hidden=true;return;}
      if(result.devices.some(d=>d.scene&&d.scene!==geometry.id)){
        stop();start();return;
      }
      changed=JSON.stringify(live)!==JSON.stringify(result)||!!warning;live=result;warning="";
      options($("apRobot"),live.robots.map(id=>[id,id]));
      retry=show.vacuum&&!query.robot&&!!$("apRobot").value;
    }catch(error){
      if(mark!==generation||ctrl!==request)return;
      if(error.reason==="apartmentUnavailable"){reset();$("roomStudio").hidden=true;return;}
      live=null;warning="Live-Daten nicht verfügbar";
      $("apRobot").replaceChildren();
    }finally{clearTimeout(timeout);}
    if(changed)refresh();
    clock=setTimeout(poll,retry?0:5000);
  }
  function options(el,items){
    const before=el.value;
    if(JSON.stringify(items)===JSON.stringify(Array.from(el.options,x=>[x.value,x.text])))return;
    el.replaceChildren(...items.map(([id,name])=>new Option(name,id)));
    if(items.some(([id])=>id===before))el.value=before;
  }
  function readings(name){
    const data=live?.sensors[name],values=[];
    for(const key of ["temperature","humidity","presence"]){
      if(!show[key]||data?.[key]==null)continue;
      values.push(key==="presence"?(data[key]?"Belegt":"Frei"):
        data[key].toLocaleString("de-DE")+(key==="temperature"?" °C":" % rF"));
    }
    return values;
  }
  function refresh(){
    if(!model)return;
    const r=room(),active=enabled();
    for(const [id,key] of [["apPlan","2d"],["apSpace","3d"],["apSketch","sketch"]])pressed($(id),mode===key);
    stage.hidden=$("apLayers").hidden=!active;$("floorModel").toggleAttribute("hidden",!!active);
    $("apRobotPanel").hidden=!active||!show.vacuum;
    $("apFocus").hidden=!r||!active;
    setText("apFocus",focus?"Alle Räume":"Raum öffnen");
    $("apFull").hidden=!active||!document.fullscreenEnabled;
    if(!active)return;
    setText("apSize",r?[r.width,r.depth].map(n=>(n/100).toFixed(2).replace(".",",")).join(" × ")+" m":"");
    const notes=[];
    if(!geometry)notes.push("Grundriss wird geladen …");
    else if(geometry.outdated)notes.push("Grundriss geändert – 3D-Import erneuern");
    else if(!geometry.imported)notes.push("Vereinfachtes Modell");
    if(warning)notes.push(warning);
    const rows=localRows(),missing=rows.filter(d=>!d.pose).length;
    if(show.devices&&missing)notes.push(missing+" ohne Modellposition");
    if(show.lights&&rows.some(d=>d.light?.brightness&&!d.pose))notes.push("Licht ohne Position als Raumlicht");
    if(show.lights&&rows.some(d=>d.light?.effect))notes.push("Effekt als Grundfarbe");
    setText("apNote",notes.join(" · "));
    const battery=live?.trail?.battery;
    setText("apTrace",(live?.trail?.note||($("apRobot").value?"Warte auf Karte …":"Kein Sauger verbunden"))+
      (battery==null?"":" · Akku "+battery+" %"));
    const lines=readings(select.value);
    for(const k of ["temperature","humidity","presence"])if(show[k]&&live?.sensors[select.value]?.[k]==null)
      lines.push(controls[k]+(live&&live.level<3?" · ab Stufe 3":" · keine Meldung"));
    for(const row of rows)if(show.lights&&row.kind==="wled")lines.push(row.name+" · "+
      (row.light?(row.light.brightness?row.light.brightness+" %":"aus"):"kein Lichtwert"));
    $("apReadings").replaceChildren(...lines.map(text=>{const el=document.createElement("span");el.textContent=text;return el;}));
    const targets=rows.filter(d=>d.level>=2&&d.piece==null&&!["esp","presence","vacuum"].includes(d.kind));
    place.hidden=!r||!targets.length;
    if(place.hidden)place.open=false;
    options($("apDevice"),targets.map(d=>[d.id,d.name]));
    edit();resize();draw();
  }
  function edit(){
    const d=localRows().find(d=>d.id===$("apDevice").value),r=room();
    const key=JSON.stringify([select.value,d?.id,d?.pose]);
    if(key===deviceKey)return;
    deviceKey=key;
    if(!d||!r)return;
    $("apX").max=r.width-1;$("apY").max=r.depth-1;
    const pose=d.pose||{x:Math.floor(r.width/2),y:Math.floor(r.depth/2),size:30,z:0,angle:0};
    for(const [key,id] of Object.entries(fields))$(id).value=pose[key];
    $("apRemove").hidden=!d.pose;
  }
  function position(){
    const value={id:$("apDevice").value,room:select.value};
    for(const [key,id] of Object.entries(fields)){
      if(!$(id).checkValidity()||!Number.isInteger($(id).valueAsNumber))return null;
      value[key]=$(id).valueAsNumber;
    }
    return value;
  }
  bind("apSave",async()=>{
    const pose=position();
    if(!pose)throw Error("Bitte gültige Maße in ganzen Zentimetern und einen Winkel eingeben.");
    const result=await house.position(pose);deviceKey="";poll();return result;
  });
  bind("apRemove",async()=>{
    const result=await house.position({id:$("apDevice").value,room:select.value,remove:true});
    deviceKey="";poll();return result;
  });
  $("apDevice").onchange=()=>{edit();draw();};
  place.ontoggle=()=>{
    if(place.open&&!place.hidden){focus=true;show.devices=true;pressed($("apLayerdevices"),true);switchMode("2d");}
    else draw();
  };
  for(const id of Object.values(fields))$(id).oninput=()=>draw();
  function draw(){
    if(!ready||!worker||!enabled())return;
    if(busy){pending=true;return;}
    const {clientWidth:w,clientHeight:h}=stage;
    if(w<80||h<80)return;
    const dpr=Math.min(devicePixelRatio||1,2,Math.sqrt(2300000/(w*h)));
    const devices=[],lights=[];
    const draft=place.open&&!place.hidden?position():null;
    for(const row of live?.devices||[]){
      const pose=draft?.id===row.id?draft:row.pose;
      devices.push({room:row.room,kind:row.kind,piece:row.piece,scene:row.scene,moving:row.moving,visual:gallery.get(row.id)?.visual,pose});
      const r=model.rooms.find(r=>r.name===row.room);
      if(show.lights&&r&&row.light?.brightness)lights.push({...row.light,room:r.name,
        x:r.x+(pose?.x??r.width/2),y:r.y+(pose?.y??r.depth/2),z:pose?(pose.z+(row.dimensions?.[2]||0)/2):120});
    }
    busy=true;pending=false;
    worker.postMessage({frame:++frame,w:Math.round(w*dpr),h:Math.round(h*dpr),dpr,rooms:model.rooms,
      selected:select.value,focus,devices,lights,show,angle,tilt,zoom,pan,trail:live?.trail});
  }
  function labels(){
    const holder=$("apLabels");holder.replaceChildren();
    if(!transform||!enabled())return;
    const {c,s,t,u,scale,dx,dy}=transform;
    const project=(x,y,z=0)=>[dx+(c*x-s*y)*scale,dy+((s*x+c*y)*t-z*u)*scale];
    const used=[];
    const tag=(text,x,y,action,style)=>{
      const el=document.createElement(action?"button":"span");
      el.textContent=text;el.className=style;
      if(action){el.type="button";el.onclick=action;}
      holder.append(el);
      const w=el.offsetWidth,h=el.offsetHeight;
      if(x<0||y<0||x>stage.clientWidth||y>stage.clientHeight){el.remove();return;}
      const a=clamp(x-w/2,4,stage.clientWidth-w-4);
      for(const offset of [0,-1,1,-2,2]){
        const b=y-h/2+(h+3)*offset;
        if(b<2||b+h>stage.clientHeight-3||used.some(([i,j,k,l])=>a<i+k+3&&a+w+3>i&&b<j+l+3&&b+h+3>j))continue;
        el.style.left=a+"px";el.style.top=b+"px";used.push([a,b,w,h]);return;
      }
      el.remove();
    };
    for(const r of model.rooms){
      if(focus&&r.name!==select.value)continue;
      const text=readings(r.name);
      if(focus&&!text.length&&document.fullscreenElement!==root)continue;
      const [x,y]=project(r.x+r.width/2,r.y+r.depth/2);
      tag([r.name,...text].join(" · "),x,focus?22:y,()=>{
        select.value=r.name;focus=true;select.dispatchEvent(new Event("change"));
      },
          r.name===select.value?"apChosen":"");
    }
    const draft=place.open&&!place.hidden?position():null;
    if(show.devices)for(const d of live?.devices||[]){
      const p=draft?.id===d.id?draft:d.pose,r=model.rooms.find(r=>r.name===d.room);
      if(!p||!r||focus&&d.room!==select.value)continue;
      const [x,y]=project(r.x+p.x,r.y+p.y,p.z+(d.dimensions?.[2]||0)/2);
      const inspect=p!==draft&&gallery.get(d.id)?()=>gallery.open(d.id):null;
      const status=d.piece==null?"":d.light?" · "+(d.light.brightness?d.light.brightness+" %":"aus"):
        d.online==null?" · unbekannt":d.online?" · online":" · offline";
      tag((p===draft?"Entwurf · ":"")+d.name+status,x,y-18,inspect,p===draft?"apDraft":"apPin");
    }
  }
  function pick(px,py){
    if(!transform)return;
    if(hits&&show.devices&&!place.open&&!busy){
      const x=Math.floor(px*canvas.width/canvas.clientWidth),y=Math.floor(py*canvas.height/canvas.clientHeight);
      const ref=hits[y*canvas.width+x];
      const row=ref&&live?.devices.find(d=>d.scene===geometry.id&&d.piece===ref-1);
      if(row&&gallery.get(row.id)){gallery.open(row.id);return;}
    }
    const {dx,dy,c,s,t,scale}=transform,a=(px-dx)/scale,b=(py-dy)/scale/t;
    const x=a*c+b*s,y=b*c-a*s;
    const r=model.rooms.find(r=>(!focus||r.name===select.value)&&x>=r.x&&y>=r.y&&x<r.x+r.width&&y<r.y+r.depth);
    if(!r)return;
    if(place.open&&mode==="2d"&&r===room()){
      $("apX").value=Math.floor(x-r.x);$("apY").value=Math.floor(y-r.y);draw();return;
    }
    select.value=r.name;select.dispatchEvent(new Event("change"));
  }
  function move(x,y,slide){
    if(slide||mode==="2d"){
      pan=[pan[0]+x/stage.clientWidth,pan[1]+y/stage.clientHeight];
    }else{angle+=x*.009;tilt=clamp(tilt+y*.007,.23,1.53);}
    draw();
  }
  function magnify(ratio){zoom=clamp(zoom*ratio,.45,6);draw();}
  function rotate(step){angle+=step;draw();}
  function distance(){
    const [a,b]=pointers.values();
    return Math.max(1,Math.hypot(a.x-b.x,a.y-b.y));
  }
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY,moved:false});
    if(pointers.size>1)for(const p of pointers.values())p.moved=true;
  };
  canvas.onpointermove=e=>{
    const p=pointers.get(e.pointerId);if(!p)return;
    const x=e.clientX-p.x,y=e.clientY-p.y;
    if(!p.moved&&Math.hypot(x,y)<4)return;
    const before=pointers.size===2?distance():null;
    p.x=e.clientX;p.y=e.clientY;p.moved=true;
    if(before)magnify(distance()/before);
    else if(pointers.size===1)move(x,y,e.shiftKey);
  };
  canvas.onpointerup=e=>{
    const p=pointers.get(e.pointerId);pointers.delete(e.pointerId);
    if(p&&!p.moved)pick(e.offsetX,e.offsetY);
  };
  canvas.onlostpointercapture=canvas.onpointercancel=e=>pointers.delete(e.pointerId);
  canvas.onwheel=e=>{e.preventDefault();magnify(Math.exp(-e.deltaY*.0015));};
  canvas.onkeydown=e=>{
    const fn={ArrowLeft:()=>move(-16,0,e.shiftKey),ArrowRight:()=>move(16,0,e.shiftKey),
      ArrowUp:()=>move(0,-16,e.shiftKey),ArrowDown:()=>move(0,16,e.shiftKey),
      "+":()=>magnify(1.2),"-":()=>magnify(.83),"0":fit}[e.key];
    if(fn){e.preventDefault();fn();}
  };
  $("apLeft").onclick=()=>rotate(-Math.PI/8);$("apRight").onclick=()=>rotate(Math.PI/8);
  $("apPlus").onclick=()=>magnify(1.2);$("apMinus").onclick=()=>magnify(1/1.2);$("apFit").onclick=fit;
  $("apFocus").onclick=()=>{focus=!focus;fit();refresh();};
  $("apPlan").onclick=()=>switchMode("2d");$("apSpace").onclick=()=>switchMode("3d");$("apSketch").onclick=()=>switchMode("sketch");
  $("apRobot").onchange=$("apTurn").onchange=()=>{if(live)live.trail=null;refresh();poll();};
  select.addEventListener("change",()=>{if(model){if(!room())focus=false;fit();refresh();}});
  for(const [key,title] of Object.entries(controls)){
    const b=document.createElement("button");b.type="button";b.id="apLayer"+key;b.textContent=title;pressed(b,show[key]);
    b.onclick=()=>{
      show[key]=!show[key];pressed(b,show[key]);refresh();
      if(["lights","vacuum"].includes(key))poll();
    };
    $("apLayers").append(b);
  }
  new ResizeObserver(draw).observe(stage);
  document.addEventListener("visibilitychange",()=>enter(panel.dataset.section));
  return {enter,reset,render,openRoom,refreshLinks:()=>{if(enabled())poll();},refreshDevices:()=>{if(enabled())refresh();}};
};
