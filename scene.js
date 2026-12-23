
"use strict";
const T={en:{ok:"Identical",bad:"Different",okp:"All 256 bits of the digest agree.",badp:n=>`${n} of 256 digest bits disagree.`,size:n=>n+(n===1?" byte":" bytes")},
ar:{ok:"متطابقان",bad:"مختلفان",okp:"تتطابق بتات البصمة كلها، وعددها 256.",badp:n=>`${n} بتاً من 256 في البصمة لا تتطابق.`,size:n=>`${n} بايت`}};
const L=document.documentElement.lang;
const motion=matchMedia("(prefers-reduced-motion:reduce)");
let still=motion.matches,visible=false,raf=0,draw;
function wake(){
 cancelAnimationFrame(raf);
 if(visible&&!document.hidden) raf=requestAnimationFrame(draw);
}
const $=i=>document.getElementById(i),enc=new TextEncoder();
function sha(m){const K=[],H=[];let n=2,c=0;const fr=x=>(x-Math.floor(x))*4294967296|0;while(c<64){let p=1;for(let i=2;i*i<=n;i++)if(n%i===0){p=0;break}if(p){if(c<8)H[c]=fr(Math.sqrt(n));K[c++]=fr(Math.cbrt(n))}n++}
 const l=m.length,N=((l+8>>6)+1)*64,b=new Uint8Array(N);b.set(m);b[l]=128;new DataView(b.buffer).setUint32(N-4,l*8);const w=new Int32Array(64),D=new DataView(b.buffer),R=(x,k)=>x>>>k|x<<32-k;
 for(let o=0;o<N;o+=64){for(let i=0;i<16;i++)w[i]=D.getInt32(o+i*4);for(let i=16;i<64;i++){const x=w[i-15],y=w[i-2];w[i]=w[i-16]+(R(x,7)^R(x,18)^x>>>3)+w[i-7]+(R(y,17)^R(y,19)^y>>>10)|0}
 let[a,B,C,d,e,f,g,h]=H;for(let i=0;i<64;i++){const t=h+(R(e,6)^R(e,11)^R(e,25))+(e&f^~e&g)+K[i]+w[i]|0,u=(R(a,2)^R(a,13)^R(a,22))+(a&B^a&C^B&C)|0;h=g;g=f;f=e;e=d+t|0;d=C;C=B;B=a;a=t+u|0}[a,B,C,d,e,f,g,h].forEach((x,i)=>H[i]=H[i]+x|0)}
 const r=new Uint8Array(32),V=new DataView(r.buffer);H.forEach((x,i)=>V.setInt32(i*4,x));return r}
const bit=(d,i)=>d[i>>3]>>7-(i&7)&1,hex=d=>[...d].map(x=>x.toString(16).padStart(2,"0")).join("");
const A=enc.encode("widget-v1\n"),dA=sha(A);let dB=dA,wave=-9,target=new Float32Array(256),diff=new Float32Array(256);
const base=Float32Array.from({length:256},(_,i)=>{const x=i%16-7.5,y=(i>>4)-7.5;return .9+3.1*Math.exp(-(x*x+y*y)/30)+.7*Math.abs(Math.sin(i*12.9898)*43758.5%1)});
function update(){const t=T[L],b=enc.encode($("b").value+"\n");dB=sha(b);let n=0;for(let i=0;i<256;i++){const q=bit(dB,i);diff[i]=q!==bit(dA,i)?1:0;n+=diff[i];target[i]=q?base[i]:.16}
 const x=hex(dA),y=hex(dB);$("ha").textContent=x;$("hb").replaceChildren(...[...y].reduce((o,c,i)=>{const d=c!==x[i],p=o[o.length-1];if(p&&p.d===d)p.s+=c;else o.push({d,s:c});return o},[]).map(o=>{const e=document.createElement(o.d?"b":"span");e.textContent=o.s;return e}));
 $("sa").textContent=t.size(A.length);$("sb").textContent=t.size(b.length);$("v").classList.toggle("bad",n>0);$("vt").textContent=n?t.bad:t.ok;$("vp").textContent=n?t.badp(n):t.okp;wave=performance.now();wake()}
$("b").addEventListener("input",update);$("same").onclick=()=>{$("b").value="widget-v1";update()};$("diff").onclick=()=>{$("b").value="widget-v2";update()};/* scene */
const cv=$("c"),g=cv.getContext("webgl2",{antialias:true,alpha:true});
if(g){const VS=`#version 300 es
layout(location=0)in vec3 p;layout(location=1)in vec3 n;layout(location=2)in vec4 q;layout(location=3)in float d;
uniform mat4 M;uniform float asp;out vec3 N,W;out vec2 U;out float D,H,S;
void main(){vec3 v=p;v.xz*=.43;v.y=(p.y+.5)*q.z+.05;v.y*=q.w;v.xz+=q.xy;N=vec3(n.x,n.y*q.w,n.z);W=v;D=d;H=(p.y+.5)*q.z;S=q.w;U=abs(n.y)>.5?p.xz:vec2(abs(n.x)>.5?p.z:p.x,p.y);gl_Position=M*vec4(v,1.);}`,
FS=`#version 300 es
precision highp float;in vec3 N,W;in vec2 U;in float D,H,S;uniform vec3 E;out vec4 o;
void main(){vec3 n=normalize(N),v=normalize(E-W),l=normalize(vec3(-.5,.85*S,.55));float k=max(dot(n,l),0.),f=pow(1.-max(dot(n,v),0.),3.);
vec3 hi=S>0.?vec3(.97,.98,1.):vec3(.40,.47,1.),lo=S>0.?vec3(.36,.42,.98):vec3(.13,.18,.86);vec3 c=mix(lo,hi,abs(n.y)>.5?1.:k*.75+.12*min(H,1.5));
vec3 sg=mix(vec3(.62,.78,.02),vec3(.92,1.,.3),abs(n.y)>.5?1.:k*.8+.25);c=mix(c,sg,D);float ao=smoothstep(0.,.9,H);c*=abs(n.y)>.5?1.:mix(.62,1.,ao);c+=f*.16;
float e=smoothstep(.5,.44,max(abs(U.x),abs(U.y)*(abs(n.y)>.5?1.:0.)));c=mix(c*1.12+.05,c,e);float a=S>0.?1.:mix(.62,1.,D);c=S>0.?mix(c,vec3(.24,.3,1.),smoothstep(24.,48.,length(E-W))*.35):c;o=vec4(c*a,a);}`;
const sh=(t,s)=>{const x=g.createShader(t);g.shaderSource(x,s);g.compileShader(x);if(!g.getShaderParameter(x,g.COMPILE_STATUS))throw g.getShaderInfoLog(x);return x},P=g.createProgram();g.attachShader(P,sh(g.VERTEX_SHADER,VS));g.attachShader(P,sh(g.FRAGMENT_SHADER,FS));g.linkProgram(P);g.useProgram(P);
const V=[];[[0,1],[0,-1],[1,1],[1,-1],[2,1],[2,-1]].forEach(([a,s])=>{const u=(a+1)%3,w=(a+2)%3;[[-1,-1],[1,-1],[1,1],[-1,-1],[1,1],[-1,1]].forEach(([i,j])=>{const p=[0,0,0],n=[0,0,0];p[a]=s*.5;p[u]=i*.5;p[w]=j*.5;n[a]=s;V.push(...p,...n)})});
const b=g.createBuffer();g.bindBuffer(g.ARRAY_BUFFER,b);g.bufferData(g.ARRAY_BUFFER,new Float32Array(V),g.STATIC_DRAW);[0,1].forEach(i=>{g.enableVertexAttribArray(i);g.vertexAttribPointer(i,3,g.FLOAT,false,24,i*12)});
const I=new Float32Array(512*5),ib=g.createBuffer();g.bindBuffer(g.ARRAY_BUFFER,ib);g.bufferData(g.ARRAY_BUFFER,I.byteLength,g.DYNAMIC_DRAW);g.enableVertexAttribArray(2);g.vertexAttribPointer(2,4,g.FLOAT,false,20,0);g.vertexAttribDivisor(2,1);g.enableVertexAttribArray(3);g.vertexAttribPointer(3,1,g.FLOAT,false,20,16);g.vertexAttribDivisor(3,1);g.enable(g.DEPTH_TEST);g.enable(g.BLEND);g.blendFunc(g.ONE,g.ONE_MINUS_SRC_ALPHA);
const up=Float32Array.from({length:256},(_,i)=>bit(dA,i)?base[i]:.16),dn=Float32Array.from(up),df=new Float32Array(256),uM=g.getUniformLocation(P,"M"),uE=g.getUniformLocation(P,"E");let mx=0,my=0,cx=0,cy=0;
addEventListener("pointermove",e=>{mx=e.clientX/innerWidth-.5;my=e.clientY/innerHeight-.5},{passive:true});
const mul=(a,b)=>{const r=new Float32Array(16);for(let i=0;i<4;i++)for(let j=0;j<4;j++)for(let k=0;k<4;k++)r[j*4+i]+=a[k*4+i]*b[j*4+k];return r};
draw=function frame(now){const w=cv.clientWidth,h=cv.clientHeight,r=Math.min(devicePixelRatio||1,2);if(cv.width!==Math.floor(w*r)||cv.height!==Math.floor(h*r)){cv.width=w*r;cv.height=h*r}g.viewport(0,0,cv.width,cv.height);g.clearColor(0,0,0,0);g.clear(16640);
 const age=(now-wave)/1000;for(let i=0;i<256;i++){const x=i%16-7.5,y=(i>>4)-7.5,on=still||age>Math.hypot(x,y)*.055,s=still?1:.13;if(on){dn[i]+=(target[i]-dn[i])*s;df[i]+=(diff[i]-df[i])*s}
  I.set([x,y,up[i],1,0,x,y,dn[i],-1,df[i]],i*10)}
 g.bindBuffer(g.ARRAY_BUFFER,ib);g.bufferSubData(g.ARRAY_BUFFER,0,I);cx=still?0:cx+(mx-cx)*.05;cy=still?0:cy+(my-cy)*.05;const sgn=L==="ar"?-1:1,yaw=sgn*(.5)+(still?0:Math.sin(now/9000)*.05)+cx*.35,pit=.135+cy*.16,dist=Math.max(21,38.5*h/w),E=[Math.sin(yaw)*Math.cos(pit)*dist,Math.sin(pit)*dist,Math.cos(yaw)*Math.cos(pit)*dist];
 const z=E.map(v=>v/dist),X=[z[2],0,-z[0]],xl=Math.hypot(...X);X[0]/=xl;X[2]/=xl;const Y=[z[1]*X[2]-0,z[2]*X[0]-z[0]*X[2],-z[1]*X[0]],dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2],v=[X[0],Y[0],z[0],0,X[1],Y[1],z[1],0,X[2],Y[2],z[2],0,-dot(X,E),-dot(Y,E),-dot(z,E),1],f=1/Math.tan(.3),a=w/h,ox=sgn*3.4/dist,oy=.015,pr=[f/a,0,0,0,0,f,0,0,-ox,-oy,-1.02,-1,0,0,-4,0];
 g.uniformMatrix4fv(uM,false,mul(pr,v));g.uniform3fv(uE,E);g.drawArraysInstanced(g.TRIANGLES,0,36,512);if(!still && visible && !document.hidden) raf=requestAnimationFrame(frame);
};
} else {
 // Perspective projection of the same grid, redrawn only on input or resize.
 const ctx=cv.getContext("2d");
 draw=()=>{
  const w=cv.clientWidth,h=cv.clientHeight,r=Math.min(devicePixelRatio||1,2);
  cv.width=w*r;cv.height=h*r;ctx.scale(r,r);
  const angle=L==="ar"?-.5:.5,c=Math.cos(angle),s=Math.sin(angle);
  const dist=Math.max(21,38.5*h/w),f=h/(2*Math.tan(.3));
  function project(x,z,y){
   const depth=x*s+z*c,k=f/(dist-depth*.991-y*.135);
   return [w/2+Math.sign(s)*1.7*w/dist+(x*c-z*s)*k,h/2+(depth*.135-y*.991)*k];
  }
  function face(points,color){
   ctx.beginPath();points.forEach(([x,y])=>ctx.lineTo(x,y));ctx.closePath();ctx.fillStyle=color;ctx.fill();
  }
  const cells=Array.from(base,(_,i)=>({i,x:i%16-7.5,z:(i>>4)-7.5}));
  cells.sort((a,b)=>(a.x-b.x)*s+(a.z-b.z)*c);
  for(const {i,x,z} of cells) for(const sign of [-1,1]){
   const height=sign>0?(bit(dA,i)?base[i]:.16):target[i];
   const edge=y=>[[-1,-1],[1,-1],[1,1],[-1,1]].map(([a,b])=>project(x+a*.43,z+b*.43,y*sign));
   const a=edge(.05),b=edge(height+.05),j=s>0?1:3,k=(j+1)%4;
   const colors=sign>0?["#7783fb","#a0acff","#f5f6ff"]:diff[i]?["#adbf10","#dcf52b","#edff66"]:["#3b4deb","#5260eb","#8490ff"];
   face([a[j],a[k],b[k],b[j]],colors[0]);face([a[2],a[3],b[3],b[2]],colors[1]);face(b,colors[2]);
  }
 };
}
motion.addEventListener("change",()=>{still=motion.matches;wake()});
new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;wake()}).observe(cv);
new ResizeObserver(wake).observe(cv);
document.addEventListener("visibilitychange",wake);
update();

const menu=document.querySelector(".menu");
menu.addEventListener("keydown",e=>{if(e.key==="Escape"){menu.open=false;menu.querySelector("summary").focus()}});
document.addEventListener("click",e=>{if(!menu.contains(e.target)||e.target.closest("a"))menu.open=false});

