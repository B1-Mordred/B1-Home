"use strict";
window.flowUI=({ask,apply,bind,options,action,block,empty,val,show,run,reload,officeSource})=>{
  const sample={"parts":[{"name":"Grundplatte","shape":"box","size":[90,80,6],"holes":[{"diameter":6,"radius":29,"count":4,"angle":45}],"cuts":[{"shape":"box","size":[12,10,9],"at":[0,0,-1]}]},{"name":"Klemmring","shape":"cylinder","diameter":40,"height":20,"at":[0,0,6],"holes":[{"diameter":30}]}]};
  const pretty=obj=>JSON.stringify(obj,null,2);
  const title={virtual:"Desktop",interactive:"HTML-Formular",cad:"Konstruktion",document:"Bericht",develop:"Entwicklung",organize:"Sortieren",office:"Bearbeitung"};
  const name=d=>val("flowName").trim()||d;
  const path=()=>val("flowPath");
  let steps=[],dev=null,last=null,partPath="";
  const formats=["fcstd","scad","step","json","stl","docx","pdf","xlsx","md"];
  const boxes=formats.map(fmt=>{
    const label=element("label",undefined,"toggle"),box=element("input");
    box.type="checkbox";box.value=fmt;
    label.append(box,fmt.toUpperCase());$("outputTypes").append(label);
    return box;
  });
  const targets=()=>boxes.filter(x=>x.checked).map(x=>x.value);
  const manual=()=>{
    $("executeFlow").textContent=$("flowAuto").checked?"Jetzt ausführen":"Vorschau öffnen";
  };
  $("flowAuto").onchange=manual;
  const dirty=()=>val("flowJson")!==pretty(steps);
  $("flowJson").oninput=()=>{
    $("flowAuto").checked=false;manual();
    $("discardFlowEdit").disabled=!dirty();
    empty("flowOutput");
  };
  function validate(rows){
    if(!Array.isArray(rows)||rows.length>8||rows.some(r=>typeof r?.mode!=="string"||!Object.hasOwn(title,r.mode)))
      throw new Error("Bitte bis zu acht gültige Schritte auswählen.");
    return rows;
  }
  function jsonOffset(text,message){
    const position=/ at position (\d+)(?: \(line \d+ column \d+\))?$/.exec(message);
    if(position&&Number(position[1])<=text.length)return Number(position[1]);
    if(message==="Unexpected end of JSON input")return text.length;
    // Some engines name only the unexpected token. Only select a unique
    // character whose removal actually produces a valid document.
    const unexpected=/^Unexpected token '(.)'/.exec(message);
    if(unexpected){
      const offset=text.indexOf(unexpected[1]);
      if(offset!==-1&&offset===text.lastIndexOf(unexpected[1])){
        try{JSON.parse(text.slice(0,offset)+text.slice(offset+1));return offset;}catch{}
      }
    }
    return null;
  }
  function readJson(editor,hint=""){
    const text=editor.value;
    try{return JSON.parse(text);}
    catch(e){
      const offset=jsonOffset(text,e.message);
      editor.closest("details").open=true;
      let where="";
      if(offset!==null){
        const lines=text.slice(0,offset).split("\n");
        where=" in Zeile "+lines.length+", Spalte "+(lines.at(-1).length+1);
        editor.setSelectionRange(offset,offset+1);
      }
      throw Object.assign(new Error(("Ungültiges JSON"+where+". "+hint).trim()),{field:editor});
    }
  }
  function parse(id){
    const field=$(id),object=v=>v!==null&&typeof v==="object"&&!Array.isArray(v);
    const hint={
      partSpec:'Bauteile als Liste im Feld „parts“ angeben. Beispiel {"parts":[]}',
      devChanges:'Neue Dateiinhalte als Objekt angeben. Beispiel {"Beispiel.txt":"Test"}',
      desktopEvents:'Eingabefolge als Liste von Aktionen angeben. Mit [] leer beginnen.',
      dynamicEvents:'Formularschritte als Liste von Aktionen angeben. Mit [] leer beginnen.'
    }[id];
    const value=readJson(field,hint);
    const valid=id==="partSpec"?object(value)&&Array.isArray(value.parts)&&value.parts.every(object):
      id==="devChanges"?object(value)&&Object.values(value).every(v=>typeof v==="string"):
      Array.isArray(value)&&value.every(v=>object(v)&&typeof v.op==="string"&&v.op.trim());
    if(!valid)throw Object.assign(new Error(hint),{field});
    return value;
  }
  function draft(){
    return dirty()?validate(readJson($("flowJson"))):steps;
  }
  function requireCurrent(){
    if(!dirty())return;
    draft();
    throw new Error("Geänderte Schritte zuerst aktualisieren oder JSON-Änderungen verwerfen.");
  }
  function load(rows){
    // Row controls and externally supplied proposals refer to the displayed plan.
    requireCurrent();
    commit(rows);
  }
  function commit(rows){
    validate(rows);
    steps=rows;
    $("flowAuto").checked=false;manual();
    empty("flowRows","flowOutput");
    $("flowJson").value=pretty(steps);
    $("discardFlowEdit").disabled=true;
    window.recordSteps?.(steps);
    $("executeFlow").disabled=!steps.length;
    steps.forEach((s,i)=>{
      const subtitle=s.mode==="organize"?(s.folder||"Projekt")+" → "+s.target+" · "+s.by+" · bis "+s.limit:
        [s.path,s.name,s.formats?.join?.(", "),s.format,s.changes&&Object.keys(s.changes).length+" Änderungen",
         s.mode==="develop"?(s.apply?"inkl. Übernahme":"nur Patch und Bundle"):""].filter(Boolean).join(" · ");
      const box=block($("flowRows"),(i+1)+". "+title[s.mode],subtitle);
      const shift=by=>{const a=steps.slice();a.splice(i,1);a.splice(i+by,0,s);load(a);};
      const controls=element("div",undefined,"row");
      if(i)controls.append(action("Nach oben",()=>shift(-1)));
      if(i<steps.length-1)controls.append(action("Nach unten",()=>shift(1)));
      controls.append(action("Entfernen",()=>load(steps.filter((_,k)=>k!==i))));
      box.append(controls);
    });
  }
  function add(step,prefix){
    const rows=draft();
    if(prefix)step.name=prefix+"-"+(rows.length+1);
    commit([...rows,step]);
  }
  bind("findFlowFile",async()=>{
    const r=await ask("findFiles",{term:val("flowFilter")});
    options("flowPath",[["","Keine Quelle"],...r.paths.map(x=>[x,x])]);
    if(r.count===1)$("flowPath").value=r.paths[0];
    return r.paths.length+" von "+r.count+" Treffern zur Auswahl.";
  });
  bind("replaceFlow",()=>commit(draft()));
  bind("discardFlowEdit",()=>commit(steps));
  bind("clearFlow",()=>load([]));
  async function propose(model){
    requireCurrent();
    const r=await ask("suggest",{model,goal:val("flowGoal"),path:path(),name:name("")});
    load(r.steps);return r.text;
  }
  bind("proposeFlow",()=>propose(false));
  bind("modelFlow",()=>propose(true));
  function checkReport(rows,body){
    if(typeof body!=="string"||!body.trim())throw new Error("Bitte den Berichtstext prüfen.");
    if(body.includes("{{bericht}}")&&!rows.some(row=>!["organize","develop"].includes(row.mode)))
      throw new Error("Bitte eigenen Berichtstext eingeben. Für {{bericht}} fehlt ein vorheriges Ergebnis. Sortieren liefert keinen Text.");
  }
  bind("executeFlow",async()=>{
    requireCurrent();
    steps.forEach((s,i)=>{if(s.mode==="document")checkReport(steps.slice(0,i),s.body||"");});
    const auto=$("flowAuto").checked;
    $("flowAuto").checked=false;manual();
    $("flowOutput").textContent=await apply("flow",{steps,auto});
  });
  $("stopFlow").onclick=()=>$("panic").click();
  bind("addSort",()=>add({mode:"organize",by:val("sortBy"),folder:val("groupSource").trim(),
    target:val("groupTarget").trim()||"Ablage",limit:Number(val("groupLimit")||250)}));
  bind("addEdit",()=>{
    if(!/\.(xlsx|docx|pptx)$/i.test(path()))throw new Error("Office-Datei auswählen.");
    const style={};
    if($("editBold").checked)style.bold=true;
    if($("editItalic").checked)style.italic=true;
    if(val("editSize"))style.size=Number(val("editSize"));
    if(val("editColor"))style.color=val("editColor");
    const c={style,value:val("editValue")},where=val("editLocation").trim();
    if(/\.xlsx$/i.test(path())){
      c.cell=val("editFind").trim().toUpperCase();
      if(where)c.sheet=where;
      if($("editNumber").checked){
        if(!c.value.trim()||!Number.isFinite(Number(c.value.replace(",","."))))throw new Error("Zahl prüfen.");
        c.value=Number(c.value.replace(",","."));
      }
    }else{
      c.find=val("editFind");
      if(where&&/\.pptx$/i.test(path()))c.slide=Number(where);
    }
    const edit={mode:"office",path:path(),name:name("Fassung"),changes:[c],pdf:$("editPdf").checked};
    const rows=draft(),prev=rows.at(-1);
    if(prev?.mode==="office"&&prev.path===edit.path&&prev.name===edit.name){
      if(!Array.isArray(prev.changes))throw new Error("Änderungsliste im letzten Office-Schritt prüfen.");
      commit([...rows.slice(0,-1),{...prev,changes:[...prev.changes,c],pdf:prev.pdf||edit.pdf}]);
    }else commit([...rows,edit]);
  });
  function parts(spec,file){
    partPath=file;$("partSpec").value=pretty(spec);
    $("partsSource").textContent=file?"Quelle · "+file:"Neue Konstruktion";
    for(const box of boxes.filter(b=>["json","scad"].includes(b.value))){
      box.disabled=/\.step$/i.test(file);
      if(box.disabled)box.checked=false;
    }
  }
  bind("sampleParts",()=>parts(sample,""));
  bind("restoreParts",async()=>{
    if(/\.step$/i.test(path())){
      parts({parts:[{name:"Import",shape:"box",size:[90,80,6]}]},path());
      return "Bitte die drei Außenmaße des STEP-Körpers eintragen.";
    }
    parts((await ask("designPart",{path:path()})).spec,path());
  });
  bind("appendPart",()=>{
    const s=parse("partSpec");s.parts.push({name:"Teil"+(s.parts.length+1),shape:"box",size:[24,18,4],at:[0,0,26]});
    parts(s,partPath);
  });
  bind("addAssembly",()=>add({mode:"cad",path:partPath,spec:parse("partSpec"),name:name("Baugruppe"),formats:targets()}));
  bind("addReport",()=>{
    const rows=draft(),f=val("reportType"),text=val("reportBody"),body=text.trim()?text:"{{bericht}}";
    checkReport(rows,body);
    commit([...rows,{mode:"document",format:f==="pdf"?"docx":f,body,
      name:val("reportName")||"Pruefbericht",pdf:f==="pdf"}]);
  });
  const paths=()=>val("devPaths").split("\n").map(x=>x.trim()).filter(Boolean);
  function invalidate(){dev=null;$("devChanges").value="";}
  $("devPaths").oninput=invalidate;
  bind("addDevPath",()=>{
    if(!path())throw new Error("Projektquelle auswählen.");
    $("devPaths").value=[...new Set([...paths(),path()])].join("\n");invalidate();
  });
  bind("devPathsReset",()=>{$("devPaths").value="";invalidate();});
  async function prepare(mode){
    const r=await ask("delegate",{paths:paths(),goal:val("devGoal")||"Quelltext und Tests bearbeiten.",
      local:mode==="local",name:name("Aenderung")});
    dev=r.step;
    $("devChanges").value=pretty(mode==="local"?dev.changes:r.source);
    if(["code","codex"].includes(mode)){
      const selection={paths:dev.paths,base:dev.base,name:dev.name,goal:val("devGoal")||"Quelltext und Tests bearbeiten."};
      const msg=await apply("host",{verb:mode,service:"editor",selection});
      $("flowOutput").textContent=msg;return msg;
    }
  }
  for(const [id,mode] of Object.entries({devLocal:"local",devManual:"manual",devCode:"code",devCodex:"codex"}))
    bind(id,()=>prepare(mode));
  bind("buildDev",()=>{
    if(!dev||pretty(paths())!==pretty(dev.paths))throw new Error("Zuerst die Dateiauswahl als Auftrag einlesen.");
    if(steps.length)throw new Error("Für den Testlauf zuerst den bisherigen Ablauf leeren.");
    load([{...dev,changes:parse("devChanges"),apply:$("devApply").checked}]);
  });
  bind("refreshDev",async()=>{await reload();});
  function returns(results){
    empty("devReturns");
    for(const result of results.filter(x=>x.tracked)){
      $("devReturns").append(action(result.verb+" #"+result.id+" zum Prüfen laden",async()=>{
        dev=(await ask("acceptCode",{id:result.id})).step;
        $("devPaths").value=dev.paths.join("\n");$("flowName").value=dev.name;
        $("devChanges").value=pretty(dev.changes);$("devApply").checked=false;
        return "Basis geprüft. Änderungen kontrollieren und Testlauf vorbereiten.";
      }));
    }
  }

  function clearImage(id){
    $(id).hidden=true;$(id).removeAttribute("src");
  }
  function picture(id,data){
    $(id).src="data:image/png;base64,"+data;$(id).hidden=false;
  }
  let pageRevision=0;
  function selectPage(source){
    pageRevision++;
    const remote=source==="public";
    $("dynamicSource").value=source;
    if(!remote)$("dynamicUrl").value="";
    $("dynamicRun").textContent=remote?"Öffentliche Seite öffnen und Schritte testen":"Lokale Seite öffnen und Schritte testen";
    $("dynamicToFlow").disabled=remote;
    clearImage("dynamicImage");empty("dynamicText");
  }
  $("dynamicSource").onchange=()=>selectPage(val("dynamicSource"));
  $("dynamicUrl").oninput=()=>selectPage(val("dynamicUrl").trim()?"public":"local");
  $("appPath").addEventListener("change",()=>selectPage("local"));
  function cleanPage(){
    selectPage("local");$("dynamicEvents").value="[]";
    $("dynamicValue").value=$("dynamicTarget").value="";
  }
  $("dynamicClear").onclick=cleanPage;
  bind("dynamicToFlow",()=>{
    if(val("dynamicSource")!=="local"||val("dynamicUrl").trim()||!/\.html?$/i.test(val("appPath")))
      throw new Error("Nur lokale HTML-Dateien als Ablaufschritt möglich.");
    add({mode:"interactive",path:val("appPath"),events:parse("dynamicEvents")},"Formular");
    show("flows");
  });
  bind("desktopToFlow",()=>{
    add({mode:"virtual",path:val("appPath"),field:val("desktopWin"),events:parse("desktopEvents")},"Fenster");
    show("flows");
  });
  bind("addDynamic",()=>{
    const steps=parse("dynamicEvents");
    steps.push({op:val("dynamicAction"),target:val("dynamicTarget"),value:val("dynamicValue")});
    $("dynamicEvents").value=pretty(steps);$("dynamicValue").value="";
  });
  bind("dynamicRun",async()=>{
    const revision=pageRevision,remote=val("dynamicSource")==="public";
    const url=val("dynamicUrl").trim(),path=val("appPath");
    if(remote&&(!/^https:\/\//i.test(url)||!$("dynamicUrl").validity.valid))
      throw new Error("Öffentliche HTTPS-Adresse prüfen.");
    if(!remote&&!/\.html?$/i.test(path))throw new Error("Lokale HTML-Datei auswählen.");
    clearImage("dynamicImage");empty("dynamicText");
    const r=await ask("interactive",{...(remote?{url}:{path}),events:parse("dynamicEvents")});
    if(revision!==pageRevision)return;
    $("dynamicText").textContent="Fremdinhalte · "+r.count+" Schritte\n"+r.text+"\n"+pretty(r.fields);
    picture("dynamicImage",r.image);
  });
  let desktopRevision=0;
  function invalidateDesktop(){
    desktopRevision++;last=null;clearImage("desktopImage");
    window.cancelSetting($("desktopPanel"));
  }
  $("appPath").addEventListener("change",invalidateDesktop);
  $("desktopEvents").addEventListener("input",invalidateDesktop);
  function clearDesk(){
    invalidateDesktop();$("desktopEvents").value="[]";$("desktopArg").value="";
  }
  function currentDesktop(source){
    return source&&source.revision===desktopRevision&&source.path===val("appPath")&&source.events===val("desktopEvents");
  }
  async function desktop(edit=steps=>steps){
    invalidateDesktop();
    const rows=parse("desktopEvents");
    const events=edit(rows);
    $("desktopEvents").value=pretty(events);
    const source={path:val("appPath"),events:val("desktopEvents"),revision:desktopRevision};
    const r=await ask("virtual",{path:source.path,events});
    if(!currentDesktop(source))return false;
    last={...source,texts:r.texts};picture("desktopImage",r.image);
    return true;
  }
  bind("startDesktop",async()=>{await desktop();});
  bind("backDesktop",async()=>{await desktop(rows=>rows.slice(0,-1));});
  bind("clearDesktop",clearDesk);
  const event=e=>desktop(rows=>[...rows,e]);
  $("desktopImage").onclick=e=>{
    const rect=e.currentTarget.getBoundingClientRect();
    const x=Math.floor(1024*(e.clientX-rect.left)/rect.width),y=Math.floor(688*(e.clientY-rect.top)/rect.height);
    run(async()=>{await event({op:"click",x,y});});
  };
  bind("desktopSend",async()=>{
    const op=val("desktopOp"),arg=val("desktopArg"),win=val("desktopWin");
    const [x,y,a,b]=arg.trim().split(/\s+/).map(Number);
    const data={focus:{window:win},window:{window:win,x,y,w:a,h:b},drag:{x,y,toX:a,toY:b},
      key:{key:arg},type:{text:arg,window:win},up:{up:true},down:{up:false}};
    const applied=await event({op:["up","down"].includes(op)?"scroll":op,...data[op]});
    if(applied&&val("desktopArg")===arg)$("desktopArg").value="";
  });
  async function transfer(key){
    const source=last,text=source?.texts?.[key];
    if(!currentDesktop(source)||typeof text!=="string"||!text.trim()||text.length>40000)
      throw new Error("Bitte zuerst einen Text mit bis zu 40.000 Zeichen im gewählten Desktopfenster erzeugen.");
    const draft=val("officeBody");
    if(draft&&draft!==text&&!await window.askSetting($("desktopPanel"),"Office-Entwurf ersetzen?",
        "Den bisherigen Text durch den aktuellen "+(key==="editor"?"Projekttext":"Notiztext")+" aus dem Desktop ersetzen?"))return;
    if(!currentDesktop(source)||val("officeBody")!==draft)return;
    officeSource(text);
    $("officeBody").closest("details").open=true;$("officeBody").focus();
  }
  bind("editorToDoc",()=>transfer("editor"));
  bind("notesToDoc",()=>transfer("notes"));
  function render(s,first){
    if(last&&last.path&&!s.files.includes(last.path))invalidateDesktop();
    options("flowPath",[["","Keine Quelle"],...s.files.map(x=>[x,x])]);
    returns(s.organizer.results);
    $("devCodex").hidden=!s.organizer.codex;
    if(first){
      commit([]);parts(sample,"");cleanPage();clearDesk();
      for(const b of boxes)b.checked=!["md","scad","stl"].includes(b.value);
    }
  }
  function reset(){
    steps=[];dev=null;partPath="";cleanPage();clearDesk();
    empty("flowPath","flowRows","flowOutput","devReturns","partsSource");
  }
  return {render,reset,load,dirty};
};
