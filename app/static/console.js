"use strict";
window.consoleUI=(()=>{
  const main=$("main"),core=$("core"),panel=$("desk"),text=$("transcript");
  const flightTime=480;
  const reduce=matchMedia("(prefers-reduced-motion: reduce)");
  const modes={keys:"keyboard",history:"chat",prefs:"settings"};
  let lastView="voice",scopeKey=null,latest="",summary="",pending=0,unread=0;
  let stopped=false,available=false,locked=false,extraInput=false,flight;
  // The short learning control under the ring doubles as its mode label.
  const modeNames={normal:"Normalmodus",alarm:"Alarmmodus",quiet:"Ruhemodus",
    learning:"",stopped:"Notstopp"};
  let signals={},learning=false,policyEpoch=null;
  // Keep the underlying signals current even while a higher priority mode is visible.
  function operatingMode(){
    const next=stopped?"stopped":signals.alarm?"alarm":learning?"learning":signals.quiet?"quiet":"normal";
    if(main.dataset.operatingMode===next)return;
    main.dataset.operatingMode=next;
    $("operatingMode").textContent=modeNames[next];
    window.lightRing.palette(next);
  }
  function learningState(s){
    const short=s?.system?(s.active?"Lernmodus · ganz B1"+(s.reminder?" · Erinnerung":""):"Lernmodus · hier gesperrt"):
      !s?.active?"":!s.joined?"Lernmodus pausiert":s.reminder?"Lernmodus · Erinnerung":"Lernmodus aktiv";
    const changed=$("learningIndicator").textContent!==short;
    const before=changed&&active?$("wave").getBoundingClientRect():null;
    if(changed)$("learningIndicator").textContent=short;
    $("learningBanner").hidden=!short;
    learning=!!(s?.active&&s.allowed&&(s.joined||s.system)&&scopeKey===JSON.stringify([s.project,false]));
    operatingMode();
    if(before)glide(before,300);
  }
  function projectSignals(data,halted){
    signals=data||{};
    stopped=!!halted;
    if(stopped)learning=false;
    operatingMode();
    notices();
  }
  const reader=$("readAnswer");
  let reading=false,holding=false,readTimer=null;
  function stopReadingClock(){
    clearTimeout(readTimer);readTimer=null;
  }
  function waitForReader(){
    if(!latest||busy||sending||synthesis||!output.paused||window.voiceUI?.processing()||holding)return true;
    const selection=getSelection();
    return !summary&&!text.hidden&&selection&&!selection.isCollapsed&&selection.containsNode(text,true);
  }
  function scheduleExpiry(){
    if(waitForReader()){stopReadingClock();return;}
    // Phase is refreshed periodically. Only a new answer or actual reader
    // interaction should start the reading period over.
    if(readTimer!==null)return;
    const words=latest.match(/\S+/gu)?.length||0;
    readTimer=setTimeout(()=>{
      readTimer=null;
      if(waitForReader())return;
      const before=!text.hidden&&!summary?$("wave").getBoundingClientRect():null;
      latest="";
      phase();
      if(before)glide(before,300);
    },Math.max(10000,Math.ceil(words*1000/3)));
  }
  function sizeCaption(){
    reader.hidden=text.hidden||!!summary||main.dataset.view!=="voice"||text.scrollHeight<=text.clientHeight+1;
  }
  new ResizeObserver(sizeCaption).observe(text);
  // Keep the user's position once they take over from playback or the live stream.
  for(const event of ["wheel","pointerdown","touchstart","keydown","scroll"])
    text.addEventListener(event,()=>{
      if(summary||text.hidden||(event==="scroll"&&!reading))return;
      reading=true;
      if(event==="pointerdown"||event==="touchstart")holding=true;
      stopReadingClock();scheduleExpiry();
    },{passive:true});
  for(const event of ["pointerup","pointercancel","touchend","touchcancel","blur"])
    window.addEventListener(event,()=>{if(holding){holding=false;scheduleExpiry();}});
  document.addEventListener("selectionchange",scheduleExpiry);
  function followSpeech(sentence,start){
    if(reading||reduce.matches||reader.hidden||output.paused||!Number.isFinite(output.duration)||
       !output.duration||!latest.startsWith(sentence,start))return;
    // Piper gives us duration but no word timings. Keep the estimated position
    // inside the middle of the visible lines, including a partial streamed turn.
    const fraction=(start+sentence.length*output.currentTime/output.duration)/latest.length;
    const line=parseFloat(getComputedStyle(text).lineHeight);
    text.scrollTop=Math.round((fraction*text.scrollHeight-text.clientHeight/2)/line)*line;
  }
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
    const capturing=recording||extraInput,processing=sending||!!synthesis||window.voiceUI?.processing();
    const name=activeCue?"talk":capturing?"hear":!output.paused?"talk":busy||processing?"think":
      stream?"ready":ctx?"waiting":stopped||locked?"off":"idle";
    const labels={hear:"Ich höre zu",talk:"Ich spreche",think:synthesis?"Ich bereite den Ton vor …":processing&&!busy?"Ich prüfe die Anfrage …":"Ich denke nach …",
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
    if(!value||summary)reader.hidden=true;
    $("listening").hidden=extraInput||!!(value&&!stream)||(!stream&&!available)||processing||busy||name==="talk"||name==="waiting";
    $("send").disabled=busy||processing||capturing;
    $("mic").disabled=!!activeCue||!recording&&(locked||(!available&&!stream)||!!(ctx&&!stream)||processing||busy);
    scheduleExpiry();
    if(before)glide(before,300);
  }
  function caption(value,append=false,spoken=false){
    stopReadingClock();
    if(!append)reading=holding=false;
    latest=value;
    phase();
    if(text.hidden||summary)return;
    sizeCaption();
    if(!append)text.scrollTop=0;
    else if(!reading&&!reduce.matches&&!spoken)text.scrollTop=text.scrollHeight;
  }
  function highlight(id){
    const current=id==="rooms"?"roomView":id==="personal"?"todayView":"work";
    for(const b of $("controls").querySelectorAll("button:not(#mic)")){
      const selected=main.dataset.view==="work"?b.id===current:b.dataset.view===main.dataset.view;
      b.setAttribute("aria-pressed",String(selected));
    }
  }
  // Move the one live canvas with its consent label. No second animation or audio path.
  function seat(before=$("wave").getBoundingClientRect()){
    const current=main.dataset.view;
    const dest=current==="work"&&panel.open&&panel.dataset.section==="overview"?$("projectSeat"):
      current==="settings"&&$("characterPanel").open&&!$("characterPanel").hidden&&!$("characterEditor").hidden?$("tempoSeat"):$("presence");
    if(core.parentNode!==dest){
      dest.prepend(core,$("learningBanner"));
      if(before)glide(before,flightTime);
    }
    window.lightRing.small(current!=="voice"&&dest===$("presence"),flightTime);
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
    seat(null);
    window.lightRing.chat($("chatRing"));
    if(old!==next)glide(before,flightTime);
    if(next==="keyboard")$("question").focus({preventScroll:true});
    if(!$("chat").hidden){
      const feed=$("feed"),last=feed.querySelector("article:last-of-type");
      feed.scrollTop=feed.scrollHeight;
      if(last&&last.getBoundingClientRect().height>feed.clientHeight)
        feed.scrollTop+=last.getBoundingClientRect().top-feed.getBoundingClientRect().top-8;
    }
    if(full&&active&&old!==next&&!$("mic").disabled)$("mic").focus({preventScroll:true});
  }
  reduce.addEventListener("change",()=>{if(reduce.matches)flight?.cancel();});
  function notices(){
    const notice=$("notices");
    notice.hidden=$("work").disabled||(!pending&&!unread&&!signals.alarm);
    notice.querySelector("span").textContent=pending?pending+(pending===1?" Freigabe":" Freigaben"):
      signals.alarm?"Raumhinweis":unread+(unread===1?" Hinweis":" Hinweise");
  }
  function scope(info){
    const key=JSON.stringify([info.project,info.private]);
    if(scopeKey&&scopeKey!==key){
      signals={};learning=false;operatingMode();
      stop();closeMic();$("wake").checked=false;
      window.deskReset();cleanFeed();$("alerts").textContent="";
    }
    scopeKey=key;
    policyEpoch=info.policyEpoch;
    pending=info.approvals;unread=info.unread;notices();
    $("ceiling").disabled=$("todayView").disabled=!info.desk;
    $("projectLevelLabel").textContent=info.private?"Privat":info.level==null?"Chat":"Projektstufe "+info.level;
    $("roomView").disabled=!info.desk;
    $("work").title=info.desk?"Projekte öffnen":"Projekte sind in diesem Modus gesperrt";
    $("roomView").title="Räume öffnen";
  }
  function project(s){
    if(scopeKey!==JSON.stringify([s.project,false]))return;
    if(s.policy.epoch!==policyEpoch){
      policyEpoch=s.policy.epoch;
      window.dialogLearning?.reset();
      refresh();
    }
    $("projectLevelLabel").textContent="Projektstufe "+s.policy.level;
    pending=s.initiative.stopped?0:s.control.orders.filter(r=>r.state==="Prüfen"&&r.spec.cap===2).length;
    unread=s.totals.unread;
    projectSignals(s.consoleSignals,s.initiative.stopped);
  }
  function status(s){
    available=s.voice;locked=s.voiceMode==="locked";
    projectSignals(s.consoleSignals,s.stopped);
    $("allStop").dataset.stopped=String(stopped);
    if(stopped&&panel.open&&["dimensions","partner","rooms"].includes(panel.dataset.section))window.deskReset();
    $("prefsFull").textContent=$("dockFull").textContent;
    phase();
  }
  function session(ok){
    stopReadingClock();reading=holding=false;
    scopeKey=null;latest=summary="";extraInput=false;available=false;locked=stopped=false;
    policyEpoch=null;signals={};learning=false;operatingMode();
    $("dockToggle").disabled=!ok;
    $("dockTools").hidden=true;$("dockToggle").setAttribute("aria-expanded","false");
    $("voiceOpen").hidden=$("notices").hidden=true;
    $("work").disabled=true;
    $("projectLevelLabel").textContent="–";
    $("network").textContent="Verbinde …";
    $("ceiling").disabled=$("roomView").disabled=$("todayView").disabled=true;
    view("voice");window.lightRing.enable(ok);
  }
  function navigate(dest){
    if(panel.open)return window.closeDesk(()=>view(dest));
    view(dest);
  }
  for(const [id,dest] of Object.entries(modes)){
    $(id).onclick=()=>navigate(main.dataset.view===dest?"voice":dest);
  }
  for(const [id,section] of Object.entries({todayView:"personal",roomView:"rooms",ceiling:"control"})){
    $(id).onclick=()=>panel.open&&panel.dataset.section===section?window.closeDesk():window.goWorkspace(section);
  }
  $("prefsFull").onclick=()=>$("dockFull").click();
  document.addEventListener("fullscreenchange",()=>{$("prefsFull").textContent=document.fullscreenElement?"Vollbild beenden":"Vollbild";});
  $("notices").onclick=()=>window.goWorkspace(pending?"controlCenter":"rules",!!pending);
  core.onclick=()=>navigate("voice");
  reader.onclick=()=>{view("chat");$("feed").focus({preventScroll:true});};
  document.addEventListener("keydown",e=>{
    if(!active||e.defaultPrevented||e.isComposing||document.querySelector("dialog:modal"))return;
    if(e.key==="Escape"){
      if(!$("dockTools").hidden)$("dockToggle").click();
      else if(panel.open){e.preventDefault();window.closeDesk();}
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
  return {view,seat,session,scope,project,status,learningState,highlight,phase,caption,followSpeech,
    extra:on=>{extraInput=on;phase();},
    summary:value=>{summary=value;phase();},
    returnFromWork:()=>view(lastView)};
})();
