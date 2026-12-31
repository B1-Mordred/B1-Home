"use strict";
window.apartmentUI=({panel,bind,house,gallery})=>{
  const canvas=$("apCanvas"),stage=$("apStage"),select=$("roomFocus"),place=$("apPlace");
  const layers={items:"Möbel",devices:"Geräte",lights:"Licht",vacuum:"Saugerfahrweg"};
  const metrics={temperature:"Temperatur",humidity:"Feuchte",presence:"Anwesenheit"};
  const show={items:true,devices:true,lights:true,vacuum:false};
  let metric="temperature";
  const icons={
    plan:"M3 3h18v18H3z M12 3v6m0 4v8m0-7h4m3 0h2M3 12h5",
    box:"M12 2 21 7v10l-9 5-9-5V7z M12 22V12L3 7m9 5 9-5",
    sketch:"m3 17 2 3 4-1L21 7l-4-4L5 15z M14 6l4 4M4 20h15",
    layers:"M2 7 12 2 22 7 12 12 2 7ZM2 12l10 5 10-5M2 17l10 5 10-5",
    next:"m9 5 7 7-7 7",
    prev:"m15 5-7 7 7 7",
    expand:"M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5",
    collapse:"M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5",
    presence:"M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21q0-7 8-7t8 7",
    plug:"M8 3v6m8-6v6M5 9h14v2a7 7 0 0 1-14 0zM12 18v4",
    lamp:"M9 18h6m-5 3h4M9 15c0-2-4-3-4-7a7 6.5 0 0 1 14 0c0 4-4 5-4 7z",
    focus:"M9 3H4a1 1 0 0 0-1 1v5M15 3h5a1 1 0 0 1 1 1v5M9 21H4a1 1 0 0 1-1-1v-5m12 6h5a1 1 0 0 0 1-1v-5M8 8h8v8H8z",
    back:"M20 12H4m7-7-7 7 7 7",
    left:"M4 5v6h6M4 11a8 8 0 1 1 1 6",
    right:"M20 5v6h-6m6 0a8 8 0 1 0-1 6",
    minus:"M5 12h14",
    plus:"M5 12h14M12 5v14",
    fit:"M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5M8 9h8v6H8z",
    adjust:"M16 16l5 5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0M6 10h8m-4-4v8",
    temperature:"M9.6 4.8a2.4 2.4 0 0 1 4.8 0v9a4.25 4.25 0 1 1-4.8 0zM12 9v8m0 .7v-.1M18 5h2m-2 4h1",
    humidity:"M12 2Q5 10 5 14a7 7 0 0 0 14 0Q19 10 12 2ZM8.5 14q.3 2 2 3"
  };
  function icon(key){
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
    sceneShape(svg,"path",{d:icons[key]});
    return svg;
  }
  const fields={x:"apX",y:"apY",z:"apZ",size:"apWidth",angle:"apAngle"};
  let model=null,mode="sketch",focus=false,angle=0,tilt=0,pan=[0,0],zoom=1;
  let generation=0,worker=null,ready=false,busy=false,pending=false,transform=null,frame=0;
  let live=null,geometry=null,clock,request,load,warning="",deviceKey="";
  const pointers=new Map();
  let hits=null;
  const root=$("apartment");
  const narrow=matchMedia("(max-width: 900px)"),compact=matchMedia("(max-width: 680px)");
  for(const button of root.querySelectorAll("button[data-icon]"))button.prepend(icon(button.dataset.icon));

  // The keyboard, pointer and touch controls use the same disclosure buttons.
  let menu=null;
  function closeMenu(restore=false){
    if(!menu)return;
    const button=menu;menu=null;
    button.setAttribute("aria-expanded","false");
    if(button===$("apLayerToggle"))$("apLayers").hidden=true;
    if(restore)button.focus({preventScroll:true});
  }
  for(const button of [$("apLayerToggle"),$("apAdjustToggle")]){
    button.onclick=()=>{
      const opening=menu!==button;
      closeMenu();
      if(opening){
        menu=button;button.setAttribute("aria-expanded","true");
        if(button===$("apLayerToggle"))$("apLayers").hidden=false;
      }
    };
  }
  for(const type of ["pointerdown","focusin"])document.addEventListener(type,e=>{
    if(menu&&!menu.parentElement.contains(e.target))closeMenu();
  });
  root.addEventListener("keydown",event=>{
    if(event.key!=="Escape")return;
    if(menu)closeMenu(true);
    else if(document.fullscreenElement===root)document.exitFullscreen().catch(()=>{});
    else return;
    event.preventDefault();event.stopPropagation();
  });
  compact.addEventListener("change",()=>closeMenu());
  function resize(){
    if(!enabled())return;
    const full=document.fullscreenElement===root;
    const top=full?0:root.getBoundingClientRect().top-panel.getBoundingClientRect().top+panel.scrollTop;
    const height=id=>$(id).getBoundingClientRect().height;
    // On a phone reserve room for the selection and readings before sizing the map.
    // The device controls and long messages can scroll with the rest of the desk.
    const summary=narrow.matches&&!full?Math.min(height("apSummary"),164):0;
    const available=(full?root.clientHeight-24:panel.clientHeight)-top-height("apBar")-summary-4;
    const space=available-height("apTools")-height("apRobotPanel")-height("apNote");
    const nav=height("deskSwitch"),draft=narrow.matches&&place.open&&!full;
    const min=narrow.matches&&!draft?clamp(available,112,150):138;
    const size=Math.floor(Math.max(min,draft?Math.min(space,(panel.clientHeight-nav)*.4):space));
    root.style.setProperty("--ap-nav-height",nav+"px");
    root.style.setProperty("--ap-draft-height",size+"px");
    if(stage.style.height!==size+"px")stage.style.height=size+"px";
  }
  $("apFull").onclick=async()=>{
    try{
      if(document.fullscreenElement===root)await document.exitFullscreen();
      else await root.requestFullscreen();
    }catch{setText("apNote","Vollbild ist in diesem Browser gesperrt.");}
  };
  document.addEventListener("fullscreenchange",()=>{
    closeMenu();
    const full=document.fullscreenElement===root,button=$("apFull");
    button.title=full?"Vollbild beenden":"Vollbild";
    button.setAttribute("aria-label",button.title);
    button.replaceChildren(icon(full?"collapse":"expand"),element("span",button.title));
    // The full-screen plan has no sidebar. Keep both room actions reachable.
    const action=$("apFocus");
    if(full)$("apNav").before(action);
    else if(action.parentElement===$("apTools")){
      const focused=document.activeElement===action;
      $("apSelection").append(action);
      if(focused)button.focus({preventScroll:true});
    }
    resize();draw();
  });
  const sizes=new ResizeObserver(resize);
  for(const el of [panel,$("apBar"),$("apSummary"),$("apTools"),$("apRobotPanel"),$("apNote"),$("deskMessage")])
    sizes.observe(el);
  narrow.addEventListener("change",resize);
  const viewing=()=>panel.open&&panel.dataset.section==="rooms"&&model&&!document.hidden;
  const room=()=>model?.rooms.find(r=>r.name===select.value);
  const localRows=()=>live?.devices.filter(d=>d.room===select.value)||[];
  const enabled=()=>viewing()&&model.enabled&&mode!=="sketch";
  const setText=(id,text)=>{$(id).textContent=text;};
  const pressed=(e,on)=>e.setAttribute("aria-pressed",String(on));
  const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));
  function fit(){
    angle=mode==="3d"?.18:0;tilt=mode==="3d"?.96:Math.PI/2;pan=[0,0];zoom=1;
    draw();
  }
  function stop(){
    closeMenu();++generation;clearTimeout(clock);request?.abort();load?.abort();request=load=null;
    worker?.terminate();worker=null;ready=busy=pending=false;live=geometry=transform=hits=null;
    pointers.clear();delete canvas.dataset.frame;canvas.width=1;$("apLabels").replaceChildren();
    $("apReadings").replaceChildren();$("apRobot").replaceChildren();$("apDevice").replaceChildren();
    for(const id of Object.values(fields))$(id).value="";
    place.hidden=true;place.open=false;warning=deviceKey="";
    for(const id of ["apNote","apSize","apTrace","apIndex"])setText(id,"");
  }
  function reset(){
    if(document.fullscreenElement===root)document.exitFullscreen().catch(()=>{});
    stop();model=null;focus=false;mode="sketch";$("apartment").hidden=true;
    show.vacuum=false;pressed($("apLayervacuum"),false);$("apTurn").value="auto";
  }
  // Only a deliberate change of view may persist. Never store names, geometry,
  // readings, permissions or a request to operate a device in browser storage.
  async function viewKey(project,create){
    if(!project||!crypto.subtle)return "";
    const id="b1.rooms.salt";
    let salt=localStorage.getItem(id);
    const hex=bytes=>Array.from(bytes,n=>n.toString(16).padStart(2,"0")).join("");
    if(salt===null&&create){
      salt=hex(crypto.getRandomValues(new Uint8Array(16)));
      localStorage.setItem(id,salt);
    }
    if(!/^[a-f0-9]{32}$/.test(salt))return "";
    const bytes=new TextEncoder().encode(JSON.stringify([salt,project]));
    return "b1.rooms.view."+hex(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)));
  }
  async function restoreView(target){
    let saved;
    try{
      const key=await viewKey(target.project,false);
      if(key)saved=localStorage.getItem(key);
    }catch{} // Storage may be disabled or restricted to this session.
    if(model!==target||target.chosen)return;
    mode=["2d","3d","sketch"].includes(saved)?saved:target.imported?"2d":"sketch";
    fit();enter(panel.dataset.section);
  }
  async function chooseView(next){
    if(!model?.enabled)return;
    const target=model;
    switchMode(next);
    try{
      const key=await viewKey(target.project,true);
      if(!key||target!==model||target.chosen!==next)return;
      localStorage.setItem(key,next);
    }catch{} // Keep this view usable even if no preference can be saved.
  }
  function render(s){
    const floor=s.house?.rooms?.length?s.house.rooms:s.nodes?.floor?s.nodes.rooms:[];
    if($("roomStudio").hidden||!floor?.length){
      reset();root.hidden=$("roomStudio").hidden;
      for(const id of ["apStage","apBar","apTools","apRobotPanel","apFocus"])$(id).hidden=true;
      $("roomPlanLabel").hidden=false;
      return;
    }
    // A direct login must keep the readings already permitted in the project.
    const layout=!!s.house?.setup&&(!s.house.level||!s.deviceAdmin?.active);
    const key=JSON.stringify([s.project,s.policy?.epoch,s.house?.level,layout,s.house?.hasScene,floor]);
    if(model?.key!==key){
      reset();
      model={key,project:s.project,rooms:floor,layout,enabled:layout||!!s.house?.level,imported:!!s.house?.hasScene};
      if(model.enabled)restoreView(model);
    }
    root.hidden=false;$("apBar").hidden=!model.enabled;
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
    closeMenu();
    mode=next;model.chosen=next;
    if(next==="sketch"){
      if(document.fullscreenElement===root)document.exitFullscreen().catch(()=>{});
      stop();focus=false;
    }
    fit();enter("rooms");
  }
  function openRoom(p,name){
    if(!viewing()||p!==model.project||!model.enabled)return;
    if(name){
      if(!model.rooms.some(r=>r.name===name))return;
      select.value=name;select.dispatchEvent(new Event("change"));
    }
    focus=!!name;
    if(name)switchMode("3d");else{fit();refresh();}
    $("apartment").scrollIntoView({block:"nearest"});
  }
  async function get(query,ctrl){
    const path=new URLSearchParams({project:model.project,...query});
    const response=await api("desk?"+path,undefined,ctrl.signal);
    return response.json();
  }
  function fallback(){
    switchMode("sketch");
    setText("apNote","Planansicht nicht verfügbar. Freigabe und Browser prüfen.");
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
    const query=model.layout?{apartment:"layout"}:{apartment:"live",lights:show.lights?"1":"0"};
    if(!model.layout&&show.vacuum&&$("apRobot").value){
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
  function reading(name,key){
    const value=live?.sensors[name]?.[key];
    if(value==null)return "";
    if(key==="presence")return value?"Belegt":"Frei";
    return value.toLocaleString("de-DE",{minimumFractionDigits:key==="temperature"?1:0})+
      (key==="temperature"?" °C":" %");
  }
  function lightReading(light){
    if(!light)return "Unbekannt";
    if(light.brightness>0)return light.brightness.toLocaleString("de-DE")+" %";
    return light.on?"An · 0 %":"Aus";
  }
  function summary(r,rows){
    const content=$("apReadings");
    content.replaceChildren();
    if(!r||model.layout)return;
    const add=(key,title,value,known,color)=>{
      const line=element("div",undefined,"apReading");
      const symbol=icon(key);
      if(color)symbol.style.color="rgb("+color.join(",")+")";
      line.append(symbol,element("span",title),element("strong",value));
      line.classList.toggle("apUnknown",!known);
      if(key==="lamp")line.classList.add("apLamp");
      content.append(line);
    };
    for(const [key,title] of Object.entries(metrics)){
      const value=reading(r.name,key);
      const missing=live?(live.level<3?"Ab Stufe 3":"Keine Meldung"):warning?"Unbekannt":"…";
      add(key,key==="humidity"?"Luftfeuchte":title,value||missing,!!value);
    }
    if(show.devices)for(const d of rows.filter(d=>["shelly","tuya"].includes(d.kind)&&d.reading))add("plug",d.name,d.reading,true);
    if(show.lights)for(const d of rows.filter(d=>d.kind==="wled")){
      const light=d.light;
      add("lamp",d.name,lightReading(light),!!light,light?.brightness?light.rgb:null);
    }
  }
  function refresh(){
    if(!model)return;
    const r=room(),active=enabled();
    for(const [id,key] of [["apPlan","2d"],["apSpace","3d"],["apSketch","sketch"]])pressed($(id),mode===key);
    for(const id of ["apStage","apAdjust","apLayerMenu","apTools"])$(id).hidden=!active;
    $("floorModel").toggleAttribute("hidden",!!active);
    $("apRobotPanel").hidden=!active||model.layout||!show.vacuum;
    $("roomPlanLabel").hidden=!!active;
    $("apFocus").hidden=!r||!active;
    $("apFocus").replaceChildren(icon(focus?"back":"focus"),focus?"Alle Räume":"Raum öffnen");
    $("apFull").hidden=!active||!document.fullscreenEnabled;
    if(!active)return;
    const length=n=>(n/100).toFixed(2).replace(".",",");
    const area=r?(r.width*r.depth/10000).toFixed(1).replace(".",","):"";
    setText("apSize",r?length(r.width)+" × "+length(r.depth)+" m · "+area+" m²":"");
    $("apNav").hidden=model.rooms.length<2;
    setText("apIndex",(r?model.rooms.indexOf(r)+1:"–")+" / "+model.rooms.length);
    const notes=[];
    if(model.layout)notes.push("Einrichtung · Positionen ohne Live-Daten");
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
    summary(r,rows);
    const targets=rows.filter(d=>(d.level>=2||d.canPlace||live?.layout)&&d.piece==null&&!["esp","presence","vacuum"].includes(d.kind));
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
    else {resize();draw();}
  };
  let draftField="apX";
  for(const id of Object.values(fields)){
    $(id).oninput=()=>draw();
    $(id).onfocus=()=>{draftField=id;};
  }
  $("apViewDraft").onclick=()=>{
    $("apBackToField").focus({preventScroll:true});
    $("apBackToField").scrollIntoView({block:"end",behavior:"instant"});
  };
  $("apBackToField").onclick=()=>{
    $(draftField).focus({preventScroll:true});
    $(draftField).scrollIntoView({block:"center",behavior:"instant"});
  };
  function draw(){
    if(!ready||!worker||!enabled())return;
    if(busy){pending=true;return;}
    const {clientWidth:w,clientHeight:h}=stage;
    if(w<80||h<80)return;
    // Supersample the thin plan lines even on a low-DPI display, with a fixed pixel budget.
    const dpr=Math.min(2,Math.sqrt(2300000/(w*h)));
    const devices=[],lights=[];
    const draft=place.open&&!place.hidden?position():null;
    for(const row of live?.devices||[]){
      const pose=draft?.id===row.id?draft:row.pose;
      devices.push({room:row.room,kind:row.kind,piece:row.piece,scene:row.scene,moving:row.moving,visual:gallery.get(row.id)?.visual,pose});
      const r=model.rooms.find(r=>r.name===row.room);
      if(show.lights&&r&&row.light?.brightness)lights.push({...row.light,room:r.name,placed:!!pose,
        x:r.x+(pose?.x??r.width/2),y:r.y+(pose?.y??r.depth/2),z:pose?(pose.z+(row.dimensions?.[2]||0)/2):120});
    }
    busy=true;pending=false;
    const ring=getComputedStyle(root).getPropertyValue("--ring-light").trim();
    worker.postMessage({ring,frame:++frame,w:Math.round(w*dpr),h:Math.round(h*dpr),dpr,rooms:model.rooms,
      selected:select.value,focus,devices,lights,show,angle,tilt,zoom,pan,trail:live?.trail});
  }
  function labels(){
    const holder=$("apLabels");
    const previous=holder.contains(document.activeElement)?document.activeElement.dataset.pin:null;
    holder.replaceChildren();
    if(!transform||!enabled())return;
    const {c,s,t,u,scale,dx,dy}=transform;
    const project=(x,y,z=0)=>[dx+(c*x-s*y)*scale,dy+((s*x+c*y)*t-z*u)*scale];
    const width=stage.clientWidth,height=stage.clientHeight,used=[];
    // Reserve room names before adding values. The selected room gets the first
    // slot. A displaced anchor must still point into the same projected floor.
    function fits(box,ignore){
      const {x,y,w,h}=box;
      return x>=2&&y>=2&&x+w<=width-2&&y+h<=height-2&&
        !used.some(b=>b!==ignore&&x<b.x+b.w+2&&x+w+2>b.x&&y<b.y+b.h+2&&y+h+2>b.y);
    }
    function positionTag(el,box){
      el.style.left=box.x+"px";el.style.top=box.y+"px";
    }
    function tag(text,x,y,action,style,key,r){
      if(x<0||y<0||x>width||y>height)return;
      const el=action?actionButton(text,action):element("span",text);
      el.dataset.pin=key;el.className=style;el.title=text;
      if(r&&!focus){
        const span=(Math.abs(c)*r.width+Math.abs(s)*r.depth)*scale;
        el.style.maxWidth=Math.min(width-6,r===selected?Math.max(88,span+8):Math.max(36,span-3))+"px";
      }
      holder.append(el);
      const normal=el.offsetWidth;
      const widths=r&&r!==selected&&normal>36?[normal,Math.max(36,normal*.78),36]:[normal];
      for(const limit of widths){
        if(limit<normal)el.style.maxWidth=limit+"px";
        const w=el.offsetWidth,h=el.offsetHeight;
        const middle=clamp(x-w/2,3,width-w-3);
        for(const offset of [0,-.5,.5,-1,1,-2,2]){
          const b=clamp(y-h/2+(h+3)*offset,3,height-h-3);
          const starts=[middle];
          if(r&&!focus){
            for(const other of used){
              if(other.y>=b+h+2||other.y+other.h+2<=b)continue;
              starts.push(other.x+other.w+3,other.x-w-3);
            }
            starts.sort((i,j)=>Math.abs(i-middle)-Math.abs(j-middle));
          }
          for(const a of starts){
            if(r&&!focus&&(a!==middle||offset)){
              const v=(b+h/2-y)/(t*scale),q=(a+w/2-x)/scale;
              if(Math.abs(c*q+s*v)>r.width*.4||Math.abs(c*v-s*q)>r.depth*.4)continue;
            }
            const box={x:a,y:b,w,h};
            if(!fits(box))continue;
            positionTag(el,box);used.push(box);return {el,box};
          }
        }
      }
      el.remove();
    }
    const names=[];
    const selected=room();
    const rooms=selected?[selected,...model.rooms.filter(r=>r!==selected)]:model.rooms;
    for(const r of rooms){
      if(focus&&r!==selected)continue;
      const [x,y]=project(r.x+r.width/2,r.y+r.depth/2);
      const placed=tag(r.name,x,focus?20:y,()=>chooseRoom(r,true),
        r===selected?"apName apChosen":"apName","room-"+model.rooms.indexOf(r),r);
      if(!placed)continue;
      placed.el.setAttribute("aria-pressed",String(r===selected));
      if(metric)names.push({...placed,value:reading(r.name,metric)});
    }
    const draft=place.open&&!place.hidden?position():null;
    if(show.devices)for(const d of live?.devices||[]){
      const p=draft?.id===d.id?draft:d.pose,r=model.rooms.find(r=>r.name===d.room);
      if(!p||!r||focus&&d.room!==select.value)continue;
      const [x,y]=project(r.x+p.x,r.y+p.y,p.z+(d.dimensions?.[2]||0)/2);
      const inspect=!place.open&&gallery.get(d.id)?()=>gallery.open(d.id):null;
      const status=d.reading?" · "+d.reading:d.piece==null?"":show.lights&&d.light?" · "+lightReading(d.light):
        d.online==null?" · unbekannt":d.online?" · online":" · offline";
      tag((p===draft?"Entwurf · ":"")+d.name+status,x,y-18,inspect,p===draft?"apDraft":"apPin","device-"+d.id);
    }
    for(const {el,box,value} of names){
      if(!value)continue;
      const extra=element("small",value);
      el.append(extra);
      const w=el.offsetWidth,h=el.offsetHeight;
      const next={x:box.x+(box.w-w)/2,y:box.y+(box.h-h)/2,w,h};
      if(!fits(next,box)||el.scrollWidth>w){extra.remove();continue;}
      Object.assign(box,next);positionTag(el,box);
    }
    if(previous)Array.from(holder.children).find(el=>el.dataset.pin===previous)?.focus({preventScroll:true});
  }
  function chooseRoom(r,fromPlan=false){
    select.value=r.name;
    select.dispatchEvent(new CustomEvent("change",{detail:{fromPlan}}));
  }
  function stepRoom(step){
    const rooms=model.rooms,index=rooms.indexOf(room());
    chooseRoom(rooms[index<0?0:(index+step+rooms.length)%rooms.length]);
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
    chooseRoom(r,true);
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
  $("apPrev").onclick=()=>stepRoom(-1);$("apNext").onclick=()=>stepRoom(1);
  $("apPlan").onclick=()=>chooseView("2d");$("apSpace").onclick=()=>chooseView("3d");$("apSketch").onclick=()=>chooseView("sketch");
  $("apRobot").onchange=$("apTurn").onchange=()=>{if(live)live.trail=null;refresh();poll();};
  select.addEventListener("change",event=>{
    if(!model)return;
    if(!room())focus=false;
    // A hit on a visible room should not move the camera under the pointer.
    if(!event.detail?.fromPlan){pan=[0,0];zoom=1;}
    refresh();
  });
  for(const [key,title] of Object.entries(layers)){
    const b=actionButton(title,()=>{
      show[key]=!show[key];pressed(b,show[key]);refresh();
      if(["lights","vacuum"].includes(key))poll();
    });
    b.id="apLayer"+key;pressed(b,show[key]);$("apLayers").append(b);
  }
  for(const [key,title] of Object.entries(metrics)){
    const b=actionButton(title,()=>{
      metric=metric===key?"":key;
      for(const id of Object.keys(metrics))pressed($("apLayer"+id),metric===id);
      labels();
    });
    b.id="apLayer"+key;b.prepend(icon(key));pressed(b,metric===key);$("apMetrics").append(b);
  }
  window.addEventListener("ringpalette",draw);
  new ResizeObserver(draw).observe(stage);
  document.addEventListener("visibilitychange",()=>enter(panel.dataset.section));
  return {enter,reset,render,openRoom,refreshLinks:()=>{if(enabled())poll();},refreshDevices:()=>{if(enabled())refresh();}};
};
