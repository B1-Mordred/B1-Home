"use strict";
window.cinemaUI=(()=>{
  const dialog=$("cinemaPanel"),grid=$("cinemaGrid"),now=$("cinemaNow"),info=$("cinemaNotice");
  let project="",setupOnly=false,devicesOnly=false,setupBlock="",version=0,search=0,start=0,picked=null,targets=[],polling=false;
  // Per document, including a duplicated tab. Never store this in the browser.
  const tab=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
  const channel=window.BroadcastChannel?new BroadcastChannel("b1-cinema"):null;
  const changed=()=>channel?.postMessage("refresh");
  const put=(el,text)=>{el.textContent=text;};
  const make=(tag,text,cls)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text)put(el,text);return el;};
  const libraryInfo=make("output",null,"cinemaLine");
  libraryInfo.setAttribute("role","status");
  info.after(libraryInfo);
  function libraryMessage(text){
    libraryInfo.hidden=!text;
    put(libraryInfo,text);
  }
  libraryMessage("");
  const extendButton=make("button");
  extendButton.type="button";extendButton.id="cinemaExtend";extendButton.hidden=true;
  libraryInfo.after(extendButton);
  let paused=false;
  function pauseReading(){
    if(paused||!dialog.open)return;
    if(extendButton.hidden){
      if(listing===null)paused=true;
      return;
    }
    ++search;
    paused=true;
    put(extendButton,"Weiter einlesen");
    libraryMessage("Einlesen pausiert. Die bisherigen Treffer bleiben verfügbar.");
  }
  extendButton.onclick=()=>{
    if(!paused)return pauseReading();
    paused=false;
    browse(start,false,true,true);
  };
  dialog.addEventListener("close",()=>{if(!dialog.open){++search;extendButton.hidden=true;}});
  document.addEventListener("visibilitychange",()=>{if(document.hidden)pauseReading();});
  function message(text,reason){
    const light=$("cinemaLight");
    if(reason==="cinemaLight"){
      light.setAttribute("aria-invalid","true");
      light.setAttribute("aria-describedby",info.id);
      text+=" Ohne Kinolicht abspielen? Häkchen bei „Kinolicht“ entfernen und „Abspielen“ wählen.";
    }else{
      light.removeAttribute("aria-invalid");
      light.removeAttribute("aria-describedby");
    }
    put(info,text);
  }
  const target=()=>targets.find(t=>t.id===$("cinemaTarget").value);
  const call=async(op,data={})=>{
    const mark=version,scope=project;
    const json=await(await api("cinema",{op,project,tab,...data})).json();
    // Closing device administration clears the picker, but a player with
    // regular rights can still be waiting for its own acknowledged event.
    if(mark!==version&&!(op==="event"&&scope===project&&!adminPlayer&&data.id===player.id()))
      throw new DOMException("Abgebrochen","AbortError");
    return json;
  };
  const safe=fn=>async e=>{
    const el=e?.currentTarget;
    const button=el?.tagName==="BUTTON";
    if(button){
      if(el.disabled||el.hasAttribute("aria-busy"))return;
      el.setAttribute("aria-busy","true");
    }
    const mark=version;
    message("");
    try{await fn(e);}catch(err){if(mark===version&&err.name!=="AbortError")message(err.message,err.reason);}
    finally{if(button)el.removeAttribute("aria-busy");}
  };
  let listing=null,playback=0;
  function sync(revision){
    if(listing!==null&&listing!==revision&&dialog.open){
      browse(start,false,true);
    }
  }
  const player=window.mediaPlayer("/api/cinema/watch/",async d=>{
    try{
      const reply=await call("event",d);
      if(d.state==="stopped"&&d.id===player.id()){
        playback++;release();changed();sync(reply.revision);
      }
      return reply;
    }catch(error){if(d.id===player.id())release();throw error;}
  });
  let lease=null,adminPlayer=false;
  function release(){
    player.clear();adminPlayer=false;
    lease?.controller.abort();lease=null;
  }
  function display(local){
    if(!local?.owner){release();return;}
    if(local.id===player.id()){player.show(local);return;}
    if(lease?.id===local.id)return;
    release();
    adminPlayer=!!local.adminRequired;
    if(!navigator.locks){player.show(local);return;}
    // A buffered file can still play after HTTP revocation. Serialize native players too.
    const controller=new AbortController(),signal=controller.signal;
    lease={id:local.id,controller};
    navigator.locks.request("b1-cinema-"+local.lane,{signal},async()=>{
      const active=(await call("current")).players.find(p=>p.id===local.id&&p.owner);
      if(signal.aborted)return;
      if(!active){release();return;}
      player.show(active);
      await new Promise(done=>signal.addEventListener("abort",done,{once:true}));
    }).catch(error=>{
      if(!signal.aborted){release();message(error.message);}
    });
  }
  if(channel)channel.onmessage=()=>{if(lease||player.id()||dialog.open)poll();};
  addEventListener("pagehide",()=>{playback++;release();});
  const buttons={probe:"Fähigkeiten prüfen",pair:"TV koppeln",wake:"Einschalten",off:"Ausschalten",plex:"Plex öffnen",
    mute:"Ton an / aus",louder:"Lauter",quieter:"Leiser",hdmi:"HDMI"};
  const labels={movie:"Film",episode:"Serie",track:"Musik",photo:"Foto"};
  function time(ms){const n=Math.floor(ms/1000);return Math.floor(n/60)+"∶"+String(n%60).padStart(2,"0");}
  function button(text,run){
    const b=make("button",text);b.type="button";b.onclick=safe(run);return b;
  }
  function artwork(r){
    const box=make("div",null,"cinemaArt");
    box.append(make("span",labels[r.kind]));
    if(r.art){
      const cover=make("img");cover.alt="";cover.loading="lazy";
      const path="cinema/art/"+r.source+"/"+r.id;
      cover.onerror=()=>cover.remove();box.append(cover);
      if(!deviceAccess.active())cover.src="/api/"+path;
      else{
        // Keep the tab confirmation out of image URLs and the media service.
        const mark=version;
        api(path).then(reply=>reply.blob()).then(blob=>{
          if(mark!==version||!cover.isConnected||!deviceAccess.active())return;
          if(!/^image\/(jpeg|png|webp)$/.test(blob.type))return cover.remove();
          const reader=new FileReader();
          reader.onload=()=>{if(mark===version&&deviceAccess.active())cover.src=reader.result;};
          reader.readAsDataURL(blob);
        }).catch(()=>cover.remove());
      }
    }
    return box;
  }
  async function choose(row){
    pauseReading();
    picked=row;
    const panel=$("cinemaDetails");
    panel.hidden=false;
    $("cinemaArt").replaceChildren(artwork(row));
    put($("cinemaTitle"),row.title);
    put($("cinemaSynopsis"),row.description);
    const audio=$("cinemaTrack");audio.replaceChildren(new Option("Standard","0"));
    formats(true);
    $("cinemaPlay").disabled=$("cinemaResume").disabled=true;
    $("cinemaResume").hidden=row.kind==="photo"||!row.offset;
    put($("cinemaMeta"),[row.library,row.year,row.genres].filter(Boolean).join(" · "));
    panel.scrollIntoView({block:"nearest"});
    const detail=await call("details",{source:row.source,id:row.id});
    if(picked!==row)return;
    Object.assign(row,detail,{offset:detail.offset??row.offset??0});
    const tile=[...grid.children].find(el=>el.item===row);
    if(tile)progress(tile,row);
    $("cinemaResume").hidden=row.kind==="photo"||!row.offset;
    put($("cinemaResume"),"Weiter ab "+time(row.offset));
    put($("cinemaMeta"),[row.library,row.year,row.genres,row.rating?"★ "+row.rating:"",row.height?row.height+"p":"",
      row.video,row.kind!=="photo"&&row.duration?time(row.duration):"",row.cast].filter(Boolean).join(" · "));
    if(row.audio?.length)audio.replaceChildren(...row.audio.map((n,i)=>new Option((i+1)+" · "+n,i)));
    formats(true);
    $("cinemaPlay").disabled=$("cinemaResume").disabled=false;
  }
  function progress(tile,row){
    tile.querySelector("[data-progress]")?.remove();
    if(!row.offset||row.kind==="photo")return;
    const mark=row.duration?make("progress"):make("small","Weiter ab "+time(row.offset));
    mark.dataset.progress="";
    if(row.duration){mark.value=row.offset;mark.max=row.duration;}
    tile.append(mark);
  }
  function render(data,reuse=false){
    if(!reuse)grid.replaceChildren();
    listing=data.revision??null;
    const tiles=new Map(Array.from(grid.children,b=>[b.item.id,b]));
    let i=0;
    for(const row of data.items){
      const same=tiles.get(row.id);
      if(same&&["title","art","year","rating","kind","library"].every(k=>same.item[k]===row[k])){
        same.item=row;
        progress(same,row);
        if(grid.children[i]!==same)grid.insertBefore(same,grid.children[i]||null);
        i++;
        continue;
      }
      const b=button("",()=>choose(b.item));b.className="cinemaTile";
      b.append(artwork(row),make("strong",row.title),make("small",[row.library,row.year,row.rating?"★ "+row.rating:""].filter(Boolean).join(" · ")));
      b.item=row;
      progress(b,row);
      grid.insertBefore(b,grid.children[i++]||null);
    }
    while(grid.children.length>i)grid.lastElementChild.remove();
    $("cinemaPrev").disabled=!start;
    $("cinemaNext").disabled=start+data.items.length>=data.total;
    put($("cinemaCount"),data.total?(start+1)+"–"+(start+data.items.length)+" / "+data.total:data.pending?"Noch keine Treffer":"Keine Treffer");
    const messages=[...(data.errors||[])];
    for(const entry of data.catalogs||[]){
      const date=new Date(entry.stamp*1000).toLocaleString("de-DE",{dateStyle:"medium",timeStyle:"short",timeZone:"Europe/Berlin"});
      messages.push(entry.name+" · Lokaler Katalog vom "+date+" Uhr"+
        (entry.stale?" · Aktualisierung unvollständig. Der letzte vollständige Stand kann veraltet sein.":""));
    }
    if(data.limited)messages.push("Die Plex-Obergrenze von 50.000 Einträgen wurde erreicht.");
    const resume=(data.catalogs||[]).some(c=>c.resumable);
    extendButton.hidden=!data.pending&&!resume;
    if(!data.pending&&resume){
      paused=true;
      put(extendButton,"Weiter einlesen");
    }
    if(data.pending){
      if(data.interrupted||document.hidden)paused=true;
      messages.push((paused?"Einlesen pausiert":"Einlesen läuft")+" · "+data.indexed.toLocaleString("de-DE")+" Titel verfügbar. Treffer sind vorläufig.");
      put(extendButton,paused?"Weiter einlesen":"Einlesen pausieren");
    }
    libraryMessage(messages.join(" · "));
  }
  async function browse(offset=0,refresh=false,keep=false,extend=false){
    listing=null;
    const seq=++search;
    if(refresh)paused=false;
    if(!extend)extendButton.hidden=true;
    else put(extendButton,"Einlesen pausieren");
    libraryMessage("Bibliotheken werden gelesen …");
    const filters={query:$("cinemaSearch").value,source:$("cinemaSource").value,kind:$("cinemaKind").value,
      rating:Number($("cinemaRating").value),order:$("cinemaOrder").value};
    do{
      let result;
      try{
        result=await call("list",{...filters,start:offset,refresh,extend});
        if(seq!==search||!dialog.open)return;
        if(!result.total)offset=0;
        while(offset>0&&offset>=result.total){
          offset=Math.max(0,Math.floor((result.total-1)/36)*36);
          result=await call("list",{...filters,start:offset,extend});
          if(seq!==search||!dialog.open)return;
        }
      }catch(error){
        if(seq===search&&error.name!=="AbortError"){
          picked=null;$("cinemaDetails").hidden=true;
          start=0;render({items:[],total:0});
          libraryMessage(error.message);
        }
        return;
      }
      const selected=keep&&picked&&result.items.find(r=>r.id===picked.id&&r.source===picked.source);
      if(selected){
        selected.duration=selected.duration||picked.duration;
        Object.assign(picked,selected);
        result.items[result.items.indexOf(selected)]=picked;
        $("cinemaResume").hidden=picked.kind==="photo"||!picked.offset;
        put($("cinemaResume"),"Weiter ab "+time(picked.offset));
      }else{
        picked=null;$("cinemaDetails").hidden=true;
      }
      start=offset;render(result,extend);
      if(!result.pending||paused)return;
      // Only a visible, current search can request the next bounded block.
      refresh=false;extend=true;keep=true;
    }while(seq===search&&dialog.open&&!document.hidden);
  }
  function device(){
    const t=target();
    $("cinemaDevice").replaceChildren(...(t?.actions||[]).map(command=>button(buttons[command],async()=>{
      message(command==="pair"?"Bitte am Fernseher bestätigen …":"Verbindung wird geprüft …");
      message((await call("device",{command,target:t.id})).text);
    })));
    $("cinemaRoom").hidden=t?.type!=="browser";
    formats();
  }
  function formats(reset=false){
    const select=$("cinemaMode"),track=$("cinemaTrack"),photo=picked?.kind==="photo";
    const music=picked?.kind==="track",plex=target()?.type==="plex";
    const prior=reset?"original":select.value;
    select.hidden=track.hidden=!!photo;
    select.disabled=track.disabled=plex||!!photo;
    if(plex||photo)track.value="0";
    const alternate=Number(track.value)>0;
    select.replaceChildren();
    if(!alternate)select.add(new Option("Original","original"));
    if(!plex&&!photo){
      if(!music)select.add(new Option("Video kopieren · AAC","copy"));
      select.add(new Option(music?"Kompatibel · MP3":"Kompatibel · H.264/AAC bis 1080p","convert"));
      if([...select.options].some(o=>o.value===prior))select.value=prior;
      else select.value="convert";
    }
    let hint="Originalqualität";
    if(select.value!=="original"){
      hint=music?"MP3 · 192 kbit/s · kein freies Spulen":
        (select.value==="copy"?"Bild unverändert, Ton als AAC.":"Bild und Ton werden umgewandelt.")+
        " Kein freies Spulen und keine Untertitel.";
      if(alternate)hint="Andere Tonspur erfordert Umwandlung. "+hint;
    }
    const external=target()&&!["browser","terminal"].includes(target().type);
    put($("cinemaFormat"),[photo?"":plex?"Ton und Qualität in der Plex-App wählen.":hint,
      external?"Ein Wechsel unterbricht den bisherigen Titel am Gerät. Bei Fehler erneut auswählen.":""].filter(Boolean).join(" "));
  }
  async function play(resume){
    if(!picked||!target())return;
    message("Wiedergabe wird vorbereitet …");
    const result=await call("start",{id:picked.id,source:picked.source,target:target().id,
      audio:Number($("cinemaTrack").value),mode:$("cinemaMode").value,position:resume?picked.offset:0,
      cinema:$("cinemaLight").checked,room:$("cinemaRoom").value});
    if(result.target.type==="browser"){playback++;changed();}
    message("Start angefordert · "+result.target.name);
    await poll();
  }
  let pendingPoll=false,controlsKey="";
  function playerTime(p){
    if(p.item.kind==="photo")return p.state==="loading"?"Foto wird geladen":"Wird angezeigt";
    const state=({playing:"Läuft",paused:"Pausiert",loading:"Verbindet",stopped:"Beendet"})[p.state];
    const command=p.command?.cmd;
    const pending=command==="seek"?"Sprung zu "+time(p.command.position):command==="pause"?"Pause":"Fortsetzen";
    return state+" · "+time(p.position)+(command?" · "+pending+" ausstehend"+(p.pending>1?" ("+p.pending+")":""):"");
  }
  async function poll(){
    if(!project)return;
    if(polling){pendingPoll=true;return;}
    polling=true;
    try{
      const generation=playback;
      const result=await call("current");
      if(generation!==playback)return;
      sync(result.revision);
      const local=result.players.find(p=>p.target.type==="browser");
      display(local);
      // A periodic status update must not detach a focused button or interrupt a click.
      const key=JSON.stringify(result.players.map(({position,command,pending,pendingPosition,...other})=>other));
      if(key===controlsKey&&now.children.length===result.players.length){
        result.players.forEach((p,index)=>{
          const line=now.children[index];
          line.position=p.pendingPosition??p.position;
          put(line.querySelector(".cinemaPosition"),playerTime(p));
        });
        return;
      }
      const group=[];
      for(const p of result.players){
        const line=make("div",null,"cinemaLine");
        line.position=p.pendingPosition??p.position;
        line.append(make("strong",p.target.name+" · "+p.item.title),make("small",playerTime(p),"cinemaPosition"));
        if(p.item.kind!=="photo")line.append(make("small",window.mediaFormat(p)));
        const send=async(command,delta=0)=>{
          const args={id:p.id,command,position:line.position+delta};
          if(command==="seek")args.delta=delta;
          await call("control",args);
          changed();await poll();
        };
        if(p.target.type==="browser"&&!p.owner){
          line.append(make("small","In einem anderen Tab"));
          if(p.mode==="original")line.append(button("Hier übernehmen",async()=>{
            await call("takeover",{id:p.id});
            playback++;changed();await poll();
          }));
          else line.append(make("small","Zum Wechseln stoppen und hier fortsetzen."));
        }
        if(p.item.kind!=="photo"){
          line.append(button(p.state==="playing"?"Pause":"Weiter",()=>send(p.state==="playing"?"pause":"play")));
          if(p.mode==="original")line.append(button("−30 s",()=>send("seek",-30000)),button("+30 s",()=>send("seek",30000)));
        }
        line.append(button("Stopp",()=>send("stop")));
        if(p.warning)line.append(make("output",p.warning));
        group.push(line);
      }
      now.replaceChildren(...group);controlsKey=key;
    }catch(e){
      if(e.name!=="AbortError"){
        release();now.replaceChildren(make("output",e.message));controlsKey="";
      }
    }
    finally{polling=false;if(pendingPoll){pendingPoll=false;poll();}}
  }
  function adminEnded(){
    const keep=!!player.id()&&!adminPlayer;
    const previous=project;
    reset(keep);
    if(keep)project=previous;
  }
  function reset(keepPlayer=false){
    project="";setupOnly=false;devicesOnly=false;setupBlock="";window.mediaSetup.close();$("mediaConnect").hidden=true;
    paused=false;extendButton.hidden=true;
    version++;search++;listing=null;playback++;picked=null;targets=[];start=0;
    if(keepPlayer!==true)release();
    dialog.close();grid.replaceChildren();now.replaceChildren();controlsKey="";
    $("cinemaDetails").hidden=true;$("cinemaArt").replaceChildren();
    for(const id of ["cinemaTitle","cinemaMeta","cinemaSynopsis","cinemaCount","cinemaProfiles","cinemaTarget","cinemaDevice","cinemaTrack","cinemaFormat"])$(id).replaceChildren();
    $("cinemaAccess").hidden=$("cinemaAccessHint").hidden=$("cinemaAdminHint").hidden=true;
    $("cinemaForm").reset();$("cinemaSource").replaceChildren();
    $("cinemaRoom").value="";$("cinemaLight").checked=false;
    $("dockCinema").hidden=true;message("");libraryMessage("");
  }
  async function open(choices){
    if(!$("dockTools").hidden)$("dockToggle").click();
    if(setupOnly)return setup();
    if(!dialog.open){paused=false;dialog.showModal();}
    const opening=++search;
    const data=await call("state");
    if(opening!==search||!dialog.open)return;
    // A project switch in a second tab can precede this tab's status update.
    // Never pass filters or playback settings on to that new scope.
    if(!project||data.project!==project){reset();return;}
    const oldSource=$("cinemaSource").value;
    const old=$("cinemaTarget").value;
    targets=data.targets;
    $("cinemaAdminHint").hidden=!deviceAccess.active();
    $("cinemaAccess").hidden=$("work").disabled||deviceAccess.active();
    $("cinemaAccessHint").hidden=targets.some(t=>t.type!=="browser");
    $("cinemaAccessHint").textContent=deviceAccess.active()?
      "Adminzugang aktiv. Kein weiteres Abspielgerät verfügbar. Kopplung, Projekt und Verbindung prüfen.":
      "Kopplung und Bibliothekszugriff allein erlauben keine Wiedergabe auf einem Fernseher. Wähle „Geräte als Admin“ oder erteile eine eigene Bedienfreigabe für diesen Browser und das aktuelle Projekt.";
    $("cinemaTarget").replaceChildren(...targets.map(t=>new Option([t.display||t.name,t.room,t.note].filter(Boolean).join(" · "),t.id)));
    if(targets.some(t=>t.id===old))$("cinemaTarget").value=old;
    $("cinemaSource").replaceChildren(new Option("Alle Quellen",""),...data.sources.map(s=>new Option(s.name,s.id)));
    if(oldSource&&data.sources.some(s=>s.id===oldSource))$("cinemaSource").value=oldSource;
    else if(oldSource)message("Bisherige Quelle nicht mehr verfügbar. Filter auf alle freigegebenen Quellen zurückgesetzt.");
    put($("cinemaProfiles"),(data.voices||[]).map(v=>v.name+" · "+v.id).join(" / "));
    device();poll();
    if(choices){search++;picked=null;$("cinemaDetails").hidden=true;start=0;render({items:choices,total:choices.length});}
    else if(data.sources.length)await browse();
    else{
      search++;picked=null;start=0;$("cinemaDetails").hidden=true;
      render({items:[],total:0});
      if(devicesOnly)message("Keine Quelle im Projekt. Du kannst Fernseher und Lautsprecher einrichten. Für eine Bibliothek fehlt die Freigabe zur Quellenverwaltung.");
      else if(setupBlock)message("Keine Quelle im Projekt. "+setupBlock);
      else message("Keine Quelle im Projekt. Über „Gerät oder Quelle hinzufügen“ eine Bibliothek auswählen.");
    }
  }
  function setup(kind,ref){
    if(!project)return;
    pauseReading();
    window.mediaSetup.open(project,kind,ref,async id=>{
      if(!project)return;
      if(dialog.open){
        paused=false;await open();
        if(id&&targets.some(t=>t.id===id)){$("cinemaTarget").value=id;device();}
      }
    },setupBlock);
  }
  $("mediaConnect").onclick=$("cinemaSetup").onclick=()=>setup();
  $("openCinema").onclick=$("dockCinema").onclick=safe(()=>open());
  $("cinemaClose").onclick=()=>dialog.close();
  $("cinemaLight").onchange=()=>{
    if($("cinemaLight").hasAttribute("aria-invalid"))message("");
  };
  $("cinemaAccess").onclick=()=>{
    if(!window.management.media(project))message("Bitte die laufende Aktion beenden und den lokalen Projektzugang prüfen.");
  };
  $("cinemaTarget").onchange=device;
  $("cinemaMode").onchange=()=>formats();
  $("cinemaTrack").onchange=()=>formats(Number($("cinemaTrack").value)===0);
  $("cinemaPlay").onclick=safe(()=>play(false));$("cinemaResume").onclick=safe(()=>play(true));
  $("cinemaForm").onsubmit=safe(e=>{e.preventDefault();return browse();});
  for(const name of ["Source","Kind","Order","Rating"])$("cinema"+name).onchange=safe(()=>browse());
  $("cinemaRefresh").onclick=safe(()=>browse(0,true));
  $("cinemaPrev").onclick=safe(()=>browse(Math.max(0,start-36)));
  $("cinemaNext").onclick=safe(()=>browse(start+36));
  setInterval(()=>{if(dialog.open&&project)poll();},3000);
  // Returning from permissions must not depend on the launching button.
  // Its previous request may still be finishing a cancelled list page.
  return {reset,adminEnded,setup,reopen:safe(()=>open()),update(data){
    if((!data&&project)||(data&&(data.project!==project||!!data.setupOnly!==setupOnly)))reset();
    if(!data)return;
    setupOnly=!!data.setupOnly;devicesOnly=!!data.devicesOnly;setupBlock=data.setupBlock||"";
    const label=devicesOnly?"+ Wiedergabegerät hinzufügen":"+ Gerät oder Quelle hinzufügen";
    if($("mediaConnect").textContent!==label)$("mediaConnect").textContent=$("cinemaSetup").textContent=label;
    $("cinemaSetupHelp").hidden=devicesOnly;
    project=data.project;$("dockCinema").hidden=false;$("mediaConnect").hidden=false;
    if(setupOnly)return;
    if(data.setup)setup(data.setup);
    if(data.choices)safe(()=>open(data.choices))();
    if(data.playing||player.id())poll();
  }};
})();
