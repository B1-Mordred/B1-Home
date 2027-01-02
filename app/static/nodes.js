"use strict";
window.nodeUI=({panel,vacuum,sendAction,confirmAction,bind,options,reload,val,empty,levels,run,gallery})=>{
  let scope="",model=null,probe=null,selected="",updating=false,epoch=0;
  const number=id=>$(id).valueAsNumber;
  const set=(id,v)=>$(id).value=v;
  const checked=id=>$(id).checked;
  const active=()=>model?.devices.find(d=>d.device===val("nodeSelect"));
  const at=t=>new Date(t*1000).toLocaleString("de-DE");
  const levelOptions=levels.map((text,index)=>[index,text]);
  const names={temperature:"Temperatur",pressure:"Druck",humidity:"Feuchte",power:"Leistung",current:"Strom",motion:"Bewegung",lux:"Licht",
    led:"LED",fan:"Lüfter",signal:"Anzeige"};
  const valueText=(key,v)=>v===null?"–":key==="motion"?(v?"Ja":"Nein"):Number(v.toFixed(3)).toLocaleString("de-DE")+" "+(model.units[key]??"%");
  const outputs=o=>Object.entries(o).map(([k,v])=>names[k]+" "+valueText(k,v)).join(" · ");
  const map=$("nodeMap");
  function paint(tag,attrs={},text){
    const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));
    if(text!==undefined)el.textContent=text;
    map.append(el);
    return el;
  }
  function draw(){
    empty("nodeMap","nodeRooms");
    if(!model.rooms.length){
      map.setAttribute("viewBox","0 0 640 320");
      paint("text",{x:320,y:155,"text-anchor":"middle","font-size":23},"Noch kein Raum");
      paint("text",{x:320,y:186,"text-anchor":"middle","font-size":16},"Grundriss unten anlegen");
      return;
    }
    const minX=Math.min(...model.rooms.map(r=>r.x)),minY=Math.min(...model.rooms.map(r=>r.y));
    const w=Math.max(...model.rooms.map(r=>r.x+r.width))-minX,h=Math.max(...model.rooms.map(r=>r.y+r.depth))-minY;
    const size=Math.max(w/38,h/20,6);
    map.setAttribute("viewBox",[minX-size,minY-size,w+size*2,h+size*2].join(" "));
    for(const r of model.rooms){
      const shape=paint("rect",{x:r.x,y:r.y,width:r.width,height:r.depth,class:r.occupancy.value===true?"nodeOccupied":"nodeVacant"});
      shape.onclick=()=>loadRoom(r);
      for(const obj of r.objects){
        paint("rect",{x:r.x+obj.x,y:r.y+obj.y,width:obj.width,height:obj.depth,class:"nodeItem"});
        if(obj.width>=size*2)paint("text",{x:r.x+obj.x+obj.width/2,y:r.y+obj.y+obj.depth/2,"font-size":Math.min(size*.68,obj.width*1.6/obj.name.length),"text-anchor":"middle"},obj.name);
      }
      paint("text",{x:r.x+r.width/2,y:r.y+r.depth/2,"font-size":Math.min(size,r.width*1.5/r.name.length),"text-anchor":"middle"},r.name);
      const btn=actionButton(r.name+" · "+r.occupancy.reason,()=>loadRoom(r));
      btn.title=Object.entries(r.occupancy.sources).map(([k,v])=>k+" · "+(v?"aktiv":"inaktiv")).join(" / ");
      $("nodeRooms").append(btn);
      for(const d of model.devices.filter(d=>d.room===r.name)){
        const mark=paint("circle",{cx:r.x+d.x,cy:r.y+d.y,r:size*(active()===d ? 0.59 : 0.41),class:d.sample&&d.state==="Bereit"?"nodeReady":"nodeMissing"});
        const title=document.createElementNS(map.namespaceURI,"title");
        title.textContent=d.name+" · "+d.state;mark.append(title);
        mark.onclick=()=>{set("nodeSelect",d.device);selectDevice();};
      }
    }
    vacuum.marker();refreshPins();
  }
  function refreshPins(){
    if(model)gallery?.overlay(map,model.rooms,r=>r.kind!=="esp"||!r.managed);
  }
  function addObject(obj={}){
    const list=$("nodeObjects");
    if(list.children.length>=48)return;
    const row=element("div",undefined,"nodeObject");
    const fields=[["kind","Art","furniture"],["name","Name",""],["x","X",0],["y","Y",0],["width","Breite",50],["depth","Tiefe",50]];
    for(const [k,title,v] of fields){
      const label=element("label",title),input=element(k==="kind"?"select":"input");
      if(k==="kind")for(const [kind,name] of Object.entries(model.kinds))input.add(new Option(name,kind));
      else input.type=k==="name"?"text":"number";
      input.dataset.key=k; input.value=obj[k]??v;label.append(input);row.append(label);
    }
    row.append(actionButton("Entfernen",()=>row.remove()));list.append(row);
  }
  function loadRoom(r={}){
    set("nodeRoom",r.name||"");set("nodeWidth",r.width??400);set("nodeDepth",r.depth??350);
    set("nodeRX",r.x??Math.max(0,...model.rooms.map(q=>q.x+q.width)));set("nodeRY",r.y??0);
    $("nodeCamera").checked=!!r.camera;$("nodeVoice").checked=!!r.voice;
    empty("nodeObjects");(r.objects||[]).forEach(addObject);
    $("nodeRoomEdit").open=true;
  }
  const room=()=>({name:val("nodeRoom").trim(),width:number("nodeWidth"),depth:number("nodeDepth"),x:number("nodeRX"),y:number("nodeRY"),
    camera:checked("nodeCamera"),voice:checked("nodeVoice"),objects:[...$("nodeObjects").children].map(row=>
    Object.fromEntries([...row.querySelectorAll("[data-key]")].map(e=>[e.dataset.key,e.type==="number"?e.valueAsNumber:e.value.trim()])))});
  function setup(){
    resetGateway();
    options("nodeBoard",Object.entries(model.boards).map(([k,v])=>[k,v.name]));
    for(const id of ["nodeCap","nodeLimit"])options(id,levelOptions);
    const defaults={nodeCap:2,nodeMax:70,nodeHeat:45,nodeCurrent:1000,nodeX:10,nodeY:10,nodePct:30,nodeSeconds:30,
      nodeThreshold:80,nodeFrom:17,nodeTo:23,nodeRuns:6,nodeWh:0,nodeWidth:400,nodeDepth:350,nodeRX:0,nodeRY:0};
    for(const [id,value] of Object.entries(defaults))set(id,value);
    empty("nodeParts");
    for(const [part,title] of Object.entries(model.parts)){
      const label=element("label",undefined,"toggle"),input=element("input");
      input.type="checkbox";input.value=part;input.id="nodePart-"+part;
      label.append(input,document.createTextNode(title));
      if(model.addresses[part]){
        const sel=element("select");sel.id="nodeAddr-"+part;
        for(const addr of model.addresses[part])sel.add(new Option("0x"+addr.toString(16).toUpperCase(),addr));
        sel.setAttribute("aria-label","Adresse "+title);label.append(sel);
      }
      $("nodeParts").append(label);
    }
    if(!model.rooms.length)$("nodeRoomEdit").open=true;
  }
  const specification=()=>{
    const parts=Object.keys(model.parts).filter(k=>checked("nodePart-"+k));
    return {board:val("nodeBoard"),parts,...(val("nodeGateway")?{gateway:val("nodeGateway")} : {}),
      maximum:number("nodeMax"),thermal:number("nodeHeat"),amps:number("nodeCurrent"),
      addresses:Object.fromEntries(parts.filter(k=>model.addresses[k]).map(k=>[k,Number(val("nodeAddr-"+k))]))};
  };
  let flashSelection="";
  function version(){
    const d=active(),m=d?.versions.find(m=>m.version===val("nodeVersion"));
    const old=d?.versions.find(v=>v.version===d.active&&v.compatible&&v.tested);
    const selection=JSON.stringify([scope,d?.device,d?.active,m?.version,policyEpoch]);
    if(selection!==flashSelection)$("nodeErase").checked=$("nodeRecover").checked=false;
    flashSelection=selection;
    $("nodeDigest").textContent=m?"SHA-256 · "+m.sha+" · "+m.size+" Byte":"Noch kein Image";
    const reason=!m?.compatible?"Zuerst ein passendes Image wählen.":
      !old?"Keine aktive, geprüfte Vorversion für dieses Gerät vorhanden.":
      old.version===m.version?"Das gewählte Image ist bereits die aktive Version.":
      !d.canRecover?"Die automatische Wiederherstellung erfordert Stufe 4 für Projekt, Gerät, Smart Home und Firmware.":
      d.flashBusy?"Gerät oder USB ist noch belegt.":"";
    $("nodeRecoverHint").textContent=reason;
    $("nodeRecover").disabled=!!reason;
    if(reason)$("nodeRecover").checked=false;
    const blocked=!m?.compatible||!(d.firmwareLevel>=3)||d.flashBusy;
    $("nodeRollback").disabled=blocked||!m.tested||m.version===d.active&&d.state==="Bereit";
    $("nodeFlash").disabled=blocked;
  }
  let learning=false;
  function infrared(d,changed=false){
    const ir=d?.infrared;
    $("irPanel").hidden=!ir;
    if(changed){
      set("irRemote","");set("irButton","");set("irCarrier",38);
      empty("irKey","irVoice","irStatus");
      $("irPanel").open=!!ir;
    }
    if(!ir){
      empty("irKey");$("irSend").disabled=true;$("irDelete").hidden=true;
      return;
    }
    const ready=d.state==="Bereit"&&d.sample&&d.cap>=3;
    // A refresh must never substitute a different command for a removed key.
    options("irKey",[["","Taste auswählen"],...ir.keys.map(k=>[k.id,k.remote+" · "+k.button+" · "+k.khz+" kHz"])]);
    const key=ir.keys.find(k=>k.id===val("irKey"));
    $("irSend").disabled=!ready||!key?.control||learning;
    $("irDelete").hidden=!ir.manage||!key;
    $("irEditor").hidden=!ir.manage;
    $("irLearn").disabled=!ready||learning;
    $("irStatus").textContent=learning?"Jetzt einmal kurz die gewünschte Taste drücken. Empfang für 12 Sekunden aktiv.":
      !ready?"Hub muss bereit, online und mindestens auf Stufe 3 sein.":
      !ir.manage?"Zum Anlernen die Geräteeinrichtung öffnen.":
      ir.keys.length+" von 128 Tasten gespeichert.";
    $("irVoice").textContent=key?"Nach Sprachfreigabe · „Drücke "+key.button+" am "+key.remote+" im "+d.room+"“":"";
  }
  function selectDevice(){
    const d=active();
    $("nodeTools").hidden=!d;$("nodeHalt").disabled=!d;
    if(d){
      const changed=selected!==d.device;selected=d.device;
      if(changed){
        set("nodeLimit",d.cap);set("nodeMoveRoom",d.room);set("nodeMoveX",d.x);set("nodeMoveY",d.y);
        for(const id of ["nodeErase","nodeRecover","nodeAdapt"])$(id).checked=false;
        $("nodeFlashPanel").open=d.state==="Neu";
      }
      $("nodePlan").textContent=d.plan;
      infrared(d,changed);
      const outputs=d.spec.parts.filter(k=>["led","fan","signal"].includes(k));
      $("nodeControl").hidden=!outputs.length;
      options("nodeOut",outputs.map(k=>[k,names[k]]));
      options("nodeVersion",d.versions.map(m=>[m.version,at(m.stamp)+" · "+m.sha.slice(0,10)+(m.tested?" · geprüft":" · neu")+(d.active===m.version?" · aktiv":"")]));
      $("nodeDisarm").disabled=!d.rule;
      $("nodeProposal").hidden=!Object.keys(d.proposals).length;
      $("nodeSim").disabled=d.level<1&&!d.canSimulate||d.state!=="Bereit";
      $("nodeResume").disabled=!(d.state==="Pausiert"&&d.active&&!d.target);
      const busy=d.state!=="Bereit"||!!d.rule||!!d.command;
      $("nodeSet").disabled=busy||!d.control;
      $("nodeSet").title=d.control?"":deviceAccess.controlHint("den Ausgang",d.cap,3);
      $("nodeRule").disabled=busy||!d.canArm;
      $("nodeRule").title=d.canArm?"":"Für Regeln sind eine Automatikfreigabe und mindestens Stufe 3 erforderlich.";
    }else if(selected){
      selected="";
      infrared(null,true);
    }
    window.setupGuide.nodeChange(d?.device);
    version();draw();live();
  }
  function live(){
    const d=active(),box=$("nodeLive");
    empty("nodeLive","nodeLog");
    const mode=deviceAccess.system()?"Admin · manuell":"Stufe "+model.level;
    $("nodeLink").textContent=model.enabled?
      [model.online?"ESP · MQTT verbunden":"ESP · MQTT getrennt",model.usb?"USB aktiviert":"USB gesperrt",mode].join(" · "):
      model.floor?"ESP inaktiv · Grundriss lokal":"ESP inaktiv";
    for(const e of model.events)$("nodeLog").append(element("p",at(e.stamp)+" · "+e.text));
    if(!d){box.append(element("p","Raum anlegen, Board prüfen und Komponenten auswählen."));return;}
    box.append(element("strong",d.state+" · "+d.room+" · Stufe "+d.level),element("small",d.device),element("p",d.working||d.note));
    if(d.spec.gateway){
      const z=d.sample?.znp;
      const link=["gesperrt","wartet auf Zigbee2MQTT","TCP verbunden","Fehler bei UART oder TCP"];
      const label=d.spec.gateway==="wifi"?"WLAN":"W5500";
      box.append(element("p","CC2652P7 · "+label+" · "+(z?link[z.mode]:"kein aktueller Status")));
      if(z)box.append(element("small","UART seit Start · "+z.rx+" Byte empfangen · "+z.tx+" Byte gesendet · "+z.errors+" Unterbrechungen"));
      if(d.level<3)box.append(element("p","Die Zigbee-Verbindung erfordert Stufe 3 für Gerät, Geräte und Smart Home.","nodeWarn"));
    }
    if(d.sample){
      const metrics=element("div",undefined,"nodeMeasures");
      for(const [k,v] of Object.entries({...d.sample.values,...d.sample.levels})){
        const entry=element("span",valueText(k,v));entry.append(element("small",names[k]));metrics.append(entry);
      }
      box.append(metrics,element("small","Rückmeldung vor "+d.age+" s · Firmware "+d.sample.version.slice(0,8)));
    }
    if(d.command)box.append(element("p",(d.command.confirmed?"Bestätigt":"Ausstehend")+" · "+outputs(d.command.levels)+" · noch "+d.command.remaining+" s"));
    if(d.spec.parts.includes("power"))box.append(element("p","Heute "+d.stats.wh.toFixed(2)+" Wh in "+Math.round(d.stats.seconds/60)+" Messminuten"));
    if(d.rule)box.append(element("p","Regel bis "+at(d.rule.expires)+" · "+names[d.rule.data.output]+" bis "+d.rule.data.level+" % · "+d.stats.runs+" / "+d.rule.data.daily+" Starts"));
    if(Object.keys(d.suggestions).length)box.append(element("p","Vorschlag aus bestätigten Tests · "+outputs(d.suggestions)));
    for(const note of [...d.alerts,...d.stats.warn])box.append(element("p",note,"nodeWarn"));
  }
  let probeTimer,policyEpoch;
  function buildHint(){
    const cap=Number(val("nodeCap"));
    const hint=val("nodeGateway")&&val("nodeBoard")!=="esp32dev"?"Für das Gateway einen klassischen ESP32-WROOM wählen.":
      cap<3?"Automatischer Firmwarebau erfordert mindestens Gerätestufe 3. Auf Stufe 2 ist die einfache Zuordnung möglich.":
      !(model?.commissionLevel>=3)||cap>model.level?"Freigaben prüfen. Projekt, Geräte, Smart Home, Arbeitsplatz, Gedächtnis, persönliche Autonomie und Firmware müssen den Bau auf Stufe 3 erlauben.":
      !probe||probe.board!==val("nodeBoard")?"Zuerst den USB-Chip prüfen und das passende Boardprofil wählen.":
      !checked("nodeChecked")?"Anschlussplan und Verdrahtung prüfen und die Prüfung bestätigen.":"";
    $("nodeCommission").disabled=!!hint;
    $("nodeBuildHint").textContent=hint;
  }
  function render(s){
    const first=!model||scope!==s.project;
    if(s.policy){
      if(probe&&policyEpoch!==s.policy.epoch){
        clearTimeout(probeTimer);
        probe=null;$("nodeChecked").checked=false;empty("nodeWiring");
        $("nodeIdentity").textContent="Rechte geändert. USB-Chip erneut prüfen.";
      }
      policyEpoch=s.policy.epoch;
    }
    model=s.nodes;scope=s.project;
    $("nodeOffline").hidden=model.floor;$("nodeWorkspace").hidden=!model.floor;
    $("nodeSetup").hidden=!model.enabled;
    $("nodeLive").parentElement.hidden=!model.enabled;
    if(first){selected="";infrared(null,true);setup();}
    const list=model.rooms.map(r=>[r.name,r.name]);
    for(const id of ["nodeLocation","nodeMoveRoom"])options(id,list);
    options("nodeSelect",model.devices.map(d=>[d.device,d.name]));
    buildHint();
    selectDevice();
  }
  function reset(){
    clearTimeout(probeTimer);
    epoch++;model=null;scope=selected="";probe=null;learning=false;infrared(null,true);
    $("nodeChecked").checked=false;buildHint();
    flashSelection="";$("nodeErase").checked=$("nodeRecover").checked=false;
    $("nodeRecover").disabled=true;$("nodeRecoverHint").textContent="";
    empty("nodeObjects","nodeSelect","nodeVersion","nodeMap","nodeLive","nodeLog","nodeRooms","nodeParts","nodePlan","nodeDigest","nodeLocation","nodeMoveRoom","nodeWiring");
    $("nodeIdentity").textContent="Kein Chip gewählt";
  }
  function clearProbe(){
    clearTimeout(probeTimer);probe=null;
    $("nodeChecked").checked=false;empty("nodeWiring");
    $("nodeIdentity").textContent="Kein Chip gewählt";buildHint();
  }
  async function save(verb,value={}){
    const enrolling=["register","commission"].includes(verb);
    const valid=verb==="probe"||enrolling?window.setupGuide.deviceRequest():()=>true;
    if(enrolling)window.setupGuide.nodeGuard(value.device,value.spec);
    const pre=await sendAction("nodes",{verb,value});
    $("stepUp").hidden=false;set("extraCode","");
    let ok,code;
    try{ok=await confirmAction(pre.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;set("extraCode","");}
    if(!ok||!panel.open||!valid()){
      if(panel.open)await sendAction("discard");
      return "Verworfen.";
    }
    if(verb==="probe"){
      clearTimeout(probeTimer);
      probe=null;$("nodeChecked").checked=false;
      empty("nodeWiring");$("nodeIdentity").textContent="Kein Chip gewählt";buildHint();
    }
    const result=await sendAction("confirm",{token:pre.token,code});
    if(!valid())return "Ansicht gewechselt. Gerätestand bei Bedarf neu laden.";
    if(result.probe){
      if(!window.setupGuide.prepared(result.probe.device,result.probe.catalogId))return "Falscher USB-Chip. Anschluss prüfen.";
      clearTimeout(probeTimer);
      probeTimer=setTimeout(()=>{
        if(!probe)return;
        probe=null;$("nodeChecked").checked=false;empty("nodeWiring");
        window.setupGuide.lostProbe();
        $("nodeIdentity").textContent="Chipprüfung abgelaufen";
        buildHint();
      },300000);
      probe=result.probe;set("nodeBoard",probe.board);
      $("nodeChecked").checked=false;empty("nodeWiring");
      $("nodeIdentity").textContent=probe.device+" · "+model.boards[probe.board].name;
    }
    if(["register","commission"].includes(verb)){probe=null;$("nodeIdentity").textContent="Zugeordnet";$("nodeSetup").open=false;$("nodeChecked").checked=false;}
    if(verb==="room")$("nodeRoomEdit").open=false;
    if(["flash","rollback"].includes(verb))$("nodeErase").checked=$("nodeRecover").checked=false;
    await reload();
    if(enrolling){
      set("nodeSelect",value.device);selectDevice();
      if(active())window.setupGuide.nodeSaved(value.device);
    }
    if(verb==="irLearn"&&active()?.infrared?.keys.some(k=>k.id===result.irKey)){
      set("irKey",result.irKey);set("irButton","");infrared(active());
    }
    return result.text;
  }
  const device=(op,args={})=>save(op,{device:val("nodeSelect"),...args});
  const target=()=>({output:val("nodeOut"),level:number("nodePct"),duration:number("nodeSeconds")});
  $("nodeSelect").onchange=selectDevice;
  $("nodeVersion").onchange=()=>{$("nodeErase").checked=false;version();};
  $("nodeAddObject").onclick=()=>addObject();
  $("nodeRoomNew").onclick=()=>loadRoom();
  bind("nodeRoomSave",()=>save("room",room()));
  bind("nodeRoomRemove",()=>save("dropRoom",{name:val("nodeRoom").trim()}));
  bind("nodeProbe",()=>save("probe"));
  $("nodeSetup").onchange=e=>{
    if(e.target.id!=="nodeChecked"){$("nodeChecked").checked=false;empty("nodeWiring");}
    buildHint();
  };
  function resetGateway(){
    set("nodeGateway","");$("nodeGatewayHint").hidden=true;
    for(const input of $("nodeParts").querySelectorAll("input"))input.disabled=false;
  }
  $("nodeGateway").onchange=()=>{
    if(!val("nodeGateway")){resetGateway();return;}
    $("nodeGatewayHint").hidden=false;
    set("nodeBoard","esp32dev");
    if(!val("nodeName")||["Eckleuchte","IR-Hub"].includes(val("nodeName")))set("nodeName","JARVIS-Gateway");
    for(const k of Object.keys(model.parts)){
      const input=$("nodePart-"+k);input.checked=k==="ir";input.disabled=true;
    }
  };
  $("nodeIRExample").onclick=()=>{
    resetGateway();
    set("nodeName","IR-Hub");set("nodeBoard",probe?.board||val("nodeBoard"));set("nodeCap",3);
    for(const k of Object.keys(model.parts))$("nodePart-"+k).checked=k==="ir";
    $("nodeChecked").checked=false;empty("nodeWiring");buildHint();
  };
  $("irKey").onchange=()=>infrared(active());
  bind("irLearn",async()=>{
    const remote=val("irRemote").trim(),button=val("irButton").trim(),mark=epoch;
    if(!remote||!button)return "Fernbedienung und Taste benennen.";
    learning=true;infrared(active());
    try{return await device("irLearn",{remote,button,khz:Number(val("irCarrier"))});}
    finally{if(mark===epoch){learning=false;infrared(active());}}
  });
  bind("irDelete",()=>device("irDelete",{id:val("irKey")}));
  bind("irSend",async()=>(await sendAction("nodes",{verb:"irSend",value:{device:val("nodeSelect"),id:val("irKey")}})).text);
  $("nodeExample").onclick=()=>{
    resetGateway();
    set("nodeName","Eckleuchte");set("nodeBoard",probe?.board||"esp32dev");set("nodeMax",60);
    for(const k of Object.keys(model.parts))$("nodePart-"+k).checked=["led","lux","motion","power","bme"].includes(k);
    $("nodeChecked").checked=false;empty("nodeWiring");buildHint();
  };
  bind("nodeDraft",async()=>{
    const valid=window.setupGuide.deviceRequest(),device=probe,value=specification();
    const result=await sendAction("nodes",{verb:"draft",value});
    if(!valid()||device!==probe||JSON.stringify(value)!==JSON.stringify(specification()))return "Anschlussplan erneut prüfen.";
    $("nodeWiring").textContent=result.text;
    window.setupGuide.nodeDraft(probe?.device);
    return "Anschlussplan erstellt. Genaue Boardvariante und Verdrahtung prüfen.";
  });
  const onboard=op=>save(op,{spec:specification(),device:probe?.device||"",name:val("nodeName").trim(),cap:Number(val("nodeCap")),
    room:val("nodeLocation"),x:number("nodeX"),y:number("nodeY"),checked:checked("nodeChecked")});
  bind("nodeRegister",()=>onboard("register"));
  bind("nodeCommission",()=>onboard("commission"));
  bind("nodeCompile",()=>device("build"));
  bind("nodeResume",()=>device("resume"));
  bind("nodeFlash",()=>device("flash",{version:val("nodeVersion"),erase:checked("nodeErase"),recover:checked("nodeRecover")}));
  bind("nodeRollback",()=>device("rollback",{version:val("nodeVersion"),erase:checked("nodeErase")}));
  bind("nodeSet",()=>device("set",target()));
  const rule=()=>({...target(),threshold:number("nodeThreshold"),daily:number("nodeRuns"),budget:number("nodeWh"),start:number("nodeFrom"),end:number("nodeTo"),adapt:checked("nodeAdapt")});
  bind("nodeProposal",async()=>{
    const r=active().proposals[val("nodeOut")]||Object.values(active().proposals)[0];
    set("nodeOut",r.output);set("nodePct",r.level);set("nodeSeconds",r.duration);set("nodeThreshold",r.threshold);
    set("nodeRuns",r.daily);set("nodeWh",r.budget);set("nodeFrom",r.start);set("nodeTo",r.end);$("nodeAdapt").checked=false;
    return "Entwurf aus drei bestätigten Tests geladen. Einstellungen und Tagesbudget prüfen.";
  });
  bind("nodeSim",async()=>(await sendAction("nodes",{verb:"simulate",value:{device:val("nodeSelect"),rule:rule()}})).text);
  bind("nodeRule",()=>device("rule",{rule:rule()}));
  bind("nodeDisarm",()=>device("disarm"),true);
  bind("nodeMove",()=>device("move",{room:val("nodeMoveRoom"),x:number("nodeMoveX"),y:number("nodeMoveY")}));
  bind("nodeSaveLimit",()=>device("limit",{cap:Number(val("nodeLimit"))}));
  bind("nodeRemove",()=>device("forget"));
  $("nodeHalt").onclick=async()=>{
    try{
      const data=await (await api("desk",{action:"nodeStop",device:val("nodeSelect"),project:scope})).json();
      if(panel.open)await run(async()=>{await reload();return data.text;});
    }catch(e){error(e);}
  };
  setInterval(async()=>{
    if(!panel.open||panel.dataset.section!=="nodes"||!model?.enabled||document.hidden||$("confirm").open||updating)return;
    const mark=epoch;updating=true;
    try{
      const result=await sendAction("nodes",{verb:"status"});
      if(mark===epoch&&result.project===scope&&panel.dataset.section==="nodes")render(result);
    }catch{if(mark===epoch)$("nodeLink").textContent="ESP · Keine aktuelle Verbindung";}
    finally{updating=false;}
  },4000);
  function openIR(row){
    if(!model?.enabled)return;
    const hub=model.devices.find(d=>d.infrared?.ref===row.id);
    if(row.managed&&!hub)return;
    window.setupGuide.leave();
    if(!hub)window.setupGuide.start(row.title==="JARVIS-Gateway"?"gateway":"ir",row);
    if(hub){
      set("nodeSelect",hub.device);selectDevice();
    }
    const target=$(hub?"irPanel":"nodeSetup");
    target.open=true;
    target.scrollIntoView({block:"start"});
    $(hub?"irKey":row.title==="JARVIS-Gateway"?"nodeGateway":"nodeIRExample").focus({preventScroll:true});
  }
  return {render,reset,refreshPins,openIR,clearProbe};
};
