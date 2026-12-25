"use strict";
window.consoleUI=(()=>{
  const main=$("main"),core=$("core"),panel=$("desk"),text=$("transcript");
  const flightTime=480;
  const reduce=matchMedia("(prefers-reduced-motion: reduce)");
  const modes={keys:"keyboard",history:"chat",prefs:"settings"};
  let lastView="voice",scopeKey=null,latest="",summary="",pending=0,unread=0;
  let stopped=false,available=false,locked=false,extraInput=false,flight;
  // Use the rendered canvas bounds, including any interrupted flight. A late
  // measurement or a change of voice state can also move the compact ring.
  function glide(before,duration){
    flight?.cancel();
    if(reduce.matches||!before.width||!before.height)return;
    const after=$("wave").getBoundingClientRect();
    if(!after.width||!after.height)return;
    const dx=before.x-after.x+(before.width-after.width)/2;
    const dy=before.y-after.y+(before.height-after.height)/2;
    const sx=before.width/after.width,sy=before.height/after.height;
    if(Math.abs(dx)+Math.abs(dy)<.5&&sx===1&&sy===1)return;
    flight=core.animate([
      {transform:"translate("+dx+"px,"+dy+"px) scale("+sx+","+sy+")"},
      {transform:"none"}
    ],{duration,easing:"cubic-bezier(.22,.72,.24,1)"});
  }
  function phase(follow=true){
    const capturing=recording||extraInput;
    const name=activeCue?"talk":capturing?"hear":!output.paused?"talk":busy||sending?"think":
      stream?"ready":ctx?"waiting":stopped||locked?"off":"idle";
    const labels={hear:"Ich höre zu",talk:"Ich spreche",think:sending&&!busy?"Ich erkenne Sprache …":"Ich denke nach …",
      ready:"Bereit",waiting:"Mikrofon wird geöffnet …",idle:available?"Bereit":"Sprachdienst nicht bereit",
      off:stopped?"Notstopp aktiv":"Sprachzugriff gesperrt"};
    const label=labels[name];
    const value=capturing?"":summary||(main.dataset.view==="voice"?latest:"");
    const moved=main.dataset.view!=="voice"&&($("labPhase").textContent!==label||text.textContent!==value);
    const before=follow&&moved?$("wave").getBoundingClientRect():null;
    main.dataset.phase=name;
    if($("labPhase").textContent!==label)$("labPhase").textContent=$("dockState").textContent=label;
    window.lightRing.phase(name);
    if(text.textContent!==value)text.textContent=value;
    text.hidden=!value;
    text.disabled=!!summary;
    $("listening").hidden=extraInput||!!(value&&!stream)||(!stream&&!available)||sending||busy||name==="talk"||name==="waiting";
    $("send").disabled=busy||sending||recording;
    $("mic").disabled=!!activeCue||!recording&&(locked||(!available&&!stream)||!!(ctx&&!stream)||sending||busy);
    if(before)glide(before,300);
  }
  function caption(value){
    const clean=value.trim().replace(/\s+/g," ");
    latest=clean.length>148?clean.slice(0,147)+"…":clean;
    phase();
  }
  function highlight(id){
    const current=id==="rooms"?"roomView":id==="personal"?"todayView":"work";
    for(const b of $("controls").querySelectorAll("button:not(#mic)")){
      const selected=main.dataset.view==="work"?b.id===current:b.dataset.view===main.dataset.view;
      b.setAttribute("aria-pressed",String(selected));
    }
  }
  function view(next){
    const old=main.dataset.view;
    if(next!=="work"&&panel.open){lastView=next;window.deskReset();return;}
    if(next==="work"&&old!=="work")lastView=old;
    const before=$("wave").getBoundingClientRect();
    main.dataset.view=next;
    const full=next==="voice";
    $("surface").hidden=full;
    $("preferences").hidden=next!=="settings";
    $("chat").hidden=next!=="chat"&&next!=="keyboard";
    $("composer").hidden=next!=="keyboard";
    $("pinLayer").hidden=next==="work"||next==="settings";
    core.disabled=full;
    highlight(panel.dataset.section);
    summary="";
    phase(false);
    window.lightRing.small(!full,flightTime);
    if(old!==next)glide(before,flightTime);
    if(next==="keyboard")$("question").focus({preventScroll:true});
    if(!$("chat").hidden)$("feed").scrollTop=$("feed").scrollHeight;
    if(full&&active&&old!==next&&!$("mic").disabled)$("mic").focus({preventScroll:true});
  }
  reduce.addEventListener("change",()=>{if(reduce.matches)flight?.cancel();});
  function notices(){
    const notice=$("notices");
    notice.hidden=$("work").disabled||(!pending&&!unread);
    notice.querySelector("span").textContent=pending?pending+(pending===1?" Freigabe":" Freigaben"):unread+(unread===1?" Hinweis":" Hinweise");
  }
  function scope(info){
    const key=JSON.stringify([info.project,info.private]);
    if(scopeKey&&scopeKey!==key){
      stop();closeMic();$("wake").checked=false;
      window.deskReset();cleanFeed();$("alerts").textContent="";
    }
    scopeKey=key;
    pending=info.approvals;unread=info.unread;notices();
    $("ceiling").disabled=$("todayView").disabled=!info.desk;
    $("projectLevelLabel").textContent=info.private?"Privat":info.level==null?"Chat":"Stufe "+info.level;
    $("roomView").disabled=!info.cameras;
    $("work").title=info.desk?"Projekte öffnen":"Projekte sind in diesem Modus gesperrt";
    $("roomView").title=info.cameras?"Räume öffnen":"Kameramodul ist nicht aktiv";
  }
  function project(s){
    $("projectLevelLabel").textContent="Stufe "+s.policy.level;
    pending=s.initiative.stopped?0:s.control.orders.filter(r=>r.state==="Prüfen"&&r.spec.cap===2).length;
    unread=s.alerts.filter(r=>!r.seen).length;notices();
  }
  function status(s){
    available=s.voice;locked=s.voiceMode==="locked";stopped=s.stopped;
    $("allStop").dataset.stopped=String(stopped);
    if(stopped&&panel.open&&panel.dataset.section==="dimensions")window.deskReset();
    $("prefsFull").textContent=$("dockFull").textContent;
    phase();
  }
  function session(ok){
    scopeKey=null;latest=summary="";extraInput=false;available=false;locked=stopped=false;
    $("dockToggle").disabled=!ok;
    $("dockTools").hidden=true;$("dockToggle").setAttribute("aria-expanded","false");
    $("voiceOpen").hidden=$("notices").hidden=true;
    $("work").disabled=true;
    $("projectLevelLabel").textContent="–";
    $("network").textContent="Verbinde …";
    $("ceiling").disabled=$("roomView").disabled=$("todayView").disabled=true;
    view("voice");window.lightRing.enable(ok);
  }
  for(const [id,dest] of Object.entries(modes)){
    $(id).onclick=()=>view(main.dataset.view===dest?"voice":dest);
  }
  for(const [id,section] of Object.entries({todayView:"personal",roomView:"rooms",ceiling:"control"})){
    $(id).onclick=()=>panel.open&&panel.dataset.section===section?window.deskReset():window.goWorkspace(section);
  }
  $("prefsFull").onclick=()=>$("dockFull").click();
  document.addEventListener("fullscreenchange",()=>{$("prefsFull").textContent=document.fullscreenElement?"Vollbild beenden":"Vollbild";});
  $("notices").onclick=()=>window.goWorkspace(pending?"controlCenter":"rules",!!pending);
  core.onclick=()=>view("voice");
  text.onclick=()=>view("chat");
  document.addEventListener("keydown",e=>{
    if(!active||e.defaultPrevented||e.isComposing||document.querySelector("dialog:modal"))return;
    if(e.key==="Escape"){
      if(!$("dockTools").hidden)$("dockToggle").click();
      else if(panel.open)window.deskReset();
      else if(main.dataset.view!=="voice")view("voice");
      else if(recording){$("wake").checked=false;closeMic();}
      else if(!$("cancel").hidden)stop();
      return;
    }
    if(e.ctrlKey||e.altKey||e.metaKey||e.target.closest("input,textarea,select,[contenteditable]"))return;
    if(main.dataset.view==="voice"&&e.key.length===1&&e.key!==" "){
      e.preventDefault();view("keyboard");
      const field=$("question");
      field.setRangeText(e.key,field.selectionStart,field.selectionEnd,"end");
    }
  });
  for(const event of ["playing","pause","ended","error"])output.addEventListener(event,phase);
  return {view,session,scope,project,status,highlight,phase,caption,
    extra:on=>{extraInput=on;phase();},
    summary:value=>{summary=value;phase();},
    returnFromWork:()=>view(lastView)};
})();
