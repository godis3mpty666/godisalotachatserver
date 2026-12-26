/* Element "Leek Run": Lauchrennen fuer das Chatspiel leekrun. Spielt das vom Server vorgerechnete Rennen ab.
   Ereignisse (event_type "leekrun"): open, join, go, result, stop. */
window.W3LEEK=(()=>{
const DEF={volume:55,trackOpacity:92,nameSize:26,crowd:true};
const S={};
const rnd=(a,b)=>a+Math.random()*(b-a),pick=a=>a[Math.floor(Math.random()*a.length)],lim=(v,a,b)=>Math.max(a,Math.min(b,v));
const num=(v,d,a,b)=>{v=Number(v);return Number.isFinite(v)?lim(v,a,b):d};
function cfg(e){const c=Object.assign({},DEF,e&&e.leekrun||{});c.volume=num(c.volume,55,0,100);c.trackOpacity=num(c.trackOpacity,92,0,100);c.nameSize=num(c.nameSize,26,10,60);return c}
const IMG=n=>'../static/img/leek-'+n+(n==='rock'?'.gif':'.png');
const COLORS=['#ff4d5e','#3aa0ff','#ffd23f','#b06bff','#ff8c2e','#2ee6c5','#ff6fc4','#9be22d','#f4f4f4','#c9803f','#6f7dff','#e0405a'];
/* ---- Hindernisse, selbst gezeichnet (100 x 100) ---- */
const O=(s)=>`<svg viewBox="0 0 100 100" stroke="#1d2a16" stroke-width="3" stroke-linejoin="round" stroke-linecap="round">${s}</svg>`;
const ART={
 banana:O('<path d="M50 30 Q46 48 20 82 Q40 84 50 62 Q58 86 82 84 Q58 50 54 30Z" fill="#ffe135"/><path d="M50 62 Q50 80 46 92 Q60 86 58 62" fill="#fff3a0"/><rect x="47" y="20" width="9" height="13" rx="3" fill="#8a6a1c"/>'),
 cow:O('<path d="M30 74v20M42 74v20M66 74v20M78 74v20" stroke-width="7"/><ellipse cx="55" cy="58" rx="33" ry="22" fill="#fff"/><path d="M48 40q14-6 18 6t-14 10-4-16ZM74 58q10-4 10 8t-12 6Z" fill="#222"/><ellipse cx="56" cy="80" rx="8" ry="5" fill="#ff9fb0"/><path d="M86 48q10 6 6 20" fill="none"/><path d="M12 26l-6-8M36 24l6-8" stroke-width="5" stroke="#c9b06b"/><ellipse cx="24" cy="38" rx="16" ry="17" fill="#fff"/><ellipse cx="22" cy="50" rx="13" ry="9" fill="#ff9fb0"/><circle cx="18" cy="34" r="3" fill="#111"/><circle cx="30" cy="34" r="3" fill="#111"/><circle cx="18" cy="50" r="1.5"/><circle cx="27" cy="50" r="1.5"/>'),
 piano:O('<path d="M10 40 Q14 14 48 18 Q62 20 66 34 Q90 34 90 54 V66 H10Z" fill="#23232b"/><path d="M10 58h80v10H10Z" fill="#fff"/><path d="M20 58v6M28 58v6M40 58v6M48 58v6M56 58v6M68 58v6M76 58v6" stroke-width="4"/><path d="M18 68v26M82 68v26M50 68v26" stroke-width="6"/><path d="M22 34 Q30 24 46 28" stroke="#fff" fill="none" opacity=".5"/>'),
 toilet:O('<rect x="54" y="10" width="34" height="38" rx="4" fill="#f4fbff"/><path d="M16 46h66q2 24-18 30l4 18H34l2-18Q14 68 16 46Z" fill="#fff"/><ellipse cx="48" cy="46" rx="33" ry="8" fill="#dff1fa"/><ellipse cx="46" cy="46" rx="22" ry="4.5" fill="#6cc4ee"/><path d="M62 20h9" stroke-width="5" stroke="#98a9b3"/>'),
 duck:O('<path d="M12 62 Q10 92 52 92 Q92 92 92 56 Q82 66 66 58 Q30 48 12 62Z" fill="#ffd21f"/><circle cx="36" cy="36" r="23" fill="#ffd21f"/><path d="M15 36 Q0 38 4 46 Q14 50 22 44Z" fill="#ff8a1c"/><circle cx="30" cy="31" r="4" fill="#111"/><path d="M52 68q14 14 28 0" fill="none"/>'),
 pot:O('<path d="M14 44h72l-6 42q-1 6-8 6H28q-7 0-8-6Z" fill="#8d99a6"/><path d="M4 50h12M84 50h12" stroke-width="8"/><ellipse cx="50" cy="44" rx="36" ry="9" fill="#7cb83f"/><circle cx="36" cy="43" r="5" fill="#ff9236"/><circle cx="60" cy="45" r="5" fill="#eaf7c9"/><path d="M34 30q-6-8 0-14t0-12M52 28q-6-8 0-14t0-12M70 30q-6-8 0-14t0-12" fill="none" stroke="#fff" opacity=".8"/>'),
 anvil:O('<path d="M6 34h22v-8h62v14q-22 2-26 20l12 22H26l12-22Q34 48 6 40Z" fill="#59616d"/><path d="M34 32h50" stroke="#aab4c0"/><text x="51" y="78" font-size="17" font-family="sans-serif" font-weight="900" fill="#fff" stroke="none" text-anchor="middle">1t</text>'),
 chicken:O('<path d="M42 82v12M58 82v12" stroke="#ff9a1c" stroke-width="5"/><path d="M26 44 Q20 84 52 86 Q92 84 88 38 Q72 56 48 48Z" fill="#fff"/><circle cx="34" cy="34" r="17" fill="#fff"/><path d="M26 18q2-10 8-3 5-9 9 0 7-4 5 6Z" fill="#e8313a"/><path d="M18 34 4 40l14 4Z" fill="#ff9a1c"/><circle cx="30" cy="31" r="3" fill="#111"/><path d="M56 58q14 10 24-4" fill="none"/>')};
const LINES={banana:['{n} slips like a pro!','Who eats bananas here?! Sorry, {n}!'],cow:['A cow lands on {n}. MOO!','Holy cow, {n}!'],piano:['{n} gets a piano lesson!','That was a B flat, {n}!'],toilet:['{n} really has to go!','{n} is flushed!'],duck:['{n} has been quacked!','Duck, {n}! DUCK!'],pot:['{n} nearly became soup!','Run {n}, they want to cook you!'],anvil:['ACME delivers to {n}!','{n} carries a heavy burden!'],chicken:['{n} plays chicken!','Fowl play against {n}!'],boost:['{n} found the turbo!','{n} smells the finish line!','{n} is on fire!']};
const OUCH={banana:'WHOOPS!',cow:'MOO!',piano:'PLONK!',toilet:'EWW!',duck:'QUACK!',pot:'HOT!',anvil:'CLANG!',chicken:'BAWK!'};
function css(){if(document.getElementById('w3leekCss'))return;const s=document.createElement('style');s.id='w3leekCss';s.textContent=`
.lr-host,.lr-root{position:absolute;inset:0;pointer-events:none}.lr-root{overflow:hidden;opacity:0;transition:opacity .6s;font-family:'Segoe UI',sans-serif;color:#fff}.lr-root.on{opacity:1}
.lr-root *{box-sizing:border-box}.lr-abs,.lr-run,.lr-obs,.lr-pop,.lr-line{position:absolute;left:0;top:0;will-change:transform}
.lr-turf{position:absolute;left:0;right:0;bottom:0;border-top:5px solid #3d2a12;overflow:hidden}
.lr-grass{position:absolute;inset:0;background:repeating-linear-gradient(90deg,#4e9a2f 0 110px,#5bad38 110px 220px)}
.lr-lane{position:absolute;left:0;right:0;border-top:3px dashed #ffffff55}
.lr-fence{position:absolute;left:0;right:0;height:40px;background:linear-gradient(#fff,#d8e2e6) 0 5px/100% 9px no-repeat,linear-gradient(#fff,#d8e2e6) 0 22px/100% 8px no-repeat,repeating-linear-gradient(90deg,#f4f8fa 0 10px,transparent 10px 110px);filter:drop-shadow(0 3px 3px #0006)}
.lr-crowd{position:absolute;left:-150px;right:-150px;height:80px;display:flex;gap:4px}.lr-crowd img{width:74px;height:74px;flex:none;animation:lrCheer .5s ease-in-out infinite alternate}@keyframes lrCheer{to{transform:translateY(-13px) rotate(5deg)}}
.lr-line{width:46px;top:0;bottom:0;background:repeating-conic-gradient(#fff 0 25%,#111 0 50%) 0 0/23px 23px;opacity:.92}.lr-line.start{background:#ffffffcc;width:9px}
.lr-run img{position:absolute;display:block;filter:drop-shadow(0 4px 3px #0007)}
.lr-in{position:absolute;transform-origin:50% 100%}.lr-legs{position:absolute;overflow:visible}.lr-legs path{fill:none;stroke:#2f6b1d;stroke-width:9;stroke-linecap:round;stroke-linejoin:round}.lr-legs path.f{stroke:#e8313a;stroke-width:13}
.lr-shadow{position:absolute;border-radius:50%;background:#0006}
.lr-name{position:absolute;white-space:nowrap;font-weight:800;text-shadow:0 0 4px #000,0 2px 4px #000,0 0 2px #000;display:flex;align-items:center;gap:.3em}.lr-name u{display:inline-block;width:.6em;height:.6em;border-radius:50%;border:2px solid #000}
.lr-name span.t{overflow:hidden;text-overflow:ellipsis;max-width:11em}
.lr-ico{display:inline-block;width:1.05em;height:1.05em;padding:.16em;border-radius:.24em;flex:none}.lr-ico svg{display:block;width:100%;height:100%}
.lr-obs svg{display:block;width:100%;height:100%;filter:drop-shadow(0 4px 3px #0008)}
.lr-pop{font-weight:900;white-space:nowrap;color:#fff8c9;text-shadow:0 0 5px #000,0 3px 5px #000,0 0 3px #a00}
.lr-fire{position:absolute}
.lr-head{position:absolute;top:6px;left:50%;transform:translateX(-50%);padding:.3em 1em;border-radius:16px;background:linear-gradient(#17330df2,#0c1d06f2);border:4px solid #8ddc4f;box-shadow:0 5px 18px #000a;text-align:center;font-weight:900;max-width:92%;white-space:nowrap}
.lr-head b{display:block;font-size:1.35em;letter-spacing:.04em;color:#c9ff9a;line-height:1.15}.lr-head i{font-style:normal;color:#ffe14d}
.lr-clock{font-size:1.3em;line-height:1.25;color:#ffe14d;font-variant-numeric:tabular-nums}.lr-clock.hurry{color:#ff6b5e}
.lr-bar{height:9px;margin:.3em 0 .15em;border-radius:6px;background:#0007;overflow:hidden}.lr-bar div{height:100%;background:#8ddc4f;transform-origin:0 0}
.lr-big{position:absolute;left:50%;top:50%;font-weight:900;text-shadow:0 0 14px #000,0 6px 18px #000;color:#ffe14d;white-space:nowrap}
.lr-pod{position:absolute;inset:0;background:linear-gradient(#0c1d06d9,#0c1d06f0);display:none}.lr-pod.on{display:block}
.lr-step{position:absolute;bottom:0;border-radius:12px 12px 0 0;text-align:center;font-weight:900;color:#2a1a00;border:4px solid #0006;border-bottom:0}
.lr-place{position:absolute;text-align:center;font-weight:900;text-shadow:0 0 5px #000,0 2px 5px #000}.lr-place img{display:block;margin:0 auto}.lr-place .lr-name{position:static;justify-content:center}.lr-place em{display:block;font-style:normal;color:#ffe14d}
.lr-conf{position:absolute;top:-20px;width:12px;height:18px}`;document.head.appendChild(s)}
/* ---- Ton: erzeugt, keine Dateien ---- */
let ac=null;
function tone(f,t,len,vol,type='square',to=0){const o=ac.createOscillator(),g=ac.createGain();o.type=type;o.frequency.setValueAtTime(f,t);if(to)o.frequency.exponentialRampToValueAtTime(to,t+len);g.gain.setValueAtTime(vol,t);g.gain.exponentialRampToValueAtTime(.0008,t+len);o.connect(g);g.connect(ac.destination);o.start(t);o.stop(t+len+.02)}
function hiss(t,len,vol,freq,type='bandpass'){const b=ac.createBuffer(1,Math.ceil(ac.sampleRate*len),ac.sampleRate),d=b.getChannelData(0);for(let i=0;i<d.length;i++)d[i]=Math.random()*2-1;const n=ac.createBufferSource(),f=ac.createBiquadFilter(),g=ac.createGain();n.buffer=b;f.type=type;f.frequency.value=freq;g.gain.setValueAtTime(.001,t);g.gain.linearRampToValueAtTime(vol,t+Math.min(.12,len*.3));g.gain.exponentialRampToValueAtTime(.001,t+len);n.connect(f);f.connect(g);g.connect(ac.destination);n.start(t)}
function snd(s,kind){const v=s.c.volume/100;if(!v)return;try{ac=ac||new AudioContext();if(ac.state!=='running'){/* gesperrt: nicht aufstauen, nur nachholen, wenn der Ton sofort freigegeben wird */const w=performance.now();ac.resume().then(()=>{if(ac.state==='running'&&performance.now()-w<250)snd(s,kind)}).catch(()=>{});return}const t=ac.currentTime+.01;
 if(kind==='fanfare')[[523,0,.14],[523,.16,.1],[523,.28,.1],[659,.4,.18],[523,.6,.14],[659,.76,.16],[784,.94,.55]].forEach(([f,d,l])=>{tone(f,t+d,l,v*.13);tone(f*1.5,t+d,l,v*.05)});
 else if(kind==='beep')tone(440,t,.25,v*.2);else if(kind==='go'){tone(880,t,.6,v*.22);hiss(t,1.6,v*.25,1500)}
 else if(kind==='join')tone(rnd(480,700),t,.13,v*.12,'triangle',1100);
 else if(kind==='step')hiss(t,.05,v*.05,rnd(180,320),'lowpass');
 else if(kind==='boost')tone(180,t,.6,v*.12,'sawtooth',900);
 else if(kind==='win'){[523,659,784,1047,784,1047].forEach((f,i)=>tone(f,t+i*.14,.3,v*.14));hiss(t,3,v*.3,1300)}
 else if(kind==='cow')tone(210,t,.8,v*.2,'sawtooth',130);else if(kind==='duck')[0,.16].forEach(d=>tone(520,t+d,.12,v*.15,'sawtooth',330));
 else if(kind==='chicken')[0,.1,.2].forEach((d,i)=>tone(700+i*150,t+d,.09,v*.13,'square',500));
 else if(kind==='piano')[131,139,185,196,277].forEach(f=>tone(f,t,1,v*.09,'triangle'));
 else if(kind==='banana')tone(1300,t,.45,v*.14,'sine',220);else if(kind==='anvil'){tone(1480,t,.7,v*.12,'triangle');tone(2230,t,.5,v*.08,'triangle')}
 else hiss(t,.45,v*.35,500)}catch(_){}}
/* Browser sperren Ton bis zum ersten Klick. Hinweis nur, wenn sich eine Maus ueber die Seite bewegt, also nie in OBS/Meld. */
let hint=null;
function soundHint(){if(hint||!window.__w3build||!document.querySelector('[data-leek],[data-bomb],[data-mate]'))return;try{ac=ac||new AudioContext()}catch(_){return}if(ac.state==='running')return;ac.resume().catch(()=>{});
 hint=document.createElement('div');hint.id='w3soundHint';hint.textContent='Sound is blocked by your browser. Click anywhere to turn it on.';hint.style.cssText='position:fixed;left:50%;top:24px;transform:translateX(-50%);z-index:99999;padding:14px 26px;border-radius:14px;background:#17330d;border:3px solid #8ddc4f;color:#fff;font:700 22px sans-serif;cursor:pointer;display:none';document.body.append(hint);
 const off=()=>{hint.remove()};setTimeout(()=>{ac.state==='running'?off():hint.style.display='block'},300);ac.addEventListener('statechange',()=>{if(ac.state==='running')off()})}
addEventListener('pointermove',soundHint);for(const n of['pointerdown','keydown'])addEventListener(n,()=>{if(window.__w3build)try{ac=ac||new AudioContext();ac.resume().catch(()=>{})}catch(_){}} ,true);
/* ---- Aufbau ---- */
const el=(cls,html='',tag='div')=>{const n=document.createElement(tag);n.className=cls;if(html)n.innerHTML=html;return n};
function label(r,i){const n=el('lr-name'),d=el('','','u');d.style.background=COLORS[i%COLORS.length];n.append(d);const ic=window.W3BOMB&&W3BOMB.ICONS[r.platform];if(ic){const s=el('lr-ico',`<svg viewBox="0 0 24 24"><path fill="${ic[2]||'#fff'}" d="${ic[1]}"/></svg>`,'span');s.style.background=ic[0];n.append(s)}const t=el('t','','span');t.textContent=r.name;n.append(t);return n}
function mount(e,host){css();if(!host)return null;let s=S[e.id];
 if(!s){const root=el('lr-root');s=S[e.id]={root,on:false,phase:'',runners:[],timers:[],raf:0}}
 s.e=e;s.c=cfg(e);if(s.root.parentNode!==host)host.append(s.root);
 const W=s.root.clientWidth||e.w,H=s.root.clientHeight||e.h;if(W!==s.W||H!==s.H){s.W=W;s.H=H;if(s.on&&s.phase!=='podium')stage(s)}return s}
const later=(s,ms,f)=>s.timers.push(setTimeout(f,ms));
function clear(s){s.timers.forEach(clearTimeout);s.timers=[];cancelAnimationFrame(s.raf);s.raf=0}
function stop(s){clear(s);s.on=false;s.phase='';s.root.classList.remove('on');later(s,700,()=>{s.root.replaceChildren();s.runners=[]})}
function stage(s){const {root,W,H}=s;root.replaceChildren();const k=s.k=Math.min(1.3,Math.max(.35,H/560));s.top=(s.c.crowd?150:95)*k;
 const crowd=s.crowd=el('lr-crowd');crowd.style.cssText=`top:${s.top-88*k}px;zoom:${k}`;if(s.c.crowd){for(let i=0;i<Math.ceil(W/78/k)+5;i++){const m=el('','','img');m.src=IMG(pick(['happy','love','bunny','rock','cry','happy','love']));m.style.animationDelay=-rnd(0,1)+'s';m.style.animationDuration=rnd(.3,.7)+'s';crowd.append(m)}root.append(crowd)}
 const turf=s.turf=el('lr-turf');turf.style.top=s.top+'px';turf.style.opacity=1;const grass=s.grass=el('lr-grass');grass.style.opacity=s.c.trackOpacity/100;turf.append(grass);root.append(turf);
 const fence=s.fence=el('lr-fence');fence.style.top=s.top-24*k+'px';fence.style.transformOrigin='0 100%';root.append(fence);
 s.start=el('lr-line start');s.goal=el('lr-line');turf.append(s.start,s.goal);
 s.layer=el('lr-abs');s.layer.style.cssText='inset:0';root.append(s.layer);
 s.head=el('lr-head');s.head.style.fontSize=26*k+'px';root.append(s.head);
 lanes(s,s.runners.map(r=>r.d))}
function lanes(s,list){const n=Math.max(4,list.length),h=(s.H-s.top-8)/n,size=lim(h*1.6,74*s.k,150*s.k);s.size=size;s.turf.querySelectorAll('.lr-lane').forEach(x=>x.remove());for(let i=1;i<n;i++){const l=el('lr-lane');l.style.top=i*h+'px';s.turf.append(l)}
 const off=(n-list.length)/2;const old=s.runners;s.layer.replaceChildren();s.runners=list.map((d,i)=>{const r={d,i,y:s.top+(i+off+.86)*h,look:'',x:0,phase:rnd(0,6),seen:0,fresh:!old[i]||old[i].d.name!==d.name};
  const n=r.n=el('lr-run');n.style.zIndex=10+i*2;const sh=r.sh=el('lr-shadow');sh.style.cssText=`width:${size*.75}px;height:${size*.16}px;left:${-size*.375}px;top:${-size*.08}px`;
  const legs=`<svg class="lr-legs" viewBox="0 0 100 40" style="left:${size*.17}px;top:${size*.83}px;width:${size*.66}px;height:${size*.264}px"><path/><path class="f"/><path/><path class="f"/></svg>`;
  const inn=r.in=el('lr-in',legs);inn.style.cssText=`width:${size}px;height:${size*1.06}px;left:${-size/2}px;top:${-size*1.06}px`;r.legs=[...inn.querySelectorAll('path')];
  r.img=el('','','img');r.img.style.cssText=`width:${size}px;height:${size}px;left:0;top:${-size*.1}px;clip-path:inset(0 0 2% 0 round 0 0 18% 18%)`;inn.append(r.img);
  r.fire=el('lr-fire',`<svg viewBox="0 0 60 40"><path d="M60 8Q20 0 0 20 20 40 60 32Z" fill="#ff5a1c"/><path d="M60 13Q34 10 18 20 34 31 60 28Z" fill="#ffd23f"/></svg>`);r.fire.style.cssText=`width:${size*.8}px;left:${-size*1.02}px;top:${-size*.62}px;display:none`;
  r.tag=label(d,i);r.tag.style.fontSize=s.c.nameSize*lim(h/(48*s.k),.62,1)*s.k+'px';n.append(sh,r.fire,inn);r.tag.style.zIndex=60;s.layer.append(n,r.tag);r.tw=r.tag.offsetWidth;r.th=r.tag.offsetHeight;face(r,d.look);
  if(r.fresh){r.drop=performance.now()+(old.length?0:i*120)}return r})}
function face(r,look){if(r.look===look)return;r.look=look;r.img.src=IMG(look)}
function legs(r,ph,run){const L=[ph,ph+Math.PI];L.forEach((a,k)=>{const hx=k?60:40,fx=hx+(run?Math.sin(a)*22:0),fy=34-(run?Math.max(0,Math.cos(a))*14:0),kx=hx+(run?Math.sin(a)*8+7:0);r.legs[k*2].setAttribute('d',`M${hx} 0Q${kx} 16 ${fx} ${fy}`);r.legs[k*2+1].setAttribute('d',`M${fx-3} ${fy}h11`)})}
/* ---- Kamera: Anteil der Strecke -> Bildschirm ---- */
function cam(s,p){const L=s.len=s.W*3.2;s.cam=lim(p*L-s.W*.6,-s.W*.2,L-s.W*.76)}
const sx=(s,p)=>p*s.len-s.cam;
const box=(s,r,p)=>p<.1?-(r.i%2)*s.size*.72*(1-p/.1):0;/* versetzte Startplaetze, gleichen sich bis 10 % der Strecke an */
function world(s){const x=-s.cam;s.grass.style.backgroundPositionX='0';s.grass.style.background=`repeating-linear-gradient(90deg,#4e9a2f 0 110px,#5bad38 110px 220px) ${x%220}px 0/220px 100%`;s.fence.style.backgroundPosition=`0 5px,0 22px,${x%110}px 0`;s.crowd.style.transform=`translateX(${(x*.5)%156/s.k}px)`;
 s.start.style.transform=`translateX(${sx(s,0)+s.size*.5}px)`;s.goal.style.transform=`translateX(${sx(s,1)+s.size*.5}px)`}
function put(s,r,x,y=0,rot=0,kx=1,ky=1){r.x=x;const left=x>r.tw+s.size*.6+14;r.n.style.transform=`translate(${x}px,${r.y}px)`;r.in.style.transform=`translateY(${-y}px) rotate(${rot}deg) scale(${kx},${ky})`;r.sh.style.transform=`scale(${lim(1-y/(s.size*3),.35,1)})`;r.tag.style.transform=`translate(${x+(left?-s.size*.45-r.tw-4:s.size*.5+6)}px,${r.y-r.th-2}px)`}
function at(kf,t){if(t<=0)return 0;for(let i=1;i<kf.length;i++)if(t<kf[i][0]){const a=kf[i-1],b=kf[i];return a[1]+(b[1]-a[1])*(t-a[0])/Math.max(.001,b[0]-a[0])}return 1}
function pop(s,x,y,txt,size=1){const p=el('lr-pop');p.textContent=txt;p.style.fontSize=34*s.k*size+'px';p.style.zIndex=90;s.layer.append(p);const w=p.offsetWidth;x=lim(x-w/2,4,s.W-w-4);y=Math.max(70*s.k,y);p.animate([{transform:`translate(${x}px,${y}px) scale(.2) rotate(-14deg)`,opacity:0},{transform:`translate(${x}px,${y-18}px) scale(1.25) rotate(6deg)`,opacity:1,offset:.18},{transform:`translate(${x}px,${y-26}px) scale(1) rotate(-3deg)`,opacity:1,offset:.75},{transform:`translate(${x}px,${y-60}px) scale(.9)`,opacity:0}],{duration:1500,fill:'forwards'}).onfinish=()=>p.remove()}
function say(s,kind,name){const now=performance.now();if(s.rank||now-(s.said||0)<1500)return;s.said=now;s.sub.textContent=pick(LINES[kind]).replace('{n}',name);s.sub.animate([{transform:'scale(.8)'},{transform:'scale(1.08)'},{transform:'none'}],260)}
function title(s,big,sub){s.head.replaceChildren();const b=el('','','b');b.textContent=big;s.sub=el('','','span');s.sub.style.display='block';s.sub.textContent=sub;s.head.append(b,s.sub)}
/* ---- Phasen ---- */
function open(s,d){clear(s);s.phase='open';s.on=true;s.runners=[];s.cmd=String(d.command||'!join');s.openAt=performance.now();s.openMs=Math.max(1,Number(d.seconds)||45)*1000;stage(s);s.root.classList.add('on');lanes(s,d.runners||[]);
 title(s,'LEEK RUN','');s.sub.append('Type ');const c=el('','','i');c.textContent=s.cmd;s.sub.append(c,' to race along!');const cost=Number(d.cost)||0;if(cost)s.sub.append(` Entry: ${cost} Lauchtaler`);s.clock=el('lr-clock');s.head.append(s.clock);s.tick=-1;const bar=el('lr-bar','<div></div>');s.bar=bar.firstChild;s.head.append(bar);snd(s,'fanfare');s.raf=requestAnimationFrame(()=>frame(s))}
function join(s,d){if(s.phase!=='open')return open(s,Object.assign({seconds:20},d));lanes(s,d.runners||[]);snd(s,'join')}
function go(s,d,age=0){if(!s.on){s.runners=[];s.on=true;stage(s);s.root.classList.add('on')}clear(s);s.phase='run';lanes(s,d.runners||[]);s.runners.forEach(r=>{r.drop=0;r.fresh=false});const cd=(Number(d.countdown)||4)*1000;s.t0=performance.now()+cd-age*1000;s.rank=0;s.lead='';title(s,'LEEK RUN','On your marks...');
 ['3','2','1','LEEEEK!'].forEach((x,i)=>{const w=Math.max(0,cd-3000)+i*1000-age*1000;if(w<0)return;later(s,w,()=>{const b=el('lr-big');b.textContent=x;b.style.fontSize=(i<3?190:150)*s.k+'px';s.root.append(b);b.animate([{transform:'translate(-50%,-50%) scale(.2)',opacity:0},{transform:'translate(-50%,-50%) scale(1.15)',opacity:1,offset:.25},{transform:'translate(-50%,-50%) scale(1)',opacity:1,offset:.7},{transform:'translate(-50%,-50%) scale(1.6)',opacity:0}],{duration:950}).onfinish=()=>b.remove();snd(s,i<3?'beep':'go');if(i===3)s.sub.textContent='And they\'re off!'})});
 s.raf=requestAnimationFrame(()=>frame(s))}
function frame(s){if(!s.on)return;const now=performance.now();try{if(s.phase==='open')waiting(s,now);else if(s.phase==='run')racing(s,now)}catch(x){console.error(x)}if(s.phase!=='podium')s.raf=requestAnimationFrame(()=>frame(s))}
function waiting(s,now){cam(s,0);world(s);const sec=Math.max(0,Math.ceil((s.openAt+s.openMs-now)/1000));if(sec!==s.tick){s.tick=sec;s.clock.textContent=`Starts in ${Math.floor(sec/60)}:${String(sec%60).padStart(2,'0')}`;s.clock.classList.toggle('hurry',sec<=10);if(sec<=5&&sec>0)snd(s,'beep')}if(s.bar)s.bar.style.transform=`scaleX(${lim(1-(now-s.openAt)/s.openMs,0,1)})`;
 for(const r of s.runners){const a=(now-(r.drop||0))/1000;let y=Math.abs(Math.sin(now/260+r.phase))*s.size*.09,ky=1;if(a<0)y=2000;else if(a<.5)y=(1-(a/.5)**2)*s.H;else if(a<.8)ky=1-Math.sin((a-.5)/.3*Math.PI)*.35;put(s,r,sx(s,0)+box(s,r,0),y,Math.sin(now/400+r.phase)*4,2-ky,ky);legs(r,0,false)}}
function racing(s,now){const t=(now-s.t0)/1000;let lead=0,first=null;for(const r of s.runners){r.p=at(r.d.kf,t);const v=r.p+(t>=r.d.fin?1/(1+r.d.fin):0);if(v>lead){lead=v;first=r}}
 cam(s,Math.min(1,Math.max(...s.runners.map(r=>r.p))));world(s);
 for(const r of s.runners){const d=r.d;let x=sx(s,r.p)+box(s,r,r.p),y=0,rot=0,kx=1,ky=1,look=d.look,run=t>0;const ph=now/75+r.phase;
  for(const [k,h] of d.hits.entries())obstacle(s,r,h,k,t);
  const hit=d.hits.find(h=>t>=h.t&&t<h.t+h.d),boost=d.boosts.some(b=>t>=b[0]&&t<b[1]);
  if(t<=0){y=Math.abs(Math.sin(now/200+r.phase))*s.size*.05;rot=t>-1?-6:0}
  else if(t>=d.fin){const a=t-d.fin;if(!r.done){r.done=++s.rank;pop(s,x,r.y-s.size*1.3,r.done===1?'WINNER!':'#'+r.done,r.done===1?1.5:1);if(r.done===1){snd(s,'win');s.sub.textContent=d.name+' takes it!'}}x+=Math.min(s.W*(.17-.012*r.done),a*s.W*.12);y=Math.abs(Math.sin(now/170+r.phase))*s.size*.3;run=a<1.3;look=r.done===1?'king':r.done<4?'rock':d.look}
  else if(hit){const u=(t-hit.t)/hit.d;look='cry';run=false;
   if(hit.how==='slip'){rot=u<.55?u/.55*720:(u<.8?90:90*(1-(u-.8)/.2));y=u<.55?Math.sin(u/.55*Math.PI)*s.size*.7:0}
   else if(hit.how==='flat'){const q=u<.1?1-u*8:u<.7?.2+Math.sin(u*40)*.02:.2+(u-.7)/.3*.8+Math.sin((u-.7)/.3*Math.PI)*.45;ky=Math.max(.16,q);kx=1+(1-Math.min(1,ky))*.7}
   else if(hit.how==='hop'){const q=u*3%1,last=u>.667;y=Math.sin(q*Math.PI)*s.size*(last?1.25:.45);x+=last?0:-Math.sin(q*Math.PI)*s.size*.12;rot=last?q*360:Math.sin(q*6)*14}
   else{rot=Math.sin(u*28)*24*(1-u*.5);x+=Math.sin(u*19)*s.size*.14;y=Math.abs(Math.sin(u*22))*s.size*.1}}
  else{y=Math.abs(Math.sin(ph))*s.size*(boost?.05:.11);rot=(boost?17:7)+Math.sin(ph)*4;if(boost){look='rock';kx=1.1}}
  if(boost&&t>0&&!r.boosted){r.boosted=1;snd(s,'boost');say(s,'boost',d.name)}
  r.fire.style.display=boost&&!hit&&t<d.fin?'block':'none';if(boost)r.fire.style.transform=`scaleX(${rnd(.75,1.2)})`;
  face(r,look);legs(r,ph*(boost?1.6:1),run);put(s,r,Math.max(s.size*.42,x),y,rot,kx,ky)}
 if(t>0&&t<60&&now-(s.stepAt||0)>95){s.stepAt=now;if(!s.rank)snd(s,'step')}
 if(t>2&&!s.rank&&first&&first!==s.lead&&now-(s.said||0)>2600){s.lead=first;s.said=now;s.sub.textContent=first.d.name+pick([' takes the lead!',' is in front!',' leads the pack!'])}}
function obstacle(s,r,h,k,t){const key='o'+k,fall=1.15;if(t<h.t-fall||r[key]==='gone')return;if(!r[key]&&t>h.t+h.d){r[key]='gone';return}const z=s.size*(h.kind==='banana'||h.kind==='chicken'||h.kind==='duck'?.6:.95);
 if(!r[key]){const o=r[key]=el('lr-obs',ART[h.kind]||ART.pot);o.style.cssText=`width:${z}px;height:${z}px;z-index:${11+r.i*2}`;o._r=rnd(-260,260);s.layer.append(o)}
 const o=r[key];const hitX=sx(s,h.p)+box(s,r,h.p),flat=h.how==='flat',ground=r.y-z*.95,front=hitX+(flat?-z*.5:s.size*.28);let x=front,y=ground,rot=0;
 if(t<h.t){const q=1-(h.t-t)/fall;/* faellt vom Himmel und huepft einmal, flache Hindernisse treffen genau */if(flat){y=ground-(1-q*q)*s.H*1.1-s.size*.5;rot=(1-q)*o._r}else if(q<.6){y=ground-(1-(q/.6)**2)*s.H*1.1;rot=(1-q/.6)*o._r}else y=ground-Math.sin((q-.6)/.4*Math.PI)*z*.35}
 else{if(!r[key+'h']){r[key+'h']=1;snd(s,h.kind);pop(s,Math.max(s.size,hitX),r.y-s.size*1.45,OUCH[h.kind]);say(s,h.kind,r.d.name)}const u=(t-h.t)/h.d;
  if(flat){if(u<.7)y=ground-s.size*.16;else{const a=(u-.7)*h.d;x+=a*s.W*.12;y=ground-s.size*.2-a*s.H*1.5;rot=a*540}}
  else if(h.how==='slip'){const a=(t-h.t);x-=a*s.W*.16;y=ground-Math.sin(Math.min(1,a)*Math.PI)*z;rot=-a*500}
  else if(h.how==='dizzy'){if(u<1){const a=u*14;x=hitX+Math.cos(a)*s.size*.55-z/2;y=r.y-s.size*1.05-z*.3+Math.sin(a)*s.size*.18}else{const a=t-h.t-h.d;x=hitX-z/2-a*s.W*.1;y=r.y-s.size-a*s.H*.9;rot=-a*300}}
  else rot=u<1?Math.sin(u*30)*7:0;
  if(t>h.t+h.d+2.2||x<-z*1.5){o.remove();r[key]='gone';return}}
 o.style.transform=`translate(${x}px,${y}px) rotate(${rot}deg)`}
/* ---- Siegerehrung ---- */
function result(s,d){const order=(d.order||[]).filter(o=>s.runners[o.i]);if(!order.length)return;clear(s);s.phase='podium';const k=s.k,W=s.W,H=s.H;const pod=el('lr-pod on');pod.style.zIndex=200;s.root.append(pod);pod.animate([{opacity:0},{opacity:1}],400);
 const fs=30*k,w=Math.min(W*.2,300*k),mid=W/2;[[1,mid-w*1.04,.2,'#d9e0e6','love'],[2,mid+w*1.04,.13,'#d99a5b','happy'],[0,mid,.29,'#ffd23f','king']].forEach(([n,cx,hh,col,look])=>{const o=order[n];if(!o)return;const st=el('lr-step');st.textContent=n+1;st.style.cssText+=`left:${cx-w/2}px;width:${w}px;height:${H*hh}px;background:${col};font-size:${56*k}px;line-height:${H*hh}px`;
  const p=el('lr-place');const z=H*(n?.34:.42);const im=el('','','img');im.src=IMG(look);im.style.cssText=`width:${z}px;height:${z}px`;const tag=label(s.runners[o.i].d,o.i);tag.style.fontSize=fs*(n?.85:1.1)+'px';const pr=el('','','em');pr.textContent=o.prize?`+${o.prize} Lauchtaler`:'';pr.style.fontSize=fs*.8+'px';p.append(tag,pr,im);p.style.cssText+=`left:${cx-w*.75}px;width:${w*1.5}px;bottom:${H*hh-2}px`;pod.append(st,p);
  im.animate([{transform:'none'},{transform:`translateY(${-14*k}px) rotate(${n?4:-3}deg)`},{transform:'none'}],{duration:rnd(600,900),iterations:Infinity});p.animate([{transform:`translateY(${H}px)`},{transform:'none'}],{duration:500,delay:(2-n)*350,easing:'cubic-bezier(.2,1.5,.4,1)',fill:'backwards'})});
 order.slice(3).forEach((o,j)=>{const z=H*.17,side=j%2,row=Math.floor(j/2),p=el('lr-place'),im=el('','','img');im.src=IMG('cry');im.style.cssText=`width:${z}px;height:${z}px`;const tag=label(s.runners[o.i].d,o.i);tag.style.fontSize=fs*.6+'px';p.append(im,tag);const room=mid-w*1.6,cols=Math.max(1,Math.floor(room/(z*1.35))),c=row%cols,q=Math.floor(row/cols),xx=z*1.3*c+10;p.style.cssText+=`width:${z*1.3}px;bottom:${8+q*z*1.3}px;${side?'right':'left'}:${xx}px`;tag.querySelector('.t').style.maxWidth='5.2em';pod.append(p);im.animate([{transform:'rotate(-5deg)'},{transform:'rotate(5deg)'},{transform:'rotate(-5deg)'}],{duration:700,iterations:Infinity})});
 for(let i=0;i<70;i++){const c=el('lr-conf');c.style.left=rnd(0,100)+'%';c.style.background=pick(COLORS);pod.append(c);c.animate([{transform:'none'},{transform:`translate(${rnd(-90,90)}px,${H+60}px) rotate(${rnd(-900,900)}deg)`}],{duration:rnd(1800,4200),delay:rnd(0,2500),iterations:3})}
 snd(s,'fanfare');later(s,10000,()=>stop(s))}
function handle(s,ph,d){if(ph==='open')open(s,d);else if(ph==='join')join(s,d);else if(ph==='go')go(s,d);else if(ph==='result')result(s,d);else if(ph==='stop')stop(s)}
/* Seite wurde mitten im Spiel geoeffnet: an der richtigen Stelle einsteigen */
function resume(get,d){const evs=(d.events||[]).filter(e=>e.event_type==='leekrun'),t=performance.now();if(!evs.length||!d.time)return;const last=evs[evs.length-1],find=v=>evs.filter(e=>e.value===v).pop();
 const run=n=>{const hs=hosts(get());if(!hs.length){if(n<40)setTimeout(()=>run(n+1),250);return}const age=e=>Math.max(0,d.time-e.created_at)+(performance.now()-t)/1000;
  hs.forEach(([e,h])=>{const s=mount(e,h);if(s.on)return;const a=age(last),v=last.value,x=last.data||{};if(v==='open'||v==='join'){const left=(Number(x.seconds)||0)-a;if(left>0)open(s,Object.assign({},x,{seconds:left}))}else if(v==='go'&&a<120)go(s,x,a);else if(v==='result'&&a<9&&find('go')){go(s,find('go').data,age(find('go')));result(s,x)}})};run(0)}
/* neue Fassung auf dem Server: Spielseite einmal neu laden */
function sync(get,d){if(!d.build||!window.__w3build||d.build===window.__w3build||!document.querySelector('[data-leek],[data-bomb],[data-mate]'))return;try{if(sessionStorage.w3build===d.build)return;sessionStorage.w3build=d.build}catch(_){return}location.reload()}
const hosts=page=>(page&&page.elements||[]).filter(e=>e.type==='leekrun'&&!e.hidden).map(e=>[e,document.querySelector(`[data-leek="${CSS.escape(e.id)}"]`)]).filter(x=>x[1]);
const html=e=>`<div class="lr-host" data-leek="${String(e.id).replace(/[^\w-]/g,'')}"></div>`;
const SAMPLE=[['Anna','twitch','happy'],['MaxMuster','tiktok','bunny'],['Lena','youtube','love'],['Kiwi_22','kick','rock']].map(([name,platform,look])=>({name,platform,look}));
return{DEF,audio:()=>ac&&ac.state,resume,sync,cfg,css,html,state:S,KINDS:Object.keys(ART),mount:page=>hosts(page).map(([e,h])=>mount(e,h)),push:(page,d)=>{if(d.event_type==='leekrun')hosts(page).forEach(([e,h])=>handle(mount(e,h),String(d.value||''),d.data||{}))},
 still:e=>{const s=S[e.id];if(s&&!s.on)open(Object.assign(s,{c:{...s.c,volume:0}}),{runners:SAMPLE,seconds:60,cost:10})},stop:e=>{const s=S[e.id];if(s){clear(s);s.on=false;s.root.replaceChildren()}},demo:()=>{}};
})();
