"use strict";
// Directory data and private apartment geometry have separate permission checks.
window.deviceGallery=(panel,{bind,save,changed,control})=>{
  const art=window.deviceArt,dialog=$("deviceView"),canvas=$("dvCanvas"),part=$("dvPart");
  let scope="",rows=[],opened="",key="",parts=null,viewer=null;
  const locations=new Map(),picker=$("dvPiece");
  let twins={},available=false,library=null,selection=null,listJob=null,meshJob=null;
  const isOpen=id=>!!id&&id===opened&&panel.open&&dialog.open;
  const number=new Intl.NumberFormat("de-DE",{maximumFractionDigits:1});
  function stopLibrary(){
    listJob?.abort();meshJob?.abort();
    listJob=meshJob=library=selection=null;
    picker.replaceChildren();
    $("dvLibrary").hidden=$("dvControl").hidden=true;
    $("dvControl").onclick=null;
    text("dvMeasure","");text("dvResult","");
  }
  const text=(id,value)=>$(id).textContent=value;
  const name=row=>row.display||row.name||art.label(row);
  const state=row=>row.online==null?"unknown":row.online?"online":"offline";
  const status=row=>({online:"Online",offline:"Offline",unknown:"Status unbekannt"})[state(row)];
  const sameRoom=(a,b)=>a&&b&&a.trim().toLowerCase()===b.trim().toLowerCase();
  const forRoom=room=>rows.filter(r=>sameRoom(r.room,room));
  function clear(){
    stopLibrary();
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
    rows=[];scope="";locations.clear();twins={};available=false;close();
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
    text("dvTitle",name(row));
    text("dvRoom",row.room?row.room+(row.inferred?" · abgeleitet":""):"Nicht zugeordnet");
    text("dvVia",row.via);
    text("dvFeatures",[row.note,row.features||row.title].filter(Boolean).join(" · "));
    text("dvRule",row.rule+(row.level?" · Stufe "+row.level:""));
    $("dvIcon").replaceChildren(art.icon(row));
    controls(row);
    if(selection)return;
    text("dvModel",art.label(row));
    text("dvKind",row.visualManual?"GEWÄHLTES MODELL":row.visual?"MODELLANSICHT":"GERÄTEKLASSE");
    text("dvHint","Schematische Ansicht. Zum Drehen ziehen, zum Zoomen Mausrad oder zwei Finger verwenden.");
    if(key===type)return;
    draw(type,window.deviceModels[type]());
  }
  function draw(type,values){
    dialog.dataset.model=key=type;parts=values;
    part.parentElement.hidden=type==="plan";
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
  function controls(row){
    const button=$("dvControl"),target=library?.control;
    button.hidden=true;button.onclick=null;
    if(["tuya","shelly"].includes(row.kind)&&row.saved){
      button.textContent=row.kind==="tuya"?"Tuya-Steuerung öffnen":"Shelly-Steuerung öffnen";
      button.onclick=()=>{close();control(row.kind,row.id);};
    }else if(target&&["wled","vacuum"].includes(row.kind)){
      button.textContent=row.kind==="wled"?"Lichtsteuerung öffnen":"Saugersteuerung öffnen";
      button.onclick=()=>{close();control(row.kind,target);};
    }else if(row.kind==="media"&&!$("mediaConnect").hidden&&row.via!=="AirPlay"&&(row.online||row.managed)){
      button.textContent=row.managed?"Mediathek öffnen":"Mediengerät einrichten";
      button.onclick=()=>{close();if(row.managed)$("openCinema").click();else window.cinemaUI.setup("devices",row.id);};
    }else return;
    button.hidden=false;
  }
  async function fetchPlan(query,job){
    const url=new URLSearchParams({project:scope,id:opened,...query});
    const result=await (await api("desk?"+url,undefined,AbortSignal.any([job.signal,AbortSignal.timeout(12000)]))).json();
    if(job.signal.aborted||result.project!==scope||!isOpen(result.id))throw Error();
    return result;
  }
  async function choose(){
    meshJob?.abort();meshJob=null;
    const row=get(opened),id=opened;
    if(!row||!library)return;
    const entry=library.models.find(m=>String(m.piece)===picker.value);
    const current=entry&&library.current===entry.piece;
    $("dvLink").hidden=true;
    $("dvUnlink").hidden=!library.saved||!library.editable;
    text("dvResult","");
    selection=entry||null;
    if(!entry){
      if(canvas.getAttribute("aria-busy")==="true")key="";
      text("dvMeasure",library.saved&&library.current==null?"Plan oder Raum geändert. Bitte neu zuordnen.":
        library.current!=null?"Vorschau der Standardansicht. Die Verknüpfung bleibt bis zum Lösen erhalten.":"Modell zur Vorschau auswählen.");
      display(row);return;
    }
    const pose=entry.pose;
    const dims=entry.dimensions.map(v=>number.format(v)).join(" × ");
    text("dvMeasure",[entry.room,dims+" cm",number.format(pose.angle)+"°",current?"Verknüpft":entry.match].filter(Boolean).join(" · "));
    text("dvKind",current?"GRUNDRISS · VERKNÜPFT":"GRUNDRISS · VORSCHAU");
    text("dvModel",entry.label);
    text("dvHint","Originalgeometrie aus dem Wohnungsplan. Ziehen zum Drehen, Mausrad oder zwei Finger zum Zoomen.");
    const job=meshJob=new AbortController();
    const scene=library.scene;
    canvas.setAttribute("aria-busy","true");
    try{
      const data=await fetchPlan({apartment:"part",piece:entry.piece,scene},job);
      if(meshJob!==job)return;
      if(data.scene!==scene||data.piece!==entry.piece||!data.mesh)throw Error();
      const [x,y,z]=data.dimensions.map(n=>n*10);
      draw("plan",[{name:entry.label,plan:data.mesh,mirrored:data.mirrored,color:data.color,
        lower:[-x/2,-y/2,0],upper:[x/2,y/2,z]}]);
      $("dvLink").hidden=!library.editable||!!entry.blocked||current;
      text("dvLink",library.saved?"Modell wechseln":"Verknüpfen");
    }catch{
      if(meshJob!==job||!isOpen(id))return;
      selection=null;picker.value="";key="";display(get(id));
      text("dvResult","Modell nicht verfügbar. Plan und Freigabe prüfen.");
    }finally{if(meshJob===job)meshJob=null;}
  }
  picker.onchange=choose;
  async function loadLibrary(force=false){
    const id=opened;
    if(!isOpen(id)||!available)return;
    listJob?.abort();
    const job=listJob=new AbortController();
    try{
      const data=await fetchPlan({apartment:"models"},job);
      if(listJob!==job||!isOpen(id)||(!force&&JSON.stringify(data)===JSON.stringify(library)))return;
      library=data;controls(get(id));
      picker.replaceChildren(new Option("Standardmodell",""));
      const groups=new Map();
      const matches=data.models.filter(m=>m.match);
      const add=(name,model)=>{
        if(!groups.has(name)){
          const group=document.createElement("optgroup");group.label=name;
          groups.set(name,group);picker.append(group);
        }
        const label=[model.label,model.match?model.room:"",model.blocked].filter(Boolean).join(" · ");
        const option=new Option(label,String(model.piece));
        option.disabled=!!model.blocked;
        groups.get(name).append(option);
      };
      for(const reason of ["Modellkennung","Gerätename","Geräteklasse"])
        for(const m of matches.filter(m=>m.match===reason))add("Vorschlag · "+reason,m);
      for(const m of data.models.filter(m=>!m.match))add(m.room,m);
      $("dvLibrary").hidden=!data.models.length&&!data.saved;
      picker.value=data.current==null?"":String(data.current);
      await choose();
      if(matches.length&&data.current==null&&!data.saved&&!selection)
        text("dvMeasure",matches.length===1?"Vorschlag · "+matches[0].label:matches.length+" passende Modelle zur Auswahl");
    }catch{
      if(listJob===job&&isOpen(id)){
        stopLibrary();display(get(id));
        text("dvResult","Grundriss nicht verfügbar. Berechtigungen prüfen.");
      }
    }finally{if(listJob===job)listJob=null;}
  }
  async function link(remove){
    const id=opened,project=scope;
    if(!isOpen(id)||!library?.editable||(!remove&&(!selection||meshJob)))return;
    const value={id,scene:remove?library.saved:library.scene,piece:remove?null:selection.piece};
    try{
      const message=await save(value);
      if(scope!==project||!isOpen(id))return;
      changed();await loadLibrary(true);
      if(scope===project&&isOpen(id))text("dvResult",message);
      return message;
    }catch(e){
      if(scope===project&&isOpen(id))text("dvResult",e.message);
      throw e;
    }
  }
  bind("dvLink",()=>link(false));bind("dvUnlink",()=>link(true));
  setInterval(()=>{if(opened&&!document.hidden&&!listJob&&!meshJob&&!$("confirm").open)loadLibrary();},6000);
  const get=id=>rows.find(r=>r.id===id);
  function open(id){
    const row=get(id);
    if(!row||!panel.open||!scope)return;
    stopLibrary();opened=id;
    if(!dialog.open)dialog.showModal();
    display(row);
    dialog.scrollTop=0;loadLibrary();
  }
  function sync(project,model,house){
    if(scope!==project||!model?.level)reset();
    if(!model?.level)return;
    scope=project;
    // House links may place a light even when the adapter has no room field.
    // Partial status updates do not include the house projection.
    if(house){
      locations.clear();
      twins=house.twins||{};available=!!house.level&&!!house.hasScene;
      if(!available)stopLibrary();
      for(const [id,twin] of Object.entries(twins))locations.set(id,{room:twin.room});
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
      const pose=twins[row.id]?.pose;
      const [x,y]=pose?position(room.x+pose.x,room.y+pose.y):
        position(room.x+room.width*(i+1)/(count+1),room.y+room.depth*.81);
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
  return {sync,reset,close,get,open,isOpen,linked:id=>twins[id],button,pins,overlay,forRoom,rooms:()=>rows.filter(r=>r.room).map(r=>r.room)};
};
