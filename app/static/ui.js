"use strict";
const $ = id => document.getElementById(id);
let pasted=false;
let active=false, busy=false, req=null, output=new Audio(), playback=Promise.resolve(), generation=0;
let stream=null,ctx=null,manual=false,recording=false,frames=[],silence=0,pauseFrames=0,voiced=false;
let voiceSerial=null,followToken="",manualReply="",outputId=null;
let sending=false,waking=false,queue=[],epoch=0,entries=[],announced=new Set();

function viewState(node,text,state=""){
  node.dataset.state=state;
  node.setAttribute("role",state==="error"?"alert":"status");
  node.textContent=text;
}
function error(e) { if(e.name!=="AbortError") $("alerts").textContent=e.message; }
// A view of this tab's confirmed access. Never infer a role from the KI level.
const userMenu=(()=>{
  const root=$("account"),toggle=$("accountToggle"),panel=$("accountPanel");
  let expires=0;
  function close(focus=false){
    if(panel.hidden)return;
    panel.hidden=true;
    toggle.setAttribute("aria-expanded","false");
    if(focus)toggle.focus({preventScroll:true});
  }
  function clock(seconds){
    if(expires&&Number.isInteger(seconds))expires=Math.min(expires,Date.now()+seconds*1000);
    if(panel.hidden||!expires)return;
    const remaining=Math.max(0,Math.ceil((expires-Date.now())/1000));
    $("accountTime").textContent=[Math.floor(remaining/3600),Math.floor(remaining/60)%60,remaining%60]
      .map(n=>String(n).padStart(2,"0")).join(":");
  }
  function access(seconds=0,personal=false,profileName=""){
    const admin=seconds>0;
    const role=admin?"Administrator":"Benutzer";
    toggle.toggleAttribute("data-admin",admin);
    toggle.setAttribute("aria-label","Benutzerkonto · "+role);
    $("accountRole").textContent=role;
    $("accountSource").textContent=personal?"Angemeldet als":"Angemeldet mit";
    $("accountName").textContent=personal?(profileName||"Persönliche Admin-PIN"):
      admin?"B1-Anmeldecode":"Browserzugang";
    $("accountAccess").textContent=personal?"Administrator · Stufe 4":admin?"Systemadministrator":"Standardzugang";
    if(document.activeElement===$("accountLock")&&!admin)toggle.focus();
    $("accountLock").hidden=$("accountTimeRow").hidden=!admin;
    expires=admin?Date.now()+seconds*1000:0;
    $("accountTime").textContent="";
    clock();
  }
  function level(value){
    $("accountLevelRow").hidden=!Number.isInteger(value);
    $("accountLevel").textContent=Number.isInteger(value)?String(value):"";
  }
  function session(ok){
    close();
    root.hidden=!ok;
    level(null);
    if(ok)access();
  }
  toggle.onclick=()=>{
    if(!panel.hidden)return close();
    if(!$("dockTools").hidden)$("dockToggle").click();
    panel.hidden=false;
    toggle.setAttribute("aria-expanded","true");
    clock();
  };
  for(const event of ["pointerdown","focusin"])document.addEventListener(event,e=>{
    if(!panel.hidden&&!root.contains(e.target))close();
  });
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape"&&!panel.hidden){e.preventDefault();close(true);}
  });
  window.addEventListener("pagehide",()=>close());
  $("accountLock").onclick=()=>{close(true);deviceAccess.lock().catch(error);};
  return {session,access,clock,level};
})();
// Per document only. Neither browser storage nor cookie resumption conveys
// device administration. Background chat, speech and terminal requests never
// receive the confirmation of the person using this tab.
const deviceAccess=(()=>{
  let proof="",project="",system=false,personal=false,timer,login=0;
  const credential=()=>personal?"Eigene Admin-PIN oder B1-Anmeldecode":"Lokaler Anmeldecode";
  const display=()=>{
    for(const caption of document.querySelectorAll("[data-local-confirm]")){
      caption.textContent=credential();
      const field=caption.nextElementSibling;
      if(field?.type==="password")field.value="";
    }
    const name=system?"Systemadministrator":"Adminzugang";
    $("reset").textContent=personal?"+ Neues Gespräch · Adminzugang endet":"+ Neues Gespräch";
    $("manageAdminLock").hidden=!proof;
    $("manageAdminLock").textContent=system?"Systemadministrator · Sperren":"Adminzugang beenden";
    $("manageOpen").toggleAttribute("data-admin",!!proof);
    $("manageOpen").title=proof?name+" · Verwaltung und Sperren":"Verwaltung";
  };
  const clear=(invalidate=false,fromStatus=false)=>{
    const wasOpen=!!proof;
    if(system)window.dialogLearning?.adminEnded();
    clearTimeout(timer);
    proof=project="";
    system=personal=false;
    userMenu.access();
    $("deviceAdminPin").value=$("systemCode").value="";
    display();
    if(wasOpen){
      statusRevision++;
      window.releaseAdminCopies?.();
      if(invalidate){
        const dialog=$("confirm");
        if(dialog.open&&dialog.hasAttribute("data-admin-confirm")){
          dialog.close("no");
          $("extraCode").value="";
          $("preview").textContent="";
          $("stepUp").hidden=true;
          $("alerts").textContent="Adminzugang beendet. Bitte die Vorschau erneut öffnen.";
        }
        window.voiceUI?.adminEnded();
        window.onDeviceAccessLost?.(fromStatus);
      }
    }
  };
  function accept(grant){
    if(!active||!grant||!grant.project||grant.project!==settingsProject||!Number.isInteger(grant.seconds)||
       grant.seconds<1||grant.seconds>(grant.system===true&&!grant.personal?43200:900)||
       !/^[a-f0-9]{64}$/.test(grant.proof))throw new Error("Adminzugang erneut prüfen.");
    clear();
    statusRevision++;
    project=grant.project;
    login++;
    proof=grant.proof;
    system=grant.system===true;
    personal=grant.personal===true;
    userMenu.access(grant.seconds,personal,grant.profileName);
    display();
    timer=setTimeout(()=>{clear(true);refresh();},grant.seconds*1000);
  }
  function status(state){
    if(proof&&(!state?.active||state.project!==project||!!state.system!==system||!!state.personal!==personal))clear(true,true);
    else if(proof)userMenu.clock(state.seconds);
  }
  function scope(p){
    if(proof&&p!==project)clear(true);
  }
  function forRequest(path,body){
    return proof&&project===settingsProject&&
      (/^(status|desk|rooms|cinema)([?]|$)/.test(path)||/^cinema[/]art[/][a-zA-Z0-9_-]+[/][a-zA-Z0-9_-]+$/.test(path)||
       system&&!personal&&path==="reset"||
       system&&!personal&&path==="knowledge"&&body?.action==="settings"&&!body.private||
       system&&path==="knowledge"&&["add","forget","wipe","forgetSkill","pause","rollback","resume","confirm"].includes(body?.action)||
       system&&path==="speakers"&&["list","speechLevel","speechReset","speechRoom","inbox","collect",
         "direct","personalCode","stations","join","legacy","remove","update","arm","remember",
         "benchmark","speechCompare","begin","save"].includes(body?.action))?proof:"";
  }
  function controlHint(target,cap=4,minimum=0){
    if(cap<minimum)return "Gerätegrenze "+cap+". Zum Bedienen ist mindestens Stufe "+minimum+" nötig.";
    if(proof)return "Zuordnung und Verbindung des Geräts prüfen.";
    return "„Adminzugang“ öffnen oder diesen Browser für "+target+" freigeben.";
  }
  async function lock(){
    const held=proof;
    clear(true);
    try{
      if(held)await api("personal",{action:"endDevices"},undefined,{"X-B1-Devices":held});
    }finally{refresh();}
  }
  window.addEventListener("pagehide",()=>{
    const held=proof;
    clear(true);
    // Best effort only. The server independently checks expiry and identity.
    if(held)fetch("/api/personal",{method:"POST",keepalive:true,cache:"no-store",redirect:"error",
      headers:{"X-B1-Devices":held,"Content-Type":"application/json"},
      body:JSON.stringify({action:"endDevices"})}).catch(()=>{});
  });
  $("manageAdminLock").onclick=()=>lock().catch(error);
  return {accept,clear,status,scope,lock,forRequest,controlHint,credential,generation:()=>login,
    active:()=>!!proof,system:()=>system,personal:()=>personal};
})();
async function api(path, body, signal, headers={}) {
  const session=noteSession;
  const proof=deviceAccess.forRequest(path,body);
  if(proof)headers={...headers,"X-B1-Devices":proof};
  const args={signal,cache:"no-store",headers};
  if(headers["X-B1-Devices"]||path==="login"||path==="personal")args.redirect="error";
  if(body!==undefined) {
    args.method="POST";
    if(body instanceof Int16Array) args.body=body;
    else {args.body=JSON.stringify(body);args.headers={...headers,"Content-Type":"application/json"};}
  }
  const confirming=path==="notes"&&!!body?.confirm||
    (path==="knowledge"||path==="desk")&&body?.action==="confirm";
  let r;
  try{
    r=await fetch("/api/"+path,args);
    if(confirming){
      // The response body can be cut off after the HTTP headers arrived.
      if(r.status>=500)throw new Error();
      if(r.ok)await r.clone().json();
    }
  }catch(e){
    if(signal?.aborted)throw e;
    if(confirming)throw Object.assign(new Error("Speicherstatus unklar. Bitte aktualisieren und den Stand prüfen, bevor du die Aktion erneut bestätigst."),
      {reason:"confirmationUnknown"});
    throw Object.assign(new Error("Verbindung zu B1 unterbrochen. Bitte Verbindung prüfen."),{reason:"connectionLost"});
  }
  if(!r.ok) {
    if(r.status===401&&active&&session===noteSession&&!signal?.aborted){
      signed(false);
      if(path!=="logout")resumeBrowser();
    }
    const msg=await r.json().catch(()=>({}));
    const problem=new Error(msg.error?.message || "Lokaler Dienst nicht erreichbar.");
    problem.reason=msg.error?.reason;
    throw problem;
  }
  return r;
}
let pendingBrowser, resuming, signingIn=false, audioReady=false, wakePhrase="Hey Jarvis",noteSession=0;
function wakeBufferLimit(){return wakePhrase.toLowerCase()==="hey jarvis"?10:150;}
const connectHint="Eigenen Browser einmal am B1 für 30 Tage freigeben.";
function cancelResume(){
  clearTimeout(pendingBrowser);
  resuming?.abort();
  resuming=null;
}
async function resumeBrowser(checkSession=false){
  if(active||signingIn)return;
  cancelResume();
  resuming=new AbortController();
  const {signal}=resuming;
  try{
    if(checkSession){
      try{
        await api("status",undefined,signal);
        if(!signal.aborted)signed(true);
        return;
      }catch{if(signal.aborted)return;}
    }
    const data=await (await api("browser",{action:"resume"},signal)).json();
    if(signal.aborted)return;
    if(data.waiting&&!data.ok)pendingBrowser=setTimeout(()=>resumeBrowser(),1800);
    else signed(!!data.ok);
  }catch{if(!signal.aborted)signed(false);}
}
$("connectBrowser").onclick=async()=>{
  if(active||signingIn)return;
  cancelResume();
  const session=noteSession;
  $("connectBrowser").disabled=true;
  try{
    const data=await (await api("browser",{action:"request"})).json();
    if(session!==noteSession||signingIn)return;
    $("connectInfo").textContent="Am B1 ./b1 trust ausführen und nur die Anzeige "+data.label+" bestätigen. Gültig für zwei Minuten.";
    clearTimeout(pendingBrowser);
    await resumeBrowser();
  }catch(e){$("connectInfo").textContent=e.message;$("connectBrowser").disabled=false;}
};
function signed(ok,grant) {
  noteSession++;
  noteSync=noteCheckAt=0;
  noteRetry=false;
  announced.clear();
  vacuumNotice(null);
  noteRecovery=null;
  noteMessage("");
  if(!ok&&active)window.clearSearchOptions?.();
  cancelResume();
  $("connectBrowser").disabled=false;
  $("connectInfo").textContent=connectHint;
  audioReady=false;
  active=ok;
  userMenu.session(ok);
  window.management?.session(ok);
  if(!ok){deviceAccess.clear();window.cinemaUI?.reset();window.deviceNoticeUI?.(null);}
  if(!ok){settingsProject=null;settingRequest++;window.dialogLearning?.reset();}
  $("main").hidden=$("logout").hidden=!ok;
  if(!ok)$("allStop").hidden=true;
  $("gate").hidden=ok;
  window.consoleUI.session(ok);
  if(ok){
    if(grant?.system===true){
      settingsProject=grant.project;
      deviceAccess.accept(grant);
    }
    refresh(); notes();
  }
  else { $("characterPanel").open=false;window.pinScope?.(null);window.voiceUI?.reset();window.deskReset?.();clearLibrary();stop(); closeMic(); $("wake").checked=false;cleanFeed();
    $("welcome").hidden=false; $("entries").replaceChildren(); entries=[]; $("question").value=""; $("notes").reset(); $("alerts").textContent=""; }
}
$("login").onsubmit=async e=>{
  e.preventDefault();
  if(active||signingIn)return;
  cancelResume();
  signingIn=true;
  $("connectBrowser").disabled=true;
  try{
    const res=await (await api("login",{code:$("code").value.trim()})).json();
    $("autherror").textContent="";signed(true,res.deviceAdmin);
  }
  catch(err){$("autherror").textContent=err.message;}
  finally {signingIn=false;$("connectBrowser").disabled=false;$("code").value="";}
};
$("logout").onclick=$("accountLogout").onclick=async()=>{
  if(!active||$("logout").disabled)return;
  $("logout").disabled=$("accountLogout").disabled=true;
  stop();
  try{await api("logout",{});signed(false);}
  catch(e){error(e);}
  finally{$("logout").disabled=$("accountLogout").disabled=false;}
};
$("reset").onclick=async()=>{
  const session=noteSession,login=deviceAccess.generation(),project=settingsProject;
  const personal=deviceAccess.personal();
  const current=()=>active&&session===noteSession&&login===deviceAccess.generation()&&project===settingsProject;
  stop();
  try{
    await api("reset",{});
    if(!current())return;
    if(personal&&deviceAccess.personal())deviceAccess.clear(true);
    window.clearSearchOptions?.();
    cleanFeed();
    $("alerts").textContent=personal?"Persönlicher Adminzugang beendet. Unter Verwaltung → Adminzugang erneut bestätigen.":"";
    refresh();
  }catch(e){if(current())error(e);}
};

function showModelSupply(info){
  const states={missing:"fehlt",invalid:"Dateisatz ungültig",failed:"Bereitstellung fehlgeschlagen",
    unavailable:"nicht verfügbar"};
  const models=info?.models||{};
  const warnings=Object.entries(models).filter(([,v])=>states[v]).map(([k,v])=>k+" "+states[v]);
  const lines=[];
  if(warnings.length){
    lines.push("Modellwarnung · "+warnings.join(" · "));
    if(models["Cohere-Dienst"]==="unavailable"&&models.Whisper==="ready")
      lines.push("Whisper bleibt als lokale Reserve verfügbar.");
    if(Object.values(models).includes("missing"))lines.push({
      offline:"Offline. Lokale Dateien im Importverzeichnis bereitstellen.",
      local:"Lokale Dateien bereitstellen oder Originalquellen einmalig mit ./b1 model-sources allow freigeben.",
      allowed:"Originalquellen freigegeben. Speicherplatz und Erreichbarkeit prüfen."
    }[info.access]);
    if(models["Cohere-Dienst"]==="unavailable")lines.push("Cohere-Image und Modellordner prüfen.");
    lines.push("Danach das bisherige Startprofil erneut aufrufen.");
  }
  $("modelWarning").textContent=lines.join(" ");
  $("modelWarning").hidden=!warnings.length;
  $("aiSupply").hidden=!info?.checked;
  $("aiSupply").textContent=info?.checked?["Dateiprüfung vom "+new Date(info.checked*1000).toLocaleString("de-DE"),
    warnings.length?lines.join(" "):"Alle geprüften Modellgruppen sind bereit."].join(" · "):"";
}

let statusRevision=0;
const statusReads=new Set();
let savingLearningGrant=false;
async function saveLearningGrant(data,valid){
  // A poll without the new browser cookie would detach the freshly saved grant.
  savingLearningGrant=true;
  statusRevision++;
  try{
    await Promise.allSettled(statusReads);
    if(!valid())return null;
    return await api("desk",data);
  }finally{savingLearningGrant=false;}
}
async function refresh(){
  if(!active||savingLearningGrant||settingsWrite)return;
  const turn=++statusRevision;
  const pending=api("status");
  statusReads.add(pending);
  try {
    const revision=window.dialogLearning?.revision();
    const s=await (await pending).json();
    if(!active||turn!==statusRevision)return;
    if(s.cpuModel){
      $("cpuModel").textContent=s.cpuModel+" · CPU";
      $("mode").querySelector('[value="fast"]').textContent="Kurz · "+s.cpuModel;
    }
    for(const id of ["fast","hermes","quality","voice","search"]){
      $(id).classList.toggle("live",!!s[id]);$(id).parentNode.title=s[id]?"Bereit":"Nicht bereit";
    }
    for(const node of document.querySelectorAll("[data-product]")){
      if(s.product&&node.textContent!==s.product)node.textContent=s.product;
    }
    // Losing the system role clears learning details and invalidates outstanding reads.
    // Apply this same unprivileged status only if it was current before that change.
    const learningCurrent=revision===window.dialogLearning?.revision();
    deviceAccess.status(s.deviceAdmin);
    const learningRevision=learningCurrent&&!s.dialogLearning?.master?.canManage?
      window.dialogLearning?.revision():revision;
    window.cinemaUI?.update(s.cinema);
    window.deviceNoticeUI?.(s.newDevices);
    if(s.memory&&!settingsWrite)showMode(s.memory,true);
    if(s.dialogLearning)s.dialogLearning.voiceBrowser=s.voiceBrowser;
    window.dialogLearning?.status(s.dialogLearning,learningRevision);
    showModelSupply(s.modelSupply);
    $("allStop").hidden=!s.stopAvailable;
    $("allStop").textContent=s.stopped?"Stopp aktiv":"Notstopp";
    wakePhrase=s.wakePhrase||"Hey Jarvis";
    $("wakeLabel").textContent="„"+wakePhrase+"“ aktivieren";
    $("characterPanel").hidden=!!s.remote||!!s.memory?.private;
    if($("characterPanel").hidden)$("characterPanel").open=false;
    window.voiceUI?.status(s);
    if(!settingsWrite)window.management?.update(s);
    $("network").textContent=s.remote?"Externe Analyse":"Lokal auf B1";
    $("searchState").textContent=s.webEnabled?(s.search?"Öffentlich":"Nicht bereit"):"Aus";
    $("network").classList.toggle("remote",s.remote);
    $("engine").textContent=s.remote?"Externer Hub":s.gpuWaiting?"Wartet auf GPU":s.textAnalysis?"Textanalyse ohne Agent":"Qwen4 · Strata";
    const p=s.progress, label={cpu:"Basis bereit",agent:"Hermes wird eingerichtet",embeddings:"Vektormodell wird eingerichtet",voice:"Sprachmodelle",gpu:"Qwen4 wird vorbereitet",ready:"Installation abgeschlossen",error:"Einrichtung prüfen",degraded:"Teilbetrieb · ./b1 doctor"};
    $("step").textContent=label[p.stage] || "Kurzchat";
    const services={router:"Modellrouter",voice:"Sprachdienst",hermes:"Hermes",search:"Suchdienst"};
    const states={offline:"nicht erreichbar",retry:"Verbindung erneut geprüft, weiter offline",restored:"wieder bereit"};
    const notices=Object.entries(s.services||{}).filter(([k,v])=>services[k]&&states[v]).map(([k,v])=>services[k]+" "+states[v]);
    if(notices.length)$("step").textContent+=" · "+notices.join(" · ");
    $("progress").hidden=!p.total || p.done>=p.total;
    $("progress").value=p.total?p.done/p.total:0;
    $("storage").textContent=[p.free?Math.round(p.free/1e9)+" GB frei":"",p.vram?p.vram+" MiB VRAM":"",p.files?p.files+" Dateien geprüft":"",p.gpu?"GPU geprüft":"",s.fast?"Kurzchat bereit":"Kurzchat aus"].filter(Boolean).join(" · ");
    $("wake").disabled=$("speak").disabled=!s.voice&&!stream;
    if(s.voiceMode==="locked")$("wake").disabled=true;
    window.consoleUI.status(s);
    defaultsForVoice(s);
    vacuumNotice(s);
    return s.cinema;
  }catch(e){if(active&&turn===statusRevision)error(e);}
  finally{statusReads.delete(pending);}
}
$("mode").onchange=()=>{
  $("question").placeholder=$("mode").value==="web"?"Öffentliche Suche · keine privaten Daten eingeben":"Nachricht oder /web Suchbegriff …";
};
function followingFeed(){
  const feed=$("feed");
  return feed.scrollHeight-feed.clientHeight-feed.scrollTop<=8;
}
function renderSources(parent,rows){
  const follow=followingFeed();
  const list=document.createElement("ol");
  list.className="sources";
  for(const row of rows){
    const u=new URL(row.url);
    if(u.protocol!=="https:"||u.port||u.username||u.password)continue;
    const item=document.createElement("li"),link=document.createElement("a"),quote=document.createElement("p");
    link.href=u.href;link.rel="noopener noreferrer";link.target="_blank";link.referrerPolicy="no-referrer";
    link.textContent=u.hostname;
    const title=document.createElement("strong");title.textContent=row.title;
    quote.textContent="„"+row.excerpt+"“";
    item.append(link,title,quote);
    if(row.freshness)item.append(element("small","Stand "+(row.asOf?row.asOf+" · ":"")+row.freshness+
      (row.duplicate?" · gleiche Website oder gleicher Text":"")+(row.origin?" · "+row.origin:"")));
    if(row.crosscheck)item.append(element("small",row.crosscheck));
    list.append(item);
  }
  parent.append(list);if(follow)$("feed").scrollTop=$("feed").scrollHeight;
}
function searchConversation(open){
  const field=$("chatTerm");
  $("chatSearch").hidden=!open;
  $("searchChat").setAttribute("aria-expanded",String(open));
  $("searchChat").textContent=open?"Suche schließen":"Suchen";
  if(open)field.focus();
  else field.value="";
  field.oninput();
}
$("searchChat").onclick=()=>searchConversation($("chatSearch").hidden);
function filterConversation(entries=$("feed").querySelectorAll("article")){
  const term=$("chatTerm").value.trim().toLocaleLowerCase("de");
  for(const entry of entries){
    entry.hidden=!!term&&!entry.textContent.toLocaleLowerCase("de").includes(term);
  }
  $("chatHits").textContent=term?$("feed").querySelectorAll("article:not([hidden])").length+" Treffer":"";
}
// Only re-read changed answers while the stream appends text, sources or controls.
const chatUpdates=new MutationObserver(changes=>{
  const entries=new Set();
  for(const {target} of changes){
    const entry=(target.nodeType===Node.TEXT_NODE?target.parentElement:target)?.closest("article");
    if(!entry)return filterConversation();
    entries.add(entry);
  }
  filterConversation(entries);
});
$("chatTerm").oninput=()=>{
  chatUpdates.disconnect();
  if(!$("chatSearch").hidden&&$("chatTerm").value.trim())
    chatUpdates.observe($("feed"),{childList:true,subtree:true,characterData:true});
  filterConversation();
};
$("chatTerm").onkeydown=e=>{
  if(e.key==="Escape"){e.stopPropagation();e.preventDefault();searchConversation(false);$("searchChat").focus();}
};
function bubble(user,label,text){
  $("welcome").hidden=true;
  const a=document.createElement("article"),p=document.createElement("p"),tag=document.createElement("small");
  tag.textContent=label;p.textContent=text;
  const clock=element("time",new Date().toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"}));
  if(user){a.className="user";tag.textContent="Du";}
  else{
    const ring=$("chatRing")||element("canvas");
    ring.id="chatRing";ring.width=ring.height=130;ring.setAttribute("aria-hidden","true");a.append(ring);
    window.lightRing.chat(ring);
  }
  a.append(tag,clock);
  a.append(p);$("feed").append(a);
  $("feed").scrollTop=$("feed").scrollHeight;
  if(text)window.consoleUI.caption(text);
  return [tag,p];
}
let finishSound=null, activeCue=null, synthesis=null;
function stopCue(){
  if(activeCue){
    activeCue.cancelled=true;
    activeCue.player?.pause();
    activeCue.finish?.();
  }
}
function clearSound(){
  output.ontimeupdate=output.onplaying=output.onended=output.onerror=null;
  finishSound=outputId=null;
}
function stop(){
  window.voiceUI?.cancelPending();
  stopCue();
  generation++;req?.abort();synthesis?.abort();synthesis=null;output.pause();finishSound?.();clearSound();
  playback=Promise.resolve();$("cancel").hidden=true;window.consoleUI.phase();
}
function interruptOutput(id){
  if(id&&id===outputId){output.pause();finishSound?.();}
}
let speechEpoch=0;
function stopReading(){
  speechEpoch++;
  stopCue();
  synthesis?.abort();
  output.pause();
  finishSound?.();
}
function readingEnabled(){
  if(!$("speak").checked)return false;
  if(voiceSetting("speak"))return true;
  $("speak").checked=false;
  stopReading();
  return false;
}
function vacuumNotice(status){
  const project=settingsProject;
  const faults=project&&project===status?.memory?.project&&!status?.stopped&&!status?.remote?
    status.vacuumFaults||[]:[];
  const label=f=>f.kind==="robot"?"Der Saugroboter meldet eine Störung.":
    f.kind==="dock"?"Die Station des Saugroboters meldet eine Störung.":"";
  const message=[...new Set(faults.map(label))].join(" ");
  $("vacFault").textContent=message;
  $("vacFault").hidden=!message;
  if(!message||!status.voice||status.voiceMode==="locked")return;
  const pending=faults.filter(f=>label(f)&&f.speak&&!announced.has("vac/"+f.id));
  if(!pending.length)return;
  const free=()=>active&&project===settingsProject&&!settingsWrite&&!document.hidden&&
    !busy&&!recording&&!sending&&!waking&&!window.voiceUI?.processing()&&output.paused&&
    !document.querySelector("dialog:modal")&&readingEnabled();
  if(synthesis||!free())return;
  for(const message of new Set(pending.map(label))){
    const ids=new Set(pending.filter(f=>label(f)===message).map(f=>f.id));
    for(const id of ids)announced.add("vac/"+id);
    const verify=async()=>{
      if(!free())return false;
      try{
        const data=await (await api("status?vacuum=notices")).json();
        return data.some(f=>ids.has(f.id)&&f.speak&&label(f)===message)&&free();
      }catch{return false;}
    };
    say(message,null,"0",$("output").value,"",0,null,null,0,verify);
  }
}
function say(sentence,serial=null,slot="0",sink=$("output").value,ticket="",start=0,measure=null,trace=null,index=0,verify=null){
  if(!readingEnabled()||!sentence.trim())return;
  const mark=generation,epoch=speechEpoch;
  playback=playback.then(async()=>{
    if(verify&&!await verify())return;
    if(mark!==generation||epoch!==speechEpoch||!readingEnabled())return;
    const request=synthesis=new AbortController();
    $("cancel").hidden=false;window.consoleUI.phase();
    let url,ready=0,audible=0,ended=false,serverMs=null;
    const began=performance.now();
    try {
      const headers=serial?{"X-B1-Voice":serial,"X-B1-Slot":slot}:{};
      if(trace)headers["X-B1-Trace"]=trace;
      const r=await api("audio/tts",{text:sentence},request.signal,headers);
      if(r.headers.has("X-B1-Synthesis-Ms"))serverMs=Number(r.headers.get("X-B1-Synthesis-Ms"));
      const audio=await r.blob();
      ready=performance.now();
      if(mark!==generation||request.signal.aborted)return;
      url=URL.createObjectURL(audio);
      outputId=r.headers.get("X-B1-Playback");
      output.src=url;
      await routeAudio(output,sink);
      if(verify&&!await verify())return;
      if(mark!==generation||epoch!==speechEpoch||request.signal.aborted||!readingEnabled())return;
      synthesis=null;
      await new Promise((resolve,reject)=>{
        finishSound=resolve;
        output.onended=()=>{ended=true;if(mark===generation)measure?.("end");resolve();};output.onerror=()=>reject(new Error("Audioausgabe fehlgeschlagen."));
        output.ontimeupdate=()=>window.consoleUI.followSpeech(sentence,start);
        output.onplaying=()=>{
          audible=performance.now();
          if(mark===generation){measure?.("start");if(ticket)window.voiceUI?.playing(ticket);}
          output.onplaying=null;
        };
        output.play().catch(reject);
      });
    } finally {
      if(trace){
        const result=mark!==generation||request.signal.aborted?"cancelled":ended?"played":
          !ready?"tts_error":finishSound&&audible&&!output.error?"cancelled":"playback_error";
        window.dialogLearning?.playback(trace,index,result,serverMs??((ready||performance.now())-began),
          audible?performance.now()-audible:0,start,sentence.length);
      }
      if(synthesis===request)synthesis=null;
      if(url)URL.revokeObjectURL(url);
      if(mark===generation){
        clearSound();
        if(!busy&&!window.voiceUI?.processing())$("cancel").hidden=true;
      }
      window.consoleUI.phase();
    }
  }).catch(e=>{
    if(mark===generation)error(e.name==="NotAllowedError"?new Error("Ton im Browser erlauben. Die Antwort steht im Verlauf."):e);
  });
}
const unsavedVoice=new Map();
function voiceStorageWarning(){
  const alert=$("voiceStorageWarning");
  alert.hidden=!unsavedVoice.size;
  alert.textContent=alert.hidden?"":"Audiowahl nicht gespeichert. Sie gilt nur in diesem Tab bis zum Neuladen. Speicher prüfen und Einstellung danach erneut setzen.";
}
function voiceSetting(name,fallback=true){
  if(unsavedVoice.has(name))return unsavedVoice.get(name);
  try{
    const value=localStorage.getItem("b1.voice."+name);
    return value===null?fallback:value==="on";
  }catch{
    unsavedVoice.set(name,false);
    voiceStorageWarning();
    return false;
  }
}
function rememberVoiceSetting(name){
  const key="b1.voice."+name,checked=$(name).checked;
  unsavedVoice.set(name,checked);
  // A shorter off marker can replace "on" even at the storage quota.
  for(const value of checked?["on"]:["off","0"]){
    try{
      localStorage.setItem(key,value);
      if(localStorage.getItem(key)===value){
        unsavedVoice.delete(name);
        break;
      }
    }catch{}
  }
  voiceStorageWarning();
}
function defaultsForVoice(s){
  const enabled=s.voiceBrowser&&s.voiceMode==="verified"&&!s.remote&&!s.stopped;
  if(!enabled){
    if(audioReady){$("wake").checked=false;closeMic();}
    audioReady=false;return;
  }
  if(audioReady||!s.voice||busy||sending||document.hidden||$("voicePanel").open)return;
  audioReady=true;
  $("speak").checked=voiceSetting("speak");
  $("wake").checked=!s.voiceRemembered&&voiceSetting("wake");
  if($("wake").checked)openMic(false);
}
for(const name of ["voiceBrief","speak"])$(name).checked=voiceSetting(name,false);
$("voiceBrief").onchange=()=>rememberVoiceSetting("voiceBrief");
$("speak").onchange=()=>{rememberVoiceSetting("speak");if(!$("speak").checked)stopReading();};
window.addEventListener("storage",event=>{
  if(event.storageArea!==localStorage)return;
  for(const name of ["speak","voiceBrief"]){
    if(event.key!==null&&event.key!=="b1.voice."+name)continue;
    if(name==="speak"&&event.newValue!=="on"){
      // A stop also invalidates queued speech when another tab immediately re-enables it.
      unsavedVoice.delete(name);
      stopReading();
    }
    $(name).checked=voiceSetting(name,false);
  }
  voiceStorageWarning();
});
// Only server metadata can open a setting. Never interpret captions, model text or HTML.
let settingsProject=null,settingRequest=0;
function settingLink(article,target){
  if(!target||target.project!==settingsProject||!active)return;
  const labels=new Map([["character","Stimme & Persönlichkeit"],["speed","Sprechtempo"],["voice","Stimme"],
    ["tone","Tonfall"],["humor","Humor"],["length","Antwortlänge"],["volume","Lautstärke"],
    ["learning","Lernmodus"],["models","Modellwahl"],["audio","Audio"],["settings","Einstellungen"]]);
  const name=labels.get(target.topic);
  if(!name)return;
  const button=actionButton(name+" öffnen ›",()=>openSetting({project:target.project,topic:target.topic}));
  button.className="settingLink";article.append(button);
}
function openSetting(target){
  if(!active||document.hidden||target.project!==settingsProject||document.querySelector("dialog:modal"))return;
  const stamp=++settingRequest,mark=generation;
  const focus=node=>{
    if(!node||!active||document.hidden||stamp!==settingRequest||mark!==generation||
       settingsProject!==target.project||!node.getClientRects().length)return;
    document.querySelectorAll(".setting-focus").forEach(item=>item.classList.remove("setting-focus"));
    if(node.tabIndex<0)node.tabIndex=-1;
    node.focus({preventScroll:true});
    node.classList.add("setting-focus");
    node.scrollIntoView({block:"center",inline:"nearest",behavior:"instant"});
    setTimeout(()=>node.classList.remove("setting-focus"),6000);
  };
  if(target.topic==="apartment"&&typeof target.room==="string"){
    window.goWorkspace("rooms",false,p=>{
      if(p===target.project&&mark===generation&&stamp===settingRequest)window.showApartment?.(p,target.room);
    });
    return;
  }
  if(["speech","diagnostics","profiles","rights","deviceCode","stations"].includes(target.topic)){
    window.voiceUI.showSetting(target,focus);return;
  }
  const work=new Map([["models","power"],["learning","power"],["system","power"],
                      ["tests","power"],["web","sources"],["autonomy","control"]]);
  if(work.has(target.topic)){
    window.goWorkspace(work.get(target.topic),false,project=>{
      if(project!==target.project||stamp!==settingRequest||mark!==generation)return;
      if(target.topic==="models"){
        if($("aiPanel").hidden){focus($("aiRoutes"));return;}
        $("aiPanel").querySelector("details").open=true;
        const id=target.proposal?.startsWith("voice/")?"aiVoice":"aiDialog";
        if(/^(voice|dialog)\/(auto|analysis|fast)$/.test(target.proposal||"")){
          $(id).value=target.proposal.split("/")[1];
          $("aiLimit").textContent="Vorschlag. Bitte prüfen und mit Code speichern.";
        }
        focus($(id));
      }else if(target.topic==="learning"){
        $("dialogLearning").open=true;
        focus($("dialogLearning").querySelector("summary"));
      }else if(target.topic==="tests")focus($("benches").previousElementSibling);
      else if(target.topic==="web")focus($("autoResearch").parentNode);
      else if(target.topic==="autonomy")focus($("projectLevel"));
      else focus($("power").querySelector("h2"));
    });
    return;
  }
  const character=new Map([["character","characterProfiles"],["voice","characterVoice"],["wake","characterWake"],
    ["tone","characterTone"],["length","characterLength"],["speed","characterSpeed"],["volume","characterVolume"],
    ["wit","characterWit"],["humor","characterHumor"]]);
  const audio=new Map([["audio","input"],["output","output"],["read","speak"]]);
  if(!character.has(target.topic)&&!audio.has(target.topic)&&!["settings","memory","supply"].includes(target.topic))return;
  window.consoleUI.view("settings");
  if(character.has(target.topic))window.characterUI.show(character.get(target.topic),focus);
  else if(audio.has(target.topic)){
    const input=$(audio.get(target.topic));
    input.closest("details").open=true;focus(input);
  }else if(target.topic==="memory")focus($("knowledge"));
  else if(target.topic==="supply")focus($("modelWarning").hidden?$("status"):$("modelWarning"));
  else focus($("prefsTitle"));
}

async function submit(text,source="typed"){
  if(/^(?:(?:mein(?:e|er)? )?(?:persönlich(?:e|er) )?(?:code|pin)(?: ist)?[ :]+)?[0-9]{4}[ -]?[0-9]{4}$/i.test(text.trim())){
    $("alerts").textContent="Codes nur unter Persönliche Befehle eingeben.";
    return;
  }
  if(!text.trim()||busy||recording||window.voiceUI?.capturing()||window.voiceUI?.processing()||sending&&source!=="voice")return;
  busy=true;$("send").disabled=true;$("cancel").hidden=false;$("alerts").textContent="";
  req=new AbortController();const mark=generation;window.consoleUI.phase();
  bubble(true,"",text);const [tag,p]=bubble(false,"Wird verarbeitet …","");
  try {
    const skipAutoSearch=window.searchPaused?.()===true;
    if(skipAutoSearch&&$("mode").value==="auto")
      $("alerts").textContent="Automatische Suchen pausieren. Unter Projekte → Wissen die Suchoptionen prüfen.";
    const personal=source==="typed"&&window.personalUnlocked?.();
    const res=await api("chat",{prompt:text.trim(),mode:$("mode").value,source,skipAutoSearch,
      ...(personal?{personal}:{})},req.signal);
    const reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer="",speech="",end=false,readOut=true,setting=null;
    const trace=res.headers.get("X-B1-Turn");
    let index=0;
    const sayPart=part=>say(part,null,"0",$("output").value,"",p.textContent.length-speech.length,null,trace,index++);
    while(true){
      const chunk=await reader.read();if(mark!==generation)return;if(chunk.done)break;
      buffer+=chunk.value;const records=buffer.split("\n\n");buffer=records.pop();
      for(const row of records){
        if(!row.startsWith("data: "))continue;
        if(row==="data: [DONE]"){end=true;continue;}
        const obj=JSON.parse(row.slice(6));
        if(obj.error)throw new Error(obj.error);
        if(obj.route==="desk"||obj.route==="web")readOut=false;
        if(source==="typed"&&(obj.route==="local"||obj.personal===true)&&obj.setting)setting=obj.setting;
        if(source==="typed"&&obj.personal===true&&obj.view)window.goWorkspace?.(obj.view);
        if(source==="typed"&&obj.personal===true&&obj.characterChanged)window.characterUI.changed(obj.characterChanged);
        if(source==="typed"&&obj.route==="local"&&obj.shortcut)settingLink(p.parentNode,obj.shortcut);
        if(obj.route)tag.textContent=({local:"JARVIS · B1",fast:"JARVIS · Kurzantwort",analysis:"JARVIS · Analyse",voiceWeb:"JARVIS · Web",web:"Web · Quellen",desk:"JARVIS · Projekt"})[obj.route];
        if(obj.searchOffer===true)p.parentNode.append(actionButton("Öffentliches Thema suchen",()=>{
          const field=$("question");
          window.consoleUI.view("keyboard");
          if(field.value.trim()){$("alerts").textContent="Bitte zuerst den vorhandenen Entwurf abschließen.";return;}
          field.value="/web ";pasted=false;field.focus();
          $("alerts").textContent="Nur ein öffentliches Thema ergänzen. Erst mit Senden geht der Suchtext an den Suchdienst.";
        }));
        if(obj.personalDesk&&obj.route===undefined&&tag.textContent==="JARVIS · Projekt")p.parentNode.append(actionButton("Persönliche Autonomie öffnen",()=>window.goWorkspace("life")));
        if(obj.workplace&&obj.route===undefined&&tag.textContent==="JARVIS · Projekt")p.parentNode.append(actionButton("Arbeitsplatz öffnen",()=>window.goWorkspace("world")));
        if(obj.flowDraft&&obj.route===undefined&&tag.textContent==="JARVIS · Projekt")
          p.parentNode.append(actionButton("Ablauf prüfen",()=>window.openFlow(obj.flowDraft)));
        if(obj.memory)feedbackBox(p.parentNode,obj.memory);
        if(obj.refs)window.showEvidence?.(p.parentNode,obj.refs);
        if(obj.forget){$("find").value=obj.forget;$("knowledge").click();}
        if(obj.sources)renderSources(p.parentNode,obj.sources);
        if(obj.text){
          const follow=followingFeed(),append=!!p.textContent;
          p.textContent+=obj.text;
          if(follow)$("feed").scrollTop=$("feed").scrollHeight;
          window.consoleUI.caption(p.textContent,append,readOut&&$("speak").checked);
          if(!readOut)continue;
          speech+=obj.text;
          const match=speech.match(/^([\s\S]*?[.!?])\s+/);
          if(match && !speech.includes("\x60\x60\x60")){
            sayPart(match[1]);speech=speech.slice(match[0].length);
          }
        }
      }
    }
    if(!end)throw new Error("Antwort abgebrochen.");
    if(generation===mark){
      if(setting)openSetting(setting);
      sayPart(speech);await playback;
    }
  }catch(e){
    tag.textContent=e.name==="AbortError"?"Abgebrochen":"Nicht ausgeführt";error(e);
  }finally{busy=false;req=null;$("cancel").hidden=true;$("send").disabled=false;waking=false;queue=[];window.consoleUI.phase();}
}
$("cancel").onclick=stop;
$("composer").onsubmit=e=>{e.preventDefault();if(!$("send").disabled){const t=$("question").value;$("question").value="";submit(t,pasted?"paste":"typed");pasted=false;}};
$("question").onpaste=$("question").ondrop=()=>{pasted=true;};
$("question").oninput=()=>{if(!$("question").value)pasted=false;};
$("question").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("composer").requestSubmit();}};
document.querySelectorAll("[data-text]").forEach(b=>b.onclick=()=>submit(b.dataset.text));

let noteRequest=0,noteRecovery=null;
function noteMessage(message){
  $("noteStatus").textContent=message;
  $("noteRefresh").hidden=!message;
  const duplicate=noteRecovery?.saved&&noteRecovery.body===$("body").value.trim()&&noteRecovery.due===noteDue();
  $("notes").querySelector("button").disabled=!!duplicate;
  $("noteCopy").hidden=!duplicate;
}
$("notes").oninput=()=>noteMessage($("noteStatus").textContent);
$("noteRefresh").onclick=()=>notes();
$("noteCopy").onclick=()=>preview({body:$("body").value,due:noteDue(),copy:true});
let noteSync=0,noteCheckAt=0,noteRetry=false;
async function notes(background=false){
  if(!active||background&&(noteSync||document.hidden))return;
  const session=noteSession,request=++noteRequest;
  noteSync=request;
  try{
    const list=await (await api("notes")).json();
    if(!active||session!==noteSession||request!==noteRequest)return;
    const changed=list.length!==entries.length||list.some((n,i)=>{
      const previous=entries[i];
      return n.id!==previous.id||n.body!==previous.body||n.due!==previous.due;
    });
    if(changed){
      entries=list;
      $("entries").replaceChildren();
      for(const n of entries){
        const p=document.createElement("p"),del=document.createElement("button");
        p.textContent=n.body;del.textContent="Löschen";del.onclick=()=>preview({delete:n.id});
        if(n.due){
          p.append(element("small",noteTime(n.due)));
          n.reminderRow=p;
        }
        p.append(document.createElement("br"),del);$("entries").append(p);
      }
    }
    noteCheckAt=Date.now()+6000;
    if(changed||!background||noteRetry)window.projectNotes?.(true);
    noteRetry=false;
    if(!document.hidden)showDueNotes();
    if(noteRecovery){
      noteRecovery.saved=list.some(row=>row.id===noteRecovery.id);
      noteRecovery.checked=true;
      noteMessage(noteRecovery.saved?"Die Notiz wurde bereits gespeichert. Für eine zweite Notiz „Weitere Kopie prüfen“ wählen.":
        "Die Notiz ist im aktualisierten Bestand nicht vorhanden. Den Entwurf bei Bedarf erneut prüfen.");
    }
    return true;
  }catch(e){
    if(session!==noteSession||request!==noteRequest)return;
    noteRetry=true;
    window.projectNotes?.(false);
    if(!background)error(e);
    noteCheckAt=Date.now()+6000;
  }finally{if(noteSync===request)noteSync=0;}
}
document.addEventListener("visibilitychange",()=>{
  if(active&&!document.hidden)notes();
});
function openConfirmation(dialog,admin=false){
  dialog.toggleAttribute("data-admin-confirm",admin&&deviceAccess.active());
  dialog.returnValue="no";
  dialog.showModal();
  // showModal may scroll to the first form control, especially on narrow screens.
  dialog.scrollTop=0;
  $("preview").scrollTop=0;
}
async function preview(data){
  const session=noteSession,valid=()=>active&&session===noteSession;
  try{
    const action=await (await api("notes",data)).json();
    if(!valid())return;
    $("preview").textContent=action.body+(action.due?"\n"+noteTime(action.due):"");
    if(action.snooze)$("preview").textContent+="\nNeuer Termin · "+noteTime(action.next);
    $("confirmTitle").textContent=action.snooze?"Erinnerung verschieben und Notiz behalten?":action.ack?"Erinnerung quittieren und Notiz behalten?":
      action.remove?"Eintrag löschen?":data.copy?"Weitere Kopie in der gemeinsamen Notizliste speichern?":"In der gemeinsamen Notizliste speichern?";
    const dialog=$("confirm");openConfirmation(dialog);
    dialog.onclose=async()=>{
      if(!valid()||dialog.returnValue!=="yes")return;
      try{
        await api("notes",{confirm:action.token});
        if(!valid())return;
        if(action.created){noteRecovery=null;noteMessage("");}
        if(!action.ack&&!action.snooze&&!action.remove&&data.body===$("body").value&&data.due===noteDue())$("notes").reset();
        await notes();
      }catch(e){
        if(!valid())return;
        if(e.reason!=="confirmationUnknown")return error(e);
        if(action.created)noteRecovery={id:action.created,body:action.body,due:action.due};
        noteMessage(e.message);
        await notes();
      }
    };
  }catch(e){
    if(!valid())return;
    if(e.reason==="noteSaved")await notes();
    else error(e);
  }
}
// datetime-local has no offset. A forward clock change can silently move a time into the next hour.
function localMillis(input){
  const date=new Date(input.value);
  const stamp=date.getTime();
  return stamp-date.getTimezoneOffset()*60000===input.valueAsNumber?stamp:NaN;
}
function noteTime(stamp){
  return new Date(stamp).toLocaleString("de-DE",{dateStyle:"medium",timeStyle:"long"});
}
function dueOptions(input=$("due")){
  const first=localMillis(input);
  if(!Number.isFinite(first))return [];
  // Date uses the earlier offset in a fold. Recheck the later candidate
  // against the same wall clock, including regions with a half-hour change.
  const offset=new Date(first+86400000).getTimezoneOffset();
  const second=input.valueAsNumber+offset*60000;
  return second>first&&new Date(second).getTimezoneOffset()===offset?[first,second]:[first];
}
function occurrenceChoices(input,select,choice){
  const times=dueOptions(input);
  choice.hidden=select.disabled=times.length!==2;
  select.required=!select.disabled;
  select.replaceChildren(new Option("Bitte auswählen",""));
  if(!select.disabled)times.forEach((stamp,i)=>
    select.add(new Option((i?"Zweite":"Erste")+" Uhrzeit · "+noteTime(stamp),String(stamp))));
}
function chooseOccurrence(){
  occurrenceChoices($("due"),$("dueOccurrence"),$("dueChoice"));
}
$("due").addEventListener("input",chooseOccurrence);
$("notes").addEventListener("reset",()=>queueMicrotask(chooseOccurrence));
function noteDue(){
  if(!$("due").value)return 0;
  const times=dueOptions();
  if(times.length===1)return times[0];
  const selected=Number($("dueOccurrence").value);
  return times.includes(selected)?selected:NaN;
}
$("notes").onsubmit=e=>{
  e.preventDefault();
  const due=noteDue();
  if(!Number.isFinite(due)){
    const input=$("due");
    input.setCustomValidity("Diese Uhrzeit gibt es am gewählten Tag in Ihrer Zeitzone nicht.");
    input.reportValidity();
    input.setCustomValidity("");
    return;
  }
  const data={body:$("body").value,due};
  if(noteRecovery){
    if(!noteRecovery.checked)return notes();
    if(noteRecovery.body===data.body.trim()&&noteRecovery.due===due){
      if(noteRecovery.saved)return;
      data.retry=noteRecovery.id;
    }
  }
  preview(data);
};
function tick(){
  userMenu.clock();
  $("clock").textContent=new Date().toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"});
  if(!active||document.hidden||noteSync)return;
  // Never announce a cached entry. A second tab may have deleted or postponed it.
  const due=entries.some(n=>n.due&&n.due<=Date.now()&&!announced.has(n.id+":"+n.due));
  if(Date.now()>=noteCheckAt||due&&!noteRetry)notes(true);
}
function showDueNotes(){
  for(const n of entries) if(active && n.due && n.due<=Date.now()){
    if(n.reminderRow){
      n.reminderRow.append(actionButton("Quittieren",()=>preview({ack:n.id})),
        actionButton("In 15 Minuten",()=>preview({snooze:n.id})));
      delete n.reminderRow;
    }
    const occurrence=n.id+":"+n.due;
    if(announced.has(occurrence))continue;
    announced.add(occurrence);bubble(false,"Erinnerung",n.body);
  }
}
tick();
setInterval(tick,1000);

function micState(){
  $("mic").setAttribute("aria-pressed",String(recording));
  $("mic").querySelector("span").textContent=recording?"Fertig":"Sprechen";
  window.consoleUI.phase();
  $("listening").textContent=recording?(manual&&voiceSerial?"Aufnahme endet nach 2 Sekunden Pause oder mit „Fertig“":"Aufnahme läuft …"):!stream?"Mikrofon aus":
    window.voiceUI?.replyOpen()?"Rückfrage ohne Aktivierungswort möglich":"Warte auf „"+wakePhrase+"“";
}
// Device IDs stay in this browser. A saved selection never grants microphone access.
function savedAudioDevice(key){
  try{return localStorage.getItem("b1.voice."+key)||"";}catch{return "";}
}
function saveAudioDevice(key,value){
  try{localStorage.setItem("b1.voice."+key,value);}catch{}
}
function deviceOptions(select,list,value,kind){
  select.length=1;
  for(const d of list)select.add(new Option(d.label||kind+" "+select.length,d.deviceId));
  if(value&&!list.some(d=>d.deviceId===value)){
    const missing=new Option(kind+" fehlt",value);
    missing.dataset.missing="yes";select.add(missing);
  }
  select.value=value;
}
async function routeAudio(player,sink){
  if(sink&&!player.setSinkId)throw new Error("Gewählte Ausgabe nicht verfügbar. Ausgabe prüfen.");
  if(player.setSinkId)await player.setSinkId(sink);
}
for(const id of ["input","output"]){
  // Keep the exact choice even before enumeration or when access is denied.
  deviceOptions($(id),[],savedAudioDevice(id),id==="input"?"Eingang":"Ausgabe");
}
async function devices(){
  if(!navigator.mediaDevices)return;
  const list=await navigator.mediaDevices.enumerateDevices();
  for(const id of ["input","output"]){
    const available=list.filter(d=>d.kind==="audio"+id&&d.deviceId&&d.deviceId!=="default");
    deviceOptions($(id),id==="output"&&!output.setSinkId?[]:available,$(id).value,id==="input"?"Eingang":"Ausgabe");
  }
  $("output").disabled=!output.setSinkId&&!$("output").value;
  window.voiceUI?.inputs(list);
}
function closeMic(){
  stopCue();
  for(const slot of followEdges.keys())clearEdge(slot);
  const stamp=window.voiceUI?.stampFor("0")||"";
  voiceSerial=null;manualReply="";window.voiceUI?.closeInputs();
  epoch++;recording=manual=waking=false;queue=[];frames=[];
  if(stream){stream.getTracks().forEach(t=>t.stop());api("audio/release",{},undefined,{"X-B1-Input":stamp}).catch(()=>{});}
  stream=null;ctx?.close().catch(()=>{});ctx=null;micState();window.lightRing.input(0);
}
function combine(all){
  const raw=new Int16Array(all.length*1280);
  all.forEach((f,i)=>raw.set(f,i*1280));
  return raw;
}
function micLevel(samples){
  return Math.sqrt(samples.reduce((k,n)=>k+n*n,0)/samples.length);
}
// An 80 ms worklet block can average a syllable and a pause together.
// Check the worker's 20 ms windows here. Send the original, unmodified PCM
// to B1 for the actual speech, identity, replay and echo decisions.
function micActive(samples){
  for(let i=0;i<samples.length;i+=320)
    if(micLevel(samples.subarray(i,i+320))>=.012*32768)return true;
  return false;
}
const noSpeech="Keine Sprache erkannt. Bitte näher am Mikrofon sprechen und erneut fragen.";
// One 80 ms block can straddle the start of a very short reply. Retain the
// previous edge only during the same authenticated, uninterrupted reply window.
const followEdges=new Map();
function clearEdge(slot){
  clearTimeout(followEdges.get(slot)?.timer);
  followEdges.delete(slot);
}
function afterWake(data,batch,pending,slot="0"){
  const previous=followEdges.get(slot);
  clearEdge(slot);
  // Keep the 80 ms blocks that arrived during the request, never the wake word.
  // If the queue overflowed, discard the entire request instead of truncating it.
  if(pending.length>wakeBufferLimit()){
    pending.length=0;
    if(data.awake)$("alerts").textContent="Sprachdienst verzögert. Bitte den ganzen Satz wiederholen.";
    return null;
  }
  if(!data.awake){
    if(data.listeningForReply&&data.replyToken&&batch.length){
      followEdges.set(slot,{token:data.replyToken,frame:batch.at(-1),at:performance.now(),
        timer:setTimeout(()=>clearEdge(slot),400)});
    }
    return null;
  }
  const n=Number.isInteger(data.tail)&&data.tail>0&&data.tail<batch.length?data.tail:0;
  const start=data.follow?batch:n?batch.slice(-n):[];
  const buffered=start.concat(pending.splice(0));
  if(data.follow&&previous?.token===data.follow&&performance.now()-previous.at<400)
    buffered.unshift(previous.frame);
  if(!data.follow&&wakeBufferLimit()>10){
    const first=buffered.findIndex(micActive);
    return first<0?[]:buffered.slice(Math.max(0,first-2));
  }
  return buffered;
}
async function acknowledge(ticket,start,pending,headers,sink,current){
  // Keep the command intact when the speaker carries straight on after the wake word.
  if(!readingEnabled()||start.some(micActive))return start;
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  if(start.length<4)await wait(80*(4-start.length));
  if(!current()||activeCue||document.hidden||busy||recording||sending||window.voiceUI?.capturing())return null;
  if(pending.length>wakeBufferLimit()){pending.length=0;return null;}
  start.push(...pending.splice(0));
  if(!readingEnabled()||start.some(micActive))return start;
  const cue=activeCue={cancelled:false};
  window.consoleUI.phase();
  let url,timeout;
  try{
    const r=await (await api("audio/cue",{cue:ticket},AbortSignal.timeout(5000),headers)).json();
    if(!current()||cue.cancelled||r.skip||document.hidden||busy)return null;
    if(!r.audio)return [];
    const bytes=Uint8Array.from(atob(r.audio),c=>c.charCodeAt(0));
    url=URL.createObjectURL(new Blob([bytes],{type:"audio/wav"}));
    const player=cue.player=new Audio(url);
    await routeAudio(player,sink);
    if(!current()||cue.cancelled||document.hidden||busy)return null;
    await new Promise(resolve=>{
      cue.finish=player.onended=resolve;
      player.onplaying=()=>{player.onplaying=null;if(current())window.voiceUI?.cueStarted?.(ticket);};
      player.onerror=()=>{$("alerts").textContent="Bestätigung konnte nicht abgespielt werden.";resolve();};
      timeout=setTimeout(()=>{player.pause();resolve();},5500);
      player.play().catch(player.onerror);
    });
    await wait(700);
    return current()&&!cue.cancelled&&!document.hidden&&!busy?[]:null;
  }catch(e){if(current())error(e);return null;}
  finally{
    clearTimeout(timeout);
    if(url)URL.revokeObjectURL(url);
    pending.length=0;activeCue=null;micState();
  }
}
function record(button,follow="",prefix=[]){
  clearEdge("0");
  followToken=follow;
  if(button){epoch++;waking=false;}
  manual=button;recording=true;voiced=(!button&&!!follow)||prefix.some(micActive);
  $("alerts").textContent="";
  pauseFrames=0;silence=0;frames=prefix;queue=[];micState();
}
async function finish(){
  if(!recording)return;
  if(!voiced&&(!manual||(voiceSerial&&frames.length>70))){
    recording=false;frames=[];micState();window.lightRing.input(0);
    if(!$("wake").checked)closeMic();
    if(!window.voiceUI?.processing()&&!outputId)$("alerts").textContent=noSpeech;
    return;
  }
  recording=false;sending=true;
  const raw=combine(frames),serial=voiceSerial,stamp=window.voiceUI?.stampFor("0")||"",mark=generation;frames=[];micState();
  if(!$("wake").checked)closeMic();
  try{
    if(raw.length<3840)throw new Error(serial?"Bitte alles mit „Meine Anfrage lautet …“ wiederholen.":"Bitte etwas länger sprechen.");
    if(serial){await window.voiceUI.command(raw,serial,"0",followToken,stamp);return;}
    const r=await (await api("audio/stt",raw)).json();
    if(mark!==generation)return;
    if(r.retry && active)throw new Error(r.retry);
    if(r.text && active)await submit(r.text,"voice");else if(active)throw new Error("Keine Sprache erkannt.");
  }catch(e){error(e);}finally{sending=false;window.consoleUI.phase();}
}
async function frame(samples){
  if(stream&&sending&&$("wake").checked&&!activeCue)window.voiceUI?.interrupt("0",samples);
  if(!stream||busy||sending||activeCue){clearEdge("0");return;}
  if(recording){
    window.lightRing.input(Math.min(micLevel(samples)/2600,1));
    frames.push(samples);if(micActive(samples)){if(voiced&&silence>=6)pauseFrames=5;voiced=true;silence=0;}else silence++;
    // Keep classic push-to-talk explicit. With verification the button also
    // finishes immediately, while hands-free speech uses a shorter pause.
    if(frames.length>=375||((!manual||voiceSerial)&&(voiced?silence>=(manual?25:13+pauseFrames):frames.length>70)))await finish();
  }else if($("wake").checked){
    if(queue.length<=wakeBufferLimit())queue.push(samples);
    if(waking||queue.length<2)return;
    const mark=epoch;waking=true;
    try{
      const prefix=queue.splice(0,voiceSerial?10:5);
      const headers=voiceSerial?{"X-B1-Voice":voiceSerial}:{};
      const data=await (await api("audio/wake",combine(prefix),undefined,headers)).json();
      if(mark!==epoch||activeCue)return;
      manualReply=data.replyToken||"";
      interruptOutput(data.cut);window.voiceUI?.listening("0",data);
      let start=afterWake(data,prefix,queue);
      if(start&&data.cue&&!data.follow)start=await acknowledge(data.cue,start,queue,headers,$("output").value,()=>mark===epoch);
      if(start&&!busy&&!recording&&!sending)record(false,data.follow||"",start);
    }catch(e){if(mark===epoch){$("wake").checked=false;closeMic();error(e);}}
    finally{if(mark===epoch)waking=false;}
  }
}
async function openMic(button,includeExtras=false){
  if(stream){if(button)record(true,manualReply);return;}
  if(busy||sending||ctx)return;
  const mark=epoch;
  $("alerts").textContent="";
  try{
    if(!navigator.mediaDevices)throw new Error("Mikrofonzugriff nur über localhost.");
    ctx=new AudioContext();window.consoleUI.phase();
    if(ctx.state==="suspended")$("listening").textContent="Zum Starten des Tons einmal klicken";
    await ctx.resume();
    if(mark!==epoch)return;
    await ctx.audioWorklet.addModule("/mic.js");
    if(mark!==epoch)return;
    const id=$("input").value;
    const source=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,channelCount:1,
      ...(id?{deviceId:{exact:id}}:{})}});
    if(mark!==epoch){source.getTracks().forEach(t=>t.stop());return;}
    stream=source;
    const stamp=window.voiceUI?.mode()==="verified"?window.voiceUI.identify("0",source):"";
    const lease=await (await api("audio/acquire",{},undefined,stamp?{"X-B1-Input":stamp}:{})).json();
    if(mark!==epoch)return;
    voiceSerial=lease.serial||null;
    if(window.voiceUI?.mode()==="verified"&&!voiceSerial)throw new Error("Stimmprüfung nicht verfügbar.");
    if(voiceSerial){
      window.voiceUI.inputReady("0",lease.interruptible);
      if(includeExtras&&$("wake").checked){
        // Some browsers reveal the device list only after the first grant.
        await devices();
        if(mark!==epoch||stream!==source||!$("wake").checked)return;
        await window.voiceUI.extra(ctx,stream);
      }
    }
    if(mark!==epoch)return;
    const node=new AudioWorkletNode(ctx,"b1-pcm");node.port.onmessage=e=>frame(e.data);
    ctx.createMediaStreamSource(stream).connect(node).connect(ctx.destination);
    manualReply=lease.replyToken||"";
    if(button)record(true,manualReply);else micState();await devices();
  }catch(e){if(mark===epoch){$("wake").checked=false;closeMic();error(e);}}
}
$("mic").onclick=()=>recording?finish():openMic(true);
// Only switching on the wake word here can start additional microphones.
$("wake").onchange=()=>{rememberVoiceSetting("wake");if($("wake").checked)openMic(false,true);else closeMic();};
document.addEventListener("click",()=>{if(ctx?.state==="suspended")ctx.resume().catch(error);});
document.addEventListener("visibilitychange",()=>{
  if(document.hidden){stopCue();audioReady=false;}
  else{
    readingEnabled();
    $("voiceBrief").checked=voiceSetting("voiceBrief",$("voiceBrief").checked);
    refresh();
  }
});
$("voicePanel").addEventListener("close",()=>{if(active)refresh();});
$("input").onchange=()=>{saveAudioDevice("input",$("input").value);closeMic();if($("wake").checked)openMic(false);};
$("output").onchange=()=>{saveAudioDevice("output",$("output").value);};
window.addEventListener("pagehide",closeMic);
document.addEventListener("DOMContentLoaded",()=>{
  devices().catch(()=>{});
  resumeBrowser(true);setInterval(refresh,6000);
});

// Local owner-only memory controls. Render stored text literally.
let libraryEpoch=0,memoryAction=0,pageOffset=0,settingsWrite=null,settingsBase=null;
function projectInputs(ready){
  for(const field of $("settings").elements)field.disabled=!ready;
}
const recordTypes={episode:"Gespräch",decision:"Entscheidung",preference:"Präferenz",fact:"Fakt",person:"Person"};
function element(name,text,cls){
  const node=document.createElement(name);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;
  return node;
}
function actionButton(label,action){
  const b=element("button",label);b.type="button";b.onclick=action;return b;
}
function cleanFeed(){
  searchConversation(false);window.lightRing.chat(null);
  window.consoleUI.caption("");
  $("feed").querySelectorAll("article").forEach(i=>i.remove());
  $("question").value="";pasted=false;$("welcome").hidden=false;
}
function clearLibrary(){
  window.cancelSetting($("settings"));
  settingsWrite=null;
  settingsBase=null;
  projectInputs(false);
  libraryEpoch++;$("results").removeAttribute("aria-busy");viewState($("memoryStatus"),"");$("confirm").close();$("library").close();
  for(const id of ["results","scopes","skillList","lessons","stats","minderror","preview","mindstate"])$(id).replaceChildren();
  for(const id of ["scope","find","fact"])$(id).value="";
  $("dictation").checked=$("private").checked=false;
}
function showMode(info,fromStatus=false){
  const {project,private:privateMode,voiceMemory}=info;
  const changed=settingsBase&&(settingsBase.project!==project||
    settingsBase.private!==privateMode||settingsBase.voiceMemory!==voiceMemory);
  if(changed){
    vacuumNotice(null);
    memoryAction++;
    // Either a status poll or a fresh library read can observe the change first.
    if(project!==settingsBase.project||privateMode)$("find").value=$("fact").value="";
    if(fromStatus){
      // Another tab changed this session. A pending GET may still describe the old project.
      libraryEpoch++;
      projectInputs(false);
      $("mindcontents").hidden=true;
      if($("library").open){
        window.cancelSetting($("settings"));
        $("confirm").close();
        $("results").removeAttribute("aria-busy");
        viewState($("memoryStatus"),"");
        $("minderror").textContent="Einstellungen in einem anderen Tab geändert. Bitte schließen und erneut öffnen.";
      }
    }
  }
  settingsBase={project,private:privateMode,voiceMemory};
  settingsProject=info.private?null:info.project;
  deviceAccess.scope(settingsProject);
  userMenu.level(info.private?null:info.level);
  $("work").disabled=!info.desk;
  window.consoleUI.scope(info);
  window.pinScope?.(info);
  window.deskScope?.(info);
  $("switchProject").disabled=$("knowledge").disabled=!info.enabled;
  window.management?.scope(info);
  $("mindstate").textContent=info.enabled?(info.private?"Privat · nur diese Sitzung":
    info.project+" · "+(info.voiceMemory?"Text und Sprache":"Text")+" lokal gespeichert"):(info.message||"Aus");
}
function feedbackBox(article,info){
  const desc=[info.saved?"Lokal gespeichert":"Ohne Langzeitspeicher",info.used?"Skill "+info.used:"",info.corrected?"Korrektur erfasst":""];
  article.append(element("small",desc.filter(Boolean).join(" · "),"hint"));
  if(!info.job)return;
  const row=element("div",undefined,"row votes"),correction=element("select");
  correction.setAttribute("aria-label","Gewünschte Verbesserung");
  for(const s of ["","Kürzer","Ausführlicher","Tabelle","Nummerierte Liste","Beispiel","Risiken","Test","Annahmen","Rollback"]){
    correction.add(new Option(s||"Verbesserung wählen",s));
  }
  async function sendRating(rating){
    try{
      await api("knowledge",{action:"feedback",job:info.job,rating,correction:rating===-1?correction.value:""});
      row.replaceChildren(element("small","Rückmeldung erfasst. Prüfung in der nächsten Pause."));
    }catch(e){error(e);}
  }
  row.append(actionButton("Hilfreich",()=>sendRating(1)),correction,actionButton("Verbessern",()=>sendRating(-1)));
  article.append(row);
}
function memoryError(message){
  const alert=$("minderror");
  alert.textContent=message;
  alert.tabIndex=-1;
  alert.focus({preventScroll:true});
  alert.scrollIntoView({block:"center",behavior:"instant"});
}
async function changeMemory(data){
  const view=libraryEpoch,action=++memoryAction,proof=deviceAccess.forRequest("knowledge",data);
  const expected=settingsBase;
  const login=deviceAccess.generation();
  const current=()=>active&&$("library").open&&view===libraryEpoch&&action===memoryAction&&
    login===deviceAccess.generation();
  const valid=()=>current()&&proof===deviceAccess.forRequest("knowledge",data);
  if(!valid()||!expected||$("mindcontents").hidden)return;
  try{
    const preview=await (await api("knowledge",{...data,expected})).json();
    if(!valid())return;
    $("preview").textContent=preview.label;
    $("confirmTitle").textContent="Änderung bestätigen?";
    $("stepUp").hidden=!preview.sensitive;$("extraCode").value="";
    const dlg=$("confirm");openConfirmation(dlg,true);
    dlg.onclose=async()=>{
      const code=preview.sensitive?$("extraCode").value:undefined;
      $("stepUp").hidden=true;$("extraCode").value="";
      if(!valid()||dlg.returnValue!=="yes")return;
      try{
        await api("knowledge",{action:"confirm",token:preview.token,code,expected});
        const cleared=["wipe","forget","forgetSkill","rollback","pause"].includes(data.action);
        // A status read may already have observed this operation ending the
        // role. Reload via a fresh GET in the same view only. Never apply
        // an old response over another login, project or pending action.
        if(!valid()&&!(cleared&&proof&&current()&&!deviceAccess.active()))return;
        if(cleared){
          // The confirmed operation has already reset this conversation on
          // the server. Do not bind a new preview to a superseded grant while
          // waiting for the next periodic status update.
          if(data.action==="wipe")window.dialogLearning?.reset();
          if(proof){
            if(deviceAccess.active())deviceAccess.clear(true);
            $("alerts").textContent="Änderung bestätigt. Adminzugang nach dem Zurücksetzen erneut öffnen.";
          }
          cleanFeed();
          refresh();
        }
        if(data.action==="add"&&data.body===$("fact").value&&data.kind===$("kind").value)$("fact").value="";
        await loadMemory();
      }catch(e){
        if(!valid())return;
        if(e.reason!=="confirmationUnknown")return memoryError(e.message);
        const state=await loadMemory(pageOffset);
        if(action!==memoryAction||!active||!$("library").open)return;
        if(!state)return memoryError(e.message);
        const present=data.action==="add"&&state.items.some(row=>row.kind===data.kind&&row.body===data.body.trim());
        memoryError(present?"Der Eintrag ist im aktualisierten Gedächtnis vorhanden. Die Bestätigung wurde nicht wiederholt.":
          "Speicherstatus unklar. Bitte die aktualisierten Einträge und den Suchfilter prüfen. Keine automatische Wiederholung.");
      }
    };
  }catch(e){if(valid())memoryError(e.message);}
}
function showSkills(list){
  $("workflowTitle").textContent="Gelernte Skills · "+list.length;
  const box=$("skillList");box.replaceChildren();
  if(!list.length)box.append(element("p","Noch keine geprüften Abläufe in diesem Projekt.","emptyState"));
  for(const skill of list){
    const panel=element("section",undefined,"card");
    panel.append(element("strong",skill.kind+" · "+skill.anchors.join(", ")),
      element("small",(skill.paused?"Pausiert":"Aktiv")+" · v"+skill.active+" · "+skill.note));
    for(const v of skill.versions){
      const detail=element("details"), rate=v.runs?Math.round(v.success*100)+" % · Ø "+v.ms+" ms":"ohne Messwerte";
      detail.append(element("summary","v"+v.rev+(v.rejected?" · zurückgenommen":"")+" · "+v.runs+" Einsätze · "+rate));
      detail.append(element("small","Labor · "+v.tests+" Prüfungen · "+v.baseline+" → "+v.score+" Punkte · Bewertungen +"+v.positive+" / −"+v.negative));
      const steps=element("ol");
      for(const instruction of v.plan)steps.append(element("li",instruction));
      detail.append(steps);panel.append(detail);
    }
    const row=element("div",undefined,"row"), act=a=>changeMemory({action:a,id:skill.id});
    row.append(actionButton(skill.paused?"Aktivieren":"Pausieren",()=>act(skill.paused?"resume":"pause")));
    if(skill.versions.some(v=>v.rev===skill.active&&v.parent))row.append(actionButton("Zurücksetzen",()=>act("rollback")));
    row.append(actionButton("Löschen",()=>act("forgetSkill")));panel.append(row);box.append(panel);
  }
}
async function loadMemory(offset=0){
  if(settingsWrite)return;
  const mark=++libraryEpoch;
  projectInputs(false);
  $("minderror").textContent="";
  viewState($("memoryStatus"),"Lade Erinnerungen …","loading");
  $("results").setAttribute("aria-busy","true");
  try{
    const state=await (await api("knowledge?q="+encodeURIComponent($("find").value)+"&offset="+offset)).json();
    if(mark!==libraryEpoch||!active||!$("library").open)return;
    if(typeof state.project!=="string"||!state.project||typeof state.private!=="boolean"||
       typeof state.voiceMemory!=="boolean")throw new Error("Projektstatus unvollständig.");
    pageOffset=offset;showMode(state);
    $("scope").value=state.project;$("private").checked=state.private;$("dictation").checked=state.voiceMemory;
    explainDictation();
    $("minderror").textContent=state.message;
    $("scopes").replaceChildren(...(state.scopes||[]).map(s=>new Option(s,s)));
    $("mindcontents").hidden=state.private||!state.enabled;
    for(const id of ["results","skillList","lessons","stats"])$(id).replaceChildren();
    if($("mindcontents").hidden){projectInputs(state.enabled);return;}
    const count=Object.values(state.counts).reduce((a,b)=>a+b,0);
    const tasks=state.pending+(state.pending===1?" Lernaufgabe offen":" Lernaufgaben offen");
    $("stats").textContent=count+(count===1?" Eintrag · ":" Einträge · ")+(state.encoder?state.indexed+" mit Vektor":"Nur Volltext")+
       " · "+(state.learning?(state.lab?tasks:"Labor nicht bereit"):"Lernen aus");
    showSkills(state.skills);
    $("workflows").hidden=!state.learning;
    if(!state.errors.length)$("lessons").append(element("small","Keine offenen Fehler vermerkt.","emptyState"));
    for(const issue of state.errors){
      const reason=issue.rating<0?"Korrektur":issue.outcome==="weak"?"Formprüfung":"Dienst nicht bereit";
      $("lessons").append(element("p",new Date(issue.created*1000).toLocaleString("de-DE")+" · "+issue.kind+" · "+reason+" · "+issue.ms+" ms"));
    }
    for(const r of state.items){
      const section=element("section",undefined,"card");
      section.append(element("small",recordTypes[r.kind]+" · "+new Date(r.created*1000).toLocaleString("de-DE")+
        " · "+({typed:"Texteingabe",manual:"Manuell",voice:"Sprache"}[r.source]||"Lokal")),element("p",r.body));
      if(r.answer){
        const d=element("details");d.append(element("summary","Antwortauszug · ungeprüft"),element("p",r.answer));section.append(d);
      }
      section.append(actionButton("Vergessen",()=>changeMemory({action:"forget",id:r.id})));$("results").append(section);
    }
    if(!state.items.length)$("results").append(element("p","Keine passenden Erinnerungen.","emptyState"));
    $("prev").disabled=!offset;$("next").disabled=!state.more;
    projectInputs(true);
    return state;
  }catch(e){
    if(mark===libraryEpoch){
      $("mindcontents").hidden=true;
      $("minderror").textContent=e.message+" Bitte schließen und erneut öffnen.";
    }
  }
  finally{
    if(mark===libraryEpoch){
      viewState($("memoryStatus"),"");$("results").removeAttribute("aria-busy");
    }
  }
}
function explainDictation(){
  const hint=$("dictationPause");
  hint.hidden=!$("private").checked;
  hint.textContent=hint.hidden?"":"Sprachlernen pausiert im privaten Gespräch. Die gespeicherte Wahl gilt erst nach dem Verlassen des Privatmodus.";
}
$("private").addEventListener("change",explainDictation);
$("knowledge").onclick=async()=>{
  const focusProject=document.activeElement===$("switchProject");
  $("mindcontents").hidden=true;
  projectInputs(false);
  $("library").showModal();
  const first=document.activeElement;
  await loadMemory();
  if(focusProject&&$("library").open&&document.activeElement===first)$("scope").focus();
};
$("updateMind").onclick=()=>loadMemory(pageOffset);
$("prev").onclick=()=>loadMemory(Math.max(0,pageOffset-20));
$("next").onclick=()=>loadMemory(pageOffset+20);
// Same-origin tabs share browser cookies. Exchange only one-use request IDs,
// never a session marker, project name, file path or draft.
let draftChannel;
try{
  draftChannel=new BroadcastChannel("b1-workspace-draft");
  draftChannel.onmessage=({data})=>{
    if(active&&typeof data?.check==="string"&&data.check.length===36&&window.hasDeskDraft?.())
      draftChannel.postMessage({unsaved:data.check});
  };
}catch{}
function otherDraft(){
  if(!draftChannel||!crypto.randomUUID)return true;
  const check=crypto.randomUUID();
  return new Promise(resolve=>{
    function finish(answer){
      clearTimeout(timer);
      draftChannel.removeEventListener("message",reply);
      resolve(answer);
    }
    const reply=({data})=>{if(data?.unsaved===check)finish(true);};
    const timer=setTimeout(()=>finish(false),300);
    draftChannel.addEventListener("message",reply);
    draftChannel.postMessage({check});
  });
}
$("settings").onsubmit=async e=>{
  e.preventDefault();
  if($("scope").disabled||settingsWrite||!settingsBase)return;
  const expected=settingsBase;
  const turn=++memoryAction,view=libraryEpoch,project=$("scope").value.trim();
  const privateMode=$("private").checked,voiceMemory=$("dictation").checked;
  const current=()=>active&&$("library").open&&view===libraryEpoch&&turn===memoryAction&&
    project===$("scope").value.trim()&&privateMode===$("private").checked&&voiceMemory===$("dictation").checked;
  try{
    const change=privateMode||settingsProject!==project;
    if(window.hasDeskDraft?.()||change&&await otherDraft()){
      if(!current()||!await window.askSetting($("settings"),"Offene Entwürfe prüfen",
          "Der Wechsel schließt die Projektansicht auch in anderen Tabs dieser Anmeldung. Ungespeicherte Eingaben gehen verloren. Mit Abbrechen kannst du sie zuerst speichern. Trotzdem wechseln?"))return;
    }
    if(!current())return;
    // A reopening while the change is pending must wait for the confirmed scope.
    settingsWrite=turn;
    statusRevision++;
    const held=deviceAccess.forRequest("knowledge",{action:"settings",private:privateMode});
    projectInputs(false);
    $("mindcontents").hidden=true;
    viewState($("memoryStatus"),"Übernehme Einstellungen …","loading");
    const state=await (await api("knowledge",{action:"settings",project,private:privateMode,voiceMemory,expected})).json();
    if(settingsWrite!==turn||!active)return;
    settingsWrite=null;
    window.dialogLearning?.reset();
    const carry=held&&held===deviceAccess.forRequest("desk")&&state.deviceAdmin?.system===true;
    window.deskReset?.();cleanFeed();showMode(state);
    if(carry)deviceAccess.accept(state.deviceAdmin);
    else if(state.deviceAdmin?.system)api("personal",{action:"endDevices"},undefined,
      {"X-B1-Devices":state.deviceAdmin.proof}).catch(()=>{});
    refresh();$("find").value=$("fact").value="";
    if($("library").open)await loadMemory();
  }catch(err){
    if(settingsWrite===turn){
      settingsWrite=null;
      refresh();
      viewState($("memoryStatus"),"");
      $("mindcontents").hidden=true;
      $("minderror").textContent=err.message+" Bitte schließen und erneut öffnen.";
    }else if(current())$("minderror").textContent=err.message;
  }
};
$("wipe").onclick=()=>changeMemory({action:"wipe"});
$("searchform").onsubmit=e=>{e.preventDefault();loadMemory();};
$("factform").onsubmit=e=>{e.preventDefault();changeMemory({action:"add",kind:$("kind").value,body:$("fact").value});};
