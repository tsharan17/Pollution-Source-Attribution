// Port of the approved v7 canvas scene: isometric city blocks, roads,
// sensor links, travelling pulses, source plumes and atmospheric particles.
export function mountIsometricCity(canvas,options={}){
  if(!canvas)return()=>{};
  const ctx=canvas.getContext('2d',{alpha:true});
  const home=canvas.closest('#home');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const count=options.particleCount??(navigator.hardwareConcurrency<=4?34:60);
  const N=22, cells=[],nodes=[],edges=[],plumes=[],particles=[];
  const TEAL=[31,205,190], VIOLET=[132,100,255], BASE=[9,22,42];
  let width=0,height=0,dpr=1,backdrop=null,raf=0,started=performance.now(),seed=9,orb={x:0,y:0};
  function random(){seed=seed*16807%2147483647;return seed/2147483647}
  function mix(a,b,t){return a.map((v,i)=>v+(b[i]-v)*t)}
  function rgba(c,a=1){return `rgba(${c[0]|0},${c[1]|0},${c[2]|0},${a})`}
  for(let i=0;i<N;i++)for(let j=0;j<N;j++){
    const road=i%5===4||j%5===4, d=Math.hypot(i-N/2,j-N/2)/N;
    cells.push({i,j,h:road?0:(6+random()*random()*85)*(1.2-d*.8),w:.76+random()*.18});
  }
  cells.forEach(cell=>{if((cell.i===2&&cell.j===12)||(cell.i===15&&cell.j===8)){cell.h=88;cell.source=true}});
  for(let i=0;i<4;i++)for(let j=0;j<4;j++)nodes.push({a:4+5*i+.5,b:4+5*j+.5,i,j});
  nodes.forEach((node,k)=>{if(node.i<3)edges.push([k,k+4]);if(node.j<3)edges.push([k,k+1])});
  for(let i=0;i<count;i++){const d=random();particles.push({x:random(),y:random(),v:.02+d*.1,s:.5+d*2.2,a:.15+d*.5,d,ph:random()*6})}
  function iso(a,b,z=0){const s=Math.min(width*.78,height*1.75)/N*1.12;return[width*.5+(a-b)*s*.5,height*.14+(a+b)*s*.25-z*s*.02]}
  function polygon(g,points,fill,stroke){g.beginPath();points.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();g.fillStyle=fill;g.fill();if(stroke){g.strokeStyle=stroke;g.lineWidth=1;g.stroke()}}
  function buildCity(){
    backdrop=document.createElement('canvas');backdrop.width=width*dpr;backdrop.height=height*dpr;
    const g=backdrop.getContext('2d');g.setTransform(dpr,0,0,dpr,0,0);seed=9;
    const sky=g.createLinearGradient(0,0,0,height);sky.addColorStop(0,'#030811');sky.addColorStop(.55,'#071a2a');sky.addColorStop(1,'#040f19');g.fillStyle=sky;g.fillRect(0,0,width,height);
    [[.12,.4,TEAL],[.9,.4,VIOLET]].forEach(([x,y,color])=>{const glow=g.createRadialGradient(width*x,height*y,0,width*x,height*y,width*.5);glow.addColorStop(0,rgba(color,.28));glow.addColorStop(1,'transparent');g.fillStyle=glow;g.fillRect(0,0,width,height)});
    polygon(g,[iso(0,0),iso(N,0),iso(N,N),iso(0,N)],'rgba(6,14,28,.95)');
    for(let k=4;k<N;k+=5){[[iso(k+.5,0),iso(k+.5,N)],[iso(0,k+.5),iso(N,k+.5)]].forEach(path=>{const grad=g.createLinearGradient(path[0][0],0,path[1][0],0);grad.addColorStop(0,rgba(TEAL,.3));grad.addColorStop(1,rgba(VIOLET,.3));g.strokeStyle=grad;g.lineWidth=3;g.beginPath();g.moveTo(...path[0]);g.lineTo(...path[1]);g.stroke();g.lineWidth=1;g.strokeStyle='rgba(200,240,255,.25)';g.stroke()})}
    cells.slice().sort((a,b)=>(a.i+a.j)-(b.i+b.j)).forEach(cell=>{
      if(!cell.h)return;const w=cell.w,a=cell.i+(1-w)/2,b=cell.j+(1-w)/2,z=cell.h;
      const A=iso(a,b,z),B=iso(a+w,b,z),C=iso(a+w,b+w,z),D=iso(a,b+w,z),Bb=iso(a+w,b,0),Cb=iso(a+w,b+w,0),Db=iso(a,b+w,0);
      const tint=mix(TEAL,VIOLET,Math.max(0,Math.min(1,A[0]/width))),lit=Math.min(1,z/90);
      const left=g.createLinearGradient(0,D[1],0,Db[1]);left.addColorStop(0,rgba(mix(BASE,tint,.22+lit*.18)));left.addColorStop(1,rgba(mix(BASE,tint,.04)));
      const right=g.createLinearGradient(0,C[1],0,Cb[1]);right.addColorStop(0,rgba(mix(BASE,tint,.12+lit*.1)));right.addColorStop(1,rgba(BASE));
      polygon(g,[D,C,Cb,Db],left);polygon(g,[B,C,Cb,Bb],right);polygon(g,[A,B,C,D],rgba(mix(BASE,tint,.34+lit*.3)),rgba(tint,.55));
      const floors=Math.floor(z/8);for(let f=1;f<floors;f++)for(let u=.15;u<.9;u+=.25){if(random()<.62)continue;const p=random()<.5?iso(a+w,b+u*w,z*f/floors):iso(a+u*w,b+w,z*f/floors);g.fillStyle=random()<.6?`rgba(255,215,150,${.4+random()*.5})`:`rgba(150,245,255,${.4+random()*.5})`;g.fillRect(p[0]-1,p[1]-1,2,2.6)}
    });
  }
  function resize(){
    dpr=Math.min(devicePixelRatio||1,2);width=canvas.clientWidth;height=canvas.clientHeight;
    if(!width||!height)return;canvas.width=width*dpr;canvas.height=height*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);
    nodes.forEach(node=>{const p=iso(node.a,node.b);node.x=p[0];node.y=p[1]});
    cells.filter(cell=>cell.source).forEach(cell=>{const p=iso(cell.i+.5,cell.j+.5,cell.h);cell.sx=p[0];cell.sy=p[1]});
    const orbEl=home?.querySelector('.orb');if(orbEl){const o=orbEl.getBoundingClientRect(),r=home.getBoundingClientRect();orb={x:o.left-r.left+o.width/2,y:o.top-r.top+o.height/2}}
    buildCity();if(reduced){plumes.length=0;frame(0)}
  }
  function frame(t){
    ctx.clearRect(0,0,width,height);const intro=reduced?1:Math.min(1,(performance.now()-started)/3400),fade=(a,b)=>Math.max(0,Math.min(1,(intro-a)/(b-a)));
    ctx.globalAlpha=fade(.05,.45);ctx.drawImage(backdrop,0,0,width,height);ctx.globalAlpha=fade(.4,.8);
    ctx.lineWidth=1;ctx.strokeStyle='rgba(120,240,230,.2)';edges.forEach(([ia,ib])=>{const a=nodes[ia],b=nodes[ib];ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke()});
    edges.forEach(([ia,ib],k)=>{if(k%2)return;const a=nodes[ia],b=nodes[ib],u=(t/2600+k*.37)%1,x=a.x+(b.x-a.x)*u,y=a.y+(b.y-a.y)*u,glow=ctx.createRadialGradient(x,y,0,x,y,7);glow.addColorStop(0,'rgba(210,255,245,.95)');glow.addColorStop(1,'rgba(90,240,200,0)');ctx.fillStyle=glow;ctx.beginPath();ctx.arc(x,y,7,0,6.3);ctx.fill()});
    nodes.forEach((n,k)=>{const phase=(t/2000+k*.137)%1;ctx.strokeStyle=`rgba(120,255,225,${(1-phase)*.7})`;ctx.beginPath();ctx.arc(n.x,n.y,3+phase*16,0,6.3);ctx.stroke();ctx.fillStyle='#aaffee';ctx.beginPath();ctx.arc(n.x,n.y,3,0,6.3);ctx.fill()});
    if(home)[[2,3],[3,2],[3,3]].forEach(([row,col],k)=>{const n=nodes[row*4+col],mx=(n.x+orb.x)/2,my=Math.min(n.y,orb.y)-60;ctx.setLineDash([4,10]);ctx.lineDashOffset=-t/50;ctx.strokeStyle='rgba(90,255,200,.4)';ctx.beginPath();ctx.moveTo(n.x,n.y);ctx.quadraticCurveTo(mx,my,orb.x,orb.y);ctx.stroke();ctx.setLineDash([]);const u=(t/2200+k*.33)%1,x=(1-u)*(1-u)*n.x+2*(1-u)*u*mx+u*u*orb.x,y=(1-u)*(1-u)*n.y+2*(1-u)*u*my+u*u*orb.y;ctx.fillStyle='#eafff6';ctx.beginPath();ctx.arc(x,y,2.6,0,6.3);ctx.fill()});
    ctx.globalAlpha=fade(.3,.8);ctx.globalCompositeOperation='lighter';
    if(!reduced)cells.filter(cell=>cell.source).forEach((cell,k)=>{if(Math.random()<.45&&plumes.length<650)plumes.push({x:cell.sx,y:cell.sy,s:7,a:.7,k})});
    for(let i=plumes.length-1;i>=0;i--){const p=plumes[i];if(!reduced){p.x+=.55+Math.sin(t/900+p.y*.03)*.22;p.y-=.28;p.s+=.38;p.a-=.0042}if(p.a<=0){plumes.splice(i,1);continue}const color=p.k?'255,110,150':'160,110,255',fog=ctx.createRadialGradient(p.x,p.y,0,p.x,p.y,p.s);fog.addColorStop(0,`rgba(${color},${p.a*.26})`);fog.addColorStop(1,`rgba(${color},0)`);ctx.fillStyle=fog;ctx.beginPath();ctx.arc(p.x,p.y,p.s,0,6.3);ctx.fill()}
    ctx.globalCompositeOperation='source-over';ctx.globalAlpha=fade(.2,.7);
    particles.forEach(p=>{if(!reduced){p.x=(p.x+p.v/700)%1;p.y+=Math.sin(t/2500+p.ph)*.00008}const tw=.6+.4*Math.sin(t/900+p.ph*3);ctx.fillStyle=`rgba(150,255,220,${p.a*.3*tw})`;ctx.beginPath();ctx.arc(p.x*width,p.y*height,p.s*(p.d>.7?3:1.6),0,6.3);ctx.fill();ctx.fillStyle=`rgba(215,255,242,${p.a*tw})`;ctx.beginPath();ctx.arc(p.x*width,p.y*height,p.s*.6,0,6.3);ctx.fill()});
    ctx.globalAlpha=1;if(!reduced&&!document.hidden)raf=requestAnimationFrame(frame);
  }
  const onResize=()=>resize();
  const onVisibility=()=>{if(document.hidden){cancelAnimationFrame(raf);raf=0}else if(!reduced&&!raf)raf=requestAnimationFrame(frame)};
  window.addEventListener('resize',onResize);document.addEventListener('visibilitychange',onVisibility);resize();if(!reduced&&!document.hidden)raf=requestAnimationFrame(frame);
  return()=>{cancelAnimationFrame(raf);window.removeEventListener('resize',onResize);document.removeEventListener('visibilitychange',onVisibility)};
}
