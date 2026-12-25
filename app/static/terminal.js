"use strict";
(()=>{
 const $=id=>document.getElementById(id);
 let key="",serial=0,mode="",track=null,mic=null,timer,checking=false,last=0;
 const set=(id,v)=>$(id).textContent=v;
 function stop(){
   clearTimeout(timer);
   if(mic){mic.onstop=null;if(mic.state!=="inactive")mic.stop();mic.stream.getTracks().forEach(t=>t.stop());mic=null;}
   if(track){track.pause();URL.revokeObjectURL(track.src);track=null;}
   set("talk","Sprechen");
 }
 function blank(locked=false){
   serial++;stop();mode="";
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
     const v=result.view;
     if(!v){blank();return;}
     if(JSON.stringify(v)===mode)return;
     blank();mode=JSON.stringify(v);
     $("display").hidden=false;
     set("place",v.room+" · "+v.name);set("kind",v.activity);set("goal",v.title);set("note",v.note);
     for(const [i,text] of v.dialog.entries()){const el=document.createElement("p");el.textContent=(i?"JARVIS · ":"Frage · ")+text;$("dialog").append(el);}
     for(const line of v.steps){const el=document.createElement("li");el.textContent=line;$("steps").append(el);}
     set("panels",v.panels.join("  ·  "));set("status","Freigegebener Arbeitsstand");
     $("talk").hidden=!result.talk;$("photo").hidden=!result.camera||!v.objects.length;
     document.body.dataset.state="show";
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
       clearTimeout(timer);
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
     recorder.start();set("talk","Aufnahme beenden");document.body.dataset.state="talk";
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
