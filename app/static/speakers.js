"use strict";
window.voiceUI=(()=>{
  const panel=$("voicePanel");
  const levels=["Gesperrt","Gast","Eingeschränkter Benutzer","Berechtigter Benutzer","Administrator"];
  const limits={guest:2,family:3,admin:4}, modes={classic:"Klassischer Sprachchat",verified:"Stimmprüfung aktiv",locked:"Sprachzugriff gesperrt"};
  let scope="",mode="classic",remembered=false,revision=0,edit=null,challenge=null,capture=null,available={},terminalRevision="",busyUI=false;
  const inputsBySlot=new Map(), editor=$("voiceEdit");
  const permissions={location:"Standort und Sonnenzeiten · für externe Daten zusätzlich Websuche · Stufe 3",inventory:"Inventar und Lagerorte lesen · Stufe 3",booking:"Inventar nach erneuter Sprachbestätigung buchen · Stufe 4",research:"Websuche · Suchbegriff verlässt B1",context:"Gespräch und Rückfragen",calendar:"Kalender",tasks:"Aufgaben",files:"Projektwissen",
    scene:"Raumauskünfte",reports:"Auftragsergebnisse vorlesen",timer:"Timer",card:"Aufgaben entwerfen",
    tuya:"Tuya · Messwerte und Schaltvorschläge · Stufe 3",shelly:"Shelly · Messwerte und Schaltvorschläge · Stufe 3",cinema:"Mediathek und Wiedergabe · Stufe 3",adapterRead:"Aktive Sensorwerte vorlesen · Stufe 3",wled:"WLED-Licht direkt steuern · unkritisch · Stufe 2",light:"Lichtänderungen vorschlagen",ptz:"Kamera manuell bewegen",
    initiative:"Eigeninitiative und Erklärungen",delegation:"Projektaufträge und globaler Notstopp",partner:"Persönliche Werkstatt und Navigation",
    settings:"B1-Einstellungen per Sprache ändern · Stufe 4 · für ganz B1, mit Bestätigung",duplex:"Gegensprechen im Dialog",nodes:"Geräteverzeichnis, Raumstatus, Anwesenheit, Gerätestopp und einzeln freigegebene IR-Tasten",vacuum:"Saugerstatus, Stopp und Vorschläge",world:"Arbeitsplatz und bestätigte Ablageorte"};
  const advanced={semantic:"Lokale KI für Zielvorschläge, Medienbefehle und bestätigte persönliche Auskünfte",
    preferences:"Persönliche Antwortvorlieben speichern",
    expression:"Situativer Ausdruck · Stufe 2",extended:"Längerer Verlauf · 10 Minuten",
    handoff:"Gespräch in einen anderen Raum mitnehmen",deep:"Qwen4 für kurze und ausführliche lokale Antworten · ab Stufe 2",
    summary:"Quellen mit lokaler KI auswählen",autoWeb:"Automatische Websuche bei öffentlichen Fragen und Wissenslücken · Stufe 3",
  };
  Object.assign(permissions,advanced);
  let requiredLevel={},needs={};
  let listeningSlot="",terminal=null;
  function terminalRights(project,name,reason){
    if(!active||document.hidden||$("voiceOpen").hidden||busyUI||panel.open||scope!==project)return false;
    terminal={project,name};
    $("voiceTerminalName").textContent=[project,"Terminal "+name,reason].filter(Boolean).join(" · ");
    $("voiceTerminal").hidden=false;
    $("voiceClose").textContent="Zurück zum Terminal";
    panel.showModal();
    run(load);
    return true;
  }
  $("voiceTerminalBack").onclick=()=>panel.close();
  function listening(slot,data){
    if(data.listeningForReply||data.follow){
      if(listeningSlot!==slot){listeningSlot=slot;micState();}
    }else if(listeningSlot===slot){
      listeningSlot="";micState();
    }
  }
  const notice=(text,state="")=>viewState($("voiceNotice"),text,state);
  const valid=mark=>panel.open&&mark===revision&&active;
  async function confirmVoice(message){
    const mark=revision,project=scope;
    const ok=await window.askSetting(panel,"Stimmen und Rechte",message);
    if(!valid(mark)||project!==scope)return false;
    if(!ok)$("voiceCode").value="";
    return ok;
  }
  const call=async(action,options={})=>(await api("speakers",{action,project:scope,...options})).json();
  const authenticated=(action,options={})=>{
    const code=$("voiceCode").value.trim();
    $("voiceCode").value="";
    if(!code){$("voiceCode").focus();throw new Error(deviceAccess.credential()+" erforderlich.");}
    return call(action,{...options,code});
  };
  async function run(fn){
    if(busyUI)return;
    const mark=revision;
    busyUI=true;notice("");panel.setAttribute("aria-busy","true");
    try{await fn(mark);}catch(e){if(valid(mark))notice(e.message,"error");}
    finally{busyUI=false;panel.removeAttribute("aria-busy");}
  }
  const bind=(id,fn)=>{$(id).onclick=()=>run(fn);};
  function release(){
    const c=capture;capture=null;
    if(c){
      clearTimeout(c.timer);
      c.stream?.getTracks().forEach(t=>t.stop());
      c.ctx?.close().catch(()=>{});
      c.frames=[];
    }
    $("voiceRecord").setAttribute("aria-pressed","false");
    $("voiceRecord").textContent="Probe starten";
  }
  const stopInputs=()=>{$("wake").checked=false;closeMic();};
  function discard(){
    release();
    if(challenge)call("cancel").catch(()=>{});
    challenge=null;edit=null;
    $("voiceTraining").hidden=true;editor.hidden=false;editor.open=false;
    $("voicePhrase").textContent=$("voiceName").value="";
    $("voiceConsent").checked=false;
    $("voiceRole").value="guest";
    $("voiceConsentRow").hidden=$("voiceBegin").hidden=false;
    $("voiceUpdate").hidden=$("voiceUpdateWarning").hidden=true;
    $("voiceEditTitle").textContent="Stimme einrichten";
    fields();
  }
  function reset(keepInput=false){
    if(!active)resetPersonal();
    terminal=null;
    $("voiceTerminal").hidden=true;
    $("voiceTerminalName").textContent="";
    $("voiceTerminalPerson").replaceChildren();
    $("voiceTerminalPerson").onchange=null;
    $("voiceTerminalDirect").replaceChildren();
    $("voiceClose").textContent="Schließen";
    window.cancelSetting(panel);
    if(keepInput!==true){
      first.length=audible.length=finished.length=0;
      markers.clear();
    }
    clearTimeout(stationPoll);
    if(!$("speechStation").hidden)call("speechEnd").catch(()=>{});
    $("speechStation").hidden=true;$("speechStationPhrase").textContent=$("speechStationTitle").textContent="";
    revision++;
    discard();
    if(panel.open)panel.close();
    $("voiceCode").value="";
    $("voicePeople").replaceChildren();$("voiceRequests").replaceChildren();
    $("voiceInputs").replaceChildren();$("voiceFaces").replaceChildren();
    $("voiceTimings").replaceChildren();$("voiceTests").textContent="";
    $("voiceDiagnostics").open=false;$("voiceMetrics").replaceChildren();
    $("voiceHints").textContent=$("voiceBreakdown").textContent="";
    $("voiceRights").replaceChildren();available={};terminalRevision="";requiredLevel={};needs={};notice("");
    $("stationChannels").replaceChildren();$("voiceStations").open=false;
    $("stationGuideBack").hidden=true;$("stationGuideBack").onclick=null;
    $("stationConsent").checked=$("stationResume").checked=false;
    $("stationState").textContent="";
  }
  function choice(box,kind,key,title,checked){
    const label=element("label",undefined,"toggle"), input=element("input");
    input.type="checkbox";input.dataset[kind]=key;input.checked=checked;
    label.append(input,document.createTextNode(title));box.append(label);
    return input;
  }
  function selected(id,kind){
    return [...$(id).querySelectorAll("input:checked:not(:disabled)")].map(el=>el.dataset[kind]);
  }
  function fields(level=1,rights=[],faces=[],light=rights.includes("wled")||(!edit&&level<2)){
    const target=$("voiceRights"),select=$("voiceLevel");
    select.replaceChildren();
    for(let i=0;i<=limits[$("voiceRole").value];i++)
      select.add(new Option(i?"Stufe "+i+" · "+levels[i]:levels[0],i));
    select.value=String(Math.min(level,limits[$("voiceRole").value]));
    const reads=element("section"),actions=element("section"),options=element("details");
    reads.append(element("strong","Quellen und Dialog"));
    actions.append(element("strong","Werkzeuge und Aktionen"));
    options.append(element("summary","Erweiterter Dialog und Recherche"),
      element("small","Längerer Verlauf und Übergabe brauchen Gesprächsrechte. Werkzeugfreie Sprachantworten brauchen Planung und Sprache ab Stufe 2. Die KI darf ab Stufe 2 Ziele vorschlagen. Werkzeuge brauchen mindestens Stufe 3, kritische Ziele zusätzlich deine Bestätigung."));
    const checks={};
    for(const [name,title] of Object.entries(permissions)){
      const box=advanced[name]?options:["research","location","context","calendar","tasks","files","inventory","scene","reports"].includes(name)?reads:actions;
      checks[name]=choice(box,"permission",name,title,rights.includes(name));
    }
    reads.append(options);target.replaceChildren(reads,actions);
    let automatic=!rights.includes("manualWeb");
    // Preserve the choice across role changes even when a lower level hides it.
    $("voiceRole").onchange=()=>fields(Number(select.value),
      personalRights(),selected("voiceFaces","face"),light);
    const update=event=>{
      if(event?.target===checks.wled)light=checks.wled.checked;
      if(event?.target===checks.autoWeb)automatic=checks.autoWeb.checked;
      for(const [name,el] of Object.entries(checks)){
        el.disabled=!(Number(select.value)>=requiredLevel[name])||!!(needs[name]&&!checks[needs[name]]?.checked);
        if(el.disabled)el.checked=false;
        else if(name==="wled")el.checked=light;
        else if(name==="autoWeb")el.checked=automatic;
      }
    };
    select.onchange=update;
    for(const check of Object.values(checks))check.onchange=update;
    update();
    const pairs=$("voiceFaces");
    pairs.replaceChildren();
    for(const key of new Set([...Object.keys(available),...faces])){
      if(key.startsWith("cam/"))choice(pairs,"face",key,"Gesicht zusätzlich prüfen · "+(available[key]||key),faces.includes(key));
    }
  }
  function personalRights(){
    const rights=selected("voiceRights","permission");
    if(rights.includes("research")&&!rights.includes("autoWeb"))rights.push("manualWeb");
    return rights;
  }
  function details(){
    return {name:$("voiceName").value.trim(),role:$("voiceRole").value,level:Number($("voiceLevel").value),
      rights:personalRights(),faceDevices:selected("voiceFaces","face")};
  }
  function editing(row){
    edit=row.id;
    editor.open=true;
    $("voiceEditTitle").textContent="Freigaben ändern";
    $("voiceRole").value=row.role;$("voiceName").value=row.name;
    $("voiceConsentRow").hidden=$("voiceBegin").hidden=true;
    $("voiceUpdate").hidden=$("voiceUpdateWarning").hidden=false;
    fields(row.level,row.rights,row.faceDevices);
    editor.scrollIntoView({block:"nearest"});
  }
  function quality(q){
    const grid=$("voiceMetrics");grid.replaceChildren();
    if(!q)return;
    for(const [label,value] of [["Antworten",q.answered+" / "+q.total],
         ["Median",q.median===null?"–":q.median+" ms"],["95. Perzentil",q.p95===null?"–":q.p95+" ms"],
         ["Rückfragen ohne Antwort",q.lost+" / "+q.follow]]){
      const card=element("section");card.append(element("small",label),element("strong",value));grid.append(card);
    }
    const names={switch:"Sprecherwechsel",identity:"Stimme unklar",short:"Zu kurz",transcript:"Spracherkennung",replay:"Wiederholung",
      denied:"Nicht freigegeben",failed:"Dienstfehler",empty:"Keine finale Antwort",pause:"Pause",
      cancelled:"Abbruch",timeout:"Zeitüberschreitung",lost:"Rückfrage abgelaufen",
      fast:"Kurzchat",deep:"Lokale Analyse",fallback:"Ausweichmodell",web:"Websuche",
      follow:"Quellenrückfrage",auto:"Automatische Suche",blocked:"Quellenfreigabe",local:"Lokal",room:"Raumterminal"};
    $("voiceBreakdown").textContent=Object.entries({...q.counts,...q.routes}).filter(([k])=>names[k])
      .map(([k,v])=>names[k]+" "+v).join(" · ");
    $("voiceHints").textContent=q.hints.join(" ");
    const stages=$("voiceTimings");stages.replaceChildren();
    for(const [index,c] of (q.calibration||[]).entries()){
      stages.append(element("p",c.kind+" "+(index+1)+" · "+c.samples+" Messungen · geschätzter Signalabstand "+c.snr+" dB · "+c.advice+(c.onset?" · Aufnahme ab "+c.onset+" / Unterbrechung ab "+c.cut+" PCM":"")));
    }
    for(const c of q.personal||[])stages.append(element("p","Profilmessung · "+c.kind+" · "+c.samples+" · "+c.advice));
    for(const s of q.samples||[])stages.append(element("p",(s.short?"Kurzantworten":"Ganze Sätze")+" · Ziel ≥ "+s.target+" % · "+
      (s.total?s.passed+" von "+s.total+" erkannt ("+(100*s.passed/s.total).toFixed(1)+" %)":"noch keine Testproben")));
    if(first.length)stages.append(element("p","Erste Rückmeldung im Browser · Ziel < 2000 ms · P95 "+first.slice().sort((a,b)=>a-b)[Math.ceil(.95*first.length)-1]+" ms"));
    for(const [name,series] of [["Aufnahmeende bis Wiedergabestart",audible],["Aufnahmeende bis Wiedergabeende",finished]]){
      if(!series.length)continue;
      const sorted=series.slice().sort((a,b)=>a-b);
      const percentile=p=>sorted[Math.ceil(p*sorted.length)-1];
      stages.append(element("p",name+" · "+series.length+" Messungen · Median "+percentile(.5)+" ms · P95 "+percentile(.95)+" ms"));
    }
    const labels={cue:"Aktivierung bis Bestätigung · Ziel < 500 ms",status:"Status bis Text · Ziel < 1000 ms",identity:"Stimmprüfung",stt:"Texterkennung",search:"Recherche",speech:"Sprachsynthese",
      fast:"Kurzchat",deep:"Analyse",playback:"Browserstart"};
    for(const [k,v] of Object.entries(q.stages||{})){
      stages.append(element("p",labels[k]+" · "+v.count+" Messungen · Median "+v.median+" ms · P95 "+v.p95+" ms"+(v.slower?" · langsamer":"")));
    }
    const tools={calendar:"Kalender",tasks:"Aufgaben",files:"Projektwissen",web:"Websuche",
      location:"Standort",inventory:"Inventar",booking:"Buchungen",nodes:"Raumstatus",adapterRead:"Sensorwerte",world:"Arbeitsplatz",vacuum:"Sauger",cinema:"Mediathek",wled:"WLED-Licht",shelly:"Shelly",tuya:"Tuya",
      scene:"Kamera",nav:"Werkstatt",mission:"Aufträge",why:"Erklärungen",timer:"Timer",card:"Entwürfe",
      ptz:"Kamerasteuerung",light:"Licht"};
    for(const [k,v] of Object.entries(q.tools||{})){
      stages.append(element("p",tools[k]+" · "+(v.answered||0)+" beantwortet · "+(v.denied||0)+" abgelehnt · "+(v.other||0)+" sonstige"));
    }
    const pack=q.practice;
    const checks=pack?"JARVIS 9.5 · "+pack.passed+" von "+pack.total+" Systemprüfungen bestanden."+
      (pack.failed.length?" Bitte prüfen · "+pack.failed.join(", "):""):"";
    $("voiceTests").textContent=[q.web,q.selfTest,checks].filter(Boolean).join(" ");
  }
  bind("voiceMeasure",load);
  let stationPoll;
  function roomTrial(trial,mark){
    clearTimeout(stationPoll);
    $("speechStation").hidden=!trial?.source;
    if(!trial?.source)return;
    $("speechStationTitle").textContent=(available[trial.source]||trial.source)+" · "+trial.count+" von "+trial.total+" Proben";
    $("speechStationPhrase").textContent=trial.phrase||"Messung abgeschlossen. Testmodus beenden, um die Ergebnisse zu sehen.";
    stationPoll=setTimeout(async()=>{
      if(!valid(mark))return;
      try{
        const next=await call("speechProgress");
        if(valid(mark))roomTrial(next,mark);
      }catch(e){if(valid(mark))notice("Teststatus nicht verfügbar. Bitte aktualisieren.");}
    },2500);
  }
  bind("speechStationEnd",async mark=>{await call("speechEnd");await load(mark);});
  function codeFields(title){
    const box=element("div"),row=element("div",undefined,"row");
    box.setAttribute("role","group");
    box.setAttribute("aria-label",title);
    box.append(element("small",title),row);
    const inputs=[1,2].map(n=>{
      const label=element("label",n+". Gruppe"),input=element("input");
      Object.assign(input,{type:"password",inputMode:"numeric",pattern:"[0-9]{4}",size:4,maxLength:4,
        autocomplete:"off",spellcheck:false});
      input.setAttribute("aria-label",title+" · "+n+". Vierergruppe");
      label.append(input);row.append(label);
      return input;
    });
    const [first,second]=inputs;
    first.oninput=()=>{if(first.value.length===4&&first.validity.valid)second.focus();};
    second.onkeydown=e=>{if(e.key==="Backspace"&&!second.value)first.focus();};
    return {box,first,second,clear:()=>{first.value=second.value="";},
      read:()=>inputs.every(i=>/^[0-9]{4}$/.test(i.value))?first.value+second.value:""};
  }
  function personalCode(target,person){
    if(!person.pin||person.role!=="admin"||person.level!==4||person.review)return;
    const box=element("details",undefined,"voicePin"),actions=element("div",undefined,"row");
    const first=codeFields("Neuer persönlicher Code"),again=codeFields("Code wiederholen");
    const clear=()=>{first.clear();again.clear();};
    const change=remove=>run(async mark=>{
      if(!valid(mark)||!box.isConnected||!box.open)return;
      let pin=remove?"":first.read();
      const matches=remove||pin&&pin===again.read();
      clear();
      if(!matches){
        first.first.focus();
        throw new Error("Bitte zweimal dieselben zwei Gruppen mit je vier Ziffern eingeben.");
      }
      if(!$("voiceCode").value.trim()){
        $("voiceCode").focus();
        throw new Error(deviceAccess.credential()+" erforderlich.");
      }
      const action=remove?"widerrufen":person.pin.active?"ändern":"einrichten";
      const message="Persönlichen Code für „"+person.name+"“ im Projekt „"+scope+"“ "+action+"? "+
        (remove?"Bisherige Entsperrungen verfallen.":"Die PIN erlaubt Systemverwaltung, die Änderung von Nutzerrechten, die Bedienung aller Projektgeräte und die Dialogerfassung für ganz B1. Persönliche Textbefehle brauchen eigene Freigaben. Teile die PIN mit niemandem.");
      if(!await confirmVoice(message)||!box.isConnected)return;
      try{
        const pending=authenticated("personalCode",{id:person.id,revision:person.pin.revision,pin,confirm:true,devices:true});
        pin="";
        await pending;
        if(!valid(mark))return;
        const rows=await load(mark,person.id);
        if(!valid(mark))return;
        const current=rows.find(p=>p.id===person.id)?.pin;
        if(current?.active!==(!remove)||!current.revision||current.revision===person.pin.revision)throw new Error();
        notice(person.name+" · Persönlicher Code "+(remove?"widerrufen.":"gespeichert."));
      }catch{
        if(!valid(mark))return;
        notice("Änderung nicht bestätigt. Bitte „Aktualisieren“ wählen und den Stand prüfen. Verwende einen eigenen Code für jedes Profil.","error");
      }
      $("voiceNotice").scrollIntoView({block:"center"});
    });
    const save=actionButton(person.pin.active?"Code ändern":"Code einrichten",()=>change(false));
    save.className="primary";
    actions.append(save);
    if(person.pin.active)actions.append(actionButton("Code widerrufen",()=>change(true)));
    box.append(element("summary","Persönlicher Code · "+(person.pin.active?"eingerichtet":"nicht eingerichtet")),
      element("p","Mit dieser PIN kann das bestätigte Adminprofil der Stufe 4 unter „Adminzugang“ alle Bereiche des Projekts verwalten, Nutzerrechte ändern und die Dialogerfassung für ganz B1 steuern. Persönliche Textbefehle brauchen eigene Freigaben. Wähle acht Ziffern in zwei Vierergruppen. Verwende einen anderen Code als für die B1-Anmeldung."),
      element("small","Bestätige die Änderung mit dem Code oben. Ändern oder Widerrufen beendet die bisherigen Entsperrungen dieses Profils."),
      first.box,again.box,actions);
    box.ontoggle=()=>{if(!box.open)clear();};
    first.second.oninput=()=>{if(first.read())again.first.focus();};
    box.onkeydown=e=>{if(e.key==="Enter"&&e.target.matches("input")){e.preventDefault();save.click();}};
    target.append(box);
  }
  function directRights(target,person){
    const direct=person?.direct;
    if(!direct||!Object.keys(direct.choices).length)return;
    const keys=Object.keys(direct.choices),saved=new Set(direct.selected);
    const box=element("details",undefined,"voiceDirect"),grid=element("div",undefined,"capgrid");
    grid.setAttribute("role","group");
    grid.setAttribute("aria-label","Direkte Sprachfreigaben für "+person.name);
    const inputs=keys.map(key=>choice(grid,"direct",key,direct.choices[key],saved.has(key)));
    const chosen=()=>keys.filter((key,i)=>inputs[i].checked);
    const save=actionButton("Auswahl speichern",()=>run(async mark=>{
      if(!valid(mark)||!box.isConnected)return;
      if(!$("voiceCode").value.trim()){
        $("voiceCode").focus();
        throw new Error(deviceAccess.credential()+" erforderlich.");
      }
      const rights=chosen(),added=rights.filter(key=>!saved.has(key));
      const removed=keys.filter(key=>saved.has(key)&&!rights.includes(key));
      const names=list=>list.map(key=>direct.choices[key]).join(", ");
      const message=["Direkte Sprachfreigaben für „"+person.name+"“ im Projekt „"+scope+"“ ändern?",
        added.length?"Neu freigeben · "+names(added):"",removed.length?"Widerrufen · "+names(removed):"",
        "Die Freigabe gilt nach Stimmprüfung und für mit persönlichem Code entsperrte, selbst getippte Befehle. Offene Bestätigungen dieses Profils verfallen."];
      if(!await confirmVoice(message.filter(Boolean).join("\n"))||!box.isConnected)return;
      try{
        await authenticated("direct",{id:person.id,rights,revision:direct.revision,confirm:true});
        if(!valid(mark))return;
        const rows=await load(mark,person.id);
        if(!valid(mark))return;
        await refresh();
        if(!valid(mark))return;
        const current=rows.find(p=>p.id===person.id)?.direct?.selected;
        if(!current||current.length!==rights.length||rights.some(key=>!current.includes(key)))
          throw new Error("Die gespeicherten Freigaben weichen von deiner Auswahl ab.");
        notice(person.name+" · "+(rights.length?"Direkte Sprachfreigaben gespeichert.":"Direkte Sprachfreigaben widerrufen.")+
          " Die Projektgrenzen bleiben unverändert.");
      }catch(e){
        if(!valid(mark))return;
        notice(e.message+" Bitte mit „Aktualisieren“ den gespeicherten Stand prüfen.","error");
      }
      $("voiceNotice").scrollIntoView({block:"center"});
    }));
    save.className="primary";
    const update=()=>{
      const rights=chosen();
      save.disabled=rights.length===saved.size&&rights.every(key=>saved.has(key));
      save.textContent=rights.length||!saved.size?"Auswahl speichern":"Alle widerrufen";
    };
    const selectAll=value=>{for(const input of inputs)input.checked=value;update();};
    grid.onchange=update;
    update();
    const actions=element("div",undefined,"row");
    actions.append(actionButton("Alle auswählen",()=>selectAll(true)),actionButton("Auswahl leeren",()=>selectAll(false)),save);
    box.append(element("summary","Direkte Sprachfreigaben · "+saved.size+" von "+keys.length+" gespeichert"),
      element("p","Die Auswahl gilt für eindeutige Befehle von "+person.name+" nach Stimmprüfung im lokalen Browser, an zugelassenen B1-Mikrofonen und an privaten, für Sprache freigegebenen festen Raumterminals. Eine Arbeitsplatzübergabe ist dafür nicht nötig."),
      element("small","Im Browser und an diesen Terminals kannst du Befehle mit persönlichem Code auch selbst tippen. Geräte- und Quellfreigaben, Sicherheitsbestätigungen, KI- und Automatikgrenzen sowie der Notstopp bleiben wirksam."),
      element("small","Zum Widerruf Häkchen entfernen und erneut bestätigen. Die Auswahl übersteht Neustarts. Sie erlischt bei Änderungen an Projektgrenzen, Rolle, Stufe, Profilrechten oder Gesichtsvorgaben."),
      grid,actions);
    target.append(box);
  }
  function lab(person,state){
    const t=person.tuning,box=element("details",undefined,"speechLab");
    if(t.revision)box.dataset.adminEditor="true";
    const names={whisper:"Whisper",nano:"Cohere Nano","2b":"Cohere 2B",standard:"Basisbetrieb"};
    const style={shorter:"kurz antworten",example:"Beispiel geben",simpler:"einfach erklären"};
    box.append(element("summary","Sprachoptimierung · wirksam bis Stufe "+t.effective));
    box.append(element("p",t.collecting?
      "JARVIS vergleicht die Erkenner im Gespräch am selben Eingang. Ab Stufe 3 wählt JARVIS nach zwölf geeigneten Vergleichen automatisch. Die Gegenprüfung bleibt aktiv.":
      t.effective?"Der automatische Vergleich ist in den Systemeinstellungen deaktiviert.":
      "Die persönliche Optimierung ist aus. Prüfe bei Bedarf die Rechte für Gespräch, Sprache und Gedächtnis."));
    const level=element("select");
    level.setAttribute("aria-label","Sprachoptimierung für "+person.name);
    ["0 · Aus","1 · Nur messen","2 · Empfehlen","3 · Erkenner automatisch wählen","4 · Aus Korrekturen lernen"].forEach((label,i)=>{
      const option=new Option(label,String(i));option.disabled=i>(t.revision?person.level:Math.min(person.level,state.cap));
      level.add(option);
    });
    level.value=String(t.level);
    const label=element("label","Persönliche Obergrenze");label.append(level);box.append(label,
      element("small","Vergleichswerte bleiben bis zu 30 Tage seit der letzten Messung verschlüsselt auf B1. Keine Aufnahmen oder Gesprächsinhalte. Stufe 4 benötigt Antwortvorlieben und Gedächtnisstufe 4."));
    if(t.revision)box.append(element("small","Vorgabe Stufe "+t.level+" · wirksam bis Stufe "+t.effective+
      ". Die Obergrenze ändert keine Werkzeugrechte. Messungen benötigen Sprache und Gedächtnis ab Stufe 2."));
    const editRow=element("div",undefined,"row");
    editRow.append(actionButton("Stufe speichern",()=>run(async mark=>{
      const n=Number(level.value);
      if(!await confirmVoice(n?"Sprachoptimierung bis Stufe "+n+" für dieses Profil zulassen? Die bestehenden Rechte bleiben wirksam.":"Optimierung stoppen und die Messwerte dieses Profils löschen?"))return;
      await authenticated("speechLevel",{id:person.id,level:n,consent:true,...(n&&t.revision?{revision:t.revision}:{})});
      await load(mark);if(valid(mark))notice("Sprachoptimierung gespeichert.");
    })),actionButton("Messwerte löschen",()=>run(async mark=>{
      if(!await confirmVoice("Vergleiche und Lernwerte dieses Profils löschen? Aktive Erkennerwahl fällt auf den Basisbetrieb zurück."))return;
      await authenticated("speechReset",{id:person.id});await load(mark);
    })));
    box.append(editRow);
    if(t.effective){
      box.append(element("h4","Automatischer Vergleich"));
      if(t.collecting&&!t.automatic.length)box.append(element("p","Wartet auf eine vollständig geprüfte Äußerung. Du kannst ganz normal mit JARVIS sprechen."));
      for(const [i,r] of t.automatic.entries()){
        const peers=Object.entries(r.models);
        const decision=r.pause?"Basisbetrieb · "+r.pause:
          r.selected?"Automatische Wahl · "+names[r.selected]:
          r.recommended?"Empfehlung · "+names[r.recommended]:
          peers.length<2?"Warte auf zwei verfügbare Erkenner":
          t.effective===1?"Nur messen":"Noch keine geeignete Wahl";
        box.append(element("strong",r.input+" "+(i+1)+(r.persistent?"":" · nur diese Sitzung")),
          element("p",decision));
        const grid=element("div",undefined,"score");
        for(const [id,m] of peers){
          const card=element("section",undefined,m.ready?"pass":"");
          card.append(element("strong",names[id]+" · "+m.count+" / 12 Vergleiche"),
            element("span",m.legacy?"Frühere Whisper-Reihe · ohne Wertung":
              m.passed+" von "+m.count+" durch einen weiteren Erkenner bestätigt"),
            element("small","Median "+m.median+" ms"),
            element("small",m.missed+" kritische Konflikte"),
            element("small",m.legacy?"Neue Messreihe beim nächsten Vergleich":
              m.ready?"Vergleichsgrenzen erfüllt":m.count<12?"Weitere Vergleiche nötig":
              m.missed?"Widerspruch bei kritischer Aussage":m.passed<11?"Zu wenige Bestätigungen":"Über vier Sekunden"));
          grid.append(card);
        }
        box.append(grid);
      }
      box.append(element("small","Übereinstimmung allein beweist keine richtige Erkennung. Bei kritischen Widersprüchen bleibt die Ausführung gesperrt. Der freiwillige Test prüft alle Erkenner am vorgegebenen Wortlaut."),
        element("h4","Freiwilliger Sprachtest"),
        element("small","Zwölf vorgegebene Proben ohne Befehlsausführung. Diese Auswertung bleibt bis zu 24 Stunden im Arbeitsspeicher."));
      const input=element("select");
      input.setAttribute("aria-label","Testeingang für "+person.name);
      input.add(new Option("Browser · ausgewähltes Hauptmikrofon","browser"));
      if(state.cap>=3&&person.level>=3)for(const source of state.speechInputs||[])
        if(!person.faceDevices.includes(source))input.add(new Option(available[source]||source,source));
      box.append(input,actionButton("Erkenner vergleichen",()=>run(async mark=>{
        const source=input.value;
        if(source!=="browser"){
          if(!await confirmVoice("Am gewählten Eingang für bis zu zehn Minuten nur Testproben erfassen? Stelle sicher, dass alle Anwesenden einverstanden sind. Andere Eingänge bleiben aktiv."))return;
          const trial=await authenticated("speechRoom",{id:person.id,source,consent:true});
          if(!valid(mark)){call("speechEnd").catch(()=>{});return;}
          roomTrial(trial,mark);$("speechStation").scrollIntoView({block:"nearest"});return;
        }
        if(!await confirmVoice("Zwölf freiwillige Sprachproben lokal vergleichen? Stationen vorher beenden. Nach dem Test die Stimmprüfung wieder aktivieren."))return;
        stopInputs();
        const test=await authenticated("speechCompare",{id:person.id,consent:true});
        if(valid(mark)){show(test);await refresh();}else call("cancel").catch(()=>{});
      })));
      box.append(element("small","Stopp, Verneinung und Zahlen müssen stimmen. Für Nano und 2B sind die lokalen Modelle und der konfigurierte Sprachdienst erforderlich."));
    }
    if(t.series.length)box.append(element("h4","Sitzungsdiagnose und Sprachtests"));
    for(const [index,r] of t.series.entries()){
      box.append(element("strong",r.input+" "+(index+1)));
      const winner=r.pause?"Basisbetrieb · "+r.pause:
        r.selected?"Automatisch · "+names[r.selected]:r.recommended?"Empfehlung · "+names[r.recommended]:
        t.effective<2?"Nur Messung":"Keine automatische Auswahl verfügbar";
      box.append(element("p",winner));
      const grid=element("div",undefined,"score");
      for(const [id,m] of Object.entries(r.models)){
        const card=element("section",undefined,m.qualified?"pass":"");
        card.append(element("strong",names[id]),element("span",m.passed+" / 12 richtig"),
          element("small",m.count+" gemessen · "+m.missed+" kritische Fälle falsch oder offen"),
          element("small","Median "+m.median+" ms · p95 "+m.p95+" ms"));
        if(m.short!==null)card.append(element("small",m.short+" / 6 Kurzantworten"));
        grid.append(card);
      }
      box.append(grid,element("small",[
        r.total?r.total+" Anfragen · "+r.unclear+" unklar · Median "+r.ms+" ms":"",
        r.last?"Zuletzt "+names[r.last]:"",r.corrections?r.corrections+" Korrekturhinweise":"",
        r.style?"Anpassung · "+style[r.style]:"",r.faster?"Kurze Antwort bei hoher Wartezeit":""
      ].filter(Boolean).join(" · ")));
    }
    return box;
  }
  function adminEnded(){
    if(!panel.open)return;
    if(challenge&&!challenge.test){
      discard();
      $("voicePeople").hidden=false;
      notice("Adminzugang beendet. Die Vorbereitung der Stimme wurde abgebrochen.");
    }
    for(const box of panel.querySelectorAll("[data-admin-editor]")){
      box.replaceChildren(element("summary","Sprachoptimierung · erneut öffnen"),
        element("p","Adminzugang beendet. Öffne die Stimmprofile erneut, um die wirksamen Rechte zu sehen."));
    }
    $("voiceCode").value="";
    window.cancelSetting(panel);
  }
  async function load(mark,restorePerson){
    const proof=deviceAccess.forRequest("speakers",{action:"list"});
    if(valid(mark))viewState($("voiceState"),"Lade Stimmprofile …","loading");
    let state;
    try{state=await call("list");}
    finally{if(valid(mark))viewState($("voiceState"),"");}
    if(!valid(mark))return;
    if(proof!==deviceAccess.forRequest("speakers",{action:"list"}))return load(mark,restorePerson);
    $("voiceScope").textContent=scope+" · höchstens Stufe "+state.cap;
    $("voiceState").textContent=[modes[state.mode],state.remembered?"Browserwahl auf B1 gespeichert":"",state.reason].filter(Boolean).join(" · ");
    quality(state.quality);
    requiredLevel=state.permissions;needs=state.requires;
    $("voiceArm").disabled=!state.profiles.some(person=>person.level)||!state.cap;
    $("voiceRemember").disabled=$("voiceArm").disabled||state.background;
    $("voiceArm").dataset.background=state.background?"yes":"no";
    $("voiceLegacy").hidden=state.mode!=="locked"||state.profiles.length>0;
    available=state.sources;
    terminalRevision=state.terminalRevision||"";
    roomTrial(state.speechRoom,mark);
    $("voiceInputs").replaceChildren();
    for(const [key,title] of Object.entries(available)){
      const input=choice($("voiceInputs"),"input",key,title,state.channels.includes(key));
      if(terminal&&key==="term/"+terminal.name)input.parentElement.classList.add("setting-focus");
    }
    const activeStations=Object.entries(state.active||{});
    $("stationState").textContent=activeStations.length?
      activeStations.map(([k,v])=>(available[k]||k)+" · "+v).join("\n")+(state.resume?"\nWiederanlauf aktiv":""):
      (state.background?"Dauerbetrieb in anderem Projekt":"Dauerbetrieb aus");
    $("stationJoin").hidden=!activeStations.length||state.mode==="verified";
    $("voiceBegin").disabled=!!state.background;
    $("voiceEnrollmentHint").hidden=!state.background;
    $("stationChannels").replaceChildren();
    $("stationConsent").checked=$("stationResume").checked=false;
    $("observationConsent").checked=false;$("observationRow").hidden=true;
    if(state.observationSeconds)$("stationState").textContent+="\nBildauswertung · noch "+Math.ceil(state.observationSeconds/60)+" min · "+state.observing.join(", ");
    $("stationResume").disabled=state.cap<4;
    for(const key of state.stations||[]){
      const row=element("label",available[key]||key),select=element("select");
      select.dataset.source=key;
      select.add(new Option("Aus",0));
      for(let n=3;n<=state.cap;n++)select.add(new Option("Stufe "+n,n));
      select.value=String(state.stationCaps?.[key]||0);
      const card=element("div");
      row.append(select);card.append(row);$("stationChannels").append(card);
      const allow=state.stationAllowed?.[key]||[];
      if(state.cap<4||!allow.includes("detect"))continue;
      const menu=element("details");menu.hidden=true;
      menu.append(element("summary","Bildauswertung · 60 Minuten"),element("small","Ruhezeit 22–7 Uhr · mehr als zwei Personen · ab zehn Minuten Aufenthalt."));
      const choices={presence:"Anwesenheit",locate:"Gegenstände merken",link:"Raumwechsel",events:"Hinweise auf B1",chime:"Raumhinweis ansagen",face:"Gesicht abgleichen"};
      for(const [name,title] of Object.entries(choices)){
        if(!allow.includes(name))continue;
        const label=element("label",undefined,"toggle"),input=element("input");
        input.type="checkbox";input.dataset.observe=key;input.dataset.feature=name;
        label.append(input,document.createTextNode(title));menu.append(label);
      }
      card.append(menu);
      function update(){
        menu.hidden=select.value!=="4";
        const checked=name=>menu.querySelector('[data-feature="'+name+'"]')?.checked;
        for(const box of menu.querySelectorAll("input")){
          const item=box.dataset.feature;
          box.disabled=menu.hidden||(["link","face","events"].includes(item)&&!checked("presence"))||
            (item==="chime"&&!checked("events"));
          if(box.disabled)box.checked=false;
        }
        $("observationRow").hidden=!$("stationChannels").querySelector("input:checked");
        $("observationConsent").checked=false;
      }
      select.onchange=menu.onchange=update;update();
    }
    $("stationStart").disabled=state.cap<3||!state.profiles.length||!state.stations?.length;
    if(!editor.open)fields();
    $("voicePeople").replaceChildren();$("voiceRequests").replaceChildren();
    if(terminal){
      if(terminal.project!==scope){panel.close();return;}
      const person=$("voiceTerminalPerson"),direct=$("voiceTerminalDirect");
      person.replaceChildren(new Option(state.profiles.length?"Stimmprofil auswählen":"Noch kein Stimmprofil vorhanden",""),
        ...state.profiles.map(p=>new Option(p.name,p.id)));
      direct.replaceChildren();
      if(restorePerson&&edit===restorePerson){
        person.value=restorePerson;
        directRights(direct,state.profiles.find(p=>p.id===restorePerson));
      }
      person.onchange=()=>{
        if(!valid(mark)||!terminal||terminal.project!==scope)return;
        discard();
        const row=state.profiles.find(p=>p.id===person.value);
        direct.replaceChildren();
        if(row){
          editing(row);
          directRights(direct,row);
          (direct.firstElementChild||$("voiceRights")).scrollIntoView({block:"center"});
        }
      };
      $("voicePeople").hidden=true;
      person.focus();
      return state.profiles;
    }
    for(const item of state.pending){
      const box=element("section",undefined,"card");
      box.append(element("strong","Sprachvorschlag · "+(available[item.source]||item.source)),element("p",item.text));
      const row=element("div",undefined,"row");
      row.append(actionButton("Mit B1-Anmeldecode bestätigen",()=>run(async id=>{
        await authenticated("approve",{token:item.token});await load(id);notice("Am B1 bestätigt.");
      })),actionButton("Verwerfen",()=>run(async id=>{await call("deny",{token:item.token});await load(id);})));
      box.append(row);$("voiceRequests").append(box);
    }
    for(const person of state.profiles){
      const box=element("section",undefined,"card"), row=element("div",undefined,"row");
      box.append(element("strong",person.name+" · "+levels[person.level]+" · Stufe "+person.level));
      directRights(box,person);
      personalCode(box,person);
      if(!terminal&&!$("work").disabled)row.append(actionButton("Geräterechte prüfen",()=>{
        if(!busyUI&&scope===settingsProject)window.management.profile(scope,person.id);
      }));
      box.append(element("small",person.rights.filter(k=>k!=="refine").map(k=>k==="manualWeb"?"Web nur auf ausdrückliche Anfrage":permissions[k]).join(" · ")||"Keine zusätzlichen Freigaben"));
      if(person.review)box.append(element("p","Bitte Profil und Eingänge prüfen. Aus den bisherigen Einstellungen wurden nur gemeinsame Rechte übernommen. Mikrofonbezogene Websperren entfallen."));
      for(const k of person.faceDevices)box.append(element("small","Gesicht zusätzlich prüfen · "+(available[k]||k)));
      for(const line of person.access||[])box.append(element("small",line));
      if(person.rights.includes("handoff")&&person.rights.includes("context")){
        row.append(actionButton("Privat empfangen",()=>run(async id=>{
          const r=await authenticated("inbox",{id:person.id});if(valid(id))notice(r.text);
        })),actionButton("Privat abrufen",()=>run(async id=>{
          const r=await authenticated("collect",{id:person.id});
          if(!valid(id))return;
          notice(r.text);
          setTimeout(()=>{if(valid(id)&&$("voiceNotice").textContent===r.text)notice("");},30000);
        })));
      }
      if(person.tuning&&person.level>=2&&person.rights.includes("context"))box.append(lab(person,state));
      if(person.level>=2&&person.rights.includes("context"))row.append(actionButton("Sprachtest",()=>run(async id=>{
        if(!await confirmVoice("Acht Proben lokal prüfen? Das pausiert die aktive Stimmprüfung. Keine Befehle, keine Änderung des Profils. Zum Fortsetzen danach neu aktivieren."))return;
        stopInputs();
        const test=await authenticated("benchmark",{id:person.id,consent:true});
        if(valid(id)){show(test);await refresh();}else call("cancel").catch(()=>{});
      })));
      row.append(actionButton("Bearbeiten",()=>editing(person)),actionButton("Profil löschen",()=>run(async id=>{
        if(!await confirmVoice("Stimmprofil von "+person.name+" dauerhaft löschen?"))return;
        await authenticated("remove",{id:person.id});discard();await load(id);await refresh();
      })));box.append(row);$("voicePeople").append(box);
    }
    $("voicePeople").hidden=!!challenge;
    return state.profiles;
  }
  function showSetting(target,focus){
    if($("voiceOpen").hidden||busyUI||panel.open)return;
    panel.showModal();
    run(async mark=>{
      const people=await load(mark);
      if(!people||!valid(mark)||challenge||target.project!==scope)return;
      if(target.topic==="stations"){
        $("stationGuideBack").hidden=false;
        $("stationGuideBack").onclick=()=>{
          if(busyUI||target.project!==scope||!panel.open)return;
          panel.close();
          window.goWorkspace("nodes",false,p=>{
            if(p===target.project){window.setupGuide.choose();$("guideTitle").focus();}
          });
        };
        $("voiceStations").open=true;
        focus($("voiceStations").querySelector("summary"));return;
      }
      if(target.topic==="deviceCode"){
        const codes=$("voicePeople").querySelectorAll(".voicePin");
        if(!codes.length){
          notice("Ein geprüftes Adminprofil auf persönlicher Stufe 4 ist erforderlich. Die KI-Stufe bleibt unverändert.");
          focus($("voicePeople").firstElementChild||$("voiceEditTitle"));
        }else if(codes.length===1){
          codes[0].open=true;
          notice("Gib oben deinen Bestätigungscode ein. Wähle im geöffneten Abschnitt deinen persönlichen Code.");
          focus(codes[0].querySelector("summary"));
        }else{
          notice("Wähle bei deinem Adminprofil den Abschnitt „Persönlicher Code“.");
          focus(codes[0].querySelector("summary"));
        }
        return;
      }
      if(target.topic==="diagnostics"){
        $("voiceDiagnostics").open=true;
        focus($("voiceDiagnostics").querySelector("summary"));return;
      }
      const i=target.profile?people.findIndex(row=>row.id===target.profile):people.length===1?0:-1;
      if(i<0){
        notice(people.length?"Bitte das passende Stimmprofil auswählen.":"Zuerst ein Stimmprofil einrichten.");
        focus(people.length?$("voicePeople").firstElementChild:$("voiceEditTitle"));return;
      }
      const card=$("voicePeople").children[i];
      if(target.topic==="rights"){
        editing(people[i]);focus($("voiceRights"));return;
      }
      if(target.topic==="speech"){
        const lab=card.querySelector(".speechLab");
        if(!lab){notice("Für Sprachoptimierung ist das Gesprächsrecht ab Stufe 2 nötig.");focus(card);return;}
        lab.open=true;
        const level=lab.querySelector("select");
        if(target.proposal!==undefined){
          const option=[...level.options].find(o=>o.value===target.proposal&&!o.disabled);
          if(option){level.value=option.value;notice("Vorschlag. Bitte mit Code prüfen und speichern.");}
          else notice("Diese Stufe ist nicht verfügbar.");
        }
        focus(level);return;
      }
      focus(card);
    });
  }
  const open=()=>{panel.showModal();run(load);};
  $("voiceOpen").onclick=$("roomProfiles").onclick=open;
  $("voiceClose").onclick=()=>panel.close();panel.onclose=()=>reset(true);
  $("voiceStop").onclick=async()=>{
    window.cancelSetting(panel);revision++;stopInputs();stop();discard();$("voiceCode").value="";
    try{await call("stop");await load(revision);await refresh();notice("Sprachfreigaben entzogen und Kameras beendet.");}
    catch(e){notice(e.message);}
  };
  bind("voiceReload",load);
  bind("stationStart",async mark=>{
    const sources=Object.fromEntries([...$("stationChannels").querySelectorAll("select")].map(
      el=>[el.dataset.source,Number(el.value)]).filter(([,n])=>n));
    if(!Object.keys(sources).length||!$("stationConsent").checked)
      throw new Error("Eingänge und Freigabe für den Dauerbetrieb prüfen.");
    const resume=$("stationResume").checked;
    const observe={};
    for(const box of $("stationChannels").querySelectorAll("input:checked:not(:disabled)")){
      const opts=observe[box.dataset.observe]??={features:[]};
      opts.features.push(box.dataset.feature);
    }
    const observationConsent=$("observationConsent").checked;
    if(Object.keys(observe).length&&!observationConsent)throw new Error("Für die Bildauswertung ist eine eigene Zustimmung nötig.");
    const summary=Object.entries(sources).map(([k,n])=>available[k]+" · "+n+
      (observe[k]?" · 60 Minuten Bildauswertung · "+observe[k].features.join(", "):" · nur Ton")).join("\n");
    if(!await confirmVoice("Sprachstationen ohne offenen Browser starten?\n"+summary+"\n"+
      (resume?"Auch nach einem Neustart.":"Bis zum nächsten Neustart.")+" Bisherige Sprach- und Kamerafreigaben enden."))return;
    stopInputs();await authenticated("stations",{sources,resume,consent:true,observe,observationConsent});await load(mark);await refresh();
    notice("Dauerbetrieb eingerichtet. Mit „Aktualisieren“ die Verbindungen prüfen.");
  });
  bind("stationJoin",async mark=>{
    await authenticated("join");await load(mark);await refresh();
  });
  bind("voiceArm",async mark=>{
    if($("voiceArm").dataset.background==="yes"&&!await confirmVoice("Dauerbetrieb einschließlich Wiederanlauf beenden und nur diese Sitzung aktivieren?"))return;
    if(remembered&&!await confirmVoice("Die gespeicherte Browserwahl löschen und nur diese Anmeldung aktivieren?"))return;
    const channels=selected("voiceInputs","input");
    if(!channels.length)throw new Error("Mindestens einen Spracheingang auswählen.");
    const selection={channels};
    if(channels.some(key=>key.startsWith("term/"))){
      if(!terminalRevision)throw new Error("Terminalauswahl aktualisieren und erneut prüfen.");
      selection.terminalRevision=terminalRevision;
    }
    stopInputs();audioReady=false;await authenticated("arm",selection);await load(mark);await refresh();
    notice("Im Browser starten Aktivierungswort und Vorlesen nach dem Schließen gemäß deinen Audioeinstellungen.");
  });
  bind("voiceRemember",async mark=>{
    const channels=selected("voiceInputs","input");
    if(channels.length!==1||channels[0]!=="browser")throw new Error("Bitte ausschließlich „Browser und USB“ auswählen.");
    if(!await confirmVoice("Stimmprüfung im Projekt „"+scope+"“ für alle gültigen lokalen Browseranmeldungen auf B1 speichern? Das ersetzt die bisherige Sprachfreigabe. Mikrofone bleiben aus."))return;
    stopInputs();audioReady=false;
    await authenticated("remember",{channels,consent:true});await load(mark);await refresh();
    notice("Gespeichert. Mit „Sprechen“ oder dem Aktivierungswort-Schalter startest du das Mikrofon selbst.");
  });
  bind("voiceLegacy",async mark=>{
    if(!await confirmVoice("Ohne Stimmprüfung zum klassischen Sprachchat zurückkehren?"))return;
    await authenticated("legacy");await load(mark);await refresh();
  });
  bind("voiceUpdate",async mark=>{
    await authenticated("update",{id:edit,...details()});discard();await load(mark);await refresh();
  });
  $("voiceCancel").onclick=$("voiceDiscard").onclick=()=>{discard();$("voicePeople").hidden=false;notice("");};
  function show(e){
    challenge=e;editor.hidden=true;$("voiceTraining").hidden=false;$("voicePeople").hidden=true;
    if(e.test){
      $("voiceSave").hidden=true;$("voiceRecord").hidden=!e.phrase;
      $("voiceStep").textContent=e.phrase?(e.compare?"Erkennervergleich · ":"Sprachtest · ")+(e.count+1)+" von "+e.total:"Sprachtest abgeschlossen";
      if(e.compare)$("voiceTraining").scrollIntoView({block:"nearest"});
      $("voicePhrase").textContent=e.phrase||(e.compare?"Auswertung unter Sprachoptimierung. Stimmprüfung wieder aktivieren.":e.passed+" von "+e.total+" erkannt. Zum Fortsetzen Stimmprüfung aktivieren.");
      return;
    }
    $("voiceSave").hidden=e.count!==3;$("voiceRecord").hidden=e.count===3;
    $("voiceStep").textContent=e.count<3?"Probe "+(e.count+1)+" von 3 · Bitte vorlesen":"Drei Proben geprüft";
    $("voicePhrase").textContent=e.phrase||"Bestätigungscode eingeben und speichern";
  }
  bind("voiceBegin",async mark=>{
    if(!$("voiceConsent").checked)throw new Error("Eine Einwilligung ist erforderlich.");
    stopInputs();
    const proof=deviceAccess.forRequest("speakers",{action:"begin"});
    const response=await authenticated("begin",{...details(),consent:true});
    if(valid(mark)&&proof===deviceAccess.forRequest("speakers",{action:"begin"})){
      show(response);await refresh();
    }
    else call("cancel").catch(()=>{});
  });
  bind("voiceSave",async mark=>{
    await authenticated("save",{token:challenge.token});challenge=null;discard();await load(mark);await refresh();
    notice("Verschlüsselt gespeichert. Mit Code aktivieren.");
  });
  async function finish(mark){
    const sample=combine(capture.frames),previous=challenge,stamp=capture.stamp;
    release();notice("Prüfe Sprachprobe lokal …");
    const result=await binary("speaker-sample",sample,{"X-B1-Challenge":previous.token,
      ...(previous.compare?{"X-B1-Input":stamp}:{})});
    if(valid(mark)&&challenge===previous){
      show(result);notice(result.reason||"");
      if(result.test&&!result.phrase){
        if(result.compare){
          challenge=null;discard();await load(mark);
          if(valid(mark))notice("Vergleich abgeschlossen. Ergebnisse im Stimmprofil unter Sprachoptimierung. Stimmprüfung erneut aktivieren.");
        }else{const state=await call("list");if(valid(mark))quality(state.quality);}
      }
    }
  }
  bind("voiceRecord",async mark=>{
    if(capture){await finish(mark);return;}
    if(!challenge)return;
    const source=$("input").value,c={frames:[],ctx:new AudioContext()};
    capture=c;
    try{
      await c.ctx.resume();await c.ctx.audioWorklet.addModule("/mic.js");
      if(capture!==c||!valid(mark))return;
      c.stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,channelCount:1,
        ...(source?{deviceId:{exact:source}}:{})}});
      if(capture!==c||!valid(mark)){c.stream.getTracks().forEach(t=>t.stop());return;}
      if(challenge?.compare)c.stamp=identify("0",c.stream);
      const node=new AudioWorkletNode(c.ctx,"b1-pcm");
      node.port.onmessage=e=>{if(capture===c&&c.frames.length<150)c.frames.push(e.data);};
      c.ctx.createMediaStreamSource(c.stream).connect(node).connect(c.ctx.destination);
      $("voiceRecord").textContent="Probe beenden";$("voiceRecord").setAttribute("aria-pressed","true");
      c.timer=setTimeout(()=>{if(capture===c)run(finish);},12000);
    }catch(e){release();throw e;}
  });
  const microphones=new Map(),markers=new Map(),pending=new Map();
  async function acousticKey(project,id,label){
    // Separate from the ephemeral lease. Never transmit a browser device ID or label.
    if(!project||!id||id==="default"||id==="communications"||!crypto.subtle)return "";
    try{
      const storage="b1.voice.localSalt";
      let salt=localStorage.getItem(storage);
      if(!salt){
        salt=Array.from(crypto.getRandomValues(new Uint8Array(32)),n=>n.toString(16).padStart(2,"0")).join("");
        localStorage.setItem(storage,salt);
      }
      if(!/^[a-f0-9]{64}$/.test(salt))return "";
      const enc=new TextEncoder();
      const key=await crypto.subtle.importKey("raw",enc.encode(salt),{name:"HMAC",hash:"SHA-256"},false,["sign"]);
      const bytes=await crypto.subtle.sign("HMAC",key,enc.encode(JSON.stringify([project,id,label])));
      return Array.from(new Uint8Array(bytes),n=>n.toString(16).padStart(2,"0")).join("");
    }catch{return "";}
  }
  function identify(slot,source,interruptible=false){
    const track=source.getAudioTracks()[0],id=track?.getSettings?.().deviceId;
    if(!track||track.readyState==="ended")return "";
    // A rotating tab-local marker keeps follow-up and playback permissions separate from statistics.
    const key=JSON.stringify([id,track.label]),last=markers.get(slot);
    const stamp=last?.key===key?last.stamp:
      Array.from(crypto.getRandomValues(new Uint8Array(32)),n=>n.toString(16).padStart(2,"0")).join("");
    // Push-to-talk releases the track before sending the completed clip.
    markers.set(slot,{key,stamp,acoustic:acousticKey(scope,id,track.label)});
    microphones.set(slot,{track,stamp,id,interruptible});
    return stamp;
  }
  function inputReady(slot,interruptible){
    const input=microphones.get(slot);
    if(input)input.interruptible=interruptible;
  }
  function stampFor(slot){
    const row=microphones.get(slot);
    return row?.track.readyState==="live"&&row.id===row.track.getSettings?.().deviceId?row.stamp:"";
  }
  function cancelPending(){
    for(const {turn} of pending.values())call("cancelTurn",{turn}).catch(()=>{});
    pending.clear();
  }
  function interrupt(slot,frame){
    const item=pending.get(slot);
    if(!item||item.checking||!microphones.get(slot)?.interruptible||document.hidden||item.mark!==generation)return;
    const loud=micLevel(frame)>600;
    if(!item.clip.length&&!loud)return;
    item.clip.push(frame);item.quiet=loud?0:item.quiet+1;
    if(item.clip.length<48&&item.quiet<10)return;
    const clip=combine(item.clip);item.clip=[];
    if(clip.length<16000)return;
    item.checking=true;
    binary("voice-command",clip,{...item.headers,"X-B1-Interrupt":"1"}).then(data=>{
      if(data.cancelled&&item.mark===generation)$("alerts").textContent="Anfrage abgebrochen.";
    }).catch(()=>{}).finally(()=>{item.checking=false;});
  }
  function playing(ticket){call("playing",{ticket}).catch(()=>{});}
  async function binary(path,body,headers){
    const r=await fetch("/api/"+path,{method:"POST",body,headers,cache:"no-store"});
    const result=await r.json().catch(()=>({}));
    if(!r.ok)throw new Error(result.error?.message||"Sprachkanal nicht verfügbar.");
    return result;
  }
  const first=[],audible=[],finished=[];
  const cueStarted=ticket=>call("cueStarted",{ticket}).catch(()=>{});
  async function command(raw,serial,slot="0",follow="",stamp=stampFor(slot)){
    const mark=generation;
    const channel=inputsBySlot.get(slot);
    const sink=channel?.sink||$("output").value;
    if(pending.has(slot))return;
    const turn=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    const headers={"X-B1-Voice":serial,"X-B1-Slot":slot,"X-B1-Follow":follow,"X-B1-Input":stamp,"X-B1-Turn":turn};
    if($("voiceBrief").checked)headers["X-B1-Brief"]="1";
    const item={turn,mark,headers,clip:[],checking:false,quiet:0};
    pending.set(slot,item);$("cancel").hidden=false;
    window.consoleUI.phase();
    const start=performance.now(),message="Ich prüfe das noch …";
    let reported=false;
    const measure=()=>{first.push(Math.round(performance.now()-start));if(first.length>32)first.shift();reported=true;};
    const progress=setTimeout(()=>{
      if(mark===generation&&active&&pending.get(slot)===item&&!outputId&&!document.hidden){
        $("alerts").textContent=message;measure();
      }
    },1200);
    let result;
    try{
      const input=markers.get(slot);
      if(stamp&&input?.stamp===stamp){
        const key=await input.acoustic;
        if(!active||mark!==generation||pending.get(slot)!==item||markers.get(slot)!==input)return;
        if(key)headers["X-B1-Acoustic"]=key;
      }
      result=await binary("voice-command",raw,headers);
    }
    catch(e){if(mark===generation)throw e;return;}
    finally{
      clearTimeout(progress);
      if(mark===generation){
        if(!reported&&result?.answer)measure();
        if($("alerts").textContent===message)$("alerts").textContent="";
      }
      if(pending.get(slot)===item)pending.delete(slot);
      if(!pending.size&&!busy&&!outputId)$("cancel").hidden=true;
      window.consoleUI.phase();
    }
    if(!active||mark!==generation||mode!=="verified")return;
    if(slot!=="0"&&(!channel||inputsBySlot.get(slot)!==channel))return;
    if(result.retry){$("alerts").textContent=result.retry;return;}
    if(result.paused){$("alerts").textContent="Gespräch pausiert.";listening(slot,{});return;}
    if(result.answer){
      $("alerts").textContent="";
      if(result.stockChanged)window.onInventoryChange?.();
      if(result.view)window.goWorkspace?.(result.view);
      if(result.setting)openSetting(result.setting);
      if(result.characterChanged)window.characterUI.changed(result.characterChanged);
      const title=({fast:result.analysisIdle?"Kurzchat · Analyse ruht":"Kurzchat",deep:"Lokale Analyse",fallback:"Kurzchat · Analyse nicht verfügbar",auto:"Automatische Suche",web:"Web",follow:"Quellenrückfrage",blocked:"Quellenfreigabe"})[result.voiceRoute];
      const [,p]=bubble(false,"JARVIS · "+(title||(result.sources?"Web":"lokal")),result.fullAnswer||result.answer);
      if(result.shortcut)settingLink(p.parentNode,result.shortcut);
      if(result.sources)renderSources(p.parentNode,result.sources);
      const currentScope=scope,epoch=revision;
      let started=false;
      say(result.answer,serial,slot,sink,result.playTicket,0,event=>{
        if(scope!==currentScope||epoch!==revision||mode!=="verified"||!active)return;
        if(event==="end"&&!started)return;
        const series=event==="start"?audible:finished;
        started=event==="start";
        series.push(Math.round(performance.now()-start));
        if(series.length>32)series.shift();
      },result.diagnosticTurn);
      refresh();
    }else if(!pending.size&&!outputId)$("alerts").textContent="Keine bestätigte Sprachanfrage. Bitte erneut fragen.";
  }
  function saveExtras(){
    const selected=[...$("additionalMics").querySelectorAll("input:checked:not(:disabled)")];
    saveAudioDevice("additional",JSON.stringify(selected.map(input=>[
      input.value,input.closest("div").querySelector("select")?.value||""
    ])));
  }
  function markPrimary(){
    const primary=$("input").value||stream?.getAudioTracks()[0]?.getSettings?.().deviceId;
    let changed=false;
    for(const input of $("additionalMics").querySelectorAll("input")){
      const row=input.closest("div"),select=row.querySelector("select");
      input.disabled=input.value===primary;
      row.querySelector("small").textContent=input.disabled?" · Haupteingang":"";
      if(input.disabled&&input.checked){input.checked=false;changed=true;}
      if(select)select.hidden=!input.checked;
    }
    if(changed)saveExtras();
    $("micLimit").textContent=changed?"Der Haupteingang wurde aus der Zusatzauswahl entfernt.":"";
  }
  $("input").addEventListener("change",markPrimary);
  function inputs(list){
    const box=$("additionalMics");
    const enabled=new Set([...box.querySelectorAll("input:checked")].map(x=>x.value));
    const sinks=new Map([...box.querySelectorAll("select")].map(s=>[s.dataset.mic,s.value]));
    if(!box.childElementCount){
      try{
        const saved=JSON.parse(savedAudioDevice("additional")||"[]");
        if(Array.isArray(saved)&&saved.length<=3){
          for(const row of saved){
            if(!Array.isArray(row)||row.length!==2||row.some(v=>typeof v!=="string"||v.length>512)||!row[0])continue;
            enabled.add(row[0]);sinks.set(row[0],row[1]);
          }
        }
      }catch{}
    }
    box.onchange=({target})=>{
      if(target.matches("input:checked")&&box.querySelectorAll("input:checked").length>3){
        target.checked=false;
        const select=target.closest("div").querySelector("select");
        if(select)select.hidden=true;
        $("micLimit").textContent="Bis zu drei zusätzliche Mikrofone. Bitte zuerst einen Eingang abwählen.";
        return;
      }
      $("micLimit").textContent="";
      saveExtras();
    };
    const outputs=list.filter(d=>d.kind==="audiooutput"&&d.deviceId&&d.deviceId!=="default");
    const sources=list.filter(d=>d.kind==="audioinput"&&d.deviceId&&d.deviceId!=="default");
    for(const deviceId of enabled){
      if(!sources.some(d=>d.deviceId===deviceId))sources.push({deviceId,label:"Eingang fehlt",missing:true});
    }
    box.replaceChildren();
    for(const d of sources){
      const label=element("label",undefined,"toggle"), input=element("input");
      input.type="checkbox";input.value=d.deviceId;input.checked=enabled.has(d.deviceId);
      if(d.missing)input.dataset.missing="yes";
      const row=element("div"),name=d.label||"Eingang "+(box.children.length+1);
      label.append(input,document.createTextNode(name),element("small"));row.append(label);
      const old=sinks.get(d.deviceId);
      if(output.setSinkId||old){
        const select=element("select");
        select.dataset.mic=d.deviceId;
        select.setAttribute("aria-label","Antwort für "+name);
        select.add(new Option("Hauptausgabe",""));
        deviceOptions(select,output.setSinkId?outputs:[],old||"","Ausgabe");
        input.onchange=()=>{select.hidden=!input.checked;};
        input.onchange();row.append(select);
      }
      box.append(row);
    }
    markPrimary();
  }
  function closeInputs(){
    listeningSlot="";
    for(const [slot,c] of inputsBySlot){
      const stamp=stampFor(slot);
      c.stream.getTracks().forEach(t=>t.stop());c.node.port.onmessage=null;
      binary("audio/release",new Uint8Array(),{"X-B1-Slot":slot,"X-B1-Input":stamp}).catch(()=>{});
    }
    microphones.clear();inputsBySlot.clear();window.consoleUI.extra(false);
  }
  async function extra(context,primary){
    const first=primary.getAudioTracks()[0]?.getSettings?.().deviceId;
    const selected=[...$("additionalMics").querySelectorAll("input:checked")].filter(x=>x.value!==first);
    if(selected.length>3)throw new Error("Maximal drei zusätzliche Mikrofone auswählen.");
    if(selected.some(input=>input.dataset.missing||input.closest("div").querySelector("option:checked[data-missing]")))
      throw new Error("Eingang oder Ausgabe fehlt. Bitte weitere Mikrofone prüfen.");
    for(const [i,input] of selected.entries()){
      const id=input.value,sink=input.closest("div").querySelector("select")?.value||"";
      const slot=String(i+1),headers={"X-B1-Slot":slot};
      const source=await navigator.mediaDevices.getUserMedia({audio:{deviceId:{exact:id},echoCancellation:true,noiseSuppression:true,channelCount:1}});
      if(stream!==primary){source.getTracks().forEach(t=>t.stop());return;}
      const node=new AudioWorkletNode(context,"b1-pcm");
      const channel={stream:source,node,sink,capturing:false};
      inputsBySlot.set(slot,channel);
      function captureState(on){
        channel.capturing=on;
        window.consoleUI.extra([...inputsBySlot.values()].some(c=>c.capturing));
      }
      const stamp=identify(slot,source);
      const {serial,interruptible}=await binary("audio/acquire",new Uint8Array(),{...headers,"X-B1-Input":stamp});
      if(!serial||primary!==stream)throw new Error("Freigabe erneuern.");
      inputReady(slot,interruptible);
      let waiting=false,checkingWake=false,clip=null,quiet=0,pause=0,heard=false,chunks=[],follow="";
      headers["X-B1-Voice"]=serial;
      node.port.onmessage=async e=>{
        if(stream!==primary)return;
        if(waiting&&!busy&&!activeCue)interrupt(slot,e.data);
        if(busy||activeCue){clearEdge(slot);if(clip)captureState(false);clip=null;chunks=[];return;}
        try{
          if(clip){
            clip.push(e.data);
            const level=micLevel(e.data);
            window.lightRing.input(Math.min(1,level/2600));
            if(micActive(e.data)){if(heard&&quiet>=6)pause=5;heard=true;quiet=0;}else quiet++;
            if(clip.length>=150||quiet>=(heard?12+pause:45)){
              const speech=combine(clip);clip=null;pause=0;waiting=true;captureState(false);
              try{
                if(heard)await command(speech,serial,slot,follow);
                else if(!pending.size&&!outputId)$("alerts").textContent=noSpeech;
              }catch(e){
                // A refused utterance is not a failed microphone lease. Each
                // subsequent wake and command still needs fresh server checks.
                if(stream===primary&&inputsBySlot.get(slot)===channel)error(e);
              }finally{waiting=false;}
            }
          }else if(!waiting){
            if(chunks.length<=wakeBufferLimit())chunks.push(e.data);
            if(checkingWake||chunks.length<2)return;
            checkingWake=true;
            const prefix=chunks.splice(0,10),data=await binary("audio/wake",combine(prefix),headers);
            const current=()=>stream===primary&&inputsBySlot.get(slot)===channel;
            if(!current()||busy||activeCue){checkingWake=false;return;}
            interruptOutput(data.cut);listening(slot,data);
            let start=afterWake(data,prefix,chunks,slot);
            if(start&&data.cue&&!data.follow)start=await acknowledge(data.cue,start,chunks,headers,sink||$("output").value,current);
            checkingWake=false;
            if(start){
              follow=data.follow||"";clip=start;quiet=0;
              heard=!!follow||start.some(micActive);$("alerts").textContent="";captureState(true);
            }
          }
        }catch(e){if(stream===primary){stopInputs();error(e);}}
      };
      context.createMediaStreamSource(source).connect(node).connect(context.destination);
    }
  }
  const personal=$("personalPanel"),openPersonal=$("personalOpen"),digits=codeFields("Persönlicher Code · je vier Ziffern");
  const unlock=$("personalUnlock"),lock=$("personalLock");
  let personalRevision=0,personalRead=false,personalActive=false,personalPending=false;
  let personalBinding="";
  window.personalUnlocked=()=>personalActive?personalBinding:"";
  $("personalDigits").append(digits.box);
  function resetPersonal(){
    personalRevision++;personalRead=personalActive=personalPending=false;
    digits.clear();
    if(personal.open)personal.close();
    openPersonal.hidden=true;
    openPersonal.disabled=unlock.disabled=lock.disabled=false;
    openPersonal.textContent="Persönliche Befehle";
    $("personalStatus").textContent=$("personalNotice").textContent="";
  }
  async function personalRequest(action){
    if(!active||openPersonal.hidden||openPersonal.disabled||document.hidden)return;
    const data={action},mark=++personalRevision;
    if(action==="unlock"){
      if(!deviceAccess.system()||deviceAccess.personal()){data.action="personalDevices";data.project=scope;}
      data.pin=digits.read();
      digits.clear();
      if(!data.pin){
        $("personalNotice").textContent="Bitte zwei Gruppen mit je vier Ziffern eingeben.";
        digits.first.focus();
        return;
      }
    }
    personalPending=true;
    if(action!=="status")openPersonal.disabled=unlock.disabled=lock.disabled=true;
    $("personalNotice").textContent="";
    try{
      if(action!=="status"&&(!deviceAccess.system()||deviceAccess.personal()))deviceAccess.clear(true);
      const request=api("personal",data);
      delete data.pin;
      const state=await (await request).json();
      if(!active||mark!==personalRevision)return;
      if(typeof state.unlocked!=="boolean"||action==="unlock"&&!state.unlocked||action==="lock"&&state.unlocked)
        throw new Error();
      if(state.unlocked&&(!state.name||!state.revision))throw new Error();
      if(action==="unlock"&&data.action==="personalDevices"){
        deviceAccess.accept(state.deviceAdmin);
        window.reloadDevicePanels?.();
      }
      if(action!=="status")refresh();
      const changed=personalActive&&state.unlocked&&personalBinding!==state.revision;
      if(changed&&action==="status"&&!personal.open){
        personalActive=false;personalRead=false;personalBinding="";
        openPersonal.textContent="Persönliche Befehle · Profil prüfen";
        return;
      }
      personalActive=state.unlocked;
      personalBinding=personalActive?state.revision:"";
      openPersonal.textContent="Persönliche Befehle"+(personalActive?" · aktiv · "+state.name:"");
      if(!personal.open)return;
      const available=state.available||action==="lock";
      const remaining=Math.max(1,Math.ceil(state.remaining/60));
      const initial=lock.hidden&&unlock.hidden;
      $("personalStatus").textContent=scope+" · "+(personalActive?
        state.name+" · noch bis zu "+remaining+" Min.":available?"Gesperrt.":
        "Zugang nicht verfügbar. Prüfe unter Stimmen → Stimmprofil → Persönlicher Code die Einrichtung und deine Freigaben.");
      $("personalDigits").hidden=unlock.hidden=personalActive||!available;
      lock.hidden=!personalActive;
      if(action==="unlock"){
        personal.close();
        $("question").focus();
      }else if(personalActive){if(initial)lock.focus();}
      else if(available)digits.first.focus();
    }catch{
      if(!active||mark!==personalRevision)return;
      personalActive=false;
      openPersonal.textContent="Persönliche Befehle · Status unklar";
      $("personalStatus").textContent=scope;
      $("personalNotice").textContent=action==="unlock"?
        "Entsperrung nicht bestätigt. Bitte Code und Freigabe prüfen. Nach fünf Fehlversuchen fünf Minuten warten.":
        "Status unklar. Bitte den Zugang erneut prüfen oder dich abmelden.";
      if(action==="unlock")digits.first.focus();
    }finally{
      if(mark===personalRevision){
        personalRead=true;
        personalPending=false;
        openPersonal.disabled=unlock.disabled=lock.disabled=false;
      }
    }
  }
  openPersonal.onclick=()=>{
    digits.clear();
    $("personalDigits").hidden=unlock.hidden=lock.hidden=true;
    $("personalStatus").textContent="Prüfe Zugang …";
    personal.showModal();
    personalRequest("status");
  };
  $("personalClose").onclick=()=>personal.close();
  personal.onclose=()=>{digits.clear();$("personalStatus").textContent=$("personalNotice").textContent="";};
  unlock.onclick=()=>personalRequest("unlock");
  lock.onclick=()=>personalRequest("lock");
  digits.box.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();unlock.click();}};
  function status(s){
    const enabled=active&&s.speakerProject&&s.speakerPanel&&!s.remote&&!s.stopped&&!s.memory?.private;
    if(!enabled||scope!==s.speakerProject)resetPersonal();
    if(scope&&scope!==s.speakerProject||!s.speakerPanel&&panel.open)reset();
    const changed=mode!==s.voiceMode||remembered!==!!s.voiceRemembered;
    if(changed&&outputId)interruptOutput(outputId);
    if(changed&&(stream||ctx))stopInputs();
    scope=s.speakerProject;mode=s.voiceMode;remembered=!!s.voiceRemembered;
    openPersonal.hidden=!enabled;
    if(enabled&&(!personalRead||personalActive)&&!personalPending)personalRequest("status");
    if(changed)window.dispatchEvent(new Event("b1-voice-mode"));
    $("voiceOpen").hidden=$("roomProfiles").hidden=!s.speakerPanel;
    $("moreInputs").hidden=mode!=="verified";
    for(const id of ["voiceOpen","roomProfiles"]){
      $(id).title=s.voiceReason||"";
      $(id).textContent=s.observing?"Stimmen · Bildauswertung":s.speakerPending?"Stimmen · "+s.speakerPending+" prüfen":s.voiceStations?"Stimmen · Dauerbetrieb":mode==="verified"?"Stimmen · aktiv":"Stimmen";
      $(id).dataset.pending=s.speakerPending?"yes":"no";
    }
  }
  window.addEventListener("pagehide",()=>{
    resetPersonal();
    $("voiceCode").value="";
    for(const input of panel.querySelectorAll(".voicePin input"))input.value="";
  });
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden){digits.clear();if(personal.open)personal.close();}
    if(document.hidden){if(panel.open)reset();if(mode==="verified")stopInputs();}
  });
  return {status,reset,adminEnded,showSetting,terminalRights,cueStarted,command,extra,inputs,closeInputs,listening,identify,inputReady,stampFor,cancelPending,interrupt,playing,
    processing:()=>pending.size>0,replyOpen:()=>!!listeningSlot,
    capturing:()=>[...inputsBySlot.values()].some(c=>c.capturing),mode:()=>mode};
})();
