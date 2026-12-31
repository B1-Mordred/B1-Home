"use strict";
(()=>{
 const $=id=>document.getElementById(id);
 let key="",serial=0,mode="",track=null,mic=null,timer,checking=false,last=0;
 const set=(id,v,state="")=>{
   const el=$(id);
   if(el.dataset.state!==state)el.dataset.state=state;
   if(!v||el.textContent!==v)el.textContent=v;
 };
 const samples=new Map(),ring=window.lightRing,ui=window.stationUI;
 let restart=false,retry=0,after=0,blocked=false;
 ui.health("Nicht verbunden");
 const phases={idle:"Raumterminal",waiting:"Verbunden",ready:"Bereit",hear:"Ich höre zu",think:"Ich prüfe",talk:"Sprachausgabe"};
 function phase(name){
   ring.phase(name);
   if($("phase").textContent!==phases[name])set("phase",phases[name]);
 }
 const labels={normal:"",learning:"Lernmodus aktiv",alarm:"Alarmmodus",quiet:"Ruhemodus"};
 function operating(name){
   if(!Object.hasOwn(labels,name))name="normal";
   if(document.body.dataset.operatingMode===name)return;
   document.body.dataset.operatingMode=name;ring.palette(name);set("operating",labels[name]);
 }
 ring.enable(true);phase("idle");operating("normal");
 $("full").hidden=!document.fullscreenEnabled;
 $("full").onclick=async()=>{
   try{
     if(document.fullscreenElement)await document.exitFullscreen();
     else await document.documentElement.requestFullscreen();
   }catch{set("status","Vollbild hier nicht verfügbar.","error");}
 };
 document.addEventListener("fullscreenchange",()=>{ $("full").setAttribute("aria-pressed",String(!!document.fullscreenElement)); });
 let until=0,analyser=null,watch;
 let hot=null,allowWake=false,claimTimer,joining=0,wakePhrase="Hey Jarvis";
 for(const id of ["wake","speak"]){
   try{$(id).checked=localStorage.getItem("b1.terminal."+id)!=="off";}catch{}
   $(id).onchange=()=>{
     try{localStorage.setItem("b1.terminal."+id,$(id).checked?"on":"off");}catch{}
     if(id==="wake"){
       if($(id).checked)startWake();else stopWake();
     }else if(!$(id).checked&&track){track.pause();track.onended?.();}
   };
 }
 function stopWake(){
   const state=hot;hot=null;
   if(state){
     if(state.cue&&track){track.pause();track.onended?.();}
     state.source?.getTracks().forEach(t=>t.stop());
     state.audio.close().catch(()=>{});
   }
   set("micState","");
   if(mode&&!track&&!mic)phase("ready");
 }
 function encode(bytes){
   let binary="";
   for(let i=0;i<bytes.length;i+=4096)binary+=String.fromCharCode(...bytes.subarray(i,i+4096));
   return btoa(binary);
 }
 function pcm(frames){
   const buffer=new Int16Array(frames.length*1280);
   frames.forEach((f,i)=>buffer.set(f,i*1280));
   return encode(new Uint8Array(buffer.buffer));
 }
 let drawingTimer,noticeTimer,answerTimer,removeModel,display;
 function draw(drawing){
   clearTimeout(drawingTimer);removeModel?.();removeModel=display=null;set("projection","");
   if(!drawing||!drawing.display||!(drawing.seconds>0))return;
   display=drawing.display;
   const host=$("projection"),bar=document.createElement("div"),title=document.createElement("span");
   const close=document.createElement("button");
   bar.className="projectionBar";
   title.textContent="3D · Stand "+drawing.rev;
   close.textContent="Schließen";close.onclick=()=>draw(null);
   bar.append(title,close);host.append(bar);
   if(drawing.compact){
     const p=drawing.parts[0],info=document.createElement("p");
     title.textContent="Maße · Stand "+drawing.rev;
     info.textContent=p.name+" · "+p.size.join(" × ")+" mm";
     host.append(info);
   }else removeModel=window.compactModel(host,drawing);
   drawingTimer=setTimeout(()=>draw(null),Math.min(30,drawing.seconds)*1000);
   host.scrollIntoView({block:"nearest"});
 }
 function notice(message){
   if(!message)return;
   clearTimeout(noticeTimer);set("roomNotice",message);
   noticeTimer=setTimeout(()=>set("roomNotice",""),20000);
 }
 async function answer(clip,rev){
   if(rev!==serial||document.hidden)return;
   ui.wake();draw(null);phase("think");set("micState","");set("references","");set("reply","Stimme wird geprüft …","loading");
   let r;
   try{r=await call("voice",{clip,speak:$("speak").checked});}
   finally{if(rev===serial&&!mic)phase("ready");}
   if(rev!==serial||document.hidden)return;
   draw(r.drawing);
   set("reply",r.text);if(r.screen)ui.screen(r.screen);
   clearTimeout(answerTimer);
   answerTimer=setTimeout(()=>{set("reply","");set("references","");},60000);
   const route=({fast:r.analysisIdle?"Kurzchat · Analyse ruht":"Kurzchat",deep:"Lokale Analyse",fallback:"Kurzchat · Analyse nicht verfügbar"})[r.voiceRoute];
   if(route)set("references",route);
   if(r.sources?.length)set("references","Web · "+[...new Set(r.sources.map(s=>s.host))].join(" · "));
   if(!r.audio||!$("speak").checked)return;
   await play(r.audio,rev);
 }
 async function play(audio,rev){
   const player=track=new Audio(URL.createObjectURL(new Blob([Uint8Array.from(atob(audio),c=>c.charCodeAt(0))],{type:"audio/wav"})));
   let timeout;
   try{
     await new Promise(resolve=>{
       player.onplaying=()=>{if(rev===serial&&track===player)phase("talk");};
       player.onended=player.onerror=resolve;
       timeout=setTimeout(()=>{player.pause();resolve();},hot?.cue?5500:50000);
       player.play().catch(()=>{if(rev===serial)set("micState","Ton durch Klick erlauben.");resolve();});
     });
     await new Promise(resolve=>setTimeout(resolve,700));
   }finally{
     clearTimeout(timeout);
     if(track===player){track=null;if(rev===serial)phase("ready");}
     URL.revokeObjectURL(player.src);
   }
 }
 async function startWake(){
   if(!allowWake||hot||mic||document.hidden||!key||!$("wake").checked)return;
   const rev=serial;
   try{
     const state=hot={audio:new AudioContext()};
     const context=state.audio;
     if(context.state==="suspended")set("micState","Zum Starten einmal klicken.");
     await context.resume();
     if(hot!==state)return;
     await context.audioWorklet.addModule("/mic.js");
     if(hot!==state)return;
     const source=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,channelCount:1},video:false});
     if(hot!==state){source.getTracks().forEach(t=>t.stop());return;}
     state.source=source;
     const node=new AudioWorkletNode(context,"b1-pcm");
     let queue=[],speech=null,quiet=0,heard=false,pending=false,working=false;
     blocked=false;
     const ready=()=>{phase("ready");set("micState","Warte auf „"+wakePhrase+"“");};
     const limit=wakePhrase.toLowerCase()==="hey jarvis"?10:100;
     const amplitude=f=>Math.sqrt(f.reduce((n,x)=>n+x*x,0)/f.length);
     const level=f=>amplitude(f)>460;
     node.port.onmessage=async e=>{
       if(hot!==state||document.hidden||working||track)return;
       const frame=e.data;
       if(speech){
         speech.push(frame);
         const rms=amplitude(frame);
         ring.input(Math.min(rms/2600,1));
         if(rms>460){heard=true;quiet=0;}else quiet++;
         if(speech.length>=125||(heard&&quiet>12)||(!heard&&speech.length>=60)){
           const raw=speech;speech=null;working=true;
           try{if(heard)await answer(pcm(raw.slice(0,125)),rev);}
           catch{if(hot===state)set("reply","Keine bestätigte Sprachanfrage.","error");}
           finally{working=false;if(hot===state)ready();}
         }
         return;
       }
       if(queue.length<=limit)queue.push(frame);
       if(pending||queue.length<2)return;
       const batch=queue.splice(0,10);pending=true;
       try{
         const r=await call("wake",{clip:pcm(batch),speak:$("speak").checked});
         if(hot!==state)return;
         if(queue.length>limit){queue=[];if(r.awake)set("reply","Verzögerung. Bitte erneut sprechen.","error");return;}
         if(!r.awake)return;
         let tail=Number.isInteger(r.tail)&&r.tail>0&&r.tail<batch.length?batch.slice(-r.tail):[];
         if(r.cue&&$("speak").checked&&!tail.some(level)&&!queue.some(level)){
           const missing=4-tail.length-queue.length;
           if(missing>0)await new Promise(resolve=>setTimeout(resolve,80*missing));
           if(hot!==state||document.hidden)return;
           if(queue.length>limit){queue=[];return;}
           if($("speak").checked&&!queue.some(level)){
             working=state.cue=true;
             set("micState","Aktivierung erkannt …");
             try{
               const signal=await call("cue",{cue:r.cue});
               if(hot!==state||document.hidden)return;
               if(signal.skip){queue=[];ready();return;}
               if(signal.audio&&$("speak").checked)await play(signal.audio,rev);
               if(hot!==state||document.hidden)return;
               queue=[];tail=[];
             }finally{working=state.cue=false;}
           }
         }
         speech=tail.concat(queue);queue=[];quiet=0;
         if(limit>10){
           const first=speech.findIndex(level);
           speech=first<0?[]:speech.slice(Math.max(0,first-2));
         }
         heard=speech.some(level);
         ui.wake();phase("hear");set("micState","Ich höre zu …");
       }catch{
         if(hot===state){
           stopWake();set("micState","Spracherkennung unterbrochen.");
           setTimeout(()=>{if(rev===serial&&performance.now()-last<5000)startWake();},3100);
         }
       }finally{pending=false;}
     };
     context.createMediaStreamSource(source).connect(node).connect(context.destination);ready();
   }catch{
     if(rev===serial){blocked=true;stopWake();$("wake").checked=false;set("micState","Mikrofonfreigabe prüfen.");}
   }
 }
 document.addEventListener("click",()=>{if(hot?.audio.state==="suspended")hot.audio.resume().catch(()=>{});});
 function releaseMeter(){
   clearInterval(watch);
   analyser?.close().catch(()=>{});
   analyser=null;
 }
 function silence(input,recorder){
   // Energy and silence decisions stay on this terminal. No background microphone.
   try{
     analyser=new AudioContext();
     const src=analyser.createMediaStreamSource(input), meter=analyser.createAnalyser();
     src.connect(meter);meter.fftSize=1024;
     const frames=new Float32Array(meter.fftSize);
     let voiced=0,quiet=0;
     watch=setInterval(()=>{
       if(mic!==recorder||recorder.state!=="recording")return;
       meter.getFloatTimeDomainData(frames);
       const rms=Math.sqrt(frames.reduce((sum,x)=>sum+x*x,0)/frames.length);
       ring.input(Math.min(rms*12,1));
       if(rms>.026){voiced++;quiet=0;}else quiet++;
       if(voiced>=6&&quiet>=14)recorder.stop();
     },80);
   }catch{releaseMeter();}
 }
 function trend(card,rows){
   if(rows.length<2)return;
   const values=rows.map(row=>row.value),low=Math.min(...values),range=Math.max(...values)-low;
   const graph=document.createElementNS("http://www.w3.org/2000/svg","svg");
   graph.setAttribute("viewBox","0 0 120 30");graph.setAttribute("aria-hidden","true");
   const line=document.createElementNS(graph.namespaceURI,"polyline");
   line.setAttribute("points",values.map((n,i)=>[2+116*i/(values.length-1),range?26-22*(n-low)/range:15].join(",")).join(" "));
   graph.append(line);card.append(graph);
 }
 function renderRoom(feed){
   $("roomFeed").hidden=!feed;
   if(!feed)return;
   set("welcome",feed.hello||"Raum · "+feed.room);
   set("readings","");
   const notes=new Set();
   for(const v of feed.values){
     const rows=samples.get(v.channel)||[];
     if(rows.at(-1)?.sample!==v.sample){
       rows.push(v);if(rows.length>8)rows.shift();samples.set(v.channel,rows);
     }
     const card=document.createElement("article");
     const label=document.createElement("small"),value=document.createElement("strong");
     const drift=rows.length>=4?v.value-rows[0].value:0;
     const threshold={temperature:.5,humidity:3,power:5,lux:30,pressure:2}[v.metric];
     label.textContent=v.label+" · "+v.age+" s";
     value.textContent=v.value.toLocaleString("de-DE")+" "+v.unit+(Math.abs(drift)>=threshold?(drift>0?" ↗":" ↘"):"");
     card.append(label,value);trend(card,rows);$("readings").append(card);
     if(!feed.hints||rows.length<3)continue;
     const stable=test=>rows.slice(-3).every(x=>test(x.value));
     if(v.metric==="humidity"&&stable(x=>x>65))notes.add("Hohe Luftfeuchte · Lüften prüfen");
     if(v.metric==="lux"&&stable(x=>x<100))notes.add("Wenig Licht · Arbeitsplatzbeleuchtung prüfen");
     if(v.metric==="temperature"&&stable(x=>x>26))notes.add("Warm · Sonnenschutz prüfen");
   }
   const comfort=[...notes].join(" · ");
   if(comfort&&comfort!==$("comfort").textContent)ui.wake();
   set("comfort",comfort);
 }
 const uncertain="Stopp nicht bestätigt. An B1 prüfen. Für eine neue Verbindung erneut koppeln.";
 function disconnected(pending){
   blank(true);
   set("status",pending?uncertain:"Verbindung beendet. Neu koppeln.",pending?"error":"");
 }
 window.addEventListener("storage",event=>{
   if(event.key==="b1.paired"&&event.newValue!=="1"&&key==="@paired")
     disconnected(event.newValue==="pending");
 });
 $("roomStop").onclick=async()=>{
   if(!key)return;
   const token=key;
   // Erst die automatische Wiederverbindung sperren, auch bei verlorener Antwort.
   try{localStorage.setItem("b1.paired","pending");}
   catch{try{localStorage.removeItem("b1.paired");}catch{}}
   disconnected(true);
   const rev=serial;
   try{
     const answer=await call("roomStop",{},token);
     if(rev!==serial||answer?.closed!==true)return;
     try{if(localStorage.getItem("b1.paired")==="pending")localStorage.removeItem("b1.paired");}catch{}
     set("status","Raumfreigabe beendet. Separate Geräteaufträge vor Ort prüfen.");
   }catch{/* Der unbestätigte Stopp bleibt sichtbar. */}
 };
 // Nur ein Unterbrechungsmerkmal pro Tab, keine Raumdaten oder Startzeit.
 function timerMarker(on){
   try{
     if(on)sessionStorage.setItem("b1.timer","1");
     else sessionStorage.removeItem("b1.timer");
   }catch{}
 }
 function timerStopped(){
   set("timerNotice","Wecker durch Ansichtswechsel oder Unterbrechung beendet. Bei Bedarf neu starten.");
 }
 try{if(sessionStorage.getItem("b1.timer")==="1"){timerStopped();timerMarker(false);}}catch{}
 $("countdown").onclick=()=>{
   until=until?0:performance.now()+300000;
   set("timerNotice","");
   timerMarker(!!until);
   clock();
 };
 function clock(){
   const now=new Date().toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"});
   if($("localTime").textContent!==now)set("localTime",now);
   const left=Math.max(0,Math.ceil((until-performance.now())/1000));
   const due=!!until&&!left;
   if(due!==$("countdown").hasAttribute("data-due")){
     $("countdown").toggleAttribute("data-due",due);
     set("timerAlarm",due?"Fünf Minuten abgelaufen. Wecker schließen.":"");
     ui.wake();
   }
   set("countdown",until?left?"Wecker abbrechen · "+Math.floor(left/60)+":"+String(left%60).padStart(2,"0"):"Zeit abgelaufen · Schließen":"Kurzzeitwecker · 5 min");
 }
 clock();setInterval(clock,1000);
 function stop(){
   stopWake();clearTimeout(timer);releaseMeter();
   if(mic){mic.onstop=null;if(mic.state!=="inactive")mic.stop();mic.stream.getTracks().forEach(t=>t.stop());mic=null;}
   if(track){track.pause();track.onended?.();track=null;}
   set("talk","Sprechen");
 }
 const cinema=window.mediaPlayer("/view/watch/",data=>call("media",data));
 function blank(locked=false){
   cinema.clear();
   clearDirect();
   clearPersonal();
   operating("normal");draw(null);set("roomNotice","");clearTimeout(noticeTimer);clearTimeout(answerTimer);
   ui.apply({});$("options").open=false;blocked=false;
   serial++;stop();allowWake=false;mode="";set("references","");samples.clear();
   if(until)timerStopped();
   until=0;clock();
   set("readings","");set("welcome","");set("comfort","");$("roomFeed").hidden=true;
   for(const id of ["kind","goal","note","dialog","steps","panels","reply"])set(id,"");
   $("file").value="";$("display").hidden=true;document.body.dataset.state="";
   $("talk").hidden=$("micHint").hidden=true;
   set("place","B1 · Lokales Terminal");
   if(locked){
     key="";joining++;clearTimeout(claimTimer);retry=after=0;ui.health("Nicht verbunden");
     $("pair").disabled=$("request").disabled=false;
   }
   phase(key?"waiting":"idle");
   $("join").hidden=!!key;$("leave").hidden=!key;
   set("status",key?"Warte auf eine freigegebene Übergabe.":"",key?"empty":"");
 }
 async function call(op,data={},token=key){
   const response=await fetch("/view/"+op,{method:"POST",headers:{"Content-Type":"application/json","X-View":token},
     cache:"no-store",credentials:"same-origin",redirect:"error",body:JSON.stringify(data),signal:AbortSignal.timeout(op==="poll"||op==="cue"?5000:op==="wake"?16000:90000)});
   if(!response.ok)throw Object.assign(Error(),{status:response.status});
   return response.json();
 }
 let directRev=0;
 function clearDirect(){
   directRev++;
   $("directActions").replaceChildren();
   $("directPanel").open=false;
   $("directPanel").hidden=true;
   set("directStatus","");
 }
 async function direct(choice){
   const rev=++directRev;
   $("directActions").replaceChildren();
   set("directStatus","B1 prüft die Freigabe …");
   try{
     const answer=await call("devices",choice?{choice}:{});
     if(rev!==directRev||document.hidden)return;
     for(const item of answer.options||[]){
       const button=document.createElement("button");
       button.textContent=item.label;
       button.onclick=()=>direct(item.choice);
       $("directActions").append(button);
     }
     set("directStatus",answer.text||answer.warning||(answer.options?.length?"":"Noch keine Geräte freigegeben."));
   }catch{
     if(rev===directRev)set("directStatus","Aktive Anmeldung und Gerätefreigabe am B1 prüfen.");
   }
 }
 $("directLoad").onclick=()=>direct();
 let personalRev=0,personalUntil=0,personalTimer,personalBusy="",lockPending=false;
 function personalControls(){
   $("personalUnlock").hidden=!!personalUntil;
   $("personalCommand").hidden=!personalUntil;
   $("personalLock").hidden=$("personalPanel").hidden||(!personalUntil&&!lockPending&&personalBusy!=="unlock");
   $("personalLock").disabled=personalBusy==="lock";
   for(const node of $("personalPanel").querySelectorAll("button,input"))node.disabled=!!personalBusy;
 }
 let personalBinding="";
 function clearPersonal(available=false){
   personalBinding="";
   personalRev++;personalUntil=0;personalBusy="";
   clearTimeout(personalTimer);
   $("personalPanel").hidden=!available;
   if(!available)$("personalPanel").open=false;
   $("personalCode").value=$("personalText").value="";
   set("personalStatus","");
   personalControls();
 }
 function personalTime(seconds=900,renew=false){
   const left=Math.max(0,Math.min(900,seconds))*1000;
   const end=Date.now()+left;
   // Ein Statusabruf darf die Freigabe nur verkürzen.
   if(!renew&&personalUntil&&end>=personalUntil)return;
   personalUntil=end;clearTimeout(personalTimer);
   personalTimer=setTimeout(()=>personal("lock"),left);
 }
 function syncPersonal(result,rev){
   if(key!=="@paired"||!window.isSecureContext||location.protocol!=="https:"||
      result.personal!==true||!result.fixed||result.locked||result.profile==="display"){
     if(!$("personalPanel").hidden)clearPersonal();
     return;
   }
   if(rev!==personalRev||personalBusy==="unlock"||personalBusy==="lock")return;
   $("personalPanel").hidden=false;
   if(result.unlocked!==true){
     lockPending=false;
     if(personalUntil)clearPersonal(true);
   }else if(!lockPending&&result.personalRevision){
     if(personalBinding!==result.personalRevision)clearPersonal(true);
     personalBinding=result.personalRevision;
     personalTime(result.remaining);
   }
   personalControls();
 }
 async function personal(action){
   if(!key||document.hidden||$("personalPanel").hidden)return;
   if(action==="lock"){
     lockPending=true;clearPersonal(true);
   }else if(personalBusy||!$("personalPanel").open)return;
   else if(action==="command"){
     if(!personalUntil)return;
     if(Date.now()>=personalUntil)return personal("lock");
     if(!$("personalText").value.trim())return;
   }else if(personalUntil||!/^\d{4} ?\d{4}$/.test($("personalCode").value))return;
   const rev=++personalRev;
   personalBusy=action;personalControls();
   set("personalStatus","B1 prüft …");
   const pending=call("personal",action==="unlock"?{action,pin:$("personalCode").value.replace(" ","")}:
     action==="command"?{action,text:$("personalText").value.trim(),revision:personalBinding}:{action});
   $("personalCode").value=$("personalText").value="";
   try{
     const result=await pending;
     if(rev!==personalRev||document.hidden)return;
     if(action==="lock"){
       if(result.unlocked!==false)throw Error();
       lockPending=false;clearPersonal(true);
       return;
     }
     if(action==="unlock"?result.unlocked!==true:typeof result.text!=="string")throw Error();
     if(action==="unlock"){
       if(!result.revision)throw Error();
       personalBinding=result.revision;
     }
     lockPending=false;personalBusy="";personalRev++;
     personalTime(result.remaining,true);personalControls();
     set("personalStatus",action==="unlock"?"Persönliche Befehle freigegeben.":result.text);
     if(action==="command"&&result.screen)ui.screen(result.screen);
   }catch{
     if(rev!==personalRev)return;
     clearPersonal(true);
     set("personalStatus",action==="lock"?"Sperre am B1 nicht bestätigt. Bitte erneut sperren.":"Keine Bestätigung. Bitte Freigabe prüfen.","error");
   }
 }
 $("personalUnlock").onsubmit=e=>{e.preventDefault();return personal("unlock");};
 $("personalCommand").onsubmit=e=>{e.preventDefault();return personal("command");};
 $("personalLock").onclick=()=>personal("lock");
 $("personalPanel").ontoggle=()=>{
   if(!$("personalPanel").open)$("personalCode").value=$("personalText").value="";
 };
 async function poll(){
   if(checking||!key||document.hidden||performance.now()<after)return;
   checking=true;
   const token=key,rev=serial,accessRev=personalRev;
   try{
     const audio=blocked?"blocked":mic||track?"busy":hot?.source?"ready":"off";
     const result=await call("poll",{client:ui.client,build:ui.build,audio,restart});
     if(token!==key||rev!==serial||document.hidden)return;
     delete document.body.dataset.searching; restart=false;retry=after=0;last=performance.now();
     ui.health(result.locked?"Gesperrt":"B1 verbunden");
     $("systemLearning").hidden=!result.systemLearning;
     const v=result.view,feed=result.feed;
     const controls=!!result.fixed&&result.profile!=="display";
     $("directPanel").hidden=!controls;
     if(result.build>ui.build&&!mic&&!track&&!v&&!feed&&key==="@paired"){
       const id="b1.update."+result.build;
       if(!sessionStorage.getItem(id)){sessionStorage.setItem(id,"1");location.reload();return;}
     }
     if(!v&&!feed&&!result.station){
       if(mode)blank();
       $("directPanel").hidden=!controls;
       set("status",result.locked?"Festgerät gekoppelt · warte auf B1-Freigabe.":"Warte auf eine freigegebene Übergabe.");
       return;
     }
     const next=JSON.stringify([v,result.grant,feed?.serial,result.station,result.talk,result.camera,result.handsfree,result.wakePhrase]);
     if(next===mode){
       syncPersonal(result,accessRev);
       cinema.show(result.media);
       operating(result.operatingMode);ui.apply(result);
       if(display&&display!==result.projection)draw(null);
       notice(result.notice);renderRoom(feed);return;
     }
     const current=accessRev===personalRev;
     blank();$("directPanel").hidden=!controls;cinema.show(result.media);mode=next;operating(result.operatingMode);ui.apply(result);notice(result.notice);
     if(current)syncPersonal(result,personalRev);
     phase("ready");$("display").hidden=false;renderRoom(feed);
     $("talk").hidden=$("micHint").hidden=$("voiceOptions").hidden=!result.talk;
     wakePhrase=result.wakePhrase||"Hey Jarvis";
     set("wakeText","„"+wakePhrase+"“");
     allowWake=!!(result.talk&&result.handsfree);
     $("wakeLabel").hidden=!allowWake;
     if(allowWake)startWake();
     $("photo").hidden=!result.camera||!v?.objects?.length;
     document.body.dataset.state="show";
     if(!v){
       const place=feed||result.station;
       set("place",place.room===place.name?place.name:place.room+" · "+place.name);
       set("status",feed?(result.talk?"Frage nach „Raumstatus“ oder „Messwerte“.":"Lokale Raumansicht"):"Festgerät · mit B1 verbunden");
       if(!result.talk&&!feed)$("display").hidden=true;
       return;
     }
     set("place",v.room+" · "+v.name);set("kind",v.activity);set("goal",v.title);set("note",v.note);
     for(const [i,text] of v.dialog.entries()){const el=document.createElement("p");el.textContent=(i?"JARVIS · ":"Frage · ")+text;$("dialog").append(el);}
     for(const line of v.steps){const el=document.createElement("li");el.textContent=line;$("steps").append(el);}
     set("panels",v.panels.join("  ·  "));set("status","Freigegebener Arbeitsstand");

   }catch(error){if(key===token&&serial===rev){
     if(error.status===403){
       try{localStorage.removeItem("b1.paired");}catch{}
       delete document.body.dataset.searching;blank(true);set("status","Verbindung beendet. Neu koppeln.","error");
     }else{
       blank();restart=true;retry=Math.min(5,retry+1);after=performance.now()+1000*2**retry;
       document.body.dataset.searching="true";
       ui.health("Offline");set("status","B1 nicht erreichbar. Neuer Versuch in "+2**retry+" Sekunden.","error");
     }
   }}
   finally{checking=false;}
 }
 function connected(token){
   key=token;last=performance.now();blank();
   if(key==="@paired")try{localStorage.setItem("b1.paired","1");}catch{}
   return poll();
 }
 const trustedName=()=>window.isSecureContext&&location.protocol==="https:"&&
   /^jarvis-[a-f0-9]{16}\.local:8843$/.test(location.host);
 if(trustedName()){
   set("loginServer","Ziel · "+location.host);
   $("directLogin").hidden=false;
 }
 const forgetCode=()=>{$("loginCode").value="";};
 window.addEventListener("pagehide",forgetCode);
 document.addEventListener("visibilitychange",()=>{if(document.hidden)forgetCode();});
 $("loginTerminal").onclick=async()=>{
   if(!trustedName()||key||$("request").disabled||$("pair").disabled)return;
   const args={target:location.host,project:$("loginProject").value.trim(),name:$("loginName").value.trim(),
     room:$("loginRoom").value.trim(),code:$("loginCode").value};
   forgetCode();
   if(!Object.values(args).every(Boolean))return set("status","Projekt, Terminal-ID, Raum und Code angeben.","error");
   const attempt=++joining;
   $("pair").disabled=$("request").disabled=$("loginTerminal").disabled=true;
   set("status","Verbinde mit B1 …","loading");
   try{
     const result=await call("login",args,"");
     if(attempt===joining&&result.token==="@paired")await connected(result.token);
   }catch{
     if(attempt===joining)set("status","Anmeldung abgelehnt. Projekt, Terminal-ID, Freigaben und Code prüfen. Nach Fehlversuchen eine Minute warten.","error");
   }finally{
     $("loginTerminal").disabled=false;
     if(attempt===joining)$("pair").disabled=$("request").disabled=false;
   }
 };
 $("request").onclick=async()=>{
   forgetCode();
   const attempt=++joining;
   $("pair").disabled=$("request").disabled=true;set("status","Fordere Freigabe an …","loading");
   const failed=()=>{
     if(attempt!==joining)return;
     set("status","Anfrage abgelaufen. Erneut verbinden.","error");
     $("pair").disabled=$("request").disabled=false;
   };
   try{
     const pending=await call("request");
     if(attempt!==joining)return;
     set("status","Am B1 diese Anzeige bestätigen · "+pending.label+" · zwei Minuten gültig");
     const claim=async()=>{
       if(attempt!==joining)return;
       try{
         const result=await call("claim",{},pending.token);
         if(attempt!==joining)return;
         if(result.waiting){claimTimer=setTimeout(claim,1800);return;}
         await connected(result.token);
       }catch{failed();}
     };
     await claim();
   }catch{failed();}
 };
 $("pair").onclick=async()=>{
   forgetCode();
   $("pair").disabled=$("request").disabled=true;set("status","Verbinde mit B1 …","loading");
   const code=$("code").value.trim();$("code").value="";
   try{await connected((await call("pair",{code})).token);}
   catch{set("status","Code, Ablaufzeit und Freigabe prüfen.","error");}
   finally{$("pair").disabled=$("request").disabled=false;}
 };
 $("leave").onclick=()=>{try{localStorage.removeItem("b1.paired");}catch{}call("close").catch(()=>{});blank(true);};
 $("talk").onclick=async()=>{
   if(mic){if(mic.state==="recording")mic.stop();return;}
   const rev=serial;
   try{
     stop();
     const input=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,channelCount:1},video:false});
     if(rev!==serial){input.getTracks().forEach(t=>t.stop());return;}
     let recorder;
     try{recorder=mic=new MediaRecorder(input);}catch(e){input.getTracks().forEach(t=>t.stop());throw e;}
     const chunks=[];
     recorder.ondataavailable=e=>chunks.push(e.data);
     recorder.onstop=async()=>{
       input.getTracks().forEach(t=>t.stop());
       clearTimeout(timer);releaseMeter();
       if(rev!==serial)return;
       mic=null;set("talk","Sprechen");document.body.dataset.state="show";
       try{
         const context=new OfflineAudioContext(1,160000,16000);
         const decoded=await context.decodeAudioData(await new Blob(chunks).arrayBuffer());
         const mono=decoded.getChannelData(0).subarray(0,160000);
         const bytes=new Uint8Array(Int16Array.from(mono,v=>Math.round(Math.max(-1,Math.min(1,v))*32767)).buffer);
         await answer(encode(bytes),rev);
       }catch{if(rev===serial)set("reply","Keine bestätigte Sprachanfrage.","error");}
       finally{if(rev===serial){if(!mic&&!track)phase("ready");startWake();}}
     };
     blocked=false;recorder.start();phase("hear");silence(input,recorder);set("talk","Aufnahme beenden");document.body.dataset.state="talk";
     timer=setTimeout(()=>{if(recorder.state==="recording")recorder.stop();},9600);
   }catch{if(rev===serial){blocked=true;stop();set("reply","Mikrofon nicht verfügbar.","error");}}
 };
 $("file").onchange=async()=>{
   const f=$("file").files[0],rev=serial;$("file").value="";
   if(!f)return;
   try{
     if(f.size>15000000)throw Error();
     const img=await createImageBitmap(f);
     const scale=Math.min(1,1024/Math.max(img.width,img.height)),cn=document.createElement("canvas");
     cn.width=img.width*scale;cn.height=img.height*scale;cn.getContext("2d").drawImage(img,0,0,cn.width,cn.height);img.close();
     if(rev!==serial)return;
     const res=await call("picture",{image:cn.toDataURL("image/jpeg",.88).split(",")[1]});
     if(rev===serial)set("reply",res.text);
   }catch{if(rev===serial)set("reply","Kein Bildvergleich möglich.","error");}
 };
 document.addEventListener("visibilitychange",()=>{if(document.hidden)blank();else poll();});
 window.addEventListener("pagehide",()=>blank(true));
 window.addEventListener("online",()=>{after=0;poll();});
 window.addEventListener("pageshow",e=>{if(e.persisted)location.reload();});
 try{
   const paired=localStorage.getItem("b1.paired");
   if(paired==="1"){restart=true;connected("@paired");}
   else if(paired==="pending")disconnected(true);
 }catch{}
 setInterval(()=>{if(mode&&performance.now()-last>7000)blank();poll();},2200);
})();
