"use strict";
// This guide moves between existing project forms. Only those forms may send requests.
// Keep the current selection in this tab, never a copy of a credential or a pairing code.
window.setupGuide=(()=>{
  const box=$("setupGuide"),desk=$("desk"),links=$("guideLinks"),message=$("guideMessage");
  const area=()=>desk.dataset.section;
  const visible=id=>$(id)&&!$(id).closest("[hidden]");
  const idle=()=>desk.open&&desk.getAttribute("aria-busy")!=="true"&&!$("confirm").open;
  let project="",epoch=null,allowed=false,step=null;
  function focus(id){
    const target=$(id);
    if(!target||target.disabled||!visible(id)){
      message.textContent="Dieser Schritt ist noch nicht verfügbar. Dienst und Freigabe prüfen, dann erneut versuchen.";
      return;
    }
    for(let p=target.parentElement;p&&p!==desk;p=p.parentElement)
      if(p.tagName==="DETAILS")p.open=true;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:"center"});
  }
  function link(label,action){
    const b=element("button",label);
    b.type="button";
    const current=step;
    b.onclick=()=>{
      if(!idle()||current!==step)return;
      message.textContent="";
      if(typeof action==="string")focus(action);else action();
    };
    links.append(b);
  }
  function reset(){
    const previous=step;
    step=null;box.hidden=true;
    previous?.cleanup?.();
    $("guideTitle").textContent=$("guideHint").textContent=message.textContent="";
    links.replaceChildren();
    $("guideStart").hidden=false;
  }
  function draw(anchor,kind,n,total,title,hint,more={}){
    step={kind,...more};
    $(anchor).before(box);
    box.hidden=false;$("guideStart").hidden=true;
    $("guideProgress").max=total;$("guideProgress").value=n;
    $("guidePosition").textContent="Einrichtung · "+n+" von "+total;
    $("guideTitle").textContent=title;
    $("guideHint").textContent=hint;
    message.textContent="";links.replaceChildren();
    $("guideBack").hidden=n===1||!!step.done;
    $("guideCancel").textContent=step.done?"Fertig":"Abbrechen";
  }
  function access(){
    if(visible("deviceAdminPin"))focus("deviceAdminPin");
    else if(visible("systemCode"))focus("systemCode");
    else if(visible("deviceCode"))focus("deviceCode");
    else message.textContent="Im lokalen Projekt den Adminzugang öffnen. Bei Privatmodus oder Notstopp bleibt die Einrichtung gesperrt.";
  }
  function choose(){
    if(!project||!desk.open||area()!=="nodes")return;
    if(step&&step.kind!=="choose")reset();
    $("guideReceipt").textContent="";
    draw("discoveryPanel","choose",1,3,"Welches Gerät möchtest du einrichten?",
      "Wähle am Fund „Einrichten“. Prüfe Namen, Raum und Kennung. Fehlt der Treffer, wähle den passenden Weg unten.");
    if(!allowed)link("Einrichtung freigeben",access);
    if(visible("discoveryPanel"))link("Funde durchsuchen","discoverySearch");
    link("Sauger mit MQTT-Zugang",()=>manual("vacuum"));
    link("WLED-Leuchte",()=>manual("wled"));
    link("Raumterminal",terminal);
  }
  function manual(kind){
    const robot=kind==="vacuum",target=robot?"vacId":"wledKey";
    if(!visible(target)){
      message.textContent="Gerätebereich gesperrt oder Dienst inaktiv. Zugang und Dienst prüfen, dann hier erneut auswählen.";
      if(!allowed)access();
      return;
    }
    const field=$(target).closest("details");
    if(!allowed&&$(robot?"vacPair":"wledPair").disabled){
      draw("discoveryPanel","unlock",2,3,"Zugang zur Einrichtung",
        "Gib erst die Einrichtung frei. Anschließend kannst du die Kennung eintragen.",{resume:kind});
      message.textContent="Zum Binden erst die Einrichtung freigeben.";
      link("Freigabe prüfen",access);
      if(visible("deviceCode"))window.openDeviceAccess();else access();
      return;
    }
    field.open=true;
    draw(field.id,kind,2,3,robot?"Vorhandenen Sauger binden":"Leuchte zuordnen",robot?
      "Die MQTT-Kennung steht in Valetudo. Für die Einrichtung genügt Gerätestufe 2. Mit „Binden“ zuerst die Vorschau prüfen.":
      "Kennung, Name, Raum und Helligkeitsgrenze prüfen. „Neue Leuchte zuordnen“ zeigt die Vorschau.");
    link("Zur Kennung",target);
    focus(target);
  }
  function found(row,cleanup){
    if(row.kind==="vacuum"){manual("vacuum");return;}
    const robot=row.kind==="valetudo";
    const label=[row.display||row.name||row.title,row.room,row.id.slice(0,8)].filter(Boolean).join(" · ");
    draw(robot?"vacSetup":"discoveryEdit",row.kind,2,robot?3:4,label,robot?
      "Zugang wählen und Verbindung prüfen. Nur die bestätigte Bindung zählt. Noch kein Fahrbefehl.":
      "Namen und Raum zuordnen. Nach der Bestätigung kannst du die Kanäle prüfen.",{id:row.id,cleanup});
    link(robot?"Zur Verbindung":"Zum Namen",robot?"vacSetup":"discoveryName");
  }
  function mapped(row,cleanup){
    if(step?.id!==row.id||step.kind!==row.kind)return;
    const prefix=row.kind==="tuya"?"ty":"sh";
    draw(prefix+"Panel",row.kind,3,4,$(prefix+"Device").selectedOptions[0]?.textContent||"Kanäle einrichten",
      "Zuordnung gespeichert. Prüfe Gerät und Kanäle in der Vorschau. Die Einrichtung schaltet keinen Ausgang.",
      {id:row.id,saved:"Die Zuordnung bleibt gespeichert. Die Kanalprüfung steht noch aus.",cleanup});
    link("Zum Gerät",prefix+"Device");
    focus("guideTitle");
  }
  function paired(kind,id,source="",device=id){
    if(!step||area()!=="nodes"||!id)return;
    const fromLan=step.kind==="valetudo"&&kind==="vacuum"&&source===step.id;
    if(!fromLan&&(kind!==step.kind||step.id&&step.id!==id||source))return;
    const [anchor,target]=({vacuum:["vacPanel","vacSelect"],wled:["wledPanel","wledDevice"],
      shelly:["shPanel","shDevice"],tuya:["tyPanel","tyDevice"]})[kind];
    if($(target).value!==id)return;
    const n=kind==="vacuum"||kind==="wled"?3:4;
    draw(anchor,kind,n,n,"Eingerichtet · "+$(target).selectedOptions[0].textContent,
      "Die Bindung ist gespeichert. Gerätegrenzen bleiben wirksam. Weitere Zugänge und die Automatik gibst du getrennt frei.",
      {done:true,id});
    link("Gerät prüfen",target);
    if(visible("deviceSetup"))link("Bedienrechte",()=>{
      const current=step;
      window.openDeviceAccess("manual",null,null,{kind,id:device,active:()=>current===step&&area()==="nodes"});
    });
    focus("guideTitle");
  }
  function terminal(){
    if($("worldNav").hidden){
      message.textContent="Terminals sind hier nicht verfügbar. Prüfe den lokalen Adminzugang im gewählten Projekt.";
      return;
    }
    window.goWorkspace("world",false,p=>{
      if(project!==p)return;
      draw("worldBody","terminal",2,3,"Terminal verbinden oder auswählen",
        "Öffne am Terminal die Kopplung. Gleiche die Anfrage ab oder nutze einen Einmalcode. Bereits gekoppelt? Wähle direkt „Konfigurieren“.");
      $("worldTerminals").open=true;
      link("Neue Kopplung","worldStation");
      link("Gekoppelte Terminals",()=>focus("worldClients"));
      focus("guideTitle");
    });
  }
  function station(row){
    if(area()!=="world"||step?.kind!=="terminal"||row.project!==project)return;
    const title="Terminal · "+(row.displayName||row.name)+" · "+row.room;
    const hint=row.stale?"Rechte geändert. Kopplung prüfen.":"Kopplung vorhanden. Prüfe Standort, Anzeige und Freigaben. Änderungen erst in der Vorschau bestätigen.";
    if(step.id===row.key){
      if($("guideTitle").textContent!==title)$("guideTitle").textContent=title;
      if($("guideHint").textContent!==hint)$("guideHint").textContent=hint;
      return;
    }
    draw("worldBody","terminal",3,3,title,hint,{done:true,id:row.key});
    link("Zum Terminal","worldStationTitle");
    link("Persönliche Rechte","worldStationPersonal");
    link("Geräterechte","worldStationDevices");
  }
  function end(back){
    if(!step||!idle())return;
    const saved=step.saved;
    if(step.kind==="terminal"&&step.done){
      reset();focus("worldStationTitle");return;
    }
    reset();
    window.goWorkspace("nodes",false,p=>{
      if(p!==project)return;
      if(back){choose();focus("guideTitle");}
      else focus("guideStart");
      $("guideReceipt").textContent=saved||"";
    });
  }
  $("guideBack").onclick=()=>end(true);
  $("guideCancel").onclick=()=>end(false);
  $("guideStart").onclick=()=>{if(idle()){choose();focus("guideTitle");}};
  return {choose,found,mapped,paired,station,reset,
    setContext(state){
      const next=!!(state.deviceAdmin?.active||state.deviceSetup?.rightsSeconds);
      if(project!==state.project||state.policy.epoch!==epoch||allowed&&!next&&step?.kind!=="valetudo"||state.initiative.stopped){
        reset();$("guideReceipt").textContent="";
      }
      project=state.project;epoch=state.policy.epoch;allowed=next;
      if(step?.kind==="choose")choose();
    },
    manualActive(){
      return area()==="nodes"&&(step?.kind==="wled"||step?.kind==="vacuum")&&!step.done&&
        document.activeElement===$(step.kind==="wled"?"wledKey":"vacId");
    },
    rendered(){
      if(allowed&&step?.resume&&area()==="nodes")manual(step.resume);
    },
    deviceSelection(kind,id){
      if(step?.kind===kind&&(step.saved||step.done)&&step.id!==id){
        reset();
        $("guideReceipt").textContent="Geräteauswahl geändert. Bitte erneut auswählen.";
      }
    },
    leave(){reset();$("guideReceipt").textContent="";},
    forget(kind){if(step?.kind===kind)reset();},
    missing(kind,id){
      if(step?.kind===kind&&step.id===id&&!step.done){
        reset();
        $("guideReceipt").textContent="Auswahl nicht mehr verfügbar. Gerät und Freigabe prüfen und erneut auswählen.";
      }
    },
    registered(){
      if(step?.kind==="valetudo")
        step.saved="MQTT-Zugang gespeichert. Verbindung und Bindung stehen noch aus.";
    },
    waiting(){
      if(step?.kind==="terminal"&&!step.done){
        step.saved="Kopplung freigegeben. Die Bestätigung am Terminal kann noch ausstehen.";
        message.textContent=step.saved+" Danach unter „Konfigurieren“ fortfahren.";
      }
    },
    stations(rows){
      if(step?.kind!=="terminal"||!step.id)return;
      const row=rows.find(r=>r.key===step.id&&r.project===project);
      if(row)station(row);else reset();
    }
  };
})();
