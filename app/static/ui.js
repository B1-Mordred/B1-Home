"use strict";
const $ = id => document.getElementById(id);
let pasted=false;
let active=false, busy=false, req=null, output=new Audio(), playback=Promise.resolve(), generation=0;
let stream=null,ctx=null,manual=false,recording=false,frames=[],silence=0,voiced=false;
let voiceSerial=null,followToken="",outputId=null;
let sending=false,waking=false,queue=[],epoch=0,entries=[],announced=new Set();

function error(e) { if(e.name!=="AbortError") $("alerts").textContent=e.message; }
async function api(path, body, signal, headers={}) {
  const args={signal,cache:"no-store",headers};
  if(body!==undefined) {
    args.method="POST";
    if(body instanceof Int16Array) args.body=body;
    else {args.body=JSON.stringify(body);args.headers={...headers,"Content-Type":"application/json"};}
  }
  const r=await fetch("/api/"+path,args);
  if(!r.ok) {
    if(r.status===401 && active) signed(false);
    const msg=await r.json().catch(()=>({}));
    throw new Error(msg.error?.message || "Lokaler Dienst nicht erreichbar.");
  }
  return r;
}
function signed(ok) {
  active=ok;
  $("main").hidden=$("logout").hidden=!ok;
  if(!ok)$("allStop").hidden=true;
  $("gate").hidden=ok;
  window.consoleUI.session(ok);
  if(ok){ refresh(); notes(); }
  else { window.pinScope?.(null);window.voiceUI?.reset();window.deskReset?.();clearLibrary();stop(); closeMic(); $("wake").checked=false; $("feed").querySelectorAll("article").forEach(e=>e.remove());
    $("welcome").hidden=false; $("entries").replaceChildren(); entries=[]; $("question").value=$("body").value=""; $("alerts").textContent=""; }
}
$("login").onsubmit=async e=>{
  e.preventDefault();
  try{await api("login",{code:$("code").value.trim()});$("autherror").textContent="";signed(true);}
  catch(err){$("autherror").textContent=err.message;} finally {$("code").value="";}
};
$("logout").onclick=async()=>{stop();try{await api("logout",{});signed(false);}catch(e){error(e);}};
$("reset").onclick=async()=>{stop();try{await api("reset",{});$("feed").querySelectorAll("article").forEach(i=>i.remove());
  cleanFeed();$("alerts").textContent="";}catch(e){error(e);}};

async function refresh(){
  if(!active)return;
  try {
    const s=await (await api("status")).json();
    if(!active)return;
    for(const id of ["fast","hermes","quality","voice","search"]){
      $(id).classList.toggle("live",!!s[id]);$(id).parentNode.title=s[id]?"Bereit":"Nicht bereit";
    }
    if(s.memory)showMode(s.memory);
    $("allStop").hidden=!s.stopAvailable;
    $("allStop").textContent=s.stopped?"Stopp aktiv":"Notstopp";
    window.voiceUI?.status(s);
    $("network").textContent=s.remote?"Externe Analyse":"Lokal auf B1";
    $("searchState").textContent=s.webEnabled?(s.search?"Öffentlich":"Nicht bereit"):"Aus";
    $("network").classList.toggle("remote",s.remote);
    $("engine").textContent=s.remote?"Externer Hub":"Qwen4 · Strata";
    const p=s.progress, label={cpu:"Basis bereit",agent:"Hermes wird eingerichtet",embeddings:"Vektormodell wird eingerichtet",voice:"Sprachmodelle",gpu:"Qwen4 wird vorbereitet",ready:"Installation abgeschlossen",error:"Einrichtung prüfen",degraded:"Teilbetrieb · ./b1 doctor"};
    $("step").textContent=label[p.stage] || "Kurzchat";
    $("progress").hidden=!p.total || p.done>=p.total;
    $("progress").value=p.total?p.done/p.total:0;
    $("storage").textContent=[p.free?Math.round(p.free/1e9)+" GB frei":"",p.vram?p.vram+" MiB VRAM":"",p.files?p.files+" Dateien geprüft":"",p.gpu?"GPU geprüft":"",s.fast?"Kurzchat bereit":"Kurzchat aus"].filter(Boolean).join(" · ");
    $("wake").disabled=$("speak").disabled=!s.voice&&!stream;
    if(s.voiceMode==="locked")$("wake").disabled=true;
    window.consoleUI.status(s);
  }catch(e){error(e);}
}
$("mode").onchange=()=>{
  $("question").placeholder=$("mode").value==="web"?"Öffentliche Suche · keine privaten Daten eingeben":"Nachricht oder /web Suchbegriff …";
};
function bubble(user,label,text){
  $("welcome").hidden=true;
  const a=document.createElement("article"),p=document.createElement("p"),tag=document.createElement("small");
  tag.textContent=label;p.textContent=text;
  if(user)a.className="user";else a.append(tag);
  a.append(p);$("feed").append(a);
  $("feed").scrollTop=$("feed").scrollHeight;
  if(text)window.consoleUI.caption(text);
  return [tag,p];
}
let finishSound=null;
function stop(){
  generation++;req?.abort();output.pause();if(finishSound)finishSound();
  playback=Promise.resolve();$("cancel").hidden=true;window.consoleUI.phase();
}
function interruptOutput(id){
  if(id&&id===outputId){output.pause();finishSound?.();}
}
function say(sentence,serial=null,slot="0",sink=$("output").value){
  if(!$("speak").checked||!sentence.trim())return;
  const mark=generation;
  playback=playback.then(async()=>{
    if(mark!==generation)return;
    const r=await api("audio/tts",{text:sentence},undefined,serial?{"X-B1-Voice":serial,"X-B1-Slot":slot}:{});
    if(mark!==generation)return;
    const url=URL.createObjectURL(await r.blob());
    if(mark!==generation){URL.revokeObjectURL(url);return;}
    outputId=r.headers.get("X-B1-Playback");
    if(outputId)$("cancel").hidden=false;
    try {
      output.src=url;
      if(output.setSinkId)await output.setSinkId(sink);
      if(mark!==generation)return;
      await new Promise((resolve,reject)=>{
        finishSound=resolve;output.onended=resolve;output.onerror=()=>reject(new Error("Audioausgabe fehlgeschlagen."));
        output.play().catch(reject);
      });
    } finally {finishSound=null;outputId=null;if(!busy)$("cancel").hidden=true;URL.revokeObjectURL(url);}
  }).catch(error);
}
$("speak").onchange=()=>{if(!$("speak").checked){output.pause();finishSound?.();}};
async function submit(text,source="typed"){
  if(!text.trim()||busy||recording||sending&&source!=="voice")return;
  busy=true;$("send").disabled=true;$("cancel").hidden=false;$("alerts").textContent="";
  req=new AbortController();const mark=generation;window.consoleUI.phase();
  bubble(true,"",text);const [tag,p]=bubble(false,"Wird verarbeitet …","");
  try {
    const res=await api("chat",{prompt:text.trim(),mode:$("mode").value,source},req.signal);
    const reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer="",speech="",end=false,readOut=true;
    while(true){
      const chunk=await reader.read();if(mark!==generation)return;if(chunk.done)break;
      buffer+=chunk.value;const records=buffer.split("\n\n");buffer=records.pop();
      for(const row of records){
        if(!row.startsWith("data: "))continue;
        if(row==="data: [DONE]"){end=true;continue;}
        const obj=JSON.parse(row.slice(6));
        if(obj.error)throw new Error(obj.error);
        if(obj.route==="desk"||obj.route==="web")readOut=false;
        if(obj.route)tag.textContent=({fast:"JARVIS · LFM3",analysis:"JARVIS · Hermes",web:"Web · Quellen",desk:"JARVIS · Projekt"})[obj.route];
        if(obj.personalDesk&&obj.route===undefined&&tag.textContent==="JARVIS · Projekt")p.parentNode.append(actionButton("Persönliche Autonomie öffnen",()=>window.goWorkspace("life")));
        if(obj.workplace&&obj.route===undefined&&tag.textContent==="JARVIS · Projekt")p.parentNode.append(actionButton("Arbeitsplatz öffnen",()=>window.goWorkspace("world")));
        if(obj.flowDraft&&obj.route===undefined&&tag.textContent==="JARVIS · Projekt")
          p.parentNode.append(actionButton("Ablauf prüfen",()=>window.openFlow(obj.flowDraft)));
        if(obj.memory)feedbackBox(p.parentNode,obj.memory);
        if(obj.refs)window.showEvidence?.(p.parentNode,obj.refs);
        if(obj.forget){$("find").value=obj.forget;$("knowledge").click();}
        if(obj.sources) {
          const list=document.createElement("ol");
          list.className="sources";
          for(const row of obj.sources){
            const u=new URL(row.url);
            if(u.protocol!=="https:"||u.port||u.username||u.password)continue;
            const item=document.createElement("li"),link=document.createElement("a"),quote=document.createElement("p");
            link.href=u.href;link.rel="noopener noreferrer";link.target="_blank";link.referrerPolicy="no-referrer";
            link.textContent=u.hostname;
            const title=document.createElement("strong");title.textContent=row.title;
            quote.textContent="„"+row.excerpt+"“";
            item.append(link,title,quote);list.append(item);
          }
          p.parentNode.append(list);$("feed").scrollTop=$("feed").scrollHeight;
        }
        if(obj.text){
          p.textContent+=obj.text;$("feed").scrollTop=$("feed").scrollHeight;
          window.consoleUI.caption(p.textContent);
          if(!readOut)continue;
          speech+=obj.text;
          const match=speech.match(/^([\s\S]*?[.!?])\s+/);
          if(match && !speech.includes("\x60\x60\x60")){say(match[1]);speech=speech.slice(match[0].length);}
        }
      }
    }
    if(!end)throw new Error("Antwort abgebrochen.");
    if(generation===mark){say(speech);await playback;}
  }catch(e){
    tag.textContent=e.name==="AbortError"?"Abgebrochen":"Nicht ausgeführt";error(e);
  }finally{busy=false;req=null;$("cancel").hidden=true;$("send").disabled=false;waking=false;queue=[];window.consoleUI.phase();}
}
$("cancel").onclick=stop;
$("composer").onsubmit=e=>{e.preventDefault();if(!busy&&!recording&&!sending){const t=$("question").value;$("question").value="";submit(t,pasted?"paste":"typed");pasted=false;}};
$("question").onpaste=$("question").ondrop=()=>{pasted=true;};
$("question").oninput=()=>{if(!$("question").value)pasted=false;};
$("question").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("composer").requestSubmit();}};
document.querySelectorAll("[data-text]").forEach(b=>b.onclick=()=>submit(b.dataset.text));

async function notes(){
  try{
    const list=await (await api("notes")).json();if(!active)return;entries=list;
    $("entries").replaceChildren();
    for(const n of entries){
      const p=document.createElement("p"),del=document.createElement("button");
      p.textContent=n.body;del.textContent="Löschen";del.onclick=()=>preview({delete:n.id});
      if(n.due){const d=document.createElement("small");d.textContent=new Date(n.due).toLocaleString("de-DE");p.append(d);}
      p.append(document.createElement("br"),del);$("entries").append(p);
    }
  }catch(e){error(e);}
}
async function preview(data){
  try{
    const action=await (await api("notes",data)).json();
    $("preview").textContent=action.body+(action.due?"\n"+new Date(action.due).toLocaleString("de-DE"):"");
    $("confirmTitle").textContent=action.remove?"Eintrag löschen?":"Eintrag lokal speichern?";
    const dialog=$("confirm");dialog.returnValue="no";dialog.showModal();
    dialog.onclose=async()=>{
      if(dialog.returnValue!=="yes")return;
      try{await api("notes",{confirm:action.token});$("notes").reset();await notes();}catch(e){error(e);}
    };
  }catch(e){error(e);}
}
$("notes").onsubmit=e=>{e.preventDefault();preview({body:$("body").value,due:$("due").value?new Date($("due").value).getTime():0});};
function tick(){
  $("clock").textContent=new Date().toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"});
  for(const n of entries) if(active && n.due && n.due<=Date.now()&&!announced.has(n.id)){
    announced.add(n.id);bubble(false,"Erinnerung",n.body);
  }
}
tick();
setInterval(tick,1000);

function micState(){
  $("mic").setAttribute("aria-pressed",String(recording));
  $("mic").querySelector("span").textContent=recording?"Fertig":"Sprechen";
  window.consoleUI.phase();
  $("listening").textContent=recording?"Aufnahme läuft …":!stream?"Mikrofon aus":
    window.voiceUI?.replyOpen()?"Rückfrage ohne „Hey Jarvis“ möglich":"Warte auf „Hey Jarvis“";
}
async function devices(){
  if(!navigator.mediaDevices)return;
  const list=await navigator.mediaDevices.enumerateDevices();
  for(const id of ["input","output"]){
    const select=$(id),value=select.value;
    select.length=1;
    list.filter(d=>d.kind==="audio"+id&&d.deviceId&&d.deviceId!=="default").forEach(d=>select.add(new Option(d.label||"Gerät "+select.length,d.deviceId)));
    if([...select.options].some(o=>o.value===value))select.value=value;
  }
  $("output").disabled=!output.setSinkId;
  window.voiceUI?.inputs(list);
}
function closeMic(){
  voiceSerial=null;window.voiceUI?.closeInputs();
  epoch++;recording=manual=waking=false;queue=[];frames=[];
  if(stream){stream.getTracks().forEach(t=>t.stop());api("audio/release",{}).catch(()=>{});}
  stream=null;ctx?.close().catch(()=>{});ctx=null;micState();window.lightRing.input(0);
}
function combine(all){
  const raw=new Int16Array(all.length*1280);
  all.forEach((f,i)=>raw.set(f,i*1280));
  return raw;
}
function record(button,follow="",prefix=[]){
  followToken=follow;
  manual=button;recording=true;voiced=!!follow;silence=0;frames=prefix;queue=[];micState();
}
async function finish(){
  if(!recording)return;
  recording=false;sending=true;
  const raw=combine(frames),serial=voiceSerial,mark=generation;frames=[];micState();
  if(!$("wake").checked)closeMic();
  try{
    if(raw.length<3840)throw new Error("Bitte etwas länger sprechen.");
    if(serial){await window.voiceUI.command(raw,serial,"0",followToken);return;}
    const r=await (await api("audio/stt",raw)).json();
    if(mark!==generation)return;
    if(r.text && active)await submit(r.text,"voice");else if(active)throw new Error("Keine Sprache erkannt.");
  }catch(e){error(e);}finally{sending=false;window.consoleUI.phase();}
}
async function frame(samples){
  if(!stream||busy||sending)return;
  const mean=Math.sqrt(samples.reduce((k,n)=>k+n*n,0)/samples.length);
  if(recording)window.lightRing.input(Math.min(mean/2600,1));
  if(recording){
    frames.push(samples);if(mean>460){voiced=true;silence=0;}else silence++;
    if(frames.length>=375||(!manual&&((voiced&&silence>12)||(!voiced&&frames.length>70))))await finish();
  }else if($("wake").checked){
    queue.push(samples);if(queue.length>10)queue.shift();
    if(waking||queue.length<2)return;
    const mark=epoch;waking=true;
    try{
      const prefix=queue.splice(0);
      const data=await (await api("audio/wake",combine(prefix),undefined,voiceSerial?{"X-B1-Voice":voiceSerial}:{})).json();
      if(mark===epoch){interruptOutput(data.cut);window.voiceUI?.listening("0",data);}
      if(mark===epoch&&data.awake&&!busy&&!recording)record(false,data.follow||"",data.follow?[...prefix,...queue]:[]);
    }catch(e){$("wake").checked=false;closeMic();error(e);}finally{waking=false;}
  }
}
async function openMic(button){
  if(stream){if(button)record(true);return;}
  if(busy||sending||ctx)return;
  const mark=epoch;
  $("alerts").textContent="";
  try{
    if(!navigator.mediaDevices)throw new Error("Mikrofonzugriff nur über localhost.");
    ctx=new AudioContext();window.consoleUI.phase();await ctx.resume();
    if(mark!==epoch)return;
    await ctx.audioWorklet.addModule("/mic.js");
    if(mark!==epoch)return;
    const id=$("input").value;
    const source=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,channelCount:1,
      ...(id?{deviceId:{exact:id}}:{})}});
    if(mark!==epoch){source.getTracks().forEach(t=>t.stop());return;}
    stream=source;
    const lease=await (await api("audio/acquire",{})).json();
    if(mark!==epoch)return;
    voiceSerial=lease.serial||null;
    if(voiceSerial&&$("wake").checked)await window.voiceUI.extra(ctx,stream);
    if(mark!==epoch)return;
    const node=new AudioWorkletNode(ctx,"b1-pcm");node.port.onmessage=e=>frame(e.data);
    ctx.createMediaStreamSource(stream).connect(node).connect(ctx.destination);
    if(button)record(true);else micState();await devices();
  }catch(e){if(mark===epoch){$("wake").checked=false;closeMic();error(e);}}
}
$("mic").onclick=()=>recording?finish():openMic(true);
$("wake").onchange=()=>$("wake").checked?openMic(false):closeMic();
$("input").onchange=()=>{closeMic();if($("wake").checked)openMic(false);};
window.addEventListener("pagehide",closeMic);
document.addEventListener("DOMContentLoaded",()=>{
  devices().catch(()=>{});
  api("status").then(()=>signed(true)).catch(()=>signed(false));setInterval(refresh,6000);
});

// Local owner-only memory controls. Render stored text literally.
let libraryEpoch=0,pageOffset=0;
const recordTypes={episode:"Gespräch",decision:"Entscheidung",preference:"Präferenz",fact:"Fakt",person:"Person"};
function element(name,text,cls){
  const node=document.createElement(name);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;
  return node;
}
function actionButton(label,action){
  const b=element("button",label);b.type="button";b.onclick=action;return b;
}
function cleanFeed(){
  window.consoleUI.caption("");
  $("feed").querySelectorAll("article").forEach(i=>i.remove());
  $("question").value="";pasted=false;$("welcome").hidden=false;
}
function clearLibrary(){
  libraryEpoch++;$("confirm").close();$("library").close();
  for(const id of ["results","scopes","skillList","lessons","stats","minderror","preview","mindstate"])$(id).replaceChildren();
  for(const id of ["scope","find","fact"])$(id).value="";
  $("dictation").checked=$("private").checked=false;
}
function showMode(info){
  $("work").disabled=!info.desk;
  window.consoleUI.scope(info);
  window.pinScope?.(info);
  window.deskScope?.(info);
  $("knowledge").disabled=!info.enabled;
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
async function changeMemory(data){
  try{
    const preview=await (await api("knowledge",data)).json();
    $("preview").textContent=preview.label;
    $("confirmTitle").textContent="Änderung bestätigen?";
    const dlg=$("confirm");dlg.returnValue="no";dlg.showModal();
    dlg.onclose=async()=>{
      if(dlg.returnValue!=="yes")return;
      try{
        await api("knowledge",{action:"confirm",token:preview.token});
        if(["wipe","forget","forgetSkill","rollback","pause"].includes(data.action))cleanFeed();
        $("fact").value="";await loadMemory();
      }catch(e){$("minderror").textContent=e.message;}
    };
  }catch(e){$("minderror").textContent=e.message;}
}
function showSkills(list){
  $("workflowTitle").textContent="Gelernte Skills · "+list.length;
  const box=$("skillList");box.replaceChildren();
  if(!list.length)box.append(element("p","Noch keine geprüften Abläufe in diesem Projekt."));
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
  const mark=++libraryEpoch;
  $("minderror").textContent="";
  try{
    const state=await (await api("knowledge?q="+encodeURIComponent($("find").value)+"&offset="+offset)).json();
    if(mark!==libraryEpoch||!active)return;
    pageOffset=offset;showMode(state);
    $("scope").value=state.project;$("private").checked=state.private;$("dictation").checked=state.voiceMemory;
    $("minderror").textContent=state.message;
    $("scopes").replaceChildren(...(state.scopes||[]).map(s=>new Option(s,s)));
    $("mindcontents").hidden=state.private||!state.enabled;
    for(const id of ["results","skillList","lessons","stats"])$(id).replaceChildren();
    if($("mindcontents").hidden)return;
    const count=Object.values(state.counts).reduce((a,b)=>a+b,0);
    $("stats").textContent=count+" Einträge · "+(state.encoder?state.indexed+" mit Vektor":"Nur Volltext")+
       " · "+(state.learning?(state.lab?state.pending+" Lernaufgaben offen":"Labor nicht bereit"):"Lernen aus");
    showSkills(state.skills);
    $("workflows").hidden=!state.learning;
    if(!state.errors.length)$("lessons").append(element("small","Keine offenen Fehler vermerkt."));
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
    if(!state.items.length)$("results").append(element("p","Keine passenden Erinnerungen."));
    $("prev").disabled=!offset;$("next").disabled=!state.more;
  }catch(e){$("minderror").textContent=e.message;}
}
$("knowledge").onclick=()=>{$("library").showModal();loadMemory();};
$("updateMind").onclick=()=>loadMemory(pageOffset);
$("prev").onclick=()=>loadMemory(Math.max(0,pageOffset-20));
$("next").onclick=()=>loadMemory(pageOffset+20);
$("settings").onsubmit=async e=>{
  e.preventDefault();
  try{
    const state=await (await api("knowledge",{action:"settings",project:$("scope").value.trim(),
          private:$("private").checked,voiceMemory:$("dictation").checked})).json();
    window.deskReset?.();cleanFeed();showMode(state);$("find").value=$("fact").value="";await loadMemory();
  }catch(err){$("minderror").textContent=err.message;}
};
$("wipe").onclick=()=>changeMemory({action:"wipe"});
$("searchform").onsubmit=e=>{e.preventDefault();loadMemory();};
$("factform").onsubmit=e=>{e.preventDefault();changeMemory({action:"add",kind:$("kind").value,body:$("fact").value});};
