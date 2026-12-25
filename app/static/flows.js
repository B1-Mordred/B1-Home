"use strict";
window.flowUI=({ask,apply,bind,options,action,block,empty,val,show,run,reload})=>{
  const sample={"parts":[{"name":"Grundplatte","shape":"box","size":[90,80,6],"holes":[{"diameter":6,"radius":29,"count":4,"angle":45}],"cuts":[{"shape":"box","size":[12,10,9],"at":[0,0,-1]}]},{"name":"Klemmring","shape":"cylinder","diameter":40,"height":20,"at":[0,0,6],"holes":[{"diameter":30}]}]};
  const pretty=obj=>JSON.stringify(obj,null,2);
  const title={virtual:"Desktop",interactive:"HTML-Formular",cad:"Konstruktion",document:"Bericht",develop:"Entwicklung",organize:"Sortieren",office:"Bearbeitung"};
  const parse=(id,initial="[]")=>JSON.parse(val(id).trim()||initial);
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
  function load(rows){
    if(!Array.isArray(rows)||rows.length>8||rows.some(r=>!r||!Object.hasOwn(title,r.mode)))
      throw new Error("Bitte bis zu acht gültige Schritte auswählen.");
    steps=rows;
    $("flowAuto").checked=false;manual();
    empty("flowRows","flowOutput");
    $("flowJson").value=pretty(steps);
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
  const add=step=>load([...steps,step]);
  bind("findFlowFile",async()=>{
    const r=await ask("findFiles",{term:val("flowFilter")});
    options("flowPath",[["","Keine Quelle"],...r.paths.map(x=>[x,x])]);
    if(r.count===1)$("flowPath").value=r.paths[0];
    return r.paths.length+" von "+r.count+" Treffern zur Auswahl.";
  });
  bind("replaceFlow",()=>load(parse("flowJson")));
  bind("clearFlow",()=>load([]));
  async function propose(model){
    const r=await ask("suggest",{model,goal:val("flowGoal"),path:path(),name:name("")});
    load(r.steps);return r.text;
  }
  bind("proposeFlow",()=>propose(false));
  bind("modelFlow",()=>propose(true));
  bind("executeFlow",async()=>{
    if(val("flowJson")!==pretty(steps))throw new Error("Geänderte Schritte zuerst aktualisieren.");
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
    const prev=steps.at(-1);
    if(prev?.mode==="office"&&prev.path===edit.path&&prev.name===edit.name){
      edit.changes.unshift(...prev.changes);edit.pdf||=prev.pdf;load([...steps.slice(0,-1),edit]);
    }else add(edit);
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
    const f=val("reportType");
    add({mode:"document",format:f==="pdf"?"docx":f,body:val("reportBody")||"{{bericht}}",
      name:val("reportName")||"Pruefbericht",pdf:f==="pdf"});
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
    load([{...dev,changes:parse("devChanges","{}"),apply:$("devApply").checked}]);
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
  function cleanPage(){
    clearImage("dynamicImage");empty("dynamicText");$("dynamicEvents").value="[]";
    $("dynamicValue").value=$("dynamicTarget").value="";
  }
  bind("dynamicClear",cleanPage);
  bind("dynamicToFlow",()=>{
    if(val("dynamicUrl").trim()||!val("appPath"))throw new Error("Nur lokale HTML-Dateien als Ablaufschritt möglich.");
    add({mode:"interactive",path:val("appPath"),events:parse("dynamicEvents"),name:"Formular-"+(steps.length+1)});
    show("flows");
  });
  bind("desktopToFlow",()=>{
    add({mode:"virtual",path:val("appPath"),field:val("desktopWin"),events:parse("desktopEvents"),name:"Fenster-"+(steps.length+1)});
    show("flows");
  });
  bind("addDynamic",()=>{
    const steps=parse("dynamicEvents");
    steps.push({op:val("dynamicAction"),target:val("dynamicTarget"),value:val("dynamicValue")});
    $("dynamicEvents").value=pretty(steps);$("dynamicValue").value="";
  });
  bind("dynamicRun",async()=>{
    const url=val("dynamicUrl").trim();
    if(!url&&!val("appPath"))throw new Error("Lokale HTML-Datei auswählen oder HTTPS-Adresse angeben.");
    clearImage("dynamicImage");empty("dynamicText");
    const r=await ask("interactive",{url,path:url?"":val("appPath"),events:parse("dynamicEvents")});
    $("dynamicText").textContent="Fremdinhalte · "+r.count+" Schritte\n"+r.text+"\n"+pretty(r.fields);
    picture("dynamicImage",r.image);
  });
  function clearDesk(){
    last=null;clearImage("desktopImage");$("desktopEvents").value="[]";$("desktopArg").value="";
  }
  async function desktop(events){
    last=null;clearImage("desktopImage");$("desktopEvents").value=pretty(events);
    const r=await ask("virtual",{path:val("appPath"),events});
    last=r.texts;picture("desktopImage",r.image);
  }
  bind("startDesktop",()=>desktop(parse("desktopEvents")));
  bind("backDesktop",()=>desktop(parse("desktopEvents").slice(0,-1)));
  bind("clearDesktop",clearDesk);
  const event=e=>desktop([...parse("desktopEvents"),e]);
  $("desktopImage").onclick=e=>{
    const rect=e.currentTarget.getBoundingClientRect();
    const x=Math.floor(1024*(e.clientX-rect.left)/rect.width),y=Math.floor(688*(e.clientY-rect.top)/rect.height);
    run(()=>event({op:"click",x,y}));
  };
  bind("desktopSend",async()=>{
    const op=val("desktopOp"),arg=val("desktopArg"),win=val("desktopWin");
    const [x,y,a,b]=arg.trim().split(/\s+/).map(Number);
    const data={focus:{window:win},window:{window:win,x,y,w:a,h:b},drag:{x,y,toX:a,toY:b},
      key:{key:arg},type:{text:arg},up:{up:true},down:{up:false}};
    await event({op:["up","down"].includes(op)?"scroll":op,...data[op]});
    $("desktopArg").value="";
  });
  function transfer(key){
    if(!last||last[key].length>40000)throw new Error("Bitte zuerst einen Text mit bis zu 40.000 Zeichen erzeugen.");
    $("officeBody").value=last[key];
    $("officeBody").closest("details").open=true;$("officeBody").focus();
  }
  bind("editorToDoc",()=>transfer("editor"));
  bind("notesToDoc",()=>transfer("notes"));
  function render(s,first){
    options("flowPath",[["","Keine Quelle"],...s.files.map(x=>[x,x])]);
    returns(s.organizer.results);
    $("devCodex").hidden=!s.organizer.codex;
    if(first){
      load([]);parts(sample,"");cleanPage();clearDesk();
      for(const b of boxes)b.checked=!["md","scad","stl"].includes(b.value);
    }
  }
  function reset(){
    steps=[];dev=null;partPath="";cleanPage();clearDesk();
    empty("flowPath","flowRows","flowOutput","devReturns","partsSource");
  }
  return {render,reset,load};
};
