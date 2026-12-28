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
    ["Android","JARVIS-Android.zip","APK im ZIP · erst entpacken"],
    ["Android","JARVIS-Android-Quellcode.zip","Quellcode · ZIP"],
    ["ESP32-S3","JARVIS-ESP32-S3.zip","Firmware · N8R8 / ST7789"],
    ["ESP32-S3","JARVIS-ESP32-S3-Quellcode.zip","Quellcode · ZIP"]
  ];
  platforms.sort(([a],[b])=>Number(b===os)-Number(a===os));
  function apkCheck(info){
    const check=document.createElement("button"),result=document.createElement("small");
    // The Android terminal's WebView deliberately accepts only JPEG and PNG.
    if(os==="Android"&&/;\s*wv\b/i.test(agent)){
      result.textContent="Zum Prüfen der APK den Downloadbereich im Browser öffnen.";
      list.append(result);
      return;
    }
    check.type="button";
    check.textContent="Gespeicherte APK prüfen";
    result.setAttribute("role","status");
    const hint="JARVIS.apk auswählen. Die Datei bleibt auf diesem Gerät.";
    result.textContent=hint;
    check.onclick=()=>{
      result.textContent=hint;
      if(!window.crypto?.subtle){
        result.textContent="Prüfung nicht verfügbar. JARVIS über eine vertrauenswürdige HTTPS-Verbindung öffnen.";
        return;
      }
      // Keep the picker outside the login form. Never submit the file or its name.
      const picker=document.createElement("input");
      picker.type="file";
      picker.onchange=async()=>{
        const file=picker.files[0];
        if(!file)return;
        if(file.name.toLowerCase().endsWith(".zip")){
          result.textContent="ZIP zuerst entpacken und dann JARVIS.apk auswählen.";
          return;
        }
        if(file.size!==info.size){
          result.textContent="Größe abweichend. Erwartet werden "+info.size+" Byte. Nicht installieren. APK neu herunterladen.";
          return;
        }
        check.disabled=true;
        result.textContent="Prüfe SHA-256 auf diesem Gerät …";
        try{
          const bytes=await file.arrayBuffer();
          const digest=await crypto.subtle.digest("SHA-256",bytes);
          const hex=Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,"0")).join("");
          result.textContent=hex===info.sha256?
            "APK stimmt mit dem B1-Download überein. Bei einem Parsingfehler die APK im ZIP laden und entpacken.":
            "Prüfsumme abweichend. Nicht installieren. APK neu herunterladen.";
        }catch{
          result.textContent="Prüfung fehlgeschlagen. APK lokal speichern und erneut auswählen.";
        }finally{check.disabled=false;}
      };
      picker.click();
    };
    list.append(check,result);
  }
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
        if(!info||!Number.isSafeInteger(info.size)||info.size<=0||!(/^[a-f0-9]{64}$/).test(info.sha256))continue;
        if(file==="JARVIS.apk"&&info.size>8*1024*1024)continue;
        const link=document.createElement("a"),title=document.createElement("strong"),tag=document.createElement("span");
        link.href="/terminal-apps/"+file;link.download=file;
        if(!recommended&&os===name&&!file.includes("Quellcode")){
          link.dataset.suggested="yes";recommended=true;
        }
        const desktop=name==="Windows"||name==="Debian";
        title.textContent=name;tag.textContent=label+(desktop&&bound?" · inkl. Terminal-CA":"")+" · "+Math.ceil(info.size/1024)+" KB";
        link.append(title,tag);list.append(link);
        if(file==="JARVIS.apk")apkCheck(info);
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
