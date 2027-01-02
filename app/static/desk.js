"use strict";
(() => {
  const panel=$("desk"),msg=$("deskMessage"),val=id=>$(id).value;
  let state=null, ctrl=null,epoch=0,original=null,job=null;
  let submittedGoal="",capDraft=null,policyStale=false,deviceReload=false;
  const goalDraft=()=>val("goal")||val("criterion")?JSON.stringify([val("goal"),val("criterion")]):"";
  let savedEditor={body:"",path:""},draftCursor=null;
  const row=()=>element("div",undefined,"row");
  const block=(parent,title,subtitle)=>{
    const card=element("section",undefined,"card");
    card.append(element("strong",title));
    if(subtitle)card.append(element("small",subtitle));
    parent.append(card);
    return card;
  };
  const time=t=>new Date(t*1000).toLocaleString("de-DE");
  let clearHint=()=>{},sectionVersion=0,lessonHint="";
  function info(s,error=false,control=null,loading=false){
    lessonHint=error&&control===$("demoStart")?s:"";
    clearHint();
    clearHint=()=>{};
    if(msg.parentElement!==panel)$("deskSwitch").after(msg);
    viewState(msg,s,error?"error":loading?"loading":"");
    if(!error||!panel.open)return;
    if(control&&panel.contains(control)&&control.getClientRects().length){
      // Keep the live region in the normal flow. Do not cover the field or the sticky navigation.
      const anchor=control.closest(".row,.capgrid,label")||control;
      (anchor.closest(".row,.capgrid")||anchor).before(msg);
      const description=control.getAttribute("aria-describedby");
      control.setAttribute("aria-describedby",[description,msg.id].filter(Boolean).join(" "));
      clearHint=()=>{
        if(description===null)control.removeAttribute("aria-describedby");
        else control.setAttribute("aria-describedby",description);
      };
      control.focus({preventScroll:true});
    }else{
      msg.tabIndex=-1;
      msg.focus({preventScroll:true});
    }
    msg.scrollIntoView({block:"start"});
  }
  const empty=(...ids)=>ids.forEach(id=>$(id).replaceChildren());
  const textBox=(title,body)=>{
    const node=element("details");
    node.append(element("summary",title),element("p",body));
    return node;
  };
  window.showEvidence=(parent,refs)=>{
    const box=element("div",undefined,"evidence");
    refs.forEach((r,i)=>{
      const part=textBox("["+(i+1)+"] "+r.name+" · "+r.location,r.body);
      if(r.hash)part.append(element("small","Stand "+r.hash.slice(0,12)));
      box.append(part);
    });
    parent.append(box);
  };
  const sections=[...$("deskNav").querySelectorAll("button")];
  const navigation=window.projectNavigation(sections),views=window.workspaceViews(panel);
  const show=(id,modelPath="")=>{
    if(!panel.open)return;
    if(panel.dataset.section!==id)window.setupGuide.leave();
    if(panel.dataset.section!==id){window.management?.clearHint();sectionVersion++;info("");gallery.close();}
    if(id!=="power")window.dialogLearning?.close();
    if(id!=="tools")clearScreenText();
    if(panel.dataset.section==="dimensions"&&id!=="dimensions")measures.clear();
    if(panel.dataset.section==="partner"&&id!=="partner")studio.leave();
    if(panel.dataset.section==="assistance"&&id!=="assistance")assistant.reset();
    if(panel.dataset.section==="locations"&&id!=="locations")locations.reset();
    if(panel.dataset.section==="inventory"&&id!=="inventory")inventory.reset();
    if(panel.dataset.section==="life"&&id!=="life")life.reset();
    if(panel.dataset.section==="world"&&id!=="world")world.leave();
    if(panel.dataset.section==="nodes"&&id!=="nodes"){
      vacuum.leave();accessIntent=null;clearAccessList();
    }
    panel.dataset.section=id;
    if(id==="sources"&&state){
      $("includeNote").disabled=true;
      notes();
    }
    if(id==="nodes"&&state)vacuum.enter();
    if(id==="assistance"&&state)assistant.enter();
    if(id==="locations"&&state)locations.enter();
    if(id==="inventory"&&state)inventory.enter();
    if(id==="life"&&state)life.enter(state.project);
    if(id==="world"&&state)world.enter(state.project);
    window.consoleUI.highlight(id);
    if(id!=="rooms"&&!$("rooms").hidden)rooms.reset();
    if(id==="rooms")rooms.enter();
    if(id!=="eyes"&&!$("eyes").hidden)eyes.reset();
    sections.forEach(b=>{
      const chosen=b.dataset.panel===id;
      $(b.dataset.panel).hidden=!chosen;
      b.setAttribute("aria-current",String(chosen));
    });
    const chosen=sections.find(b=>b.dataset.panel===id);
    $("deskTitle").textContent=chosen?.textContent||"Projekte";
    navigation.display(chosen);
    views.open(id,state);
    if(id==="control"&&policyStale&&!ctrl)run(reload);
    apartment.enter(id);
    if(id==="partner"&&state){
      if(modelPath)partner.overview();
      if(!$("labOverview").hidden)studio.enter(state,modelPath);
    }
    if(id==="personal"&&state)day.enter(state);
    panel.scrollTop=0;
    if(id==="dimensions"&&state){measures.enter(state);$("leaveMeasure").focus({preventScroll:true});}
  };
  for(const button of sections){
    button.onclick=()=>show(button.dataset.panel);
    button.onfocus=()=>{
      if(button.matches(":focus-visible"))button.scrollIntoView({block:"nearest",inline:"nearest",behavior:"instant"});
    };
  }
  $("deskOverview").onclick=()=>{show("overview");$("deskTitle").focus({preventScroll:true});};
  function dismissConfirmation(){
    if(!deskConfirmation)return;
    const box=$("confirm");
    deskConfirmation=null;
    if(box.open)box.close("no");
    $("preview").textContent=$("extraCode").value="";
    $("stepUp").hidden=true;
  }
  function reset(){
    window.setupGuide.leave();
    dismissConfirmation();
    $("deviceAdminPin").value=$("systemCode").value="";
    $("systemUnlock").open=false;
    $("deviceAdminState").textContent="";
    $("deviceAdmin").hidden=true;
    window.management?.clearHint();
    renderDeviceSetup(null);
    window.cancelSetting($("editor"));
    submittedGoal="";capDraft=null;policyStale=deviceReload=false;
    savedEditor={body:"",path:""};
    draftCursor=null;
    views.clear();studio.leave();navigation.reset();day.reset();floor.reset();apartment.reset();
    window.dialogLearning?.close();
    info("");
    assistant.reset();locations.reset();inventory.reset();life.reset();world.reset();measures.clear();vacuum.reset();wled.reset();directory.reset();house.reset();nodes.reset();partner.reset();board.reset();initiative.reset();
    rooms.reset();
    eyes.reset();
    extra.reset();
    epoch++;interrupt();state=null;original=null;job=null;
    clearScreenText();
    clearComparison();
    for(const i of panel.querySelectorAll("input,textarea"))if(i.type==="checkbox")i.checked=false;else i.value="";
    editorSize();
    for(const option of searches){
      $(option.id).disabled=true;
      $(option.id+"Status").textContent="";
      $(option.id+"Retry").hidden=true;
    }
    for(const i of panel.querySelectorAll("details"))i.open=false;
    for(const i of panel.querySelectorAll("select"))i.selectedIndex=0;
    $("startAt").disabled=$("period").disabled=false;
    $("timerChoice").hidden=$("timerOccurrence").disabled=true;
    $("timerOccurrence").replaceChildren();
    $("noteChoice").textContent="";
    stationPreview(null);
    withdrawal(false);
    empty("deskProject","folder","docList","evidence","planList","planDetail","tips","inbox","catalog",
          "timerList","audit","programResult","toolPath","sharedNote","taskPath","timerVersion","taskProgram",
          "localLinks","advice","githubStatus","deskMessage","briefing","past","sharedFacts","watchList","publicReport",
          "pressure","benches","gaps","caps","limits","factId");
  }
  window.deskReset=()=>{
    if(panel.open){panel.close();reset();window.consoleUI.returnFromWork();}
  };
  function revokeLesson(policyChanged=false){
    const ended=board.revokeLesson(policyChanged);
    if(!ended&&(!ctrl?.lesson||ctrl.lessonEnded))return false;
    if(ctrl?.lesson){
      ctrl.lessonEnded=true;
      dismissConfirmation();
    }
    if(panel.dataset.section==="controlCenter"){
      // A late comparison, simulation or reload must not replace the newer notice.
      if(ctrl)ctrl.superseded=true;
      info("Lernfreigabe abgelaufen oder widerrufen. Bitte Vorlagen prüfen und Lernen neu starten.",true,$("demoStart"));
    }
    return true;
  }
  // A manual reload and the periodic status request can observe a change
  // in either order. Check the old fields before adopting the new epoch.
  function recheckDrafts(){
    if(!original&&!editorDirty()&&!val("screenText")&&!val("newSource")&&!extra.loaded()&&
        !val("officeBody")&&!val("officeTitle")&&!board.hasText()&&!ctrl?.suggest&&
        $("desktopImage").hidden&&$("dynamicImage").hidden)return false;
    leaveAdminView(false,true);
    return true;
  }
  window.deskScope=s=>{
    if(!s.desk||searches.some(o=>o.project&&o.project!==s.project))window.clearSearchOptions();
    if(!state)return;
    if(!s.desk||state.project!==s.project){window.deskReset();return;}
    const changed=state.policy.epoch!==s.policyEpoch;
    if(changed&&recheckDrafts())return;
    const id=panel.dataset.section;
    const scoped=["nodes","world","life","inventory","assistance","locations","rooms","personal",
      "partner","overview","dimensions","apps","flows"].includes(id);
    if(changed&&scoped||["dimensions","partner"].includes(id)&&!s.partner&&!s.deviceAdmin?.system){
      window.deskReset();return;
    }
    if(changed||state.policy.level!==s.level){
      policyStale=true;
      $("ownerCode").value="";
      if(changed&&revokeLesson(true))window.reloadDevicePanels();
      else if(id==="control"&&!ctrl)run(reload);
    }
  };
  panel.onclose=()=>{if(!panel.open&&$("main").dataset.view==="work"){reset();window.consoleUI.returnFromWork();}};
  function cursor(){
    const field=document.activeElement;
    if(!field?.matches("#editor,#goal,#criterion,#flowJson,#targetFile,#officeBody,#newSource,#agendaEdit input,#agendaEdit textarea")||
        field.selectionStart==null)return null;
    return {field,start:field.selectionStart,end:field.selectionEnd,direction:field.selectionDirection,
      top:field.scrollTop,left:field.scrollLeft,desk:panel.scrollTop,section:sectionVersion};
  }
  // A click can collapse the field selection before the button's click handler.
  document.addEventListener("pointerdown",e=>{
    draftCursor=panel.open&&e.target.closest("button")?cursor():null;
  },true);
  window.closeDesk=async (leave=window.deskReset)=>{
    const mark=epoch,selection=cursor()||draftCursor;
    draftCursor=null;
    if(window.hasDeskDraft()&&!await window.askSetting($("editor"),"Ungespeicherte Eingaben",
        "Projektansicht schließen und ungespeicherte Entwürfe verwerfen? Mit Abbrechen bleiben sie hier.")){
      if(selection&&selection.section===sectionVersion&&panel.open&&mark===epoch&&active&&
          !document.hidden&&!document.querySelector("dialog:modal")&&selection.field.getClientRects().length){
        const {field,start,end,direction,top,left,desk}=selection;
        field.focus({preventScroll:true});field.setSelectionRange(start,end,direction);
        field.scrollTop=top;field.scrollLeft=left;panel.scrollTop=desk;
      }
      return;
    }
    if(panel.open&&mark===epoch)leave();
  };
  $("deskClose").onclick=()=>window.closeDesk();
  $("leaveMeasure").onclick=()=>show("overview");
  function openDesk(){
    if(!panel.open){
      window.consoleUI.view("work");
      panel.show();
      show("overview");
    }
  }
  function options(id,values){
    const old=val(id);
    $(id).replaceChildren(...values.map(([k,label])=>new Option(label,k)));
    if(values.some(([k])=>String(k)===old))$(id).value=old;
  }
  const apps=[["text","Datei lesen"],["markdown","Pandoc · Markdown in Text"],
      ["statistics","Zählen · Zeilen, Wörter, Byte"],["pdf","PDF-Text"],["browser","Chromium · HTML durchsuchen"]];
  for(const id of ["toolApp","taskApp"])options(id,apps);
  const pending=new Set();
  async function sendAction(action,data={},current=()=>true){
    const mark=epoch,owner=ctrl,signal=owner?.signal,proof=deviceAccess.forRequest("desk");
    const isCurrent=()=>mark===epoch&&panel.open&&!signal?.aborted&&!owner?.lessonEnded&&proof===deviceAccess.forRequest("desk");
    const status=action==="equipment"&&data.verb==="status"||action==="location"&&data.verb==="read"||action==="world"&&["pulse","view"].includes(data.verb);
    // The server owns a single session lock. Let an in-flight read finish before
    // sending the original action once. Stops always bypass this wait.
    if(!["halt","endVision","initiativePause","missionPause"].includes(action)){
      while(pending.size){
        const wait=[...pending].filter(p=>status||p.status);
        if(!wait.length)break;
        await Promise.allSettled(wait.map(p=>p.request));
        if(!isCurrent()||!current())throw new DOMException("Abbruch","AbortError");
      }
    }
    if(owner?.lessonEnded)throw new DOMException("Abbruch","AbortError");
    const request=api("desk",{...data,action,project:state.project},signal).then(r=>r.json());
    const entry={request,status};
    pending.add(entry);
    try{
      const out=await request;
      if(!isCurrent())throw new DOMException("Abbruch","AbortError");
      return out;
    }finally{pending.delete(entry);}
  }
  // Keep the module's disabled state intact while a different action uses the session.
  function markBusy(button){
    if(ctrl&&!(ctrl.refresh&&button.dataset.deskAction==="priority"))button.setAttribute("aria-disabled","true");
    else button.removeAttribute("aria-disabled");
  }
  function lockPolicyInputs(){
    for(const input of panel.querySelectorAll("#projectLevel,#caps select,#ownerCode,#discardCaps"))
      input.disabled=!!ctrl?.savingPolicy;
  }
  function updateButtons(){
    lockPolicyInputs();
    panel.setAttribute("aria-busy",String(!!ctrl));
    panel.querySelectorAll("[data-desk-action]").forEach(markBusy);
  }
  function interrupt(){
    ctrl?.abort();ctrl=null;updateButtons();
  }
  async function run(fn,trigger=null){
    if(ctrl)return;
    const token=new AbortController();ctrl=token;
    token.feedbackSection=sectionVersion;
    token.refresh=fn===reload;
    token.suggest=trigger===$("wSuggest");
    token.lesson=["demoStart","demoShow","demoSave"].includes(trigger?.id);
    // A background reload after losing the admin role can race with the
    // lesson response. Keep its notice until the next action or navigation.
    const retainNotice=token.refresh&&!trigger&&!!lessonHint;
    token.savingPolicy=trigger===$("applyCaps")||trigger===$("panic");
    updateButtons();
    if(!retainNotice)info(token.refresh?"Aktualisiere Projekt …":"Wird verarbeitet …",false,null,true);
    try{
      const answer=await fn();
      if(ctrl===token&&!token.superseded){
        if(!retainNotice)info(answer||"");
        else if(lessonHint)msg.textContent=lessonHint;
      }
    }catch(e){
      // Validation can open the section containing the field that needs correction.
      if(ctrl===token&&!token.superseded&&(token.feedbackSection===sectionVersion||
          (e.field instanceof HTMLElement&&panel.contains(e.field)&&e.field.getClientRects().length))){
        window.setupGuide.failed(trigger);
        if(retainNotice&&lessonHint)msg.textContent=lessonHint+" Aktualisierung fehlgeschlagen. Bitte Projekt neu laden.";
        else info(e.name==="AbortError"?"Abgebrochen":e.message,true,e.field||trigger);
      }
    }
    finally{
      if(ctrl===token){
        ctrl=null;updateButtons();
        if(deviceReload)window.reloadDevicePanels();
      }
    }
  }
  // Device requests must wait for an ongoing grant, but must never take the
  // global lock themselves. Pauses and ending admin access must stay available.
  function whenIdle(button,fn){
    button.dataset.deskAction="normal";
    markBusy(button);
    button.onclick=()=>{
      if(!ctrl&&panel.open&&panel.contains(button))return fn();
    };
  }
  function connect(button,fn,priority){
    button.dataset.deskAction=priority?"priority":"normal";
    markBusy(button);
    button.onclick=()=>{
      if(priority&&ctrl?.refresh)interrupt();
      return run(fn,button);
    };
    return button;
  }
  const bind=(id,fn,priority=false)=>connect($(id),fn,priority);
  const action=(label,fn,priority=false)=>connect(actionButton(label),fn,priority);
  async function reload(waitForStation=false){
    const mark=epoch;
    const revisions=searches.map(o=>o.revision);
    const proof=deviceAccess.forRequest("desk");
    const s=await (await api("desk",undefined,ctrl?.signal)).json();
    if(mark!==epoch||!active||!panel.open)return;
    if(state&&s.project!==state.project){window.deskReset();return;}
    if(proof!==deviceAccess.forRequest("desk")){deviceReload=true;return;}
    deviceAccess.status(s.deviceAdmin);
    // A confirmed change of project permissions can invalidate the login.
    // The returned ordinary view already reflects that change. Loading it
    // twice would erase the success message and the new project limits.
    if(mark!==epoch||!panel.open||s.deviceAdmin?.active&&proof!==deviceAccess.forRequest("desk"))return;
    deviceReload=false;
    if(state&&!state.initiative.stopped&&s.initiative.stopped){
      // A local stop opens the recovery controls. When a metrics refresh
      // discovers the stop, keep its explanation in the current view.
      const power=panel.dataset.section==="power";
      const model=$("aiPanel").querySelector("details");
      const expanded=power&&model.open;
      reset();
      show(power?"power":"initiative");
      if(expanded)model.open=true;
    }else if(state&&state.policy.epoch!==s.policy.epoch){
      if(recheckDrafts())return;
      $("ownerCode").value="";
      revokeLesson(true);
    }
    state=s;policyStale=false;
    const worldReady=render(s,revisions);
    if(waitForStation===true)await worldReady;
    if(mark!==epoch||!active||!panel.open)return;
    if(panel.dataset.section==="dimensions")measures.enter(s);
    if(panel.dataset.section==="sources")await notes();
    await partner.refreshNotes();
    return s.warning||(!s.studio?"Anwendungsdienst wird vorbereitet.":"");
  }
  $("work").onclick=()=>{
    if(panel.open&&panel.dataset.section==="overview"){window.closeDesk();return;}
    window.goWorkspace("overview");
  };
  bind("deskReload",reload);
  function withdrawal(show){
    $("deviceWithdrawal").hidden=!show;
    $("withdrawCode").value="";
    empty("withdrawRows");
  }
  bind("withdrawList",async()=>{
    const code=val("withdrawCode");
    $("withdrawCode").value="";
    const {grants}=await sendAction("deviceRights",{verb:"withdraw",code});
    empty("withdrawRows");
    for(const grant of grants){
      const line=row();
      line.append(element("span",grant.label),action("Widerrufen",async()=>{
        const code=val("withdrawCode");
        $("withdrawCode").value="";
        const reply=await sendAction("deviceRights",{verb:"revoke",code,id:grant.id});
        await reload();
        return reply.text;
      }));
      $("withdrawRows").append(line);
    }
    return "Zum Widerrufen den Code erneut eingeben.";
  });
  function stationPreview(request){
    $("stationApproval").hidden=!request;
    $("stationPreview").textContent=request?.preview||"";
    $("stationCode").value="";
  }
  async function decideStation(accept){
    const code=val("stationCode");
    $("stationCode").value="";
    const response=await sendAction("stationDecision",{accept,code,id:state.stationRequest.id});
    await reload();
    return response.text;
  }
  bind("stationConfirm",()=>decideStation(true));
  bind("stationDeny",()=>decideStation(false));
  let setupTimeout,accessScope=null,accessIntent=null,accessTimer,accessRevision=0;
  window.openDeviceAccess=(mode,profile=null,media=null,setup=null)=>{
    if(!panel.open||panel.dataset.section!=="nodes"||accessScope||$("deviceSetup").hidden)return;
    clearAccessList();
    accessIntent=mode?{mode,profile,media,setup}:null;
    $("deviceSetup").open=true;
    if($("controlAccess").hidden){$("deviceCode").focus();return;}
    if(mode)return ctrl?deviceList():run(deviceList);
  };
  const setupHome=document.createComment("Geräteeinrichtung");
  $("deviceSetup").before(setupHome);
  function clearStationAccess(){
    if(!accessScope)return;
    accessScope=null;
    setupHome.after($("deviceSetup"));
    $("deviceSetup").open=false;
    $("worldStationRights").hidden=true;
    $("worldStationRightsTitle").textContent="";
    clearAccessList();
  }
  function clearAccessList(){
    clearTimeout(accessTimer);
    $("accessUnavailable").hidden=$("accessMedia").hidden=$("accessDirectory").hidden=true;
    accessRevision++;
    $("accessPurpose").onchange=$("accessDuration").onchange=null;
    $("accessState").textContent="";
    $("accessCode").value=$("deviceCode").value="";
    $("accessDuration").value="hour";
    $("accessDevice").onchange=$("accessActor").onchange=null;
    $("deviceChoices").hidden=true;
    empty("deviceGrants","accessActor","accessDevice","accessSelection","accessNote");
  }
  async function stationAccess(r){
    if(r.project!==state.project||!r.key||$("deviceSetup").hidden||panel.dataset.section!=="world")
      throw new Error("Systemzugang oder lokale Einrichtung auf Projektstufe 4 erforderlich.");
    clearAccessList();
    accessIntent=null;
    accessScope={key:r.key,project:r.project,revision:r.revision};
    $("worldStationRightsTitle").textContent="Geräterechte · "+r.name+" · "+r.project;
    $("worldStationAccess").append($("deviceSetup"));
    $("worldStationRights").hidden=false;
    $("deviceSetup").open=true;
    const locked=$("controlAccess").hidden;
    $(locked?"deviceCode":"deviceList").focus();
    if(!locked)return deviceList();
    return "Für diese Ansicht zuerst die lokale Einrichtung freigeben.";
  }
  $("worldStationReturn").onclick=()=>{
    if(ctrl)return;
    clearStationAccess();
    $("worldStationDevices").focus();
  };
  window.reloadDevicePanels=()=>{
    if(!active||!state||!panel.open||document.hidden)return;
    if(ctrl){deviceReload=true;return;}
    deviceReload=false;
    run(reload);
  };
  function leaveAdminView(fromStatus,policyChange=false){
    // After saving a workshop note, only the selected person may be looked
    // up again, using the freshly authorized list. Never restore old notes.
    // Never carry loaded data, passwords or open confirmations into another view.
    const project=state.project,policy=state.policy.epoch,session=noteSession;
    const draft=!window.editorFromProject()&&editorDirty()?
      {body:val("editor"),path:val("targetFile")}:null;
    const caps=capDraft,applications=extra.drafts(),order=board.ownText();
    const inBoard=panel.dataset.section==="controlCenter";
    const lesson=inBoard&&(lessonHint||!$("demoActive").hidden||ctrl?.lesson);
    const selection=fromStatus&&panel.dataset.section==="partner"&&partner.savingNote();
    const login=deviceAccess.generation();
    const ownDraft=draft||caps||applications||order;
    if((!ownDraft&&!selection&&!lesson)||!active||project!==settingsProject){window.deskReset();return;}
    reset();
    show("overview");
    run(async()=>{
      const mark=epoch;
      try{await reload();}
      catch(error){
        if(lesson&&mark===epoch&&session===noteSession&&project===settingsProject){
          error.message="Lernfreigabe beendet. Aktualisierung fehlgeschlagen. Bitte Projekt neu laden.";
          error.field=$("demoStart");
        }
        throw error;
      }
      if(mark!==epoch||session!==noteSession||project!==settingsProject||login!==deviceAccess.generation()||
          state?.project!==project||!panel.open)return;
      if(state.initiative.stopped){window.deskReset();return;}
      if(order){
        for(const [id,value] of order)$(id).value=value;
        $("workSetup").open=true;
      }
      function showRevocation(retained){
        show("controlCenter");
        $("workLearn").open=true;
        ctrl.superseded=true;
        const hint=retained?" Dein eigener Entwurf bleibt in diesem Tab.":"";
        info("Lernfreigabe widerrufen. Bitte Lernen neu starten."+hint,true,$("demoStart"));
      }
      if(policyChange||state.policy.epoch!==policy){
        // Recreate only unsaved text from empty local fields. Never restore
        // old tool limits, selected files, links, passwords or confirmations.
        const office=applications?.office;
        if(!office&&!order&&!lesson){window.deskReset();return;}
        if(office){
          extra.restoreDrafts({office});
          $("officeBody").closest("details").open=true;
        }
        if(lesson)return showRevocation(office||order);
        show(inBoard||!office?"controlCenter":"apps");
        return "Rechte geändert. Dein ungespeicherter Entwurf bleibt in diesem Tab.";
      }
      if(caps){capDraft=caps;renderControl(state);}
      if(draft){
        $("editor").value=draft.body;
        $("targetFile").value=draft.path;
        editorSize();
      }
      if(applications)extra.restoreDrafts(applications);
      if(lesson)return showRevocation(ownDraft);
      if(selection){
        if(!state.deviceAdmin?.active&&state.partner?.available&&!state.policy.stopped&&
            Math.min(state.policy.level,state.policy.tools.partner??0,state.policy.tools.memory??0)>=1&&
            await partner.reloadNote(selection.person))
          return "Adminzugang beendet. Die Angaben wurden mit den aktuellen Rechten neu geladen.";
        if(!draft&&!caps&&!applications)return "Adminzugang beendet. Bitte die Verwaltung erneut öffnen.";
      }
      show(draft?"tools":applications?"apps":order&&!caps?"controlCenter":"control");
      if(!draft&&applications)$(applications.source?"newSource":"officeBody").closest("details").open=true;
      return "Adminzugang beendet. Dein ungespeicherter Entwurf bleibt in diesem Tab.";
    });
  }
  window.onDeviceAccessLost=(fromStatus=false)=>{
    if(state?.deviceAdmin?.active){
      // Drop completed previews on lock, even if a different tab of the desk is open.
      // Keep the user's own task and milestone inputs.
      empty("wPreview","initTestResult");
      revokeLesson();
      // Drop controls now, even when another view or a modal is on top.
      // Sensitive administrative views must not survive expiry or a lock.
      // Keep unrelated editor drafts when only the device controls were open.
      const loaded=original||savedEditor.body||extra.loaded()||board.imported()||ctrl?.suggest||val("screenText")||$("programResult").textContent||
        $("publicReport").textContent||!$("dynamicImage").hidden||!$("desktopImage").hidden;
      if(loaded||["inventory","assistance","locations","world","life","partner","dimensions",
          "personal","apps","flows","rooms","tools","scripts","investigate"].includes(panel.dataset.section)){
        leaveAdminView(fromStatus);
        window.cinemaUI?.adminEnded();
        return;
      }
      state.deviceAdmin={...state.deviceAdmin,active:false,system:false,personal:false,seconds:0};
      window.setupGuide.leave();
      state.deviceSetup=null;
      renderAdmin(state.deviceAdmin);renderDeviceSetup(null);
      directory.reset();vacuum.reset();nodes.reset();wled.reset();house.reset();
      rooms.reset();world.leave();floor.reset();apartment.reset();
      window.reloadDevicePanels();
    }
    window.cinemaUI?.adminEnded();
  };
  function renderAdmin(admin){
    const enabled=!!admin?.active;
    $("deviceAdmin").hidden=!admin;
    $("deviceAdminPin").value=$("systemCode").value="";
    $("systemUnlock").hidden=enabled;
    if(enabled)$("systemUnlock").open=false;
    $("deviceAdminTitle").textContent=admin?.system?"Systemadministrator":"Adminzugang";
    $("deviceAdminState").textContent=enabled?
      "Aktiv bis "+new Date(Date.now()+admin.seconds*1000).toLocaleTimeString("de-DE"):
      admin?.configured?"Persönliche Stufe 4":"Adminzugang gesperrt";
    $("deviceAdminHint").textContent=admin?.system?
      (admin.personal?"Bestätige Änderungen mit deiner Admin-PIN oder dem B1-Anmeldecode. ":"Mit B1-Anmeldecode bestätigt. ")+
        "Du verwaltest in diesem Tab das System, die Nutzer und Geräte im aktuellen Projekt. KI, Sprache und Automatik behalten ihre Grenzen.":
      "Der B1-Anmeldecode oder die PIN eines bestätigten Adminprofils der Stufe 4 öffnet die Systemverwaltung. Mit der PIN gilt sie 15 Minuten im aktuellen Projekt.";
    $("deviceAdminProfile").hidden=enabled||!!admin?.configured;
    $("deviceAdminLabel").hidden=$("deviceAdminUnlock").hidden=enabled||!admin?.configured;
    $("deviceAdminLock").hidden=!enabled;
    $("deviceAdminList").hidden=!enabled||!state.discovery?.level;
    $("deviceSetupTitle").textContent=enabled?"Andere Zugänge und Automatik verwalten":"Lokale Geräteeinrichtung · Stufe 4";
    $("deviceSetupHint").hidden=!!admin?.system;
    $("deviceUnlock").textContent="Einrichtung freigeben";
    $("deviceSetupRights").textContent=enabled?
      "Du kannst die Geräte direkt bedienen. Gespeicherte Freigaben gelten zusätzlich für andere Zugänge oder nach Ende des Adminzugangs.":
      "Einrichten allein erlaubt keine Bedienung. Als Admin kannst du Geräte direkt bedienen. Andere Zugänge und die Automatik einzeln freigeben.";
  }
  $("systemUnlock").ontoggle=()=>{
    if(!$("systemUnlock").open)$("systemCode").value="";
  };
  $("systemCode").onkeydown=e=>{
    if(e.key==="Enter"){e.preventDefault();$("systemConfirm").click();}
  };
  bind("systemConfirm",async()=>{
    const project=state.project,mark=epoch;
    const code=val("systemCode").trim();
    $("systemCode").value="";
    if(!code)throw new Error("Bitte den B1-Anmeldecode eingeben.");
    const reply=await (await api("personal",{action:"system",project,code},ctrl.signal)).json();
    if(!panel.open||mark!==epoch||state?.project!==project)return;
    deviceAccess.accept(reply.deviceAdmin);
    refresh();
    await reload();
    if(mark!==epoch||!state?.deviceAdmin?.system)return;
    if(!window.setupGuide.manualActive()){
      $("deviceAdminList").hidden?$("deviceAdminLock").focus():$("deviceAdminList").focus();
    }
    return "Systemadministrator aktiv. Die KI-Rechte bleiben unverändert.";
  });
  $("deviceAdminProfile").onclick=()=>{
    if(!state||ctrl)return;
    const project=state.project,mark=epoch;
    if($("voiceOpen").hidden){
      info("Die lokale Profilverwaltung ist nicht verfügbar.",true,$("deviceAdminProfile"));
      return;
    }
    openSetting({project,topic:"deviceCode"});
    if($("voicePanel").open)$("voicePanel").addEventListener("close",()=>{
      if(panel.open&&mark===epoch&&state?.project===project&&panel.dataset.section==="nodes"){
        run(async()=>{
          await reload();
          if(mark===epoch&&state?.deviceAdmin?.configured)$("deviceAdminPin").focus();
        });
      }
    },{once:true});
  };
  $("deviceAdminPin").onkeydown=e=>{
    if(e.key==="Enter"){e.preventDefault();$("deviceAdminUnlock").click();}
  };
  $("accessDirectory").onclick=$("deviceAdminList").onclick=()=>{
    const directory=$("discoveryPanel");
    $("discoverySearch").focus({preventScroll:true});
    directory.scrollIntoView({block:"start"});
  };
  bind("deviceAdminUnlock",async()=>{
    const project=state.project,mark=epoch;
    const pin=val("deviceAdminPin").trim();
    $("deviceAdminPin").value="";
    if(!/^[0-9]{4}[ -]?[0-9]{4}$/.test(pin))
      throw new Error("Bitte den achtstelligen persönlichen Code eingeben.");
    let reply;
    try{reply=await (await api("personal",{action:"devices",project,pin},ctrl.signal)).json();}
    catch(e){
      if(e.name==="AbortError"||e.reason==="connectionLost")throw e;
      throw new Error("Persönlichen Code und Adminprofil prüfen. Nach fünf Fehlversuchen fünf Minuten warten.");
    }
    if(!panel.open||mark!==epoch||state?.project!==project)return;
    deviceAccess.accept(reply.deviceAdmin);
    refresh();
    await reload();
    if(mark!==epoch||!state?.deviceAdmin?.active)return;
    if(!window.setupGuide.manualActive()){
      $("deviceAdminList").hidden?$("deviceAdminLock").focus():$("deviceAdminList").focus();
    }
    return "Systemadministrator aktiv. Die KI-Rechte bleiben unverändert.";
  });
  async function endAdmin(){
    try{await deviceAccess.lock();}
    finally{await reload();}
    return "Adminzugang beendet.";
  }
  bind("deviceAdminLock",endAdmin);
  function renderDeviceSetup(status){
    clearTimeout(setupTimeout);
    const seconds=status?.rightsSeconds||0;
    if(!status){accessIntent=null;clearStationAccess();}
    clearAccessList();
    $("controlAccess").hidden=!seconds;
    $("deviceSetup").hidden=!status;
    $("setupCodeLabel").hidden=$("deviceUnlock").hidden=seconds>0;
    $("deviceLock").hidden=!seconds;
    $("deviceLock").textContent=state?.deviceAdmin?.active?"Adminzugang beenden":"Einrichtung beenden";
    $("setupRemaining").textContent=seconds?"Freigegeben bis "+new Date(Date.now()+seconds*1000).toLocaleTimeString("de-DE"):"";
    if(seconds)setupTimeout=setTimeout(()=>{
      renderDeviceSetup({seconds:0});
      if(panel.open)run(reload);
    },seconds*1000+1000);
  }
  async function deviceSetup(verb){
    const code=val("deviceCode");
    $("deviceCode").value="";
    const scope=accessScope,intent=accessIntent,section=sectionVersion;
    const project=state.project,policy=state.policy.epoch,request=ctrl;
    await sendAction("deviceSetup",{verb,code});
    await reload();
    if(verb==="unlock"&&ctrl===request&&section===sectionVersion&&state?.project===project&&
        state.policy.epoch===policy&&!$("controlAccess").hidden&&
        scope===accessScope&&intent===accessIntent&&(scope||intent))await deviceList();
    return verb==="unlock"?"Lokale Einrichtung freigegeben.":"Lokale Einrichtung beendet.";
  }
  bind("deviceUnlock",()=>deviceSetup("unlock"));
  bind("deviceLock",()=>state?.deviceAdmin?.active?endAdmin():deviceSetup("lock"));
  $("accessCheck").onclick=$("accessLimits").onclick=()=>window.goWorkspace("control");
  $("accessProfiles").onclick=()=>openSetting({project:state.project,topic:"rights"});
  const accessLabel=id=>$(id).selectedOptions[0]?.textContent||"";
  async function deviceList(){
    const scope=accessScope;
    clearAccessList();
    const mark=accessRevision,requestedAt=Date.now();
    const data=await sendAction("deviceRights",{verb:"list",...(scope?{station:scope.key}:{})});
    if(mark!==accessRevision||$("controlAccess").hidden||scope!==accessScope)return;
    if(scope&&(scope.project!==state.project||data.actors.length!==1||
        data.actors[0].channel!=="terminal"||data.actors[0].key!==scope.key))
      throw new Error("Terminal nicht mehr verfügbar. Erneut auswählen.");
    const automatic=a=>["auto","adapt"].includes(a.channel);
    const purpose=$("accessPurpose");
    purpose.value=scope?"manual":accessIntent?.mode||"manual";
    $("accessPurposeLabel").hidden=!!scope;
    const profile=accessIntent?.profile;
    const media=scope?null:accessIntent?.media;
    $("accessMedia").hidden=!media;
    const selected=profile?data.actors.find(a=>a.channel==="voice"&&a.profile===profile):
      media?data.actors.find(a=>a.channel==="browser"):null;
    const elapsed=()=>Math.max(0,Date.now()-requestedAt)/1000;
    const expired=g=>g?.expires&&g.expires<=data.serverTime+elapsed();
    const until=g=>g.expires?"bis "+new Date(g.expires*1000).toLocaleString("de-DE"):"bis Widerruf";
    const grantFor=(device,actor)=>data.grants.find(g=>g.actorKey===actor.key&&
      g.channel===actor.channel&&g.deviceKey===device.key);
    function status(device,actor,grant){
      if(expired(grant))return "Gesperrt · Freigabe abgelaufen. Hier erneut bestätigen.";
      if(!device)return "Gesperrt · Gerät nicht erreichbar oder geändert. Zuordnung unter Geräte prüfen.";
      if(!actor)return grant.channel==="browser"?"Anderer Browser · Gültigkeit dort prüfen.":
        "Gesperrt · Zugang nicht verfügbar. Profil oder Terminal prüfen.";
      if(!actor.kinds.includes(device.kind)||!device.channels.includes(actor.channel))
        return "Gesperrt · Persönliches Recht oder geeigneter Zugang fehlt. Profil prüfen.";
      if(automatic(actor)&&state.policy.level<4&&!grant)
        return "Gesperrt · Neue Automatikfreigaben benötigen Projektstufe 4.";
      if(actor.channel==="browser"&&state.deviceAdmin?.active&&!grant)
        return "Adminzugang aktiv. Eine zusätzliche Browserfreigabe gilt auch ohne persönlichen Code innerhalb der Projektgrenzen.";
      if(device.kind==="tuya"&&device.level<device.minimum)
        return "Gesperrt · Für Tuya die Zuordnung sowie Projekt, Hausautomation, Geräte und Smart Home ab Stufe 3 prüfen.";
      if(device.level<device.minimum)
        return "Gesperrt · Gerät auf Stufe "+device.level+". Verfügbarkeit und Zuordnung ab Stufe "+device.minimum+" prüfen.";
      if(automatic(actor)){
        const minimum=actor.channel==="adapt"?4:device.autoMinimum;
        if(!data.automation)return "Gesperrt · Automatik ist für B1 ausgeschaltet.";
        if(device.automatic<minimum)return "Gesperrt · Automatik auf Stufe "+device.automatic+
          ". Unter Autonomie "+(device.kind==="tuya"?"Hausautomation, ":"")+"Geräte, Smart Home und Regeln ab Stufe "+minimum+" prüfen.";
        if(actor.channel==="adapt"&&!data.grants.some(g=>g.channel==="auto"&&g.deviceKey===device.key&&!expired(g)))
          return "Gesperrt · Zuerst Automatik für dieses Gerät freigeben.";
      }
      if(!grant)return "Bestätigung nötig · Keine Gerätefreigabe. Unten Dauer wählen und bestätigen.";
      const saved="Gerätefreigabe "+until(grant)+". ";
      if(automatic(actor))return "Erlaubt · "+saved+"Nur mit gesondert bestätigter Regel oder Zeitplanung.";
      if(["nodes","vacuum"].includes(device.kind))return "Bestätigung nötig · "+saved+"Jede direkte Aktion einzeln bestätigen.";
      return "Erlaubt · "+saved+"Die Aktion bleibt an weitere Geräte- und Identitätsprüfungen gebunden.";
    }
    const note=()=>{
      const actor=data.actors.find(a=>a.key===val("accessActor"));
      const device=data.devices.find(d=>d.key===val("accessDevice"));
      const grant=device&&actor&&grantFor(device,actor);
      const message=device&&actor?status(device,actor,grant):profile&&(!selected||!selected.kinds.length)?
        "Gesperrt · Diesem Profil fehlt ein passendes Geräterecht. Stimmprofil prüfen.":
        !data.devices.length?"Kein Gerät für eine neue Freigabe verfügbar. Einrichtung und Gerätestatus prüfen.":
        device&&$("accessActor").options.length===1?"Gesperrt · Kein passender Zugang. Zugriffsrechte oder Aufgabe prüfen.":
        "Gerät und Zugang auswählen. Eine Freigabe gilt nur für diese Zuordnung.";
      const unchanged=grant&&!grant.expires&&val("accessDuration")==="forever";
      $("accessSelection").textContent=device?[device.label,actor?.label].filter(Boolean).join(" → "):"";
      $("accessState").textContent=state.project+" · "+message+
        (unchanged?" Bereits dauerhaft gespeichert.":grant&&!expired(grant)?" Speichern ersetzt diese Freigabe und kann bestehende Regeln beenden.":"");
      $("accessState").dataset.blocked=message.startsWith("Gesperrt")?"yes":"no";
      $("accessLimits").hidden=!!scope||purpose.value!=="auto"||!message.startsWith("Gesperrt");
      $("accessProfiles").hidden=!!scope||purpose.value==="auto"||$("voiceOpen").hidden;
      $("deviceAllow").disabled=!device||!actor||!!unchanged||automatic(actor)&&state.policy.level<4;
      $("accessNote").textContent=({
        auto:"Für bestätigte Regeln und Zeitaufträge. Auch Sauger und ESP dürfen dann innerhalb der bestätigten Grenzen ohne Rückfrage arbeiten. Keine Regel wird hier gestartet.",
        adapt:"Nur mit zusätzlicher Automatikfreigabe und Stufe 4. JARVIS darf für diese Leuchte aus bestätigten Beobachtungen selbst Dimmregeln anlegen und ändern.",
        browser:"Nur dieser angemeldete Browser. Abmelden widerruft seine Bedienrechte. Aktualisierungen und Neustarts erhalten sie.",
        terminal:"Nur dieses feste, private Terminal bei aktiver B1-Anmeldung. Keine Rechte für geteilte Anzeigen.",
        voice:"Nur diese verifizierte Stimme mit ihrem persönlichen Recht und ihrer Stufe. Getippte persönliche Befehle brauchen zusätzlich das freigegebene Endgerät."
      })[actor?.channel]||"";
    };
    const selectActor=()=>{
      const actor=data.actors.find(a=>a.key===val("accessActor"));
      const device=data.devices.find(d=>d.key===val("accessDevice"));
      const grant=device&&actor&&grantFor(device,actor);
      $("accessCode").value="";
      $("accessDuration").value=grant&&!grant.expires?"forever":"hour";
      note();
    };
    const choose=()=>{
      $("accessManualHint").hidden=purpose.value!=="manual";
      $("accessAutoHint").hidden=purpose.value!=="auto";
      $("accessDirectory").hidden=!!(scope||media||profile)||purpose.value!=="manual"||
        !state.deviceAdmin?.system||$("deviceAdminList").hidden;
      const device=data.devices.find(d=>d.key===val("accessDevice"));
      const actors=data.actors.filter(a=>device?.channels.includes(a.channel)&&a.kinds.includes(device.kind)&&
        (purpose.value==="auto")===automatic(a)&&(!profile||a===selected));
      options("accessActor",[["","Bitte auswählen"],...actors.map(a=>[a.key,a.label])]);
      $("accessActor").value=device?(scope?.key||(actors.includes(selected)?selected.key:"")):"";
      selectActor();
    };
    options("accessDevice",[["",data.devices.length?"Gerät auswählen":"Noch kein steuerbares Gerät"],...data.devices.map(d=>[d.key,d.label])]);
    if(media?.id){
      const target=data.devices.find(d=>d.kind==="cinema"&&d.device===media.id);
      $("accessDevice").value=target?.key||"";
    }
    const setup=scope?null:accessIntent?.setup;
    if(setup?.active()){
      const match=data.devices.filter(d=>d.kind===setup.kind&&d.device===setup.id);
      if(match.length===1)$("accessDevice").value=match[0].key;
    }
    $("accessActor").onchange=selectActor;
    $("accessDevice").onchange=choose;
    $("accessDuration").onchange=note;
    purpose.onchange=()=>{
      accessIntent={mode:purpose.value,media};
      $("accessDuration").value="hour";
      choose();
    };
    if(profile)$("accessPurposeLabel").hidden=true;
    choose();
    const update=[];
    empty("deviceGrants");
    for(const grant of data.grants){
      if(profile&&(!selected||grant.actorKey!==selected.key))continue;
      const line=row(),label=element("span");
      const d=data.devices.find(d=>d.key===grant.deviceKey);
      const a=data.actors.find(a=>a.key===grant.actorKey);
      update.push(()=>{label.textContent=[grant.device,grant.ref,grant.actor,status(d,a,grant)].join(" · ");});
      line.append(label,action("Widerrufen",async()=>{
        const result=await sendAction("deviceRights",{verb:"revoke",id:grant.id});
        await reload();
        if(!$("controlAccess").hidden&&scope===accessScope)await deviceList();
        return result.text;
      }));
      $("deviceGrants").append(line);
    }
    if(!update.length)$("deviceGrants").textContent="Keine gespeicherten Freigaben.";
    function refreshValidity(){
      note();
      for(const draw of update)draw();
      const wait=data.grants.filter(g=>g.expires&&!expired(g)).map(g=>g.expires-data.serverTime-elapsed());
      if(wait.length)accessTimer=setTimeout(refreshValidity,Math.max(50,Math.min(...wait)*1000));
    }
    refreshValidity();
    $("deviceChoices").hidden=false;
    if(setup){
      delete accessIntent.setup;
      const focus=document.activeElement;
      if(setup.active()&&$("deviceSetup").open&&
          (focus===$("deviceUnlock")||focus===document.body||$("guideLinks").contains(focus))){
        $("accessDevice").focus();
        $("accessDevice").scrollIntoView({block:"center"});
      }
    }
    return data.warning||(data.devices.length?"":"Keine steuerbaren Geräte eingerichtet.");
  }
  bind("accessMedia",async()=>{
    const intent=accessIntent,project=state?.project,request=ctrl;
    if(!intent?.media||!project)return;
    // A personal grant can change setup-only access in either direction.
    const media=await refresh();
    if(request!==ctrl||intent!==accessIntent||!panel.open||$("controlAccess").hidden)return;
    if(media?.project!==project||settingsProject!==project)
      return "Aktuellen Projektzugang zur Mediathek prüfen.";
    if(!media.setup&&!media.choices)window.cinemaUI.reopen();
  });
  bind("deviceList",deviceList);
  bind("deviceAllow",async()=>{
    const scope=accessScope;
    const args={verb:"grant",device:val("accessDevice"),actor:val("accessActor"),
      permanent:val("accessDuration")==="forever",code:val("accessCode")};
    $("accessCode").value="";
    const preview=[state.project,accessLabel("accessDevice"),accessLabel("accessActor"),
      accessLabel("accessDuration"),$("accessState").textContent,$("accessNote").textContent].join("\n");
    if(scope&&args.actor!==scope.key)return "Bitte das gewählte Terminal prüfen.";
    if(!args.code)return deviceAccess.credential()+" erforderlich.";
    if(!await confirmAction(preview)||!panel.open||$("controlAccess").hidden||scope!==accessScope)return "Verworfen.";
    const answer=await sendAction("deviceRights",args);
    await reload();
    if(!$("controlAccess").hidden&&scope===accessScope)await deviceList();
    return answer.text;
  });
  let deskConfirmation=null;
  function confirmAction(preview){
    const box=$("confirm"),request={};
    deskConfirmation=request;
    $("confirmTitle").textContent="Aktion freigeben?";
    $("preview").textContent=preview;
    return new Promise((resolve,reject)=>{
      box.onclose=()=>{
        box.onclose=null;
        if(deskConfirmation!==request){
          reject(new DOMException("Abbruch","AbortError"));return;
        }
        deskConfirmation=null;
        $("preview").textContent="";
        resolve(box.returnValue==="yes");
      };
      openConfirmation(box,true);
    });
  }
  async function change(op,data={}){
    const code=op==="policy"?val("ownerCode"):["modelPolicy","modelRetest"].includes(op)?val("aiCode"):undefined;
    $("aiCode").value="";
    $("ownerCode").value="";
    const preview=await sendAction(op,data);
    const local=op==="timer"&&!data.event?"\nLokale Zeit · "+time(data.due):"";
    if(!await confirmAction(preview.preview+local)||!panel.open){
      if(panel.open)await sendAction("discard");
      return "Verworfen.";
    }
    const out=await sendAction("confirm",{token:preview.token,code});
    if(op==="policy")capDraft=null;
    if(op==="import")$("sourceFile").value="";
    if(op==="write"){
      clearScreenText();
      clearComparison();
      original={path:data.path,hash:out.hash,format:out.textFormat};
      savedEditor={path:data.path,body:data.body};
      editorSize();
    }
    if(op==="disable"||op==="unlink")empty("evidence");
    if(op==="deletePlan"){job=null;empty("planDetail");}
    if(op==="enable"||op==="rescan"||op==="import"&&out.scan)await sendAction("scan");
    await reload();
    if(op==="import"&&out.scan&&state?.watch){
      const doc=state.docs.find(d=>d.name===data.path);
      const hint=!doc?"Index wird aktualisiert.":doc.state==="bereit"?"Für die Suche eingelesen.":doc.state+".";
      return "Datei importiert. "+hint;
    }
    return out.text;
  }
  function download(name,data){
    const link=element("a");
    link.href=URL.createObjectURL(new Blob([data],{type:"application/octet-stream"}));
    link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),4000);
  }
  const levels=["0 · Beobachten","1 · Entwerfen","2 · Kontrolliert","3 · Rücknehmbar","4 · Erweitert"];
  const locations=window.locationsUI({panel,sendAction,confirmAction,bind,options,block,busy:()=>!!ctrl});
  const assistant=window.assistanceUI({panel,sendAction,confirmAction,action,block});
  const inventory=window.inventoryUI({panel,sendAction,confirmAction,action,bind,options,block,reload,run});
  window.onInventoryChange=()=>{
    if(panel.open&&state&&["inventory","partner","world","life"].includes(panel.dataset.section))run(reload);
  };
  const life=window.lifeUI({panel,sendAction,confirmAction,action,bind,options,block,val,empty,show,levels,run});
  const world=window.worldUI({panel,sendAction,confirmAction,action,bind,options,block,val,empty,show,levels,stationAccess,clearStationAccess,busy:()=>!!ctrl,
    stopNotice:(text,state)=>{
      // Stops bypass the pending request. Its eventual result must not replace the stop notice.
      if(ctrl)ctrl.superseded=true;
      info(text,state==="error",null,state==="loading");
    }});
  const channelTools={panel,bind,sendAction,confirmAction,reload,val};
  const tuya=window.shellyUI(channelTools,"tuya");
  const shelly=window.shellyUI(channelTools);
  const gallery=window.deviceGallery(panel,{
    bind,save:value=>house.twin(value),
    changed:()=>apartment.refreshLinks(),
    control:(kind,id)=>{
      if(kind==="tuya"){show("nodes");tuya.open(id);return;}
      if(kind==="shelly"){show("nodes");shelly.open(id);return;}
      const light=kind==="wled", target=$(light?"wledDevice":"vacSelect");
      if(!id||!Array.from(target.options).some(o=>o.value===id))return;
      show("nodes");
      target.value=id;target.dispatchEvent(new Event("change"));
      for(let e=target.parentElement;e&&e!==panel;e=e.parentElement)if(e.tagName==="DETAILS")e.open=true;
      target.scrollIntoView({block:"center"});target.focus({preventScroll:true});
    }
  });
  const house=window.houseUI({panel,sendAction,confirmAction,bind,action,reload,val,options,gallery});
  const vacuum=window.vacuumUI({panel,sendAction,confirmAction,bind,options,reload,val,empty,run,download});
  const directory=window.discoveryUI({shelly,tuya,panel,sendAction,confirmAction,bind,whenIdle,reload,val,gallery,robots:vacuum.discovered,
    setupRobot:vacuum.setupRobot,openIR:row=>nodes.openIR(row),openLight:id=>wled.openLight(id),
    changed:()=>{nodes.refreshPins();house.refreshPins();floor.refreshDevices();apartment.refreshDevices();}});
  const wled=window.wledUI({panel,sendAction,confirmAction,bind,options,reload,val,empty});
  const nodes=window.nodeUI({panel,vacuum,sendAction,confirmAction,action,bind,options,block,reload,val,empty,levels,run,gallery});
  window.setupGuide.mount({
    clearProbe:nodes.clearProbe,search:directory.search,channels:directory.channels,sensor:directory.sensor
  });
  const partner=window.partnerUI({panel,sendAction,confirmAction,action,bind,options,block,reload,val,empty,show,levels,run,
    getModel:()=>studio.capture(),load:rows=>extra.loadSteps(rows),onTab:id=>{
      if(id==="labOverview"&&panel.dataset.section==="partner"&&state)studio.enter(state);
      else studio.leave();
    }});
  const measures=window.dimensionUI({sendAction,show,download});
  const studio=window.studioUI({sendAction,show,measures});
  const modelLink=()=>{$("openModel").hidden=!state||!studio.accepts(state,val("appPath"));};
  $("appPath").addEventListener("change",modelLink);
  new MutationObserver(modelLink).observe($("appPath"),{childList:true});
  $("openModel").onclick=()=>show("partner",val("appPath"));
  const day=window.dayScene({show:id=>{if(id==="partner")partner.overview();show(id);}});
  const floor=window.roomScene({show,action,wled,gallery});
  const apartment=window.apartmentUI({panel,bind,house,gallery});
  window.showApartment=(p,room)=>apartment.openRoom(p,room);
  $("openApartment").onclick=()=>{show("rooms");apartment.openRoom(state.project,"");};
  window.goWorkspace=(id,focusQueue=false,onShown=null)=>{
    if(!active||$("work").disabled||ctrl||document.querySelector("dialog:modal"))return;
    if(id==="voice"){
      if(panel.open)return window.closeDesk(()=>window.consoleUI.view("voice"));
      window.consoleUI.view("voice");return;
    }
    if(id!=="overview"&&!sections.some(b=>b.dataset.panel===id))return;
    if(panel.open&&state&&!focusQueue){
      if(id==="overview"||sections.some(b=>b.dataset.panel===id&&!b.hidden)){
        show(id);onShown?.(state.project);
      }
      return;
    }
    openDesk();
    run(async()=>{
      const mark=epoch,request=ctrl;
      const current=()=>mark===epoch&&ctrl===request&&panel.open&&request.feedbackSection===sectionVersion;
      const warning=await reload();
      if(!current()||!state)return;
      if(id!=="overview"&&!sections.some(b=>b.dataset.panel===id&&!b.hidden)){
        show("sources");return "Dieser Bereich ist für das Projekt nicht verfügbar.";
      }
      // Only a deliberate change to the requested area moves the feedback with it.
      show(id);
      request.feedbackSection=sectionVersion;
      const hint=await onShown?.(state.project);
      if(!current())return;
      if(focusQueue){
        const card=$("wOrders").querySelector('[data-approval]')||$("wOrders");
        card.scrollIntoView({block:"center"});
      }
      return hint||warning;
    });
  };
  // Undo can restore text that was removed before the permissions changed.
  // Remember only whether a deleted value was imported, never its contents.
  function draftField(id){
    let input=$(id),loaded=false,empty=true;
    const deleted=[];
    function changed({inputType}){
      if(!input.value){
        if(!empty&&inputType!=="historyUndo"&&(loaded||deleted.length))deleted.push(loaded);
        loaded=false;
      }else if(empty&&inputType==="historyUndo")loaded=!!deleted.pop();
      empty=!input.value;
    }
    input.addEventListener("input",changed);
    return {
      transfer(value){
        input.value=value;
        loaded=!!value;empty=!value;deleted.length=0;
      },
      reset(){
        // Setting an already empty value does not clear Chromium's undo stack.
        const fresh=input.cloneNode(false);
        fresh.value="";
        fresh.addEventListener("input",changed);
        input.replaceWith(fresh);
        input=fresh;loaded=false;empty=true;deleted.length=0;
      },
      loaded:()=>loaded,
      imported:()=>loaded||deleted.length>0,
    };
  }
  const board=window.boardUI({draftField,panel,sendAction,confirmAction,action,bind,options,block,reload,val,empty,show,levels});
  const initiative=window.initiativeUI({panel,sendAction,confirmAction,action,bind,options,block,reload,val,empty,show});
  const rooms=window.roomsUI({panel,levels,options,val,confirmAction,project:()=>state?.project});
  const extra=window.jarvisUI({draftField,panel,levels,sendAction,confirmAction,action,bind,options,block,download,reload,val,empty,show,run,
    openModel:path=>{
      if(!state||!studio.accepts(state,path))return false;
      show("partner",path);return true;
    }});
  const eyes=window.visionUI({panel,levels,sendAction,apply:extra.apply,action,bind,options,block,val,empty,show,run,
    project:()=>state?.project,interrupt});
  window.hasDeskDraft=()=>panel.open&&(editorDirty()||extra.hasDraft()||!!capDraft||
    !!goalDraft()&&goalDraft()!==submittedGoal);
  window.openFlow=async data=>{
    if(!active)return;
    openDesk();
    show("flows");
    run(async()=>{
      await reload();
      if(state?.project===data.project)extra.loadSteps(data.steps);
    });
  };
  function renderControl(s){
    empty("past","sharedFacts","watchList","benches","gaps","caps");
    $("briefing").textContent=s.briefing||"Noch keine Projektzusammenfassung.";
    options("factId",s.facts.map(f=>[f.id,f.body.slice(0,100)]));
    $("shareFact").disabled=!s.facts.length;
    for(const f of s.shared){
      block($("sharedFacts"),f.target,f.body).append(action("Widerrufen",()=>change("unshare",{id:f.id,target:f.target}),true));
    }
    for(const f of s.past)block($("past"),f.body,"Ersetzt am "+time(f.ended)+" · "+f.source);
    for(const l of s.lessons)block($("gaps"),l.category+" · "+l.kind,l.n+" Prüffälle · zuletzt "+time(l.last));
    for(const g of s.gaps)block($("gaps"),g.signature,g.count+" ähnliche Anfragen");
    $("limits").textContent="Aktiv · "+levels[s.policy.level]+" · globale Obergrenze "+s.policy.maximum;
    options("projectLevel",levels.map((label,i)=>[i,label]).slice(0,s.policy.maximum+1));
    $("projectLevel").value=String(s.policy.level);
    if(capDraft?.level!=null)$("projectLevel").value=String(Math.min(s.policy.maximum,capDraft.level));
    const updateLimits=()=>{
      const tools={};
      const project=Number(val("projectLevel"));
      for(const input of $("caps").querySelectorAll("select")){
        const saved=s.policy.tools[input.dataset.tool],chosen=Number(input.value);
        if(saved!==chosen)tools[input.dataset.tool]=chosen;
        const active=Math.min(s.policy.level,saved);
        const proposed=Math.min(project,chosen,s.policy.maximum);
        input.nextElementSibling.textContent=s.initiative.stopped?"Notstopp · wirksam 0":
          "Wirksam "+active+((saved!==chosen||project!==s.policy.level)?" · Entwurf "+proposed:"")+
          (chosen>project?" · durch Projekt begrenzt":"");
      }
      capDraft=project!==s.policy.level||Object.keys(tools).length?
        {level:project!==s.policy.level?project:null,tools}:null;
      $("discardCaps").hidden=!capDraft;
    };
    $("projectLevel").onchange=updateLimits;
    for(const [k,v] of Object.entries(s.policy.tools)){
      const label=element("label",s.toolNames[k]),input=element("select");
      input.dataset.tool=k;
      input.onchange=updateLimits;
      for(const [n,name] of levels.entries())input.append(new Option(name,n));
      input.value=String(capDraft?.tools[k]??v);label.append(input,element("small"));$("caps").append(label);
    }
    updateLimits();
    lockPolicyInputs();
    for(const m of s.monitors){
      block($("watchList"),m.mode+" · "+m.term,(m.enabled?"Nächste Suche "+time(m.due):"Pausiert")+(m.last?" · letzter Vergleich "+time(m.last):""))
        .append(action("Entfernen",()=>change("unwatch",{id:m.id})));
    }
    const l=s.load,g=l.gpu;
    $("pressure").textContent=["Priorität · "+l.priority,"CPU · "+(l.cpu==null?"offen":l.cpu+" %"),
      "RAM verfügbar · "+(l.free==null?"offen":l.free+" MiB"),
      "GPU · "+(g.mode==="waiting"?"Analyse wartet auf GPU":g.mode||"keine Messung")+
        (g.total?" · "+g.used+" / "+g.total+" MiB · "+g.busy+" %":""),
      "Akku · "+(l.battery==null?"keine Daten":l.battery?"Entladung":"Netzbetrieb"),
      "Verlaufsbudget · "+l.fast+" / "+l.analysis+" Byte","Konfiguration · "+s.config].join("\n");
    const manager=s.modelManagement;
    empty("aiRoutes");
    $("aiPanel").hidden=!manager?.policy;
    if(manager?.enabled){
      const tasks={voice:"Sprache",dialog:"Dialog",logic:"Logik",selection:"Zielauswahl"};
      const name=id=>({fast:manager.cpuModel?manager.cpuModel+" · CPU":"CPU",analysis:"Qwen4 · Strata",auto:"Automatisch"})[id]||id;
      if(manager.policy){
        const p=manager.policy;
        for(const [k,v] of Object.entries(manager.routes)){
          const blocked=k==="selection"&&v.name==="fast";
          const reason=blocked?"Regelbasierte Auswahl":v.reason+(k==="voice"?" · abhängig vom Sprecherrecht":"");
          const suggestion=blocked&&v.suggestion==="fast"?"Nur Regeln":name(v.suggestion);
          block($("aiRoutes"),tasks[k]+" · "+(blocked?"Nur Regeln":name(v.name)),
            reason+(v.suggestion?" · Empfehlung "+suggestion:""));
        }
        $("aiLimit").textContent="Modellwahl wirksam bis Stufe "+p.effective+" · Aufträge bis Stufe "+p.planLimit+" · "+manager.reviews+" lokale Zweitprüfungen seit Routerstart";
        if(manager.preferGPU)$("aiLimit").textContent+=" · Im Automatikmodus hat Qwen4 Vorrang. Als Reserve dient "+name("fast");
        options("aiLevel",["0 · Feste Route","1 · Empfehlungen ansehen","2 · Qwen4 oder manuelle Wahl",
          "3 · Nach Qualität und Last wählen","4 · Unsichere Antworten erneut prüfen"]
          .map((label,i)=>[i,label]).slice(0,s.policy.maximum+1));
        $("aiLevel").value=String(Math.min(s.policy.maximum,p.level));
        for(const [id,task] of [["aiVoice","voice"],["aiDialog","dialog"]]){
          const ids=["auto","analysis","fast",...manager.models.filter(m=>m.eligible.includes(task)).map(m=>m.name)];
          options(id,ids.map(v=>[v,name(v)]));
          const current=p[task];
          if(!ids.includes(current)||(!["auto","analysis","fast"].includes(current)&&p.config!==manager.config)){
            $("aiLimit").textContent+=" · "+name(current)+" derzeit ungeprüft oder nicht verfügbar";
            $(id).value="auto";
          }else $(id).value=current;
        }
        const reasons=[];
        if(s.initiative.stopped){
          reasons.push("Der Notstopp ist aktiv.");
        }else if(!s.deviceAdmin?.system){
          if(s.policy.maximum<3)reasons.push("Globale Obergrenze auf "+s.policy.maximum+".");
          if(s.policy.level<Math.min(3,s.policy.maximum))reasons.push("Projektstufe auf "+s.policy.level+".");
          if(s.policy.tools.plan<3)reasons.push("Aufträge auf "+s.policy.tools.plan+".");
          if(reasons.length)reasons.push("Für eine Neumessung ist jeweils mindestens Stufe 3 nötig. Grenzen unter Arbeit → Autonomie prüfen.");
        }
        if(!s.automation)reasons.push("Die Automatisierung ist ausgeschaltet.");
        if(!manager.automatic)reasons.push("Der automatische Modellvergleich ist ausgeschaltet.");
        if(manager.busy)reasons.push("Der Modellmanager ist gerade belegt.");
        $("aiRetest").disabled=reasons.length>0;
        $("aiRetestReason").textContent=reasons.length?"Neumessung gesperrt. "+reasons.join(" "):"";
        const inactive=p.planLimit<2;
        const canConfigure=s.policy.level===4||s.deviceAdmin?.system;
        $("aiSave").disabled=s.initiative.stopped||(inactive&&!canConfigure);
        $("aiSaveReason").textContent=s.initiative.stopped?"Speichern gesperrt. Der Notstopp ist aktiv.":
          !inactive?"Die bestätigte Auswahl verändert keine Werkzeugrechte.":
          "Aufträge wirksam auf "+p.planLimit+". "+(canConfigure?
            "Du kannst die Vorgabe mit Code speichern. Aktiv wird sie erst ab Stufe 2.":
            "Speichern erfordert Systemzugang, Aufträge ab Stufe 2 oder die wirksame Projektstufe 4.");
        const asr=manager.speech,counts=asr?.counts;
        $("aiSpeech").textContent=counts?["Spracherkennung · "+(asr.available.includes("nano")?"Cohere Nano":"Whisper"),
          asr.available.includes("2b")?"Cohere 2B bereit":"","Nano "+counts.nano,"Zweitprüfung "+counts.second,
          "Whisper "+counts.whisper,"Rückfragen "+counts.conflict].filter(Boolean).join(" · "):"Sprachdienst ohne Messwerte";
        if(counts&&["nano","auto"].includes(asr.mode)){
          const absent=(asr.mode==="auto"?["nano","2b"]:["nano"]).filter(k=>!asr.available.includes(k));
          if(absent.length)$("aiSpeech").textContent+=" · Warnung · Cohere "+
            absent.map(k=>k==="nano"?"Nano":"2B").join(" und ")+" derzeit nicht erreichbar";
        }
      }
      const engines={fast:"Kurzchat",analysis:"Analyse",both:"Beide"};
      block($("benches"),"Lokale Modellwahl · "+manager.context+" Token",
        [manager.automatic && s.automation ? "Automatischer Vergleich im Leerlauf" : "Automatik pausiert",
          manager.preferGPU?"Text und Sprache · Qwen4 bei Freigabe und Bereitschaft, sonst "+name("fast"):
            "Text und Sprache · Bessere Qualität hat Vorrang bis +250 ms im Median und +500 ms bei p95",
          "KI-Zielauswahl · über 95 % Treffer und alle Schutzfälle richtig · Vorschläge ab Stufe 2 · kritische Ziele ab Stufe 3 mit Bestätigung",
          manager.preferFast?"Kurze Sprachroute nach Vergleich bevorzugt":"",
          manager.invalid?"Zusatzmodelle gesperrt. Prüfsumme prüfen.":"",
          manager.stored?"":"Messungen nur im Arbeitsspeicher"].filter(Boolean).join(" · "));
      for(const [engine,list] of Object.entries(manager.choices)){
        block($("benches"),"Vergleichsbasis · "+engines[engine],Object.entries(list).map(([k,v])=>tasks[k]+" · "+v).join(" / "));
      }
      for(const m of manager.models){
        const card=block($("benches"),name(m.name)+" · "+m.origin+" · "+m.context+" Token · "+engines[m.scope]+" · "+m.done+"/"+m.total+" geprüft",
          [m.passed+" Treffer",m.hard?m.hard+" kritische Fehler":"",
           m.globalHard?"Von der automatischen Wertung ausgeschlossen":m.reviewDue?"Neubewertung ausstehend":"",
           m.median==null?"":"Median "+m.median+" ms · p95 "+m.p95+" ms",
           m.paused?"Fehlerpause":m.fits?"":"Ressourcen fehlen",m.at?time(m.at):""].filter(Boolean).join(" · "));
        if(m.groups){
          for(const [key,group] of Object.entries(m.groups)){
            if(group.done)card.append(element("small",tasks[key]+" · "+group.passed+"/"+group.done+
              " Treffer"+(group.median==null?"":" · Median "+group.median+" ms")+" · p95 "+group.p95+" ms"+
              (group.quality==null?"":" · Qualität "+group.quality)+(group.score==null?"":" · "+group.score+" Punkte")+
              (group.hard?" · "+group.hard+" kritische Fehler":"")+
              (key==="selection"&&m.name==="analysis"&&m.valid?
                " · "+(100*group.passed/group.done).toLocaleString("de-DE",{maximumFractionDigits:2})+" % richtig":"")+
              (group.legacy?" · frühere Dialogwertung bis zum regulären Vergleich ausgesetzt":
               group.excluded&&!m.reviewDue&&!m.globalHard?" · für diese Aufgabe gesperrt":"")));
          }
          if(m.runtime.count)card.append(element("small","Laufender Betrieb · letzte "+m.runtime.count+
            " Aufrufe · "+m.runtime.failed+" Fehler · p95 "+m.runtime.p95+" ms"));
        }
      }
    }else block($("aiRoutes"),"Modellwahl inaktiv","Dienst und lokale Konfiguration prüfen.");
    for(const b of s.benchmarks){
      const samples=JSON.parse(b.observed);
      block($("benches"),b.engine+" · "+b.correct+"/"+b.total+" · "+b.ms+" ms",
        time(b.created)+" · "+b.config+" · RAM frei "+samples.map(r=>r.free??"–").join(" → ")+" MiB · VRAM belegt "+
        samples.map(r=>r.gpu.used??"–").join(" → ")+" MiB");
    }
  }
  bind("clearPast",()=>change("clearPast"));
  bind("shareFact",()=>change("share",{id:Number(val("factId")),target:val("shareWith")}));
  bind("refreshLoad",reload);
  const modelVersion=()=>({version:state.modelManagement.policy.version,config:state.modelManagement.config});
  bind("aiSave",()=>change("modelPolicy",{...modelVersion(),level:Number(val("aiLevel")),
    dialog:val("aiDialog"),voice:val("aiVoice")}));
  bind("aiRetest",()=>change("modelRetest",modelVersion()));
  $("discardCaps").onclick=()=>{
    if(!state||ctrl)return;
    $("ownerCode").value="";
    $("projectLevel").value=String(state.policy.level);
    for(const input of $("caps").querySelectorAll("select"))input.value=String(state.policy.tools[input.dataset.tool]);
    $("projectLevel").dispatchEvent(new Event("change",{bubbles:true}));
  };
  bind("applyCaps",()=>change("policy",{epoch:state.policy.epoch,level:Number(val("projectLevel")),
    tools:Object.fromEntries([...$("caps").querySelectorAll("select")].map(el=>[el.dataset.tool,Number(el.value)]))}));
  $("panic").onclick=()=>{
    window.pinScope(null);rooms.reset();studio.leave();measures.clear();floor.reset();apartment.reset();
    directory.reset();nodes.refreshPins();house.refreshPins();
    interrupt();
    run(async()=>{const out=await sendAction("halt");capDraft=null;await reload();return out.text;},$("panic"));
  };
  $("allStop").onclick=async()=>{
    if(!active)return;
    window.pinScope(null);interrupt();
    stop();closeMic();$("wake").checked=false;
    rooms.reset(true);eyes.reset();measures.clear();studio.leave();floor.reset();apartment.reset();
    directory.reset();nodes.refreshPins();house.refreshPins();
    try{
      const out=await (await api("desk",{action:"emergency"})).json();
      $("alerts").textContent=out.text;
      if(panel.open){show("initiative");await reload();info(out.text);}
      refresh();
    }catch(e){if(panel.open)info(e.message,true);else error(e);}
  };
  bind("investigateNow",async()=>{
    empty("publicReport");
    const r=await sendAction("report",{term:val("publicTerm")});
    const box=$("publicReport");box.append(element("p",r.text));
    r.sources.forEach((s,i)=>{
      const card=block(box,"["+(i+1)+"] "+s.title,s.excerpt),link=element("a",s.url);
      const u=new URL(s.url);
      if(u.protocol==="https:"&&!u.port&&!u.username&&!u.password){
        link.href=u.href;link.rel="noopener noreferrer";link.target="_blank";link.referrerPolicy="no-referrer";
        card.append(link);
      }
    });
  });
  bind("savePublic",async()=>{
    if(!$("publicReport").textContent)throw new Error("Zuerst recherchieren.");
    download("Recherche.txt",$("publicReport").innerText);
  });
  bind("startWatch",()=>change("monitor",{term:val("publicTerm"),mode:val("watchMode"),period:Number(val("watchRate"))}));
  function appendRows(list,rows){
    if(list==="plans"){
      for(const plan of rows){
        const el=block($("planList"),"#"+plan.id+" · "+plan.goal,plan.status+(plan.review&&!plan.review.startsWith("ok · ")?" · Fachprüfung offen":"")+" · "+time(plan.created));
        const buttons=row();
        buttons.append(action("Details",()=>inspect(plan.id)));
        if(["Läuft","Wartet"].includes(plan.status)){
          buttons.append(action("Abbrechen",async()=>{await sendAction("cancel",{id:plan.id});await reload();},true));
        }else{
          buttons.append(action("Erneut ausführen",async()=>{await sendAction("retry",{id:plan.id});await reload();}),
            action("Löschen",()=>change("deletePlan",{id:plan.id})));
        }
        el.append(buttons);
      }
    }else if(list==="alerts"){
      $("markSeen").disabled=!state.alerts.some(a=>!a.seen);
      $("clearAlerts").disabled=!state.alerts.length;
      for(const a of rows){
        const el=block($("inbox"),(a.seen?"":"● ")+a.title,time(a.created));
        if(a.title==="Kontrollzentrum")el.append(actionButton("Kontrollzentrum öffnen",()=>show("controlCenter")));
        if(a.title==="Eigeninitiative")el.append(actionButton("Entscheidung ansehen",()=>show("initiative")));
        el.append(element("p",a.body));
      }
    }else{
      for(const r of rows)$("audit").append(element("p",time(r.created)+" · "+r.action+" · "+r.outcome));
    }
    const size=state[list].length,total=state.totals[list];
    $(list+"Count").textContent=size+" von "+total;
    $(list+"More").hidden=!size||size>=total||!rows.length;
  }
  for(const list of ["plans","alerts","log"]){
    bind(list+"More",async()=>{
      const snapshot=state,items=state[list];
      if(!items.length)return;
      const next=await sendAction("older",{list,before:items[items.length-1].id});
      if(snapshot!==state)return;
      items.push(...next.rows);
      state.totals[list]=items.length+next.remaining;
      appendRows(list,next.rows);
      if(!next.remaining)$(list+"Count").focus({preventScroll:true});
    });
  }
  function render(s,revisions){
    board.render(s);initiative.render(s);
    renderAdmin(s.deviceAdmin);
    renderDeviceSetup(s.deviceSetup);
    window.setupGuide.setContext(s);
    stationPreview(s.stationRequest);
    withdrawal(s.deviceWithdrawal);
    $("accessReason").textContent=(s.initiative.stopped?"Notstopp aktiv. ":"")+
      "Wirksame Projektstufe "+s.policy.level+" · globale Obergrenze "+s.policy.maximum+
      ". Wähle „Adminzugang“ mit B1-Anmeldecode oder persönlichem Code. Die bisherige Einrichtungsfreigabe erfordert Projektstufe 4." +
      (s.deviceWithdrawal?" Bestehende Rechte kannst du hier widerrufen.":"");
    if(panel.dataset.section==="assistance")assistant.enter();
    if(panel.dataset.section==="locations")locations.enter();
    if(panel.dataset.section==="inventory")inventory.enter();
    if(panel.dataset.section==="life")life.enter(s.project);
    const worldReady=panel.dataset.section==="world"?world.enter(s.project):null;
    $("dimensionNav").hidden=!s.partner?.available||s.initiative.stopped||
      !s.deviceAdmin?.system&&Math.min(s.policy.level,s.policy.tools.partner,s.policy.tools.memory)<2;
    window.consoleUI.project(s);
    $("panic").disabled=$("applyCaps").disabled=s.initiative.stopped;
    rooms.render(s);
    if(panel.dataset.section==="rooms")rooms.enter();
    eyes.render(s);
    $("deskProject").textContent="B1  /  "+s.project+"  ·  "+(s.deviceAdmin?.system?"Systemadministrator · KI-":"")+"Stufe "+s.policy.level;
    renderControl(s);
    extra.render(s);partner.render(s);vacuum.render(s);directory.render(s);nodes.render(s);wled.render(s);house.render(s);
    window.setupGuide.rendered();
    navigation.project(s.project);floor.render(s);apartment.render(s);
    if(panel.dataset.section==="partner"&&!$("labOverview").hidden)studio.enter(s);
    else studio.leave();
    if(panel.dataset.section==="personal")day.enter(s);
    searches.forEach((option,i)=>{
      if(!option.saving&&option.revision===revisions[i])applySearch(option,s);
      showSearch(option);
    });
    $("folder").textContent=".local/workspace/"+s.project+"/";
    $("indexToggle").textContent=s.watch?"Index entfernen":"Ordner freigeben";
    $("scan").disabled=$("rescan").disabled=!s.watch;
    $("docCount").textContent="Quellen und Notizen · "+s.docs.length;
    empty("docList","planList","catalog","tips","inbox","timerList","audit");
    for(const d of s.docs){
      const el=block($("docList"),d.label||d.name,d.state+" · "+d.chunks+(d.chunks===1?" Abschnitt":" Abschnitte")+" · "+d.indexed+" mit Vektor");
      if(d.label)el.append(action("Verknüpfung lösen",()=>change("unlink",{id:d.id})));
    }
    $("includeNote").disabled=true;
    appendRows("plans",s.plans);
    const files=s.files.map(n=>[n,n]);
    options("toolPath",files);options("taskPath",[["","Keine Datei"],...files]);
    $("importSource").disabled=$("saveFile").disabled=$("patchFile").disabled=!s.writes;
    $("githubStatus").textContent=s.github?"Extern · "+s.github+" / "+s.branch+" · Export nur als neuer Branch.":"Ausgeschaltet. Lokale Patches sind offline möglich.";
    $("ghWrite").disabled=$("ghRead").disabled=!s.github;
    $("design").disabled=!s.python;
    options("taskProgram",[["","Ohne Skill"],...s.programs.filter(x=>x.status==="aktiv"&&x.rights.plans).map(t=>[t.id,t.name+" v"+t.revision])]);
    options("timerVersion",[["","Keine Version"],...s.programs.filter(x=>x.status==="aktiv"&&x.rights.timers).map(t=>[t.id,t.name+" v"+t.revision])]);
    for(const t of s.programs){
      const id=t.id, el=block($("catalog"),t.name+" · v"+t.revision+" · "+t.status,
         t.tests+" Tests · "+t.runs+" Läufe · "+t.failures+" Fehler · zuletzt "+t.ms+" ms");
      el.id="programVersion"+id;
      el.append(textBox("Python prüfen",t.code));
      if(t.trial){
        const x=t.trial;
        el.append(element("small","Testlauf "+x.ms+" ms"+(x.previous?" · Vorgänger "+x.previous+" ms, "+x.matched+"/"+x.count+" gleiche Ergebnisse":"")));
      }
      if(t.sample)el.append(textBox("Testbeispiel",t.sample+"\n→\n"+t.expected));
      const buttons=row();
      const cmd=(label,op)=>buttons.append(action(label,()=>change(op,{id})));
      if(t.status==="aktiv"){
        buttons.append(action("Mit Eingabetext ausführen",async()=>{
          $("programResult").textContent=(await sendAction("run",{id,body:val("programInput")})).text;
          await reload();
        }));
        const rights=element("details");
        rights.append(element("summary","Zusätzliche Rechte dieser Version"));
        const checks={};
        for(const [k,v] of Object.entries({plans:"In Dateiaufträgen",timers:"In bestätigten Regeln",auto:"Automatisch wählen (nur mit Auftragsrecht)"})){
          const lab=element("label",undefined,"toggle"), input=element("input");
          input.type="checkbox";input.checked=Boolean(t.rights[k]);checks[k]=input;
          lab.append(input,document.createTextNode(v));rights.append(lab);
        }
        rights.append(action("Rechte prüfen",()=>change("permit",{id,plans:checks.plans.checked,timers:checks.timers.checked,auto:checks.auto.checked})));
        el.append(rights);
        cmd("Pausieren","pauseProgram");
        if(t.parent)cmd("Zurücksetzen","revert");
      }
      if(["Pausiert","Entwurf"].includes(t.status))buttons.append(action("Isoliert testen",async()=>{
        await sendAction("test",{id});await reload();
      }));
      if(t.status==="Geprüft")cmd("Aktivieren","activate");
      buttons.append(actionButton("Neue Version",()=>{$("programName").value=t.name;$("programGoal").focus();}));
      cmd("Alle Versionen löschen","deleteProgram");
      el.append(buttons);
    }
    for(const tip of s.tips)$("tips").append(element("p",tip,"card"));
    appendRows("alerts",s.alerts);
    $("addTimer").disabled=!s.automation;
    for(const t of s.timers){
      const el=block($("timerList"),t.kind+" · "+(t.suspended?"Ausgesetzt":t.enabled?"Aktiv":"Inaktiv"),
           (t.event|| (t.due?time(t.due):"Beendet"))+(t.period?" · "+t.period/60+" min":""));
      if(t.suspended||t.resumeIssue)el.append(element("p",t.suspended||t.resumeIssue));
      if(t.kind==="Python"){
        const program=s.programs.find(p=>p.id===t.program);
        if(program)el.append(actionButton(program.name+" · v"+program.revision+" prüfen",()=>{
          show("scripts");
          const card=$("programVersion"+program.id);
          if(card){card.tabIndex=-1;card.focus();card.scrollIntoView({block:"start"});}
        }));
        else el.append(element("small","Python-Version #"+t.program+" nicht im Katalog"));
      }
      el.append(element("p",t.body));
      if((t.due||t.event)&&!t.resumeIssue)el.append(action(t.enabled?"Pausieren":"Fortsetzen",()=>change(t.enabled?"pauseTimer":"resumeTimer",{id:t.id})));
      el.append(action("Löschen",()=>change("removeTimer",{id:t.id})));
    }
    appendRows("log",s.log);
    views.open(panel.dataset.section,s);
    return worldReady;
  }
  // Changes must outlive a closed panel and must not share the controller of a local find.
  // An unresolved revocation survives a reload in this tab, without any project or session data.
  const searches=["autoDocs","autoResearch"].map(id=>{
    let wanted=null;
    try{if(sessionStorage.getItem("b1.pause."+id))wanted=false;}catch{}
    return {id,project:null,version:null,confirmed:null,wanted,saving:false,revision:0,unknown:false};
  });
  window.searchPaused=()=>searches.some(o=>o.wanted!==null);
  function want(option,value){
    option.wanted=value;
    try{
      if(value===false)sessionStorage.setItem("b1.pause."+option.id,"1");
      else if(value===null)sessionStorage.removeItem("b1.pause."+option.id);
    }catch{}
  }
  window.clearSearchOptions=()=>{
    for(const option of searches){
      want(option,null);
      Object.assign(option,{project:null,version:null,confirmed:null,saving:false,unknown:false});
      option.revision++;
    }
  };
  function applySearch(option,s){
    if(typeof s[option.id]!=="boolean"||option.project&&option.project!==s.project)
      throw new Error("Suchoptionen neu laden.");
    option.project=s.project;
    option.confirmed=s[option.id];
    option.version=s.searchVersions?.[option.id];
    option.allowed=option.id==="autoDocs"||s.canResearch;
    option.unknown=false;
    if(option.wanted===option.confirmed)want(option,null);
  }
  function showSearch(option){
    if(!panel.open||!state||state.project!==option.project)return;
    const input=$(option.id),status=$(option.id+"Status"),retry=$(option.id+"Retry");
    const confirmed=option.confirmed?"Ein":"Aus",wanted=option.wanted?"Einschalten":"Ausschalten";
    input.checked=option.saving?option.wanted:option.confirmed;
    input.indeterminate=option.unknown||option.saving;
    input.disabled=!option.allowed&&!input.checked;
    input.setAttribute("aria-busy",String(option.saving));
    retry.hidden=option.saving||option.wanted===null;
    retry.disabled=option.wanted===true&&!option.allowed;
    if(option.saving)status.textContent=wanted+" wird geprüft. Beide automatischen Suchen pausieren in diesem Tab.";
    else if(option.unknown)status.textContent="Serverstand ungeklärt. Beide automatischen Suchen pausieren in diesem Tab. Bitte erneut speichern.";
    else if(option.wanted!==null)status.textContent=wanted+" fehlgeschlagen. Server bestätigt „"+confirmed+"“. Beide automatischen Suchen pausieren in diesem Tab.";
    else status.textContent="Bestätigt · "+confirmed+(input.disabled?" · Websuche und Recherche ab Stufe 2 prüfen.":"");
  }
  async function saveSearch(option,enabled){
    if(!state||option.project!==state.project||enabled===null)return;
    want(option,enabled);
    if(option.saving){showSearch(option);return;}
    const revision=++option.revision;
    option.saving=true;
    const current=()=>active&&revision===option.revision;
    try{
      while(current()&&option.wanted!==null){
        const target=option.wanted;
        showSearch(option);
        try{
          const response=await api("desk",{action:option.id,project:option.project,enabled:target,
            version:option.version},AbortSignal.timeout(8000));
          const result=await response.json();
          if(!current())return;
          if(result[option.id]!==target)throw new Error("Bestätigung fehlt.");
          applySearch(option,result);
        }catch{
          if(!current())return;
          // A lost response can mean either a rejected write or a successful write.
          const latest=await (await api("desk?search=1",undefined,AbortSignal.timeout(8000))).json();
          if(!current())return;
          const next=option.wanted;
          applySearch(option,latest);
          if(next===target)break;
          want(option,next);
        }
      }
    }catch{
      if(current())option.unknown=true;
    }finally{
      if(current()){
        option.saving=false;
        option.revision++;
        showSearch(option);
      }
    }
  }
  for(const option of searches){
    $(option.id).onchange=event=>saveSearch(option,event.target.checked);
    $(option.id+"Retry").onclick=()=>saveSearch(option,option.wanted);
  }
  bind("importSource",async()=>{
    const input=$("sourceFile"),file=input.files[0];
    if(!file||file.size>8*1024*1024)throw new Error("Datei bis 8 MiB auswählen.");
    if(/\.html?$/i.test(file.name))
      throw Object.assign(new Error("HTML lässt sich hier nicht importieren. Lege die Datei direkt im Projektordner ab. Die Suche liest sie nach der Ordnerfreigabe ein."),{field:input});
    const mark=epoch;
    const url=await new Promise((resolve,reject)=>{
      const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.readAsDataURL(file);
    });
    if(mark!==epoch)return;
    return change("import",{path:file.name,data:url.split(",")[1]});
  });
  bind("indexToggle",()=>change(state.watch?"disable":"enable"));
  bind("scan",async()=>{await sendAction("scan");return reload();});
  bind("rescan",()=>change("rescan"));
  function noteSelection(){
    const selected=entries.find(n=>n.id===val("sharedNote"));
    $("includeNote").disabled=!selected;
    $("noteChoice").textContent=selected?selected.body:"Keine Notiz ausgewählt.";
  }
  $("sharedNote").onchange=noteSelection;
  window.projectNotes=ok=>{
    if(!panel.open||!state||panel.dataset.section!=="sources")return;
    if(!ok){
      empty("sharedNote");
      $("includeNote").disabled=true;
      $("noteChoice").textContent="Notizen nicht abrufbar. Projekt erneut aktualisieren.";
      return;
    }
    const selected=val("sharedNote");
    options("sharedNote",[["","Bitte Notiz auswählen"],...entries.map((n,i)=>{
      const text=n.body.replace(/\s+/gu," ").trim();
      return [n.id,(i+1)+" · "+(text.length<=74?text:text.slice(0,40)+" … "+text.slice(-30))];
    })]);
    if(selected&&!entries.some(n=>n.id===selected)){
      $("sharedNote").selectedIndex=-1;
      $("includeNote").disabled=true;
      $("noteChoice").textContent="Notiz nicht mehr vorhanden. Bitte erneut auswählen.";
    }else noteSelection();
  };
  bind("includeNote",async()=>{
    const chosen=val("sharedNote");
    if(!await notes()||!chosen||chosen!==val("sharedNote"))return;
    return change("note",{id:chosen});
  });
  async function find(ask){
    const out=await sendAction(ask?"ask":"find",{term:val("localTerm")});
    const box=$("evidence");box.replaceChildren();
    if(ask)box.append(element("p",out.answer));
    if(out.edges?.length){
      box.append(element("h2","Beziehungen · aus Text abgeleitet"));
      for(const edge of out.edges){
        const line=row();
        const vertex=name=>action(name,async()=>{$("localTerm").value=name;return find(false);});
        line.append(vertex(edge.subject),element("span",edge.relation+" →"),vertex(edge.object),
           element("small",edge.name+" · "+edge.location));
        box.append(line);
      }
    }
    window.showEvidence(box,out.refs);
    if(!out.refs.length&&!out.edges?.length&&!ask)box.append(element("p","Keine Fundstelle."));
    return out.engine||"";
  }
  bind("findLocal",()=>find(false));bind("askLocal",()=>find(true));
  async function inspect(id){
    const a=await sendAction("inspect",{id});job=id;
    const box=$("planDetail");box.replaceChildren();
    block(box,"#"+a.id+" · "+a.status,a.criterion?"Prüfbegriffe · "+a.criterion:a.goal);
    a.steps.forEach((s,i)=>{
      const r=block(box,(i+1)+". "+s.question,s.state+" · "+(s.used||s.model)+(s.needs.length?" · benötigt "+s.needs.join(", "):""));
      if(s.answer)r.append(element("p",s.answer));
    });
    const completed=a.steps.filter(s=>s.state==="Geprüft").length;
    const bar=element("progress");bar.max=Math.max(a.steps.length,1);bar.value=completed;
    bar.setAttribute("aria-label","Geprüfte Teilschritte");
    box.append(bar,element("small",completed+"/"+a.steps.length+" · Stufe "+a.cap+" · "+a.retry+" Umplanungen"),
        element("p",a.review),element("p",a.result));
    if(a.result&&["Abgeschlossen","Prüfung offen"].includes(a.status)){
      const exportRow=row();
      for(const format of ["xlsx","md"]){
        exportRow.append(action(format.toUpperCase()+" laden",async()=>{
          const data=await sendAction("download",{id,format});
          download("Auftrag-"+id+"."+format,Uint8Array.from(atob(data.blob),v=>v.charCodeAt(0)));
        }));
        if(!a.artifact&&state.writes&&a.cap>=2)exportRow.append(action(format.toUpperCase()+" ablegen",async()=>{
          const note=await change("saveResult",{id,format});await inspect(id);return note;
        }));
      }
      box.append(exportRow);
    }
    if(a.artifact){
      box.append(element("p",a.artifact),action("Ablage rückgängig",async()=>{
        const note=await change("undo",{id});await inspect(id);return note;
      }));
    }
    window.showEvidence(box,a.refs);
    if(a.status==="Abgeschlossen")box.append(actionButton("Zur Dateiablage",async()=>{
      const body=a.result+"\n\n"+a.refs.map((r,i)=>"["+(i+1)+"] "+r.name+" · "+r.location).join("\n");
      if(await replaceEditor(body,"Auftrag-"+a.id+".md"))show("tools");
    }));
  }
  bind("runGoal",async()=>{
    const draft=goalDraft();
    const r=await sendAction("start",{goal:val("goal"),criterion:val("criterion"),grounded:$("grounded").checked,compare:$("compareValues").checked,
      cap:Number(val("capLevel")),format:val("resultFormat"),auto:$("chooseTool").checked,
      path:val("taskPath"),app:val("taskApp"),program:Number(val("taskProgram"))||null});
    submittedGoal=draft;
    await reload();await inspect(r.id);return r.text;
  });
  setInterval(()=>{
    if(!ctrl&&panel.open&&state&&!$("tasks").hidden&&state.plans.some(p=>["Läuft","Wartet"].includes(p.status)))
      run(async()=>{await reload();if(job&&state.plans.some(p=>p.id===job))await inspect(job);});
  },4000);
  const encoder=new TextEncoder();
  function editorSize(){
    const text=val("editor"),format=original?.path===val("targetFile")?original.format:null;
    let bytes=encoder.encode(text).length;
    if(format){
      bytes+=format.bom?3:0;
      bytes+=format.crlf&&format.crlf===format.breaks?text.split("\n").length-1:format.crlf;
    }
    const warning=bytes>128000?"Text zu groß. Bitte kürzen.":"";
    $("editor").setCustomValidity(warning);
    $("editorBytes").textContent=bytes.toLocaleString("de-DE")+" von 128.000 UTF-8-Bytes · auch die Patchdatei darf höchstens 128.000 Bytes enthalten. "+
      warning+(format?.bom?" UTF-8 mit BOM.":"")+(format?.crlf?" CRLF berücksichtigt.":"")+
      (original?.bytes>128000?" Große Quelle. Eine gekürzte Kopie unter neuem Namen speichern.":"");
    return bytes;
  }
  $("editor").addEventListener("input",editorSize);
  $("targetFile").addEventListener("input",editorSize);
  editorSize();
  window.editorFromProject=()=>!!(original||savedEditor.body||savedEditor.path);
  function editorDirty(){
    return val("editor")!==savedEditor.body||val("targetFile")!==savedEditor.path;
  }
  async function replaceEditor(text,path,source=null){
    const mark=epoch,proof=deviceAccess.forRequest("desk");
    // Evaluate the draft after the read, including edits made while waiting.
    if(editorDirty()){
      const replacement=text?"Ersetzen durch "+(path||"gelesenen Text")+"?\n\n"+text.slice(0,600):"Editor leeren?";
      if(!await window.askSetting($("editor"),"Ungespeicherten Entwurf verwerfen?",
          replacement+"\n\nMit Abbrechen bleibt der bisherige Entwurf erhalten."))return false;
    }
    if(mark!==epoch||!panel.open||ctrl?.signal.aborted||proof!==deviceAccess.forRequest("desk"))return false;
    original=source;
    clearScreenText();
    clearComparison();
    $("editor").value=text;
    $("targetFile").value=path;
    savedEditor={path,body:val("editor")};
    empty("localLinks","advice");editorSize();
    return true;
  }
  async function applyTool(){
    const path=val("toolPath"), app=val("toolApp");
    const out=await sendAction("tool",{path,app,term:val("toolTerm")});
    if(path!==val("toolPath")||app!==val("toolApp"))return "Auswahl geändert. Bitte erneut öffnen.";
    const target=app==="text"&&!out.truncated?path:"Ergebnis.txt";
    const source={path,hash:out.hash,bytes:out.bytes,format:out.textFormat,partial:app!=="text"||out.truncated};
    if(!await replaceEditor(out.text,target,source))return "Entwurf behalten.";
    for(const link of out.links)if(state.files.includes(link))$("localLinks").append(action(link,()=>{
      $("toolPath").value=link;return applyTool();
    }));
    return out.label+(out.truncated?" · Auszug gekürzt":"");
  }
  bind("runTool",applyTool);
  $("stopTool").onclick=()=>ctrl?.abort();
  bind("clearEditor",async()=>{await replaceEditor("","");});
  function clearComparison(){
    $("currentSource").hidden=true;
    $("currentSourceLabel").textContent="";
    $("currentText").value="";
  }
  bind("compareEditor",async()=>{
    clearComparison();
    const source=original;
    if(!source||source.partial)throw new Error("Zuerst die vollständige Textdatei öffnen.");
    const out=await sendAction("tool",{path:source.path,app:"text"});
    if(source!==original)return;
    const status=source.hash===out.hash?"unverändert":"seit dem Öffnen geändert";
    $("currentSourceLabel").textContent=source.path+" · "+status+(out.truncated?" · Auszug gekürzt":"");
    $("currentText").value=out.text;
    $("currentSource").hidden=false;
    return "Aktueller Stand zum Vergleich geladen. Entwurf und Ausgangsstand bleiben erhalten.";
  });
  const file=()=>{
    if(editorSize()>128000)
      throw Object.assign(new Error("Text auf höchstens 128.000 UTF-8-Bytes kürzen."),{field:$("editor")});
    return {path:val("targetFile"),body:val("editor")};
  };
  bind("saveFile",()=>change("write",{...file(),expected:original?.path===val("targetFile")?original.hash:null}));
  bind("patchFile",()=>{
    const data=file();
    if(!original||original.partial||original.path!==data.path)
      throw Object.assign(new Error("Für den Patch zuerst die vollständige Textdatei öffnen und den ursprünglichen Pfad verwenden."),{field:$("targetFile")});
    return change("patch",{...data,sourceHash:original.hash});
  });
  bind("ghRead",async()=>{
    const r=await sendAction("github",{path:val("githubPath")});
    if(!await replaceEditor(r.text,""))return "Entwurf behalten.";
    return "GitHub · ungeprüfter Inhalt · "+r.sha;
  });
  bind("ghWrite",()=>change("publish",{name:val("githubPath"),path:val("githubPath"),body:val("editor")}));
  function clearScreenText(){
    $("screenPreview").hidden=true;
    $("screenText").value="";
  }
  bind("screenDiscard",clearScreenText);
  for(const id of ["screenInsert","screenReplace"])bind(id,()=>{
    const editor=$("editor"),text=val("screenText");
    if(!text.trim()||$("screenPreview").hidden)return;
    if(id==="screenInsert")editor.setRangeText(text,editor.selectionStart,editor.selectionStart,"end");
    else editor.value=text;
    clearScreenText();editorSize();editor.focus();
  });
  bind("screen",async()=>{
    clearScreenText();
    const mark=epoch,section=sectionVersion,signal=ctrl.signal;
    const current=()=>epoch===mark&&section===sectionVersion&&panel.open&&!signal.aborted;
    let share;
    try{share=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});}
    catch(e){
      if(["NotAllowedError","AbortError"].includes(e.name))return "Bildschirmfreigabe abgebrochen.";
      throw new Error("Bildschirmfreigabe im Browser prüfen.");
    }
    const video=document.createElement("video");video.muted=true;
    const canvas=document.createElement("canvas");
    const stop=()=>{share.getTracks().forEach(t=>t.stop());video.srcObject=null;};
    signal.addEventListener("abort",stop,{once:true});
    try{
      if(!current())return;
      video.srcObject=share;await video.play();
      if(!current())return;
      const scale=Math.min(1,1800/video.videoWidth,1300/video.videoHeight);
      canvas.width=video.videoWidth*scale;canvas.height=video.videoHeight*scale;
      canvas.getContext("2d").drawImage(video,0,0,canvas.width,canvas.height);
    }finally{signal.removeEventListener("abort",stop);stop();}
    const r=await sendAction("screen",{png:canvas.toDataURL("image/png").split(",")[1]},current);
    if(!current())return;
    if(!r.text.trim())return "Kein Text erkannt. Der Editor bleibt unverändert.";
    $("screenText").value=r.text;
    $("screenPreview").hidden=false;
    return r.label+" · Text vor der Übernahme prüfen.";
  });
  bind("situation",async()=>{
    const r=await sendAction("context",{body:val("editor")});$("advice").textContent=r.text;return r.label;
  });
  bind("design",async()=>{
    const r=await sendAction("design",{name:val("programName"),goal:val("programGoal"),sample:val("sample"),
                             expected:val("expected")||null});
    await reload();return r.text;
  });
  function timerChoices(){
    $("period").disabled=$("startAt").disabled=!!val("event");
    if(val("event"))$("timerChoice").hidden=$("timerOccurrence").disabled=true;
    else occurrenceChoices($("startAt"),$("timerOccurrence"),$("timerChoice"));
  }
  $("event").onchange=timerChoices;
  $("startAt").addEventListener("input",timerChoices);
  bind("addTimer",()=>{
    const event=val("event"),field=$("startAt"),times=event?[1000]:dueOptions(field);
    if(!times.length)
      throw Object.assign(new Error("Bitte eine gültige lokale Uhrzeit wählen. Zeitumstellung beachten."),{field});
    const stamp=times.length===1?times[0]:Number(val("timerOccurrence"));
    if(!times.includes(stamp)){
      timerChoices();
      throw Object.assign(new Error("Zeitumstellung · erste oder zweite Uhrzeit wählen."),{field:$("timerOccurrence")});
    }
    const due=Math.floor(stamp/1000);
    return change("timer",{kind:val("timerKind"),body:val("timerBody"),due,event,
      period:event?0:Number(val("period")),program:Number(val("timerVersion"))||null});
  });
  bind("markSeen",async()=>{await sendAction("seen",{ids:state.alerts.filter(a=>!a.seen).map(a=>a.id)});return reload();});
  bind("clearAlerts",()=>change("clearAlerts"));
})();
