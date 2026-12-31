"use strict";
window.companionUI=({ask,apply,bind,options,action,block,empty,val,time,fieldTime,focusEdit,reload})=>{
  const checked=id=>$(id).checked;
  const number=(id,defaultValue)=>Number(val(id)||defaultValue);
  const moment=t=>t?time(t):"Ohne Datum";
  const fill=(id,text)=>{$(id).textContent=text;};
  let plan=null,remote=null,zone=null;
  function showType(){
    const event=val("entryType")==="event";
    $("eventOptions").hidden=!event;
    $("timeBudget").hidden=!["task","decision"].includes(val("entryType"));
    $("repeatBox").hidden=!val("repeatMenu");
    $("customRepeat").disabled=val("repeatMenu")!=="custom";
    $("repeatEvery").disabled=$("repeatCount").disabled=!$("customRepeat").disabled;
  }
  $("repeatMenu").onchange=showType;
  function edit(item){
    zone=item.tz||"Europe/Berlin";
    $("allDay").checked=!!item.allDay;
    $("taskMinutes").value=item.minutes||30;
    $("repeatMenu").value=item.repeat?"custom":"";
    $("customRepeat").value=item.repeat||"";
    $("repeatSkip").value=(item.exclude||[]).map(t=>fieldTime(t).slice(0,10)).join("\n");
    $("repeatEvery").value=$("repeatCount").value="";
    showType();
  }
  function enrich(item){
    if(["task","decision"].includes(item.kind))item.minutes=number("taskMinutes",30);
    if(item.kind!=="event")return;
    item.allDay=checked("allDay");
    item.tz=item.allDay?"Europe/Berlin":zone;
    if(item.allDay){
      if(!item.due||!item.end)throw new Error("Beginn und ersten freien Tag wählen.");
      item.due=item.due.slice(0,10)+"T00:00";item.end=item.end.slice(0,10)+"T00:00";
    }
    const freq=val("repeatMenu");
    if(freq){
      item.repeat=freq==="custom"?val("customRepeat").trim().toUpperCase():
        "FREQ="+freq+";INTERVAL="+number("repeatEvery",1)+(val("repeatCount")?";COUNT="+val("repeatCount"):"");
      if(!item.repeat)throw new Error("Kalenderregel angeben.");
      item.skipDates=val("repeatSkip").split("\n").map(v=>v.trim()).filter(Boolean);
    }
  }
  function clearDay(){
    plan=null;empty("dayBlocks","daySummary");$("bookFocus").hidden=true;$("autoFocus").checked=false;
  }
  const hourFields={start:"dayStart",stop:"dayStop",buffer:"dayBuffer",weekend:"dayWeekend",warn:"dayWarn",refresh:"dayRefresh"};
  const hourNames={start:"Beginn",stop:"Ende",buffer:"Puffer",weekend:"Wochenende",warn:"Fristwarnung",refresh:"KI-Plan"};
  const conflicts=element("div");
  conflicts.setAttribute("role","status");
  const setupHours=element("small","Arbeitszeiten mit lokalem Anmeldecode einrichten. Die Rechte für Kalender und Aufgaben bleiben unverändert. Fristwarnung und KI-Plan müssen ausgeschaltet sein.");
  setupHours.hidden=true;
  $("saveHours").parentElement.after(setupHours,conflicts);
  let hours=null,hoursRev=null;
  function hourValue(key){
    const input=$(hourFields[key]);
    return input.type==="checkbox"?input.checked:input.valueAsNumber;
  }
  function setHour(key,value){
    const input=$(hourFields[key]);
    if(input.type==="checkbox")input.checked=value;
    else input.value=value;
  }
  const hoursDirty=()=>!!hours&&Object.keys(hourFields).some(key=>hourValue(key)!==hours[key]);
  function syncHours(info){
    conflicts.replaceChildren();
    hoursRev=info.hoursRev;
    const saved=info.hours;
    if(!hours)Object.keys(hourFields).forEach(key=>setHour(key,saved[key]));
    else for(const [key,name] of Object.entries(hourNames)){
      const local=hourValue(key);
      if(local===hours[key])setHour(key,saved[key]);
      else if(saved[key]!==hours[key]&&local!==saved[key]){
        const show=v=>typeof v==="boolean"?(v?"an":"aus"):v;
        const box=block(conflicts,name+" wurde auch anderweitig geändert","Gespeichert · "+show(saved[key]));
        const resolve=useSaved=>{
          if(useSaved)setHour(key,saved[key]);
          hours[key]=saved[key];
          box.remove();
          $("saveHours").disabled=!!conflicts.childElementCount;
          $(hourFields[key]).focus();
        };
        box.append(action("Gespeicherten Wert übernehmen",()=>resolve(true)),
          action("Eigene Eingabe behalten",()=>resolve(false)));
        continue;
      }
      hours[key]=saved[key];
    }
    hours??={...saved};
    $("saveHours").disabled=!!conflicts.childElementCount;
  }
  bind("saveHours",async()=>{
    const settings={};
    for(const [key,id] of Object.entries(hourFields)){
      settings[key]=hourValue(key);
      if(!Number.isInteger(settings[key])&&typeof settings[key]!=="boolean")
        throw Object.assign(new Error("Bitte eine ganze Zahl eintragen."),{field:$(id)});
    }
    try{return await apply("workHours",{settings,hoursRev});}
    catch(e){
      if(e.reason==="cardChanged"){
        await reload();
        e.message="Arbeitszeiten wurden geändert. Bitte die aktualisierten Werte prüfen.";
      }
      throw e;
    }
  });
  async function day(ai){
    clearDay();
    plan=await ask("dayPlan",{ai});
    fill("daySummary",plan.text);
    plan.blocks.forEach((b,index)=>{
      const label=element("label",undefined,"toggle");
      const check=element("input");check.type="checkbox";check.value=index;
      check.disabled=!b.bookable;
      const delay=b.late?" · "+b.late+" Min. nach Frist · nur mit Bestätigung":"";
      label.append(check,moment(b.due)+" · "+b.title+delay+(b.bookable?"":" · bereits verknüpft, nur Vorschlag"));
      $("dayBlocks").append(label);
    });
    for(const pending of plan.progress||[]){
      const {id,rev,event}=pending;
      const box=block($("dayBlocks"),pending.title+" · Fokus bis "+moment(event.end),
        "Restaufwand offen · bisher "+pending.minutes+" Min. · Kalenderzeit wird nicht gutgeschrieben.");
      const label=element("label","Rest in Minuten"),input=element("input");
      input.type="number";input.min="5";input.max="480";input.required=true;
      label.append(input);
      const report=async state=>{
        if(state==="remaining"&&!input.checkValidity())
          throw Object.assign(new Error("Bitte 5 bis 480 Minuten Rest eintragen."),{field:input});
        const item=(await ask("detail",{id})).item;
        item.done=state==="done";
        if(state==="remaining")item.minutes=input.valueAsNumber;
        return apply("card",{id,rev,item,focusReport:{id:event.id,rev:event.rev,state}});
      };
      box.append(label,action("Rest übernehmen",()=>report("remaining")),
        action("Block ausgefallen",()=>report("missed")),action("Aufgabe erledigt",()=>report("done")));
    }
    $("bookFocus").hidden=!plan.blocks.some(b=>b.bookable);
  }
  bind("planDay",()=>day(false));bind("aiDay",()=>day(true));
  bind("riskList",async()=>{clearDay();fill("daySummary",(await ask("risks")).text);});
  bind("bookDay",async()=>{
    const indices=Array.from($("dayBlocks").querySelectorAll(":checked"),c=>Number(c.value));
    if(!plan||!indices.length)throw new Error("Bitte zuerst Blöcke auswählen.");
    const auto=checked("autoFocus");$("autoFocus").checked=false;
    if(auto&&indices.some(i=>plan.blocks[i].late))throw new Error("Verspätete Blöcke brauchen eine Bestätigung. Bitte erneut mit Vorschau wählen.");
    return apply("reserve",{indices,snapshot:plan.snapshot,auto});
  });
  async function prepare(id,due){
    empty("meetingOutput");
    const result=await ask("meeting",{id,due,term:val("meetingTerm"),ai:checked("meetingAI")});
    $("schedulePanel").open=true;
    fill("meetingOutput",result.text);$("meetingOutput").scrollIntoView({block:"nearest"});
  }
  bind("showCalendar",async()=>{
    const r=await ask("events",{start:val("calStart"),days:number("calDays",30)});
    empty("calendarRows");
    for(const c of r.events){
      const box=block($("calendarRows"),c.title,time(c.due)+" – "+time(c.end));
      box.append(action("Vorbereiten",()=>prepare(c.id,c.due)),
        action("Termin oder Serie bearbeiten",async()=>focusEdit((await ask("detail",{id:c.id})).item)));
    }
    return r.text;
  });
  bind("freeSlots",async()=>{
    const r=await ask("slots",{minutes:number("slotMinutes",45)});
    empty("calendarRows");
    if(!r.slots.length)fill("calendarRows","Kein passendes Zeitfenster in den nächsten 15 Tagen.");
    for(const slot of r.slots){
      block($("calendarRows"),time(slot.due)+" – "+time(slot.end)).append(action("Termin entwerfen",()=>
        focusEdit({kind:"event",due:slot.due,end:slot.end})));
    }
    return r.text;
  });
  bind("scanDav",async()=>{
    empty("davChanges","davInfo");remote=null;
    return apply("davScan",{},r=>{
      remote=r.snapshot;fill("davInfo",r.text);
      if(r.batch)$("davChanges").append(action(r.batch+" konfliktfreie Übernahmen prüfen",async()=>{
        const msg=await apply("davBatch",{snapshot:remote});
        if(msg!=="Verworfen."){remote=null;empty("davChanges");fill("davInfo",msg);}
        return msg;
      }));
      for(const row of r.rows){
        const box=block($("davChanges"),row.status+" · "+row.title,
          (row.card?"#"+row.card+"  ":"")+(row.server!==row.title?row.server:""));
        for(const [choice,label] of Object.entries(row.choices)){
          box.append(action(label,async()=>{
            const msg=await apply("davApply",{snapshot:remote,index:row.index,choice});
            if(msg!=="Verworfen."){remote=null;empty("davChanges");fill("davInfo",msg);}
            return msg;
          }));
        }
      }
    });
  });
  bind("getFolders",async()=>{
    const r=await ask("options");
    options("imapFolder",Object.keys(r.folders||{}).map(f=>[f,f]));
    if(!val("imapFolder"))return "Kein freigegebenes Mailkonto für dieses Projekt.";
  });
  bind("importFolder",async()=>{
    if(!val("imapFolder"))throw new Error("Zuerst einen freigegebenen Ordner laden.");
    fill("archiveInfo",await apply("archive",{folder:val("imapFolder"),limit:number("imapLimit",250)}));
  });
  bind("resetCursor",async()=>{
    if(!val("imapFolder"))throw new Error("Zuerst einen freigegebenen Ordner laden.");
    fill("archiveInfo",await apply("resetCursor",{folder:val("imapFolder")}));
  });
  bind("importBatch",async()=>{
    const files=[...$("emlBatch").files];
    if(!files.length||files.length>100||files.some(f=>!f.name.toLowerCase().endsWith(".eml"))||
       files.reduce((total,f)=>total+f.size,0)>8*1024*1024)
      throw new Error("Bitte bis zu 100 EML-Dateien mit insgesamt höchstens 8 MiB auswählen.");
    const blobs=await Promise.all(files.map(f=>new Promise((resolve,reject)=>{
      const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(",")[1]);
      reader.onerror=()=>reject(reader.error);reader.readAsDataURL(f);
    })));
    $("emlBatch").value="";
    fill("archiveInfo",await apply("importMail",{files:blobs}));
  });
  bind("clearArchive",()=>apply("clearArchive"));
  bind("searchLetters",async()=>{
    empty("letterResults","letterText");
    const r=await ask("letters",{term:val("mailQuery")});
    fill("archiveInfo",r.hits.length+" Treffer angezeigt · "+(r.semantic?"Volltext und lokale Vektoren":"Volltext / letzte Nachrichten"));
    for(const c of r.hits){
      const box=block($("letterResults"),"#"+c.id+" · "+c.title,[c.sender,moment(c.stamp),c.excerpt].join("\n"));
      box.append(action("Text öffnen",async()=>{
        const item=await ask("letter",{id:c.id});fill("letterText",item.body);
        $("letterText").scrollIntoView({block:"nearest"});
      }),action("Aufgaben suchen",()=>extract({letter:c.id})),
      action("Antwort entwerfen",()=>focusEdit({kind:"draft",title:("Re: "+c.title).slice(0,180),contact:c.sender})));
      if(!c.card)box.append(action("Löschen",()=>apply("eraseLetter",{id:c.id})));
    }
  });
  function leads(result,params){
    empty("leadRows");$("capturePanel").open=true;
    const source=!params?"Mailarchiv":params.letter?result.origin:params.doc?"Dokument · "+result.origin:"Eigener Text";
    const count=result.suggestions.length;
    const label=element("p",source+" · "+count+(count===1?" offener Vorschlag":" offene Vorschläge")+
        (!params?" · bis zu 100 Fundstellen angezeigt":""));
    label.setAttribute("role","status");
    $("leadRows").append(label);
    for(const row of [...result.suggestions,...(result.linked||[])]){
      const ref=row.id?"Mail #"+row.id+" · "+row.title:result.origin;
      const status=row.card?"Bereits übernommen · #"+row.card:"";
      const box=block($("leadRows"),row.phrase,[status,ref,moment(row.due),row.timing].filter(Boolean).join(" · "));
      if(row.card)box.append(action("Eintrag öffnen",async()=>focusEdit((await ask("detail",{id:row.card})).item)));
      const leadRef=row.id?{letter:row.id,phrase:row.phrase,copyOf:row.card||0}:null;
      box.append(action(row.card?"Weitere Kopie entwerfen":"Als Entwurf öffnen",()=>focusEdit({
        kind:row.kind,title:row.phrase.replace(/\s+/g," ").slice(0,180),due:row.due,body:ref+"\n"+row.phrase,leadRef})));
      if(row.cached)box.append(action("Ausblenden",()=>apply("dismissLead",{id:row.id,phrase:row.phrase})));
    }
    for(const hint of result.review||[]){
      const box=block($("leadRows"),hint.status+" · kein neuer Entwurf",hint.phrase);
      for(const id of hint.matches)
        box.append(action("Bestehenden Eintrag #"+id+" prüfen",async()=>focusEdit((await ask("detail",{id})).item)));
    }
    $("leadRows").scrollIntoView({block:"nearest"});
    return result.text;
  }
  let sourceVersion=0;
  function selectSource(){
    ++sourceVersion;
    empty("leadRows");
    const doc=!!val("captureDoc");
    $("captureBody").disabled=doc;
    fill("captureSource",doc?"Nur das ausgewählte Dokument wird durchsucht. Dein Text bleibt beim Wechsel zu „Eigenen Text nutzen“ erhalten.":
      "Nur der eigene Text wird durchsucht.");
  }
  $("captureDoc").onchange=selectSource;
  $("captureBody").oninput=selectSource;
  async function extract(params){
    const version=sourceVersion;
    const result=params?await ask("extract",{ai:checked("captureAI"),...params}):await ask("commitments");
    if(version===sourceVersion)return leads(result,params);
  }
  bind("extractTasks",()=>{
    if(val("captureDoc"))return extract({doc:Number(val("captureDoc"))});
    if(!val("captureBody").trim())
      throw Object.assign(new Error("Bitte eigenen Text eingeben oder ein Dokument wählen."),{field:$("captureBody")});
    return extract({body:val("captureBody")});
  });
  bind("getCommitments",()=>extract());
  function homeControls(){
    const domain=val("entity").split(".")[0];
    const states=[["read","Status"]];
    if(["light","fan","input_boolean","switch"].includes(domain))states.push(["on","Einschalten"],["off","Ausschalten"]);
    if(["light","fan"].includes(domain))states.push(["level",domain==="light"?"Helligkeit":"Drehzahl"]);
    options("homeState",states);$("levelLabel").hidden=val("homeState")!=="level";
  }
  $("entity").onchange=()=>{$("homeState").value="read";homeControls();};
  $("homeState").onchange=homeControls;
  bind("homeOverview",()=>apply("homeStatus"));
  function reset(){
    remote=null;zone="Europe/Berlin";
    setupHours.hidden=true;
    hours=hoursRev=null;conflicts.replaceChildren();
    clearDay();
    empty("calendarRows","meetingOutput","davInfo","davChanges","letterText","letterResults","archiveInfo",
          "archiveStatus","leadRows","imapFolder","captureDoc");
    selectSource();
    fill("getCommitments","Erkannte Zusagen aus E-Mails");
  }
  function render(s){
    const data=s.organizer,info=data.assistant,stats=info.archive;
    syncHours(info);
    clearDay();
    empty("leadRows","letterResults","letterText","calendarRows","meetingOutput","davChanges","davInfo");
    $("davSection").hidden=$("imapSection").hidden=!data.connect;
    const limits=s.policy.tools;
    const setup=!!s.deviceSetup&&(s.policy.level===4||s.deviceAdmin?.system)&&
      Math.min(s.policy.level,limits.calendar,limits.tasks,limits.rules)<2;
    setupHours.hidden=!setup;
    for(const id of ["dayWarn","dayRefresh"])
      $(id).disabled=(!s.automation||setup)&&!$(id).checked;
    const messages=stats.count===1?"Nachricht":"Nachrichten";
    const parts=stats.parts===1?"Textabschnitt":"Textabschnitten";
    fill("archiveStatus",stats.count+" "+messages+" · "+stats.embedded+" von "+stats.parts+" "+parts+" mit Vektor");
    fill("getCommitments","Erkannte Zusagen aus E-Mails · "+info.leads+" offen");
    options("captureDoc",[["","Eigenen Text nutzen"],...s.docs.map(d=>[d.id,d.name])]);
    selectSource();
  }
  return {render,reset,edit,enrich,showType,prepare,homeControls,hoursDirty};
};
