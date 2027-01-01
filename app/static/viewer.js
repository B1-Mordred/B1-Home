"use strict";
// Workshop reads the current file, never writes a twin or changes a source.
// The linked comparison remains separate and can only open with verified targets.
window.studioUI=({sendAction,show,measures})=>{
  const files=$("studioFile"),select=$("studioPart"),canvas=$("studioView"),info=$("studioInfo");
  const download=$("studioSave"),compare=$("studioCompare"),status=$("studioStatus");
  function catalogStatus(text,state){
    status.hidden=!text;
    viewState(status,text,state);
  }
  const viewer=window.modelPreview(canvas,{info,pick:i=>{select.selectedIndex=i;choose();},
    ready:ok=>{
      download.disabled=!ok;
      canvas.setAttribute("aria-busy",String(!ok&&!canvas.hidden));
    }});
  let model,version=0,scope;
  const number=new Intl.NumberFormat("de-DE",{maximumFractionDigits:3});
  function clearScene(){
    version++;model=null;viewer.clear();$("studioData").hidden=true;
    viewState(info,"");select.replaceChildren();$("studioSizes").replaceChildren();
  }
  function leave(){
    clearScene();catalogStatus("");scope=null;files.replaceChildren();$("studio").hidden=true;
    $("studioProject").textContent="";
  }
  function choose(){
    if(!model)return;
    const i=select.selectedIndex,p=model.parts[i],sizes=$("studioSizes");
    $("studioCount").textContent="Bauteil  "+(i+1)+" / "+model.parts.length;
    sizes.replaceChildren();
    function line(name,size){
      const row=element("div");
      row.append(element("dt",name),element("dd",number.format(size)+" mm"));sizes.append(row);
    }
    if(p.mesh||p.size){
      const dims=p.size||p.upper.map((n,j)=>n-p.lower[j]);
      dims.forEach((v,j)=>line(["Breite","Tiefe","Höhe"][j],v));
    }else{
      line("Außen-Ø",p.diameter);line("Höhe",p.height);
      const bore=p.holes.find(h=>!h.x&&!h.y);
      if(bore)line("Bohrung",bore.diameter);
    }
    viewer.draw(model.parts,i);
  }
  async function load(){
    clearScene();
    const mark=version,path=files.value;
    if(!scope||!path)return;
    viewState(info,"Bereite Modell vor …","loading");
    try{
      const data=await sendAction("partner",{verb:"previewModel",value:{...scope,path}},()=>mark===version);
      if(mark!==version||path!==files.value)return;
      model=data;
      const source=/\.stl$/i.test(path)?"STL · Netze, Einheit mm angenommen":
        /\.ste?p$/i.test(path)?"STEP · Hüllmaße":/\.fcstd$/i.test(path)?"B1-Metadaten · Grundkörper":"Grundkörper";
      viewState(info,source+(data.targets?" · Stand "+data.rev:""));
      select.replaceChildren(...data.parts.map((p,i)=>new Option(p.name,i)));
      compare.hidden=!data.targets;
      $("studioData").hidden=false;
      choose();
    }catch{
      if(mark===version)viewState(info,"Keine Vorschau. Format, Dateistand und Freigabe prüfen. Für STEP und STL muss der lokale Anwendungsdienst bereit sein.","error");
    }
  }
  const rank=path=>["fcstd","scad","step","stp","stl","json"].indexOf(path.split(".").pop().toLowerCase());
  const allowed=s=>s.partner?.available&&!s.initiative.stopped&&!$("dimensionNav").hidden&&
       (s.deviceAdmin?.system||Math.min(s.policy.tools.cad,s.policy.tools.files)>=2);
  const accepts=(s,path)=>allowed(s)&&rank(path)>=0;
  async function enter(s,preferred){
    const previous=preferred||files.value;
    leave();
    if(!allowed(s))return;
    const linked=s.partner.rows.filter(r=>r.path&&r.unit==="mm"&&/ · X$/.test(r.name)).map(r=>r.path);
    let candidates=s.files.filter(f=>rank(f)>=0);
    scope={rev:s.partner.rev,epoch:s.policy.epoch};
    if(candidates.some(f=>/\.(json|scad)$/i.test(f))){
      const mark=version;
      catalogStatus("Prüfe Projektmodelle …","loading");
      try{
        const catalog=await sendAction("partner",{verb:"modelCatalog",value:scope},()=>mark===version);
        if(mark!==version)return;
        const allowedPaths=new Set(catalog.paths);
        candidates=candidates.filter(f=>allowedPaths.has(f));
      }catch{
        if(mark===version)catalogStatus("Modellliste nicht verfügbar. Freigabe prüfen und „Aktualisieren“ wählen.","error");
        return;
      }
    }
    candidates.sort((a,b)=>rank(a)-rank(b));
    const paths=[...new Set([...linked,...candidates])];
    if(preferred&&accepts(s,preferred)&&!paths.includes(preferred))paths.push(preferred);
    if(!paths.length){
      catalogStatus("Kein passendes Modell im Projekt. Unter „Abläufe“ eine CAD-Baugruppe erstellen.","empty");
      return;
    }
    catalogStatus("");
    $("studioProject").textContent=s.project;
    files.replaceChildren(...paths.map(p=>new Option(p,p)));
    if(paths.includes(previous))files.value=previous;
    $("studio").hidden=false;
    load();
  }
  files.onchange=load;select.onchange=choose;
  compare.onclick=()=>{if(model?.targets){measures.prefer(files.value);show("dimensions");}};
  download.onclick=()=>{
    if(!model||download.disabled)return;
    const mark=version,out=element("canvas"),g=out.getContext("2d");
    out.width=canvas.width;out.height=canvas.height+98;
    g.fillStyle="#030b14";g.fillRect(0,0,out.width,out.height);g.drawImage(canvas,0,0);
    g.font="600 22px system-ui";g.fillStyle=getComputedStyle($("main")).getPropertyValue("--a");
    g.fillText("J A R V I S     /     "+$("studioProject").textContent+"     /     "+files.value,38,out.height-62,out.width-76);
    g.fillStyle="#ebf6ff";g.font="23px system-ui";
    const state=$("studio").querySelector('[aria-pressed="true"]').textContent;
    g.fillText(select.selectedOptions[0].textContent+"    ·    "+state+"    ·    "+info.textContent,38,out.height-24,out.width-76);
    out.toBlob(blob=>{
      if(!blob||mark!==version)return;
      const link=element("a");link.download="JARVIS-Modell.png";
      link.href=URL.createObjectURL(blob);link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000);
    });
  };
  return {enter,leave,accepts,capture:viewer.capture};
};
