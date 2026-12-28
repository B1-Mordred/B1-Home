"use strict";
(()=>{
  const box=document.getElementById("terminalDownloads");
  if(!box)return;
  const install=document.getElementById("terminalInstall");
  if(install)window.addEventListener("beforeinstallprompt",event=>{
    event.preventDefault();
    install.hidden=false;
    install.onclick=async()=>{
      install.hidden=true;
      try{await event.prompt();}catch{status.textContent="Installation über das Browsermenü starten.";}
    };
  });
  const list=box.querySelector(".downloads"),status=box.querySelector("[role=status]");
  const agent=navigator.userAgent;
  const os=/Android/i.test(agent)?"Android":/Windows/i.test(agent)?"Windows":/Linux/i.test(agent)?"Debian":"";
  const platforms=[
    ["Windows","JARVIS-Windows.zip","ZIP · Installieren.cmd"],
    ["Debian","JARVIS-Debian.zip","ZIP · sh installieren.sh"],
    ["Android","JARVIS.apk","APK · für diesen B1"],
    ["Android","JARVIS-Android-Quellcode.zip","Quellcode · ZIP"],
    ["ESP32-S3","JARVIS-ESP32-S3.zip","Firmware · N8R8 / ST7789"],
    ["ESP32-S3","JARVIS-ESP32-S3-Quellcode.zip","Quellcode · ZIP"]
  ];
  platforms.sort(([a],[b])=>Number(b===os)-Number(a===os));
  let loading=false;
  box.addEventListener("toggle",async()=>{
    if(!box.open||loading)return;
    loading=true;
    list.replaceChildren();status.textContent="Lokale Pakete werden geprüft …";
    try{
      const response=await fetch("/terminal-apps/index.json",{
        cache:"no-store",credentials:"omit",redirect:"error",signal:AbortSignal.timeout(8000)
      });
      if(!response.ok)throw Error();
      const files=await response.json();
      const station=response.headers.get("X-B1-Terminal");
      const ca=response.headers.get("X-B1-Terminal-CA")||"";
      const bound=/^[0-9a-f]{64}$/.test(ca)&&station==="jarvis-"+ca.slice(0,16)+".local";
      let recommended=false;
      const hashes=document.createElement("details"),summary=document.createElement("summary");
      summary.textContent="SHA-256 prüfen";hashes.append(summary);
      if(bound){
        const code=document.createElement("code");
        code.textContent="Terminal-CA · SHA-256 der Datei\n"+ca;
        hashes.append(code);
      }
      for(const [name,file,label] of platforms){
        const info=files[file];
        if(!info||!Number.isInteger(info.size)||!(/^[a-f0-9]{64}$/).test(info.sha256))continue;
        const link=document.createElement("a"),title=document.createElement("strong"),tag=document.createElement("span");
        link.href="/terminal-apps/"+file;link.download=file;
        if(!recommended&&os===name&&!file.includes("Quellcode")){
          link.dataset.suggested="yes";recommended=true;
        }
        const desktop=name==="Windows"||name==="Debian";
        title.textContent=name;tag.textContent=label+(desktop&&bound?" · inkl. Terminal-CA":"")+" · "+Math.ceil(info.size/1024)+" KB";
        link.append(title,tag);list.append(link);
        const checksum=document.createElement("code");
        checksum.textContent=file+"\n"+info.sha256;hashes.append(checksum);
      }
      if(!list.children.length)throw Error();
      if(/^jarvis-[a-f0-9]{16}\.local$/.test(station)&&location.hostname!==station){
        const open=document.createElement("a");
        open.href="https://"+station+":8843/";
        open.rel="noopener noreferrer";open.target="_blank";
        open.textContent="Im Browser öffnen · "+station;
        list.append(open);
      }
      list.append(hashes);
      const missing=[];
      if(!files["JARVIS.apk"])missing.push("Android-APK");
      if(!files["JARVIS-ESP32-S3.zip"])missing.push("ESP32-Firmware");
      const note=bound?"Desktop mit Python und Qt WebEngine. Paket vor dem Start über einen vertrauenswürdigen Weg prüfen. ":
        station?"Desktop-Downloads gesperrt. Terminal-CA auf B1 prüfen. ":"Allgemeine Desktop-Pakete ohne Terminal-CA. ";
      status.textContent=note+(missing.length?
        "Für "+missing.join(" und ")+" ist noch ein lokaler Build auf B1 nötig. Die Web-App läuft direkt auf Port 8843.":
        "Nach der Installation am B1 koppeln.");
    }catch{status.textContent="Pakete nicht erreichbar. Zum erneuten Laden schließen und öffnen.";}
    finally{loading=false;}
  });
})();
