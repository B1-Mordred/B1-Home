"use strict";
// One surface follows the assistant between the two layouts. Never open an
// audio device here. Only the envelope from the existing capture path is used.
window.lightRing=(()=>{
  const canvas=$("wave"), ctx=canvas.getContext("2d");
  const reduced=matchMedia("(prefers-reduced-motion: reduce)");
  const tau=Math.PI*2;
  let mode="idle", activeTab=false, compact=false, frame=0, last=0, time=0;
  let level=0, peak=0, pace=.2, strength=0, shrinkingUntil=0;
  const speeds={idle:.18,ready:.29,hear:.72,talk:.91,think:1.55,off:0,waiting:.4};
  const samples=192, points=Array.from({length:samples},(_,i)=>{
    const a=tau*i/samples;
    return {a,x:Math.cos(a),y:Math.sin(a)};
  });
  for(let i=0;i<8;i++){
    const path=document.createElementNS("http://www.w3.org/2000/svg","path");
    path.setAttribute("d","M 0 120 C 170 "+(130+i*12)+" 182 "+(15+i*19)+" 306 120 S 451 "+(161-i*18)+
      " 518 120 M 682 120 C 740 "+(38+i*18)+" 826 "+(222-i*15)+" 920 120 S 1100 "+(108+i*9)+" 1200 120");
    $("tailPaths").append(path);
  }
  function ink(alpha){
    const gradient=ctx.createLinearGradient(-260,145,260,-105);
    const colors=mode==="think"?["#1d55eb","#797fff","#42bfff","#c9fdff"]:
      ["#1261eb","#187fea","#55e6ff","#22f1ec"];
    [0,.38,.72,1].forEach((p,i)=>gradient.addColorStop(p,colors[i]));
    ctx.globalAlpha=alpha;ctx.strokeStyle=gradient;
  }
  function dial(){
    ctx.lineWidth=1.15;
    for(const angle of [0,Math.PI]){
      const arc=ctx.createLinearGradient(0,-249,0,249);
      arc.addColorStop(0,"#42d7ff32");arc.addColorStop(.51,"#8ae5ffdd");arc.addColorStop(1,"#42d7ff32");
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
    for(const [x,c] of [[0,"#009cde00"],[.33,"#31ccffa6"],[.5,"#acffff"],[.67,"#31ccffa6"],[1,"#009cde00"]])a.addColorStop(x,c);
    ctx.strokeStyle=a;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(-380,0);ctx.lineTo(380,0);ctx.stroke();
    ctx.fillStyle="#69faff";ctx.shadowColor="#12e7ff";ctx.shadowBlur=6;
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
      if(k%3===0){
        ink(compact?.042:.024);ctx.lineWidth=compact?32:22;ctx.stroke();
        ink(compact?.09:.048);ctx.lineWidth=7;ctx.stroke();
      }
      ink(edge?.98:compact?.67:.68+.13*Math.sin(u*11+time));
      ctx.lineWidth=compact?3:edge?1.7:1.12;ctx.stroke();
      if(edge){
        ctx.strokeStyle="#d2fbff";ctx.globalAlpha=.6;ctx.lineWidth=compact?1.3:.88;ctx.stroke();
      }
    }
    ctx.restore();
  }
  function tick(now){
    frame=0;
    if(!activeTab||document.hidden)return;
    const frozen=reduced.matches||mode==="off";
    if(!frozen)frame=requestAnimationFrame(tick);
    const elapsed=now-last;
    const fps=compact||mode==="idle"||mode==="ready"?18:32;
    if(!frozen&&last&&elapsed<1000/fps-1)return;
    const dt=Math.max(0,Math.min(.1,elapsed/1000));last=now;
    pace+=(speeds[mode]-pace)*(1-Math.exp(-dt*5));
    if(!frozen)time+=dt*pace;
    level=Math.max(peak,level*Math.exp(-dt*7));peak=0;
    const target=mode==="hear"?.17+.83*level:mode==="talk"?.62+.29*Math.sin(time*8):
      mode==="think"?.28+.13*Math.cos(time*4):.02;
    strength=frozen?0:strength+(target-strength)*(1-Math.exp(-dt*12));
    paint();
  }
  function update(){
    cancelAnimationFrame(frame);frame=0;last=0;
    if(activeTab&&!document.hidden)frame=requestAnimationFrame(tick);
  }
  document.addEventListener("visibilitychange",update);
  reduced.addEventListener("change",update);
  new ResizeObserver(update).observe(canvas);
  return {
    input:value=>{peak=value;},
    enable:yes=>{activeTab=yes;peak=level=strength=0;update();},
    small:(yes,duration)=>{
      if(yes===compact)return;
      compact=yes;
      shrinkingUntil=compact&&!reduced.matches?performance.now()+duration:0;
      update();
    },
    phase:value=>{if(value!==mode){mode=value;peak=level=0;update();}}
  };
})();
