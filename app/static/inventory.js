"use strict";
window.inventoryUI=({panel,sendAction,confirmAction,action,bind,options,block,reload,run})=>{
  const el=k=>$("inv"+k), get=k=>el(k).value.trim(), set=(k,v)=>el(k).value=v;
  const number=k=>el(k).valueAsNumber, text=(k,v)=>el(k).textContent=v, hide=(k,v)=>el(k).hidden=v;
  const on=(k,f)=>bind("inv"+k,f), call=(verb,value={})=>sendAction("inventory",{verb,value});
  const ref=r=>({id:r.id,rev:r.rev});
  let generation=0,data=null,row=null,importing=null,filter="all",before=0,focus=null;
  function reset(){
    generation++;data=row=importing=focus=null;filter="all";
    hide("Body",true);hide("New",true);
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
    text("Status","Bestände werden geladen …");
    try{
      const result=await call("view");
      if(mark!==generation||panel.dataset.section!=="inventory")return;
      if(!result.level){text("Status","Inventar und Gedächtnis unter Autonomie freigeben.");return;}
      data=result;hide("Body",false);hide("New",data.level<2);
      const active=data.items.filter(r=>!r.archived);
      const places=[...new Set(active.flatMap(r=>Object.keys(r.bins)))].sort();
      text("Status",active.length+" Artikel  ·  "+places.length+(places.length===1?" Lagerort":" Lagerorte")+"  ·  "+active.filter(r=>r.missing).length+" unter Minimum");
      el("Places").replaceChildren(...places.map(k=>new Option(k,k)));
      options("invUnit",data.units.map(unit=>[unit,unit]));
      options("invNode",data.nodes.map(n=>[n.name,n.name+" · Bedarf "+n.need]));
      hide("Workbench",!data.nodes.length);
      filter=mode;set("Search",search);
      choose(data.items.find(r=>r.id===next&&!r.archived)||null);
    }catch{if(generation===mark){reset();text("Status","Inventar konnte nicht geladen werden. Bitte aktualisieren.");}}
  }
  async function save(op,args){
    const mark=generation,preview=await call(op,args);
    if(mark!==generation)return;
    let ok,code;
    $("stepUp").hidden=false;$("extraCode").value="";
    try{ok=await confirmAction(preview.preview);code=$("extraCode").value;}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(generation!==mark)return;
    if(!ok){await sendAction("discard");return "Verworfen.";}
    const r=await sendAction("confirm",{token:preview.token,code});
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
      (filter!=="low"||r.missing)&&(filter!=="asset"||r.kind==="asset")&&
      [r.name,r.code,...Object.keys(r.bins)].some(v=>v.toLowerCase().includes(query)));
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
    row=active;importing=null;list();relation();
    hide("Empty",!!row);hide("Create",true);hide("Selected",!row);
    for(const id of ["Log","Change","Share"])el(id).open=false;
    for(const id of ["Events","Grants","Bins"])text(id,"");
    if(!row)return;
    const canEdit=data.level>=2&&row.own&&!row.archived;
    hide("Change",!canEdit);hide("Share",!canEdit);hide("Log",!row.own);
    hide("Movement",row.level<2||!!row.archived);hide("Restore",!row.archived||!row.own||data.level<2);
    text("Meta",[row.kind==="asset"?"Einzelgegenstand":"Verbrauchsmaterial",row.code,
      row.archived?"Archiv":row.mode==="read"?"Freigabe zum Lesen":row.own?"Eigener Artikel":"Zur Buchung freigegeben"].join("  ·  "));
    text("Title",row.name);text("Balance",row.stock+" "+row.unit+"   ·   Minimum "+row.minimum);
    if(row.missing&&!row.archived)el("Balance").append(element("small",row.missing+" "+row.unit+" bis zum Mindestbestand","due"));
    for(const [k,v] of Object.entries(row.bins)){
      const line=element("div");line.append(element("span",k),element("strong",v+" "+row.unit));el("Bins").append(line);
    }
    set("EditName",row.name);set("EditCode",row.code);set("EditMin",row.minimum);
    el("Archive").disabled=!!row.stock;
    set("Project","");set("Mode","read");
    for(const [project,mode] of Object.entries(row.grants)){
      const card=block(el("Grants"),project,mode==="read"?"Lesen":"Lesen und buchen");
      card.append(action("Entziehen",()=>save("grant",{...ref(active),project,mode:"revoke"})));
    }
    set("Op",row.stock?"out":"in");moveForm();
  }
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
  on("Grant",()=>save("grant",{...ref(row),project:get("Project"),mode:get("Mode")}));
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
