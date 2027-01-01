"use strict";
// One index of links. The original editors own all reads, authorizations and writes.
window.management=(()=>{
  const box=$("management"), search=$("manageSearch"), results=$("manageResults");
  const groups=["Alle","System","Geräte und Räume","Inventar","Nutzer und Rechte","Arbeit und Automatik"];
  // Group, scope, label, search text, destination (setting, workspace#anchor or local action).
  const choices=[
    [1,"Ganz B1 · Projekt","Lernmodus für Dialoge","Auf allen Projektstufen starten und beenden, lokale Gesprächsauswertung und persönliche Freigaben.","@learning"],
    [1,"Systemadministrator · Persönliche Stufe 4","Adminzugang","Geräte als Admin bedienen, Nutzerrechte und Lernmodus verwalten. Mit B1-Anmeldecode oder persönlicher PIN eines bestätigten Adminprofils.","nodes#deviceAdmin"],
    [2,"Gerät","Gerät einrichten","Zuordnung, Kopplung und Gerätegrenzen prüfen.", "nodes#deviceSetup"],
    [3,"Projekt","Inventar und Lagerorte","Nach Artikeln, Codes und Lagerorten suchen. Bestände und Buchungen.","inventory#invSearch"],
    [4,"Person","Profile und persönliche Rechte","Nutzerverwaltung, Zugriffsrechte, Stufe, Stimme und direkte Befehle.","@rights"],
    [4,"Gerät · Person","Gerät bedienen","Browser, Terminal oder Stimmprofil einzeln freigeben und widerrufen.","!manual"],
    [4,"Gerät · Projekt","Automatik erlauben","Dauer, Regeln und KI für ein Gerät prüfen. Separat widerrufbar.","!auto"],
    [4,"Projekt","Autonomie und Werkzeuge","Stufen und wirksame Grenzen für KI und Aufträge. Keine persönliche Freigabe.","@autonomy"],
    [2,"Gerät","Raumterminals","Anzeigen und Mikrofone, Zuordnung, Kopplung und Zugriffsrechte.","world#worldTerminals"],
    [1,"Ganz B1","System und Dienste","Systemkonfiguration, Leistung, Speicher und Strom prüfen.","@system"],
    [1,"Gerät","Allgemeine Einstellungen","Browser, Darstellung, Verbindung, Vollbild und Abmeldung.","@settings"],
    [1,"Projekt","Projekte und Datenschutz","Projekt wechseln, Privatmodus, Gedächtnis, Fakten und Skills.","!library"],
    [1,"Projekt","Modelle und Modellwahl","Lokale KI für Dialog, Sprache und Analyse. Umschaltung und Bewertung.","@models"],
    [1,"Ganz B1","Modellversorgung","Fehlende Modelle und lokale Bereitstellung prüfen.","@supply"],
    [1,"Ganz B1","Modelltests","Vergleiche, Referenzen und Messergebnisse.","@tests"],
    [1,"Gerät","Ton und Mikrofon","Eingabe, Ausgabe und Vorlesen in diesem Browser.","@audio"],
    [1,"Ganz B1","Stimme und Charakter","Persönlichkeit, Aktivierungswort, Sprechtempo und Antwortlänge.","@character"],
    [1,"Projekt","Standort und Wetter","Hauptstandort, Sonnenzeiten und externe Daten.","locations"],
    [1,"Projekt","Websuche und Wissen","Öffentliche Suche, eigene Quellen und Dateien.","@web"],
    [2,"Projekt","Geräteerkennung","Verzeichnis, Namen und Beschreibungen für gefundene Geräte.","nodes#discoveryPanel"],
    [2,"Gerät","Mediathek","Fernseher, Lautsprecher, Plex und NAS verwalten.","!media"],
    [2,"Gerät","Kameras und Räume","Raumansicht, Kameras, ONVIF und Anwesenheit.","rooms"],
    [2,"Projekt","Sehen","Bilder, Analyse und lokale Bildquellen.","eyes"],
    [2,"Gerät","Smart Home","Hausautomation und Home Assistant.","nodes#house"],
    [2,"Gerät","WLED","Licht und Effekte konfigurieren.","nodes#wledPanel"],
    [2,"Gerät","Saugroboter","Valetudo, Karten und Geräteverbindung.","nodes#vacPanel"],
    [2,"Gerät","Tuya und Smart Life","Lokale Geräte, Einrichtung und Messwerte.","nodes#tyPanel"],
    [2,"Gerät","Shelly","Schalter, Messwerte und Energiedaten.","nodes#shPanel"],
    [2,"Gerät","Sensoradapter","Messwerte, Treiber und Versionen.","nodes#adapterPanel"],
    [2,"Gerät","ESP und Knoten","Hardware zuordnen und Ausgänge einrichten.","nodes#nodeSetup"],
    [3,"Projekt","Einkauf und Wartung","Bestandsübersicht und Nachbestellung.","inventory#invOverview"],
    [3,"Projekt","Material und Bestand","Stücklisten und gemeinsame Reservierungen.","inventory#invMaterials"],
    [3,"Projekt","Inventarwerkstatt","Projektzwilling mit einem ausgewählten Artikel verbinden.","inventory#invWorkbench"],
    [4,"Person","Persönlicher Code","Eigene Identität für geschriebene Befehle bestätigen.","!personal"],
    [4,"Person","Sprachoptimierung","Erkenner und persönliche Obergrenze.","@speech"],
    [4,"Person","Stimmprüfung","Zugänge und lokale Diagnose der Spracherkennung.","@diagnostics"],
    [4,"Person","Persönliche Autonomie","Gewohnheiten, Pläne und persönliche Regeln.","life"],
    [5,"Projekt","Kontrollzentrum","Offene Bestätigungen, Freigaben und Erklärungen.","controlCenter"],
    [5,"Projekt","Automatische Regeln","Zeitaufträge und Bedingungen verwalten.","rules"],
    [5,"Projekt","Eigeninitiative","Vorschläge und Anlässe konfigurieren.","initiative"],
    [5,"Projekt","Arbeitsplatz","Arbeitszeiten, Übergaben und Raumregeln.","world"],
    [5,"Projekt","Mein Tag","Kalender, Aufgaben und Entscheidungen.","personal"],
    [5,"Projekt","Projektassistenz","Planung und persönliche Unterstützung.","assistance"],
    [5,"Projekt","Abläufe","Schritte und Freigaben verwalten.","flows"],
    [5,"Projekt","Aufträge","Laufende und geplante Arbeiten.","tasks"],
    [5,"Projekt","Anwendungen","Programme und Verknüpfungen.","apps"],
    [5,"Projekt","Werkzeuge und Dateien","Funktionen und Dateiablage.","tools"],
    [5,"Projekt","Python-Skills","Lokale Erweiterungen und Skripte.","scripts"],
    [5,"Projekt","Werkstatt","Projektzwilling und Entwürfe.","partner"],
    [5,"Projekt","Maßvergleich","Abmessungen vergleichen.","dimensions"],
    [5,"Projekt","Recherche","Öffentliche Quellen vergleichen.","investigate"],
    [5,"Projekt","Protokoll","Aktivität und Verlauf nachsehen.","activity"]
  ];
  let group=0, context=null, ticket=0, cancelFocus=()=>{}, last=null;
  const normalize=text=>text.toLocaleLowerCase("de-DE").normalize("NFD").replace(/\p{M}/gu,"").replace(/ß/g,"ss");
  const tabs=groups.map((name,i)=>{
    const tab=actionButton(name,()=>{group=i;render();});
    $("manageTabs").append(tab);
    return tab;
  });
  const aliases={
    "!manual":"Gerätefreigabe Gerätefreigaben Bedienfreigabe Fernseher TV Geräte und Räume",
    "!media":"TV", "@autonomy":"Projektstufe Werkzeuggrenzen"
  };
  const cards=choices.map(([g,scope,title,description,route])=>{
    const button=actionButton("",()=>visit(route,button));
    const state=element("span",undefined,"manageState");
    button.dataset.route=route;
    button.append(element("small",scope),element("strong",title),element("span",description),state);
    results.append(button);
    return {button,g,route,state,title:normalize(title),index:normalize([title,description,scope,groups[g],aliases[route]||""].join(" "))};
  });
  function reason(route){
    if(!context)return "Status wird geladen";
    if(route==="!library")return $("knowledge").disabled?"Gedächtnis nicht verfügbar":"";
    if(route==="!media")return $("dockCinema").hidden?"Mediathek nicht verfügbar":"";
    if(["@audio","@settings","@supply"].includes(route))return "";
    if(context.privateMode)return "Privatmodus aktiv · unter Datenschutz ändern";
    if(route==="!personal")return $("personalOpen").hidden?"Persönliche Befehle nicht eingerichtet":"";
    if(["@rights","@diagnostics","@speech"].includes(route))
      return $("voiceOpen").hidden?"Stimmprofile nicht verfügbar":"";
    if(route==="@character")return $("characterPanel").hidden?"Nur im lokalen Betrieb":"";
    if(!context.desk)return "Projektzugriff fehlt · unter Datenschutz prüfen";
    if(route==="@learning"&&!context.learning)return "Lernmodus in diesem Projekt nicht verfügbar";
    if(route==="nodes#deviceAdmin"||route==="nodes#deviceSetup"){
      if(!context.checked)return "Zugangsstatus wird geladen";
      if(context.stopped)return "Notstopp aktiv · System und Dienste prüfen";
      if(context.remote)return "Verwaltung nur am lokalen B1 verfügbar";
      // No grant details are exposed when another private session is active.
      if(!context.admin&&(route==="nodes#deviceAdmin"||context.level<4))
        return "Verwaltung derzeit nicht verfügbar. Erneut auf B1 anmelden. Bei wiederholtem Fehler die Browserbindung am LAN-Proxy prüfen.";
    }
    if(route==="nodes#deviceSetup"&&context.level<4&&!context.admin?.configured&&!context.admin?.active)
      return "Unter Adminzugang mit B1-Anmeldecode oder persönlicher Admin-PIN anmelden";
    const nav=document.querySelector('[data-panel="'+route.split("#")[0]+'"]');
    if($("desk").open&&nav?.hidden)return "Im Projekt nicht verfügbar · unter Autonomie prüfen";
    return "";
  }
  function status(route){
    const why=reason(route);
    if(why)return why;
    if(route==="@learning")return context.learning;
    if(route==="@autonomy")return "Projektstufe "+context.level;
    if(route==="!library")return context.privateMode?"Privatmodus aktiv":"Projekt · "+context.project;
    if(context.admin?.system){
      if(route==="nodes#deviceAdmin")return "Systemadministrator · aktiv";
      if(route==="nodes#deviceSetup")return "Gerät im Verzeichnis auswählen";
      if(route==="!manual")return "Als Admin direkt bedienen oder weitere Zugänge freigeben";
    }
    if(route==="nodes#deviceAdmin"||route==="nodes#deviceSetup"&&context.admin?.configured)
      return context.admin?.active?"Adminzugang aktiv":context.admin?.configured?"Persönlichen Code oder B1-Anmeldecode eingeben":"B1-Anmeldecode oder persönliches Profil wählen";
    if(route==="!manual"&&context.admin?.configured)return context.admin.active?"Adminzugang aktiv":"Als Admin direkt bedienen";
    if(["!manual","!auto"].includes(route))
      return context.level<4?"Nur Widerruf · neue Freigaben ab Projektstufe 4":"Lokale Bestätigung erforderlich";
    if(route==="@system")return context.system;
    if(route==="@web")return context.web;
    return "";
  }
  let promoted;
  function render(){
    if(!box.open)return;
    const words=normalize(search.value).trim().split(/\s+/);
    tabs.forEach((tab,i)=>tab.setAttribute("aria-pressed",String(group===i)));
    $("manageStop").hidden=$("allStop").hidden;
    $("manageStop").textContent=$("allStop").textContent;
    $("manageProject").disabled=$("knowledge").disabled;
    $("manageProject").textContent=context?.privateMode?"Privatmodus":"Projekt · "+(context?.project||"…");
    let count=0,elsewhere=0;
    for(const {button,g,index,state,route} of cards){
      const match=words.every(w=>index.includes(w));
      const outside=group&&group!==g&&!(group===2&&route==="!manual");
      if(match&&outside)elsewhere++;
      button.hidden=!!outside||!match;
      if(button.hidden)continue;
      count++;
      button.setAttribute("aria-disabled",String(!!reason(route)));
      const message=status(route);
      if(state.textContent!==message)state.textContent=message;
    }
    // Keep visual order, Tab and Enter aligned. Return the previous exact hit to its slot.
    const query=words.join(" ");
    const exact=cards.find(c=>c.title===query&&!c.button.hidden);
    if(exact!==promoted){
      if(promoted)results.insertBefore(promoted.button,cards[cards.indexOf(promoted)+1]?.button||null);
      if(exact)results.prepend(exact.button);
      promoted=exact;
    }
    $("manageEmpty").hidden=!!count;
    $("manageElsewhere").hidden=!!count||!elsewhere;
    $("manageElsewhere").textContent="In allen Bereichen suchen · "+elsewhere;
    const info=count+" "+(count===1?"Eintrag":"Einträge")+" · "+(context?.privateMode?
      "Persönliche und projektbezogene Einstellungen ruhen.":"Die Angabe auf jeder Karte zeigt, für wen die Einstellung gilt.");
    if($("manageInfo").textContent!==info)$("manageInfo").textContent=info;
  }
  function clear(){
    group=0;search.value="";$("manageNext").hidden=true;
    render();
  }
  function discard(){
    ticket++;cancelFocus();last=null;context=null;
    box.close();clear();$("dockInventory").hidden=true;
    $("manageProject").textContent=$("manageInfo").textContent="";
    for(const card of cards)card.state.textContent="";
    $("manageOpen").removeAttribute("data-return");
  }
  function open(){
    if(!active||document.querySelector("dialog:modal"))return;
    ticket++;cancelFocus();
    $("dockTools").hidden=true;$("dockToggle").setAttribute("aria-expanded","false");
    $("manageOpen").removeAttribute("data-return");
    $("manageNext").hidden=true;
    box.showModal();render();
    if(last&&!last.hidden)last.focus();
    else search.focus();
    last=null;
  }
  const prerequisites={
    wledPanel:"WLED · Leuchtendienst und verfügbare Leuchten im Geräteverzeichnis prüfen.",
    vacPanel:"Saugroboter · Valetudo-Dienst und eingerichtete Sauger prüfen.",
    shPanel:"Shelly · Geräteverzeichnis und lokale Einrichtung prüfen.",
    tyPanel:"Tuya und Smart Life · Geräteverzeichnis und lokale Einrichtung prüfen.",
    nodeSetup:"ESP und Knoten · zuerst die Verfügbarkeit des Knotendienstes prüfen.",
    invMaterials:"Material und Bestand · eine Stückliste in der Werkstatt hinterlegen.",
    invWorkbench:"Inventarwerkstatt · Artikel auswählen und verfügbare Knoten im Projektzwilling prüfen."
  };
  function clearHint(){
    cancelFocus();
    $("manageHint")?.remove();
  }
  // Focus a lazily populated control once. Never steal focus after another user action.
  function reveal(section,id,mark,ready=null){
    clearHint();
    const desk=$("desk");
    const current=()=>ticket===mark&&active&&!document.hidden&&desk.open&&desk.dataset.section===section&&
      !document.querySelector("dialog:modal");
    const observer=new MutationObserver(focus);
    let cancelled=false;
    const stop=()=>{
      cancelled=true;
      observer.disconnect();
      clearTimeout(timer);
      for(const event of ["pointerdown","keydown"])document.removeEventListener(event,stop,true);
    };
    const timer=ready?null:setTimeout(()=>{
      stop();
      if(!current())return;
      const hint=element("div",undefined,"card");
      hint.id="manageHint";hint.tabIndex=-1;
      hint.append(element("p",prerequisites[id]||"Bereich derzeit nicht verfügbar. Projekt und Freigaben prüfen."));
      const next=section==="nodes"?"discoveryPanel":section==="inventory"?"invSearch":"";
      if(next&&next!==id&&$(next)&&!$(next).closest("[hidden]")){
        hint.append(actionButton(section==="nodes"?"Geräteverzeichnis anzeigen":"Artikel auswählen",()=>{
          if(current())reveal(section,next,mark);
        }));
      }
      $(section).prepend(hint);
      hint.focus();
    },prerequisites[id]?900:4000);
    cancelFocus=stop;
    for(const event of ["pointerdown","keydown"])document.addEventListener(event,stop,true);
    // The device request has its own completion and error handling. A slow list is still valid.
    if(ready){
      ready.then(()=>{if(!cancelled)focus();stop();},stop);
      return;
    }
    observer.observe(desk,{attributes:true,attributeFilter:["hidden","open","data-section"],subtree:true,childList:true});
    function focus(){
      if(!current()){stop();return;}
      const target=$(id);
      if(!target||target.closest("[hidden]"))return;
      for(let d=target.closest("details");d;d=d.parentElement.closest("details"))d.open=true;
      const item=target.matches("details")?target.querySelector("summary"):target;
      if(!item?.getClientRects().length)return;
      stop();
      if(item.tabIndex<0)item.tabIndex=-1;
      item.focus({preventScroll:true});item.scrollIntoView({block:"center",behavior:"instant"});
    }
    focus();
  }
  function withdrawal(mark){
    const empty=$("deviceWithdrawal").hidden;
    $("accessUnavailable").hidden=false;
    reveal("nodes",empty?"accessUnavailable":"deviceWithdrawal",mark);
  }
  function accessPanel(mark,mode,profile=null,media=null){
    const loaded=window.openDeviceAccess(mode,profile,media);
    if(mode&&!$("controlAccess").hidden)reveal("nodes","accessDevice",mark,loaded);
    else if(!$("deviceCode").closest("[hidden]"))reveal("nodes","deviceCode",mark);
    else reveal("nodes","deviceSetup",mark);
    return loaded;
  }
  function visit(route,button){
    if(!active||!box.open)return;
    const blocked=reason(route);
    if(blocked){
      $("manageInfo").textContent=blocked;
      const next=$("manageNext");
      const admin=route==="nodes#deviceAdmin"||route==="nodes#deviceSetup";
      if(admin&&(!context?.checked||!context.admin||context.stopped||context.remote)&&context?.desk&&!context.privateMode){
        next.hidden=true;
        next.onclick=null;
        if(context.stopped&&!reason("@system")){
          next.textContent="System und Dienste prüfen";
          next.onclick=()=>visit("@system",button);
          next.hidden=false;
          next.focus();
        }
        return;
      }
      const dest=context?.privateMode||!context?.desk?"!library":
        route==="nodes#deviceSetup"&&context.admin?"nodes#deviceAdmin":"@autonomy";
      next.hidden=!!reason(dest)||route===dest;
      next.textContent=dest==="!library"?"Projekte und Datenschutz öffnen":
        dest==="nodes#deviceAdmin"?"Adminzugang":"Autonomie prüfen";
      next.onclick=()=>visit(dest,button);
      if(!next.hidden)next.focus();
      return;
    }
    if($("desk").getAttribute("aria-busy")==="true"){
      $("manageInfo").textContent="Eine Aktion läuft. Bitte kurz warten.";return;
    }
    const project=settingsProject,mark=++ticket;
    last=button;
    box.close();
    $("manageOpen").dataset.return="true";
    const current=()=>mark===ticket&&active&&settingsProject===project&&!document.hidden;
    const dialogs={"!library":["knowledge","library"],"!personal":["personalOpen","personalPanel"],
      "!media":["openCinema","cinemaPanel"],"@rights":[null,"voicePanel"],
      "@diagnostics":[null,"voicePanel"],"@speech":[null,"voicePanel"]};
    const setting=()=>openSetting({project,topic:route.slice(1)});
    if(dialogs[route]){
      const [trigger,id]=dialogs[route];
      if(trigger)$(trigger).click();else setting();
      if($(id).open)$(id).addEventListener("close",()=>{if(current())open();},{once:true});
      return;
    }
    if(route.startsWith("@")){
      if(["@settings","@audio","@character","@supply"].includes(route)&&$("desk").open)
        window.closeDesk(()=>{if(current())setting();});
      else setting();
      return;
    }
    const access=route==="!manual"||route==="!auto";
    const [section,id]=(access?"nodes#deviceSetup":route).split("#");
    window.goWorkspace(section,false,p=>{
      if(!current()||project!==p)return;
      if(route==="nodes#deviceSetup")window.setupGuide.choose();
      const setup=route==="nodes#deviceSetup"||route==="!manual"&&$("deviceSetup").hidden;
      if(setup&&context.admin?.active&&!$("deviceAdminList").hidden){
        reveal("nodes","discoverySearch",mark);
        return;
      }
      if(route==="nodes#deviceAdmin"||setup&&
          context.admin?.configured&&!$("deviceAdmin").hidden&&($("deviceSetup").hidden||!$("deviceAdminLabel").hidden)){
        reveal("nodes",$("deviceAdminLabel").hidden?"deviceAdmin":"deviceAdminPin",mark);
        return;
      }
      if(access&&$("deviceSetup").hidden)return withdrawal(mark);
      if(id==="deviceSetup")return accessPanel(mark,access?route.slice(1):"");
      if(id)reveal(section,id,mark);
    });
  }
  $("dockInventory").onclick=()=>{if(active&&!$("work").disabled)window.goWorkspace("inventory");};
  $("manageOpen").onclick=open;
  $("manageStop").onclick=()=>{box.close();$("allStop").click();};
  $("manageClose").onclick=()=>box.close();
  $("manageProject").onclick=()=>visit("!library",$("manageProject"));
  $("manageAll").onclick=()=>{clear();search.focus();};
  $("manageElsewhere").onclick=()=>{group=0;render();search.focus();};
  search.oninput=()=>{$("manageNext").hidden=true;render();};
  search.onkeydown=e=>{
    if(e.key==="Enter"&&!e.isComposing){
      e.preventDefault();results.querySelector('button:not([hidden])[aria-disabled="false"]')?.click();
    }
  };
  function scope(s){
    if(!s){discard();return;}
    if(context&&(context.project!==s.project||context.privateMode!==!!s.private||
       context.epoch!==s.policyEpoch))discard();
    $("dockInventory").hidden=!active||!s.desk;
    context={...context,project:s.project,privateMode:!!s.private,desk:!!s.desk,level:s.level,epoch:s.policyEpoch};
    render();
  }
  function update(s){
    if(!context||context.project!==s.memory?.project)return;
    if(context.stopped!==!!s.stopped||context.remote!==!!s.remote||!!context.admin!==!!s.deviceAdmin)
      $("manageNext").hidden=true;
    context.checked=true;
    context.stopped=!!s.stopped;
    context.remote=!!s.remote;
    context.admin=s.deviceAdmin;
    const d=s.dialogLearning;
    context.learning=!d?"":d.system?(d.active?"Systemweit aktiv":"Systemweit an · hier gesperrt"):
      d.diagnosticsReady===false?"Gedächtnis und Skills prüfen":
      d.master?.enabled===false?"Ganz B1 pausiert":!d.allowed?
        (d.master?.canManage?"Systemweit starten möglich · persönlicher Lauf gesperrt":"Persönlicher Lauf gesperrt"):
      !d.active?"Projekt aus":d.joined?"In diesem Browser aktiv":"Hier fehlt die persönliche Freigabe";
    context.system=s.stopped?"Notstopp aktiv":s.remote?"Externer Hub":"Lokal auf B1";
    context.web=s.webEnabled?(s.search?"Bereit":"Nicht bereit"):"Aus";
    render();
  }
  $("manageOpen").hidden=!active;
  function profile(project,id){
    if(!active||document.hidden||project!==settingsProject||!id||!$("voicePanel").open||
       $("desk").getAttribute("aria-busy")==="true")return;
    const mark=++ticket;
    $("voicePanel").close();
    window.goWorkspace("nodes",false,p=>{
      if(mark!==ticket||p!==project||p!==settingsProject)return;
      if($("deviceSetup").hidden)return withdrawal(mark);
      return accessPanel(mark,"manual",id);
    });
  }
  function media(project,id=""){
    if(!active||document.hidden||!context?.desk||context.privateMode||project!==settingsProject||
       project!==context.project||$("desk").getAttribute("aria-busy")==="true")return false;
    const mark=++ticket;
    // Invalidate the optional management return handler before closing either dialog.
    $("cinemaPanel").close();
    window.mediaSetup.close();
    window.goWorkspace("nodes",false,p=>{
      if(mark!==ticket||project!==p||p!==settingsProject)return;
      if($("deviceSetup").hidden)return withdrawal(mark);
      return accessPanel(mark,"manual",null,{id});
    });
    return true;
  }
  return {scope,update,profile,media,clearHint,session(ok){discard();$("manageOpen").hidden=!ok;}};
})();
