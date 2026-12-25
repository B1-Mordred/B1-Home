"use strict";
(()=>{
 const $=id=>document.getElementById(id);
 let key="",serial=0,mode="",track=null,mic=null,timer,checking=false,last=0;
 const set=(id,v)=>$(id).textContent=v;
 const samples=new Map();
 let until=0,analyser=null,watch;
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
       if(rms>.026){voiced++;quiet=0;}else quiet++;
       if(voiced>=6&&quiet>=14)recorder.stop();
     },80);
   }catch{releaseMeter();}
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
     card.append(label,value);$("readings").append(card);
     if(!feed.hints||rows.length<3)continue;
     const stable=test=>rows.slice(-3).every(x=>test(x.value));
     if(v.metric==="humidity"&&stable(x=>x>65))notes.add("Hohe Luftfeuchte · Lüften prüfen");
     if(v.metric==="lux"&&stable(x=>x<100))notes.add("Wenig Licht · Arbeitsplatzbeleuchtung prüfen");
     if(v.metric==="temperature"&&stable(x=>x>26))notes.add("Warm · Sonnenschutz prüfen");
   }
   set("comfort",[...notes].join(" · "));
 }
 $("roomStop").onclick=async()=>{
   try{await call("roomStop");blank(true);set("status","Raumfreigabe beendet. Separate Geräteaufträge vor Ort prüfen.");}
   catch{blank(true);set("status","Stopp nicht bestätigt. An B1 prüfen.");}
 };
 $("countdown").onclick=()=>{until=until?0:performance.now()+300000;clock();};
 function clock(){
   const left=Math.max(0,Math.ceil((until-performance.now())/1000));
   set("countdown",until?left?"Wecker abbrechen · "+Math.floor(left/60)+":"+String(left%60).padStart(2,"0"):"Zeit abgelaufen · Schließen":"Kurzzeitwecker · 5 min");
 }
 setInterval(clock,1000);
 function stop(){
   clearTimeout(timer);releaseMeter();
   if(mic){mic.onstop=null;if(mic.state!=="inactive")mic.stop();mic.stream.getTracks().forEach(t=>t.stop());mic=null;}
   if(track){track.pause();URL.revokeObjectURL(track.src);track=null;}
   set("talk","Sprechen");
 }
 function blank(locked=false){
   serial++;stop();mode="";samples.clear();until=0;clock();
   set("readings","");set("welcome","");set("comfort","");$("roomFeed").hidden=true;
   for(const id of ["kind","goal","note","dialog","steps","panels","reply"])set(id,"");
   $("file").value="";$("display").hidden=true;document.body.dataset.state="";
   set("place","B1 · Lokales Terminal");
   if(locked)key="";
   $("join").hidden=!!key;$("leave").hidden=!key;
   set("status",key?"Warte auf eine freigegebene Übergabe.":"");
 }
 async function call(op,data={},token=key){
   const response=await fetch("/view/"+op,{method:"POST",headers:{"Content-Type":"application/json","X-View":token},
     cache:"no-store",credentials:"omit",redirect:"error",body:JSON.stringify(data),signal:AbortSignal.timeout(op==="poll"?4500:65000)});
   if(!response.ok)throw Error();
   return response.json();
 }
 async function poll(){
   if(checking||!key||document.hidden)return;
   checking=true;
   const token=key;
   try{
     const result=await call("poll");
     if(token!==key||document.hidden)return;
     last=performance.now();
     const v=result.view,feed=result.feed;
     if(!v&&!feed){blank();return;}
     const next=JSON.stringify([v,feed?.serial,result.talk,result.camera]);
     if(next===mode){renderRoom(feed);return;}
     blank();mode=next;
     $("display").hidden=false;renderRoom(feed);
     $("talk").hidden=$("micHint").hidden=!result.talk;
     $("photo").hidden=!result.camera||!v?.objects?.length;
     document.body.dataset.state="show";
     if(!v){
       set("place",feed.room===feed.name?feed.name:feed.room+" · "+feed.name);
       set("status",result.talk?"Sprich „Raumstatus“ oder „Messwerte“ nach dem Antippen.":"Lokale Raumansicht");
       return;
     }
     set("place",v.room+" · "+v.name);set("kind",v.activity);set("goal",v.title);set("note",v.note);
     for(const [i,text] of v.dialog.entries()){const el=document.createElement("p");el.textContent=(i?"JARVIS · ":"Frage · ")+text;$("dialog").append(el);}
     for(const line of v.steps){const el=document.createElement("li");el.textContent=line;$("steps").append(el);}
     set("panels",v.panels.join("  ·  "));set("status","Freigegebener Arbeitsstand");

   }catch{if(key===token){blank(true);set("status","Verbindung beendet. Neu koppeln.");}}
   finally{checking=false;}
 }
 $("pair").onclick=async()=>{
   $("pair").disabled=true;
   const code=$("code").value.trim();$("code").value="";
   try{key=(await call("pair",{code})).token;last=performance.now();blank();await poll();}
   catch{set("status","Code, Ablaufzeit und Freigabe prüfen.");}
   finally{$("pair").disabled=false;}
 };
 $("leave").onclick=()=>{call("close").catch(()=>{});blank(true);};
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
         let binary="";
         for(let i=0;i<bytes.length;i+=4096)binary+=String.fromCharCode(...bytes.subarray(i,i+4096));
         if(rev!==serial)return;
         set("reply","Stimme wird geprüft …");
         const r=await call("voice",{clip:btoa(binary)});
         if(rev!==serial)return;
         set("reply",r.text);
         track=new Audio(URL.createObjectURL(new Blob([Uint8Array.from(atob(r.audio),c=>c.charCodeAt(0))],{type:"audio/wav"})));
         track.play().catch(()=>{});
       }catch{if(rev===serial)set("reply","Keine bestätigte Sprachanfrage.");}
     };
     recorder.start();silence(input,recorder);set("talk","Aufnahme beenden");document.body.dataset.state="talk";
     timer=setTimeout(()=>{if(recorder.state==="recording")recorder.stop();},9600);
   }catch{if(rev===serial){stop();set("reply","Mikrofon nicht verfügbar.");}}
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
   }catch{if(rev===serial)set("reply","Kein Bildvergleich möglich.");}
 };
 document.addEventListener("visibilitychange",()=>{if(document.hidden)blank();else poll();});
 window.addEventListener("pagehide",()=>blank(true));
 setInterval(()=>{if(mode&&performance.now()-last>7000)blank();poll();},2200);
})();
