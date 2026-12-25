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
function intervals(f,scale,origin,W,H){
  const {basis,centre,half,bound,round}=f;
  const [cx,cy,cz]=centre, [rx,ry,rz]=half;
  const [a,b,c]=basis;
  const x0=Math.max(0,Math.floor((cx-bound[0])*scale+origin[0]));
  const x1=Math.min(W,Math.ceil((cx+bound[0])*scale+origin[0]));
  const y0=Math.max(0,Math.floor((cy-bound[1])*scale+origin[1]));
  const y1=Math.min(H,Math.ceil((cy+bound[1])*scale+origin[1]));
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
function project(solid,cuts,z,ids,id,W){
  for(let y=solid.y0,i=0;y<solid.y1;y++){
    const active=cuts.filter(c=>c.y0<=y&&y<c.y1);
    for(let x=solid.x0;x<solid.x1;x++,i++){
      let h=solid.end[i];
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
function shade(z,ids,part,scale,W,H){
  const rgba=new Uint8ClampedArray(z.length*4);
  for(let i=0;i<z.length;i++){
    if(!Number.isFinite(z[i]))continue;
    const dx=(z[i+1]-z[i-1])*.5*scale,dy=(z[i+W]-z[i-W])*.5*scale;
    const edge=!Number.isFinite(dx+dy)||Math.max(Math.abs(dx),Math.abs(dy))>5||
      ids[i]!==ids[i-1]||ids[i]!==ids[i+W];
    const l=1/Math.hypot(dx,dy,1),x=-dx*l,y=-dy*l;
    // Softbox reflections across round walls and the brushed top faces.
    const light=Math.max(0,-.44*x-.74*y+.51*l);
    const u=i%W/W,v=Math.floor(i/W)/H;
    const reflection=Math.exp(-((x+.38)**2)*72)+.82*Math.exp(-((x-.73)**2)*47);
    const streak=Math.exp(-((u-.2*v-.47)**2)*38);
    const rim=Math.pow(1-l,3)*74;
    const brushed=3*Math.sin(i*12.254)+4*Math.cos(Math.floor(i/W)*2.12);
    const a=20+light*(76+72*streak)+reflection*(90-45*light)+rim+brushed;
    const bright=ids[i]===part?1:.94;
    rgba[i*4]=edge?163:a*bright*.96;
    rgba[i*4+1]=edge?225:(a+16)*bright;
    rgba[i*4+2]=edge?251:(a+30)*bright;
    rgba[i*4+3]=255;
  }
  return rgba;
}
self.onmessage=({data:{parts,part,coord,turn,tilt,width:W,height:H}})=>{
  const c=Math.cos(turn),s=Math.sin(turn),u=Math.sin(tilt),v=Math.cos(tilt);
  const view=[[c,-s,0],[s*u,c*u,-v],[s*v,c*v,u]];
  const geometry=parts.map(p=>group(p,view));
  const all=geometry.flatMap(g=>g.solids);
  const min=[0,1].map(i=>Math.min(...all.map(f=>f.centre[i]-f.bound[i])));
  const max=[0,1].map(i=>Math.max(...all.map(f=>f.centre[i]+f.bound[i])));
  const scale=Math.min(.81*W/(max[0]-min[0]),.86*H/(max[1]-min[1]));
  const origin=[W,H].map((n,i)=>(n-scale*(min[i]+max[i]))/2);
  const z=new Float32Array(W*H).fill(-Infinity),ids=new Uint8Array(z.length);
  const spans=f=>intervals(f,scale,origin,W,H);
  geometry.forEach((g,i)=>{
    const cuts=g.cuts.map(spans);
    for(const f of g.solids)project(spans(f),cuts,z,ids,i,W);
  });
  const image=shade(z,ids,part,scale,W,H);
  const base=geometry[part].solids[0];
  const line=[-1,1].map(side=>origin.map((n,i)=>n+scale*(base.centre[i]+base.basis.reduce((sum,b,j)=>{
    const sign=j===coord?side:base.round&&j!==2?0:Math.sign(b[2]);
    return sum+sign*base.half[j]*b[i];
  },0))));
  self.postMessage({image,line},[image.buffer]);
};
