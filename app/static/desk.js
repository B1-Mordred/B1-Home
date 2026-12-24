"use strict";
(() => {
  const panel=$("desk"),msg=$("deskMessage"),val=id=>$(id).value;
  let state=null, ctrl=null,epoch=0,original=null,job=null;
  const row=()=>element("div",undefined,"row");
  const block=(parent,title,subtitle)=>{
    const card=element("section",undefined,"card");
    card.append(element("strong",title));
    if(subtitle)card.append(element("small",subtitle));
    parent.append(card);
    return card;
  };
  const time=t=>new Date(t*1000).toLocaleString("de-DE");
  const info=(s,error=false)=>{msg.textContent=s;msg.setAttribute("role",error?"alert":"status");};
  const empty=(...ids)=>ids.forEach(id=>$(id).replaceChildren());
  const textBox=(title,body)=>{
    const node=element("details");
    node.append(element("summary",title),element("p",body));
    return node;
  };
  window.showEvidence=(parent,refs)=>{
    const box=element("div",undefined,"evidence");
    refs.forEach((r,i)=>{
      const part=textBox("["+(i+1)+"] "+r.name+" · "+r.location,r.body);
      if(r.hash)part.append(element("small","Stand "+r.hash.slice(0,12)));
      box.append(part);
    });
    parent.append(box);
  };
  const sections=[...$("deskNav").querySelectorAll("button")];
  const show=id=>{
    sections.forEach(b=>{
      const chosen=b.dataset.panel===id;
      $(b.dataset.panel).hidden=!chosen;
      b.setAttribute("aria-current",String(chosen));
    });
    panel.scrollTop=0;
  };
  sections.forEach(b=>b.onclick=()=>show(b.dataset.panel));
  function reset(){
    epoch++;ctrl?.abort();ctrl=null;state=null;original=null;job=null;
    for(const i of panel.querySelectorAll("input,textarea"))if(i.type==="checkbox")i.checked=false;else i.value="";
    for(const i of panel.querySelectorAll("details"))i.open=false;
    for(const i of panel.querySelectorAll("select"))i.selectedIndex=0;
    $("startAt").disabled=$("period").disabled=false;
    empty("deskProject","folder","docList","evidence","planList","planDetail","tips","inbox","catalog",
          "timerList","audit","programResult","toolPath","sharedNote","taskPath","timerVersion","taskProgram",
          "localLinks","advice","githubStatus","deskMessage");
  }
  window.deskReset=()=>{if(panel.open)panel.close();reset();};
  window.deskScope=s=>{if(state&&(!s.desk||state.project!==s.project))window.deskReset();};
  panel.onclose=reset;
  $("deskClose").onclick=()=>panel.close();
  function options(id,values){
    const old=val(id);
    $(id).replaceChildren(...values.map(([k,label])=>new Option(label,k)));
    if(values.some(([k])=>String(k)===old))$(id).value=old;
  }
  const apps=[["text","Datei lesen"],["markdown","Pandoc · Markdown in Text"],
      ["statistics","Zählen · Zeilen, Wörter, Byte"],["pdf","PDF-Text"],["browser","Chromium · HTML durchsuchen"]];
  for(const id of ["toolApp","taskApp"])options(id,apps);
  async function sendAction(action,data={}){
    const mark=epoch;
    const r=await api("desk",{...data,action,project:state.project},ctrl?.signal);
    const out=await r.json();
    if(mark!==epoch||!panel.open)throw new DOMException("Abbruch","AbortError");
    return out;
  }
  async function run(fn){
    if(ctrl)return;
    const token=new AbortController();ctrl=token;
    info("Wird verarbeitet …");
    try{
      const answer=await fn();
      if(ctrl===token)info(answer||"");
    }catch(e){if(ctrl===token)info(e.name==="AbortError"?"Abgebrochen":e.message,true);}
    finally{if(ctrl===token)ctrl=null;}
  }
  const bind=(id,fn)=>$(id).onclick=()=>run(fn);
  const action=(label,fn)=>actionButton(label,()=>run(fn));
  async function reload(){
    const mark=epoch;
    const s=await (await api("desk",undefined,ctrl?.signal)).json();
    if(mark!==epoch||!active||!panel.open)return;
    if(state&&s.project!==state.project){window.deskReset();return;}
    state=s;
    render(s);
    return s.warning||(!s.studio?"Anwendungsdienst wird vorbereitet.":"");
  }
  $("work").onclick=()=>{
    if(!active)return;
    panel.showModal();
    show($("work").textContent.includes("·")?"rules":"sources");
    run(reload);
  };
  bind("deskReload",reload);
  function confirmAction(preview){
    const box=$("confirm");
    $("confirmTitle").textContent="Aktion freigeben?";
    $("preview").textContent=preview;
    box.returnValue="no";
    return new Promise(resolve=>{
      box.onclose=()=>{
        box.onclose=null;
        $("preview").textContent="";
        resolve(box.returnValue==="yes");
      };
      box.showModal();
    });
  }
  async function change(op,data={}){
    const preview=await sendAction(op,data);
    if(!await confirmAction(preview.preview)||!panel.open){
      if(panel.open)await sendAction("discard");
      return "Verworfen.";
    }
    const out=await sendAction("confirm",{token:preview.token});
    if(op==="write")original={path:data.path,hash:out.hash};
    if(op==="disable"||op==="unlink")empty("evidence");
    if(op==="deletePlan"){job=null;empty("planDetail");}
    if(op==="enable"||op==="rescan")await sendAction("scan");
    await reload();
    return out.text;
  }
  function render(s){
    $("deskProject").textContent="B1  /  "+s.project;
    $("autoDocs").checked=s.autoDocs;
    $("folder").textContent=".local/workspace/"+s.project+"/";
    $("indexToggle").textContent=s.watch?"Index entfernen":"Ordner freigeben";
    $("scan").disabled=$("rescan").disabled=!s.watch;
    $("docCount").textContent="Quellen und Notizen · "+s.docs.length;
    empty("docList","planList","catalog","tips","inbox","timerList","audit");
    for(const d of s.docs){
      const el=block($("docList"),d.name,d.state+" · "+d.chunks+" Abschnitte · "+d.indexed+" mit Vektor");
      if(d.name.startsWith("Notiz/"))el.append(action("Verknüpfung lösen",()=>change("unlink",{id:d.id})));
    }
    options("sharedNote",entries.map(n=>[n.id,n.body.slice(0,60)]));
    $("includeNote").disabled=!entries.length;
    for(const plan of s.plans){
      const el=block($("planList"),"#"+plan.id+" · "+plan.goal,plan.status+" · "+time(plan.created));
      const buttons=row();
      buttons.append(action("Details",()=>inspect(plan.id)));
      if(["Läuft","Wartet"].includes(plan.status)){
        buttons.append(action("Abbrechen",async()=>{await sendAction("cancel",{id:plan.id});await reload();}));
      }else{
        buttons.append(action("Erneut ausführen",async()=>{await sendAction("retry",{id:plan.id});await reload();}),
          action("Löschen",()=>change("deletePlan",{id:plan.id})));
      }
      el.append(buttons);
    }
    const files=s.files.map(n=>[n,n]);
    options("toolPath",files);options("taskPath",[["","Keine Datei"],...files]);
    $("importSource").disabled=$("saveFile").disabled=$("patchFile").disabled=!s.writes;
    $("githubStatus").textContent=s.github?"Extern · "+s.github+" / "+s.branch+" · Export nur als neuer Branch.":"Ausgeschaltet. Lokale Patches sind offline möglich.";
    $("ghWrite").disabled=$("ghRead").disabled=!s.github;
    $("design").disabled=!s.python;
    options("taskProgram",[["","Ohne Skill"],...s.programs.filter(x=>x.status==="aktiv").map(t=>[t.id,t.name+" v"+t.revision])]);
    options("timerVersion",[["","Keine Version"],...s.programs.filter(x=>x.status==="aktiv").map(t=>[t.id,t.name+" v"+t.revision])]);
    for(const t of s.programs){
      const id=t.id, el=block($("catalog"),t.name+" · v"+t.revision+" · "+t.status,
         t.tests+" Tests · "+t.runs+" Läufe · "+t.failures+" Fehler · zuletzt "+t.ms+" ms");
      el.append(textBox("Python prüfen",t.code));
      if(t.sample)el.append(textBox("Testbeispiel",t.sample+"\n→\n"+t.expected));
      const buttons=row();
      const cmd=(label,op)=>buttons.append(action(label,()=>change(op,{id})));
      if(t.status==="aktiv"){
        buttons.append(action("Mit Eingabetext ausführen",async()=>{
          $("programResult").textContent=(await sendAction("run",{id,body:val("programInput")})).text;
          await reload();
        }));
        cmd("Pausieren","pauseProgram");
        if(t.parent)cmd("Zurücksetzen","revert");
      }
      if(["Pausiert","Entwurf"].includes(t.status))buttons.append(action("Isoliert testen",async()=>{
        await sendAction("test",{id});await reload();
      }));
      if(t.status==="Geprüft")cmd("Aktivieren","activate");
      buttons.append(actionButton("Neue Version",()=>{$("programName").value=t.name;$("programGoal").focus();}));
      cmd("Alle Versionen löschen","deleteProgram");
      el.append(buttons);
    }
    for(const tip of s.tips)$("tips").append(element("p",tip,"card"));
    for(const a of s.alerts){
      const el=block($("inbox"),(a.seen?"":"● ")+a.title,time(a.created));
      el.append(element("p",a.body));
    }
    $("addTimer").disabled=!s.automation;
    for(const t of s.timers){
      const el=block($("timerList"),t.kind+" · "+(t.enabled?"Aktiv":"Inaktiv"),
           (t.event|| (t.due?time(t.due):"Beendet"))+(t.period?" · "+t.period/60+" min":""));
      el.append(element("p",t.body));
      if(t.due||t.event)el.append(action(t.enabled?"Pausieren":"Fortsetzen",()=>change(t.enabled?"pauseTimer":"resumeTimer",{id:t.id})));
      el.append(action("Löschen",()=>change("removeTimer",{id:t.id})));
    }
    for(const r of s.log)$("audit").append(element("p",time(r.created)+" · "+r.action+" · "+r.outcome));
  }
  $("autoDocs").onchange=()=>run(async()=>{
    const r=await sendAction("autoDocs",{enabled:$("autoDocs").checked});return r.text;
  });
  bind("importSource",async()=>{
    const file=$("sourceFile").files[0];
    if(!file||file.size>8*1024*1024)throw new Error("Datei bis 8 MiB auswählen.");
    const mark=epoch;
    const url=await new Promise((resolve,reject)=>{
      const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.readAsDataURL(file);
    });
    if(mark!==epoch)return;
    const result=await change("import",{path:file.name,data:url.split(",")[1]});
    $("sourceFile").value="";
    if(state?.watch){await sendAction("scan");await reload();}
    return result;
  });
  bind("indexToggle",()=>change(state.watch?"disable":"enable"));
  bind("scan",async()=>{await sendAction("scan");return reload();});
  bind("rescan",()=>change("rescan"));
  bind("includeNote",()=>change("note",{id:val("sharedNote")}));
  async function find(ask){
    const out=await sendAction(ask?"ask":"find",{term:val("localTerm")});
    const box=$("evidence");box.replaceChildren();
    if(ask)box.append(element("p",out.answer));
    if(out.edges?.length){
      box.append(element("h2","Beziehungen · aus Text abgeleitet"));
      for(const edge of out.edges){
        const line=row();
        const vertex=name=>action(name,async()=>{$("localTerm").value=name;return find(false);});
        line.append(vertex(edge.subject),element("span",edge.relation+" →"),vertex(edge.object),
           element("small",edge.name+" · "+edge.location));
        box.append(line);
      }
    }
    window.showEvidence(box,out.refs);
    if(!out.refs.length&&!out.edges?.length&&!ask)box.append(element("p","Keine Fundstelle."));
    return out.engine||"";
  }
  bind("findLocal",()=>find(false));bind("askLocal",()=>find(true));
  async function inspect(id){
    const a=await sendAction("inspect",{id});job=id;
    const box=$("planDetail");box.replaceChildren();
    block(box,"#"+a.id+" · "+a.status,a.criterion?"Prüfbegriffe · "+a.criterion:a.goal);
    a.steps.forEach((s,i)=>{
      const r=block(box,(i+1)+". "+s.question,s.state+" · "+(s.used||s.model)+(s.needs.length?" · benötigt "+s.needs.join(", "):""));
      if(s.answer)r.append(element("p",s.answer));
    });
    box.append(element("p",a.result));
    window.showEvidence(box,a.refs);
    if(a.status==="Abgeschlossen")box.append(actionButton("Zur Dateiablage",()=>{
      $("editor").value=a.result+"\n\n"+a.refs.map((r,i)=>"["+(i+1)+"] "+r.name+" · "+r.location).join("\n");
      $("targetFile").value="Auftrag-"+a.id+".md";original=null;show("tools");
    }));
  }
  bind("runGoal",async()=>{
    const r=await sendAction("start",{goal:val("goal"),criterion:val("criterion"),grounded:$("grounded").checked,
      path:val("taskPath"),app:val("taskApp"),program:Number(val("taskProgram"))||null});
    await reload();await inspect(r.id);return r.text;
  });
  setInterval(()=>{
    if(!ctrl&&panel.open&&state&&!$("tasks").hidden&&state.plans.some(p=>["Läuft","Wartet"].includes(p.status)))
      run(async()=>{await reload();if(job&&state.plans.some(p=>p.id===job))await inspect(job);});
  },4000);
  async function applyTool(){
    const path=val("toolPath"), app=val("toolApp");
    const out=await sendAction("tool",{path,app,term:val("toolTerm")});
    original={path,hash:out.hash};
    $("targetFile").value=app==="text"&&!out.truncated?path:"Ergebnis.txt";
    $("editor").value=out.text;
    empty("localLinks","advice");
    for(const link of out.links)if(state.files.includes(link))$("localLinks").append(action(link,()=>{
      $("toolPath").value=link;return applyTool();
    }));
    return out.label+(out.truncated?" · Auszug gekürzt":"");
  }
  bind("runTool",applyTool);
  $("stopTool").onclick=()=>ctrl?.abort();
  bind("clearEditor",()=>{original=null;$("editor").value=$("targetFile").value="";empty("localLinks","advice");});
  const file=()=>({path:val("targetFile"),body:val("editor")});
  bind("saveFile",()=>change("write",{...file(),expected:original?.path===val("targetFile")?original.hash:null}));
  bind("patchFile",()=>change("patch",file()));
  bind("ghRead",async()=>{
    const r=await sendAction("github",{path:val("githubPath")});
    $("editor").value=r.text;$("targetFile").value="";original=null;return "GitHub · ungeprüfter Inhalt · "+r.sha;
  });
  bind("ghWrite",()=>change("publish",{name:val("githubPath"),path:val("githubPath"),body:val("editor")}));
  bind("screen",async()=>{
    const mark=epoch;
    const share=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
    const video=document.createElement("video");video.muted=true;
    const canvas=document.createElement("canvas");
    try{
      video.srcObject=share;await video.play();
      if(epoch!==mark||!panel.open)return;
      const scale=Math.min(1,1800/video.videoWidth,1300/video.videoHeight);
      canvas.width=video.videoWidth*scale;canvas.height=video.videoHeight*scale;
      canvas.getContext("2d").drawImage(video,0,0,canvas.width,canvas.height);
    }finally{share.getTracks().forEach(t=>t.stop());video.srcObject=null;}
    const r=await sendAction("screen",{png:canvas.toDataURL("image/png").split(",")[1]});
    $("editor").value=r.text;original=null;$("targetFile").value="";return r.label;
  });
  bind("situation",async()=>{
    const r=await sendAction("context",{body:val("editor")});$("advice").textContent=r.text;return r.label;
  });
  bind("design",async()=>{
    const r=await sendAction("design",{name:val("programName"),goal:val("programGoal"),sample:val("sample"),
                             expected:val("expected")||null});
    await reload();return r.text;
  });
  $("event").onchange=()=>{$("period").disabled=$("startAt").disabled=!!val("event");};
  bind("addTimer",()=>change("timer",{kind:val("timerKind"),body:val("timerBody"),
      due:val("event")?1:Math.floor(new Date(val("startAt")).getTime()/1000),event:val("event"),
      period:val("event")?0:Number(val("period")),program:Number(val("timerVersion"))||null}));
  bind("markSeen",async()=>{await sendAction("seen");return reload();});
  bind("clearAlerts",()=>change("clearAlerts"));
})();
