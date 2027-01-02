"use strict";
window.wledUI=({panel,sendAction,confirmAction,bind,options,reload,val,empty})=>{
  let scope="",model=null,layout="",version=0,dirty=false,reading=false;
  let draft=null;
  const device=()=>val("wledDevice"),num=id=>$(id).valueAsNumber;
  const label=id=>val(id).trim().toLowerCase();
  const current=()=>model?.devices.find(row=>row.device===device());
  const text=(id,value)=>$(id).textContent=value;
  const rgb=["weiß","rot","grün","blau","türkis","violett","gelb","orange","rosa"];
  options("wledCap",["Aus","Lesen und Vorschau","Direkt schalten","Ausschalttimer","Geplantes Lichtbild"].map((x,i)=>[i,i+" · "+x]));
  function reset(){
    draft=null;scope="";model=null;layout="";version++;dirty=false;empty("wledRows","wledEffects","wledNetwork","wledCandidate","wledEffectCount");$("wledPanel").hidden=true;
    empty("wledDevice","wledScene","wledFeedback","wledTitle","wledWhen");
    for(const id of ["wledKey","wledName","wledRoom","wledSceneName"])$(id).value="";
    $("wledCap").value="2";$("wledMax").value=60;
    for(const id of ["wledMinutes","wledRGB","wledWhite","wledSpeed","wledIntensity"])
      $(id).value=$(id).defaultValue;
  }
  function palette(r){
    return [...(r.white?["warmweiß"]:[]),...(r.rgb?rgb:[]),"aus"];
  }
  function sections(){
    const r=current(),count=Number(val("wledCount"));
    empty("wledRows");
    for(let i=0;i<count;i++){
      const row=document.createElement("div");
      row.className="row";
      function field(title,tag){
        const label=document.createElement("label"),input=document.createElement(tag);
        label.append(title,input);row.append(label);
        return input;
      }
      const end=field("Abschnitt "+(i+1)+" bis Pixel","input");
      end.type="number";end.min=i+1;end.max=r.pixels-count+i+1;
      end.value=Math.floor((i+1)*r.pixels/count);end.disabled=i===count-1;
      const paint=field("Farbe","select"),motion=field("Effekt","select");
      for(const color of palette(r))paint.add(new Option(color,color));
      for(const name of ["Dauerlicht","Lauflicht vorwärts","Lauflicht rückwärts"])motion.add(new Option(name));
      $("wledRows").append(row);
    }
  }
  function zones(){
    let start=0;
    return Array.from($("wledRows").children,row=>{
      const stop=row.querySelector("input").valueAsNumber;
      const [paint,motion]=row.querySelectorAll("select");
      if(!Number.isInteger(stop)||stop<=start||stop>current().pixels)throw new Error("Bitte die Pixelgrenzen aufsteigend angeben.");
      const zone={start,stop,col:[paint.value,"aus","aus"],fx:motion.selectedIndex?28:0,rev:motion.selectedIndex===2,
        sx:num("wledSpeed"),ix:num("wledIntensity")};
      start=stop;
      return zone;
    });
  }
  function mode(){
    const op=val("wledMode");
    $("wledSplit").hidden=op!=="split";
    $("wledPaint").hidden=["dim","zones"].includes(op);
    $("wledSections").hidden=op!=="zones";
    $("wledRange").hidden=!["chase","solid"].includes(op);
    $("wledMotion").hidden=op!=="chase"&&op!=="zones";
    $("wledReverse").parentElement.hidden=op==="zones";
    $("wledCustom").hidden=$("wledPaint").hidden||val("wledColor")!=="rgbw";
  }
  function scene(){
    const r=current(),missing=!val("wledScene");
    $("wledDelete").disabled=missing||model.level<2;
    $("wledPlay").disabled=missing||!r?.control;
    $("wledSchedule").disabled=missing||!r||r.auto<4;
  }
  function protectSelection(){
    const mismatch=draft||!current()||label("wledKey")!==device();
    $("wledLimit").disabled=$("wledForget").disabled=!!mismatch||$("wledPair").disabled;
  }
  function select(){
    const r=current();
    dirty=false;$("wledRoom").value=r?.room||"";
    $("wledKey").value=r?.device||"";$("wledName").value=r?.name||"";
    $("wledMax").value=r?.maximum??60;$("wledCap").value=r?.cap??2;
    $("wledSettings").open=!r||!!model.discovery?.candidates?.length;
    $("wledNaming").hidden=!r?.unnamed;
    $("wledCatalogue").hidden=!r?.effectCount;
    text("wledEffectCount",r?.effectCount?"Firmware · "+r.effectCount+" Effektplätze":"");
    text("wledEffects",r?.available?.length?r.available.map(x=>x.id+" · "+x.name).join("  /  "):"Keine Effektliste empfangen.");
    $("wledLimit").title="Name, Raum und Grenzen der gewählten Leuchte ändern";
    $("wledSettings").oninput=()=>{dirty=true;protectSelection();};
    $("wledControls").hidden=!r;
    $("wledPair").disabled=model.level<2&&!model.setup;
    protectSelection();
    $("wledOff").disabled=!r?.control;
    $("wledView").disabled=!r||r.level<1;
    text("wledFeedback","");
    text("wledTitle",r?r.name+" · "+r.pixels+" Pixel · "+(r.white?"RGBW":"RGB")+" · Stufe "+r.level+" · max. "+r.maximum+" %":"Leuchte einrichten");
    if(!r){layout="";empty("wledRows","wledScene");return;}
    const key=[r.device,r.pixels,r.slots,r.rgb,r.white].join("/");
    const changed=key!==layout;layout=key;
    const colors=palette(r).map(x=>[x,x]);
    options("wledColor",r.rgb?[...colors,["rgbw","Eigener Farbton"]]:colors);
    options("wledSecond",colors);
    $("wledWhite").disabled=!r.white;
    $("wledStart").max=$("wledEnd").max=r.pixels;
    if(changed){
      $("wledMode").value="solid";$("wledColor").selectedIndex=0;
      $("wledStart").value=1;$("wledEnd").value=r.pixels;
      $("wledCut").max=r.pixels-1;$("wledCut").value=Math.floor(r.pixels/2);
      $("wledBrightness").value=Math.min(30,r.maximum);
      $("wledReverse").checked=false;
      const count=Math.min(r.pixels,r.slots);
      options("wledCount",Array.from({length:count},(_,i)=>[i+1,String(i+1)]));
      $("wledCount").value=Math.min(2,count);
      sections();
    }
    $("wledBrightness").max=r.maximum;
    if(num("wledBrightness")>r.maximum)$("wledBrightness").value=r.maximum;
    options("wledScene",r.scenes.map(x=>[x,x]));
    $("wledApply").disabled=!r.control;
    $("wledApply").title=r.control?"":deviceAccess.controlHint("die Leuchte",r.cap,2);
    $("wledCapture").disabled=r.level<2;
    $("wledSim").disabled=r.level<1;
    $("wledTimer").disabled=!r.control||r.auto<3;
    $("wledJob").hidden=!r.timer;
    text("wledWhen",r.timer?r.timer.mode+" · "+new Date(r.timer.when*1000).toLocaleTimeString("de-DE"):"");
    mode();scene();
  }
  function render(s){
    if(!s.wled?.enabled||scope!==s.project){window.setupGuide.forget("wled");reset();}
    if(!s.wled?.enabled){window.setupGuide.forget("wled");return;}
    model=s.wled;scope=s.project;version++;
    const d=model.discovery||{},candidates=d.candidates||[];
    options("wledCandidate",candidates.map(r=>[r.device,r.device+" · "+r.pixels+" Pixel"+(r.blocked?" · entfernt":"")]));
    $("wledUnbound").hidden=!candidates.length;
    $("wledRefresh").disabled=model.level<1;
    const count=model.devices.filter(r=>r.advertised).length;
    const status={waiting:"WLED-Suche läuft …",ready:"mDNS · "+count+" im Projekt erreichbar",
      disabled:"Automatische Suche aus",locked:"Erkennung gesperrt",interface:"Keine geeignete LAN-Schnittstelle",
      error:"mDNS nicht verfügbar",unverified:"Keine WLED-Antwort bestätigt",unavailable:"Gateway nicht erreichbar"};
    text("wledNetwork",(status[d.status]||"")+(d.automatic===false?" · Zuordnung nur manuell":"")+
      (candidates.length?" · "+candidates.length+" ohne Zuordnung":""));
    $("wledPanel").hidden=false;
    $("wledGroups").hidden=!model.groups?.length;
    options("wledGroup",(model.groups||[]).map(name=>[name,name]));
    options("wledDevice",model.devices.map(r=>[r.device,[r.name,r.room,r.changed?"Gerät prüfen":r.device].filter(Boolean).join(" · ")]));
    if(draft){
      const matches=candidates.filter(r=>r.device===draft.device&&r.catalogId===draft.catalogId&&r.blocked===draft.blocked);
      if(matches.length===1&&(model.level>=2||model.setup)&&!model.devices.some(r=>r.device===draft.device)){
        $("wledCandidate").value=draft.device;
        $("wledDevice").selectedIndex=-1;
        protectSelection();return;
      }
      window.setupGuide.wledMissing();
    }
    window.setupGuide.deviceSelection("wled",device());
    select();
  }
  function requiredNumber(id){
    const input=$(id);
    if(!input.value||!input.validity.valid||!Number.isInteger(num(id))){
      const name=input.labels[0]?.textContent.trim()||"Zahlenwert";
      throw Object.assign(Error(name+" bitte als ganze Zahl im erlaubten Bereich eingeben."),{field:input});
    }
    return num(id);
  }
  function command(){
    const op=val("wledMode"),cmd={op,brightness:requiredNumber("wledBrightness")};
    if(op==="dim")return cmd;
    if(op==="zones")return {...cmd,zones:zones()};
    cmd.color=val("wledColor");
    if(cmd.color==="rgbw")cmd.color=[...val("wledRGB").slice(1).match(/../g).map(x=>parseInt(x,16)),current().white?requiredNumber("wledWhite"):0];
    if(op==="split")return {...cmd,cut:requiredNumber("wledCut"),second:val("wledSecond")};
    if(op==="chase")Object.assign(cmd,{speed:num("wledSpeed"),intensity:num("wledIntensity"),reverse:$("wledReverse").checked});
    return {...cmd,start:requiredNumber("wledStart")-1,stop:requiredNumber("wledEnd")};
  }
  async function send(verb,data={}){
    const value={device:device(),...data};
    if(["limit","forget"].includes(verb)&&(draft||!current()||label("wledKey")!==value.device))
      throw new Error("Zuerst die zu ändernde Leuchte auswählen.");
    const binding=draft,valid=verb==="pair"?window.setupGuide.deviceRequest():()=>true;
    if(verb==="pair")window.setupGuide.validateLight(value.device);
    let out=await sendAction("wled",{verb,value});
    if(out.token){
      $("stepUp").hidden=false;$("extraCode").value="";
      let ok,code;
      try{ok=await confirmAction(out.preview);code=val("extraCode");}
      finally{$("stepUp").hidden=true;$("extraCode").value="";}
      if(!ok||!panel.open||binding!==draft||!valid()){if(panel.open)await sendAction("discard");return "Verworfen.";}
      out=await sendAction("confirm",{token:out.token,code});
    }
    if(!["view","simulate"].includes(verb)){
      if(verb==="pair"&&binding&&binding===draft&&valid()){
        draft=null;
        $("wledDevice").value=binding.previous;
        select();
      }
      await reload();
      if(verb==="pair"&&valid()&&!draft){
        $("wledDevice").value=value.device;select();
        window.setupGuide.paired("wled",value.device);
      }
      if(verb==="forget")window.setupGuide.forget("wled");
    }
    if(device()===value.device)text("wledFeedback",out.text);
    return out.text;
  }
  $("wledCount").onchange=sections;
  $("wledDevice").onchange=()=>{draft=null;window.setupGuide.forget("wled");select();};
  $("wledScene").onchange=scene;
  $("wledMode").onchange=$("wledColor").onchange=mode;
  function openLight(id){
    const matches=model?.discovery?.candidates?.filter(r=>r.catalogId===id&&!r.blocked)||[];
    if(!id||matches.length!==1)return window.setupGuide.wledMissing();
    fillCandidate(matches[0]);
  }
  $("wledChoose").onclick=()=>{
    const matches=model?.discovery?.candidates?.filter(r=>r.device===val("wledCandidate"))||[];
    if(matches.length!==1)return window.setupGuide.wledMissing();
    fillCandidate(matches[0]);
  };
  $("wledCandidate").onchange=()=>{if(draft)window.setupGuide.forget("wled");};
  function fillCandidate(row){
    window.setupGuide.start("wled");
    const previous=device();
    if(!window.setupGuide.wledSource(row.catalogId,row.device,()=>{
      if(!draft)return;
      draft=null;
      if(model){$("wledDevice").value=previous;select();}
    }))return;
    draft={...row,previous};
    $("wledCandidate").value=row.device;
    if(val("wledCandidate")!==row.device)return window.setupGuide.wledMissing();
    $("wledDevice").selectedIndex=-1;
    select();
    $("wledKey").value=row.device;$("wledName").value=$("wledRoom").value="";
    $("wledMax").value=60;$("wledCap").value="2";dirty=true;
    $("wledName").focus();
  }
  bind("wledRefresh",async()=>{
    const project=scope,wled=await sendAction("wled",{verb:"discover",value:{}});
    if(scope===project)render({project,wled});
    return $("wledNetwork").textContent;
  });
  setInterval(async()=>{
    if(!panel.open||panel.dataset.section!=="nodes"||!model?.enabled||document.hidden||$("confirm").open||reading||dirty)return;
    const mark=version;reading=true;
    try{
      const data=await (await api("desk?wled=1",undefined,AbortSignal.timeout(4000))).json();
      if(mark===version&&panel.open&&scope===data.project&&!dirty&&panel.dataset.section==="nodes"&&!$("confirm").open
        &&JSON.stringify(model)!==JSON.stringify(data.wled))render(data);
    }catch{if(mark===version)text("wledNetwork","Gerätestand nicht verfügbar");}
    finally{reading=false;}
  },6000);
  const limits=()=>({name:label("wledName"),room:label("wledRoom"),cap:Number(val("wledCap")),maximum:num("wledMax")});
  bind("wledPair",()=>send("pair",{device:label("wledKey"),...limits()}));
  bind("wledLimit",()=>send("limit",limits()));
  bind("wledForget",()=>send("forget"));
  bind("wledView",()=>send("view"));
  bind("wledSim",()=>send("simulate",{command:command()}));
  bind("wledApply",()=>send("command",{command:command()}));
  bind("wledCapture",()=>send("capture",{name:label("wledSceneName")}));
  bind("wledPlay",()=>send("command",{command:{op:"scene",name:val("wledScene")}}));
  bind("wledDelete",()=>send("delete",{name:val("wledScene")}));
  function minutes(){
    const input=$("wledMinutes");
    if(!input.value||!input.validity.valid)
      throw Object.assign(new Error("Bitte 1 bis 180 ganze Minuten eingeben."),{field:input});
    return input.valueAsNumber;
  }
  bind("wledGroupPlay",async()=>{
    const result=await sendAction("house",{verb:"play",value:{name:val("wledGroup")}});
    await reload();
    return result.text;
  });
  bind("wledTimer",()=>send("timer",{minutes:minutes()}));
  bind("wledSchedule",()=>send("schedule",{minutes:minutes(),name:val("wledScene")}));
  bind("wledCancel",()=>send("cancel"));
  // Off must still work while the main desk holds a session lock.
  $("wledOff").onclick=async()=>{
    const project=scope,id=device();
    let message="Aus nicht bestätigt. Bitte vor Ort prüfen.";
    try{message=(await (await api("desk",{action:"wledStop",project,device:id})).json()).text;}catch{}
    if(scope===project&&device()===id){
      $("wledJob").hidden=true;
      text("wledFeedback",message);
    }
  };
  return {render,reset,palette,openLight,
    setLight:(id,command)=>send("command",{device:id,command}),
    async off(id){
      if(!scope||!model?.devices.some(r=>r.device===id&&r.control))return;
      return (await (await api("desk",{action:"wledStop",project:scope,device:id})).json()).text;
    }};
};
