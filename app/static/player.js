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
  bar.append(heading,exit);panel.append(bar,format,notice);document.body.append(panel);
  let current=null,node=null,timer,ack="",busy=false,pending=false,closing=false;
  function clear(){
    clearInterval(timer);current=null;
    if(node){
      node.onended=node.onpause=node.onplaying=node.onerror=node.onload=node.onseeked=node.onloadedmetadata=null;
      node.pause?.();node.removeAttribute("src");node.load?.();node.remove();
    }
    node=null;ack="";closing=false;pending=false;panel.close();
    heading.textContent=format.textContent=notice.textContent="";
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
    if(!command?.serial||command.serial===ack||!node||!node.play)return;
    ack=command.serial;
    if(command.cmd==="pause")node.pause();
    if(command.cmd==="play")node.play().catch(()=>{notice.textContent="Wiedergabe am Gerät starten.";});
    if(command.cmd==="seek")node.currentTime=command.position/1000;
    beat();
  }
  function stop(){
    if(current){closing=true;node?.pause?.();beat();}
  }
  exit.onclick=stop;
  panel.oncancel=e=>{e.preventDefault();stop();};
  function show(v){
    if(!v){clear();return;}
    if(v.id===current?.id){apply(v.command);return;}
    clear();current=v;
    const picture=v.item.kind==="photo";
    node=document.createElement(picture?"img":v.item.kind==="track"?"audio":"video");
    node.controls=true;node.playsInline=true;node.alt=v.item.title;
    heading.textContent=v.item.title;notice.textContent="";
    format.textContent=picture?"":window.mediaFormat(v);
    node.onerror=()=>{notice.textContent="Format oder Stream nicht verfügbar. Probiere „Kompatibel“.";};
    if(picture)node.onload=beat;
    else{
      node.onloadedmetadata=()=>{if(v===current&&v.position>v.base)node.currentTime=(v.position-v.base)/1000;};
      node.onplaying=()=>{notice.textContent="";beat();};node.onpause=beat;
      node.onseeked=()=>{if(v===current&&!closing)beat();};
      node.onended=stop;
    }
    panel.insertBefore(node,notice);panel.showModal();
    node.src=prefix+v.id;
    if(!picture&&v.state!=="paused")node.play().catch(()=>{if(v===current&&!node.error)notice.textContent="Zum Starten auf Wiedergabe tippen.";});
    timer=setInterval(beat,3000);
  }
  return {show,clear,stop,id:()=>current?.id};
};
