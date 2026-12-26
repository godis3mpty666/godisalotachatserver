(()=>{/* Editor-Teil des Elements "Bombe": Knopf, Vorschau, Einstellungen */
const X=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
W3BOMB.css();
const last=document.querySelector('[data-add="bauchbinde"]')||document.querySelector('[data-add="sound"]');
if(last){const b=document.createElement('button');b.dataset.add='bombe';b.textContent=L('+ Bombe','+ Bomb');last.after(b);
 b.onclick=()=>{if(!page)return;const e={id:uid(),type:'bombe',name:'Bombe',x:0,y:0,w:page.width,h:page.height,z:page.elements.length+1,text:'',src:'',font:'Segoe UI',fontSize:54,color:'#ffffff',background:'rgba(0,0,0,0)',backgroundColor:'#000000',backgroundOpacity:100,borderRadius:0,align:'left',visibility:'static',duration:6,delay:0,interval:600,inEffect:'fade',outEffect:'fade',platform:'twitch',event:'follow',bomb:Object.assign({},W3BOMB.DEF)};page.elements.push(e);selected=e.id;render()}}
const _c=content;content=function(e){return e&&e.type==='bombe'?W3BOMB.html(e):_c.apply(this,arguments)};
const refresh=()=>{if(page){W3BOMB.mount(page);page.elements.filter(e=>e.type==='bombe').forEach(W3BOMB.still)}};
const _r=render;render=function(){const r=_r.apply(this,arguments);try{refresh()}catch(x){console.error(x)}return r};
let built='';
function panel(){const ef=q('elementFields'),e=selected&&current(),on=!!(e&&e.type==='bombe');
 if(on)ef.querySelectorAll(':scope > details.group').forEach(d=>{if(['Inhalt','Darstellung','Anzeige & Auslöser','Chroma Key (Greenscreen)','Schatten'].includes(d.querySelector('summary')?.dataset.de))d.classList.add('ltHide')});
 let g=q('w3bombGroup');if(!g){g=document.createElement('details');g.className='group card';g.id='w3bombGroup';g.open=true;g.innerHTML=`<summary data-de="Bombe" data-en="Bomb">${L('Bombe','Bomb')}</summary><div class="groupBody"></div>`;const lay=[...ef.querySelectorAll(':scope > details.group')].find(d=>d.querySelector('summary')?.dataset.de==='Position & Größe');lay?lay.after(g):ef.append(g);
  for(const t of['input','change'])g.addEventListener(t,ev=>{ev.stopPropagation();apply(ev.target)},true)}
 g.classList.toggle('ltHide',!on);const key=on?e.id+L('de','en'):'';if(key===built)return;built=key;if(on)build(g.querySelector('.groupBody'),e)}
function build(body,e){const c=W3BOMB.cfg(e),f=(k,t,type,x='')=>`<label class="field"><span>${t}</span><input type="${type}" data-k="${k}" value="${X(c[k])}" ${x}></label>`;
 body.innerHTML=f('size',L('Größe der Bombe','Bomb size'),'number','min="40" max="900"')+f('fontSize',L('Schriftgröße Name','Name font size'),'number','min="10" max="300"')+f('textColor',L('Farbe Name','Name colour'),'color')+f('accent',L('Farbe Glühen','Glow colour'),'color')+f('volume',L('Lautstärke (0 = aus)','Volume (0 = off)'),'range','min="0" max="100"')+f('boomText',L('Text bei Explosion','Explosion text'),'text','maxlength="60"')+`<label><input type="checkbox" data-k="hint"${c.hint?' checked':''}> ${L('Befehl unter dem Namen zeigen','Show command below the name')}</label>`+f('hintText',L('Befehlstext','Command text'),'text','maxlength="80"')+`<button type="button" data-act="demo">▶ ${L('Vorschau','Preview')}</button><p class="muted" style="font-size:11px">${L('Der Elementrahmen ist der Flugbereich. Gesteuert wird die Bombe vom Plugin Bombalot. Speichern nicht vergessen.','The element frame is the flight area. The Bombalot plugin controls the bomb. Remember to save.')}</p>`;
 body.querySelector('[data-act]').onclick=ev=>{ev.preventDefault();const e=current();if(e)W3BOMB.demo(e)}}
function apply(t){const e=current(),k=t.dataset.k;if(!e||e.type!=='bombe'||!k)return;e.bomb=Object.assign({},e.bomb||{});e.bomb[k]=t.type==='checkbox'?t.checked:['number','range'].includes(t.type)?Number(t.value):t.value;W3BOMB.stop(e);refresh()}
const _f=fillElement;fillElement=function(){const r=_f.apply(this,arguments);try{panel()}catch(x){console.error(x)}return r};
if(page&&q('stage'))try{render()}catch(x){}
})();
