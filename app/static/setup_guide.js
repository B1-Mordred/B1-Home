"use strict";
// This guide moves between existing project forms. Only those forms may send requests.
// Keep the current selection in this tab, never a copy of a credential or a pairing code.
window.setupGuide=(()=>{
  const box=$("setupGuide"),desk=$("desk"),links=$("guideLinks"),message=$("guideMessage");
  const area=()=>desk.dataset.section;
  const visible=id=>$(id)&&!$(id).closest("[hidden]");
  const idle=()=>desk.open&&desk.getAttribute("aria-busy")!=="true"&&!$("confirm").open;
  let project="",epoch=null,allowed=false,step=null;
  function focus(id){
    const target=$(id);
    if(!target||target.disabled||!visible(id)){
      message.textContent="Dieser Schritt ist noch nicht verfügbar. Dienst und Freigabe prüfen, dann erneut versuchen.";
      return;
    }
    for(let p=target.parentElement;p&&p!==desk;p=p.parentElement)
      if(p.tagName==="DETAILS")p.open=true;
    if(target.tabIndex<0&&!target.hasAttribute("tabindex"))target.tabIndex=-1;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:"center"});
  }
  function link(label,action){
    const b=element("button",label);
    b.type="button";
    const current=step;
    b.onclick=()=>{
      if(!idle()||current!==step)return;
      message.textContent="";
      if(typeof action==="string")focus(action);else action();
    };
    links.append(b);
    return b;
  }
  function reset(){
    const previous=step;
    step=null;box.hidden=true;delete box.dataset.path;
    previous?.cleanup?.();
    $("guidePosition").textContent=$("guideTitle").textContent=$("guideHint").textContent=message.textContent="";
    links.replaceChildren();
    $("guideStart").hidden=false;
  }
  function draw(anchor,kind,n,total,title,hint,more={}){
    step={kind,anchor,...more};
    box.dataset.path=kind;
    $(anchor).before(box);
    box.hidden=false;$("guideStart").hidden=true;
    $("guideProgress").max=total;$("guideProgress").value=n;
    $("guidePosition").textContent="Einrichtung · "+n+" von "+total+" · "+project;
    $("guideTitle").textContent=title;
    $("guideHint").textContent=hint;
    message.textContent="";links.replaceChildren();
    $("guideBack").hidden=n===1||!!step.done;
    $("guideCancel").textContent=step.done?"Fertig":"Abbrechen";
  }
  function access(){
    if(visible("deviceAdminPin"))focus("deviceAdminPin");
    else if(visible("systemCode"))focus("systemCode");
    else if(visible("deviceCode"))focus("deviceCode");
    else message.textContent="Im lokalen Projekt den Adminzugang öffnen. Bei Privatmodus oder Notstopp bleibt die Einrichtung gesperrt.";
  }
  // One entry for the picker, form shortcuts and the management links.
  // A directory announcement alone never authorises a connection.
  const paths=[
    ["shelly","Shelly","shPanel"],["tuya","Tuya und Smart Life","tyPanel"],
    ["vacuum","Sauger mit MQTT-Zugang","vacPanel"],["wled","WLED-Leuchte","wledPanel"],
    ["esp","ESP über USB","nodeSetup"],["ir","IR-Hub","nodeSetup"],["gateway","Zigbee-Gateway","nodeSetup"],
    ["adapter","HTTP-Sensor","adapterPanel"],["house","Hausautomation","house"],
    ["camera","ONVIF-Kamera","cameraArea"],["media","TV und Audio","mediaConnect"],
    ["home","Home Assistant","homeSection"],["station","Sprachstation","voiceStations"],
    ["terminal","Raumterminal","worldTerminals"],["directory","Weitere LAN-Geräte","discoveryPanel"]
  ];
  const titleOf=kind=>paths.find(p=>p[0]===kind)?.[1];
  const usb=kind=>["esp","ir","gateway"].includes(kind);
  let ports;
  function mount(handlers){
    ports=handlers;
    for(const [kind,label,id] of paths){
      const anchor=$(id);
      if(["directory","media","station"].includes(kind))continue;
      const button=element("button","Mit Assistent · "+label);
      button.type="button";button.className="guideEntry";button.dataset.setup=kind;
      button.onclick=()=>{if(idle())start(kind);};
      const head=anchor.querySelector(":scope > summary,:scope > .nodeStrip");
      if(head)head.after(button);else anchor.prepend(button);
    }
  }
  function waitFor(kind,reason){
    reset();
    const anchor=area()==="rooms"?"cameraArea":"discoveryPanel";
    draw(anchor,kind,2,3,titleOf(kind)||"Gerät prüfen",reason);
    link("Verfügbarkeit erneut prüfen",()=>start(kind));
    if(!allowed&&area()==="nodes")link("Zugang prüfen",access);
    focus("guideTitle");
  }
  function start(kind,row=null){
    if(!project||!desk.open)return;
    const here=area();
    if(kind==="terminal"){reset();return terminal();}
    if(kind==="station"){
      if($("voiceOpen").hidden)return waitFor(kind,"Die Stimmenverwaltung ist hier nicht verfügbar. Zugang und Sprachdienst prüfen.");
      const selected=project;
      window.closeDesk(()=>{window.deskReset();openSetting({project:selected,topic:"stations"});});
      return;
    }
    if(kind==="home"){
      const showHome=()=>{
        $("homeSection").open=true;
        draw("homeSection","home",2,3,"Freigegebene Geräte ansehen",
          "Die lokale Verbindung und die erlaubten Geräte in Home Assistant vorbereiten. Liste laden und Eintrag prüfen. Aktionen bleiben gesondert bestätigt.");
        link("Zur Geräteliste","loadEntities");focus("guideTitle");
      };
      if(here==="apps"){reset();showHome();return;}
      if($("homeSection").hidden)return waitFor(kind,"Keine Verbindung im Projekt freigegeben. Home Assistant und den Zugang zu Anwendungen prüfen.");
      window.goWorkspace("apps",false,p=>{if(p===project)showHome();});
      return;
    }
    if(kind==="camera"){
      if(here==="rooms"){reset();return camera();}
      if($("roomNav")?.hidden||$("cameraArea").hidden)
        return waitFor(kind,"Für dieses Projekt fehlt der Kamerazugang. Freigegebenen Kanal auf B1 einrichten und Räume öffnen.");
      let moved=false;
      window.goWorkspace("rooms",false,p=>{if(p===project){moved=true;camera();}});
      if(!moved)waitFor(kind,"Räume sind gesperrt. Prüfe den lokalen Zugang und die eingerichteten Kamerakanäle.");
      return;
    }
    if(here!=="nodes")return;
    if(kind==="wled"||kind==="vacuum"){
      reset();
      if(!visible(kind==="wled"?"wledKey":"vacId"))return waitFor(kind,"Dienst und Freigabe prüfen, dann erneut versuchen.");
      manual(kind);
      return;
    }
    reset();
    if(kind==="media"){
      if(!visible("mediaConnect"))return waitFor(kind,"Die Mediathek ist hier nicht verfügbar. Projektauswahl, Freigabe und Mediendienst prüfen.");
      choose();
      window.cinemaUI.setup("devices",row?.id);
      return;
    }
    if(["directory","shelly","tuya"].includes(kind)){
      if(!visible("discoveryPanel"))return waitFor(kind,"Die Geräteerkennung ist gesperrt. Zugang und Erkennungsdienst prüfen.");
      const text=kind==="directory"?"":kind;
      draw("discoveryPanel","search",2,3,titleOf(kind),
        "Ein Gerät auswählen und Name und Raum prüfen. Ohne aktuellen Treffer Gerät, lokale Erkennung und Filter prüfen.");
      link("Funde durchsuchen","discoverySearch");
      if(text&&visible(kind==="tuya"?"tyDevice":"shDevice")&&$(kind==="tuya"?"tyDevice":"shDevice").value)
        link("Bereits benannt",()=>ports.channels(kind));
      ports.search(text);
      focus("guideTitle");
      return;
    }
    const anchor=paths.find(p=>p[0]===kind)?.[2];
    if(!anchor||!visible(anchor))return waitFor(kind,"Dieser Bereich ist gesperrt oder der lokale Dienst ist nicht aktiv. Freigabe und Dienst prüfen.");
    if(usb(kind)){
      ports.clearProbe();
      $("nodeSetup").open=true;
      draw("nodeSetup",kind,2,5,titleOf(kind)+" vorbereiten",
        "Zuerst den Raum anlegen und die Lasten trennen. USB-Anschluss und Board prüfen. Die Chipabfrage kann das Gerät neu starten."+
        (row?" Nur der zum Fund passende Chip darf übernommen werden.":""),{source:row?.id,cleanup:ports.clearProbe});
      if(!$("nodeLocation").options.length)link("Raum anlegen","nodeRoom");
      link("Zur Chipprüfung","nodeProbe");
    }else if(kind==="house"){
      $("house").open=true;
      draw("house",kind,2,3,"Geräte und Räume prüfen",
        "Sensoren und Leuchten zuerst im jeweiligen Dienst einrichten. Geräte einem Raum zuordnen oder Verbindungen prüfen. Gruppen und Regeln bleiben getrennt.");
      if(visible("haTest"))link("Zur Verbindungsprüfung","haTest");
      if(visible("haDevices"))link("Zu den Räumen","haDevices");
      if(visible("haComposer"))link("Gruppe anlegen","haName");
      if(visible("haEditor"))link("Regel simulieren","haSource");
    }else if(kind==="adapter"){
      if(row&&!ports.sensor(row.id))return waitFor(kind,"Dieser Sensor ist nicht mehr verfügbar. Im Verzeichnis erneut auswählen.");
      draw("adapterPanel",kind,2,3,"Sensor und Version prüfen",
        "Gerät benennen und passende Adapterversion auswählen. „Einmal lesen“ erfordert eine Bestätigung. Automatisches Lesen bleibt separat."+
        (visible("adapterSelection")?"":" Noch kein passender HTTP-Sensor gemeldet."),{id:row?.id});
      if(visible("adapterSelection")){
        link("Zum Sensor","adapterDevice");
        link("Zur Einzelmessung","adapterTrial");
      }
      if(visible("adapterImport"))link("Beschreibung ergänzen","adapterDoc");
      link("Zum Verzeichnis",()=>start("directory"));
    }
    focus("guideTitle");
  }
  function camera(){
    draw("cameraArea","camera",2,3,"Kamera und Kanal prüfen",
      "Ein LAN-Fund meldet den Sender. Nur auf B1 eingerichtete Kanäle stehen hier zur Wahl. Zugang bestätigen, Kanal vergleichen und „Funktionen prüfen“ wählen. Es wird kein Livebild geöffnet.",
      {cleanup:()=>{$("roomCode").value="";}});
    link("Zur Kameraauswahl",()=>{
      if(visible("roomGrant"))focus("roomCode");
      else if(visible("roomSelect"))focus("roomDevice");
      else message.textContent="Noch kein Kanal verfügbar. Status unter Räume und lokale Kamerakonfiguration prüfen.";
    });
    link("Zur Funktionsprüfung","roomProbe");
    focus("guideTitle");
  }
  function progressNode(phase,device){
    if(!usb(step?.kind))return;
    const {kind,source,cleanup}=step;
    const draft=phase==="draft";
    draw("nodeSetup",kind,draft?4:3,5,titleOf(kind)+" · "+device,
      draft?"Anschlussplan und Lastschutz am Gerät vergleichen, dann Zuordnung bestätigen. Bauen und Flashen sind getrennte Entscheidungen.":
        "Board, Bezeichnung, Raum und Bauteile prüfen. Den Anschlussplan anzeigen."+
        (kind==="ir"?" IR-Hub vorbereiten und Pins vergleichen.":kind==="gateway"?" WLAN oder W5500 für das Gateway auswählen.":""),
      {id:device,source,cleanup});
    if(draft)link("Zum Lastschutz","nodeChecked");
    else{
      link("Zum Profil",kind==="gateway"?"nodeGateway":kind==="ir"?"nodeIRExample":"nodeBoard");
      link("Zum Anschlussplan","nodeDraft");
    }
    focus("guideTitle");
  }
  function complete(anchor,heading,hint,target,id){
    const kind=step.kind;
    draw(anchor,kind,3,3,heading,hint,{done:true,id});
    if(target)link("Auswahl prüfen",target);
    focus("guideTitle");
  }
  function track(kind,id){
    const current=step;
    if(!current||current.done||current.kind!==kind||current.id&&current.id!==id)return ()=>false;
    return ()=>step===current&&desk.open;
  }
  function choose(){
    if(!project||!desk.open||area()!=="nodes")return;
    if(step&&step.kind!=="choose")reset();
    $("guideReceipt").textContent="";
    draw("discoveryPanel","choose",1,3,"Welches Gerät möchtest du einrichten?",
      "Wähle am Fund „Einrichten“. Prüfe Namen, Raum und Kennung. Fehlt der Treffer, wähle den passenden Weg unten.");
    if(!allowed)link("Einrichtung freigeben",access);
    if(visible("discoveryPanel"))link("Funde durchsuchen","discoverySearch");
    for(const [kind,label] of paths)link(label,()=>start(kind)).dataset.path=kind;
  }
  function manual(kind){
    const robot=kind==="vacuum",target=robot?"vacId":"wledKey";
    if(!visible(target)){
      message.textContent="Gerätebereich gesperrt oder Dienst inaktiv. Zugang und Dienst prüfen, dann hier erneut auswählen.";
      if(!allowed)access();
      return;
    }
    const field=$(target).closest("details");
    if(!allowed&&$(robot?"vacPair":"wledPair").disabled){
      draw("discoveryPanel","unlock",2,3,"Zugang zur Einrichtung",
        "Gib erst die Einrichtung frei. Anschließend kannst du die Kennung eintragen.",{resume:kind});
      message.textContent="Zum Binden erst die Einrichtung freigeben.";
      link("Freigabe prüfen",access);
      if(visible("deviceCode"))window.openDeviceAccess();else access();
      return;
    }
    field.open=true;
    draw(field.id,kind,2,3,robot?"Vorhandenen Sauger binden":"Leuchte zuordnen",robot?
      "Die MQTT-Kennung steht in Valetudo. Für die Einrichtung genügt Gerätestufe 2. Mit „Binden“ zuerst die Vorschau prüfen.":
      "Kennung, Name, Raum und Helligkeitsgrenze prüfen. „Neue Leuchte zuordnen“ zeigt die Vorschau.");
    link("Zur Kennung",target);
    focus(target);
  }
  function found(row,cleanup,naming=false){
    if(!naming&&row.kind==="vacuum"){manual("vacuum");return;}
    const robot=!naming&&row.kind==="valetudo";
    const channel=["shelly","tuya"].includes(row.kind);
    const label=[row.display||row.name||row.title,row.room,row.id.slice(0,8)].filter(Boolean).join(" · ");
    draw(robot?"vacSetup":"discoveryEdit",robot||channel?row.kind:"directory",2,channel?4:3,label,robot?
      "Zugang wählen und Verbindung prüfen. Nur die bestätigte Bindung zählt. Noch kein Fahrbefehl.":
      channel?"Namen und Raum zuordnen. Nach der Bestätigung kannst du die Kanäle prüfen.":
      "Namen, Raum und Beschreibung prüfen und in der Vorschau bestätigen. Die Zuordnung gibt keine Bedienrechte.",{id:row.id,cleanup});
    link(robot?"Zur Verbindung":"Zum Namen",robot?"vacSetup":"discoveryName");
  }
  function mapped(row,cleanup,resume=false){
    if(!resume&&(step?.id!==row.id||step.kind!==row.kind))return;
    const prefix=row.kind==="tuya"?"ty":"sh";
    if(!visible(prefix+"Device")||$(prefix+"Device").value!==row.id){reset();return;}
    draw(prefix+"Panel",row.kind,3,4,$(prefix+"Device").selectedOptions[0]?.textContent||"Kanäle einrichten",
      "Zuordnung gespeichert. Prüfe Gerät und Kanäle in der Vorschau. Die Einrichtung schaltet keinen Ausgang.",
      {id:row.id,saved:"Die Zuordnung bleibt gespeichert. Die Kanalprüfung steht noch aus.",cleanup});
    link("Zum Gerät",prefix+"Device");
    focus("guideTitle");
  }
  function paired(kind,id,source="",device=id){
    if(!step||area()!=="nodes"||!id)return;
    const fromLan=step.kind==="valetudo"&&kind==="vacuum"&&source===step.id;
    if(!fromLan&&(kind!==step.kind||step.id&&step.id!==id||source))return;
    const [anchor,target]=({vacuum:["vacPanel","vacSelect"],wled:["wledPanel","wledDevice"],
      shelly:["shPanel","shDevice"],tuya:["tyPanel","tyDevice"]})[kind];
    if($(target).value!==id||kind==="wled"&&step.candidate&&step.candidate!==id)return;
    const n=kind==="vacuum"||kind==="wled"?3:4;
    draw(anchor,kind,n,n,"Eingerichtet · "+$(target).selectedOptions[0].textContent,
      "Die Bindung ist gespeichert. Gerätegrenzen bleiben wirksam. Weitere Zugänge und die Automatik gibst du getrennt frei.",
      {done:true,id});
    link("Gerät prüfen",target);
    if(visible("deviceSetup"))link("Bedienrechte",()=>{
      const current=step;
      window.openDeviceAccess("manual",null,null,{kind,id:device,active:()=>current===step&&area()==="nodes"});
    });
    focus("guideTitle");
  }
  function terminal(){
    if($("worldNav").hidden)return waitFor("terminal","Terminals sind hier nicht verfügbar. Prüfe den lokalen Adminzugang im gewählten Projekt.");
    window.goWorkspace("world",false,p=>{
      if(project!==p)return;
      draw("worldBody","terminal",2,3,"Terminal verbinden oder auswählen",
        "Öffne am Terminal die Kopplung. Gleiche die Anfrage ab oder nutze einen Einmalcode. Bereits gekoppelt? Wähle direkt „Konfigurieren“.");
      $("worldTerminals").open=true;
      link("Neue Kopplung","worldStation");
      link("Gekoppelte Terminals",()=>focus("worldClients"));
      focus("guideTitle");
    });
  }
  function station(row){
    if(area()!=="world"||step?.kind!=="terminal"||row.project!==project)return;
    const title="Terminal · "+(row.displayName||row.name)+" · "+row.room;
    const hint=row.stale?"Rechte geändert. Kopplung prüfen.":"Kopplung vorhanden. Prüfe Standort, Anzeige und Freigaben. Änderungen erst in der Vorschau bestätigen.";
    if(step.id===row.key){
      if($("guideTitle").textContent!==title)$("guideTitle").textContent=title;
      if($("guideHint").textContent!==hint)$("guideHint").textContent=hint;
      return;
    }
    draw("worldBody","terminal",3,3,title,hint,{done:true,id:row.key});
    link("Zum Terminal","worldStationTitle");
    link("Persönliche Rechte","worldStationPersonal");
    link("Geräterechte","worldStationDevices");
  }
  function end(back){
    if(!step||!idle())return;
    const saved=step.saved;
    if(step.kind==="terminal"&&step.done){
      reset();focus("worldStationTitle");return;
    }
    reset();
    window.goWorkspace("nodes",false,p=>{
      if(p!==project)return;
      if(back){choose();focus("guideTitle");}
      else focus("guideStart");
      $("guideReceipt").textContent=saved||"";
    });
  }
  $("guideBack").onclick=()=>end(true);
  $("guideCancel").onclick=()=>end(false);
  $("guideStart").onclick=()=>{if(idle()){choose();focus("guideTitle");}};
  return {choose,found,mapped,paired,station,reset,
    mount,start,track,
    failed(trigger){
      if(!step||step.done||!trigger||!desk.open)return;
      if(step.anchor&&$(step.anchor)?.contains(trigger))
        message.textContent="Schritt offen. Hinweis im Formular prüfen und anschließend erneut versuchen.";
    },
    deviceRequest(){
      const current=step,version=epoch,scope=project;
      return ()=>step===current&&desk.open&&area()==="nodes"&&epoch===version&&scope===project;
    },
    prepared(device,ref){
      if(!usb(step?.kind)||step.done)return true;
      if(step.source&&ref!==step.source){
        message.textContent="Der USB-Chip passt nicht zum LAN-Fund. Anschluss prüfen und denselben Chip erneut abfragen.";
        return false;
      }
      progressNode("probe",device);
      return true;
    },
    nodeDraft(device){
      if(usb(step?.kind)&&device&&device===step.id)progressNode("draft",device);
    },
    lostProbe(){
      if(usb(step?.kind)&&!step.done){
        step.id=null;
        message.textContent="USB-Prüfung abgelaufen. Chip erneut prüfen.";
        link("Zur Chipprüfung","nodeProbe");
      }
    },
    nodeGuard(device,spec){
      if(!usb(step?.kind)||step.done)return;
      if(step.id!==device||!device)throw new Error("USB-Chip für die aktuelle Auswahl erneut prüfen.");
      if(step.kind==="ir"&&(!spec.parts.includes("ir")||spec.gateway)||step.kind==="gateway"&&!spec.gateway)
        throw new Error("Profil für "+titleOf(step.kind)+" und Verdrahtung prüfen.");
    },
    nodeSaved(device){
      if(!usb(step?.kind)||step.id!==device||$("nodeSelect").value!==device)return;
      draw("nodeSetup",step.kind,5,5,"Zugeordnet · "+$("nodeSelect").selectedOptions[0].textContent,
        "Der geprüfte Chip ist gespeichert. Firmware und Selbsttest am Gerät prüfen. Erst ein erfolgreicher Selbsttest belegt die Betriebsbereitschaft.",
        {done:true,id:device});
      link("Gerät prüfen","nodeSelect");link("Zur Firmware","nodeVersion");focus("guideTitle");
    },
    nodeChange(id){
      if(usb(step?.kind)&&step.done&&step.id!==id)reset();
    },
    cameraChecked(id,label){
      if(step?.kind==="camera"&&id&&$("roomDevice").value===id)
        complete("cameraArea","Kanal geprüft · "+label,"Die Antwort steht unter Räume. Übertrage Bild oder Ton nur nach eigener Freigabe.","roomDevice",id);
    },
    sensorChecked(id,digest){
      complete("adapterPanel","Einzelmessung abgeschlossen","Prüfe die Antwort des ausgewählten Sensors. Der Lesetest richtet keinen Dauerbetrieb ein.","adapterDevice",id);
      step.digest=digest;
    },
    sensorVersion(digest){
      if(step?.kind==="adapter"&&step.done&&step.digest!==digest)reset();
    },
    loadingHome(){
      if(step?.kind==="home"&&step.done)start("home");
      return track("home");
    },
    homeList(count){
      if(!count){message.textContent="Keine Geräte freigegeben. Entitäten prüfen und erneut laden.";return;}
      complete("homeSection","Geräteliste geladen","Wähle die freigegebene Entität und prüfe den Status. Bisher wurde keine Aktion am Gerät ausgelöst.","entity");
    },
    houseChecked(verb){
      const label={link:"Raumzuordnung gespeichert",scene:"Gruppe gespeichert",diagnose:"Verbindungsprüfung abgeschlossen",simulate:"Simulation abgeschlossen"}[verb];
      if(label)complete("house",label,"Ergebnis und Hinweise unter Hausautomation prüfen. Eine Regel erfordert eine eigene Freigabe.","haMessage");
    },
    directorySaved(row){
      if(step?.kind!=="directory"||step.id!==row.id)return;
      if(!row.saved){reset();return;}
      if(ports.sensor(row.id)){
        start("adapter",row);
        if(step?.kind==="adapter")step.saved="Die Zuordnung bleibt gespeichert.";
        return;
      }
      complete("discoveryPanel","Benannt · "+(row.display||row.name),"Name und Raum sind gespeichert. "+
        (row.driver?"Bei aktiver Verbindung kannst du den Status am Eintrag separat abfragen.":"Der Verzeichniseintrag allein ist keine Kopplung."),"discoverySearch",row.id);
    },
    directoryRows(rows){
      if(step?.kind!=="directory"||!step.id)return;
      if(!rows.some(r=>r.id===step.id&&(!step.done||r.saved)))reset();
    },
    validateLight(key){
      if(step?.kind==="wled"&&step.candidate&&step.candidate!==key)
        throw new Error("Die Kennung passt nicht zum Fund. Leuchte im Verzeichnis neu wählen oder die manuelle Einrichtung öffnen.");
    },
    wledSource(id,key,cleanup){
      if(step?.kind!=="wled"||step.done)return false;
      Object.assign(step,{source:id,candidate:key,cleanup});
      return true;
    },
    wledMissing(){
      reset();
      $("guideReceipt").textContent="Leuchte nicht mehr verfügbar. Erneut im Verzeichnis prüfen.";
      $("guideReceipt").scrollIntoView({block:"center"});
    },

    setContext(state){
      const next=!!(state.deviceAdmin?.active||state.deviceSetup?.rightsSeconds);
      if(project!==state.project||state.policy.epoch!==epoch||allowed&&!next&&step?.kind!=="valetudo"||state.initiative.stopped){
        reset();$("guideReceipt").textContent="";
      }
      project=state.project;epoch=state.policy.epoch;allowed=next;
      if(step?.kind==="choose")choose();
    },
    manualActive(){
      return area()==="nodes"&&(step?.kind==="wled"||step?.kind==="vacuum")&&!step.done&&
        document.activeElement===$(step.kind==="wled"?"wledKey":"vacId");
    },
    rendered(){
      // Saving the name hides discoveryEdit during reload, before mapped() or
      // directorySaved() checks the server's acknowledgement of this exact row.
      if(step&&!["discoveryPanel","discoveryEdit","vacSetup","worldBody"].includes(step.anchor)&&!visible(step.anchor))reset();
      if(allowed&&step?.resume&&area()==="nodes")manual(step.resume);
    },
    deviceSelection(kind,id){
      if(step?.kind===kind&&(step.saved||step.done||step.kind==="adapter"&&step.id)&&step.id!==id){
        reset();
        $("guideReceipt").textContent="Geräteauswahl geändert. Bitte erneut auswählen.";
      }
    },
    leave(){reset();$("guideReceipt").textContent="";},
    forget(kind){if(step?.kind===kind)reset();},
    missing(kind,id){
      if(step?.kind===kind&&step.id===id&&!step.done){
        reset();
        $("guideReceipt").textContent="Auswahl nicht mehr verfügbar. Gerät und Freigabe prüfen und erneut auswählen.";
      }
    },
    registered(){
      if(step?.kind==="valetudo")
        step.saved="MQTT-Zugang gespeichert. Verbindung und Bindung stehen noch aus.";
    },
    waiting(){
      if(step?.kind==="terminal"&&!step.done){
        step.saved="Kopplung freigegeben. Die Bestätigung am Terminal kann noch ausstehen.";
        message.textContent=step.saved+" Danach unter „Konfigurieren“ fortfahren.";
      }
    },
    stations(rows){
      if(step?.kind!=="terminal"||!step.id)return;
      const row=rows.find(r=>r.key===step.id&&r.project===project);
      if(row)station(row);else reset();
    }
  };
})();
