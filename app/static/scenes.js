"use strict";
// The original buttons remain the sole navigation targets for voice, shortcuts,
// availability changes and keyboard focus. A page is one group of real controls.
window.projectNavigation=sections=>{
  const groups=[
    ["Mein Alltag","personal life locations","M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4"],
    ["Zuhause","rooms eyes nodes world inventory","M2 11l10-9 10 9 M5 10v11h5v-6h4v6h5V10"],
    ["Projektarbeit","partner dimensions assistance sources investigate","M2 20V5h8l2 3h10v12z M3 11h18"],
    ["Automatik","flows tasks initiative rules tools scripts apps","M3 4h6v5H3z M15 15h6v5h-6z M6 9v8h9 M9 6h9v9"],
    ["System","controlCenter control activity power","M3 7h18 M3 17h18 M8 4v6 M16 14v6"]
  ];
  const nav=$("deskNav"),list=$("projectGroups"),select=$("groupSelect");
  const pages=[],selectors=[];
  const symbols={
    personal:"M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4 M8 15l3 3 5-6",
    life:"M12 21S2 15 2 8a5 5 0 0110 0 5 5 0 0110 0c0 7-10 13-10 13 M4 12h5l2-3 2 6 2-3h5",
    locations:"M12 22S4 14 4 10a8 8 0 0116 0c0 4-8 12-8 12 M15 10a3 3 0 11-6 0 3 3 0 116 0",
    rooms:"M2 4h20v16H2z M9 4v6H2 M9 20v-6 M14 13h8 M17 13V9",
    eyes:"M1 12Q12 -3 23 12 12 27 1 12 M16 12a4 4 0 11-8 0 4 4 0 118 0",
    nodes:"M2 3h7v7H2z M15 14h7v7h-7z M9 6h10v8 M15 18H5v-8",
    world:"M3 4h18v13H3z M9 21h6m-3 0v-4 M7 12l3-3 3 3 4-5",
    inventory:"M2 7l10-5 10 5v10l-10 5-10-5z M2 7l10 5 10-5 M12 12v10 M7 5l10 5",
    flows:"M2 3h6v6H2z M16 15h6v6h-6z M5 9v9h7m-3-3 3 3-3 3 M8 6h11v5",
    tasks:"M3 6l2 2 4-5 M3 16l2 2 4-5 M12 6h9 M12 16h9",
    initiative:"M8 16c0-3-3-3-3-7a7 7 0 0114 0c0 4-3 4-3 7z M9 19h6m-5 3h4 M12 16v-6",
    rules:"M22 12a10 10 0 11-20 0 10 10 0 1120 0 M12 6v6l4 3",
    tools:"M2 4h20v16H2z M6 9l4 3-4 3 M13 16h5",
    scripts:"M7 6l-5 6 5 6 M17 6l5 6-5 6 M14 3l-4 18",
    apps:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    controlCenter:"M3 3h8v18H3z M15 3h6v7h-6z M15 14h6v7h-6z",
    control:"M2 6h7m4 0h9M2 12h13m4 0h3M2 18h3m4 0h13 M9 4h4v4H9z M15 10h4v4h-4z M5 16h4v4H5z",
    activity:"M3 10a9 9 0 119 11 9 9 0 01-8-5 M3 5v5h5 M12 7v5l4 2",
    power:"M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3 M9 19v3m6-3v3 M2 9h3m-3 6h3 M19 9h3m-3 6h3",
    partner:"M3 21l9-10a6 6 0 017-8l-4 4 2 2 4-4a6 6 0 01-8 7L5 22z",
    dimensions:"M3 5v14 M21 5v14 M3 12h18 M8 8l-4 4 4 4 M16 8l4 4-4 4",
    assistance:"M8 8a4 4 0 108 0 4 4 0 10-8 0 M3 21q0-6 9-6t9 6",
    sources:"M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
    investigate:"M17 10a7 7 0 11-14 0 7 7 0 1114 0 M15 15l6 6"
  };
  $("switchProject").onclick=()=>{$("knowledge").click();$("scope").focus();};
  let group=2;
  for(const [i,[name,ids,icon]] of groups.entries()){
    const pick=actionButton(name,()=>jump(i));
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    const path=document.createElementNS(svg.namespaceURI,"path");
    path.setAttribute("d",icon);svg.setAttribute("viewBox","0 0 24 24");
    svg.setAttribute("aria-hidden","true");svg.append(path);pick.prepend(svg);
    list.append(pick);selectors.push(pick);select.add(new Option(name,i));
    const page=element("div",undefined,"projectPage");
    page.setAttribute("role","group");page.setAttribute("aria-label",name);
    pages.push(page);nav.append(page);
    for(const id of ids.split(" ")){
      const item=sections.find(b=>b.dataset.panel===id);
      if(symbols[id]){
        const icon=svg.cloneNode(true);
        icon.firstChild.setAttribute("d",symbols[id]);item.prepend(icon);
      }
      page.append(item);
    }
  }
  function mark(i){
    group=i;select.value=String(group);
    selectors.forEach((b,n)=>b.setAttribute("aria-pressed",String(n===group)));
  }
  function jump(i){
    mark(i);
    nav.scrollTop=nav.clientHeight*i;
    const page=pages[i],target=page.querySelector('[aria-current="true"]');
    page.scrollLeft=target?Math.max(0,target.offsetLeft-page.clientWidth/2+target.offsetWidth/2):0;
  }
  select.onchange=()=>jump(select.selectedIndex);
  nav.onscroll=()=>{
    if(nav.clientHeight)mark(Math.min(pages.length-1,Math.max(0,Math.round(nav.scrollTop/nav.clientHeight))));
  };
  nav.onfocusin=e=>{
    const i=pages.indexOf(e.target.parentElement);
    if(i>=0&&i!==group)jump(i);
  };
  new ResizeObserver(()=>{if(nav.clientHeight)jump(group);}).observe(nav);
  return {
    display(chosen){
      window.consoleUI.seat();
      jump(chosen?pages.indexOf(chosen.parentElement):group);
    },
    project:name=>{$("switchProject").textContent=name;},
    reset(){group=2;$("switchProject").textContent="";}
  };
};

function sceneShape(parent,type,attributes,text){
  const node=document.createElementNS("http://www.w3.org/2000/svg",type);
  for(const [k,v] of Object.entries(attributes))node.setAttribute(k,v);
  if(text!=null)node.textContent=text;
  parent.append(node);return node;
}

// Keep B1's calendar zone across DST boundaries and on remote room terminals.
window.dayScene=({show})=>{
  const zone={timeZone:"Europe/Berlin"},track=$("dayTrack");
  const day=d=>d.toLocaleDateString("sv-SE",zone);
  const time=d=>d.toLocaleTimeString("de-DE",{...zone,hour:"2-digit",minute:"2-digit"});
  let offset=0,data=null,lastMinute="",date,lookup=null;
  function invalidate(){
    lookup?.controller.abort();
    lookup=null;
  }
  async function occurrences(request){
    try{
      const response=await api("desk?day="+request.date,undefined,request.controller.signal);
      const result=await response.json();
      if(request!==lookup)return;
      if(result.project!==data.project||result.epoch!==data.policy.epoch||!Array.isArray(result.events))throw new Error();
      request.events=result.events;
      request.note=result.total>result.events.length?result.text:"";
    }catch(e){
      if(request!==lookup)return;
      request.note="Kalender nicht verfügbar. Bitte aktualisieren.";
    }
    paint();
  }
  function paint(){
    if(!data)return;
    const now=new Date(),dateAtNoon=new Date(day(now)+"T12:00Z");
    dateAtNoon.setUTCDate(dateAtNoon.getUTCDate()+offset);
    date=day(dateAtNoon);lastMinute=day(now)+time(now);
    $("dayAdd").dataset.date=date;
    $("dayDate").textContent=dateAtNoon.toLocaleDateString("de-DE",{...zone,weekday:"long",day:"numeric",month:"long"});
    $("dayNow").hidden=!offset;
    if(lookup&&lookup.date!==date)invalidate();
    if(!lookup&&data.organizer.cards.some(c=>c.kind==="event"&&c.repeat&&!c.done)){
      lookup={date,events:[],note:"Kalender wird geladen …",controller:new AbortController()};
      occurrences(lookup);
    }
    const rows=data.organizer.cards.filter(c=>{
      if(!c.due||c.done||c.finished)return false;
      if(lookup&&c.kind==="event")return false;
      const start=day(new Date(1000*c.due));
      // Check the last occupied instant, including on 23- and 25-hour days.
      return c.kind==="event"?start<=date&&date<=day(new Date(1000*c.end-1)):start===date;
    });
    if(lookup)for(const item of lookup.events)rows.push({...item,kind:"event"});
    if(!offset)rows.push({now:true,title:"Jetzt",due:now.getTime()/1000});
    rows.sort((a,b)=>a.due-b.due);
    const rail=element("div",undefined,"dayRail");
    rail.style.setProperty("--events",Math.max(3,rows.length));
    const wave=sceneShape(rail,"svg",{viewBox:"0 0 900 180",preserveAspectRatio:"none","aria-hidden":"true"});
    for(let i=0;i<13;i++){
      const points=[];
      for(let x=0;x<=900;x+=4){
        const y=90+Math.sin(x*.021+.33*i)*Math.cos(.013*x+i*.04)*Math.sin(Math.PI*x/900)*43;
        points.push(x+","+y.toFixed(1));
      }
      sceneShape(wave,"polyline",{points:points.join(" ")});
    }
    const next=rows.find(r=>!r.now&&r.due>=now.getTime()/1000);
    for(const r of rows){
      const event=element("div",undefined,r.now?"dayMoment now":"dayMoment");
      const content=element("div");
      const start=new Date(1000*r.due);
      const label=r.allDay?"Ganztägig":r.kind==="event"&&day(start)<date?"Fortsetzung":time(start);
      const clock=element("time",label);
      if(r.kind==="event")clock.title=start.toLocaleString("de-DE",zone)+" – "+new Date(1000*r.end).toLocaleString("de-DE",zone);
      content.append(clock);
      if(r.now){
        const ring=element("canvas");ring.width=ring.height=186;
        ring.setAttribute("aria-hidden","true");event.append(ring);
        content.append(element("span",r.title));
      }else{
        const open=actionButton(r.title,()=>{
          $("agendaFilter").value="";$("entrySearch").value="";
          $("agendaFilter").onchange({occurrence:r});
          const item=$("agendaList").querySelector('[data-entry="'+r.id+'"]');
          if(item){
            item.scrollIntoView({block:"center"});
            (item.querySelector("[data-occurrence]")||item.querySelector("button"))?.focus({preventScroll:true});
          }
        });
        open.className="dayTitle";open.title="Eintrag anzeigen · "+r.title;
        content.append(open);
        if(r===next&&!$("partnerNav").hidden)content.append(actionButton("Werkstatt öffnen ›",()=>show("partner")));
      }
      event.append(content);rail.append(event);
    }
    if(lookup?.note||!rows.some(r=>!r.now))rail.append(element("small",lookup?.note||"Keine offenen Termine oder Fristen.", "dayEmpty"));
    const scroll=track.scrollLeft;track.replaceChildren(rail);
    window.lightRing.mirror(rail.querySelector(".now canvas"));
    if(scroll)track.scrollLeft=scroll;
    else if(!offset)track.scrollLeft=rail.querySelector(".now").offsetLeft-track.clientWidth/2+rail.querySelector(".now").offsetWidth/2;
  }
  $("dayPrev").onclick=()=>{offset--;paint();};
  $("dayNext").onclick=()=>{offset++;paint();};
  $("dayNow").onclick=()=>{offset=0;paint();};
  setInterval(()=>{
    if(!data||document.hidden||$("personal").hidden||track.contains(document.activeElement))return;
    const now=new Date();
    if(day(now)+time(now)!==lastMinute)paint();
  },10000);
  return {enter:s=>{invalidate();data=s;paint();},reset:()=>{invalidate();data=null;offset=0;window.lightRing.mirror(null);track.replaceChildren();}};
};
window.roomScene=({show,action,wled,gallery})=>{
  const svg=$("floorModel"),select=$("roomFocus"),contents=$("roomContents");
  let rooms=[],devices=[],lamps=[],selected="",revision=0,project="",hasCameras=false,hasScene=false;
  const directory=element("div",undefined,"dvRoomList");
  directory.setAttribute("role","group");
  directory.setAttribute("aria-label","Geräteverzeichnis und Verbindungsstatus");
  const targets=new Map();
  function reset(){
    targets.clear();project="";
    clear();
  }
  function clear(){
    revision++;rooms=[];devices=[];lamps=[];selected="";
    select.replaceChildren();svg.replaceChildren();contents.replaceChildren();directory.replaceChildren();
    $("roomStudio").hidden=true;
  }
  function choose(name,id,openLight=false){
    select.value=name;selected=id||"";
    view(openLight);
  }
  function drawing(){
    svg.replaceChildren();
    const planned=rooms.length>0;
    const items=planned?rooms:Array.from(select.options,(o,i)=>({
      name:o.value,x:i%3*3,y:Math.floor(i/3)*3,width:2.85,depth:2.85
    }));
    if(!items.length)return;
    const project=(x,y,z=0)=>[x-.58*y,.32*x+.68*y-z];
    const corners=items.flatMap(r=>[r.x,r.x+r.width].flatMap(x=>
      [r.y,r.y+r.depth].map(y=>project(x,y))));
    const xs=corners.map(p=>p[0]),ys=corners.map(p=>p[1]);
    const x0=Math.min(...xs),y0=Math.min(...ys);
    const width=Math.max(...xs)-x0,height=Math.max(...ys)-y0;
    const unit=Math.max(width,height)/35;
    svg.setAttribute("viewBox",[x0-unit,y0-3*unit,width+2*unit,height+5*unit].join(" "));
    const defs=sceneShape(svg,"defs",{});
    const gradient=sceneShape(defs,"radialGradient",{id:"floorLight",cx:".5",cy:".3",r:".75"});
    sceneShape(gradient,"stop",{offset:"0%","stop-color":"#ffcb8b","stop-opacity":".44"});
    sceneShape(gradient,"stop",{offset:"78%","stop-color":"#1d3344","stop-opacity":".15"});
    const polygon=(parent,points,cls)=>sceneShape(parent,"polygon",{
      points:points.map(p=>p.join(",")).join(" "),class:cls,"stroke-width":unit*.052});
    const interactive=(parent,name,listener)=>{
      const group=sceneShape(parent,"g",{tabindex:"0",role:"button","aria-label":name});
      group.onclick=listener;
      group.onkeydown=e=>{
        if(e.key==="Enter"||e.key===" "){e.preventDefault();listener();select.focus({preventScroll:true});}
      };
      return group;
    };
    for(const room of [...items].sort((a,b)=>a.y-b.y||a.x-b.x)){
      const {x,y,width:w,depth:h,name}=room;
      const base=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
      const floor=base.map(([a,b])=>project(a,b)),top=base.map(([a,b])=>project(a,b,1.3*unit));
      const low=base.map(([a,b])=>project(a,b,-.32*unit));
      const group=interactive(svg,name||"Ohne Raum",()=>choose(name));
      group.classList.toggle("selected",name===select.value);
      polygon(group,[floor[1],low[1],low[2],low[3],floor[3],floor[2]],"slab");
      polygon(group,floor,"floor");
      polygon(group,[floor[3],top[3],top[0],floor[0]],"west");
      polygon(group,[floor[0],top[0],top[1],floor[1]],"north");
      const lights=lamps.filter(l=>(l.room||"")===name);
      if(lights.length&&name===select.value)polygon(group,floor,"floorTint");
      // Draw only objects in the permitted floor plan. Heights are symbolic.
      for(const obj of room.objects||[]){
        const x1=x+obj.x,y1=y+obj.y,x2=x1+obj.width,y2=y1+obj.depth;
        const shape=[[x1,y1],[x2,y1],[x2,y2],[x1,y2]];
        const level=obj.kind==="furniture"?.64*unit:.15*unit;
        const base=shape.map(([a,b])=>project(a,b)),lid=shape.map(([a,b])=>project(a,b,level));
        const item=sceneShape(group,"g",{class:"floorObject"});
        sceneShape(item,"title",{},obj.name);
        polygon(item,[base[1],base[2],base[3],lid[3],lid[2],lid[1]],"side");
        polygon(item,lid,obj.kind);
      }
      const [cx,cy]=project(x+w*.5,y+h*.54);
      const size=Math.min(unit*1.04,w/Math.max(4,name.length*.65),h*.2);
      sceneShape(group,"text",{x:cx,y:cy,"font-size":size},name||"Ohne Raum");
      lights.forEach((lamp,i)=>{
        const [px,py]=project(x+w*(i+1)/(lights.length+1),y+h*.28);
        const marker=interactive(svg,lamp.name,()=>choose(name,lamp.device,true));
        const radius=Math.min(.57*unit,w/(lights.length+1)*.32,h*.096);
        sceneShape(marker,"circle",{cx:px,cy:py,r:radius*1.7,class:"floorHalo"});
        sceneShape(marker,"circle",{cx:px,cy:py,r:radius,class:"lampPin","stroke-width":radius*.24});
      });
      gallery?.pins(svg,room,project,unit*.97,
        r=>r.kind!=="wled"||!lights.some(l=>l.name===r.name));
    }
  }
  function showDevices(){
    const room=select.value;
    const entries=gallery?.forRoom(room)||[];
    directory.replaceChildren();
    for(const d of devices.filter(r=>r.kind!=="wled"&&(r.room||"")===room)){
      if(!entries.some(r=>r.id===d.id))
        directory.append(element("p",d.name+(d.online===false?" · offline":"")));
    }
    // The directory reports connectivity independently of the light reading.
    if(entries.length){
      const heading=element("div",undefined,"roomDirectoryHead");
      heading.append(element("span","Geräteverzeichnis"),element("span","Verbindung"));
      directory.append(heading);
    }
    for(const d of entries)directory.append(gallery.button(d));
    if(!directory.childElementCount&&!lamps.some(r=>(r.room||"")===room))
      directory.append(element("small",room?"Keine Geräte zugeordnet.":"Noch kein Raum eingerichtet."));
    directory.hidden=!directory.childElementCount;
  }
  function view(openLight){
    revision++;
    const room=select.value;
    drawing();
    const lights=lamps.filter(r=>(r.room||"")===room);
    contents.replaceChildren();
    const lamp=lights.find(r=>r.device===selected)||lights[0];
    if(lamp){
      selected=lamp.device;
      const target=targets.get(lamp.device);
      const choice=element("select");
      choice.setAttribute("aria-label","Leuchte");
      for(const row of lights)choice.add(new Option(row.name,row.device));
      choice.value=lamp.device;choice.onchange=()=>choose(room,choice.value,true);
      const intensity=element("input"),level=element("output"),color=element("select");
      intensity.type="range";intensity.min=1;intensity.max=lamp.maximum;
      intensity.value=Math.min(target?.brightness??30,lamp.maximum);
      const l=element("label","Helligkeit"),tone=element("label","Lichtfarbe");
      l.append(level,intensity);tone.append(color);
      for(const name of wled.palette(lamp).filter(x=>x!=="aus"))color.add(new Option(name,name));
      if(target&&Array.from(color.options).some(o=>o.value===target.color))color.value=target.color;
      intensity.oninput=color.onchange=()=>{
        level.textContent=intensity.value+" %";
        targets.set(lamp.device,{brightness:intensity.valueAsNumber,color:color.value});
      };
      intensity.oninput();
      const apply=action("Licht einstellen",()=>wled.setLight(lamp.device,{
        op:"solid",brightness:intensity.valueAsNumber,color:color.value
      }));
      apply.disabled=lamp.level<2||!color.value||!!lamp.changed;
      const reply=element("small"),off=actionButton("Aus",async()=>{
        const token=revision;
        try{
          const text=await wled.off(lamp.device);
          if(revision===token)reply.textContent=text;
        }catch{if(revision===token)reply.textContent="Ausschalten nicht bestätigt.";}
      });
      reply.setAttribute("role","status");
      // Keep reported values in the plan separate from unconfirmed light targets.
      const controls=element("details",undefined,"roomLightControls");
      controls.open=openLight||!hasScene;
      controls.append(element("summary","Licht bedienen"),choice,l,tone,
        element("small","Zielwert · maximal "+lamp.maximum+" %"),apply,off,reply);
      contents.append(controls);
    }
    contents.append(directory);showDevices();
  }
  select.onchange=()=>choose(select.value);
  $("roomDevices").onclick=()=>show("nodes");
  function render(s){
    if(s.project!==project||s.initiative.stopped)reset();
    const previous=select.value,old=selected;
    clear();
    if(s.initiative.stopped)return;
    project=s.project;
    hasCameras=!!s.cameras;
    hasScene=!!s.house?.hasScene;
    rooms=s.nodes?.floor&&s.nodes.rooms.length?s.nodes.rooms:(s.house?.rooms||[]);
    // Use the live directory for placed devices, without retaining a second,
    // potentially stale copy of the same label in the automation list.
    const placed=new Set((s.discovery?.devices||[]).filter(r=>r.room).map(r=>r.id));
    devices=(s.house?.devices||[]).filter(d=>d.kind==="wled"||!placed.has(d.id));
    lamps=(s.wled?.devices||[]).filter(l=>l.level>=1).map(l=>{
      const entry=devices.find(d=>d.kind==="wled"&&d.id===l.catalogId);
      const room=rooms.find(r=>r.name.toLowerCase()===l.room?.toLowerCase());
      return {...l,room:entry?.room||room?.name||l.room||""};
    });
    refreshDevices(previous,old,true);
  }
  function refreshDevices(previous=select.value,old=selected,full=false){
    if(!project)return;
    const names=new Set([...rooms,...devices,...lamps].map(r=>r.room??(r.x!=null?r.name:"")));
    for(const name of gallery?.rooms()||[]){
      if(![...names].some(n=>n.toLowerCase()===name.toLowerCase()))names.add(name);
    }
    select.replaceChildren();
    if(!names.size&&hasCameras){
      $("roomStudio").hidden=true;svg.replaceChildren();contents.replaceChildren();directory.replaceChildren();return;
    }
    for(const n of names)select.add(new Option(n||"Ohne Raum",n));
    select.hidden=!names.size;
    svg.toggleAttribute("hidden",!names.size);
    $("roomPlanLabel").textContent=rooms.length?"Grundriss · Gerätesymbole je Raum":"Raumübersicht · ohne Grundriss";
    $("roomStudio").hidden=false;
    if(!full&&names.has(previous)&&contents.contains(directory)){
      select.value=previous;drawing();showDevices();return;
    }
    const largest=hasScene?[...rooms].sort((a,b)=>b.width*b.depth-a.width*a.depth)[0]:null;
    choose(names.has(previous)?previous:lamps[0]?.room||largest?.name||[...names][0]||"",old);
  }
  return {render,reset,refreshDevices};
};
