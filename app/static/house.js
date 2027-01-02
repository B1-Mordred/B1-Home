"use strict";
window.houseUI=({panel,sendAction,confirmAction,bind,action,reload,val,options,gallery})=>{
  const root=$("house"),el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;};
  let model=null,project="",filter="",rev=0,signature="",reading=false;
  const inputs=new Map();
  let simulation=0;
  function invalidateSimulation(){
    simulation++;
    if($("haMessage").textContent===$("haPreview").textContent)$("haMessage").textContent="";
    $("haPreview").textContent="";
  }
  const flat=x=>x.toLocaleString("de-DE");
  const sensors=()=>model.devices.filter(d=>d.fields.length);
  const lights=()=>model.setup?.lights||model.devices.filter(d=>d.kind==="wled"&&d.level>=2);
  const lampName=d=>[d.name,d.room].filter(Boolean).join(" · ");
  const item=(id,title,desc,cls)=>{
    const row=el("div",null,"haItem");row.append(el("strong",title,cls),el("small",desc));
    $(id).append(row);return row;
  };
  function reset(){
    invalidateSimulation();
    model=null;project=filter=signature="";rev++;root.open=false;root.hidden=true;
    inputs.clear();
    for(const id of ["haMap","haMapHint","haRooms","haDevices","haMembers","haScenes","haRules","haEvents","haSuggestions","haPreview","haMessage","haSelection","haPolicy","haTarget","haSource","houseCount"]){
      if($(id))$(id).replaceChildren();
    }
    for(const id of ["haName","haExample"])$(id).value="";
    for(const id of ["haComposer","haEditor","haLearn"])$(id).open=false;
    $("haValue").value="50";$("haAt").value="21:00";$("haStart").value=$("haEnd").value="00:00";
  }
  async function send(verb,value={}){
    const p=project,mark=simulation,guided=window.setupGuide.track("house");
    let result=await sendAction("house",{verb,value});
    if(result.token){
      $("stepUp").hidden=false;$("extraCode").value="";
      let ok,code;
      try{ok=await confirmAction(result.preview);code=val("extraCode");}
      finally{$("stepUp").hidden=true;$("extraCode").value="";}
      if(!ok||!panel.open||p!==project||(verb==="twin"?!gallery.isOpen(value.id):verb==="position"?panel.dataset.section!=="rooms":!root.open)){
        if(panel.open&&p===project)await sendAction("discard");
        return "Verworfen.";
      }
      result=await sendAction("confirm",{token:result.token,code});
    }
    if(verb==="simulate"){
      if(mark!==simulation||p!==project||!panel.open)return "";
      $("haPreview").textContent=result.text;
    }
    else{
      if(verb==="scene"){$("haName").value="";$("haComposer").open=false;signature="";}
      if(verb==="rule"){$("haEditor").open=false;$("haPreview").textContent="";}
      await reload();
    }
    if(p===project){
      $("haMessage").textContent=result.text;
      if(guided()&&root.open)window.setupGuide.houseChecked(verb);
    }
    return result.text;
  }
  function map(){
    const svg=$("haMap"),rooms=model.rooms,devices=model.devices;
    svg.replaceChildren();$("haRooms").replaceChildren();
    const counts=name=>devices.filter(r=>r.room===name);
    const groups=[...new Set([...rooms.map(r=>r.name),...devices.map(d=>d.room)])].sort();
    if(filter&&!groups.includes(filter)&&filter!=="-")filter="";
    function choose(name){filter=name;map();list();}
    for(const [key,title] of [["","Alle"],...groups.map(g=>[g||"-",g||"Ohne Raum"])]){
      const button=el("button",title);button.onclick=()=>choose(key);
      button.setAttribute("aria-pressed",String(key===filter));$("haRooms").append(button);
    }
    svg.toggleAttribute("hidden",!rooms.length);$("openApartment").hidden=!rooms.length;
    $("haMapHint").textContent=rooms.length?"Raum für die Hausautomation auswählen. Gerätesymbole öffnen die 3D-Ansicht. Orange kennzeichnet fehlende oder fehlerhafte Meldungen.":"Lege unter Geräte einen Grundriss an oder übernimm die Räume aus der Vermessung. Die Raumfilter funktionieren auch ohne Plan.";
    if(!rooms.length)return;
    const minX=Math.min(...rooms.map(r=>r.x)),minY=Math.min(...rooms.map(r=>r.y));
    const maxX=Math.max(...rooms.map(r=>r.x+r.width)),maxY=Math.max(...rooms.map(r=>r.y+r.depth));
    const pad=Math.max(maxX-minX,maxY-minY)*.035;
    svg.setAttribute("viewBox",[minX-pad,minY-pad,maxX-minX+2*pad,maxY-minY+2*pad].join(" "));
    function draw(parent,type,attrs,text){
      const n=document.createElementNS("http://www.w3.org/2000/svg",type);
      for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));
      if(text!=null)n.textContent=text;
      parent.append(n);return n;
    }
    for(const room of rooms){
      const {x,y,width:w,depth:h,name}=room,rows=counts(name),problems=rows.filter(d=>d.online===false).length;
      const group=draw(svg,"g",{class:filter===name?"current":""});
      const size=Math.min(Math.max(maxX-minX,maxY-minY)*.037,w/Math.max(7,name.length*.68),h*.23);
      group.onclick=()=>choose(name);
      draw(group,"rect",{x,y,width:w,height:h,rx:size*.33});
      for(const v of room.objects||[]){
        const cls=v.kind==="window"?" haWindow":v.kind==="door"?" haDoor":"";
        const box=draw(group,"rect",{class:"haObject"+cls,x:x+v.x,y:y+v.y,width:v.width,height:v.depth});
        draw(box,"title",{},v.name);
      }
      draw(group,"text",{x:x+w/2,y:y+h/2-size*.12,"font-size":size},name);
      draw(group,"text",{x:x+w/2,y:y+h/2+size*1.16,"font-size":size*.77,class:problems?"haAlert":"haTotal"},
        rows.length+" Geräte"+(problems?" · "+problems+" Hinweise":""));
    }
    refreshPins();
  }
  function refreshPins(){
    if(model)gallery?.overlay($("haMap"),model.rooms);
  }
  function list(){
    $("haSelection").textContent=filter==="-"?"Ohne Raum":filter||"Alle Geräte";
    const box=$("haDevices");box.replaceChildren();
    for(const d of model.devices){
      if(filter&&(d.room||"-")!==filter)continue;
      const readings=d.fields.map(k=>{
        const m=model.metrics[k],n=d.values[k];
        if(k==="water"&&d.level<3)return "Wassermelder · Messwerte ab Stufe 3";
        if(k==="water")return n===true?"Wasser erkannt":n===false?"Wassermelder trocken":"Wassermelder ohne aktuellen Messwert";
        return m[3]+" "+(n==null?"–":typeof n==="boolean"?(n?"Ja":"Nein"):flat(n)+" "+m[0]);
      });
      const row=item("haDevices",lampName(d),[d.via,d.detail,d.inferred?"Raum automatisch erkannt":"",
        d.hold?"Manueller Vorrang "+Math.ceil(d.hold/60)+" Min.":"",...readings].filter(Boolean).join(" · "),
        d.online===false||d.values.water===true?"haFault":d.online?"haOk":"");
      if(d.linkable&&model.level>=2&&model.rooms.length){
        const select=el("select");select.setAttribute("aria-label","Raum für "+d.name);
        select.add(new Option("Automatisch",""));
        for(const r of model.rooms)select.add(new Option(r.name,r.name));
        select.value=d.inferred?"":d.room;
        row.append(select,action("Zuordnen",()=>send("link",{id:d.id,room:select.value})));
      }
    }
    if(!box.children.length)box.textContent="Noch keine Geräte in dieser Auswahl.";
  }
  function composer(){
    const rows=lights(),sig=JSON.stringify(rows.map(r=>[r.id,r.name,r.room,r.scenes,r.maximum,r.white,r.rgb]));
    if(signature===sig)return;
    signature=sig;
    $("haMembers").replaceChildren();inputs.clear();
    for(const d of rows){
      const row=item("haMembers",lampName(d),"Maximal "+d.maximum+" %");
      const mode=el("select"),color=el("select"),percent=el("input");
      mode.setAttribute("aria-label",d.name+" Aktion");color.setAttribute("aria-label",d.name+" Farbe");
      percent.setAttribute("aria-label",d.name+" Prozent");percent.type="number";percent.min=1;percent.max=d.maximum;
      percent.value=Math.min(25,d.maximum);
      for(const [k,n] of [["","Auslassen"],["solid","Dauerlicht"],["dim","Dimmen"],["chase","Lauflicht"],["off","Ausschalten"]])mode.add(new Option(n,k));
      for(const sc of d.scenes)mode.add(new Option("Lichtbild · "+sc,"@"+sc));
      for(const c of model.colors)if(c==="warmweiß"?d.white:d.rgb)color.add(new Option(c,c));
      mode.onchange=()=>{
        color.hidden=!["solid","chase"].includes(mode.value);
        percent.hidden=color.hidden&&mode.value!=="dim";
      };
      mode.onchange();
      const line=el("div",null,"haButtons");line.append(mode,color,percent);
      row.append(line);inputs.set(d.id,{mode,color,percent});
    }
    $("haSave").disabled=!rows.length;
    if(!rows.length)$("haMembers").textContent="Zuerst eine WLED-Leuchte mit Gerätegrenze 2 oder höher einrichten.";
  }
  function scene(){
    const members=[];
    for(const [id,{mode,color,percent}] of inputs){
      const op=mode.value;if(!op)continue;
      const command=op.startsWith("@")?{op:"scene",name:op.slice(1)}:{op};
      if(!percent.hidden)command.brightness=percent.valueAsNumber;
      if(!color.hidden)command.color=color.value;
      members.push({id,command});
    }
    return send("scene",{name:val("haName").trim().toLowerCase(),members});
  }
  function source(){
    const [device,field]=val("haSource").split("/");
    return {device,field,binary:["motion","playing","presence","contact","opened","water","button","reachable"].includes(field)};
  }
  function criteria(){
    const {field,binary}=source();
    $("haTime").hidden=!!field;$("haSensor").hidden=!field;
    $("haBoundary").hidden=binary;
    options("haCompare",binary?[["on","Wird aktiv"],["off","Wird inaktiv"]]:[["below","Unter"],["above","Über"]]);
    $("haExample").placeholder=binary?"1 für aktiv, 0 für inaktiv":"Leer für aktuelle Messung";
  }
  function rule(test){
    invalidateSimulation();
    const {device,field,binary}=source(),op=val("haCompare");
    const trigger=field?{kind:"sensor",device,field,op:binary?"eq":op,value:binary?op==="on":$("haValue").valueAsNumber,
      start:val("haStart"),end:val("haEnd")}:{kind:"clock",at:val("haAt")};
    const data={scene:val("haTarget"),trigger};
    const raw=val("haExample").trim();
    if(test&&field&&raw){
      const number=Number(raw.replace(",","."));
      if(binary?!["0","1"].includes(raw):!/^[-+]?\d+(?:[.,]\d+)?$/.test(raw)||!Number.isFinite(number)){
        const hint=binary?"Für den Test 0 oder 1 eingeben.":"Testwert als Zahl mit Komma oder Punkt eingeben oder das Feld leeren.";
        throw Object.assign(Error(hint),{field:$("haExample")});
      }
      data.example=binary?number===1:number;
    }
    return send(test?"simulate":"rule",data);
  }
  function render(s){
    const available=s.house?.level||s.house?.setup;
    if(s.project!==project||!available||!!s.house.level!==!!model?.level)reset();
    if(!available)return;
    model=s.house;project=s.project;root.hidden=false;rev++;
    const edit=model.level>=2;
    $("haComposer").hidden=!edit&&!model.setup;
    $("haEditor").hidden=$("haLearn").hidden=$("haTest").hidden=!edit;
    $("haHalt").hidden=$("haMap").closest(".haLayout").hidden=$("haEditor").parentElement.hidden=
      $("haEvents").parentElement.hidden=!model.level;
    if(!model.level){
      $("houseCount").textContent=model.setup.playable?"Admin · Gruppenszenen speichern und starten":"Einrichtung · nur Gruppenszenen speichern";
      $("haScenes").replaceChildren();
      for(const name of model.setup.scenes){
        const row=item("haScenes",name,"Gespeichert");
        if(model.setup.playable?.includes(name))row.append(action("Starten",()=>send("play",{name})));
      }
      composer();
      return;
    }
    const devices=model.devices.length,rules=model.rules.filter(r=>r.enabled).length;
    // The periodic response contains only the project and the current house state.
    const mode=deviceAccess.system()?"Admin · manuell":"Bedienung Stufe "+model.level;
    $("houseCount").textContent=[devices+(devices===1?" Gerät":" Geräte"),rules+(rules===1?" aktive Regel":" aktive Regeln"),
      mode,"Automatik Stufe "+model.auto].join(" · ");
    $("haPolicy").textContent=model.canLearn?"Lernen aktiv.":"Lernen pausiert oder Gedächtnis nicht freigegeben.";
    $("haLearning").textContent=model.learning?"Lernen ausschalten und Verlauf löschen":"Lernen einschalten";
    $("haLearning").disabled=!model.learning&&!model.canEnableLearning;
    if($("haLearning").disabled)$("haPolicy").textContent=
      "Lernen aus. Einschalten erfordert Stufe 2 für das Projekt, Knoten, Smart Home und Hausautomation.";
    for(const id of ["haScenes","haRules","haSuggestions","haEvents"])$(id).replaceChildren();
    for(const r of model.scenes){
      const manual=model.setup?.playable?.includes(r.name);
      const row=item("haScenes",r.name,manual&&!r.ready?"Als Admin manuell verfügbar":r.info.split("\n").slice(r.ready?1:0).join("\n"));
      if(manual??r.ready)row.append(action("Starten",()=>send("play",{name:r.name})));
      if(edit)row.append(action("Entfernen",()=>send("deleteScene",{name:r.name})));
    }
    if(!model.scenes.length)$("haScenes").textContent="Noch keine Gruppenszene angelegt.";
    for(const r of model.rules){
      const row=item("haRules",r.summary,"Stufe "+r.need+" · "+r.status,r.enabled?"haOk":"");
      if(r.enabled)row.append(action("Pausieren",()=>send("pause",{id:r.id}),true));
      else if(edit&&model.auto>=r.need)row.append(action("Fortsetzen",()=>send("resume",{id:r.id})));
      if(edit)row.append(action("Entfernen",()=>send("deleteRule",{id:r.id})));
    }
    if(!model.rules.length)$("haRules").textContent="Wähle eine Szene, um eine Regel zu simulieren.";
    for(const r of model.proposals){
      const row=item("haSuggestions",r.name,r.at+" Uhr · "+r.brightness+" %");
      if(model.auto>=3&&!model.rules.some(x=>x.id==="habit-"+r.id))row.append(action("Übernehmen",()=>send("adopt",{id:r.id})));
    }
    if(!model.proposals.length)$("haSuggestions").textContent="Noch kein wiederkehrendes Muster.";
    for(const evt of model.events)item("haEvents",new Date(evt.stamp*1000).toLocaleString("de-DE"),evt.message);
    if(!model.events.length)$("haEvents").textContent="Noch keine Aktionen.";
    options("haTarget",model.scenes.filter(r=>r.ready).map(r=>[r.name,r.name]));
    options("haSource",[["clock","Uhrzeit"],...sensors().flatMap(d=>d.fields.map(f=>[d.id+"/"+f,lampName(d)+" · "+model.metrics[f][3]+" "+model.metrics[f][0]]))]);
    $("haArm").disabled=model.auto<3||!val("haTarget");$("haSim").disabled=!val("haTarget");
    criteria();map();list();composer();
  }
  $("haSource").onchange=()=>{$("haExample").value="";criteria();};
  $("haEditor").oninput=invalidateSimulation;
  bind("haSave",scene);bind("haSim",()=>rule(true));bind("haArm",()=>rule(false));
  bind("haLearning",()=>send("learning",{enabled:!model.learning}));
  bind("haHalt",()=>send("pauseAll"),true);bind("haTest",()=>send("diagnose"));
  const active=()=>root.open&&panel.open&&panel.dataset.section==="nodes"&&!document.hidden&&!$("confirm").open;
  setInterval(async()=>{
    if(reading||!active()||!project)return;
    const mark=rev;reading=true;
    try{
      const data=await (await api("desk?house=1",undefined,AbortSignal.timeout(4500))).json();
      if(mark===rev&&data.project===project&&active()&&JSON.stringify(data.house)!==JSON.stringify(model))render(data);
    }catch{if(mark===rev&&active()){reset();root.hidden=false;root.open=true;$("haMessage").textContent="Keine aktuelle Rückmeldung. Arbeitsbereich aktualisieren.";}}
    finally{reading=false;}
  },7000);
  return {reset,render,refreshPins,twin:value=>send("twin",value),position:value=>send("position",value)};
};
