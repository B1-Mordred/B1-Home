"use strict";
// Views share only the already authorized directory projection. A model contains
// no URL, network address, credentials, device command or project-specific asset.
window.deviceGallery=panel=>{
  const art=window.deviceArt,dialog=$("deviceView"),canvas=$("dvCanvas"),part=$("dvPart");
  let scope="",rows=[],opened="",key="",parts=null,viewer=null;
  const locations=new Map();
  const text=(id,value)=>$(id).textContent=value;
  const name=row=>row.name||art.label(row);
  const state=row=>row.online==null?"unknown":row.online?"online":"offline";
  const status=row=>({online:"Online",offline:"Offline",unknown:"Status unbekannt"})[state(row)];
  const sameRoom=(a,b)=>a&&b&&a.trim().toLowerCase()===b.trim().toLowerCase();
  const forRoom=room=>rows.filter(r=>sameRoom(r.room,room));
  function clear(){
    viewer?.clear();
    canvas.removeAttribute("aria-busy");
    opened=key="";parts=null;
    part.replaceChildren();$("dvIcon").replaceChildren();
    for(const id of ["dvTitle","dvState","dvKind","dvModel","dvRoom","dvVia","dvFeatures","dvRule","dvInfo"])text(id,"");
    delete dialog.dataset.state;delete dialog.dataset.model;
  }
  function close(){
    if(dialog.open)dialog.close();
    if(opened)clear();
  }
  function reset(){
    rows=[];scope="";locations.clear();close();
  }
  dialog.onclose=()=>{if(!dialog.open&&opened)clear();};
  $("dvClose").onclick=close;
  panel.addEventListener("close",()=>{if(!panel.open)reset();});
  function select(index){
    if(!parts||!parts[index])return;
    part.selectedIndex=index;
    viewer.draw(parts,index);
  }
  part.onchange=()=>select(part.selectedIndex);
  function display(row){
    const type=art.model(row);
    dialog.dataset.state=state(row);
    text("dvState",status(row));
    text("dvTitle",row.name||row.title+" · "+row.id.slice(0,8));
    text("dvModel",art.label(row));
    text("dvKind",row.visualManual?"GEWÄHLTES MODELL":row.visual?"MODELLANSICHT":"GERÄTEKLASSE");
    text("dvRoom",row.room?row.room+(row.inferred?" · abgeleitet":""):"Nicht zugeordnet");
    text("dvVia",row.via);
    text("dvFeatures",row.features||row.title);
    text("dvRule",row.rule+(row.level?" · Stufe "+row.level:""));
    $("dvIcon").replaceChildren(art.icon(row));
    if(key===type)return; // Keep orientation, section and zoom on live updates.
    dialog.dataset.model=key=type;
    parts=window.deviceModels[type]();
    part.replaceChildren(...parts.map((p,i)=>new Option(p.name,i)));
    text("dvInfo","");
    if(!viewer){
      viewer=window.modelPreview(canvas,{
        hologram:true,info:$("dvInfo"),pick:select,
        ready:done=>canvas.setAttribute("aria-busy",String(!done))
      });
      const stage=$("dvStage");
      stage.append(...stage.querySelectorAll(".modelBar,.modelOptions"));
    }
    select(0);
  }
  const get=id=>rows.find(r=>r.id===id);
  function open(id){
    const row=get(id);
    if(!row||!panel.open||!scope)return;
    opened=id;
    if(!dialog.open)dialog.showModal();
    display(row);
    dialog.scrollTop=0;
  }
  function sync(project,model,house){
    if(scope!==project||!model?.level)reset();
    if(!model?.level)return;
    scope=project;
    // House links may place a light even when the adapter has no room field.
    // Partial status updates do not include the house projection.
    if(house){
      locations.clear();
      for(const d of house.devices||[]){
        if(d.room&&(d.linkable||d.inferred))locations.set(d.id,{room:d.room,inferred:d.inferred});
      }
    }
    rows=model.devices.map(r=>!r.room&&locations.has(r.id)?{...r,...locations.get(r.id)}:r);
    if(!opened)return;
    const row=get(opened);
    if(row)display(row);else close();
  }
  function button(row,compact=false){
    const b=document.createElement("button");
    b.type="button";b.className=compact?"dvLaunch":"dvRoomDevice";
    b.dataset.state=state(row);
    b.title="3D-Ansicht · "+name(row);
    b.setAttribute("aria-label",b.title+" · "+status(row));
    b.setAttribute("aria-haspopup","dialog");
    b.append(art.icon(row),document.createTextNode(compact?"3D":name(row)));
    if(!compact){
      const s=document.createElement("small");
      s.textContent=status(row);
      b.append(s);
    }
    b.onclick=()=>open(row.id);
    return b;
  }
  function pins(svg,room,position,size,include=()=>true){
    const list=forRoom(room.name).filter(include);
    if(!list.length)return;
    // A row of symbolic pins is separate from measured ESP / vacuum positions.
    const count=Math.min(list.length,5);
    const radius=Math.min(size,room.width/(count+1)*.39,room.depth*.091);
    for(const [i,row] of list.slice(0,count).entries()){
      const [x,y]=position(room.x+room.width*(i+1)/(count+1),room.y+room.depth*.81);
      const g=document.createElementNS(svg.namespaceURI,"g");
      const title=document.createElementNS(svg.namespaceURI,"title");
      const circle=document.createElementNS(svg.namespaceURI,"circle");
      g.setAttribute("transform","translate("+x+" "+y+") scale("+radius/16+")");
      g.setAttribute("class","devicePin");
      g.dataset.state=state(row);
      g.setAttribute("tabindex","0");g.setAttribute("role","button");
      g.setAttribute("aria-haspopup","dialog");
      title.textContent=name(row)+" · "+status(row)+" · 3D";
      g.setAttribute("aria-label",title.textContent);
      const icon=art.icon(row);
      for(const [k,v] of Object.entries({x:-10,y:-10,width:20,height:20}))icon.setAttribute(k,v);
      circle.setAttribute("r",15);
      g.append(title,circle,icon);
      g.onclick=e=>{e.stopPropagation();open(row.id);};
      g.onkeydown=e=>{
        if(e.key==="Enter"||e.key===" "){e.preventDefault();e.stopPropagation();open(row.id);}
      };
      svg.append(g);
    }
  }
  function overlay(svg,rooms,include){
    for(const node of svg.querySelectorAll(".devicePin"))node.remove();
    const view=svg.viewBox.baseVal;
    for(const room of rooms)pins(svg,room,(x,y)=>[x,y],Math.max(view.width,view.height)/27,include);
  }
  return {sync,reset,close,get,open,button,pins,overlay,forRoom,rooms:()=>rows.filter(r=>r.room).map(r=>r.room)};
};
