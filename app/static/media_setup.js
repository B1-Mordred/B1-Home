"use strict";
window.mediaSetup=(()=>{
  const dialog=$("mediaWizard"),body=$("mwBody"),status=$("mwStatus");
  let scope="",grant="",page=0,model,dirty=false,chosen,afterClose,busy=false,expiry;
  const types={dlna:"DLNA",cast:"Google Cast",samsung:"Samsung",plex:"Plex",nas:"NAS"};
  const node=(tag,text,cls)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text)n.textContent=text;return n;};
  const say=text=>status.textContent=text;
  function show(title,stage){
    body.replaceChildren();say("");dialog.scrollTop=0;
    $("mwClose").textContent=dirty?"Schließen":"Abbrechen";
    $("mwTrail").textContent="MEDIATHEK   /   "+scope+"   /   "+stage;
    $("mwTitle").textContent=title;
  }
  function line(...items){const row=node("div","","mwLine");row.append(...items);return row;}
  function run(fn){
    return async event=>{
      event?.preventDefault();
      if(busy)return;
      const mark=page;
      busy=true;body.inert=true;dialog.setAttribute("aria-busy","true");
      try{await fn();}
      catch(error){if(mark===page&&error.name!=="AbortError")say(error.message);}
      finally{if(mark===page){busy=false;body.inert=false;dialog.removeAttribute("aria-busy");}}
    };
  }
  function button(text,fn,primary=false){
    const b=node("button",text,primary?"mwPrimary":"");b.type="button";b.onclick=run(fn);return b;
  }
  function field(text,input){
    const f=node("label",text);f.append(input);return f;
  }
  function input(id,value="",placeholder="",max=64){
    const i=node("input");i.id=id;i.value=value;i.placeholder=placeholder;i.maxLength=max;i.autocomplete="off";return i;
  }
  function checkbox(checked=false){const i=node("input");i.type="checkbox";i.checked=checked;return i;}
  function option(title,subtitle,fn,kind=""){
    const b=button("",fn);b.className="mwOption";
    b.append(node("span",title,"mwLabel"),node("small",subtitle),node("span","›","mwArrow"));
    if(kind)b.dataset.kind=kind;
    return b;
  }
  async function send(op,values){
    const mark=page;
    const r=await(await api("cinema",{op,project:scope,...values})).json();
    if(mark!==page||!dialog.open)throw new DOMException("Abgebrochen","AbortError");
    return r;
  }
  function action(action,args={}){
    // After submission a close cannot cancel the write, even if the answer is still in flight.
    if(["catalog","register","rights","remove","pair"].includes(action)){
      dirty=true;
      $("mwClose").textContent="Schließen";
    }
    return send("setup",{grant,action,args});
  }
  async function home(next,ref){
    say("Lokale Einrichtung wird geladen …");
    model=await action("overview");
    if(next==="devices")return devices(ref);
    if(!model.devicesOnly&&next==="plex")return plex();
    if(!model.devicesOnly&&next==="nas")return nas();
    show(model.devicesOnly?"Wiedergabegeräte":"Gerät oder Quelle hinzufügen","Übersicht");
    const list=node("div","","mwGrid");
    list.append(option("Fernseher & Audio","Lokale Empfänger suchen und Verbindung prüfen",()=>devices(),"devices"));
    if(model.devicesOnly)body.append(node("p","Quellen und Sprachfreigaben bleiben unverändert. Dafür gelten die bisherigen Projekt- und Werkzeuggrenzen."));
    else list.append(option("NAS-Freigabe","Eingebundenen SMB- oder NFS-Ordner auswählen",nas,"nas"),
      option("Plex-Bibliothek","Eigenen oder geteilten Server verbinden",plex,"plex"));
    body.append(node("p",deviceAccess.active()?
      "Adminzugang aktiv. Gekoppelte Mediengeräte kannst du direkt bedienen und testen.":
      "Für Fernbedienung und Testmedien „Adminzugang“ öffnen oder diesen Browser unter Verwaltung → Nutzer und Rechte → Gerät bedienen freigeben."));
    body.append(list);
    if(model.entries.length)body.append(node("h3","Meine Verbindungen"));
    for(const entry of model.entries){
      const what=[types[entry.type],entry.room,entry.note,entry.voices?.length||entry.hiddenVoices?"Sprache erlaubt":"Nur Oberfläche"].filter(Boolean);
      if(entry.catalog?.enabled)what.push(entry.catalog.night?"Lokaler Katalog · nachts":"Lokaler Katalog");
      body.append(option(entry.display||entry.name,what.join(" · "),()=>editor(entry),entry.id));
    }
  }
  const back=()=>button("Zur Übersicht",()=>home());
  async function devices(ref){
    show("Wiedergabegerät auswählen","01   /   Suchen");
    say("Lokale Geräte werden geprüft …");
    body.append(line(back(),button("Manuell hinzufügen",()=>editor({group:"targets",type:"dlna"}))));
    const {devices,discoveryStatus}=await action("discover");
    if(!devices.length){
      const reason={disabled:"LAN-Erkennung deaktiviert.",locked:"Freigabe für das Geräteverzeichnis fehlt.",
        waiting:"Noch keine Meldung vom Suchdienst.",stale:"Die letzte Suchrunde ist veraltet.",
        partial:"Suchrunde unvollständig.",interface:"Keine passende LAN-Schnittstelle.",error:"Suchdienst nicht verfügbar."};
      say(reason[discoveryStatus]||(model.discovery?"Keine neuen Empfänger gemeldet. Gerät einschalten und nach der nächsten Suchrunde erneut prüfen.":"Geräteverzeichnis und Freigabe prüfen oder Gerät manuell hinzufügen."));
    }else{
      say("Wähle das Gerät, das du selbst verbinden möchtest.");
      for(const row of devices){
        const b=option(row.display||row.name,[row.room,row.manufacturer,row.model,types[row.type],row.note].filter(Boolean).join(" · "),
          ()=>editor({...row,group:"targets"}),"receiver");
        body.append(b);
      }
      if(ref){
        const matches=devices.filter(row=>row.ref===ref);
        if(matches.length===1)return editor({...matches[0],group:"targets"});
        if(matches.length>1){
          say("Mehrere passende Einträge. Vergleiche Gerät und Anschluss und wähle selbst aus.");
          body.append(button("Erneut prüfen",()=>devices(ref)));
          return;
        }
        say("Gerät bereits registriert oder nicht mehr verfügbar. Bitte prüfe die Übersicht.");
      }
    }
    body.append(button("Erneut prüfen",()=>devices()));
  }
  function nas(){
    show("NAS-Freigabe wählen","01   /   Bibliothek");
    body.append(node("p","B1 zeigt freie Unterordner des schreibgeschützten Medienverzeichnisses. SMB und NFS werden einmalig auf dem Host eingebunden."));
    for(const folder of model.folders)body.append(option(folder,"Als Medienquelle registrieren",()=>editor({folder,name:folder,group:"sources",type:"nas"})));
    if(!model.folders.length)say("Keine weiteren Ordner verfügbar. Bereits registrierte Quellen findest du in der Übersicht.");
    body.append(back());
  }
  function plex(){
    show("Plex verbinden","01   /   Bibliothek");
    body.append(node("p","Die Anmeldung öffnet Plex im Browser. JARVIS erhält nach deiner Freigabe die verfügbaren Server. Dein Passwort bleibt bei Plex."));
    if(!model.online){say("Plex ist im Startprofil ausgeschaltet. Auf B1 ist die Freigabe B1_PLEX_REMOTE=true mit Online-Startprofil erforderlich.");body.append(back());return;}
    if(!model.plexLogin){say("Bitte die Mediathek-Einrichtung erneut freigeben.");body.append(back());return;}
    body.append(node("p","Nur mit „Anmeldung vorbereiten“ nimmt B1 Kontakt zu Plex auf. Wiedergabe und Gerätesteuerung bleiben getrennt freizugeben."));
    body.append(line(back(),button("Anmeldung vorbereiten",async()=>{
      say("Plex wird kontaktiert …");
      const login=await action("plexLogin");
      if(!login.url.startsWith("https://app.plex.tv/auth#!?"))throw new Error("Anmeldelink ungültig.");
      const link=node("a","Bei Plex anmelden ↗");link.href=login.url;link.target="_blank";link.rel="noopener noreferrer";
      say("Öffne den Link und bestätige die Anmeldung. Kehre dann hierher zurück.");
      body.replaceChildren(line(link,button("Server laden",async()=>{
        const result=await action("plexServers",{ticket:login.ticket});
        if(result.waiting){say("Plex wartet noch auf deine Bestätigung.");return;}
        show("Plex-Server auswählen","02   /   Verbindung");
        say(Object.keys(result.servers).length?"Wähle nur eine bekannte und vertrauenswürdige HTTPS-Adresse.":"Keine freigegebene HTTPS-Verbindung gefunden.");
        for(const [ticket,row] of Object.entries(result.servers)){
          body.append(option(row.name,[row.owner,row.mode,row.url].join(" · "),
            ()=>editor({ticket,name:row.name,group:"sources",type:"plex"})));
        }
        body.append(back());
      },true)),back());
    },true)));
  }
  function catalog(row){
    show(row.name,"Plex · Lokaler Katalog");
    const enabled=checkbox(row.catalog.enabled),night=checkbox(row.catalog.night);
    enabled.id="mwCatalogEnabled";night.id="mwCatalogNight";
    function update(){
      night.disabled=!enabled.checked;
      if(!enabled.checked)night.checked=false;
      save.textContent=row.catalog.enabled&&!enabled.checked?"Katalog löschen":"Katalog speichern";
    }
    const save=button("Katalog speichern",async()=>{
      const result=await action("catalog",{id:row.id,enabled:enabled.checked,night:night.checked});
      await home();
      say(!result.removed?"Vorherige Freigabe widerrufen. Löschen der verschlüsselten Datei noch unbestätigt.":
        !enabled.checked?"Lokaler Katalog ausgeschaltet und gelöscht.":result.paused?
        "Gespeichert. Nachtabgleich pausiert. Automatik und Mediathek ab Stufe 3 prüfen.":
        "Gespeichert. Wähle die Quelle und „Neu einlesen“ oder warte auf den aktivierten Nachtabgleich.");
    },true);
    save.id="mwCatalogSave";enabled.onchange=update;update();
    body.append(node("p","Nur für diese Verbindung und dieses Projekt. JARVIS speichert den Titelkatalog verschlüsselt auf B1. Medien, Bilder und Zugangsdaten bleiben außerhalb des Katalogs."),
      field("Katalog dauerhaft auf B1 speichern",enabled),
      field("Diese Quelle nachts automatisch aktualisieren",night),
      node("p","Zwischen 03 und 05 Uhr ruft B1 den Katalog einmal bei diesem Plex-Server ab. Dafür müssen die Automatik und die Mediathek ab Stufe 3 freigegeben sein."),
      node("p","Bei einer Störung bleibt der letzte vollständige Stand mit Datum und Warnung sichtbar. Abschalten löscht den lokalen Katalog dieser Quelle."),
      line(button("Zurück",()=>editor(row)),save));
  }
  function editor(row){
    const device=row.group==="targets",edit=!!row.id,manual=device&&!edit&&!row.ticket;
    show(edit?row.name:device?"Gerät einrichten":"Quelle einrichten","02   /   Freigabe");
    if(row.catalog)body.append(option("Lokaler Katalog",!row.catalog.enabled?"Aus":
      row.catalog.night?(row.catalog.paused?"Ein · Nachtabgleich pausiert":"Ein · Nachtabgleich aktiv"):"Ein · manuell",
      ()=>catalog(row),"catalog"));
    const form=node("form"),fields=node("div","","mwFields");
    const name=input("mwName",row.name||"","z. B. Samsung"),room=input("mwRoom",row.room||"","Wohnzimmer",44);
    const note=input("mwNote",row.note||"","z. B. Bildschirm am Fenster",120);
    const type=node("select");type.id="mwType";
    const ip=input("mwIp","","Private IPv4-Adresse"),uuid=input("mwUuid"),client=input("mwClient"),
      pin=input("mwPin","","Optional für verschlüsselte Fernbedienung",95),
      mac=input("mwMac","",row.hasMac?"Gespeichert · leer lassen zum Behalten":"Optional für Wake-on-LAN",17),
      removeMac=checkbox(false),wake=checkbox(row.autoWake);
    const profiles=[];
    if(!edit||row.editable){
      name.required=true;fields.append(field("Name",name));
      if(device){
        room.required=true;fields.append(field("Raum",room),field("Kurzbeschreibung",note));
        if(!edit){
          for(const [value,text] of [["samsung","Samsung TV"],["dlna","DLNA · TV, Receiver oder Lautsprecher"],["cast","Google Cast"],["plex","Plex Companion"]])
            if(manual||value===row.type||(row.type!=="cast"&&["dlna","samsung"].includes(value)))type.add(new Option(text,value));
          type.value=row.type;
          fields.append(field("Verbindung",type));
          if(manual){ip.required=true;fields.append(field("Geräte-IP",ip));}
          fields.append(field("Cast-UUID",uuid),field("Client-ID der Plex-App",client),field("Geprüfter SHA-256-Fingerabdruck",pin));
        }
        fields.append(field("MAC-Adresse",mac),field("Vor Wiedergabe aufwecken",wake));
        if(row.hasMac)fields.append(field("Gespeicherte MAC-Adresse entfernen",removeMac));
      }
    }
    const explanation=node("p");
    const save=node("button",edit?"Änderungen speichern":"Registrieren","mwPrimary");
    save.type="submit";save.id="mwSave";
    function configure(){
      uuid.parentNode.hidden=!manual||type.value!=="cast";
      client.parentNode.hidden=type.value!=="plex";
      pin.parentNode.hidden=type.value!=="samsung";
      explanation.textContent=type.value==="samsung"?"Am Fernseher die Anfrage von JARVIS B1 bestätigen. Ohne geprüften Fingerabdruck wird die Fernbedienung unverschlüsselt im Heimnetz verbunden.":"B1 ermittelt die lokale Stream-Adresse automatisch.";
      save.textContent=type.value==="samsung"?"Speichern und koppeln":"Registrieren";
    }
    if(device&&!edit){type.onchange=configure;configure();}
    form.append(fields,explanation,node("h3","Sprachzugriff"));
    const permissions=node("div","","mwLine");
    for(const p of model.profiles){
      const i=checkbox(row.voices?.includes(p.id));
      profiles.push({id:p.id,input:i});permissions.append(field(p.name,i));
    }
    const clearVoices=checkbox(false);
    if(model.devicesOnly){
      form.append(node("p","Nur Geräteeinstellungen. Bestehende Sprachfreigaben bleiben erhalten."));
    }else if(row.hiddenVoices||(row.voices?.includes("*")&&!model.profiles.length)){
      form.append(node("p","Nicht sichtbare Sprachfreigaben bleiben beim Speichern erhalten."),field("Alle Sprachfreigaben dieses Eintrags entfernen",clearVoices));
    }else if(row.voices?.includes("*"))form.append(node("p","Bislang sind alle berechtigten Profile zugelassen. Beim Speichern gilt nur die neue Auswahl."));
    if(!model.devicesOnly)form.append(permissions,node("small",model.profiles.length?"Gib das gewünschte Profil sowohl für die Quelle als auch für das Wiedergabeziel frei. Ohne Auswahl bleibt nur die Bedienung über die Oberfläche.":"Für Sprachzugriff zuerst unter Stimmen die Mediathek für ein Profil freigeben."));
    form.onsubmit=run(async()=>{
      const values={group:row.group,type:device&&!edit?type.value:row.type,name:name.value.trim(),room:room.value.trim(),
        clearVoices:clearVoices.checked,voices:clearVoices.checked?[]:profiles.filter(v=>v.input.checked).map(v=>v.id),id:row.id,ticket:row.ticket,folder:row.folder};
      if(device){
        if(wake.checked&&(removeMac.checked||(!row.hasMac&&!mac.value.trim())))throw new Error("Für automatisches Aufwecken die MAC-Adresse eintragen.");
        if(removeMac.checked||mac.value.trim())values.mac=removeMac.checked?"":mac.value.trim();
        Object.assign(values,{note:note.value.trim(),ip:ip.value.trim(),autoWake:wake.checked,client:client.value.trim(),uuid:uuid.value.trim(),sha256:pin.value.trim()});
      }
      const result=await action(edit?"rights":"register",values);
      if(device){chosen=row.id||result.id;return test({...values,id:chosen},!edit);}
      await home();say("Quelle gespeichert. Die Mediathek übernimmt die neue Auswahl.");
    });
    const controls=line(back(),save);
    if(device&&!edit)controls.prepend(button("Zurück zu Geräten",()=>devices()));
    if(device&&edit)controls.append(button("Verbindungsoptionen",()=>test(row,false)));
    if(edit&&row.editable)controls.append(button("Entfernen",()=>{
      show("Verbindung entfernen?","Bestätigung");
      body.append(node("p",row.name+" wird aus der Mediathek entfernt. Die Dateien auf der Quelle bleiben erhalten."),
        line(back(),button("Jetzt entfernen",async()=>{await action("remove",{id:row.id,group:row.group});await home();})));
    }));
    form.append(controls);body.append(form);
  }
  async function test(row,pair){
    show(row.name,"03   /   Verbindung prüfen");
    const command=async key=>{
      say(key==="pair"?"Bitte jetzt am Samsung-TV bestätigen …":"Fähigkeiten werden geprüft …");
      return (await action(key,{id:row.id})).text;
    };
    const probe=async()=>{
      const reply=await command("probe");
      say(reply);
      $("mwTrail").textContent="MEDIATHEK   /   "+scope+"   /   Prüfergebnis";
    };
    const pairNow=async()=>{
      say(await command("pair"));
      controls.querySelectorAll("[data-test-media]").forEach(b=>b.remove());
    };
    const controls=line(button("Fähigkeiten prüfen",probe));
    if(row.type==="samsung")controls.prepend(button("TV koppeln",pairNow));
    if(row.canTest&&!pair&&row.type!=="plex"){
      controls.append(button("Testbild",async()=>say((await action("test",{id:row.id})).text)),
        button("Leiser Testton",async()=>say((await action("test",{id:row.id,audio:true})).text)));
      [...controls.children].slice(-2).forEach(b=>b.dataset.testMedia="");
    }
    body.append(node("p",["Gespeichert",row.room,types[row.type],row.note].filter(Boolean).join(" · ")),controls,line(back(),button("Fertig",()=>dialog.close(),true)));
    if(!$("work").disabled&&!deviceAccess.active())controls.append(button("Bedienfreigabe für diesen Browser prüfen",()=>{
      if(!window.management.media(scope,row.id))say("Lokalen Projektzugang und laufende Aktion prüfen.");
    }));
    if(pair&&row.type==="samsung")await pairNow();
  }
  function close(){
    if(dialog.open)dialog.close();
    finish();
  }
  function finish(){
    if(!scope)return;
    clearTimeout(expiry);page++;body.inert=false;busy=false;dialog.removeAttribute("aria-busy");
    if(grant)api("cinema",{op:"setup",project:scope,grant,action:"lock"}).catch(()=>{});
    const reload=dirty&&afterClose,id=chosen;
    grant="";scope="";model=null;dirty=false;chosen=null;afterClose=null;body.replaceChildren();say("");
    if(reload)reload(id).catch(error=>{if(error.name!=="AbortError")$("cinemaNotice").textContent=error.message;});
  }
  function open(project,next,ref,onClose,blocked){
    if(dialog.open)return;
    scope=project;afterClose=onClose;page++;
    if(blocked){
      show("Einrichtung gesperrt","Werkzeuggrenzen");say(blocked);dialog.showModal();return;
    }
    show("Einrichtung freigeben","Lokale Bestätigung");
    const form=node("form"),code=input("mwCode");code.type="password";code.required=true;code.autocomplete="off";
    const submit=node("button","Weiter","mwPrimary");submit.type="submit";
    form.append(node("p","Bestätige die Einrichtung für fünf Minuten in diesem Projekt."),field(deviceAccess.credential(),code),line(submit));
    form.onsubmit=run(async()=>{
      const value=code.value;code.value="";
      grant=(await send("setup",{action:"unlock",code:value})).grant;
      expiry=setTimeout(close,300000);
      return home(next,ref);
    });
    body.append(form);dialog.showModal();code.focus();
  }
  $("mwClose").onclick=close;
  dialog.onclose=()=>{if(!dialog.open)finish();};
  return {open,close};
})();
