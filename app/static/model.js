"use strict";
// Orthographic preview of B1's bounded box/cylinder CSG. Work on demand in a
// local worker so CAD redraws never block audio controls, focus or emergency stop.
const zero=[0,0,0], dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const apply=(m,v)=>m.map(r=>dot(r,v));
const add=(a,b)=>a.map((v,i)=>v+b[i]);
function rotate(v,angles){
  const r=v.slice();
  for(let i=0;i<3;i++){
    const t=angles[i]*Math.PI/180,c=Math.cos(t),s=Math.sin(t),a=(i+1)%3,b=(i+2)%3;
    [r[a],r[b]]=[r[a]*c-r[b]*s,r[a]*s+r[b]*c];
  }
  return r;
}
function feature(p,f,view){
  const [w,d,h]=f.size||[f.diameter,f.diameter,f.height];
  const base=f===p?zero:f.at, turn=f===p?zero:f.rotate;
  const transform=v=>apply(view,add(p.at,rotate(add(base,rotate(v,turn)),p.rotate)));
  const centre=transform([0,0,h/2]);
  const basis=[[1,0,0],[0,1,0],[0,0,1]].map(v=>apply(view,rotate(rotate(v,turn),p.rotate)));
  const half=[w/2,d/2,h/2];
  const bound=[0,1].map(i=>half.reduce((s,n,j)=>s+Math.abs(basis[j][i])*n,0));
  return {centre,basis,half,bound,round:f.shape==="cylinder"};
}
function group(p,view){
  const height=p.height||p.size[2];
  const holes=p.holes.map(b=>({at:[b.x,b.y,-.02],rotate:zero,shape:"cylinder",diameter:b.diameter,height:height+.04}));
  return {solids:[p,...p.add].map(f=>feature(p,f,view)),cuts:[...p.cuts,...holes].map(f=>feature(p,f,view))};
}
// Project each ray into the primitive's local frame and intersect with the
// slab(s) and optional cylinder. Only allocate intervals inside its screen box.
function intervals(f,scale,origin,W,H,top,bottom){
  const {basis,centre,half,bound,round}=f;
  const [cx,cy,cz]=centre, [rx,ry,rz]=half;
  const [a,b,c]=basis;
  const x0=Math.max(0,Math.floor((cx-bound[0])*scale+origin[0]));
  const x1=Math.min(W,Math.ceil((cx+bound[0])*scale+origin[0]));
  const y0=Math.max(top,Math.floor((cy-bound[1])*scale+origin[1]));
  const y1=Math.min(bottom,Math.ceil((cy+bound[1])*scale+origin[1]));
  if(x1<=x0||y1<=y0)return {x0:0,x1:0,y0:0,y1:0};
  const w=x1-x0;
  const start=new Float32Array(w*(y1-y0)),end=new Float32Array(start.length);
  const ax=1/(a[2]||1e-16),ay=1/(b[2]||1e-16),az=1/(c[2]||1e-16);
  const dx=Math.abs(rx*ax),dy=Math.abs(ry*ay),dz=Math.abs(rz*az);
  const q=a[2]**2+b[2]**2;
  for(let y=y0,i=0;y<y1;y++){
    const v=(y-origin[1])/scale-cy;
    for(let x=x0;x<x1;x++,i++){
      const u=(x-origin[0])/scale-cx;
      const X=u*a[0]+v*a[1],Y=u*b[0]+v*b[1],Z=u*c[0]+v*c[1];
      let lo=-Z*az-dz,hi=-Z*az+dz;
      if(round){
        const dist=X*X+Y*Y-rx*rx;
        if(q<1e-14){if(dist>0)continue;}
        else{
          const mid=-(X*a[2]+Y*b[2]),sq=mid*mid-q*dist;
          if(sq<0)continue;
          const root=Math.sqrt(sq);
          lo=Math.max(lo,(mid-root)/q);hi=Math.min(hi,(mid+root)/q);
        }
      }else{
        lo=Math.max(lo,-X*ax-dx,-Y*ay-dy);
        hi=Math.min(hi,-X*ax+dx,-Y*ay+dy);
      }
      if(hi>lo){start[i]=lo+cz;end[i]=hi+cz;}
    }
  }
  return {start,end,x0,x1,y0,y1,w};
}
function project(solid,cuts,z,ids,id,W,clip){
  for(let y=solid.y0,i=0;y<solid.y1;y++){
    const active=cuts.filter(c=>c.y0<=y&&y<c.y1);
    for(let x=solid.x0;x<solid.x1;x++,i++){
      let h=Math.min(solid.end[i],clip);
      if(!(h>solid.start[i]&&h>z[y*W+x]))continue;
      // Subtract the union of cuts, including nested and overlapping bores.
      let changed=true;
      while(changed&&h>solid.start[i]){
        changed=false;
        for(const cut of active){
          if(x<cut.x0||x>=cut.x1)continue;
          const j=(y-cut.y0)*cut.w+x-cut.x0;
          if(h<=cut.end[j]&&h>cut.start[j]){h=cut.start[j];changed=true;}
        }
      }
      if(h>solid.start[i]&&h>z[y*W+x]){z[y*W+x]=h;ids[y*W+x]=id;}
    }
  }
}
// Distinct materials for illustrative devices only. Workshop models retain
// their normal shading, units and selection callouts.
const luminance={dark:.23,glass:.39,metal:.62,alloy:.84,paper:1.04,accent:1.29,light:1.58};
function shade(z,ids,part,scale,W,H,accent,hologram,materials){
  const rgba=new Uint8ClampedArray(z.length*4);
  for(let i=0;i<z.length;i++){
    if(!Number.isFinite(z[i]))continue;
    const dx=(z[i+1]-z[i-1])*.5*scale,dy=(z[i+W]-z[i-W])*.5*scale;
    const edge=!Number.isFinite(dx+dy)||Math.max(Math.abs(dx),Math.abs(dy))>5||
      ids[i]!==ids[i-1]||ids[i]!==ids[i+W]||ids[i]!==ids[i+1]||ids[i]!==ids[i-W];
    const l=1/Math.hypot(dx,dy,1),x=-dx*l,y=-dy*l;
    // Softbox reflections across round walls and the brushed top faces.
    const light=Math.max(0,-.44*x-.74*y+.51*l);
    const u=i%W/W,v=Math.floor(i/W)/H;
    const reflection=Math.exp(-((x+.38)**2)*72)+.82*Math.exp(-((x-.73)**2)*47)+
      .95*Math.exp(-((y+.62)**2)*50)+.52*Math.exp(-((y-.82)**2)*68);
    const streak=Math.exp(-((u-.2*v-.47)**2)*38);
    const rim=Math.pow(1-l,3)*74;
    const brushed=2*Math.sin(i*12.254)+2*Math.cos(Math.floor(i/W)*2.12);
    const a=19+light*(76+72*streak)+reflection*(90-45*light)+rim+brushed;
    const selected=ids[i]===part;
    if(materials){
      const rgb=materials[i], f=edge?.82:.63+.57*light+.16*reflection;
      for(let j=0;j<3;j++){
        const channel=rgb>>((2-j)*8)&255;
        rgba[i*4+j]=(channel*.86+accent[j]*.11+9)*f+(edge?accent[j]*.19:0);
      }
      rgba[i*4+3]=255;
      continue;
    }
    if(hologram){
      const tone=parts[ids[i]].tone;
      const outline=edge||scale*Math.max(Math.abs(2*z[i]-z[i-1]-z[i+1]),
        Math.abs(2*z[i]-z[i-W]-z[i+W]))>1.3;
      const scan=Math.floor(i/W)%4===0?.89:1;
      const intensity=(.12+.49*light+.19*streak+.10*(1-v)+.12*reflection)*luminance[tone];
      const b=scan*(intensity+(selected?.12:0));
      const glint=outline?(selected?1.08:.77):0;
      rgba[i*4]=outline?glint*116:4+36*b+120*Math.max(0,b-.78);
      rgba[i*4+1]=outline?glint*242:22+184*b;
      rgba[i*4+2]=outline?glint*255:38+208*b;
      rgba[i*4+3]=outline?255:tone==="glass"?214:245;
      continue;
    }
    const bright=selected?1.06:.92;
    for(let k=0;k<3;k++){
      const tint=selected?accent[k]:[156,178,197][k];
      rgba[i*4+k]=edge?tint:(a+12*k)*bright+tint*(selected?.105:.024);
    }
    rgba[i*4+3]=255;
  }
  return rgba;
}
// The same depth/selection buffer handles tessellated solids and B1 primitives.
function triangles(points,view,shift,scale,origin,z,ids,id,W,H,clip,materials){
  const v=new Float64Array(9);
  for(let n=0;n<points.length;n+=9){
    for(let i=0;i<9;i+=3){
      const x=points[n+i],y=points[n+i+1],h=points[n+i+2];
      for(let j=0;j<3;j++){
        const a=view[j],q=x*a[0]+y*a[1]+h*a[2]+shift[j];
        v[i+j]=j===2?q:q*scale+origin[j];
      }
    }
    const [x,y,h,bx,by,bh,cx,cy,ch]=v;
    const dx=bx-x,dy=by-y,ex=cx-x,ey=cy-y,det=dx*ey-dy*ex;
    if(Math.abs(det)<1e-8)continue;
    const left=Math.max(0,Math.ceil(Math.min(x,bx,cx))),right=Math.min(W-1,Math.floor(Math.max(x,bx,cx)));
    const top=Math.max(0,Math.ceil(Math.min(y,by,cy))),bottom=Math.min(H-1,Math.floor(Math.max(y,by,cy)));
    for(let j=top;j<=bottom;j++){
      for(let i=left;i<=right;i++){
        const u=((i-x)*ey-(j-y)*ex)/det,t=(dx*(j-y)-dy*(i-x))/det;
        if(u< -1e-7||t< -1e-7||u+t>1.0000001)continue;
        const depth=h+u*(bh-h)+t*(ch-h),at=j*W+i;
        if(depth<=clip&&depth>z[at]){
          z[at]=depth;ids[at]=id;
          if(materials)materials[at]=parts[id].colors[n/9];
        }
      }
    }
  }
}

const axes=[0,1,2],identity=[[1,0,0],[0,1,0],[0,0,1]];
const radius=(f,i)=>f.half.reduce((r,n,j)=>r+Math.abs(f.basis[j][i])*n,0);
function bounds(solids){
  const lo=axes.map(i=>Math.min(...solids.map(f=>f.centre[i]-radius(f,i))));
  const hi=axes.map(i=>Math.max(...solids.map(f=>f.centre[i]+radius(f,i))));
  return {lo,hi,centre:lo.map((x,i)=>(x+hi[i])/2),size:lo.map((x,i)=>hi[i]-x)};
}
function shape(p,view){
  if(!p.points)return group(p,view);
  const mid=p.lower.map((v,i)=>(p.upper[i]+v)/2);
  return {solids:[{centre:apply(view,mid),basis:identity.map(v=>apply(view,v)),
          half:p.lower.map((v,i)=>(p.upper[i]-v)/2)}],cuts:[]};
}
// Separate in model coordinates, not screen coordinates. For concentric or
// coincident components keep file order as the deterministic tie breaker.
function offsets(boxes,axis,factor,hologram){
  const extent=Math.max(...boxes.flatMap(b=>b.size));
  const order=boxes.map((b,i)=>i).sort((a,b)=>boxes[a].centre[axis]-boxes[b].centre[axis]);
  const gap=extent*(hologram?.13:.55);
  let delta=0;
  const result=boxes.map(()=>[0,0,0]);
  order.forEach((id,i)=>{
    if(i)delta+=gap+Math.max(0,boxes[order[i-1]].hi[axis]-boxes[id].lo[axis]);
    result[id][axis]=delta*factor;
  });
  return result;
}
// One private, normalized SH3D instance. Decode off the UI thread, retain its materials.
async function unpack(p){
  const packed=Uint8Array.from(atob(p.plan),ch=>ch.charCodeAt(0));
  const stream=new Blob([packed]).stream().pipeThrough(new DecompressionStream("deflate"));
  const bytes=new DataView(await new Response(stream).arrayBuffer());
  const count=bytes.byteLength/21;
  if(!Number.isInteger(count)||!count||count>400000)throw Error();
  p.points=new Float32Array(count*9);
  p.colors=new Uint32Array(count);
  for(let i=0;i<count;i++){
    const offset=i*21;
    for(let n=0;n<9;n++){
      const axis=n%3,q=bytes.getUint16(offset+2*n,true)/65535;
      p.points[9*i+n]=p.lower[axis]+(axis===0&&p.mirrored?1-q:q)*(p.upper[axis]-p.lower[axis]);
    }
    p.colors[i]=p.color??(bytes.getUint8(offset+18)<<16|bytes.getUint8(offset+19)<<8|bytes.getUint8(offset+20));
  }
  delete p.plan;
}
let parts,boxes;
self.onmessage=async({data})=>{
  const {part,coord,turn,tilt,roll=0,zoom=1,pan=[0,0],explode=0,axis=2,section=null,
         width:W,height:H,accent=[79,214,255]}=data;
  if(data.parts){
    parts=data.parts;
    if(data.hologram&&parts.length===1&&parts[0].plan){
      try{await unpack(parts[0]);}catch{self.postMessage({unavailable:true});return;}
    }
    for(const p of parts)if(p.mesh){
      const bytes=Uint8Array.from(atob(p.mesh),c=>c.charCodeAt(0));
      p.points=new Float32Array(bytes.buffer);
      delete p.mesh;
    }
    boxes=parts.map(p=>bounds(shape(p,identity).solids));
  }
  const c=Math.cos(turn),s=Math.sin(turn),u=Math.sin(tilt),v=Math.cos(tilt);
  const matrix=[[c,-s,0],[s*u,c*u,-v],[s*v,c*v,u]];
  const view=matrix.map((row,i)=>i===2?row:row.map((n,j)=>
    n*Math.cos(roll)+(i?1:-1)*matrix[1-i][j]*Math.sin(roll)));
  const shifts=offsets(boxes,axis,explode,data.hologram).map(delta=>apply(view,delta));
  const geometry=parts.map((p,i)=>{
    const g=shape(p,view);
    for(const f of [...g.solids,...g.cuts])f.centre=add(f.centre,shifts[i]);
    return g;
  });
  const scene=bounds(geometry.flatMap(g=>g.solids));
  const scale=zoom*Math.min(.88*W/Math.max(.001,scene.size[0]),.86*H/Math.max(.001,scene.size[1]));
  const origin=[W,H].map((n,i)=>n*(.5+pan[i])-scale*scene.centre[i]);
  const clip=section==null?Infinity:scene.lo[2]+scene.size[2]*section;
  const z=new Float32Array(W*H).fill(-Infinity),ids=new Uint8Array(z.length).fill(255);
  const materials=parts[0].colors?new Uint32Array(z.length):null;
  geometry.forEach((g,i)=>{
    if(parts[i].points){
      triangles(parts[i].points,view,shifts[i],scale,origin,z,ids,i,W,H,clip,materials);
      return;
    }
    // Bound temporary memory even for many co-incident full-screen bores.
    const rows=Math.max(16,Math.floor(2000000/(W*(g.cuts.length+1))));
    for(let top=0;top<H;top+=rows){
      const spans=f=>intervals(f,scale,origin,W,H,top,Math.min(H,top+rows));
      const cuts=g.cuts.map(spans);
      for(const f of g.solids)project(spans(f),cuts,z,ids,i,W,clip);
    }
  });
  const image=shade(z,ids,part,scale,W,H,accent,data.hologram,materials);
  const base=geometry[part].solids[0];
  const line=coord==null?null:[-1,1].map(side=>origin.map((n,i)=>n+scale*(base.centre[i]+base.basis.reduce((sum,b,j)=>{
    const sign=j===coord?side:base.round&&j!==2?0:Math.sign(b[2]);
    return sum+sign*base.half[j]*b[i];
  },0))));
  const centres=boxes.map((b,i)=>origin.map((o,j)=>o+scale*(dot(view[j],b.centre)+shifts[i][j])));
  // Place the leader on a visible pixel of the chosen part, never on a hidden face.
  let callout=null;
  if(!data.hologram&&explode&&coord==null&&section==null&&zoom<=1.05){
    const p=parts[part];
    const n=p.diameter||p.size?.[0]||(p.upper[0]-p.lower[0]);
    const label=(p.diameter?"Ø ":"X ")+n.toLocaleString("de-DE",{maximumFractionDigits:3})+" mm";
    for(let i=ids.length-1;i>=0;i--){
      if(ids[i]!==part)continue;
      const x=i%W,y=Math.floor(i/W);
      if(y<H-60)callout={x,y,label};
      break;
    }
  }
  self.postMessage({image,line,ids,centres,callout,accent,width:W,height:H,explode},[image.buffer,ids.buffer]);
};
