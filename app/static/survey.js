"use strict";
window.surveyUI=({bind,options,val,sendAction,save,dev,empty})=>{
  const axes={width:"Breite",depth:"Tiefe"};
  const date=t=>new Date(t*1000).toLocaleString("de-DE",{dateStyle:"short",timeStyle:"short"});
  const number=n=>n.toLocaleString("de-DE",{maximumFractionDigits:4});
  const signed=n=>(n>0?"+":"")+number(n);
  const size=r=>r.width+" × "+r.depth;
  const change=r=>Object.values(r.delta).some(n=>n!==0);
  const status=r=>r.warnings.length||r.conflicts.length||Object.keys(r.reasons).length?"uncertain":change(r)?"changed":"stable";
  const send=(op,data={})=>save(op,data,"survey");
  const selected=()=>Array.from($("surveyRows").querySelectorAll("input:checked"),i=>i.value);
  const controls=()=>$("surveyApply").disabled=!write||!selected().length;
  let revision="",scope="",floor=[],write=false,report=null,epoch=0;
  function invalidate(){
    epoch++;report=null;
    $("surveyResult").hidden=true;
    empty("surveyMap","surveyMeta","surveyRows");
    controls();
  }
  function clear(){
    revision=scope="";floor=[];write=false;invalidate();
    empty("surveyStatus","surveyAnchor","surveyRefs");
    $("surveyPanel").hidden=true;
    $("surveyTurn").value="auto";$("surveyMove").checked=false;
    $("surveyHeight").value=250;$("surveyThickness").value=10;
  }
  function setup(names,p){
    options("surveyAnchor",names.map(n=>[n,n]));
    if(names.includes(p.anchor))$("surveyAnchor").value=p.anchor;
    $("surveyTurn").value=p.orientation??"auto";$("surveyMove").checked=!!p.position;
    empty("surveyRefs");
    const choices=names.flatMap(name=>Object.entries(axes).map(([k,t])=>[k+"/"+name,name+" · "+t]));
    for(let i=0;i<3;i++){
      const row=element("div",undefined,"row"),side=element("select"),cm=element("input");
      const a=element("label","Strecke "+(i+1)),b=element("label","Gemessen in cm");
      side.id="surveyRef"+i;cm.id="surveyCm"+i;cm.type="number";cm.min=50;cm.max=3000;
      a.append(side);b.append(cm);row.append(a,b);$("surveyRefs").append(row);
      options(side.id,[["","Keine"],...choices]);
      const ref=p.refs?.[i];
      if(ref){side.value=ref.axis+"/"+ref.name;cm.value=ref.cm;}
      side.onchange=()=>{cm.value="";cm.disabled=!side.value;invalidate();};
      cm.disabled=!side.value;
    }
  }
  function settings(){
    const refs=[];
    for(let i=0;i<3;i++){
      const id=val("surveyRef"+i);
      if(!id)continue;
      refs.push({axis:id.split("/")[0],name:id.slice(id.indexOf("/")+1),cm:$("surveyCm"+i).valueAsNumber});
    }
    const turn=val("surveyTurn");
    return {orientation:turn==="auto"?turn:Number(turn),position:$("surveyMove").checked,anchor:val("surveyAnchor"),refs};
  }
  function update(r,rooms){
    const s=r.survey;
    if(!s){clear();return;}
    const level=s.level??r.level;
    floor=rooms;write=level>=2;
    const names=Object.keys(r.rooms).sort(),key=JSON.stringify([r.project,r.device,names]);
    if(key!==scope){scope=key;setup(names,s.settings||{});}
    const next=JSON.stringify([key,s.revision,r.frame,level]);
    if(next!==revision){revision=next;invalidate();}
    $("surveyPanel").hidden=false;
    const valid=s.matching&&r.ready&&r.frame&&names.length;
    $("surveyStatus").textContent=[
      s.tracking?"Erfassung aktiv bis längstens "+date(s.expires):"Erfassung aus",
      s.count+" Fahrten",s.last?"Zuletzt "+date(s.last):"",
      !s.matching?"Zuordnung geändert. Für eine neue Messreihe den alten Verlauf löschen.":
      !names.length?"Raumzuordnung fehlt":!valid?"Frische Karte erforderlich":"",
      !write?"Nur Vorschau ab Stufe 1":""
    ].filter(Boolean).join(" · ");
    if(write&&!s.canTrack)$("surveyStatus").textContent+=" · Messreihe ab Projekt- und Werkzeugstufe 2";
    $("surveyStart").disabled=!write||!s.canTrack||!valid||s.tracking;
    $("surveyPause").disabled=!write||!s.tracking;
    $("surveyCapture").disabled=!write||!valid||!s.canCapture;
    $("surveyClear").disabled=!write||!(s.count||s.tracking||!s.matching);
    $("surveyReport").disabled=level<1||!valid;
    $("surveyUndo").disabled=!write||!s.undo;
    $("surveyExport").disabled=!write||!floor.length;
    controls();
  }
  function overlay(rows){
    const svg=$("surveyMap"),boxes=[...floor,...rows.map(r=>r.new)];
    const left=Math.min(...boxes.map(r=>r.x)),top=Math.min(...boxes.map(r=>r.y));
    const w=Math.max(...boxes.map(r=>r.x+r.width))-left,h=Math.max(...boxes.map(r=>r.y+r.depth))-top;
    const pad=Math.max(w,h)/18;
    svg.setAttribute("viewBox",[left-pad,top-pad,w+2*pad,h+2*pad].join(" "));
    svg.replaceChildren();
    function add(tag,attrs,label){
      const el=document.createElementNS(svg.namespaceURI,tag);
      for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
      if(label)el.textContent=label;
      svg.append(el);return el;
    }
    const box=(r,cls)=>add("rect",{x:r.x,y:r.y,width:r.width,height:r.depth,class:cls});
    rows.forEach(r=>box(r.new,status(r)));
    floor.forEach(r=>box(r,"original"));
    rows.forEach((r,i)=>{
      const b=r.new;
      add("text",{x:b.x+b.width/2,y:b.y+b.depth/2,"font-size":Math.min(b.width*.55,b.depth*.55,pad*1.1)},String(i+1));
    });
  }
  function card(r,i){
    const el=element("section"),label=element("label",undefined,"toggle "+status(r)),choice=element("input");
    choice.type="checkbox";choice.value=r.name;
    choice.disabled=!write||!!r.warnings.length||!change(r);
    choice.onchange=controls;
    label.append(choice,document.createTextNode((i+1)+" · "+r.name+" · "+size(r.old)+" → "+size(r.new)+" cm"));
    el.append(label);
    const line=(t,cls)=>el.append(element("p",t,cls));
    line("Messung "+r.measured.join(" × ")+" cm · Differenz "+[r.measured[0]-r.old.width,r.measured[1]-r.old.depth].map(signed).join(" / ")+" cm");
    line("Vorschlag "+number(r.area)+" m² · Kartierte Fläche "+number(r.floor)+" m²");
    for(const [k,t] of Object.entries(axes)){
      const reason=r.reasons[k];
      line(t+" "+signed(r.delta[k])+" cm · "+(reason?"Bestand bleibt · "+reason:r.votes[k]+" passende Fahrten"),reason?"uncertain":"");
    }
    if(report.position)line("Position X/Y "+r.old.x+"/"+r.old.y+" → "+r.new.x+"/"+r.new.y+" cm");
    if(r.conflicts.length)line("Überschneidung mit Bestand · "+r.conflicts.join(", ")+". Gemeinsame Auswahl prüfen.","uncertain");
    if(r.warnings.length)line(r.warnings.join(" · "),"uncertain");
    if(r.gaps.length)line("Mögliche Durchgänge · "+r.gaps.map(g=>g.side+" ca. "+g.width+" cm").join(", ")+". Vor Ort prüfen.");
    if(r.change)line("Längerfristige Änderung · "+r.change.map(signed).join(" / ")+" cm","changed");
    if(r.floorChange)line("Veränderte Kartenfläche · "+signed(r.floorChange)+" m². Hindernisse prüfen.","changed");
    const details=element("details");
    details.append(element("summary","Wandabdeckung und Verlauf"),
      element("p","Schwächste Wand "+r.support+" % · Flächenfüllung "+r.fill+" % · Ohne Kalibrierung "+r.raw.map(number).join(" × ")+" cm"));
    for(const h of r.history.slice().reverse())details.append(element("p",date(h.stamp)+" · "+size(h)+" cm · "+number(h.floor)+" m²"));
    el.append(details);
    return el;
  }
  $("surveySetup").oninput=invalidate;
  for(const [id,op] of [["Start","start"],["Pause","pause"],["Capture","capture"],["Clear","clear"],["Undo","undo"]])
    bind("survey"+id,()=>send(op));
  bind("surveyReport",async()=>{
    invalidate();
    const before=epoch,device=dev();
    const data=await sendAction("survey",{verb:"report",value:{device,settings:settings()}});
    if(epoch!==before||dev()!==device)return "Auswahl oder Messstand geändert. Bitte erneut vergleichen.";
    report=data;
    $("surveyMeta").textContent=[data.passes?data.passes+" Fahrten":"Live-Vorschau ohne Speicherung",
      data.pixel+" cm Raster","Winkel "+number(data.angle)+"°","Drehung "+data.quarter*90+"°",
      data.ambiguous?"Drehung mehrdeutig. Seiten und Ausrichtung prüfen.":"",
      data.missing.length?"Noch keine Messfahrt für "+data.missing.join(", "):"",
      "Faktor "+number(data.scale),data.residuals.length?"Restabweichung "+data.residuals.map(signed).join(" / ")+" cm":""
    ].filter(Boolean).join(" · ");
    overlay(data.rows);
    $("surveyRows").replaceChildren(...data.rows.map(card));
    $("surveyResult").hidden=false;
    controls();
    return "Vorschläge prüfen. Der Grundriss bleibt bis zur Bestätigung unverändert.";
  });
  bind("surveyApply",()=>send("apply",{settings:settings(),tag:report.tag,selected:selected()}));
  bind("surveyExport",()=>send("export",{height:$("surveyHeight").valueAsNumber,thickness:$("surveyThickness").valueAsNumber}));
  return {clear,update};
};
