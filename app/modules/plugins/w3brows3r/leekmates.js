/* Element "Leekmates": Lauch-Haustiere laufen unten durchs Bild. Ereignisse (event_type "leekmates", value "show"):
   data = {id,name,owner,platform,stage,layers[],mood,action,stay,max,grown?,stat?}. Bilder: static/img/leekmates (512 x 640, deckungsgleich). */
window.W3MATE=(()=>{
const DEF={volume:45,size:86,nameSize:26},S={};
const rnd=(a,b)=>a+Math.random()*(b-a),pick=a=>a[Math.floor(Math.random()*a.length)],lim=(v,a,b)=>Math.max(a,Math.min(b,v));
const num=(v,d,a,b)=>{v=Number(v);return Number.isFinite(v)?lim(v,a,b):d};
function cfg(e){const c=Object.assign({},DEF,e&&e.leekmates||{});c.volume=num(c.volume,45,0,100);c.size=num(c.size,86,30,100);c.nameSize=num(c.nameSize,26,10,60);return c}
const IMG=n=>'../static/img/leekmates/'+String(n).replace(/[^\w-]/g,'')+'.png';
const el=(cls,tag='div')=>{const n=document.createElement(tag);n.className=cls;return n};
const LINES={show:['Hi!','That\'s me!','Ta-daaa!','Leek at me!'],water:['Aaah, refreshing!','Glug glug glug!','Bottoms up!'],feed:['Yummy!','Nom nom nom!','More, please!'],pet:['Hihi, that tickles!','I love you too!','Awww!'],wash:['Squeaky clean!','Fresh as a daisy!','Not behind the leaves!'],new:['Hello, world!']};
const NEED={thirsty:['I\'m thirsty!','Water... please...'],hungry:['I\'m starving!','Feed me!'],bored:['I\'m so bored...','Play with me!'],dirty:['I need a bath!','Do I smell?']};
const TRAIN={power:['One more rep!','Look at these arms!'],speed:['Zoom!','Catch me!'],brain:['E = mc... leek!','I\'m thinking!'],stink:['Smell this!','Phew!'],luck:['Feeling lucky!','Heads or tails?']};
function css(){if(document.getElementById('w3mateCss'))return;const s=document.createElement('style');s.id='w3mateCss';s.textContent=`
.lm-host,.lm-root{position:absolute;inset:0;pointer-events:none}.lm-root{font-family:'Segoe UI',sans-serif;color:#fff}.lm-root *{box-sizing:border-box}
.lm-pet{position:absolute;left:0;bottom:0;will-change:transform}
.lm-fig{position:absolute;left:0;top:0;transform-origin:50% 96%;filter:drop-shadow(0 0 3px #7be03c) drop-shadow(0 5px 4px #0008)}.lm-fig img{position:absolute;inset:0;width:100%;height:100%;display:block}
.lm-fig img.l-arms{transform-origin:50% 60%;animation:lmArms 1.7s ease-in-out infinite alternate}@keyframes lmArms{from{transform:rotate(-2.5deg)}to{transform:rotate(2.5deg) translateY(-1%)}}
.lm-fig img.l-aura{animation:lmAura 1.4s ease-in-out infinite alternate}@keyframes lmAura{to{transform:scale(1.05);opacity:.8}}
.lm-fig img.l-stink{animation:lmStink 1.3s ease-in-out infinite alternate}@keyframes lmStink{to{transform:translateY(-3%)}}
.lm-fig img.l-eyes{transform-origin:50% 50.3%;animation:lmBlink 4.3s infinite}@keyframes lmBlink{0%,95%,100%{transform:none}97.5%{transform:scaleY(.08)}}
.lm-shadow{position:absolute;border-radius:50%;background:#0007}
.lm-tag{position:absolute;left:50%;bottom:0;transform:translateX(-50%);white-space:nowrap;text-align:center;font-weight:800;line-height:1.15;padding:.16em .6em .2em;border-radius:.5em;background:#10200bd9;border:2px solid #8ddc4f}.lm-tag b,.lm-tag .own{display:block;max-width:11em;overflow:hidden;text-overflow:ellipsis}
.lm-tag small{display:flex;gap:.3em;align-items:center;justify-content:center;font-size:.68em;font-weight:600;color:#d5f5bd}.lm-tag .lm-ico{width:1.2em;height:1.2em;padding:.16em;border-radius:.24em}.lm-tag svg{display:block;width:100%;height:100%}
.lm-mood{position:absolute;animation:lmMood .9s ease-in-out infinite alternate}@keyframes lmMood{to{transform:translateY(-7px) rotate(3deg)}}
.lm-say{position:absolute;white-space:nowrap;font-weight:800;color:#1b2b12;background:#fff;border:3px solid #22303a;border-radius:.8em;padding:.2em .7em}
.lm-item{position:absolute}.lm-bit{position:absolute;left:0;top:0}
.lm-pop{position:absolute;white-space:nowrap;font-weight:900;color:#ffe14d;text-shadow:0 0 5px #000,0 3px 6px #000}`;document.head.appendChild(s)}
/* ---- Ton ---- */
let ac=null;
function tone(f,t,len,vol,type='triangle',to=0){const o=ac.createOscillator(),g=ac.createGain();o.type=type;o.frequency.setValueAtTime(f,t);if(to)o.frequency.exponentialRampToValueAtTime(to,t+len);g.gain.setValueAtTime(vol,t);g.gain.exponentialRampToValueAtTime(.0008,t+len);o.connect(g);g.connect(ac.destination);o.start(t);o.stop(t+len+.02)}
function snd(s,k){const v=s.c.volume/100;if(!v)return;try{ac=ac||new AudioContext();if(ac.state!=='running'){const w=performance.now();ac.resume().then(()=>{if(ac.state==='running'&&performance.now()-w<250)snd(s,k)}).catch(()=>{});return}const t=ac.currentTime+.01;
 if(k==='call')[0,.22].forEach(d=>tone(720,t+d,.2,v*.16,'triangle',430));else if(k==='grow')[523,659,784,1047].forEach((f,i)=>tone(f,t+i*.11,.32,v*.16));
 else if(k==='water')for(let i=0;i<7;i++)tone(rnd(500,900),t+i*.13,.09,v*.12,'sine',rnd(1100,1600));else if(k==='feed')[0,.2,.4].forEach(d=>tone(190,t+d,.11,v*.2,'square',90));
 else if(k==='train')[0,.45,.9].forEach(d=>tone(150,t+d,.24,v*.18,'sawtooth',300));else if(k==='wash')for(let i=0;i<6;i++)tone(rnd(900,1500),t+i*.15,.07,v*.09,'sine',rnd(1700,2300));
 else[660,880].forEach((f,i)=>tone(f,t+i*.1,.2,v*.14))}catch(_){}}
/* ---- Aufbau ---- */
function mount(e,host){css();if(!host)return null;let s=S[e.id];if(!s)s=S[e.id]={root:el('lm-root'),pets:new Map(),raf:0,last:0};s.e=e;s.c=cfg(e);if(s.root.parentNode!==host)host.append(s.root);
 const W=s.root.clientWidth||e.w,H=s.root.clientHeight||e.h;if(W!==s.W||H!==s.H){s.W=W;s.H=H;s.pets.forEach(p=>dress(s,p,p.d))}return s}
const load=names=>Promise.all(names.map(n=>{const i=new Image();i.src=IMG(n);return i.decode().catch(()=>{})}));
function names(d,happy){let l=(d.layers||[]).slice();if(happy){l=l.map(n=>n.startsWith('eyes-')?'eyes-mood_happy':n.startsWith('mouth-')?'mouth-laugh':n.startsWith('arms-')?n.replace('-down-','-up-'):n==='face-pacifier'?'mouth-laugh':n)}return l}
const pot=d=>d.stage==='seed'||d.stage==='sprout';
function size(s,d){const tag=s.c.nameSize*2.6,h=(s.H-tag-6)*s.c.size/100*(d.stage==='baby'?.72:1);return{h,w:h*.8,tag}}
function dress(s,p,d,happy=false){const z=size(s,d);p.z=z;p.d=d;p.n.style.width=z.w+'px';p.n.style.height=z.h+z.tag+'px';p.fig.style.width=z.w+'px';p.fig.style.height=z.h+'px';
 p.sh.style.cssText=`width:${z.w*.5}px;height:${z.h*.045}px;left:${z.w*.25}px;top:${z.h*.945}px`;
 p.fig.replaceChildren(...names(d,happy).map(n=>{const i=el('l-'+n.split('-')[0],'img');i.src=IMG(n);return i}));const eyes=p.fig.querySelector('.l-eyes');if(eyes)eyes.style.animationDelay=-p.phase+'s';
 p.mood.style.display=d.mood&&!happy?'block':'none';if(d.mood)p.mood.src=IMG('mood-'+d.mood);p.mood.style.cssText+=`;width:${z.w}px;height:${z.h}px;left:0;top:${pot(d)?z.h*.3:d.stage==='baby'?-z.h*.02:0}px`;
 const t=p.tag;t.replaceChildren();t.style.fontSize=s.c.nameSize+'px';const own=`${d.owner}'s leek`,b=el('','b');b.textContent=d.name;const sm=el('','small'),ic=window.W3BOMB&&W3BOMB.ICONS[d.platform];
 if(ic){const x=el('lm-ico','span');x.style.background=ic[0];x.innerHTML=`<svg viewBox="0 0 24 24"><path fill="${ic[2]||'#fff'}" d="${ic[1]}"/></svg>`;sm.append(x)}const o=el('own','span');o.textContent=d.owner;sm.append(o);if(d.name===own){b.textContent='';sm.style.fontSize='.9em'}t.append(b,sm)}
/* freien Platz mit dem groessten Abstand zu den anderen suchen */
function place(s,z,max){const n=Math.max(1,max),used=[...s.pets.values()].filter(p=>!p.leaving).map(p=>p.goal);let best=s.W/2,score=-1;for(let i=0;i<n;i++){const x=(i+.5)*s.W/n,d=Math.min(9e9,...used.map(u=>Math.abs(u-x)))+rnd(0,40);if(d>score){score=d;best=x}}return lim(best+rnd(-20,20),z.w*.45,s.W-z.w*.45)}
async function show(s,d,age=0){const stay=Math.max(4,Number(d.stay)||25)*1000,known=s.pets.get(d.id);
 await load([...names(d),...names(d,true),...(d.mood?['mood-'+d.mood]:[]),...(ITEM[d.action]?['item-'+ITEM[d.action]]:[])]);
 if(window.W3ARENA&&W3ARENA.state[s.e.id])return;/* waehrend des Ladens hat ein Kampf begonnen */
 let p=s.pets.get(d.id);if(!p){const live=[...s.pets.values()].filter(x=>!x.leaving),max=Number(d.max)||5;if(live.length>=max)leave(s,live.sort((a,b)=>a.until-b.until)[0]);
  p={n:el('lm-pet'),fig:el('lm-fig'),sh:el('lm-shadow'),mood:el('lm-mood','img'),tag:el('lm-tag'),phase:rnd(0,4),busy:0};p.n.append(p.sh,p.fig,p.mood,p.tag);p.d=d;p.goal=place(s,size(s,d),max);const left=p.goal<s.W/2;p.x=age?p.goal:left?-size(s,d).w:s.W+size(s,d).w;s.pets.set(d.id,p);s.root.append(p.n);dress(s,p,d)}
 if(p.leaving)p.goal=place(s,p.z,Number(d.max)||5);p.leaving=false;p.until=performance.now()+stay-age*1000;if(!s.raf){s.last=performance.now();s.raf=requestAnimationFrame(()=>frame(s))}
 if(age){dress(s,p,d);return}if(known)dress(s,p,{...p.d,name:d.name,owner:d.owner});act(s,p,d)}
const ITEM={water:'water',feed:'food',pet:'pet',wash:'wash',train:'train'};
const later=(p,ms,f)=>setTimeout(()=>{if(p.n.isConnected)f()},ms);
function act(s,p,d){const my=++p.busy,ok=f=>()=>{if(p.busy===my)f()},walk=Math.abs(p.x-p.goal)/s.W>.03?Math.min(3200,Math.abs(p.x-p.goal)/(s.W*.2)*1000):0;
 later(p,walk,ok(()=>{const it=ITEM[d.action];
  if(it){item(s,p,it,d);snd(s,d.action==='pet'?'pet':d.action);later(p,1500,ok(()=>{dress(s,p,d,true);talk(s,p,pick(d.action==='train'?TRAIN[d.stat]||TRAIN.power:LINES[d.action]));p.jump=performance.now();if(d.grown)grow(s,p,d)}));later(p,5200,ok(()=>dress(s,p,d)))}
  else if(d.action==='call'){dress(s,p,d);talk(s,p,pick(NEED[d.mood]||NEED.thirsty),5200);snd(s,'call');p.shake=performance.now()}
  else{dress(s,p,d,!d.mood&&!pot(d));talk(s,p,pick(d.mood&&NEED[d.mood]||LINES[d.action]||LINES.show));snd(s,'pet');p.jump=performance.now();later(p,3200,ok(()=>dress(s,p,d)))}}))}
function talk(s,p,text,ms=3600){p.say&&p.say.remove();const b=p.say=el('lm-say');b.textContent=text;b.style.fontSize=s.c.nameSize*.92+'px';p.n.append(b);const w=b.offsetWidth,top=(pot(p.d)?p.z.h*.4:0)-b.offsetHeight*1.05;const abs=p.x-p.z.w/2,want=p.mood.style.display==='block'?-w*.55:(p.z.w-w)/2;b.style.left=lim(want,6-abs,s.W-w-6-abs)+'px';b.style.top=Math.max(top,-(s.H-p.z.h-p.z.tag)+2)+'px';
 b.animate([{transform:'scale(.3)',opacity:0},{transform:'scale(1.12)',opacity:1,offset:.07},{transform:'none',opacity:1,offset:.12},{opacity:1,offset:.92},{opacity:0}],{duration:ms,fill:'forwards'}).onfinish=()=>b.remove()}
function item(s,p,name,d){const z=p.z,g=z.w*.62,i=el('lm-item','img');i.src=IMG('item-'+name);const top=pot(d)?z.h*.12:d.stage==='baby'?-z.h*.05:-z.h*.02;i.style.cssText=`width:${g}px;left:${name==='water'?-g*.42:(z.w-g)/2}px;top:${name==='train'?z.h*.2:top}px`;p.n.append(i);
 const K={water:[{transform:'translateY(-30px)',opacity:0},{transform:'none',opacity:1,offset:.15},{transform:'rotate(24deg)',opacity:1,offset:.35},{transform:'rotate(24deg)',opacity:1,offset:.85},{transform:'none',opacity:0}],food:[{transform:'translateY(-60px)',opacity:0},{transform:'none',opacity:1,offset:.2},{transform:`translateY(${z.h*.3}px) scale(.75)`,opacity:1,offset:.6},{transform:`translateY(${z.h*.34}px) scale(.1)`,opacity:0}],
  train:[{transform:'translateY(40px)',opacity:0},{transform:'translateY(20px)',opacity:1,offset:.12},{transform:`translateY(${-z.h*.3}px)`,offset:.3},{transform:'translateY(20px)',offset:.48},{transform:`translateY(${-z.h*.3}px)`,offset:.66},{transform:'translateY(20px)',opacity:1,offset:.88},{transform:'translateY(40px)',opacity:0}],
  wash:[{transform:'translateY(0)',opacity:0},{transform:'translate(-20%,10%) rotate(-14deg)',opacity:1,offset:.15},{transform:`translate(20%,${z.h*.25}px) rotate(14deg)`,offset:.4},{transform:`translate(-20%,${z.h*.4}px) rotate(-14deg)`,offset:.65},{transform:`translate(0,${z.h*.3}px)`,opacity:1,offset:.9},{opacity:0}],pet:[{transform:'scale(.2)',opacity:0},{transform:'scale(1.15)',opacity:1,offset:.25},{transform:'scale(.95)',offset:.45},{transform:'scale(1.15)',opacity:1,offset:.7},{transform:'translateY(-50px) scale(1.3)',opacity:0}]}[name];
 i.animate(K,{duration:name==='train'?2000:1700,easing:'ease-in-out',fill:'forwards'}).onfinish=()=>i.remove();
 const C={water:'#5db8ff',food:'#8a5a2a',wash:'#e9fbff',pet:'#ff5d7e',train:'#cfeaff'}[name];for(let k=0;k<14;k++){const b=el('lm-bit'),r=rnd(5,name==='wash'?20:11);b.style.cssText=`width:${r}px;height:${r}px;border-radius:50%;background:${C};border:2px solid #0004;opacity:0`;p.n.append(b);const x=z.w*rnd(.3,.7),y=pot(d)?z.h*.5:z.h*rnd(.12,.5);b.animate([{transform:`translate(${x}px,${y}px)`,opacity:1},{transform:`translate(${x+rnd(-50,50)}px,${y+(name==='water'||name==='food'?z.h*.3:-z.h*.25)}px)`,opacity:0}],{duration:rnd(600,1000),delay:300+k*75,easing:'ease-in'}).onfinish=()=>b.remove()}}
function grow(s,p,d){snd(s,'grow');const z=p.z,t=el('lm-pop');t.textContent='LEVEL UP!';t.style.fontSize=s.c.nameSize*1.5+'px';p.n.append(t);const x=(z.w-t.offsetWidth)/2;t.animate([{transform:`translate(${x}px,${z.h*.5}px) scale(.2)`,opacity:0},{transform:`translate(${x}px,${z.h*.3}px) scale(1.2)`,opacity:1,offset:.2},{transform:`translate(${x}px,${z.h*.24}px)`,opacity:1,offset:.8},{transform:`translate(${x}px,${z.h*.1}px)`,opacity:0}],{duration:2600}).onfinish=()=>t.remove();p.fig.animate([{transform:'scale(.5)',filter:'brightness(3)'},{transform:'scale(1.15)',filter:'brightness(1.6)',offset:.5},{transform:'none',filter:'brightness(1)'}],{duration:800});
 for(let k=0;k<30;k++){const b=el('lm-bit');b.style.cssText=`width:9px;height:14px;background:${pick(['#ff4d5e','#ffd23f','#3aa0ff','#8ddc4f','#ff6fc4'])}`;p.n.append(b);const a=rnd(0,6.3),r=rnd(.3,.9)*z.h*.6;b.animate([{transform:`translate(${z.w/2}px,${z.h*.5}px)`,opacity:1},{transform:`translate(${z.w/2+Math.cos(a)*r}px,${z.h*.45+Math.sin(a)*r}px) rotate(${rnd(-600,600)}deg)`,opacity:0}],{duration:rnd(900,1700),easing:'cubic-bezier(.1,.7,.4,1)'}).onfinish=()=>b.remove()}}
function leave(s,p){if(p.leaving)return;p.leaving=true;p.busy++;p.say&&p.say.remove();p.goal=p.x<s.W/2?-p.z.w:s.W+p.z.w}
function frame(s){const now=performance.now(),dt=Math.min(.1,(now-s.last)/1000);s.last=now;
 for(const[id,p]of s.pets){if(!p.leaving&&now>p.until)leave(s,p);const gap=p.goal-p.x,step=s.W*.2*dt,walking=Math.abs(gap)>1;p.x+=Math.abs(gap)<step?gap:Math.sign(gap)*step;
  if(p.leaving&&Math.abs(p.goal-p.x)<2){p.n.remove();s.pets.delete(id);continue}
  const jar=pot(p.d),w=now/(walking?95:520)+p.phase;let y=0,rot=0,ky=1;if(walking){y=Math.abs(Math.sin(w))*p.z.h*.045;rot=Math.sin(w)*5+(jar?0:Math.sign(gap)*4)}else{ky=1+Math.sin(w)*.012;rot=Math.sin(w*.5)*(jar?.6:1.6)}
  const j=(now-(p.jump||-9e9))/1000;if(j<1){y+=Math.abs(Math.sin(j*Math.PI*2))*p.z.h*.1;}const k=(now-(p.shake||-9e9))/1000;if(k<1.2)rot+=Math.sin(k*38)*6*(1.2-k);
  p.n.style.transform=`translateX(${p.x-p.z.w/2}px)`;p.fig.style.transform=`translateY(${-y}px) rotate(${rot}deg) scaleY(${ky})`}
 s.raf=s.pets.size?requestAnimationFrame(()=>frame(s)):0}
function stop(e){const s=S[e.id];if(s){cancelAnimationFrame(s.raf);s.raf=0;s.pets.clear();s.root.replaceChildren()}}
const hosts=page=>(page&&page.elements||[]).filter(e=>e.type==='leekmates'&&!e.hidden).map(e=>[e,document.querySelector(`[data-mate="${CSS.escape(e.id)}"]`)]).filter(x=>x[1]);
/* Seite neu geoeffnet: Lauche, die gerade im Bild waeren, gleich hinstellen */
function resume(get,d){const evs=new Map();let fight=null;for(const e of d.events||[])if(e.event_type==='leekmates'&&e.data){if(e.value==='arena')fight=e;else evs.set(e.data.id,e)}const t=performance.now();const run=n=>{const hs=hosts(get());if(!hs.length){if(n<40)setTimeout(()=>run(n+1),250);return}
 if(fight&&fight.data.phase!=='stop'){const age=d.time-fight.created_at+(performance.now()-t)/1000;if(age<fight.data.seconds+1){hs.forEach(([x,h])=>W3ARENA.step(mount(x,h),fight.data,age));return}}
 for(const e of evs.values()){const age=Math.max(.01,d.time-e.created_at)+(performance.now()-t)/1000;if(age<(Number(e.data.stay)||25)-3)hs.forEach(([x,h])=>{const s=mount(x,h);if(!s.pets.has(e.data.id))show(s,e.data,age)})}};if((evs.size||fight)&&d.time)run(0)}
const SAMPLE=[['Anna','twitch','Sir Leek','adult','',['arms-muscle-down-classic','legs-racer-classic','body-straight-classic','leaf-fan-classic','eyes-goggle','mouth-grin','brain-glasses']],['Lena','youtube','Pinky','adult','thirsty',['arms-normal-down-pink','legs-normal-pink','body-pear-pink','leaf-wilted-pink','eyes-mood_sad','mouth-mood_thirsty']],['Kiwi_22','kick',"Kiwi_22's leek",'sprout','',['stage-sprout']]];
function still(e){const s=S[e.id];if(!s||s.pets.size)return;s.c={...s.c,volume:0};SAMPLE.forEach(([owner,platform,name,stage,mood,layers])=>show(s,{id:owner,owner,platform,name,stage,mood,layers,action:'show',stay:86400,max:5},.01))}
const clearPets=s=>{cancelAnimationFrame(s.raf);s.raf=0;s.pets.forEach(p=>{p.busy++;p.n.remove()});s.pets.clear()};
return{DEF,cfg,css,state:S,kit:{el,IMG,load,names,rnd,pick,lim,clearPets,audio:()=>ac=ac||new AudioContext()},html:e=>`<div class="lm-host" data-mate="${String(e.id).replace(/[^\w-]/g,'')}"></div>`,mount:page=>hosts(page).map(([e,h])=>mount(e,h)),push:(page,ev)=>{if(ev.event_type==='leekmates'&&ev.data)if(ev.value==='arena')hosts(page).forEach(([e,h])=>W3ARENA.step(mount(e,h),ev.data));else hosts(page).forEach(([e,h])=>show(mount(e,h),ev.data))},resume,still,stop};
})();
