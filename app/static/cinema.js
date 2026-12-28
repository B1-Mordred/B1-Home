"use strict";
window.cinemaUI=(()=>{
  const dialog=$("cinemaPanel"),grid=$("cinemaGrid"),now=$("cinemaNow"),info=$("cinemaNotice");
  let project="",version=0,search=0,start=0,picked=null,targets=[],polling=false;
  const put=(el,text)=>{el.textContent=text;};
  const make=(tag,text,cls)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text)put(el,text);return el;};
  const message=text=>put(info,text);
  const target=()=>targets.find(t=>t.id===$("cinemaTarget").value);
  const call=async(op,data={})=>{
    const mark=version;
    const json=await(await api("cinema",{op,project,...data})).json();
    if(mark!==version)throw new DOMException("Abgebrochen","AbortError");
    return json;
  };
  const safe=fn=>async e=>{
    const el=e?.currentTarget;
    const button=el?.tagName==="BUTTON";
    if(button){
      if(el.disabled||el.hasAttribute("aria-busy"))return;
      el.setAttribute("aria-busy","true");
    }
    try{await fn(e);}catch(err){if(err.name!=="AbortError")message(err.message);}
    finally{if(button)el.removeAttribute("aria-busy");}
  };
  let listing=null,playback=0;
  function sync(revision){
    if(listing!==null&&listing!==revision&&dialog.open){
      browse(start,false,true).catch(e=>{if(e.name!=="AbortError")message(e.message);});
    }
  }
  const player=window.mediaPlayer("/api/cinema/watch/",async d=>{
    const reply=await call("event",d);
    if(d.state==="stopped"){playback++;sync(reply.revision);}
    return reply;
  });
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
      cover.src="/api/cinema/art/"+r.source+"/"+r.id;
      cover.onerror=()=>cover.remove();box.append(cover);
    }
    return box;
  }
  async function choose(row){
    picked=row;
    const panel=$("cinemaDetails");
    panel.hidden=false;
    $("cinemaArt").replaceChildren(artwork(row));
    put($("cinemaTitle"),row.title);
    put($("cinemaSynopsis"),row.description);
    const audio=$("cinemaTrack");audio.replaceChildren(new Option("Standard","0"));
    $("cinemaPlay").disabled=$("cinemaResume").disabled=true;
    $("cinemaResume").hidden=!row.offset;
    put($("cinemaMeta"),[row.library,row.year,row.genres].filter(Boolean).join(" · "));
    panel.scrollIntoView({block:"nearest"});
    const detail=await call("details",{source:row.source,id:row.id});
    if(picked!==row)return;
    Object.assign(row,detail,{offset:detail.offset??row.offset??0});
    const tile=[...grid.children].find(el=>el.item===row);
    if(tile)progress(tile,row);
    $("cinemaResume").hidden=!row.offset;
    put($("cinemaResume"),"Weiter ab "+time(row.offset));
    put($("cinemaMeta"),[row.library,row.year,row.genres,row.rating?"★ "+row.rating:"",row.height?row.height+"p":"",
      row.video,row.duration?time(row.duration):"",row.cast].filter(Boolean).join(" · "));
    if(row.audio?.length)audio.replaceChildren(...row.audio.map((n,i)=>new Option((i+1)+" · "+n,i)));
    $("cinemaPlay").disabled=$("cinemaResume").disabled=false;
  }
  function progress(tile,row){
    tile.querySelector("[data-progress]")?.remove();
    if(!row.offset)return;
    const mark=row.duration?make("progress"):make("small","Weiter ab "+time(row.offset));
    mark.dataset.progress="";
    if(row.duration){mark.value=row.offset;mark.max=row.duration;}
    tile.append(mark);
  }
  function render(data){
    listing=data.revision??null;
    grid.replaceChildren();
    for(const row of data.items){
      const b=button("",()=>choose(row));b.className="cinemaTile";
      b.append(artwork(row),make("strong",row.title),make("small",[row.library,row.year,row.rating?"★ "+row.rating:""].filter(Boolean).join(" · ")));
      b.item=row;
      progress(b,row);
      grid.append(b);
    }
    $("cinemaPrev").disabled=!start;
    $("cinemaNext").disabled=start+data.items.length>=data.total;
    put($("cinemaCount"),data.total?(start+1)+"–"+(start+data.items.length)+" / "+data.total:"Keine Treffer");
    message(data.errors?.join(" · ")||"");
  }
  async function browse(offset=0,refresh=false,keep=false){
    listing=null;
    const seq=++search;
    message("Bibliotheken werden gelesen …");
    const filters={query:$("cinemaSearch").value,source:$("cinemaSource").value,kind:$("cinemaKind").value,
      rating:Number($("cinemaRating").value),order:$("cinemaOrder").value};
    let result=await call("list",{...filters,start:offset,refresh});
    if(seq!==search)return;
    while(offset>0&&offset>=result.total){
      offset=Math.max(0,Math.floor((result.total-1)/36)*36);
      result=await call("list",{...filters,start:offset});
      if(seq!==search)return;
    }
    const selected=keep&&picked&&result.items.find(r=>r.id===picked.id&&r.source===picked.source);
    if(selected){
      selected.duration=selected.duration||picked.duration;
      Object.assign(picked,selected);
      result.items[result.items.indexOf(selected)]=picked;
      $("cinemaResume").hidden=!picked.offset;
      put($("cinemaResume"),"Weiter ab "+time(picked.offset));
    }else{
      picked=null;$("cinemaDetails").hidden=true;
    }
    start=offset;render(result);
  }
  function device(){
    const t=target();
    $("cinemaDevice").replaceChildren(...(t?.actions||[]).map(command=>button(buttons[command],async()=>{
      message(command==="pair"?"Bitte am Fernseher bestätigen …":"Verbindung wird geprüft …");
      message((await call("device",{command,target:t.id})).text);
    })));
    $("cinemaRoom").hidden=t?.type!=="browser";
    $("cinemaMode").disabled=t?.type==="plex";
    if(t?.type==="plex")$("cinemaMode").value="original";
  }
  async function play(resume){
    if(!picked||!target())return;
    message("Wiedergabe wird vorbereitet …");
    const result=await call("start",{id:picked.id,source:picked.source,target:target().id,
      audio:Number($("cinemaTrack").value),mode:$("cinemaMode").value,position:resume?picked.offset:0,
      cinema:$("cinemaLight").checked,room:$("cinemaRoom").value});
    if(result.target.type==="browser"){playback++;player.show(result);}
    message("Start angefordert · "+result.target.name);
    await poll();
  }
  async function poll(){
    if(!project||polling)return;
    polling=true;
    try{
      const generation=playback;
      const result=await call("current");
      if(generation!==playback)return;
      sync(result.revision);
      const local=result.players.find(p=>p.target.type==="browser");
      if(local||player.id())player.show(local);
      const group=[];
      for(const p of result.players){
        const line=make("div",null,"cinemaLine");
        const state={playing:"Läuft",paused:"Pausiert",loading:"Verbindet",stopped:"Beendet"}[p.state];
        line.append(make("strong",p.target.name+" · "+p.item.title),make("small",state+" · "+time(p.position)));
        const send=(command,delta=0)=>call("control",{id:p.id,command,position:p.position+delta});
        line.append(button(p.state==="playing"?"Pause":"Weiter",()=>send(p.state==="playing"?"pause":"play")));
        if(p.mode==="original")line.append(button("−30 s",()=>send("seek",-30000)),button("+30 s",()=>send("seek",30000)));
        line.append(button("Stopp",()=>send("stop")));
        if(p.warning)line.append(make("output",p.warning));
        group.push(line);
      }
      now.replaceChildren(...group);
    }catch(e){if(e.name!=="AbortError"){player.clear();now.replaceChildren();message(e.message);}}
    finally{polling=false;}
  }
  function reset(){
    project="";version++;search++;listing=null;playback++;picked=null;targets=[];start=0;
    player.clear();dialog.close();grid.replaceChildren();now.replaceChildren();
    $("cinemaDetails").hidden=true;$("cinemaArt").replaceChildren();
    for(const id of ["cinemaTitle","cinemaMeta","cinemaSynopsis","cinemaCount","cinemaProfiles","cinemaTarget","cinemaDevice","cinemaTrack"])$(id).replaceChildren();
    $("cinemaForm").reset();$("cinemaSource").replaceChildren();
    $("cinemaRoom").value="";$("cinemaLight").checked=false;
    $("dockCinema").hidden=true;message("");
  }
  async function open(choices){
    if(!$("dockTools").hidden)$("dockToggle").click();
    if(!dialog.open)dialog.showModal();
    const data=await call("state");
    project=data.project;
    const old=$("cinemaTarget").value;
    targets=data.targets;
    $("cinemaTarget").replaceChildren(...targets.map(t=>new Option([t.name,t.room].filter(Boolean).join(" · "),t.id)));
    if(targets.some(t=>t.id===old))$("cinemaTarget").value=old;
    $("cinemaSource").replaceChildren(new Option("Alle Quellen",""),...data.sources.map(s=>new Option(s.name,s.id)));
    put($("cinemaProfiles"),(data.voices||[]).map(v=>v.name+" · "+v.id).join(" / "));
    device();poll();
    if(choices){search++;picked=null;$("cinemaDetails").hidden=true;start=0;render({items:choices,total:choices.length});}
    else if(data.sources.length)await browse();
    else message("Keine Quelle im Projekt. Freigaben und Plex-Onlinemodus prüfen.");
  }
  $("openCinema").onclick=$("dockCinema").onclick=safe(()=>open());
  $("cinemaClose").onclick=()=>dialog.close();
  $("cinemaTarget").onchange=device;
  $("cinemaPlay").onclick=safe(()=>play(false));$("cinemaResume").onclick=safe(()=>play(true));
  $("cinemaForm").onsubmit=safe(e=>{e.preventDefault();return browse();});
  for(const name of ["Source","Kind","Order","Rating"])$("cinema"+name).onchange=safe(()=>browse());
  $("cinemaRefresh").onclick=safe(()=>browse(0,true));
  $("cinemaPrev").onclick=safe(()=>browse(Math.max(0,start-36)));
  $("cinemaNext").onclick=safe(()=>browse(start+36));
  setInterval(()=>{if(dialog.open&&project)poll();},3000);
  return {reset,update(data){
    if((!data&&project)||(data&&data.project!==project))reset();
    if(!data)return;
    project=data.project;$("dockCinema").hidden=false;
    if(data.choices)safe(()=>open(data.choices))();
    if(data.playing||player.id())poll();
  }};
})();
