"use strict";
// This view only consumes the device directory's project-specific projection.
window.shellyUI=({panel,bind,sendAction,confirmAction,reload,val})=>{
  const box=$("shPanel"),unit=$("shDevice"),port=$("shChannel");
  let scope="",state={},devices=[],current="";
  const entry=()=>state.units?.[unit.value];
  const channel=()=>entry()?.channels.find(r=>r.device===port.value);
  const wipe=()=>{$("shPassword").value="";$("shStore").checked=false;};
  function reset(){
    wipe();box.hidden=true;
    scope=current="";state={};devices=[];
    $("shDays").replaceChildren();$("shUsage").textContent="";$("shRate").value="";
    $("shGroup").replaceChildren();$("shLevel").value="30";
    unit.replaceChildren();port.replaceChildren();
    for(const id of ["shMessage","shReading","shInfo","shActive"])$(id).textContent="";
  }
  function show(){
    const row=entry(),r=channel(),mode=val("shMode"),setup=state.setup;
    const can=r?.allowed&&!row.locked;
    const allowed=!!(unit.value&&setup);
    const auth=allowed&&(!row||row.auth);
    $("shAuth").hidden=!auth;
    if(!auth)wipe();
    $("shPair").hidden=!allowed||!!row;
    $("shUnlock").hidden=!auth||!row;
    $("shDelete").hidden=!auth||!row||row.locked;
    $("shRemove").hidden=!allowed||!row;
    $("shPorts").hidden=!r;
    $("shRead").hidden=!can;
    $("shOn").hidden=$("shOff").hidden=!can||!r.switchable;
    $("shReading").textContent=r?.reading?r.reading+" · vor "+r.age+" s":"Kein aktueller Messwert";
    $("shDimming").hidden=!can||!r.dim;
    const groups=$("shGroup"),previous=groups.value,changed=groups.dataset.channel!==port.value;
    groups.replaceChildren(new Option("Nur dieser Dimmer",""),...(state.groups||[]).map(n=>new Option("WLED · "+n,n)));
    if(!changed&&[...groups.options].some(o=>o.value===previous))groups.value=previous;
    groups.dataset.channel=port.value;
    if(changed)$("shLevel").value=String(r?.brightness||30);
    const energy=can&&r.energy,price=setup&&r?.price;
    $("shEnergy").hidden=!energy&&!price;$("shPrice").hidden=!price;
    $("shUsage").textContent=energy?.summary||(price?"Hier kannst du den Strompreis ändern. Verbrauchsdaten benötigen eine eigene Bedienfreigabe.":"");
    if(changed||!price||document.activeElement!==$("shRate"))$("shRate").value=price?.rate==null?"":String(price.rate/10);
    $("shDays").replaceChildren(...(energy?.days||[]).map(day=>{
      const li=document.createElement("li");
      li.textContent=day.date.split("-").reverse().join(".")+" · "+day.amount+(day.reset?" · Zähler gesunken":"")+(day.gap?" · Messpause":"");
      return li;
    }));
    $("shActive").textContent=r?.rule?"Aktive Regel · "+r.rule:"";
    $("shPause").hidden=!r?.rule;
    $("shRule").hidden=!can||!r.auto;
    $("shTimeRow").hidden=mode!=="daily";
    $("shWattsRow").hidden=mode!=="standby";
    $("shMode").options[1].disabled=$("shMode").options[2].disabled=!r?.switchable;
    if(!r?.switchable&&mode!=="monitor"){$("shMode").value="monitor";return show();}
    $("shInfo").textContent=row?"Gen"+row.gen+" · "+row.model:"Gen2 – Gen4";
    $("shMessage").textContent=[
      !unit.value?"Im Geräteverzeichnis zuerst einen Namen und Raum vergeben.":
        !row&&!setup?"Lokale Einrichtung freigeben, um die Kanäle zu prüfen.":
        !row?"Passwort nur bei aktiviertem Shelly-Geräteschutz eingeben. Die Prüfung schaltet nichts.":
        row.locked?"Gerät gesperrt. Lokale Einrichtung öffnen und Passwort eingeben.":
        !r?.allowed?"Unter Bedienung und Automatik diesen Browser für den Kanal freigeben.":"",
      row?.auth&&setup?(row.stored?"Passwort auf B1 gespeichert.":"Kein dauerhaft gespeichertes Passwort."):"",
      can&&!r.auto?"Regeln erfordern Stufe 3 für Hausautomation, Geräte, Smart Home und Regeln.":""
    ].filter(Boolean).join(" ");
  }
  function select(){
    const changed=current!==unit.value;
    if(changed){wipe();current=unit.value;$("shMode").value="monitor";}
    const last=changed?"":port.value;
    const rows=entry()?.channels||[];
    port.replaceChildren(...rows.map(r=>new Option(r.name,r.device)));
    if(rows.some(r=>r.device===last))port.value=last;
    show();
  }
  function render(s){
    if(scope!==s.project)reset();
    scope=s.project;state=s.shelly||{};
    devices=(s.discovery?.devices||[]).filter(r=>r.kind==="shelly");
    if(!devices.length||!state.units){reset();return;}
    box.hidden=false;
    const list=devices.filter(r=>r.saved);
    unit.replaceChildren(...list.map(r=>new Option(r.name+" · "+r.room+" · "+r.id.slice(0,8),r.id)));
    if(list.some(r=>r.id===current))unit.value=current;
    unit.disabled=!list.length;select();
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
    if(auth)value.store=$("shStore").checked;
    if(verb==="on"||verb==="off"){value.on=verb==="on";verb="set";}
    if(verb==="dim"){
      if(!$("shLevel").value||!$("shLevel").checkValidity())throw new Error("Helligkeit von 1 bis 100 % angeben.");
      value.brightness=Number(val("shLevel"));value.scene=val("shGroup");
    }
    if(verb==="tariff"){
      if(!$("shRate").checkValidity())throw new Error("Arbeitspreis in Cent pro kWh prüfen.");
      value.rate=val("shRate")===""?null:Math.round(Number(val("shRate"))*10);
    }
    if(verb==="rule"){
      value.mode=val("shMode");
      if(value.mode==="daily")Object.assign(value,{at:val("shTime"),on:val("shAction")==="on"});
      if(value.mode==="standby")value.watts=Number(val("shWatts"));
    }
    const password=auth?$("shPassword").value:"";
    wipe();
    const before=await sendAction("shelly",{verb,value},current);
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
      const result=await sendAction("confirm",{token:before.token,code,...(auth?{password}:{})},current);
      if(current())await reload();
      return result.text;
    }
    await reload();return before.text;
  }
  for(const [id,verb] of Object.entries({Pair:"pair",Unlock:"unlock",Remove:"remove",Delete:"forgetPassword",
      Dim:"dim",Tariff:"tariff",On:"on",Off:"off",Read:"read",Save:"rule",Pause:"pause"}))bind("sh"+id,()=>send(verb));
  unit.onchange=select;
  port.onchange=()=>{$("shMode").value="monitor";show();};
  $("shMode").onchange=show;
  panel.addEventListener("close",reset);
  return {render,reset,open};
};
