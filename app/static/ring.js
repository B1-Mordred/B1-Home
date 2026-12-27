"use strict";
// One surface follows the assistant between the two layouts. Never open an
// audio device here. Only the envelope from the existing capture path is used.
window.lightRing=(()=>{
  const $=id=>document.getElementById(id);
  const surface=$("wave"),gate=$("gateWave"),tails=$("tailPaths");
  // Only one animation loop, including the signed-out screen and room clients.
  let canvas=gate||surface,ctx=canvas.getContext("2d");
  let mirror=null,chat=null;
  function reflect(){
    if(!activeTab)return;
    const target=chat&&!$("chat").hidden?chat:mirror&&!$("personal").hidden?mirror:null;
    if(!target)return;
    const g=target.getContext("2d");
    g.clearRect(0,0,target.width,target.height);
    g.drawImage(canvas,0,0,target.width,target.height);
  }
  const reduced=matchMedia("(prefers-reduced-motion: reduce)");
  const tau=Math.PI*2;
  let mode="idle", activeTab=false, compact=false, frame=0, last=0, time=0;
  let level=0, peak=0, pace=.2, strength=0, shrinkingUntil=0;
  const speeds={idle:.18,ready:.29,hear:.72,talk:.91,think:1.55,off:0,waiting:.4};
  // Light RGB, deep RGB, motion speed and amplitude from the offline preview.
  const palettes={
    normal:  [79,214,255, 14,112,251, 1,1],
    alarm:   [255,78,67, 218,8,18, 1.16,.72],
    quiet:   [89,255,164, 0,163,91, .5,.24],
    learning:[255,179,64, 246,94,5, .83,.78],
    stopped: [192,206,214, 64,77,91, 0,0]
  };
  let live=palettes.normal, fade=null, light, deep;
  const rgb=(color,alpha=1)=>"rgba("+color+","+alpha+")";
  function apply(values){
    live=values;
    light=values.slice(0,3).map(Math.round).join(",");
    deep=values.slice(3,6).map(Math.round).join(",");
    document.body.style.setProperty("--ring-light",light);
    document.body.style.setProperty("--ring-deep",deep);
  }
  apply(live);
  function palette(name){
    const to=palettes[name];
    if(!to||to===(fade?.to||live))return;
    // Cross blue and warm colours through ice white, including interrupted fades.
    const neutral=(live[0]>live[2]+65&&name==="normal")||
      (live[2]>live[0]+65&&(name==="alarm"||name==="learning"));
    fade={from:live,to,neutral,start:performance.now(),duration:name==="stopped"?140:520};
    update();
  }
  function blend(now){
    const {from,to,neutral,start,duration}=fade;
    const t=Math.max(0,(now-start)/duration);
    if(reduced.matches||t>=1){
      fade=null;apply(to);
      // Repaint local CAD exactly once after the palette has settled, even with reduced motion.
      window.dispatchEvent(new Event("ringpalette"));
      return;
    }
    const u=t*t*(3-2*t);
    apply(to.map((n,i)=>{
      if(!neutral||i>=6)return from[i]+(n-from[i])*u;
      const grey=i<3?214:108;
      return u<.5?from[i]+(grey-from[i])*2*u:grey+(n-grey)*(2*u-1);
    }));
  }
  const samples=192, points=Array.from({length:samples},(_,i)=>{
    const a=tau*i/samples;
    return {a,x:Math.cos(a),y:Math.sin(a)};
  });
  for(let i=0;tails&&i<8;i++){
    const path=document.createElementNS("http://www.w3.org/2000/svg","path");
    path.setAttribute("d","M 0 120 C 170 "+(130+i*12)+" 182 "+(15+i*19)+" 306 120 S 451 "+(161-i*18)+
      " 518 120 M 682 120 C 740 "+(38+i*18)+" 826 "+(222-i*15)+" 920 120 S 1100 "+(108+i*9)+" 1200 120");
    tails.append(path);
  }
  function dial(){
    ctx.lineWidth=1.15;
    for(const angle of [0,Math.PI]){
      const arc=ctx.createLinearGradient(0,-249,0,249);
      arc.addColorStop(0,rgb(light,.19));arc.addColorStop(.51,rgb(light,.85));arc.addColorStop(1,rgb(light,.19));
      ctx.strokeStyle=arc;ctx.beginPath();
      ctx.arc(0,0,344,angle-.81,angle+.81);
      for(let j=-5;j<=5;j++){
        const a=angle+j*.137, x=Math.cos(a),y=Math.sin(a);
        ctx.moveTo(x*344,y*344);ctx.lineTo(x*(j?336:328),y*(j?336:328));
      }
      ctx.stroke();
    }
  }
  function ripple(){
    const a=ctx.createLinearGradient(-380,0,380,0);
    for(const [x,c] of [[0,rgb(deep,0)],[.33,rgb(light,.65)],[.5,rgb(light)],[.67,rgb(light,.65)],[1,rgb(deep,0)]])a.addColorStop(x,c);
    ctx.strokeStyle=a;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(-380,0);ctx.lineTo(380,0);ctx.stroke();
    ctx.fillStyle=ctx.shadowColor=rgb(light);ctx.shadowBlur=6;
    for(let i=-15;i<=15;i++){
      const envelope=Math.exp(-.022*i*i);
      const h=1.4+(14+54*strength)*envelope*(.68+.32*Math.cos(time*7-i*.56)**2);
      ctx.beginPath();ctx.ellipse(i*9,0,1.2+envelope,h,0,0,tau);ctx.fill();
    }
    ctx.shadowBlur=0;
  }
  function paint(){
    if(!ctx)return;
    const size=compact?(last<shrinkingUntil?620:186):Math.min(1024,Math.max(520,Math.round(canvas.clientWidth*devicePixelRatio)));
    if(canvas.width!==size)canvas.width=canvas.height=size;
    const scale=size/(compact?740:760);
    ctx.setTransform(scale,0,0,scale,size/2,size/2);
    ctx.clearRect(-390,-390,780,780);
    ctx.save();
    if(!compact){dial();ripple();}
    ctx.globalCompositeOperation="lighter";
    const ink=ctx.createLinearGradient(-260,145,260,-105);
    ink.addColorStop(0,rgb(deep));ink.addColorStop(.35,rgb(deep));
    ink.addColorStop(.8,rgb(light));ink.addColorStop(1,rgb(light));
    const count=compact?20:34;
    const swell=1+.017*Math.sin(time*2.7)+strength*.047;
    const offset=time*.78;
    // A ribbon twists about a perturbed circular centreline. Project differently
    // phased strands so folds brighten naturally where they pass each other.
    for(const p of points){
      p.base=224+15*Math.sin(4*p.a-offset+.9)+10*Math.cos(2*p.a+time*.63);
      p.phi=3*p.a+1.5+time+.23*Math.cos(2*p.a-time);
    }
    for(let k=0;k<=count;k++){
      const u=2*k/count-1;
      ctx.beginPath();
      for(const p of points){
        const r=swell*(p.base+(61+strength*8)*Math.cos(p.phi+u*1.72)+11*u*Math.cos(4*p.a-offset));
        ctx.lineTo(1.015*p.x*r,p.y*r*.984);
      }
      ctx.closePath();
      const edge=k===0||k===count;
      ctx.strokeStyle=ink;
      if(k%3===0){
        ctx.globalAlpha=compact?.042:.024;ctx.lineWidth=compact?32:22;ctx.stroke();
        ctx.globalAlpha=compact?.09:.048;ctx.lineWidth=7;ctx.stroke();
      }
      ctx.globalAlpha=edge?.98:compact?.67:.68+.13*Math.sin(u*11+time);
      ctx.lineWidth=compact?3:edge?1.7:1.12;ctx.stroke();
      if(edge){
        ctx.strokeStyle="#f1fbff";ctx.globalAlpha=.6;ctx.lineWidth=compact?1.3:.88;ctx.stroke();
      }
    }
    ctx.restore();
    reflect();
  }
  function tick(now){
    frame=0;
    if((!activeTab&&!gate)||document.hidden)return;
    if(fade)blend(now);
    const frozen=reduced.matches||mode==="off"||!live[6];
    if(!frozen||fade)frame=requestAnimationFrame(tick);
    const elapsed=now-last;
    const fps=fade?60:compact||mode==="idle"||mode==="ready"?18:32;
    if(!frozen&&last&&elapsed<1000/fps-1)return;
    const dt=Math.max(0,Math.min(.1,elapsed/1000));last=now;
    pace+=(speeds[mode]-pace)*(1-Math.exp(-dt*5));
    if(!frozen)time+=dt*pace*live[6];
    level=Math.max(peak,level*Math.exp(-dt*7));peak=0;
    const target=mode==="hear"?.17+.83*level:mode==="talk"?.62+.29*Math.sin(time*8):
      mode==="think"?.28+.13*Math.cos(time*4):.02;
    strength=frozen?0:strength+(target*live[7]-strength)*(1-Math.exp(-dt*12));
    paint();
  }
  function update(){
    cancelAnimationFrame(frame);frame=0;last=0;
    if((activeTab||gate)&&!document.hidden)frame=requestAnimationFrame(tick);
  }
  document.addEventListener("visibilitychange",update);
  reduced.addEventListener("change",update);
  const resize=new ResizeObserver(update);
  resize.observe(surface);
  if(gate)resize.observe(gate);
  return {
    palette,
    mirror:node=>{mirror=node;reflect();},
    chat:node=>{chat=node;reflect();},
    input:value=>{peak=value;},
    enable:yes=>{
      activeTab=yes;peak=level=strength=0;
      canvas=yes||!gate?surface:gate;
      ctx=canvas.getContext("2d");
      if(!yes){mode="idle";compact=false;fade=null;apply(palettes.normal);}
      update();
    },
    small:(yes,duration)=>{
      if(yes===compact)return;
      compact=yes;
      shrinkingUntil=compact&&!reduced.matches?performance.now()+duration:0;
      update();
    },
    phase:value=>{if(value!==mode){mode=value;peak=level=0;update();}}
  };
})();
