"use strict";
window.discoveryUI=({panel,sendAction,confirmAction,bind,reload,val})=>{
  const status={waiting:"Warte auf erste Meldung",ready:"Suche aktiv",partial:"Ein Suchdienst ist ausgefallen",
    interface:"Keine passende LAN-Schnittstelle",error:"Suchdienst prüfen",stale:"Keine aktuelle Netzwerkmeldung"};
  let scope="",model=null,selected="",version=0,reading=false;
  const text=(id,value)=>$(id).textContent=value;
  const current=()=>model?.devices.find(r=>r.id===selected&&r.editable);
  const title=r=>r.name?[r.name,r.room].filter(Boolean).join(" · "):r.title+" · "+r.id.slice(0,8);
  const fresh=r=>!r.saved&&!r.managed;
  function reset(){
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
      if(mark===version&&scope===data.project&&active()&&JSON.stringify(data.discovery)!==JSON.stringify(model))render(data);
      else if(mark===version&&scope===data.project&&active())text("discoveryStatus",status[model.status]);
    }catch{
      if(mark===version){
        text("discoveryStatus","Verzeichnis nicht erreichbar");
        text("discoveryCount","Status unbekannt");
        text("discoverySelected","");$("discoveryName").value=$("discoveryRoom").value="";
        $("discoveryList").replaceChildren();selected="";$("discoveryEdit").hidden=true;
        model={devices:[],status:"error",level:-1};
      }
    }finally{reading=false;}
  },6000);
  return {render,reset};
};
