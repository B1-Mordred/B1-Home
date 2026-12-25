"use strict";
window.roomsUI=({panel,levels,options,val,confirmAction,project})=>{
  const labels={video:"Livebild",listen:"Kameramikrofon",talk:"Lautsprecher und Sprechtaste",ptz:"Schwenken, Neigen und Zoom",
    detect:"Objekte erkennen",wake:"„Hey Jarvis“",identify:"Stimmprofil prüfen",answer:"Im Raum antworten",notify:"Ereignis melden",
    follow:"Ziel mit PTZ nachführen",announce:"Ereignis im Raum ansagen"};
  const needs={ptz:["video"],detect:["video"],wake:["listen"],identify:["wake"],answer:["talk","wake"],notify:["detect"],
    follow:["detect","ptz"],announce:["talk","notify"]};
  const cards=new Map(), checks=new Map();
  let stamp=0, policy, inventory, timer, visible=false;
  const show=s=>{$("roomStatus").textContent=s;};
  const set=(id,flag)=>{$(id).hidden=!flag;};
  const post=async(action,args={})=>(await api("rooms",{action,project:project(),...args})).json();
  const valid=mark=>mark===stamp&&panel.open&&visible&&!document.hidden;
  function reset(global=false){
    stamp++;
    const open=visible;
    visible=false;clearTimeout(timer);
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
      const disabled=!d?.allow.includes(key)||cap<inventory.levels[key]||
        (key==="identify"&&window.voiceUI?.mode()!=="verified")||
        (key==="wake"&&(window.voiceUI?.mode()==="locked"||
          (window.voiceUI?.mode()==="verified"&&!d.allow.includes("identify"))))||
        (key==="detect"&&(!policy.vision||policy.tools.vision<2))||
        (inventory.levels[key]>=3&&(!policy.automation||policy.tools.rules<inventory.levels[key]))||
        needs[key]?.some(n=>!checks.get(n).checked);
      input.disabled=Boolean(disabled);
      if(disabled)input.checked=false;
      else if(key==="identify"&&checks.get("wake").checked){
        input.checked=true;input.disabled=true;
      }
    }
    $("roomTarget").disabled=!checks.get("detect").checked;
    $("roomOpen").disabled=!(checks.get("video").checked||checks.get("listen").checked||checks.get("talk").checked);
  }
  function select(){
    for(const [key,input] of checks)input.checked=key==="video";
    rights();
  }
  function armed(value){
    set("roomGrant",!value);set("roomSelect",value&&inventory?.devices.length>0);
    clearTimeout(timer);
    if(value)timer=setTimeout(()=>{armed(false);show("Für weitere Kameras erneut freigeben.");},180000);
  }
  async function enter(){
    if(!policy||visible||document.hidden)return;
    visible=true;
    const mark=++stamp;
    show("Lade freigegebene Räume …");
    try{
      const data=await post("list");if(!valid(mark))return;
      inventory=data;
      options("roomDevice",data.devices.map(d=>[d.id,d.room+" · "+d.id]));
      options("roomTarget",data.labels.map(k=>[k,k]));
      options("roomCap",[2,1,3,4].map(n=>[n,levels[n]]));
      for(const [key,name] of Object.entries(labels)){
        const box=element("label",undefined,"toggle"), input=element("input");
        input.type="checkbox";input.id="room_"+key;input.onchange=rights;
        box.append(input,document.createTextNode(name+" · "+data.levels[key]));
        checks.set(key,input);$("roomFlags").append(box);
      }
      select();armed(data.armed);
      if(!data.devices.length){set("roomGrant",false);show("Für dieses Projekt ist keine Kamera eingerichtet.");}
      else show("Kamerazugriffe auf B1 · "+data.active+" aktiv. "+(policy.level<1?"Nur Inventar auf Stufe 0.":""));
    }catch(e){if(valid(mark))show(e.message);}
  }
  function click(id,fn){
    $(id).onclick=async()=>{
      const mark=stamp;
      $(id).disabled=true;
      try{await fn(mark);}catch(e){if(valid(mark))show(e.message);}
      finally{$(id).disabled=false;if(valid(mark))rights();}
    };
  }
  window.addEventListener("b1-voice-mode",rights);
  $("roomDevice").onchange=select;
  $("roomCap").onchange=rights;
  click("roomUnlock",async mark=>{
    const code=val("roomCode");$("roomCode").value="";
    await post("arm",{code});
    if(valid(mark)){armed(true);show("Drei Minuten für die Auswahl. Jede Verbindung endet nach spätestens 15 Minuten.");}
  });
  click("roomProbe",async mark=>{
    const id=val("roomDevice");show("Prüfe "+id+" ohne Wiedergabe …");
    const result=await post("probe",{id});if(!valid(mark))return;
    const offered=result.tracks?["video","listen","talk"].map(k=>labels[k]+(result.tracks[k]?" angeboten":" fehlt")).join(" · "):
      "RTSP nicht bestätigt";
    show(id+" · "+(result.version||"ONVIF unbestätigt")+" · Profile "+(result.profiles.join(", ")||"unbekannt")+" · PTZ "+(result.ptz?"gemeldet":"unbestätigt")+
      " · "+result.presets+" Presets\n"+offered+". Den Lautsprecher am Gerät prüfen.");
  });
  $("roomPrivacy").onclick=async()=>{
    reset(true);
    try{await post("privacy");await enter();show("Alle Kameras auf B1 gestoppt. Freigaben gelöscht.");}
    catch(e){show("Sperre nicht bestätigt. Bei Bedarf ./b1 cameras-off verwenden.");}
  };
  click("roomOpen",async mark=>{
    const id=val("roomDevice"),flags=[...checks].filter(([k,c])=>c.checked&&(!c.disabled||k==="identify")).map(([k])=>k);
    const target=val("roomTarget"),cap=Number(val("roomCap"));
    const room=inventory.devices.find(d=>d.id===id).room;
    if(cards.has(id))throw new Error("Diese Kamera ist bereits geöffnet.");
    const details=room+" · "+id+"\n"+flags.map(k=>labels[k]).join(", ")+
        (flags.includes("detect")?"\nZiel für Ereignisse und Nachführung · "+target:"")+
        "\n"+levels[cap]+" · maximal 15 Minuten. Keine Speicherung von Bild oder Ton.";
    if(!await confirmAction(details)||!valid(mark))return;

    const audio=flags.some(k=>k==="listen"||k==="talk")?new AudioContext():null;
    try{
      if(audio)await audio.resume();
      const {ticket}=await post("ticket",{id,flags,target,cap});
      if(!valid(mark)){audio?.close();return;}
      card(id,room,flags,ticket,audio,mark);
    }catch(e){audio?.close();throw e;}
  });
  function card(id,room,flags,ticket,audio,mark){
    const box=element("section",undefined,"card roomCard"), title=element("div",undefined,"row");
    const msg=element("p","Verbindung wird aufgebaut …"),status=element("small",flags.map(k=>labels[k]).join(" · "));
    const canvas=element("canvas"),ctx=canvas.getContext("2d");
    canvas.width=800;canvas.height=450;canvas.hidden=!flags.includes("video");
    canvas.setAttribute("aria-label","Livebild aus "+room);
    const commands=element("div"),objects=element("small","");
    const ws=new WebSocket("ws://"+location.host+"/api/rooms/live");
    ws.binaryType="arraybuffer";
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
    function stop(){
      if(!active)return;
      active=false;release();audio?.close().catch(()=>{});
      ws.close();ctx.clearRect(0,0,800,450);box.remove();cards.delete(id);
    }
    title.append(element("strong",room+" · "+id),btn("Beenden",stop));
    box.append(title,status,canvas,objects,commands,msg);$("roomCards").prepend(box);
    cards.set(id,{stop});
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
      if(flags.includes("video")&&policy.vision&&policy.tools.vision>=1)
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
        if(data.type==="objects"){
          bounding=data.items;
          objects.textContent=bounding.map(o=>o.label+" "+o.id+" · "+Math.round(o.score*100)+" %").join("  /  ")||"Kein Objekt erkannt";
        }
      }else if(new Uint8Array(e.data)[0]===86)paint(e.data);
      else if(monitoring)play(e.data);
    };
  }
  window.addEventListener("pagehide",()=>reset());
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden&&visible)reset();
    else if(!document.hidden&&panel.open&&!$("rooms").hidden)enter();
  });
  return {reset,enter,render(s){
    policy={...s.policy,automation:s.automation,vision:s.visual.enabled};
    set("roomNav",s.cameras);
    if(!s.cameras&&visible)reset();
  }};
};
