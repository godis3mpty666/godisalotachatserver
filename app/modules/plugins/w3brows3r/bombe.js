/* Element "Bombe": fliegende Bombe fuer das Chatspiel Bombalot. Laeuft im Overlay und im Editor.
   Ereignisse (event_type "bomb"): start, throw, glow, boom, stop. Es wird nie eine Zeit uebertragen oder gezeigt. */
window.W3BOMB=(()=>{
const DEF={size:210,fontSize:54,textColor:'#ffffff',accent:'#ff3b1f',volume:60,hint:false,hintText:'!throw @name',boomText:'BOOM!'};
const S={};
const rnd=(a,b)=>a+Math.random()*(b-a),pick=a=>a[Math.floor(Math.random()*a.length)];
const clamp=(v,d,lo,hi)=>{v=Number(v);return Number.isFinite(v)?Math.max(lo,Math.min(hi,v)):d};
const hex=(v,d)=>/^#[0-9a-f]{6}$/i.test(v||'')?v:d;
function cfg(e){const c=Object.assign({},DEF,e&&e.bomb||{});c.size=clamp(c.size,210,40,900);c.fontSize=clamp(c.fontSize,54,10,300);c.volume=clamp(c.volume,60,0,100);c.textColor=hex(c.textColor,DEF.textColor);c.accent=hex(c.accent,DEF.accent);return c}
const SVG=`<svg viewBox="0 0 300 300"><defs><radialGradient id="w3bb" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#6b7280"/><stop offset=".35" stop-color="#262b36"/><stop offset="1" stop-color="#07090d"/></radialGradient><radialGradient id="w3bh" cx=".45" cy=".45" r=".7"><stop offset="0" stop-color="#ffd0a0"/><stop offset=".35" stop-color="#ff3b1f"/><stop offset="1" stop-color="#7a0500"/></radialGradient></defs><path d="M185 88Q205 35 250 52" fill="none" stroke="#c69c5d" stroke-width="10" stroke-linecap="round"/><g transform="translate(252 52)"><g class="w3b-spark"><path d="M0-36 8-10 34-14 13 4 26 28 0 14-26 28-13 4-34-14-8-10Z" fill="#ff9f1c"/><circle r="11" fill="#fff3b0"/></g></g><rect x="152" y="76" width="54" height="34" rx="7" transform="rotate(28 179 93)" fill="#3b4252"/><circle cx="135" cy="180" r="98" fill="url(#w3bb)"/><circle class="w3b-red" cx="135" cy="180" r="98" fill="url(#w3bh)"/><ellipse cx="100" cy="135" rx="26" ry="15" transform="rotate(-38 100 135)" fill="#fff" opacity=".45"/></svg>`;
/* Plattformsymbole (inline, damit das Overlay keine weiteren Dateien braucht) */
const ICONS={twitch:['#9146ff','M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z'],
 tiktok:['#000000','M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z'],
 youtube:['#ff0033','M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12z'],
 kick:['#53fc18','M1.333 0h8v5.333H12V2.667h2.667V0h8v8H20v2.667h-2.667v2.666H20V16h2.667v8h-8v-2.667H12v-2.666H9.333V24h-8Z','#000000']};
function named(node,name,platform){node.replaceChildren();const i=ICONS[platform];if(i){const s=document.createElement('span');s.className='w3b-ico';s.style.background=i[0];s.innerHTML=`<svg viewBox="0 0 24 24"><path fill="${i[2]||'#ffffff'}" d="${i[1]}"/></svg>`;node.append(s)}node.append(name)}
function css(){if(document.getElementById('w3bombCss'))return;const s=document.createElement('style');s.id='w3bombCss';s.textContent=`
.w3b-host{position:absolute;inset:0;pointer-events:none}.w3b-root{position:absolute;inset:0}
.w3b-bomb,.w3b-label,.w3b-boom{position:absolute;left:0;top:0;will-change:transform}
.w3b-bomb svg{display:block;width:100%;height:100%;overflow:visible}
.w3b-spark{animation:w3bSpark .28s linear infinite alternate}@keyframes w3bSpark{from{transform:rotate(-25deg) scale(.75)}to{transform:rotate(30deg) scale(1.2)}}
.w3b-red{opacity:0}.w3b-hot .w3b-red{opacity:var(--heat,0)}.w3b-hot svg{filter:drop-shadow(0 0 calc(var(--heat,0)*45px) var(--acc))}
.w3b-label{width:max-content;max-width:90%;text-align:center;font-family:'Segoe UI',sans-serif;font-weight:800;line-height:1.15;text-shadow:0 0 6px #000,0 3px 8px #000,0 0 3px #000;opacity:0;transition:opacity .18s}
.w3b-label b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:0 .2em}.w3b-label i{display:block;font-style:normal;font-size:.5em;opacity:.9}
.w3b-ico{display:inline-block;width:1.05em;height:1.05em;margin-right:.28em;padding:.17em;border-radius:.24em;vertical-align:-.2em;box-shadow:0 0 6px #0008}.w3b-ico svg{display:block;width:100%;height:100%}
.w3b-boom{text-align:center}.w3b-ring,.w3b-bit,.w3b-ball{position:absolute;left:0;top:0;border-radius:50%}
.w3b-word{position:absolute;transform:translate(-50%,-50%);font-family:'Segoe UI',sans-serif;font-weight:900;white-space:nowrap;color:#fff;text-shadow:0 0 10px #000,0 4px 12px #000,0 0 4px #000}`;document.head.appendChild(s)}
/* ---- Ton: erzeugt, keine Dateien noetig ---- */
let ac=null;
function noise(c,len){const b=c.createBuffer(1,c.sampleRate*len,c.sampleRate),d=b.getChannelData(0);for(let i=0;i<d.length;i++)d[i]=Math.random()*2-1;const s=c.createBufferSource();s.buffer=b;return s}
function sound(kind,vol){if(!vol)return;try{ac=ac||new AudioContext();if(ac.state==='suspended')ac.resume().catch(()=>{});
 const t=ac.currentTime,g=ac.createGain(),f=ac.createBiquadFilter(),v=vol/100;g.connect(ac.destination);f.connect(g);
 if(kind==='throw'){const len=rnd(.35,.7),n=noise(ac,len);f.type='bandpass';f.Q.value=1.4;f.frequency.setValueAtTime(rnd(250,500),t);f.frequency.exponentialRampToValueAtTime(rnd(1400,2600),t+len*.5);f.frequency.exponentialRampToValueAtTime(300,t+len);g.gain.setValueAtTime(.001,t);g.gain.exponentialRampToValueAtTime(v*.7,t+len*.4);g.gain.exponentialRampToValueAtTime(.001,t+len);n.connect(f);n.start(t)}
 else{const n=noise(ac,2.4),o=ac.createOscillator(),og=ac.createGain();f.type='lowpass';f.frequency.setValueAtTime(4500,t);f.frequency.exponentialRampToValueAtTime(90,t+1.9);g.gain.setValueAtTime(v,t);g.gain.exponentialRampToValueAtTime(.001,t+2.3);n.connect(f);n.start(t);o.frequency.setValueAtTime(130,t);o.frequency.exponentialRampToValueAtTime(28,t+.9);og.gain.setValueAtTime(v,t);og.gain.exponentialRampToValueAtTime(.001,t+1.2);o.connect(og);og.connect(ac.destination);o.start(t);o.stop(t+1.3)}
}catch(_){}}
/* ---- Zustand: ein Wurzelknoten je Element, ueberlebt den Neuaufbau der Seite ---- */
function mount(e,host){css();if(!host)return null;let s=S[e.id];
 if(!s){const root=document.createElement('div');root.className='w3b-root';root.innerHTML=`<div class="w3b-bomb" style="visibility:hidden">${SVG}</div><div class="w3b-label"><b></b><i></i></div>`;
  s=S[e.id]={root,bomb:root.firstChild,label:root.children[1],on:false,x:0,y:0,rot:0,scale:1,fly:null,hot:0,raf:0,timers:[]}}
 s.e=e;if(s.root.parentNode!==host)host.append(s.root);look(s);return s}
function look(s){const c=s.c=cfg(s.e);s.W=s.root.clientWidth||s.e.w;s.H=s.root.clientHeight||s.e.h;s.size=Math.min(c.size,s.W*.6,s.H*.6);
 s.bomb.style.width=s.bomb.style.height=s.size+'px';s.bomb.style.setProperty('--acc',c.accent);
 s.label.style.fontSize=c.fontSize+'px';s.label.style.color=c.textColor;const h=s.label.lastChild;h.textContent=c.hintText;h.style.display=c.hint?'':'none'}
function later(s,ms,fn){s.timers.push(setTimeout(fn,ms))}
function reset(s){s.timers.forEach(clearTimeout);s.timers=[];cancelAnimationFrame(s.raf);s.raf=0;s.on=false;s.fly=null;s.hot=0;s.bomb.style.visibility='hidden';s.bomb.classList.remove('w3b-hot');s.label.style.opacity=0;s.root.querySelectorAll('.w3b-boom').forEach(x=>x.remove());s.root.style.transform=''}
function spot(s){const mx=Math.min(s.W/2,Math.max(s.size*.6,s.c.fontSize*5)),top=Math.min(s.H/2,s.size*.6),bot=Math.max(top,s.H-s.size*.55-s.c.fontSize*(s.c.hint?2:1.4));let p,far=Math.hypot(s.W,s.H)*.28;
 for(let i=0;i<12;i++){p={x:rnd(mx,s.W-mx),y:rnd(top,bot)};if(!s.on||Math.hypot(p.x-s.x,p.y-s.y)>far)break}return p}
function edge(s){const z=s.size;return pick([()=>({x:-z,y:rnd(0,s.H)}),()=>({x:s.W+z,y:rnd(0,s.H)}),()=>({x:rnd(0,s.W),y:-z}),()=>({x:rnd(0,s.W),y:s.H+z})])()}
/* Jede Bahn beginnt und endet mit Abweichung 0, dazwischen ist alles Zufall. */
const PATHS={
 arc(s){const h=rnd(.2,.65)*s.H*pick([1,1,1,-1]);return t=>[0,-Math.sin(Math.PI*t)*h]},
 loop(s){const r=rnd(.12,.3)*s.H,k=pick([1,1,2]),d=pick([1,-1]);return t=>{const a=2*Math.PI*k*t;return[d*r*Math.sin(a),-r*(1-Math.cos(a))]}},
 zigzag(s){const a=rnd(.1,.25)*s.H,k=pick([3,4,5,6]);return t=>[0,Math.sin(Math.PI*k*t)*a]},
 bounce(s){const h=rnd(.3,.6)*s.H,k=pick([2,3,4]);return t=>[0,-Math.abs(Math.sin(Math.PI*k*t))*h*(1-t)]},
 detour(s){const a=rnd(-1,1)*s.W*.7,b=rnd(-1,1)*s.H*.8,c=rnd(-1,1)*s.W*.7,d=rnd(-1,1)*s.H*.8;return t=>{const u=3*(1-t)*(1-t)*t,v=3*(1-t)*t*t;return[u*a+v*c,u*b+v*d]}},
 spiral(s){const r=rnd(.15,.35)*s.H,k=pick([2,3]),d=pick([1,-1]);return t=>{const a=2*Math.PI*k*t,q=r*Math.sin(Math.PI*t);return[d*q*Math.cos(a),q*Math.sin(a)]}}};
const EASE=[t=>t,t=>t*t*(3-2*t),t=>1-Math.pow(1-t,2.4),t=>t*t*t*(t*(6*t-15)+10)];
function fly(s,name,platform){s.platform=platform;const from=s.on?{x:s.x,y:s.y}:edge(s);if(!s.on){s.x=from.x;s.y=from.y}const to=spot(s),kind=pick(Object.keys(PATHS));
 s.name=name;s.on=true;s.label.style.opacity=0;s.bomb.style.visibility='visible';
 s.fly={from,to,kind,off:PATHS[kind](s),ease:pick(EASE),t0:performance.now(),ms:rnd(750,1900),rot0:s.rot,spin:pick([-1,1])*rnd(180,1300),big:rnd(0,.7)};
 sound('throw',s.c.volume);if(!s.raf)s.raf=requestAnimationFrame(()=>frame(s))}
function land(s){s.fly=null;s.landed=performance.now();s.rot=s.rot%360;s.settle=s.rot;named(s.label.firstChild,s.name,s.platform);
 const half=s.label.offsetWidth/2,x=Math.max(half,Math.min(s.W-half,s.x));s.label.style.transform=`translate(${x}px,${s.y+s.size*.5}px) translateX(-50%)`;s.label.style.opacity=1}
function frame(s){if(!s.on){s.raf=0;return}const now=performance.now(),f=s.fly;let wob=0,sc=1;
 if(f){const t=Math.min(1,(now-f.t0)/f.ms),k=f.ease(t),[dx,dy]=f.off(t);s.x=f.from.x+(f.to.x-f.from.x)*k+dx;s.y=f.from.y+(f.to.y-f.from.y)*k+dy;s.rot=f.rot0+f.spin*k;sc=1+Math.sin(Math.PI*t)*f.big;if(t>=1)land(s)}
 else{const a=(now-s.landed)/1000;s.rot=s.settle*Math.max(0,1-a*4);wob=Math.sin(a*7)*4;sc=1+Math.exp(-a*5)*Math.sin(a*22)*.18}
 if(s.hot){/* Flackern mit Zufallstempo: verraet nicht, wann es knallt */if(now>s.hotNext){s.heatTo=s.heatTo>.5?rnd(.1,.4):rnd(.75,1);s.hotNext=now+rnd(120,420)}s.heat+=(s.heatTo-s.heat)*.16;s.bomb.style.setProperty('--heat',s.heat.toFixed(3))}
 s.bomb.style.transform=`translate(${s.x-s.size/2}px,${s.y-s.size/2}px) rotate(${s.rot+wob}deg) scale(${sc})`;s.raf=requestAnimationFrame(()=>frame(s))}
function glow(s){if(!s.on||s.hot)return;s.hot=1;s.heat=0;s.heatTo=1;s.hotNext=0;s.bomb.classList.add('w3b-hot')}
function boom(s,name,platform){if(!s.on){const p=spot(s);s.x=p.x;s.y=p.y}const x=Math.max(0,Math.min(s.W,s.x)),y=Math.max(0,Math.min(s.H,s.y));reset(s);sound('boom',s.c.volume);
 const b=document.createElement('div');b.className='w3b-boom';b.style.transform=`translate(${x}px,${y}px)`;s.root.append(b);const R=s.size*rnd(1.5,2.1);
 const add=(cls,d,bg)=>{const n=document.createElement('div');n.className=cls;n.style.cssText=`width:${d}px;height:${d}px;margin:${-d/2}px 0 0 ${-d/2}px;background:${bg}`;b.append(n);return n};
 const ring=add('w3b-ring',R*2,'transparent');ring.style.border='14px solid #fff3b0';ring.animate([{transform:'scale(.1)',opacity:1},{transform:'scale(1.7)',opacity:0}],{duration:800,easing:'ease-out',fill:'forwards'});
 for(let i=0;i<14;i++){const d=rnd(.5,1.1)*R,a=rnd(0,7),r=rnd(0,.75)*R;add('w3b-ball',d,`radial-gradient(circle,#fff3b0 0,#ff9f1c 35%,${s.c.accent} 65%,transparent 72%)`).animate([{transform:'scale(.1)',opacity:1},{transform:`translate(${Math.cos(a)*r}px,${Math.sin(a)*r}px) scale(1)`,opacity:.95,offset:.3},{transform:`translate(${Math.cos(a)*r*1.3}px,${Math.sin(a)*r*1.3-40}px) scale(.6)`,opacity:0}],{duration:rnd(800,1500),delay:rnd(0,160),easing:'ease-out',fill:'both'})}
 for(let i=0;i<46;i++){const a=rnd(0,7),r=rnd(1,3.6)*R;add('w3b-bit',rnd(8,26),pick(['#ff9f1c','#ffe066','#ff3b1f','#444b59','#fff'])).animate([{transform:'none',opacity:1},{transform:`translate(${Math.cos(a)*r}px,${Math.sin(a)*r+R*.6}px) scale(.2)`,opacity:0}],{duration:rnd(700,1900),easing:'cubic-bezier(.1,.7,.4,1)',fill:'forwards'})}
 const word=document.createElement('div');word.className='w3b-word';word.style.fontSize=s.c.fontSize*1.5+'px';word.style.color=s.c.textColor;const big=document.createElement('div');big.textContent=s.c.boomText;big.style.fontSize='1.7em';big.style.lineHeight='1';const who=document.createElement('div');named(who,name,platform);word.append(big,who);s.root.append(word);word.classList.add('w3b-boom');
 word.style.transform='none';const fit=Math.min(1,s.W*.94/word.offsetWidth),hw=word.offsetWidth*fit/2,hh=word.offsetHeight*fit/2,wx=Math.max(hw,Math.min(s.W-hw,x))-word.offsetWidth/2,wy=Math.max(hh,Math.min(s.H-hh,y))-word.offsetHeight/2,at=k=>`translate(${wx}px,${wy}px) scale(${k*fit})`;
 word.animate([{transform:at(.1),opacity:0},{transform:at(1.25),opacity:1,offset:.06},{transform:at(1),opacity:1,offset:.1},{transform:at(1),opacity:1,offset:.88},{transform:at(1.1),opacity:0}],{duration:5000,fill:'both'});
 s.root.animate(Array.from({length:12},(_,i)=>({transform:i===11?'none':`translate(${rnd(-24,24)*(1-i/11)}px,${rnd(-24,24)*(1-i/11)}px)`})),{duration:650});
 later(s,5100,()=>reset(s))}
function handle(s,phase,user,platform){if(phase==='start'){reset(s);fly(s,user,platform)}else if(phase==='throw')fly(s,user,platform);else if(phase==='glow')glow(s);else if(phase==='boom')boom(s,user,platform);else if(phase==='stop')reset(s)}
function demo(s){handle(s,'start','Anna','twitch');later(s,2900,()=>handle(s,'throw','MaxMuster','tiktok'));later(s,5600,()=>handle(s,'throw','Kiwi_22','kick'));later(s,6800,()=>glow(s));later(s,9800,()=>boom(s,'Kiwi_22','kick'))}
const hosts=(page,root)=>(page&&page.elements||[]).filter(e=>e.type==='bombe'&&!e.hidden).map(e=>[e,(root||document).querySelector(`[data-bomb="${CSS.escape(e.id)}"]`)]).filter(x=>x[1]);
const html=e=>`<div class="w3b-host" data-bomb="${String(e.id).replace(/[^\w-]/g,'')}"></div>`;
return{DEF,ICONS,cfg,css,html,state:S,mount:page=>hosts(page).map(([e,h])=>mount(e,h)),push:(page,d)=>{if(d.event_type==='bomb')hosts(page).forEach(([e,h])=>handle(mount(e,h),String(d.value||''),String(d.user||''),String(d.from||'')))},demo:e=>{const s=S[e.id];if(s)demo(s)},stop:e=>{const s=S[e.id];if(s)reset(s)},still:e=>{const s=S[e.id];if(!s||s.on||s.root.querySelector('.w3b-boom'))return;s.x=s.W/2;s.y=s.H/2;s.bomb.style.visibility='visible';s.bomb.style.transform=`translate(${s.x-s.size/2}px,${s.y-s.size/2}px)`;s.name='Name';s.platform='twitch';land(s)}};
})();
