(()=>{/* Editor-Teil des Elements "Leekmates" */
W3MATE.css();
const last=document.querySelector('[data-add="leekrun"]')||document.querySelector('[data-add="sound"]');
if(last){const b=document.createElement('button');b.dataset.add='leekmates';b.textContent='+ Leekmates';last.after(b);
 b.onclick=()=>{if(!page)return;const h=Math.min(page.height,440);const e={id:uid(),type:'leekmates',name:'Leekmates',x:0,y:page.height-h,w:page.width,h,z:page.elements.length+1,text:'',src:'',font:'Segoe UI',fontSize:26,color:'#ffffff',background:'rgba(0,0,0,0)',backgroundColor:'#000000',backgroundOpacity:100,borderRadius:0,align:'left',visibility:'static',duration:6,delay:0,interval:600,inEffect:'fade',outEffect:'fade',platform:'twitch',event:'follow',leekmates:Object.assign({},W3MATE.DEF)};page.elements.push(e);selected=e.id;render()}}
const _c=content;content=function(e){return e&&e.type==='leekmates'?W3MATE.html(e):_c.apply(this,arguments)};
const refresh=()=>{if(page){W3MATE.mount(page);page.elements.filter(e=>e.type==='leekmates').forEach(W3MATE.still)}};
const _r=render;render=function(){const r=_r.apply(this,arguments);try{refresh()}catch(x){console.error(x)}return r};
let built='';
function panel(){const ef=q('elementFields'),e=selected&&current(),on=!!(e&&e.type==='leekmates');
 if(on)ef.querySelectorAll(':scope > details.group').forEach(d=>{if(['Inhalt','Darstellung','Anzeige & Auslöser','Chroma Key (Greenscreen)','Schatten'].includes(d.querySelector('summary')?.dataset.de))d.classList.add('ltHide')});
 let g=q('w3mateGroup');if(!g){g=document.createElement('details');g.className='group card';g.id='w3mateGroup';g.open=true;g.innerHTML='<summary>Leekmates</summary><div class="groupBody"></div>';const lay=[...ef.querySelectorAll(':scope > details.group')].find(d=>d.querySelector('summary')?.dataset.de==='Position & Größe');lay?lay.after(g):ef.append(g);
  for(const t of['input','change'])g.addEventListener(t,ev=>{ev.stopPropagation();apply(ev.target)},true)}
 g.classList.toggle('ltHide',!on);const key=on?e.id+L('de','en'):'';if(key===built)return;built=key;if(!on)return;const c=W3MATE.cfg(e),f=(k,t,type,x)=>`<label class="field"><span>${t}</span><input type="${type}" data-k="${k}" value="${c[k]}" ${x}></label>`;
 g.querySelector('.groupBody').innerHTML=f('volume',L('Lautstärke (0 = aus)','Volume (0 = off)'),'range','min="0" max="100"')+f('size',L('Größe der Lauche','Leek size'),'range','min="30" max="100"')+f('nameSize',L('Schriftgröße der Namen','Name font size'),'number','min="10" max="60"')+`<p class="muted" style="font-size:11px">${L('Im Elementrahmen laufen die Lauche herum. Eine Vorführung startest du im Dashboard unter Games mit „Im Browser testen“. Speichern nicht vergessen.','The leeks walk around inside the element frame. Start a demo in the dashboard under Games with “Test in browser”. Remember to save.')}</p>`}
function apply(t){const e=current(),k=t.dataset.k;if(!e||e.type!=='leekmates'||!k)return;e.leekmates=Object.assign({},e.leekmates||{});e.leekmates[k]=t.type==='checkbox'?t.checked:Number(t.value);W3MATE.stop(e);refresh()}
const _f=fillElement;fillElement=function(){const r=_f.apply(this,arguments);try{panel()}catch(x){console.error(x)}return r};
if(page&&q('stage'))try{render()}catch(x){}
})();
