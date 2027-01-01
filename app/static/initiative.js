"use strict";
window.initiativeUI=({panel,sendAction,confirmAction,action,bind,options,block,reload,val,empty,show})=>{
  const names={notice:"Hinweis",task:"Aufgabe anlegen",focus:"Fokuszeit reservieren",sequence:"Aufgabenfolge nach Erledigung fortsetzen",advance:"Zielschritt abschließen",pause:"Analyseregel pausieren"};
  const labels={agenda:"Agenda",learn:"Learn",jobs:"Jobs",health:"Health"};
  const numbers={cap:"Cap",gap:"Gap",limit:"Limit",quietFrom:"From",quietTo:"To",timer:"Timer"};
  const levels=[[2,"2 · Hinweise"],[3,"3 · Aufgaben"],[4,"4 · Planung und Raumsignale"]];
  const templates={morning:"Morgenüberblick",work:"Arbeitsbeginn",evening:"Tagesabschluss",
    risks:"Fristen prüfen",meeting:"Termin vorbereiten",reports:"Aufträge prüfen",custom:"Eigene Erinnerung"};
  const time=t=>new Date(t*1000).toLocaleString("de-DE",{timeZone:"Europe/Berlin",dateStyle:"medium",timeStyle:"short"});
  const checked=id=>$(id).checked;
  const style=id=>({tone:val(id+"Tone"),detail:val(id+"Detail"),humor:checked(id+"Humor")});
  function putStyle(id,q){
    options(id+"Tone",[["direct","Sachlich"],["warm","Freundlich"],["formal","Formell"]]);
    options(id+"Detail",[["short","Kurz"],["standard","Normal"],["full","Ausführlich"]]);
    $(id+"Tone").value=q?.tone||"direct";
    $(id+"Detail").value=q?.detail||"standard";
    $(id+"Humor").checked=!!q?.humor;
  }
  let state=null, initial=true, ownerSetup=false, styleOnly=false;
  const reset=()=>{
    initial=true;state=null;ownerSetup=styleOnly=false;
    empty("initSummary","initMode","initReason","initStatus","initHistory","initRules","initTestResult",
      "initTimer","initPerson","initVoiceSources");
  };
  function config(){
    const out={...style("init"),simulate:val("initSim")==="yes"};
    for(const [k,id] of Object.entries(labels))out[k]=checked("init"+id);
    for(const [k,id] of Object.entries(numbers))out[k]=Number(val("init"+id));
    return out;
  }
  async function save(verb,value={}){
    const pre=await sendAction("initiative",{verb,value});
    $("stepUp").hidden=!pre.sensitive;
    $("extraCode").value="";
    let accept,code;
    try{
      accept=await confirmAction(pre.preview);
      code=val("extraCode");
    }finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!accept||!panel.open){
      if(panel.open)await sendAction("discard");
      return "Verworfen.";
    }
    const result=await sendAction("confirm",{token:pre.token,code});
    if(verb==="routine")$("initTitle").value="";
    if(verb==="goal")for(const id of ["initGoal","initSteps","initDue","initFile"])$(id).value="";
    empty("initTestResult","initReason");
    await reload();
    return result.text;
  }
  function voice(){
    const v=state.people.find(x=>x.person===val("initPerson"));
    const cap=Math.min(state.config.cap,v?.level||0);
    const active=state.active&&state.available&&cap>=3;
    styleOnly=!!v&&ownerSetup&&!active&&!v.style?.cap&&!v.style?.hints;
    options("initVoiceCap",[[0,"Aus"],[3,"3 · Erläutern"],[4,"4 · Erweitert"]].filter(x=>x[0]<=cap));
    $("initVoiceCap").value=String(Math.min(v?.style?.cap||0,cap));
    if(cap<3)$("initVoiceCap").value="0";
    putStyle("initVoice",v?.style);
    $("initVoiceHint").checked=!!v?.style?.hints;
    $("initVoiceCap").disabled=$("initVoiceHint").disabled=!active;
    $("initVoiceSave").disabled=!active&&!styleOnly;
    $("initVoiceSources").textContent=styleOnly?"Nur Ansprache, Umfang und Humor vormerken. Stufe 0 und Hinweise aus bleiben bestehen.":
      v?"Stimmprofil · Stufe "+v.level:
      "Noch kein Stimmprofil für Eigeninitiative freigegeben.";
  }
  function choices(){
    const n=Number(val("initCap"));
    $("initMitigation").hidden=!(checked("initHealth")&&n===4);
    if($("initMitigation").hidden)$("initTimer").value="0";
    const max=state.config.cap;
    options("initGoalAction",Object.entries(names).slice(0,max===4?4:max-1));
    options("initRoutineAction",Object.entries(names).slice(0,Math.min(2,max-1)));
    $("initCamera").hidden=max<4||val("initRoutineAction")!=="notice";
    if($("initCamera").hidden)$("initDevice").value="";
  }
  $("initCap").onchange=$("initHealth").onchange=$("initRoutineAction").onchange=choices;
  $("initPerson").onchange=voice;
  bind("initSave",()=>save("configure",config()));
  bind("initErase",()=>save("erase"));
  bind("initResume",()=>save("resume"));
  bind("initRelease",()=>save("release"));
  bind("initVoiceSave",()=>save(styleOnly?"voiceStyle":"voice",{person:val("initPerson"),style:{...style("initVoice"),
    cap:Number(val("initVoiceCap")),hints:checked("initVoiceHint")}}));
  bind("initAddGoal",()=>{
    const effect=val("initGoalAction");
    return save("goal",{title:val("initGoal").trim(),effect,cap:{notice:2,task:3,focus:4,sequence:4}[effect],
      due:val("initDue"),file:val("initFile").trim(),minutes:Number(val("initMinutes")),
      steps:val("initSteps").split("\n").map(v=>v.trim()).filter(Boolean)});
  });
  bind("initAddRoutine",()=>{
    const device=val("initDevice").trim(),effect=val("initRoutineAction");
    return save("routine",{title:val("initTitle").trim(),clock:val("initClock"),template:val("initTemplate"),
      days:val("initDays"),device,effect,cap:device?4:effect==="task"?3:2});
  });
  bind("initTest",async()=>{
    const r=await sendAction("initiative",{verb:"test",config:config()});
    const result=r.blocked?"Zurückgestellt · "+r.blocked:r.first?"Als Nächstes · "+r.first:"Kein neuer Vorschlag.";
    $("initTestResult").textContent=[result,...r.proposals.map(v=>names[v.effect]+" · "+v.title+"\n"+v.reason)].join("\n\n");
    return r.text;
  });
  bind("initWhy",async()=>{
    const r=await sendAction("initiative",{verb:"why"});
    $("initReason").textContent=r.text;
  });
  async function pause(data){
    const r=await sendAction("initiativePause",data);
    await reload();return r.text;
  }
  bind("initPause",()=>pause({}),true);
  bind("initQuiet",()=>pause({minutes:60}),true);
  function render(s){
    state=s.initiative;
    ownerSetup=!!s.deviceSetup&&(s.policy.level===4||s.deviceAdmin?.system);
    const q=state.config, cap=Math.min(s.policy.level,s.policy.tools.initiative,s.policy.tools.rules);
    $("initMode").textContent=state.stopped?"Globaler Notstopp":!state.available?"Deaktiviert":
      !state.active?"Pausiert":(q.simulate?"Simulation":"Aktivbetrieb")+" · Stufe "+q.cap;
    $("initMode").dataset.live=String(state.active&&!q.simulate);
    const quiet=state.snooze>Date.now()/1000;
    $("initStatus").textContent=quiet?"Ruhe bis "+time(state.snooze):state.active?state.status:"";
    $("initSummary").textContent=state.stopped?"Alle bisherigen Projekte bleiben nach dem Entsperren auf Stufe 0.":
      !state.available?"Arbeitsbereich, Automatik und Eigeninitiative lokal aktivieren.":
      !state.active?"Zuerst Freigaben prüfen. Die Simulation protokolliert Entscheidungen ohne Zustellung und Ausführung.":
      q.simulate?"JARVIS protokolliert, was er tun würde. Es werden keine Aktionen ausgelöst.":
      "Bis zu "+q.limit+" Entscheidungen täglich, mindestens "+q.gap+" Minuten Abstand.";
    $("initRelease").hidden=!state.stopped;
    $("initResume").hidden=$("initResume").disabled=!quiet||!state.active||state.stopped||!state.available;
    if(quiet&&!state.active)$("initStatus").textContent+=" · Erst nach erneuter Freigabe aufhebbar.";
    $("initQuiet").disabled=$("initPause").disabled=!state.active;
    $("initSave").disabled=cap<2||!state.available;
    $("initTest").disabled=(!s.deviceAdmin?.system&&cap<1)||!state.available||state.stopped;
    if(s.deviceAdmin?.system&&state.available&&!state.stopped&&cap<2)
      $("initSummary").textContent="Einmal testen zeigt Vorschläge ohne Speicherung. Für die laufende Eigeninitiative gelten die KI-Grenzen.";
    $("initAddGoal").disabled=$("initAddRoutine").disabled=!state.active;
    $("initLearn").disabled=!state.learning;
    $("initSim").value=q.simulate?"yes":"no";
    options("initCap",levels.filter(([n])=>n<=Math.max(2,cap)));
    options("initTimer",[[0,"Keine Regel pausieren"],...s.timers.filter(t=>t.enabled&&
      (t.period||t.event)&&["Analyse","Projektfrage"].includes(t.kind)).map(t=>[t.id,"#"+t.id+" · "+t.kind+(t.suspended?" · Ausgesetzt":"")])]);
    for(const [k,id] of Object.entries(labels))$("init"+id).checked=q[k];
    for(const [k,id] of Object.entries(numbers))$("init"+id).value=String(q[k]);
    if(!val("initCap"))$("initCap").value="2";
    if(!val("initTimer"))$("initTimer").value="0";
    putStyle("init",q);
    options("initTemplate",Object.entries(templates));
    options("initPerson",state.people.map(v=>[v.person,v.name]));
    voice();choices();
    if(initial){
      $("initSetup").open=!state.active&&!state.stopped;
      $("initMinutes").value="30";$("initClock").value="08:00";
      initial=false;
    }
    empty("initRules","initHistory");
    if(!state.rules.length)$("initRules").append(element("small","Noch keine Ziele oder Routinen."));
    for(const r of state.rules){
      const goal=r.kind==="goal",done=goal&&r.step===r.data.steps.length;
      const title=(goal?"Ziel":"Routine")+" #"+r.id+" · "+r.data.title;
      const detail=done?"Erreicht":!state.active||!r.allowed?"Pausiert":"Stufe "+r.data.cap+" · "+names[r.data.effect];
      const box=block($("initRules"),title,detail);
      if(goal){
        const bar=element("progress");bar.max=r.data.steps.length;bar.value=r.step;
        bar.setAttribute("aria-label","Erledigte Schritte");
        box.append(bar,element("p",r.step+" / "+r.data.steps.length+" · "+time(r.data.due)));
        if(!done)box.append(element("p","Nächster Schritt · "+r.data.steps[r.step]));
        if(!done&&state.active&&r.allowed)box.append(action("Schritt abschließen",()=>save("next",{id:r.id})));
      }else box.append(element("p",r.description.split("\n").slice(2).join("\n")));
      box.append(action("Entfernen",()=>save("remove",{id:r.id})));
    }
    if(!state.history.length)$("initHistory").append(element("small","Noch keine Entscheidungen."));
    for(const h of state.history){
      const q=h.data;
      const card=block($("initHistory"),q.title,time(h.stamp)+" · "+h.outcome+" · "+names[q.effect]);
      card.dataset.sim=String(h.simulation);
      card.append(element("p",q.reason));
      const d=element("details");
      d.append(element("summary","Grundlage und Freigabe"),element("p","Stufe "+h.level+" · Priorität "+q.score+
        (q.rule?" · Regel #"+q.rule:"")+"\n"+Object.entries(q.permissions).map(([k,v])=>k+" "+v).join(" · ")));
      card.append(d);
      if(q.meeting&&q.due*1000>Date.now())card.append(action("Termin mit lokalen Quellen vorbereiten",async()=>{
        const result=await sendAction("operate",{kind:"meeting",cap:2,id:q.meeting,due:q.due,ai:false});
        const text=element("p",result.text);
        card.append(text);text.scrollIntoView({block:"nearest"});
      }));
      if(q.family==="risk")card.append(actionButton("Freie Zeiten und Tagesplan",()=>{
        show("personal");$("planPanel").open=true;$("planPanel").scrollIntoView({block:"nearest"});
      }));
      if(q.comparison&&state.active&&state.config.learn&&h.vote>=0){
        card.append(action("XLSX-Vergleich entwerfen",async()=>{
          show("tasks");
          if(["goal","criterion","taskPath","taskProgram","resultFormat"].some(id=>val(id))||
             checked("chooseTool")||checked("compareValues")||checked("grounded")||val("capLevel")!=="2")
            return "Vorhandener Entwurf bleibt erhalten. Bitte zuerst prüfen.";
          $("goal").value="Vergleiche benannte Werte aller indizierten Projektquellen und zeige Abweichungen.";
          $("compareValues").checked=$("grounded").checked=true;
          $("resultFormat").value="xlsx";
          $("goal").focus();
          return "Entwurf auf Stufe 2. Alle indizierten Projektquellen werden erst mit „Auftrag starten“ verglichen.";
        }));
      }
      if(state.active&&state.config.learn){
        if(!h.vote)for(const [v,label] of [[1,"Hilfreich"],[-1,"Weniger davon"]])
          card.append(action(label,()=>save("feedback",{id:h.id,vote:v})));
        else card.append(element("small",h.vote>0?"Hilfreich":"Weniger gewünscht"));
        if(q.suggestion&&h.vote>=0)card.append(action("Routine prüfen",()=>save("adopt",{id:h.id})));
      }
    }
  }
  return {render,reset};
};
