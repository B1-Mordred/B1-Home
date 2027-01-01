"use strict";
window.locationsUI=({panel,sendAction,confirmAction,bind,options,block,busy})=>{
  const form=$("siteForm"),field=name=>form.elements.namedItem(name);
  const fields=["city","country","postal","zone","address","lat","lon","mode","district","road","station","nearby","target"];
  let defaultPoint=false,generation=0,slot="home",version="",timer,open=false,polling=false,updating=false,nextRead=0;
  const active=n=>open&&generation===n&&panel.open&&panel.dataset.section==="locations";
  const request=async(verb,data={})=>{
    const n=generation;
    if(!active(n))throw new DOMException("Abbruch","AbortError");
    const result=await sendAction("location",{slot,version,verb,...data},()=>active(n));
    if(!active(n))throw new DOMException("Abbruch","AbortError");
    return result;
  };
  const selected=k=>form.querySelector('[name=feeds][value="'+k+'"]').checked;
  let districtDefault=false;
  function mode(){
    const online=field("mode").value!=="local",auto=field("mode").value==="auto";
    const gps=field("lat").value!==""&&field("lon").value!=="";
    const meteo=selected("weather")||selected("air");
    if(districtDefault){
      form.querySelector('[name=feeds][value=warnings]').checked=
        field("country").value.toUpperCase()==="DE"&&/^[0-9]{5}$/.test(field("district").value);
    }
    $("siteOnline").hidden=!online;
    $("siteAuto").hidden=!auto;
    $("siteDaily").hidden=!auto||!selected("route");
    $("siteAccuracy").hidden=!gps||!meteo;
    const uses=[];
    if(online){
      const precise=gps&&meteo&&field("precise").checked;
      const center=selected("route")||meteo&&!precise||!gps&&(
        form.querySelector("[name=feeds]:checked")||form.querySelector("[value=dark]").checked);
      if(center)uses.push("Ort und Land an Open-Meteo zur Ortssuche");
      if(meteo)uses.push((precise?"eigene GPS-Koordinaten":"öffentliche Ortsmitte")+" an Open-Meteo für Wetter oder Luft");
      if(selected("news"))uses.push("Ort und Land an Google News");
      if(selected("warnings"))uses.push("Kreisschlüssel an das BBK");
      if(selected("traffic"))uses.push("Autobahnkennung an die Autobahn GmbH");
      if(selected("transit"))uses.push("Haltestellennummer an bahn.de");
      if(selected("nearby"))uses.push("Ort und Kategorie an den öffentlichen Suchdienst");
      if(selected("route"))uses.push("Zielort an Open-Meteo und beide Ortsmitten an OSRM "+
        (auto&&field("autoRoute").checked?"alle 24 Stunden":"nur auf Abruf"));
    }
    $("siteScope").textContent=uses.length?
      (auto?"Automatisch nach dem Speichern":"Auf Abruf")+" · "+uses.join(" · "):"Nur lokale Nutzung auf B1.";
  }
  form.addEventListener("input",event=>{
    if(event.target.name==="feeds"&&event.target.value==="warnings")districtDefault=false;
    mode();
  });
  form.addEventListener("change",mode);
  function clear(){
    generation++;
    $("siteAdminHelp").hidden=true;
    $("siteConfigure").hidden=true;field("mode").disabled=false;
    districtDefault=false;form.reset();form.hidden=true;mode();
    $("siteCode").value="";$("siteName").value="";
    viewState($("siteStatus"),"");
    $("siteCards").replaceChildren();
    for(const id of ["siteEdit","siteDelete","siteCurrent"])$(id).hidden=true;
    version="";updating=false;nextRead=0;
  }
  const slots=list=>{
    options("siteSlot",[["home","Hauptstandort"],...list.filter(k=>k!=="home").map(k=>[k,"Terminal · "+k.slice(5)])]);
    $("siteSlot").value=slot;
  };
  function reset(){
    clearInterval(timer);open=false;slot="home";clear();slots([]);
  }
  function show(view){
    if(view.setupOnly){
      clear();
      $("siteConfigure").hidden=false;
      viewState($("siteStatus"),"Mit deinem Bestätigungscode kannst du das lokale Profil verwalten. Abrufe bleiben gesperrt.","empty");
      return;
    }
    version=view.version;
    updating=!!view.updating;
    nextRead=Date.now()+(updating?1500:15000);
    slots([...new Set([...view.slots,slot])]);
    $("siteEdit").hidden=$("siteDelete").hidden=$("siteCurrent").hidden=!version;
    form.hidden=!!version;
    $("siteAdminHelp").hidden=!deviceAccess.active();
    field("precise").disabled=!view.canUsePoint;
    defaultPoint=!!view.defaultPoint;
    if(!version){
      field("precise").checked=defaultPoint;
      field("mode").value=view.defaults.mode;
      for(const el of form.querySelectorAll("[name=feeds]"))el.checked=view.defaults.feeds.includes(el.value);
      districtDefault=true;
      mode();
      viewState($("siteStatus"),"Noch kein Standort hinterlegt. "+view.defaults.notice,"empty");
      return;
    }
    const label=!view.active?"Freigabe prüfen":{local:"Nur lokal",manual:"Manueller Abruf",auto:"Automatisch"}[view.mode];
    viewState($("siteStatus"),view.city+" · "+view.localTime+" ("+view.zone+") · "+label+(updating?" · Abruf läuft …":"")+"\n"+
      view.sun+"\n"+view.position+(view.precise?" · GPS für Wetter und Luft freigegeben":""),updating?"loading":"");
    $("siteUpdate").hidden=!view.active||view.mode==="local";
    $("sitePause").hidden=view.mode==="local";
    $("siteUpdate").disabled=$("siteRoute").disabled=updating;
    $("siteMap").hidden=$("siteRoute").hidden=$("siteUpdate").hidden||!view.route;
    const cards=$("siteCards");cards.replaceChildren();
    for(const row of view.rows){
      const card=block(cards,row.name,row.source);
      if(row.stale||row.error){
        card.append(element("p",(row.stale?"Veraltet. ":"")+row.error,"siteWarning"));
      }
      if(row.text!==row.error)card.append(element("p",row.text));
      card.append(element("small",(row.at?"Stand "+row.at:"Noch kein Abruf")+(row.due?" · nächster Versuch "+row.due:"")));
    }
  }
  async function load(next=slot){
    clear();slot=next;
    const n=generation;
    viewState($("siteStatus"),"Lade Standort …","loading");
    try{show(await request("read"));}
    catch(e){if(active(n))viewState($("siteStatus"),e.message,"error");}
  }
  function enter(){
    if(open)return;
    open=true;load("home");
    timer=setInterval(async()=>{
      if(Date.now()<nextRead||document.hidden||busy()||polling||!form.hidden||!version||!active(generation))return;
      polling=true;nextRead=Date.now()+15000;
      try{
        const data=await request("read");
        if(form.hidden&&version===data.version)show(data);
        else if(version!==data.version)await load();
      }catch(e){if(e.name!=="AbortError"&&open)viewState($("siteStatus"),e.message,"error");}
      finally{polling=false;}
    },1000);
  }
  $("siteSlot").onchange=()=>load($("siteSlot").value);
  bind("siteAdd",async()=>{
    const name=$("siteName").value.trim();
    if(!/^[a-z][a-z0-9_-]{0,22}$/.test(name))throw Error("Terminalname mit 1 bis 23 Kleinbuchstaben, Ziffern, _ oder - eingeben. Mit einem Buchstaben beginnen.");
    await load("term/"+name);
  });
  const code=()=>{
    const secret=$("siteCode").value;
    $("siteCode").value="";
    if(!secret){$("siteCode").focus();throw Error(deviceAccess.credential()+" erforderlich.");}
    return secret;
  };
  function config(){
    if(!form.reportValidity())throw Error("Bitte Eingaben prüfen.");
    const data=new FormData(form),out={};
    for(const name of fields)out[name]=field(name).value.trim();
    for(const name of ["country","road","postal"])out[name]=out[name].toUpperCase();
    for(const name of ["lat","lon"])out[name]=out[name]===""?null:Number(out[name]);
    if((out.lat===null)!==(out.lon===null))throw Error("Beide Koordinaten eingeben.");
    out.feeds=data.getAll("feeds");
    out.alerts=out.mode==="auto"?data.getAll("alerts"):[];
    out.autoRoute=out.mode==="auto"&&out.feeds.includes("route")&&field("autoRoute").checked;
    out.precise=out.mode!=="local"&&out.lat!==null&&out.feeds.some(k=>["weather","air"].includes(k))&&field("precise").checked;
    if(out.alerts.some(k=>["rain","frost"].includes(k))&&!out.feeds.includes("weather"))throw Error("Für Regen und Frost auch Wetter auswählen.");
    if(out.alerts.includes("warning")&&!out.feeds.includes("warnings"))throw Error("Bitte auch BBK-Warnungen einrichten.");
    for(const [feed,key,name,pattern] of [
      ["transit","station","Haltestellennummer (6 bis 9 Ziffern)",/^[0-9]{6,9}$/],
      ["traffic","road","Autobahn (z. B. A96)",/^A[1-9][0-9]{0,2}$/],
      ["warnings","district","Kreisschlüssel für BBK-Warnungen (5 Ziffern)",/^[0-9]{5}$/],
      ["nearby","nearby","Kategorie für die Umgebung",/.+/],
      ["route","target","Zielort für die Fahrt",/^(?=.{2,64}$)\p{L}+(?:[ .'-]\p{L}+)*$/u]
    ]){
      if(pattern.test(out[key])||(!out[key]&&!out.feeds.includes(feed)))continue;
      if(out.mode==="local"){
        // Nur den Speichervorgang bereinigen. Bis dahin bleibt der Formularentwurf erhalten.
        out.feeds=out.feeds.filter(k=>k!==feed);
        out[key]="";
      }else{
        throw Object.assign(Error(name+" prüfen. Noch nicht gespeichert."),{field:field(key)});
      }
    }
    return out;
  }
  bind("siteConfigure",async()=>{
    const data=await request("configure",{code:code()});
    version=data.version;
    slots([...new Set([...data.slots,slot])]);
    $("siteConfigure").hidden=true;
    $("siteDelete").hidden=!data.canDelete;
    field("mode").disabled=field("precise").disabled=true;
    field("mode").value="local";
    viewState($("siteStatus"),"Nur auf B1 speichern. Zum Speichern erneut den Bestätigungscode eingeben.","empty");
    if(data.config)return edit(data.config);
    for(const el of form.querySelectorAll("input[type=checkbox]"))el.checked=false;
    form.hidden=false;mode();field("city").focus();
  });
  bind("siteEdit",async()=>edit((await request("edit",{code:code()})).config));
  function edit(c){
    for(const name of fields)field(name).value=c[name]??"";
    for(const el of form.querySelectorAll("input[type=checkbox]"))
      el.checked=Array.isArray(c[el.name])?c[el.name].includes(el.value):c[el.name]===true;
    // Keep an existing opt-out. Apply defaults for functions that were never configured.
    if(field("precise").disabled)field("precise").checked=false;
    else if(c.lat===null)field("precise").checked=defaultPoint;
    if(!c.feeds.includes("route"))field("autoRoute").checked=true;
    districtDefault=!c.district&&!c.feeds.includes("warnings");
    $("siteCurrent").hidden=true;form.hidden=false;mode();field("city").focus();
    return "Zum Speichern den Bestätigungscode erneut eingeben.";
  }
  async function change(verb,data={}){
    const n=generation,secret=code(),preview=await request(verb,data);
    if(!await confirmAction(preview.preview)||!active(n)){
      if(active(n))await sendAction("discard");
      return "Verworfen.";
    }
    const result=await sendAction("confirm",{token:preview.token,code:secret},()=>active(n));
    if(active(n))await load(verb==="delete"?"home":slot);
    return result.text;
  }
  form.onsubmit=e=>e.preventDefault();
  bind("siteSave",async()=>{
    const result=await request("save",{config:config(),code:code()});
    await load();
    return result.text;
  });
  bind("siteDelete",()=>change("delete"));
  bind("siteCancel",()=>load());
  bind("siteUpdate",async()=>{show(await request("refresh"));return "Abruf gestartet. Den Stand zeigt jede Quelle einzeln.";});
  bind("siteRoute",async()=>{show(await request("route"));return "Fahrzeit wird geprüft.";});
  bind("sitePause",async()=>{const r=await request("pause");await load();return r.text;});
  bind("siteGPS",async()=>{
    const n=generation;
    if(!navigator.geolocation||!window.isSecureContext)throw Error("Browserposition benötigt einen sicheren Kontext. Alternativ Koordinaten eingeben.");
    const pos=await new Promise((ok,fail)=>navigator.geolocation.getCurrentPosition(ok,
      ()=>fail(Error("Keine Position erhalten. Koordinaten können auch manuell eingetragen werden.")),
      {timeout:10000,maximumAge:0,enableHighAccuracy:true}));
    if(!active(n)||form.hidden)return;
    field("lat").value=pos.coords.latitude.toFixed(6);
    field("lon").value=pos.coords.longitude.toFixed(6);
    mode();
    return "Position übernommen. Genauigkeit etwa "+Math.round(pos.coords.accuracy)+" m. Vor dem Speichern prüfen.";
  });
  return {enter,reset};
};
