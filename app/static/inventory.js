"use strict";
window.inventoryUI=({panel,sendAction,confirmAction,action,bind,options,block,reload,run})=>{
  const el=k=>$("inv"+k), get=k=>el(k).value.trim(), set=(k,v)=>el(k).value=v;
  const number=k=>el(k).valueAsNumber, text=(k,v,state)=>k==="Status"?viewState(el(k),v,state):el(k).textContent=v, hide=(k,v)=>el(k).hidden=v;
  const on=(k,f)=>bind("inv"+k,f), call=(verb,value={})=>sendAction("inventory",{verb,value});
  const ref=r=>({id:r.id,rev:r.rev});
  let generation=0,data=null,row=null,importing=null,filter="all",before=0,focus=null;
  let capture=0, stream=null, picker=null;
  function stop(){
    capture++;picker=null;
    stream?.getTracks().forEach(t=>t.stop());stream=null;
  }
  window.addEventListener("pagehide",stop);
  document.addEventListener("visibilitychange",()=>{if(document.hidden)stop();});
  const clearImage=k=>{hide(k,true);el(k).removeAttribute("src");};
  const image=(k,encoded)=>{el(k).src="data:image/jpeg;base64,"+encoded;hide(k,false);};
  function reset(){
    stop();clearImage("Image");clearImage("Preview");
    for(const id of ["Commitments","Audit","Shopping","Advice","DocLinks","Excerpt","Docs","Alternatives","Bill","BillTitle","ScanInfo","OverviewTitle"])text(id,"");
    set("Props","");set("Aliases","");
    generation++;data=row=importing=focus=null;filter="all";
    hide("Movement",true);el("Move").disabled=true;
    hide("Body",true);hide("New",true);hide("Reconcile",true);
    for(const id of ["Status","List","Title","Balance","Meta","Events","Bins","Grants","Places","Node","Relation"])text(id,"");
    for(const field of $("inventory").querySelectorAll("input"))field.value="";
    for(const box of $("inventory").querySelectorAll("details"))box.open=false;
  }
  async function enter(){
    const next=focus||row?.id;
    const search=focus?"":get("Search");
    const mode=focus?"all":filter;
    reset();
    const mark=generation;
    text("Status","Bestände werden geladen …","loading");
    try{
      const result=await call("view");
      if(mark!==generation||panel.dataset.section!=="inventory")return;
      if(!result.level){text("Status","Inventar und Gedächtnis unter Autonomie freigeben.","empty");return;}
      data=result;hide("Body",false);hide("New",data.level<2);
      const active=data.items.filter(r=>!r.archived);
      const places=[...new Set(active.flatMap(r=>Object.keys(r.bins)))].sort();
      text("Status",active.length+" Artikel  ·  "+places.length+(places.length===1?" Lagerort":" Lagerorte")+"  ·  "+active.filter(r=>r.missing).length+" unter Minimum");
      el("Places").replaceChildren(...places.map(k=>new Option(k,k)));
      options("invUnit",data.units.map(unit=>[unit,unit]));
      options("invNode",data.nodes.map(n=>[n.name,n.name+" · Bedarf "+n.need]));
      hide("Workbench",!data.nodes.length);
      filter=mode;set("Search",search);
      summary(active);
      choose(data.items.find(r=>r.id===next&&!r.archived)||null);
    }catch{if(generation===mark){reset();text("Status","Inventar konnte nicht geladen werden. Bitte aktualisieren.","error");}}
  }
  on("Reconcile",async()=>{
    const ident=focus;
    await enter();
    if(!data||panel.dataset.section!=="inventory")return;
    if(!ident||row?.id!==ident)return "Bestand neu gelesen. Betroffenen Artikel vor einer weiteren Änderung prüfen.";
    return "Bestand neu gelesen · "+row.stock+" "+row.unit+". "+
      (row.own?"Buchungsjournal prüfen.":"Journal im Eigentümerprojekt prüfen lassen.")+" Keine Buchung wiederholt.";
  });
  const unavailable=e=>e.reason==="connectionLost"||e instanceof TypeError||e instanceof SyntaxError||e.name==="NetworkError";
  async function invalidSelection(error,mark){
    if(mark!==generation)return;
    if(error.reason==="inventoryChanged"){
      const current=row?.id;
      reset();focus=current;
      await enter();
    }else if(unavailable(error)){
      reset();text("Status","Freigabe nicht prüfbar. Inventar aktualisieren und Bestand kontrollieren.","error");
    }
  }
  async function save(op,args){
    const mark=generation;
    let preview;
    try{preview=await call(op,args);}
    catch(e){
      if(mark!==generation)return;
      if(e.reason==="articleCode"&&["create","import","edit"].includes(op))
        e.field=el(op==="edit"?"EditCode":"Code");
      await invalidSelection(e,mark);
      throw e;
    }
    if(mark!==generation)return;
    let ok,code;
    $("stepUp").hidden=false;$("extraCode").value="";
    if(preview.image)image("Preview",preview.image);
    try{ok=await confirmAction(preview.preview);code=$("extraCode").value;}
    finally{clearImage("Preview");$("stepUp").hidden=true;$("extraCode").value="";}
    if(generation!==mark)return;
    if(!ok){await sendAction("discard");return "Verworfen.";}
    let r;
    try{r=await sendAction("confirm",{token:preview.token,code});}
    catch(e){
      if(mark!==generation)return;
      if(e.reason==="confirmationUnknown"||unavailable(e)){
        reset();focus=args.id||null;
        const hint="Bestätigung unklar. Die Änderung kann bereits erfolgt sein. Bestand neu lesen und vor einer weiteren Buchung das Journal prüfen.";
        text("Status",hint,"error");hide("Reconcile",false);
        throw new Error(hint);
      }
      await invalidSelection(e,mark);throw e;
    }
    if(mark!==generation)return;
    focus=r.id;
    await reload();
    return r.text;
  }
  const filters=el("Filters").querySelectorAll("button");
  for(const button of filters)button.onclick=()=>{filter=button.dataset.filter;choose(null);};
  function list(){
    for(const b of filters)b.setAttribute("aria-pressed",String(filter===b.dataset.filter));
    const query=get("Search").toLowerCase();
    const items=data.items.filter(r=>(filter==="archived"?r.archived:!r.archived)&&
      (filter!=="low"||r.buy)&&(filter!=="asset"||r.kind==="asset")&&
      [r.name,r.code,r.serial||"",...r.aliases||[],...Object.values(r.properties||{}),...Object.keys(r.bins)].some(v=>v.toLowerCase().includes(query)));
    el("List").classList.toggle("emptyState",!items.length);
    text("List",items.length?"":"Keine passenden Artikel.");
    for(const r of items){
      const b=actionButton("",()=>{choose(r);if(matchMedia("(max-width:760px)").matches)el("Detail").scrollIntoView();});
      const location=Object.keys(r.bins).join(", ");
      b.setAttribute("aria-current",String(r===row));
      b.append(element("strong",r.name),element("span",r.stock+" "+r.unit),
        element("small",[r.code,location,r.own?"":"geteilt"].filter(Boolean).join(" · ")));
      if(r.missing&&!r.archived)b.append(element("small",r.missing+" "+r.unit+(r.missing===1?" fehlt":" fehlen"),"due"));
      el("List").append(b);
    }
    return items;
  }
  el("Search").oninput=()=>choose(null);
  el("Search").onkeydown=e=>{
    if(e.key!=="Enter")return;
    e.preventDefault();
    const exact=list().filter(r=>r.code===get("Search").toUpperCase());
    if(exact.length===1)choose(exact[0]);
  };
  function choose(active){
    stop();clearImage("Image");
    row=active;importing=null;list();relation();
    for(const id of ["Plan","Catalog","Pictures"])el(id).open=false;
    for(const id of ["Commitments","DocLinks","Excerpt","Docs","Alternatives"])text(id,"");
    for(const id of ["Due","Serial","Props","Aliases","Term","Buy","Hold"])set(id,"");
    hide("Empty",!!row);hide("Create",true);hide("Selected",!row);
    for(const id of ["Log","Change","Share"])el(id).open=false;
    for(const id of ["Events","Grants","Bins"])text(id,"");
    if(!row)return;
    const canEdit=data.level>=2&&row.own&&!row.archived;
    hide("Change",!canEdit);hide("Share",!canEdit);hide("Log",!row.own);
    hide("Movement",row.level<2||!!row.archived);hide("Restore",!row.archived||!row.own||data.level<2);
    el("Move").disabled=row.level<2||!!row.archived;
    text("Meta",[row.kind==="asset"?"Einzelgegenstand":"Verbrauchsmaterial",row.code,
      row.archived?"Archiv":row.own?"Eigener Artikel":row.mode==="read"||row.level<2?"Freigabe zum Lesen":"Zur Buchung freigegeben"].join("  ·  "));
    hide("Plan",row.level<2||!!row.archived);
    hide("Catalog",!row.own||!!row.archived);
    hide("Pictures",!data.vision||!row.own||!!row.archived||(!canEdit&&!row.photo));
    hide("PictureEdit",!canEdit);hide("RemovePhoto",!row.photo);
    el("Attributes").disabled=!canEdit;hide("UpdateCatalog",!canEdit);
    text("Commitments","Bedarf gesamt "+row.demand+" · reserviert "+row.reserved+" · davon hier "+row.mine+
      " · verfügbar für dieses Projekt "+row.available+" "+row.unit+
      (row.need?" · Projektbedarf "+row.need+" · nach übriger Planung verfügbar "+row.planned:"")+
      (row.usage?" · Verbrauch in 30 Tagen "+row.usage+" · Reichweite ca. "+row.days+" Tage":""));
    set("Hold",row.mine);set("Buy",row.manual);
    hide("SerialBox",row.kind!=="asset");
    set("Serial",row.serial||"");set("Due",row.due||"");set("Term",row.publicTerm||"");
    set("Props",Object.entries(row.properties||{}).map(([k,v])=>k+" = "+v).join("\n"));
    set("Aliases",(row.aliases||[]).join("\n"));
    if(row.own){
      for(const alt of data.items){
        if(!alt.own||alt.archived||alt.id===row.id||alt.unit!==row.unit||alt.kind!==row.kind)continue;
        const chosen=row.alternatives?.includes(alt.id)||false;
        el("Alternatives").add(new Option(alt.name+" · "+alt.code,alt.id,chosen,chosen));
      }
      for(const doc of data.documents){
        const selected=row.documents.some(d=>d.id===doc.id);
        el("Docs").add(new Option(doc.name,doc.id,selected,selected));
        if(selected)el("DocLinks").append(action("Auszug · "+doc.name,async()=>{
          const res=await call("document",{id:active.id,document:doc.id});
          if(row===active)text("Excerpt",res.excerpt);
        }));
      }
    }
    text("Title",row.name);text("Balance",row.stock+" "+row.unit+"   ·   Minimum "+row.minimum);
    if(row.missing&&!row.archived)el("Balance").append(element("small",row.missing+" "+row.unit+" bis zum Mindestbestand","due"));
    for(const [k,v] of Object.entries(row.bins)){
      const line=element("div");line.append(element("span",k),element("strong",v+" "+row.unit));el("Bins").append(line);
    }
    set("EditName",row.name);set("EditCode",row.code);set("EditMin",row.minimum);
    el("Archive").disabled=!!row.stock;
    set("Project","");set("Mode","read");
    el("PriceGrant").checked=false;el("PriceGrant").disabled=!row.publicTerm;
    for(const [project,mode] of Object.entries(row.grants)){
      const card=block(el("Grants"),project,(mode==="read"?"Lesen":"Lesen und buchen")+(row.publicGrants.includes(project)?" · Suchbegriff geteilt":""));
      card.append(action("Entziehen",()=>save("grant",{...ref(active),project,mode:"revoke"}),true));
    }
    set("Op",row.stock?"out":"in");moveForm();
  }
  const lines=id=>get(id).split("\n").map(v=>v.trim()).filter(Boolean);
  on("UpdateCatalog",()=>{
    const props=lines("Props").map(line=>line.split("=").map(v=>v.trim()));
    if(props.some(pair=>pair.length!==2||!pair[0]||!pair[1])||new Set(props.map(pair=>pair[0])).size!==props.length)
      throw new Error("Eigenschaften jeweils als Name = Wert angeben.");
    return save("catalog",{...ref(row),serial:get("Serial"),due:get("Due"),aliases:lines("Aliases"),
      properties:Object.fromEntries(props),publicTerm:get("Term"),
      alternatives:Array.from(el("Alternatives").selectedOptions,v=>Number(v.value)),
      documents:Array.from(el("Docs").selectedOptions,v=>Number(v.value))});
  });
  on("Reserve",()=>save("reserve",{...ref(row),amount:number("Hold")}));
  on("Shop",()=>save("shop",{...ref(row),amount:number("Buy")}));
  on("Batch",()=>save("batch",{}));
  function summary(active){
    const bill=data.bill||[];
    hide("Materials",!bill.length);
    text("BillTitle","Stückliste · "+bill.length+" Positionen · "+bill.filter(v=>!v.id||v.gap).length+" offen");
    el("Batch").disabled=data.level<2||bill.some(v=>!v.id)||!bill.some(v=>v.held<Math.min(v.need,v.planned));
    for(const v of bill){
      const label=v.name+" · "+v.need+" Stück benötigt";
      if(!v.id){block(el("Bill"),label,"Bestand nicht verknüpft oder gesperrt.");continue;}
      const card=block(el("Bill"),label+" · "+v.code,
        "Nach Planung verfügbar "+v.planned+" · hier reserviert "+v.held+" · anderweitig reserviert "+v.other+
        (v.gap?" · Fehlmenge "+v.gap:" · gedeckt"));
      for(const a of v.alternatives)card.append(element("p","Möglicher Ersatz · "+a.amount+" × "+a.name+" ("+a.code+")"));
      card.append(actionButton("Artikel öffnen",()=>{
        filter="all";set("Search","");choose(active.find(r=>r.id===v.id));el("Detail").scrollIntoView();
      }));
    }
    const warnings=active.flatMap(r=>r.advice.map(note=>[r,note]));
    text("OverviewTitle","Einkaufsliste · "+data.shopping.length+" Positionen     /     Wartung und Verbrauch · "+warnings.length+" Hinweise");
    function add(id,r,info){
      el(id).append(actionButton(r.name+" · "+info,()=>{
        filter="all";set("Search","");choose(r);el("Detail").scrollIntoView();
      }));
    }
    for(const entry of data.shopping)add("Shopping",active.find(r=>r.id===entry.id),entry.amount+" "+entry.unit);
    for(const [r,note] of warnings)add("Advice",r,note);
    if(!warnings.length)text("Advice","Keine anstehenden Hinweise.");
    if(!data.shopping.length)text("Shopping","Kein offener Bedarf.");
    hide("Audit",!data.issues.length);
    if(data.issues.length)text("Audit","Journal oder Reservierungen prüfen · "+data.issues.join(", "));
    hide("Scanner",!data.vision);
    for(const k of ["ScanCamera","PhotoCamera"])hide(k,!data.camera||!navigator.mediaDevices?.getUserMedia);
  }
  el("Pictures").ontoggle=()=>{
    if(!el("Pictures").open){clearImage("Image");return;}
    const active=row;
    if(active?.photo)run(async()=>{
      const res=await call("readPicture",{id:active.id});
      if(row===active&&el("Pictures").open)image("Image",res.image);
    });
  };
  on("RemovePhoto",()=>save("removePicture",ref(row)));
  async function processImage(kind,source,encoded,mark){
    if(mark!==capture||!data?.vision)return;
    const value={source,image:encoded};
    if(kind==="photo")return save(kind,{...ref(row),...value});
    const result=await call("scan",value);
    if(mark!==capture)return;
    const found=data.items.find(r=>r.id===result.id);
    filter=found?.archived?"archived":"all";set("Search",result.code);
    if(found)choose(found);
    else if(!result.id&&data.level>=2){create();set("Code",result.code);el("Name").focus();}
    else choose(null);
    text("ScanInfo",result.code+(found?" · Artikel ausgewählt":" · Kein Treffer im aktuellen Bestand"));
  }
  function file(kind){
    stop();picker={kind,mark:capture};el("File").value="";el("File").click();
  }
  el("File").onchange=()=>{
    const selection=picker,f=el("File").files[0];picker=null;el("File").value="";
    if(selection&&f)run(async()=>{
      if(f.size>5*1024*1024||!["image/png","image/jpeg","image/webp"].includes(f.type))throw new Error("Bitte ein Bild bis 5 MB wählen.");
      const encoded=await new Promise((ok,fail)=>{
        const reader=new FileReader();reader.onerror=()=>fail(new Error("Bild nicht lesbar."));
        reader.onload=()=>ok(reader.result.split(",")[1]);reader.readAsDataURL(f);
      });
      return processImage(selection.kind,"file",encoded,selection.mark);
    });
  };
  async function snapshot(kind){
    stop();
    const mark=capture,video=document.createElement("video");
    video.muted=true;video.playsInline=true;
    const input=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:"environment"}},audio:false});
    let encoded;
    try{
      if(mark!==capture||document.hidden)return;
      stream=input;video.srcObject=input;
      await Promise.race([video.play(),new Promise((_,fail)=>setTimeout(()=>fail(new Error("Kamera nicht bereit.")),6000))]);
      if(mark!==capture||!video.videoWidth)return;
      const canvas=document.createElement("canvas"),ratio=Math.min(1,1536/Math.max(video.videoWidth,video.videoHeight));
      canvas.width=video.videoWidth*ratio;canvas.height=video.videoHeight*ratio;
      canvas.getContext("2d").drawImage(video,0,0,canvas.width,canvas.height);
      encoded=canvas.toDataURL("image/jpeg",.92).split(",")[1];
    }finally{
      input.getTracks().forEach(t=>t.stop());video.srcObject=null;
      if(stream===input)stream=null;
    }
    return processImage(kind,"camera",encoded,mark);
  }
  el("ScanFile").onclick=()=>file("scan");el("PhotoFile").onclick=()=>file("photo");
  on("ScanCamera",()=>snapshot("scan"));on("PhotoCamera",()=>snapshot("photo"));
  function moveForm(){
    const op=get("Op"),places=Object.keys(row.bins);
    hide("Destination",op!=="move");
    text("QtyLabel",op==="count"?"Gezählter Bestand":"Menge in "+row.unit);
    el("Amount").min=op==="count"?0:1;set("Amount",op==="count"?"":1);
    set("Target","");set("Origin",places.length===1?places[0]:"");
  }
  el("Op").onchange=moveForm;
  on("Move",()=>save(get("Op"),{...ref(row),amount:number("Amount"),place:get("Origin"),
    ...(get("Op")==="move"?{target:get("Target")}:{})}));
  on("Grant",()=>save("grant",{...ref(row),project:get("Project"),mode:get("Mode"),price:el("PriceGrant").checked}));
  on("Archive",()=>save("archive",ref(row)));
  on("Restore",()=>save("restore",ref(row)));
  on("Edit",()=>save("edit",{...ref(row),name:get("EditName"),code:get("EditCode"),minimum:number("EditMin")}));
  async function log(more=false){
    const active=row;
    const res=await call("history",{id:active.id,...(more?{before}:{})});
    if(row!==active)return;
    if(!more)text("Events","");
    for(const e of res.rows){
      block(el("Events"),e.detail,new Date(e.stamp*1000).toLocaleString("de-DE")+" · "+e.source+" · Bestand "+e.stock);
      before=e.rev;
    }
    hide("More",res.rows.length<50||before===1);
  }
  el("Log").ontoggle=()=>{if(el("Log").open&&row)run(()=>log());};
  on("More",()=>log(true));
  function create(node=null){
    choose(null);importing=node;hide("Create",false);hide("Empty",true);hide("ImportNote",!node);
    set("Name",node?.name||"");set("Kind","supply");set("Code","");set("Minimum",0);
    set("Start",node?.stock??0);set("Place","");set("Unit","Stück");
    for(const k of ["Name","Start","Unit"])el(k).disabled=!!node;
    el("Code").focus();
  }
  el("New").onclick=()=>create();
  el("Back").onclick=()=>choose(null);
  el("Kind").onchange=()=>{
    const asset=get("Kind")==="asset";
    el("Unit").disabled=!!importing||asset;
    if(asset){set("Unit","Stück");if(!importing)set("Start",1);}
  };
  on("Save",()=>{
    const base={kind:get("Kind"),minimum:number("Minimum"),code:get("Code"),place:get("Place")};
    return importing?save("import",{...base,node:importing.name,model:data.model}):
      save("create",{...base,name:get("Name"),amount:number("Start"),unit:get("Unit")});
  });
  const selectedNode=()=>data.nodes.find(n=>n.name===get("Node"));
  function relation(){
    const n=selectedNode();
    if(!n)return;
    const target=data.items.find(r=>r.id===n.item);
    text("Relation",n.linked?(target?"Verbunden mit "+target.name+" · "+target.code:"Verknüpfter Bestand nicht verfügbar."):
      "Bisheriger Projektbestand "+n.stock+" Stück. Beim Verbinden gilt nur die Menge im Inventar.");
    hide("Import",n.linked);hide("Unlink",!n.linked);
    hide("Link",!row||row.archived||row.unit!=="Stück"||n.linked);
  }
  el("Node").onchange=relation;
  el("Import").onclick=()=>create(selectedNode());
  on("Link",()=>save("link",{...ref(row),model:data.model,node:get("Node")}));
  on("Unlink",()=>save("unlink",{model:data.model,node:get("Node")}));
  return {reset,enter};
};

// Only render the server's scoped project projection. Never persist cards on this device.
window.assistanceUI=({panel,sendAction,confirmAction,action,block})=>{
  const root=$("assistance"), call=(verb,value={})=>sendAction("assistance",{verb,value});
  let generation=0,scope="",testTimer;
  const editors=new Map();
  const reset=()=>{generation++;scope="";clearTimeout(testTimer);editors.clear();root.replaceChildren();};
  const alive=mark=>mark===generation&&panel.open&&panel.dataset.section==="assistance";
  function drafts(saved){
    const values=new Map();
    for(const [key,{controls,base}] of editors){
      if(key===saved)continue;
      values.set(key,{base,values:controls.map(f=>f.value),focus:controls.indexOf(document.activeElement),
        open:controls[0].closest("details").open});
    }
    return {scope,values,open:[...root.children].filter(g=>g.open).map(g=>g.querySelector("summary").textContent)};
  }
  async function save(verb,value,section){
    const mark=generation,preview=await call(verb,value);
    if(!alive(mark))return;
    let ok,code;
    $("stepUp").hidden=false;$("extraCode").value="";
    try{ok=await confirmAction(preview.preview);code=$("extraCode").value;}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!alive(mark))return;
    if(!ok){await sendAction("discard");return "Verworfen.";}
    const r=await sendAction("confirm",{token:preview.token,code});
    if(alive(mark))await enter(section,drafts(verb==="editStep"?"editStep/"+value.id:verb));
    return r.text;
  }
  function group(name,opened){
    const g=element("details");
    g.append(element("summary",name));g.open=opened.includes(name);root.append(g);return g;
  }
  function field(g,label,choices=null,initial=""){
    const f=element(choices?"select":"input"),wrap=element("label",label);
    if(choices)for(const [v,t] of choices)f.append(new Option(t,v));
    if(typeof initial==="number"){f.type="number";f.min=1;}
    if(initial!=="")f.value=initial;
    wrap.append(f);g.append(wrap);
    const read=()=>f.type==="number"?f.valueAsNumber:f.value.trim();
    read.control=f;return read;
  }
  const date=t=>new Date(t*1000).toLocaleDateString("de-DE");
  const sentence=r=>[r.subject,r.relation,r.target].join(" ");
  async function enter(section="Arbeitsplan",resume=null){
    reset();
    const mark=generation;
    const status=element("p");
    root.append(status);viewState(status,"Projektassistenz wird geladen …","loading");
    try{
      const data=await call("view");
      if(!alive(mark))return;
      root.replaceChildren();
      scope=data.draftScope;
      if(!scope||resume?.scope!==scope)resume=null;
      const opened=resume?.open||[section];
      // Only registered editors survive this one successful save. No session storage or approvals.
      const editor=(key,fields,base="")=>{
        const controls=fields.map(f=>f.control),old=resume?.values.get(key);
        editors.set(key,{controls,base});
        if(!old||base!==old.base||controls.some((f,i)=>f.options&&![...f.options].some(o=>o.value===old.values[i])))return;
        controls.forEach((f,i)=>{f.value=old.values[i];});
        controls[0].closest("details").open=old.open;
        if(old.open&&old.focus>=0)controls[old.focus].focus();
      };
      const remove=(card,r,section)=>{if(data.level>=2)card.append(action("Löschen",()=>save("delete",{id:r.id},section)));};
      const work="Arbeitsplan",net="Wissensnetz",sources="Datenblätter und Änderungen",lab="Leseregeln";
      const plan=group(work,opened);
      plan.dataset.count=data.steps.length;
      const full=data.steps.length>=data.stepLimit;
      plan.append(element("p",data.steps.length+" von "+data.stepLimit+" Plätzen belegt."+
        (full?" Arbeitsplan voll. Nicht mehr benötigte Einträge nach Prüfung löschen. Erledigte Schritte belegen weiterhin Platz.":"")));
      plan.append(element("p","Schritte werden nach 365 Tagen gelöscht, auch wenn sie noch offen sind."));
      plan.append(element("p","In dieser Reihenfolge werden die Schritte mit freien Kalenderzeiten, der Stückliste und dem Inventar abgeglichen. Frage „Kann ich am kommenden Wochenende mein Projekt fertigstellen?“"));
      const toolsForPlan=[[0,"Keines"],...data.items.filter(r=>r.asset).map(r=>[r.id,r.name])];
      for(const [index,r] of data.steps.entries()){
        const tool=data.items.find(i=>i.id===r.item);
        const card=block(plan,r.name,(r.done?"Erledigt · ":"Offen · ")+r.minutes+" Min."+(r.item?" · "+(tool?.name||"Werkzeug prüfen"):""));
        card.append(element("small","Löschung am "+r.expiryDate+(r.expiring?" · Läuft in höchstens 7 Tagen ab.":"")));
        if(data.level>=2)card.append(action(r.done?"Wieder öffnen":"Erledigt",()=>save("finish",{id:r.id},work)));
        if(data.canPlan){
          const ref={id:r.id,version:data.stepVersion};
          for(const direction of [-1,1]){
            const move=action(direction<0?"Nach oben":"Nach unten",()=>save("moveStep",{...ref,direction},work));
            move.disabled=index+direction<0||index+direction>=data.steps.length;
            card.append(move);
          }
          const edit=element("details");edit.dataset.step=r.id;
          edit.append(element("summary","Bearbeiten"));
          const name=field(edit,"Schrittname",null,r.name),minutes=field(edit,"Minuten",null,r.minutes);
          const choices=r.item&&!tool?[[r.item,"Werkzeug nicht verfügbar · neu wählen"],...toolsForPlan]:toolsForPlan;
          const item=field(edit,"Werkzeugzuordnung",choices,String(r.item));
          editor("editStep/"+r.id,[name,minutes,item],JSON.stringify([r.name,r.minutes,r.item]));
          edit.append(action("Änderung prüfen",()=>save("editStep",{...ref,name:name(),minutes:minutes(),item:+item()},work)));
          card.append(edit);
        }
        remove(card,r,work);
      }
      if(data.canPlan){
        const name=field(plan,"Arbeitsschritt"),mins=field(plan,"Aufwand in Minuten",null,30);
        const tool=field(plan,"Werkzeug",toolsForPlan);
        editor("step",[name,mins,tool]);
        const add=action("Schritt ergänzen",()=>save("step",{name:name(),minutes:mins(),item:+tool()},work));
        add.disabled=full;plan.append(add);
      }
      const graph=group(net,opened),term=field(graph,"Begriff im Projekt"),hits=element("div");
      graph.dataset.count=data.links.length;
      editor("query",[term]);
      const render=rows=>{
        hits.replaceChildren();
        for(const r of rows)block(hits,sentence(r),[r.origin,r.trust,r.source,r.stamp?date(r.stamp):"",r.expires?"bis "+date(r.expires):""].filter(Boolean).join(" · "));
        if(!rows.length)hits.append(element("p","Keine passenden Beziehungen."));
      };
      graph.append(action("Verbindungen anzeigen",async()=>{
        const result=await call("view",{term:term()});if(alive(mark))render(result.edges);
      }),hits);if(!term())render(data.edges.slice(0,8));
      const docs=data.docs.map(r=>[r.id,r.name]);
      if(data.level>=2){
        const subject=field(graph,"Begriff"),relation=field(graph,"Beziehung",data.relations.map(v=>[v,v])),target=field(graph,"Ziel");
        const origin=field(graph,"Herkunft"),source=field(graph,"Beleg",[[0,"Manuell"],...docs]),days=field(graph,"Gültigkeit in Tagen",null,90);
        editor("link",[subject,relation,target,origin,source,days]);
        graph.append(action("Beziehung bestätigen",()=>save("link",{subject:subject(),relation:relation(),target:target(),origin:origin(),days:days(),document:+source()},net)));
      }
      for(const r of data.links)remove(block(graph,sentence(r),r.origin+" · "+(r.stale?"Beleg geändert, bitte prüfen":"bis "+date(r.expires))),r,net);
      const review=group(sources,opened);
      review.dataset.count=data.watches.length;
      if(!docs.length)review.append(element("p","Zuerst lokale Dokumente unter Quellen freigeben und einlesen."));
      else{
        const doc=field(review,"Projektdatei",docs),info=element("div");
        const item=field(review,"Zugeordneter Artikel",[]);
        let selection=0;
        const invalidate=()=>{selection++;info.replaceChildren();};
        const compare=action("Datenblatt vergleichen",async()=>{
          invalidate();
          const current=selection,args={item:+item(),document:+doc()};
          const result=await call("inspect",args);
          if(!alive(mark)||current!==selection||args.item!==+item()||args.document!==+doc())return;
          block(info,result.source+" · "+result.item,[result.note,...result.values].join(" · "));
        });
        const chooseDocument=()=>{
          invalidate();
          const current=data.docs.find(r=>r.id===+doc());
          const matches=data.items.filter(r=>r.docs.some(v=>v.id===current?.id&&v.hash===current.hash));
          item.control.replaceChildren(...matches.map(r=>new Option(r.name,r.id)));
          item.control.disabled=compare.disabled=!matches.length;
          if(!matches.length)info.textContent="Im Inventar unter Eigenschaften und Dokumente zuerst diesen Dateistand einem eigenen Artikel zuordnen.";
        };
        doc.control.onchange=chooseDocument;item.control.onchange=invalidate;
        review.append(compare,info);chooseDocument();
        if(data.level>=4){
          const watch=action("Stand 30 Tage beobachten",()=>save("watch",{document:+doc()},sources));
          watch.disabled=!data.canWatch;
          review.append(watch);
          if(watch.disabled)review.append(element("p","Dokumentbeobachtung braucht aktive Automatik und Stufe 4 für Projekt, Werkstatt, Regeln, Gedächtnis und Dateien."));
        }
      }
      for(const r of data.watches)remove(block(review,r.name,r.status+(r.monitoring?" · aktiv":" · beendet")),r,sources);
      const rules=group(lab,opened),test=element("div");
      rules.dataset.count=data.skills.filter(r=>r.active).length;
      rules.dataset.stored=data.skills.length;
      let trialVersion=0;
      const discardTest=()=>{trialVersion++;clearTimeout(testTimer);test.replaceChildren();};
      rules.addEventListener("input",discardTest);
      async function trial(args){
        discardTest();
        const version=trialVersion;
        const r=await call("trial",args);if(!alive(mark)||version!==trialVersion)return;
        block(test,r.target+" · "+r.passed+" Tests bestanden",r.forms.join(" · ")).dataset.readTrial="true";
        testTimer=setTimeout(()=>{
          if(!alive(mark)||version!==trialVersion)return;
          discardTest();test.textContent="Prüfung abgelaufen. Erneut isoliert testen.";
        },90000);
        test.append(action("Geprüfte Regel aktivieren",async()=>{
          try{return await save("skill",{trial:r.trial},lab);}
          catch(error){if(error.reason==="assistanceConflict")discardTest();throw error;}
        }));
      }
      if(data.learning){
        const phrase=field(rules,"Eigene Formulierung"),target=field(rules,"Leseziel",Object.entries(data.targets));
        editor("skill",[phrase,target]);
        for(const v of data.suggestions||[]){
          block(rules,v.count+" unklare Zuordnungen · "+data.targets[v.target],v.phrase)
            .append(action("Vorschlag testen",()=>trial({phrase:v.phrase,target:v.target})));
        }
        rules.append(action("Isoliert testen",()=>trial({phrase:phrase(),target:target()})),test);
      }else rules.append(element("p","Lernen erfordert lokale Freigaben für Projekt, Planung, Gedächtnis und Übung ab Stufe 3."));
      for(const r of data.skills.slice().reverse()){
        const card=block(rules,r.phrase+" → "+data.targets[r.target],"Version "+r.id+(r.active?" · aktiv":" · inaktiv")+
          " · 90 Tage bis "+r.expiryDate+(r.expiring?" · Läuft in höchstens 7 Tagen ab.":""));
        if(data.learning)card.append(action("Version erneut testen",()=>trial({id:r.id})));
        remove(card,r,lab);
      }
      if(data.stations?.length){
        const rooms="Raumausgabe",g=group(rooms,opened);
        const station=field(g,"Zielterminal",data.stations.map(v=>[v.name,v.room+" · "+v.name+(v.shared?" · gemeinsam":"")]));
        g.append(action("Gemeinsam genutzt",()=>save("shared",{name:station(),value:true},rooms)),
          action("Einzelnutzung",()=>save("shared",{name:station(),value:false},rooms)));
        g.append(element("p","Im gemeinsamen Modus werden Kalender, Aufgaben und Projektquellen nur an den privaten Empfang gesendet. Unter Stimmprofile mit Code aktivieren und abrufen."));
        if(data.level>=4){
          const message=field(g,"Hinweis",data.messages.map(v=>[v,v]));
          const notify=action("Hinweis senden",()=>save("notify",{name:station(),value:message()},rooms));
          message.control.disabled=notify.disabled=!data.canNotify;
          g.append(notify);
          if(notify.disabled)g.append(element("p","Raumhinweise brauchen aktive Automatik und Stufe 4 für Projekt, Werkstatt, Regeln, Gedächtnis, Arbeitsplatz sowie Übergabe und Terminal-USB."));
        }
        if(data.models.length){
          const model=field(g,"Verknüpfte Baugruppe",data.models.map(v=>[v,v]));
          const grant=action("3D-Modell freigeben",()=>save("projection",{name:station(),value:model()},rooms));
          const hint=element("small");
          const update=()=>{
            const target=data.stations.find(t=>t.name===station());
            grant.disabled=!target?.active||!target.talk||target.shared;
            hint.textContent=grant.disabled?"Arbeitsstand an ein einzeln genutztes Sprachterminal übergeben.":
              "Nach der Freigabe kannst du fünf Minuten lang „Zeig mir das Modell“ sagen. Nach der Stimmprüfung erscheint die Baugruppe für bis zu 30 Sekunden.";
          };
          g.addEventListener("change",update);g.append(grant,hint);update();
        }
      }
      const tools=group("Werkzeuge im Projekt",opened);
      tools.append(element("p","Projektgrenzen gelten zusätzlich zu den persönlichen Rechten. Frage „Prüfe meine Werkzeuge“ nach deinem Sprachprofil."));
      const load=data.resources;
      block(tools,"B1 · "+load.priority,["CPU "+(load.cpu??"–")+" %","GPU "+(load.gpu??"–")+" %",(load.free??"–")+" MiB frei"].join(" · "));
      for(const r of data.catalogue)block(tools,r.tool,"Stufe "+r.level+" · "+r.status);
    }catch{
      if(alive(mark)){
        root.replaceChildren(status);
        viewState(status,"Bitte Projektassistenz und Gedächtnis unter Autonomie prüfen und neu laden.","error");
      }
    }
  }
  return {enter,reset};
};
