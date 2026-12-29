"use strict";
// Shared player for the console and a paired HTTPS terminal. No storage or external URLs.
window.mediaFormat=v=>v.mode==="original"?"Original":
  v.item.kind==="track"?"MP3 · 192 kbit/s · kein freies Spulen":
  (v.mode==="copy"?"Video kopiert · AAC":"H.264/AAC · bis 1080p")+" · kein freies Spulen, keine Untertitel";
window.mediaPlayer=(prefix,report)=>{
  const panel=document.createElement("dialog"), heading=document.createElement("strong");
  panel.className="b1Player";
  const bar=document.createElement("header"),notice=document.createElement("output"),exit=document.createElement("button");
  exit.textContent="Beenden";notice.setAttribute("role","status");
  const format=document.createElement("small");
  format.className="mediaFormat";
  const stage=document.createElement("div"),position=document.createElement("span");
  stage.className="mediaStage";position.className="mediaTime";position.setAttribute("role","timer");
  stage.append(position);
  bar.append(heading,exit);panel.append(bar,format,stage,notice);document.body.append(panel);
  let current=null,node=null,timer,ack="",sequence=0,busy=false,pending=false,closing=false;
  function clear(){
    clearInterval(timer);current=null;
    if(node){
      node.ontimeupdate=node.onvolumechange=node.onended=node.onpause=node.onplaying=node.onerror=node.onload=node.onseeked=node.onloadedmetadata=null;
      node.pause?.();node.removeAttribute("src");node.load?.();node.remove();
    }
    node=null;ack="";sequence=0;closing=false;pending=false;panel.close();
    heading.textContent=format.textContent=notice.textContent=position.textContent="";
    if(document.fullscreenElement===stage)document.exitFullscreen().catch(()=>{});
    stage.replaceChildren(position);
  }
  async function beat(){
    if(!current)return;
    if(busy){pending=true;return;}
    const v=current,picture=v.item.kind==="photo";
    const state=closing?"stopped":picture?(node.naturalWidth?"playing":"loading"):
      node.paused?"paused":node.readyState>=2?"playing":"loading";
    busy=true;
    try{
      const position=picture?0:node.readyState===0?v.position:Math.round((node.currentTime||0)*1000)+v.base;
      const answer=await report({id:v.id,position,state,ack});
      if(v!==current)return;
      if(state==="stopped"){clear();return;}
      if(answer.warning)notice.textContent=answer.warning;
      apply(answer.command);
    }catch{if(v===current)clear();}
    finally{busy=false;if(pending){pending=false;beat();}}
  }
  function apply(command){
    if(!command?.serial||command.serial===ack||!node?.play||closing)return;
    // Polls and event replies may arrive out of order. Never replay a retired command.
    if(command.sequence<=sequence||command.cmd==="seek"&&!node.readyState)return;
    sequence=command.sequence;
    const media=node;
    function done(){
      if(media!==node||closing)return;
      ack=command.serial;beat();
    }
    if(command.cmd==="pause"){media.pause();done();}
    if(command.cmd==="play")media.play().then(done).catch(()=>{
      if(media===node&&!closing)notice.textContent="Wiedergabe am Gerät starten.";
      done();
    });
    if(command.cmd==="seek"){
      media.currentTime=command.position/1000;
      if(media.seeking)media.addEventListener("seeked",done,{once:true});
      else done();
    }
  }
  function stop(){
    if(current){closing=true;node?.pause?.();beat();}
  }
  exit.onclick=stop;
  panel.oncancel=e=>{e.preventDefault();stop();};
  function elapsed(ms){
    const sec=Math.floor(Math.max(0,ms)/1000);
    return Math.floor(sec/60)+"∶"+String(sec%60).padStart(2,"0");
  }
  function timeline(v,media){
    // Fragmentierte MP4-Dateien melden im Browser nur die Länge des bisherigen Puffers.
    const update=()=>{
      if(v!==current)return;
      const ms=media.readyState===0?v.position:v.base+Math.round(media.currentTime*1000);
      const total=v.item.duration;
      position.textContent=elapsed(ms)+(total?" von "+elapsed(total):" · Gesamtdauer unbekannt");
    };
    media.ontimeupdate=update;
    update();
    if(v.mode==="original")return;
    const controls=document.createElement("div");
    controls.className="streamControls";
    const button=(label,fn)=>{
      const b=document.createElement("button");b.textContent=label;b.onclick=fn;
      controls.append(b);return b;
    };
    const toggle=button("Wiedergabe",()=>{
      if(!media.paused)media.pause();
      else media.play().catch(()=>{if(v===current)notice.textContent="Wiedergabe nicht verfügbar.";});
    });
    const volume=document.createElement("input");
    volume.type="range";volume.min=0;volume.max=100;volume.value=100;
    volume.setAttribute("aria-label","Lautstärke");
    volume.oninput=()=>{media.volume=volume.valueAsNumber/100;media.muted=false;};
    controls.append(volume);
    const mute=button("Stumm",()=>{media.muted=!media.muted;});
    media.onvolumechange=()=>{
      volume.value=media.volume*100;mute.textContent=media.muted?"Ton an":"Stumm";
    };
    if(v.item.kind!=="track"&&document.fullscreenEnabled){
      button("Vollbild umschalten",()=>{
        const result=document.fullscreenElement===stage?document.exitFullscreen():stage.requestFullscreen();
        result.catch(()=>{if(v===current)notice.textContent="Vollbild nicht verfügbar.";});
      });
    }
    media.addEventListener("playing",()=>{toggle.textContent="Pause";});
    media.addEventListener("pause",()=>{toggle.textContent="Wiedergabe";});
    stage.append(controls);
  }
  function show(v){
    if(!v){clear();return;}
    if(v.id===current?.id){apply(v.command);return;}
    clear();current=v;
    const picture=v.item.kind==="photo";
    node=document.createElement(picture?"img":v.item.kind==="track"?"audio":"video");
    node.controls=v.mode==="original";node.playsInline=true;node.alt=v.item.title;
    heading.textContent=v.item.title;notice.textContent="";
    format.textContent=picture?"":window.mediaFormat(v);
    position.hidden=picture;
    node.onerror=()=>{notice.textContent=picture?"Foto nicht verfügbar.":"Format oder Stream nicht verfügbar. Probiere „Kompatibel“.";};
    if(picture)node.onload=beat;
    else{
      node.onloadedmetadata=()=>{if(v===current&&v.position>v.base)node.currentTime=(v.position-v.base)/1000;};
      node.onplaying=()=>{notice.textContent="";beat();};node.onpause=beat;
      node.onseeked=()=>{if(v===current&&!closing)beat();};
      node.onended=stop;
      timeline(v,node);
    }
    stage.prepend(node);panel.showModal();
    node.src=prefix+v.id;
    if(!picture&&v.state!=="paused")node.play().catch(()=>{if(v===current&&!node.error)notice.textContent="Zum Starten auf Wiedergabe tippen.";});
    timer=setInterval(beat,3000);
  }
  return {show,clear,stop,id:()=>current?.id};
};
