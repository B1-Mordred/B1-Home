"use strict";
(() => {
  const panel=$("dialogLearning"), details=$("learningDetails");
  const count=(n,one,many)=>n+" "+(n===1?one:many);
  $("learningIndicator").onclick=()=>details.showModal();
  let scope=null, version=0, selected=null, reportTimer;
  const labels={
    fast:"Kurzroute", analysis:"Analyse", deep:"Ausführlich", extra:"Zusatzmodell", hermes:"Hermes",
    local:"Lokal", fallback:"Ersatzroute", web:"Web", desk:"Arbeitsbereich", auto:"Automatik", follow:"Rückfrage",
    answered:"Antwort", partial:"Unvollständig", empty:"Leer", denied:"Abgelehnt", cancelled:"Abgebrochen",
    busy:"Belegt", failed:"Fehler", timeout:"Zeitüberschreitung", unclear:"Unklar", pause:"Pause",
    transcript:"Unsichere Erkennung", lost:"Rückfrage abgelaufen", other:"Sonstiges", switch:"Wechsel",
    text:"Text", voice:"Sprache", dialog:"Dialog", read:"Lesen", command:"Befehl", search:"Suche",
    suggest:"Vorgeschlagen", confirm:"Bestätigt", reject:"Verworfen"
  };
  const hints={
    missing:"Antwortausfall reproduzieren und letzte erfolgreiche Phase prüfen",
    speech:"Erkennung und Rückfrage mit einer synthetischen Sprachprobe prüfen",
    unclear:"Prüfen, wann JARVIS nachfragen sollte",
    negative:"Gewünschte Änderung mit einer Vergleichsaufgabe testen",
    correction:"Vorige Antwort und möglichen Korrekturwunsch prüfen",
    busy:"Gleichzeitige Anfragen und Wartezeiten prüfen",
    slow:"Zeit bis zum ersten Text mit Gesamtdauer und Auslastung vergleichen"
  };
  const label=k=>labels[k]||k, time=t=>new Date(t*1000).toLocaleString("de-DE");
  const timing=t=>t?.n ? "Median "+t.median+" ms · p95 "+t.p95+" ms · "+t.n+" Antworten" : "noch keine Messung";
  const path=r=>[label(r.source),label(r.route),r.tool].filter(Boolean).join(" · ");
  const choices={learnText:"autoText",learnReview:"review",learnCoaching:"coaching",
    learnDetail:"detail",learnShadow:"shadow"};
  const descriptions={autoText:"kurze Textbeispiele",review:"Auswertung",coaching:"Dialoge für lokalen Codex",
    detail:"Detaildiagnose",shadow:"Zweitmodell"};
  let selection=null;
  function readOptions(){
    const data={duration:Number($("learnDuration").value)};
    for(const [id,key] of Object.entries(choices))data[key]=$(id).checked;
    return data;
  }
  function renderOptions(){
    if(!scope||!selection)return;
    const duration=$("learnDuration");
    duration.disabled=scope.active;
    duration.value=String(selection.duration);
    for(const [id,key] of Object.entries(choices)){
      $(id).disabled=scope.active;
      $(id).checked=selection[key];
    }
    $("learnSummary").hidden=scope.active;
    if(scope.active)return;
    for(const [parent,child] of [["learnReview","learnCoaching"],["learnCoaching","learnDetail"],["learnDetail","learnShadow"]]){
      $(child).disabled=!$(parent).checked;
      if($(child).disabled)$(child).checked=false;
    }
    selection=readOptions();
    const labels=Object.entries(descriptions).filter(([key])=>selection[key]).map(([,label])=>label);
    $("learnSummary").textContent="Bei Start · "+duration.selectedOptions[0].textContent+" · "+
      (labels.length?"Messwerte, "+labels.join(", "):"nur Messwerte");
  }
  $("learnOptions").onchange=()=>{
    if(scope?.allowed&&!scope.active){selection=readOptions();renderOptions();}
  };
  function clear(){
    window.cancelSetting(panel);
    selected=null;
    $("learnCode").value=$("learnExample").value=$("learnError").textContent="";
    $("learnReviewed").checked=false;
    $("learnMark").hidden=true;
    clearReport();
  }
  function close(){version++;panel.open=false;clear();}
  function systemNotice(){
    const state=$("learnState").textContent;
    $("learningInfo").textContent=state+(state.endsWith(".")?"":".")+
      " Gefilterte Dialogtexte und Verarbeitungsschritte werden lokal ausgewertet. Zum Ausschalten Verwaltung öffnen.";
  }
  function reset(){
    close();scope=null;selection=null;
    $("learnSummary").textContent="";
    details.close();
    window.consoleUI.learningState(null);
    panel.hidden=true;
    $("learnState").textContent=$("learningInfo").textContent="";
  }
  function show(s){
    if(!s||!active){reset();return;}
    const paused=s.master?.enabled===false;
    if(scope&&(scope.project!==s.project||scope.run!==s.run||scope.joined!==s.joined||
       scope.master?.revision!==s.master?.revision||scope.master?.canManage!==s.master?.canManage||
       scope.systemVersion!==s.systemVersion||scope.system&&scope.active!==s.active)){
      // A late details response must not restore a scope replaced by a status poll.
      version++;details.close();clear();
    }
    const {project,run,joined,system=false}=s;
    const changed=!scope||scope.project!==project||scope.run!==run||scope.active!==s.active||scope.allowed!==s.allowed||scope.system!==system;
    scope={project,run,joined,system,active:s.active,allowed:s.allowed&&!paused,master:s.master,systemVersion:s.systemVersion};
    $("learnMaster").hidden=!s.master;
    $("learnGlobal").textContent=paused?"Pausiert für alle Projekte.":"Bereit · systemweiter Lernmodus aus.";
    $("learnReach").textContent=!system?"Ein bestätigter Start gilt für alle Nutzer und Projekte, auch auf Stufe 0.":
      s.allLevelsSince==null?"Erst nach bestätigter Erweiterung zählen neue Dialoge auf allen Projektstufen.":
      "Die Freigabe gilt für alle Nutzer und Projekte, auch auf Stufe 0.";
    $("learnAdminHint").hidden=!!s.master?.canManage;
    $("learnSystem").hidden=!s.master?.canManage;
    $("learnSystem").disabled=!system&&s.diagnosticsReady===false;
    $("learnSystem").textContent=system?"Lernmodus für ganz B1 ausschalten …":"Lernmodus für ganz B1 starten …";
    $("learnSystemExpand").hidden=!(s.master?.canManage&&system&&s.allLevelsSince==null);
    $("learnSystemExpand").disabled=s.diagnosticsReady===false;
    $("learnSystemReport").hidden=!(system&&s.active&&s.master?.canManage);
    $("learnSystemErase").hidden=!s.master?.canManage||!(system||s.hasSystemData);
    $("learnToggle").hidden=system||!s.master?.canManage;
    $("learnPersonalPause").hidden=$("learnPersonalInfo").hidden=!!system;
    $("learnScope").textContent=system?"Erfassung in diesem Projekt":"Projekt und dieser Browser";
    $("learnAuth").hidden=!!system&&!s.master?.canManage;
    $("learningStop").hidden=!!system;
    if(system)$("learnGlobal").textContent="Systemweit eingeschaltet seit "+time(s.started)+
      (s.allLevelsSince==null?" · bisherige Freigabe mit Projektgrenzen.":
        " · alle Projektstufen einschließlich Stufe 0"+(s.allLevelsSince===s.started?"":" seit "+time(s.allLevelsSince))+".")+
      " Persönliche Läufe ruhen.";
    if(s.diagnosticsReady===false)$("learnGlobal").textContent+=
      " Lokale Diagnose nicht verfügbar. Gedächtnis und Skills prüfen.";
    $("learnToggle").textContent=paused?"Für ganz B1 fortsetzen …":"Für ganz B1 pausieren …";
    window.consoleUI.learningState(s);
    panel.hidden=false;
    const end=s.duration ? "bis "+time(s.started+s.duration) : "bis zum Abschalten";
    const what=s.coaching?"Dialoge für lokalen Codex"+(s.detail?" · Detaildiagnose":"")+(s.shadow?" · Modellvergleich angefordert":""):(s.autoText?"mit Textbeispielen":"nur Messwerte")+(s.review?" · Auswertung an":"");
    const state=paused?(s.projectActive?"Global pausiert · Lauf "+end:"Global pausiert · Projekt aus"):
      !s.allowed?"Persönlicher Lauf gesperrt · Gedächtnis, Aufträge und Lernabläufe ab Stufe 2 prüfen":!s.active?"Aus":(joined?"Hier aktiv":"Hier pausiert")+" · "+end+" · "+what;
    const wait=s.shadowBlock==="level"?" · Modellvergleich wartet auf Stufe 4":
      s.shadowBlock==="scope"?" · Modellvergleich durch Werkzeuggrenzen gesperrt":
      s.shadowBlock==="automation"?" · Automatik aus":s.shadowQueue!=null?" · Warteschlange "+s.shadowQueue:"";
    $("learnState").textContent=project+" · "+state+(s.active&&!joined?" · Hier mit Code freigeben.":"")+
      (s.active&&joined&&!s.voice?" · Sprachgedächtnis aus":"")+(s.remembered?" · Dauerhaft freigegeben":"")+wait;
    if(system)$("learnState").textContent=project+" · "+(s.active?
      "Systemweit aktiv · Text und zugelassene Sprache · lokale Detaildiagnose"+wait:
      "Erfassung hier gesperrt · Privatmodus, Notstopp und lokale Dienste prüfen."+
        (s.allLevelsSince==null?" Die bisherige Freigabe beachtet Projekt- und Werkzeugstufen.":""));
    if(s.active&&s.speechHint){
      const decoders={nano:"Cohere Nano","2b":"Cohere 2B",whisper:"Whisper"};
      const names=s.speechHint.map(id=>decoders[id]).join(" und ");
      $("learnState").textContent+=" · Letzte Sprachprüfung durch lokales Zweitmodell · "+
        (names?"plausiblere Variante von "+names:"nicht eindeutig")+" · nur Hinweis";
    }
    $("learnVoiceHint").hidden=!s.active||!joined||s.voice;
    $("learnPermanent").hidden=!s.canRemember||s.remembered;
    $("learnIncompatible").hidden=system||!s.allowed||!s.active||s.canRemember;
    $("learnSaved").hidden=!s.remembered;
    if(s.active||changed){
      selection={duration:s.active?s.duration:Number($("learnDuration").options[0].value)};
      for(const [id,key] of Object.entries(choices))
        selection[key]=s.active?Boolean(s[key]):$(id).defaultChecked;
    }
    renderOptions();
    $("learnOptions").hidden=system||paused||!s.allowed||(s.active&&!joined);
    $("learnStart").hidden=system||paused||!s.allowed||s.active;
    if(system)scope.publicState=$("learnState").textContent;
    if(s.active&&(joined||system)&&Number.isInteger(s.currentCount)){
      $("learnState").textContent+=" · "+count(s.currentCount,"Beitrag","Beiträge")+" im laufenden Zeitraum";
      if(Number.isInteger(s.currentVoiceCount)){
        $("learnState").textContent+=" · davon "+s.currentVoiceCount+" per Sprache";
      }
      if(system&&s.browserSpeechAllowed===false){
        $("learnState").textContent+=" · Browsersprache braucht das wirksame Gesprächsrecht ab Stufe 2.";
      }else if(s.voice&&s.voiceBrowser===false){
        $("learnState").textContent+=" · Browser-Stimmprüfung nicht bereit. Diktat zählt hier nicht.";
      }
      if(!s.currentCount&&s.voice)$("learnState").textContent+=" · Noch keine erfasste Eingabe";
    }
    $("learnJoin").hidden=paused||!s.allowed||joined||!run;
    $("learnErase").hidden=!run;
    $("learnStop").hidden=!(s.projectActive??s.active);
    if(!s.active)details.close();
    if(system)systemNotice();
    else $("learningInfo").textContent=s.active?(s.reminder&&joined?"Tägliche Erinnerung · ":"")+$("learnState").textContent:"";
    $("learningAck").hidden=!(s.reminder&&(joined||system&&s.master?.canManage));
    if(!joined&&(!system||!s.active||!s.master?.canManage))clearReport();
  }
  function clearReport(){
    clearTimeout(reportTimer);
    $("learnReport").replaceChildren();
    $("learnExamples").replaceChildren();
    $("learnMark").hidden=true;
  }
  function evidence(s,box){
    if(!s.coaching)return;
    const trends={lower:"Seltener",higher:"Häufiger",same:"Unverändert",pending:"Noch zu wenige Vergleichsfälle"};
    const names={missing:"Ausfall",speech:"Erkennung",negative:"Negative Bewertung",unclear:"Unklare Antwort",
      correction:"Mögliche Korrektur",busy:"Belegt",slow:"Langsam",...s.issues};
    box.append(element("h3","Lokale Dialogdiagnose"),
      element("p",[count(s.currentCount,"Vorgang","Vorgänge"),count(s.pairs.length,"Dialogpaar","Dialogpaare"),
        count(s.cases,"Problemgruppe","Problemgruppen")].join(" · ")),
      element("small",s.active?"Der lokale Prüflauf kann diese Fälle jetzt lesen.":"Abruf beendet. Die Paare bleiben bis zur Löschung lokal sichtbar."));
    if(s.comparison?.length){
      const history=element("details");
      history.append(element("summary","Vergleich mit dem vorigen Lernlauf"),
        element("small","Auffälligkeiten je vergleichbarer Anfrage. Die Häufigkeit allein belegt keine Ursache."));
      for(const row of s.comparison){
        history.append(element("p",[names[row.kind],path(row),row.task,trends[row.trend],
          row.before.join("/")+" → "+row.after.join("/")].filter(Boolean).join(" · ")));
      }
      box.append(history);
    }
    const events=new Map(s.events.map(r=>[r.id,r]));
    const list=element("details");list.id="learnPairs";
    if(s.pairs.length)list.append(element("summary",s.system?"Gefilterte Dialoge prüfen":"Dialoge prüfen und Lernziel ergänzen"));
    for(const pair of s.pairs){
      const r=events.get(pair.event);
      if(!r)continue;
      const d=element("details");
      d.append(element("summary","#"+r.id+" · "+label(r.source)+" · "+(names[r.issue]||pair.question.slice(0,74))),
        element("strong",r.source==="voice"?"Erkannter Wortlaut":"Frage"),element("p",pair.question),
        element("strong","Antwort"),element("p",pair.answer||"Keine Textausgabe"));
      if(r.hints?.length)d.append(element("small","Prüfhinweis · "+r.hints.map(k=>names[k]).join(" · ")));
      if(pair.expected)d.append(element("p","Lernziel · "+pair.expected));
      if(s.active&&!s.system){
        const issue=element("select"),expected=element("textarea");
        issue.setAttribute("aria-label","Problem bei Dialog "+r.id);
        for(const [key,name] of Object.entries(s.issues))issue.add(new Option(name,key));
        issue.value=r.issue||r.hints?.[0]||"other";
        expected.placeholder="Wie hätte JARVIS antworten oder handeln sollen?";
        expected.setAttribute("aria-label","Lernziel für Dialog "+r.id);
        expected.maxLength=600;expected.rows=2;expected.value=pair.expected;
        d.append(issue,expected,actionButton("Lernziel speichern",()=>request("diagnose",{
          event:r.id,issue:issue.value,expected:expected.value.trim()})));
      }
      if(!s.system)d.append(actionButton("Dialogpaar entfernen",()=>request("forgetPair",{event:r.id})));
      list.append(d);
    }
    if(s.pairs.length)box.append(list);
  }
  function report(s){
    clearReport();
    if(!s.joined&&!s.systemReport)return;
    if(s.systemReport)reportTimer=setTimeout(clearReport,5*60*1000);
    const summary=s.summary, box=$("learnReport"), samples=$("learnExamples");
    evidence(s,box);
    box.append(element("h3",s.system?"Aktueller systemweiter Lauf im Projekt":"Alle gespeicherten Läufe im Projekt"));
    const bars=element("div",undefined,"outcomes");
    for(const [key,n] of Object.entries(summary.outcomes)){
      const item=element("span",n+" × "+label(key)),bar=element("progress");
      bar.max=Math.max(1,s.count);bar.value=n;
      bar.setAttribute("aria-label",label(key));
      item.append(bar);bars.append(item);
    }
    box.append(element("strong",count(s.count,"Vorgang","Vorgänge")+" · "+
      count(summary.corrected,"mögliche Korrektur","mögliche Korrekturen")+" · "+
      summary.positive+" hilfreich · "+summary.negative+" verbessern"),
      bars,
      element("p","Bis zum ersten Text · "+timing(summary.first)),
      element("p","Antwort abgeschlossen · "+timing(summary.duration)),
      element("small","Eine Antwort belegt weder Zufriedenheit noch den Erfolg einer Aktion. Zeiten enden am Server."));
    for(const [route,t] of Object.entries(summary.routes))box.append(element("small",label(route)+" · "+timing(t)));
    if(summary.findings.length)box.append(element("h3","Zuerst prüfen · "+summary.findings.length+" von "+summary.totalFindings));
    for(const r of summary.findings){
      const row=element("div");
      row.append(element("strong",r.n+" × "+path(r)),element("p",hints[r.kind]));
      box.append(row);
    }
    const list=element("details");
    list.append(element("summary","Letzte Vorgänge ansehen"));
    const marked=new Set(s.examples.map(x=>x.event));
    for(const r of s.events){
      const d=element("details");
      const input=({station:"B1-Mikrofon",terminal:"Raumterminal",browser:"Browser",camera:"Kameramikrofon"})[r.entry];
      d.append(element("summary","#"+r.id+" · "+(input?input+" · ":"")+path(r)+" · "+label(r.outcome)+" · "+r.ms+" ms"),
        element("p",[time(r.stamp),label(r.model),label(r.action),r.status?"HTTP "+r.status:"",
          r.follow?"Rückfrage":"",r.previous?"Mögliche Korrektur zu #"+r.previous:"",
          r.rating===1?"Hilfreich":r.rating===-1?"Verbessern "+r.wish:""].filter(Boolean).join(" · ")));
      const metrics=[["Erster Text",r.first,"ms"],["Modellwahl",r.phase.routing,"ms"],
        ["Stimmprüfung",r.phase.identity,"ms"],["Erkennung",r.phase.stt,"ms"],
        ["RAM frei",r.load.ram,"MiB"],["CPU",r.load.cpu,"%"],["VRAM frei",r.load.vram,"MiB"],["GPU",r.load.busy,"%"]];
      d.append(element("small",metrics.filter(x=>x[1]!=null).map(x=>x.join(" ")).concat(r.load.gpu||[]).join(" · ")));
      if(!s.system&&r.markable&&!marked.has(r.id))d.append(actionButton("Beispiel ergänzen",()=>{
        selected=r.id;
        $("learnWhich").textContent="zu #"+r.id;
        $("learnExample").value="";
        $("learnReviewed").checked=false;
        $("learnMark").hidden=false;
        $("learnExample").focus();
      }));
      list.append(d);
    }
    if(s.count)box.append(list);
    if(s.examples.length)samples.append(element("h3","Beispiele im Projekt"));
    for(const x of s.examples){
      const row=element("div");
      row.append(element("strong","#"+x.event+" · "+(x.origin==="auto"?"Automatisch":"Geprüft")),
        element("p",x.text),actionButton("Beispiel entfernen",()=>request("remove",{example:x.id})));
      samples.append(row);
    }
  }
  async function request(verb,fields={}){
    if(!scope||!active)return;
    if(verb==="remember"&&savingLearningGrant)return;
    const turn=++version, {project,run}=scope;
    $("learnError").textContent="";
    const systemAction=verb.startsWith("system");
    if(systemAction||["start","join","example","erase","remember","master"].includes(verb)){
      fields.code=$("learnCode").value.trim();
      $("learnCode").value="";
    }
    try{
      const data={action:"dialogLearning",project,verb,...fields};
      if(["systemReport","systemErase"].includes(verb))data.systemVersion=scope.systemVersion??"";
      if(verb!=="master"&&!systemAction)data.run=run;
      const response=verb==="remember"
        ?await saveLearningGrant(data,()=>active&&version===turn)
        :await api("desk",data);
      if(!response){refresh();return;}
      const s=await response.json();
      if(!active||s.project!==project)return;
      if(turn!==version){
        // The panel may have closed while a change was being saved.
        if(verb!=="status")refresh();
        return;
      }
      // The opening read can return after the user has already entered the code.
      // show() still clears the form on a project, run or consent change.
      if(verb!=="status")clear();
      if(verb==="master"){
        version++;
        await refresh();
        if(panel.open&&active&&scope?.project===project)await request("status");
        return;
      }
      show(s);
      if(panel.open)report(s);
      // Discard status polls started while the settings change was in flight.
      version++;
      if(systemAction||verb==="remember"||verb==="disconnect"||verb==="stop"||verb==="erase")refresh();
    }catch(e){
      if(turn!==version)return;
      if(panel.open)$("learnError").textContent=e.message;
      else error(e);
      refresh();
    }
  }
  panel.ontoggle=()=>{if(panel.open){renderOptions();request("status");}else {version++;clear();}};
  $("learnStart").onclick=()=>{
    if(scope?.allowed&&!scope.active&&selection)request("start",{...selection});
  };
  $("learnJoin").onclick=()=>request("join");
  async function confirmLearning(message){
    const turn=version;
    const ok=await window.askSetting(panel,"Lernmodus für Dialoge",message);
    if(!ok||turn!==version||!panel.open||!scope){$("learnCode").value="";return false;}
    return true;
  }
  $("learnLimits").onclick=()=>window.goWorkspace("control");
  async function systemChange(verb,message){
    const master=scope?.master;
    if(!master?.canManage)return;
    if(!$("learnCode").value.trim()){
      $("learnError").textContent=deviceAccess.credential()+" erforderlich.";
      $("learnCode").focus();return;
    }
    if(await confirmLearning(message)&&scope?.master?.revision===master.revision)
      request(verb,{revision:master.revision,confirm:true});
  }
  const allLevels="Auch bei Projekt- und Werkzeugstufe 0 werden gefilterte Dialoge und Verarbeitungsdetails aller Nutzer lokal ausgewertet. Das gilt auch an zugelassenen Eingängen ohne eigene Anmeldung und bis zum Ausschalten. Privatmodus, Notstopp und Eingangsrechte bleiben wirksam. Bitte informiere alle Beteiligten.";
  $("learnSystem").onclick=()=>scope?.system?
    systemChange("systemStop","Systemweiten Lernmodus ausschalten? Erfassung und Auswertung enden auf ganz B1. Persönliche Läufe bleiben pausiert."):
    systemChange("systemStartAll","Für alle Projekte starten? Persönliche Läufe ruhen. "+allLevels);
  $("learnSystemExpand").onclick=()=>systemChange("systemExpand",
    "Lauf auf alle Projektstufen erweitern? Bisherige Daten bleiben erhalten. "+allLevels);
  $("learnSystemReport").onclick=()=>systemChange("systemReport","Gefilterte Dialoge des aktuellen Projekts hier anzeigen? Achte darauf, dass niemand mitliest.");
  $("learnSystemErase").onclick=()=>systemChange("systemErase","Alle systemweit erfassten Lerndaten im Projekt "+scope.project+" löschen? Der Schalter bleibt unverändert.");
  $("learnToggle").onclick=async()=>{
    const master=scope?.master;
    if(!master?.canManage)return;
    if(!$("learnCode").value.trim()){
      $("learnError").textContent="Für ganz B1 bestätigen. "+deviceAccess.credential()+" erforderlich.";
      $("learnCode").focus();return;
    }
    const prompt=master.enabled?
      "Erfassung und Auswertung in allen Projekten pausieren? Einwilligungen bleiben gespeichert. Laufzeiten verlängern sich dadurch nicht.":
      "Den Lernmodus auf ganz B1 fortsetzen? Bereits freigegebene Browser in laufenden Projekten können wieder Daten erfassen. Es entsteht keine neue Freigabe.";
    if(await confirmLearning(prompt)&&scope?.master?.revision===master.revision)
      request("master",{enabled:!master.enabled,revision:master.revision,confirm:true});
  };
  $("learnRemember").onclick=async()=>{
    if(await confirmLearning("Alle fünf Optionen und Sprachgedächtnis für diesen Browser und dieses Projekt dauerhaft freigeben? Auch nach Neustarts können Dialoge und Kontext lokal ausgewertet werden. Das beginnt ein neues Gespräch."))
      request("remember",{confirm:true});
  };
  $("learnDisconnect").onclick=()=>request("disconnect");
  $("learnStop").onclick=$("learningStop").onclick=()=>request("stop");
  $("learningAck").onclick=()=>request("ack",scope?.system?{revision:scope.master.revision}:{});
  $("learnRefresh").onclick=()=>{clear();request("status");};
  $("learnSave").onclick=()=>request("example",{text:$("learnExample").value,event:selected,reviewed:$("learnReviewed").checked});
  $("learnErase").onclick=async()=>{
    if(await confirmLearning("Alle lokalen Lerndaten dieses Projekts löschen und die Erfassung beenden?"))request("erase");
  };
  function playback(trace,index,result,synthesisMs,playMs,start,length){
    if(!trace||!(scope?.joined||scope?.system)||!active||index>=32)return;
    api("desk",{action:"dialogLearning",project:scope.project,verb:"playback",trace,index,result,start,length,
      synthesisMs:Math.round(synthesisMs),playMs:Math.round(playMs)}).catch(()=>{});
  }
  function adminEnded(){
    // Drop admin-only fields synchronously, even while the next status is pending.
    if(scope?.master?.canManage){
      version++;
      clear();
      scope.master={...scope.master,canManage:false};
      $("learnAdminHint").hidden=false;
      if(scope.system){
        details.close();
        $("learnAuth").hidden=$("learningAck").hidden=true;
        $("learnState").textContent=scope.publicState;
        systemNotice();
      }
      for(const id of ["learnSystem","learnSystemExpand","learnSystemReport","learnSystemErase","learnToggle"])
        $(id).hidden=true;
    }
  }
  window.dialogLearning={reset,close,playback,adminEnded,revision:()=>version,status:(s,v)=>{if(v===version)show(s);}};
})();
