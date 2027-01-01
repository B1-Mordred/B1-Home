"use strict";
// Working windows only live in the current authenticated project and tab.
(()=>{
  const layer=$("pinLayer");
  let scope="",top=1,policyEpoch;
  const models=new WeakMap(),adminCopies=new WeakSet();
  function release(card){
    bounds.unobserve(card);models.get(card)?.();models.delete(card);
  }
  const clear=()=>{
    for(const card of layer.children)release(card);
    layer.replaceChildren();top=1;
  };
  window.addEventListener("pagehide",clear);
  const toggle=open=>{
    $("dockTools").hidden=!open;$("dockToggle").setAttribute("aria-expanded",String(open));
  };
  window.pinScope=info=>{
    const next=info?.desk&&info.partner&&!info.private&&!info.stopped?info.project:"";
    $("pinText").hidden=!next;
    if(!info||scope!==next||policyEpoch!==info.policyEpoch||info.stopped){
      clear();
      // The first status can arrive after the user opened the generic menu.
      // Keep that click, but always close on logout or leaving a loaded project.
      if(!info||scope)toggle(false);
    }
    scope=next;policyEpoch=info?.policyEpoch;
    $("dockLab").hidden=$("dockMeasure").hidden=$("dockClear").hidden=!next;
  };
  $("dockToggle").onclick=()=>toggle($("dockTools").hidden);
  $("dockHome").onclick=()=>{toggle(false);window.consoleUI.view("voice");};
  document.addEventListener("pointerdown",e=>{if(!e.target.closest("#labDock"))toggle(false);});
  $("dockClear").onclick=()=>{clear();toggle(false);};
  $("dockLab").onclick=()=>{toggle(false);window.goWorkspace("partner");};
  $("dockMeasure").onclick=()=>{toggle(false);window.goWorkspace("dimensions");};
  $("dockChat").onclick=()=>{toggle(false);window.consoleUI.view("keyboard");};
  $("dockFull").onclick=async()=>{
    try{
      if(document.fullscreenElement)await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    }catch{error(new Error("Vollbild ist in diesem Browser nicht verfügbar."));}
    toggle(false);
  };
  document.addEventListener("fullscreenchange",()=>{$("dockFull").textContent=document.fullscreenElement?"Vollbild beenden":"Vollbild";});
  const place=(el,x,y)=>{
    // Floating room videos use the viewport. Only working copies belong to pinLayer.
    const pinned=el.parentElement===layer;
    const width=pinned?layer.clientWidth:innerWidth,height=pinned?layer.clientHeight:innerHeight;
    if(!width||!height)return;
    el.style.left=Math.max(2,Math.min(width-el.offsetWidth-2,x))+"px";
    el.style.top=Math.max(pinned?2:60,Math.min(height-el.offsetHeight-2,y))+"px";
  };
  const arrange=()=>{
    if(!layer.clientHeight||!layer.children.length)return;
    const cards=[...layer.children].sort((a,b)=>a.style.zIndex-b.style.zIndex);
    const stride=Math.max(...cards.map(el=>el.firstElementChild.offsetHeight))+4;
    const height=layer.clientHeight-4-stride*(cards.length-1);
    layer.style.setProperty("--pane-limit",Math.max(stride,height)+"px");
    // Leave every title bar and its close button uncovered, including in landscape.
    const y=Math.min(32,Math.max(2,height-Math.max(...cards.map(el=>el.offsetHeight))));
    cards.forEach((card,i)=>place(card,Math.max(32,layer.clientWidth-card.offsetWidth-60-i*24),y+i*stride));
  };
  const bounds=new ResizeObserver(entries=>{
    if(!layer.clientHeight)return;
    if(entries.some(entry=>entry.target===layer)&&layer.children.length>1){arrange();return;}
    if(entries.some(entry=>entry.target===layer))layer.style.setProperty("--pane-limit",layer.clientHeight-4+"px");
    for(const el of layer.children)place(el,el.offsetLeft,el.offsetTop);
  });
  bounds.observe(layer);
  const remove=card=>{
    release(card);card.remove();arrange();
  };
  window.movePane=(card,grip,focus)=>{
    grip.tabIndex=0;
    grip.onpointerdown=e=>{
      grip.setPointerCapture(e.pointerId);
      const dx=e.clientX-card.offsetLeft,dy=e.clientY-card.offsetTop;
      grip.onpointermove=event=>{if(grip.hasPointerCapture(event.pointerId))place(card,event.clientX-dx,event.clientY-dy);};
    };
    grip.onkeydown=e=>{
      const dir={ArrowDown:[0,1],ArrowUp:[0,-1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
      if(!dir)return;
      e.preventDefault();focus();
      if(e.shiftKey){
        card.style.width=card.offsetWidth+dir[0]*15+"px";card.style.height=card.offsetHeight+dir[1]*15+"px";
      }
      place(card,card.offsetLeft+(e.shiftKey?0:dir[0]*15),card.offsetTop+(e.shiftKey?0:dir[1]*15));
    };
  };
  // A floating copy outlives the desk that created it. Release its model
  // as well as its visible text when that administrative access ends.
  window.releaseAdminCopies=()=>{
    for(const card of [...layer.children])if(adminCopies.has(card))remove(card);
  };
  window.openPane=(title,text,model,fromProject=true)=>{
    if(!active||!scope||(!text&&!model))return;
    if(layer.children.length>=5)remove(layer.firstElementChild);
    const card=element("section",undefined,"labPane"),bar=element("div",undefined,"bar"),grip=element("strong",title);
    if(fromProject&&deviceAccess.active())adminCopies.add(card);
    const focus=()=>{card.style.zIndex=String(++top);};
    grip.tabIndex=0;grip.title="Verschieben mit Maus, Touch oder Pfeiltasten";
    card.setAttribute("aria-label",title);bar.append(grip,actionButton("×",()=>remove(card)));
    bar.lastChild.setAttribute("aria-label","Fenster schließen");
    const content=element("div");
    card.append(bar,content);layer.append(card);
    if(model){
      card.classList.add("modelPane");
      models.set(card,window.compactModel(content,model));
    }else content.append(element("p",text));
    card.onpointerdown=focus;card.addEventListener("focusin",focus);focus();window.movePane(card,grip,focus);
    if($("desk").open)window.consoleUI.view("voice");
    arrange();bounds.observe(card);
    grip.focus({preventScroll:true});
  };
  $("pinText").onclick=()=>window.openPane("Arbeitskopie",$("editor").value,null,window.editorFromProject());
  $("feed").addEventListener("dblclick",e=>{
    const row=e.target.closest("article");if(row)window.openPane("Gespräch",row.innerText,null,false);
  });
})();

window.partnerUI=({panel,sendAction,confirmAction,action,bind,options,block,reload,val,empty,show,levels,run,load,onTab,getModel})=>{
  const time=t=>new Date(t*1000).toLocaleString("de-DE");
  const read=(verb,value={})=>sendAction("partner",{verb,value});
  const get=id=>val("lab"+id).trim(),set=(id,v)=>{$("lab"+id).value=v;};
  const list=(id,labels)=>options("lab"+id,labels.map(x=>[x,x]));
  const stepCount=rows=>rows.length+(rows.length===1?" Schritt":" Schritte");
  let lab,project,trial,steps,timer,recorded,tab,profile,cadEpoch,cadAllowed,canCopy;
  let savingNote=null;
  const guide=()=>window.workshopGuide(tab,lab,profile,steps,trial);
  $("labRoot").addEventListener("change",guide);
  const switchTab=(id,notify=true)=>{
    for(const button of $("labTabs").children){
      const selected=button.dataset.tab===id;
      button.setAttribute("aria-current",String(selected));$(button.dataset.tab).hidden=!selected;
    }
    tab=id;$("labResults").hidden=true;
    guide();
    if(notify)onTab(id);
  };
  for(const b of $("labTabs").children)b.onclick=()=>switchTab(b.dataset.tab);
  for(const b of $("partner").querySelectorAll("[data-open]"))b.onclick=()=>show(b.dataset.open);
  const output=text=>{
    empty("labChoices");$("labResult").textContent=text;$("labResults").hidden=false;
    $("labResults").scrollIntoView({block:"nearest"});
  };
  $("labHide").onclick=()=>{$("labResults").hidden=true;};
  $("labPin").onclick=()=>{
    if(tab==="labOverview"&&$("labResults").hidden&&!$("studio").hidden){
      const model=getModel();
      if(model)window.openPane(project+" · "+$("studioFile").value,"",model);
      else $("studioInfo").scrollIntoView({block:"nearest"});
    }else window.openPane(project+" · "+$("labTabs").querySelector('[aria-current=true]').textContent,
      $("labResults").hidden?$(tab).innerText:$("labResult").textContent);
  };
  let revision=0;
  const invalidate=()=>{
    revision++;trial="";$("labLearnNow").disabled=true;
    if(tab==="labLearn")guide();
    if(tab==="labLearn"){
      $("labResults").hidden=true;
      empty("labResult","labChoices");
    }
  };
  function stop(){
    clearTimeout(timer);timer=null;recorded=null;$("labRecord").hidden=true;empty("labRecorded");
  }
  function reset(){
    $("labStock").disabled=$("labName").disabled=false;
    clearNoteDraft();$("labRemember").disabled=true;
    set("CadFile","");empty("labCadOptions","labCadHint");$("labCadPicker").hidden=true;
    savingNote=null;
    stop();invalidate();lab=null;project=null;steps=null;profile=null;switchTab("labOverview",false);
    empty("labEvents","labNotes","labOffers","labVersions","labRows","labCount","labPerson","labShare","labRoot","labSkills",
      "labDriver","labStatus","labHealth","labVariable","labResult","labChoices","labDemonstration");
  }
  async function save(verb,value={},op="partner"){
    const pre=await sendAction(op,{verb,value});
    if(verb==="learn"&&value.token!==trial){
      await sendAction("discard");
      return "Eingaben geändert. Bitte beide Beispiele erneut testen.";
    }
    $("stepUp").hidden=false;$("extraCode").value="";
    let accept,code;
    try{accept=await confirmAction(pre.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!accept||!panel.open){
      if(panel.open)await sendAction("discard");
      return "Verworfen.";
    }
    const choice=verb==="remember"||verb==="forget"?{person:get("Person")}:null;
    savingNote=choice;
    try{
      const result=await sendAction("confirm",{token:pre.token,code});
      if(choice&&deviceAccess.active())$("alerts").textContent=result.text;
      return await completed(verb,result);
    }finally{
      if(savingNote===choice)savingNote=null;
    }
  }
  async function completed(verb,result){
    if(verb==="copyCad")set("CadFile",result.path);
    if(verb==="learn"||verb==="erase"){
      invalidate();steps=null;empty("labDemonstration","labVariable");
      for(const id of ["Example","Expected","Expected2","SkillName"])set(id,"");
      set("Cap","2");$("labCap").onchange();$("labVariable").onchange();
    }
    if(verb==="erase"){
      reset();
      for(const field of $("partner").querySelectorAll("textarea,input"))if(field.type==="checkbox")field.checked=false;else field.value="";
      $("dockClear").click();
    }
    if(verb==="apply"||verb==="restore")set("Target","");
    if(verb==="forget"||verb==="remember"){
      clearNoteDraft();
      if(verb==="forget")$("dockClear").click();
    }
    $("labResults").hidden=true;empty("labResult","labChoices");
    await reload();
    if(verb==="create")show("controlCenter");
    return result.text;
  }
  bind("labInspect",async()=>{
    const r=await read("inspect");
    output([r.text,...r.issues].join("\n\n"));
  });
  bind("labDocker",async()=>output((await read("diagnose")).text));
  const cadHint=()=>{
    const name=get("CadFile"),output=name.startsWith("Ergebnisse/");
    const invalid=/^notiz\//i.test(name)||name.split("/").some(part=>!part||part==="."||part==="..")||
      !/\.(json|scad|fcstd)$/i.test(name)||(!output&&/^ergebnisse\//i.test(name));
    $("labCadHint").textContent=!cadAllowed?"Werkstatt, Gedächtnis, Dateien und CAD ab Stufe 2 freigeben.":
      !name?"B1-Baugruppe auswählen oder ihren Projektpfad eingeben.":
      invalid?"Nur B1-Baugruppen als JSON, SCAD oder FCStd im Projekt. Notiz/ ist gesperrt.":
      output?"Ergebnisse/ ist keine Eingabe. "+(canCopy?"Zuerst eine neue JSON-Kopie der Geometrie bestätigen.":"Dateiablage ist gesperrt."):
      "Maße einlesen und bestätigen, danach den Entwurf vorbereiten.";
    $("labCadCopy").hidden=!(cadAllowed&&canCopy&&output&&!invalid);
    $("labCad").disabled=$("labBuild").disabled=!cadAllowed||output||invalid;
  };
  $("labCadFile").oninput=()=>{set("CadOptions","");cadHint();};
  $("labCadOptions").onchange=()=>{set("CadFile",get("CadOptions"));cadHint();};
  bind("labCadBrowse",async()=>{
    const result=await read("modelCatalog",{rev:lab.rev,epoch:cadEpoch});
    const paths=result.paths.filter(f=>!/^(notiz\/)/i.test(f)&&/\.(json|scad|fcstd)$/i.test(f));
    options("labCadOptions",[["","B1-Modell wählen"],...paths.map(f=>[f,f.startsWith("Ergebnisse/")?f+" · Kopie erforderlich":f])]);
    $("labCadPicker").hidden=!paths.length;
    if(paths.length)$("labCadOptions").focus();
    return paths.length?"Projektdatei wählen. Beim Einlesen wird das B1-Format geprüft.":"Keine passende Projektdatei gefunden.";
  });
  bind("labCadCopy",()=>save("copyCad",{path:get("CadFile")}));
  bind("labBuild",async()=>{
    const r=await read("build",{path:get("CadFile"),rev:lab.rev});
    load(r.steps);show("flows");return "Entwurf aus dem Projektzwilling. Maße und Ausgabepfade vor der Ablage prüfen.";
  });
  bind("labWatch",()=>save("watch",{enabled:!lab.subscribed}));
  bind("labSummary",()=>save("summary"));
  bind("labErase",()=>save("erase"));
  const keys={name:"Name",area:"Area",value:"Value",unit:"Unit",reason:"Why",path:"Path",driver:"Driver",factor:"Factor",low:"Low",high:"High",need:"Need",stock:"Stock",links:"Links"};
  const edit=r=>{
    $("labStock").disabled=$("labName").disabled=!!r.central;
    for(const [k,id] of Object.entries(keys))set(id,k==="links"?(r[k]||[]).join("\n"):r[k]??(k==="area"?"Mechanik":""));
    $("labForm").open=true;$("labName").focus();
  };
  $("labNew").onclick=()=>edit({});
  bind("labNode",()=>{
    const row=Object.fromEntries(Object.entries(keys).map(([k,id])=>[k,get(id)]));
    row.links=row.links.split("\n").map(v=>v.trim()).filter(Boolean);row.factor||="1";
    row.stock=Number(row.stock);row.need=Number(row.need);
    return save("node",{rev:lab.rev,row});
  });
  bind("labCad",()=>save("cad",{rev:lab.rev,path:get("CadFile")}));
  bind("labOffer",()=>save("offer",{name:get("Share"),target:get("Other")}));
  bind("labSimulate",async()=>{
    const name=get("Root");
    const r=await read("analyze",{name,value:get("Target"),question:get("Question")||"Welche Folgen hat diese Änderung?",model:$("labReason").checked});
    output(r.text);
    for(const v of r.choices)if(v.allowed)$("labChoices").append(action(name+" auf "+v.value+" setzen",()=>save("apply",{rev:r.rev,value:v.value,name})));
    $("labResults").scrollIntoView({block:"end"});
  });
  function clearNoteDraft(){
    for(const id of ["Topic","Source","Fact","Days"])set(id,"");
    set("Kind","Fakt");$("labContext").checked=false;
  }
  function notes(rows){
    profile=rows;empty("labNotes");
    $("labPerson").dataset.loaded=get("Person");
    $("labRemember").disabled=!rows;
    for(const r of rows||[]){
      const c=block($("labNotes"),r.topic+" · "+r.kind,(r.stale?"Überfällig":"Prüfen ab "+time(r.expires))+" · "+(r.context&&!r.stale?"Im Kontext":"Nur Nachschlagen"));
      c.append(element("p",r.value),element("small",r.reason+" · "+time(r.stamp)),
        actionButton("Bearbeiten",()=>{
          set("Topic",r.topic);set("Kind",r.kind);set("Source",r.reason);set("Fact",r.value);
          set("Days",Math.round((r.expires-r.stamp)/86400));$("labContext").checked=!!r.context;$("labTopic").focus();
        }),action("Vergessen",()=>save("forget",{id:r.id})));
    }
    if(tab==="labMemory")guide();
  }
  async function refreshNotes(){
    if(!lab||profile!==null)return;
    const person=get("Person"),snapshot=lab;
    try{
      const r=await read("notes",{person});
      if(lab===snapshot&&person===get("Person"))notes(r.notes);
    }catch(e){
      if(lab===snapshot&&person===get("Person")){clearNoteDraft();notes(false);}
      throw e;
    }
  }
  $("labPerson").onchange=()=>{
    if(panel.getAttribute("aria-busy")==="true"){
      set("Person",$("labPerson").dataset.loaded||"");return;
    }
    clearNoteDraft();notes(null);
    run(refreshNotes);
  };
  bind("labRemember",()=>save("remember",{person:get("Person"),kind:get("Kind"),topic:get("Topic"),value:get("Fact"),reason:get("Source"),context:$("labContext").checked,days:Number(get("Days")||90)}));
  // Only a committed editor change updates the visible plan and its demonstration.
  let draftEdited=false;
  $("flowJson").addEventListener("input",()=>{draftEdited=true;});
  window.recordSteps=rows=>{
    draftEdited=false;
    if(!timer)return;
    recorded=JSON.stringify(rows);
    $("labRecorded").textContent=stepCount(rows)+" · nur dieser Ablauf · maximal 5 min";
  };
  function selectedSteps(allowEmpty=false){
    const editor=$("flowJson");
    const correct=message=>{
      show("flows");editor.closest("details").open=true;editor.focus();
      throw Object.assign(new Error(message),{field:editor});
    };
    let rows;
    try{rows=JSON.parse(editor.value);}
    catch{correct("Ungültiges JSON. Bitte die Schritte korrigieren und „Schritte aktualisieren“ wählen.");}
    if(!Array.isArray(rows)||rows.some(row=>typeof row?.mode!=="string"))
      correct("Die Vorführung braucht eine Liste von Ablaufschritten. Bitte die Schritte prüfen.");
    if(draftEdited)correct("Bitte die JSON-Änderungen zuerst mit „Schritte aktualisieren“ übernehmen.");
    if(!allowEmpty&&!rows.length)throw new Error("Bitte zuerst einen Schritt hinzufügen.");
    return rows;
  }
  bind("labBegin",()=>{
    stop();
    const rows=selectedSteps(true);
    invalidate();timer=setTimeout(stop,300000);$("labRecord").hidden=false;
    window.recordSteps(rows);show("flows");
  });
  $("labCancel").onclick=stop;
  async function take(rows,sample=false){
    steps=null;invalidate();empty("labVariable","labDemonstration");
    const r=await read("discover",{steps:rows});
    steps=rows;stop();show("partner");switchTab("labLearn");
    $("labDemonstration").textContent=JSON.stringify(rows,null,2);
    options("labVariable",[["","Festes Verfahren"],...r.options.map(x=>[x.key,x.key+" · "+x.value])]);
    for(const id of ["Example","Expected","Expected2","SkillName"])set(id,"");
    if(sample){
      set("SkillName","Montagebericht");set("Variable","0/body");set("Example","Variante B");
      set("Expected","Variante A");set("Expected2","Variante B");
    }
    $("labVariable").onchange();
    return stepCount(rows)+" zur Prüfung übernommen.";
  }
  bind("labSample",()=>take([{mode:"document",name:"Auswertung",format:"docx",title:"Montage",body:"Variante A",pdf:false}],true));
  bind("labFinish",()=>{
    const rows=selectedSteps();
    if(!timer||JSON.stringify(rows)!==recorded)throw new Error("Bitte die Vorführung erneut starten.");
    return take(rows);
  });
  bind("labTake",()=>take(selectedSteps()));
  $("labLearn").addEventListener("input",invalidate);
  $("labVariable").onchange=()=>{
    for(const id of ["labExample","labExpected2"])$(id).disabled=!get("Variable");
    invalidate();
  };
  $("labCap").onchange=()=>{
    $("labNight").disabled=get("Cap")!=="4";if($("labNight").disabled)$("labNight").checked=false;
  };
  bind("labTrial",async()=>{
    if(!steps)throw new Error("Zuerst einen Ablauf vorführen oder das Beispiel laden.");
    invalidate();
    const key=get("Variable");
    const data={name:get("SkillName"),key,steps,example:key?get("Example"):"",expected:get("Expected"),expected2:key?get("Expected2"):"",
      cap:Number(get("Cap")),night:$("labNight").checked};
    const version=revision;
    const r=await read("simulation",data);
    if(version!==revision)return "Eingaben geändert. Bitte beide Beispiele erneut testen.";
    output(r.text);trial=r.trial;$("labLearnNow").disabled=false;guide();
    return "Beide Prüfungen bestanden. Freigabe für diese Testfassung fünf Minuten möglich.";
  });
  bind("labLearnNow",()=>save("learn",{token:trial}));
  function skill(r){
    const c=block($("labSkills"),r.name+" · v"+r.version+" · "+r.status,
      [r.tools.join(" · "),"bis Stufe "+r.cap,r.valid?"Rechte aktuell":"Rechte geändert",r.night?"Täglicher Test":"Test auf Abruf",
       r.passed+" bestanden",r.failed+" abweichend",r.checked?time(r.checked):""].join(" · "));
    const id=r.id,buttons=element("div",undefined,"row");
    buttons.append(action("Verfahren",async()=>output((await read("details",{id})).text)));
    if(r.status!=="Gesperrt"){
      if(r.status==="Aktiv"&&r.valid){
        const arg=element("input"),level=element("select"),trigger=element("select");
        arg.value=r.original;arg.hidden=!r.key;arg.setAttribute("aria-label","Parameter");
        level.setAttribute("aria-label","Autonomie des Auftrags");trigger.setAttribute("aria-label","Wiederholung");
        for(let i=2;i<=r.cap;i++)level.add(new Option(levels[i],i));
        trigger.add(new Option("Einmal","once"));trigger.add(new Option("Täglich","daily"));trigger.add(new Option("Bei Änderung","change"));
        level.onchange=()=>{trigger.disabled=level.value!=="4";if(trigger.disabled)trigger.value="once";};
        level.onchange();
        if(r.key)c.append(element("small","Wert für "+r.key));
        const opts=element("div",undefined,"row");opts.append(arg,level,trigger);c.append(opts);
        buttons.append(action("Auftrag prüfen",()=>save("create",{title:r.name,kind:"routine",version:id,parameter:arg.value,
          criteria:["Funktionsprüfung"],trigger:trigger.value,cap:Number(level.value),limit:trigger.value==="once"?12:84,
          due:Math.floor(Date.now()/1000)+604800,seconds:175},"mission")),action("Erneut testen",()=>save("retest",{id})));
      }else buttons.append(action("Prüfen und aktivieren",()=>save("activate",{id})));
    }
    buttons.append(action("Löschen",()=>save("retire",{id})));c.append(buttons);
  }
  function metrics(h){
    const dest=$("labHealth"),l=h.load;
    const gpuMode=l.gpu?.mode==="waiting"?"wartet auf Freigabe":l.gpu?.mode||"–";
    block(dest,"Last und Kapazität","CPU "+(l.cpu??"–")+" % · RAM frei "+(l.free??"–")+" MiB · GPU "+gpuMode+" · "+l.priority);
    block(dest,"Lokale Dienste",Object.entries(h.services).map(([k,v])=>k+" "+(v?"bereit":"aus")).join(" · ")||"Keine aktuelle Messung");
    block(dest,"Projekt",h.runs+" Läufe · "+h.actions+" Aktionen · "+h.positive+" von "+h.votes+" Rückmeldungen positiv");
    dest.append(element("h2","Median seit Start · bis zu 80 Messungen je Aufgabe"));
    for(const row of h.measured)block(dest,row.label+" · "+row.ms+" ms",row.passed+" / "+row.n+" erfolgreich");
    if(!h.measured.length)dest.append(element("small","Noch keine Laufzeitmessungen."));
    for(const b of h.bench)block(dest,b.engine,b.correct+" / "+b.total+" Modelltests · "+b.ms+" ms");
  }
  function render(s){
    const q=s.partner;
    $("partnerNav").hidden=!q?.available;
    if(!q?.available){reset();return;}
    if(!lab){
      switchTab("labOverview",false);list("Area",["Mechanik","Elektronik","Software","Konstruktion","Entscheidung","Fortschritt"]);
      options("labUnit",[["","Text"],...["mm","cm","g","kg","V","A","W","Stück","°","%"].map(x=>[x,x])]);
      list("Kind",["Fakt","Annahme","Präferenz","Arbeitsweise","Kenntnis","Entscheidung"]);
      options("labCap",levels.map((x,i)=>[i,x]).slice(2));$("labCap").onchange();$("labVariable").onchange();
    }
    lab=q;project=s.project;
    cadEpoch=s.policy.epoch;canCopy=s.writes;
    cadAllowed=!!s.deviceAdmin?.system||Math.min(s.policy.level,...["partner","memory","files","cad"].map(k=>s.policy.tools[k]??0))>=2;
    if(!cadAllowed)set("CadFile","");
    $("labCadBrowse").disabled=!cadAllowed;
    empty("labCadOptions");$("labCadPicker").hidden=true;cadHint();
    for(const b of $("partner").querySelectorAll("[data-open]"))b.hidden=!!document.querySelector('[data-panel="'+b.dataset.open+'"]')?.hidden;
    empty("labEvents","labOffers","labVersions","labRows","labCount","labSkills","labHealth");
    $("labStatus").textContent="Stand "+q.rev+" · Stufe "+Math.min(s.policy.level,s.policy.tools.partner??0);
    $("labWatch").textContent=q.subscribed?"Hinweise beenden":"Hinweise aktivieren";
    const quantities=q.rows.filter(r=>r.unit).map(r=>[r.name,r.name+" · "+r.value+" "+r.unit]);
    options("labRoot",[["","Offene Frage"],...quantities.filter(([name])=>!q.rows.find(r=>r.name===name).driver)]);
    options("labDriver",[["","Unabhängig"],...quantities]);options("labShare",q.rows.map(r=>[r.name,r.name]));
    const previous=get("Person");
    options("labPerson",[["","Besitzer · Textchat"],...q.people.map(r=>[r.person,r.name])]);
    if(previous!==get("Person"))clearNoteDraft();
    // The main response only contains owner notes. Fetch any retained profile separately.
    notes(get("Person")?null:q.notes);
    if(previous!==get("Person"))$("labNotes").prepend(element("p","Bisheriges Profil nicht mehr verfügbar. Auswahl und Eingaben zurückgesetzt."));
    for(const [n,title,jump] of [[q.rows.length,"Einträge","labModel"],[q.skills.filter(v=>v.status==="Aktiv").length,"Fähigkeiten","labLearn"],[q.notes.filter(v=>v.stale).length,"Überfällig","labMemory"]]){
      const b=actionButton("",()=>switchTab(jump));b.append(element("strong",n),element("small",title));$("labCount").append(b);
    }
    for(const r of q.rows){
      const c=block($("labRows"),r.name+" · "+r.value+" "+r.unit,r.area+" · "+r.reason);
      c.append(element("small",[r.driver?"Änderung von "+r.driver+" × "+r.factor:"",r.low||r.high?(r.low||"–")+" bis "+(r.high||"–"):"",
        ...r.links,r.central?"Inventar "+(r.stock??"gesperrt")+" / Bedarf "+r.need:r.need?"Bestand "+r.stock+" / "+r.need:"",r.path?r.path+" · "+r.sha.slice(0,10):""].filter(Boolean).join(" · ")),
        actionButton("Bearbeiten",()=>edit(r)),action("Entfernen",()=>save("remove",{name:r.name,rev:q.rev})));
    }
    for(const {id,title,stamp} of q.versions){
      const c=block($("labVersions"),"#"+id+" · "+title,time(stamp));
      c.append(action("Vergleichen",async()=>output((await read("diff",{id})).text)));
      if(id!==q.rev)c.append(action("Wiederherstellen",()=>save("restore",{id,rev:q.rev})));
    }
    for(const r of q.links){
      const c=block($("labOffers"),r.project+" → "+r.target+" · "+r.name,r.consent===null?"Offen":"Angenommen");
      if(r.target===project&&r.consent===null)c.append(action("Annehmen",()=>save("accept",{id:r.id})));
      c.append(action("Trennen",()=>save("unlink",{id:r.id})));
    }
    for(const e of q.events){
      const c=block($("labEvents"),e.topic,time(e.stamp));
      c.append(element("p",e.body));
      if(!e.feedback)for(const rating of [1,-1])c.append(action(rating===1?"Hilfreich":"Ungenau",()=>save("vote",{id:e.id,rating})));
      else c.append(element("small",e.feedback>0?"Hilfreich":"Ungenau"));
    }
    q.skills.forEach(skill);metrics(q.health);guide();
  }
  async function reloadNote(person){
    if(!lab||person&&!lab.people.some(item=>item.person===person))return false;
    switchTab("labMemory",false);
    show("partner");
    if(person){
      set("Person",person);
      notes(null);
      await refreshNotes();
    }
    return true;
  }
  return {render,reset,refreshNotes,reloadNote,savingNote:()=>tab==="labMemory"?savingNote:null,
    overview:()=>switchTab("labOverview",false)};
};
