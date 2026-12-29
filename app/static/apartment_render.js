"use strict";
// Orthographic software renderer, isolated from the UI thread. The worker receives only
// approved display data. It never requests an asset or contacts a device.
self.window=self;
importScripts("/device_models.js");
let scene=null,shapes=[];
async function decode(encoded){
  const packed=Uint8Array.from(atob(encoded),x=>x.charCodeAt(0));
  const stream=new Blob([packed]).stream().pipeThrough(new DecompressionStream("deflate"));
  const buffer=await new Response(stream).arrayBuffer();
  if(buffer.byteLength%21||buffer.byteLength>21*400000)throw Error();
  return new DataView(buffer);
}
self.onmessage=async({data})=>{
  try{
    if("scene" in data){
      scene=data.scene;
      shapes=scene?await Promise.all(scene.shapes.map(decode)):[];
      if(scene)delete scene.shapes;
      self.postMessage({ready:true});
      return;
    }
    const result=draw(data);
    self.postMessage(result,result.hits?[result.image,result.hits.buffer]:[result.image]);
  }catch{self.postMessage({failed:true});}
};

function draw(o){
  const {rooms,selected,focus,devices,lights,show,angle,tilt,zoom,pan,trail,frame}=o;
  const w=o.w,h=o.h,k=o.dpr;
  const canvas=new OffscreenCanvas(w,h),ctx=canvas.getContext("2d");
  const c=Math.cos(angle),s=Math.sin(angle),t=Math.sin(tilt),u=Math.cos(tilt);
  const plan=u<.001;
  const accent=alpha=>"rgba("+o.ring+","+alpha+")";
  const view=rooms.filter(r=>!focus||r.name===selected);
  const relevant=n=>!focus||n===selected;
  const lookup=new Map(rooms.map(r=>[r.name,r]));
  const corners=[];
  for(const r of view)for(const x of [r.x-28,r.x+r.width+28])for(const y of [r.y-28,r.y+r.depth+28])
    for(const z of [-8,focus?166:112])corners.push([x*c-y*s,(s*x+y*c)*t-z*u]);
  const xs=corners.map(v=>v[0]),ys=corners.map(v=>v[1]);
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  const scale=Math.min((w-8*k)/(x1-x0),(h-10*k)/(y1-y0))*zoom;
  const dx=(w-scale*(x0+x1))/2+pan[0]*w,dy=(h-scale*(y0+y1))/2+pan[1]*h;
  const project=(x,y,z=0)=>[dx+(c*x-s*y)*scale,dy+((s*x+c*y)*t-z*u)*scale,(s*x+c*y)*u+z*t];
  const transform={c,s,t,u,scale:scale/k,dx:dx/k,dy:dy/k};
  const original=scene?scene.pieces:rooms.flatMap(r=>r.objects.filter(v=>v.kind==="furniture").map(
      a=>[r.name,-1,r.x+a.x+a.width/2,r.y+a.y+a.depth/2,a.width,a.depth,52,0,0,false,null]));
  // Keep the original mesh exactly once. A bound object belongs to the device layer.
  const linked=new Map();
  for(const d of devices)if(scene&&d.scene===scene.id&&Number.isInteger(d.piece)&&original[d.piece])
    linked.set(d.piece,d);
  const items=[];
  for(const [i,piece] of original.entries()){
    const bound=linked.get(i);
    if(!bound){if(show.items)items.push(piece);continue;}
    if(!show.devices&&!(bound.moving&&show.vacuum))continue;
    const instance=piece.slice();
    if(bound.moving){
      const room=lookup.get(bound.room);
      if(!room)continue;
      instance[0]=room.name;instance[2]=room.x+bound.pose.x;instance[3]=room.y+bound.pose.y;
      instance[8]=bound.pose.z;
    }
    instance[11]=i+1;items.push(instance);
  }
  const lightSources=lights.filter(v=>v.rgb&&v.brightness>0&&relevant(v.room)).slice(0,20);
  ctx.save();
  ctx.setTransform(scale*c,scale*s*t,-scale*s,scale*c*t,dx,dy);
  for(const R of view){
    ctx.shadowColor="#0008";ctx.shadowBlur=k*12;ctx.shadowOffsetY=5*k;
    ctx.fillStyle="#040e1b";ctx.fillRect(R.x-6,R.y-6,R.width+12,R.depth+12);
  }
  ctx.shadowBlur=0;ctx.shadowOffsetY=0;
  for(const r of view){
    const {x,y,width:b,depth:d}=r;
    ctx.save();ctx.beginPath();ctx.rect(x-1,y-1,b+2,d+2);ctx.clip();
    const g=ctx.createLinearGradient(x,y,x+b,y+d);
    g.addColorStop(0,"#10263a");g.addColorStop(1,"#081929");
    ctx.fillStyle=g;ctx.fillRect(x-2,y-2,b+4,d+4);
    if(r.name===selected){
      ctx.fillStyle=accent(.075);ctx.fillRect(x,y,b,d);
    }
    for(const L of lightSources)if(L.room===r.name){
      const gr=ctx.createRadialGradient(L.x,L.y,0,L.x,L.y,Math.max(100,190-L.z*.25));
      const rgb=L.rgb.join(",");
      gr.addColorStop(0,"rgba("+rgb+","+.48*Math.sqrt(L.brightness/100)+")");
      gr.addColorStop(1,"rgba("+rgb+",0)");
      ctx.globalCompositeOperation="screen";ctx.fillStyle=gr;ctx.fillRect(x,y,b,d);
    }
    ctx.restore();
  }
  if(!plan)for(const [area,,x,y,b,d,height,angle] of items){
    if(!relevant(area)||height<3)continue;
    ctx.save();ctx.translate(x,y);ctx.rotate(angle);
    ctx.shadowColor="#00111dbe";ctx.shadowBlur=Math.min(24*k,scale*9);ctx.shadowOffsetX=scale*3;ctx.shadowOffsetY=scale*5;
    ctx.fillStyle="#08192955";ctx.fillRect(-b*.47,-d*.47,b*.94,d*.94);ctx.restore();
  }
  ctx.restore();
  const pic=ctx.getImageData(0,0,w,h),pixels=new Uint32Array(pic.data.buffer);
  const hits=linked.size?new Uint16Array(w*h):null;
  // Derive the plan from the visible triangles, including actual cutouts and
  // mirrored pieces. Linked devices keep their surface colour and hit target.
  const footprints=plan&&show.items?new Uint16Array(w*h):null;
  let hit=0,piece=0,serial=0;
  const depth=new Float32Array(w*h);depth.fill(-1e8);
  const pack=(r,g,b)=>(255<<24)|(Math.min(255,b)<<16)|(Math.min(255,g)<<8)|Math.min(255,r);
  function paint(color,f,x,y,z,room){
    let R=(color>>16)*f,G=((color>>8)&255)*f,B=(color&255)*f;
    for(const L of lightSources){
      if(L.room!==room)continue;
      const weight=L.brightness/100*1.65/(1+((x-L.x)**2+(y-L.y)**2+(z-L.z)**2)/15000);
      R+=(255-R)*L.rgb[0]/255*weight;G+=(255-G)*L.rgb[1]/255*weight;B+=(255-B)*L.rgb[2]/255*weight;
    }
    return pack(R,G,B);
  }
 function tri(A,B,C,color){
   const x0=Math.max(0,Math.floor(Math.min(A[0],B[0],C[0]))),x1=Math.min(w-1,Math.ceil(Math.max(A[0],B[0],C[0])))
   const y0=Math.max(0,Math.floor(Math.min(A[1],B[1],C[1]))),y1=Math.min(h-1,Math.ceil(Math.max(A[1],B[1],C[1])))
   const bx=B[0]-A[0],by=B[1]-A[1],cx=C[0]-A[0],cy=C[1]-A[1],den=bx*cy-cx*by
   if(Math.abs(den)<.002)return
   const m=cy/den,n=-cx/den,p=-by/den,v=bx/den
   const db=B[2]-A[2],dc=C[2]-A[2]
   for(let y=y0;y<=y1;y++){
     let k=y*w+x0, f=m*(x0-A[0])+n*(y-A[1]),g=p*(x0-A[0])+v*(y-A[1])
     for(let x=x0;x<=x1;x++,k++,f+=m,g+=p){
       if(f<-.00001||g<-.00001||f+g>1.00001)continue
       const z=A[2]+f*db+g*dc
       if(z>=depth[k]-.0001){
         depth[k]=z;
         if(footprints)footprints[k]=piece;
         if(!piece)pixels[k]=color;
         if(hits)hits[k]=hit;
       }
     }
   }
 }
  function block(x,y,z,b,d,H,col,angle=0,room=""){
    const ca=Math.cos(angle),sa=Math.sin(angle);
    const plane=Z=>[[1,1],[-1,1],[-1,-1],[1,-1]].map(([i,j])=>project(x+(i*ca*b-j*sa*d)/2,y+(i*sa*b+j*ca*d)/2,Z));
    const a=plane(z),v=plane(z+H);
    if(u>.001)for(let i=0;i<4;i++){
      const j=(i+1)%4,shade=paint(col,.62+.16*Math.cos(angle+Math.PI*i/2),x,y,z+H/2,room);
      tri(a[i],a[j],v[i],shade);tri(v[i],a[j],v[j],shade);
    }
    const upper=paint(col,1,x,y,z+H,room);
    tri(v[0],v[1],v[2],upper);tri(v[0],v[2],v[3],upper);
  }
  function cylinder(x,y,z,diameter,length,col,ang,room,rx,ry){
    // Local +Z is the cylinder axis. The catalogue also uses horizontal pins.
    const count=Math.max(8,Math.min(32,Math.ceil(diameter*scale*.9)));
    const ca=Math.cos(ang),sa=Math.sin(ang);
    const point=(i,h)=>{
      const a=i*Math.PI*2/count,r=diameter*.5;
      const X=Math.cos(a)*r,Y=Math.sin(a)*r;
      const [m,n,v]=rx?[X,h,-Y]:ry?[h,Y,-X]:[X,Y,h];
      return project(x+ca*m-sa*n,y+sa*m+ca*n,z+v);
    };
    const lo=point(0,0),hi=point(0,length),cap=paint(col,.95,x,y,z,room);
    let bottom=lo,top=hi;
    for(let i=1;i<=count;i++){
      const a=point(i,0),b=point(i,length);
      const side=paint(col,.7+.18*Math.cos(ang+2*Math.PI*i/count),x,y,z,room);
      tri(bottom,a,b,side);tri(bottom,b,top,side);
      tri(top,b,hi,cap);tri(bottom,a,lo,cap);
      bottom=a;top=b;
    }
  }
  const walls=[],openings=[];
  if(scene){
    walls.push(...scene.walls);openings.push(...scene.openings);
  }else for(const r of rooms){
    const {x,y,width:b,depth:d}=r;
    walls.push([x,y,x+b,y,6,250],[x,y,x,y+d,6,250],[x+b,y,x+b,y+d,6,250],[x,y+d,x+b,y+d,6,250]);
    for(const v of r.objects)if(["window","door"].includes(v.kind)){
      const vert=v.depth>v.width;
      openings.push([x+v.x+v.width/2,y+v.y+v.depth/2,Math.max(v.width,v.depth),8,vert?Math.PI/2:0,v.kind==="window"?90:0,false,[]]);
    }
  }
  const R=view[0];
  for(const [x,y,a,b,width,height] of walls){
    const vert=Math.abs(a-x)<.05,base=vert?x:y;
    let lo=Math.min(vert?b:a,vert?y:x),hi=Math.max(vert?b:a,vert?y:x);
    if(focus){
      const start=vert?R.x:R.y,end=start+(vert?R.width:R.depth);
      if(base<start-width*.55||base>end+width*.55)continue;
      lo=Math.max(lo,(vert?R.y:R.x)-width*.5);hi=Math.min(hi,(vert?R.y+R.depth:R.x+R.width)+width*.5);
    }
    if(hi<=lo)continue;
    const beam=(from,to,z,H,thick,col)=>{
      from=Math.max(lo,from);to=Math.min(hi,to);if(to<=from)return;
      const center=(from+to)/2;
      if(vert)block(base,center,z,thick,to-from,H,col);
      else block(center,base,z,to-from,thick,H,col);
    };
    const railing=height<=105;
    const solid=(start,end)=>{
      const cut=railing?12:Math.min(height,56);
      if(plan){
        beam(start,end,0,cut,width,0x061625);
        beam(start,end,cut,2,Math.min(width,1.65*k/scale),0x7192a9);
      }else{
        beam(start,end,0,cut,width,0x597c92);beam(start,end,cut,2,width,0x91afc0);
      }
    };
    let cursor=lo;
    const cuts=[];
    for(const [X,Y,W,D,A,E] of openings){
      if(vert!==(Math.abs(Math.sin(A))>.7)||Math.abs((vert?X:Y)-base)>width/2+4)continue;
      const mid=vert?Y:X;if(mid+W/2<lo||mid-W/2>hi)continue;
      cuts.push([mid-W/2,mid+W/2,E>40]);
    }
    for(const [left,right,glass] of cuts.sort((a,b)=>a[0]-b[0])){
      solid(cursor,left);
      beam(left,right,0,2,width,0x0b1f30);
      if(glass){
        if(!plan){
          beam(left,right,0,35,width,0x3c6176);beam(left,right,35,3,width,0x597b90);
          beam(left,right,38,28,4,0x59889b);
        }
        beam(left,right,66,2,plan?1.5*k/scale:5,0xa9d2e6);
        for(const v of [left,right,(left+right)/2])beam(v-1.6,v+1.6,0,68,6,0xcef5fa);
      }else for(const v of [left,right])beam(v-1.5,v+1.5,0,56,width,0x87a9bb);
      cursor=Math.max(cursor,right);
    }
    solid(cursor,hi);
    if(railing){
      beam(lo,hi,90,6,4,0xa9d2dc);
      for(let i=lo;i<hi;i+=80)beam(i,i+4,0,90,4,0x7da0ae);
    }
  }
  // Rasterize the original triangles. The oblique camera uses a depth buffer, including
  // objects which overlap in plan (chairs, tabletops, shelves and suspended objects).
  for(const [area,index,x,y,b,d,H,ang,el,mirror,override,ref] of items){
    if(!relevant(area))continue;
    hit=ref||0;
    piece=footprints&&!ref?++serial:0;
    const shape=shapes[index];
    if(!shape){block(x,y,el,b,d,H,0x37586f,ang,area);continue;}
    const ca=Math.cos(ang),sa=Math.sin(ang);
    const v=[[0,0,0],[0,0,0],[0,0,0]],vs=[[0,0,0],[0,0,0],[0,0,0]];
    const [A,B,C]=v;
    for(let j=0;j<shape.byteLength;j+=21){
      for(let m=0;m<3;m++){
        const ptr=j+6*m;
        const i=(shape.getUint16(ptr,true)/65535-.5)*b*(mirror?-1:1);
        const l=(shape.getUint16(ptr+2,true)/65535-.5)*d;
        const X=x+ca*i-sa*l,Y=y+sa*i+ca*l,Z=el+H*shape.getUint16(ptr+4,true)/65535;
        v[m][0]=X;v[m][1]=Y;v[m][2]=Z;
        vs[m][0]=dx+(c*X-s*Y)*scale;vs[m][1]=dy+((s*X+c*Y)*t-Z*u)*scale;vs[m][2]=(s*X+c*Y)*u+Z*t;
      }
      const m=B[0]-A[0],n=B[1]-A[1],p=B[2]-A[2],q=C[0]-A[0],r=C[1]-A[1],l=C[2]-A[2];
      const nx=n*l-p*r,ny=p*q-m*l,nz=m*r-n*q;
      const length=Math.sqrt(nx*nx+ny*ny+nz*nz);
      if(length<.000001)continue;
      const sign=(nx*s*u+ny*c*u+nz*t)>0?1:-1;
      const f=.59+.43*Math.max(0,sign*(-.36*nx-.23*ny+.9*nz)/length)+.08*Math.abs(nz)/length;
      const color=override??(shape.getUint8(j+18)<<16|shape.getUint8(j+19)<<8|shape.getUint8(j+20));
      const red=18+(color>>16)*.29,green=49+((color>>8)&255)*.31,blue=73+(color&255)*.31;
      tri(vs[0],vs[1],vs[2],paint(red<<16|green<<8|blue,f,A[0],A[1],A[2],area));
    }
  }
  hit=piece=0;
  if(show.vacuum&&trail?.position&&!devices.some(d=>d.moving&&linked.has(d.piece))){
    const [x,y,name]=trail.position,r=lookup.get(name);
    if(r)devices.push({room:name,kind:"vacuum",pose:{x:x-r.x,y:y-r.y,z:0,size:35,angle:0},robot:true});
  }
  for(const row of devices){
    if(linked.get(row.piece)===row)continue;
    if(!row.robot&&!show.devices)continue;
    if(!row.pose||!relevant(row.room))continue;
    const pose=row.pose,room=lookup.get(row.room);if(!room)continue;
    const model=Object.hasOwn(deviceModels,row.visual)?row.visual:Object.hasOwn(deviceModels,row.kind)?row.kind:"other";
    const parts=deviceModels[model](),solids=[];
    for(const part of parts){
      for(const q of [part,...part.add]){
        const center=q===part?q.at:q.at.map((v,i)=>v+part.at[i]);
        const size=q.size?[...q.size]:[q.diameter,q.diameter,q.height];
        if(Math.abs(q.rotate[0])===90)[size[1],size[2]]=[size[2],size[1]];
        if(Math.abs(q.rotate[1])===90)[size[0],size[2]]=[size[2],size[0]];
        solids.push([center,size,part.tone,q]);
      }
    }
    const width=Math.max(...solids.map(([[x],[b]])=>2*Math.abs(x)+b));
    const unit=pose.size/width,ang=pose.angle*Math.PI/180;
    for(const [[x,y,z],[b,d,h],tone,q] of solids){
      const color=({dark:0x14293b,metal:0xa1b6cd,light:0x7deaff,accent:0x16b8c5,glass:0x236b81})[tone]||0x678497;
      const X=room.x+pose.x+(x*Math.cos(ang)-y*Math.sin(ang))*unit;
      const Y=room.y+pose.y+(y*Math.cos(ang)+x*Math.sin(ang))*unit;
      const Z=pose.z+z*unit,a=ang+q.rotate[2]*Math.PI/180;
      if(q.shape==="cylinder")cylinder(X,Y,Z,q.diameter*unit,q.height*unit,color,a,row.room,q.rotate[0],q.rotate[1]);
      else block(X,Y,Z,b*unit,d*unit,h*unit,color,a,row.room);
    }
  }
  if(footprints){
    const step=Math.max(1,Math.round(k));
    for(let i=0;i<footprints.length;i++){
      const id=footprints[i];if(!id)continue;
      const edge=footprints[i-step]!==id||footprints[i+step]!==id||
        footprints[i-step*w]!==id||footprints[i+step*w]!==id||
        Math.abs(depth[i]-depth[i-step])>12||Math.abs(depth[i]-depth[i-step*w])>12;
      const base=pixels[i],f=edge?.60:.08;
      pixels[i]=pack((base&255)*(1-f)+118*f,((base>>8)&255)*(1-f)+156*f,((base>>16)&255)*(1-f)+181*f);
    }
  }
  ctx.putImageData(pic,0,0);
  if(plan)for(const [x,y,b,d,angle,e,mirror,sashes] of openings){
    if(e>40||focus&&(x<R.x-18||x>R.x+R.width+18||y<R.y-18||y>R.y+R.depth+18))continue;
    ctx.save();ctx.setTransform(scale*c,scale*s,-scale*s,scale*c,dx,dy);ctx.translate(x,y);
    ctx.rotate(angle);if(mirror)ctx.scale(-1,1);
    ctx.strokeStyle="#88a8bb";ctx.lineWidth=k/scale;ctx.setLineDash([3*k/scale,2*k/scale]);
    for(const [ax,ay,width,start,end] of sashes){
      const X=(ax-.5)*b,Y=(.5-ay)*d,r=width*b;
      if(r<=0)continue;
      ctx.beginPath();ctx.arc(X,Y,r,-start,-end,start<end);ctx.lineTo(X,Y);ctx.stroke();
    }
    ctx.restore();
  }
  const chosen=lookup.get(selected);
  if(chosen){
    const {x,y,width:b,depth:d}=chosen;
    const inset=Math.min(b/7,d/7,4+2*k/scale),tick=Math.min(b*.15,d*.15,11*k/scale);
    ctx.save();ctx.setTransform(scale*c,scale*s*t,-scale*s,scale*c*t,dx,dy);
    ctx.strokeStyle=accent(.93);ctx.lineWidth=1.6*k/scale;ctx.shadowColor=accent(.8);ctx.shadowBlur=8*k;
    ctx.strokeRect(x+inset,y+inset,b-2*inset,d-2*inset);
    ctx.shadowBlur=0;ctx.lineWidth=2*k/scale;ctx.beginPath();
    for(const i of [1,-1])for(const j of [1,-1]){
      const X=x+(i===1?0:b)+i*inset*1.9,Y=y+(j===1?0:d)+j*inset*1.9;
      ctx.moveTo(X+i*tick,Y);ctx.lineTo(X,Y);ctx.lineTo(X,Y+j*tick);
    }
    ctx.stroke();ctx.restore();
  }
  for(const light of lightSources){
    if(!light.placed)continue;
    const [x,y]=project(light.x,light.y,light.z);
    ctx.fillStyle=ctx.strokeStyle="rgb("+light.rgb.join(",")+")";
    ctx.beginPath();ctx.arc(x,y,3*k,0,Math.PI*2);ctx.fill();
    ctx.lineWidth=k;ctx.beginPath();ctx.arc(x,y,5.5*k,0,Math.PI*2);ctx.stroke();
  }
  if(trail&&show.vacuum){
    ctx.lineWidth=2.2*k;ctx.strokeStyle="#86ffce";ctx.lineJoin="round";
    for(const stroke of trail.paths||[]){
      if(!relevant(stroke[0][2]))continue;
      ctx.beginPath();for(const [x,y] of stroke)ctx.lineTo(...project(x,y,2).slice(0,2));ctx.stroke();
    }
    if(trail.position&&relevant(trail.position[2])){
      const [x,y]=project(trail.position[0],trail.position[1],8);
      ctx.beginPath();ctx.arc(x,y,Math.max(6*k,scale*20),0,Math.PI*2);ctx.stroke();
      ctx.beginPath();ctx.arc(x,y,3*k,0,Math.PI*2);ctx.fillStyle="#8dffd4";ctx.fill();
    }
  }
  return {frame,transform,hits,image:canvas.transferToImageBitmap()};
}
