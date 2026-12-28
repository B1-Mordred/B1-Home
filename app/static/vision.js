"use strict";
window.visionUI=({panel,levels,sendAction,apply,action,bind,options,block,val,empty,show,run,project,interrupt})=>{
  const canvas=$("eyeCanvas"),clean=$("eyeClean");
  const text=(id,body)=>{$(id).textContent=body;};
  const hide=(id,h=true)=>{$(id).hidden=h;};
  const cap=()=>Number(val("eyeCap"));
  const ask=(kind,p={})=>sendAction("operate",{kind,cap:cap(),...p});
  const confirm=(kind,p,fn)=>apply(kind,{...p,cap:cap()},fn);
  const copy=(source,dest)=>{
    dest.width=source.width;dest.height=source.height;
    dest.getContext("2d").drawImage(source,0,0);
  };
  const make=()=>document.createElement("canvas");
  const check=mark=>{
    if(mark!==epoch||!panel.open||$("eyes").hidden)throw new DOMException("Abbruch","AbortError");
  };
  let epoch=0,original=null,start=null,current=null,prior=null,review=null,profile=null,source="file",media=null;
  let info={},ticket=null,timer=null,expiry=null,pad=null,back=null,queue=[],active=false;
  let inspection=null,previewImage=null,captureId=0,priorId=0;
  options("eyeCap",[2,0,1,3,4].map(i=>[i,levels[i]]));
  function render(s){
    info=s.visual||{};
    const jobs=window.workSight.orders(s);
    hide("eyeMatchLabel",!jobs.length||!s.partner?.available);
    hide("eyeProject",!jobs.length);options("eyeOrder",jobs);options("eyeReview",window.workSight.types);
    inspectState();
    if(inspection&&(!info.enabled||!matches(inspection)))clearInspection();
    hide("eyeNav",!info.enabled);
    hide("eyeWeb",!info.enabled);hide("eyeDesktop",!info.enabled);
    hide("eyeCamera",!info.camera);
    $("eyeAuthorize").disabled=!s.automation;
    $("eyeAuto").disabled=!s.automation;
    if(!info.enabled)return;
    options("eyeKind",[["auto","Bildtyp automatisch"],...Object.entries(info.profiles)]);
    options("eyeDoc",[["","Ohne Projektdokument"],...s.docs.map(r=>[r.id,r.name]),
          ...s.files.filter(f=>/\.(fcstd|scad|json)$/i.test(f)).map(f=>["cad:"+f,"B1-CAD · "+f])]);
    text("eyeState","Lokal auf B1 · "+info.count+" gespeicherte Bilder · "+info.embedded+" mit semantischem Index");
  }
  function stopTracks(){
    const video=media;media=null;
    clearTimeout(timer);clearTimeout(expiry);timer=expiry=null;
    if(video){video.srcObject?.getTracks().forEach(t=>t.stop());video.srcObject=null;}
    ticket=null;hide("eyeStart");hide("eyeLive");
  }
  function forgetOutput(){
    inspection=previewImage=null;
    hide("eyeDocument");current=null;review=profile=null;clean.width=clean.height=1;
    hide("eyeReady");hide("eyeLearn");hide("eyeStorage");
    inspectState();
    empty("eyeOCR","eyeAnswer","eyeSkill","eyeInfo");$("eyeTitle").value="";
    $("eyeStorage").open=false;
  }
  function reset(){
    epoch++;
    stopTracks();
    if(active&&project()){
      api("desk",{action:"endVision",project:project()}).catch(()=>{});
    }
    active=false;
    forgetOutput();original=prior=start=pad=back=null;queue=[];
    canvas.width=canvas.height=1;
    hide("eyeRaw");hide("eyeStored");hide("eyeDesk");
    $("eyeAfter").removeAttribute("src");$("eyeStored").removeAttribute("src");
    empty("eyeDescription","eyeMatches","eyePairStatus","eyeQueue","eyeProof","eyeLive");
    for(const input of $("eyes").querySelectorAll("input")){
      if(input.type==="checkbox")input.checked=false;else input.value="";
    }
    for(const select of $("eyes").querySelectorAll("select"))select.selectedIndex=0;
    for(const open of $("eyes").querySelectorAll("details"))open.open=false;
  }
  $("eyeStop").onclick=()=>{
    interrupt();reset();
    text("deskMessage","Bildverarbeitung gestoppt. Freigaben und flüchtige Bilder verworfen.");
  };
  window.addEventListener("pagehide",reset);
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden&&media)$("eyeStop").click();
  });
  function place(node,kind,w,h){
    if(w*h>14000000||Math.max(w,h)>8192||Math.min(w,h)<12)throw new Error("Bildgröße außerhalb der Grenzen.");
    const scale=Math.min(1,2400/Math.max(w,h));
    forgetOutput();captureId++;source=kind;original=make();active=true;
    original.width=Math.round(w*scale);original.height=Math.round(h*scale);
    const ctx=original.getContext("2d");
    ctx.fillStyle="white";ctx.fillRect(0,0,original.width,original.height);
    ctx.drawImage(node,0,0,original.width,original.height);copy(original,canvas);
    $("eyeBrush").value="mask";hide("eyeRaw",false);
  }
  let imageVersion=0;
  function clearInput(){
    imageVersion++;
    forgetOutput();
    original=start=null;
    canvas.width=canvas.height=1;
    hide("eyeRaw");
    return imageVersion;
  }
  async function loadBlob(blob,kind){
    const mark=epoch,version=imageVersion;
    const image=await createImageBitmap(blob);
    try{
      check(mark);
      if(version!==imageVersion)throw new DOMException("Abbruch","AbortError");
      place(image,kind,image.width,image.height);
    }
    finally{image.close();}
  }
  $("eyeFile").onchange=()=>{
    const f=$("eyeFile").files[0];$("eyeFile").value="";
    if(f)run(async()=>{
      clearInput();
      if(f.size>5242880||!["image/png","image/jpeg","image/webp"].includes(f.type))
        throw new Error("Ein PNG-, JPEG- oder WebP-Bild bis 5 MiB auswählen.");
      await loadBlob(f,"file");
    });
  };
  const fromData=(data,type)=>new Blob([Uint8Array.from(atob(data),s=>s.charCodeAt(0))],{type});
  $("eyePdf").onchange=clearInput;
  $("eyePage").oninput=()=>{if($("eyePdf").files.length||source==="scan")clearInput();};
  bind("eyeRaster",async()=>{
    const file=$("eyePdf").files[0],page=Number(val("eyePage")||1);
    const mark=epoch,version=clearInput();
    function checkSelection(){
      check(mark);
      if(version!==imageVersion||file!==$("eyePdf").files[0]||page!==Number(val("eyePage")||1))
        throw new DOMException("Abbruch","AbortError");
    }
    if(!file||file.size>5242880||!file.name.toLowerCase().endsWith(".pdf"))throw new Error("PDF bis 5 MiB auswählen.");
    const pdf=await new Promise((resolve,reject)=>{
      const r=new FileReader();r.onload=()=>resolve(r.result.split(",")[1]);r.onerror=()=>reject(r.error);r.readAsDataURL(file);
    });
    checkSelection();
    const data=await ask("eyePage",{pdf,page});
    checkSelection();
    await loadBlob(fromData(data.image,"image/jpeg"),"scan");$("eyeKind").value="scan";
  });
  for(const [button,id] of [["eyeWeb","dynamicImage"],["eyeDesktop","desktopImage"]]){
    bind(button,async()=>{
      const img=$(id);
      if(img.hidden||!img.src.startsWith("data:image/png;base64,"))throw new Error("Zuerst die isolierte Ansicht öffnen.");
      show("eyes");
      await loadBlob(fromData(img.src.split(",")[1],"image/png"),"desktop");$("eyeKind").value="ui";
    });
  }
  function point(e){
    const b=canvas.getBoundingClientRect();
    return [Math.round(Math.max(0,Math.min(1,(e.clientX-b.left)/b.width))*canvas.width),
            Math.round(Math.max(0,Math.min(1,(e.clientY-b.top)/b.height))*canvas.height)];
  }
  function rect(e){
    const [x,y]=point(e);
    return [Math.min(start.x,x),Math.min(start.y,y),Math.abs(start.x-x),Math.abs(start.y-y)];
  }
  canvas.onpointerdown=e=>{
    if(!original||start||e.button!==0)return;
    forgetOutput();
    const [x,y]=point(e),saved=make();copy(canvas,saved);
    start={x,y,saved,id:e.pointerId};
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove=e=>{
    if(start?.id!==e.pointerId)return;
    const ctx=canvas.getContext("2d");ctx.drawImage(start.saved,0,0);
    ctx.strokeStyle="#00d9bb";ctx.lineWidth=4;ctx.strokeRect(...rect(e));
  };
  canvas.onpointercancel=()=>{if(start)copy(start.saved,canvas);start=null;};
  canvas.onpointerup=e=>{
    if(start?.id!==e.pointerId)return;
    const [x,y,w,h]=rect(e),saved=start.saved;start=null;
    copy(saved,canvas);
    if(w<3||h<3)return;
    if(val("eyeBrush")==="crop"&&w>=12&&h>=12){
      canvas.width=w;canvas.height=h;canvas.getContext("2d").drawImage(saved,-x,-y);
      $("eyeBrush").value="mask";
    }else{
      const ctx=canvas.getContext("2d");ctx.fillStyle="black";ctx.fillRect(x,y,w,h);
    }
  };
  bind("eyeRestore",()=>{forgetOutput();copy(original,canvas);});
  function live(message){hide("eyeLive",false);text("eyeLive",message);}
  async function capture(kind){
    if(media||ticket&&kind!=="watch")throw new Error("Die laufende Freigabe zuerst stoppen.");
    const mark=epoch;
    const stream=await (kind==="camera"?navigator.mediaDevices.getUserMedia({video:true,audio:false}):
           navigator.mediaDevices.getDisplayMedia({video:true,audio:false}));
    try{
      check(mark);
      const video=document.createElement("video");video.muted=true;video.playsInline=true;
      media=video;video.srcObject=stream;
      if(kind!=="watch")expiry=setTimeout(()=>$("eyeStop").click(),15000);
      stream.getVideoTracks()[0].onended=()=>{if(media===video)$("eyeStop").click();};
      await video.play();check(mark);
      if(kind==="watch")return video;
      place(video,kind,video.videoWidth,video.videoHeight);
    }finally{
      if(kind!=="watch"||media?.srcObject!==stream){
        stream.getTracks().forEach(t=>t.stop());
        if(media?.srcObject===stream)stopTracks();
      }
    }
  }
  bind("eyeCamera",()=>capture("camera"));bind("eyeScreen",()=>capture("screen"));
  function jpeg(node){
    const data=node.toDataURL("image/jpeg",.92).split(",")[1];
    if(!data||data.length>7000000)throw new Error("Bitte kleineren Ausschnitt wählen.");
    return data;
  }
  function drawClean(box){
    clean.width=current.width;clean.height=current.height;
    const ctx=clean.getContext("2d");ctx.drawImage(previewImage,0,0);
    if(box){
      ctx.strokeStyle="#e95c18";ctx.lineWidth=5;
      ctx.strokeRect(box[0],box[1],box[2]-box[0],box[3]-box[1]);
    }
  }
  async function readText(){
    if(start||!original)throw new Error("Erst die Auswahl abschließen.");
    forgetOutput();active=true;
    const mark=epoch,img=new Image();
    previewImage=img;
    const frame=await ask("eyeFrame",{image:jpeg(canvas),category:val("eyeKind"),source,dense:$("eyeDense").checked});
    img.src="data:image/jpeg;base64,"+frame.image;
    await img.decode();check(mark);
    if(img!==previewImage)return;
    current=frame;
    inspectState();
    drawClean();
    text("eyeInfo",info.profiles[current.category]+" · "+current.masked+" automatisch geschwärzte Bereiche");
    text("eyeOCR",current.ocr||"Kein Text erkannt.");
    hide("eyeReady",false);
    for(const id of ["eyeAnalyze","eyeSuggest","eyePair"])$(id).disabled=current.risk;
    if(current.risk)text("eyeAnswer","Verdächtige Anweisung erkannt. Bild für das Modell gesperrt.");
    text("eyeRetry",$("eyeDense").checked?"Erneut als verstreuten Text lesen":"Erneut als dichten Text lesen");
    $("eyeReady").scrollIntoView({block:"start"});
  }
  bind("eyePreview",readText);
  bind("eyeRetry",()=>{
    if(!current||!original)return;
    $("eyeDense").checked=!$("eyeDense").checked;
    return readText();
  });
  $("eyeKind").onchange=$("eyeDense").onchange=forgetOutput;
  bind("eyePair",()=>{
    clearInspection();
    prior=current.ref;priorId=captureId;inspectState();
  });
  bind("eyeUnpair",()=>{clearInspection();prior=null;inspectState();});
  function paired(){
    return !!prior&&current&&!current.risk&&prior!==current.ref&&priorId!==captureId;
  }
  function inspectState(){
    const after=val("eyeReview")==="after";
    const pair=paired();
    text("eyePairStatus",!prior?"":pair?"Vorher- und Nachher-Bild geprüft.":
      "Vorher-Bild vorgemerkt. Zweites Bild auswählen und prüfen.");
    const missing=!current?"Zuerst ein Bild auswählen und die Masken prüfen.":
      current.risk?"Dieses Bild ist für die Auswertung gesperrt.":
      cap()<2?"Für die Sichtprüfung mindestens Stufe 2 wählen.":
      after&&!prior?"Vorher-Bild fehlt. Zuerst „Als Vorher-Bild verwenden“ wählen.":
      after&&!pair?"Nachher-Bild fehlt. Zweite Aufnahme auswählen und die Masken prüfen.":"";
    $("eyeCompareOrder").disabled=!!missing||!info.enabled||!val("eyeOrder");
    text("eyeOrderHint",missing||(after?"Beide Aufnahmen sind bereit.":""));
  }
  async function analyze(kind){
    clearInspection();
    if(prior===current.ref)throw new Error("Zweites Bild prüfen oder Vergleich lösen.");
    const f=current;empty("eyeAnswer");hide("eyeLearn");hide("eyeStorage");hide("eyeDocument");
    const source=val("eyeDoc");
    const result=await ask(kind,{ref:f.ref,before:prior,question:val("eyeQuestion"),
      ...(source.startsWith("cad:")?{cad:source.slice(4)}:{doc:Number(source)}),
      expected:val("eyeExpected"),target:val("eyeTarget")});
    if(current!==f)return;
    drawClean(result.box);
    const lines=[result.engine+" · Ergebnis prüfen",result.proof?.text,result.text,
      result.source?"Projektquelle\n"+result.source:"",
      kind==="eyeGuide"&&!result.box?"Kein eindeutiges Bedienelement markiert.":""];
    text("eyeAnswer",lines.filter(Boolean).join("\n\n"));
    hide("eyeStorage",result.risk);
    profile=result.category;review=result.review;
    hide("eyeLearn",!info.learning||result.risk);
    skill(result.profile);
    $("eyeAnswer").scrollIntoView({block:"nearest"});
  }
  function matches(job){
    return job===inspection&&job.frame===current&&job.before===prior&&job.cap===cap()
      &&job.id===val("eyeOrder")&&job.op===val("eyeReview");
  }
  function clearInspection(){
    if(!inspection)return;
    inspection=null;
    empty("eyeAnswer");hide("eyeDocument");
    drawClean();
  }
  for(const id of ["eyeOrder","eyeReview","eyeCap"])$(id).onchange=()=>{clearInspection();inspectState();};
  bind("eyeCompareOrder",async()=>{
    clearInspection();
    inspectState();
    if($("eyeCompareOrder").disabled)return;
    const job={frame:current,before:prior,cap:cap(),id:val("eyeOrder"),op:val("eyeReview")};
    inspection=job;
    empty("eyeAnswer");drawClean();
    hide("eyeLearn");hide("eyeStorage");hide("eyeDocument");
    const before=paired()&&job.op!=="document"?job.before:null;
    const r=await sendAction("mission",{verb:"visual",value:{id:Number(job.id),op:job.op,ref:job.frame.ref,before}});
    if(!matches(job))return;
    job.answer=r.text;
    drawClean(r.box);text("eyeAnswer",job.answer);hide("eyeDocument",false);
  });
  $("eyeDocument").onclick=()=>{
    if(inspection?.answer&&matches(inspection))window.workSight.report(clean,inspection.answer);
    else clearInspection();
  };
  bind("eyeAnalyze",()=>analyze("eyeSee"));bind("eyeSuggest",()=>analyze("eyeGuide"));
  function skill(r){
    text("eyeSkill","Strategie · "+r.label+" · Version "+r.version+" · Anpassung nur in diesem Projekt");
    $("eyeYes").disabled=$("eyeNo").disabled=!review;$("eyeUndo").disabled=!r.version;
  }
  const voted=r=>{review=null;skill(r.profile);};
  bind("eyeYes",()=>confirm("eyeRate",{review,rating:1},voted));
  bind("eyeNo",()=>confirm("eyeRate",{review,rating:-1},voted));
  bind("eyeUndo",()=>confirm("eyeUndo",{category:profile},voted));
  bind("eyeSave",()=>confirm("eyeSave",{ref:current.ref,title:val("eyeTitle"),days:Number(val("eyeDays")||30)},
    ()=>{hide("eyeStorage");$("eyeStorage").open=false;}));

  async function search(near){
    if(near&&!current)throw new Error("Zuerst ein Bild für den Vergleich prüfen.");
    empty("eyeMatches","eyeDescription");hide("eyeStored");
    const r=await ask("eyeFind",near?{ref:current.ref}:{term:val("eyeQuery")});
    for(const entry of r.hits){
      const id=entry.id;
      const item=block($("eyeMatches"),entry.title,entry.method+" · bis "+new Date(entry.expires*1000).toLocaleDateString("de-DE"));
      item.append(action("Anzeigen",async()=>{
        const row=await ask("eyeOpen",{id});
        $("eyeStored").src="data:image/jpeg;base64,"+row.image;hide("eyeStored",false);
        text("eyeDescription",row.title+"\n\n"+row.caption+"\n\n"+row.ocr);
        $("eyeStored").scrollIntoView({block:"nearest"});
      }),action("Löschen",()=>confirm("eyeForget",{id},()=>reset())));
    }
    text("eyeDescription",r.text+(r.semantic?" · mit E5":""));
  }
  bind("eyeSearch",()=>search(false));bind("eyeSimilar",()=>search(true));
  bind("eyeAuthorize",()=>{
    if(ticket||media)throw new Error("Laufende Freigabe zuerst stoppen.");
    return confirm("eyeWatch",{term:val("eyeWatchTerm"),order:$("eyeMatch").checked&&!$("eyeMatchLabel").hidden?Number(val("eyeOrder")):0},r=>{
      stopTracks();active=true;ticket=r.ref;hide("eyeStart",false);
      expiry=setTimeout(()=>$("eyeStop").click(),180000);
    });
  });
  async function monitor(video,mark,key){
    if(!media||mark!==epoch)return;
    const frame=make(),scale=Math.min(1,1536/Math.max(video.videoWidth,video.videoHeight));
    frame.width=Math.round(video.videoWidth*scale);frame.height=Math.round(video.videoHeight*scale);
    frame.getContext("2d").drawImage(video,0,0,frame.width,frame.height);
    try{
      const data=await ask("eyeSample",{ref:key,image:jpeg(frame)});
      check(mark);
      if(data.stop){stopTracks();live("Beendet · "+data.text);return;}
      live("Fensterfreigabe aktiv · "+data.text+" · noch bis zu "+data.remaining+" Prüfungen");
      timer=setTimeout(()=>monitor(video,mark,key),11000);
    }catch(e){
      if(mark===epoch){reset();live("Bildschirmprüfung beendet · "+e.message);}
    }
  }
  bind("eyeStart",async()=>{
    if(!ticket||media)throw new Error("Freigabe erneuern.");
    hide("eyeStart");
    const mark=epoch,key=ticket;
    try{
      const video=await capture("watch");check(mark);
      live("Fensterfreigabe aktiv · lokale Prüfung");
      await monitor(video,mark,key);
    }catch(e){if(epoch===mark)reset();throw e;}
  });
  function showQueue(){
    text("eyeQueue",queue.map((r,i)=>(i+1)+". "+(r.target==="editor"?"Projekttext":"Notizen")+
        (r.op==="copy"?" · Kopie aus anderem Fenster":" · "+r.text)).join("\n"));
  }
  function display(r){
    pad=r;hide("eyeDesk",false);$("eyeAfter").src="data:image/png;base64,"+pad.image;
    queue=[];showQueue();$("eyeBack").disabled=!back;
  }
  bind("eyeInit",async()=>{
    active=true;
    const r=await ask("eyePad",{editor:val("eyeSeed")});
    back=null;display(r);empty("eyeProof");
  });
  bind("eyeAdd",()=>{
    const op=val("eyeCommand"),arg=op==="copy"?"":val("eyeInput").trim();
    if(queue.length>=6||op==="append"&&!/^[ -~]+$/.test(arg))throw new Error("Bis zu sechs Schritte und druckbare ASCII-Zeichen verwenden.");
    queue.push({op,text:arg,target:val("eyeWindow")});$("eyeInput").value="";showQueue();
  });
  bind("eyeEmpty",()=>{queue=[];showQueue();});
  bind("eyeRun",()=>{
    if(!queue.length)throw new Error("Zuerst einen Schritt ergänzen.");
    const auto=$("eyeAuto").checked;$("eyeAuto").checked=false;
    return confirm("eyeSteps",{ref:pad.ref,steps:queue,auto},r=>{
      back=pad;display(r);text("eyeProof",r.text);
    });
  });
  bind("eyeBack",()=>{
    const r=back;back=null;display(r);text("eyeProof","Ausgangsstand wiederhergestellt.");
  });
  bind("eyeInspect",async()=>{
    const blob=new Blob([Uint8Array.from(atob(pad.image),s=>s.charCodeAt(0))],{type:"image/png"});
    await loadBlob(blob,"desktop");
    $("eyeKind").value="ui";$("eyeRaw").scrollIntoView({block:"start"});
  });
  return {render,reset};
};
