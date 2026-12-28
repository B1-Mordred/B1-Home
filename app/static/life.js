"use strict";
window.lifeUI=({panel,sendAction,confirmAction,action,bind,options,block,val,show,levels})=>{
  const el=k=>$("life"+k),get=k=>el(k).value.trim(),num=k=>el(k).valueAsNumber,check=k=>el(k).checked;
  const set=(k,v="",state)=>k==="Status"?viewState(el(k),v,state):el(k).textContent=v, put=(k,v)=>el(k).value=v;
  const on=(k,cb)=>bind("life"+k,cb), call=(verb,value={})=>sendAction("life",{verb,value});
  const time=t=>new Date(t*1000).toLocaleString("de-DE");
  const by=(kind,r)=>({kind,ref:r.ref,rev:r.rev});
  const lists=["Lead","Advice","Goals","Episodes","Profile","Habits","Result","Clients","House","Vacuum","Repair","Sensors","Events"];
  let project="",version=0,data=null;
  function reset(){
    project="";version++;data=null;
    el("Body").hidden=true;set("Status");
    for(const key of lists)set(key);
    for(const field of el("").querySelectorAll("input,textarea")){
      if(field.type==="checkbox")field.checked=false;else field.value="";
    }
    for(const select of el("").querySelectorAll("select:not(#lifeStyle)"))select.replaceChildren();
    for(const item of el("").querySelectorAll("details"))item.open=item===el("Plan");
  }
  async function enter(p){
    reset();project=p;
    const mark=version;
    for(const [k,v] of Object.entries({Days:60,Weekly:90,Minutes:30,Keep:30,Window:60}))put(k,v);
    set("Status","Lade persönliche Autonomie …","loading");
    try{await refresh(true);}catch{if(mark===version)set("Status","Projekt und Zugriff prüfen.","error");}
  }
  async function refresh(fill=false){
    const mark=version;
    const result=await call("view");
    if(mark!==version||panel.dataset.section!=="life")return;
    if(!result.level){reset();set("Status","Keine Freigabe · Autonomie prüfen","empty");return;}
    data=result;el("Body").hidden=false;
    set("Status",levels[data.level]+(data.quiet?"  ·  Ruhezeit":"")+
      (data.following?"  ·  Begleitung für "+Math.ceil(data.following/60)+" min":"  ·  Begleitung aus"));
    set("Lead",data.advice[0]||"Ein Ziel anlegen oder am Arbeitsplatz beginnen");
    set("Advice");
    for(const text of data.advice.slice(1))el("Advice").append(element("p",text));
    const places=data.rooms.map(n=>[n,n]);
    for(const k of ["Room","Location"])options("life"+k,[["","Projektweit"],...places]);
    options("lifePlace",places);
    el("RoomHint").hidden=!!get("Place");
    el("Compare").disabled=!get("Place");
    options("lifeLink",[["","Ohne Ziel"],...data.goals.map(g=>[g.ref,g.body.title])]);
    options("lifeDocument",[["","Ohne Dokument"],...data.docs.map(d=>[d.id,d.name])]);
    if(fill){
      put("Style",data.profile.style);put("Rate",data.profile.rate);put("Retention",data.profile.days);
      el("Learn").checked=data.profile.learn;
    }
    options("lifeVoice",[["","Nur im Textchat"],...data.voices.map(r=>[r.person,r.name+" · Stufe "+r.level])]);
    el("Follow").disabled=!!data.following||!data.preference||data.level<3;
    goals();episodes();profile();clients();house();
    set("Events",data.events.length?"":"Noch keine Entscheidungen.");
    for(const e of data.events)block(el("Events"),e.code,time(e.stamp)+" · "+e.detail);
  }
  async function save(op,args,clear=[]){
    const mark=version,pre=await call(op,args);
    if(mark!==version)return;
    let ok,code;
    $("stepUp").hidden=false;$("extraCode").value="";
    try{ok=await confirmAction(pre.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(mark!==version)return;
    if(!ok){await sendAction("discard");return "Verworfen.";}
    const r=await sendAction("confirm",{token:pre.token,code});
    if(mark!==version)return;
    for(const k of clear)put(k,"");
    await refresh(["profile","feedback","restore","forget"].includes(op));
    return r.text;
  }
  function versions(card,k,r){
    const box=element("details");
    box.append(element("summary","Version "+r.rev+"  ·  Verwalten"));
    if(r.versions.length){
      const select=element("select");select.setAttribute("aria-label","Älterer Stand");
      for(const v of r.versions)select.add(new Option("Stand "+v,v));
      box.append(select,action("Wiederherstellen",()=>save("restore",{...by(k,r),version:Number(select.value)})));
    }
    box.append(action("Alle Versionen löschen",()=>save("forget",by(k,r))));
    card.append(box);
  }
  function input(card,label,value,type="text"){
    const node=element("label",label),field=element("input");
    field.type=type;field.value=value;node.append(field);card.append(node);return field;
  }
  function goals(){
    set("Goals",data.goals.length?"":"Noch kein Ziel angelegt.");
    for(const r of data.goals){
      const b=r.body,g=block(el("Goals"),b.title,[b.room,r.completed+" / "+b.steps.length+" erreicht","bis "+time(b.due)].filter(Boolean).join("  ·  "));
      const bar=element("progress");bar.max=b.steps.length;bar.value=r.completed;bar.setAttribute("aria-label","Abgeschlossene Meilensteine");g.append(bar);
      if(r.next){
        const note=element("p",r.next+"  ·  noch "+r.remaining+" min  ·  "+r.required+" min/Woche nötig  ·  Prognose "+time(r.finish));
        if(r.late)note.className="lifeRisk";g.append(note);
        if(b.allocation)g.append(element("p","Eingeplant · "+b.allocation.minutes+" min"+(b.allocation.hour==null?"":" ab "+b.allocation.hour+" Uhr")));
        const field=input(g,"Nachweis für den nächsten Schritt","");
        field.maxLength=240;
        g.append(action("Schritt abschließen",()=>save("progress",{...by("goal",r),detail:field.value})));
        const box=element("details");box.append(element("summary","Zeitbudget ändern"));
        const days=input(box,"Tage ab heute",Math.max(1,Math.ceil((b.due-Date.now()/1000)/86400)),"number");
        const weekly=input(box,"Minuten pro Woche",b.weekly,"number");
        box.append(action("Neu planen",()=>save("reschedule",{...by("goal",r),days:days.valueAsNumber,weekly:weekly.valueAsNumber})));g.append(box);
      }
      const watch=data.watches[r.ref];
      if(watch){
        g.append(element("p","Tägliche Prüfung · "+watch.status+(watch.last?" · "+time(watch.last):"")+" · bis "+time(watch.end)));
        g.append(actionButton("Tägliche Prüfung beenden",()=>stop("",r.ref)));
      }else if(r.next&&data.preference&&data.level>=3){
        g.append(action("Täglich prüfen",()=>save("watch",{ref:r.ref,rev:r.rev})));
      }
      const history=element("details");history.append(element("summary","Verlauf und Meilensteine"));
      b.steps.forEach((v,i)=>history.append(element("p",b.done[i]?"✓ "+v+" · "+time(b.done[i].when)+" · "+b.done[i].evidence:"○ "+v)));
      for(const e of data.episodes.filter(e=>e.body.goal===r.ref))history.append(element("p",time(e.body.when)+" · "+e.body.detail));
      g.append(history);versions(g,"goal",r);
    }
  }
  function episodes(){
    const filter=get("Search").toLowerCase();set("Episodes");
    if(!data)return;
    for(const r of data.episodes){
      const b=r.body;
      if(![b.title,b.room,b.detail].join(" ").toLowerCase().includes(filter))continue;
      const card=block(el("Episodes"),b.title,[b.room,b.origin,time(b.when),"bis "+time(r.expires)].filter(Boolean).join(" · "));
      card.append(element("p",b.detail));
      const edit=element("details");edit.append(element("summary","Korrigieren"));
      const t=input(edit,"Thema",b.title),d=input(edit,"Erlebnis",b.detail);
      edit.append(action("Korrektur prüfen",()=>save("correct",{...by("episode",r),title:t.value,detail:d.value})));
      card.append(edit);versions(card,"episode",r);
    }
    if(!el("Episodes").children.length)set("Episodes","Keine passenden Erlebnisse.");
  }
  function profile(){
    set("Profile");set("Habits");
    if(!data.preference)return;
    const q=data.profile;
    const box=block(el("Profile"),"Aktiv · "+data.effective.style+" · bis "+data.effective.rate+" Hinweise pro Tag",
      q.learn?"Stilwert "+q.brevity+" · ab ±2 wechselt der Stil · Hinweise "+q.initiative:"Lernen aus");
    if(q.learn){
      for(const [k,v] of Object.entries({short:"Kürzer",long:"Ausführlicher",less:"Seltener",more:"Häufiger"}))
        box.append(action(v,()=>save("feedback",{vote:k})));
      set("Habits",data.patterns.length?"":"Für ein Muster braucht es drei verschiedene Tage.");
      for(const x of data.patterns)block(el("Habits"),x.title,x.room+" · "+x.hour+"–"+(x.hour+3)+" Uhr · "+x.days+" Tage");
    }
    versions(box,"profile",data.preference);
  }
  function clients(){
    set("Clients",data.terminals.length?"":"Keine gekoppelten Raumterminals.");
    for(const r of data.terminals){
      const card=block(el("Clients"),r.room===r.name?r.name:r.room+" · "+r.name,[r.online?"verbunden":"offline",r.feed?"Raumdaten aktiv":"keine Raumdaten",r.active?"privater Arbeitsstand":"",r.fixed?"Festgerät":Math.ceil(r.remaining/60)+" min"].filter(Boolean).join(" · "));
      const choices=[];
      function choice(label){
        const row=element("label",undefined,"toggle"),f=element("input");f.type="checkbox";
        row.append(f,document.createTextNode(label));card.append(row);return f;
      }
      for(const d of data.devices.filter(d=>d.room===r.room&&d.level>=3))choices.push([choice(d.name),d.device]);
      if(choices.length&&r.online){
        const hints=choice("Begrüßung und Hinweise bei Bewegung");
        card.append(action("Raumansicht freigeben",()=>save("feed",{name:r.name,devices:choices.filter(([f])=>f.checked).map(([,id])=>id),hints:hints.checked})));
      }else card.append(element("p","Raumnamen, Verbindung und Sensorfreigaben prüfen."));
      card.append(actionButton("Trennen",()=>stop(r.name)));
    }
  }
  function house(){
    set("House",data.house?data.house.room+" · "+data.house.state+" · "+data.house.seconds+" s":"Kein Haushaltsauftrag aktiv.");
    set("Vacuum");set("Repair");set("Sensors");
    for(const r of data.vacuum)block(el("Vacuum"),r.name,r.busy?"Saugerauftrag aktiv":r.blocked?"Ruhezustand nicht bestätigt":r.armed?"Reinigung freigegeben":"Keine Reinigung");
    for(const r of data.repairs)block(el("Repair"),r.name,(r.testing?"Selbsttest":"Überwachung")+" · "+r.seconds+" s");
    for(const r of data.diagnostic)block(el("Repair"),r.name,r.reason);
    for(const d of data.devices){
      const box=block(el("Sensors"),d.name,d.room+" · Stufe "+d.level+" · "+d.wh+" Wh erfasst");
      if(d.sensor&&!d.active&&d.level>=3)box.append(action("Ausfall 60 min überwachen",()=>save("repair",{device:d.device,minutes:60})));
    }
  }
  async function stop(name,ref){
    const mark=version;
    try{
      const data=await (await api("desk",name?{action:"worldStop",project,verb:"disconnect",name}:{action:"lifeStop",project,ref})).json();
      if(mark===version){await refresh();if(mark===version)set("Status",data.text);}
    }catch{if(mark===version)set("Status","Stopp nicht bestätigt. Vor Ort prüfen.","error");}
  }
  el("Stop").onclick=()=>stop();
  el("Search").oninput=episodes;
  on("Refresh",()=>refresh());
  on("Create",()=>save("goal",{title:get("Goal"),room:get("Location"),steps:get("Steps").split("\n").map(v=>v.trim()).filter(Boolean),days:num("Days"),minutes:num("Minutes"),weekly:num("Weekly")},["Goal","Steps"]));
  on("Remember",()=>save("episode",{title:get("Title"),room:get("Room"),goal:get("Link"),detail:get("Detail"),days:num("Keep")},["Title","Detail"]));
  on("Configure",()=>save("profile",{style:get("Style"),learn:check("Learn"),rate:num("Rate"),days:num("Retention")}));
  on("Follow",()=>save("follow",{minutes:num("Window"),capture:check("Capture"),optimize:check("Optimize"),person:get("Voice")}));
  on("Compare",async()=>{
    if(!get("Place"))throw new Error(el("RoomHint").textContent);
    set("Result");const mark=version,f=el("Image").files[0];
    const a={subject:get("Query"),room:get("Place")},d=data.docs.find(x=>x.id===Number(get("Document")));
    if(d)a.document={id:d.id,hash:d.hash};
    if(f){
      put("Image","");
      if(f.size>15000000)throw Error("Bild zu groß.");
      const photo=await createImageBitmap(f);
      const canvas=element("canvas"),ratio=Math.min(1,1024/Math.max(photo.width,photo.height));
      canvas.width=photo.width*ratio;canvas.height=photo.height*ratio;
      canvas.getContext("2d").drawImage(photo,0,0,canvas.width,canvas.height);photo.close();
      if(mark!==version)return;
      a.scan=(await sendAction("world",{verb:"image",value:{image:canvas.toDataURL("image/jpeg",.88).split(",")[1]}})).scan;
    }
    if(mark!==version)return;
    const res=await call("compare",a);if(mark!==version)return;
    const card=block(el("Result"),res.summary,res.sources.join(" · "));
    for(const line of res.conflicts)card.append(element("p",line,"lifeRisk"));
    for(const line of res.reasons)card.append(element("p",line));
    return "Abgleich abgeschlossen.";
  });
  for(const [id,dest] of Object.entries({World:"world",Nodes:"nodes",Setup:"nodes"}))el(id).onclick=()=>show(dest);
  el("Power").onclick=()=>{
    show("control");
    $("projectLevel").focus({preventScroll:true});
  };
  for(const [id,dest] of [["Pair","worldTerminals"],["Control","worldControl"]])el(id).onclick=()=>{
    show("world");$(dest).open=true;$(dest).querySelector("summary").focus();
  };
  return {enter,reset};
};
