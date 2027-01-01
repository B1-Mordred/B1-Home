"use strict";
window.boardUI=({panel,sendAction,confirmAction,action,bind,options,block,reload,val,empty,show,levels})=>{
  const triggers=[["once","Einmal"],["change","Erstprüfung und bei Änderungen"],["daily","Täglich"],["meeting","Termin in 24 Stunden"],["service","Dienstausfall"],["object","Objektsichtung"]];
  const defaults={wLimit:4,wTime:60,wCpu:80,wGpu:85,wRam:4096,wSpace:2048,wOutput:8,wFrom:0,wTo:0};
  const actionCount={report:1,compare:2,sheet:2,cad:4,tests:2};
  const stamp=t=>new Date(t*1000).toLocaleString("de-DE",{timeZone:"Europe/Berlin",dateStyle:"medium",timeStyle:"short"});
  const lines=id=>val(id).split("\n").map(v=>v.trim()).filter(Boolean);
  const fields=(id,n)=>lines(id).map(v=>{
    const row=v.split("|").map(s=>s.trim());
    if(row.length!==n||row.some(c=>!c))throw new Error("Felder mit | trennen und vollständig ausfüllen.");
    return row;
  });
  const num=id=>Number(val(id));
  const checked=id=>$(id).checked;
  const read=(verb,value={})=>sendAction("mission",{verb,value});
  const done=["Abgebrochen","Übernommen","Abgelaufen","Erledigt"];
  let initial=true,selected=null,timer=null,first="",state=null;
  let orderLimit=0,adminLesson=false;
  // Imported titles and suggested steps stay bound to the old permission.
  // Clearing a field allows a new, independently typed draft.
  const inherited=new Set();
  for(const id of ["wTitle","wSteps"])$(id).addEventListener("input",()=>{
    if(!val(id))inherited.delete(id);
  });
  function ownText(){
    const typed=["wTitle","wCriteria","wSteps"].filter(id=>val(id)&&!inherited.has(id));
    return typed.length?typed.map(id=>[id,val(id)]):null;
  }
  const hideReading=()=>{$("wReading").hidden=true;selected=null;empty("wRead","wRelation","wReadingTitle");};
  const endDemo=()=>{
    adminLesson=false;
    clearTimeout(timer);first="";$("demoActive").hidden=$("demoEnd").hidden=true;$("demoStart").disabled=false;
    $("demoFile").disabled=$("demoSheet").disabled=false;
    empty("demoCells","demoSteps","demoTime");
    for(const id of ["demoText","demoResult","demoName"])$(id).value="";
  };
  function reset(){
    inherited.clear();initial=true;state=null;orderLimit=0;endDemo();hideReading();hideEvents();
    empty("standingCount","standingPlan","standingOrders","standingDraft");
    $("standingText").value=$("standingExample").value="";
    $("standingQuiet").checked=$("standingRestart").checked=false;
    $("wStanding").open=false;
    empty("wPreview","workCounts","workStatus","wBrief","draftTitle","wReports","wJournal","wOrders","demoSaved","fList",
          "wGoal","wLesson","fSource","wFile","demoFile","eyeOrder");
  }
  async function save(verb,value={}){
    const pre=await read(verb,value);
    $("stepUp").hidden=false;$("extraCode").value="";
    let accept,code;
    try{accept=await confirmAction(pre.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!accept||!panel.open){
      if(panel.open)await sendAction("discard");
      return "Verworfen.";
    }
    const result=await sendAction("confirm",{token:pre.token,code});
    if(verb==="learn"||verb==="erase"||verb==="forget"||verb==="forgetLesson")endDemo();
    if(verb==="create"){
      inherited.clear();$("workSetup").open=false;
      for(const id of ["wTitle","wCriteria","wSteps","wPaths","wVariants","wChanges","wDevice","wTarget","wStart"])$(id).value="";
      $("wKind").value="report";$("wTrigger").value="once";$("wCap").value="2";$("wGoal").value="0";
      $("wSilent").checked=$("wRestart").checked=false;
      initial=true;
    }
    if(verb==="fact")for(const id of ["fTopic","fValue","fLinks","fReason"])$(id).value="";
    hideReading();empty("wPreview");
    await reload();
    return result.text;
  }
  const taskValue=()=>{
    const kind=val("wKind"),object=val("wTrigger")==="object";
    return {title:val("wTitle"),kind,goal:num("wGoal"),cap:num("wCap"),due:val("wDue"),
      paths:lines("wPaths"),criteria:lines("wCriteria"),milestones:lines("wSteps"),
      alternatives:fields("wVariants",5).map(([name,c,h,r,b])=>({name,cost:+c,hours:+h,risk:+r,benefit:+b})),
      priority:val("wPriority"),trigger:val("wTrigger"),start:val("wStart")||0,
      limit:num("wLimit"),seconds:num("wTime"),cpu:num("wCpu"),gpu:num("wGpu"),ram:num("wRam"),
      reserve:num("wSpace"),output:num("wOutput"),fromHour:num("wFrom"),toHour:num("wTo"),
      restart:checked("wRestart"),quiet:checked("wSilent"),lesson:kind==="sheet"?num("wLesson"):0,
      changes:kind==="cad"?fields("wChanges",3).map(([part,field,v])=>({part:+part,field,value:Number(v.replace(",","."))})):[],
      device:object?val("wDevice"):"",target:object?val("wTarget"):""};
  };
  function choices(){
    const n=num("wCap"),k=val("wKind"),four=n===4&&k!=="tests";
    $("wShape").hidden=k!=="cad";$("wRecipe").hidden=k!=="sheet";
    options("wTrigger",four?triggers:triggers.slice(0,1));
    $("wObject").hidden=$("wWhich").hidden=val("wTrigger")!=="object";
    $("wRestart").disabled=!four;if(!four)$("wRestart").checked=false;
    $("wStart").disabled=n<3;if(n<3)$("wStart").value="";
    const required=k==="cad"?4:k==="tests"?3:1;
    const valid=n>=required&&num("wLimit")>=actionCount[k];
    $("wCreate").disabled=!valid||n<2||n>orderLimit||!state.available;
    $("wDry").disabled=n<1||!state.available||!valid;
    const tip={report:"Auch bestätigte Schritte zählen als Beleg.",compare:"Mindestens zwei Dateien mit gemeinsamen Merkmalen.",
      cad:"Eine B1-Baugruppe. Kriterium „Geometrie“. Nur auf Stufe 4.",
      sheet:"Eine XLSX-Datei und das Blatt der Lernvorlage. Als Kriterium den Rechenweg angeben.",
      tests:"Testdatei test_*.py wählen. Kriterium „Tests“. Nur ein freigegebener Stand im isolierten Testdienst."}[k];
    $("wInfo").textContent=tip+" · "+actionCount[k]+" Aktion(en) je Lauf."+
      (valid?"":" Stufe oder Aktionsgrenze prüfen.")+
      (n>orderLimit?" Nur Simulation. Für Aufträge gelten die KI-Grenzen.":n===2?" Auf Stufe 2 bestätigst du jede Ablage.":"");
  }
  for(const id of ["wKind","wCap","wTrigger","wLimit"])$(id).onchange=choices;
  function edit(){
    $("workSetup").open=true;$("wTitle").focus();$("workSetup").scrollIntoView({block:"start"});
  }
  $("newOrder").onclick=edit;
  bind("useDraft",async()=>{
    if(state.handoff){
      const id=state.handoff,r=state.orders.find(x=>x.id===id);
      if(!r)throw new Error("Auftrag nicht mehr verfügbar.");
      await explain(r);
      return "Schritte prüfen und am Auftrag fortsetzen.";
    }
    if(!val("wTitle")){
      $("wTitle").value=state.draft;
      if(state.draft)inherited.add("wTitle");
      if(state.recipe){$("wKind").value="sheet";$("wLesson").value=String(state.recipe);choices();}
    }
    edit();
  });
  $("addWorkFile").onclick=()=>{
    const files=lines("wPaths");if(val("wFile"))files.push(val("wFile"));
    $("wPaths").value=[...new Set(files)].join("\n");
  };
  bind("wSuggest",async()=>{
    if(val("wSteps").trim())throw new Error("Vorhandene Schritte bleiben erhalten. Für einen neuen Entwurf zuerst leeren.");
    const r=await read("suggest",{title:val("wTitle")});
    $("wSteps").value=r.steps.join("\n");
    if(val("wSteps"))inherited.add("wSteps");
    return r.text;
  });
  bind("wDry",async()=>{
    empty("wPreview");const r=await read("dry",taskValue());
    $("wPreview").textContent=r.text;return "Simulation ohne Ablage.";
  });
  bind("wCreate",()=>save("create",taskValue()));
  bind("boardErase",()=>save("erase"));
  bind("boardReload",reload);
  const readout=(label,content,id)=>{
    selected=id;
    $("wReading").hidden=false;$("wImpactRow").hidden=!id;
    $("wReadingTitle").textContent=label;$("wRead").textContent=content;empty("wRelation");
    $("wReading").scrollIntoView({block:"start"});
  };
  $("readClose").onclick=hideReading;
  bind("wImpact",async()=>{
    const r=await read("impact",{id:selected,term:val("wTerm")});
    $("wRelation").textContent=r.text;
  });
  bind("fAdd",()=>save("fact",{topic:val("fTopic"),kind:val("fKind"),value:val("fValue"),source:val("fSource"),links:lines("fLinks"),reason:val("fReason")}));
  bind("demoStart",async()=>{
    const r=await read("begin",{path:val("demoFile"),sheet:val("demoSheet")});
    endDemo();adminLesson=deviceAccess.system();
    $("demoActive").hidden=$("demoEnd").hidden=false;
    $("demoStart").disabled=$("demoSheet").disabled=$("demoFile").disabled=true;
    $("demoTime").textContent="Bis "+stamp(Date.now()/1000+300)+" Uhr";
    for(const [cell,value] of r.cells){
      const b=actionButton(cell+" · "+value,()=>{
        if(!first){first=cell;$("demoText").value=val("demoOp")+" "+cell+":"+cell;}
        else{$("demoText").value=val("demoOp")+" "+first+":"+cell;first="";}
      });
      $("demoCells").append(b);
    }
    timer=setTimeout(()=>{endDemo();$("demoTime").textContent="Lernzeit abgelaufen.";},300000);
    return r.text;
  });
  bind("demoEnd",async()=>{endDemo();return (await read("end")).text;});
  const lesson=fn=>async()=>{
    adminLesson=adminLesson||deviceAccess.system();
    try{return await fn();}
    catch(e){
      if(e.reason==="lessonEnded"||e.reason==="contextExpired"){
        endDemo();
        if(e.reason==="contextExpired")e.message="Lernfreigabe abgelaufen oder widerrufen. Bitte Rechte prüfen und Lernen neu starten.";
        e.field=$("demoStart");
      }
      throw e;
    }
  };
  bind("demoShow",lesson(async()=>{
    const r=await read("show",{instruction:val("demoText"),expected:val("demoResult")});
    $("demoSteps").textContent=r.steps.join("\n");first="";$("demoText").value=$("demoResult").value="";
    return r.text;
  }));
  bind("demoSave",lesson(()=>save("learn",{name:val("demoName")})));
  async function explain(r){
    const id=r.id,v=await read("detail",{id});
    readout("#"+id+" · "+r.spec.title,[v.question,...v.steps.map(x=>(x.done?"✓ ":"○ ")+x.title),
      v.changed?"Seit dem letzten Bericht hat sich die Grundlage geändert.":"",v.text].filter(Boolean).join("\n"),id);
  }
  function order(r){
    const id=r.id,q=r.spec,closed=done.includes(r.state),active=["Bereit","Wartet","Läuft"].includes(r.state);
    const card=block($("wOrders"),"#"+id+" · "+q.title,"Stufe "+q.cap+" · fällig "+stamp(q.due)+" · "+r.used+" / "+q.limit+" Aktionen");
    card.dataset.state=r.state;
    const line=element("p",r.state+(r.wait?" · "+r.wait:r.last?" · "+r.last:""));
    line.className="orderState";card.append(line);
    if(q.milestones.length){
      const progress=element("progress");progress.max=q.milestones.length;progress.value=r.steps.length;
      progress.setAttribute("aria-label","Erledigte Schritte");
      card.append(progress,element("small",q.milestones[r.steps.length]||"Alle Schritte bestätigt."));
    }
    const row=element("div",undefined,"row");
    const cmd=(text,op)=>row.append(action(text,()=>save(op,{id})));
    row.append(action("Warum und wie weiter?",()=>explain(r)));
    if(active)for(const [text,tomorrow] of [["Pausieren",false],["Bis morgen",true]]){
      row.append(action(text,async()=>{const r=await sendAction("missionPause",{id,tomorrow});await reload();return r.text;},true));
    }
    if(!closed){
      if(!active&&(r.state!=="Prüfen"||q.cap>=3)&&r.used+(q.units||actionCount[q.kind])<=q.limit)cmd("Fortsetzen prüfen","resume");
      if(r.state==="Prüfen"&&q.cap===2){card.dataset.approval="";cmd("Ablage prüfen","approve");}
      if(r.steps.length<q.milestones.length&&r.state!=="Läuft")cmd("Schritt erledigt","next");
      if(!q.quiet&&r.state!=="Läuft")cmd("Nur bei Problemen","quiet");
      cmd("Selbst übernehmen","take");cmd("Abbrechen","abort");
    }
    if(!active)cmd("Verlauf entfernen","remove");
    card.append(row);
  }
  const samples={
    release:"Beobachte FreeCAD und informiere mich, sobald eine neue stabile Linux-Version erscheint.",
    stock:"Behalte meinen Filamentvorrat im Auge.",
    offers:"Behalte meine Filamentvorräte im Auge und suche bei Bedarf günstige Angebote.",
    rain:"Erinnere mich rechtzeitig vor meiner Abfahrt, falls ich einen Regenschirm brauche.",
    devices:"Prüfe regelmäßig, ob meine Geräte noch ordnungsgemäß funktionieren."
  };
  let hideTimer;
  function hideEvents(){
    clearTimeout(hideTimer);
    $("standingReading").hidden=true;
    empty("standingTitle","standingEvents");
  }
  $("standingClose").onclick=hideEvents;
  document.addEventListener("visibilitychange",()=>{if(document.hidden)hideEvents();});
  $("wStanding").ontoggle=()=>{if(!$("wStanding").open)hideEvents();};
  function onWatchInput(event){
    $("standingTextLabel").hidden=!!val("standingDraft");
    const draft=state?.standing?.drafts?.find(d=>d.token===val("standingDraft"));
    const inboxOnly=!!draft?.quiet;
    const buffer=$("standingBuffer");
    const departure=draft?draft.departure:/\b(?:erinnere|warne|benachrichtige)\s+mich\b.*\babfahrt\b/iu.test(val("standingText"));
    buffer.closest("label").hidden=buffer.disabled=!departure;
    if(!departure||event?.target.id==="standingDraft")buffer.value=buffer.defaultValue;
    $("standingQuiet").disabled=inboxOnly;
    if(inboxOnly)$("standingQuiet").checked=true;
    const once=val("standingCap")==="3";
    const days=$("standingDays");
    if(once&&(!days.value||!days.validity.valid))days.value=days.defaultValue;
    days.disabled=$("standingRestart").disabled=once;
    if(once)$("standingRestart").checked=false;
    empty("standingPlan");
  }
  for(const id of ["standingCap","standingDraft","standingDays","standingPriority","standingText","standingBuffer","standingRestart","standingQuiet"])
    $(id).oninput=onWatchInput;
  $("standingExample").onchange=()=>{
    $("standingText").value=samples[val("standingExample")]||"";
    $("standingBuffer").value=$("standingBuffer").defaultValue;
    $("standingDraft").value="";onWatchInput();$("standingText").focus();
  };
  function watchArgs(){
    for(const [id,title] of [["standingDays","Laufzeit"],["standingBuffer","Abfahrtspuffer"]]){
      const input=$(id);
      if(input.disabled)continue;
      if(!input.value||!input.validity.valid)
        throw Object.assign(new Error(title+" zwischen "+input.min+" und "+input.max+" eingeben."),{field:input});
    }
    const draft=val("standingDraft");
    return {...(draft?{draft}:{text:val("standingText")}),cap:num("standingCap"),
      days:num("standingDays"),priority:num("standingPriority"),
      ...($("standingBuffer").disabled?{}:{buffer:num("standingBuffer")}),
      restart:checked("standingRestart"),quiet:checked("standingQuiet")};
  }
  bind("standingPreview",async()=>{
    const r=await read("watchPreview",watchArgs());
    $("standingPlan").textContent=r.text;return "Plan geprüft. Es wurde kein Auftrag gestartet.";
  });
  bind("standingCreate",async()=>{
    const message=await save("watchCreate",watchArgs());
    if(message!=="Verworfen."){
      $("standingText").value=$("standingExample").value=$("standingDraft").value="";
      $("standingRestart").checked=false;onWatchInput();
    }
    return message;
  });
  async function history(id,ack=false){
    hideEvents();
    $("stepUp").hidden=false;$("extraCode").value="";
    let accept,code;
    try{
      accept=await confirmAction("Dauerauftrag #"+id+" · Verlauf öffnen"+(ack?" und als gelesen markieren":""));
      code=val("extraCode");
    }finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!accept||!panel.open)return "";
    const data=await read(ack?"watchRead":"watchDetail",{id,code});
    if(ack)await reload();
    if(!panel.open||document.hidden||!$("wStanding").open)return "";
    $("standingTitle").textContent="Dauerauftrag #"+id;
    const container=$("standingEvents");
    container.append(element("p",data.text,"proof55"));
    for(const entry of data.history){
      const expired=entry.until&&entry.until*1000<=Date.now();
      block(container,stamp(entry.stamp)+(expired?" · abgelaufen":entry.unread&&!ack?" · neu":""),
        [entry.text,...entry.steps].join(" · "));
    }
    $("standingReading").hidden=false;hideTimer=setTimeout(hideEvents,120000);
    $("standingReading").scrollIntoView({block:"start"});return "Verlauf für zwei Minuten geöffnet.";
  }
  function standing(data,available){
    const {orders=[],drafts=[]}=data||{};
    hideEvents();empty("standingOrders");
    $("standingCount").textContent="· "+orders.filter(r=>r.active).length+" aktiv · "+
      orders.reduce((n,r)=>n+(r.unread||0),0)+" neu · "+drafts.length+" Entwürfe";
    const clock=t=>new Date(t*1000).toLocaleTimeString("de-DE",{timeZone:"Europe/Berlin"});
    options("standingDraft",[["","Neuer Auftrag"],...drafts.map((d,i)=>
      [d.token,(i+1)+" · "+d.label+(d.personal?" · persönlich":" · Eigentümer")+(d.quiet?" · nur Postfach":"")+
       " · von "+clock(d.created)+" bis "+clock(d.expires)])]);
    onWatchInput();
    $("standingCreate").disabled=!available;
    for(const r of orders){
      const id=r.id;
      const title="#"+id+" · "+r.label+" · "+r.state+(r.personal?" · persönlich":"")+(r.unread?" · "+r.unread+" neu":"");
      const card=block($("standingOrders"),title,r.cap?"Stufe "+r.cap+" · Priorität "+r.priority+
        " · "+r.runs+" Prüfungen · "+r.failures+" Fehler in Folge":"");
      const row=element("div",undefined,"row");
      if(r.cap){
        card.append(element("small",[
          r.schedule,
          r.last?"Zuletzt "+stamp(r.last):"Erste Prüfung ausstehend",
          r.active?"Nächste Prüfung "+stamp(r.due):"", "Ende "+stamp(r.expires),
          r.restart?"Neustart freigegeben":"Pause nach Neustart"].filter(Boolean).join(" · ")));
        row.append(action("Verlauf",()=>history(id)));
        if(r.unread)row.append(action("Lesen und quittieren",()=>history(id,true)));
        if(r.active)row.append(action("Pausieren",async()=>{
          const answer=await read("watchPause",{id});await reload();return answer.text;
        },true));
        if(r.resume)row.append(action("Fortsetzen prüfen",()=>save("watchResume",{id})));
      }
      row.append(action("Löschen",()=>save("watchDelete",{id})));
      card.append(row);
    }
  }

  function render(s){
    state=s.control;const b=state;
    if(initial){
      $("standingCap").value=Math.min(s.policy.level,s.policy.tools.delegation,
        s.policy.tools.memory,s.policy.tools.plan,s.policy.tools.rules)>=4?"4":"3";
      for(const id of ["standingDays","standingBuffer"])$(id).value=$(id).defaultValue;
      const priority=$("standingPriority");
      priority.selectedIndex=Array.from(priority.options).findIndex(o=>o.defaultSelected);
    }
    standing(b.standing,b.available&&s.automation);
    $("boardNav").hidden=!b.available;
    empty("wOrders","wReports","workCounts","wJournal","demoSaved","fList");
    const open=b.orders.filter(r=>!done.includes(r.state));
    for(const [label,n] of [["Offen",open.length],["In Arbeit",open.filter(r=>r.state==="Läuft").length],
          ["Zu prüfen",open.filter(r=>["Prüfen","Fehler","Pausiert"].includes(r.state)).length],["Vorlagen",b.lessons.length]]){
      const div=element("div");div.append(element("strong",String(n)),element("small",label));$("workCounts").append(div);
    }
    $("workStatus").textContent=(s.initiative.stopped?"Globaler Notstopp":b.busy?"Hintergrundarbeit läuft":"Projektstufe "+s.policy.level)+
      " · "+(s.automation?"Automatik verfügbar":"Automatik aus")+" · "+s.load.priority+" · RAM "+(s.load.free??"–")+" MiB frei";
    $("workDraft").hidden=!b.draft;$("draftTitle").textContent=b.draft;
    $("wBrief").textContent=b.briefing;
    $("useDraft").textContent=b.handoff?"Übergabe prüfen":"Entwurf öffnen";
    const planner=Math.min(s.policy.level,s.policy.tools.delegation,s.policy.tools.plan);
    $("wSuggest").disabled=planner<1||!b.available;
    $("wPlanHint").hidden=planner>=1;
    orderLimit=Math.min(planner,s.policy.tools.memory);
    const manual=s.deviceAdmin?.system&&!s.initiative.stopped;
    const draftLimit=manual?4:orderLimit;
    const caps=levels.map((x,i)=>[i,i>orderLimit?x+" · Nur Simulation":x]);
    options("wCap",caps.slice(manual?1:0,draftLimit+1));
    const src=s.files.filter(f=>!f.startsWith("Ergebnisse/")).map(f=>[f,f]);
    options("wFile",src);options("demoFile",src.filter(([v])=>v.endsWith(".xlsx")));
    options("fSource",[["","Eigene Angabe"],...src]);
    options("wGoal",[[0,"Eigenständig"],...b.goals.map(x=>[x.id,x.title])]);
    options("wLesson",[[0,"Vorlage wählen"],...b.lessons.map(x=>[x.id,x.name])]);
    if(initial){
      $("wCap").value=String(manual&&!orderLimit?1:Math.min(orderLimit,2));initial=false;
      for(const [k,v] of Object.entries(defaults))$(k).value=v;
      $("wDue").value=new Date(Date.now()+7*86400000).toISOString().slice(0,10)+"T18:00";
    }
    choices();
    if(!b.orders.length)$("wOrders").append(element("p","Noch kein Auftrag. Lege ein Ziel an und simuliere die Prüfung vor der Freigabe."));
    b.orders.forEach(order);
    for(const r of b.facts){
      const box=block($("fList"),r.kind+" · "+r.topic+" · "+r.value,r.reason+" · "+(r.source||"Besitzer")+" · "+r.location);
      if(r.links.length)box.append(element("p","Betrifft "+r.links.join(", ")));
      box.append(action("Angabe entfernen",()=>save("forget",{id:r.id})));
    }
    for(const r of b.lessons){
      const box=block($("demoSaved"),r.name,"Blatt "+r.spec.sheet);
      box.append(element("p",r.spec.steps.map(x=>x.op+" "+x.col+x.start+":"+x.col+x.end).join(" · ")),
        actionButton("Auftrag entwerfen",()=>{$("wKind").value="sheet";$("wLesson").value=r.id;choices();edit();}),
        action("Vorlage entfernen",()=>save("forgetLesson",{id:r.id})));
    }
    for(const r of b.runs){
      const box=block($("wReports"),"Auftrag #"+r.job+" · "+r.status,stamp(r.stamp)+" · Aktionen "+r.actions);
      if(r.files.length)box.append(element("p",r.files.map(x=>x.path).join("\n")));
      box.append(action("Bericht lesen",async()=>readout("Bericht #"+r.id,(await read("report",{id:r.id})).text)));
      if(r.files.length&&r.status==="Geprüft")box.append(action("Gruppe zurücknehmen",()=>save("undo",{id:r.id})));
    }
    for(const r of b.history)$("wJournal").append(element("p",stamp(r.stamp)+(r.job?" · #"+r.job:"")+" · "+r.detail));
  }
  function revokeLesson(policyChanged){
    if($("demoActive").hidden||(!policyChanged&&!adminLesson))return false;
    endDemo();
    return true;
  }
  return {render,reset,revokeLesson,ownText};
};

window.workSight={
  types:[["inspect","Aufbau vergleichen"],["point","Zeigeziel finden"],["guide","Arbeitsschritt prüfen"],["wrong","Montage prüfen"],["missing","Fehlende Teile"],["after","Änderungen prüfen"],["show","Abweichung zeigen"],["document","Aufbau dokumentieren"]],
  orders:(s,level=2)=>(s.control?.available?s.control.orders:[]).filter(r=>r.spec.cap>=level&&["Bereit","Wartet","Prüfen"].includes(r.state)).map(r=>[r.id,"#"+r.id+" · "+r.spec.title]),
  report(canvas,answer){
    if(!answer||!canvas.width||canvas.width<2)return;
    const doc=document.createElement("canvas"),ctx=doc.getContext("2d"),w=1050;
    const h=Math.round(canvas.height*Math.min(1,(w-48)/canvas.width,900/canvas.height));
    const lines=answer.split("\n").flatMap(s=>s.match(/.{1,86}(?:\s|$)|.{1,86}/gu)||[""]);
    doc.width=w;doc.height=h+125+lines.length*25;
    ctx.fillStyle="#101924";ctx.fillRect(0,0,w,doc.height);
    ctx.font="bold 23px system-ui";ctx.fillStyle="#60e4ce";ctx.fillText("B1 HOME   /   Sichtprüfung   ·   "+new Date().toLocaleString("de-DE"),24,39);
    ctx.drawImage(canvas,24,64,h*canvas.width/canvas.height,h);
    ctx.font="18px system-ui";ctx.fillStyle="#eaf3ff";
    lines.forEach((s,i)=>ctx.fillText(s,24,h+99+i*25,w-48));
    doc.toBlob(blob=>{
      if(!blob)return;
      const link=document.createElement("a");link.download="B1-Sichtpruefung.png";
      link.href=URL.createObjectURL(blob);link.click();setTimeout(()=>URL.revokeObjectURL(link.href),4000);
    });
  },
  room(parent,orders,presets,send,alive){
    const panel=element("details"), select=element("select"), fixed=element("select"),question=element("select");
    const result=element("p"),canvas=element("canvas"), note=element("small","Nur für diese Kamera und drei Minuten. Bei „Aufbau vergleichen“ wird die gewählte Position angefahren.");
    for(const [label,s,opts] of [["Projektauftrag",select,orders],["Position",fixed,[["","Aktueller Ausschnitt"],...Object.entries(presets)]],["Prüfung",question,this.types]]){
      s.setAttribute("aria-label",label);for(const [k,v] of opts)s.add(new Option(v,k));
    }
    const start=actionButton("Freigeben",()=>send("workStart",{id:Number(select.value),preset:fixed.value}));
    const stop=actionButton("Beenden",()=>send("workStop"));
    const review=actionButton("Sichtprüfung starten",()=>send("workInspect",{op:question.value}));
    const save=actionButton("Bildbericht als PNG sichern",()=>this.report(canvas,result.textContent));
    const follow=element("input"),auto=element("label",undefined,"toggle");
    const pin=actionButton("Bildbericht anheften",()=>window.openPane("Sichtprüfung",result.textContent,canvas));
    auto.append(follow,"Schritt alle 18 s prüfen · maximal 9 Bilder je Freigabe");follow.type="checkbox";
    let next,count=0;
    function schedule(){
      clearTimeout(next);
      if(!follow.checked||!alive()||!select.disabled||count>=9)return;
      next=setTimeout(()=>{
        if(!alive()||!follow.checked||!select.disabled)return;
        send("workInspect",{op:"guide"});count++;schedule();
      },18000);
    }
    follow.onchange=schedule;
    panel.append(element("summary","Projekt am Arbeitsplatz prüfen"),note,select,fixed,start,stop,question,review,auto,canvas,result,save,pin);
    parent.append(panel);
    let version=0;
    function set(enabled){
      version++;select.disabled=fixed.disabled=start.hidden=enabled;
      stop.hidden=review.hidden=question.hidden=!enabled;
      clearTimeout(next);auto.hidden=!enabled;follow.checked=false;count=0;
      pin.hidden=save.hidden=canvas.hidden=true;canvas.width=canvas.height=1;
      result.textContent=enabled?"Bereit für eine Sichtprüfung.":"";
    }
    set(false);
    return async data=>{
      if(data.type==="workEnd")set(false);
      if(data.type==="workReady")set(true);
      if(data.type!=="workResult")return;
      const mark=version,img=new Image();img.src="data:image/jpeg;base64,"+data.image;
      await img.decode();if(mark!==version||!alive()||!select.disabled)return;
      canvas.width=img.width;canvas.height=img.height;
      const ctx=canvas.getContext("2d");ctx.drawImage(img,0,0);
      if(data.box){
        const [x,y,a,b]=data.box;ctx.strokeStyle="#ff9c40";ctx.lineWidth=5;ctx.strokeRect(x,y,a-x,b-y);
      }
      result.textContent=data.text;pin.hidden=save.hidden=canvas.hidden=false;
    };
  }
};
