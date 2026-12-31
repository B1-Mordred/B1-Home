"use strict";
// Display-only assemblies in relative units. Front is +Y, up is +Z.
// Nothing in this library is generated from a service name, a URL or imported CAD.
window.deviceModels=(()=>{
  const box=(x,y,z,w,d,h,rz=0)=>({shape:"box",at:[x,y,z],size:[w,d,h],rotate:[0,0,rz]});
  const tube=(x,y,z,diameter,height,rotate=[0,0,0])=>({shape:"cylinder",at:[x,y,z],diameter,height,rotate});
  const front=(x,y,z,d,l)=>tube(x,y,z,d,l,[-90,0,0]);
  const across=(x,y,z,d,l)=>tube(x,y,z,d,l,[0,90,0]);
  const repeat=(n,fn)=>Array.from({length:n},(_,i)=>fn(i));
  const pair=fn=>[-1,1].flatMap(fn);
  const feet=(x,y,d=6)=>pair(i=>pair(j=>tube(i*x,j*y,0,d,3)));
  const rim=(w,d,z,h,t)=>[...pair(i=>box(i*(w-t)/2,0,z,t,d,h)),
    ...pair(i=>box(0,i*(d-t)/2,z,w-2*t,t,h))];

  // Each selectable subassembly has one material and one local coordinate system.
  function part(name,tone,base,...pieces){
    const all=[base,...pieces].flat();
    const root=all.shift();
    // A rotated primitive must stay local when other solids are attached.
    if(all.length&&root.rotate.some(n=>n)){
      all.unshift(root);
      const [x,y,z]=root.at;
      return part(name,tone,box(x,y,z,.01,.01,.01),all);
    }
    const add=all.map(p=>({...p,at:p.at.map((v,i)=>v-root.at[i])}));
    return {...root,name,tone,add,holes:[],cuts:[]};
  }
  function printer3d(enclosed){
    const parts=[
      part("Sockel","alloy",box(0,0,3,88,84,11),feet(37,34),box(0,-38,14,86,6,78)),
      part("Maschinenrahmen","metal",pair(s=>pair(t=>box(s*41,t*39,14,6,6,80))),rim(88,84,94,5,6)),
      part("Z-Führung","light",pair(s=>tube(s*34,-25,14,2.4,79)),pair(s=>tube(s*34,24,14,2.4,79))),
      part("Druckbett","metal",box(0,0,28,69,67,4),box(0,0,33,66,65,1.5),
        pair(i=>box(i*34,0,25,5,56,4))),
      part("Portal","metal",box(0,6,78,79,6,4),across(-37,11,76,2,74),
        pair(i=>box(i*37,0,77,4,70,6))),
      part("Druckkopf","light",box(6,9,65,15,12,17),box(6,10,62,7,6,3),tube(6,10,60,2,3)),
      part("Lüfter und Gitter","dark",front(6,15,74,11,1.4),repeat(5,i=>box(1+i*2.5,16.5,71,.7,1,6)),
        repeat(13,i=>box(-35+i*4,42.3,6,1.6,.9,5))),
    ];
    if(enclosed)parts.push(
      part("Deckel und Seitenwände","glass",box(0,0,99,86,82,1.4),
        pair(i=>box(i*43,0,14,1.7,72,80))),
      part("Fronttür","accent",box(-34,42.5,17,2,2,76),box(34,42.5,17,2,2,76),
        pair(s=>box(0,42.5,54+s*38,70,2,2)),box(-28,45,43,3,3,26),
        pair(s=>box(36,43,52+s*29,3,3,9)))
    );
    parts.push(part("Bedienfeld","dark",box(29,45,89,26,6,15),box(29,48.5,90,23,1,12)),
      part("Anzeige","light",box(28,49.2,98,17,.6,1.4),box(24,49.2,95,9,.6,1),box(21,49.2,92,3,.6,1)));
    return parts;
  }
  function printer(compact){
    const w=compact?99:108;
    return [
      part("Gehäuse","alloy",box(0,0,3,w,64,28),feet(39,24),box(0,-13,31,w-2,36,17)),
      part("Ausgabeschacht","dark",box(0,17,31,w-5,28,2),box(0,8,33,w-9,3,13),
        box(0,32.4,8,78,1,7),repeat(8,i=>box(-w/2,-21+i*4,10,1,1.5,16))),
      part("Papierzufuhr","metal",box(0,50,5,79,39,2),box(0,74,5,43,13,1.5),
        pair(i=>box(i*37,46,7,3,26,4)),box(0,26,33,58,21,1)),
      part("Papierstapel","paper",box(0,49,7,66,41,2)),
      part("Scannereinheit","alloy",box(0,-1,47,w+2,68,6),pair(i=>box(i*(w/2-4),15,31,7,32,16))),
      part("Vorlagendeckel","paper",box(0,-1,54,w,66,4),box(0,32,53,24,2,2),
        compact?[]:[box(0,-6,58,90,48,7),box(0,0,65,75,48,2)]),
      part("Bedienleiste","dark",box(-w/2+8,33,45,12,9,7),box(-w/2+8,32,52,10,11,1)),
      part("Tasten","accent",repeat(3,i=>tube(-w/2+5+i*3,34,53,1.8,.7)),box(-w/2+8,30,53,7,3,.6))
    ];
  }
  function screen(type){
    if(type==="telephone")return [
      part("Tischtelefon","alloy",box(0,0,0,78,61,13),feet(31,24)),
      part("Hörer","metal",box(-25,0,18,11,45,9),pair(i=>box(-25,23*i,13,19,14,15))),
      part("Anzeigefeld","glass",box(11,-16,13,44,21,3)),
      part("Tastenfeld","accent",repeat(12,i=>box((i%3)*12,2+Math.floor(i/3)*8,13,9,6,2))),
      part("Leitungstasten","light",repeat(4,i=>box(32,2+i*8,13,4,5,2)))
    ];
    const wide=["tv","ks7090","media"].includes(type),desk=["workstation","vnc","rdp"].includes(type);
    const w=wide?148:desk?100:80,h=wide?83:desk?60:54,z=wide?11:desk?22:14;
    const foot=wide?pair(i=>[box(i*53,0,1,4,36,2,15*i),box(i*53,-3,3,4,6,12)]):
      [box(0,0,0,44,28,3),box(0,-6,3,12,6,z+12)];
    const parts=[
      part("Bildschirmrahmen","alloy",box(0,0,z,w,5,h),box(0,-4,z+4,w*.83,4,h*.56)),
      part("Display","glass",box(0,2.8,z+2,w-4,1,h-4)),
      part("Standfuß","metal",foot),
      part("Anschlüsse","dark",repeat(4,i=>box(w*.23+i*3,-6,z+10,1.7,1,5)),
        repeat(12,i=>box(-w*.3+i*2.6,-6,z+7,1,1,7))),
      part("Statusleiste","light",box(0,3,z+.5,11,1.4,1),box(0,3.55,z+2,w-5,.4,.5))
    ];
    if(type==="b1"||type==="jarvis"||type==="terminal"){
      parts.push(part("JARVIS-Ring","accent",front(0,3.5,z+h/2,31,.6),front(0,4.3,z+h/2,20,.5)),
        part("Ringblende","dark",front(0,3.9,z+h/2,29,.4),front(0,4.8,z+h/2,17,.5)),
        part("Mikrofonleiste","light",box(0,3,z+h-2,22,2,2),front(0,5.3,z+h/2,5,.3)));
    }else if(desk){
      parts.push(part("Tastatur","metal",box(0,30,0,68,20,2),repeat(4,i=>box(0,24+4*i,2,64,2.6,1))),
        part("Maus","accent",tube(43,30,0,10,3)));
      if(type!=="workstation")parts.push(part("Fernanzeige","accent",box(-4,3.6,z+h*.38,35,.6,20),
        type==="vnc"?box(12,4,z+h*.28,24,.6,14):box(0,4,z+h*.67,17,.6,2)));
    }else if(type==="ks7090"){
      parts.push(part("Unterer Zierrahmen","accent",box(0,3,z,w,1.8,.7),
        pair(i=>box(i*53,0,0,5,37,1,15*i))));
    }else if(type==="display"||type==="sync"){
      const calendar=type==="sync";
      parts.push(part("Anzeigeraster","accent",calendar?
        repeat(15,i=>box(i%5*11-22,3.6,z+9+Math.floor(i/5)*10,9,.5,8)):
        repeat(4,i=>box(-9+i*3,3.6,z+9+i*9,37+i*6,.5,3))),
        part("Kopfzeile","light",box(0,3.6,z+42,54,.5,3)));
    }
    return parts;
  }
  function computer(type){
    const astro=type==="stellarmate",chip=type==="esp",router=type==="gateway";
    const w=chip?45:router?100:81,h=chip?4:astro?18:14;
    const parts=[
      part(chip?"Leiterplatte":"Bodenplatte","metal",box(0,0,1,w,54,4),feet(w*.41,21,4)),
      part("Platinenmodul","accent",box(0,-3,5,w-5,44,1),box(-5,-4,6,21,21,3),
        repeat(5,i=>box(-w/2+6+i*3,-19,6,1.5,5,3))),
      part("Anschlüsse","alloy",pair(i=>box(i*10,24,6,16,10,7)),box(-w/2,8,6,5,12,5)),
      part("Buchsen","dark",pair(i=>box(i*10,29.3,7,13,1,4)),box(-w/2-2.6,8,7,1,9,3)),
      part("Betriebsanzeige","light",repeat(3,i=>front(w*.36+i*2.6,chip?18:27,8,1.5,1.2)))
    ];
    if(!chip)parts.push(
      part("Kühlgehäuse","alloy",box(0,0,h,w,54,3),pair(i=>box(i*(w/2-1),0,5,2,54,h-5)),
        box(0,-26,5,w-2,2,h-5),box(0,25,5,w-2,4,h-5)),
      part("Kühlrippen","metal",repeat(astro?17:9,i=>box((i-(astro?8:4))*3.6,0,h+3,2,46,astro?4:2)))
    );
    if(astro||router)parts.push(part("Funkantenne","accent",(router?[-1,0,1]:[-1]).map(i=>tube(w*.4*i,-31,6,4,router?46:32)),
      box(0,-28,6,w*.9,4,5)));
    if(astro)parts.push(part("Montageschiene","metal",box(0,0,0,96,23,2),pair(i=>tube(i*44,0,2,4,1))));
    if(type==="infrastructure")parts.push(
      part("Netzwerkports","dark",repeat(8,i=>box(-32+9*i,29.9,6,7,2,6))),
      part("Verbindungsstatus","light",repeat(8,i=>box(-32+9*i,31,10,3,1,1))));
    return parts;
  }
  function cabinet(type){
    const disks=["storage","backup","media_library","plex"].includes(type);
    const n=type==="backup"?2:type==="storage"?4:3,w=disks?16*n+12:84,h=disks?64:48;
    const plates=fn=>repeat(n,i=>fn(disks?(i-(n-1)/2)*16:0,disks?8:7+13*i,i));
    const parts=[
      part("Chassis","alloy",box(0,0,3,w,58,h),feet(w*.38,21)),
      part(disks?"Laufwerksschächte":"Einschübe","dark",plates((x,z)=>box(x,30,z,disks?14:w-6,3,disks?54:11))),
      part("Griffleisten","metal",plates((x,z)=>box(x,32,z+2,disks?11:49,2,disks?41:7))),
      part("Kontrollleuchten","light",plates((x,z)=>front(disks?x:32,32,z+(disks?48:5),2,1.4))),
      part("Kühlung","dark",repeat(10,i=>box(-w/2,-19+i*4,11,.8,2,h-15)))
    ];
    if(type==="ups")parts.push(part("Akkustand","accent",box(0,33,24,34,2,10)));
    if(type==="plex")parts.push(part("Medienanzeige","dark",box(0,34,26,42,2,13)),
      part("Pegel","light",repeat(8,i=>box(-14+4*i,35,28,2,1,[3,5,8,4,6,9,6,3][i]))));
    return parts;
  }
  function camera(stream){
    return [
      part("Wandhalterung","metal",tube(0,0,0,47,5),tube(0,0,5,12,24),across(-28,0,30,9,56)),
      part("Kameragehäuse","alloy",box(0,0,20,50,45,34),box(0,0,54,54,stream?68:51,3)),
      part("Objektivfassung","dark",front(0,22,38,28,8),front(0,30,38,22,4)),
      part("Optik","light",front(0,34,38,15,2)),
      part("Infrarotring","accent",repeat(12,i=>front(12*Math.cos(i*Math.PI/6),30,38+12*Math.sin(i*Math.PI/6),2,1)))
    ];
  }
  function ptzCamera(dual){
    const parts=[
      part("Wandsockel","metal",box(0,-29,26,34,5,50),box(0,-17,46,16,24,7)),
      part("Drehteller","alloy",tube(0,0,9,47,10),tube(0,0,19,40,4)),
      part("Schwenkbügel","metal",pair(i=>box(i*20,0,22,6,25,26)),across(-24,0,35,11,48)),
      part("Zoommodul","dark",box(0,0,23,34,32,28),front(0,16,37,26,8)),
      part("Optik","light",front(0,24,37,15,2)),
      part("Status und Infrarot","accent",pair(i=>front(i*10,24,37,3,2))),
      part("Lautsprechergitter","dark",repeat(6,i=>front(-9+3.6*i,22,14,2,2)))
    ];
    if(dual)parts.push(part("Festes Weitwinkelmodul","alloy",box(0,-4,52,48,32,21),box(0,-21,43,22,10,14)),
      part("Zweites Objektiv","dark",front(0,12,62,18,6)),part("Weitwinkeloptik","light",front(0,18,62,11,2)));
    return parts;
  }
  function sound(type){
    if(["voice","mic"].includes(type))return [
      part("Tischstativ","metal",tube(0,0,0,38,4),tube(0,0,4,6,20),pair(i=>box(i*14,0,22,3,5,22)),box(0,0,22,28,5,3)),
      part("Mikrofon","alloy",tube(0,0,27,22,37),across(-17,0,42,6,34)),
      part("Schutzgitter","dark",repeat(7,i=>tube(0,0,50+2*i,23,.9))),
      part("Leuchtring","light",tube(0,0,type==="voice"?64:36,23,2))
    ];
    const pairBox=type==="speakers",xs=pairBox?[-25,25]:[0];
    return [
      part("Klangkörper","alloy",xs.map(x=>box(x,0,0,41,40,78))),
      part("Schallwand","dark",xs.map(x=>box(x,20,2,38,3,74))),
      part("Tieftöner","metal",xs.map(x=>front(x,21,26,34,3))),
      part("Hochtöner","accent",xs.map(x=>front(x,21,58,18,4))),
      part("Membrankappen","light",xs.map(x=>front(x,24,26,12,3)))
    ];
  }
  function climate(type){
    if(type==="meter")return [
      part("Messgerät","alloy",box(0,0,0,60,27,66)),
      part("Skalenring","metal",front(0,13,39,48,5)),
      part("Zifferblatt","dark",front(0,18,39,44,1)),
      part("Skala","accent",repeat(13,i=>front(-18*Math.cos(i*Math.PI/12),19,39+18*Math.sin(i*Math.PI/12),2,1))),
      part("Zeiger","light",front(0,19,39,4,2),{...box(0,20,39,1.3,1.6,16),rotate:[0,34,0]}),
      part("Zählwerk","glass",box(0,14,4,39,3,8))
    ];
    if(type==="appliance")return [
      part("Korpus","alloy",box(0,0,0,60,55,80)),part("Front","dark",front(0,27,34,46,5)),
      part("Trommel","metal",front(0,32,34,36,3)),part("Türglas","glass",front(0,35,34,30,1)),
      part("Programmwahl","accent",front(14,28,70,12,2),box(-12,28,65,21,2,9))
    ];
    const power=type==="energy"||type==="charging";
    return [
      part("Wandplatte","metal",box(0,-6,0,58,5,power?82:59)),
      part("Gehäuse","alloy",box(0,1,2,55,14,power?78:55)),
      part("Messfeld","dark",box(0,9,power?48:26,43,3,22)),
      part("Anzeige","light",repeat(5,i=>box(-14+7*i,11,power?52:30,4,1,[6,9,12,10,5][i]))),
      part(power?"Anschluss":"Luftschlitze","metal",power?front(0,8,22,20,6):repeat(7,i=>box(-18+i*6,8,7,2,2,11))),
      part("Bedienknopf","accent",front(0,power?14:10,power?22:14,type==="charging"?14:7,2))
    ];
  }
  function beacon(type){
    if(type==="vacuum")return [
      part("Fahrwerk","metal",tube(0,0,3,85,11),pair(i=>box(i*32,0,0,8,20,6))),
      part("Stoßfänger","dark",tube(0,0,11,90,8)),part("Deckel","alloy",tube(0,0,19,87,4)),
      part("Navigation","accent",tube(0,-18,23,25,6),tube(0,-18,29,21,2)),
      part("Bedienung","light",pair(i=>tube(i*4,21,23,5,1)))
    ];
    if(type==="lighting")return [
      part("Sockel","metal",tube(0,0,0,52,5),tube(0,0,5,37,4)),
      part("Säule","alloy",tube(0,0,9,7,47)),part("Lichtquelle","light",tube(0,0,53,56,4)),
      part("Schirm","glass",tube(0,0,57,58,22)),part("Abschluss","accent",tube(0,0,79,56,1.5))
    ];
    if(type==="wled")return [
      part("Träger","metal",box(0,0,0,116,17,4)),
      part("Leiterbahn","dark",box(0,0,4,114,15,1)),
      part("LED-Module","light",repeat(12,i=>box(-49.5+i*9,0,5,6,6,2))),
      part("Kontakte","accent",repeat(4,i=>box(-55,-5+i*3,5,2,2,1)))
    ];
    if(type==="tuya")return [
      part("Bodenplatte","metal",box(0,0,0,54,54,3)),
      part("Funkmodul","dark",box(0,0,4,43,42,6),repeat(5,i=>box(-14+7*i,15,10,3,7,1))),
      part("Gehäuse","alloy",box(0,0,11,56,56,14)),
      part("Leuchtring","light",tube(0,0,25,26,1)),
      part("Taster","metal",tube(0,0,26,23,2))
    ];
    if(type==="shelly")return [
      part("Relaismodul","alloy",box(0,0,0,60,53,23)),
      part("Klemmleiste","metal",box(0,18,14,57,17,13)),
      part("Klemmen","dark",repeat(5,i=>box(11*i-22,26,15,8,4,7))),
      part("Schrauben","accent",repeat(5,i=>tube(11*i-22,18,27,6,1))),
      part("Taster","light",tube(-21,-18,23,5,2))
    ];
    if(type==="hue"||type==="ha"||type==="homekit")return [
      part("Grundplatte","metal",box(0,0,0,61,61,4),feet(25,25)),
      part("Gehäuse","alloy",box(0,0,4,63,63,type==="ha"?25:12)),
      part("Kopplung","accent",type==="ha"?repeat(12,i=>box(-22+4*i,0,29,1,46,3)):tube(0,0,16,type==="hue"?30:16,2)),
      part("Status","light",repeat(3,i=>front(i*6-6,31.5,9,2,1)))
    ];
    const aerials={thread:[0],zigbee:[-1,1],zwave:[-1,0,1]}[type];
    const width=type==="matter"?47:68;
    return [
      part("Boden","metal",tube(0,0,0,width-3,4)),part("Zentrale","alloy",tube(0,0,4,width,15)),
      part("Signalring","light",tube(0,0,19,width,1.7)),part("Abdeckung","dark",tube(0,0,20.7,width-2,2)),
      part("Kopplung","accent",tube(0,0,23,18,2),aerials?aerials.map(i=>tube(20*i,-12,22,3,36)):repeat(3,i=>front(-5+5*i,width/2-.6,11,2,1)))
    ];
  }
  function fallback(){
    return [
      part("Modul","alloy",box(0,0,4,55,49,39),feet(22,18)),
      part("Deckel","metal",box(0,0,44,55,49,3)),part("Anschlussfeld","dark",box(0,25,10,45,2,19)),
      part("Signal","light",repeat(4,i=>front(-12+i*8,26,20,3,2)))
    ];
  }
  const builders={
    plugm:()=>[
      part("Steckerstifte","metal",pair(i=>tube(i*9.5,0,0,4.8,19))),
      part("Steckersockel","alloy",tube(0,0,19,36,17)),
      part("Gehäuse","light",tube(0,0,36,45,24)),
      part("Statusring","accent",tube(0,0,60,45,2)),
      part("Fassung","alloy",tube(0,0,62,43,2)),
      part("Kontaktöffnungen","dark",pair(i=>tube(i*9.5,0,64,5.6,1))),
      part("Schutzkontakte","metal",pair(i=>box(0,i*17,64,6,3,2))),
      part("Taste","accent",front(0,22,47,7,2))
    ],
    k2:()=>printer3d(true),print3d:()=>printer3d(false),printer:()=>printer(false),m140w:()=>printer(true),
    avr:()=>[
      part("Chassis","metal",box(0,0,3,92,68,4),pair(i=>box(i*45,0,7,2,68,24))),
      part("Kühlkörper","alloy",repeat(12,i=>box(-35+i*4,-3,7,1.5,35,18))),
      part("Gehäusedeckel","dark",box(0,0,31,92,68,2)),
      part("Frontplatte","alloy",box(0,34,4,94,4,29)),
      part("Quellenwahl und Lautstärke","metal",pair(i=>front(i*33,36,19,18,6))),
      part("Display","dark",box(0,37,14,39,2,13)),
      part("Pegelanzeige","light",repeat(9,i=>box(-15+i*3.5,38,18,2,1,2+i%4))),
      part("Lautsprecheranschlüsse","accent",repeat(8,i=>front(-33+i*9,-38,17,5,5)))
    ],
    ptz:()=>ptzCamera(false),dualptz:()=>ptzCamera(true),
    camera:()=>camera(false),network_video:()=>camera(true),rtsp:()=>camera(true),
    other:fallback,unknown:fallback,registered:fallback,neighbor:fallback,valetudo:()=>beacon("vacuum")
  };
  for(const [build,keys] of [
    [screen,"tv media ks7090 display jarvis terminal b1 workstation vnc rdp telephone sync"],
    [computer,"stellarmate esp gateway infrastructure ssh"],
    [cabinet,"storage backup media_library plex mqtt ups"],
    [sound,"voice mic speakers audio"],
    [climate,"appliance meter energy climate charging"],
    [beacon,"vacuum lighting wled bridge homekit matter thread hue shelly tuya zigbee zwave ha"]
  ])for(const k of keys.split(" "))builders[k]=()=>build(k);
  return Object.freeze(builders);
})();
