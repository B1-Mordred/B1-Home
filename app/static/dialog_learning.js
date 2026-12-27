"use strict";
(() => {
  const panel=$("dialogLearning"), banner=$("learningBanner");
  let scope=null, version=0, selected=null;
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
  function clear(){
    selected=null;
    $("learnCode").value=$("learnExample").value=$("learnError").textContent="";
    $("learnReviewed").checked=false;
    $("learnMark").hidden=true;
    $("learnReport").replaceChildren();
    $("learnExamples").replaceChildren();
  }
  function close(){version++;panel.open=false;clear();}
  function reset(){
    close();scope=null;
    panel.hidden=banner.hidden=true;
    $("learnState").textContent=$("learningIndicator").textContent="";
  }
  function show(s){
    if(!s||!active){reset();return;}
    if(scope&&(scope.project!==s.project||scope.run!==s.run||scope.joined!==s.joined))clear();
    const {project,run,joined}=s;
    scope={project,run,joined};
    panel.hidden=false;
    const end=s.duration ? "bis "+time(s.started+s.duration) : "bis zum Abschalten";
    const what=(s.autoText?"mit Textbeispielen":"nur Messwerte")+(s.review?" · Auswertung an":"");
    const state=!s.allowed?"Gesperrt":!s.active?"Aus":(joined?"Hier aktiv":"Hier pausiert")+" · "+end+" · "+what;
    $("learnState").textContent=project+" · "+state+(s.active&&!joined?" · Hier mit Code freigeben.":"")+
      (s.active&&joined&&!s.voice?" · Sprachgedächtnis aus":"");
    $("learnOptions").hidden=$("learnStart").hidden=!s.allowed||s.active;
    $("learnJoin").hidden=!s.allowed||joined||!run;
    $("learnErase").hidden=!run;
    $("learnStop").hidden=banner.hidden=!s.active;
    $("learningIndicator").textContent=(s.reminder?"Tägliche Erinnerung · ":"")+
      (joined?"Lernmodus aktiv · "+what:"Lernmodus im Projekt · hier pausiert");
    $("learningAck").hidden=!(s.reminder&&joined);
    if(!joined)clearReport();
  }
  function clearReport(){
    $("learnReport").replaceChildren();
    $("learnExamples").replaceChildren();
    $("learnMark").hidden=true;
  }
  function report(s){
    clearReport();
    if(!s.joined)return;
    const summary=s.summary, box=$("learnReport"), samples=$("learnExamples");
    box.append(element("strong",s.count+" Vorgänge · "+summary.corrected+" mögliche Korrekturen · "+
      summary.positive+" hilfreich · "+summary.negative+" verbessern"),
      element("p",Object.entries(summary.outcomes).map(([k,v])=>v+" × "+label(k)).join(" · ")),
      element("p","Bis zum ersten Text · "+timing(summary.first)),
      element("p","Antwort abgeschlossen · "+timing(summary.duration)),
      element("small","Eine Antwort belegt weder Zufriedenheit noch den Erfolg einer Aktion. Zeiten enden am Server."));
    for(const [route,t] of Object.entries(summary.routes))box.append(element("small",label(route)+" · "+timing(t)));
    if(summary.findings.length)box.append(element("h3","Zuerst prüfen"));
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
      d.append(element("summary","#"+r.id+" · "+path(r)+" · "+label(r.outcome)+" · "+r.ms+" ms"),
        element("p",[time(r.stamp),label(r.model),label(r.action),r.status?"HTTP "+r.status:"",
          r.follow?"Rückfrage":"",r.previous?"Mögliche Korrektur zu #"+r.previous:"",
          r.rating===1?"Hilfreich":r.rating===-1?"Verbessern "+r.wish:""].filter(Boolean).join(" · ")));
      const metrics=[["Erster Text",r.first,"ms"],["Modellwahl",r.phase.routing,"ms"],
        ["Stimmprüfung",r.phase.identity,"ms"],["Erkennung",r.phase.stt,"ms"],
        ["RAM frei",r.load.ram,"MiB"],["CPU",r.load.cpu,"%"],["VRAM frei",r.load.vram,"MiB"],["GPU",r.load.busy,"%"]];
      d.append(element("small",metrics.filter(x=>x[1]!=null).map(x=>x.join(" ")).concat(r.load.gpu||[]).join(" · ")));
      if(r.markable&&!marked.has(r.id))d.append(actionButton("Beispiel ergänzen",()=>{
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
    const turn=++version, {project,run}=scope;
    $("learnError").textContent="";
    if(["start","join","example","erase"].includes(verb)){
      fields.code=$("learnCode").value.trim();
      $("learnCode").value="";
    }
    try{
      const data={action:"dialogLearning",project,run,verb,...fields};
      const s=await (await api("desk",data)).json();
      if(turn!==version||!active||s.project!==project)return;
      clear();
      show(s);
      if(panel.open)report(s);
    }catch(e){
      if(turn!==version)return;
      if(panel.open)$("learnError").textContent=e.message;
      else error(e);
      refresh();
    }
  }
  panel.ontoggle=()=>{if(panel.open)request("status");else {version++;clear();}};
  $("learnStart").onclick=()=>request("start",{duration:Number($("learnDuration").value),autoText:$("learnText").checked,review:$("learnReview").checked});
  $("learnJoin").onclick=()=>request("join");
  $("learnStop").onclick=$("learningStop").onclick=()=>request("stop");
  $("learningAck").onclick=()=>request("ack");
  $("learnRefresh").onclick=()=>request("status");
  $("learnSave").onclick=()=>request("example",{text:$("learnExample").value,event:selected,reviewed:$("learnReviewed").checked});
  $("learnErase").onclick=()=>{
    if(window.confirm("Alle lokalen Lerndaten dieses Projekts löschen und die Erfassung beenden?"))request("erase");
  };
  window.dialogLearning={reset,close,revision:()=>version,status:(s,v)=>{if(v===version)show(s);}};
})();
