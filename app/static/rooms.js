"use strict";
function roomLiveURL({protocol,host}){
  return (protocol==="https:"?"wss://":"ws://")+host+"/api/rooms/live";
}
window.roomsUI=({panel,levels,options,val,confirmAction,project})=>{
  const labels={video:"Livebild",listen:"Kameramikrofon",talk:"Lautsprecher und Sprechtaste",ptz:"Schwenken, Neigen und Zoom",
    detect:"Objekte erkennen",wake:"Aktivierungswort",identify:"Stimmprofil prüfen",answer:"Im Raum antworten",notify:"Ereignis melden",
    follow:"Ziel mit PTZ nachführen",announce:"Ereignis im Raum ansagen",
    presence:"Anwesenheit",locate:"Gegenstände merken",link:"Raumwechsel verknüpfen",events:"Ungewöhnliche Ereignisse melden",
    face:"Gesichtsabgleich nach Stimmprüfung",chime:"Raumhinweis ansagen"};
  const needs={ptz:["video"],detect:["video"],wake:["listen"],identify:["wake"],answer:["talk","wake"],notify:["detect"],
    follow:["detect","ptz"],announce:["talk","notify"],presence:["detect"],locate:["detect"],link:["presence"],
    events:["presence"],face:["presence","identify"],chime:["events","talk"]};
  const cards=new Map(), checks=new Map();
  let focusAfter=0;
  let stamp=0, policy, inventory, timer, visible=false;
  const show=(s,state)=>viewState($("roomStatus"),s,state);
  const set=(id,flag)=>{$(id).hidden=!flag;};
  const post=async(action,args={})=>(await api("rooms",{action,project:project(),...args})).json();
  const valid=mark=>mark===stamp&&panel.open&&visible&&!document.hidden;
  function camera(id,fallback="Kamera"){
    const d=inventory?.devices.find(row=>row.id===id);
    return d?[d.display||"ONVIF-Kamera",d.room,d.note].filter(Boolean).join(" · "):fallback;
  }
  const scene=window.sceneUI(post,valid,options,val,confirmAction,camera);
  const eventFields=["quietStart","quietEnd","sceneMaximum","sceneLinger"].map(id=>$(id));
  const eventError=element("small");
  eventError.id="sceneLimitError";eventError.setAttribute("role","alert");
  function clearEventError(){
    const field=eventError.previousElementSibling;
    if(field){field.removeAttribute("aria-invalid");field.removeAttribute("aria-describedby");}
    eventError.remove();
  }
  for(const field of eventFields)field.oninput=()=>{
    if(field.hasAttribute("aria-invalid"))clearEventError();
  };
  function resetEvents(){
    clearEventError();
    for(const field of eventFields)field.value=field.defaultValue;
  }
  function eventSettings(){
    clearEventError();
    for(const field of eventFields){
      if(Number.isInteger(field.valueAsNumber)&&field.validity.valid)continue;
      eventError.textContent="Bitte eine ganze Zahl von "+field.min+" bis "+field.max+" eingeben.";
      field.after(eventError);
      field.setAttribute("aria-invalid","true");field.setAttribute("aria-describedby",eventError.id);
      field.focus({preventScroll:true});field.scrollIntoView({block:"center"});
      return null;
    }
    const [start,end,maximum,linger]=eventFields.map(field=>field.valueAsNumber);
    return {quiet:[start,end],maximum,linger};
  }
  function reset(global=false){
    window.setupGuide.forget("camera");
    stamp++;
    const open=visible;
    visible=false;clearTimeout(timer);
    scene.reset();resetEvents();
    for(const card of cards.values())card.stop();
    cards.clear();checks.clear();
    $("roomCards").replaceChildren();$("roomFlags").replaceChildren();
    $("roomDevice").replaceChildren();$("roomTarget").replaceChildren();
    $("roomCode").value="";inventory=null;
    show("");set("roomSelect",false);set("roomGrant",false);
    if(open&&!global)fetch("/api/rooms",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action:"end"}),keepalive:true}).catch(()=>{});
  }
  function rights(){
    if(!inventory)return;
    const d=inventory.devices.find(r=>r.id===val("roomDevice"));
    const cap=Math.min(policy.level,policy.tools.cameras,Number(val("roomCap")));
    for(const [key,input] of checks){
      const manual=inventory.admin&&["video","listen","talk","ptz"].includes(key);
      const disabled=!d?.allow.includes(key)||(manual?Number(val("roomCap")):cap)<inventory.levels[key]||
        (key==="identify"&&window.voiceUI?.mode()!=="verified")||
        (key==="face"&&policy.tools.speakers<3)||
        (key==="wake"&&(window.voiceUI?.mode()==="locked"||
          (window.voiceUI?.mode()==="verified"&&!d.allow.includes("identify"))))||
        (key==="detect"&&(!policy.vision||policy.tools.vision<2))||
        (["presence","locate","link","events","face","chime"].includes(key)&&policy.tools.vision<inventory.levels[key])||
        (inventory.levels[key]>=3&&(!policy.automation||policy.tools.rules<inventory.levels[key]))||
        (["events","chime"].includes(key)&&checks.get("notify").checked)||
        needs[key]?.some(n=>!checks.get(n).checked);
      input.disabled=Boolean(disabled);
      if(disabled)input.checked=false;
      else if(key==="identify"&&checks.get("wake").checked){
        input.checked=true;input.disabled=true;
      }
    }
    $("roomTarget").disabled=!checks.get("detect").checked;
    set("sceneSettings",checks.get("events").checked);
    if(!checks.get("events").checked)clearEventError();
    $("roomOpen").disabled=!(checks.get("video").checked||checks.get("listen").checked||checks.get("talk").checked);
  }
  function select(){
    resetEvents();
    for(const [key,input] of checks)input.checked=key==="video";
    rights();
  }
  function armed(value){
    set("roomGrant",!value);set("roomSelect",value&&inventory?.devices.length>0);
    clearTimeout(timer);
    if(value)timer=setTimeout(()=>{armed(false);window.setupGuide.forget("camera");show("Für weitere Kameras erneut freigeben.");},180000);
  }
  async function enter(){
    if(!policy||visible||document.hidden||$("cameraArea").hidden)return;
    visible=true;
    const mark=++stamp;
    show("Lade freigegebene Räume …","loading");
    try{
      const data=await post("list");if(!valid(mark))return;
      inventory=data;
      options("roomDevice",data.devices.map(d=>[d.id,camera(d.id)]));
      options("roomTarget",data.labels.map(k=>[k,k]));
      options("roomCap",[2,1,3,4].map(n=>[n,levels[n]]));
      for(const [key,name] of Object.entries(labels)){
        const box=element("label",undefined,"toggle"), input=element("input");
        input.type="checkbox";input.id="room_"+key;input.onchange=rights;
        box.append(input,document.createTextNode(name+" · "+data.levels[key]));
        checks.set(key,input);$("roomFlags").append(box);
      }
      select();armed(data.armed);
      scene.start(mark);
      if(!data.devices.length){set("roomGrant",false);show("Für dieses Projekt ist keine Kamera eingerichtet.","empty");}
      else show("Kamerazugriffe auf B1 · "+data.active+" aktiv. "+(data.admin?"Admin · Livezugriff einzeln bestätigen.":policy.level<1?"Nur Inventar auf Stufe 0.":""));
    }catch(e){if(valid(mark))show(e.message,"error");}
  }
  function click(id,fn){
    $(id).onclick=async()=>{
      const mark=stamp;
      $(id).disabled=true;
      try{await fn(mark);}catch(e){if(valid(mark))show(e.message,"error");}
      finally{$(id).disabled=false;if(valid(mark))rights();}
    };
  }
  window.addEventListener("b1-voice-mode",rights);
  $("roomDevice").onchange=()=>{
    window.setupGuide.deviceSelection("camera",val("roomDevice"));
    select();
  };
  $("roomCap").onchange=rights;
  click("roomUnlock",async mark=>{
    const code=val("roomCode");$("roomCode").value="";
    await post("arm",{code});
    if(valid(mark)){armed(true);show("Drei Minuten für die Auswahl. Jede Verbindung endet nach spätestens 15 Minuten.");}
  });
  click("roomProbe",async mark=>{
    const id=val("roomDevice"),guided=window.setupGuide.track("camera",id);show("Prüfe "+camera(id)+" ohne Wiedergabe …","loading");
    const result=await post("probe",{id});if(!valid(mark)||id!==val("roomDevice"))return;
    if(guided()&&!$("roomSelect").hidden)window.setupGuide.cameraChecked(id,camera(id));
    const offered=result.tracks?["video","listen","talk"].map(k=>labels[k]+(result.tracks[k]?" angeboten":" fehlt")).join(" · "):
      "RTSP nicht bestätigt";
    const details=(result.channels||[]).map(c=>[
      (c.selected?"Gewählt · ":"")+c.profile,
      c.video?(c.source?"Bildquelle "+c.source:"Bildquelle unbekannt"):"kein Videoprofil",
      c.ptz?"PTZ":"",c.mic?"Kameraton":"",c.output?"Audioausgang":""
    ].filter(Boolean).join(" · ")).join("\n");
    show(camera(id)+" · "+(result.version||"ONVIF unbestätigt")+" · Profile "+(result.profiles.join(", ")||"unbekannt")+" · PTZ "+(result.ptz?"gemeldet":"unbestätigt")+
      " · "+result.presets+" Presets\n"+offered+". Den Lautsprecher am Gerät prüfen."+(details?"\n"+details:""));
  });
  $("roomPrivacy").onclick=async()=>{
    reset(true);
    try{await post("privacy");await enter();show("Alle Kameras auf B1 gestoppt. Freigaben gelöscht.");}
    catch(e){show("Sperre nicht bestätigt. Bei Bedarf ./b1 cameras-off verwenden.","error");}
  };
  click("roomOpen",async mark=>{
    const id=val("roomDevice"),flags=[...checks].filter(([k,c])=>c.checked&&(!c.disabled||k==="identify")).map(([k])=>k);
    const target=val("roomTarget"),cap=Number(val("roomCap"));
    const room=camera(id);
    if(cards.has(id))throw new Error("Diese Kamera ist bereits geöffnet.");
    const settings=flags.includes("events")?eventSettings():{};
    if(!settings)return;
    const details=room+"\n"+flags.map(k=>labels[k]).join(", ")+
        (flags.includes("detect")?"\nZiel für Ereignisse und Nachführung · "+target:"")+
        (flags.includes("events")?"\nRuhezeit "+settings.quiet.join("–")+" Uhr · über "+settings.maximum+" Personen · ab "+settings.linger+" Minuten":"")+
        (flags.includes("face")?"\nZusätzlicher Vergleich mit dem Stimmprofil. Nur mit Einwilligung.":"")+
        "\n"+levels[cap]+" · maximal 15 Minuten. Keine Speicherung von Bild oder Ton.";
    if(!await confirmAction(details)||!valid(mark))return;

    const audio=flags.some(k=>k==="listen"||k==="talk")?new AudioContext():null;
    try{
      if(audio)await audio.resume();
      const {ticket}=await post("ticket",{id,flags,target,cap,...settings});
      if(!valid(mark)){audio?.close();return;}
      card(id,room,flags,ticket,audio,mark,cap,target);
    }catch(e){audio?.close();throw e;}
  });
  function card(id,room,flags,ticket,audio,mark,cap,target){
    const box=element("section",undefined,"card roomCard"), title=element("div",undefined,"row");
    const msg=element("p","Verbindung wird aufgebaut …"),status=element("small",flags.map(k=>labels[k]).join(" · "));
    const canvas=element("canvas"),ctx=canvas.getContext("2d");
    canvas.width=800;canvas.height=450;canvas.hidden=!flags.includes("video");
    canvas.setAttribute("aria-label","Livebild aus "+room);
    const commands=element("div"),objects=element("small","");
    const ws=new WebSocket(roomLiveURL(location));
    ws.binaryType="arraybuffer";
    let workView=null;
    let active=true, drawing=false, bounding=[], next=0, mic=null, button=null, capture=0, deadline;
    const live=()=>valid(mark)&&active&&ws.readyState===WebSocket.OPEN;
    const send=(type,fields={})=>{if(live())ws.send(JSON.stringify({type,...fields}));};
    const btn=(title,fn)=>{
      const b=element("button",title);b.onclick=fn;return b;
    };
    function release(){
      capture++;clearTimeout(deadline);
      mic?.getTracks().forEach(t=>t.stop());mic=null;
      if(button)button.setAttribute("aria-pressed","false");
    }
    let floating=null;
    function dock(){
      if(!floating)return;
      objects.before(canvas);floating.remove();floating=null;
    }
    function float(){
      if(!live()||floating||!flags.includes("video"))return;
      const frame=element("section",undefined,"labPane livePane"),bar=element("div",undefined,"bar");
      const grip=element("strong","LIVE · "+room);
      bar.append(grip,btn("Andocken",dock),btn("Beenden",stop));
      frame.append(bar,canvas);panel.append(frame);floating=frame;
      frame.style.left=Math.max(2,innerWidth-frame.offsetWidth-18)+"px";
      frame.style.top=Math.max(90,panel.getBoundingClientRect().bottom-frame.offsetHeight-10)+"px";
      const front=()=>{for(const view of panel.querySelectorAll(".livePane"))view.style.zIndex=view===frame?"12":"11";};
      frame.onpointerdown=front;window.movePane(frame,grip,front);front();grip.focus();
    }
    function stop(){
      if(!active)return;
      dock();
      active=false;release();audio?.close().catch(()=>{});
      ws.close();ctx.clearRect(0,0,800,450);box.remove();cards.delete(id);
    }
    title.append(element("strong",room),btn("Beenden",stop));
    box.append(title,status,canvas,objects,commands,msg);$("roomCards").prepend(box);
    if(flags.includes("video")&&policy.partner)title.append(btn("Livefenster",float));
    const focus=element("input");focus.type="checkbox";
    if(flags.includes("detect")&&flags.includes("video")&&policy.partner&&Math.min(cap,policy.level,policy.tools.partner,policy.tools.cameras)>=4){
      const label=element("label",undefined,"toggle");
      label.append(focus,"Bei stabilem Ziel diese Liveansicht hervorheben · "+target);box.append(label);
      focus.onchange=()=>box.classList.remove("focusRoom");
    }
    cards.set(id,{stop,dock});
    ws.onopen=()=>{if(live())ws.send(JSON.stringify({ticket}));else stop();};
    ws.onclose=()=>{if(active){stop();show(room+" · Verbindung beendet. Rechte, Profil und Medienkanäle prüfen.");}};
    function inputRow(title,limit,fn){
      const row=element("div",undefined,"row"),input=element("input");
      input.maxLength=limit;input.placeholder=title;input.setAttribute("aria-label",title);
      row.append(input,btn(title,()=>{if(input.value.trim()){fn(input.value.trim());input.value="";}}));
      commands.append(row);
    }
    let monitorButton=null,monitoring=false;
    function monitor(enabled){
      monitoring=enabled;
      monitorButton.textContent=enabled?"Mithören beenden":"Am B1 mithören";
      monitorButton.setAttribute("aria-pressed",String(enabled));
      monitorButton.disabled=false;
      status.textContent=flags.map(k=>labels[k]).join(" · ")+(enabled?" · Mithören aktiv, Sprachbefehle pausiert":"");
    }
    function ready(presets,enabled){
      msg.textContent="Lokal verbunden";
      if(flags.includes("listen")){
        monitorButton=btn("Am B1 mithören",()=>{
          monitorButton.disabled=true;send("monitor",{active:!monitoring});
        });
        commands.append(monitorButton);monitor(enabled);
      }
      if(flags.includes("ptz")){
        const row=element("div",undefined,"row");
        for(const [direction,text] of Object.entries({left:"Links",right:"Rechts",up:"Hoch",down:"Runter",in:"Zoom +",out:"Zoom −"}))
          row.append(btn(text,()=>send("move",{direction})));
        row.append(btn("PTZ stoppen",()=>send("stop")));
        if(Object.keys(presets).length){
          const list=element("select");list.setAttribute("aria-label","Kameraposition");
          for(const [k,v] of Object.entries(presets))list.add(new Option(v,k));
          row.append(list,btn("Position anfahren",()=>send("preset",{preset:list.value})));
        }
        commands.append(row);
      }
      if(flags.includes("video")&&policy.vision&&policy.orders.length&&Math.min(policy.tools.delegation,policy.tools.cameras,policy.level,cap)>=3)
        workView=window.workSight.room(commands,policy.orders,flags.includes("ptz")?presets:{},send,live);
      if(flags.includes("video")&&policy.vision&&Math.min(policy.level,policy.tools.cameras,policy.tools.vision,cap)>=1)
        inputRow("Einzelbild prüfen",300,question=>{send("inspect",{question});msg.textContent="Lokale Bildanalyse …";});
      if(flags.includes("talk")){
        button=btn("Zum Sprechen halten",()=>{});button.className="roomTalk";
        button.setAttribute("aria-pressed","false");
        const start=async()=>{
          if(mic||!live())return;
          const token=++capture;
          deadline=setTimeout(release,30000);
          try{
            await audio.audioWorklet.addModule("/mic.js");
            if(token!==capture||!live())return;
            const source=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,channelCount:1}});
            if(token!==capture||!live()){source.getTracks().forEach(t=>t.stop());return;}
            mic=source;
            const node=new AudioWorkletNode(audio,"b1-pcm");
            node.port.onmessage=e=>{if(token===capture&&live()&&ws.bufferedAmount<16384)ws.send(e.data);};
            audio.createMediaStreamSource(mic).connect(node).connect(audio.destination);
            button.setAttribute("aria-pressed","true");
          }catch(e){release();msg.textContent="Lokales Mikrofon nicht verfügbar.";}
        };
        button.onpointerdown=e=>{if(e.button===0){button.setPointerCapture(e.pointerId);start();}};
        button.onpointerup=button.onlostpointercapture=button.onpointercancel=button.onblur=release;
        button.onkeydown=e=>{if(e.code==="Space"&&!e.repeat){e.preventDefault();start();}};
        button.onkeyup=release;
        commands.append(button);
        inputRow("Durchsage senden",160,text=>send("say",{text}));
      }
    }
    function play(data){
      if(!audio||audio.state!=="running"||next>audio.currentTime+.4)return;
      const samples=new Int16Array(data.slice(1)), chunk=audio.createBuffer(1,samples.length,16000);
      chunk.copyToChannel(Float32Array.from(samples,v=>v/32768),0);
      const source=audio.createBufferSource();source.buffer=chunk;source.connect(audio.destination);
      next=Math.max(audio.currentTime+.02,next);source.start(next);next+=chunk.duration;
    }
    async function paint(data){
      if(drawing)return;drawing=true;
      try{
        const picture=await createImageBitmap(new Blob([data.slice(1)],{type:"image/jpeg"}));
        if(live()){
          ctx.drawImage(picture,0,0);ctx.lineWidth=3;ctx.strokeStyle=ctx.fillStyle="#60e4ce";ctx.font="bold 16px system-ui";
          for(const item of bounding){
            const [x,y,a,b]=item.box;
            ctx.strokeRect(x*800,y*450,(a-x)*800,(b-y)*450);
            ctx.fillText(item.label+" "+item.id,x*800,Math.max(18,y*450-6));
          }
        }
        picture.close();
      }catch(e){stop();}finally{drawing=false;}
    }
    ws.onmessage=e=>{
      if(!live())return;
      if(typeof e.data==="string"){
        const data=JSON.parse(e.data);
        if(data.type==="ready")ready(data.presets,data.monitor);
        if(data.type==="monitor"&&monitorButton)monitor(data.active);
        if(data.type==="note")msg.textContent=data.text;
        if(workView&&data.type?.startsWith("work"))workView(data).catch(()=>stop());
        if(data.type==="objects"){
          bounding=data.items;
          if(focus.checked&&!document.hidden&&live()&&performance.now()>focusAfter&&
              bounding.some(o=>o.label===target&&o.hits>=3&&o.score>=.65)){
            for(const other of $("roomCards").children)other.classList.remove("focusRoom");
            box.classList.add("focusRoom");box.scrollIntoView({block:"nearest"});focusAfter=performance.now()+8000;
          }
          objects.textContent=bounding.map(o=>o.label+" "+o.id+" · "+Math.round(o.score*100)+" %").join("  /  ")||"Kein Objekt erkannt";
        }
      }else if(new Uint8Array(e.data)[0]===86)paint(e.data);
      else if(monitoring)play(e.data);
    };
  }
  window.addEventListener("resize",()=>{for(const r of cards.values())r.dock();});
  window.addEventListener("pagehide",()=>reset());
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden&&visible)reset();
    else if(!document.hidden&&panel.open&&!$("rooms").hidden)enter();
  });
  return {reset,enter,render(s){
    policy={...s.policy,partner:s.partner?.available,automation:s.automation,vision:s.visual.enabled,orders:window.workSight.orders(s,3)};
    set("roomNav",true);
    set("cameraArea",s.cameras);
    if(!s.cameras&&visible)reset();
  }};
};

window.sceneUI=(post,valid,options,val,confirmAction,camera)=>{
  let mark=null,timer=null,revision=0,rooms=[],profiles=[],training=null;
  const ago=n=>n<60?"vor "+n+" s":"vor "+Math.floor(n/60)+" min";
  const recent=(field,limit)=>rooms.flatMap(r=>r[field].map(x=>({...x,room:r.room})))
      .sort((a,b)=>a.seconds-b.seconds).slice(0,limit);
  function search(){
    const term=val("sceneSearch").trim().toLocaleLowerCase("de");
    const box=$("sceneMatches");
    box.replaceChildren();
    const matches=recent("sightings",320).filter(x=>x.label.toLocaleLowerCase("de").includes(term));
    if(!matches.length){box.append(element("small","Keine passende Sichtung.","emptyState"));return;}
    for(const x of matches.slice(0,term?8:4)){
      box.append(element("strong",x.label+" · "+x.room+" · "+ago(x.seconds)),
        element("small",x.position+" im Bild · "+x.score+" % Modellwert"+(x.number>1?" · mehrere Treffer":"")));
    }
  }
  $("sceneSearch").oninput=search;
  function choices(){
    const person=profiles.find(p=>p.id===val("facePerson"));
    const old=val("faceDevice");
    options("faceDevice",rooms.filter(r=>!r.station&&r.face&&person?.devices.includes(r.device))
      .map(r=>[r.device,camera(r.device,r.room)]));
    if([...$("faceDevice").options].some(o=>o.value===old))$("faceDevice").value=old;
    $("faceBegin").disabled=!!training||!person||person.enrolled||!val("faceDevice");
    $("faceDelete").disabled=!person?.enrolled;
    $("faceCancel").disabled=!training;
    $("faceProgress").textContent=training?"Probe "+(training.count+1)+" von 3 · "+camera(training.device)+" · "+training.phrase:
      person?.enrolled?"Referenz gespeichert. Gesicht und Stimme erforderlich.":!person?"Noch kein Profil mit Gesichtsprüfung ausgewählt.":
      val("faceDevice")?"Bereit für drei Proben.":"Bitte eine passende Kamera mit Gesichtsabgleich öffnen.";
  }
  $("facePerson").onchange=choices;
  function render(data){
    rooms=data.rooms;
    const target=$("sceneRooms");target.replaceChildren();
    $("sceneState").textContent=rooms.length?"Lokale Bildauswertung · "+rooms.length+" aktiv":"Keine aktive Raumauswertung.";
    for(const r of rooms){
      const box=element("section");
      box.append(element("strong",r.station?r.room:camera(r.device,r.room)),
        element("b",!r.online?"Keine aktuellen Daten":!r.presence?"Objektsuche":r.count===null?"Noch unsicher":
          r.count===0?"Keine Person erkannt":r.count===1?"Eine Person erkannt":r.count+" Personen erkannt"));
      if(r.station)box.append(element("small","Zeitlich begrenzte Stationsauswertung"));
      if(r.fps!==null&&r.inferenceMs!==null)box.append(element("small",r.fps.toLocaleString("de")+" Auswertungen/s · p95 "+r.inferenceMs+" ms"));
      target.append(box);
    }
    search();
    const events=$("sceneEvents");events.replaceChildren();
    for(const e of recent("events",6))events.append(element("p",e.room+" · "+e.text+" · "+ago(e.seconds)));
    const old=val("facePerson");
    if(JSON.stringify(data.faces)!==JSON.stringify(profiles)){
      profiles=data.faces;
      options("facePerson",profiles.map(p=>[p.id,p.name]));
      if(profiles.some(p=>p.id===old))$("facePerson").value=old;
    }
    training=data.training;choices();
  }
  async function refreshNow(){
    if(mark===null||!valid(mark))return;
    const request=++revision;
    clearTimeout(timer);
    try{
      const data=await post("situations");
      if(valid(mark)&&request===revision)render(data);
    }catch(e){
      if(valid(mark)&&request===revision){
        render({rooms:[],faces:[],training:null});
        $("sceneState").textContent="Raumauswertung nicht verfügbar.";
      }
    }finally{
      if(valid(mark)&&request===revision)timer=setTimeout(refreshNow,training?900:2300);
    }
  }
  $("sceneRefresh").onclick=refreshNow;
  for(const action of ["faceBegin","faceCancel","faceDelete"]){
    $(action).onclick=async()=>{
      const args={id:val("faceDevice"),person:val("facePerson"),consent:$("faceConsent").checked};
      const current=mark;
      $("faceNotice").textContent="";
      if(action==="faceBegin"&&!args.consent){$("faceNotice").textContent="Einwilligung erforderlich.";return;}
      if(action==="faceDelete"&&!await confirmAction("Gesichtsreferenz dieses Profils löschen und alle laufenden Sprach- und Kamerafreigaben beenden?"))return;
      if(!valid(current))return;
      args.code=val("faceCode").trim();$("faceCode").value="";
      $("faceConsent").checked=false;
      try{await post(action,args);if(valid(current))await refreshNow();}
      catch(e){if(valid(current))$("faceNotice").textContent=e.message;}
    };
  }
  return {
    start(id){mark=id;refreshNow();},
    reset(){
      revision++;clearTimeout(timer);mark=null;rooms=[];profiles=[];training=null;
      for(const id of ["facePerson","faceDevice","faceProgress","faceNotice","sceneRooms","sceneMatches","sceneEvents","sceneState"])$(id).replaceChildren();
      $("faceCode").value=$("sceneSearch").value="";
      $("faceConsent").checked=$("facePanel").open=false;
    }
  };
};
