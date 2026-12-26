/* "Leek & Destroy": Kampf zweier Leekmates im Element "Leekmates". Jedes Ereignis traegt den ganzen Stand:
   {phase:intro|pick|clash|finish|stop, seconds, sides:[{name,owner,platform,layers}x2], score, used, stats, turn, stat?, winner?, drawn?, allin, stake, prize?} */
window.W3ARENA=(()=>{
const {el,IMG,load,names,rnd,pick,lim,clearPets,audio}=W3MATE.kit;
const COLOR={power:'#ff5d4a',speed:'#ffd21f',brain:'#a47bff',stink:'#a8cc12',luck:'#2fc46b',tough:'#aeb9c6',charm:'#ff7eb0',guts:'#ff9d1c'};
const WORDS={power:['POW!','BAM!','WHACK!','KABOOM!'],speed:['ZOOM!','WHOOSH!','MEEP MEEP!'],brain:['E = mc²','√leek','42!','CHECKMATE!'],stink:['PFFFFT!','EWWW!','POOF!'],luck:['JACKPOT!','777','LUCKY!'],tough:['CLONK!','BONK!','DOINK!'],charm:['SMOOCH!','OOH LÀ LÀ!','MWAH!'],guts:['ROAAAR!','GRRRR!','COME ON!']};
const WIN={power:'{w} knocks {l} out!',speed:'{w} runs circles around {l}!',brain:'{w} outsmarts {l}!',stink:'{l} faints from the smell!',luck:'{w} got lucky, {l} got a coin on the head!',tough:'{l} bounces right off {w}!',charm:'{l} melts away!',guts:'{l} runs crying for mommy!'};
function css(){if(document.getElementById('w3arenaCss'))return;const s=document.createElement('style');s.id='w3arenaCss';s.textContent=`
.la{position:absolute;inset:0;overflow:hidden;opacity:0;transition:opacity .5s;font-family:'Segoe UI',sans-serif;color:#fff;font-weight:900}.la.on{opacity:1}
.la-bg{position:absolute;inset:0;border-radius:18px;background:radial-gradient(ellipse at 50% 0,#5b2b86cc,#1b0f33e6 65%);border:4px solid #8ddc4f;overflow:hidden}
.la-bg i{position:absolute;top:-10%;width:22%;height:125%;background:linear-gradient(#fff6,#fff0);clip-path:polygon(42% 0,58% 0,100% 100%,0 100%);transform-origin:50% 0;animation:laLight 3.4s ease-in-out infinite alternate}@keyframes laLight{from{transform:rotate(-13deg)}to{transform:rotate(13deg)}}
.la-floor{position:absolute;left:0;right:0;bottom:0;height:23%;background:linear-gradient(#e8c27d,#a87436);border-top:5px solid #4b2c0c}
.la-rope{position:absolute;left:0;right:0;height:7px;border-radius:4px;box-shadow:0 2px 3px #0006}
.la-post{position:absolute;bottom:14%;width:20px;height:56%;background:linear-gradient(90deg,#d8dee6,#76808c);border:3px solid #22303a;border-radius:6px}
.la-f{position:absolute;left:0;top:0;will-change:transform}.la-fig{position:absolute;inset:0;transform-origin:50% 95%;filter:drop-shadow(0 0 3px #7be03c) drop-shadow(0 6px 4px #0009)}.la-fig img{position:absolute;inset:0;width:100%;height:100%}
.la-sh{position:absolute;border-radius:50%;background:#0006}
.la-top{position:absolute;top:0;left:50%;transform:translateX(-50%);padding:.12em 1.1em .2em;border-radius:0 0 .7em .7em;background:#10200bf2;border:3px solid #8ddc4f;border-top:0;color:#c9ff9a;white-space:nowrap;letter-spacing:.05em}
.la-side{position:absolute;top:3%;display:flex;align-items:center;gap:.4em;padding:.18em .6em;border-radius:.5em;background:#0b1408d9;border:2px solid #fff4;white-space:nowrap}.la-side.r{flex-direction:row-reverse}
.la-side .n{max-width:9em;overflow:hidden;text-overflow:ellipsis}.la-side small{display:flex;gap:.3em;align-items:center;font-size:.62em;font-weight:600;color:#d5f5bd}.la-side .ic{width:1.2em;height:1.2em;padding:.16em;border-radius:.24em}.la-side svg{display:block;width:100%;height:100%}
.la-dot{width:.8em;height:.8em;border-radius:50%;border:3px solid #ffe14d;background:#0008}.la-dot.on{background:#ffe14d;box-shadow:0 0 12px #ffe14d}
.la-txt{position:absolute;left:0;top:0;white-space:nowrap;text-shadow:0 0 6px #000,0 4px 8px #000}
.la-low{position:absolute;left:50%;bottom:1.5%;transform:translateX(-50%);white-space:nowrap;padding:.15em .8em .2em;border-radius:.5em;background:#10200bf0;border:3px solid #ffe14d}
.la-pick{position:absolute;left:50%;top:18%;transform:translateX(-50%);text-align:center;padding:.4em .8em .5em;border-radius:.6em;background:#0b1408e8;border:3px solid #ffe14d;white-space:nowrap}
.la-pick div{display:grid;gap:.35em .8em;justify-content:center;margin-top:.3em}.la-pick span{display:flex;flex-direction:column;align-items:center;font-size:.72em}.la-pick span.no{opacity:.22;filter:grayscale(1)}.la-pick b{color:#ffe14d}
.la-pick em,.la-ico{display:block;background-position:50% 51.7%;background-size:215%;background-repeat:no-repeat;border-radius:50%}
.la-bit{position:absolute;left:0;top:0}.la-cloud{position:absolute;left:0;top:0}`;document.head.appendChild(s)}
function snd(a,k){const v=a.s.c.volume/100;if(!v)return;try{const ac=audio();if(ac.state!=='running'){ac.resume().catch(()=>{});return}const t=ac.currentTime+.01;
 const tone=(f,d,len,vol,type='square',to=0)=>{const o=ac.createOscillator(),g=ac.createGain();o.type=type;o.frequency.setValueAtTime(f,t+d);if(to)o.frequency.exponentialRampToValueAtTime(to,t+d+len);g.gain.setValueAtTime(vol*v,t+d);g.gain.exponentialRampToValueAtTime(.0008,t+d+len);o.connect(g);g.connect(ac.destination);o.start(t+d);o.stop(t+d+len+.02)};
 const hiss=(d,len,vol,f,type='bandpass')=>{const b=ac.createBuffer(1,Math.ceil(ac.sampleRate*len),ac.sampleRate),x=b.getChannelData(0);for(let i=0;i<x.length;i++)x[i]=(Math.random()*2-1)*(1-i/x.length);const n=ac.createBufferSource(),q=ac.createBiquadFilter(),g=ac.createGain();n.buffer=b;q.type=type;q.frequency.value=f;g.gain.value=vol*v;n.connect(q);q.connect(g);g.connect(ac.destination);n.start(t+d)};
 if(k==='bell')[0,.28,.56].forEach(d=>{tone(1320,d,.5,.16,'triangle');tone(1980,d,.35,.07,'triangle')});
 else if(k==='win'){[523,659,784,1047,784,1047].forEach((f,i)=>tone(f,i*.13,.3,.13));hiss(0,2.6,.3,1300)}
 else if(k==='tick')tone(900,0,.06,.1);else if(k==='ko'){tone(500,0,.7,.18,'sawtooth',70);hiss(.55,.3,.5,180,'lowpass')}
 else if(k==='power')for(let i=0;i<8;i++)hiss(i*.36+rnd(0,.12),.16,.6,rnd(150,420),'lowpass');
 else if(k==='speed')for(let i=0;i<4;i++)tone(220,i*.75,.6,.08,'sawtooth',1300);
 else if(k==='brain')for(let i=0;i<12;i++)tone(pick([523,587,659,784,880,988]),i*.25,.12,.1,'sine');
 else if(k==='stink'){tone(95,0,1.1,.2,'sawtooth',55);tone(120,1.4,.8,.2,'sawtooth',60)}
 else if(k==='luck')for(let i=0;i<14;i++)tone(900+i*60,i*.2,.08,.09,'triangle');
 else if(k==='tough')[.5,1.4,2.3].forEach(d=>{tone(1480,d,.6,.13,'triangle');hiss(d,.14,.5,300,'lowpass')});
 else if(k==='charm')[659,784,988,1175,988,1319].forEach((f,i)=>tone(f,i*.42,.4,.1,'sine'));
 else if(k==='guts'){tone(130,.4,1.3,.22,'sawtooth',60);hiss(.4,1.3,.35,500);tone(150,2,1.1,.22,'sawtooth',55)}}catch(_){}}
const A={};
const bg=(n,name)=>{n.style.backgroundImage=`url("${IMG(name)}")`;return n};
function build(s,d){const W=s.W,H=s.H,root=el('la'),a=A[s.e.id]={s,root,W,H,k:lim(H/440,.3,2.2),f:[],timers:[],raf:0,key:key(d)};
 root.innerHTML='<div class="la-bg"><i style="left:12%"></i><i style="left:39%;animation-delay:-1.7s"></i><i style="left:66%;animation-delay:-.8s"></i><div class="la-floor"></div></div>';const b=root.firstChild;
 [['#e8313a',.42],['#fff',.54],['#2f8cff',.66]].forEach(([c,y])=>{const r=el('la-rope');r.style.background=c;r.style.top=y*100+'%';b.append(r)});for(const x of[2,97]){const p=el('la-post');p.style.left=`calc(${x}% - 10px)`;b.append(p)}
 a.fx=el('la-fx');a.fx.style.cssText='position:absolute;inset:0';a.top=el('la-top');a.top.textContent=d.allin?'💀 ALL IN 💀':'LEEK & DESTROY';a.top.style.fontSize=27*a.k+'px';if(d.allin)a.top.style.color='#ff8a7a';
 const h=H*.72,w=h*.8;a.fh=h;a.fw=w;a.base=H*.945-h*.96;
 d.sides.forEach((p,i)=>{const n=el('la-f'),fig=el('la-fig'),sh=el('la-sh');n.style.width=w+'px';n.style.height=h+'px';sh.style.cssText=`width:${w*.55}px;height:${h*.05}px;left:${w*.225}px;top:${h*.94}px`;n.append(sh,fig);root.append(n);
  const t=el('la-side'+(i?' r':''));t.style[i?'right':'left']='1.2%';t.style.fontSize=25*a.k+'px';const box=el(''),nm=el('n');nm.textContent=p.name;const sm=el('','small'),ic=window.W3BOMB&&W3BOMB.ICONS[p.platform];if(ic){const x=el('ic','span');x.style.background=ic[0];x.innerHTML=`<svg viewBox="0 0 24 24"><path fill="${ic[2]||'#fff'}" d="${ic[1]}"/></svg>`;sm.append(x)}sm.append(p.owner);box.append(nm,sm);const dots=[el('la-dot'),el('la-dot')];t.append(box,...dots);root.append(t);
  a.f.push({n,fig,sh,p,dots,face:'',home:W*(i?.76:.24),side:i,m:{x:i?W+w:-w,y:0,r:0,sx:1,sy:1,o:1}});face(a,i,'normal')});
 root.append(a.fx,a.top);s.root.append(root);requestAnimationFrame(()=>root.classList.add('on'));return a}
const key=d=>d.sides.map(p=>p.owner+p.platform+p.name).join('|');
function face(a,i,mode){const f=a.f[i];if(f.face===mode)return;f.face=mode;let l=names(f.p,mode==='happy');if(mode==='ko')l=l.map(n=>n.startsWith('eyes-')?'eyes-mood_ko':n.startsWith('mouth-')?'mouth-mood_sad':n);if(mode==='mad')l=l.map(n=>n.startsWith('eyes-')?'eyes-angry':n.startsWith('mouth-')?'mouth-mood_angry':n.startsWith('arms-')?n.replace('-down-','-up-'):n);if(mode==='sad')l=l.map(n=>n.startsWith('eyes-')?'eyes-mood_cry':n.startsWith('mouth-')?'mouth-mood_wail':n);
 f.fig.replaceChildren(...l.map(n=>{const x=el('','img');x.src=IMG(n);return x}))}
function wipe(a){a.timers.forEach(clearTimeout);a.timers=[];cancelAnimationFrame(a.raf);a.raf=0;a.fx.replaceChildren()}
const later=(a,ms,f)=>{if(ms>-250)a.timers.push(setTimeout(f,Math.max(0,ms)))};
function score(a,sc){a.f.forEach((f,i)=>f.dots.forEach((x,k)=>x.classList.toggle('on',k<sc[i])))}
function text(a,t,x,y,size,color='#ffe14d',ms=1500,rot=0){const n=el('la-txt');n.textContent=t;n.style.fontSize=size*a.k+'px';n.style.color=color;a.fx.append(n);const w=n.offsetWidth,h=n.offsetHeight;x=lim(x-w/2,6,Math.max(6,a.W-w-6));y=lim(y-h/2,4,a.H-h);const T=(s,o=0)=>`translate(${x}px,${y+o}px) rotate(${rot}deg) scale(${s})`;n.animate([{transform:T(.2),opacity:0},{transform:T(1.2),opacity:1,offset:.14},{transform:T(1),opacity:1,offset:.24},{transform:T(1),opacity:1,offset:.82},{transform:T(1.05,-24),opacity:0}],{duration:ms,fill:'forwards'}).onfinish=()=>n.remove();return n}
function low(a,t,color='#fff'){a.low&&a.low.remove();const n=a.low=el('la-low');n.textContent=t;n.style.fontSize=28*a.k+'px';n.style.color=color;a.fx.append(n);const m=a.W*.96;if(n.offsetWidth>m)n.style.fontSize=28*a.k*m/n.offsetWidth+'px'}
function icon(a,stat,px){const n=bg(el('la-ico'),'icon-'+stat);n.style.width=n.style.height=px+'px';return n}
/* Teilchen von a nach b */
function bits(a,n,o){for(let i=0;i<n;i++){const b=el('la-bit'),r=rnd(o.r[0],o.r[1])*a.k;b.style.cssText=`width:${r}px;height:${r*(o.tall||1)}px;border-radius:${o.round===0?2:50}%;background:${pick(o.c)};opacity:0;${o.css||''}`;if(o.t){b.textContent=pick(o.t);b.style.width=b.style.height='auto';b.style.background='none';b.style.fontSize=r+'px';b.style.color=pick(o.c);b.style.textShadow='0 0 5px #000'}a.fx.append(b);const x0=o.x+rnd(-1,1)*(o.sx||0),y0=o.y+rnd(-1,1)*(o.sy||0),x1=(o.x1??x0)+rnd(-1,1)*(o.ex||0),y1=(o.y1??y0)+rnd(-1,1)*(o.ey||0);
  b.animate([{transform:`translate(${x0}px,${y0}px) scale(.4)`,opacity:1},{transform:`translate(${(x0+x1)/2}px,${(y0+y1)/2-(o.arc||0)}px) scale(1) rotate(${rnd(-200,200)}deg)`,opacity:1,offset:.55},{transform:`translate(${x1}px,${y1}px) scale(${o.end||.7}) rotate(${rnd(-400,400)}deg)`,opacity:0}],{duration:rnd(o.ms[0],o.ms[1]),delay:rnd(0,o.over||0),easing:o.ease||'ease-out'}).onfinish=()=>b.remove()}}
/* Bewegung im Kampf: u laeuft 0..1 ueber die Aktion; w = Sieger, l = Verlierer; d = Richtung zum Gegner */
const MOVE={
 power:(a,w,l,u,t)=>{const c=a.W/2,j=Math.sin(t*31),k=Math.cos(t*27),q=Math.min(1,u*5);for(const[f,s]of[[w,1],[l,-1]]){const off=f.side?1:-1;f.m.x=f.home+(c+off*a.fw*.24-f.home)*q+(u>.2?j*s*a.fw*.2:0);f.m.y=u>.2?Math.abs(k)*a.fh*.14:0;f.m.r=u>.2?k*s*24:off*-14}},
 speed:(a,w,l,u,t)=>{const span=a.W*.42;w.m.x=a.W/2+Math.sin(u*Math.PI*8+(w.side?1.57:-1.57))*span;w.m.y=Math.abs(Math.sin(t*22))*a.fh*.06;w.m.r=Math.cos(u*Math.PI*8+(w.side?1.57:-1.57))*22;l.m.x=l.home+Math.sin(t*5)*a.fw*.1;l.m.r=Math.sin(t*9)*10;l.m.sx=Math.cos(t*8)},
 brain:(a,w,l,u,t)=>{w.m.y=Math.sin(u*Math.PI)*a.fh*.16;w.m.r=Math.sin(t*2)*3;l.m.r=Math.sin(t*24)*6*u;l.m.sy=1-.22*u;l.m.sx=1+.14*u},
 stink:(a,w,l,u,t)=>{const d=w.side?-1:1;w.m.sx=1+Math.sin(t*9)*.06;w.m.r=-d*8;l.m.x=l.home+d*u*a.fw*.22;l.m.r=Math.sin(t*7)*14*u},
 luck:(a,w,l,u,t)=>{for(const f of[w,l]){f.m.y=Math.abs(Math.sin(t*5+f.side))*a.fh*.05;f.m.r=Math.sin(t*5+f.side)*5}},
 tough:(a,w,l,u,t)=>{const p=(u*3.2)%1,go=u<.94?Math.sin(Math.min(1,p*1.25)*Math.PI):0,d=l.side?-1:1;l.m.x=l.home+d*go*Math.max(0,Math.abs(w.home-l.home)-a.fw*.52);l.m.r=d*go*26;w.m.x=w.home;w.m.sx=1+(go>.93?.08:0)},
 charm:(a,w,l,u,t)=>{w.m.r=Math.sin(t*4)*11;w.m.y=Math.abs(Math.sin(t*4))*a.fh*.05;l.m.sy=1-.5*u;l.m.sx=1+.3*u;l.m.r=Math.sin(t*6)*5},
 guts:(a,w,l,u,t)=>{const r=Math.max(0,Math.sin(u*Math.PI*2.5));w.m.sx=w.m.sy=1+r*.35;w.m.r=Math.sin(t*40)*r*3;const d=l.side?1:-1;l.m.x=l.home+d*u*a.fw*.28+Math.sin(t*46)*5*a.k;l.m.sy=1-.18*u}};
function effects(a,stat,w,l){const y=a.base+a.fh*.45,X=f=>f.home,at=(ms,f)=>later(a,a.t0+1300+ms-performance.now(),f),c=COLOR[stat];
 const words=(n,x)=>{for(let i=0;i<n;i++)at(350+i*3000/n,()=>text(a,pick(WORDS[stat]),x()+rnd(-90,90)*a.k,a.H*rnd(.24,.5),rnd(38,58),pick(['#ffe14d','#fff',c]),950,rnd(-14,14)))};
 if(stat==='power'){for(let i=0;i<9;i++)at(500+i*310,()=>bits(a,9,{x:a.W/2,y,sx:a.fw*.35,sy:a.fh*.2,ex:a.fw*.8,ey:a.fh*.45,r:[60,150],c:['#f3ead6','#d9ccb0','#fff'],ms:[500,900],css:'border:3px solid #0004;',end:1.4}));words(6,()=>a.W/2)}
 else if(stat==='speed'){for(let i=0;i<16;i++)at(i*200,()=>bits(a,4,{x:w.m.x,y:a.base+a.fh*.9,ex:a.fw*.5,ey:18,r:[12,30],c:['#fff','#e8c27d','#ffd21f'],ms:[300,600]}));words(4,()=>a.W/2)}
 else if(stat==='brain'){at(200,()=>bits(a,34,{x:X(w),y:a.base+a.fh*.2,sx:a.fw*.3,sy:20,x1:X(l),y1:a.base+a.fh*.3,ex:a.fw*.3,ey:a.fh*.2,arc:a.H*.16,r:[36,64],c:['#fff','#d9c5ff','#ffe14d'],t:['π','√x','∑','x²','42','∞','f(x)','∫','?!'],ms:[900,1500],over:2400}));at(1500,()=>bits(a,16,{x:X(l),y:a.base+a.fh*.08,sx:20,y1:-20,ex:60,r:[20,46],c:['#8d939c','#bfc5cd'],ms:[800,1500],over:1500}));words(3,()=>X(w))}
 else if(stat==='stink'){at(200,()=>bits(a,60,{x:X(w),y:a.base+a.fh*.6,sx:20,sy:20,x1:X(l),y1:y,ex:a.fw*.5,ey:a.fh*.35,arc:30,r:[34,90],c:['#a8cc12aa','#c2d94aaa','#7f9a10aa'],ms:[1200,2200],over:2000,end:1.7}));words(4,()=>a.W/2)}
 else if(stat==='luck'){const coin=el('la-bit');const r=a.H*.27;coin.style.cssText=`width:${r}px;height:${r}px`;bg(coin,'icon-luck');coin.style.backgroundPosition='50% 51.7%';coin.style.backgroundSize='215%';a.fx.append(coin);coin.animate([{transform:`translate(${a.W/2-r/2}px,${a.H*.55}px) rotateY(0)`},{transform:`translate(${a.W/2-r/2}px,${a.H*.16}px) rotateY(1800deg)`,offset:.6,easing:'ease-in'},{transform:`translate(${X(l)-r/2}px,${a.base-r*.1}px) rotateY(2520deg)`}],{duration:3000,delay:lim(a.t0+1300-performance.now(),0,1300),easing:'ease-out',fill:'both'}).onfinish=()=>coin.remove();at(3000,()=>bits(a,26,{x:X(l),y:a.base+a.fh*.1,ex:a.fw*.7,ey:a.fh*.4,r:[14,30],c:['#ffd23f','#fff6c9'],ms:[500,900]}));words(3,()=>a.W/2)}
 else if(stat==='tough'){[.5,1.55,2.65].forEach(s=>at(s*1000,()=>{bits(a,12,{x:X(w)+(w.side?-1:1)*a.fw*.3,y,ex:a.fw*.5,ey:a.fh*.3,r:[12,30],c:['#ffe14d','#fff','#ff9d1c'],ms:[300,600]});text(a,pick(WORDS.tough),X(w)+(w.side?-1:1)*a.fw*.4,a.H*.3,50,'#ffe14d',800,rnd(-14,14))}))}
 else if(stat==='charm'){at(100,()=>bits(a,46,{x:X(w),y:a.base+a.fh*.4,sx:a.fw*.2,sy:30,x1:X(l),y1:y,ex:a.fw*.4,ey:a.fh*.35,arc:a.H*.14,r:[44,90],c:['#ff3f62','#ff7eb0','#ffb3d1'],t:['♥'],ms:[1000,1700],over:2100}));words(3,()=>X(w))}
 else{[0,1300,2550].forEach(ms=>at(ms+200,()=>{bits(a,16,{x:X(w),y:a.base+a.fh*.5,x1:X(l),y1:y,ex:a.fw*.3,ey:a.fh*.4,r:[16,46],c:['#ff5a1c','#ffb52e','#ffe14d'],ms:[500,900],over:300});text(a,pick(WORDS.guts),X(w),a.H*.24,54,'#ffb52e',1000,rnd(-10,10))}))}
 snd(a,stat)}
function show(a,d){const f=a.f[d.turn],box=el('la-pick');box.style.fontSize=26*a.k+'px';const t=el('');t.style.display='block';const who=el('','b');who.textContent=f.p.owner;const sec=el('','i');sec.style.fontStyle='normal';t.append(who,', choose your weapon! ',sec);const g=el('');g.style.gridTemplateColumns='repeat(4,auto)';for(const s of d.stats){const x=el(d.used.includes(s)?'no':'','span'),i=bg(el('','em'),'icon-'+s);i.style.width=i.style.height=a.H*.135+'px';x.append(i,'!'+s);g.append(x)}box.append(t,g);a.fx.append(box);box.animate([{transform:'translateX(-50%) scale(.6)',opacity:0},{transform:'translateX(-50%)',opacity:1}],250);
 const tick=()=>{const left=Math.max(0,Math.ceil((a.end-performance.now())/1000));sec.textContent=left+'s';sec.style.color=left<6?'#ff6b5e':'#fff';if(left&&left<6)snd(a,'tick');if(left)later(a,1000,tick)};tick()}
function step(s,d,age=0){css();if(!s)return;let a=A[s.e.id];
 if(d.phase==='stop'){if(a)end(a);return}if(a&&(a.key!==key(d)||a.W!==s.W||a.H!==s.H)){wipe(a);a.root.remove();a=null}
 load(d.sides.flatMap(p=>[...names(p),...names(p,true)]).concat(d.stats.map(x=>'icon-'+x),['eyes-angry','mouth-mood_angry','eyes-mood_ko','mouth-mood_sad','eyes-mood_cry','mouth-mood_wail'].map(String)));
 clearPets(s);if(!a)a=build(s,d);wipe(a);a.low=null;a.d=d;a.t0=performance.now()-age*1000;a.end=a.t0+d.seconds*1000;
 const at=(ms,f)=>later(a,a.t0+ms-performance.now(),f),W=a.W,H=a.H,[p,q]=d.sides,won=d.score.slice();if(d.phase==='clash')won[d.winner]--;score(a,won);a.f.forEach((f,i)=>{if(d.phase!=='intro')f.m={x:f.home,y:0,r:0,sx:1,sy:1,o:1};face(a,i,d.phase==='pick'?(i===d.turn?'mad':'normal'):'normal')});
 if(d.phase==='intro'){low(a,d.allin?'The winner takes the loser\'s leek!':d.stake?`${d.stake*2} Lauchtaler for the winner!`:'May the best leek win!','#ffe14d');at(1700,()=>{text(a,'VS',W/2,H*.48,150,'#ff5d4a',2300);snd(a,'bell');face(a,0,'mad');face(a,1,'mad')});at(4300,()=>text(a,'FIGHT!',W/2,H*.48,120,'#ffe14d',1600))}
 else if(d.phase==='pick'){show(a,d);low(a,`Round ${d.used.length+1}`,'#c9ff9a')}
 else if(d.phase==='clash'){const w=a.f[d.winner],l=a.f[1-d.winner];a.w=w;a.l=l;const box=el('la-pick'),i=icon(a,d.stat,H*.3);box.style.fontSize=46*a.k+'px';i.style.margin='0 auto';const t=el('','b');t.textContent=d.stat.toUpperCase();box.append(i,t);if(d.drawn){const x=el('');x.style.cssText='display:block;font-size:.55em;margin:0';x.textContent='Final round: picked at random!';box.append(x)}
  if(age<1.2){a.fx.append(box);at(1300,()=>box.remove())}at(300,()=>{face(a,0,'mad');face(a,1,'mad')});if(age<1.5)effects(a,d.stat,w,l);
  at(4900,()=>{score(a,d.score);face(a,d.winner,'happy');face(a,1-d.winner,d.stat==='guts'||d.stat==='charm'?'sad':'ko');snd(a,'ko');low(a,WIN[d.stat].replace('{w}',w.p.name).replace('{l}',l.p.name),COLOR[d.stat]);text(a,`${d.score[0]} : ${d.score[1]}`,W/2,H*.42,110,'#fff',2300)})}
 else{const w=a.f[d.winner],l=a.f[1-d.winner];a.w=w;a.l=l;face(a,d.winner,'happy');face(a,1-d.winner,'sad');text(a,'WINNER!',W/2,H*.27,96,'#ffe14d',Math.max(900,(d.seconds-1.5-age)*1000));low(a,d.allin?`${w.p.name} takes ${l.p.name} home!`:`${w.p.owner} wins${d.prize?` ${d.prize} Lauchtaler`:''}!`,'#ffe14d');snd(a,'win');
  const cup=bg(el('la-bit'),'item-trophy'),z=H*.38;cup.style.cssText+=`;width:${z}px;height:${z}px;background-position:50% 52%;background-size:190%;background-repeat:no-repeat`;a.fx.append(cup);cup.animate([{transform:`translate(${W/2-z/2}px,${-z}px)`},{transform:`translate(${W/2-z/2}px,${H*.4}px)`}],{duration:900,easing:'cubic-bezier(.3,1.6,.6,1)',fill:'both'});
  for(let k=0;k<5;k++)at(k*1500,()=>bits(a,34,{x:W/2,y:-10,sx:W/2,y1:H,ex:60,r:[8,14],tall:1.6,round:0,c:['#ff4d5e','#ffd23f','#3aa0ff','#8ddc4f','#ff6fc4'],ms:[1500,3000],over:900,end:1,ease:'linear'}));at((d.seconds-.7)*1000,()=>end(a))}
 a.raf=requestAnimationFrame(()=>frame(a));later(a,(d.seconds+20-age)*1000,()=>end(a))/* Server weg: nicht ewig stehen bleiben */}
function frame(a){const now=performance.now(),t=now/1000,e=(now-a.t0)/1000,d=a.d;
 for(const f of a.f){const m=f.m,dir=f.side?-1:1;m.y=0;m.r=0;m.sx=m.sy=m.o=1;
  if(d.phase==='intro'){const q=lim(e/1.7,0,1);m.x=(f.side?a.W+a.fw:-a.fw)+(f.home-(f.side?a.W+a.fw:-a.fw))*q;if(q<1){m.y=Math.abs(Math.sin(t*11))*a.fh*.06;m.r=dir*6+Math.sin(t*11)*5}}else m.x=f.home;
  if(m.r===0){m.sy=1+Math.sin(t*4+f.side*2)*.014;m.r=Math.sin(t*2+f.side)*1.6;if(d.phase==='pick'&&f.side===d.turn)m.y=Math.abs(Math.sin(t*5))*a.fh*.05}}
 if(d.phase==='clash'&&e>1.3){const w=a.w,l=a.l,out=l.side?1:-1;if(e<4.9)MOVE[d.stat](a,w,l,lim((e-1.3)/3.6,0,1),t);
  else{const q=lim((e-4.9)/.8,0,1);w.m.y=Math.abs(Math.sin(t*7))*a.fh*.12;w.m.r=Math.sin(t*7)*7;if(d.stat==='guts'){l.m.x=l.home+out*q*a.W*.17;l.m.y=Math.abs(Math.sin(t*20))*a.fh*.05;l.m.r=out*12}else if(d.stat==='charm'){l.m.sy=.42;l.m.sx=1.35}else{l.m.x=l.home+out*q*a.W*.06;l.m.y=Math.sin(q*Math.PI)*a.fh*.35;l.m.r=out*q*(q<1?450*q:0)+(q>=1?out*82:0);if(q>=1)l.m.y=a.fw*.24}}}
 else if(d.phase==='finish'){a.w.m.y=Math.abs(Math.sin(t*6))*a.fh*.14;a.w.m.r=Math.sin(t*6)*8;a.l.m.sy=.86+Math.sin(t*9)*.03;if(d.allin){const q=lim((e-3)/3,0,1);a.l.m.x=a.l.home+(a.w.home+(a.w.side?-1:1)*a.fw*.6-a.l.home)*q}}
 for(const f of a.f){const m=f.m;f.n.style.transform=`translate(${m.x-a.fw/2}px,${a.base}px)`;f.fig.style.transform=`translateY(${-m.y}px) rotate(${m.r}deg) scale(${m.sx},${m.sy})`;f.sh.style.transform=`scale(${lim(1-m.y/a.fh,.4,1)})`}
 a.raf=requestAnimationFrame(()=>frame(a))}
function end(a){a.timers.forEach(clearTimeout);a.timers=[];a.root.classList.remove('on');setTimeout(()=>{cancelAnimationFrame(a.raf);a.root.remove();if(A[a.s.e.id]===a)delete A[a.s.e.id]},600)}
return{step,state:A};
})();
