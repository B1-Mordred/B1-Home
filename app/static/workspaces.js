"use strict";
// Keep the original controls, permission checks, confirmations and keyboard order.
// A shortcut only opens disclosures and moves focus. It never clicks its target.
(()=>{
  const available=node=>node&&!node.closest("[hidden]");
  const reduced=matchMedia("(prefers-reduced-motion: reduce)");
  const voice=$("voicePanel"),bar=voice.querySelector(":scope > .bar");
  function voiceOffset(){
    if(!voice.open)return;
    const height=bar.offsetHeight;
    voice.classList.toggle("shortView",height>voice.clientHeight*.4);
    voice.style.setProperty("--voice-top",height+12+"px");
  }
  const voiceLayout=new ResizeObserver(voiceOffset);
  voiceLayout.observe(voice);voiceLayout.observe(bar);
  function reveal(target){
    if(!available(target))return;
    let node=target;
    for(let d=target.closest("details");d;d=d.parentElement?.closest("details"))d.open=true;
    if(node.matches("details"))node=node.querySelector("summary");
    if(!node.matches("input,textarea,select,button,summary,[tabindex]"))node.tabIndex=-1;
    if(voice.contains(node))voiceOffset();
    node.focus({preventScroll:true});
    node.scrollIntoView({block:"start",behavior:reduced.matches?"instant":"smooth"});
  }

  for(const [nav,links] of [
    ["voiceLinks",[["Eingänge","voiceOwner"],["Profile","voicePeople"],["Einrichten","voiceEdit"],["Stationen","voiceStations"],["Diagnose","voiceDiagnostics"]]],
    ["mindLinks",[["Projekt","scope"],["Skills","workflows"],["Erfahrungen","lessons"],["Eintrag","fact"],["Suche","find"]]]
  ]){
    for(const [label,id] of links){
      const button=actionButton(label,()=>reveal($(id)));
      button.setAttribute("aria-controls",id);
      if(nav==="voiceLinks")button.onfocus=()=>{
        const strip=$(nav),bounds=strip.getBoundingClientRect(),item=button.getBoundingClientRect();
        if(item.left<bounds.left)strip.scrollLeft+=item.left-bounds.left;
        else if(item.right>bounds.right)strip.scrollLeft+=item.right-bounds.right;
      };
      $(nav).append(button);
    }
  }

  // Never reuse the project approval dialog or its code field for these
  // confirmations. Cancellation, Escape, hiding the page and revocation fail closed.
  const consent=$("consent");
  let pending=null;
  window.askSetting=(owner,title,message)=>{
    if(pending||document.hidden||!active)return Promise.resolve(false);
    pending=owner;
    $("consentTitle").textContent=title;
    $("consentText").textContent=message;
    consent.returnValue="no";
    return new Promise(resolve=>{
      consent.onclose=()=>{
        const accepted=pending===owner&&active&&!document.hidden&&consent.returnValue==="yes";
        consent.onclose=null;pending=null;
        $("consentTitle").textContent=$("consentText").textContent="";
        resolve(accepted);
      };
      consent.showModal();
    });
  };
  window.cancelSetting=owner=>{
    if(pending===owner){consent.returnValue="no";consent.close("no");}
  };
  document.addEventListener("visibilitychange",()=>{if(document.hidden&&pending)window.cancelSetting(pending);});

  // Each instrument reads only data already in the current project or the visible
  // controller. No background refresh, new device access or cross-project cache.
  const text=id=>$(id).textContent.trim();
  const selected=id=>$(id).selectedOptions[0]?.textContent||"";
  const list=selector=>[...document.querySelectorAll(selector)].filter(available);
  const number=(n,unit="")=>Number.isFinite(n)?n.toLocaleString("de-DE",{maximumFractionDigits:1})+unit:"–";
  const stepLinks=rows=>rows.slice(0,4).map(row=>[row,row.querySelector("strong")?.textContent]);
  const details=id=>list("#"+id+" > details").map(d=>[d,d.querySelector("summary").textContent.split(" · ")[0]]);
  const percent=n=>Math.max(0,Math.min(100,n||0));
  const views={
    life(){
      const milestones=list("#lifeGoals progress");
      const done=milestones.reduce((n,p)=>n+p.value,0),total=milestones.reduce((n,p)=>n+p.max,0);
      return ["Wochenplanung",total?done+" von "+total+" Meilensteinen":text("lifeStatus")||"Ziele und Begleitung",
        "progress",{done,total},[["lifePlan","Ziele"],["lifeNew","Neues Ziel"],["lifePerson","Profil"],["lifeTerminals","Raumterminals"],
          ["lifeHome","Haushalt"],["lifeMemory","Erlebnisse"],["lifeFusion","Quellen"],["lifeLog","Verlauf"]]];
    },
    world(){
      const mode=selected("worldMode"),room=selected("worldRoom");
      return ["Arbeitsplatz",[mode,room].filter(Boolean).join(" · ")||text("worldStatus")||"Arbeitsumgebung",
        "station",[list("#worldCards > .card").length,list("#worldClients .card").length],
        [["worldGoal","Arbeitsziel"],["worldTerminals","Terminals"],["worldControl","Raumregelung"],["worldLearn","Lernen"],
          ["worldMemory","Gedächtnis"],["worldMap","Verbindungen"],["worldHealth","Diagnose"],["worldPortable","USB-Terminal"]]];
    },
    nodes(s){
      const paired=s.vacuum?.devices||[];
      const found=$("vacFoundList").children;
      const branches=[["house","Haus",s.house?.devices],["wledPanel","WLED",s.wled?.devices],
        ["vacPanel",paired.length||!found.length?"Sauger":"Sauger-Meldungen",paired.length?paired:found],
        ["nodeWorkspace","ESP",s.nodes?.devices]];
      const devices=branches.filter(([id])=>available($(id))).map(([,name,items])=>[name,items?.length]);
      const summary=available($("discoveryPanel"))?text("discoveryCount"):text("nodeLink");
      return ["Geräte auf B1",summary||"Lokale Verbindungen","network",devices,
        [...branches,["discoveryPanel","Gerätesuche"],["adapterPanel","Adapter"],["nodeSetup","Einrichtung"],["nodeTools","Diagnose"]]];
    },
    inventory(){
      const items=list("#invList button"),low=list("#invList .due").length;
      return ["Bestandsübersicht",available($("invBody"))?items.length+" in Auswahl · "+low+" mit Fehlmenge":text("invStatus"),
        "stock",[items.length,low],[["invSearch","Suche"],["invOverview","Bedarf"],["invMaterials","Stückliste"],["invDetail","Artikel"],
          ["invPlan","Einkauf"],["invLog","Journal"],["invScanner","Artikelcode"],["invWorkbench","Werkstatt"]]];
    },
    assistance(){
      const sections=details("assistance");
      const groups=sections.slice(0,4).map(([row],i)=>[["Schritte","Beziehungen","Beobachtet","Aktiv"][i],Number(row.dataset.count)]);
      const rules=sections[3]?.[0],stored=Number(rules?.dataset.stored),active=Number(rules?.dataset.count);
      const caption=rules?"Regelversionen "+stored+" · aktiv "+active+" · inaktiv "+(stored-active)+
        " · offene Tests "+rules.querySelectorAll("[data-read-trial]").length:"Arbeitsplan und Wissensnetz";
      return ["Projektassistenz",caption,"links",groups,sections];
    },
    controlCenter(){
      const stats=list("#workCounts > div").map(n=>[n.querySelector("small").textContent,Number(n.querySelector("strong").textContent)]);
      return ["Kontrollzentrum",text("workStatus").split(" · ")[0],"queue",stats,[["workSetup","Auftrag"],["wStanding","Daueraufträge"],
        ["workMorning","Bericht"],["wOrders","Warteschlange"],["workLearn","Vorlagen"],["workFacts","Projektwissen"],["workHistory","Protokoll"]]];
    },
    initiative(s){
      const model=s.initiative;
      return ["Eigeninitiative",text("initMode"),"level",{n:model.active?model.config.cap:null,maximum:4},
        [["initSetup","Freigaben"],["initGoals","Ziele"],["initRoutines","Routinen"],["initRules","Übersicht"],["initHistory","Verlauf"]]];
    },
    flows(){
      const rows=list("#flowRows > .card");
      return ["Ausführungsplan",rows.length?rows.length+(rows.length===1?" Schritt":" Schritte")+" im Entwurf":"Ablauf entwerfen","route",rows.length,
        [["flowGoal","Auftrag"],["partsPanel","CAD"],["devPanel","Entwicklung"],["flowJson","JSON"],...stepLinks(rows)]];
    },
    eyes(){
      const ready=available($("eyeReady")),raw=available($("eyeRaw"));
      return ["Bildverarbeitung",ready?"Vorschau bereit":raw?"Ausschnitt bearbeiten":"Bild auswählen","iris",!!(raw||ready),
        [["eyeFile","Bild"],["eyePdf","PDF"],["eyeRaw","Ausschnitt"],["eyeReady","Vorschau"],["eyeArchive","Gedächtnis"],["eyeSandbox","Desktop"]]];
    },
    apps(s){
      const links=details("apps");
      return ["Anwendungen",s.files.length+(s.files.length===1?" Projektdatei":" Projektdateien"),"apps",links.length,links];
    },
    activity(){
      const events=list("#actions > .card"),undo=events.filter(n=>n.dataset.reversible);
      return ["Protokoll",events.length+" angezeigt · "+undo.length+" mit Rücknahme","history",
        events.slice(0,12).map(row=>!!row.dataset.reversible),[["activityFilter","Filtern"],[undo[0],"Letzte Rücknahmeoption"],...stepLinks(events),["earlier","Ältere Aktionen"]]];
    },
    sources(s){
      const indexed=s.docs.reduce((n,d)=>n+d.indexed,0);
      return ["Projektwissen",s.docs.length+(s.docs.length===1?" Quelle":" Quellen")+" · "+number(indexed)+(indexed===1?" Abschnitt":" Abschnitte")+" mit Vektor","books",[s.docs.length,indexed],
        [["localTerm","Frage stellen"],["briefing","Projektstand"],["sourceFile","Import"],["docCount","Quellen"],...stepLinks(list("#docList > .card"))]];
    },
    tasks(s){
      const {running,waiting}=s.totals;
      return ["Aufträge",s.totals.plans+" gesamt · "+running+" in Arbeit","queue",
        [["Läuft",running],["Wartet",waiting],["Weitere",s.totals.plans-running-waiting]],
        [["goal","Neuer Auftrag"],["planListRegion","Übersicht"],...stepLinks(list("#planList > .card"))]];
    },
    tools(s){
      const types=new Map();
      for(const path of s.files){
        const type=(path.split("/").pop().match(/\.([a-z0-9]{1,6})$/i)?.[1]||"Sonst.").toUpperCase();
        types.set(type,(types.get(type)||0)+1);
      }
      return ["Projektdateien",s.files.length+(s.files.length===1?" Datei":" Dateien")+" · "+
        types.size+(types.size===1?" Gruppe":" Gruppen"),"formats",
        [...types].sort((a,b)=>b[1]-a[1]).slice(0,4),[["toolPath","Datei"],["toolApp","Anwendung"],["editor","Editor"],["githubPath","GitHub"]]];
    },
    scripts(s){
      const active=s.programs.filter(p=>p.status==="aktiv").length;
      return ["Python-Skills",s.programs.length+" Versionen · "+active+" aktiv","code",active,[["programName","Entwurf"],["sample","Testfall"],
        ["catalogRegion","Katalog"],["programInput","Eingabe"],...stepLinks(list("#catalog > .card"))]];
    },
    investigate(s){
      const watches=s.monitors.filter(row=>row.enabled);
      return ["Recherche",watches.length+" von "+s.monitors.length+" Beobachtungen aktiv","radar",watches.length,
        [["publicTerm","Suchbegriff"],["watchMode","Beobachten"],...stepLinks(list("#watchList > .card"))]];
    },
    control(s){
      const level=Number($("projectLevel").value),n=list("#caps label").length;
      const changes=[...$("caps").querySelectorAll("select")].filter(el=>Number(el.value)!==s.policy.tools[el.dataset.tool]);
      const hidden=changes.filter(el=>el.closest("[hidden]")).length;
      const pending=changes.length?changes.length+" geändert"+(hidden?" · "+hidden+" ausgeblendet":""):"";
      const title=level!==s.policy.level?"Entwurf · aktiv ist Stufe "+s.policy.level:n+" Werkzeuge in Auswahl";
      return ["Projektstufe",[title,pending].filter(Boolean).join(" · "),
        "level",{n:level,maximum:s.policy.maximum},[["projectLevel","Stufe wählen"],["capFilter","Werkzeuge"],["ownerCode","Grenzen prüfen"]]];
    },
    locations(){
      return ["Standort",selected("siteSlot")||"Hauptstandort","compass",null,
        [["siteSlot","Auswahl"],["siteName","Terminal"],["siteCurrent","Aktuelle Daten"],["siteForm","Einrichtung"],...stepLinks(list("#siteCards > .card"))]];
    },
    power(s){
      const {cpu,free,gpu}=s.load;
      return ["Auslastung auf B1","RAM frei · "+number(free," MiB"),"load",
        [["CPU",cpu],["GPU",gpu.busy],["VRAM",gpu.total&&gpu.used!=null?100*gpu.used/gpu.total:null]],
        [["dialogLearning","Lernmodus"],["aiLevel","Modellwahl"],["pressure","Messwerte"],["benches","Modelltests"]]];
    },
    rules(s){
      const timers=s.timers.filter(t=>t.enabled&&!t.suspended),suspended=s.timers.filter(t=>t.suspended).length;
      const summary=timers.length+" aktiv"+(suspended?" · "+suspended+" ausgesetzt":"");
      return ["Automatik",summary+" · "+s.totals.unread+" ungelesen","clock",
        timers.filter(t=>t.due).map(t=>new Date(t.due*1000).toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit",timeZone:"Europe/Berlin"})),
        [["event","Neue Regel"],["inbox","Hinweise"],["timerListRegion","Zeitpläne"],["audit","Verlauf"],...stepLinks(list("#timerList > .card"))]];
    }
  };
// Line drawings share the operating palette of the live ring. A missing
  // measurement has no illuminated arc and is explicitly labelled "–".
  function instrument(type,data,title){
    const mount=element("div",undefined,"instrument");
    const svg=sceneShape(mount,"svg",{viewBox:"0 0 400 212",role:"img"});
    const legend=[];
    const shape=(tag,attrs)=>sceneShape(svg,tag,attrs);
    const path=(d,cls="trace")=>shape("path",{d,class:cls});
    const line=(x,y,u,v,cls)=>path("M"+x+" "+y+"L"+u+" "+v,cls);
    const circle=(cx,cy,r,cls="trace")=>shape("circle",{cx,cy,r,class:cls});
    const dot=(x,y)=>{circle(x,y,7,"halo");circle(x,y,2.7,"point");};
    const label=(x,y,value,cls="")=>{
      legend.push(value);
      sceneShape(svg,"text",{x,y,class:cls,"text-anchor":"middle"},value);
    };
    function dial(cx,cy,r,n){
      for(let i=0;i<n;i++){
        const angle=i*2*Math.PI/n,c=Math.cos(angle),s=Math.sin(angle),size=i%(n/4)?3:9;
        line(cx+c*r,cy+s*r,cx+c*(r-size),cy+s*(r-size),size===3?"muted":"trace");
      }
    }
    function arc(cx,cy,r,fraction,start=-90,cls="beam"){
      if(!(fraction>0))return;
      const a=shape("circle",{cx,cy,r,pathLength:100,transform:"rotate("+start+" "+cx+" "+cy+")",class:cls});
      a.setAttribute("stroke-dasharray",percent(fraction*100)+" 100");
    }
    const grid=()=>{
      for(let i=-5;i<=5;i++){
        line(200+i*22-74,135+i*10+34,200+i*22+74,135+i*10-34,"faint");
        line(200+i*22-74,135-i*10-34,200+i*22+74,135-i*10+34,"faint");
      }
    };
    const diamond=(x,y,w,h,cls)=>path("M"+x+" "+y+"l"+w+" "+h+" -"+w+" "+h+" -"+w+" -"+h+"Z",cls);
    switch(type){
      case "twin":{
        grid();
        for(const y of [106,73,40]){
          diamond(200,y,74,32,"plate");
          diamond(200,y,74,32,y===40?"edge":"trace");
          path("M126 "+(y+32)+"v10l74 32 74-32v-10M200 "+(y+64)+"v10","muted");
        }
        for(const x of [126,274])line(x,84,x,136,"muted");
        path("M46 88h50l30-16 M354 120h-49l-31 18");dot(126,72);dot(274,138);
        label(62,55,data.count,"value");label(62,75,"Einträge");
        label(338,87,data.edges,"value");label(338,107,"Bezüge");
        break;
      }
      case "training":{
        for(let i=0;i<3;i++){
          const x=69+i*131;
          if(i)line(x-89,100,x-42,100,i<=data.stage?"edge":"muted");
          dial(x,100,47,32);circle(x,100,36,i<=data.stage?"edge":"muted");
          if(i<data.stage)path("M"+(x-12)+" 99l8 9 18-21","edge");
          else label(x,108,"0"+(i+1),i===data.stage?"value":"dim");
          label(x,171,["Vorführen","Testen","Freigeben"][i]);
        }
        break;
      }
      case "profile":{
        dial(200,106,94,64);arc(200,106,81,1,-90,"track");
        if(data.total)arc(200,106,81,1-data.stale/data.total);
        circle(200,106,63,"muted");circle(200,87,18,"edge");
        path("M165 137c0-34 70-34 70 0","edge");
        for(const [x,a,n,labelText] of [[58,119,data.total,"Angaben"],[342,281,data.stale,"Überfällig"]]){
          line(a,106,x,106);dot(a,106);label(x,92,n,"value");label(x,130,labelText);
        }
        break;
      }
      case "health":{
        const {cpu,online,services}=data;
        dial(133,105,95,64);arc(133,105,80,.75,135,"track");arc(133,105,80,percent(cpu)*.0075,135);
        label(133,115,cpu==null?"–":Math.round(cpu)+" %","big");label(133,143,"CPU");
        label(307,85,services?online+" / "+services:"–","value");label(307,111,"Dienste bereit");
        line(251,132,363,132,"track");
        if(online)line(251,132,251+112*online/services,132,"beam");
        break;
      }
      case "load":
        data.forEach(([name,n],i)=>{
          const x=70+i*130;
          dial(x,102,61,40);arc(x,102,48,.75,135,"track");arc(x,102,48,percent(n)/100*.75,135);
          label(x,108,n==null?"–":Math.round(n)+" %","value");label(x,141,name);
        });
        break;
      case "level":
      case "progress":{
        const progress=type==="progress",current=progress?(data.total?data.done/data.total:null):data.n;
        const span=progress?1:4;
        dial(200,111,97,64);arc(200,111,82,.75,135,"track");arc(200,111,82,current/span*.75,135);
        if(!progress)for(let i=0;i<=4;i++){
          const a=Math.PI*(.75+i*.375);
          const x=Math.cos(a),y=Math.sin(a);
          label(200+x*61,116+y*61,i,i>data.maximum?"dim":"");
          if(i===current)dot(200+x*82,111+y*82);
        }
        label(200,124,current==null?"–":progress?Math.round(current*100)+" %":current,"big");
        label(200,178,progress?"Erreicht":"Stufe");
        break;
      }
      case "network":
      case "links":{
        const project=type==="links";
        circle(200,106,82,"faint");circle(200,106,60,"muted");dial(200,106,55,40);circle(200,106,41,"edge");
        label(200,114,project?"Projekt":"B1","value");
        data.forEach(([name,n],i)=>{
          const x=i%2?334:66,y=i<2?48:164,sign=i%2?1:-1;
          const link=x-sign*47;
          path("M"+(200+sign*41)+" 106L"+(200+sign*60)+" 106L"+link+" "+y);
          dot(link,y);label(x,y+3,number(n),"value");label(x,y+26,name);
        });
        break;
      }
      case "stock":
      case "station":
      case "books":{
        grid();
        const stock=type==="stock",station=type==="station";
        const heights=station?[101,146]:stock?[50,91,132]:[40,66,92,118,144];
        for(const y of heights.slice().reverse()){
          diamond(200,y,83,36,"plate");diamond(200,y,83,36,"trace");
          if(stock){
            path("M117 "+(y+36)+"v28l83 36 83-36v-28M200 "+(y+72)+"v28","muted");
            line(158,y+18,241,y+54,"muted");
          }
        }
        if(station){
          path("M154 104V28h92v76Z","plate");path("M154 104V28h92v76ZM200 104v20m-16 0h32","edge");
          for(let i=-8;i<=8;i++){
            const h=3+Math.cos(i*.6)**2*(18-Math.abs(i)*2);
            line(200+i*4,66-h,200+i*4,66+h);
          }
        }else if(!stock){
          for(let i=0;i<5;i++)line(168+i*8,70-i*3.5,212+i*8,89-i*3.5,"trace");
        }
        const entries=station?["Phasen","Terminals"]:stock?["Artikel","Fehlmenge"]:["Quellen","Mit Vektor"];
        for(const [i,name] of entries.entries()){
          const x=i?343:57,y=i?94:60,tip=i?277:123;
          line(x,y+19,tip,y+19);dot(tip,y+19);label(x,y-9,number(data[i]),"value");label(x,y+10,name);
        }
        break;
      }
      case "queue":
      case "formats":{
        const max=Math.max(1,...data.map(([,n])=>n));
        for(let i=0;i<4;i++)line(122+64*i,24,122+64*i,188,"faint");
        data.forEach(([name,n],i)=>{
          const y=106+(i-(data.length-1)/2)*44;
          label(64,y+5,name);line(122,y,314,y,"track");
          if(n)line(122,y,122+192*n/max,y,"beam");
          label(345,y+7,number(n),"value");
        });
        if(!data.length)label(200,112,"Keine Dateien");
        break;
      }
      case "radar":
      case "iris":
      case "compass":
      case "clock":{
        const radar=type==="radar",iris=type==="iris",clock=type==="clock";
        dial(200,106,96,clock?60:72);
        for(const r of [30,55,80])circle(200,106,r,r===80?"trace":"muted");
        if(iris){
          for(let i=0;i<8;i++)path("M200 76l74 0","trace").setAttribute("transform","rotate("+i*45+" 200 106)");
          circle(200,106,30,"edge");
          if(data)dot(200,106);
          path("M100 48H74v26m226-26h26v26M100 164H74v-26m226 26h26v-26","edge");
        }else if(radar){
          path("M200 106V26A80 80 0 0 1 270 67Z","halo");line(200,106,270,67,"edge");
          label(200,115,data,"value");label(200,151,"Aktiv");
        }else if(clock){
          for(const [i,name] of ["00","06","12","18"].entries()){
            const a=Math.PI*i/2;
            label(200+69*Math.sin(a),111-69*Math.cos(a),name);
          }
          label(200,113,"24 h","value");
          for(const t of new Set(data)){
            const [h,m]=t.split(":").map(Number),angle=Math.PI*(h+m/60)/12;
            dot(200+80*Math.sin(angle),106-80*Math.cos(angle));
          }
        }else{
          path("M200 47l16 59-16 53-16-53Z M184 106l16-9 16 9","edge");
          path("M200 47v50l16 9Z","halo");
          label(200,40,"N");label(200,182,"S");label(130,111,"W");label(270,111,"O");
        }
        break;
      }
      case "route":
      case "history":{
        const route=type==="route",n=route?data:data.length;
        const y=x=>106+36*Math.sin((x-40)*Math.PI/160);
        const points=Array.from({length:81},(_,i)=>[40+4*i,y(40+4*i)].join(","));
        for(const dy of [-13,-7,0,7,13])shape("polyline",{points:points.join(" "),transform:"translate(0 "+dy+")",class:dy?"faint":"edge"});
        if(!n){label(200,46,route?"Noch keine Schritte":"Keine Einträge");break;}
        const count=Math.min(route?6:12,n);
        for(let i=0;i<count;i++){
          const x=count===1?200:40+320*i/(count-1);
          circle(x,y(x),route?16:6,"plate");
          if(route){label(x,y(x)+5,n>6&&i===5?"+"+(n-5):i+1);circle(x,y(x),16);}
          else if(data[i])dot(x,y(x));else circle(x,y(x),6);
        }
        if(!route)label(200,195,"Leuchtpunkt · Rücknahme möglich");
        break;
      }
      case "apps":{
        const cols=Math.ceil(data/3);
        for(let i=0;i<data;i++){
          const x=200+(i%cols-(cols-1)/2)*74,y=106+(Math.floor(i/cols)-1)*58;
          diamond(x,y-20,35,16,"plate");diamond(x,y-20,35,16,"trace");
          path("M"+(x-35)+" "+(y-4)+"v9l35 16 35-16v-9","muted");dot(x,y-4);
        }
        break;
      }
      case "code":
        dial(200,106,94,64);circle(200,106,84,"faint");
        path("M162 78l-32 28 32 28M238 78l32 28-32 28M217 54l-34 104","beam");
        if(data)dot(274,63);
        break;
    }
    svg.setAttribute("aria-label",[title,...legend].join(" · "));
    return mount;
  }
  // Jump links only focus the original controls. No action or approval is implicit.
  window.workshopGuide=(tab,lab,notes,steps,trial)=>{
    const guide=$("labGuide"),station=$("labStation");
    const current=$(tab);
    station.hidden=!lab||tab==="labOverview";
    if(station.hidden){guide.replaceChildren();return;}
    let heading,caption,detail,type,data,links;
    if(tab==="labModel"){
      heading="Projektzwilling";type="twin";
      const root=lab.rows.find(r=>r.name===$("labRoot").value);
      const related=root?lab.rows.filter(r=>r.driver===root.name||r.links.includes(root.name)):[];
      data={count:lab.rows.length,edges:lab.rows.reduce((n,r)=>n+Number(!!r.driver)+r.links.length,0)};
      caption=root?root.name+" · "+root.value+" "+root.unit:data.count?"Stand "+lab.rev:"Noch keine Projektdaten";
      detail=root?related.length+" direkte Abhängigkeiten":data.count?data.count+" Einträge · "+data.edges+" Bezüge":"Eintrag anlegen oder CAD-Maße einlesen.";
      links=[["labRoot","Ausgangsmaß"],["labForm","Eintrag"],["labCadFile","CAD einlesen"],
        [related.length?$("labRows").children[lab.rows.indexOf(related[0])]:"labRows",related.length?"Erster Bezug":"Einträge"]];
    }else if(tab==="labLearn"){
      heading="Lernstudio";type="training";
      data={stage:trial?2:steps?.length?1:0};
      caption=trial?"Beide Tests bestanden":steps?.length?number(steps.length)+(steps.length===1?" Schritt":" Schritte")+" zum Testen":"Vorführung vorbereiten";
      const active=lab.skills.filter(s=>s.status==="Aktiv").length;
      detail=lab.skills.length?active+" von "+lab.skills.length+" Fähigkeiten aktiv":"Noch keine Fähigkeit gespeichert.";
      links=[["labBegin","Vorführung"],["labSkillName","Verfahren"],["labExpected","Testfälle"],["labSkills","Versionen"]];
    }else if(tab==="labMemory"){
      heading="Mein Profil";type="profile";
      data={total:notes?.length??0,stale:notes?notes.filter(n=>n.stale).length:0};
      caption=selected("labPerson");
      detail=notes==null?"Profil wird geladen …":notes===false?"Profil nicht verfügbar.":data.total?data.total+" Angaben · "+data.stale+" überfällig":"Noch keine Angaben für dieses Profil.";
      links=[["labPerson","Profil"],["labTopic","Thema"],["labDays","Prüffrist"],["labNotes","Angaben"]];
    }else{
      heading="Diagnose";type="health";
      const h=lab.health,services=Object.values(h.services);
      data={cpu:h.load.cpu,online:services.filter(Boolean).length,services:services.length};
      caption=h.load.free==null?"RAM nicht gemessen":number(h.load.free)+" MiB RAM frei";
      detail=(services.length?data.online+" von "+services.length+" Diensten bereit":"Keine Dienstmessung")+" · "+h.runs+" Läufe";
      links=[["labHealth","Kapazität"],[$("labHealth").querySelector("h2"),"Laufzeiten"],["labDocker","Docker-Diagnose"],
        [current.querySelector('[data-open="power"]'),"System"]];
    }
    const box=element("div",undefined,"areaCaption"),choices=element("div",undefined,"areaLinks");
    box.append(element("small",heading),element("strong",caption),element("span",detail));
    for(const [ref,name] of links){
      const target=typeof ref==="string"?$(ref):ref;
      if(!target||target.hidden||target.disabled||!target.hasChildNodes()&&target.tagName==="DIV")continue;
      const link=actionButton("",()=>reveal(target));
      if(target.id)link.setAttribute("aria-controls",target.id);
      link.append(element("span",name));choices.append(link);
    }
    guide.replaceChildren(instrument(type,data,heading),box,choices);
  };

  window.workspaceViews=panel=>{
    const guide=$("areaGuide");
    let section=null,model=null,frame=0,last="",targets=[];
    const filters={control:["capFilter","#caps > label"],activity:["activityFilter","#actions > .card"]};
    function filter(reset=false){
      const config=filters[section?.id];
      if(!config)return;
      const [id,selector]=config;
      if(reset)$(id).value="";
      const value=$(id).value.trim().toLocaleLowerCase("de");
      for(const row of section.querySelectorAll(selector)){
        const content=section.id==="control"?row.firstChild.textContent:row.textContent;
        const hide=!!value&&!content.toLocaleLowerCase("de").includes(value);
        if(hide!==row.hidden)row.hidden=hide;
      }
    }
    function render(){
      frame=0;
      if(!model||!section||!panel.open||section.hidden)return;
      filter();
      const [heading,caption,type,data,links]=views[section.id](model);
      const items=links.map(([ref,name])=>[typeof ref==="string"?$(ref):ref,name])
        .filter(([node,name])=>name&&available(node)&&section.contains(node));
      targets=items.map(([node])=>node);
      const signature=JSON.stringify([heading,caption,type,data,items.map(([node,name])=>[node.id,name])]);
      if(signature===last)return;
      last=signature;
      const index=[...guide.querySelectorAll("button")].indexOf(document.activeElement);
      const choices=element("div",undefined,"areaLinks");
      items.forEach(([,name],i)=>{
        const link=actionButton("",()=>reveal(targets[i]));
        if(targets[i].id)link.setAttribute("aria-controls",targets[i].id);
        link.title=name;
        link.append(element("span",name));choices.append(link);
      });
      const headingBox=element("div",undefined,"areaCaption");
      headingBox.append(element("small",heading),element("strong",caption));
      // Values in a reduced drawing would be too small to read on a phone.
      if(["load","queue","network","links","formats","station"].includes(type)){
        const rows=type==="station"?[["Phasen",data[0]],["Terminals",data[1]]]:data;
        const metrics=rows.map(([name,value])=>name+" "+(type==="load"&&value!=null?Math.round(value)+" %":number(value)));
        headingBox.append(element("span",metrics.join(" · "),"smallMetrics"));
      }
      guide.replaceChildren(instrument(type,data,heading),headingBox,choices);
      if(index!==-1)choices.children[index]?.focus({preventScroll:true});
    }
    function schedule(){
      if(!frame)frame=requestAnimationFrame(render);
    }
    const observer=new MutationObserver(schedule);
    function clear(){
      observer.disconnect();
      if(section){
        section.removeEventListener("change",schedule);
        const config=filters[section.id];
        if(config){$(config[0]).removeEventListener("input",schedule);filter(true);}
      }
      cancelAnimationFrame(frame);frame=0;last="";targets=[];model=section=null;
      panel.classList.remove("withGuide");
      guide.replaceChildren();guide.hidden=true;
    }
    function open(id,s){
      if(section?.id!==id||!s||model?.project!==s.project||!panel.open)clear();
      if(!s||!Object.hasOwn(views,id)||!panel.open)return;
      model=s;
      if(!section){
        section=$(id);
        panel.classList.add("withGuide");guide.hidden=false;
        observer.observe(section,{subtree:true,childList:true,characterData:true,attributeFilter:["hidden","value","max"]});
        section.addEventListener("change",schedule);
        if(filters[id])$(filters[id][0]).addEventListener("input",schedule);
      }
      cancelAnimationFrame(frame);render();
    }
    return {open,clear};
  };
})();
