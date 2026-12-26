(()=>{/* Editor-Teil des Elements "Leek Run" */
W3LEEK.css();
const last=document.querySelector('[data-add="bombe"]')||document.querySelector('[data-add="sound"]');
if(last){const b=document.createElement('button');b.dataset.add='leekrun';b.textContent='+ Leek Run';last.after(b);
 b.onclick=()=>{if(!page)return;const h=Math.min(page.height,560);const e={id:uid(),type:'leekrun',name:'Leek Run',x:0,y:page.height-h,w:page.width,h,z:page.elements.length+1,text:'',src:'',font:'Segoe UI',fontSize:26,color:'#ffffff',background:'rgba(0,0,0,0)',backgroundColor:'#000000',backgroundOpacity:100,borderRadius:0,align:'left',visibility:'static',duration:6,delay:0,interval:600,inEffect:'fade',outEffect:'fade',platform:'twitch',event:'follow',leekrun:Object.assign({},W3LEEK.DEF)};page.elements.push(e);selected=e.id;render()}}
const _c=content;content=function(e){return e&&e.type==='leekrun'?W3LEEK.html(e):_c.apply(this,arguments)};
const refresh=()=>{if(page){W3LEEK.mount(page);page.elements.filter(e=>e.type==='leekrun').forEach(W3LEEK.still)}};
const _r=render;render=function(){const r=_r.apply(this,arguments);try{refresh()}catch(x){console.error(x)}return r};
let built='';
function panel(){const ef=q('elementFields'),e=selected&&current(),on=!!(e&&e.type==='leekrun');
 if(on)ef.querySelectorAll(':scope > details.group').forEach(d=>{if(['Inhalt','Darstellung','Anzeige & Auslöser','Chroma Key (Greenscreen)','Schatten'].includes(d.querySelector('summary')?.dataset.de))d.classList.add('ltHide')});
 let g=q('w3leekGroup');if(!g){g=document.createElement('details');g.className='group card';g.id='w3leekGroup';g.open=true;g.innerHTML='<summary>Leek Run</summary><div class="groupBody"></div>';const lay=[...ef.querySelectorAll(':scope > details.group')].find(d=>d.querySelector('summary')?.dataset.de==='Position & Größe');lay?lay.after(g):ef.append(g);
  for(const t of['input','change'])g.addEventListener(t,ev=>{ev.stopPropagation();apply(ev.target)},true)}
 g.classList.toggle('ltHide',!on);const key=on?e.id+L('de','en'):'';if(key===built)return;built=key;if(!on)return;const c=W3LEEK.cfg(e),f=(k,t,type,x)=>`<label class="field"><span>${t}</span><input type="${type}" data-k="${k}" value="${c[k]}" ${x}></label>`;
 g.querySelector('.groupBody').innerHTML=f('volume',L('Lautstärke (0 = aus)','Volume (0 = off)'),'range','min="0" max="100"')+f('trackOpacity',L('Deckkraft der Rennbahn','Track opacity'),'range','min="0" max="100"')+f('nameSize',L('Schriftgröße der Namen','Name font size'),'number','min="10" max="60"')+`<label><input type="checkbox" data-k="crowd"${c.crowd?' checked':''}> ${L('Publikum zeigen','Show the crowd')}</label><p class="muted" style="font-size:11px">${L('Der Elementrahmen ist die Rennbahn. Ein ganzes Rennen siehst du im Dashboard unter Games mit „Im Browser testen“. Speichern nicht vergessen.','The element frame is the race track. Watch a full race in the dashboard under Games with “Test in browser”. Remember to save.')}</p>`}
function apply(t){const e=current(),k=t.dataset.k;if(!e||e.type!=='leekrun'||!k)return;e.leekrun=Object.assign({},e.leekrun||{});e.leekrun[k]=t.type==='checkbox'?t.checked:Number(t.value);W3LEEK.stop(e);refresh()}
const _f=fillElement;fillElement=function(){const r=_f.apply(this,arguments);try{panel()}catch(x){console.error(x)}return r};
if(page&&q('stage'))try{render()}catch(x){}
})();
