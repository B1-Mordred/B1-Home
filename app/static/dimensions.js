"use strict";
// The illustrative model is never selected automatically, sent to B1 or saved.
window.dimensionUI=({sendAction,show,download})=>{
  const canvas=$("modelView"), axis=$("measureAxis"), files=$("measureFile");
  const format=new Intl.NumberFormat("de-DE",{minimumFractionDigits:1,maximumFractionDigits:6});
  const mm=n=>format.format(n)+" mm";
  const viewer=window.modelPreview(canvas);
  let token=0,model,project,rev,choices=[];
  function clear(){
    ++token;
    model=project=rev=null;choices=[];
    files.replaceChildren();axis.replaceChildren();
    for(const id of ["measureProject","measureInfo","targetSize","fileSize","deltaSize"])$(id).textContent="";
    $("fileChoice").hidden=$("measureData").hidden=$("demoModel").hidden=true;
    viewer.clear();window.consoleUI.summary("");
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
    $("measureInfo").textContent=data.example?"Lokales Anschauungsmodell":data.name+" · Stand "+data.rev;
    select();
  }
  async function load(){
    const mark=++token;
    model=null;choices=[];axis.replaceChildren();viewer.clear();
    $("measureData").hidden=true;window.consoleUI.summary("");
    $("measureInfo").textContent="Prüfe CAD-Stand …";
    try{
      const data=await sendAction("partner",{verb:"dimensions",value:{path:files.value,rev}});
      if(token===mark)display(data);
    }catch(e){
      if(token===mark)$("measureInfo").textContent="Datei, Stand oder Rechte prüfen. Bei einer geänderten Baugruppe die Maße im Projektzwilling erneut einlesen.";
    }
  }
  function enter(s){
    const previous=files.value;
    clear();
    project=s.project;rev=s.partner.rev;
    $("measureProject").textContent=project;
    const paths=new Set(s.partner.rows.filter(r=>r.unit==="mm"&&/ · X$/.test(r.name)&&r.path).map(r=>r.path));
    if($("dimensionNav").hidden||s.policy.tools.cad<2||s.policy.tools.files<2){
      $("measureInfo").textContent="Für den Vergleich benötigen Werkstatt, Gedächtnis, CAD und Dateien mindestens Stufe 2.";
    }else if(!paths.size){
      $("measureInfo").textContent="Lies im Projektzwilling die Maße einer B1-Baugruppe ein. Hier vergleichst du sie mit den Sollwerten deines Projekts.";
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
  return {enter,clear};
};

window.modelPreview=canvas=>{
  const ctx=canvas.getContext("2d");
  let worker,model,gesture,turn,tilt,pending=false,queued=false;
  function paint({data}){
    pending=false;
    const w=canvas.width,h=canvas.height;
    const layer=document.createElement("canvas");layer.width=w;layer.height=h;
    layer.getContext("2d").putImageData(new ImageData(data.image,w,h),0,0);
    ctx.clearRect(0,0,w,h);
    ctx.save();ctx.translate(w/2,h*.67);ctx.scale(1,.38);ctx.rotate(turn);
    const fade=ctx.createRadialGradient(0,0,90,0,0,w/2);
    fade.addColorStop(0,"#399ed060");fade.addColorStop(1,"#358dcc00");
    ctx.strokeStyle=fade;
    ctx.beginPath();
    for(let n=-440;n<450;n+=40){
      ctx.moveTo(n,-450);ctx.lineTo(n,450);ctx.moveTo(-450,n);ctx.lineTo(450,n);
    }
    ctx.lineWidth=1.6;ctx.stroke();
    ctx.restore();ctx.strokeStyle="#62cfff80";ctx.lineWidth=1.4;
    ctx.beginPath();ctx.ellipse(w/2,h/2,w*.46,h*.36,-.17,.25,5.1);ctx.stroke();
    ctx.shadowColor="#0284bf60";ctx.shadowBlur=22;
    ctx.drawImage(layer,0,0);
    const [a,b]=data.line;
    ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);
    ctx.lineWidth=3.5;ctx.strokeStyle="#ffbf52";ctx.shadowColor="#ff9200";ctx.shadowBlur=14;ctx.stroke();
    for(const p of data.line){
      ctx.fillStyle="#ffe0a2";ctx.beginPath();ctx.arc(...p,5,0,Math.PI*2);ctx.fill();
    }
    ctx.shadowBlur=0;
    if(queued)render();
  }
  function render(){
    if(!model)return;
    if(pending){queued=true;return;}
    queued=false;pending=true;
    worker.postMessage({...model,turn,tilt,width:canvas.width,height:canvas.height});
  }
  function clear(){
    worker?.terminate();worker=model=gesture=null;pending=queued=false;
    ctx.clearRect(0,0,canvas.width,canvas.height);
  }
  function draw(parts,part,coord){
    if(!worker){
      worker=new Worker("/model.js");
      worker.onmessage=paint;
      worker.onerror=()=>{clear();$("measureInfo").textContent="Die 3D-Vorschau ist nicht verfügbar.";};
      turn=-.72;tilt=.57;
    }
    model={parts,part,coord};render();
  }
  $("alignModel").onclick=()=>{turn=-.72;tilt=.57;render();};
  function move(x,y){turn+=x;tilt=Math.min(1.48,Math.max(-1.48,tilt+y));render();}
  canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);gesture=[e.clientX,e.clientY];};
  canvas.onpointermove=e=>{
    if(!gesture||!canvas.hasPointerCapture(e.pointerId))return;
    move((e.clientX-gesture[0])*.009,(e.clientY-gesture[1])*.009);gesture=[e.clientX,e.clientY];
  };
  canvas.onlostpointercapture=()=>{gesture=null;};
  canvas.onkeydown=e=>{
    const d={ArrowLeft:[-.12,0],ArrowRight:[.12,0],ArrowUp:[0,.12],ArrowDown:[0,-.12]}[e.key];
    if(d){e.preventDefault();move(...d);}
  };
  return {draw,clear};
};
