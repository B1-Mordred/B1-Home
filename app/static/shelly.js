"use strict";
// This view only consumes the device directory's project-specific projection.
window.shellyUI=({panel,bind,sendAction,confirmAction,reload,val},kind="shelly")=>{
  const tuya=kind==="tuya",prefix=tuya?"ty":"sh";
  const el=id=>$(prefix+id),input=id=>val(prefix+id);
  if(tuya&&!$("tyPanel")){
    const original=$("shPanel"),copy=original.cloneNode(true);
    for(const node of [copy,...copy.querySelectorAll("[id]")])node.id="ty"+node.id.slice(2);
    copy.setAttribute("aria-labelledby","tyTitle");
    original.before(copy);
    copy.querySelector("small").textContent="SMART LIFE";
    el("Title").textContent="Tuya · Geräte und Kanäle";
    el("Password").parentNode.firstChild.textContent="Local Key";
    el("Password").placeholder="16 Zeichen";
    el("Password").maxLength=16;
    const wizard=document.createElement("div"),identity=document.createElement("input"),choice=document.createElement("select");
    wizard.className="row";wizard.hidden=true;wizard.id="tyWizard";
    identity.id="tyIdentity";identity.autocomplete="off";identity.maxLength=40;
    choice.id="tyProfile";
    for(const [key,name] of [["observe","Nur lesen"],["plug","Steckdose · DP 1"],["relay","Relais · DP 1"],["light","Leuchte · DP 20 / 22"]])
      choice.add(new Option(name,key));
    for(const [text,control] of [["Tuya-Geräte-ID",identity],["Geprüftes Profil",choice]]){
      const label=document.createElement("label");label.append(text,control);wizard.append(label);
    }
    el("Auth").before(wizard);
    el("Store").parentNode.lastChild.textContent=" Local Key auf B1 speichern";
    el("Unlock").textContent="Schlüssel übernehmen";
    el("Delete").textContent="Schlüssel löschen";
    const line=document.createElement("div"),field=document.createElement("label");
    const number=document.createElement("input"),button=document.createElement("button");
    line.id="tyAdjustRow";line.className="row";line.hidden=true;
    number.id="tyNumber";number.type="number";number.step="1";number.required=true;
    button.id="tyAdjust";button.textContent="Änderung prüfen";
    field.append(document.createTextNode("Ziel"),number);line.append(field,button);
    el("Dimming").after(line);
  }
  const box=el("Panel"),unit=el("Device"),port=el("Channel");
  let scope="",state={},devices=[],current="";
  const entry=()=>state.units?.[unit.value];
  const channel=()=>entry()?.channels.find(r=>r.device===port.value);
  const wipe=()=>{
    el("Password").value="";el("Store").checked=false;
    if(tuya){el("Identity").value="";el("Profile").value="observe";}
  };
  function reset(){
    wipe();box.hidden=true;
    scope=current="";state={};devices=[];
    el("Days").replaceChildren();el("Usage").textContent="";el("Rate").value="";
    el("Group").replaceChildren();el("Level").value="30";
    unit.replaceChildren();port.replaceChildren();
    for(const id of ["Message","Reading","Info","Active"])el(id).textContent="";
  }
  function show(){
    const row=entry(),r=channel(),mode=input("Mode"),setup=state.setup;
    const can=r?.allowed&&!row.locked;
    const allowed=!!(unit.value&&setup);
    const target=state.targets?.[unit.value],ready=!tuya||target?.ready;
    const auth=allowed&&(row?row.auth:ready&&(!tuya||target.auth));
    el("Auth").hidden=!auth&&(!allowed||!!row||!ready);
    el("Password").parentNode.hidden=el("Store").parentNode.hidden=!auth;
    if(tuya)el("Wizard").hidden=!(auth&&!row&&target?.wizard);
    if(!auth)wipe();
    el("Pair").hidden=!allowed||!!row||!ready;
    el("Unlock").hidden=!auth||!row;
    el("Delete").hidden=!auth||!row||row.locked;
    el("Remove").hidden=!allowed||!row;
    el("Ports").hidden=!r;
    el("Read").hidden=!can;
    el("On").hidden=el("Off").hidden=!can||!r.switchable;
    el("Reading").textContent=r?.reading?r.reading+" · vor "+r.age+" s":"Kein aktueller Messwert";
    el("Dimming").hidden=!can||!r.dim;
    const groups=el("Group"),previous=groups.value,changed=groups.dataset.channel!==port.value;
    groups.replaceChildren(new Option("Nur dieser Dimmer",""),...(state.groups||[]).map(n=>new Option("WLED · "+n,n)));
    if(!changed&&[...groups.options].some(o=>o.value===previous))groups.value=previous;
    groups.dataset.channel=port.value;
    if(tuya){
      const cfg=row?.adjust,number=el("Number");
      el("AdjustRow").hidden=!(can&&setup&&cfg);
      if(cfg){
        number.parentNode.firstChild.textContent=cfg.label+" in "+cfg.unit;
        number.min=cfg.low;number.max=cfg.high;number.placeholder=cfg.low+" – "+cfg.high;
      }
      if(changed||!cfg)number.value="";
    }
    if(changed)el("Level").value=String(r?.brightness||30);
    const energy=can&&r.energy,price=setup&&r?.price;
    el("Energy").hidden=!energy&&!price;el("Price").hidden=!price;
    el("Usage").textContent=energy?.summary||(price?"Hier kannst du den Strompreis ändern. Für Verbrauchsdaten brauchst du Bedienrechte.":"");
    if(changed||!price||document.activeElement!==el("Rate"))el("Rate").value=price?.rate==null?"":String(price.rate/10);
    el("Days").replaceChildren(...(energy?.days||[]).map(day=>{
      const li=document.createElement("li");
      li.textContent=day.date.split("-").reverse().join(".")+" · "+day.amount+(day.reset?" · Zähler gesunken":"")+(day.gap?" · Messpause":"");
      return li;
    }));
    el("Active").textContent=r?.rule?"Aktive Regel · "+r.rule:"";
    el("Pause").hidden=!r?.rule;
    el("Rule").hidden=!can||!r.auto;
    el("TimeRow").hidden=mode!=="daily";
    el("WattsRow").hidden=mode!=="standby";
    el("Mode").options[1].disabled=el("Mode").options[2].disabled=!r?.switchable;
    if(!r?.switchable&&mode!=="monitor"){el("Mode").value="monitor";return show();}
    el("Info").textContent=tuya?(row?row.gen+" · "+row.model:target?target.via+" · "+target.profile:""):
      row?"Gen"+row.gen+" · "+row.model:"Gen2 – Gen4";
    el("Message").textContent=[
      !unit.value?"Im Geräteverzeichnis zuerst einen Namen und Raum vergeben.":
        !row&&!setup?"Zum Prüfen der Kanäle „Adminzugang“ oder „Lokale Geräteeinrichtung“ öffnen.":
        tuya&&!row&&!ready?"Am B1-Gateway Gerätekennung, Profil und Verbindung prüfen. Eine Meldung allein erlaubt keine Befehle.":
        tuya&&!row&&target.wizard?"Geräte-ID und Local Key eingeben. Ein Schaltprofil nur bei bestätigter Datenpunktbelegung wählen.":
        tuya&&!row?(target.auth?"Local Key nur hier eingeben. Die Einrichtung prüft die Kanäle ohne Schaltbefehl.":"Kanäle ohne Schaltbefehl prüfen. Zugang am B1-Gateway hinterlegt."):
        !row?"Passwort nur bei aktiviertem Shelly-Geräteschutz eingeben. Die Prüfung schaltet nichts.":
        row.locked&&tuya?"Gerät gesperrt. Local Key in der Geräteeinrichtung eingeben.":
        row.locked?"Gerät gesperrt. Lokale Einrichtung öffnen und Passwort eingeben.":
        tuya&&state.controlLevel<3?"„Adminzugang“ öffnen. Ohne Adminzugang müssen Projekt, Hausautomation, Geräte und Smart Home mindestens Stufe 3 erreichen.":
        !r?.allowed?deviceAccess.controlHint("den Kanal"):"",
      row?.auth&&setup&&tuya?(row.stored?"Local Key auf B1 gespeichert.":"Kein dauerhaft gespeicherter Schlüssel."):
      row?.auth&&setup?(row.stored?"Passwort auf B1 gespeichert.":"Kein dauerhaft gespeichertes Passwort."):"",
      can&&!r.auto?"Regeln erfordern Stufe 3 für Hausautomation, Geräte, Smart Home und Regeln.":""
    ].filter(Boolean).join(" ");
  }
  function select(){
    const changed=current!==unit.value;
    if(changed){wipe();current=unit.value;el("Mode").value="monitor";}
    const last=changed?"":port.value;
    const rows=entry()?.channels||[];
    port.replaceChildren(...rows.map(r=>new Option(r.name,r.device)));
    if(rows.some(r=>r.device===last))port.value=last;
    show();
  }
  function render(s){
    if(scope!==s.project)reset();
    scope=s.project;state=s[kind]||{};
    devices=(s.discovery?.devices||[]).filter(r=>r.kind===kind);
    if(!devices.length||!state.units){window.setupGuide.deviceSelection(kind,"");reset();return;}
    box.hidden=false;
    const list=devices.filter(r=>r.saved);
    unit.replaceChildren(...list.map(r=>new Option(r.name+" · "+r.room+" · "+r.id.slice(0,8),r.id)));
    if(list.some(r=>r.id===current))unit.value=current;
    if(!list.length)unit.add(new Option("Noch kein Gerät zugeordnet",""));
    unit.disabled=!list.length;
    if(current&&unit.value!==current)window.setupGuide.deviceSelection(kind,unit.value);
    select();
  }
  function open(id){
    if(box.hidden)return;
    if(devices.some(r=>r.id===id&&r.saved)){unit.value=id;select();}
    box.scrollIntoView({block:"center"});unit.focus({preventScroll:true});
  }
  async function send(verb){
    const project=scope,selected=unit.value,key=port.value;
    const auth=["pair","unlock"].includes(verb);
    const value={device:["remove","forgetPassword","unlock","pair"].includes(verb)?selected:key};
    const current=()=>panel.open&&scope===project&&selected===unit.value&&key===port.value;
    if(auth)value.store=el("Store").checked;
    if(verb==="on"||verb==="off"){value.on=verb==="on";verb="set";}
    if(verb==="dim"){
      if(!el("Level").value||!el("Level").checkValidity())throw new Error("Helligkeit von 1 bis 100 % angeben.");
      value.brightness=Number(input("Level"));value.scene=input("Group");
    }
    if(verb==="adjust"){
      if(!el("Number").checkValidity())throw new Error("Wert im angegebenen Bereich eingeben.");
      value.number=Number(input("Number"));
    }
    if(verb==="tariff"){
      if(!el("Rate").checkValidity())throw new Error("Arbeitspreis in Cent pro kWh prüfen.");
      value.rate=input("Rate")===""?null:Math.round(Number(input("Rate"))*10);
    }
    if(verb==="rule"){
      value.mode=input("Mode");
      if(value.mode==="daily")Object.assign(value,{at:input("Time"),on:input("Action")==="on"});
      if(value.mode==="standby")value.watts=Number(input("Watts"));
    }
    let identity;
    if(tuya&&verb==="pair"&&state.targets?.[selected]?.wizard){
      identity=input("Identity");value.profile=input("Profile");
      if(!/^[a-zA-Z0-9]{6,40}$/.test(identity))throw new Error("Tuya-Geräte-ID prüfen.");
    }
    const password=auth?el("Password").value:"";
    wipe();
    const before=await sendAction(kind,{verb,value},current);
    if(!current())return;
    if(before.token){
      $("stepUp").hidden=false;$("extraCode").value="";
      let ok,code;
      try{ok=await confirmAction(before.preview);code=val("extraCode");}
      finally{$("stepUp").hidden=true;$("extraCode").value="";}
      if(!ok||!current()){
        if(panel.open&&scope===project)await sendAction("discard");
        return "Verworfen.";
      }
      const result=await sendAction("confirm",{token:before.token,code,...(auth?{password,identity}:{})},current);
      if(current()){
        await reload();
        if(verb==="pair"&&selected===unit.value&&entry()){
          const channels=entry().channels;
          window.setupGuide.paired(kind,selected,"",channels.length===1?channels[0].device:null);
        }
        if(verb==="remove")window.setupGuide.forget(kind);
      }
      return result.text;
    }
    await reload();return before.text;
  }
  for(const [id,verb] of Object.entries({Pair:"pair",Unlock:"unlock",Remove:"remove",Delete:"forgetPassword",
      Dim:"dim",Tariff:"tariff",On:"on",Off:"off",Read:"read",Save:"rule",Pause:"pause"}))bind(prefix+id,()=>send(verb));
  if(tuya)bind("tyAdjust",()=>send("adjust"));
  unit.onchange=()=>{window.setupGuide.forget(kind);select();};
  port.onchange=()=>{el("Mode").value="monitor";show();};
  el("Mode").onchange=show;
  panel.addEventListener("close",reset);
  return {render,reset,open,wipe};
};
