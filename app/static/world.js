"use strict";
window.worldUI=({panel,sendAction:send,confirmAction,action,bind,options,block,val,empty,show,levels,busy,stopNotice,stationAccess,clearStationAccess})=>{
  const $w=name=>$("world"+name), get=name=>val("world"+name), put=(name,v)=>$w(name).value=v;
  const set=(name,v,state)=>name==="Status"?viewState($w(name),v,state):$w(name).textContent=v, num=name=>$w(name).valueAsNumber, yes=name=>$w(name).checked;
  const on=(key,fn)=>bind("world"+key,fn), call=(verb,value={})=>sendAction("world",{verb,value});
  const stamp=t=>new Date(t*1000).toLocaleString("de-DE");
  const controls=["Low","High","Maximum","Step","Seconds","Changes","Watts","Wh"];
  const defaults={Low:450,High:550,Maximum:60,Step:10,Seconds:120,Changes:12,Watts:25,Wh:5,Duration:20,Minutes:30,Days:30};
  let model,project="",rev=0,loop,running=false,loading=false,scan="",demo=[],trial="",photo=null,rect=null,origin=null;
  let codeTimer,kitTimer,clientState="",editId=0,unclear="";
  const visible=()=>panel.open&&panel.dataset.section==="world"&&!!project;
  const received=element("small");
  received.id="worldReceived";$w("Live").after(received);
  let lastLive="";
  function sendAction(action,data){
    const mark=rev;
    return send(action,data,()=>mark===rev&&visible()&&(data?.verb!=="pulse"||!busy()));
  }
  function updateLive(regulation){
    live(regulation);lastLive=$w("Live").textContent;
    received.textContent="Stand "+new Date().toLocaleTimeString("de-DE");
  }
  function missed(){
    set("Live",[lastLive,"Rückmeldung fehlt · Status prüfen."].filter(Boolean).join(" · "));
  }
  const selected=name=>Array.from($w(name).querySelectorAll("input:checked"),e=>e.value);
  const reveal=name=>{
    const el=$w(name);
    if(el.tagName==="DETAILS")el.open=true;
    el.scrollIntoView({block:"center"});
  };
  function checks(name,items){
    const was=selected(name);
    set(name,"");
    for(const [key,text] of items){
      const label=element("label",undefined,"toggle"),input=element("input");
      input.type="checkbox";input.value=key;input.checked=was.includes(key);
      label.append(input,document.createTextNode(text));$w(name).append(label);
    }
  }
  function forgetImage(){
    scan="";photo?.close();photo=null;rect=origin=null;
    const c=$w("Crop");c.width=1;c.hidden=true;
    put("Upload","");set("Matches","");$w("FromScan").checked=false;
  }
  function leave(){
    deselectStation();
    unclear="";
    rev++;clearInterval(loop);clearTimeout(codeTimer);clearTimeout(kitTimer);
    received.textContent=lastLive="";
    forgetImage();cancelEdit();set("Code","");set("Kit","");put("Receipt","");$w("Checked").checked=false;
    set("Doc","");$w("Doc").hidden=true;loading=false;running=false;clientState="";
    $w("Body").hidden=true;
  }
  function reset(){
    leave();project="";model=null;demo=[];trial="";
    for(const id of ["Title","Cards","Reasons","Edges","Records","Results","Versions","Clients","Targets","Events","Diagnostic","Status","Live","Simulation","Order","Found","Outputs","Gateway"])set(id,"");
    for(const id of ["Mode","Kind","Room","Lesson","Sensor","Motion","Standby","Binary"])$w(id).replaceChildren();
    put("Channel","led");
    delete $w("Request").dataset.labels;
    pairingRequests();put("Profile","full");profile();
    for(const el of $w("").querySelectorAll("input")){if(el.type==="checkbox")el.checked=false;else el.value="";}
  }
  async function enter(p){
    const fresh=project!==p;
    if(!fresh&&station&&visible()){
      try{await refresh(rev);}
      catch{deselectStation("Terminal neu auswählen. Projekt und Zugriff prüfen.");}
      return;
    }
    if(fresh){reset();project=p;for(const [id,v] of Object.entries(defaults))put(id,v);}
    else leave();
    const mark=rev;
    set("Title","Arbeitsplatz");set("Status","Lade Arbeitsplatz …","loading");
    try{
      await refresh(mark,true);
      if(mark===rev&&visible()&&(model?.level||model?.terminalSetup))loop=setInterval(pulse,3200);
    }catch{if(mark===rev)set("Status","Projekt und Zugriff prüfen. Über Aktualisieren erneut laden.","error");}
  }
  async function refresh(mark=rev,fill=false){
    loading=true;
    try{
      const data=await call("view");
      if(mark!==rev||!visible())return;
      model=data;
      const setupOnly=!data.level&&data.terminalSetup;
      $w("Body").hidden=!data.level&&!setupOnly;
      $w("Body").classList.toggle("terminalOnly",!!setupOnly);
      $w("Portable").hidden=!!setupOnly;
      if(data.level||setupOnly){
        const terminalLevel=data.terminalLevel??data.level;
        const fixedOnly=data.terminalSetup&&terminalLevel<3;
        $w("Fixed").disabled=!!fixedOnly||(!data.terminalSetup&&terminalLevel<4);
        if($w("Fixed").disabled)$w("Fixed").checked=!!fixedOnly;
        $w("Pair").disabled=!data.terminalSetup&&terminalLevel<3;
        $w("Gateway").textContent=data.gateway?"Anzeige der Anfrage mit dem Zielgerät abgleichen und auswählen. Die Kopplung ändert keine Werkzeugstufen.":"Für LAN-Terminals B1 mit ./b1 offline-terminals starten.";
        $w("Network").hidden=!data.gateway;
        pairingRequests(data.pairingRequests);clients(data,true);
        if(setupOnly){
          set("Status","Nur Festterminals einrichten · Arbeitsplatz ist gesperrt.");
          $w("Terminals").open=true;
          return;
        }
      }
      if(!data.level){deselectStation();set("Clients","");set("Status",data.enabled?"Keine Freigabe · Autonomie prüfen":"Arbeitsplatz deaktiviert","empty");return;}
      const g=data.graph;
      set("Status",levels[data.level]);
      options("worldMode",[["auto","Aus Kontext"],...Object.entries(data.modes)]);
      options("worldKind",Object.entries(data.kinds));
      options("worldRoom",[["","Projektweit"],...g.rooms.map(n=>[n,n])]);
      options("worldLesson",[[0,"Nach Tätigkeit"],...data.lessons.filter(r=>r.active).map(r=>[r.id,r.name+" · v"+r.version])]);
      const current=data.draft||data.plan;
      if(current&&fill){
        put("Goal",current.request||current.goal);put("Mode",current.mode||current.context?.mode||"auto");put("Room",current.room||"");
        put("Lesson",current.lesson||0);put("Minutes",current.minutes||30);
      }
      $w("Start").disabled=$w("Save").disabled=$w("Repair").disabled=data.level<2;
      $w("Finish").disabled=!data.plan;
      options("worldBinary",g.devices.flatMap(d=>d.versions.map(v=>[d.device+"/"+v.version,d.name+" · "+v.version.slice(0,12)+(v.tested?" · geprüft":" · neu")])));
      $w("Export").disabled=$w("Installed").disabled=!get("Binary")||data.level<3;
      checks("Targets",[...new Set(g.records.filter(r=>r.kind==="reference").map(r=>r.subject))].map(k=>[k,"Bildvergleich · "+k]));
      updateLive(data.regulation);deviceOptions();edges();memory();lessons();
      set("Diagnostic",data.diagnostic.concat([data.issues.expired+" abgelaufen · "+data.issues.unlinked.length+" Raumverweise offen"]).join("\n"));
      set("Events","");
      for(const row of data.events)$w("Events").append(element("p",stamp(row.stamp)+" · "+row.text));
      if(data.draft&&fill){const view=await call("design",data.draft);if(mark===rev)cards(view.plan,false);}
      else cards(data.plan,!!data.plan);
      if(data.instruction){
        demo=[];put("Description",data.instruction);order();reveal("Learn");$w("Name").focus();
      }
    }finally{if(mark===rev)loading=false;}
  }
  async function pulse(){
    if(!visible()||busy()||running||loading||document.hidden||$("confirm").open)return;
    const mark=rev;running=true;
    try{
      const status=await call("pulse");
      if(mark!==rev||!visible()||busy())return;
      if(!model.level&&model.terminalSetup&&status.terminalSetup&&!status.level){
        pairingRequests(status.pairingRequests);clients(status);
      }else if(!model.level||!!model.plan!==status.active)await refresh(mark);
      else{updateLive(status.regulation);pairingRequests(status.pairingRequests);clients(status);}
    }catch(e){
      if(mark===rev&&e.name!=="AbortError"){
        if(station){deselectStation("Terminalstatus nicht verfügbar. Bitte erneut auswählen.");clientState="";set("Clients","");}
        missed();
      }
    }
    finally{if(mark===rev)running=false;}
  }
  async function change(verb,args){
    const mark=rev,pre=verb==="house"?await sendAction("life",{verb,value:args}):verb==="next"?await sendAction("mission",{verb,value:args}):await call(verb,args);
    if(mark!==rev)return;
    $("stepUp").hidden=false;$("extraCode").value="";
    let ok,code;
    try{ok=await confirmAction(pre.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(mark!==rev)return;
    if(!ok){await sendAction("discard");return "Verworfen.";}
    const r=await sendAction("confirm",{token:pre.token,code});
    if(mark!==rev)return;
    if(r.pair){clearTimeout(codeTimer);set("Code","Einmalcode · "+r.pair);codeTimer=setTimeout(()=>set("Code",""),120000);}
    if(r.kit){
      clearTimeout(kitTimer);
      set("Kit",".local/nodes/transfer/"+r.file+"\nPaketcode · "+r.kit+"\n"+r.seconds+" Sekunden gültig");
      kitTimer=setTimeout(()=>set("Kit",""),r.seconds*1000);
    }
    if(verb==="pair")$w("Fixed").checked=false;
    if(verb==="transfer"){$w("Dialog").checked=false;put("Note","");}
    if(verb==="installed"){set("Kit","");put("Receipt","");$w("Checked").checked=false;}
    if(["remember","correct","finish","forget"].includes(verb)){cancelEdit();put("Value","");set("Found","");forgetImage();}
    if(verb==="teach"){demo=[];trial="";put("Description","");}
    await refresh(mark);
    if(verb==="session"&&mark===rev)panel.scrollTop=0;
    return r.text;
  }
  async function stop(verb,name=""){
    const mark=++rev;
    clearInterval(loop);running=false;loading=false;
    const report=(text,state="")=>{
      if(mark!==rev||!visible())return;
      set("Status",text,state);
      stopNotice(text,state);
    };
    report("Stopp angefordert · Bestätigung steht aus.","loading");
    try{
      const r=await api("desk",{action:"worldStop",project,verb,name});
      const data=await r.json();
      if(mark!==rev)return;
      report(data.text);set("Code","");
      if(verb==="off"||verb==="stop")updateLive({active:false,note:data.text});
      if(verb==="stop"){forgetImage();cancelEdit();set("Kit","");set("Doc","");set("Found","");}
      try{await refresh(mark);}
      catch{if(mark===rev)missed();}
    }catch{report("Stopp nicht bestätigt · Gerät vor Ort prüfen.","error");}
    finally{if(mark===rev&&visible()&&(model?.level||model?.terminalSetup))loop=setInterval(pulse,3200);}
  }
  $w("Halt").onclick=()=>stop("stop");
  $w("Off").onclick=()=>stop("off");
  $w("Disconnect").onclick=()=>stop("disconnect");
  $w("Devices").onclick=()=>show("nodes");
  $w("Audit").onclick=()=>show("power");
  function draft(){return {goal:get("Goal").trim(),room:get("Room"),mode:get("Mode"),lesson:Number(get("Lesson")),minutes:num("Minutes")};}
  function chooseMode(){
    throw Object.assign(new Error("Bitte Tätigkeit auswählen oder das Ziel eindeutiger formulieren."),{field:$w("Mode")});
  }
  for(const name of ["Goal","Room","Mode","Lesson","Minutes"])$w(name).addEventListener("input",()=>{unclear="";});
  on("Design",async()=>{
    const mark=rev,value=draft(),r=await call("design",value);
    if(mark!==rev||JSON.stringify(value)!==JSON.stringify(draft()))return;
    cards(r.plan,false);
    return "Vorschau · Geräte bleiben unverändert.";
  });
  on("Start",async()=>{
    const value=draft(),mark=rev;
    if(unclear===JSON.stringify(value))chooseMode();
    try{return await change("session",value);}
    catch(e){
      if(e.reason!=="worldMode")throw e;
      if(mark===rev&&JSON.stringify(value)===JSON.stringify(draft()))chooseMode();
    }
  });
  async function readDoc(d){
    const mark=rev,r=await call("open",{id:d.id,hash:d.hash});
    if(mark!==rev)return;
    const el=$w("Doc");el.hidden=false;el.replaceChildren(element("h4",r.name),actionButton("Schließen",()=>{el.hidden=true;el.replaceChildren();}));
    for(const part of r.rows)el.append(element("small",part.location),element("p",part.body));
    reveal("Doc");
    return "Auszug · Stand "+d.hash.slice(0,12);
  }
  function cards(p,active){
    unclear=p?.context.unclear&&!active?JSON.stringify(draft()):"";
    set("Cards","");set("Doc","");$w("Doc").hidden=true;
    $w("").dataset.mode=p?.context.mode||"";
    set("Title",p?(active?"Aktiv · ":"Vorschau · ")+p.context.title:"Arbeitsplatz");
    set("Reasons",p?[p.goal,p.context.unclear?"Bitte Tätigkeit festlegen":p.context.explicit?"Manuell gewählt":"Vermutete Tätigkeit",
        ...p.context.reasons,...p.issues].join("  ·  "):"Formuliere ein Ziel oder wähle eine Tätigkeit. Fehlende Angaben bleiben offen.");
    if(!p)return;
    if(p.light&&!active){
      if(get("Channel")!=="led")set("Outputs","");
      put("Channel","led");put("Low",p.light[0]);put("High",p.light[1]);deviceOptions();
    }
    for(const [index,phase] of p.phases.entries()){
      const card=block($w("Cards"),String(index+1).padStart(2,"0")+"  ·  "+phase.title);
      card.dataset.phase=phase.key;
      if(phase.missing)card.append(element("small","Noch keine bestätigte Quelle."));
      const list=element("ul");
      for(const line of phase.lines)list.append(element("li",line));
      card.append(list);
      const jump=(label,id)=>card.append(actionButton(label,()=>show(id)));
      if(phase.key==="drawing"){
        for(const doc of p.docs)card.append(action(doc.name,()=>readDoc(doc)));
        if(!$("dimensionNav").hidden)jump("Maßvergleich","dimensions");
        jump("Quellen","sources");
      }else if(phase.key==="measure"){
        card.append(actionButton("Regelung prüfen",()=>reveal("Control")));jump("Geräte","nodes");
      }else if(phase.key==="record")card.append(actionButton("Ergebnis festhalten",()=>{
        put("Kind","checkpoint");kindChanged();if(!get("Subject"))put("Subject",p.goal.slice(0,62));reveal("Memory");$w("Value").focus();
      }));
      else if(phase.key==="inspect")card.append(actionButton("Bild vergleichen",()=>{$w("Memory").open=true;reveal("Vision");}));
      else if(phase.key==="next"&&p.job&&active){
        card.append(action("Schritt als erledigt prüfen",()=>change("next",{id:p.job})));
        jump("Auftrag öffnen","controlCenter");
      }
      else if(phase.key==="parts"&&!$("partnerNav").hidden)jump("Werkstatt","partner");
      else if(phase.key==="brief")jump("Projektwissen","sources");
      else if(p.context.mode==="day")jump("Mein Tag","personal");
      else jump("Aufträge","controlCenter");
    }
  }
  function deviceOptions(){
    const chan=get("Channel"),room=get("Room");
    const rows=model.graph.devices.filter(d=>room&&d.room===room&&d.valid);
    const select=key=>rows.filter(d=>d.parts.includes(key)).map(d=>[d.device,d.name]);
    const sensors=chan==="led"?select("lux"):chan==="fan"?select("bme"):[];
    options("worldSensor",sensors);options("worldMotion",select("motion"));
    options("worldStandby",[["","Keiner"],...sensors.filter(([id])=>id!==get("Sensor"))]);
    const possible=rows.filter(d=>d.parts.includes(chan));
    checks("Outputs",possible.map(d=>[d.device,d.name+" · max. "+d.maximum+" %"]));
    $w("Adaptive").disabled=$w("Standby").disabled=model.level<4;
    regulationState();
  }
  function regulationState(){
    const count=selected("Outputs").length;
    const missing=!["led","fan"].includes(get("Channel"))?"Bitte als Ziel Licht oder Lüfter auswählen.":
      !get("Room")?"Bitte oben einen Raum auswählen.":
      !$w("Outputs").querySelector("input")?"Im gewählten Raum ist kein passender Ausgang bereit.":
      !get("Sensor")?"Im gewählten Raum ist kein passender Messfühler bereit.":
      !get("Motion")?"Im gewählten Raum ist kein Bewegungsmelder bereit.":
      count<1||count>4?"Bitte ein bis vier Ausgänge auswählen.":"";
    $w("Simulate").disabled=!!missing;
    const tier=yes("Adaptive")||get("Standby")?4:3;
    $w("House").disabled=$w("Regulate").disabled=!!missing||model.level<tier;
    set("Simulation",missing);
  }
  $w("Control").oninput=regulationState;
  $w("Channel").onchange=()=>{
    const channel=get("Channel");
    if(channel==="led"||channel==="fan"){
      put("Low",channel==="led"?450:23);put("High",channel==="led"?550:25);
    }
    set("Outputs","");deviceOptions();
  };
  $w("Room").onchange=()=>{set("Outputs","");deviceOptions();};
  $w("Sensor").onchange=deviceOptions;
  function regulation(){
    const values={room:get("Room"),output:get("Channel"),sensor:get("Sensor"),motion:get("Motion"),standby:get("Standby"),outputs:selected("Outputs"),adaptive:yes("Adaptive")};
    for(const id of controls)values[id.toLowerCase()]=num(id);
    return values;
  }
  on("Simulate",async()=>{
    const mark=rev,values=regulation(),result=await call("simulate",values);
    if(mark!==rev||JSON.stringify(values)!==JSON.stringify(regulation()))return;
    set("Simulation",result.text);return "Simulation beendet.";
  });
  on("Regulate",()=>change("control",regulation()));
  on("House",()=>change("house",{control:regulation(),minutes:30}));
  function live(r){
    $w("Off").disabled=!r.active;
    set("Live",r.active?[r.note,r.sensor,(r.value??"–")+(r.config.output==="led"?" lx":" °C"),r.level+" %",r.updates+" Änderungen",r.wh+" Wh",r.seconds+" s"].join("  ·  "):r.note);
  }
  function edges(){
    set("Edges","");
    const needle=get("Filter").trim().toLowerCase();
    const rows=model.graph.edges.filter(e=>[e.subject,e.relation,e.value,e.room,e.origin].join(" ").toLowerCase().includes(needle));
    $w("Edges").append(element("small",rows.length+" Beziehungen · bis zu 100 Treffer"));
    for(const r of rows.slice(0,100))block($w("Edges"),r.subject+"  ·  "+r.relation+"  ·  "+r.value,
      [r.room,r.origin,r.confidence,stamp(r.stamp),r.expires?"gültig bis "+stamp(r.expires):""].filter(Boolean).join("  ·  "));
  }
  $w("Filter").oninput=edges;
  function kindChanged(){$w("RelationLabel").hidden=get("Kind")!=="link";}
  $w("Kind").onchange=kindChanged;
  function memory(){
    kindChanged();set("Records","");
    for(const row of model.graph.records){
      const card=block($w("Records"),row.subject+" · "+row.relation+" · "+row.value,
        [row.room,row.origin,stamp(row.stamp),"bis "+stamp(row.expires)].filter(Boolean).join("  ·  "));
      card.append(actionButton("Korrigieren",()=>{
        editId=row.id;put("Kind",row.kind);kindChanged();put("Subject",row.subject);put("Value",row.value);
        put("Room",row.room);deviceOptions();put("Relation",row.relation);
        put("Days",Math.max(1,Math.ceil((row.expires-Date.now()/1000)/86400)));
        $w("CancelEdit").hidden=false;set("Save","Korrektur prüfen");reveal("Value");
      }));
      card.append(action("Vergessen",()=>change("forget",{id:row.id})));
    }
  }
  function note(finish){
    const kind=finish?"checkpoint":get("Kind");
    const a={kind,subject:get("Subject"),value:get("Value"),room:get("Room"),days:num("Days")};
    if(kind==="link")a.relation=get("Relation");
    if(kind==="reference"||kind==="location"&&yes("FromScan"))a.scan=scan;
    return a;
  }
  on("Find",async()=>{set("Found",(await call("find",{subject:get("Subject")})).text);});
  function cancelEdit(){
    if(editId){put("Subject","");put("Value","");}
    editId=0;set("Save","Eintrag prüfen");$w("CancelEdit").hidden=true;
  }
  $w("CancelEdit").onclick=cancelEdit;
  on("Save",()=>editId?change("correct",{id:editId,note:note(false)}):change("remember",note(false)));
  on("Finish",()=>change("finish",note(true)));
  const canvas=$w("Crop");
  function draw(){
    const ctx=canvas.getContext("2d");ctx.drawImage(photo,0,0,canvas.width,canvas.height);
    if(rect){ctx.lineWidth=3;ctx.strokeStyle="#58eed9";ctx.strokeRect(...rect);}
  }
  function coords(e){
    const b=canvas.getBoundingClientRect();
    return [Math.max(0,Math.min(canvas.width,(e.clientX-b.left)*canvas.width/b.width)),Math.max(0,Math.min(canvas.height,(e.clientY-b.top)*canvas.height/b.height))];
  }
  canvas.onpointerdown=e=>{origin=coords(e);canvas.setPointerCapture(e.pointerId);scan="";set("Matches","");};
  canvas.onpointermove=e=>{
    if(!origin)return;
    const [x,y]=coords(e),[u,v]=origin;
    rect=[Math.min(x,u),Math.min(y,v),Math.abs(x-u),Math.abs(y-v)];draw();
  };
  canvas.onpointerup=canvas.onpointercancel=()=>{origin=null;};
  $w("Upload").onchange=async()=>{
    const file=$w("Upload").files[0],mark=rev;
    forgetImage();
    try{
      if(!file||file.size>15000000)throw Error();
      const f=await createImageBitmap(file);
      if(mark!==rev||photo){f.close();return;}
      photo=f;
      const scale=Math.min(1,1100/Math.max(f.width,f.height));
      canvas.width=f.width*scale;canvas.height=f.height*scale;canvas.hidden=false;draw();
    }catch{set("Matches","Bild prüfen · höchstens 15 MB.");}
  };
  $w("Clear").onclick=forgetImage;
  on("Inspect",async()=>{
    if(!photo)return "Bild wählen.";
    const img=photo,area=rect,[x,y,w,h]=area||[0,0,canvas.width,canvas.height],scale=photo.width/canvas.width;
    if(Math.min(w,h)<32)return "Größeren Ausschnitt wählen.";
    const clip=element("canvas");clip.width=w;clip.height=h;
    clip.getContext("2d").drawImage(photo,x*scale,y*scale,w*scale,h*scale,0,0,w,h);
    const res=await call("image",{image:clip.toDataURL("image/jpeg",.9).split(",")[1]});
    if(photo!==img||area!==rect)return;
    scan=res.scan;
    set("Matches",[(res.candidate?"Ähnlich · "+res.candidate:"Keine eindeutige Zuordnung"),...res.hits.map(v=>v.subject+" · "+v.score+"/100"),
      res.change!==undefined?"Abweichung zur letzten Aufnahme · "+res.change+"/100":"",res.regions?.join(" · ")].filter(Boolean).join("\n"));
    if(res.candidate)put("Subject",res.candidate);
    else{put("Kind","reference");kindChanged();}
    return "Ausschnitt geprüft · zum Speichern oben den Eintrag bestätigen.";
  });
  function order(){
    trial="";set("Results","");$w("Teach").disabled=true;
    set("Order",demo.map(k=>model.labels[k]).join(" → ")||"Beschreibung verwenden");
  }
  function lessons(){
    set("Choices","");set("Versions","");order();
    for(const [key,title] of Object.entries(model.labels))$w("Choices").append(actionButton(title,()=>{
      if(!demo.includes(key))demo.push(key);order();
    }));
    for(const r of model.lessons){
      const card=block($w("Versions"),r.name+" · v"+r.version+(r.active?" · aktiv":""),r.recipe.cards.map(k=>model.labels[k]).join(" → "));
      if(!r.active)card.append(action("Erneut testen und aktivieren",()=>change("restore",{id:r.id})));
      card.append(action("Löschen",()=>change("retire",{id:r.id})));
    }
  }
  $w("Undo").onclick=()=>{demo.pop();order();};
  $w("Name").oninput=$w("Description").oninput=order;
  on("Trial",async()=>{
    order();const mark=rev,proposal=()=>JSON.stringify([get("Name"),get("Description"),demo]),signature=proposal();
    const res=await call("trial",{name:get("Name"),description:get("Description"),cards:demo});
    if(mark!==rev||proposal()!==signature)return;
    trial=res.trial;$w("Teach").disabled=model.level<2;
    set("Results",res.cards.map(k=>model.labels[k]).join(" → ")+"\n"+res.cases.map(o=>o.name+" · "+o.shown+" verfügbar, "+o.missing+" offen").join("\n"));
    return "Drei Prüfungen im Studio bestanden.";
  });
  on("Teach",()=>change("teach",{trial}));
  function profile(){
    $w("Talk").disabled=get("Profile")==="display";
    $w("Camera").disabled=get("Profile")!=="full";
    for(const k of ["Talk","Camera"])if($w(k).disabled)$w(k).checked=false;
  }
  $w("Profile").onchange=profile;
  on("Pair",()=>change("pair",{fixed:yes("Fixed"),profile:get("Profile"),name:get("Station"),room:get("Place"),talk:yes("Talk"),camera:yes("Camera"),minutes:num("Duration"),...(get("Request")?{request:get("Request")}:{})}));
  function pairingRequests(labels=[]){
    const select=$w("Request"),was=select.value;
    if(JSON.stringify(labels)===select.dataset.labels)return;
    select.dataset.labels=JSON.stringify(labels);
    select.replaceChildren(new Option("Einmalcode erzeugen",""));
    for(const label of labels)select.add(new Option("Ohne Code · "+label,label));
    if(labels.includes(was))select.value=was;
  }
  let station=null,stationRows=[];
  const stationLabel=r=>r.displayName?r.displayName+" · "+r.name:r.name;
  const audio={ready:"Mikrofon bereit",busy:"Sprache aktiv",blocked:"Mikrofon prüfen",off:"Mikrofon aus"};
  function deselectStation(message=""){
    clearStationAccess();
    if(!$("voiceTerminal").hidden)$("voicePanel").close();
    station=null;stationRows=[];
    $w("StationPanel").hidden=true;
    for(const field of ["Label","Room","Minutes"])put("Station"+field,"");
    for(const field of ["Talk","Camera","Shared"])$w("Station"+field).checked=false;
    for(const field of ["Title","State","Reason","Info","AccessHint","VoiceHint"])set("Station"+field,"");
    set("StationNotice",message);
  }
  function capabilities(){
    $w("StationTalk").disabled=get("StationProfile")==="display";
    $w("StationCamera").disabled=get("StationProfile")!=="full";
    for(const k of ["StationTalk","StationCamera"])if($w(k).disabled)$w(k).checked=false;
  }
  $w("StationProfile").onchange=capabilities;
  function showStation(r,choose=false){
    const reload=station?.key!==r.key||station.revision!==r.revision;
    if(reload){
      clearStationAccess();
      if(!$("voiceTerminal").hidden)$("voicePanel").close();
      put("StationLabel",r.displayName);put("StationRoom",r.room);put("StationProfile",r.profile);
      put("StationMinutes",r.minutes);
      for(const field of ["Talk","Camera","Shared"])$w("Station"+field).checked=r[field.toLowerCase()];
      capabilities();
    }
    station=r;
    $w("StationPanel").hidden=false;
    set("StationTitle",stationLabel(r)+" · "+r.room);
    set("StationState",[project,r.fixed?"Festgerät":"Auf Zeit",r.online?"Verbunden":"Nicht verbunden",
      r.client&&r.client+" v"+r.build,r.online&&audio[r.audio],r.active?"Übergabe aktiv":r.feed?"Raumdaten aktiv":"Keine Übergabe"].filter(Boolean).join(" · "));
    set("StationReason",r.reason);
    $w("StationFields").disabled=!r.editable;
    set("StationInfo",r.profile==="display"?"Nur Anzeige · keine Stimmabfrage und kein Bildvergleich.":
      "Mikrofon und Ton direkt am Terminal freigeben. Aktivierungswort, Vorlesen und Nachtansicht sind lokale Optionen, soweit vom Gerät unterstützt.");
    set("StationVoiceHint","Sprache · "+(r.voiceReason||"Eingang term/"+r.name+" freigegeben"));
    set("StationAccessHint","Geräterechte · "+(r.deviceReason||"Einzelne Geräte mit dem lokalen Code freigeben."));
    $w("StationDevices").disabled=!!r.deviceReason;
    if(r.deviceReason)clearStationAccess();
    if(choose){
      set("StationNotice","");
      $w("StationTitle").focus();reveal("StationPanel");
      for(const b of $w("Clients").querySelectorAll("[aria-pressed]"))b.setAttribute("aria-pressed",String(b.dataset.station===r.key));
    }
  }
  async function reopenAccess(scope){
    const row=stationRows.find(r=>r.key===scope.key);
    if(!visible()||station||scope.project!==project||!row||row.revision!==scope.revision||
       row.stale||row.deviceReason)throw new Error("Terminal erneut auswählen. Projekt und Zugriff prüfen.");
    showStation(row,true);
    await stationAccess(row);
  }
  async function currentStation(){
    const prior=station,mark=rev;
    if(!prior||prior.project!==project)throw new Error("Terminal erneut auswählen.");
    const status=await call("pulse");
    if(mark!==rev||station!==prior||!visible())throw new Error("Auswahl geändert.");
    clients(status);
    if(!station||station.key!==prior.key||station.revision!==prior.revision)throw new Error("Terminal geändert. Angaben prüfen.");
    return station;
  }
  on("StationSave",async()=>{
    const r=await currentStation();
    if(!r.editable)throw new Error(r.reason);
    return change("station",{key:r.key,revision:r.revision,displayName:get("StationLabel").trim(),
      room:get("StationRoom").trim(),minutes:num("StationMinutes"),profile:get("StationProfile"),
      shared:yes("StationShared"),talk:yes("StationTalk"),camera:yes("StationCamera")});
  });
  on("StationDevices",async()=>{
    const r=await currentStation();
    if(r.deviceReason)throw new Error(r.deviceReason);
    return stationAccess(r);
  });
  on("StationPersonal",async()=>{
    const r=await currentStation();
    if(r.stale||!window.voiceUI.terminalRights(project,r.name,r.voiceReason))
      throw new Error("Persönliche Rechte nicht verfügbar. Projekt, Stimmprofile und lokale Sprachfreigabe prüfen.");
  });
  async function revokeStation(r){
    const mark=rev;
    const out=await call("stationRevoke",{key:r.key});
    if(mark===rev)await refresh(mark);
    return out.text;
  }
  function clients(data,force=false){
    const rows=(data.stations||[]).filter(r=>r.project===project&&r.key);
    const summary=JSON.stringify(rows.map(r=>({...r,remaining:Math.ceil(r.remaining/60)})));
    if(!force&&clientState===summary)return;
    clientState=summary;set("Clients","");
    if(station){
      const current=rows.find(r=>r.key===station.key);
      if(current)showStation(current);
      else deselectStation("Diese Kopplung ist nicht mehr verfügbar.");
    }
    stationRows=rows;
    for(const r of rows){
      const card=block($w("Clients"),stationLabel(r)+" · "+r.room,[
        r.stale?"Rechte geändert · neu koppeln":r.online?"verbunden":"wartet",
        r.personalOnly?"nur persönliche Befehle":r.active?"Übergabe aktiv":r.feed?"Raumdaten aktiv":"keine Übergabe",
        r.fixed?"Festgerät":Math.ceil(r.remaining/60)+" min",
        r.client&&r.client+" v"+r.build,r.online&&audio[r.audio]
      ].filter(Boolean).join(" · "));
      const edit=actionButton("Konfigurieren",()=>{
        if(!busy()&&visible()&&stationRows.includes(r))showStation(r,true);
      });
      edit.setAttribute("aria-pressed",String(r.key===station?.key));
      edit.dataset.station=r.key;
      card.append(edit);
      if(r.online&&!r.personalOnly&&model.plan)card.append(action("Stand übergeben",()=>change("transfer",{name:r.name,key:r.key,note:get("Note"),dialog:yes("Dialog"),objects:r.camera?selected("Targets"):[]})));
      card.append(action(r.fixed?"Kopplung widerrufen":"Trennen",()=>revokeStation(r),true));
    }
  }
  function kit(verb){
    const [device,version]=get("Binary").split("/");
    const args={device,version,checked:yes("Checked")};
    if(verb==="installed")args.receipt=get("Receipt");
    return change(verb,args);
  }
  on("Export",()=>kit("portable"));on("Installed",()=>kit("installed"));
  on("Repair",()=>change("repair",{}));
  return {enter,reset,leave,reopenAccess};
};
