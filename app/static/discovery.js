"use strict";
window.discoveryUI=({shelly,tuya,panel,sendAction,confirmAction,bind,whenIdle,reload,val,gallery,robots=()=>{},setupRobot,openIR,openLight,changed=()=>{}})=>{
  const status={waiting:"Warte auf erste Meldung",ready:"Suche aktiv",partial:"Ein Suchdienst ist ausgefallen",
    interface:"Keine passende LAN-Schnittstelle",error:"Suchdienst prüfen",stale:"Keine aktuelle Netzwerkmeldung"};
  let power=null;
  let scope="",model=null,selected="",version=0,reading=false;
  const text=(id,value)=>$(id).textContent=value;
  const current=()=>model?.devices.find(r=>r.id===selected&&r.editable);
  const title=r=>[r.display||r.name||r.title,r.room].filter(Boolean).join(" · ");
  const fresh=r=>!r.saved&&(!r.managed||r.unassigned);
  let lab=null,labAt=0,waitTimer;
  const sensor=()=>lab?.devices.find(row=>row.id===val("adapterDevice"));
  function resetLab(){
    clearTimeout(waitTimer);
    lab=null;$("adapterPanel").hidden=true;
    $("adapterImport").open=$("adapterVersions").open=false;
    $("adapterDoc").value="";
    for(const id of ["adapterGrants","adapterCount","adapterIntro","adapterInfo","adapterLibrary","adapterResult","adapterDevice","adapterVersion"])text(id,"");
  }
  function showSensor(change=false){
    clearTimeout(waitTimer);
    const row=sensor();
    $("adapterSelection").hidden=!row;
    if(!row){window.setupGuide.sensorVersion("");text("adapterInfo","");text("adapterResult","");text("adapterVersion","");return;}
    const old=change?"":val("adapterVersion");
    const versions=lab.versions.filter(r=>row.versions.includes(r.digest));
    const choice=versions.find(r=>r.digest===old)||versions.find(r=>r.digest===row.current)||versions[0];
    const select=$("adapterVersion");
    select.replaceChildren(...versions.map(r=>new Option("V"+r.revision+" · "+r.origin+" · "+r.passed+" Tests",r.digest)));
    if(choice)select.value=choice.digest;
    window.setupGuide.sensorVersion(choice?.digest);
    select.disabled=!choice;
    const remaining=Math.max(0,Math.ceil(((row.retryMs||0)-(performance.now()-labAt))/1000));
    const mayRead=Boolean(row.saved&&(lab.manual||lab.level>=3)&&choice&&!remaining);
    if(remaining)waitTimer=setTimeout(()=>showSensor(),Math.min(1000,Math.max(1,labAt+row.retryMs-performance.now())));
    $("adapterTrial").disabled=!mayRead;
    $("adapterActivate").disabled=!mayRead||!lab.automatic;
    $("adapterPersist").hidden=!lab.background;
    $("adapterPersist").disabled=!mayRead||!lab.background;
    $("adapterStop").hidden=!row.active;
    text("adapterInfo",[remaining?"Nächster Lesetest in "+remaining+" s. Danach erneut bestätigen.":"",row.status,choice&&choice.mapping.join(" · "),
      !row.saved?"Für einen echten Test zuerst im Verzeichnis benennen.":lab.manual?"Admin · Einmalige Messung mit Bestätigung.":lab.level<3?"Lesetest ab Stufe 3.":!lab.automatic?"Automatische Messung ab Stufe 4 mit freigegebenen Regeln.":lab.background?"Dauerbetrieb gilt auch nach Abmeldung und Neustart. Die andere Automatik endet mit der Sitzung.":"Freigabe gilt bis zum Ende dieser Sitzung.",
      row.active?(row.permanent?"Dauerbetrieb · V":"Sitzung · V")+row.active:""].filter(Boolean).join(" · "));
    text("adapterResult",[row.result,...row.values].filter(Boolean).join(" · "));
  }
  function renderLab(data){
    if(!data?.level&&!data?.setup){resetLab();return;}
    const prev=sensor(),id=prev?.id;
    lab=data;labAt=performance.now();
    $("adapterPanel").hidden=false;
    const grants=$("adapterGrants");grants.replaceChildren();
    for(const grant of lab.persistent||[]){
      const button=document.createElement("button");
      button.textContent="Dauerbetrieb beenden · "+grant.name;
      button.onclick=async()=>{try{await adapter("stop",false,false,grant.id);}catch{text("adapterIntro","Freigabe prüfen.");}};
      grants.append(button);
    }
    $("adapterImport").hidden=lab.level<2&&!lab.setup;
    if($("adapterImport").hidden)$("adapterDoc").value="";
    text("adapterCount",lab.versions.length+" Versionen · Stufe "+lab.level);
    text("adapterIntro",lab.devices.length?
      "Entwicklung und Simulation laufen lokal. Echte Messungen erfordern eine eigene Freigabe.":
      "Kein geeigneter HTTP-Sensor gemeldet. JARVIS wartet auf einen Dienst mit Modell und Gerätekennung.");
    $("adapterDevice").replaceChildren(...lab.devices.map(r=>new Option(
      [r.name,r.room,r.model,r.id.slice(0,8),"…"+r.suffix].filter(Boolean).join(" · "),r.id)));
    if(id&&lab.devices.some(r=>r.id===id))$("adapterDevice").value=id;
    const list=$("adapterLibrary");
    list.replaceChildren();
    if(!lab.versions.length)list.textContent="Noch keine geprüften Versionen.";
    for(const r of lab.versions){
      const section=document.createElement("section"),heading=document.createElement("strong"),body=document.createElement("p");
      heading.textContent=r.name+" · V"+r.revision+" · "+r.origin+" · "+r.passed+" Tests";
      body.textContent=["GET "+r.path,...r.mapping,"Prüfsumme "+r.digest.slice(0,12)].join(" · ");
      section.append(heading,body);list.append(section);
    }
    window.setupGuide.deviceSelection("adapter",sensor()?.id||"");
    showSensor(prev?.id!==sensor()?.id||prev?.current!==sensor()?.current);
  }
  async function adapter(verb,monitor=false,permanent=false,device=""){
    const row=sensor(),project=scope;
    const guided=window.setupGuide.track("adapter",row?.id);
    async function request(action,data){
      try{return await sendAction(action,data);}
      catch(error){
        if(error.reason==="adapterWait"&&panel.open&&scope===project)await reload();
        throw error;
      }
    }
    if(verb==="stop"){
      const result=await sendAction("adapter",{verb,value:{device:device||row.id}});
      await reload();return result.text;
    }
    const value=verb==="import"?{source:val("adapterDoc")}:{device:row.id,digest:val("adapterVersion"),monitor,permanent};
    const preview=await request("adapter",{verb,value});
    $("stepUp").hidden=false;$("extraCode").value="";
    let ok,code;
    try{ok=await confirmAction(preview.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!ok||!panel.open||scope!==project||verb==="trial"&&
       (sensor()?.id!==value.device||val("adapterVersion")!==value.digest)){
      if(panel.open&&scope===project)await sendAction("discard");
      return "Verworfen.";
    }
    const result=await request("confirm",{token:preview.token,code});
    if(verb==="import")$("adapterDoc").value="";
    await reload();
    if(verb==="trial"&&!monitor&&guided()&&scope===project&&sensor()?.id===value.device&&val("adapterVersion")===value.digest)
      window.setupGuide.sensorChecked(value.device,value.digest);
    return result.text;
  }
  $("adapterDevice").onchange=()=>{
    window.setupGuide.deviceSelection("adapter",sensor()?.id||"");showSensor(true);
  };
  $("adapterVersion").onchange=()=>showSensor();
  $("adapterExample").onclick=()=>{
    if(!val("adapterDoc").trim())$("adapterDoc").value=JSON.stringify({
      family:"klimabox",path:"/status",sample:{serial:"001122334455",temp_c:21,humidity:43}
    },null,2);
  };
  bind("adapterAdd",()=>adapter("import"));
  bind("adapterTrial",()=>adapter("trial"));
  bind("adapterPersist",()=>adapter("trial",true,true));
  bind("adapterActivate",()=>adapter("trial",true));
  bind("adapterStop",()=>adapter("stop"),true);
  function visualChoice(row){
    const options=Object.entries(row?.visualOptions||{});
    const select=$("discoveryVisual");
    $("discoveryVisualLabel").hidden=!options.length;
    select.replaceChildren(new Option("Automatisch",""),...options.map(([id,text])=>new Option(text,id)));
    select.value=row?.visualManual?row.visual:"";
  }
  function clearAdapterGuide(){
    window.setupGuide.forget("shelly");
    window.setupGuide.forget("tuya");
    window.setupGuide.forget("adapter");
    window.setupGuide.forget("directory");
  }
  function reset(){
    clearAdapterGuide();
    robots([]);
    power=null;shelly?.reset();tuya?.reset();resetLab();gallery?.reset();visualChoice();
    scope="";model=null;version++;selected="";
    $("discoveryPanel").hidden=$("discoveryEdit").hidden=true;
    $("discoveryName").value=$("discoveryRoom").value=$("discoveryNote").value="";
    $("discoveryFilter").value="all";
    $("discoverySearch").value="";
    for(const id of ["discoveryList","discoverySelected","discoveryStatus","discoveryCount"])text(id,"");
  }
  const setupLinks=[[$("shDirectory"),"Shelly"],[$("tyDirectory"),"Tuya"]];
  function show(){
    const filter=val("discoveryFilter"),list=$("discoveryList");
    const terms=val("discoverySearch").trim().toLowerCase().split(/\s+/).filter(Boolean);
    const rows=model.devices.filter(r=>{
      if(filter==="new"&&!fresh(r))return false;
      if(filter==="online"&&r.online!==true)return false;
      if(filter==="offline"&&r.online===true)return false;
      if(!terms.length)return true;
      const fields=[title(r),r.title,r.kind,r.via,r.features,r.note,["valetudo","vacuum"].includes(r.kind)?"Saugroboter":""];
      const text=fields.join(" ").toLowerCase();
      return terms.every(term=>text.includes(term));
    });
    list.replaceChildren();
    if(!rows.length)list.textContent=filter==="all"&&!terms.length?"Noch keine Geräte gemeldet.":"Keine passenden Geräte.";
    for(const r of rows){
      const item=document.createElement("div");
      item.className="discoveryRow";
      function cell(tag,label){
        const el=document.createElement(tag);el.textContent=label;item.append(el);return el;
      }
      if(gallery)item.append(gallery.button(r,true));
      const head=cell("strong",title(r));
      const small=document.createElement("small");
      const variant=gallery?.linked(r.id)?.label||(r.visual?window.deviceArt.label(r):"");
      small.textContent=[r.note,r.name?r.title:"",variant!==r.title&&variant!==r.name?variant:"",r.via,r.features].filter(Boolean).join(" · ");
      head.append(small);
      const state=cell("span",r.online==null?"Unbekannt":r.online?"Online":"Offline");
      state.className="dvState"+(r.online?" available":"");
      cell("small",r.rule+(r.level?" · Stufe "+r.level:""));
      const actions=cell("div","");actions.className="dvActions";
      function action(label){
        const b=document.createElement("button");b.type="button";b.textContent=label;actions.append(b);return b;
      }
      if(r.kind==="esp"&&["IR-Hub","JARVIS-Gateway"].includes(r.title)&&openIR&&!$("nodeSetup").hidden){
        action(r.managed?"Fernbedienungen":r.title+" einrichten").onclick=()=>openIR(r);
      }
      if(r.kind==="wled"&&r.unassigned&&r.online&&openLight)
        action("Leuchte zuordnen").onclick=()=>openLight(r.id);
      if(r.kind==="camera"&&r.online)
        action("Kanal prüfen").onclick=()=>window.setupGuide.start("camera");
      if(r.kind==="terminal"&&r.online)
        action("Zur Kopplung").onclick=()=>window.setupGuide.start("terminal");
      if(r.saved&&r.online&&lab?.devices.some(d=>d.id===r.id))
        action("Sensor prüfen").onclick=()=>window.setupGuide.start("adapter",r);
      if(r.driver&&r.saved&&r.online){
        const read=action("Status lesen");
        whenIdle(read,async()=>{
          const mark=version;
          read.disabled=true;
          small.textContent="Lese Gerätestatus …";
          try{
            const out=await sendAction("equipment",{verb:"status",value:{device:r.id}});
            if(mark===version)small.textContent=out.text;
          }catch(e){if(mark===version)small.textContent=e.message;}
          finally{read.disabled=false;}
        });
      }
      if(["avr","avr-audio"].includes(r.driver)&&r.online&&r.saved&&model.level>=4){
        const select=document.createElement("select");
        select.setAttribute("aria-label","Befehl für "+title(r));
        for(const [key,label] of Object.entries({mute:"Stumm",unmute:"Ton an",quieter:"Leiser",louder:"Lauter",
          tv:"TV",bluray:"Blu-ray",game:"Spielkonsole",dvd:"DVD",sat:"SAT/CBL",cd:"CD"})){
          select.add(new Option(label,key));
        }
        actions.append(select);
        const run=action("AV-Receiver");
        whenIdle(run,async()=>{
          const mark=version,project=scope;
          run.disabled=select.disabled=true;
          try{
            const preview=await sendAction("equipment",{verb:"receiver",value:{device:r.id,command:select.value}});
            if(mark!==version||!panel.open)return;
            $("stepUp").hidden=false;$("extraCode").value="";
            let ok,code;
            try{ok=await confirmAction(preview.preview);code=val("extraCode");}
            finally{$("stepUp").hidden=true;$("extraCode").value="";}
            if(!ok||mark!==version||!panel.open){
              if(panel.open&&project===scope)await sendAction("discard");
              return;
            }
            const result=await sendAction("confirm",{token:preview.token,code});
            if(mark===version)small.textContent=result.text;
          }catch(e){if(mark===version)small.textContent=e.message;}
          finally{run.disabled=select.disabled=false;}
        });
      }
      if((r.kind==="tuya"||r.kind==="shelly")&&r.saved){
        const smart=r.kind==="tuya";
        action(smart?"Tuya":"Shelly").onclick=()=>{
          window.setupGuide.reset();
          channels(r.kind,r.id);
        };
        const unit=power?.[r.kind]?.units?.[r.id];
        if(unit){
          const readings=unit.channels.map(c=>c.reading).filter(Boolean);
          small.textContent=[small.textContent,...readings].join(" · ");
        }
      }
      if(r.online&&(r.kind==="valetudo"||(r.kind==="vacuum"&&r.unassigned))){
        if(setupRobot?.available(r)){
          action("Einrichten").onclick=()=>setupRobot.open(r);
        }else action("Zum Sauger").onclick=()=>{
          $("vacPanel").scrollIntoView({block:"start"});
          $("vacPanel").focus({preventScroll:true});
        };
      }
      if((r.kind==="media"||r.receiver)&&r.online&&!r.managed&&r.via!=="AirPlay"&&!$("mediaConnect").hidden){
        const connect=action("Einrichten");
        connect.onclick=()=>window.cinemaUI.setup("devices",r.id);
      }
      if(r.editable&&(r.online||r.saved||r.tuyaKnown)){
        const direct=model.admin&&(r.kind==="shelly"||r.kind==="tuya");
        const button=action(r.saved?"Bearbeiten":direct?"Einrichten":"Benennen");
        button.setAttribute("aria-label",button.textContent+" · "+title(r));
        button.setAttribute("aria-pressed",String(r.id===selected));
        button.onclick=()=>{
          window.setupGuide.reset();
          selected=r.id;$("discoveryName").value=r.name;$("discoveryRoom").value=r.room;$("discoveryNote").value=r.note||"";
          visualChoice(r);show();
          if(!r.saved&&(!["shelly","tuya"].includes(r.kind)||direct))window.setupGuide.found(r,()=>{
            if(selected===r.id){selected="";show();}
          },true);
          $("discoveryName").focus();
        };
      }
      list.append(item);
    }
    const r=current();
    window.setupGuide.directoryRows(model.devices);
    if(selected&&!r){
      window.setupGuide.missing("shelly",selected);
      window.setupGuide.missing("tuya",selected);
    }
    for(const [button,brand] of setupLinks){
      const kind=brand.toLowerCase();
      button.hidden=!model.admin||!model.devices.some(d=>d.kind===kind&&!d.saved&&d.editable&&(d.online||d.tuyaKnown));
      button.textContent=r?"Zum offenen Entwurf im Geräteverzeichnis":"Im Geräteverzeichnis einrichten";
    }
    $("discoveryEdit").hidden=!r;
    if(r){
      text("discoverySelected",title(r));
      $("discoveryForget").hidden=!r.saved;
      $("discoverySave").disabled=!r.online&&!r.tuyaKnown;
    }else{
      selected="";visualChoice();text("discoverySelected","");$("discoveryName").value=$("discoveryRoom").value=$("discoveryNote").value="";
    }
  }
  // Both panels use the same editor. Keep a pending name/room draft intact.
  for(const [button,brand] of setupLinks){
    button.onclick=()=>{
      if(button.hidden||!model?.admin||$("discoveryPanel").hidden)return;
      if(current()){
        $("discoveryName").focus({preventScroll:true});
        $("discoveryEdit").scrollIntoView({block:"center"});
        return;
      }
      $("discoverySearch").value=brand;
      $("discoveryFilter").value="all";
      show();
      $("discoverySearch").focus({preventScroll:true});
      $("discoveryPanel").scrollIntoView({block:"start"});
    };
  }
  function showStatus(){
    const camera={locked:"ONVIF · Freigabe zur Kamerasuche fehlt",
      disabled:"Kameradienst deaktiviert · LAN-Funde nur als Hinweis",
      empty:"Kein ONVIF-Videosender gemeldet",found:"ONVIF gemeldet · Kanäle einzeln einrichten"};
    text("discoveryStatus",[status[model.status]||"Suche inaktiv",camera[model.cameraStatus]].filter(Boolean).join(" · "));
  }
  function render(s){
    const visible=s.discovery?.level||s.discovery?.setup;
    if(scope!==s.project||!visible)reset();
    if(!visible)return;
    scope=s.project;model=s.discovery;version++;
    gallery?.sync(scope,model,s.house);
    power={shelly:s.shelly,tuya:s.tuya};shelly?.render(s);tuya?.render(s);
    renderLab(s.adapters);
    $("discoveryPanel").hidden=false;
    const rows=model.devices;
    robots(rows,model.vacuumStatus);
    text("discoveryCount","Insgesamt "+rows.filter(r=>r.online).length+" von "+rows.length+" online · "+rows.filter(fresh).length+" neu");
    showStatus();
    show();
  }
  async function send(verb){
    const row=current(),project=scope;
    if(!row||verb==="save"&&!row.online&&!row.tuyaKnown)throw new Error("Gerät erneut auswählen.");
    const value={id:row.id};
    if(verb==="save")Object.assign(value,{name:val("discoveryName").trim(),room:val("discoveryRoom").trim(),note:val("discoveryNote").trim()});
    if(verb==="save"&&row.visualOptions)value.visual=val("discoveryVisual");
    const preview=await sendAction("discovery",{verb,value});
    $("stepUp").hidden=false;$("extraCode").value="";
    let ok,code;
    try{ok=await confirmAction(preview.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!ok||scope!==project||!panel.open||selected!==row.id){
      if(panel.open&&scope===project)await sendAction("discard");
      return "Verworfen.";
    }
    const out=await sendAction("confirm",{token:preview.token,code});
    selected="";await reload();
    if(verb==="save"&&!row.saved&&scope===project&&model?.admin&&panel.open&&
       (row.kind==="shelly"||row.kind==="tuya")){
      const adapter=row.kind==="tuya"?tuya:shelly;
      adapter.open(row.id);
      if(model.devices.some(d=>d.id===row.id&&d.saved))window.setupGuide.mapped(row,adapter.wipe);
    }else if(verb==="save"&&!row.saved&&scope===project&&panel.open){
      const stored=model?.devices.find(d=>d.id===row.id&&d.saved);
      if(stored)window.setupGuide.directorySaved(stored);
    }
    return out.text;
  }
  bind("discoverySave",()=>send("save"));
  bind("discoveryForget",()=>send("forget"));
  $("discoveryFilter").onchange=()=>{
    if(selected)window.setupGuide.reset();
    selected="";if(model)show();
  };
  $("discoverySearch").oninput=$("discoveryFilter").onchange;
  const active=()=>panel.open&&["nodes","rooms"].includes(panel.dataset.section)&&!document.hidden&&!$("confirm").open;
  setInterval(async()=>{
    if(!active()||!model||reading)return;
    const mark=version;reading=true;
    try{
      const data=await (await api("desk?discovery=1",undefined,AbortSignal.timeout(4000))).json();
      if(mark!==version||!active())return;
      if(scope!==data.project){reset();changed();return;}
      if(JSON.stringify({shelly:data.shelly,tuya:data.tuya})!==JSON.stringify(power)||JSON.stringify(data.discovery)!==JSON.stringify(model)||JSON.stringify(data.adapters||null)!==JSON.stringify(lab)){
        render(data);changed();
      }else showStatus();
    }catch{
      if(mark===version){
        clearAdapterGuide();
        robots([]);
        text("discoveryStatus","Verzeichnis nicht erreichbar");
        text("discoveryCount","Status unbekannt");
        text("discoverySelected","");$("discoveryName").value=$("discoveryRoom").value=$("discoveryNote").value="";
        $("discoveryList").replaceChildren();selected="";$("discoveryEdit").hidden=true;
        power=null;shelly?.reset();tuya?.reset();resetLab();visualChoice();gallery?.reset();changed();model={devices:[],status:"error",level:-1};
      }
    }finally{reading=false;}
  },6000);
  function search(term){
    if(!model||current())return;
    $("discoverySearch").value=term;$("discoveryFilter").value="all";show();
  }
  function channels(kind,id){
    const adapter=kind==="tuya"?tuya:shelly;
    const key=id||val(kind==="tuya"?"tyDevice":"shDevice");
    const row=model?.devices.find(r=>r.id===key&&r.kind===kind&&r.saved);
    if(!row)return;
    adapter.open(key);
    window.setupGuide.mapped(row,adapter.wipe,true);
  }
  function selectSensor(id){
    if(!lab?.devices.some(d=>d.id===id&&d.saved))return false;
    $("adapterDevice").value=id;showSensor(true);return true;
  }
  return {render,reset,search,channels,sensor:selectSensor};
};

// A single, non-modal notification, shared across tabs through the project's acknowledgement.
window.deviceNoticeUI=(()=>{
  let current=null;
  const box=$("deviceNotice"),message=$("deviceNoticeText");
  async function seen(){
    if(!current)return;
    const {project,batch}=current;
    try{
      await api("discovery/seen",{project,batch});
      if(current?.batch!==batch)return;
      box.hidden=true;current=null;
    }catch(error){if(current?.batch===batch)message.textContent=error.message;}
  }
  $("deviceNoticeShow").onclick=()=>{
    if(!current)return;
    const {project,batch}=current;
    window.goWorkspace("nodes",false,opened=>{
      if(opened!==project||current?.batch!==batch||$("discoveryPanel").hidden)return;
      $("discoverySearch").value="";
      $("discoveryFilter").value="new";
      $("discoveryFilter").dispatchEvent(new Event("change"));
      $("discoveryPanel").scrollIntoView({block:"start"});
      seen();
    });
  };
  $("deviceNoticeDismiss").onclick=seen;
  return notice=>{
    if(!notice){box.hidden=true;current=null;message.textContent="";return;}
    if(notice.batch===current?.batch)return;
    current=notice;
    message.textContent=(notice.count===1?"Neu erkannt":notice.count+" neue Funde")+" · "+notice.kinds.join(", ");
    box.hidden=false;
  };
})();
