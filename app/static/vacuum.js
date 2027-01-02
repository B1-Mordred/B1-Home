"use strict";
window.vacuumUI=({panel,sendAction,confirmAction,bind,options,reload,val,empty,run,download})=>{
  const canvas=$("vacMap"),ctx=canvas.getContext("2d");
  let scope="",model=null,floor=[],epoch=0,live=null,origin=null,first=null,reading=false;
  const setting={vacuum:"Saugen",mop:"Wischen",vacuum_and_mop:"Saugen und Wischen",vacuum_then_mop:"Erst saugen, dann wischen",
    min:"Minimal",low:"Niedrig",medium:"Mittel",high:"Hoch",turbo:"Turbo",max:"Maximal",off:"Aus"};
  const states={docked:"An der Station",idle:"Bereit",cleaning:"Reinigung läuft",paused:"Pausiert",error:"Störung",returning:"Rückfahrt",manual_control:"Manuelle Fahrt",moving:"Unterwegs"};
  const dev=()=>val("vacSelect"),num=id=>$(id).valueAsNumber;
  const survey=window.surveyUI({bind,options,val,sendAction,save,dev,empty});
  const box=()=>["vacX","vacY","vacX2","vacY2"].map(num);
  const target=()=>{const t=val("vacTarget");return {action:t.split("/")[0],arg:t.split("/")[1],mode:val("vacMode")||null};};
  const text=(id,value)=>$(id).textContent=value;
  const active=()=>panel.open&&panel.dataset.section==="nodes"&&model?.enabled&&(model.level>0||model.devices.some(d=>d.device===dev()&&d.control))&&dev()&&!document.hidden;
  function locationName(){
    if(!live?.ready||!live.frame)return "";
    return Object.entries(live.rooms||{}).find(([name,t])=>t.frame===live.frame&&t.id===live.current&&t.name===live.segments[t.id])?.[0]||"";
  }
  function marker(){
    const svg=$("nodeMap");
    svg.querySelector(".vacMarker")?.remove();
    const room=floor.find(r=>r.name===locationName());
    if(!room)return;
    const mark=document.createElementNS(svg.namespaceURI,"circle");
    for(const [k,v] of Object.entries({class:"vacMarker",cx:room.x+room.width*.5,cy:room.y+room.depth*.73,r:Math.min(room.width,room.depth)*.065}))
      mark.setAttribute(k,String(v));
    const label=document.createElementNS(svg.namespaceURI,"title");
    label.textContent="Sauger im Raum "+room.name+" · symbolische Position";mark.append(label);svg.append(mark);
  }
  function draw(){
    ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,canvas.width,canvas.height);origin=null;
    const m=live?.ready&&live.map;
    if(!m){
      ctx.font="25px system-ui";ctx.fillStyle="#a3bfce";ctx.textAlign="center";ctx.fillText("Keine aktuelle Karte",480,300);return;
    }
    const p=m.pixel;
    let left=m.width,top=m.height,right=0,bottom=0;
    for(const l of m.layers)for(let i=0;i<l.runs.length;i+=3){
      const a=l.runs;left=Math.min(left,p*a[i]);top=Math.min(top,p*a[i+1]);
      right=Math.max(right,p*(a[i]+a[i+2]));bottom=Math.max(bottom,p*(a[i+1]+1));
    }
    if(right<=left||bottom<=top)return;
    const scale=Math.min(884/(right-left),524/(bottom-top)),x=480-(right+left)*scale/2,y=300-(bottom+top)*scale/2;
    origin={scale,x,y};ctx.setTransform(scale,0,0,scale,x,y);
    for(const kind of ["floor","segment","wall"])for(const l of m.layers){
      if(l.kind!==kind)continue;
      ctx.fillStyle=kind==="wall"?"#a5cfde":kind==="floor"?"#143349":l.id===live.current?"#18675f":l.id===val("vacSegment")?"#285778":"#20415c";
      for(let i=0;i<l.runs.length;i+=3)ctx.fillRect(l.runs[i]*p,l.runs[i+1]*p,l.runs[i+2]*p,p+.4/scale);
    }
    for(const e of m.entities){
      const a=e.points;
      if(["robot_position","charger_location"].includes(e.kind))continue;
      ctx.beginPath();ctx.moveTo(a[0],a[1]);
      for(let i=2;i<a.length;i+=2)ctx.lineTo(a[i],a[i+1]);
      const path=e.kind.includes("path");
      if(!path&&e.kind!=="virtual_wall")ctx.closePath();
      ctx.strokeStyle=path?"#69f4dd":e.kind==="active_zone"?"#f8cb70":"#ff896c";ctx.lineWidth=(path?2:4)/scale;ctx.stroke();
    }
    for(const e of m.entities){
      if(!["robot_position","charger_location"].includes(e.kind))continue;
      const [a,b]=e.points;
      ctx.fillStyle=e.kind==="robot_position"?"#ffffff":"#ffbd73";ctx.beginPath();
      ctx.arc(a,b,13/scale,0,2*Math.PI);ctx.fill();ctx.strokeStyle="#092235";ctx.lineWidth=4/scale;ctx.stroke();
    }
    const [a,b,c,d]=box();
    if([a,b,c,d].every(Number.isFinite)){
      ctx.strokeStyle="#ffd280";ctx.lineWidth=3/scale;ctx.strokeRect(a,b,c-a,d-b);
    }
    if(first){ctx.fillStyle="#ffd280";ctx.beginPath();ctx.arc(...first,8/scale,0,Math.PI*2);ctx.fill();}
  }
  canvas.onclick=e=>{
    if(!origin)return;
    const rect=canvas.getBoundingClientRect();
    const point=[Math.round(((e.clientX-rect.left)*960/rect.width-origin.x)/origin.scale),
      Math.round(((e.clientY-rect.top)*600/rect.height-origin.y)/origin.scale)];
    if(!first){first=point;$("vacMapping").open=true;}
    else{
      ["vacX","vacY","vacX2","vacY2"].forEach((id,i)=>$(id).value=(i<2?Math.min:Math.max)(first[i%2],point[i%2]));
      first=null;
    }
    draw();
  };
  for(const id of ["vacX","vacY","vacX2","vacY2","vacSegment"])$(id).oninput=draw;
  let volumeDraft=false,quietDraft=false;
  const hhmm=m=>[Math.floor(m/60),m%60].map(n=>String(n).padStart(2,"0")).join(":");
  function audio(r){
    const a=r.audio||{},q=a.quiet,v=r.volume;
    const valid=r.speakerOnline&&Number.isInteger(v),offered=r.actions?.includes("volume");
    const reason=!r.speakerOnline?"Kein aktueller Gerätestatus.":!offered?
      "Lautstärke fehlt. In Valetudo die optionale MQTT-Funktion für den Lautsprecher prüfen.":
      r.blockers?.volume||(!valid?"Auf aktuelle Lautstärke warten.":"");
    const direct=reason||(!r.control?deviceAccess.controlHint("den Roboter",r.cap,3):"");
    text("vacSoundState",valid?(v===0?"Stumm":v+" %"):"");
    text("vacVolumeHint",[valid?"Gemeldet · "+v+" %":"",direct].filter(Boolean).join(" · "));
    $("vacSlider").hidden=!valid;
    if(!valid)volumeDraft=false;
    if(valid&&!volumeDraft)$("vacVolume").value=v;
    text("vacPercent",valid?num("vacVolume")+" %":"");
    $("vacVolume").disabled=!!direct;
    $("vacSetVolume").disabled=!!direct||num("vacVolume")===v;
    $("vacMute").disabled=!!direct||v===0;
    $("vacRestore").disabled=!!direct||v!==0||!a.previous;
    text("vacRestore","Wiederherstellen"+(v===0&&a.previous?" · "+a.previous+" %":""));
    if(!quietDraft){
      $("vacQuietFrom").value=hhmm(q?.start??1320);
      $("vacQuietTo").value=hhmm(q?.end??420);
    }
    const from=num("vacQuietFrom"),to=num("vacQuietTo");
    const wrong=![from,to].every(Number.isFinite)||from===to;
    text("vacQuietHint",[q?(q.active?"Aktiv":"Gesperrt")+" · "+hhmm(q.start)+"–"+hhmm(q.end):"Aus",
      "Berliner Zeit",q?.muted?"Automatisch stumm":"",
      q&&!a.canConfigure?"Zum Beenden brauchen Roboter, Projekt und die Werkzeuge Geräte, Smart Home und Sauger mindestens Stufe 2.":"",
      !a.canSchedule?"Automatik für diesen Sauger und Stufe 4 für Projekt, Roboter, Geräte, Smart Home, Sauger und Regeln erforderlich.":
      wrong?"Zwei verschiedene Uhrzeiten wählen.":reason].filter(Boolean).join(" · "));
    $("vacQuietSave").disabled=!!reason||!a.canSchedule||wrong;
    $("vacQuietEnd").disabled=!q||!a.canConfigure;
    text("vacRelayHint",(a.relay?"Aktiv":"Aus")+(!a.canConfigure?" · Zum Ändern brauchen Roboter, Projekt und die Werkzeuge Geräte, Smart Home und Sauger mindestens Stufe 2.":""));
    text("vacRelay",a.relay?"Meldungen beenden":"Störungen melden");
    $("vacRelay").disabled=!a.canConfigure;
  }
  $("vacVolume").oninput=()=>{volumeDraft=true;if(live)audio(live);};
  for(const id of ["vacQuietFrom","vacQuietTo"])$(id).oninput=()=>{quietDraft=true;if(live)audio(live);};
  function clear(){
    live=first=null;survey.clear();
    volumeDraft=quietDraft=false;
    empty("vacSoundState","vacVolumeHint","vacQuietHint","vacRelayHint","vacPercent");
    empty("vacCaption","vacVitals","vacNotice","vacRuleState","vacSettings","vacParts","vacLog","vacSegment","vacTarget","vacMode","vacFan","vacWater");
    for(const id of ["vacX","vacY","vacX2","vacY2","vacAreaName"])$(id).value="";
    draw();marker();
  }
  function leave(){epoch++;clear();$("vacPhysical").checked=false;$("vacBody").hidden=true;}
  function reset(){
    closeGuide();
    leave();scope="";model=null;floor=[];$("vacPanel").hidden=true;
    discovered([]);
    $("vacId").value="";
    empty("vacSelect","vacRoom","vacDays","vacState");
  }
  let canSetup=false,announcements=[],guide=null,checked="",checkTimer,draftTimer;
  const validId=value=>/^[a-z0-9][a-z0-9-]{0,30}$/.test(value);
  const hex=bytes=>Array.from(bytes,n=>n.toString(16).padStart(2,"0")).join("");
  function mask(){
    $("vacPassword").type="password";
    $("vacReveal").setAttribute("aria-pressed","false");
    text("vacReveal","Passwort anzeigen");
  }
  function dropDraft(message=""){
    clearTimeout(draftTimer);mask();
    $("vacDraft").hidden=true;$("vacPassword").value="";
    $("vacSecured").checked=false;$("vacRegister").disabled=true;
    $("vacGenerate").disabled=false;
    text("vacRegistration",message);
  }
  function hideConfig(){
    $("vacConfig").hidden=true;$("vacCA").value="";
    empty("vacUser","vacHost","vacIdentity");
    text("vacConnection","Verbindungsdaten anzeigen");
  }
  function resetAccess(){
    dropDraft();hideConfig();
    $("vacNew").open=false;$("vacNewId").value="";
    text("vacReady","");
  }
  function invalidate(message=""){
    clearTimeout(checkTimer);checked="";
    $("vacBind").disabled=true;
    text("vacCheckResult",message);
  }
  function closeGuide(){
    guide=null;
    resetAccess();
    $("vacSetup").hidden=$("vacGuide").hidden=true;
    $("vacKnown").value="";
    empty("vacSetupTitle","vacSource","vacChoice","vacMatch");
    invalidate();
  }
  const choice=()=>val("vacKnown").trim();
  const sourceRow=()=>announcements.find(r=>r.id===guide?.id&&r.kind==="valetudo"&&r.online&&!r.bound);
  function updateGuide(){
    if(!guide)return;
    const row=sourceRow();
    if(!row||!canSetup||!model?.enabled||scope!==guide.project){
      if(!announcements.some(r=>r.id===guide.id&&r.bound))window.setupGuide.missing("valetudo",guide.id);
      closeGuide();return;
    }
    text("vacSetupTitle",row.display||row.title);
    text("vacSource",[row.via,"aktuell im LAN",row.room,"Fund "+row.id.slice(0,8),scope].filter(Boolean).join(" · "));
    $("vacUnlock").hidden=!!model.setup;
    $("vacGuide").hidden=!model.setup;
    if(!model.setup){
      guide.auto="";guide.manual=false;
      $("vacKnown").value="";empty("vacChoice","vacMatch");invalidate();resetAccess();return;
    }
    const candidates=announcements.filter(r=>r.kind==="vacuum"&&r.unassigned&&r.online&&r.via==="MQTT"&&
      (!r.source||r.source===guide.id));
    // Only a project-scoped reservation made for this exact LAN discovery is evidence.
    const reserved=candidates.filter(r=>r.source===guide.id);
    const list=(reserved.length?reserved:candidates).filter(r=>validId(r.name));
    const match=reserved.length===1&&list.length===1?list[0].name:"";
    if(guide.auto&&guide.auto!==match){
      $("vacKnown").value="";guide.auto="";
      invalidate("Zuordnung nicht mehr aktuell. Verbindung erneut prüfen.");
      hideConfig();
    }
    if(match&&!guide.manual&&!choice()&&!$("vacNew").open){
      guide.auto=match;$("vacKnown").value=match;
    }
    text("vacMatch",guide.auto?"Für diesen Fund angelegter Zugang vorausgewählt. Kennung vergleichen und Verbindung prüfen.":
      reserved.length>1?"Mehrere Zuordnungen. Kennung am Gerät prüfen.":!match?
      "Keine eindeutige aktuelle Zuordnung. Kennung am Gerät vergleichen oder neue MQTT-Meldung abwarten.":"");
    options("vacChoice",[["","Kennung auswählen"],...list.map(r=>[r.name,r.name])]);
    if(guide.auto)$("vacChoice").value=guide.auto;
    $("vacChoiceLabel").hidden=!list.length;
    if(checked&&checked!==choice())invalidate();
  }
  function focusGuide(){
    $("vacSetup").scrollIntoView({block:"start"});
    $("vacSetup").focus({preventScroll:true});
  }
  const setupRobot={
    available:r=>!!(model?.enabled&&r.online&&!r.bound&&(
      r.kind==="valetudo"&&canSetup&&r.editable||r.kind==="vacuum"&&r.unassigned&&!r.source&&validId(r.name)&&model.level>=2)),
    open(row){
      if(!this.available(row)||!announcements.some(r=>r.id===row.id))return;
      window.setupGuide.reset();
      closeGuide();
      if(row.kind==="vacuum"){
        $("vacPairBox").open=true;$("vacId").value=row.name;$("vacCap").value="2";
        window.setupGuide.found(row,closeGuide);return;
      }
      guide={id:row.id,project:scope};
      $("vacSetup").hidden=false;
      updateGuide();window.setupGuide.found(row,closeGuide);focusGuide();
    }
  };
  $("vacSetupClose").onclick=()=>{window.setupGuide.forget("valetudo");closeGuide();$("vacPanel").focus();};
  $("vacUnlockButton").onclick=()=>window.openDeviceAccess();
  function manualChoice(){
    if(guide){guide.manual=true;guide.auto="";}
    text("vacMatch","");
  }
  $("vacChoice").onchange=()=>{manualChoice();$("vacKnown").value=val("vacChoice");invalidate();resetAccess();};
  $("vacKnown").oninput=()=>{manualChoice();$("vacChoice").value="";invalidate();resetAccess();};
  $("vacNewId").oninput=()=>dropDraft();
  $("vacNew").ontoggle=()=>{if(!$("vacNew").open)dropDraft();};
  $("vacDrop").onclick=()=>dropDraft();
  $("vacReveal").onclick=()=>{
    if($("vacPassword").type==="text"){mask();return;}
    $("vacPassword").type="text";$("vacPassword").select();
    $("vacReveal").setAttribute("aria-pressed","true");text("vacReveal","Passwort verbergen");
  };
  $("vacSecured").onchange=()=>{$("vacRegister").disabled=!$("vacSecured").checked;};
  window.addEventListener("pagehide",closeGuide);
  document.addEventListener("visibilitychange",()=>{if(document.hidden)mask();});
  $("vacGenerate").onclick=()=>{
    if(!guide||!model?.setup||!sourceRow())return;
    const device=val("vacNewId").trim();
    if(!validId(device)){
      dropDraft("1 bis 31 Kleinbuchstaben, Ziffern oder Bindestriche verwenden. Mit Buchstabe oder Ziffer beginnen.");return;
    }
    if(!window.isSecureContext||!window.crypto?.subtle){
      dropDraft("Zur Einrichtung die sichere HTTPS-Adresse von JARVIS öffnen.");return;
    }
    invalidate();hideConfig();dropDraft();
    $("vacKnown").value=$("vacChoice").value="";
    $("vacPassword").value=hex(crypto.getRandomValues(new Uint8Array(32)));
    $("vacDraft").hidden=false;$("vacGenerate").disabled=true;
    draftTimer=setTimeout(()=>dropDraft("Passwort verworfen. Bei Bedarf neu erzeugen."),120000);
    $("vacReveal").focus();
  };
  bind("vacRegister",async()=>{
    const mark=guide,device=val("vacNewId").trim(),robot=val("vacPassword");
    function current(){
      return mark&&mark===guide&&model?.setup&&sourceRow()&&$("vacNew").open&&
        val("vacPassword")===robot&&device===val("vacNewId").trim()&&$("vacSecured").checked;
    }
    if(!current()||!validId(device)||!robot)return "Zugang erneut prüfen.";
    mask();
    const digest=hex(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(robot))));
    if(!current())return;
    const result=await sendAction("vacuum",{verb:"register",value:{source:mark.id,device,digest}},current);
    if(!current())return;
    $("stepUp").hidden=false;$("extraCode").value="";
    let ok,code;
    try{ok=await confirmAction(result.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!ok||!panel.open||!current()){
      if(mark===guide)dropDraft();
      if(panel.open&&mark===guide)await sendAction("discard");
      return "Verworfen.";
    }
    let out;
    try{out=await sendAction("confirm",{token:result.token,code,robot},current);}
    finally{
      if(mark===guide){
        manualChoice();dropDraft();$("vacKnown").value=device;
      }
    }
    if(mark!==guide||!model?.setup)return;
    $("vacNew").open=false;$("vacNewId").value="";
    window.setupGuide.registered();
    text("vacReady",out.text);
    await connection(mark,device);
  });
  async function connection(mark,device){
    if(!mark||!model?.setup||!sourceRow())return;
    if(!validId(device)){
      text("vacReady","Zuerst eine Kennung auswählen, eingeben oder einen Zugang anlegen.");return;
    }
    const result=await sendAction("vacuum",{verb:"setup",value:{source:mark.id}});
    if(guide!==mark||choice()!==device||!model?.setup)return;
    text("vacHost",result.host);text("vacIdentity",device);text("vacUser","robot-"+device);
    $("vacCA").value=result.ca;$("vacConfig").hidden=false;
    text("vacConnection","Verbindungsdaten ausblenden");
    $("vacConnection").focus();
  }
  bind("vacConnection",()=>!$("vacConfig").hidden?hideConfig():connection(guide,choice()));
  $("vacSaveCA").onclick=()=>{
    if(guide&&model?.setup&&!$("vacConfig").hidden&&val("vacCA"))
      download("B1-Valetudo-CA.crt",new TextEncoder().encode(val("vacCA")));
  };
  bind("vacCheck",async()=>{
    const mark=guide,device=choice();
    if(!mark||!sourceRow()||!model?.setup)return "Einrichtung erneut öffnen.";
    if(!validId(device)){
      invalidate("Eine vorhandene Kennung aus Kleinbuchstaben, Ziffern und Bindestrichen eingeben.");return;
    }
    invalidate("Aktuelle Meldung prüfen …");
    try{
      const result=await sendAction("vacuum",{verb:"checkPair",value:{device,source:mark.id}});
      if(mark!==guide||!model?.setup||choice()!==device||!sourceRow())return;
      checked=device;$("vacBind").disabled=false;
      text("vacCheckResult",result.text);
      checkTimer=setTimeout(()=>invalidate("Bitte die Verbindung erneut prüfen."),60000);
    }catch(error){
      if(mark===guide&&choice()===device)invalidate(error.message);
    }
  });
  bind("vacBind",async()=>{
    if(!guide||!sourceRow()||!checked||choice()!==checked||!model?.setup)return "Verbindung erneut prüfen.";
    const mark=guide;
    try{
      return await save("pair",{device:checked,source:mark.id,cap:2},"vacuum",mark);
    }finally{if(guide===mark)invalidate();}
  });
  // Only the project-filtered directory supplies these hints. Keep LAN claims
  // out of the paired selector, command targets and the MQTT identity field.
  function discovered(rows,status){
    announcements=rows;
    const resume=guide&&model?.setup&&!$("vacUnlock").hidden;
    updateGuide();
    if(guide&&resume)focusGuide();
    const lan=rows.filter(r=>r.kind==="valetudo"&&r.online===true);
    const mqtt=rows.filter(r=>r.kind==="vacuum"&&r.via==="MQTT"&&r.unassigned&&r.online===true);
    const enabled=!!model?.enabled,paired=enabled&&model.devices.length>0;
    const unavailable=enabled&&status==="unavailable";
    const found=lan.length+mqtt.length>0||unavailable;
    $("vacPanel").hidden=!enabled&&!found;
    $("vacPaired").hidden=!paired;
    $("vacPairBox").hidden=!enabled;
    $("vacFound").hidden=!found;
    $("vacFoundList").replaceChildren();
    text("vacFoundHint","");
    if(!paired){
      const setup=model?.setup||model?.level>=2;
      text("vacState",lan.length||mqtt.length?"Saugroboter im Heimnetz":setup?"Saugroboter einrichten":"Keine Freigabe zur Einrichtung");
    }
    if(!found)return;
    for(const r of [...lan,...mqtt]){
      const item=element("li"),network=r.kind==="valetudo";
      const label=network?[r.display||r.title,r.name?r.title:"",r.room].filter(Boolean).join(" · "):
        validId(r.name)?r.name:"Kennung ausgeblendet · bitte manuell eingeben";
      item.append(element("strong",label),element("small",network?r.via+" · im LAN erkannt":"MQTT · noch nicht gebunden"));
      if(setupRobot.available(r)){
        const setup=element("button","Einrichten");
        setup.onclick=()=>setupRobot.open(r);
        item.append(setup);
      }
      $("vacFoundList").append(item);
    }
    const hint=!enabled?"Der Valetudo-Dienst auf B1 ist ausgeschaltet. Die Netzwerkerkennung funktioniert unabhängig davon.":
      unavailable?"MQTT-Geräteabfrage nicht verfügbar. Verbindung und Version des Valetudo-Dienstes auf B1 prüfen.":
      status==="waiting"?"Warte auf den Valetudo-Dienst auf B1. Bei anhaltender Wartezeit den Dienst prüfen.":
      lan.length&&lan.every(r=>r.bound)&&!mqtt.length?"Die angezeigten LAN-Funde sind bereits zugeordnet.":
      status==="setup"?"Am LAN-Fund „Einrichten“ wählen. Die automatische Anzeige von MQTT-Meldungen ist gesperrt.":
      mqtt.length?"Zum Koppeln am passenden Fund „Einrichten“ wählen oder eine bestehende Kennung unter „Roboter und Freigabe“ bestätigen.":
      paired?"Die Netzwerkankündigung allein lässt sich keiner MQTT-Kennung sicher zuordnen.":
      "Noch keine aktuelle MQTT-Meldung. Für Karte und Steuerung den lokalen B1-Broker in Valetudo einrichten.";
    text("vacFoundHint",hint);
  }
  function controls(){
    const r=live,{action:k,arg,mode}=target();
    if(!r)return;
    const reasons=new Set();
    function reason(action,level=3){
      if(!r.ready)return r.staleSeconds!=null?
        "Kein aktueller Gerätestatus. Auf eine neue MQTT-Meldung warten. Die Bindung bleibt bestehen.":
        "Kein aktueller Gerätestatus.";
      if(level===3&&!r.control){
        if(r.cap<3)return "Dieser Roboter ist nur bis Gerätestufe "+r.cap+" freigegeben. Zum Fahren ist mindestens 3 nötig.";
        return deviceAccess.controlHint("den Roboter");
      }
      if(level===1&&!r.level&&!r.control)return "Lesefreigabe fehlt.";
      if(!r.actions.includes(action))return "Diese Funktion wird vom Gerät nicht angeboten.";
      return r.blockers?.[action]??"Aktionsstatus fehlt.";
    }
    function button(el,why,show=true){
      el.disabled=!!why;el.title=why;
      if(why&&show)reasons.add(why);
    }
    for(const el of $("vacBasic").querySelectorAll("button"))
      button(el,reason(el.dataset.vac),!r.ready||r.actions.includes(el.dataset.vac));
    for(const [id,action] of [["vacSetFan","fan"],["vacSetWater","water"],["vacSetMode","mode"]]){
      const missing=action==="mode"&&!mode;
      button($(id),reason(action)||(missing?"Betriebsart auswählen.":""),!missing&&r.actions?.includes(action));
    }
    let targetReason=reason(k,1);
    if(!targetReason&&k!=="start"){
      const t=(k==="room"?r.rooms:r.zones)?.[arg];
      if(!r.frame||t?.frame!==r.frame||(k==="room"&&
        (!floor.some(room=>room.name===arg)||t.name!==r.segments[t.id]||!r.mapped.includes(t.id))))
        targetReason="Karte und Zuordnung des Ziels prüfen.";
    }
    if(!targetReason&&mode&&r.state==="paused")targetReason="Zum Fortsetzen „Wie eingestellt“ wählen.";
    button($("vacClean"),reason(k)||targetReason);
    button($("vacSim"),r.level?targetReason:"Simulation benötigt Werkzeugstufe 1.",false);
    $("vacUnlink").disabled=!(r?.level>=2)||k==="start";
    $("vacRule").disabled=!!targetReason||!r.canArm||k==="start"||!(mode||$("vacPhysical").checked);
    text("vacNotice",[r.error,r.job,r.call?"Telefonat aktiv":"",r.dock==="error"?"Station prüfen":"",...reasons].filter(Boolean).join(" · "));
  }
  for(const id of ["vacTarget","vacMode","vacPhysical"])$(id).onchange=controls;
  function update(){
    survey.update(live,floor);
    audio(live);
    const r=live;
    const stale=Number.isInteger(r.staleSeconds)&&!r.ready;
    text("vacState",r.ready?states[r.state]:stale?
      "Fahrstatus veraltet · letzte Meldung vor "+r.staleSeconds+" s"+(r.volume!=null?" · Lautsprecher verbunden":""):
      "Keine aktuelle Verbindung");
    text("vacVitals",["Stufe "+r.level,r.battery!=null?"Akku "+r.battery+" %":"Akku –",r.ready?"vor "+r.age+" s":"",locationName()].filter(Boolean).join(" · "));
    const valid=t=>r.ready&&r.frame&&t.frame===r.frame;
    const targets=[["start","Gesamte Wohnung"]];
    for(const [name,v] of Object.entries(r.rooms||{}))targets.push(["room/"+name,name+(valid(v)&&v.name===r.segments[v.id]?"":" · prüfen")]);
    for(const [name,v] of Object.entries(r.zones||{}))targets.push(["zone/"+name,"Zone · "+name+(valid(v)?"":" · prüfen")]);
    options("vacTarget",targets);
    options("vacSegment",Object.entries(r.segments||{}).map(([id,name])=>[id,name+" · "+id]));
    for(const [id,k] of [["vacFan","fan"],["vacWater","water"],["vacMode","mode"]]){
      const list=(r.choices?.[k]||[]).map(t=>[t,setting[t]]);
      if(k==="mode")list.unshift(["","Wie eingestellt"]);
      options(id,list);
    }
    text("vacSettings",Object.values(r.settings||{}).filter(Boolean).map(k=>setting[k]).join(" · "));
    $("vacPhysicalBox").hidden=!r.ready||r.actions.includes("mode");
    if($("vacPhysicalBox").hidden)$("vacPhysical").checked=false;
    controls();
    $("vacDisarm").disabled=!r.rule;
    $("vacLink").disabled=!r.ready||!r.frame||r.level<2||!r.actions.includes("room")||!floor.length;
    $("vacArea").disabled=!r.ready||!r.frame||r.level<2||!r.actions.includes("zone");
    text("vacCaption",r.map?"Weiß · Roboter    /    Orange · Station    /    Türkis · Fahrweg":"Keine aktuellen Kartendaten.");
    text("vacRuleState",[r.rule||(r.canArm?"Automatik aus":"Automatik benötigt Stufe 4 und Regeln"),r.away==null?"Kein frisches Anwesenheitssignal":r.away?"Abwesend":"Anwesend",
      r.rule?"Bestätigt abwesend "+r.awaySeconds+" / 120 s":"",r.last?"Letzter Autostart "+r.last:""].filter(Boolean).join(" · "));
    text("vacParts",Object.entries(r.parts||{}).map(([k,value])=>k.replace(/^part:/,"").replace(/^dock:/,"Station · ")+" "+value+(typeof value==="number"?(r.percent?.includes(k)?" %":" s"):"")).join(" · ")||"Keine Wartungswerte gemeldet.");
    $("vacLog").replaceChildren(...(r.events||[]).map(item=>element("p",new Date(item.stamp*1000).toLocaleString("de-DE")+" · "+item.text)));
    draw();marker();
  }
  async function poll(){
    if(!active()||reading||$("confirm").open)return;
    const mark=epoch,id=dev();reading=true;
    try{
      const data=await sendAction("vacuum",{verb:"view",device:id});
      if(mark!==epoch||data.project!==scope||!active()||id!==dev())return;
      if(live?.frame&&live.frame!==data.frame)clear();
      live=data;$("vacBody").hidden=!data.level&&!data.control;update();
    }catch{if(mark===epoch){leave();text("vacState","Keine aktuellen Daten");}}
    finally{reading=false;}
  }
  function enter(){if(active())poll();}
  function select(){
    leave();
    const r=model?.devices.find(d=>d.device===dev());
    $("vacCap").value=r?.cap??Math.min(2,model.level);
    const maximum=model.setup?4:model.level;
    for(const opt of $("vacCap").options)opt.disabled=Number(opt.value)>maximum;
    for(const id of ["vacLimit","vacForget","vacStop"])$(id).disabled=!r;
    $("vacPair").disabled=maximum<2;
    if(maximum<2)$("vacLimit").disabled=$("vacForget").disabled=true;
    text("vacState",maximum<2?"Keine Freigabe zur Einrichtung":r&&model.level?"Verbindung prüfen …":"Saugroboter einrichten");
    enter();
  }
  function render(s){
    const changed=scope!==s.project;
    canSetup=!!s.deviceSetup;
    if(changed||!canSetup||!s.vacuum?.enabled)closeGuide();
    if(changed)$("vacId").value="";
    model=s.vacuum;scope=s.project;floor=s.nodes.rooms;
    if(!model?.enabled){
      window.setupGuide.forget("vacuum");window.setupGuide.forget("valetudo");
      leave();empty("vacSelect");return;
    }
    if(changed||!$("vacDays").childElementCount){
      options("vacCap",["0 · Aus","1 · Lesen und simulieren","2 · Einrichten","3 · Einzeln bestätigen","4 · Automatische Regeln"].map((text,i)=>[i,text]));
      $("vacFrom").value="09:00";$("vacTo").value="17:00";$("vacMinutes").value=60;
      $("vacDays").replaceChildren(...["Mo","Di","Mi","Do","Fr","Sa","So"].map((name,i)=>{
        const label=element("label",undefined,"toggle"),el=element("input");
        el.type="checkbox";el.value=i;label.append(el,document.createTextNode(name));return label;
      }));
    }
    options("vacRoom",floor.map(r=>[r.name,r.name]));
    options("vacSelect",model.devices.map(r=>[r.device,r.device]));
    window.setupGuide.deviceSelection("vacuum",dev());
    $("vacPairBox").open=!model.devices.length;
    select();
  }
  async function save(verb,params={},action="vacuum",mark=null){
    const result=await sendAction(action,{verb,value:{device:dev(),...params}});
    if(!result.token)return result.text;
    $("stepUp").hidden=false;$("extraCode").value="";
    let ok,code;
    try{ok=await confirmAction(result.preview);code=val("extraCode");}
    finally{$("stepUp").hidden=true;$("extraCode").value="";}
    if(!ok||!panel.open||mark&&(mark!==guide||!checked||checked!==params.device)){
      if(panel.open)await sendAction("discard");
      return "Verworfen.";
    }
    const out=await sendAction("confirm",{token:result.token,code});
    if(action==="survey"&&verb==="export"){
      download("B1-Grundriss.sh3d",Uint8Array.from(atob(out.blob),v=>v.charCodeAt(0)));
    }else await reload();
    if(verb==="pair"){
      $("vacId").value="";$("vacSelect").value=params.device;select();
      window.setupGuide.paired("vacuum",params.device,params.source);
    }
    if(verb==="forget")window.setupGuide.forget("vacuum");
    return out.text;
  }
  $("vacSelect").onchange=()=>{window.setupGuide.forget("vacuum");select();};
  $("vacStop").onclick=async()=>{
    const project=scope,id=dev();
    try{
      const res=await (await api("desk",{action:"vacuumStop",project,device:id})).json();
      if(scope===project&&dev()===id){text("deskMessage",res.text);enter();}
    }catch{if(scope===project)text("deskMessage","STOP unbestätigt. Roboter am Gerät anhalten.");}
  };
  for(const b of $("vacBasic").querySelectorAll("button"))
    b.onclick=()=>run(()=>save("command",{command:{action:b.dataset.vac}}));
  bind("vacPair",()=>{
    const device=val("vacId").trim();
    if(!validId(device)){
      const error=new Error("Bindung nicht möglich. Vorhandene MQTT-Kennung mit 1 bis 31 Kleinbuchstaben, Ziffern oder Bindestrichen eingeben. Mit Buchstabe oder Ziffer beginnen. Es wurde kein Fahrbefehl gesendet.");
      error.field=$("vacId");throw error;
    }
    return save("pair",{device,cap:Number(val("vacCap"))});
  });
  bind("vacLimit",()=>save("limit",{cap:Number(val("vacCap"))}));
  bind("vacForget",()=>save("forget"));
  bind("vacLink",()=>save("link",{id:val("vacSegment"),name:val("vacRoom")}));
  bind("vacArea",()=>save("area",{name:val("vacAreaName").trim(),box:box()}));
  bind("vacUnlink",()=>save("unlink",{kind:target().action==="room"?"rooms":"zones",name:target().arg}));
  bind("vacSim",()=>save("simulate",{command:target()}));
  bind("vacClean",()=>save("command",{command:target()}));
  bind("vacSetMode",()=>save("command",{command:{action:"mode",arg:val("vacMode")}}));
  bind("vacSetVolume",()=>save("command",{command:{action:"volume",arg:num("vacVolume")}}));
  bind("vacMute",()=>save("command",{command:{action:"volume",arg:0}}));
  bind("vacRestore",()=>save("command",{command:{action:"restore"}}));
  bind("vacQuietSave",()=>save("quiet",{enabled:true,start:num("vacQuietFrom")/60000,end:num("vacQuietTo")/60000}));
  bind("vacQuietEnd",()=>save("quiet",{enabled:false}));
  bind("vacRelay",()=>save("relay",{enabled:!live.audio.relay}));
  bind("vacSetFan",()=>save("command",{command:{action:"fan",arg:val("vacFan")}}));
  bind("vacSetWater",()=>save("command",{command:{action:"water",arg:val("vacWater")}}));
  bind("vacRule",()=>save("rule",{command:target(),physical:$("vacPhysical").checked,schedule:{start:num("vacFrom")/60000,end:num("vacTo")/60000,minutes:num("vacMinutes"),
    days:[...$("vacDays").querySelectorAll("input:checked")].map(e=>Number(e.value))}}));
  bind("vacDisarm",()=>save("disarm"),true);
  document.addEventListener("visibilitychange",()=>document.hidden?leave():enter());
  setInterval(poll,3000);
  return {reset,render,leave:()=>{closeGuide();leave();},enter,marker,discovered,setupRobot};
};
