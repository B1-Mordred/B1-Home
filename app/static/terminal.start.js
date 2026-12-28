"use strict";
window.stationUI=(()=>{
  const $=id=>document.getElementById(id);
  if(location.protocol==="https:"&&navigator.serviceWorker)
    navigator.serviceWorker.register("/terminal.sw.js").catch(()=>{});
  const agent=navigator.userAgent;
  const client=/Android/.test(agent)?"android":/Windows/.test(agent)?"windows":/Linux/.test(agent)?"linux":"web";
  const build=1;
  let lock,requesting=false,active=Date.now(),forced=false,style="normal",lux=Infinity,lastNotice;
  async function keep(){
    if(!navigator.wakeLock||requesting||lock||document.hidden||!$("keep").checked)return;
    requesting=true;
    try{
      lock=await navigator.wakeLock.request("screen");
      lock.addEventListener("release",()=>{lock=null;});
      if(!$("keep").checked||document.hidden)await lock.release();
    }catch{}finally{requesting=false;}
  }
  function light(){
    const hour=new Date().getHours();
    const night=hour<7||hour>=22||style==="quiet"||lux<25;
    const dim=!$("countdown").hasAttribute("data-due")&&!document.querySelector(".b1Player[open]")&&style!=="alarm"&&(forced||($("night").checked&&Date.now()-active>(night?18000:120000)));
    document.body.dataset.dim=dim?(night?"dark":"low"):"off";
  }
  function wake(){
    forced=false;active=Date.now();light();
  }
  for(const name of ["keep","night"]){
    const node=$(name);
    try{node.checked=localStorage.getItem("b1.terminal."+name)!=="off";}catch{}
    node.onchange=()=>{
      try{localStorage.setItem("b1.terminal."+name,node.checked?"on":"off");}catch{}
      wake();
      if($("keep").checked)keep();else lock?.release().catch(()=>{});
    };
  }
  for(const type of ["pointerdown","keydown"])document.addEventListener(type,()=>{wake();keep();});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden){wake();keep();}});
  function apply(result){
    const next=result.operatingMode||"normal";
    if(style!==next||(result.notice&&result.notice!==lastNotice))wake();
    lastNotice=result.notice;
    style=next;
    lux=result.feed?.values.find(x=>x.metric==="lux")?.value??Infinity;
    document.body.dataset.profile=result.profile||"full";
    light();
  }
  function screen(key){
    if(key==="dim"){forced=true;light();return;}
    if(key==="bright"||key==="auto"){
      $("night").checked=key==="auto";$("night").onchange();return;
    }
    if(key==="read"||key==="mute"){
      $("speak").checked=key==="read";$("speak").onchange();return;
    }
    if(key==="options")$("options").open=true;
    const id=({options:"options",work:"goal",room:"roomFeed",reply:"reply"})[key];
    if(id)$(id).scrollIntoView({block:"center"});
  }
  setInterval(()=>{light();keep();},8000);keep();
  return {apply,screen,wake,client,build,health:(status)=>{
    $("health").textContent=[client+" · v"+build,status,lock?"Display aktiv":"Bildschirmsperre des Systems"].join(" · ");
  }};
})();
