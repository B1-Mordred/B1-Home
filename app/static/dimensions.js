"use strict";
// The illustrative model is never selected automatically, sent to B1 or saved.
window.dimensionUI=({sendAction,show,download})=>{
  const canvas=$("modelView"), axis=$("measureAxis"), files=$("measureFile");
  const format=new Intl.NumberFormat("de-DE",{minimumFractionDigits:1,maximumFractionDigits:6});
  const mm=n=>format.format(n)+" mm";
  const viewer=window.modelPreview(canvas,{reset:$("alignModel"),info:$("measureInfo"),
    pick:i=>{
      axis.selectedIndex=choices.findIndex(r=>r.part===i);
      select();
    }});
  let token=0,model,project,rev,preferred="",choices=[];
  function clear(){
    ++token;
    model=project=rev=null;choices=[];
    files.replaceChildren();axis.replaceChildren();
    for(const id of ["measureProject","measureInfo","targetSize","fileSize","deltaSize"])$(id).textContent="";
    $("fileChoice").hidden=$("measureData").hidden=$("demoModel").hidden=true;
    viewState($("measureInfo"),"");viewer.clear();window.consoleUI.summary("");
  }
  function select(){
    const row=choices[axis.selectedIndex];
    if(!row)return;
    const {actual,target,diff}=row;
    $("targetSize").textContent=mm(target);
    $("fileSize").textContent=mm(actual);
    $("deltaSize").textContent=(diff>0?"+":"")+mm(diff);
    $("reading").dataset.equal=String(!diff);
    const description=diff?mm(Math.abs(diff))+(diff>0?" über Soll":" unter Soll"):"entspricht dem Soll";
    const sentence=model.example&&axis.selectedIndex===0&&diff?
      "Die Grundplatte ist "+Math.abs(diff).toLocaleString("de-DE")+" mm "+(diff<0?"schmaler":"breiter")+" als geplant.":"";
    window.consoleUI.summary(sentence||row.title+" · "+description);
    viewer.draw(model.parts,row.part,row.coord);
  }
  function display(data){
    model=data;
    choices=[];
    data.parts.forEach((p,i)=>{
      const sizes=p.size||[p.diameter,p.diameter,p.height];
      const labels=p.size?["Breite","Tiefe","Höhe"]:data.targets[i][0]===data.targets[i][1]?
        ["Durchmesser",null,"Höhe"]:["Durchmesser X","Durchmesser Y","Höhe"];
      labels.forEach((name,coord)=>{
        if(!name)return;
        const actual=sizes[coord], target=data.targets[i][coord];
        choices.push({title:p.name+" · "+name,part:i,coord,actual,target,diff:Math.round((actual-target)*1e6)/1e6});
      });
    });
    axis.replaceChildren(...choices.map((r,i)=>new Option(r.title,String(i))));
    axis.selectedIndex=Math.max(0,choices.findIndex(r=>r.diff));
    $("measureData").hidden=false;
    $("demoModel").hidden=true;
    $("measureProject").textContent=data.example?"Beispiel · keine Projektdaten":project;
    viewState($("measureInfo"),data.example?"Lokales Anschauungsmodell":data.name+" · Stand "+data.rev);
    select();
  }
  async function load(){
    const mark=++token;
    model=null;choices=[];axis.replaceChildren();viewer.clear();
    $("measureData").hidden=true;window.consoleUI.summary("");
    viewState($("measureInfo"),"Prüfe CAD-Stand …","loading");
    try{
      const data=await sendAction("partner",{verb:"dimensions",value:{path:files.value,rev}});
      if(token===mark)display(data);
    }catch(e){
      if(token===mark)viewState($("measureInfo"),"Datei, Stand oder Rechte prüfen. Bei einer geänderten Baugruppe die Maße im Projektzwilling erneut einlesen.","error");
    }
  }
  function enter(s){
    const previous=preferred||files.value;preferred="";
    clear();
    project=s.project;rev=s.partner.rev;
    $("measureProject").textContent=project;
    const paths=new Set(s.partner.rows.filter(r=>r.unit==="mm"&&/ · X$/.test(r.name)&&r.path).map(r=>r.path));
    if($("dimensionNav").hidden||!s.deviceAdmin?.system&&(s.policy.tools.cad<2||s.policy.tools.files<2)){
      viewState($("measureInfo"),"Für den Vergleich benötigen Werkstatt, Gedächtnis, CAD und Dateien mindestens Stufe 2.","empty");
    }else if(!paths.size){
      viewState($("measureInfo"),"Lies im Projektzwilling die Maße einer B1-Baugruppe ein. Hier vergleichst du sie mit den Sollwerten deines Projekts.","empty");
      $("demoModel").hidden=false;
    }else{
      for(const path of paths)files.add(new Option(path,path));
      if(paths.has(previous))files.value=previous;
      $("fileChoice").hidden=paths.size<2;
      return load();
    }
  }
  files.onchange=load;axis.onchange=select;
  $("measureModel").onclick=()=>{show("partner");document.querySelector('[data-tab="labModel"]').click();};
  $("measureSource").onclick=()=>{
    if(!model)return;
    $("measureInfo").textContent=model.example?"Beispiel · Soll 80,0 mm, Modellbreite 78,0 mm. Kein Messwert am Gerät.":
      model.name+" · Stand "+model.rev+" · Verglichen werden die Grundkörper vor Bohrungen, Ergänzungen und Ausschnitten.";
  };
  $("measureReport").onclick=()=>{
    if(!model)return;
    const lines=[model.example?"Anschauungsmodell":project+" · "+model.name+" · Stand "+model.rev,
      "Grundkörper · Soll aus Projektzwilling · Ist aus CAD","",
      ...choices.map(r=>r.title+" · Soll "+mm(r.target)+" · Ist "+mm(r.actual)+" · Abweichung "+mm(r.diff))];
    download(model.example?"Beispiel-Massvergleich.txt":"Massvergleich.txt",new TextEncoder().encode(lines.join("\n")));
  };
  $("demoModel").onclick=()=>display({
    example:true,targets:[[80,64,7],[37,37,29]],
    parts:[
      {name:"Grundplatte",shape:"box",size:[78,64,7],at:[0,0,0],rotate:[0,0,0],add:[],cuts:[],
       holes:[[-30,-23],[-30,23],[30,23],[30,-23],[0,0]].map(([x,y])=>({x,y,diameter:x?7:29}))},
      {name:"Hülse",shape:"cylinder",diameter:37,height:29,at:[0,0,7],rotate:[0,0,0],add:[],cuts:[],holes:[{x:0,y:0,diameter:29}]}
    ]});
  return {enter,clear,prefer:path=>{preferred=path;}};
};
