"use strict";
window.discoveryUI=({panel,sendAction,confirmAction,bind,reload,val})=>{
  const status={waiting:"Warte auf erste Meldung",ready:"Suche aktiv",partial:"Ein Suchdienst ist ausgefallen",
    interface:"Keine passende LAN-Schnittstelle",error:"Suchdienst prüfen",stale:"Keine aktuelle Netzwerkmeldung"};
  let scope="",model=null,selected="",version=0,reading=false;
  const text=(id,value)=>$(id).textContent=value;
  const current=()=>model?.devices.find(r=>r.id===selected&&r.editable);
  const title=r=>r.name?[r.name,r.room].filter(Boolean).join(" · "):r.title+" · "+r.id.slice(0,8);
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
    if(!row){text("adapterInfo","");text("adapterResult","");text("adapterVersion","");return;}
    const old=change?"":val("adapterVersion");
    const versions=lab.versions.filter(r=>row.versions.includes(r.digest));
    const choice=versions.find(r=>r.digest===old)||versions.find(r=>r.digest===row.current)||versions[0];
    const select=$("adapterVersion");
    select.replaceChildren(...versions.map(r=>new Option("V"+r.revision+" · "+r.origin+" · "+r.passed+" Tests",r.digest)));
    if(choice)select.value=choice.digest;
    select.disabled=!choice;
    const remaining=Math.max(0,Math.ceil(((row.retryMs||0)-(performance.now()-labAt))/1000));
    const mayRead=Boolean(row.saved&&lab.level>=3&&choice&&!remaining);
    if(remaining)waitTimer=setTimeout(()=>showSensor(),Math.min(1000,Math.max(1,labAt+row.retryMs-performance.now())));
    $("adapterTrial").disabled=!mayRead;
    $("adapterActivate").disabled=!mayRead||!lab.automatic;
    $("adapterPersist").hidden=!lab.background;
    $("adapterPersist").disabled=!mayRead||!lab.background;
    $("adapterStop").hidden=!row.active;
    text("adapterInfo",[remaining?"Nächster Lesetest in "+remaining+" s. Danach erneut bestätigen.":"",row.status,choice&&choice.mapping.join(" · "),
      !row.saved?"Für einen echten Test zuerst im Verzeichnis benennen.":lab.level<3?"Lesetest ab Stufe 3.":!lab.automatic?"Automatische Messung ab Stufe 4 mit freigegebenen Regeln.":lab.background?"Dauerbetrieb gilt auch nach Abmeldung und Neustart. Die andere Automatik endet mit der Sitzung.":"Freigabe gilt bis zum Ende dieser Sitzung.",
      row.active?(row.permanent?"Dauerbetrieb · V":"Sitzung · V")+row.active:""].filter(Boolean).join(" · "));
    text("adapterResult",[row.result,...row.values].filter(Boolean).join(" · "));
  }
  function renderLab(data){
    if(!data?.level){resetLab();return;}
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
    $("adapterImport").hidden=lab.level<2;
    if(lab.level<2)$("adapterDoc").value="";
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
    showSensor(prev?.id!==sensor()?.id||prev?.current!==sensor()?.current);
  }
  async function adapter(verb,monitor=false,permanent=false,device=""){
    const row=sensor(),project=scope;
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
    if(!ok||!panel.open||scope!==project){
      if(panel.open&&scope===project)await sendAction("discard");
      return "Verworfen.";
    }
    const result=await request("confirm",{token:preview.token,code});
    if(verb==="import")$("adapterDoc").value="";
    await reload();return result.text;
  }
  $("adapterDevice").onchange=()=>showSensor(true);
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
  function reset(){
    resetLab();
    scope="";model=null;version++;selected="";
    $("discoveryPanel").hidden=$("discoveryEdit").hidden=true;
    $("discoveryName").value=$("discoveryRoom").value="";
    $("discoveryFilter").value="all";
    for(const id of ["discoveryList","discoverySelected","discoveryStatus","discoveryCount"])text(id,"");
  }
  function show(){
    const filter=val("discoveryFilter"),list=$("discoveryList");
    const rows=model.devices.filter(r=>filter==="all"||(filter==="new"?fresh(r):(filter==="online")===(r.online===true)));
    list.replaceChildren();
    if(!rows.length)list.textContent=filter==="all"?"Noch keine Geräte gemeldet.":"Keine passenden Geräte.";
    for(const r of rows){
      const item=document.createElement("div");
      item.className="discoveryRow";
      function cell(tag,label){
        const el=document.createElement(tag);el.textContent=label;item.append(el);return el;
      }
      const state=cell("span",r.online===null?"Unbekannt":r.online?"Online":"Offline");
      state.className=r.online?"available":"";
      const head=cell("strong",title(r));
      const small=document.createElement("small");
      small.textContent=[r.name?r.title:"",r.via,r.features].filter(Boolean).join(" · ");head.append(small);
      cell("span",r.rule+(r.level?" · Stufe "+r.level:""));
      if(r.kind==="media"&&r.online&&!r.managed&&r.via!=="AirPlay"&&!$("mediaConnect").hidden){
        const connect=cell("button","Einrichten");
        connect.onclick=()=>window.cinemaUI.setup("devices",r.id);
      }
      if(r.editable&&(r.online||r.saved)){
        const button=cell("button",r.saved?"Bearbeiten":"Benennen");
        button.setAttribute("aria-label",button.textContent+" · "+title(r));
        button.setAttribute("aria-pressed",String(r.id===selected));
        button.onclick=()=>{
          selected=r.id;$("discoveryName").value=r.name;$("discoveryRoom").value=r.room;
          show();$("discoveryName").focus();
        };
      }
      list.append(item);
    }
    const r=current();
    $("discoveryEdit").hidden=!r;
    if(r){
      text("discoverySelected",r.title+" · "+r.id.slice(0,8));
      $("discoveryForget").hidden=!r.saved;
      $("discoverySave").disabled=!r.online;
    }else{
      selected="";text("discoverySelected","");$("discoveryName").value=$("discoveryRoom").value="";
    }
  }
  function render(s){
    if(scope!==s.project||!s.discovery?.level)reset();
    if(!s.discovery?.level)return;
    scope=s.project;model=s.discovery;version++;
    renderLab(s.adapters);
    $("discoveryPanel").hidden=false;
    const rows=model.devices;
    text("discoveryCount",rows.filter(r=>r.online).length+" von "+rows.length+" online · "+rows.filter(fresh).length+" neu");
    text("discoveryStatus",status[model.status]||"Suche inaktiv");
    show();
  }
  async function send(verb){
    const row=current(),project=scope;
    if(!row||verb==="save"&&!row.online)throw new Error("Gerät erneut auswählen.");
    const value={id:row.id};
    if(verb==="save")Object.assign(value,{name:val("discoveryName").trim(),room:val("discoveryRoom").trim()});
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
    selected="";await reload();return out.text;
  }
  bind("discoverySave",()=>send("save"));
  bind("discoveryForget",()=>send("forget"));
  $("discoveryFilter").onchange=()=>{selected="";if(model)show();};
  const active=()=>panel.open&&panel.dataset.section==="nodes"&&!document.hidden&&!$("confirm").open;
  setInterval(async()=>{
    if(!active()||!model||reading)return;
    const mark=version;reading=true;
    try{
      const data=await (await api("desk?discovery=1",undefined,AbortSignal.timeout(4000))).json();
      if(mark===version&&scope===data.project&&active()&&(JSON.stringify(data.discovery)!==JSON.stringify(model)||JSON.stringify(data.adapters||null)!==JSON.stringify(lab)))render(data);
      else if(mark===version&&scope===data.project&&active())text("discoveryStatus",status[model.status]);
    }catch{
      if(mark===version){
        text("discoveryStatus","Verzeichnis nicht erreichbar");
        text("discoveryCount","Status unbekannt");
        text("discoverySelected","");$("discoveryName").value=$("discoveryRoom").value="";
        $("discoveryList").replaceChildren();selected="";$("discoveryEdit").hidden=true;
        resetLab();model={devices:[],status:"error",level:-1};
      }
    }finally{reading=false;}
  },6000);
  return {render,reset};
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
