
"use strict";
window.jarvisUI=({draftField,panel,levels,sendAction,confirmAction,action,bind,options,block,download,reload,val,empty,show,run,openModel})=>{
  const labels={task:"Aufgabe",event:"Termin",decision:"Entscheidung",draft:"E-Mail-Entwurf",inbox:"Posteingang"};
  const names={eyePage:"PDF-Seite",eyeFrame:"Bildvorschau",eyeSee:"Bildanalyse",eyeGuide:"Bildhinweis",eyeWatch:"Bildschirmfreigabe",
    eyeSample:"Zustandsprüfung",eyePad:"Testdesktop",eyeSteps:"Visueller Prüflauf",eyeFind:"Bildersuche",eyeOpen:"Bild öffnen",
    eyeSave:"Bild speichern",eyeForget:"Bild löschen",eyeRate:"Visueller Skill",eyeUndo:"Bewertung zurücknehmen",workHours:"Arbeitszeiten",events:"Kalender",reserve:"Fokuszeiten",dayPlan:"Tagesplan",slots:"Freie Zeiten",
    meeting:"Terminvorbereitung",risks:"Fristen",archive:"IMAP-Archiv",resetCursor:"Abrufstand zurücksetzen",letters:"Mailsuche",letter:"Mailtext",commitments:"Zusagen",
    dismissLead:"Vorschlag ausblenden",extract:"Aufgaben erkennen",importMail:"Archivimport",eraseLetter:"Archivnachricht löschen",
    clearArchive:"Archiv leeren",davScan:"Kalendervergleich",davBatch:"Kalenderimport",davApply:"Kalenderabgleich",homeStatus:"Gerätestatus",flow:"Ablauf",suggest:"Vorschlag",virtual:"Desktop",interactive:"Interaktion",designPart:"Baugruppe",delegate:"Entwicklung",acceptCode:"Codeentwurf",multiPR:"Mehrdateien-PR",history:"Protokoll",reviewResult:"Lokale Prüfung",result:"Rückgabe",card:"Eintrag",detail:"Eintrag anzeigen",purge:"Löschen",summary:"Übersicht",export:"Export",
    eml:"E-Mail",ics:"Kalender",morning:"Tagesplan",deliver:"Versand",fetch:"Abruf",light:"Home Assistant",
    host:"Terminal",part:"Maße",loadSource:"Quelltext",office:"Office",cad:"CAD",git:"Git",pr:"GitHub",
    revert:"Rücknahme",fill:"Formular",page:"Browser",diagnose:"Linux",review:"Codeprüfung",draft:"Mail formulieren",
    move:"Verschieben",getFile:"Download",findFiles:"Dateisuche",options:"Verbindungen"};
  let data=null,editing=null,nav=null,cursor=0;
  const time=t=>new Date(t*1000).toLocaleString("de-DE",{timeZone:"Europe/Berlin",dateStyle:"medium",timeStyle:"short"});
  const fieldTime=t=>t?new Date(t*1000).toLocaleString("sv-SE",{timeZone:"Europe/Berlin"}).slice(0,16).replace(" ","T"):"";
  for(const id of ["orgCap","appCap","flowCap"]){
    options(id,[2,0,1,3,4].map(k=>[k,levels[k]]));
  }
  async function ask(kind,params={}){
    const cap=Number(val(!$("flows").hidden?"flowCap":$("personal").hidden?"appCap":"orgCap"));
    return await sendAction("operate",{kind,cap,...params});
  }
  async function apply(kind,params={},done=null){
    const section=panel.dataset.section;
    let out=await ask(kind,params);
    if(out.token){
      $("stepUp").hidden=!out.sensitive;
      $("extraCode").value="";
      let ok,code;
      try{
        ok=await confirmAction(out.preview);
        code=val("extraCode");
      }finally{$("stepUp").hidden=true;$("extraCode").value="";}
      if(!ok||!panel.open){
        if(panel.open)await sendAction("discard");
        return "Verworfen.";
      }
      out=await sendAction("confirm",{token:out.token,code});
    }
    try{await reload();}
    catch(e){
      if(kind==="card"&&e.name!=="AbortError"){
        e.reason="confirmationUnknown";
        e.message="Änderung bestätigt. Bitte den gespeicherten Stand aktualisieren.";
      }
      throw e;
    }
    if(!panel.open)return;
    if(done)done(out);
    if(!$("apps").hidden)$("appOutput").textContent=out.text;
    if(section===panel.dataset.section&&out.modelPath&&
       (kind==="cad"&&section==="apps"||kind==="flow"&&section==="flows")&&openModel(out.modelPath)){
      if(kind==="cad")return "";
    }
    return out.text;
  }
  const officeBody=draftField("officeBody"),officeTitle=draftField("officeTitle");
  const flow=window.flowUI({ask,apply,bind,options,action,block,empty,val,show,run,reload,
    officeSource:officeBody.transfer
  });
  const saveDownload=out=>download(out.filename,Uint8Array.from(atob(out.data),c=>c.charCodeAt(0)));
  const pro=window.companionUI({ask,apply,bind,options,action,block,empty,val,time,fieldTime,focusEdit,reload});
  const syncType=()=>{
    pro.showType();
    $("entryFinish").hidden=val("entryType")!=="event";
    $("draftCard").hidden=val("entryType")!=="draft";
  };
  let cardDirty=false,cardVersion=0,creation="",uncertain=false,leadRef=null;
  function cardInput(){cardDirty=true;cardVersion++;}
  $("agendaEdit").addEventListener("input",cardInput);
  function edit(item={}){
    creation="";uncertain=false;
    empty("cardReceipt");
    cardVersion++;
    $("compareCard").hidden=true;
    missingMode(false);
    empty("entryLinks");
    cardDirty=false;
    pro.edit(item);
    editing=item.id?item:null;
    leadRef=item.leadRef||null;
    $("entryType").disabled=!!editing||!!leadRef;
    $("entryLabel").textContent=editing?"Eintrag #"+item.id+" bearbeiten":"Neuer Eintrag";
    for(const [key,value] of Object.entries({Title:item.title,Type:item.kind||"task",Priority:item.priority||2,
      Due:fieldTime(item.due),End:fieldTime(item.end),Lead:item.lead??15,Place:item.place,Contact:item.contact,
      Body:item.body,Parent:item.parent||0}))$("entry"+key).value=value??"";
    syncType();
  }
  async function focusEdit(item,after){
    const version=cardVersion;
    if(cardDirty&&!await confirmAction("Offenen Kartenentwurf verwerfen und wechseln?\nMit Abbrechen bleiben alle Eingaben erhalten."))return;
    if(!panel.open||version!==cardVersion)return;
    edit(item);
    $("agendaEdit").open=true;
    $("entryTitle").focus();
    after?.();
  }
  $("entryType").onchange=syncType;
  bind("newCard",()=>focusEdit());
  bind("clearCard",()=>edit());
  bind("dayAdd",()=>{
    const day=$("dayAdd").dataset.date;
    return focusEdit({kind:"event"},()=>{
      $("entryDue").value=day+"T09:00";
      $("entryEnd").value=day+"T10:00";
    });
  });
  function missingMode(on){
    $("copyMissingCard").hidden=!on;
    $("storeCard").hidden=on;
    $("clearCard").textContent=on?"Entwurf verwerfen":"Zurücksetzen";
  }
  function cardConflict(e,draft){
    if(!draft||draft!==editing)return;
    if(e.reason==="cardMissing"){
      $("compareCard").hidden=true;
      missingMode(true);
      e.field=$("copyMissingCard");
    }else if(e.reason==="cardChanged"){
      $("compareCard").hidden=false;
      e.field=$("compareCard");
    }
  }
  bind("copyMissingCard",()=>{
    editing=null;
    $("entryType").disabled=false;
    $("entryLabel").textContent="Neuer Eintrag";
    $("entryParent").value="0";
    missingMode(false);
    cardInput();
    $("entryTitle").focus();
    return "Neuer Entwurf ohne Verknüpfung. Angaben und Bezug vor dem Speichern prüfen.";
  });
  bind("compareCard",async()=>{
    const draft=editing;
    if(!draft)return;
    let current;
    try{current=await ask("detail",{id:draft.id});}
    catch(e){cardConflict(e,draft);throw e;}
    if(editing!==draft)return;
    const note="Deinen Entwurf für eine neue Prüfung behalten? Die Bestätigung speichert noch nichts. "+
      "Prüfe vor dem Speichern alle Felder, da dein Entwurf die gespeicherte Fassung ersetzt.\n\nAktueller Stand\n"+current.text;
    if(await confirmAction(note)&&panel.open&&editing===draft){
      editing=current.item;
      $("compareCard").hidden=true;
      return "Entwurf erhalten. Nach dem Vergleich erneut „Speichern prüfen“ wählen.";
    }
  });
  async function reconcileCard(){
    const key=creation;
    try{await reload();}
    catch(e){
      if(e.name!=="AbortError")e.message="Speicherstatus unklar. „Speichern prüfen“ gleicht zuerst die Karte ab.";
      throw e;
    }
    if(!panel.open||creation!==key)return;
    uncertain=false;
    const saved=data.cards.find(row=>row.creation===key);
    const report=message=>{$("cardReceipt").textContent=message;return message;};
    if(!saved)return report("Im aktualisierten Bestand fehlt diese Karte. Den Entwurf bei Bedarf erneut prüfen.");
    creation="";
    const message="Karte #"+saved.id+" ist bereits gespeichert. ";
    if(val("entryType")!==saved.kind)return report(message+"Die neue Eingabe bleibt als eigener Entwurf erhalten.");
    // Keep typed fields. A concurrent change must be compared before using its revision.
    leadRef=null;
    editing={...saved,rev:""};
    $("entryType").disabled=true;
    $("entryLabel").textContent="Eintrag #"+saved.id+" bearbeiten";
    $("compareCard").hidden=false;
    $("compareCard").focus();
    return report(message+"Zum Weiterbearbeiten den aktuellen Stand vergleichen.");
  }
  bind("storeCard",async()=>{
    if(uncertain)return reconcileCard();
    const item={kind:val("entryType"),title:val("entryTitle"),body:val("entryBody"),due:val("entryDue"),
      end:val("entryType")==="event"?val("entryEnd"):"",lead:Number(val("entryLead")||15),
      parent:Number(val("entryParent")),priority:Number(val("entryPriority")),place:val("entryPlace"),
      contact:val("entryContact"),done:editing?.done||false};
    const originalTimes=editing&&item.due===fieldTime(editing.due)&&item.end===fieldTime(editing.end);
    if(!originalTimes&&item.end&&item.due&&item.end<=item.due)
      throw Object.assign(new Error("Das Terminende muss nach dem Beginn liegen."),{field:$("entryEnd")});
    pro.enrich(item);
    const draft=editing,version=cardVersion;
    let msg;
    if(!draft&&!creation){
      creation=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    }
    try{msg=await apply("card",{id:draft?.id||0,rev:draft?.rev,item,...(!draft?{creation}:{}),...(!draft&&leadRef?{leadRef}:{})});}
    catch(e){
      if(!draft&&creation&&panel.open&&["confirmationUnknown","cardChanged"].includes(e.reason)){
        uncertain=true;
        return reconcileCard();
      }
      if(draft&&e.reason==="confirmationUnknown"){
        $("compareCard").hidden=false;
        e.field=$("compareCard");
      }
      cardConflict(e,draft);
      throw e;
    }
    if(msg!=="Verworfen."&&panel.open){
      creation="";
      if(version!==cardVersion)return msg+" · Neuere Eingaben bleiben im Entwurf.";
      edit();$("agendaEdit").open=false;
    }
    return msg;
  });
  bind("draftCard",async()=>{
    const r=await ask("draft",{body:val("entryBody")});
    $("entryBody").value=r.text;
    cardInput();
    return "Lokaler Vorschlag. Empfänger und Inhalt bitte prüfen.";
  });
  const agendaText=text=>{$("agendaText").textContent=text;$("agendaText").scrollIntoView({block:"nearest"});};
  bind("today",async()=>agendaText((await ask("summary")).text));
  bind("scheduleDay",()=>{
    if(!val("morningTime"))throw new Error("Uhrzeit auswählen.");
    return apply("morning",{clock:val("morningTime"),workflow:$("dailyFile").checked});
  });
  bind("stopDay",()=>apply("morning",{clock:"",workflow:false}));
  bind("loadCard",async()=>{
    const f=$("agendaImport").files[0];
    if(!f||f.size>1048576||!/\.(ics|eml)$/i.test(f.name))throw new Error("ICS oder EML bis 1 MiB auswählen.");
    if(/\.ics$/i.test(f.name)&&f.size>512000)throw new Error("ICS-Datei bis 512.000 Byte auswählen.");
    const url=await new Promise((resolve,reject)=>{
      const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.readAsDataURL(f);
    });
    $("agendaImport").value="";
    return await apply(f.name.slice(-3).toLowerCase(),{data:url.split(",")[1]});
  });
  bind("receiveMail",()=>apply("fetch"));
  async function changeListed(kind,params){
    try{return await apply(kind,params);}
    catch(e){
      if(e.reason==="cardLinked"||e.reason==="cardChanged"){
        await reload();
        if(!panel.open)return;
        if(e.reason==="cardLinked"){
          const box=block($("entryLinks"),"Verknüpft mit #"+params.id+" · alle Filter");
          for(const c of data.cards.filter(c=>c.parent===params.id)){
            box.append(action(labels[c.kind]+" #"+c.id+" · "+c.title,async()=>{
              await focusEdit((await ask("detail",{id:c.id})).item,()=>$("entryParent").focus());
            }));
          }
          e.field=box.querySelector("button");
        }
      }
      throw e;
    }
  }
  function list(selection){
    empty("agendaList");
    const filter=val("agendaFilter"),needle=val("entrySearch").toLowerCase();
    const rows=data.cards.filter(c=>c.title.toLowerCase().includes(needle)&&
      (filter==="closed"?c.done:!c.done&&(!filter||c.kind===filter)));
    if(filter==="event")rows.sort((a,b)=>a.due-b.due);
    if(!rows.length)$("agendaList").append(element("small","Keine passenden Einträge."));
    for(const c of rows){
      const {id,rev,kind}=c, box=block($("agendaList"),"#"+id+"  "+c.title,[labels[kind],
        c.finished?"Serie beendet":c.due?time(c.due):"",c.repeat?"Serie":"",c.minutes?c.minutes+" Min.":"",c.priority===3?"Hoch":"",c.contact,c.place,c.parent?"→ #"+c.parent:""].filter(Boolean).join(" · "));
      const row=element("div",undefined,"row");
      box.dataset.entry=String(id);
      const detail=()=>ask("detail",{id});
      row.append(action("Anzeigen",async()=>agendaText((await detail()).text)));
      if(kind!=="inbox")row.append(action("Bearbeiten",async()=>focusEdit((await detail()).item)));
      else row.append(action("Antwort entwerfen",()=>focusEdit({kind:"draft",title:"Re: "+c.title,contact:c.contact,parent:id})));
      if(kind==="event")row.append(action("Vorbereiten",async()=>agendaText((await ask("summary",{mode:"vorbereiten",id})).text)),
        action("Mit Projektwissen",()=>pro.prepare(id,c.due)));
      if(kind==="event")row.append(action("ICS",async()=>{
        const notice="ICS-Datei herunterladen?\nEnthalten sind Titel, Beginn und Ende, Ganztägigkeit, Ort, Notizen, Serie und Ausnahmen. Prüfe die Notizen auf persönliche Angaben.\n"+
          "Kontaktfeld, Priorität, Erinnerung, Verknüpfungen und Erledigt-Status fehlen. Beim ICS-Import setzt B1 Priorität 2 und 15 Minuten Vorlauf. Für eine Kopie im Projekt wähle „Als Vorlage“.";
        if(await confirmAction(notice)&&panel.open)saveDownload(await ask("export",{id}));
      }),action("Als Vorlage",async()=>{
        const {item}=await detail();
        await focusEdit({...item,id:0,parent:0,done:false});
      }));
      if(kind==="draft")row.append(action("EML",async()=>saveDownload(await ask("export",{id}))));
      if(kind==="draft"&&data.connect&&!c.done)row.append(action("Versand prüfen",()=>apply("deliver",{id,rev})));
      const release=[];
      for(const slot of c.focusOptions||[]){
        const label=element("label",undefined,"toggle"),choice=element("input");
        choice.type="checkbox";
        label.append(choice,"Beim Abschluss freigeben · Fokus #"+slot.id+" · "+time(slot.due)+
          " · "+((slot.end-slot.due)/60)+" Min. · sonst behalten");
        release.push({choice,slot});
        box.append(label);
      }
      if(c.repeat&&!c.done){
        const changeOccurrence=async(due,done)=>{
          const item=(await detail()).item;
          return changeListed("card",{id,rev,item,occurrence:{due,done}});
        };
        const target=selection?.occurrence;
        if(target?.id===id&&target.rev===rev){
          const button=action("Nur diesen Termin erledigen · "+time(target.due),()=>changeOccurrence(target.due,true));
          button.dataset.occurrence=String(target.due);
          row.append(button);
        }
        if(c.completed?.length){
          const select=element("select");
          select.setAttribute("aria-label","Einzeln erledigte Termine");
          for(const due of c.completed)select.add(new Option(time(due),due));
          row.append(select,action("Diesen Termin wieder öffnen",()=>changeOccurrence(Number(select.value),false)));
        }
      }
      const closeLabel=c.repeat?(c.done?"Gesamte Serie wieder öffnen":"Gesamte Serie abschließen"):(c.done?"Öffnen":"Erledigt");
      row.append(action(closeLabel,async()=>{
        const item=(await detail()).item;
        const releaseFocus=release.filter(r=>r.choice.checked).map(({slot})=>({id:slot.id,rev:slot.rev}));
        return await changeListed("card",{id,rev,item:{...item,done:!c.done},releaseFocus});
      }),action("Löschen",async()=>{
        const result=await changeListed("purge",{id,rev});
        if(result!=="Verworfen."){
          empty("agendaText");
          if(editing?.id===id){
            if(cardDirty)missingMode(true);
            else edit();
          }
        }
        return result;
      }));
      box.append(row);
    }
  }
  $("agendaFilter").onchange=list;
  $("entrySearch").oninput=list;
  const path=()=>val("appPath");
  const showApp=result=>{$("appOutput").textContent=result.text;$("appOutput").scrollIntoView({block:"nearest"});};
  const produce=(kind,params)=>{
    if(!val("productName").trim())
      throw Object.assign(new Error("Bitte einen neuen Dateinamen ohne Endung angeben."),{field:$("productName")});
    const auto=$("instant").checked;
    $("instant").checked=false;
    return apply(kind,{...params,auto,name:val("productName")},()=>{
      // Only the confirmed body was saved. Newer edits can still be pending.
      if(kind==="office"){savedOffice=params.body;savedOfficeTitle=params.title;}
      if(kind==="git")savedGit=params.body;
    });
  };
  bind("productDownload",async()=>saveDownload(await ask("getFile",{path:path()})));
  bind("pathSearch",async()=>{
    const r=await ask("findFiles",{term:val("pathFilter")});
    invalidateSource();
    options("appPath",[["","Datei auswählen"],...r.paths.map(x=>[x,x])]);
    if(r.count===1){
      $("appPath").value=r.paths[0];
      $("appPath").dispatchEvent(new Event("change"));
    }
    showApp(r);
  });
  bind("moveFile",()=>apply("move",{path:path(),dest:val("newPath")}));
  bind("makeDocument",()=>produce("office",{format:val("officeType"),pdf:$("officePDF").checked,
    title:val("officeTitle"),body:val("officeBody"),path:$("officeAdd").checked?path():""}));
  $("shape").onchange=()=>{$("cadDepth").disabled=val("shape")==="ring";};
  bind("loadPart",async()=>{
    const dims=await ask("part",{path:path()});
    $("shape").value=dims.shape;$("shape").onchange();
    $("cadWidth").value=dims.width;$("cadHeight").value=dims.height;
    $("cadDepth").value=dims.depth;$("cadBore").value=dims.hole;
    return "Maße geladen. Original bleibt erhalten.";
  });
  bind("makePart",()=>produce("cad",{format:val("cadType"),shape:val("shape"),width:Number(val("cadWidth")),
    depth:Number(val(val("shape")==="ring"?"cadWidth":"cadDepth")),height:Number(val("cadHeight")),hole:Number(val("cadBore"))}));
  let localSource=null,sourceRevision=0,sourceText="",savedOffice="",savedOfficeTitle="",savedGit=null;
  let sourceLoaded=false;
  // Only restore text entered into an empty buffer in this project. A loaded
  // document (including its edits) belongs to its original authorization.
  function drafts(){
    const source=!sourceLoaded&&val("newSource")!==savedGit?val("newSource"):"";
    const title=val("officeTitle")!==savedOfficeTitle?val("officeTitle"):"";
    const body=!officeBody.loaded()&&val("officeBody")!==savedOffice?val("officeBody"):"";
    const office=title||body;
    if(!source&&!office)return null;
    return {source,office:office?{title,body,
      format:val("officeType"),pdf:$("officePDF").checked}:null};
  }
  function restoreDrafts({source,office}){
    if(source)$("newSource").value=source;
    if(office){
      $("officeTitle").value=office.title;
      $("officeBody").value=office.body;
      $("officeType").value=office.format;
      $("officePDF").checked=office.pdf;
    }
  }
  function loaded(){
    return sourceLoaded||officeBody.imported()||!!$("appOutput").textContent||!!$("dynamicText").textContent||
      !!$("pageFields").childElementCount||!!$("pageLinks").childElementCount;
  }
  function invalidateSource(){
    localSource=null;sourceRevision++;
    window.cancelSetting($("newSource"));
  }
  $("appPath").addEventListener("change",invalidateSource);
  async function loadSource(remote){
    const revision=sourceRevision,selected=()=>remote?val("pullPath"):path(),file=selected();
    const proof=deviceAccess.forRequest("desk");
    const out=await (remote?sendAction("github",{path:file}):ask("loadSource",{path:file}));
    const current=()=>panel.open&&sourceRevision===revision&&selected()===file&&proof===deviceAccess.forRequest("desk");
    if(!current())return "Auswahl geändert. Bitte erneut öffnen.";
    if(val("newSource")!==sourceText&&!await window.askSetting($("newSource"),"Quelltextentwurf verwerfen?",
        "Entwurf durch den gelesenen Text aus "+file+" ersetzen?"))return "Entwurf behalten.";
    if(!current())return "Auswahl geändert. Bitte erneut öffnen.";
    $("newSource").value=out.text;
    sourceLoaded=true;
    sourceText=val("newSource");
    savedGit=null;
    localSource=remote?null:{file,stamp:out.sourceStamp};
  }
  bind("readSource",()=>loadSource(false));
  bind("checkSource",async()=>showApp(await ask("review",{path:path()})));
  for(const [id,format] of [["gitPatch","patch"],["gitBundle","bundle"]]){
    bind(id,()=>{
      if(!localSource||localSource.file!==path())
        throw Object.assign(new Error("Bitte zuerst den ausgewählten Projekttext öffnen."),{field:$("readSource")});
      return produce("git",{format,path:path(),body:val("newSource"),sourceStamp:localSource.stamp});
    });
  }
  bind("readRemote",()=>loadSource(true));
  bind("draftPull",()=>apply("pr",{path:val("pullPath"),body:val("newSource")}));

  async function visit(params){
    nav=null;
    empty("pageLinks","pageFields","appOutput");
    $("tryFill").hidden=$("sendSearch").hidden=true;
    nav=await ask("page",params);
    for(const url of nav.links)$("pageLinks").append(action(url,()=>{
      $("pageUrl").value=url;
      return visit({navigation:{url}});
    }));
    for(const name of nav.fields){
      const label=element("label",name),field=element("input");
      field.autocomplete="off";field.maxLength=1500;field.dataset.key=name;
      label.append(field);$("pageFields").append(label);
    }
    $("tryFill").hidden=!nav.fields.length;
    $("sendSearch").hidden=!nav.search;
    if(nav.search)$("sendSearch").textContent="Öffentlich suchen · "+nav.search;
    showApp(nav);
  }
  bind("openLocal",()=>{
    if(!path())throw new Error("Lokale HTML-Datei auswählen.");
    return visit({path:path()});
  });
  bind("openPublic",()=>visit({navigation:{url:val("pageUrl")}}));
  const values=()=>Object.fromEntries([...$("pageFields").querySelectorAll("input")].map(f=>[f.dataset.key,f.value]));
  bind("tryFill",async()=>showApp(await ask("fill",{values:values()})));
  bind("sendSearch",async()=>{
    const name=nav.fields[0],value=values()[name],url=nav.search;
    if(await confirmAction("Öffentliche GET-Suche\n"+url+"\n"+name+" = "+value)&&panel.open)
      await visit({navigation:{url,name,value}});
  });
  bind("diagnoseB1",async()=>showApp(await ask("diagnose")));
  const editor=()=>["code","codex"].includes(val("hostVerb"));
  const windowVerb=()=>val("hostVerb").startsWith("x");
  $("hostVerb").onchange=()=>{
    if(!data)return;
    const verb=val("hostVerb");
    const allowed=windowVerb()?data.host.windows:verb==="repair"?data.host.units:verb==="linux"?["host"]:data.host.services;
    options("hostService",allowed.map(n=>[n,n]));
    $("hostService").disabled=editor()||verb==="linux";
    $("hostText").disabled=!editor()&&(!windowVerb()||verb==="xfocus");
    $("requestHost").disabled=!editor()&&!allowed.length;
  };
  bind("requestHost",()=>apply("host",{verb:val("hostVerb"),service:editor()?"editor":val("hostService"),
    prompt:$("hostText").disabled?"":val("hostText")}));
  bind("loadEntities",async()=>{
    const guided=window.setupGuide.track("home");
    const opts=await ask("options");
    options("entity",opts.entities.map(x=>[x,x]));pro.homeControls();
    if(guided())window.setupGuide.homeList(opts.entities.length);
  });
  bind("applyHome",()=>apply("light",{entity:val("entity"),state:val("homeState"),
    levelValue:val("homeState")==="level"?Number(val("levelValue")||50):null}));
  function render(s){
    empty("entryLinks");
    const first=!data;
    data=s.organizer;
    data.github=!!s.github;
    flow.render(s,first);pro.render(s,first);
    $("x11Actions").hidden=!data.host.windows.length;
    options("appPath",[["","Datei auswählen"],...s.files.map(x=>[x,x])]);
    options("entryParent",[[0,"Keine Verknüpfung"],...data.cards.filter(c=>!c.parent).map(c=>[c.id,"#"+c.id+" "+c.title])]);
    if(first){
      edit();$("hostVerb").onchange();$("shape").onchange();
      $("morningTime").value=data.morning?.clock||"07:30";
      $("dailyFile").checked=!!data.morning?.workflow;
    }
    $("morningState").textContent=data.morning?"Aktiv ab "+data.morning.clock+" Uhr"+(data.morning.workflow?" · mit Datei":""):"Morgenübersicht aus";
    $("pullGroup").hidden=!s.github;
    $("receiveMail").hidden=$("homeSection").hidden=!data.connect;
    $("codexChoice").disabled=!data.codex;
    list();
    empty("actions","handoffs");
    for(const result of data.results){
      const box=block($("handoffs"),"Rückgabe · "+result.verb,"Verfügbar bis "+time(result.expires));
      const row=element("div",undefined,"row");
      row.append(action("Lesen",async()=>showApp(await ask("result",{id:result.id}))),
                 action("Lokal prüfen",async()=>showApp(await ask("reviewResult",{id:result.id}))));
      box.append(row);
    }
    if(!data.activity.length)$("actions").append(element("p","Noch keine Aktionen in diesem Projekt."));
    historyPage(data.activity);
  }
  bind("earlier",async()=>historyPage((await ask("history",{id:cursor})).rows));
  function historyPage(rows){
    cursor=rows.at(-1)?.id||0;
    $("earlier").hidden=rows.length<60;
    for(const a of rows){
      const box=block($("actions"),(names[a.kind]||a.kind)+" · "+a.outcome,time(a.created)+"  "+a.info);
      if(a.reversible)box.dataset.reversible="true";
      if(a.reversible&&a.kind==="flow"&&a.publishable&&data.github)
        box.append(action("GitHub-Entwurfs-PR prüfen",()=>apply("multiPR",{id:a.id})));
      if(a.reversible)box.append(action("Rückgängig",async()=>{
        const msg=await apply("revert",{id:a.id});
        if(msg!=="Verworfen."){empty("agendaText");if(!cardDirty)edit();}
        return msg;
      }));
    }
  }
  function reset(){
    creation="";uncertain=false;leadRef=null;
    empty("cardReceipt");
    cardVersion++;
    empty("entryLinks");$("compareCard").hidden=true;
    invalidateSource();sourceText=savedOffice=savedOfficeTitle="";savedGit=null;sourceLoaded=false;
    officeTitle.reset();officeBody.reset();
    $("newSource").value=$("pullPath").value="";
    empty("dynamicText");
    cardDirty=false;
    flow.reset();pro.reset();
    data=editing=nav=null;
    $("stepUp").hidden=$("sendSearch").hidden=$("tryFill").hidden=true;
    $("extraCode").value="";
    $("sendSearch").textContent="Öffentlich suchen";
    empty("handoffs","agendaText","agendaList","entryParent","actions","appPath","pageLinks","pageFields","entity","appOutput","morningState");
  }
  const hasDraft=()=>cardDirty||!!data&&flow.dirty()||pro.hoursDirty()||!!val("officeBody")&&val("officeBody")!==savedOffice||
    val("newSource")!==sourceText&&val("newSource")!==savedGit;
  return {render,reset,apply,loadSteps:flow.load,hasDraft,drafts,restoreDrafts,loaded};
};
