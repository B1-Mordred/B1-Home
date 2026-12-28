"use strict";
(()=>{
  const panel=$("characterPanel"),editor=$("characterEditor"),selector=$("characterProfiles");
  const field=name=>$("character"+name[0].toUpperCase()+name.slice(1));
  const keys=["name","soul","tone","length","wit","humor","curiosity","initiative","directness","pause","room","voice","speaker","speed","variation","volume"];
  let settings, voices=[], defaults, revision=0, pending=false, player=null;
  let baseRevision=null, dirty=false;
  const message=text=>$("characterMessage").textContent=text;
  const resetNotice=document.createElement("small");
  resetNotice.id="characterResetNotice";
  resetNotice.hidden=true;
  resetNotice.textContent="„Übernehmen“ ersetzt alle Persönlichkeitsprofile auf B1, löscht eigene Kopien und übernimmt den Aktivierungstext für alle Eingänge.";
  field("save").parentElement.after(resetNotice);
  const conflict=document.createElement("small");
  conflict.id="characterConflict";
  conflict.setAttribute("role","alert");
  conflict.hidden=true;
  conflict.textContent="Profilstand veraltet. Dein Entwurf bleibt hier sichtbar. Kopiere wichtige Änderungen, klappe „Stimme & Persönlichkeit“ zu und öffne den Bereich erneut.";
  resetNotice.after(conflict);
  function stale(){
    window.cancelSetting(panel);
    field("save").disabled=field("reset").disabled=true;
    resetNotice.hidden=true;conflict.hidden=false;
    message(conflict.textContent);
  }
  editor.addEventListener("input",()=>{dirty=true;});
  const more=$("moreVoice"),extra=$("voiceOptions"),arc=$("tempoHit");
  function expand(on){
    extra.hidden=!on;more.setAttribute("aria-expanded",String(on));
    more.textContent=(on?"− ":"+ ")+"Weitere Optionen";
  }
  more.onclick=()=>{
    expand(extra.hidden);
    if(!extra.hidden)extra.scrollIntoView({block:"nearest"});
  };
  function locate(id,focus){
    const node=$(id);
    if(extra.contains(node))expand(true);
    focus(node);
  }
  function adjust(e){
    const b=$("tempoArc").getBoundingClientRect();
    const a=Math.atan2(e.clientX-b.left-b.width/2,b.top+b.height/2-e.clientY);
    const input=field("speed");
    input.value=Math.round(100+a*80/(3*Math.PI));
    input.dispatchEvent(new Event("input",{bubbles:true}));
  }
  arc.onpointerdown=e=>{arc.setPointerCapture(e.pointerId);adjust(e);};
  arc.onpointermove=e=>{if(arc.hasPointerCapture(e.pointerId))adjust(e);};
  let previewEpoch=0,playing="";
  function stopPreview(){
    previewEpoch++;
    playing="";
    if(!player)return;
    const old=player;player=null;old.pause();URL.revokeObjectURL(old.src);
    field("preview").textContent="Hörprobe";
    field("previewCue").textContent="Bestätigung testen";
  }
  function display(){
    const row=settings.profiles[settings.active];
    $("tempoTick").setAttribute("transform","rotate("+((row.speed-100)*6.75)+" 160 160)");
    for(const key of ["wit","speed","volume","variation"]){
      const value=row[key]===0?"aus":row[key]+" %";
      $(key+"Value").textContent=value;
      field(key).setAttribute("aria-valuetext",value);
    }
    const count=voices.find(v=>v.id===row.voice)?.count||1;
    $("speakerNumber").hidden=count===1;
    const names=["Amüsiert","Ärgerlich","Angewidert","Angetrunken","Neutral","Müde","Überrascht","Flüsternd"];
    const emotional=row.voice==="de_DE-thorsten_emotional-medium";
    if(field("speaker").dataset.model!==row.voice){
      field("speaker").replaceChildren(...Array.from({length:count},(_,n)=>new Option(
        emotional?names[n]:"Stimme "+(n+1),n)));
      field("speaker").dataset.model=row.voice;
    }
    field("speaker").value=String(row.speaker);
    field("remove").disabled=settings.profiles.length===1;
    field("new").disabled=settings.profiles.length>=8;
    field("previewCue").disabled=!row.cues.length;
  }
  function render(){
    stopPreview();
    const row=settings.profiles[settings.active];
    selector.replaceChildren(...settings.profiles.map((p,i)=>new Option(p.name,i)));
    selector.value=String(settings.active);
    const list=field("voice");
    list.replaceChildren(...voices.map(v=>new Option(v.id.replace(/^de_[A-Z]{2}-/,"").replaceAll("_"," "),v.id)));
    field("speaker").dataset.model="";
    if(!voices.some(v=>v.id===row.voice))list.add(new Option(row.voice+" · lokal prüfen",row.voice));
    for(const key of keys)field(key).value=row[key];
    field("cues").value=row.cues.join("\n");
    field("wake").value=settings.wake;
    display();
  }
  for(const key of keys)field(key).oninput=()=>{
    if(!settings)return;
    const row=settings.profiles[settings.active],input=field(key);
    row[key]=key==="speaker"?Number(input.value):input.type==="range"?input.valueAsNumber:input.value;
    if(key==="name")selector.selectedOptions[0].textContent=input.value;
    if(key==="voice")row.speaker=row.voice==="de_DE-thorsten_emotional-medium"?4:0;
    display();message("");
  };
  field("wake").oninput=()=>{settings.wake=field("wake").value.trim();message("");};
  field("cues").oninput=()=>{
    const list=field("cues").value.split("\n").map(line=>line.trim()).filter(Boolean);
    settings.profiles[settings.active].cues=list;
    display();message("");
  };
  selector.onchange=()=>{dirty=true;settings.active=Number(selector.value);render();message("");};
  field("new").onclick=()=>{
    if(settings.profiles.length>=8)return;
    dirty=true;
    const row=structuredClone(settings.profiles[settings.active]);
    let n=1;
    while(settings.profiles.some(p=>p.name.toLowerCase()==="profil "+n))n++;
    row.name="Profil "+n;
    settings.active=settings.profiles.push(row)-1;
    render();field("name").select();
  };
  field("remove").onclick=()=>{
    if(settings.profiles.length<=1)return;
    dirty=true;
    settings.profiles.splice(settings.active,1);settings.active=0;render();
    message("Entfernen wird erst mit Übernehmen gespeichert.");
  };
  field("reset").onclick=async()=>{
    if(!settings||pending||!panel.open)return;
    const mark=revision;
    const accepted=await window.askSetting(panel,"Drei Werksprofile laden?",
      "Der aktuelle Entwurf geht sofort verloren. Der Aktivierungstext wird auf „Hey Jarvis“ gesetzt. "+resetNotice.textContent);
    if(!accepted||mark!==revision||!active||!panel.open||pending||!conflict.hidden)return;
    dirty=true;
    settings=structuredClone(defaults);render();resetNotice.hidden=false;
    message("Vorgaben im Entwurf. Schließe den Bereich ohne Übernehmen, um die gespeicherten Profile zu behalten.");
  };
  async function send(action){
    if(pending||!active||!panel.open||(action==="save"&&!conflict.hidden))return;
    if(action==="save"&&!baseRevision){stale();return;}
    if(action!=="get"){
      const bad=settings.profiles.find(row=>row.cues.length>16||row.cues.some(
        s=>s.length>48||!(/^\p{L}[\p{L} .,!?'’…-]*$/u.test(s))||s.match(/\p{L}+/gu).length>5));
      if(bad){message(bad.name+" · Bis zu 16 kurze Bestätigungen mit je 5 Wörtern. Nur Buchstaben und Satzzeichen.");return;}
      const duplicate=settings.profiles.find(row=>new Set(row.cues.map(
        s=>s.toLowerCase().match(/\p{L}+/gu).join(" "))).size!==row.cues.length);
      if(duplicate){message(duplicate.name+" · Doppelte Bestätigung entfernen.");return;}
    }
    const mark=revision,epoch=previewEpoch;
    pending=true;lock(true);message(action==="get"?"Lokale Stimmen werden geladen …":"");
    try{
      const body=action==="get"?{action}:{action,settings};
      if(action==="save")body.revision=baseRevision;
      const response=await api("character",body);
      if(!active||!panel.open||mark!==revision)return;
      if(action==="get"){
        const data=await response.json();
        if(mark!==revision)return;
        ({settings,voices,defaults}=data);
        $("characterRules").textContent="Im aktiven Profil · "+data.traits;
        saved(data.revision);render();editor.hidden=false;
        window.consoleUI.seat();
        requested?.();requested=null;
        message(voices.length?"":"Sprachdienst noch nicht bereit. Einstellungen sind lokal verfügbar.");
      }else if(action==="preview"||action==="previewCue"){
        const blob=await response.blob();
        if(mark!==revision||epoch!==previewEpoch||document.hidden)return;
        playing=action;
        const audio=player=new Audio(URL.createObjectURL(blob));
        audio.onended=audio.onerror=()=>{if(player===audio)stopPreview();};
        if(audio.setSinkId)await audio.setSinkId($("output").value);
        if(player!==audio)return;
        await audio.play();if(player===audio)field(action).textContent="Hörprobe stoppen";
      }else{
        const result=await response.json();
        if(mark!==revision)return;
        $("characterRules").textContent="Im aktiven Profil · "+result.traits;
        saved(result.revision);await refresh();
        if(mark!==revision||!active||!panel.open||!conflict.hidden)return;
        micState();
        message("Gespeichert. Aktives Profil · "+settings.profiles[settings.active].name);
      }
    }catch(e){
      if(mark!==revision)return;
      stopPreview();
      if(e.reason==="character_changed")stale();
      else message(e.message);
    }
    finally{if(mark===revision){pending=false;lock(false);}}
  }
  function lock(value){
    // Keep the live ring and learning consent reachable during a voice request.
    for(const n of editor.querySelectorAll(".voiceSheet,#voiceOptions,#characterPreview,#tempoArc"))n.toggleAttribute("inert",value);
  }
  for(const action of ["preview","previewCue"]){
    field(action).onclick=()=>{
      const toggle=action===playing;
      stopPreview();
      if(!toggle)send(action);
    };
  }
  field("save").onclick=()=>{stopPreview();send("save");};
  let requested=null;
  window.characterUI={
    show:(id,focus)=>{
      if(panel.hidden)return;
      if(panel.open&&!editor.hidden){locate(id,focus);return;}
      requested=()=>locate(id,focus);
      panel.open=true;
    },
    changed:()=>{
      if(!panel.open||!settings||editor.hidden)return;
      // A voice command could concern another active profile. Never rebase a draft.
      if(dirty||pending||!conflict.hidden){stale();return;}
      window.cancelSetting(panel);
      send("get");
    }
  };
  function saved(version){
    baseRevision=version;dirty=false;
    resetNotice.hidden=true;
  }
  panel.ontoggle=()=>{
    window.cancelSetting(panel);resetNotice.hidden=true;
    baseRevision=null;dirty=false;conflict.hidden=true;
    field("save").disabled=field("reset").disabled=false;
    revision++;pending=false;editor.hidden=true;stopPreview();settings=undefined;message("");
    expand(false);window.consoleUI.seat();
    if(panel.open){$("preferences").scrollTop=0;send("get");}
    else{requested=null;$("characterRules").textContent="";field("soul").value="";field("cues").value="";field("wake").value="";selector.replaceChildren();}
  };
  document.addEventListener("visibilitychange",()=>{if(document.hidden)stopPreview();});
  window.addEventListener("pagehide",stopPreview);
})();
