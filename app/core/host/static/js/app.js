
const $ = (s, el=document) => el.querySelector(s);
const $$ = (s, el=document) => Array.from(el.querySelectorAll(s));
const page = $("#app")?.dataset.page || "dashboard";
let settingsCache = null;
let statusCache = null;
let internalNavigation = false;
let shutdownInProgress = false;
// Startup timing can be tuned here without editing the splash markup or CSS.
const STARTUP_SPLASH={minVisibleMs:800,fadeInMs:350,fadeOutMs:250,videoPlaybackRate:.78};
const windowsColorScheme=window.matchMedia?.("(prefers-color-scheme: light)");
let selectedColorScheme="system";
const COLOR_SCHEMES=["system","dark","light","neon","purple","ocean","forest","custom"];
const DEFAULT_CUSTOM_COLORS={background:"#070914",panel:"#111421",text:"#f7f8ff",accent:"#865cff",secondary:"#5fd7ff"};
function applyColorScheme(value,customColors=null){
  selectedColorScheme=COLOR_SCHEMES.includes(String(value))?String(value):"system";
  const effective=selectedColorScheme==="system"?(windowsColorScheme?.matches?"light":"dark"):selectedColorScheme;
  document.documentElement.dataset.colorScheme=effective;
  for(const name of ["--bg","--panel","--panel2","--soft","--line","--text","--muted","--purple","--cyan"])document.documentElement.style.removeProperty(name);
  if(effective==="custom"){
    const colors={...DEFAULT_CUSTOM_COLORS,...(customColors||{})};
    document.documentElement.style.setProperty("--bg",colors.background);
    document.documentElement.style.setProperty("--panel",colors.panel);
    document.documentElement.style.setProperty("--panel2",colors.panel);
    document.documentElement.style.setProperty("--soft",colors.panel);
    document.documentElement.style.setProperty("--line",colors.secondary);
    document.documentElement.style.setProperty("--text",colors.text);
    document.documentElement.style.setProperty("--muted",colors.text);
    document.documentElement.style.setProperty("--purple",colors.accent);
    document.documentElement.style.setProperty("--cyan",colors.secondary);
  }
  try{localStorage.setItem("godisalotachat.colorScheme",JSON.stringify({scheme:selectedColorScheme,custom_colors:customColors||{}}));}catch(_){}
}
function normalizedVolume(value){const number=Number(value);return Number.isFinite(number)?Math.max(0,Math.min(100,number)):100;}
try{const stored=JSON.parse(localStorage.getItem("godisalotachat.colorScheme")||"{}");applyColorScheme(stored.scheme||"system",stored.custom_colors);}catch(_){applyColorScheme("system");}
windowsColorScheme?.addEventListener?.("change",()=>{if(selectedColorScheme==="system")applyColorScheme("system");});

function prepareStartupSplash(){
  const splash=$("#startupSplash");
  let alreadyShown=false;
  try{alreadyShown=sessionStorage.getItem("godisalotachat.startupSplashShown")==="1";}catch(_){}
  if(splash&&alreadyShown){splash.remove();return;}
  if(splash){
    try{sessionStorage.setItem("godisalotachat.startupSplashShown","1");}catch(_){}
    splash.style.setProperty("--splash-fade-in",`${STARTUP_SPLASH.fadeInMs}ms`);
    splash.style.setProperty("--splash-fade-out",`${STARTUP_SPLASH.fadeOutMs}ms`);
  }
  const video=$("#startupKonterfei");
  if(!video)return;
  video.playbackRate=STARTUP_SPLASH.videoPlaybackRate;
  video.play().catch(()=>{});
}
async function finishStartupSplash(){
  const splash=$("#startupSplash");
  if(!splash)return;
  const elapsed=performance.now()-Number(window.STARTUP_SPLASH_STARTED||0);
  const remaining=Math.max(0,STARTUP_SPLASH.minVisibleMs-elapsed);
  if(remaining)await new Promise(resolve=>setTimeout(resolve,remaining));
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  splash.classList.add("isLeaving");
  await new Promise(resolve=>setTimeout(resolve,STARTUP_SPLASH.fadeOutMs+80));
  splash.remove();
}
prepareStartupSplash();

function persistMainWindowState(){
  if(page!=="dashboard")return;
  try{
    const state={
      x:Math.round(window.screenX),y:Math.round(window.screenY),
      width:Math.round(window.outerWidth),height:Math.round(window.outerHeight),
      maximized:window.outerWidth>=screen.availWidth-16&&window.outerHeight>=screen.availHeight-16,
    };
    navigator.sendBeacon("/api/ui-window-state",new Blob([JSON.stringify(state)],{type:"application/json"}));
  }catch(_){ }
}
window.addEventListener("beforeunload",persistMainWindowState);
const TESTER_CREDITS = [
  {name:"JunesGo",links:[
    {label:"Twitch",url:"https://www.twitch.tv/junesgo",icon:"twitch"}
  ]}
];

function dashboardNavItems(){
  return [
    ["dashboard","Dashboard","/"],["platforms","Plattformen","/plattformen"],["chat","Chat","/chat"],["obs_meld","OBS/Meld Integration","/obs-meld-integration"],["w3brows3r","w3bbrows3r","/w3bbrows3r"],
    ["info3ditor","Info3ditor","/info3ditor"],["gam3pick3r","gam3pick3r","/gam3pick3r"],["chattim3r","Chattim3r","/chattim3r"],["commands","commands","/commands"],["games","Games","/games"],["plugins","Plugins","/plugins"],["modalot","Modalot","/modalot"],["easyslider","3asyslid3r","/3asyslid3r"],["endstream","3ndstr3am","/3ndstr3am"],["settings",L("Einstellungen","Settings"),"/einstellungen"],["tutorials","Tutorials","/tutorials"],["dev","DEV","/dev"]
  ];
}

function nav(active){
  const items = dashboardNavItems();
  const issueUrl = "https://github.com/godis3mpty666/godisalotachatserver/issues/new?title=" + encodeURIComponent("[Feedback] ") + "&body=" + encodeURIComponent("**Was ist passiert oder was soll verbessert werden?**\n\n\n**So kann man es nachstellen (bei einem Bug):**\n1. \n2. \n\n**Version:** " + (window.WEB_VERSION || "unbekannt") + "\n\n**Zusätzliche Infos / Screenshots:**\n");
  const credits = [
    ["Twitch","https://twitch.tv/godis3mpty","twitch"],
    ["Discord","https://discord.gg/vtBuyrNtE","discord"],
    ["Ko-fi","https://ko-fi.com/godis3mpty","ko-fi"]
  ];
  const testers = TESTER_CREDITS.map(tester=>[tester.name,tester.links[0]?.url||"#",tester.links[0]?.icon||""]);
  return `<aside class="sidebar"><div class="brand"><div class="logo"></div><div><h1>godisalotachat</h1><div class="ver">Ver. ${window.WEB_VERSION}</div></div><div class="webbased">webbased</div></div><div class="sideStatus" id="sideStatus" aria-label="${L("Plattformstatus","Platform status")}"></div><nav class="nav">${items.map(i=>`<a class="${active===i[0]?'active':''}" href="${i[2]}" data-nav="${i[0]}">${navIconSvg(i[0])}<span class="navText">${i[1]}</span></a>`).join("")}</nav><section class="credits" aria-label="Credits und Community"><div class="creditsLabel">Credits & Community</div><div class="creditsLinks">${credits.map(i=>`<a class="externalBrowserLink" href="${i[1]}" target="_blank" rel="noopener noreferrer"><img src="/platform-icon/${i[2]}" alt=""><span>${i[0]}</span><span class="externalArrow" aria-hidden="true">↗</span></a>`).join("")}</div><button type="button" class="testersButton" id="openTesters"><img src="/platform-icon/twitch" alt=""><span>${L("Tester","Testers")}</span></button><a class="feedbackLink externalBrowserLink" href="${issueUrl}" target="_blank" rel="noopener noreferrer"><span class="feedbackIcon" aria-hidden="true">!</span><span><b>Feedback senden</b><small>Bug oder Idee auf GitHub</small></span><span class="externalArrow" aria-hidden="true">↗</span></a></section></aside><div class="testersModal" id="testersModal" hidden><div class="testersBackdrop" data-close-testers></div><section class="testersDialog" role="dialog" aria-modal="true" aria-labelledby="testersTitle"><div class="testersHead"><div><div class="creditsLabel">Credits</div><h2 id="testersTitle">${L("Tester","Testers")}</h2></div><button type="button" class="secondary" data-close-testers>${L("Schließen","Close")}</button></div><div class="testersList">${testers.map(i=>`<a class="testerEntry externalBrowserLink" href="${i[1]}" target="_blank" rel="noopener noreferrer"><img src="/platform-icon/${i[2]}" alt="Twitch"><span><b>${i[0]}</b><small>twitch.tv/${i[0].toLowerCase()}</small></span><span class="externalArrow" aria-hidden="true">↗</span></a>`).join("")}</div></section></div>`;
}
function shell(active, title, sub, body){
  $("#app").innerHTML = `<div class="layout">${nav(active)}<main class="content"><div class="top"><div><h2>${title}</h2><div class="sub">${sub||""}</div></div><div class="topActions"><label class="languagePicker"><span>Sprache</span><select id="appLanguage" aria-label="Sprache"><option value="de" data-i18n-skip>Deutsch</option><option value="en" data-i18n-skip>English</option></select></label>${window.__gcaShim?`<a class="btn secondary accountBtn" href="/_gca/account" title="${L("Passwort und Konto","Password and account")}">${L("Konto","Account")}</a>`:""}<button type="button" id="shutdownApp" class="shutdownBtn" title="${window.__gcaShim?L("Von diesem Browser abmelden","Log out of this browser"):"EXE schließen"}">${window.__gcaShim?L("Abmelden","Logout"):"Beenden"}</button></div></div>${body}</main></div>`;
  const languageSelect=$("#appLanguage");
  if(languageSelect){
    languageSelect.value=window.APP_LANGUAGE==="en"?"en":"de";
    languageSelect.onchange=async()=>{
      languageSelect.disabled=true;
      const result=await api("/api/language",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({language:languageSelect.value})});
      if(result.ok) location.reload(); else {languageSelect.disabled=false;alert(result.error||"Sprache konnte nicht gespeichert werden.");}
    };
  }
  // [server] Cyber-UI: Einblend-Animation nur beim ersten Aufbau, nicht bei erneutem Rendern derselben Seite.
  const layoutEl=$("#app .layout");
  if(layoutEl){ if(window.__uiShellShown) layoutEl.classList.add("noEnter"); window.__uiShellShown=true; }
  const topActionsEl=$(".topActions");
  if(topActionsEl) topActionsEl.insertAdjacentHTML("afterbegin",`<span class="hudClock" id="hudClock" aria-hidden="true" data-i18n-skip></span><button type="button" class="secondary cmdOpenBtn" id="cmdOpen" title="${L("Seiten durchsuchen","Search pages")} (Strg+K)">${navIconSvg("search")}<span>${L("Suchen","Search")}</span><kbd>Ctrl K</kbd></button>`);
  cyberUiInit();
  wireShutdownButton();
  wireTestersModal();
}
function wireTestersModal(){
  const modal=$("#testersModal"),open=$("#openTesters");
  if(!modal||!open)return;
  const buttonIcon=$("img",open);if(buttonIcon)buttonIcon.remove();
  const list=$(".testersList",modal);
  if(list)list.innerHTML=TESTER_CREDITS.map(tester=>`<div class="testerEntry"><b>${esc(tester.name)}</b><div class="testerLinks">${tester.links.map(link=>`<a class="testerPlatformLink externalBrowserLink" href="${esc(link.url)}" target="_blank" rel="noopener noreferrer" title="${esc(link.label)}" aria-label="${esc(tester.name)} auf ${esc(link.label)}"><img src="/platform-icon/${encodeURIComponent(link.icon)}" alt="${esc(link.label)}"></a>`).join("")}</div></div>`).join("");
  const close=()=>{modal.hidden=true;document.body.classList.remove("modalOpen");open.focus();};
  open.onclick=()=>{modal.hidden=false;document.body.classList.add("modalOpen");const button=$("button[data-close-testers]",modal);if(button)button.focus();};
  $$('[data-close-testers]',modal).forEach(button=>button.onclick=close);
  modal.onkeydown=event=>{if(event.key==="Escape")close();};
}
async function shutdownApp(){
  // [server] Im Server-Betrieb nur abmelden, niemals den Dienst beenden.
  if(window.__gcaShim){ shutdownInProgress = true; location.href = gcaUrl("/_gca/logout"); return; }
  const btn = $("#shutdownApp");
  if(btn && btn.disabled) return;
  if(btn){ btn.disabled = true; btn.textContent = "Schließt…"; }
  shutdownInProgress = true;
  try{
    await api("/api/shutdown",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}",timeoutMs:2500});
  }catch(_){ }
  document.body.innerHTML = `<div class="shutdownScreen"><div><h1>godisalotachat wird geschlossen</h1><p>Dieses Fenster schließt sich gleich automatisch.</p></div></div>`;
  setTimeout(()=>{ try{ window.open("","_self"); window.close(); }catch(_){} },3000);
  setTimeout(()=>{
    document.body.innerHTML = `<div class="shutdownScreen"><div><h1>godisalotachat ist geschlossen</h1><p>Falls der Tab offen bleibt, kannst du ihn schließen.</p></div></div>`;
  },3600);
}
function wireShutdownButton(){
  const btn = $("#shutdownApp");
  if(btn) btn.onclick = shutdownApp;
}
document.addEventListener("click", ev=>{
  const a = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
  if(!a) return;
  if(a.classList.contains("externalBrowserLink")){
    ev.preventDefault();
    openExternal(a.href);
    return;
  }
  try{
    const u = new URL(a.getAttribute("href"), location.href);
    if(u.origin === location.origin && !a.target) internalNavigation = true;
  }catch(_){}
}, true);
window.addEventListener("pagehide", ()=>{
  if(shutdownInProgress || internalNavigation) return;
  // Closing or suspending the UI must never stop the backend, plugins, or overlays.
});
// [server] Unterpfad-Unterstuetzung (Gateway setzt window.__GCA_PREFIX, lokal leer).
function gcaUrl(u){ return (window.__gcaFix ? window.__gcaFix(u) : u); }
function gcaHere(){ const p=window.__GCA_PREFIX||""; let path=location.pathname; if(p && path.indexOf(p)===0) path=path.slice(p.length)||"/"; return path+location.search; }
// Preserve a recently confirmed Spotify connection through brief status-check failures,
// including a page navigation; explicit disconnects and persistent failures remain visible.
function stabilizeSpotifyStatus(data, now=Date.now()){
  const spotify=data?.platforms?.spotify;
  if(!spotify)return data;
  const key="gca.spotify.lastConnected";
  try{
    if(!spotify.enabled || spotify.main_disconnected_at || /getrennt|disconnected/i.test(String(spotify.detail||""))){sessionStorage.removeItem(key);return data;}
    if(spotify.status==="verbunden"){sessionStorage.setItem(key,String(now));return data;}
    const last=Number(sessionStorage.getItem(key)||0);
    if(last>0 && now>=last && now-last<30000){
      data.platforms.spotify={...spotify,status:"verbunden",detail:spotify.detail||"Spotify-Status wird erneut geprüft"};
    }
  }catch(_){ }
  return data;
}
async function api(url, opts){
  const r=await fetch(url,{cache:"no-store",...(opts||{})});
  let data=null;
  try{ data=await r.json(); }catch(e){ data={ok:false,error:String(e||"Ungültige JSON-Antwort")}; }
  if(!r.ok){ data.ok=false; data.http_status=r.status; data.error=data.error||`HTTP ${r.status}`; }
  return data;
}
api = async function(url, opts){
  opts = opts || {};
  const timeoutMs = Number(opts.timeoutMs || 8000);
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(), timeoutMs);
  try{
    const r=await fetch(url,{cache:"no-store",...opts,signal:controller.signal});
    let data=null;
    try{ data=await r.json(); }catch(e){ data={ok:false,error:String(e||"Ungueltige JSON-Antwort")}; }
    if(!r.ok){ data.ok=false; data.http_status=r.status; data.error=data.error||`HTTP ${r.status}`; }
    if(r.ok && /^\/api\/status(?:[?#]|$)/.test(url)) stabilizeSpotifyStatus(data);
    // [server] Backend kann keinen Browser oeffnen und liefert die Adresse zum Oeffnen im eigenen Browser.
    if(data && data.open_url){ try{ window.open(gcaUrl(String(data.open_url)), "_blank"); }catch(_){} }
    return data;
  }catch(e){
    const aborted = e && e.name === "AbortError";
    return {ok:false,error:aborted ? `Timeout nach ${Math.round(timeoutMs/1000)}s: ${url}` : String(e||"Netzwerkfehler")};
  }finally{
    clearTimeout(timer);
  }
};
// Share simultaneous read-only requests within this page. Never coalesce writes or event queues.
const rawApiRequest=api;
const inFlightReads=new Map();
const shareableReads=new Set(["/api/status","/api/messages","/api/nowplaying"]);
api=function(url,opts){
  if(opts || !shareableReads.has(url))return rawApiRequest(url,opts);
  if(inFlightReads.has(url))return inFlightReads.get(url);
  const pending=rawApiRequest(url,opts).finally(()=>{if(inFlightReads.get(url)===pending)inFlightReads.delete(url);});
  inFlightReads.set(url,pending);
  return pending;
};
async function openExternal(url){
  const res = await api(`/api/open-external?url=${encodeURIComponent(url)}`, {timeoutMs:2500});
  if(!res.ok) window.open(url, "_blank", "noopener,noreferrer");
  return res;
}
async function loadAll(){ [settingsCache,statusCache]=await Promise.all([api("/api/settings"),api("/api/status")]); return {settings:settingsCache,status:statusCache};}
function esc(s){return String(s??"").replace(/[&<>"']/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#039;"}[m]));}
function L(de,en){return window.APP_LANGUAGE==="en"?en:de;}
function LT(value){return window.t?window.t(String(value??"")):String(value??"");}
function localizedStatusValue(value, fallback="not_connected"){
  const raw=String(value||fallback).trim().toLowerCase().replace(/[ _-]+/g," ");
  const key=({
    "verbunden":"connected","connected":"connected","running":"connected",
    "verbindet":"connecting","connecting":"connecting","starting":"connecting",
    "bereit":"ready","ready":"ready",
    "wartet":"waiting","waiting":"waiting","watching":"waiting",
    "inaktiv":"inactive","inactive":"inactive","disabled":"inactive","deaktiviert":"inactive",
    "aktiv":"active","active":"active",
    "getrennt":"disconnected","disconnected":"disconnected","stopped":"disconnected",
    "nicht verbunden":"not_connected","not connected":"not_connected",
    "fehler":"error","error":"error","failed":"error",
  }[raw]||fallback);
  return ({connected:L("Verbunden","Connected"),connecting:L("Verbindet...","Connecting..."),ready:L("Bereit","Ready"),waiting:L("Wartet","Waiting"),inactive:L("Inaktiv","Inactive"),active:L("Aktiv","Active"),disconnected:L("Getrennt","Disconnected"),error:L("Fehler","Error"),not_connected:L("Nicht verbunden","Not connected")}[key]||String(value||""));
}
function localizedStatusDetail(value){
  let text=String(value||"").trim();
  if(!text)return "";
  const pairs=window.APP_LANGUAGE==="en"?[
    // [server] Deutsche Plugin-Meldungen (TikTok, 7D2D, Standardtexte) fuer die englische Oberflaeche.
    [/Zernio API-Key fehlt/g,"Zernio API key missing"],[/Zernio API-Key ungueltig/g,"Zernio API key invalid"],[/Zernio API-Key hat zu wenig Rechte/g,"Zernio API key lacks permissions"],
    [/Zernio meldet eine offene Zahlung/g,"Zernio reports a payment is required"],[/Zernio API nicht erreichbar/g,"Zernio API unreachable"],[/Zernio API antwortet, aber ohne Kontoliste/g,"Zernio API responded without an account list"],
    [/noch keine Konten verknuepft/g,"no accounts linked yet"],[/Achtung: (\d+) Konten, nur (\d+) sind kostenlos/g,"Warning: $1 accounts, only $2 are free"],
    [/warte auf Live-Start/gi,"waiting for live start"],[/warte auf Viewerzahl/gi,"waiting for viewer count"],
    [/Warte auf Gaming-PC \(Waechter nicht verbunden\)/gi,"Waiting for gaming PC (agent not connected)"],
    [/Gaming-PC verbunden, 7D2D-WebSocket nicht erreichbar \(Spiel aus\?\)/gi,"Gaming PC connected, 7D2D WebSocket unreachable (game off?)"],
    [/Verbunden ueber Gaming-PC mit/gi,"Connected via gaming PC to"],[/neuer Versuch in (\d+)\s*s/gi,"retrying in $1 s"],
    [/Verbinde mit/gi,"Connecting to"],[/Verbunden mit/gi,"Connected to"],
    [/Overlay bereit/gi,"Overlay ready"],[/Spotify autorisiert/gi,"Spotify authorized"],[/Spotify-Status unbekannt/gi,"Spotify status unknown"],
    [/Nicht gestartet/gi,"Not started"],[/\bDeaktiviert\b/gi,"Disabled"],
    [/\bMain fehlt(?:\/ungültig)?\b/gi,"Main missing"],[/\bBot fehlt(?:\/ungültig)?\b/gi,"Bot missing"],
    [/\bkein OAuth gespeichert\b/gi,"no OAuth saved"],[/\bOAuth gespeichert\b/gi,"OAuth saved"],
    [/\bnicht verbunden\b/gi,"not connected"],[/\bverbunden\b/gi,"connected"],[/\bgetrennt\b/gi,"disconnected"],
    [/\bfehlt\b/gi,"missing"],[/\bungültig\b/gi,"invalid"],[/\bgespeichert\b/gi,"saved"],[/\bbereit\b/gi,"ready"],
  ]:[
    [/YouTube OAuth OK[^\p{L}\p{N}]*waiting for active livestream chat/giu,"YouTube OAuth OK · wartet auf aktiven Livestream-Chat"],
    [/Reading YouTube live chat via web fallback/gi,"Liest den YouTube-Livechat über den Web-Fallback"],
    [/Reading YouTube live chat/gi,"Liest den YouTube-Livechat"],[/YouTube chat stopped\.?/gi,"YouTube-Chat gestoppt"],
    [/Watching for live start/gi,"Wartet auf den Livestream-Start"],[/Watching\s+(#[^|]+)(\s*\|\s*live=)/gi,"Beobachtet $1$2"],[/Watching\s+(#[^|]+)/gi,"Beobachtet $1"],
    [/Waiting for dashboard/gi,"Wartet auf das Dashboard"],[/Starting/gi,"Wird gestartet"],
    [/Reading\s+(#[^ ]+)\s+as\s+([^·|]+)/gi,"Liest $1 als $2"],[/Reading\s+(@?[^·|]+)/gi,"Liest $1"],
    [/Reconnecting to\s+/gi,"Verbindet erneut mit "],[/Connecting to\s+/gi,"Verbindet mit "],
    [/Waiting for main OBS connection/gi,"Wartet auf die OBS-Hauptverbindung"],[/OBS not connected in main tool/gi,"OBS ist im Haupttool nicht verbunden"],
    [/Meld disabled in platforms/gi,"Meld ist unter Plattformen deaktiviert"],[/Auto connect disabled/gi,"Automatische Verbindung deaktiviert"],
    [/Meld connect failed/gi,"Meld-Verbindung fehlgeschlagen"],[/Meld disconnected/gi,"Meld getrennt"],
    [/Meld is not connected/gi,"Meld ist nicht verbunden"],[/Disconnected/gi,"Getrennt"],
    [/TikTok reading disabled in Platforms/gi,"TikTok-Lesen ist unter Plattformen deaktiviert"],
    [/(@[^ ]+) is currently offline\.?/gi,"$1 ist derzeit offline"],[/(@[^ ]+) stream ended\.?/gi,"Stream von $1 beendet"],
    [/IRC stopped\.?/gi,"IRC gestoppt"],[/Idle\s*\/\s*hidden/gi,"Leerlauf / ausgeblendet"],[/Visible:/gi,"Sichtbar:"],
    [/\blive=false\b/gi,"live=nein"],[/\blive=true\b/gi,"live=ja"],[/\blive=unknown\b/gi,"live=unbekannt"],
    [/timed out/gi,"Zeitüberschreitung"],[/timeout/gi,"Zeitüberschreitung"],
    [/\bMain missing\b/gi,"Hauptkonto fehlt"],[/\bBot missing\b/gi,"Bot fehlt"],
    [/\bno OAuth saved\b/gi,"kein OAuth gespeichert"],[/\bOAuth saved\b/gi,"OAuth gespeichert"],
    [/\bnot connected\b/gi,"nicht verbunden"],[/\bconnected\b/gi,"verbunden"],[/\bdisconnected\b/gi,"getrennt"],
    [/\bmissing\b/gi,"fehlt"],[/\binvalid\b/gi,"ungültig"],[/\bsaved\b/gi,"gespeichert"],[/\bready\b/gi,"bereit"],
    [/\bMain\b/g,"Hauptkonto"],
  ];
  for(const [pattern,replacement] of pairs)text=text.replace(pattern,replacement);
  return LT(text);
}
function localizedPlatformStatus(cfg,includeDetail=true){
  const state=localizedStatusValue(cfg?.status,cfg?.enabled===false?"inactive":"not_connected");
  let detail=includeDetail?localizedStatusDetail(cfg?.detail):"";
  if(includeDetail&&cfg&&(cfg.main_status||cfg.bot_status)&&/\b(?:Main|Hauptkonto|Bot)\b/i.test(String(cfg.detail||""))){
    const mainOk=String(cfg.main_status||"").toLowerCase()==="verbunden";
    const botOk=String(cfg.bot_status||"").toLowerCase()==="verbunden";
    detail=`${L("Hauptkonto","Main")} ${mainOk?"OK":L("fehlt","missing")} · Bot ${botOk?"OK":L("fehlt","missing")}`;
    // [server] Live-Angabe (Live/Offline) beim Ersetzen nicht verlieren (TikTok/YouTube).
    if(cfg.live_state) detail+=` · ${localizedStatusDetail(cfg.live_state)}`;
  }
  return detail&&detail.toLocaleLowerCase()!==state.toLocaleLowerCase()?`${state} · ${detail}`:state;
}
function localizedPluginStatus(plugin){
  const state=String(plugin.state||"").toLowerCase();
  const label=localizedStatusValue(state||"ready","ready");
  const message=localizedStatusDetail(plugin.message||"").trim();
  return message?`${label} - ${message}`:label;
}
function userColor(platform,user){let h=2166136261;for(const c of `${platform}:${user}`){h^=c.charCodeAt(0);h=Math.imul(h,16777619)}return `hsl(${Math.abs(h)%360} 78% 68%)`;}
function platformMark(p){return ({twitch:"Twitch",tiktok:"TikTok",youtube:"YouTube",kick:"Kick"}[p]||p);}
function platformBadge(p){return p==="bot"?`<span class="chatPlatform"><img src="/static/img/app.png" alt="Bot"></span>`:`<span class="chatPlatform"><img src="/platform-icon/${esc(p)}" alt="${esc(platformMark(p))}"></span>`;}
function chatBadges(m){return (Array.isArray(m?.badges)?m.badges:[]).map(b=>{const url=String(b.url||"").trim();if(!url)return "";const title=esc(b.title||b.kind||"Badge");return `<span class="chatRoleBadge" title="${title}"><img src="${esc(url)}" alt="${title}"></span>`;}).join("");}
function platformLabel(p){return ({timer:L("Timer (plattformunabhängig)","Timer (platform-independent)"),twitch:"Twitch",tiktok:"TikTok",youtube:"YouTube",kick:"Kick",spotify:"Spotify",openai:"ChatGPT / OpenAI",zernio:"Zernio",meld:"Meld",obs:"OBS"}[p]||p);}
function defaultEasysliderSettings(){return {enabled:true,edge:"left",delaySeconds:2,opacity:82,buttons:dashboardNavItems().map(([id,label,path])=>({id,label,path,enabled:true}))};}
function normalizeEasysliderClient(cfg){
  const d=defaultEasysliderSettings();
  cfg=cfg&&typeof cfg==="object"?cfg:{};
  const edge=["left","right","top","bottom"].includes(cfg.edge)?cfg.edge:d.edge;
  const delay=Math.max(0,Math.min(120,Number(cfg.delaySeconds??d.delaySeconds)||0));
  const opacity=Math.max(0,Math.min(100,Number(cfg.opacity??d.opacity)||0));
  const rawButtons=Array.isArray(cfg.buttons)?cfg.buttons:[];
  const savedById=new Map(rawButtons.map(b=>[String(b.id||"").trim(),b]).filter(([id])=>id));
  const seen=new Set();
  const cleanButton=b=>{const id=String(b.id||"").trim()||"dashboard";let path=String(b.path||"/").trim()||"/";if(id==="modalot"&&path==="/plugins?plugin=modalot")path="/modalot";return {id,label:String(b.label||b.id||"Dashboard").trim(),path,enabled:b.enabled!==false};};
  const buttons=d.buttons.map(base=>{seen.add(base.id);return cleanButton({...base,...(savedById.get(base.id)||{})});});
  rawButtons.forEach(raw=>{const b=cleanButton(raw);if(!seen.has(b.id)){seen.add(b.id);buttons.push(b);}});
  return {enabled:cfg.enabled!==false,edge,delaySeconds:delay,opacity,buttons};
}
async function mountEasysliderRail(){
  const old=$("#easysliderRail");
  if(old) old.remove();
  const settings=normalizeEasysliderClient((settingsCache&&settingsCache.ui&&settingsCache.ui["3asyslid3r"])||((await api("/api/settings")).ui||{})["3asyslid3r"]);
  const activeButtons=(settings.buttons||[]).filter(b=>b.enabled!==false);
  if(!settings.enabled || page==="easyslider" || !activeButtons.length) return;
  const rail=document.createElement("div");
  rail.id="easysliderRail";
  rail.className=`easysliderRail edge-${settings.edge}`;
  rail.style.setProperty("--easyslider-opacity",String(settings.opacity/100));
  rail.innerHTML=`<div class="easysliderInner">${activeButtons.map(b=>`<button type="button" class="easysliderButton" data-path="${esc(b.path)}" title="${esc(b.label)}"><img src="/slider-asset/${encodeURIComponent(b.id)}.png?v=${encodeURIComponent(window.WEB_VERSION||"")}" alt="" onerror="this.remove()"><span>${esc(b.label)}</span></button>`).join("")}</div>`;
  document.body.appendChild(rail);
  let opened=false;
  const open=()=>{if(opened)return;opened=true;rail.classList.add("open");};
  const delayMs=Math.round(settings.delaySeconds*1000);
  const timer=setTimeout(open,delayMs);
  rail.addEventListener("mouseenter",open);
  rail.addEventListener("focusin",open);
  rail.addEventListener("click",async ev=>{
    const btn=ev.target.closest(".easysliderButton");
    if(!btn)return;
    clearTimeout(timer);
    rail.classList.remove("open");
    const target=btn.dataset.path||"/";
    await api("/api/3asyslid3r/activate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({path:target}),timeoutMs:2500});
    const here=gcaHere();
    if(here!==target) location.href=gcaUrl(target);
  });
}
function statusLabel(cfg){
  return localizedStatusValue(cfg.status,cfg.enabled?"ready":"inactive");
}
function platformAccountDetails(cfg){
  const platformConnected = cfg.status === "verbunden";
  const mainConnected = platformConnected && (cfg.main_status === "verbunden" || (!cfg.main_status && !cfg.bot_status));
  const botConnected = platformConnected && cfg.bot_status === "verbunden";
  const mainName = cfg.main || cfg.main_account || cfg.channel || cfg.unique_id || cfg.main_username || cfg.main_channel_title || "";
  const botName = cfg.bot || cfg.bot_account || cfg.bot_username || cfg.username || cfg.bot_channel_title || "";
  const rows = [];
  if(mainName) rows.push(`${L("Hauptkonto","Main")}: ${esc(mainName)}${mainConnected ? "" : ` · ${L("nicht verbunden","not connected")}`}`);
  if(botName) rows.push(`Bot: ${esc(botName)}${botConnected ? "" : ` · ${L("nicht verbunden","not connected")}`}`);
  return rows.length ? rows.join("<br>") : L("Keine Konten eingetragen","No accounts entered");
}
function card(p,cfg){
  const st = cfg.status || "nicht verbunden";
  const ok = st==="verbunden";
  const label = statusLabel(cfg);
  let details = "";
  if(p==="tiktok"||p==="twitch"||p==="youtube"||p==="kick") details = platformAccountDetails(cfg);
  else if(p==="spotify") details = ``;
  else if(p==="openai") details = cfg.detail ? esc(localizedStatusDetail(cfg.detail)) : (cfg.status==="verbunden" ? L("API-Key gespeichert","API key saved") : L("OpenAI API-Key fehlt","OpenAI API key missing"));
  else if(p==="zernio") details = esc(localizedStatusDetail(cfg.detail||""));
  else if(p==="meld") details = cfg.detail ? esc(localizedStatusDetail(cfg.detail)) : ``;
  else if(p==="obs") details = cfg.detail ? esc(localizedStatusDetail(cfg.detail)) : ``;
  else details = `Host: ${esc(cfg.host||"-")}:${esc(cfg.port||"-")}`;
  return `<div class="card${cfg.live_state==="Live"?" isLive":""}" data-platform-card="${esc(p)}"><div class="label">${platformLabel(p)}</div><div class="status"><span class="dot ${ok?'ok':''}"></span><span class="statusText">${label}</span></div><div class="small cardDetails">${details}</div></div>`;
}
function updatePlatformCard(p,cfg){
  const el=document.querySelector(`[data-platform-card="${p}"]`);
  if(!el)return;
  const st = cfg.status || "nicht verbunden";
  const ok = st === "verbunden";
  const dot = el.querySelector(".dot");
  const txt = el.querySelector(".statusText");
  const details = el.querySelector(".cardDetails");
  if(dot) dot.classList.toggle("ok", ok);
  el.classList.toggle("isLive", cfg.live_state === "Live");
  if(txt) txt.textContent = statusLabel(cfg);
  if(details && (p === "tiktok" || p === "twitch" || p === "youtube" || p === "kick")) details.innerHTML = platformAccountDetails(cfg);
  else if(details && (p === "meld" || p === "obs" || p === "openai" || p === "zernio")) details.textContent = localizedStatusDetail(cfg.detail || "");
}
let meldDashboardPoll = null;
let obsDashboardPoll = null;
let youtubeDashboardPoll = null;
let tiktokDashboardPoll = null;
function startTikTokDashboardPoll(){
  if(page !== "dashboard" || tiktokDashboardPoll) return;
  let stopped = false;
  const tick = async()=>{
    if(stopped) return;
    try{
      const s = await api("/api/status");
      const tiktok = (s.platforms || {}).tiktok || {};
      updatePlatformCard("tiktok", tiktok);
      if(tiktok.status === "verbunden"){
        stopped = true;
        clearInterval(tiktokDashboardPoll);
        tiktokDashboardPoll = null;
      }
    }catch(e){}
  };
  tiktokDashboardPoll = setInterval(tick, 3000);
  setTimeout(tick, 700);
}
function startYoutubeDashboardPoll(){
  if(page !== "dashboard" || youtubeDashboardPoll) return;
  let stopped = false;
  const tick = async()=>{
    if(stopped) return;
    try{
      const s = await api("/api/status");
      const youtube = (s.platforms || {}).youtube || {};
      updatePlatformCard("youtube", youtube);
      if(youtube.status === "verbunden"){
        stopped = true;
        clearInterval(youtubeDashboardPoll);
        youtubeDashboardPoll = null;
      }
    }catch(e){}
  };
  youtubeDashboardPoll = setInterval(tick, 5000);
  setTimeout(tick, 1000);
}

function startMeldDashboardPoll(){
  if(page !== "dashboard" || meldDashboardPoll) return;
  let stopped = false;
  const tick = async()=>{
    if(stopped) return;
    try{
      const s = await api("/api/status");
      const meld = (s.platforms || {}).meld || {};
      updatePlatformCard("meld", meld);
      if(meld.status === "verbunden"){
        stopped = true;
        clearInterval(meldDashboardPoll);
        meldDashboardPoll = null;
      }
    }catch(e){}
  };
  meldDashboardPoll = setInterval(tick, 3000);
  setTimeout(tick, 600);
}

function startObsDashboardPoll(){
  if(page !== "dashboard" || obsDashboardPoll) return;
  let stopped = false;
  const tick = async()=>{
    if(stopped) return;
    try{
      const s = await api("/api/status");
      const obs = (s.platforms || {}).obs || {};
      updatePlatformCard("obs", obs);
      if(obs.status === "verbunden"){
        stopped = true;
        clearInterval(obsDashboardPoll);
        obsDashboardPoll = null;
      }
    }catch(e){}
  };
  obsDashboardPoll = setInterval(tick, 3000);
  setTimeout(tick, 800);
}
async function renderDashboard(){
  const {status}=await loadAll();
  const p=status.platforms;
  shell("dashboard","Dashboard","Übersicht & Status",`
    <div class="grid cards">${["twitch","tiktok","youtube","kick","spotify","openai","zernio","meld","obs"].map(k=>card(k,p[k]||{})).join("")}</div>
    <div class="mainGrid">
      <section class="card chatBox"><div class="label">Live Chat</div><div class="messages" id="messages"></div><div class="sendRow"><input id="testmsg" data-i18n-skip placeholder="${L("Sende Nachricht","Send Message")}"><button id="sendMsg">Senden</button></div></section>
      <div>
        ${npCardHtml("Spotis3mptify")}
        <section class="card" style="margin-top:18px"><div class="label">Browserquellen</div><p class="small">Diese URLs direkt in OBS, Meld oder Browserquelle eintragen.</p><div id="dashUrls" class="miniUrls"></div><a class="btn" href="/overlays">Alle URLs öffnen</a></section>
      </div>
    </div>
    <section class="card dashPlugCard" style="margin-top:18px"><div class="dashPlugHead"><div class="label">Plugins</div><span class="dashPlugCount" id="plugMiniCount"></span><a class="dashPlugMore" href="/plugins">${L("Alle Plugins","All plugins")} →</a></div><div id="plugMini" class="dashPlugGrid"></div></section>`);
  setupChatSend();
  refreshMessages(); refreshNowPlaying(); loadDashboardUrls();
  dashPluginTiles(status.plugins,status.platforms);
  // The regular dashboard status refresh updates all platform cards.
}
async function refreshDashboardPluginStatuses(){
  if(page!=="dashboard")return;
  const box=$("#plugMini");
  if(!box)return;
  try{
    const status=await api("/api/status");
    if(status && status.platforms){
      for(const [platform,cfg] of Object.entries(status.platforms)) updatePlatformCard(platform,cfg);
      window.__sideStatusData=status.platforms;
      sideStatusRender(status.platforms);
    }
    dashPluginTiles(status.plugins,status.platforms);
  }catch(_){ }
}
// [server] Dashboard-Pluginuebersicht: nur aktive Plugins, Icon, farbiger Zustand, Live-Schild statt "| live=...".
function dashPluginTiles(plugins,platforms){
  const box=$("#plugMini"); if(!box)return;
  if(platforms) window.__dashPlatforms=platforms;
  platforms=window.__dashPlatforms||{};
  const chatPlatform={twitch_chat:"twitch",kick_chat:"kick",tiktok_chat:"tiktok",youtube_chat:"youtube"};
  const cleanName=n=>String(n||"").replace(/\s+ver\.?\s*[\d.]+\s*$/i,"").trim();
  const list=(plugins||[]).filter(x=>x&&x.enabled!==false).sort((a,b)=>cleanName(a.name||a.id).localeCompare(cleanName(b.name||b.id)));
  const kind=s=>{s=String(s||"").toLowerCase();return ["connected","running","ready"].includes(s)?"ok":["error","failed","disconnected","stopped"].includes(s)?"bad":"wait";};
  let ok=0;
  const tiles=list.map(x=>{
    const name=cleanName(x.name||x.id);
    let k=kind(x.state), stateText=localizedStatusValue(x.state,"ready");
    let msg=String(x.message||"");
    let live=(msg.match(/\blive=(true|false|unknown|none)\b/i)||[])[1];
    msg=msg.replace(/\s*\|?\s*live=(true|false|unknown|none)\b/ig,"");
    // [server] Chat-Plugins einheitlich: Plattform verbunden -> "Connected" + LIVE/Offline aus dem Plattform-Status.
    const plat=chatPlatform[String(x.id||"").toLowerCase()], pcfg=plat&&platforms[plat];
    if(pcfg&&k!=="bad"&&pcfg.status==="verbunden"){
      k="ok"; stateText=localizedStatusValue("connected");
      if(pcfg.live_state==="Live")live="true"; else if(pcfg.live_state==="Offline")live="false";
      msg=msg.replace(/\s*·?\s*(warte auf Live-Start|waiting for (live start|active livestream chat)|Watching for live start)\s*/ig," ");
    }
    // "botalot ver. 1.22: active" -> "active" (Version steht nicht doppelt da)
    msg=msg.replace(/^.*?\bver\.?\s*[\d.]+\s*:?\s*/i,"").replace(/\s*[|·]\s*$/,"").replace(/\s{2,}/g," ").trim();
    msg=localizedStatusDetail(msg);
    if(/^(active|aktiv)$/i.test(msg))msg=L("Aktiv","Active");
    if(k==="ok")ok++;
    const liveChip=live==="true"?`<span class="dashPlugLive on">LIVE</span>`:live==="false"?`<span class="dashPlugLive">Offline</span>`:"";
    const icon=pluginIconId(x);
    return `<a class="dashPlug s-${k}" href="${x.id==="w3brows3r"?"/w3bbrows3r":GAME_PLUGINS[x.id]?"/games":"/plugins"}" title="${esc(x.name)}: ${esc(msg)}"><span class="pluginGlyph icon-${esc(icon)}" aria-hidden="true"><img src="/platform-icon/${encodeURIComponent(icon)}" alt="" onerror="this.parentElement.classList.add('missingIcon');this.remove()"><b>${esc(name.slice(0,1).toUpperCase()||"?")}</b></span><span class="dashPlugText"><b>${esc(name)}</b><small>${esc(msg||stateText)}</small></span><span class="dashPlugSide"><span class="dashPlugState">${esc(stateText)}</span>${liveChip}</span></a>`;
  });
  const tilesHtml=tiles.length?tiles.join(""):`<div class="small">${L("Keine aktiven Plugins.","No active plugins.")}</div>`;
  if(box.__renderedTiles!==tilesHtml){box.innerHTML=tilesHtml;box.__renderedTiles=tilesHtml;}
  const c=$("#plugMiniCount"); if(c)c.textContent=list.length?`${ok}/${list.length} ${L("laufen","running")}`:"";
}
async function loadDashboardUrls(){
  const box=$("#dashUrls"); if(!box)return;
  const data=await api("/api/overlay-urls");
  const rt=await api("/api/runtime");
  const warn=rt.port_warning ? `<div class="warnBox">${esc(rt.port_warning)}<br><b>Spotify Redirect URI:</b><div class="urlBox">${esc(rt.spotify_redirect_uri)}</div></div>` : "";
  box.innerHTML=warn+(data.main||[]).map(i=>`<div class="urlMini"><b>${esc(LT(i.name))}</b><div class="urlBox">${esc(i.url)}</div></div>`).join("");
}
function setupChatSend(){
  const input=$("#testmsg"), button=$("#sendMsg");
  const feedback=document.createElement("div"); feedback.className="chatSendFeedback small"; feedback.setAttribute("role","status");
  button.parentElement.after(feedback);
  async function send(){
    const text=input.value.trim(); if(!text)return;
    button.disabled=true; feedback.textContent=L("Wird gesendet…","Sending…");
    try{
      const out=await api("/api/chat/send",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text}),timeoutMs:60000});
      const entries=Object.entries(out.results||{});
      feedback.textContent=entries.length?entries.map(([p,ok])=>`${p}: ${ok?L("gesendet","sent"):L("fehlgeschlagen","failed")}`).join(" · "):(out.error||L("Senden fehlgeschlagen","Sending failed"));
      if(entries.some(([,ok])=>ok)){input.value=""; await refreshMessages();}
    }catch(_){feedback.textContent=L("Server nicht erreichbar. Nachricht wurde nicht bestätigt.","Server unreachable. Message was not confirmed.");}
    finally{button.disabled=false;}
  }
  button.onclick=send;
  input.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing){e.preventDefault();if(!button.disabled)send();}};
}
async function refreshMessages(){
  const m=await api("/api/messages");
  const el=$("#messages"); if(!el)return;
  const showModeration=page==="dashboard"||page==="chat";
  const moderation=(x)=>!showModeration||!["twitch","kick","youtube"].includes(x.platform)||x.source_plugin_id==="modalot"?"":`<span class="dashboardModActions"><button type="button" class="dashboardModAction ban" data-action="ban" data-platform="${esc(x.platform)}" data-user="${esc(x.user)}" data-author-channel-id="${esc(x.author_channel_id||"")}" data-live-chat-id="${esc(x.live_chat_id||"")}" title="${L(`${esc(x.user)} auf ${esc(x.platform)} bannen`,`Ban ${esc(x.user)} on ${esc(x.platform)}`)}" aria-label="${L(`${esc(x.user)} bannen`,`Ban ${esc(x.user)}`)}"><img src="/platform-icon/banhammer" alt=""></button><button type="button" class="dashboardModAction unban" data-action="unban" data-platform="${esc(x.platform)}" data-user="${esc(x.user)}" data-author-channel-id="${esc(x.author_channel_id||"")}" data-live-chat-id="${esc(x.live_chat_id||"")}" title="${L(`${esc(x.user)} auf ${esc(x.platform)} freigeben`,`Unban ${esc(x.user)} on ${esc(x.platform)}`)}" aria-label="${L(`${esc(x.user)} freigeben`,`Unban ${esc(x.user)}`)}"><img src="/platform-icon/unban" alt=""></button></span>`;
  const messagesHtml=(m.messages||[]).filter(x=>x.message_type==="chat"||x.message_type==="moderation_notice").map(x=>showModeration?`<div class="msg dashboardChatMsg">${platformBadge(x.platform)}${moderation(x)} ${chatBadges(x)}<b style="color:${userColor(x.platform,x.user)}">${esc(x.user)}</b>: <span class="dashboardChatText">${x.html||esc(x.text)}</span></div>`:`<div class="msg">${platformBadge(x.platform)} <span class="small">${esc(x.time)}</span> · ${chatBadges(x)}<b style="color:${userColor(x.platform,x.user)}">${esc(x.user)}</b>: ${x.html||esc(x.text)}</div>`).join("");
  const chatChanged=el.__renderedMessages!==messagesHtml;
  if(chatChanged){el.innerHTML=messagesHtml;el.__renderedMessages=messagesHtml;}
  el.onclick=async ev=>{const button=ev.target.closest?.(".dashboardModAction");if(!button||button.disabled)return;const action=button.dataset.action,platform=button.dataset.platform,user=button.dataset.user;button.disabled=true;const out=await api("/api/dashboard/moderation",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action,platform,user,author_channel_id:button.dataset.authorChannelId||"",live_chat_id:button.dataset.liveChatId||""})});button.disabled=false;if(!out.ok)alert(out.error||out.detail||L("Moderationsaktion fehlgeschlagen","Moderation action failed"));};
  if(chatChanged) el.scrollTop=el.scrollHeight;
}
// [server] Neue Now-Playing-Karte (Dashboard + Spotify-Seite): Cover-Glow, Vinyl, Equalizer, Fortschritt.
function npCardHtml(label){
  return `<section class="card spotifyPreview npCard" id="npCard"><div class="npBackdrop" aria-hidden="true"></div><div class="npCoverBox"><span class="npVinyl" aria-hidden="true"></span><div class="disc" id="dashDisc"></div><img id="npCover" alt=""></div><div class="npInfo"><div class="npHead"><div class="label">${label}</div><div class="npEq" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div></div><div class="npTitle" id="npTitle">Kein Song aktiv</div><div class="npArtist" id="npArtist"></div><div class="npAlbum" id="npAlbum"></div><div class="npProgress" id="npProgress" hidden><div class="npBar"><span id="npBarFill"></span></div><div class="npTimes"><span id="npPos">0:00</span><span id="npDur">0:00</span></div></div></div></section>`;
}
function npFmt(ms){const s=Math.max(0,Math.floor((ms||0)/1000));return `${Math.floor(s/60)}:${String(s%60).padStart(2,"0")}`;}
function npTick(){
  const st=window.__npState, bar=$("#npBarFill");
  if(!st||!bar||!st.duration)return;
  const pos=Math.min(st.duration,st.progress+(st.playing?Date.now()-st.at:0));
  bar.style.width=`${(pos/st.duration*100).toFixed(2)}%`;
  const p=$("#npPos"),d=$("#npDur");if(p)p.textContent=npFmt(pos);if(d)d.textContent=npFmt(st.duration);
}
async function refreshNowPlaying(){
  const n=await api("/api/nowplaying");
  const active=!!(n&&n.active);
  if($("#npTitle")) $("#npTitle").textContent=n.title||"Kein Song aktiv";
  if($("#npArtist")) $("#npArtist").textContent=n.artist||"";
  if($("#npAlbum")) $("#npAlbum").textContent=active?(n.album||""):"";
  const img=$("#npCover"), disc=$("#dashDisc"), card=$("#npCard");
  if(img && disc){
    if(n.cover){ if(img.getAttribute("src")!==n.cover) img.src=n.cover; img.style.display="block"; disc.style.display="none"; }
    else { img.removeAttribute("src"); img.style.display="none"; disc.style.display="block"; }
  }
  if(card){
    const playing=active&&n.is_playing!==false;
    card.classList.toggle("isActive",active);
    card.classList.toggle("isPlaying",playing);
    card.classList.toggle("hasCover",!!n.cover);
    // img.src ist nach dem Setzen absolut (inkl. Server-Unterpfad) und taugt daher fuer den Hintergrund.
    card.style.setProperty("--np-cover",n.cover&&img&&img.src?`url("${img.src.replace(/"/g,"%22")}")`:"none");
    const prog=$("#npProgress");
    const duration=Number(n.duration_ms)||0;
    if(prog) prog.hidden=!(active&&duration>0);
    window.__npState=active&&duration>0?{progress:Number(n.progress_ms)||0,duration,playing,at:Date.now()}:null;
    npTick();
    if(!window.__npTimer) window.__npTimer=setInterval(npTick,1000);
  }
}
function field(name,label,val,type="text"){ return `<label><div>${label}</div><input name="${name}" type="${type}" value="${esc(val||"")}" autocomplete="on" autocapitalize="off" spellcheck="false"></label>`; }
function applyFormValues(target, form, options={}){
  target = target || {};
  const preserveEmptyPassword = options.preserveEmptyPassword !== false;
  const boolKeys = new Set(options.boolKeys || ["enabled","autoconnect"]);
  for(const [k,v] of new FormData(form).entries()){
    const el = form.elements[k];
    if(preserveEmptyPassword && el && el.type === "password" && !String(v||"").trim() && target[k]){
      continue;
    }
    target[k] = boolKeys.has(k) ? (v==="true") : String(v);
  }
  return target;
}
const DEV_LINKS = {
  twitch: "https://dev.twitch.tv/console/apps",
  youtube: "https://console.cloud.google.com/apis/credentials",
  kick: "https://kick.com/settings/developer",
  spotify: "https://developer.spotify.com/dashboard",
  openai: "https://platform.openai.com/api-keys",
  zernio: "https://zernio.com/dashboard/api-keys"
};
function redirectFieldOnly(label,val){
  return `<label><div>${label}</div><input name="redirect_uri" type="text" value="${esc(val||"")}" autocomplete="on" autocapitalize="off" spellcheck="false"></label>`;
}
function devButton(platform){
  const href = DEV_LINKS[platform] || "#";
  return `<button type="button" class="btn devBtn" data-url="${esc(href)}" title="${L("Öffnet die Entwicklerkonsole","Opens the developer console")}">${L("Entwicklerseite","Developer page")}</button>`;
}
function redirectField(platform,val){
  const href = DEV_LINKS[platform] || "#";
  return `<label class="redirectWithDev"><div>Redirect URI</div><div class="inlineField"><input name="redirect_uri" type="text" value="${esc(val||"")}" autocomplete="on" autocapitalize="off" spellcheck="false"><button type="button" class="btn devBtn" data-url="${esc(href)}">${L("Entwicklerseite","Developer page")}</button></div></label>`;
}
function normalizeObsFields(form){
  const urlEl=form.querySelector('[name="url"]');
  const hostEl=form.querySelector('[name="host"]');
  const portEl=form.querySelector('[name="port"]');
  let raw=(urlEl?.value||"").trim();
  if(raw){
    try{
      const u=new URL(raw.includes('://') ? raw : 'ws://'+raw);
      if(hostEl && u.hostname) hostEl.value=u.hostname;
      if(portEl && u.port) portEl.value=u.port;
      if(urlEl && hostEl && portEl) urlEl.value=`ws://${hostEl.value || '127.0.0.1'}:${portEl.value || '4455'}`;
    }catch(e){}
  }else if(urlEl && hostEl && portEl){
    urlEl.value=`ws://${hostEl.value || '127.0.0.1'}:${portEl.value || '4455'}`;
  }
}
function sel(name,label,val){return `<label><div>${label}</div><select name="${name}"><option value="false" ${!val?'selected':''}>${L("Nein","No")}</option><option value="true" ${val?'selected':''}>${L("Ja","Yes")}</option></select></label>`;}
function platformForm(p,cfg){
  const enabled=sel("enabled",L("Aktiv","Active"),cfg.enabled), auto=sel("autoconnect",L("Automatisch verbinden","Autoconnect"),cfg.autoconnect ?? true);
  const status=(detail=true)=>`<span class="small" data-platform-status="${esc(p)}" data-status-detail="${detail?"1":"0"}">${L("Status","Status")}: ${esc(localizedPlatformStatus(cfg,detail))}</span>`;
  if(p==="tiktok") return `<form class="platformForm" data-platform="${p}">${enabled}${auto}${field("main",L("Hauptkonto/Kanal","Main/Channel"),cfg.main)}${field("bot",L("Botkonto","Bot account"),cfg.bot)}<label><div>${L("Senden als","Send as")}</div><select name="send_account"><option value="bot" ${(cfg.send_account||"bot")!=="main"?"selected":""}>${L("Botkonto","Bot account")}</option><option value="main" ${cfg.send_account==="main"?"selected":""}>${L("Hauptkonto","Main account")}</option></select></label><div class="hint">${L("Mit welchem Konto Nachrichten in den TikTok-Chat geschrieben werden (Bridge, Timer, Befehle).","Which account writes messages into the TikTok chat (bridge, timers, commands).")}</div><div class="platformSubBox"><b>${L("Testkanal / fremden Livestream lesen","Read test channel / external livestream")}</b><div class="testChannelFields">${sel("test_channel_enabled",L("Testkanal aktiv","Test channel active"),cfg.test_channel_enabled ?? false)}${field("test_channel",L("Testkanal ohne @","Test channel without @"),cfg.test_channel || "")}</div><div class="hint testChannelHint">${L("Wenn aktiviert, liest das TikTok-Chatplugin Chat, Beitritte, Likes, Geschenke, Follows und Shares aus diesem Kanal. Damit kannst du Warnungen testen, ohne mit deinem eigenen Konto live zu gehen. Der angegebene Kanal muss gerade live sein.","When enabled, the TikTok chat plugin reads chat, joins, likes, gifts, follows and shares from this channel. This lets you test alerts without going live on your own account. The specified channel must currently be live.")}</div></div><div class="hint">${L("TikTok verwendet getrennte gespeicherte Browserprofile für Hauptkonto und Bot. Es gibt keine Redirect-URL. Beim Anmelden öffnet sich die TikTok-Anmeldeseite, auf der du dich beispielsweise per QR-Code anmelden kannst.","TikTok uses separate saved browser profiles for the main account and bot. There is no redirect URL. Signing in opens the TikTok login page, where you can sign in using a QR code, for example.")}</div><div class="btnLine"><button type="submit">${L("Speichern","Save")}</button><button type="button" class="btn tiktokLogin" data-account="main">${L("Hauptkonto anmelden","Sign in main")}</button><button type="button" class="btn tiktokLogin" data-account="bot">${L("Bot anmelden","Sign in bot")}</button><button type="button" class="secondary disconnect" data-platform="${p}" data-account="main">${L("Hauptkonto trennen","Disconnect main")}</button><button type="button" class="secondary disconnect" data-platform="${p}" data-account="bot">${L("Bot trennen","Disconnect bot")}</button>${status()}</div></form>`;
  if(p==="meld") return `<form class="platformForm" data-platform="${p}">${enabled}${auto}${field("host","Host",cfg.host||"127.0.0.1")}${field("port","Port",cfg.port||"13376")}<div class="hint">${L("Meld Studio benötigt keine Anmeldedaten. Es wird ausschließlich über einen lokalen WebSocket verbunden.","Meld Studio does not require login credentials. It connects exclusively through a local WebSocket.")}</div><div class="btnLine"><button type="submit">${L("Speichern","Save")}</button><button type="button" class="secondary testMeld">${L("Verbindung testen","Test connection")}</button>${status()}</div></form>`;
  if(p==="obs") return `<form class="platformForm" data-platform="${p}">${enabled}${auto}${field("host","Host",cfg.host||"127.0.0.1")}${field("port","Port",cfg.port||"4455")}${field("password",L("Passwort","Password"),cfg.password,"password")}<div class="hint">${L("OBS-WebSocket-Standard:","OBS WebSocket default:")} <b>ws://127.0.0.1:4455</b>. ${L("In OBS muss der WebSocket-Server unter Werkzeuge > WebSocket-Servereinstellungen aktiviert sein.","In OBS, the WebSocket server must be enabled under Tools > WebSocket Server Settings.")}</div><div class="btnLine"><button type="submit">${L("Speichern","Save")}</button><button type="button" class="secondary testObs">${L("Verbindung testen","Test connection")}</button>${status()}</div></form>`;
  if(p==="spotify") return `<form class="platformForm" data-platform="${p}">${enabled}${auto}${field("client_id","Client ID",cfg.client_id)}${field("client_secret","Client Secret",cfg.client_secret,"password")}${redirectFieldOnly("Redirect URI",cfg.redirect_uri||"http://127.0.0.1:5173/callback")}<div class="hint">${L("Spotify benötigt keinen Kontonamen. Die Redirect-URI kann manuell eingestellt werden und wird genau so für OAuth verwendet.","Spotify does not require an account name. The redirect URI can be configured manually and is used exactly as entered for OAuth.")}</div><div class="btnLine"><button type="submit">${L("Speichern","Save")}</button><a class="btn login" data-platform="${p}" data-account="main" href="#">${L("Spotify anmelden","Sign in to Spotify")}</a><button type="button" class="secondary disconnect" data-platform="${p}" data-account="main">${L("Trennen","Disconnect")}</button>${devButton(p)}${status(false)}</div></form>`;
  if(p==="openai") return `<form class="platformForm" data-platform="${p}">${enabled}${auto}${field("api_key","API key",cfg.api_key,"password")}<div class="hint">${L("Der API-Key wird lokal in data/settings.json gespeichert. Ein ChatGPT-Abonnement enthält nicht automatisch API-Guthaben. Beim Verbinden wird nur die Modellliste der offiziellen OpenAI-API abgerufen; es wird keine Antwort erzeugt. Das Modell wählst du im jeweiligen Plugin.","The API key is stored locally in data/settings.json. A ChatGPT subscription does not automatically include API credit. Connecting only retrieves the model list from the official OpenAI API; no response is generated. Select the model in the relevant plugin.")}</div><div class="btnLine"><button type="submit">${L("Speichern","Save")}</button><button type="button" class="secondary testOpenAI">${L("ChatGPT verbinden","Connect ChatGPT")}</button><button type="button" class="secondary disconnect" data-platform="${p}" data-account="main">${L("ChatGPT trennen","Disconnect ChatGPT")}</button>${devButton(p)}${status()}</div></form>`;
  if(p==="zernio") return `<form class="platformForm" data-platform="${p}">${enabled}${auto}${field("api_key","API key",cfg.api_key,"password")}<div class="hint">${L("Über Zernio veröffentlicht godisAutoPromo auf TikTok, YouTube, Instagram und Facebook. Verknüpfe die Konten direkt bei Zernio und trage hier nur den API-Key ein. Der Key wird lokal in data/settings.json gespeichert. Beim Verbinden wird nur die Kontoliste gelesen, es wird nichts gepostet. Zwei Konten sind bei Zernio kostenlos, jedes weitere kostet dort 6 $ im Monat.","godisAutoPromo publishes to TikTok, YouTube, Instagram and Facebook through Zernio. Link the accounts at Zernio and enter only the API key here. The key is stored locally in data/settings.json. Connecting only reads the account list; nothing is posted. Zernio includes two accounts for free, each additional one costs $6 per month there.")}</div><div class="btnLine"><button type="submit">${L("Speichern","Save")}</button><button type="button" class="secondary testZernio">${L("Zernio verbinden","Connect Zernio")}</button><button type="button" class="secondary disconnect" data-platform="${p}" data-account="main">${L("Zernio trennen","Disconnect Zernio")}</button>${devButton(p)}${status()}</div></form>`;
  return `<form class="platformForm" data-platform="${p}">${enabled}${auto}${field("main",L("Hauptkonto/Kanal","Main/Channel"),cfg.main)}${field("bot","Bot",cfg.bot)}${field("client_id","Client ID",cfg.client_id)}${field("client_secret","Client Secret",cfg.client_secret,"password")}${redirectFieldOnly("Redirect URI",cfg.redirect_uri)}<div class="btnLine"><button type="submit">${L("Speichern","Save")}</button><a class="btn login" data-platform="${p}" data-account="main" href="#">OAuth Main</a><a class="btn login" data-platform="${p}" data-account="bot" href="#">OAuth Bot</a><button type="button" class="secondary disconnect" data-platform="${p}" data-account="main">${L("Hauptkonto trennen","Disconnect main")}</button><button type="button" class="secondary disconnect" data-platform="${p}" data-account="bot">${L("Bot trennen","Disconnect bot")}</button>${devButton(p)}${status(false)}</div></form>`;
}
// [server] Plattformen-Seite: aufklappbare Karten mit Status-Kopfzeile, Schalter statt Ja/Nein-Auswahl.
const PF_OPEN_KEY="gca.platforms.open";
function pfOpenState(){try{return JSON.parse(localStorage.getItem(PF_OPEN_KEY)||"{}")||{};}catch(_){return {};}}
function pfSaveOpen(map){try{localStorage.setItem(PF_OPEN_KEY,JSON.stringify(map));}catch(_){}}
function pfTruthy(v){return v===true||v==="true";}
function pfSummaryText(k,cfg){
  const at=v=>String(v||"").trim().replace(/^@?/,k==="tiktok"?"@":"");
  if(["twitch","youtube","kick","tiktok"].includes(k)){
    const main=String(cfg.main||cfg.main_account||"").trim(), bot=String(cfg.bot||cfg.bot_account||"").trim();
    return [main?at(main):L("kein Kanal","no channel"), bot?`Bot ${at(bot)}`:""].filter(Boolean).join(" · ");
  }
  if(k==="meld"||k==="obs") return `${cfg.host||"127.0.0.1"}:${cfg.port||(k==="obs"?"4455":"13376")}`;
  if(k==="spotify") return cfg.client_id?`Client ID ${String(cfg.client_id).slice(0,6)}…`:L("Keine Client ID","No client ID");
  if(k==="openai"||k==="zernio") return cfg.api_key?L("API-Key gespeichert","API key saved"):L("Kein API-Key","No API key");
  return "";
}
function pfCardHtml(k,cfg,formHtml){
  const open=!!pfOpenState()[k];
  const icon=k==="openai"?"gpt":k;
  return `<section class="card platformCard pfCard${open?" open":""}${pfTruthy(cfg.enabled)?"":" pf-off"}" data-pf="${k}" id="pf-${k}"><button type="button" class="pfHead" aria-expanded="${open}"><span class="pfIcon"><img src="/platform-icon/${icon}" alt=""></span><span class="pfTitle"><b>${platformLabel(k)}</b><small data-pf-sum>${esc(pfSummaryText(k,cfg))}</small></span><span class="pfBadges" data-pf-badges>${pfTruthy(cfg.enabled)?"":`<span class="pfBadge off">${L("Inaktiv","Inactive")}</span>`}</span><span class="pfChevron" aria-hidden="true"></span></button><div class="pfBody"${open?"":" inert"}><div class="pfInner">${formHtml}</div></div></section>`;
}
function pfUpdateHeads(settingsPlatforms,statusPlatforms){
  let ok=0,bad=0,off=0;
  $$(".pfCard").forEach(card=>{
    const k=card.dataset.pf, cfg={...(settingsPlatforms[k]||{}),...(statusPlatforms[k]||{})};
    const enabled=pfTruthy(cfg.enabled), connected=cfg.status==="verbunden", known=k in statusPlatforms;
    const state=!enabled?"off":!known?"wait":connected?"ok":"bad";
    if(state==="ok")ok++;else if(state==="bad")bad++;else if(state==="off")off++;
    card.classList.remove("pf-off","pf-ok","pf-bad","pf-wait");card.classList.add("pf-"+state);
    const badges=[];
    if(!enabled) badges.push(`<span class="pfBadge off">${L("Inaktiv","Inactive")}</span>`);
    else if(!known) badges.push(`<span class="pfBadge dim">${L("Prüfe …","Checking …")}</span>`);
    else{
      badges.push(`<span class="pfBadge ${connected?"ok":"bad"}">${connected?L("Verbunden","Connected"):L("Nicht verbunden","Not connected")}</span>`);
      if(cfg.live_state==="Live") badges.push(`<span class="pfBadge live">LIVE</span>`);
      else if(cfg.live_state==="Offline") badges.push(`<span class="pfBadge dim">Offline</span>`);
      if(["twitch","youtube","kick","tiktok"].includes(k)&&(cfg.main_status||cfg.bot_status)){
        const mk=(label,s)=>{const good=String(s||"").toLowerCase()==="verbunden";return `<span class="pfAcc ${good?"ok":"bad"}" title="${esc(label)}: ${good?L("verbunden","connected"):L("nicht verbunden","not connected")}">${esc(label)} ${good?"✓":"✗"}</span>`;};
        badges.push(mk(L("Haupt","Main"),cfg.main_status)+mk("Bot",cfg.bot_status));
      }
    }
    const b=$("[data-pf-badges]",card); if(b) b.innerHTML=badges.join("");
  });
  const sum=$("#pfSummary");
  if(sum) sum.innerHTML=`<span class="pfDot ok"></span>${ok} ${L("verbunden","connected")}${bad?` · <span class="pfDot bad"></span>${bad} ${L("nicht verbunden","not connected")}`:""}${off?` · <span class="pfDot off"></span>${off} ${L("inaktiv","inactive")}`:""}`;
}
function pfSetOpen(card,open,remember=true){
  card.classList.toggle("open",open);
  const head=$(".pfHead",card), body=$(".pfBody",card);
  if(head) head.setAttribute("aria-expanded",String(open));
  if(body){ if(open) body.removeAttribute("inert"); else body.setAttribute("inert",""); }
  if(remember){ const m=pfOpenState(); m[card.dataset.pf]=open; pfSaveOpen(m); }
}
function pfEnhance(settingsPlatforms){
  $$(".pfCard").forEach(card=>{
    const head=$(".pfHead",card);
    if(head) head.onclick=()=>pfSetOpen(card,!card.classList.contains("open"));
    // Ja/Nein-Auswahl -> Schalter (die Auswahl bleibt versteckt im Formular und wird weiter gespeichert)
    $$("select",card).forEach(select=>{
      const values=[...select.options].map(o=>o.value).sort().join(",");
      if(values!=="false,true"||select.dataset.pfSwitch)return;
      select.dataset.pfSwitch="1";
      const sw=document.createElement("button");
      sw.type="button"; sw.className="pfSwitch"; sw.setAttribute("role","switch");
      sw.innerHTML=`<i></i><span></span>`;
      const sync=()=>{const on=select.value==="true";sw.classList.toggle("on",on);sw.setAttribute("aria-checked",String(on));sw.querySelector("span").textContent=on?L("Ja","Yes"):L("Nein","No");};
      sw.onclick=()=>{select.value=select.value==="true"?"false":"true";select.dispatchEvent(new Event("change",{bubbles:true}));sync();};
      select.addEventListener("change",sync);
      select.classList.add("pfNativeSelect");
      select.after(sw); sync();
    });
  });
  const all=$("#pfToggleAll");
  if(all){
    const label=()=>{const anyClosed=$$(".pfCard").some(c=>!c.classList.contains("open"));all.textContent=anyClosed?L("Alle aufklappen","Expand all"):L("Alle zuklappen","Collapse all");};
    all.onclick=()=>{const open=$$(".pfCard").some(c=>!c.classList.contains("open"));$$(".pfCard").forEach(c=>pfSetOpen(c,open));label();};
    $$(".pfHead").forEach(h=>h.addEventListener("click",label));
    label();
  }
  pfUpdateHeads(settingsPlatforms,{});
}
async function renderPlatforms(){
  const settings=settingsCache=await api("/api/settings");
  const status={platforms:{}};
  const p=settings.platforms||{};
  shell("platforms",L("Plattformen","Platforms"),L("Anmeldedaten bleiben im Ordner webbased/data.","Login data remains in the webbased/data folder."),`<div class="pfToolbar"><span class="small" id="pfSummary"></span><button type="button" class="secondary" id="pfToggleAll">${L("Alle aufklappen","Expand all")}</button></div>`+["twitch","tiktok","youtube","kick","spotify","openai","zernio","meld","obs"].map(k=>pfCardHtml(k,p[k]||{},platformForm(k,{...(p[k]||{}),...(status.platforms[k]||{})}))).join(""));
  pfEnhance(p);
  api("/api/status").then(freshStatus=>{
    statusCache=freshStatus;
    $$('[data-platform-status]').forEach(el=>{
      const platform=el.dataset.platformStatus;
      const cfg={...(p[platform]||{}),...((freshStatus.platforms||{})[platform]||{})};
      el.textContent=`${L("Status","Status")}: ${localizedPlatformStatus(cfg,el.dataset.statusDetail==="1")}`;
    });
    pfUpdateHeads(p,freshStatus.platforms||{});
  }).catch(()=>{});
  $$("form[data-platform]").forEach(form=>{
    form.onsubmit=async(e)=>{
      e.preventDefault();
      const pf=form.dataset.platform;
      settingsCache = settingsCache || await api("/api/settings");
      settingsCache.platforms[pf] = settingsCache.platforms[pf] || {};
      if(pf === "obs") normalizeObsFields(form);
      applyFormValues(settingsCache.platforms[pf], form);
      if(pf === "openai"){ delete settingsCache.platforms[pf].model; }
      if(pf === "spotify"){ delete settingsCache.platforms[pf].main; delete settingsCache.platforms[pf].bot; }
      if(pf === "tiktok"){
        settingsCache.platforms[pf].main_account = (settingsCache.platforms[pf].main || "").replace(/^@/, "");
        settingsCache.platforms[pf].bot_account = (settingsCache.platforms[pf].bot || "").replace(/^@/, "");
        settingsCache.platforms[pf].test_channel = (settingsCache.platforms[pf].test_channel || "").replace(/^@/, "");
        settingsCache.platforms[pf].unique_id = settingsCache.platforms[pf].main_account;
        const testEnabled = settingsCache.platforms[pf].test_channel_enabled === "true" || settingsCache.platforms[pf].test_channel_enabled === true;
        const readChannel = testEnabled && settingsCache.platforms[pf].test_channel ? settingsCache.platforms[pf].test_channel : settingsCache.platforms[pf].main_account;
        settingsCache.platforms[pf].active_read_channel = readChannel || "";
        settingsCache.platforms[pf].live_url = readChannel ? `https://www.tiktok.com/@${readChannel}/live` : "";
        settingsCache.platforms[pf].resolved_live_url = settingsCache.platforms[pf].live_url;
      }
      if(pf === "meld"){ delete settingsCache.platforms[pf].password; }
      await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(settingsCache)});
      alert(L("Gespeichert","Saved"));
    };
  });
  $$(".testMeld").forEach(b=>b.onclick=async()=>{
    const form=b.closest("form");
    settingsCache = settingsCache || await api("/api/settings");
    settingsCache.platforms.meld = settingsCache.platforms.meld || {};
    applyFormValues(settingsCache.platforms.meld, form);
    delete settingsCache.platforms.meld.password;
    await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(settingsCache)});
    const res=await api("/api/test-platform/meld");
    alert((res.ok ? L("Verbunden: ","Connected: ") : L("Nicht verbunden: ","Not connected: ")) + (res.detail || ""));
    location.reload();
  });
  $$(".testObs").forEach(b=>b.onclick=async()=>{
    const form=b.closest("form");
    normalizeObsFields(form);
    settingsCache = settingsCache || await api("/api/settings");
    settingsCache.platforms.obs = settingsCache.platforms.obs || {};
    applyFormValues(settingsCache.platforms.obs, form);
    await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(settingsCache)});
    const res=await api("/api/test-platform/obs");
    alert((res.ok ? L("Verbunden: ","Connected: ") : L("Nicht verbunden: ","Not connected: ")) + (res.detail || ""));
    location.reload();
  });
  $$(".testZernio").forEach(b=>b.onclick=async()=>{
    const form=b.closest("form");
    settingsCache = settingsCache || await api("/api/settings");
    settingsCache.platforms.zernio = settingsCache.platforms.zernio || {};
    applyFormValues(settingsCache.platforms.zernio, form); settingsCache.platforms.zernio.enabled=true;
    await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(settingsCache)});
    const res=await api("/api/test-platform/zernio");
    alert((res.ok ? L("Verbunden: ","Connected: ") : L("Nicht verbunden: ","Not connected: ")) + localizedStatusDetail(res.detail || ""));
    location.reload();
  });
  $$(".testOpenAI").forEach(b=>b.onclick=async()=>{
    const form=b.closest("form");
    settingsCache = settingsCache || await api("/api/settings");
    settingsCache.platforms.openai = settingsCache.platforms.openai || {};
    applyFormValues(settingsCache.platforms.openai, form);
    await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(settingsCache)});
    const res=await api("/api/test-platform/openai");
    alert((res.ok ? L("Verbunden: ","Connected: ") : L("Nicht verbunden: ","Not connected: ")) + (res.detail || ""));
    location.reload();
  });
  $$(".tiktokLogin").forEach(b=>b.onclick=async()=>{
    const form=b.closest("form");
    settingsCache = settingsCache || await api("/api/settings");
    settingsCache.platforms.tiktok = settingsCache.platforms.tiktok || {};
    applyFormValues(settingsCache.platforms.tiktok, form);
    settingsCache.platforms.tiktok.main_account = (settingsCache.platforms.tiktok.main || "").replace(/^@/, "");
    settingsCache.platforms.tiktok.bot_account = (settingsCache.platforms.tiktok.bot || "").replace(/^@/, "");
    settingsCache.platforms.tiktok.test_channel = (settingsCache.platforms.tiktok.test_channel || "").replace(/^@/, "");
    settingsCache.platforms.tiktok.unique_id = settingsCache.platforms.tiktok.main_account;
    const testEnabled = settingsCache.platforms.tiktok.test_channel_enabled === "true" || settingsCache.platforms.tiktok.test_channel_enabled === true;
    const readChannel = testEnabled && settingsCache.platforms.tiktok.test_channel ? settingsCache.platforms.tiktok.test_channel : settingsCache.platforms.tiktok.main_account;
    settingsCache.platforms.tiktok.active_read_channel = readChannel || "";
    settingsCache.platforms.tiktok.live_url = readChannel ? `https://www.tiktok.com/@${readChannel}/live` : "";
    settingsCache.platforms.tiktok.resolved_live_url = settingsCache.platforms.tiktok.live_url;
    await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(settingsCache)});
    const res=await api(`/api/tiktok/open/${b.dataset.account || "main"}`);
    const oldText = b.textContent;
    b.textContent = res.ok ? (res.already_logged_in ? L("Bereits angemeldet","Already signed in") : L("Anmeldefenster geöffnet","Login window opened")) : L("Öffnen fehlgeschlagen","Failed to open");
    setTimeout(()=>{ b.textContent = oldText; }, 3000);
    if(!res.ok) alert(res.error || L("TikTok konnte nicht geöffnet werden","Could not open TikTok"));
  });
  $$(".devBtn").forEach(b=>b.onclick=async()=>{
    const url = b.dataset.url || b.getAttribute("href") || "";
    const oldText = b.textContent;
    b.textContent = L("Geöffnet","Opened");
    const res = await openExternal(url);
    setTimeout(()=>{ b.textContent = oldText; }, 1800);
    if(!res.ok) alert(res.error || L("Entwicklerseite konnte nicht geöffnet werden","Could not open developer page"));
  });
  $$(".login").forEach(a=>a.onclick=async(e)=>{
    e.preventDefault();
    const form=a.closest("form");
    const pf=form.dataset.platform;
    settingsCache = settingsCache || await api("/api/settings");
    settingsCache.platforms[pf] = settingsCache.platforms[pf] || {};
    applyFormValues(settingsCache.platforms[pf], form, {boolKeys:["enabled"]});
    if(pf === "spotify"){ delete settingsCache.platforms[pf].main; delete settingsCache.platforms[pf].bot; }
    await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(settingsCache)});
    const res = await api(`/api/oauth/open/${a.dataset.platform}/${a.dataset.account}`, {timeoutMs:2500});
    if(!res.ok) alert(res.error || L("OAuth-Anmeldung konnte nicht geöffnet werden","Could not open OAuth login"));
  });
  $$(".disconnect").forEach(b=>b.onclick=async()=>{await api(`/api/disconnect/${b.dataset.platform}/${b.dataset.account}`,{method:"POST"}); location.reload();});
}
// [server] Gemeinsame Tutorial-Vorlage v2 (Spotify, Twitch, ...): Original-Screenshots mit zweisprachigen
// Markierungen, Statuserkennung, Kopierfelder, Formatpruefung, Verbinden mit echter Erfolgspruefung, Zoom, Pfeiltasten.
// Schritt-Bausteine: start, action:"dashboard", image (Datei oder {de,en}), marks ([..] oder {de:[..],en:[..]}),
// copies [[label,wert]], redirect, credentials, accounts, connect, tip {kind,text}, tall (hohes Bild).
function tutorialV2(def){
  const T=(de,en)=>L(de,en);
  const lang=()=>window.APP_LANGUAGE==="en"?"en":"de";
  const cfg=def.cfg;
  let live={};
  const refreshLive=async()=>{try{const s=await api("/api/status");live=(s.platforms||{})[def.platform]||{};}catch(_){}};
  const idOk=()=>def.idPattern.test(String(cfg.client_id||"").trim());
  const secretOk=()=>def.secretPattern.test(String(cfg.client_secret||"").trim());
  const ctx={T,cfg,idOk,secretOk,live:()=>live};
  const steps=def.steps(ctx);
  let index=0;
  const copyText=async(text,btn)=>{
    let ok=false;
    try{await navigator.clipboard.writeText(text);ok=true;}catch(_){
      const ta=document.createElement("textarea");ta.value=text;ta.style.position="fixed";ta.style.opacity="0";document.body.appendChild(ta);ta.select();
      try{ok=document.execCommand("copy");}catch(__){} ta.remove();
    }
    if(btn){const old=btn.textContent;btn.textContent=ok?T("Kopiert ✓","Copied ✓"):T("Bitte manuell kopieren","Copy manually");btn.classList.toggle("active",ok);setTimeout(()=>{btn.textContent=old;btn.classList.remove("active");},1600);}
  };
  const fieldState=(ok,val)=>!String(val||"").trim()?"":ok?`<span class="tutCheck ok">✓ ${T("Format passt","Format looks right")}</span>`:`<span class="tutCheck bad">${def.formatHint()}</span>`;
  const setResult=(kind,text)=>{const r=$("#tutorialResult");if(!r)return;r.className=`tutResult ${kind||""}`;r.textContent=text;};
  const capture=()=>{
    const id=$("#tutorialClientId"),sec=$("#tutorialClientSecret"),main=$("#tutorialMainAccount"),bot=$("#tutorialBotAccount");
    if(id)cfg.client_id=id.value.trim();
    if(sec)cfg.client_secret=sec.value.trim();
    if(main||bot)def.setAccounts(main?main.value.trim().replace(/^@/,""):def.mainName(),bot?bot.value.trim().replace(/^@/,""):def.botName());
  };
  const save=async()=>{capture();cfg.enabled=true;cfg.autoconnect=true;return api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(def.all)});};
  shell("tutorials","Tutorials",def.subtitle(),`<section class="card tutorialWizard tutV2" data-i18n-skip><button type="button" class="secondary tutorialOverviewBack" id="tutorialOverviewBack">← ${T("Alle Plattformen","All platforms")}</button><div class="tutorialLayout"><aside class="tutorialSteps" id="tutorialSteps"></aside><div class="tutorialMain"><div class="tutorialProgress"><span id="tutorialProgressBar"></span></div><div class="tutorialCounter" id="tutorialCounter"></div><h3 id="tutorialTitle"></h3><p id="tutorialText"></p><div id="tutorialContext"></div><div class="tutorialImageFrame" id="tutorialImageFrame"><div class="tutShot"><img id="tutorialImage" alt=""><div class="tutMarks" id="tutMarks"></div></div><span class="tutZoomHint">${T("Klicken zum Vergrößern","Click to enlarge")}</span></div><div id="tutorialFields" class="tutorialFields"></div><div class="btnLine tutorialActions"><button type="button" class="secondary" id="tutorialPrev">${T("Zurück","Back")}</button><span class="tutKeys">← → ${T("Schritte wechseln","switch steps")}</span><button type="button" id="tutorialNext">${T("Weiter","Next")}</button></div><div class="tutResult" id="tutorialResult" aria-live="polite"></div></div></div></section><div class="tutLightbox" id="tutLightbox" hidden></div>`);
  const render=()=>{
    const step=steps[index], L2=lang();
    const done=s=>!!(def.done&&def.done(s.key,ctx));
    $("#tutorialSteps").innerHTML=steps.map((item,i)=>`<button type="button" class="tutorialStep ${i===index?"active":""} ${done(item)&&i!==index?"done":""}" data-step="${i}"><span>${done(item)&&i!==index?"✓":i}</span><b>${esc(item.title)}</b></button>`).join("");
    $("#tutorialCounter").textContent=index===0?T("Vorbereitung","Preparation"):T(`Schritt ${index} von ${steps.length-1}`,`Step ${index} of ${steps.length-1}`);
    $("#tutorialTitle").textContent=step.title;
    $("#tutorialText").textContent=step.text;
    $("#tutorialProgressBar").style.width=`${index/(steps.length-1)*100}%`;
    const frame=$("#tutorialImageFrame");
    const img=step.image&&typeof step.image==="object"?step.image[L2]:step.image;
    const marks=Array.isArray(step.marks)?step.marks:(step.marks&&step.marks[L2])||[];
    if(img){frame.hidden=false;frame.classList.toggle("tutDark",!!step.dark);frame.classList.toggle("tutTall",!!step.tall);
      $("#tutorialImage").src=`/tutorial-asset/${def.asset}/${encodeURIComponent(img)}`;$("#tutorialImage").alt=step.title;
      $("#tutMarks").innerHTML=marks.map((m,i)=>`<span class="tutMark pos-${esc(m.pos||"top")}" style="left:${m.x}%;top:${m.y}%;width:${m.w}%;height:${m.h}%;animation-delay:${i*0.25}s"><b>${esc(m[L2])}</b></span>`).join("");}
    else frame.hidden=true;
    let c="";
    if(step.start){
      c+=def.statusBanner(ctx);
      c+=`<ul class="tutChecklist">${def.checklist(ctx).map(x=>`<li>${x}</li>`).join("")}</ul>`;
      const jump=def.startJump&&def.startJump(ctx);
      if(jump) c+=`<div class="btnLine"><button type="button" class="secondary" data-jump="${steps.findIndex(s=>s.key===jump.key)}">${jump.label}</button></div>`;
    }
    if(step.tip) c+=`<div class="tutTip ${step.tip.kind}"><b>${step.tip.kind==="warn"?T("Wichtig","Important"):T("Tipp","Tip")}</b><span>${step.tip.text}</span></div>`;
    if(step.action==="dashboard") c+=`<div class="btnLine"><button type="button" id="tutOpenDashboard">${def.dashboard.label}</button></div>`;
    $("#tutorialContext").innerHTML=c;
    let f="";
    if(step.copies) f+=step.copies.map(([label,val],i)=>`<label class="tutCopyField"><div>${esc(label)}</div><div class="tutCopyRow"><input readonly value="${esc(val)}"><button type="button" class="secondary" data-copy="${i}">${T("Kopieren","Copy")}</button></div></label>`).join("");
    if(step.redirect) f+=`<label class="tutCopyField wide"><div>${esc(def.redirectLabel||"Redirect URI")}</div><div class="tutCopyRow"><input id="tutorialRedirect" readonly value="${esc(def.redirect())}"><button type="button" id="tutCopyRedirect">${T("Kopieren","Copy")}</button></div></label>`;
    if(step.credentials) f+=`<label><div>Client ID</div><input id="tutorialClientId" value="${esc(cfg.client_id||"")}" autocomplete="off" spellcheck="false" placeholder="${esc(def.idPlaceholder())}"><span id="tutIdState">${fieldState(idOk(),cfg.client_id)}</span></label><label><div>Client Secret</div><input id="tutorialClientSecret" type="password" value="${esc(cfg.client_secret||"")}" autocomplete="off" spellcheck="false" placeholder="${esc(def.secretPlaceholder())}"><span id="tutSecretState">${fieldState(secretOk(),cfg.client_secret)}</span></label>`;
    if(step.accounts) f+=`<label><div>${T("Hauptkonto (dein Kanal)","Main account (your channel)")}</div><input id="tutorialMainAccount" value="${esc(def.mainName())}" autocomplete="off" spellcheck="false" placeholder="${T("Twitch-Name ohne @","Twitch name without @")}"></label><label><div>${T("Botkonto","Bot account")}</div><input id="tutorialBotAccount" value="${esc(def.botName())}" autocomplete="off" spellcheck="false" placeholder="${T("Name des Bot-Kontos","Bot account name")}"></label>`;
    if(step.connect){
      f+=`<ul class="tutSummary wide">${def.summary(ctx).map(([ok,label])=>`<li class="${ok?"ok":"bad"}">${ok?"✓":"✗"} ${label}</li>`).join("")}</ul>`;
      const missing=def.missingJump&&def.missingJump(ctx);
      if(missing) f+=`<div class="wide"><button type="button" class="secondary" data-jump="${steps.findIndex(s=>s.key===missing.key)}">${missing.label}</button></div>`;
      if(def.connectButtons) f+=`<div class="wide btnLine tutConnectRow">${def.connectButtons(ctx).map(b=>`<button type="button" data-connect="${esc(b.account)}" class="${b.done?"secondary":""}">${esc(b.label)}</button>`).join("")}</div>`;
    }
    $("#tutorialFields").innerHTML=f;
    $("#tutorialPrev").disabled=index===0;
    const last=index===steps.length-1;
    $("#tutorialNext").hidden=last&&!!def.connectButtons;
    $("#tutorialNext").textContent=last?def.connectLabel(ctx):index===0?T("Los geht’s","Let’s go"):T("Weiter","Next");
    $$(".tutorialStep").forEach(b=>b.onclick=()=>{capture();index=Number(b.dataset.step);render();});
    $$("[data-jump]").forEach(b=>b.onclick=()=>{capture();index=Number(b.dataset.jump);render();});
    $$("[data-copy]").forEach(b=>b.onclick=()=>copyText(step.copies[Number(b.dataset.copy)][1],b));
    $$("[data-connect]").forEach(b=>b.onclick=()=>connect(b.dataset.connect));
    const cr=$("#tutCopyRedirect"); if(cr) cr.onclick=()=>copyText($("#tutorialRedirect").value,cr);
    const od=$("#tutOpenDashboard"); if(od) od.onclick=()=>openExternal(def.dashboard.url);
    const idIn=$("#tutorialClientId"),secIn=$("#tutorialClientSecret");
    if(idIn) idIn.oninput=()=>{cfg.client_id=idIn.value.trim();$("#tutIdState").innerHTML=fieldState(idOk(),cfg.client_id);};
    if(secIn) secIn.oninput=()=>{cfg.client_secret=secIn.value.trim();$("#tutSecretState").innerHTML=fieldState(secretOk(),cfg.client_secret);};
    setResult("","");
  };
  const waitFor=async account=>{
    const until=Date.now()+90000;
    while(Date.now()<until){
      await new Promise(r=>setTimeout(r,3000));
      if(!$("#tutorialResult"))return;
      await refreshLive();
      if(def.isConnected(ctx,account)){render();setResult("ok","✓ "+def.successText(ctx,account));return;}
      const fail=def.failText&&def.failText(ctx,account);
      if(fail){setResult("bad",fail);return;}
    }
    setResult("warn",T("Noch keine Bestätigung. Hast du die Anmeldung im neuen Tab abgeschlossen? Der Status steht auch unter Plattformen.","No confirmation yet. Did you finish the sign-in in the new tab? The status is also shown under Platforms."));
  };
  const connect=async account=>{
    capture();
    const err=def.validate(ctx,account);
    if(err){setResult("bad",err);return;}
    setResult("",T("Einstellungen werden gespeichert …","Saving settings …"));
    const saved=await save();
    if(!saved.ok){setResult("bad",T("Speichern fehlgeschlagen: ","Could not save: ")+(saved.error||T("Unbekannter Fehler","Unknown error")));return;}
    setResult("",def.openingText(ctx,account));
    const opened=await api(`/api/oauth/open/${def.platform}/${account}`,{timeoutMs:2500});
    if(!opened.ok){setResult("bad",T("Gespeichert, aber die Anmeldung konnte nicht geöffnet werden: ","Saved, but the sign-in could not be opened: ")+(opened.error||T("Unbekannter Fehler","Unknown error")));return;}
    waitFor(account);
  };
  $("#tutorialPrev").onclick=()=>{capture();if(index>0){index--;render();}};
  $("#tutorialOverviewBack").onclick=def.onBack;
  $("#tutorialImageFrame").onclick=()=>{const lb=$("#tutLightbox");lb.innerHTML="";const shot=$(".tutShot").cloneNode(true);shot.querySelector("img").removeAttribute("id");shot.querySelector(".tutMarks").removeAttribute("id");lb.classList.toggle("tutDark",$("#tutorialImageFrame").classList.contains("tutDark"));lb.appendChild(shot);lb.hidden=false;};
  $("#tutLightbox").onclick=()=>{$("#tutLightbox").hidden=true;};
  const onKey=e=>{
    if(!$("#tutorialNext")||!$(".tutV2")){document.removeEventListener("keydown",onKey);return;}
    if(e.key==="Escape"){$("#tutLightbox").hidden=true;return;}
    if(/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)||e.ctrlKey||e.altKey||e.metaKey)return;
    if(e.key==="ArrowRight"&&index<steps.length-1){capture();index++;render();}
    else if(e.key==="ArrowLeft"&&index>0){capture();index--;render();}
  };
  document.addEventListener("keydown",onKey);
  $("#tutorialNext").onclick=()=>{capture();if(index<steps.length-1){index++;render();return;}connect(def.defaultAccount||"main");};
  refreshLive().then(()=>render());
  render();
}

async function renderTutorials(){
  const all=await api("/api/settings");
  const spotify=(all.platforms=all.platforms||{},all.platforms.spotify=all.platforms.spotify||{});
  const twitch=(all.platforms.twitch=all.platforms.twitch||{});
  const kick=(all.platforms.kick=all.platforms.kick||{});
  const openai=(all.platforms.openai=all.platforms.openai||{});
  const tiktok=(all.platforms.tiktok=all.platforms.tiktok||{});
  const obs=(all.platforms.obs=all.platforms.obs||{});
  const meld=(all.platforms.meld=all.platforms.meld||{});
  const platforms=[
    {id:"spotify",name:"Spotify",icon:"spotify",description:"Create an app, enter credentials, and connect Spotify.",ready:true},
    {id:"twitch",name:"Twitch",icon:"twitch",description:"Developer app, OAuth accounts, and chat connection.",ready:true},
    {id:"kick",name:"Kick",icon:"kick",description:"Developer app, OAuth, and channel connection.",ready:true},
    {id:"youtube",name:"YouTube",icon:"youtube",description:"Google Cloud project, OAuth, and live chat."},
    {id:"tiktok",name:"TikTok",icon:"tiktok",description:"Browser login, channel selection, and chat access.",ready:true},
    {id:"obs",name:"OBS",icon:"obs",description:"Enable WebSocket and connect your local OBS instance.",ready:true},
    {id:"meld",name:"MELD",icon:"meld",description:"Connect MELD Studio through its local WebSocket.",ready:true},
    {id:"gpt",name:"GPT",icon:"openai",description:"Create an API key and connect the OpenAI API.",ready:true}
  ];
  const steps=[
    {title:"Open the Spotify Developer Dashboard",text:"Open the Spotify Developer Dashboard and click Create app.",image:"01_spotify_dashboard_create_app_crop.png"},
    {title:"Create your app",text:"Enter an app name and a short app description. Then create the app.",image:"02_spotify_create_app_form_context.png"},
    {title:"Copy Client ID and Client Secret",text:"Copy the Client ID and Client Secret from your Spotify app and paste them below.",image:"03_spotify_client_credentials_crop.png",credentials:true},
    {title:"Paste the Redirect URI in Spotify",text:"Copy the Redirect URI shown below, paste it into Redirect URIs in Spotify, and click Add.",image:"04_spotify_redirect_uri_crop.png",redirect:true},
    {title:"Save the Spotify app",text:"Save the Spotify app settings after the Redirect URI is added.",image:"05_spotify_save_button_crop.png",redirect:true},
    {title:"Save and connect Spotify",text:"Paste the Spotify credentials into godisalotachat, save them, and start the Spotify sign-in.",image:"06_spotify_webbased_save_connect_context.png",credentials:true,redirect:true,connect:true}
  ];
  const twitchSteps=[
    {title:"Open the Twitch Developer Console",text:"Sign in to the Twitch Developer Console. The account must have a verified email address and two-factor authentication enabled.",image:"01_twitch_entwicklerkonsole_oeffnen_markieren.png"},
    {title:"Register one application",text:"Open Applications, choose Register Your Application, enter a unique name, and select a suitable category. This application is used for both Main and Bot.",image:"02_twitch_anwendung_registrieren_markieren.png"},
    {title:"Add the OAuth Redirect URL",text:"Add the Redirect URL shown below under OAuth Redirect URLs and click Add before creating or saving the application.",image:"03_twitch_redirect_url_eintragen_markieren.png",redirect:true},
    {title:"Copy Client ID and create a Secret",text:"Open Manage for the application, copy the Client ID, click New Secret once, and copy the generated Client Secret.",image:"04_twitch_client_id_und_secret_markieren.png",credentials:true},
    {title:"Enter Main and Bot accounts",text:"Enter the Twitch login name of your broadcaster account and the separate Twitch login name used by your bot.",image:"05_twitch_main_und_botnamen_eintragen_markieren.png",accounts:true},
    {title:"Save and connect both accounts",text:"Save the shared application details, then sign in once with Main and once with Bot. Twitch will ask which account should authorize the application.",image:"06_twitch_main_und_bot_anmelden_markieren.png",connect:true}
  ];
  const kickSteps=[
    {title:"Open KICK Dev",text:"Sign in to KICK and open the developer area from your account settings.",image:"01_kick_entwicklerbereich_oeffnen_markieren.png"},
    {title:"Create one KICK application",text:"Create one application for godisalotachat. The same application is used for both Main and Bot.",image:"02_kick_anwendung_erstellen_markieren.png"},
    {title:"Add the Redirect URI",text:"Add the Redirect URI shown below to the application. It must match exactly for the OAuth flow.",image:"03_kick_redirect_uri_eintragen_markieren.png",redirect:true},
    {title:"Copy Client ID and Client Secret",text:"Copy the Client ID and Client Secret generated for your KICK application.",image:"04_kick_client_id_und_secret_markieren.png",credentials:true},
    {title:"Enter Main and Bot accounts",text:"Enter the KICK channel name used by the broadcaster and the separate account name used by the bot.",image:"05_kick_main_und_botnamen_eintragen_markieren.png",accounts:true},
    {title:"Save and connect both accounts",text:"Save the shared application details, then authorize Main and Bot separately.",image:"06_kick_main_und_bot_anmelden_markieren.png",connect:true}
  ];
  const gptSteps=[
    {title:"Open the OpenAI API Platform",text:"Sign in to the OpenAI API Platform. ChatGPT subscriptions and API billing are separate products.",image:"01_gpt_api_plattform_oeffnen_markieren.png"},
    {title:"Check API billing",text:"Open the API billing settings and add billing or prepaid credit if the API account has no available credit.",image:"02_gpt_api_abrechnung_einrichten_markieren.png"},
    {title:"Select a project and create a key",text:"Select the project that should own the key, open API Keys, and choose Create new secret key.",image:"03_gpt_projekt_und_api_key_erstellen_markieren.png"},
    {title:"Copy the API key",text:"Copy the secret key immediately. OpenAI shows the full secret only once.",image:"04_gpt_api_key_kopieren_markieren.png",credentials:true},
    {title:"Save and connect the OpenAI API",text:"Save the key locally and test it by loading the available model list. This test does not generate a paid model response.",image:"05_gpt_speichern_und_verbinden_markieren.png",credentials:true,connect:true}
  ];
  const tiktokSteps=[
    {title:"Enter Main and Bot account names",text:"Enter both TikTok usernames without the @ sign. Main is your broadcaster account; Bot is the separate account used for bot actions.",image:"01_tiktok_haupt_und_botnamen_eintragen_markieren.png",accounts:true},
    {title:"Sign in the Main account",text:"Save the account names, open the Main login window, and sign in with the broadcaster account. If TikTok shows a QR code, scan it with the matching account.",image:"02_tiktok_hauptkonto_anmelden_und_qr_code_markieren.png",mainLogin:true},
    {title:"Sign in the Bot account",text:"Open the separate Bot login window and sign in with the bot account. Check carefully that the browser is not still using the Main account.",image:"03_tiktok_botkonto_anmelden_und_qr_code_markieren.png",botLogin:true},
    {title:"Configure an optional test channel",text:"Enable Test channel only when you want to read another live channel for testing. Enter its username without @. The selected channel must currently be live.",image:"04_tiktok_testkanal_aktivieren_und_namen_markieren.png",testChannel:true},
    {title:"Save and check the connection",text:"Save the settings. The active read channel is the test channel when enabled; otherwise it is your Main account. Check the platform status after the selected channel goes live.",image:"05_tiktok_speichern_und_status_pruefen_markieren.png",accounts:true,testChannel:true,connect:true}
  ];
  const obsSteps=[
    {title:"Open the Tools menu in OBS",text:"Start OBS Studio and open Tools in the top menu bar.",image:"01_obs_werkzeuge_menue_markieren.png"},
    {title:"Open WebSocket Server Settings",text:"Choose WebSocket Server Settings. OBS Studio 28 and newer already include obs-websocket.",image:"02_obs_websocket_servereinstellungen_markieren.png"},
    {title:"Enable the WebSocket server",text:"Enable the WebSocket server and keep authentication enabled. A password prevents unauthorized programs from controlling OBS.",image:"03_obs_websocket_server_und_authentifizierung_aktivieren_markieren.png"},
    {title:"Copy port and password",text:"Keep the server port, normally 4455, and copy or set the WebSocket password. Show Connect Info can display the current connection information.",image:"04_obs_port_passwort_und_verbindungsinfo_markieren.png"},
    {title:"Save and test the OBS connection",text:"Enter host, port, and password below, save them, and test the local WebSocket connection.",image:"05_obs_daten_eintragen_speichern_und_testen_markieren.png",credentials:true,connect:true}
  ];
  const meldSteps=[
    {title:"Open MELD Settings",text:"Start MELD Studio and open Settings.",image:"01_meld_einstellungen_oeffnen_markieren.png"},
    {title:"Allow remote connections",text:"Open Advanced and enable Allow remote connections. This starts MELD's local WebChannel interface.",image:"02_meld_erweitert_remote_verbindungen_aktivieren_markieren.png"},
    {title:"Save and test the MELD connection",text:"Keep the local defaults 127.0.0.1 and port 13376, save them in godisalotachat, and test the connection.",image:"03_meld_speichern_und_verbindung_testen_markieren.png",connect:true}
  ];
  const tutorialDe={
    "Create an app, enter credentials, and connect Spotify.":"App anlegen, Zugangsdaten eintragen und Spotify verbinden.","Developer app, OAuth accounts, and chat connection.":"Entwickler-App, OAuth-Konten und Chatverbindung einrichten.","Developer app, OAuth, and channel connection.":"Entwickler-App, OAuth und Kanalverbindung einrichten.","Google Cloud project, OAuth, and live chat.":"Google-Cloud-Projekt, OAuth und Livechat einrichten.","Browser login, channel selection, and chat access.":"Browser-Anmeldung, Kanalauswahl und Chat-Zugriff einrichten.","Enable WebSocket and connect your local OBS instance.":"WebSocket aktivieren und die lokale OBS-Instanz verbinden.","Connect MELD Studio through its local WebSocket.":"MELD Studio über den lokalen WebSocket verbinden.","Create an API key and connect the OpenAI API.":"API-Key erstellen und die OpenAI API verbinden.",
    "Open the Spotify Developer Dashboard":"Spotify Developer Dashboard öffnen","Open the Spotify Developer Dashboard and click Create app.":"Öffne das Spotify Developer Dashboard und klicke auf Create app.","Create your app":"App erstellen","Enter an app name and a short app description. Then create the app.":"Trage einen App-Namen und eine kurze Beschreibung ein und erstelle anschließend die App.","Add the Redirect URI":"Redirect URI hinzufügen","Open the app settings, add the Redirect URI shown below under Redirect URIs, and save it.":"Öffne die App-Einstellungen, trage die unten angezeigte Redirect URI unter Redirect URIs ein und speichere sie.","Copy the Client ID":"Client ID kopieren","Copy the Client ID from your Spotify app and paste it below.":"Kopiere die Client ID aus deiner Spotify-App und füge sie unten ein.","Copy the Client Secret":"Client Secret kopieren","Click View client secret, copy the Client Secret, and paste it below.":"Klicke auf View client secret, kopiere das Client Secret und füge es unten ein.","Save and connect Spotify":"Spotify speichern und verbinden","Save the app settings, then save your credentials and start the Spotify sign-in.":"Speichere die App-Einstellungen und Zugangsdaten und starte anschließend die Spotify-Anmeldung.",
    "Open the Twitch Developer Console":"Twitch Developer Console öffnen","Sign in to the Twitch Developer Console. The account must have a verified email address and two-factor authentication enabled.":"Melde dich in der Twitch Developer Console an. Das Konto benötigt eine bestätigte E-Mail-Adresse und aktivierte Zwei-Faktor-Authentifizierung.","Register one application":"Eine Anwendung registrieren","Open Applications, choose Register Your Application, enter a unique name, and select a suitable category. This application is used for both Main and Bot.":"Öffne Applications, wähle Register Your Application, vergib einen eindeutigen Namen und wähle eine passende Kategorie. Diese App wird für Main und Bot verwendet.","Add the OAuth Redirect URL":"OAuth Redirect URL hinzufügen","Add the Redirect URL shown below under OAuth Redirect URLs and click Add before creating or saving the application.":"Trage die unten angezeigte Redirect URL unter OAuth Redirect URLs ein und klicke vor dem Erstellen oder Speichern der App auf Add.","Copy Client ID and create a Secret":"Client ID kopieren und Secret erstellen","Open Manage for the application, copy the Client ID, click New Secret once, and copy the generated Client Secret.":"Öffne Manage für die App, kopiere die Client ID, klicke einmal auf New Secret und kopiere das erzeugte Client Secret.","Enter Main and Bot accounts":"Main- und Botkonten eintragen","Enter the Twitch login name of your broadcaster account and the separate Twitch login name used by your bot.":"Trage den Twitch-Anmeldenamen deines Hauptkontos und den separaten Anmeldenamen des Botkontos ein.","Save and connect both accounts":"Beide Konten speichern und verbinden","Save the shared application details, then sign in once with Main and once with Bot. Twitch will ask which account should authorize the application.":"Speichere die gemeinsamen App-Daten und melde anschließend Main und Bot getrennt an. Twitch fragt jeweils, welches Konto die App autorisieren soll.",
    "Open KICK Dev":"KICK Dev öffnen","Sign in to KICK and open the developer area from your account settings.":"Melde dich bei KICK an und öffne den Entwicklerbereich in deinen Kontoeinstellungen.","Create one KICK application":"Eine KICK-Anwendung erstellen","Create one application for godisalotachat. The same application is used for both Main and Bot.":"Erstelle eine Anwendung für godisalotachat. Dieselbe Anwendung wird für Main und Bot verwendet.","Add the Redirect URI":"Redirect URI hinzufügen","Add the Redirect URI shown below to the application. It must match exactly for the OAuth flow.":"Trage die unten angezeigte Redirect URI in der Anwendung ein. Sie muss für OAuth exakt übereinstimmen.","Copy Client ID and Client Secret":"Client ID und Client Secret kopieren","Copy the Client ID and Client Secret generated for your KICK application.":"Kopiere Client ID und Client Secret deiner KICK-Anwendung.","Enter the KICK channel name used by the broadcaster and the separate account name used by the bot.":"Trage den KICK-Kanalnamen des Hauptkontos und den separaten Kontonamen des Bots ein.","Save the shared application details, then authorize Main and Bot separately.":"Speichere die gemeinsamen App-Daten und autorisiere Main und Bot anschließend getrennt.",
    "Open the OpenAI API Platform":"OpenAI API-Plattform öffnen","Sign in to the OpenAI API Platform. ChatGPT subscriptions and API billing are separate products.":"Melde dich auf der OpenAI API-Plattform an. ChatGPT-Abonnements und API-Abrechnung sind getrennte Produkte.","Check API billing":"API-Abrechnung prüfen","Open the API billing settings and add billing or prepaid credit if the API account has no available credit.":"Öffne die API-Abrechnung und hinterlege eine Zahlungsmethode oder Prepaid-Guthaben, falls kein API-Guthaben verfügbar ist.","Select a project and create a key":"Projekt auswählen und Key erstellen","Select the project that should own the key, open API Keys, and choose Create new secret key.":"Wähle das Projekt für den Key, öffne API Keys und klicke auf Create new secret key.","Copy the API key":"API-Key kopieren","Copy the secret key immediately. OpenAI shows the full secret only once.":"Kopiere den geheimen Key sofort. OpenAI zeigt ihn vollständig nur einmal an. Organization- und Project-ID sind hier optional.","Save and connect the OpenAI API":"OpenAI API speichern und verbinden","Save the key locally and test it by loading the available model list. This test does not generate a paid model response.":"Speichere den Key lokal und teste ihn durch Laden der verfügbaren Modellliste. Dabei wird keine kostenpflichtige Modellantwort erzeugt.",
    "Enter Main and Bot account names":"Main- und Botnamen eintragen","Enter both TikTok usernames without the @ sign. Main is your broadcaster account; Bot is the separate account used for bot actions.":"Trage beide TikTok-Namen ohne @ ein. Main ist dein Hauptkonto, Bot das getrennte Konto für Botaktionen.","Sign in the Main account":"Hauptkonto anmelden","Save the account names, open the Main login window, and sign in with the broadcaster account. If TikTok shows a QR code, scan it with the matching account.":"Speichere die Kontonamen, öffne das Main-Anmeldefenster und melde das Hauptkonto an. Zeigt TikTok einen QR-Code, scanne ihn mit dem passenden Konto.","Sign in the Bot account":"Botkonto anmelden","Open the separate Bot login window and sign in with the bot account. Check carefully that the browser is not still using the Main account.":"Öffne das getrennte Bot-Anmeldefenster und melde das Botkonto an. Prüfe genau, dass der Browser nicht noch das Hauptkonto verwendet.","Configure an optional test channel":"Optionalen Testkanal einrichten","Enable Test channel only when you want to read another live channel for testing. Enter its username without @. The selected channel must currently be live.":"Aktiviere den Testkanal nur, wenn du einen anderen Livekanal zum Testen lesen möchtest. Trage den Namen ohne @ ein. Der Kanal muss gerade live sein.","Save and check the connection":"Speichern und Verbindung prüfen","Save the settings. The active read channel is the test channel when enabled; otherwise it is your Main account. Check the platform status after the selected channel goes live.":"Speichere die Einstellungen. Bei aktiviertem Testkanal wird dieser gelesen, sonst dein Hauptkonto. Prüfe den Plattformstatus, sobald der gewählte Kanal live ist.",
    "Open the Tools menu in OBS":"Werkzeuge-Menü in OBS öffnen","Start OBS Studio and open Tools in the top menu bar.":"Starte OBS Studio und öffne Werkzeuge in der oberen Menüleiste.","Open WebSocket Server Settings":"WebSocket-Servereinstellungen öffnen","Choose WebSocket Server Settings. OBS Studio 28 and newer already include obs-websocket.":"Wähle WebSocket-Servereinstellungen. Ab OBS Studio 28 ist obs-websocket bereits enthalten.","Enable the WebSocket server":"WebSocket-Server aktivieren","Enable the WebSocket server and keep authentication enabled. A password prevents unauthorized programs from controlling OBS.":"Aktiviere den WebSocket-Server und lasse die Authentifizierung eingeschaltet. Das Passwort schützt OBS vor unerlaubter Steuerung.","Copy port and password":"Port und Passwort kopieren","Keep the server port, normally 4455, and copy or set the WebSocket password. Show Connect Info can display the current connection information.":"Übernimm den Server-Port, normalerweise 4455, und kopiere oder setze das WebSocket-Passwort. Show Connect Info zeigt die aktuellen Verbindungsdaten.","Save and test the OBS connection":"OBS-Verbindung speichern und testen","Enter host, port, and password below, save them, and test the local WebSocket connection.":"Trage unten Host, Port und Passwort ein, speichere sie und teste die lokale WebSocket-Verbindung.",
    "Open MELD Settings":"MELD-Einstellungen öffnen","Start MELD Studio and open Settings.":"Starte MELD Studio und öffne die Einstellungen.","Allow remote connections":"Remote-Verbindungen erlauben","Open Advanced and enable Allow remote connections. This starts MELD's local WebChannel interface.":"Öffne Erweitert bzw. Advanced und aktiviere Allow remote connections. Dadurch startet MELDs lokale WebChannel-Schnittstelle.","Save and test the MELD connection":"MELD-Verbindung speichern und testen","Keep the local defaults 127.0.0.1 and port 13376, save them in godisalotachat, and test the connection.":"Behalte die lokalen Standardwerte 127.0.0.1 und Port 13376 bei, speichere sie in godisalotachat und teste die Verbindung."
  };
  Object.assign(tutorialDe,{
    "Copy Client ID and Client Secret":"Client ID und Client Secret kopieren",
    "Copy the Client ID and Client Secret from your Spotify app and paste them below.":"Kopiere Client ID und Client Secret aus deiner Spotify-App und füge beide unten ein.",
    "Paste the Redirect URI in Spotify":"Redirect URI in Spotify einfügen",
    "Copy the Redirect URI shown below, paste it into Redirect URIs in Spotify, and click Add.":"Kopiere die unten angezeigte Redirect URI, füge sie in Spotify unter Redirect URIs ein und klicke auf Add.",
    "Save the Spotify app":"Spotify-App speichern",
    "Save the Spotify app settings after the Redirect URI is added.":"Speichere die Spotify-App-Einstellungen, nachdem die Redirect URI hinzugefügt wurde.",
    "Paste the Spotify credentials into godisalotachat, save them, and start the Spotify sign-in.":"Füge die Spotify-Zugangsdaten in godisalotachat ein, speichere sie und starte die Spotify-Anmeldung."
  });
  const tutorialCopy=value=>L(tutorialDe[String(value)]||String(value),String(value));
  const tutorialCounter=(index,total)=>L(`Schritt ${index+1} von ${total}`,`Step ${index+1} of ${total}`);
  const showOverview=()=>{
    shell("tutorials","Tutorials",L("Wähle eine Plattform, um die geführte Einrichtung zu starten.","Choose a platform to start its guided setup."),`<section class="card tutorialOverview"><div class="tutorialOverviewHead"><h3>${L("Plattform auswählen","Choose a platform")}</h3><p>${L("Jede Plattform besitzt eine eigene Schritt-für-Schritt-Einrichtung.","Each platform has its own step-by-step setup.")}</p></div><div class="tutorialPlatformGrid">${platforms.map(item=>`<button type="button" class="tutorialPlatformCard ${item.ready?"ready":"coming"}" data-tutorial-platform="${item.id}" ${item.ready?"":"disabled"}><img src="/platform-icon/${encodeURIComponent(item.icon)}" alt="${esc(item.name)}" onerror="this.onerror=null;this.src='/static/img/app.png'"><span><b>${esc(item.name)}</b><small>${esc(tutorialCopy(item.description))}</small></span><em>${item.ready?L("Tutorial starten","Start tutorial"):L("Demnächst","Coming soon")}</em></button>`).join("")}</div></section>`);
    const spotifyButton=$('[data-tutorial-platform="spotify"]');
    if(spotifyButton)spotifyButton.onclick=showSpotify;
    const twitchButton=$('[data-tutorial-platform="twitch"]');
    if(twitchButton)twitchButton.onclick=showTwitch;
    const kickButton=$('[data-tutorial-platform="kick"]');
    if(kickButton)kickButton.onclick=showKick;
    const gptButton=$('[data-tutorial-platform="gpt"]');
    if(gptButton)gptButton.onclick=showGpt;
    const tiktokButton=$('[data-tutorial-platform="tiktok"]');
    if(tiktokButton)tiktokButton.onclick=showTiktok;
    const obsButton=$('[data-tutorial-platform="obs"]');
    if(obsButton)obsButton.onclick=showObs;
    const meldButton=$('[data-tutorial-platform="meld"]');
    if(meldButton)meldButton.onclick=showMeld;
  };
  // [server] Spotify- und Twitch-Tutorial ueber die gemeinsame Vorlage tutorialV2.
  const mk=(x,y,w,h,de,en,pos)=>({x,y,w,h,de,en,pos:pos||"top"});
  const showSpotify=async()=>{
    const rt=await api("/api/runtime").catch(()=>({}));
    if(!spotify.redirect_uri) spotify.redirect_uri=String(rt.spotify_redirect_uri||"http://127.0.0.1:5173/callback");
    tutorialV2({
      platform:"spotify",asset:"spotify",cfg:spotify,all,onBack:showOverview,
      subtitle:()=>L("Spotify Schritt für Schritt einrichten.","Spotify setup — guided step by step."),
      idPattern:/^[0-9a-f]{32}$/i,secretPattern:/^[0-9a-f]{32}$/i,
      formatHint:()=>L("32 Zeichen (0–9, a–f) erwartet – bitte prüfen","Expected 32 characters (0–9, a–f) – please check"),
      idPlaceholder:()=>L("32 Zeichen aus „Client ID“","32 characters from “Client ID”"),secretPlaceholder:()=>L("32 Zeichen aus „Client secret“","32 characters from “Client secret”"),
      redirect:()=>spotify.redirect_uri,
      dashboard:{url:"https://developer.spotify.com/dashboard",label:L("Spotify Dashboard öffnen","Open Spotify Dashboard")},
      mainName:()=>"",botName:()=>"",setAccounts:()=>{},
      isConnected:({live})=>live().status==="verbunden",
      statusBanner:({T,live,cfg})=>live().status==="verbunden"?`<div class="tutStatus ok">✓ ${T("Spotify ist verbunden","Spotify is connected")} – ${esc(localizedStatusDetail(live().detail||""))}</div>`:(cfg.client_id||cfg.client_secret)?`<div class="tutStatus warn">${T("Zugangsdaten sind eingetragen, aber Spotify ist noch nicht verbunden.","Credentials are saved, but Spotify is not connected yet.")}</div>`:`<div class="tutStatus">${T("Spotify ist noch nicht eingerichtet.","Spotify is not set up yet.")}</div>`,
      checklist:({T})=>[T("Ein Spotify-Konto – für den vollen Zugriff mit <b>Premium</b> (Spotify-Vorgabe für neue Apps).","A Spotify account – with <b>Premium</b> for full access (Spotify requirement for new apps)."),T("Etwa 3 Minuten und dieses Fenster.","About 3 minutes and this window."),T("Alles, was du hier einträgst, bleibt auf deinem Server.","Everything you enter here stays on your server.")],
      startJump:({T,live,idOk,secretOk})=>live().status==="verbunden"?{key:"connect",label:T("Zur Verbindung springen","Jump to connection")}:(idOk()&&secretOk())?{key:"connect",label:T("Daten vorhanden – direkt verbinden","Data present – connect directly")}:null,
      done:(key,{idOk,secretOk,live})=>({start:true,dashboard:idOk(),name:idOk(),redirect:idOk(),create:idOk(),settings:idOk(),credentials:idOk()&&secretOk(),connect:live().status==="verbunden"})[key],
      summary:({T,idOk,secretOk,live})=>[[idOk(),"Client ID"],[secretOk(),"Client Secret"],[!!String(spotify.redirect_uri||"").trim(),"Redirect URI: <code>"+esc(spotify.redirect_uri||"")+"</code>"],[live().status==="verbunden",T("Verbindung","Connection")+(live().status==="verbunden"?" – "+esc(localizedStatusDetail(live().detail||"")):"")]],
      missingJump:({T,idOk,secretOk})=>(!idOk()||!secretOk())?{key:"credentials",label:T("Zugangsdaten eintragen","Enter credentials")}:null,
      connectLabel:({T,live})=>live().status==="verbunden"?T("Erneut verbinden","Reconnect"):T("Speichern & verbinden","Save & connect"),
      validate:({T})=>(!spotify.client_id||!spotify.client_secret)?T("Client ID und Client Secret werden benötigt.","Client ID and Client Secret are required."):"",
      openingText:({T})=>T("Gespeichert. Die Spotify-Anmeldung öffnet sich in einem neuen Tab – bitte dort bestätigen. Ich warte auf die Verbindung …","Saved. The Spotify sign-in opens in a new tab – please confirm there. Waiting for the connection …"),
      successText:({T,live})=>T("Geschafft! Spotify ist verbunden: ","Done! Spotify is connected: ")+localizedStatusDetail(live().detail||""),
      failText:({T,live})=>/premium|403/i.test(String(live().detail||""))?T("Spotify lehnt den Zugriff ab (Premium beim App-Besitzer nötig): ","Spotify refuses access (owner needs Premium): ")+localizedStatusDetail(live().detail||""):"",
      steps:({T})=>[
        {key:"start",start:true,title:T("Bevor du startest","Before you start"),text:T("Du legst bei Spotify eine eigene kleine App an. godisalotachat nutzt sie, um den aktuellen Song zu lesen und Songwünsche abzuspielen. Dauer: etwa 3 Minuten.","You create your own small app at Spotify. godisalotachat uses it to read the current song and play song requests. Takes about 3 minutes.")},
        {key:"dashboard",action:"dashboard",title:T("Developer Dashboard öffnen","Open the Developer Dashboard"),text:T("Öffne das Spotify Developer Dashboard, melde dich mit deinem Spotify-Konto an und klicke oben rechts auf „Create app“.","Open the Spotify Developer Dashboard, sign in with your Spotify account and click “Create app” in the top right.")},
        {key:"name",title:T("App-Name und Beschreibung","App name and description"),text:T("Trage einen App-Namen und eine kurze Beschreibung ein. Beides siehst nur du – übernimm einfach die Vorschläge. „Website“ kannst du leer lassen.","Enter an app name and a short description. Only you will see them – just use the suggestions. You can leave “Website” empty."),
         image:"v2_02_create_app_name.png",marks:[mk(2.6,38.5,94.8,16.5,"1 · Namen einfügen","1 · Paste name"),mk(2.6,73.5,94.8,22.5,"2 · Beschreibung einfügen","2 · Paste description")],copies:[["App name","godisalotachat"],["App description","Stream chat, song requests and overlay integration"]]},
        {key:"redirect",redirect:true,title:T("Redirect URI eintragen","Add the Redirect URI"),text:T("Kopiere die Redirect URI unten, füge sie im selben Formular bei „Redirect URIs“ ein und klicke auf „Add“. Sie muss Zeichen für Zeichen übereinstimmen.","Copy the Redirect URI below, paste it into “Redirect URIs” in the same form and click “Add”. It must match character for character."),
         image:"v2_03_create_app_redirect.png",marks:[mk(2.6,30,94.8,41,"Redirect URI hier einfügen","Paste Redirect URI here")],tip:{kind:"info",text:T("Steht dort schon eine andere Adresse (z. B. 127.0.0.1), lösche sie nicht – füge diese einfach zusätzlich hinzu.","If another address is already listed (e.g. 127.0.0.1), keep it – simply add this one as well.")}},
        {key:"create",title:T("Web API wählen und speichern","Select Web API and save"),text:T("Setze bei „Which API/SDKs are you planning to use?“ den Haken bei „Web API“, bestätige die Nutzungsbedingungen und klicke auf „Save“.","Under “Which API/SDKs are you planning to use?” tick “Web API”, accept the terms and click “Save”."),
         image:"v2_04_create_app_webapi_save.png",marks:[mk(2.4,10.5,19,13.5,"1 · Web API anhaken","1 · Tick Web API","side"),mk(2.4,61.5,61,10.5,"2 · Bedingungen bestätigen","2 · Accept the terms","side"),mk(1.2,80.5,11,14.5,"3 · Save","3 · Save","bottom")]},
        {key:"settings",title:T("App-Settings öffnen","Open app settings"),text:T("Nach dem Speichern landest du auf der Übersicht deiner App. Klicke oben rechts auf „Settings“.","After saving you land on your app’s overview. Click “Settings” in the top right."),
         image:"v2_05_app_settings_button.png",marks:[mk(75.6,15,19.6,48,"Settings","Settings","bottom")]},
        {key:"credentials",credentials:true,title:T("Client ID und Secret kopieren","Copy Client ID and Secret"),text:T("Unter „Basic Information“ steht die Client ID – kopiere sie. Klicke dann auf „View client secret“ und kopiere auch das Secret. Füge beides hier ein.","Under “Basic Information” you’ll find the Client ID – copy it. Then click “View client secret” and copy the secret too. Paste both here."),
         image:"v2_06_settings_client_id_secret.png",marks:[mk(5.6,51,87.5,14.5,"1 · Client ID kopieren","1 · Copy Client ID"),mk(4.6,85.5,17.5,11.5,"2 · View client secret","2 · View client secret","side")],tip:{kind:"info",text:T("Das Secret ist wie ein Passwort: nicht im Stream zeigen. Es wird nur auf deinem Server gespeichert.","The secret is like a password: don’t show it on stream. It is only stored on your server.")}},
        {key:"connect",connect:true,dark:true,title:T("Speichern und verbinden","Save and connect"),text:T("Prüfe die Übersicht und klicke auf „Speichern & verbinden“. Es öffnet sich die Spotify-Anmeldung – bestätige dort den Zugriff mit dem Konto, das die App angelegt hat.","Check the summary and click “Save & connect”. The Spotify sign-in opens – confirm access there with the account that created the app."),
         image:{de:"v2_07_godisalotachat_connect_de.png",en:"v2_07_godisalotachat_connect_en.png"},
         marks:{de:[mk(33.7,37.5,32.6,16,"Hier landen ID und Secret","ID and secret end up here","bottom"),mk(11.2,70.5,14.3,15,"Später auch hier verbinden","Can also connect here later","side")],en:[mk(33.7,37.5,32.6,16,"Hier landen ID und Secret","ID and secret end up here","bottom"),mk(8.4,70.5,15.4,15,"Später auch hier verbinden","Can also connect here later","side")]},
         tip:{kind:"warn",text:T("Spotify erlaubt neuen Apps im Entwicklungsmodus den Zugriff nur, wenn der App-Besitzer Spotify Premium hat. Meldest du dich mit einem anderen Konto an, trage es in der App unter „User Management“ ein.","In development mode Spotify only grants new apps access if the app owner has Spotify Premium. If you sign in with a different account, add it in the app under “User Management”.")}}
      ]
    });
  };
  const showTwitch=async()=>{
    if(!twitch.redirect_uri&&twitch.redirect_url) twitch.redirect_uri=twitch.redirect_url;
    const appName=`godisalotachat-${String(Math.floor(1000+Math.random()*9000))}`;
    const mainOk=live=>String(live.main_status||"").toLowerCase()==="verbunden";
    const botOk=live=>String(live.bot_status||"").toLowerCase()==="verbunden";
    tutorialV2({
      platform:"twitch",asset:"twitch",cfg:twitch,all,onBack:showOverview,redirectLabel:"OAuth Redirect URL",
      subtitle:()=>L("Twitch einrichten – eine App, zwei Konten (Hauptkonto und Bot).","Twitch setup — one application, two accounts (main and bot)."),
      idPattern:/^[a-z0-9]{30}$/i,secretPattern:/^[a-z0-9]{30}$/i,
      formatHint:()=>L("30 Zeichen (Buchstaben und Zahlen) erwartet – bitte prüfen","Expected 30 characters (letters and digits) – please check"),
      idPlaceholder:()=>L("30 Zeichen aus „Client-ID“","30 characters from “Client ID”"),secretPlaceholder:()=>L("30 Zeichen nach „Neues Geheimnis“","30 characters after “New Secret”"),
      redirect:()=>String(twitch.redirect_uri||twitch.redirect_url||""),
      dashboard:{url:"https://dev.twitch.tv/console/apps",label:L("Twitch Developer Console öffnen","Open Twitch Developer Console")},
      mainName:()=>String(twitch.main||twitch.main_account||twitch.channel||""),botName:()=>String(twitch.bot||twitch.bot_account||twitch.bot_username||""),
      setAccounts:(m,b)=>{twitch.main=m;twitch.main_account=m;twitch.channel=m;twitch.bot=b;twitch.bot_account=b;twitch.bot_username=b;},
      isConnected:({live},account)=>account==="bot"?botOk(live()):mainOk(live()),
      statusBanner:({T,live,cfg})=>{const l=live();if(mainOk(l)&&botOk(l))return `<div class="tutStatus ok">✓ ${T("Twitch ist verbunden – Hauptkonto und Bot","Twitch is connected – main account and bot")}</div>`;if(mainOk(l)||botOk(l))return `<div class="tutStatus warn">${mainOk(l)?T("Hauptkonto ist verbunden, der Bot fehlt noch.","Main account is connected, the bot is still missing."):T("Bot ist verbunden, das Hauptkonto fehlt noch.","Bot is connected, the main account is still missing.")}</div>`;return (cfg.client_id||cfg.client_secret)?`<div class="tutStatus warn">${T("Zugangsdaten sind eingetragen, aber Twitch ist noch nicht verbunden.","Credentials are saved, but Twitch is not connected yet.")}</div>`:`<div class="tutStatus">${T("Twitch ist noch nicht eingerichtet.","Twitch is not set up yet.")}</div>`;},
      checklist:({T})=>[T("Dein Twitch-Konto mit <b>bestätigter E-Mail</b> und <b>Zwei-Faktor-Authentifizierung</b> – ohne beides lässt Twitch keine App anlegen.","Your Twitch account with a <b>verified email</b> and <b>two-factor authentication</b> – Twitch won’t let you register an app without both."),T("Ein zweites Twitch-Konto für den Bot (optional, aber empfohlen).","A second Twitch account for the bot (optional, but recommended)."),T("Etwa 5 Minuten. Alles, was du hier einträgst, bleibt auf deinem Server.","About 5 minutes. Everything you enter here stays on your server.")],
      startJump:({T,idOk,secretOk})=>(idOk()&&secretOk())?{key:"connect",label:T("Daten vorhanden – direkt verbinden","Data present – connect directly")}:null,
      done:(key,{idOk,secretOk,live})=>({start:true,console:idOk(),app:idOk(),create:idOk(),manage:idOk(),credentials:idOk()&&secretOk(),accounts:!!(String(twitch.main||"").trim()&&String(twitch.bot||"").trim()),connect:mainOk(live())&&botOk(live())})[key],
      summary:({T,idOk,secretOk,live})=>[[idOk(),"Client ID"],[secretOk(),"Client Secret"],[!!String(twitch.redirect_uri||"").trim(),"Redirect URL: <code>"+esc(twitch.redirect_uri||"")+"</code>"],[!!String(twitch.main||"").trim(),T("Hauptkonto","Main account")+(twitch.main?": "+esc(twitch.main):"")],[!!String(twitch.bot||"").trim(),T("Botkonto","Bot account")+(twitch.bot?": "+esc(twitch.bot):"")],[mainOk(live()),T("Hauptkonto verbunden","Main account connected")],[botOk(live()),T("Bot verbunden","Bot connected")]],
      missingJump:({T,idOk,secretOk})=>(!idOk()||!secretOk())?{key:"credentials",label:T("Zugangsdaten eintragen","Enter credentials")}:(!String(twitch.main||"").trim()||!String(twitch.bot||"").trim())?{key:"accounts",label:T("Kontonamen eintragen","Enter account names")}:null,
      connectButtons:({T,live})=>[{account:"main",label:mainOk(live())?T("Hauptkonto erneut verbinden","Reconnect main account"):T("1 · Hauptkonto verbinden","1 · Connect main account"),done:mainOk(live())},{account:"bot",label:botOk(live())?T("Bot erneut verbinden","Reconnect bot"):T("2 · Bot verbinden","2 · Connect bot"),done:botOk(live())}],
      connectLabel:({T})=>T("Verbinden","Connect"),
      validate:({T})=>(!twitch.client_id||!twitch.client_secret||!twitch.main||!twitch.bot)?T("Client ID, Client Secret, Hauptkonto und Botkonto werden benötigt.","Client ID, Client Secret, main account and bot account are required."):"",
      openingText:({T},account)=>account==="bot"?T("Gespeichert. Die Twitch-Anmeldung öffnet sich – melde dich dort mit dem BOT-Konto an (ggf. über „Nicht du? Abmelden“). Ich warte auf die Verbindung …","Saved. The Twitch sign-in opens – sign in there with the BOT account (use “not you? log out” if needed). Waiting for the connection …"):T("Gespeichert. Die Twitch-Anmeldung öffnet sich – bestätige dort mit deinem Hauptkonto. Ich warte auf die Verbindung …","Saved. The Twitch sign-in opens – confirm there with your main account. Waiting for the connection …"),
      successText:({T},account)=>account==="bot"?T("Bot ist verbunden.","Bot is connected."):T("Hauptkonto ist verbunden. Jetzt noch den Bot verbinden.","Main account is connected. Now connect the bot."),
      steps:({T})=>[
        {key:"start",start:true,title:T("Bevor du startest","Before you start"),text:T("Du registrierst bei Twitch eine eigene App. Über diese eine App melden sich danach dein Hauptkonto (liest den Chat, Stream-Infos) und dein Bot (schreibt in den Chat) getrennt an.","You register your own app at Twitch. Through this one app your main account (reads chat and stream info) and your bot (writes to chat) then sign in separately.")},
        {key:"console",action:"dashboard",dark:true,title:T("Developer Console öffnen","Open the Developer Console"),text:T("Öffne die Twitch Developer Console, melde dich an und klicke bei „Anwendungen“ auf „Deine Anwendung registrieren“.","Open the Twitch Developer Console, sign in and under “Applications” click “Register Your Application”."),
         image:{de:"v2_01_apps_list_de.png",en:"v2_01_apps_list_en.png"},marks:{de:[mk(76.3,15.5,23,14.5,"Anwendung registrieren","Register")],en:[mk(79.2,15.5,20,14.5,"Anwendung registrieren","Register")]}},
        {key:"app",redirect:true,dark:true,title:T("Name und Redirect URL","Name and Redirect URL"),text:T("Gib der App einen Namen – er muss bei Twitch einmalig sein, nimm einfach den Vorschlag. Kopiere dann die Redirect URL, füge sie bei „OAuth Redirect URLs“ ein und klicke auf „Hinzufügen“.","Give the app a name – it must be unique on Twitch, just use the suggestion. Then copy the Redirect URL, paste it into “OAuth Redirect URLs” and click “Add”."),
         image:{de:"v2_02_register_name_redirect_de.png",en:"v2_02_register_name_redirect_en.png"},marks:{de:[mk(0.9,41.5,57.5,18,"1 · Namen einfügen","1 · Paste name","side"),mk(0.9,81,57.5,18,"2 · URL einfügen, dann Hinzufügen","2 · Paste URL, then Add","side")],en:[mk(0.9,41.5,57.5,18,"1 · Namen einfügen","1 · Paste name","side"),mk(0.9,81,57.5,18,"2 · URL einfügen, dann Add","2 · Paste URL, then Add","side")]},
         copies:[["Name",appName]],tip:{kind:"info",text:T("Die Redirect URL muss mit https:// beginnen und Zeichen für Zeichen übereinstimmen.","The Redirect URL must start with https:// and match character for character.")}},
        {key:"create",dark:true,title:T("Kategorie, Client-Typ, Erstellen","Category, client type, create"),text:T("Wähle als Kategorie „Chat Bot“, als Client-Typ „Vertraulich“ (Confidential) und klicke auf „Erstellen“. Eventuell fragt Twitch noch „Ich bin kein Roboter“ ab.","Choose “Chat Bot” as category, “Confidential” as client type and click “Create”. Twitch may also ask “I’m not a robot”."),
         image:{de:"v2_03_register_category_type_create_de.png",en:"v2_03_register_category_type_create_en.png"},marks:{de:[mk(0.9,10.5,57.5,15,"1 · Chat Bot","1 · Chat Bot","side"),mk(0.9,34.5,57.5,27,"2 · Vertraulich","2 · Confidential","side"),mk(0.9,83,8.4,15,"3 · Erstellen","3 · Create","side")],en:[mk(0.9,10.5,57.5,15,"1 · Chat Bot","1 · Chat Bot","side"),mk(0.9,34.5,57.5,27,"2 · Vertraulich","2 · Confidential","side"),mk(0.9,83,7.2,15,"3 · Erstellen","3 · Create","side")]},
         tip:{kind:"warn",text:T("Unbedingt „Vertraulich“ wählen – nur dann gibt Twitch ein Client-Geheimnis aus.","Make sure to pick “Confidential” – only then Twitch issues a client secret.")}},
        {key:"manage",dark:true,title:T("App verwalten","Manage the app"),text:T("Du landest wieder in der Liste „Entwickler-Apps“. Klicke bei deiner neuen App auf „Verwalten“.","You’re back in the “Developer Applications” list. Click “Manage” next to your new app."),
         image:{de:"v2_01_apps_list_de.png",en:"v2_01_apps_list_en.png"},marks:{de:[mk(81.1,50.5,9.4,14,"Verwalten","Manage")],en:[mk(83.3,50.5,8.2,14,"Verwalten","Manage")]}},
        {key:"credentials",credentials:true,dark:true,title:T("Client-ID und Geheimnis kopieren","Copy Client ID and secret"),text:T("Kopiere die Client-ID. Klicke einmal auf „Neues Geheimnis“ und kopiere das angezeigte Geheimnis sofort – Twitch zeigt es nur einmal. Füge beides hier ein.","Copy the Client ID. Click “New Secret” once and copy the shown secret right away – Twitch shows it only once. Paste both here."),
         image:{de:"v2_04_manage_client_id_secret_de.png",en:"v2_04_manage_client_id_secret_en.png"},marks:{de:[mk(0.9,15,57.5,18,"1 · Client-ID kopieren","1 · Copy Client ID"),mk(0.9,85,13.4,14.5,"2 · Neues Geheimnis","2 · New Secret","side")],en:[mk(0.9,18.5,57.5,20,"1 · Client-ID kopieren","1 · Copy Client ID"),mk(0.9,82.5,10,17,"2 · Neues Geheimnis","2 · New Secret","side")]},
         tip:{kind:"warn",text:T("„Neues Geheimnis“ macht das bisherige Geheimnis ungültig. Nutzt du die App schon irgendwo, musst du das neue Geheimnis überall eintragen.","“New Secret” invalidates the previous secret. If the app is already in use somewhere, you must enter the new secret everywhere.")}},
        {key:"accounts",accounts:true,dark:true,title:T("Hauptkonto und Bot eintragen","Enter main account and bot"),text:T("Trage den Twitch-Namen deines Kanals und den Namen deines Bot-Kontos ein – ohne @. Hast du kein eigenes Bot-Konto, trage deinen Kanal zweimal ein.","Enter the Twitch name of your channel and the name of your bot account – without @. If you don’t have a separate bot account, enter your channel twice."),
         image:{de:"v2_05_godisalotachat_twitch_de.png",en:"v2_05_godisalotachat_twitch_en.png"},marks:{de:[mk(33.7,32.5,32.5,15.5,"Hier landen Kanal und Bot","Channel and bot end up here","bottom"),mk(11.2,73.5,20.7,13.5,"Später auch hier verbinden","Can also connect here later","bottom")],en:[mk(33.7,32.5,32.5,15.5,"Hier landen Kanal und Bot","Channel and bot end up here","bottom"),mk(8.4,73.5,20.7,13.5,"Später auch hier verbinden","Can also connect here later","bottom")]}},
        {key:"connect",connect:true,tall:true,title:T("Hauptkonto und Bot verbinden","Connect main account and bot"),text:T("Verbinde zuerst das Hauptkonto, danach den Bot. Twitch zeigt jeweils diesen Dialog – prüfe oben, welches Konto angemeldet ist, und klicke auf „Autorisieren“.","Connect the main account first, then the bot. Twitch shows this dialog each time – check at the top which account is signed in and click “Authorize”."),
         image:"v2_06_authorize_dialog.png",marks:[mk(44.5,20,27,5.5,"Falsches Konto? Hier wechseln","Wrong account? Switch here","bottom"),mk(28.5,90.5,23.5,6.5,"Autorisieren","Authorize")],
         tip:{kind:"warn",text:T("Beim Bot ist im Browser meist noch dein Hauptkonto angemeldet. Klicke dann im Dialog auf „Nicht du? Abmelden“ und melde dich mit dem Bot-Konto an – oder öffne die Anmeldung in einem privaten Fenster.","For the bot your browser is usually still signed in with your main account. Click “not you? log out” in the dialog and sign in with the bot account – or open the sign-in in a private window.")}}
      ]
    });
  };
  const showKick=()=>{
    let index=0;
    shell("tutorials","Tutorials",L("KICK einrichten – eine App, zwei Konto-Autorisierungen.","KICK setup — one application, two account authorizations."),`<section class="card tutorialWizard"><button type="button" class="secondary tutorialOverviewBack" id="tutorialOverviewBack">← ${L("Alle Plattformen","All platforms")}</button><div class="tutorialLayout"><aside class="tutorialSteps" id="tutorialSteps"></aside><div class="tutorialMain"><div class="tutorialProgress"><span id="tutorialProgressBar"></span></div><div class="tutorialCounter" id="tutorialCounter"></div><h3 id="tutorialTitle"></h3><p id="tutorialText"></p><div class="tutorialImageFrame"><img id="tutorialImage" alt="KICK setup step"></div><div id="tutorialFields" class="tutorialFields"></div><div class="btnLine tutorialActions"><button type="button" class="secondary" id="tutorialPrev">${L("Zurück","Back")}</button><button type="button" class="secondary" id="tutorialDashboard">${L("KICK Dev öffnen","Open KICK Dev")}</button><button type="button" id="tutorialNext">${L("Weiter","Next")}</button></div><div class="small" id="tutorialResult"></div></div></div></section>`);
    const capture=()=>{
      const redirect=$("#tutorialRedirect"),clientId=$("#tutorialClientId"),clientSecret=$("#tutorialClientSecret"),main=$("#tutorialMainAccount"),bot=$("#tutorialBotAccount");
      if(redirect){kick.redirect_uri=redirect.value.trim();kick.redirect_url=kick.redirect_uri;}
      if(clientId)kick.client_id=clientId.value.trim();if(clientSecret)kick.client_secret=clientSecret.value.trim();
      if(main){kick.main=main.value.trim().replace(/^@/,"");kick.main_account=kick.main;kick.channel=kick.main;}
      if(bot){kick.bot=bot.value.trim().replace(/^@/,"");kick.bot_account=kick.bot;kick.bot_username=kick.bot;}
    };
    const save=async()=>{capture();kick.enabled=true;kick.autoconnect=true;return api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(all)});};
    const saveAndLogin=async account=>{
      const result=$("#tutorialResult");capture();
      if(!kick.client_id||!kick.client_secret||!kick.main||!kick.bot){result.textContent=L("Client ID, Client Secret, Hauptkonto und Botkonto werden benötigt.","Client ID, Client Secret, Main account, and Bot account are required.");return;}
      result.textContent=L("KICK-Einstellungen werden gespeichert...","Saving KICK settings...");const saved=await save();
      if(!saved.ok){result.textContent=L("Speichern fehlgeschlagen: ","Could not save: ")+(saved.error||L("Unbekannter Fehler","Unknown error"));return;}
      result.textContent=L(`Gespeichert. KICK-${account==='main'?"Hauptkonto":"Botkonto"}-Anmeldung wird geöffnet...`,`Saved. Opening KICK ${account==='main'?"Main":"Bot"} sign-in...`);
      const opened=await api(`/api/oauth/open/kick/${account}`,{timeoutMs:2500});
      if(!opened.ok)result.textContent=L("Gespeichert, aber die KICK-Anmeldung konnte nicht geöffnet werden: ","Saved, but KICK sign-in could not be opened: ")+(opened.error||L("Unbekannter Fehler","Unknown error"));
    };
    const render=()=>{
      const step=kickSteps[index],redirect=esc(kick.redirect_uri||kick.redirect_url||"http://localhost:17865/kick/callback");
      $("#tutorialSteps").innerHTML=kickSteps.map((item,i)=>`<button type="button" class="tutorialStep ${i===index?"active":""} ${i<index?"done":""}" data-step="${i}"><span>${i+1}</span><b>${esc(tutorialCopy(item.title))}</b></button>`).join("");
      $("#tutorialCounter").textContent=tutorialCounter(index,kickSteps.length);$("#tutorialTitle").textContent=tutorialCopy(step.title);$("#tutorialText").textContent=tutorialCopy(step.text);
      $("#tutorialImage").src=`/tutorial-asset/kick/${encodeURIComponent(step.image)}`;$("#tutorialImage").alt=tutorialCopy(step.title);$("#tutorialProgressBar").style.width=`${(index+1)/kickSteps.length*100}%`;
      const credentials=step.credentials||step.connect,accounts=step.accounts||step.connect;
      $("#tutorialFields").innerHTML=`${step.redirect||step.connect?`<label><div>Redirect URI</div><input id="tutorialRedirect" value="${redirect}" autocomplete="off"></label>`:""}${credentials?`<label><div>Client ID</div><input id="tutorialClientId" value="${esc(kick.client_id||"")}" autocomplete="off"></label><label><div>Client Secret</div><input id="tutorialClientSecret" type="password" value="${esc(kick.client_secret||"")}" autocomplete="off"></label>`:""}${accounts?`<label><div>${L("Name des Hauptkontos","Main account name")}</div><input id="tutorialMainAccount" value="${esc(kick.main_account||kick.main||"")}" autocomplete="off"></label><label><div>${L("Name des Botkontos","Bot account name")}</div><input id="tutorialBotAccount" value="${esc(kick.bot_account||kick.bot||"")}" autocomplete="off"></label>`:""}${step.connect?`<div class="tutorialConnectChoices"><button type="button" id="tutorialConnectMain">${L("Speichern & Hauptkonto anmelden","Save & sign in Main")}</button><button type="button" id="tutorialConnectBot">${L("Speichern & Botkonto anmelden","Save & sign in Bot")}</button></div>`:""}`;
      $("#tutorialPrev").disabled=index===0;$("#tutorialNext").hidden=!!step.connect;
      $$(".tutorialStep").forEach(button=>button.onclick=()=>{capture();index=Number(button.dataset.step);render();});
      if(step.connect){$("#tutorialConnectMain").onclick=()=>saveAndLogin("main");$("#tutorialConnectBot").onclick=()=>saveAndLogin("bot");}
    };
    $("#tutorialOverviewBack").onclick=showOverview;$("#tutorialPrev").onclick=()=>{capture();if(index>0){index--;render();}};
    $("#tutorialDashboard").onclick=()=>openExternal("https://kick.com/settings/developer");$("#tutorialNext").onclick=()=>{capture();if(index<kickSteps.length-1){index++;render();}};render();
  };
  const showGpt=()=>{
    let index=0;
    shell("tutorials","Tutorials",L("OpenAI API einrichten – Projekt-Key erstellen und Verbindung prüfen.","OpenAI API setup — create a project key and verify the connection."),`<section class="card tutorialWizard"><button type="button" class="secondary tutorialOverviewBack" id="tutorialOverviewBack">← ${L("Alle Plattformen","All platforms")}</button><div class="tutorialLayout"><aside class="tutorialSteps" id="tutorialSteps"></aside><div class="tutorialMain"><div class="tutorialProgress"><span id="tutorialProgressBar"></span></div><div class="tutorialCounter" id="tutorialCounter"></div><h3 id="tutorialTitle"></h3><p id="tutorialText"></p><div class="tutorialImageFrame"><img id="tutorialImage" alt="OpenAI API setup step"></div><div id="tutorialFields" class="tutorialFields"></div><div class="btnLine tutorialActions"><button type="button" class="secondary" id="tutorialPrev">${L("Zurück","Back")}</button><button type="button" class="secondary" id="tutorialDashboard">${L("OpenAI API Keys öffnen","Open OpenAI API Keys")}</button><button type="button" id="tutorialNext">${L("Weiter","Next")}</button></div><div class="small" id="tutorialResult"></div></div></div></section>`);
    const capture=()=>{const key=$("#tutorialApiKey"),org=$("#tutorialOrganization"),project=$("#tutorialProject");if(key)openai.api_key=key.value.trim();if(org)openai.organization=org.value.trim();if(project)openai.project=project.value.trim();};
    const saveAndConnect=async()=>{
      const result=$("#tutorialResult");capture();if(!openai.api_key){result.textContent=L("Ein OpenAI API-Key wird benötigt.","An OpenAI API key is required.");return;}
      openai.enabled=true;openai.autoconnect=true;delete openai.model;result.textContent=L("OpenAI API-Key wird gespeichert...","Saving the OpenAI API key...");
      const saved=await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(all)});
      if(!saved.ok){result.textContent=L("Speichern fehlgeschlagen: ","Could not save: ")+(saved.error||L("Unbekannter Fehler","Unknown error"));return;}
      result.textContent=L("Gespeichert. OpenAI-API-Verbindung wird geprüft...","Saved. Checking the OpenAI API connection...");const checked=await api("/api/test-platform/openai",{timeoutMs:15000});
      result.textContent=checked.ok?L("Verbunden: ","Connected: ")+(checked.detail||L("OpenAI API-Key geprüft","OpenAI API key verified")):L("Verbindung fehlgeschlagen: ","Connection failed: ")+(checked.detail||checked.error||L("Unbekannter Fehler","Unknown error"));
    };
    const render=()=>{
      const step=gptSteps[index];$("#tutorialSteps").innerHTML=gptSteps.map((item,i)=>`<button type="button" class="tutorialStep ${i===index?"active":""} ${i<index?"done":""}" data-step="${i}"><span>${i+1}</span><b>${esc(tutorialCopy(item.title))}</b></button>`).join("");
      $("#tutorialCounter").textContent=tutorialCounter(index,gptSteps.length);$("#tutorialTitle").textContent=tutorialCopy(step.title);$("#tutorialText").textContent=tutorialCopy(step.text);
      $("#tutorialImage").src=`/tutorial-asset/gpt/${encodeURIComponent(step.image)}`;$("#tutorialImage").alt=tutorialCopy(step.title);$("#tutorialProgressBar").style.width=`${(index+1)/gptSteps.length*100}%`;
      $("#tutorialFields").innerHTML=step.credentials?`<label><div>API-Key</div><input id="tutorialApiKey" type="password" value="${esc(openai.api_key||"")}" autocomplete="off"></label>`:"";
      $("#tutorialPrev").disabled=index===0;$("#tutorialNext").textContent=step.connect?L("OpenAI API speichern & verbinden","Save & connect OpenAI API"):L("Weiter","Next");
      $$(".tutorialStep").forEach(button=>button.onclick=()=>{capture();index=Number(button.dataset.step);render();});
    };
    $("#tutorialOverviewBack").onclick=showOverview;$("#tutorialPrev").onclick=()=>{capture();if(index>0){index--;render();}};
    $("#tutorialDashboard").onclick=()=>openExternal("https://platform.openai.com/api-keys");$("#tutorialNext").onclick=()=>{capture();if(index<gptSteps.length-1){index++;render();}else saveAndConnect();};render();
  };
  const showTiktok=()=>{
    let index=0;
    shell("tutorials","Tutorials",L("TikTok einrichten – getrennte Browserprofile für Main und Bot.","TikTok setup — separate browser profiles for Main and Bot."),`<section class="card tutorialWizard"><button type="button" class="secondary tutorialOverviewBack" id="tutorialOverviewBack">← ${L("Alle Plattformen","All platforms")}</button><div class="tutorialLayout"><aside class="tutorialSteps" id="tutorialSteps"></aside><div class="tutorialMain"><div class="tutorialProgress"><span id="tutorialProgressBar"></span></div><div class="tutorialCounter" id="tutorialCounter"></div><h3 id="tutorialTitle"></h3><p id="tutorialText"></p><div class="tutorialImageFrame"><img id="tutorialImage" alt="TikTok setup step"></div><div id="tutorialFields" class="tutorialFields"></div><div class="btnLine tutorialActions"><button type="button" class="secondary" id="tutorialPrev">${L("Zurück","Back")}</button><button type="button" id="tutorialNext">${L("Weiter","Next")}</button></div><div class="small" id="tutorialResult"></div></div></div></section>`);
    const capture=()=>{
      const main=$("#tutorialMainAccount"),bot=$("#tutorialBotAccount"),testEnabled=$("#tutorialTestEnabled"),testChannel=$("#tutorialTestChannel");
      if(main){tiktok.main=main.value.trim().replace(/^@/,"");tiktok.main_account=tiktok.main;tiktok.unique_id=tiktok.main;}
      if(bot){tiktok.bot=bot.value.trim().replace(/^@/,"");tiktok.bot_account=tiktok.bot;}
      if(testEnabled)tiktok.test_channel_enabled=testEnabled.checked;
      if(testChannel)tiktok.test_channel=testChannel.value.trim().replace(/^@/,"");
      const useTest=!!tiktok.test_channel_enabled&&!!tiktok.test_channel;
      tiktok.active_read_channel=useTest?tiktok.test_channel:(tiktok.main_account||"");
      tiktok.live_url=tiktok.active_read_channel?`https://www.tiktok.com/@${tiktok.active_read_channel}/live`:"";
      tiktok.resolved_live_url=tiktok.live_url;
    };
    const save=async()=>{capture();tiktok.enabled=true;tiktok.autoconnect=true;return api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(all)});};
    const saveAndOpen=async account=>{
      const result=$("#tutorialResult");capture();const accountName=account==="main"?tiktok.main:tiktok.bot;
      if(!accountName){result.textContent=L(`Trage zuerst den Namen des ${account==='main'?"Hauptkontos":"Botkontos"} ein.`,`Enter the ${account==='main'?"Main":"Bot"} account name first.`);return;}
      result.textContent=L("TikTok-Einstellungen werden gespeichert...","Saving TikTok settings...");const saved=await save();if(!saved.ok){result.textContent=L("Speichern fehlgeschlagen: ","Could not save: ")+(saved.error||L("Unbekannter Fehler","Unknown error"));return;}
      result.textContent=L(`Das getrennte ${account==='main'?"Hauptkonto":"Botkonto"}-Anmeldefenster wird geöffnet...`,`Opening the separate ${account==='main'?"Main":"Bot"} login window...`);
      const opened=await api(`/api/tiktok/open/${account}`,{timeoutMs:10000});
      result.textContent=opened.ok?(opened.already_logged_in?L(`${account==='main'?"Hauptkonto":"Botkonto"} ist bereits angemeldet.`,`${account==='main'?"Main":"Bot"} is already signed in.`):L(`${account==='main'?"Hauptkonto":"Botkonto"}-Anmeldefenster geöffnet. Schließe die Anmeldung dort ab.`,`${account==='main'?"Main":"Bot"} login window opened. Complete the login there.`)):L("TikTok konnte nicht geöffnet werden: ","Could not open TikTok: ")+(opened.error||L("Unbekannter Fehler","Unknown error"));
    };
    const saveFinal=async()=>{
      const result=$("#tutorialResult");capture();if(!tiktok.main||!tiktok.bot){result.textContent=L("Hauptkonto und Botkonto werden benötigt.","Main and Bot account names are required.");return;}
      if(tiktok.test_channel_enabled&&!tiktok.test_channel){result.textContent=L("Trage einen Testkanal ein oder deaktiviere ihn.","Enter a test channel or disable Test channel.");return;}
      const saved=await save();if(!saved.ok){result.textContent=L("Speichern fehlgeschlagen: ","Could not save: ")+(saved.error||L("Unbekannter Fehler","Unknown error"));return;}
      const status=await api("/api/status");const state=status.platforms?.tiktok||{};
      result.textContent=L(`Gespeichert. Aktiver Lesekanal: ${tiktok.active_read_channel||"keiner"}. Status: ${localizedPlatformStatus(state,true)}.`,`Saved. Active read channel: ${tiktok.active_read_channel||"none"}. Status: ${localizedPlatformStatus(state,true)}.`);
    };
    const render=()=>{
      const step=tiktokSteps[index];$("#tutorialSteps").innerHTML=tiktokSteps.map((item,i)=>`<button type="button" class="tutorialStep ${i===index?"active":""} ${i<index?"done":""}" data-step="${i}"><span>${i+1}</span><b>${esc(tutorialCopy(item.title))}</b></button>`).join("");
      $("#tutorialCounter").textContent=tutorialCounter(index,tiktokSteps.length);$("#tutorialTitle").textContent=tutorialCopy(step.title);$("#tutorialText").textContent=tutorialCopy(step.text);
      $("#tutorialImage").src=`/tutorial-asset/tiktok/${encodeURIComponent(step.image)}`;$("#tutorialImage").alt=tutorialCopy(step.title);$("#tutorialProgressBar").style.width=`${(index+1)/tiktokSteps.length*100}%`;
      $("#tutorialFields").innerHTML=`${step.accounts?`<label><div>${L("Hauptkonto ohne @","Main account name (without @)")}</div><input id="tutorialMainAccount" value="${esc(tiktok.main_account||tiktok.main||"")}" autocomplete="off"></label><label><div>${L("Botkonto ohne @","Bot account name (without @)")}</div><input id="tutorialBotAccount" value="${esc(tiktok.bot_account||tiktok.bot||"")}" autocomplete="off"></label>`:""}${step.testChannel?`<label class="tutorialCheckbox"><input id="tutorialTestEnabled" type="checkbox" ${tiktok.test_channel_enabled?"checked":""}><span>${L("Testkanal aktivieren","Enable test channel")}</span></label><label><div>${L("Testkanal ohne @","Test channel name (without @)")}</div><input id="tutorialTestChannel" value="${esc(tiktok.test_channel||"")}" autocomplete="off"></label>`:""}${step.mainLogin?`<div class="tutorialConnectChoices one"><button type="button" id="tutorialLoginMain">${L("Speichern & Hauptkonto-Anmeldung öffnen","Save & open Main login")}</button></div>`:""}${step.botLogin?`<div class="tutorialConnectChoices one"><button type="button" id="tutorialLoginBot">${L("Speichern & Botkonto-Anmeldung öffnen","Save & open Bot login")}</button></div>`:""}`;
      $("#tutorialPrev").disabled=index===0;$("#tutorialNext").textContent=step.connect?L("TikTok-Einstellungen speichern","Save TikTok settings"):L("Weiter","Next");
      $$(".tutorialStep").forEach(button=>button.onclick=()=>{capture();index=Number(button.dataset.step);render();});
      if(step.mainLogin)$("#tutorialLoginMain").onclick=()=>saveAndOpen("main");if(step.botLogin)$("#tutorialLoginBot").onclick=()=>saveAndOpen("bot");
    };
    $("#tutorialOverviewBack").onclick=showOverview;$("#tutorialPrev").onclick=()=>{capture();if(index>0){index--;render();}};
    $("#tutorialNext").onclick=()=>{capture();if(index<tiktokSteps.length-1){index++;render();}else saveFinal();};render();
  };
  const showObs=()=>{
    let index=0;
    shell("tutorials","Tutorials",L("OBS-WebSocket einrichten und die lokale Verbindung testen.","OBS WebSocket setup — configure and test the local connection."),`<section class="card tutorialWizard"><button type="button" class="secondary tutorialOverviewBack" id="tutorialOverviewBack">← ${L("Alle Plattformen","All platforms")}</button><div class="tutorialLayout"><aside class="tutorialSteps" id="tutorialSteps"></aside><div class="tutorialMain"><div class="tutorialProgress"><span id="tutorialProgressBar"></span></div><div class="tutorialCounter" id="tutorialCounter"></div><h3 id="tutorialTitle"></h3><p id="tutorialText"></p><div class="tutorialImageFrame"><img id="tutorialImage" alt="OBS WebSocket setup"></div><div id="tutorialFields" class="tutorialFields"></div><div class="btnLine tutorialActions"><button type="button" class="secondary" id="tutorialPrev">${L("Zurück","Back")}</button><button type="button" id="tutorialNext">${L("Weiter","Next")}</button></div><div class="small" id="tutorialResult"></div></div></div></section>`);
    const capture=()=>{const host=$("#tutorialObsHost"),port=$("#tutorialObsPort"),password=$("#tutorialObsPassword");if(host)obs.host=host.value.trim();if(port)obs.port=port.value.trim();if(password)obs.password=password.value;obs.url=`ws://${obs.host||"127.0.0.1"}:${obs.port||"4455"}`;};
    const saveAndTest=async()=>{
      const result=$("#tutorialResult");capture();obs.enabled=true;obs.autoconnect=true;result.textContent=L("OBS-Einstellungen werden gespeichert...","Saving OBS settings...");
      const saved=await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(all)});if(!saved.ok){result.textContent=L("Speichern fehlgeschlagen: ","Could not save: ")+(saved.error||L("Unbekannter Fehler","Unknown error"));return;}
      result.textContent=L("Gespeichert. OBS-Verbindung wird getestet...","Saved. Testing the OBS connection...");const checked=await api("/api/test-platform/obs",{timeoutMs:10000});
      result.textContent=checked.ok?L("Verbunden: ","Connected: ")+(checked.detail||"OBS WebSocket"):L("Verbindung fehlgeschlagen: ","Connection failed: ")+(checked.detail||checked.error||L("Unbekannter Fehler","Unknown error"));
    };
    const render=()=>{const step=obsSteps[index];$("#tutorialSteps").innerHTML=obsSteps.map((item,i)=>`<button type="button" class="tutorialStep ${i===index?"active":""} ${i<index?"done":""}" data-step="${i}"><span>${i+1}</span><b>${esc(tutorialCopy(item.title))}</b></button>`).join("");$("#tutorialCounter").textContent=L(`Schritt ${index+1} von ${obsSteps.length}`,`Step ${index+1} of ${obsSteps.length}`);$("#tutorialTitle").textContent=tutorialCopy(step.title);$("#tutorialText").textContent=tutorialCopy(step.text);$("#tutorialImage").src=`/tutorial-asset/obs/${encodeURIComponent(step.image)}`;$("#tutorialImage").alt=tutorialCopy(step.title);$("#tutorialProgressBar").style.width=`${(index+1)/obsSteps.length*100}%`;$("#tutorialFields").innerHTML=step.credentials?`<label><div>Host</div><input id="tutorialObsHost" value="${esc(obs.host||"127.0.0.1")}"></label><label><div>Port</div><input id="tutorialObsPort" value="${esc(obs.port||"4455")}"></label><label><div>${L("Passwort","Password")}</div><input id="tutorialObsPassword" type="password" value="${esc(obs.password||"")}"></label>`:"";$("#tutorialPrev").disabled=index===0;$("#tutorialNext").textContent=step.connect?L("Speichern & Verbindung testen","Save & test connection"):L("Weiter","Next");$$(".tutorialStep").forEach(button=>button.onclick=()=>{capture();index=Number(button.dataset.step);render();});};
    $("#tutorialOverviewBack").onclick=showOverview;$("#tutorialPrev").onclick=()=>{capture();if(index>0){index--;render();}};$("#tutorialNext").onclick=()=>{capture();if(index<obsSteps.length-1){index++;render();}else saveAndTest();};render();
  };
  const showMeld=()=>{
    let index=0;
    shell("tutorials","Tutorials",L("MELD-Remoteverbindung aktivieren und lokal testen.","Enable MELD remote connections and test locally."),`<section class="card tutorialWizard"><button type="button" class="secondary tutorialOverviewBack" id="tutorialOverviewBack">← ${L("Alle Plattformen","All platforms")}</button><div class="tutorialLayout"><aside class="tutorialSteps" id="tutorialSteps"></aside><div class="tutorialMain"><div class="tutorialProgress"><span id="tutorialProgressBar"></span></div><div class="tutorialCounter" id="tutorialCounter"></div><h3 id="tutorialTitle"></h3><p id="tutorialText"></p><div class="tutorialImageFrame"><img id="tutorialImage" alt="MELD setup"></div><div id="tutorialFields" class="tutorialFields"></div><div class="btnLine tutorialActions"><button type="button" class="secondary" id="tutorialPrev">${L("Zurück","Back")}</button><button type="button" id="tutorialNext">${L("Weiter","Next")}</button></div><div class="small" id="tutorialResult"></div></div></div></section>`);
    const capture=()=>{const host=$("#tutorialMeldHost"),port=$("#tutorialMeldPort");if(host)meld.host=host.value.trim()||"127.0.0.1";if(port)meld.port=port.value.trim()||"13376";};
    const saveAndTest=async()=>{const result=$("#tutorialResult");capture();meld.enabled=true;meld.autoconnect=true;delete meld.password;all.plugins=all.plugins||{};all.plugins.meld_control=all.plugins.meld_control||{};all.plugins.meld_control.enabled=true;result.textContent=L("MELD-Einstellungen werden gespeichert...","Saving MELD settings...");const saved=await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(all)});if(!saved.ok){result.textContent=L("Speichern fehlgeschlagen: ","Could not save: ")+(saved.error||L("Unbekannter Fehler","Unknown error"));return;}result.textContent=L("Gespeichert. MELD-Verbindung wird getestet...","Saved. Testing the MELD connection...");const checked=await api("/api/test-platform/meld",{timeoutMs:10000});result.textContent=checked.ok?L("Verbunden: ","Connected: ")+(checked.detail||"MELD"):L("Verbindung fehlgeschlagen: ","Connection failed: ")+(checked.detail||checked.error||L("Unbekannter Fehler","Unknown error"));};
    const render=()=>{const step=meldSteps[index];$("#tutorialSteps").innerHTML=meldSteps.map((item,i)=>`<button type="button" class="tutorialStep ${i===index?"active":""} ${i<index?"done":""}" data-step="${i}"><span>${i+1}</span><b>${esc(tutorialCopy(item.title))}</b></button>`).join("");$("#tutorialCounter").textContent=tutorialCounter(index,meldSteps.length);$("#tutorialTitle").textContent=tutorialCopy(step.title);$("#tutorialText").textContent=tutorialCopy(step.text);$("#tutorialImage").src=`/tutorial-asset/meld/${encodeURIComponent(step.image)}`;$("#tutorialImage").alt=tutorialCopy(step.title);$("#tutorialProgressBar").style.width=`${(index+1)/meldSteps.length*100}%`;$("#tutorialFields").innerHTML=step.connect?`<label><div>Host</div><input id="tutorialMeldHost" value="${esc(meld.host||"127.0.0.1")}"></label><label><div>Port</div><input id="tutorialMeldPort" value="${esc(meld.port||"13376")}"></label>`:"";$("#tutorialPrev").disabled=index===0;$("#tutorialNext").textContent=step.connect?L("Speichern & Verbindung testen","Save & test connection"):L("Weiter","Next");$$(".tutorialStep").forEach(button=>button.onclick=()=>{capture();index=Number(button.dataset.step);render();});};
    $("#tutorialOverviewBack").onclick=showOverview;$("#tutorialPrev").onclick=()=>{capture();if(index>0){index--;render();}};$("#tutorialNext").onclick=()=>{capture();if(index<meldSteps.length-1){index++;render();}else saveAndTest();};render();
  };
  showOverview();
}
async function renderChat(){
  const [layout,state]=await Promise.all([api("/api/desktop-chat/layout"),api("/api/desktop-chat/state")]);
  const style=layout.style||{};
  const alerts=layout.alerts||{}, alertPlatforms=alerts.platforms||{};
  const viewers=layout.viewers||{};
  const spotify=layout.spotify||{};
  const systemInfo=layout.systemInfo||{};
  queueMicrotask(()=>{const edit=$(".editDesktopChat");if(!edit||$(".closeDesktopChat"))return;const reset=document.createElement("button");reset.className="secondary resetDesktopChat";reset.textContent="Desktopfenster zuruecksetzen";reset.onclick=async()=>{if(!confirm("Desktopfenster auf Standardposition und -groesse zuruecksetzen?"))return;const r=await api("/api/desktop-chat/reset",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});if(!r.ok)alert(r.error||"Desktopfenster konnte nicht zurueckgesetzt werden");};const close=document.createElement("button");close.className="secondary closeDesktopChat";close.textContent="Desktopfenster schliessen";close.onclick=async()=>{const r=await api("/api/desktop-chat/close",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});if(!r.ok)alert(r.error||"Desktopfenster konnte nicht geschlossen werden");};/* [server] Kein zweiter Schliessen-Button, wenn der Server-Betrieb schon einen hat. */if($(".closeRemoteDesktopChat"))edit.before(reset);else edit.before(reset,close);});
  shell("chat","Chat","Gemeinsamer Chat für Dashboard, Browserquelle und Desktopfenster.",`<div class="btnLine"><button class="openDesktopChat">Desktopfenster öffnen</button>${("test_live" in state)?`<button class="secondary closeRemoteDesktopChat">Desktopfenster schließen</button><button class="secondary testLiveDesktopChat">${state.test_live?"Test-Live beenden":"Test-Live starten"}</button>`:""}<button class="secondary editDesktopChat">${state.editing?"Bearbeitung beenden":"Desktopfenster editieren"}</button><a class="btn secondary" href="/chat-browser" target="_blank">Browserfenster öffnen</a></div><section class="card desktopSettings"><h3>Desktopfenster Darstellung</h3><div class="platformForm"><label><div>Hintergrundfarbe</div><input name="background" type="color" value="${esc(style.background||"#0d101d")}"></label><label><div>Transparenz</div><input name="opacity" type="range" min="0" max="100" value="${esc(style.opacity??82)}"></label><label><div>Radien</div><input name="radius" type="range" min="0" max="100" value="${esc(style.radius??16)}"></label>${field("fontFamily","Schriftart",style.fontFamily||"Segoe UI")}${field("fontSize","Schriftgröße",style.fontSize||16,"number")}<label><div>Schriftfarbe</div><input name="textColor" type="color" value="${esc(style.textColor||"#ffffff")}"></label><label><div>Desktopfenster beim Toolstart öffnen</div><input class="desktopAutoStart" type="checkbox" ${layout.autoStart?"checked":""}></label></div></section><section class="card chatBox"><div class="messages" id="messages"></div><div class="sendRow"><input id="testmsg" data-i18n-skip placeholder="${L("Sende Nachricht","Send Message")}"><button id="sendMsg">Senden</button></div></section>`);
  const alertSettings=document.createElement("section");alertSettings.className="card desktopSettings";alertSettings.innerHTML=`<h3>${L("Alertbereich im Desktopfenster","Alert area in desktop window")}</h3><div class="platformForm"><label><div>${L("Alertbereich anzeigen","Show alert area")}</div><input class="alertEnabled" type="checkbox" ${alerts.enabled!==false?"checked":""}></label><label><div>${L("Alerts gleichzeitig","Simultaneous alerts")}</div><input class="alertMaxItems" type="number" min="1" max="20" value="${esc(alerts.maxItems??5)}"></label><label><div>${L("Uhrzeit anzeigen","Show time")}</div><input class="alertTimestamp" type="checkbox" ${alerts.showTimestamp!==false?"checked":""}></label><div class="alertPlatformToggles">${["twitch","tiktok","youtube","kick"].map(p=>`<label>${platformBadge(p)} <span>${platformLabel(p)}</span><input class="alertPlatform" data-platform="${p}" type="checkbox" ${alertPlatforms[p]!==false?"checked":""}></label>`).join("")}</div></div>`;$(".chatBox").before(alertSettings);
  const systemSettings=document.createElement("section");systemSettings.className="card desktopSettings";systemSettings.innerHTML=`<h3>${L("Systeminfo","System information")}</h3><div class="platformForm"><label><div>${L("Systemwarnungen anzeigen","Show system warnings")}</div><input class="systemInfoEnabled" type="checkbox" ${systemInfo.enabled!==false?"checked":""}></label><div class="hint">${L("Eigenes frei platzierbares Feld. Im Stream unsichtbar und nur bei einem echten Systemfehler sichtbar, zum Beispiel wenn keine Internetverbindung besteht.","Separate freely positionable field. Hidden on stream and shown only for a real system error, such as no internet connection.")}</div></div>`;alertSettings.after(systemSettings);
  const viewerSettings=document.createElement("section");viewerSettings.className="card desktopSettings";viewerSettings.innerHTML=`<h3>Zuschauerzahl</h3><div class="platformForm viewerCountSettings"><label><div>Zuschauerzahl anzeigen</div><input class="viewerCountEnabled" type="checkbox" ${viewers.enabled!==false?"checked":""}></label></div>`;systemSettings.after(viewerSettings);
  const spotifySettings=document.createElement("section");spotifySettings.className="card desktopSettings";spotifySettings.setAttribute("data-i18n-skip","");spotifySettings.innerHTML=`<h3>${L("Spotify im Desktopfenster","Spotify in the desktop window")}</h3><div class="platformForm viewerCountSettings"><label><div>${L("Spotify-Infobereich anzeigen","Show Spotify information")}</div><input class="spotifyInfoEnabled" type="checkbox" ${spotify.enabled===true?"checked":""}></label><div class="hint">${L("Im Bearbeitungsmodus ist der Spotify-Bereich ein eigenes Element und kann über oder neben der Zuschauerzahl platziert werden.","In edit mode, the Spotify area is a separate element that can be positioned above or beside the viewer count.")}</div></div>`;viewerSettings.after(spotifySettings);
  $(".alertTimestamp")?.closest("label")?.remove();
  $(".openDesktopChat").onclick=async()=>{const r=await api("/api/desktop-chat/open",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});if(!r.ok)alert(r.error||"Desktopfenster konnte nicht geöffnet werden");};
  // [server] Fenster auf dem Gaming-PC: schliessen und Test-Live (oeffnet das Fenster ohne echten Stream).
  if($(".testLiveDesktopChat")){
    $(".testLiveDesktopChat").onclick=async()=>{const current=await api("/api/desktop-chat/state");const next=!(current.ok===false?state.test_live:current.test_live);const r=await api("/api/desktop-chat/test-live",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({active:next})});if(r.ok===false){alert(r.error||L("Test-Live fehlgeschlagen","Live test failed"));return;}state.test_live=!!r.test_live;if(!next)state.editing=false;$(".testLiveDesktopChat").textContent=state.test_live?L("Test-Live beenden","Stop live test"):L("Test-Live starten","Start live test");$(".editDesktopChat").textContent=state.editing?"Bearbeitung beenden":"Desktopfenster editieren";};
    $(".closeRemoteDesktopChat").onclick=async()=>{await api("/api/desktop-chat/close",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});state.editing=false;$(".editDesktopChat").textContent="Desktopfenster editieren";};
  }
  $(".editDesktopChat").onclick=async()=>{const next=!state.editing;await api("/api/desktop-chat/edit",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({editing:next})});state.editing=next;$(".editDesktopChat").textContent=next?"Bearbeitung beenden":"Desktopfenster editieren";};
  $$(".desktopSettings input[name]").forEach(input=>input.oninput=async()=>{const current=await api("/api/desktop-chat/layout");const next=current&&current.ok!==false?structuredClone(current):structuredClone(layout);next.style=next.style||{};next.style[input.name]=input.type==="range"||input.type==="number"?Number(input.value):input.value;const out=await api("/api/desktop-chat/layout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(next)});if(out.ok!==false)Object.assign(layout,next);});
  $(".desktopAutoStart").onchange=async e=>{const next=structuredClone(layout);next.autoStart=e.target.checked;await api("/api/desktop-chat/layout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(next)});Object.assign(layout,next);};
  const saveAlertSettings=async()=>{const next=structuredClone(layout);next.alerts={enabled:$(".alertEnabled").checked,maxItems:Number($(".alertMaxItems").value)||5,showTimestamp:false,platforms:Object.fromEntries($$(".alertPlatform").map(input=>[input.dataset.platform,input.checked]))};const r=await api("/api/desktop-chat/layout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(next)});if(r.ok)Object.assign(layout,next);};
  $$(".alertEnabled,.alertPlatform").forEach(input=>input.onchange=saveAlertSettings);$(".alertMaxItems").onchange=saveAlertSettings;
  $(".systemInfoEnabled").onchange=async e=>{const current=await api("/api/desktop-chat/layout");const next=current&&current.ok!==false?structuredClone(current):structuredClone(layout);next.systemInfo={enabled:e.target.checked};const out=await api("/api/desktop-chat/layout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(next)});if(out.ok!==false)Object.assign(layout,next);};
  $(".viewerCountEnabled").onchange=async e=>{const current=await api("/api/desktop-chat/layout");const next=current&&current.ok!==false?structuredClone(current):structuredClone(layout);next.viewers={enabled:e.target.checked};const out=await api("/api/desktop-chat/layout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(next)});if(out.ok!==false)Object.assign(layout,next);};
  $(".spotifyInfoEnabled").onchange=async e=>{const current=await api("/api/desktop-chat/layout");const next=current&&current.ok!==false?structuredClone(current):structuredClone(layout);const wasEnabled=next.spotify?.enabled===true;next.spotify={enabled:e.target.checked};if(e.target.checked&&!wasEnabled){const v=next.viewerBar||{x:16,y:16,w:720,h:64};const h=Math.max(58,Math.min(90,Number(v.h||64)+12));let y=Number(v.y||16)-h-8;if(y<0)y=Number(v.y||16)+Number(v.h||64)+8;next.spotifyPanel={x:Number(v.x||16),y,w:Number(v.w||720),h};const bottom=y+h+8;if(next.chatPanel&&Number(next.chatPanel.y||0)<bottom){const dy=bottom-Number(next.chatPanel.y||0);next.chatPanel.y=Number(next.chatPanel.y||0)+dy;if(next.alertPanel)next.alertPanel.y=Number(next.alertPanel.y||0)+dy;}}const out=await api("/api/desktop-chat/layout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(next)});if(out.ok!==false)Object.assign(layout,next);};
  setupChatSend();
  refreshMessages();
}
async function renderObsMeld(){
  const settings=await api("/api/settings");
  const rules=Array.isArray(settings.automation_rules)?settings.automation_rules:[];
  rules.forEach((rule,index)=>{if(!rule.id)rule.id=`rule-${Date.now()}-${index}-${Math.random().toString(16).slice(2)}`;});
  const targets={obs:{connected:false,loading:true,scenes:[],sources:[],sources_by_scene:{},filters_by_scene:{}},meld:{connected:false,loading:true,scenes:[],sources:[],sources_by_scene:{}}};
  const targetLoad=(async()=>{
    let data={targets:{}};
    for(let attempt=0;attempt<4;attempt++){
      data=await api("/api/automation/targets",{timeoutMs:5000});
      const meld=data?.targets?.meld||{};
      if(meld.connected||(meld.scenes||[]).length||attempt===3)break;
      await new Promise(resolve=>setTimeout(resolve,500));
    }
    return data;
  })();
  const values={timer:[["interval",L("Alle X Minuten","Every X minutes")]],tiktok:[["latest_follow",L("Neuester Follow","Latest follow")],["top_liker",L("Top-Liker","Top liker")],["top_gifter",L("Top-Gifter","Top gifter")],["latest_gift",L("Neuestes Geschenk","Latest gift")],["like_total",L("Persönlicher Like-Zähler","Personal like counter")],["global_like_total",L("Globaler Like-Zähler","Global like counter")]],twitch:[["latest_follow",L("Neuester Follow","Latest follow")],["latest_subscribe",L("Neuestes Abo","Latest subscription")],["latest_raid",L("Letzter Raid","Latest raid")],["latest_donation",L("Letzte Spende","Latest donation")],["latest_bits",L("Letzte Bits","Latest bits")],["latest_viewer_streak",L("Viewer-Streak","Viewer streak")]],youtube:[["latest_member",L("Neuestes Mitglied","Latest member")],["latest_superchat",L("Letzter Superchat","Latest Super Chat")]],kick:[["latest_follow",L("Neuester Follow","Latest follow")],["latest_subscribe",L("Neuestes Abo","Latest subscription")]]};
  const option=(items,selected="")=>items.map(([v,l])=>`<option value="${esc(v)}" ${v===selected?"selected":""}>${esc(l)}</option>`).join("");
  const targetLabel=(key,value)=>`${key.toUpperCase()}${value.loading?L(" (lädt...)"," (loading...)"):(value.connected?"":String(value.detail||"").includes("aufgebaut")?L(" (verbindet...)"," (connecting...)"):L(" (nicht verbunden)"," (not connected)"))}`;
  const targetOptions=()=>Object.entries(targets).map(([key,value])=>[key,targetLabel(key,value)]);
  const actionLabels={text:L("Text schreiben + zeitweise einblenden","Write text + show temporarily"),text_show:L("Text schreiben + Quelle neu einblenden","Write text + re-show source"),show:L("Quelle einblenden","Show source"),play:L("Medienquelle abspielen","Play media source"),scene:L("Szene aktivieren","Activate scene"),filter_on:L("OBS-Szenenfilter aktivieren","Enable OBS scene filter"),filter_off:L("OBS-Szenenfilter deaktivieren","Disable OBS scene filter")};
  const filterActions=new Set(["filter_on","filter_off"]);
  const actionOptions=()=>Object.entries(actionLabels).filter(([key])=>($("#ruleTarget")?.value==="obs"||!filterActions.has(key))&&($("#rulePlatform")?.value!=="timer"||!textActions.has(key)));
  const textActions=new Set(["text","text_show"]);
  const isTextRule=r=>textActions.has(String(r?.action||"text").toLowerCase());
  const isShowRule=r=>String(r?.action||"").toLowerCase()==="show";
  const isLikeCounterRule=r=>String(r?.platform||"").toLowerCase()==="tiktok"&&["like_total","global_like_total"].includes(String(r?.value||"").toLowerCase());
  const isPersonalLikeCounterRule=r=>String(r?.platform||"").toLowerCase()==="tiktok"&&String(r?.value||"").toLowerCase()==="like_total";
  const isViewerStreakRule=r=>String(r?.platform||"").toLowerCase()==="twitch"&&String(r?.value||"").toLowerCase()==="latest_viewer_streak";
  const savedLikeUsers=()=>[...new Set(rules.map(r=>String(r?.likeUser||r?.like_user||"").trim()).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
  const defaultPreview=r=>{
    const label=(values[r.platform]||[]).find(x=>x[0]===r.value)?.[1]||r.value||L("Wert","Value");
    if(isLikeCounterRule(r))return `Test: ${isPersonalLikeCounterRule(r)?String(r.likeUser||"Chatter"):L("Alle Chatter","All chatters")} · ${L("Intervall","Interval")} ${Number(r.likeThreshold||0)||1} Likes`;
    if(isViewerStreakRule(r)){return String(r.streakTemplate||L("<user> hat einen Streak von <amount> Streams erreicht","<user> reached a streak of <amount> streams")).replaceAll("<user>","TestViewer").replaceAll("<amount>","3").replaceAll("{user}","TestViewer").replaceAll("{amount}","3");}
    return `Test: ${label}`;
  };
  const localizedPreview=(r,value)=>{
    const raw=String(value||"");
    if(window.APP_LANGUAGE!=="en"||!/^Test:\s*/i.test(raw))return raw;
    if(isLikeCounterRule(r)&&/Intervall/i.test(raw))return defaultPreview(r);
    const label=(values[r.platform]||[]).find(x=>x[0]===r.value)?.[1]||r.value||"Value";
    return `Test: ${label}`;
  };
  const persistRules=async()=>{
    return await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({automation_rules:rules})});
  };

  shell("obs_meld","OBS/Meld Integration",L("Dauerhafte Live-Werte oder zeitgesteuerte Aktionen gezielt in OBS oder Meld ausführen.","Write persistent live values or run timed actions in OBS or Meld."),`<section class="card integrationBuilder"><div class="integrationHead"><div><h3>${L("Neuen Eintrag anlegen","Create new entry")}</h3><div class="small">${L("Wähle zuerst den Auslöser. Weitere Optionen erscheinen passend zur Aktion.","Choose the trigger first. More options appear depending on the action.")}</div></div></div><div class="integrationFlow"><label><div>1 · ${L("Plattform/Timer","Platform/Timer")}</div><select id="rulePlatform">${option([["timer",L("Timer (plattformunabhängig)","Timer (platform-independent)")],["tiktok","TikTok"],["twitch","Twitch"],["youtube","YouTube"],["kick","Kick"]])}</select></label><label><div>2 · ${L("Live-Wert/Auslöser","Live value/trigger")}</div><select id="ruleValue"></select></label><label><div>3 · ${L("Ausgabe","Output")}</div><select id="ruleTarget">${option(targetOptions())}</select></label><label><div>4 · ${L("Szene","Scene")}</div><select id="ruleScene"></select></label><label><div>5 · ${L("Quelle","Source")}</div><select id="ruleSource"></select></label></div><div class="integrationName"><label><div>${L("Name dieses Eintrags","Name of this entry")}</div><input id="ruleName" placeholder="${L("z. B. Layer nach 30 Sekunden","e.g. layer after 30 seconds")}"></label><div class="ruleFormActions"><button id="saveRule">${L("Speichern","Save")}</button><button class="secondary" id="clearRule">${L("Ändern abbrechen","Cancel editing")}</button></div></div></section><section class="card integrationListCard"><div class="integrationListHead"><div><h3>${L("Gespeicherte Einträge","Saved entries")}</h3><span class="small">${L("Einträge aufeinander ziehen, um sie zu gruppieren.","Drag entries onto each other to group them.")}</span></div></div><div id="ruleUngroupDrop" class="ruleUngroupDrop">${L("Eintrag hier ablegen, um ihn aus der Gruppe zu lösen","Drop entry here to remove it from its group")}</div><div id="ruleList" class="ruleList"></div></section>`);
  const reloadButton=document.createElement("button");
  reloadButton.className="secondary targetReload";
  reloadButton.textContent=L("Szenen & Quellen neu laden","Reload scenes & sources");
  reloadButton.onclick=async()=>{await api("/api/automation/reload-targets",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});setTimeout(renderObsMeld,900);};
  $(".integrationBuilder").append(reloadButton);

  const actionField=document.createElement("label");
  actionField.innerHTML=`<div>6 · ${L("Aktion","Action")}</div><select id="ruleAction">${option(actionOptions())}</select>`;
  $(".integrationFlow").append(actionField);
  const timerDelayField=document.createElement("label");
  timerDelayField.className="timerDelayField";
  timerDelayField.innerHTML=`<div>7 · ${L("Alle X Minuten auslösen","Trigger every X minutes")}</div><input id="ruleIntervalMinutes" type="number" min="0.1" max="1440" step="0.1" value="5" title="${esc(L("Die Aktion wird in diesem Minutenintervall wiederholt.","The action repeats at this interval in minutes."))}">`;
  $(".integrationFlow").append(timerDelayField);
  const likeCounterField=document.createElement("div");
  likeCounterField.className="likeCounterFields";
  likeCounterField.innerHTML=`<label><div>7 · Chatter</div><input id="ruleLikeUser" title="${esc(L("TikTok-Name exakt eingeben","Enter exact TikTok name"))}" list="ruleLikeUserList" placeholder="${L("TikTok-Name exakt eingeben","Enter exact TikTok name")}"></label><label><div>8 · ${L("Auslösen alle X Likes","Trigger every X likes")}</div><input id="ruleLikeThreshold" title="${esc(L("Die Aktion wird bei jedem Intervall erneut ausgeführt, z. B. bei 50, 100 und 150 Likes.","The action repeats at every interval, e.g. at 50, 100 and 150 likes."))}" type="number" min="1" step="1" value="10"></label><datalist id="ruleLikeUserList"></datalist>`;
  $(".integrationFlow").append(likeCounterField);
  const viewerStreakField=document.createElement("div");
  viewerStreakField.className="viewerStreakFields";
  viewerStreakField.innerHTML=`<label><div>7 · ${L("Gesendeter Text","Text to send")}</div><input id="ruleStreakTemplate" title="${esc(L("Vorlagen: <user> = Twitch-Name, <amount> = Anzahl der Streams","Templates: <user> = Twitch name, <amount> = stream count"))}" value="${esc(L("<user> hat einen Streak von <amount> Streams erreicht","<user> reached a streak of <amount> streams"))}"></label><label class="settingsBool"><input id="ruleWriteToFile" type="checkbox"><span>${L("Zusätzlich in Datei schreiben","Also write to file")}</span></label><label class="viewerFileField"><div>${L("Ordner unter data","Folder under data")}</div><input id="ruleFileDirectory" value="twitch_alert" placeholder="twitch_alert"></label><label class="viewerFileField"><div>${L("Dateiname","File name")}</div><input id="ruleFileName" value="viewerstreak.txt" placeholder="viewerstreak.txt"></label>`;
  $(".integrationFlow").append(viewerStreakField);
  const hideSecondsField=document.createElement("label");
  hideSecondsField.className="hideSecondsField";
  hideSecondsField.innerHTML=`<div>7 · ${L("Nach X Sekunden ausblenden/zurück","Hide/back after X seconds")}</div><input id="ruleHideSeconds" title="${esc(L("0 = nicht automatisch ausblenden oder zurückschalten.","0 = do not hide or switch back automatically."))}" type="number" min="0" max="3600" step="0.1" value="4">`;
  $(".integrationFlow").append(hideSecondsField);
  const filterField=document.createElement("label");
  filterField.className="filterField";
  filterField.innerHTML=`<div>7 · ${L("Szenenfilter","Scene filter")}</div><select id="ruleFilter"></select>`;
  $(".integrationFlow").append(filterField);
  const startupField=document.createElement("label");
  startupField.className="textStartupField";
  startupField.innerHTML=`<div>${L("Text beim Programmstart","Text on tool startup")}</div><select id="ruleStartup"><option value="keep">${L("Letzten Wert behalten","Keep last value")}</option><option value="placeholder">${L("Platzhalter anzeigen","Show placeholder")}</option></select>`;
  $(".integrationFlow").append(startupField);
  const placeholderField=document.createElement("label");
  placeholderField.className="textPlaceholderField";
  placeholderField.innerHTML=`<div>${L("Platzhalter","Placeholder")}</div><input id="rulePlaceholder" value="---" placeholder="${L("z. B. noch keine Daten","e.g. no data yet")}">`;
  $(".integrationFlow").append(placeholderField);

  const fillLikeUserList=()=>{$("#ruleLikeUserList").innerHTML=savedLikeUsers().map(x=>`<option value="${esc(x)}"></option>`).join("");};
  const selectedIsLikeCounter=()=>$("#rulePlatform").value==="tiktok"&&["like_total","global_like_total"].includes($("#ruleValue").value);
  const updateViewerFileFields=()=>{$$(".viewerFileField").forEach(field=>field.hidden=!$("#ruleWriteToFile").checked);};
  const isFilterAction=()=>filterActions.has($("#ruleAction")?.value);
  const refreshActions=()=>{const select=$("#ruleAction");if(!select)return;const selected=select.value;select.innerHTML=option(actionOptions(),selected);if(selected&&[...select.options].some(item=>item.value===selected))select.value=selected;else select.value=select.options[0]?.value||"show";};
  const toggleTextOptions=()=>{const action=$("#ruleAction").value,text=isTextRule({action}),placeholder=$("#ruleStartup").value==="placeholder",streak=text&&$("#rulePlatform").value==="twitch"&&$("#ruleValue").value==="latest_viewer_streak",timerRule=$("#rulePlatform").value==="timer",filterAction=isFilterAction()&&$("#ruleTarget").value==="obs",timedAction=["text","show","text_show","play","scene"].includes(action),likeCounter=selectedIsLikeCounter(),personalLike=$("#ruleValue").value==="like_total";timerDelayField.hidden=!timerRule;timerDelayField.style.display=timerRule?"":"none";startupField.hidden=!text||streak||timerRule;startupField.style.display=text&&!streak&&!timerRule?"":"none";placeholderField.hidden=!text||!placeholder||streak||timerRule;placeholderField.style.display=text&&placeholder&&!streak&&!timerRule?"":"none";likeCounterField.hidden=!likeCounter;likeCounterField.style.display=likeCounter?"":"none";$("#ruleLikeUser").closest("label").hidden=!personalLike;viewerStreakField.hidden=!streak;viewerStreakField.style.display=streak?"":"none";hideSecondsField.hidden=!timedAction;hideSecondsField.style.display=timedAction?"":"none";filterField.hidden=!filterAction;filterField.style.display=filterAction?"":"none";$("#ruleSource").closest("label").hidden=filterAction||action==="scene";};
  $("#ruleAction").onchange=()=>{toggleTextOptions();refreshFilters();};$("#ruleStartup").onchange=toggleTextOptions;
  $("#ruleWriteToFile").onchange=updateViewerFileFields;

  let editIndex=-1;
  const refreshFilters=()=>{const target=targets[$("#ruleTarget").value]||{},scene=$("#ruleScene").value,filters=(target.filters_by_scene||{})[scene]||[];$("#ruleFilter").innerHTML=option(filters.length?filters.map(x=>[x,x]):[["",L("Keine Filter in dieser Szene","No filters in this scene")]]);};
  const refreshSources=()=>{const target=targets[$("#ruleTarget").value]||{},scene=$("#ruleScene").value,sources=(target.sources_by_scene||{})[scene]||[];$("#ruleSource").innerHTML=option(sources.length?sources.map(x=>[x,x]):[["",L("Keine Quelle in dieser Szene","No source in this scene")]]);refreshFilters();};
  const refreshTargets=()=>{refreshActions();const key=$("#ruleTarget").value,target=targets[key]||{},scenes=target.scenes||[];$("#ruleScene").innerHTML=option(scenes.length?scenes.map(x=>[x,x]):[[target.loading?"loading":"",target.loading?L("Szenen werden geladen...","Loading scenes..."):L("Zuerst OBS/Meld verbinden","Connect OBS/Meld first")]]);refreshSources();toggleTextOptions();};
  const refreshValues=()=>{$("#ruleValue").innerHTML=option(values[$("#rulePlatform").value]||[]);if(editIndex>=0){const rule=rules[editIndex];$("#ruleIntervalMinutes").value=rule?.intervalMinutes??rule?.interval_minutes??5;}toggleTextOptions();};
  const readRule=()=>{
    const previous=editIndex>=0?rules[editIndex]:{};
    const r={id:previous.id||`rule-${Date.now()}-${Math.random().toString(16).slice(2)}`,parentTrigger:previous.parentTrigger||previous.parent_trigger||"",groupName:previous.groupName||previous.group_name||"",name:$("#ruleName").value.trim()||`${platformLabel($("#rulePlatform").value)} ${$("#ruleValue").selectedOptions[0]?.textContent||L("Wert","Value")}`,platform:$("#rulePlatform").value,value:$("#ruleValue").value,target:$("#ruleTarget").value,scene:$("#ruleScene").value,source:$("#ruleSource").value,filter:$("#ruleFilter").value,action:$("#ruleAction").value,startup:$("#ruleStartup").value,placeholder:$("#rulePlaceholder").value.trim()||"---"};
    if(r.platform==="timer")r.intervalMinutes=Math.max(0.1,Math.min(1440,Number($("#ruleIntervalMinutes").value)||1));
    if(["text","show","text_show","play","scene"].includes(r.action))r.hideSeconds=Math.max(0,Number($("#ruleHideSeconds").value)||0);
    if(isLikeCounterRule(r)){if(isPersonalLikeCounterRule(r))r.likeUser=$("#ruleLikeUser").value.trim();r.likeThreshold=Math.max(1,Number($("#ruleLikeThreshold").value)||1);}
    if(isViewerStreakRule(r))r.streakTemplate=$("#ruleStreakTemplate").value.trim()||L("<user> hat einen Streak von <amount> Streams erreicht","<user> reached a streak of <amount> streams");
    if(isViewerStreakRule(r)){r.writeToFile=$("#ruleWriteToFile").checked;r.fileDirectory=$("#ruleFileDirectory").value.trim()||"twitch_alert";r.fileName=$("#ruleFileName").value.trim()||"viewerstreak.txt";}
    return r;
  };
  const runRuleTest=async (r,previewText)=>{
    const body={...r};
    if(isTextRule(r))body.preview=String(previewText||r.testText||defaultPreview(r));
    const result=$("#ruleTestResult");
    if(result)result.textContent=L("Teste...","Testing...");
    const out=await api("/api/automation/test",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const message=out.ok?(out.detail||L("Test gesendet.","Test sent.")):(out.error||out.detail||L("Regeltest fehlgeschlagen","Rule test failed"));
    if(result)result.textContent=message;
    if(!out.ok)console.warn(L("Regeltest fehlgeschlagen","Rule test failed"),message);
    return out;
  };
  const renderRules=()=>{
    fillLikeUserList();
    const orderedRules=rules.map((r,i)=>({r,i})).reverse();
    $("#ruleList").innerHTML=orderedRules.length?orderedRules.map(({r,i})=>{
      const textRule=isTextRule(r);
      const testText=localizedPreview(r,r.testText||defaultPreview(r));
      const valueLabel=(values[r.platform]||[]).find(x=>x[0]===r.value)?.[1]||r.value;
      const condition=isLikeCounterRule(r)?` · ${isPersonalLikeCounterRule(r)?`${L("Benutzer","User")}: ${esc(r.likeUser||"-")} · `:""}${L("alle","every")} ${esc(r.likeThreshold||"-")} Likes`:r.platform==="timer"?` · ${L("alle","every")} ${esc(r.intervalMinutes??r.interval_minutes??1)} ${L("Minuten","minutes")}`:"";
      const fileInfo=isViewerStreakRule(r)&&(r.writeToFile??r.write_to_file)?` · ${L("Datei","File")}: data/${esc(r.fileDirectory||r.file_directory||"twitch_alert")}/${esc(r.fileName||r.file_name||"viewerstreak.txt")}`:"";
      const actionKey=String(r.action||"").toLowerCase();
      const sceneSeconds=Number(r.hideSeconds??r.hide_seconds??0)||0;
      const showInfo=["text","show","text_show","play"].includes(actionKey)?` · ${L("ausblenden nach","hide after")} ${esc(r.hideSeconds??4)}s`:actionKey==="scene"?(sceneSeconds>0?` · ${L("zurück nach","back after")} ${esc(sceneSeconds)}s`:` · ${L("bleibt aktiv","stays active")}`):"";
      const targetItem=["filter_on","filter_off"].includes(actionKey)?`${esc(r.scene||"-")} · ${esc(r.filter||"-")}`:actionKey==="scene"?`${esc(r.scene||"-")}`:`${esc(r.scene||"-")} · ${esc(r.source||"-")}`;
      const testControls=textRule
        ? `<label class="ruleTestField"><span>${L("Testtext","Test text")}</span><input class="savedRuleTestText" data-i="${i}" value="${esc(testText)}" placeholder="${L("Testtext","Test text")}"></label><button class="secondary testSavedRule" data-i="${i}">${L("Testen","Test")}</button>`
        : `<button class="secondary testSavedRule" data-i="${i}">${L("Testen","Test")}</button>`;
      return `<div class="ruleRow" draggable="true" data-rule-index="${i}" title="${L("Ziehen, um diesen Eintrag zu gruppieren oder zu lösen","Drag to group or ungroup this entry")}"><span class="ruleDragHandle" aria-hidden="true">⠿</span><div class="ruleMeta"><b>${esc(r.name)}</b><div class="small">${esc(platformLabel(r.platform))} · ${esc(valueLabel)}${condition}${fileInfo} → ${esc((r.target||"").toUpperCase())} · ${targetItem} · ${esc(actionLabels[r.action]||r.action||actionLabels.text)}${showInfo}</div></div><div class="ruleActions ${textRule?"hasText":"noText"}">${testControls}<button class="secondary editRule" data-i="${i}">${L("Ändern","Edit")}</button><button class="secondary deleteRule" data-i="${i}">${L("Löschen","Delete")}</button></div></div>`;
    }).join(""):`<div class="hint">${L("Noch keine Einträge. Lege oben einen dauerhaften Live-Wert an.","No entries yet. Create a persistent live value above.")}</div>`;
    $("#ruleList").insertAdjacentHTML("beforeend",`<div class="hint" id="ruleTestResult"></div>`);
    rules.forEach((root,rootIndex)=>{
      if(root.parentTrigger)return;
      const childIndices=rules.map((rule,index)=>String(rule.parentTrigger||rule.parent_trigger||"")===String(root.id)?index:-1).filter(index=>index>=0);
      if(!childIndices.length)return;
      const rootRow=$(`.editRule[data-i="${rootIndex}"]`)?.closest(".ruleRow");if(!rootRow)return;
      const folder=document.createElement("section");folder.className="triggerFolder";folder.dataset.rootIndex=String(rootIndex);folder.innerHTML=`<header class="triggerFolderHeader"><span>${L("Gemeinsamer Eintrag","Combined entry")}</span><input class="triggerGroupName" data-i="${rootIndex}" value="${esc(root.groupName||root.group_name||L("Neue Gruppe","New group"))}" aria-label="${L("Gruppenname","Group name")}"></header>`;rootRow.parentNode.insertBefore(folder,rootRow);folder.append(rootRow);rootRow.classList.add("triggerFolderMain");
      const groupButton=document.createElement("button");groupButton.type="button";groupButton.className="secondary testRuleGroup";groupButton.dataset.indices=[rootIndex,...childIndices].join(",");groupButton.textContent=L("Gruppe testen","Test group");$(".triggerFolderHeader",folder)?.append(groupButton);
      childIndices.forEach(index=>{const row=$(`.editRule[data-i="${index}"]`)?.closest(".ruleRow");if(row){row.classList.add("triggerFolderChild");folder.append(row);}});
    });
    let testTextSaveTimer=null;
    const queueTestTextSave=()=>{clearTimeout(testTextSaveTimer);testTextSaveTimer=setTimeout(()=>persistRules(),450);};
    $$('.savedRuleTestText').forEach(input=>{
      input.oninput=()=>{const i=Number(input.dataset.i);if(!rules[i])return;rules[i].testText=input.value;queueTestTextSave();};
      input.onchange=async()=>{const i=Number(input.dataset.i);if(!rules[i])return;rules[i].testText=input.value;await persistRules();};
    });
    $$('.triggerGroupName').forEach(input=>{
      input.onkeydown=event=>{if(event.key==="Enter")input.blur();};
      input.onchange=async()=>{const root=rules[Number(input.dataset.i)];if(!root)return;root.groupName=input.value.trim()||L("Neue Gruppe","New group");input.value=root.groupName;await persistRules();};
    });
    let draggedRuleIndex=-1;
    const rootIndexOf=index=>{const parentId=String(rules[index]?.parentTrigger||rules[index]?.parent_trigger||"");if(!parentId)return index;const rootIndex=rules.findIndex(rule=>String(rule.id)===parentId);return rootIndex>=0?rootIndex:index;};
    const groupRules=async(sourceIndex,targetIndex)=>{
      if(!rules[sourceIndex]||!rules[targetIndex]||sourceIndex===targetIndex)return;
      const targetRootIndex=rootIndexOf(targetIndex),sourceRootIndex=rootIndexOf(sourceIndex);
      if(targetRootIndex===sourceRootIndex)return;
      const source=rules[sourceIndex],targetRoot=rules[targetRootIndex];
      const sourceId=String(source.id||""),targetId=String(targetRoot.id||"");
      if(!sourceId||!targetId)return;
      rules.forEach(rule=>{if(String(rule.parentTrigger||rule.parent_trigger||"")===sourceId)rule.parentTrigger=targetId;});
      source.parentTrigger=targetId;source.groupName="";
      targetRoot.parentTrigger="";
      if(!String(targetRoot.groupName||targetRoot.group_name||"").trim())targetRoot.groupName=`${targetRoot.name||L("Eintrag","Entry")} + ${source.name||L("Eintrag","Entry")}`;
      await persistRules();renderRules();
    };
    const ungroupRule=async sourceIndex=>{
      const source=rules[sourceIndex];if(!source)return;
      const parentId=String(source.parentTrigger||source.parent_trigger||"");
      if(parentId){source.parentTrigger="";source.groupName="";await persistRules();renderRules();return;}
      const children=rules.filter(rule=>String(rule.parentTrigger||rule.parent_trigger||"")===String(source.id));
      if(!children.length)return;
      const promoted=children[0];promoted.parentTrigger="";promoted.groupName=source.groupName||source.group_name||L("Neue Gruppe","New group");
      children.slice(1).forEach(rule=>{rule.parentTrigger=promoted.id;});source.groupName="";
      await persistRules();renderRules();
    };
    $$('.ruleRow').forEach(row=>{
      row.ondragstart=event=>{if(event.target.closest?.("button,input,select,textarea")){event.preventDefault();return;}draggedRuleIndex=Number(row.dataset.ruleIndex);row.classList.add("dragging");event.dataTransfer.effectAllowed="move";event.dataTransfer.setData("text/plain",String(draggedRuleIndex));$("#ruleUngroupDrop")?.classList.add("active");};
      row.ondragend=()=>{row.classList.remove("dragging");$$('.dragOver').forEach(item=>item.classList.remove("dragOver"));$("#ruleUngroupDrop")?.classList.remove("active","dragOver");draggedRuleIndex=-1;};
      row.ondragover=event=>{event.preventDefault();event.dataTransfer.dropEffect="move";row.classList.add("dragOver");};
      row.ondragleave=()=>row.classList.remove("dragOver");
      row.ondrop=event=>{event.preventDefault();event.stopPropagation();row.classList.remove("dragOver");const source=draggedRuleIndex>=0?draggedRuleIndex:Number(event.dataTransfer.getData("text/plain"));groupRules(source,Number(row.dataset.ruleIndex));};
    });
    $$('.triggerFolder').forEach(folder=>{folder.ondragover=event=>{event.preventDefault();folder.classList.add("dragOver");};folder.ondragleave=event=>{if(!folder.contains(event.relatedTarget))folder.classList.remove("dragOver");};folder.ondrop=event=>{event.preventDefault();folder.classList.remove("dragOver");const source=draggedRuleIndex>=0?draggedRuleIndex:Number(event.dataTransfer.getData("text/plain"));groupRules(source,Number(folder.dataset.rootIndex));};});
    const ungroupDrop=$("#ruleUngroupDrop");if(ungroupDrop){ungroupDrop.ondragover=event=>{event.preventDefault();ungroupDrop.classList.add("dragOver");};ungroupDrop.ondragleave=()=>ungroupDrop.classList.remove("dragOver");ungroupDrop.ondrop=event=>{event.preventDefault();ungroupDrop.classList.remove("dragOver");const source=draggedRuleIndex>=0?draggedRuleIndex:Number(event.dataTransfer.getData("text/plain"));ungroupRule(source);};}
    $$('.testSavedRule').forEach(b=>b.onclick=async()=>{
      const i=Number(b.dataset.i),r=rules[i];
      if(!r)return;
      const input=$(`.savedRuleTestText[data-i="${i}"]`);
      const preview=input?input.value:(r.testText||defaultPreview(r));
      const old=b.textContent;
      b.disabled=true;
      b.textContent=L("Teste...","Testing...");
      try{
        if(input)r.testText=input.value;
        const out=await runRuleTest({...r},preview);
        if(input&&out.ok)await persistRules();
      }finally{
        b.disabled=false;
        b.textContent=old;
      }
    });
    $$('.testRuleGroup').forEach(button=>button.onclick=async()=>{const indices=String(button.dataset.indices||"").split(",").map(Number).filter(Number.isFinite);const old=button.textContent;button.disabled=true;button.textContent=L("Gruppe läuft...","Testing group...");try{await Promise.all(indices.map(index=>{const rule=rules[index];return rule?runRuleTest({...rule},rule.testText||defaultPreview(rule)):Promise.resolve();}));}finally{button.disabled=false;button.textContent=old;}});
    $$('.editRule').forEach(b=>b.onclick=()=>{const r=rules[Number(b.dataset.i)];editIndex=Number(b.dataset.i);$("#rulePlatform").value=r.platform;refreshValues();$("#ruleValue").value=r.value;$("#ruleTarget").value=r.target;refreshTargets();$("#ruleScene").value=r.scene||"";refreshSources();$("#ruleSource").value=r.source||"";$("#ruleAction").value=r.action||"text";$("#ruleFilter").value=r.filter||r.filterName||r.filter_name||"";$("#ruleStartup").value=r.startup||"keep";$("#rulePlaceholder").value=r.placeholder||"---";$("#ruleHideSeconds").value=r.hideSeconds??r.hide_seconds??4;$("#ruleLikeUser").value=r.likeUser||r.like_user||"";$("#ruleLikeThreshold").value=r.likeThreshold||r.like_threshold||10;$("#ruleStreakTemplate").value=r.streakTemplate||r.streak_template||(r.streakOutput==="name"?"<user>":r.streakOutput==="count"?"<amount>":L("<user> hat einen Streak von <amount> Streams erreicht","<user> reached a streak of <amount> streams"));$("#ruleWriteToFile").checked=!!(r.writeToFile??r.write_to_file);$("#ruleFileDirectory").value=r.fileDirectory||r.file_directory||"twitch_alert";$("#ruleFileName").value=r.fileName||r.file_name||"viewerstreak.txt";updateViewerFileFields();toggleTextOptions();$("#ruleName").value=r.name;$("#saveRule").textContent=L("Änderung speichern","Save changes");});
    $$('.deleteRule').forEach(b=>b.onclick=async()=>{const index=Number(b.dataset.i),removedId=String(rules[index]?.id||"");rules.splice(index,1);if(removedId)rules.forEach(rule=>{if(String(rule.parentTrigger||rule.parent_trigger||"")===removedId)rule.parentTrigger="";});await persistRules();renderRules();});
  };
  $("#rulePlatform").onchange=()=>{refreshValues();refreshActions();toggleTextOptions();};$("#ruleValue").onchange=toggleTextOptions;$("#ruleTarget").onchange=refreshTargets;$("#ruleScene").onchange=refreshSources;
  $("#clearRule").onclick=()=>{editIndex=-1;$("#ruleName").value="";$("#ruleLikeUser").value="";$("#ruleLikeThreshold").value=10;$("#ruleIntervalMinutes").value=5;$("#ruleHideSeconds").value=4;$("#ruleWriteToFile").checked=false;updateViewerFileFields();$("#saveRule").textContent=L("Speichern","Save");};
  $("#saveRule").onclick=async()=>{const r=readRule();if(isPersonalLikeCounterRule(r)&&!r.likeUser){alert(L("Bitte einen Chatter für den Like-Zähler eintragen.","Please enter a chatter for the like counter."));return;}if(["filter_on","filter_off"].includes(r.action)){if(r.target!=="obs"){alert(L("Filteraktionen sind nur für OBS verfügbar.","Filter actions are only available for OBS."));return;}if(!r.scene||!r.filter){alert(L("Bitte Szene und Filter auswählen.","Please choose a scene and filter."));return;}}if(editIndex>=0){r.testText=rules[editIndex]?.testText||defaultPreview(r);rules[editIndex]=r;}else{r.testText=defaultPreview(r);rules.push(r);}const out=await persistRules();if(!out.ok){console.warn(L("Regel speichern fehlgeschlagen","Failed to save rule"),out.error);return;}editIndex=-1;$("#ruleName").value="";$("#ruleLikeUser").value="";$("#ruleLikeThreshold").value=10;$("#ruleHideSeconds").value=4;$("#saveRule").textContent=L("Speichern","Save");renderRules();};
  fillLikeUserList();refreshValues();refreshTargets();if($("#rulePlatform").value==="timer"&&isTextRule({action:$("#ruleAction").value}))$("#ruleAction").value="show";toggleTextOptions();updateViewerFileFields();renderRules();
  targetLoad.then(targetData=>{
    const loaded=targetData?.targets||{};
    for(const key of ["obs","meld"])Object.assign(targets[key],{loading:false},loaded[key]||{});
    const targetSelect=$("#ruleTarget");
    if(!targetSelect)return;
    const selected=targetSelect.value;
    targetSelect.innerHTML=option(targetOptions(),selected);
    if(selected)targetSelect.value=selected;
    refreshTargets();
    renderRules();
  });
}
async function renderSpotify(){
  const data=await api("/api/overlay-urls");
  const main=(data.main||[]).find(x=>x.name.includes("Spotis3mptify"));
  shell("spotify","Spotis3mptify","Modularer Pluginbereich für Spotify und das transparente Overlay.",`${npCardHtml("Aktueller Song")}<section class="card" style="margin-top:18px"><div class="label">Eine Overlay URL für alles</div><div class="urlBox">${esc(main?.url||"")}</div><div class="btnLine"><a class="btn" href="/overlay/spotify" target="_blank">Overlay öffnen / editieren</a><a class="btn secondary" href="/overlays">Alle URLs</a></div></section>`);
  refreshNowPlaying();
}
async function renderOverlays(){
  const data=await api("/api/overlay-urls");
  shell("overlays","Overlay URLs","Wichtig sind Chat Browser und eine komplette Spotis3mptify-Overlay-URL. Einzelquellen bleiben nur für alte Setups erhalten.",`<section class="card">${data.groups.map(g=>`<div class="urlGroup"><h3>${esc(g.title)}</h3>${g.items.map(i=>`<div class="urlItem"><b>${esc(i.name)}</b><div class="urlBox">${esc(i.url)}</div><button class="copy" data-url="${esc(i.url)}">Kopieren</button></div>`).join("")}</div>`).join("")}</section>`);
  $$(".copy").forEach(b=>b.onclick=()=>navigator.clipboard.writeText(b.dataset.url));
}
function pluginStateClass(state){
  const st=String(state||"").toLowerCase();
  if(["connected","running"].includes(st)) return "ok";
  if(["error","failed"].includes(st)) return "bad";
  return "";
}
function schemaLocalized(field, name, fallback=""){
  const english=window.APP_LANGUAGE==="en";
  return (english?(field[`${name}_en`]??field[name]):(field[`${name}_de`]??field[name]))??fallback;
}
function schemaLabel(field){return schemaLocalized(field,"label",field.name||field.key||"");}
function schemaTab(field){
  const raw=schemaLocalized(field,"tab",schemaLocalized(field,"ui_tab",L("Allgemein","General")));
  if(window.APP_LANGUAGE==="en")return raw;
  return ({
    Main:"Allgemein",
    Games:"Spiele",
    Delete:"Löschen",
    Stream:"Stream",
    Vote:"Abstimmung",
    Picker:"Picker",
    Chat:"Chat",
    Twitch:"Twitch",
    YouTube:"YouTube",
    Kick:"Kick",
    Overlay:"Overlay"
  })[raw]||raw;
}
function renderPluginField(field, values){
  const key=String(field.key||field.name||"");
  const type=String(field.type||field.kind||"text").toLowerCase();
  const label=esc(schemaLabel(field));
  const help=schemaLocalized(field,"help","");
  const placeholder=schemaLocalized(field,"placeholder","");
  const value=values?.[key];
  if(!key && (type==="separator" || type==="section")) return `<div class="settingsSeparator">${label}</div>`;
  if(type==="separator" || type==="section") return `<div class="settingsSeparator">${label}</div>`;
  if(!key) return "";
  const readonly=field.readonly||field.disabled;
  const ro=readonly?"readonly disabled":"";
  const wide=(field.wide||field.full_width||field.fullWidth||field.span==="full")?" wide":"";
  const compact=(field.compact||field.dense)?" compact":"";
  const hideIf=field.hide_if||field.hideIf||null;
  const hideMode=field.hide_mode||field.hideMode||"";
  const hideAttrs=hideIf&&hideIf.key?` data-hide-key="${esc(hideIf.key)}" data-hide-value="${esc(hideIf.value??"")}"${hideMode?` data-hide-mode="${esc(hideMode)}"`:""}`:"";
  const cls=(wide+compact).trim();
  const helpHtml=help?`<div class="hint${wide}">${esc(help)}</div>`:"";
  if(type==="button" || type==="action"){
    const buttonText=schemaLocalized(field,"button_text",schemaLocalized(field,"text",schemaLabel(field)||L("Ausführen","Run")));
    return `<label class="settingsAction${wide}${compact}"${hideAttrs}><div>${label}</div><button type="button" class="secondary pluginActionBtn" data-key="${esc(key)}" ${readonly?"disabled":""}>${esc(buttonText)}</button></label>${helpHtml}`;
  }
  if(type==="bool" || type==="boolean" || type==="checkbox"){
    const checked=(value===true||String(value).toLowerCase()==="true"||String(value)==="1")?"checked":"";
    return `<label class="settingsBool${wide}${compact}"${hideAttrs}><input name="${esc(key)}" type="checkbox" ${checked} ${readonly?"disabled":""}><span>${label}</span></label>${helpHtml}`;
  }
  const opts=field.options||field.choices||field.values;
  if((type==="select" || Array.isArray(opts)) && Array.isArray(opts)){
    const normalizedOpts=[...opts];
    if(String(value??"") && !normalizedOpts.some(o=>String(typeof o==="object"?(o.value??o.id??o.key??o.label):o)===String(value))){
      normalizedOpts.unshift({value:String(value),label:`${String(value)} (gespeichert)`});
    }
    const options=normalizedOpts.map(o=>{
      const v=typeof o==="object"?(o.value??o.id??o.key??o.label):o;
      const l=typeof o==="object"?schemaLocalized(o,"label",o.name??v):o;
      return `<option value="${esc(v)}" ${String(value??"")===String(v)?"selected":""}>${esc(l)}</option>`;
    }).join("");
    return `<label class="${cls}"${hideAttrs}><div>${label}</div><select name="${esc(key)}" ${readonly?"disabled":""}>${options}</select></label>${helpHtml}`;
  }
  if(type==="taglist" || type==="chips" || type==="userlist"){
    return `<div class="settingsTagListField ${cls}"${hideAttrs} data-enhanced-taglist="1" data-key="${esc(key)}"><div class="settingsFieldTitle">${label}</div><input class="tagListInput" type="text" placeholder="${esc(field.placeholder||"Eintrag eingeben und Enter drücken")}" ${readonly?"disabled":""}><div class="tagListChips"></div><textarea name="${esc(key)}" class="tagListValue" ${ro}>${esc(value??field.default??"")}</textarea></div>${helpHtml}`;
  }
  if(type==="template" || type==="template_editor"){
    const tokens=Array.isArray(field.tokens)?field.tokens:["{user}","{platform}","{word}","{action}","{duration}"];
    return `<div class="settingsTemplateField ${cls}"${hideAttrs} data-enhanced-template="1" data-key="${esc(key)}"><div class="settingsFieldTitle">${label}</div><textarea name="${esc(key)}" ${ro} placeholder="${esc(field.placeholder||"")}">${esc(value??field.default??"")}</textarea><div class="templateTokenRow">${tokens.map(t=>`<button type="button" class="secondary templateToken" data-token="${esc(t)}" ${readonly?"disabled":""}>${esc(t)}</button>`).join("")}</div><div class="templatePreview"><span>Vorschau:</span> <b></b></div></div>${helpHtml}`;
  }
  if(type==="multiline" || type==="textarea"){
    return `<label class="${cls}"${hideAttrs}><div>${label}</div><textarea name="${esc(key)}" ${ro} placeholder="${esc(placeholder)}">${esc(value??field.default??"")}</textarea></label>${helpHtml}`;
  }
  const inputType=(type==="number"||type==="int"||type==="float")?"number":(type==="password"?"password":"text");
  return `<label class="${cls}"${hideAttrs}><div>${label}</div><input name="${esc(key)}" type="${inputType}" value="${esc(value??field.default??"")}" ${ro} placeholder="${esc(placeholder)}"></label>${helpHtml}`;
}

function initPluginEnhancedFields(root){
  if(!root) return;
  $$('[data-enhanced-taglist="1"]', root).forEach(box=>{
    const area=box.querySelector('textarea.tagListValue');
    const input=box.querySelector('input.tagListInput');
    const chips=box.querySelector('.tagListChips');
    if(!area || !input || !chips || box.dataset.ready === "1") return;
    box.dataset.ready="1";
    const parse=()=>String(area.value||"").split(/[\n,;]+/).map(x=>x.trim()).filter(Boolean);
    const sync=(items)=>{area.value=[...new Set(items.map(x=>x.trim()).filter(Boolean))].join("\n"); render(); area.dispatchEvent(new Event('change',{bubbles:true}));};
    const render=()=>{
      const items=parse();
      chips.innerHTML=items.length?items.map((item,idx)=>`<button type="button" class="tagChip" data-idx="${idx}" title="Entfernen">${esc(item)}<span>×</span></button>`).join(""):`<div class="emptyChips">Noch keine ignorierten User.</div>`;
      $$('.tagChip', chips).forEach(btn=>btn.onclick=()=>{const next=parse(); next.splice(Number(btn.dataset.idx||0),1); sync(next);});
    };
    input.addEventListener('keydown', ev=>{
      if(ev.key !== 'Enter') return;
      ev.preventDefault();
      const val=String(input.value||"").trim().replace(/^[@#]+/,"");
      if(!val) return;
      sync([...parse(), val]);
      input.value="";
    });
    input.addEventListener('blur', ()=>{
      const val=String(input.value||"").trim().replace(/^[@#]+/,"");
      if(!val) return;
      sync([...parse(), val]);
      input.value="";
    });
    render();
  });
  $$('[data-enhanced-template="1"]', root).forEach(box=>{
    const area=box.querySelector('textarea');
    const preview=box.querySelector('.templatePreview b');
    if(!area || box.dataset.ready === "1") return;
    box.dataset.ready="1";
    const update=()=>{
      if(preview){
        let sample=String(area.value||"");
        const repl={"{user}":"baduser","{platform}":"twitch","{word}":"spamwort","{action}":"timeout","{duration}":"600"};
        for(const [k,v] of Object.entries(repl)) sample=sample.split(k).join(v);
        preview.textContent=sample || "leer";
      }
    };
    $$('.templateToken', box).forEach(btn=>btn.onclick=()=>{
      const token=btn.dataset.token||"";
      const start=area.selectionStart ?? area.value.length;
      const end=area.selectionEnd ?? area.value.length;
      area.value=area.value.slice(0,start)+token+area.value.slice(end);
      const pos=start+token.length;
      area.focus();
      area.setSelectionRange(pos,pos);
      area.dispatchEvent(new Event('input',{bubbles:true}));
      area.dispatchEvent(new Event('change',{bubbles:true}));
      update();
    });
    area.addEventListener('input', update);
    update();
  });
}

function collectPluginSettings(form, schema){
  const values={};
  for(const field of (schema||[])){
    const key=String(field.key||field.name||"");
    const type=String(field.type||"").toLowerCase();
    if(!key || field.readonly || field.disabled || ["separator","section","button","action"].includes(type)) continue;
    const el=form.elements[key];
    if(!el) continue;
    if(type==="bool"||type==="boolean"||type==="checkbox") values[key]=!!el.checked;
    else if(type==="number"||type==="int") values[key]=parseInt(el.value||"0",10)||0;
    else if(type==="float") values[key]=parseFloat(el.value||"0")||0;
    else values[key]=String(el.value??"");
  }
  return values;
}
async function enrichPluginSchema(pluginId, schema, values){
  const out=(schema||[]).map(f=>({...f}));
  if(pluginId !== "botalot") return out;
  const modelField=out.find(f=>String(f.key||f.name||"")==="openai_model");
  if(!modelField) return out;
  modelField.type="select";
  try{
    const res=await api("/api/openai/models");
    const models=Array.isArray(res.models)?res.models:[];
    if(models.length){
      modelField.options=models.map(m=>({value:m,label:m}));
      if(!values.openai_model || !models.includes(values.openai_model)) values.openai_model=models[0];
      return out;
    }
    modelField.options=[{value:String(values.openai_model||""),label:res.detail||"Keine passenden Modelle gefunden"}];
  }catch(e){
    modelField.options=[{value:String(values.openai_model||""),label:"Modelle konnten nicht geladen werden"}];
  }
  return out;
}
function applyPluginSettingsVisibility(root){
  if(!root) return;
  const refresh=()=>{
    $$('[data-hide-key]', root).forEach(el=>{
      const key=el.dataset.hideKey;
      const val=el.dataset.hideValue;
      const ctrl=root.elements ? root.elements[key] : root.querySelector(`[name="${CSS.escape(key)}"]`);
      let current="";
      if(ctrl){
        if(ctrl.type==="checkbox") current=ctrl.checked?"true":"false";
        else current=String(ctrl.value??"");
      }
      const shouldHide=current===String(val);
      if(el.dataset.hideMode === "invisible"){
        el.style.visibility=shouldHide?"hidden":"";
        el.style.pointerEvents=shouldHide?"none":"";
        el.setAttribute("aria-hidden", shouldHide?"true":"false");
      }else{
        el.style.display=shouldHide?"none":"";
      }
    });
  };
  refresh();
  $$('select,input,textarea', root).forEach(el=>el.addEventListener('change', refresh));
}
function openInfo3ditorSettings(mount, values){
  let state={presets:[]},selected=0;
  try{const raw=JSON.parse(values.presets_json||'{"presets":[]}');state.presets=Array.isArray(raw.presets)?raw.presets:[];}catch(e){}
  const fields={twitch:[['title','Streamtitel'],['category','Kategorie / Game'],['game_id','Game-ID (optional)'],['tags','Tags (Komma getrennt)'],['description','Beschreibung / Notiz']],youtube:[['title','Titel'],['description','Beschreibung'],['category','Kategorie'],['tags','Tags (Komma getrennt)']],kick:[['title','Titel'],['category','Kategorie'],['description','Beschreibung / Notiz'],['tags','Tags (Komma getrennt)']],tiktok:[['title','Live-Titel'],['description','Beschreibung / Notiz']]};
  const empty=()=>({id:'preset_'+Date.now(),name:'Neues Spiel',platforms:{twitch:{enabled:false},youtube:{enabled:false},kick:{enabled:false},tiktok:{enabled:false}}});
  const current=()=>state.presets[selected]||null;
  const draw=()=>{const p=current();if(!p){mount.innerHTML='<section class="card pluginSettingsCard"><button id="infoNew">Spiel anlegen</button></section>';$('#infoNew',mount).onclick=()=>{state.presets.push(empty());selected=state.presets.length-1;draw()};return;}p.platforms=p.platforms||{};const tabs=Object.entries(fields).map(([platform,rows])=>{const d=p.platforms[platform]||{};return `<details class="pluginSettingsGroup" open><summary><b>${esc(platform)}</b></summary><div class="platformForm"><label><div>Aktiv senden</div><input type="checkbox" data-info="${platform}.enabled" ${d.enabled?'checked':''} ${platform==='tiktok'?'disabled':''}></label>${rows.map(([key,label])=>`<label><div>${esc(label)}</div>${key==='description'?`<textarea data-info="${platform}.${key}">${esc(d[key]||'')}</textarea>`:`<input data-info="${platform}.${key}" value="${esc(d[key]||'')}">`}</label>`).join('')}</div></details>`}).join('');mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>Info3ditor Presets</h3><div class="small">Ein Spiel anlegen, Plattformdaten pflegen und an aktivierte Plattformen senden.</div></div><button class="secondary" id="pluginSettingsClose">Schließen</button></div><div class="btnLine"><select id="infoPreset">${state.presets.map((x,i)=>`<option value="${i}" ${i===selected?'selected':''}>${esc(x.name||'Unbenannt')}</option>`).join('')}</select><button id="infoNew">Spiel anlegen</button><button class="secondary" id="infoDelete">Löschen</button></div><div class="platformForm"><label><div>Spiel / Presetname</div><input id="infoName" value="${esc(p.name||'')}"></label></div>${tabs}<div class="btnLine"><button id="infoSave">Speichern</button><button class="secondary" id="infoSend">An aktivierte Plattformen senden</button><span class="small" id="infoResult"></span></div></section>`;$('#pluginSettingsClose',mount).onclick=()=>mount.innerHTML='';$('#infoPreset',mount).onchange=e=>{selected=Number(e.target.value);draw()};$('#infoNew',mount).onclick=()=>{state.presets.push(empty());selected=state.presets.length-1;draw()};$('#infoDelete',mount).onclick=()=>{state.presets.splice(selected,1);selected=Math.max(0,selected-1);draw()};const collect=()=>{p.name=$('#infoName',mount).value.trim()||'Neues Spiel';for(const el of $$('[data-info]',mount)){const [platform,key]=el.dataset.info.split('.');p.platforms[platform]=p.platforms[platform]||{};p.platforms[platform][key]=el.type==='checkbox'?el.checked:el.value.trim();}p.platforms.tiktok.enabled=false;return JSON.stringify({presets:state.presets});};const save=async()=>api('/api/plugins/info3ditor/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({values:{autoconnect:true,presets_json:collect()}})});$('#infoSave',mount).onclick=async()=>{const r=await save();$('#infoResult',mount).textContent=r.ok?'Gespeichert.':'Fehler: '+(r.error||'?')};$('#infoSend',mount).onclick=async()=>{const raw=collect();const r=await api('/api/plugins/info3ditor/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:'send_web_preset',values:{autoconnect:true,presets_json:raw,selected_preset_id:p.id}})});$('#infoResult',mount).textContent=r.ok?'Sendevorgang gestartet.':'Fehler: '+(r.error||'?')};};draw();
}
function openInfo3ditorSettings(mount, values){
  let presets=[];
  let selected=0;
  try{const raw=JSON.parse(values.presets_json||'{"presets":[]}');presets=Array.isArray(raw.presets)?raw.presets:[];}catch(e){}
  const platformFields={
    twitch:[['title','Streamtitel'],['category','Kategorie / Game'],['game_id','Game-ID (optional)'],['tags','Tags'],['description','Beschreibung / Notiz']],
    youtube:[['title','Streamtitel'],['category','Kategorie'],['tags','Tags'],['description','Beschreibung']],
    kick:[['title','Streamtitel'],['category','Kategorie'],['tags','Tags'],['description','Beschreibung / Notiz']],
    tiktok:[['title','Live-Titel'],['category','Kategorie'],['description','Nicht verfügbar']],
  };
  const newPreset=()=>({id:`preset_${Date.now()}`,name:'Neues Spiel',platforms:{twitch:{enabled:false},youtube:{enabled:false},kick:{enabled:false},tiktok:{enabled:false}}});
  const serialize=()=>JSON.stringify({presets});
  const render=()=>{
    const preset=presets[selected];
    if(!preset){mount.innerHTML=`<section class="card pluginSettingsCard"><h3>Info3ditor Presets</h3><button id="infoNew">Spiel anlegen</button></section>`;$('#infoNew',mount).onclick=()=>{presets.push(newPreset());selected=presets.length-1;render()};return;}
    preset.platforms=preset.platforms||{};
    const platformBlocks=Object.entries(platformFields).map(([platform,fields])=>{
      const data=preset.platforms[platform]||{};
      const unavailable=platform==='tiktok';
      return `<section class="infoPlatform"><div class="infoPlatformHead"><h3>${esc(platform)}</h3><label><input type="checkbox" data-info="${platform}.enabled" ${data.enabled?'checked':''} ${unavailable?'disabled':''}> ${unavailable?'Noch nicht sendbar':'Beim Senden aktiv'}</label></div><div class="platformForm">${fields.map(([key,label])=>`<label><div>${esc(label)}</div>${key==='description'?`<textarea data-info="${platform}.${key}" ${unavailable?'disabled':''}>${esc(unavailable?'TikTok wird aktuell nicht unterstützt.':data[key]||'')}</textarea>`:`<input data-info="${platform}.${key}" value="${esc(data[key]||'')}" ${unavailable?'disabled':''}>`}</label>`).join('')}</div></section>`;
    }).join('');
    mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>Info3ditor Presets</h3><div class="small">Lege Spiele an und sende Titel/Kategorie an die je Preset aktivierten Plattformen.</div></div><button class="secondary" id="pluginSettingsClose">Schließen</button></div><div class="btnLine infoPresetButtons">${presets.map((item,index)=>`<button class="secondary infoPresetBtn ${index===selected?'active':''}" data-preset="${index}">${esc(item.name||'Unbenannt')}</button>`).join('')}<button id="infoNew">Spiel anlegen</button><button class="secondary" id="infoDelete">Löschen</button></div><div class="platformForm"><label><div>Spiel / Presetname</div><input id="infoName" value="${esc(preset.name||'')}"></label></div>${platformBlocks}<div class="btnLine"><button id="infoSave">Speichern</button><button class="secondary" id="infoSend">An aktivierte Plattformen senden</button><span class="small" id="infoResult"></span></div></section>`;
    $('#pluginSettingsClose',mount).onclick=()=>mount.innerHTML='';
    $$('.infoPresetBtn',mount).forEach(button=>button.onclick=()=>{selected=Number(button.dataset.preset);render()});
    $('#infoNew',mount).onclick=()=>{presets.push(newPreset());selected=presets.length-1;render()};
    $('#infoDelete',mount).onclick=()=>{presets.splice(selected,1);selected=Math.max(0,selected-1);render()};
    const collect=()=>{preset.name=$('#infoName',mount).value.trim()||'Neues Spiel';$$('[data-info]',mount).forEach(input=>{const [platform,key]=input.dataset.info.split('.');preset.platforms[platform]=preset.platforms[platform]||{};preset.platforms[platform][key]=input.type==='checkbox'?input.checked:input.value.trim();});preset.platforms.tiktok.enabled=false;return serialize();};
    $('#infoSave',mount).onclick=async()=>{const out=await api('/api/plugins/info3ditor/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({values:{autoconnect:true,presets_json:collect()}})});$('#infoResult',mount).textContent=out.ok?'Gespeichert.':'Fehler: '+(out.error||'?')};
    $('#infoSend',mount).onclick=async()=>{const out=await api('/api/plugins/info3ditor/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:'send_web_preset',values:{autoconnect:true,presets_json:collect(),selected_preset_id:preset.id}})});$('#infoResult',mount).textContent=out.ok?'Sendevorgang gestartet.':'Fehler: '+(out.error||'?')};
  };
  render();
}
function openInfo3ditorSettings(mount, values){
  let presets=[];
  try{const raw=JSON.parse(values.presets_json||'{"presets":[]}');presets=Array.isArray(raw.presets)?raw.presets:[];}catch(e){}
  const fields={twitch:[['title','Streamtitel'],['category','Kategorie / Game'],['game_id','Game-ID (optional)'],['tags','Tags'],['description','Beschreibung / Notiz']],youtube:[['title','Streamtitel'],['category','Kategorie'],['tags','Tags'],['description','Beschreibung']],kick:[['title','Streamtitel'],['category','Kategorie'],['tags','Tags'],['description','Beschreibung / Notiz']],tiktok:[['title','Live-Titel'],['category','Kategorie'],['description','Nicht verfügbar']]};
  const save=async()=>api('/api/plugins/info3ditor/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({values:{autoconnect:true,presets_json:JSON.stringify({presets})}})});
  const send=async preset=>api('/api/plugins/info3ditor/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:'send_web_preset',values:{autoconnect:true,presets_json:JSON.stringify({presets}),selected_preset_id:preset.id}})});
  const showList=()=>{mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>Info3ditor</h3><div class="small">Ein Spiel anklicken, um dessen Streaminfos an die aktivierten Plattformen zu senden.</div></div><button class="secondary" id="pluginSettingsClose">Schließen</button></div><div class="btnLine infoPresetButtons">${presets.map((preset,index)=>`<button class="infoSendPreset" data-preset="${index}">${esc(preset.name||'Unbenannt')}</button>`).join('')}<button class="secondary" id="infoNew">Spiel anlegen</button></div><div class="small" id="infoResult">${presets.length?'':'Noch keine Spiele angelegt.'}</div></section>`;$('#pluginSettingsClose',mount).onclick=()=>mount.innerHTML='';$('#infoNew',mount).onclick=()=>showEditor({id:`preset_${Date.now()}`,name:'Neues Spiel',platforms:{twitch:{enabled:false},youtube:{enabled:false},kick:{enabled:false},tiktok:{enabled:false}}});$$('.infoSendPreset',mount).forEach(button=>button.onclick=async()=>{const out=await send(presets[Number(button.dataset.preset)]);$('#infoResult',mount).textContent=out.ok?'Sendevorgang gestartet.':'Fehler: '+(out.error||'?')});};
  const showEditor=preset=>{preset.platforms=preset.platforms||{};const blocks=Object.entries(fields).map(([platform,rows])=>{const d=preset.platforms[platform]||{};const locked=platform==='tiktok';return `<section class="infoPlatform"><div class="infoPlatformHead"><h3>${esc(platform)}</h3><label><input type="checkbox" data-info="${platform}.enabled" ${d.enabled?'checked':''} ${locked?'disabled':''}> ${locked?'Noch nicht sendbar':'Beim Senden aktiv'}</label></div><div class="platformForm">${rows.map(([key,label])=>`<label><div>${esc(label)}</div>${key==='description'?`<textarea data-info="${platform}.${key}" ${locked?'disabled':''}>${esc(locked?'TikTok wird aktuell nicht unterstützt.':d[key]||'')}</textarea>`:`<input data-info="${platform}.${key}" value="${esc(d[key]||'')}" ${locked?'disabled':''}>`}</label>`).join('')}</div></section>`}).join('');mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>Neues Spiel anlegen</h3><div class="small">Plattformdaten eintragen und anschließend speichern.</div></div><button class="secondary" id="infoBack">Abbrechen</button></div><div class="platformForm"><label><div>Spiel / Presetname</div><input id="infoName" value="${esc(preset.name||'')}"></label></div>${blocks}<div class="btnLine"><button id="infoSave">Spiel speichern</button><span class="small" id="infoResult"></span></div></section>`;$('#infoBack',mount).onclick=showList;$('#infoSave',mount).onclick=async()=>{preset.name=$('#infoName',mount).value.trim()||'Neues Spiel';$$('[data-info]',mount).forEach(input=>{const [platform,key]=input.dataset.info.split('.');preset.platforms[platform]=preset.platforms[platform]||{};preset.platforms[platform][key]=input.type==='checkbox'?input.checked:input.value.trim();});preset.platforms.tiktok.enabled=false;presets.push(preset);const out=await save();if(out.ok)showList();else $('#infoResult',mount).textContent='Fehler: '+(out.error||'?')};};
  showList();
}
function openInfo3ditorSettings(mount, values){
  let presets=[];
  try{const raw=JSON.parse(values.presets_json||'{"presets":[]}');presets=Array.isArray(raw.presets)?raw.presets:[];}catch(e){}
  const fields={twitch:[['title','Streamtitel'],['category','Kategorie / Game'],['game_id','Game-ID (optional)'],['tags','Tags'],['description','Beschreibung / Notiz']],youtube:[['title','Streamtitel'],['category','Kategorie'],['tags','Tags'],['description','Beschreibung']],kick:[['title','Streamtitel'],['category','Kategorie'],['tags','Tags'],['description','Beschreibung / Notiz']],tiktok:[['title','Live-Titel'],['category','Kategorie'],['description','Nicht verfügbar']]};
  const raw=()=>JSON.stringify({presets});
  const save=()=>api('/api/plugins/info3ditor/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({values:{autoconnect:true,presets_json:raw()}})});
  const send=preset=>api('/api/plugins/info3ditor/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:'send_web_preset',values:{autoconnect:true,presets_json:raw(),selected_preset_id:preset.id}})});
  const list=()=>{mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>Info3ditor Presets</h3><div class="small">Verwalte deine Spiel- und Plattforminfos.</div></div><button class="secondary" id="pluginSettingsClose">Schließen</button></div><div class="btnLine"><button id="infoNew">Preset anlegen</button></div><div class="infoPresetList">${presets.map((preset,index)=>`<div class="infoPresetRow"><b>${esc(preset.name||'Unbenannt')}</b><div class="btnLine"><button class="infoSendPreset" data-preset="${index}">Senden</button><button class="secondary infoEditPreset" data-preset="${index}">Bearbeiten</button><button class="secondary infoDeletePreset" data-preset="${index}">Löschen</button></div></div>`).join('')||'<div class="small">Noch keine Presets angelegt.</div>'}</div><div class="small" id="infoResult"></div></section>`;$('#pluginSettingsClose',mount).onclick=()=>mount.innerHTML='';$('#infoNew',mount).onclick=()=>editor({id:`preset_${Date.now()}`,name:'Neues Preset',platforms:{}},-1);$$('.infoSendPreset',mount).forEach(button=>button.onclick=async()=>{const out=await send(presets[Number(button.dataset.preset)]);$('#infoResult',mount).textContent=out.ok?'Sendevorgang gestartet.':'Fehler: '+(out.error||'?')});$$('.infoEditPreset',mount).forEach(button=>button.onclick=()=>editor(structuredClone(presets[Number(button.dataset.preset)]),Number(button.dataset.preset)));$$('.infoDeletePreset',mount).forEach(button=>button.onclick=async()=>{presets.splice(Number(button.dataset.preset),1);const out=await save();if(out.ok)list();else $('#infoResult',mount).textContent='Fehler: '+(out.error||'?')});};
  const editor=(preset,index)=>{preset.platforms=preset.platforms||{};const blocks=Object.entries(fields).map(([platform,rows])=>{const d=preset.platforms[platform]||{};const locked=platform==='tiktok';return `<section class="infoPlatform"><div class="infoPlatformHead"><h3>${esc(platform)}</h3><label><input type="checkbox" data-info="${platform}.enabled" ${d.enabled?'checked':''} ${locked?'disabled':''}> ${locked?'Noch nicht sendbar':'Beim Senden aktiv'}</label></div><div class="platformForm">${rows.map(([key,label])=>`<label><div>${esc(label)}</div>${key==='description'?`<textarea data-info="${platform}.${key}" ${locked?'disabled':''}>${esc(locked?'TikTok wird aktuell nicht unterstützt.':d[key]||'')}</textarea>`:`<input data-info="${platform}.${key}" value="${esc(d[key]||'')}" ${locked?'disabled':''}>`}</label>`).join('')}</div></section>`}).join('');mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>${index<0?'Preset anlegen':'Preset bearbeiten'}</h3><div class="small">Titel, Kategorie und Aktivierung je Plattform festlegen.</div></div><button class="secondary" id="infoBack">Zurück</button></div><div class="platformForm"><label><div>Presetname</div><input id="infoName" value="${esc(preset.name||'')}"></label></div>${blocks}<div class="btnLine"><button id="infoSave">Preset speichern</button><span class="small" id="infoResult"></span></div></section>`;$('#infoBack',mount).onclick=list;$('#infoSave',mount).onclick=async()=>{preset.name=$('#infoName',mount).value.trim()||'Neues Preset';$$('[data-info]',mount).forEach(input=>{const [platform,key]=input.dataset.info.split('.');preset.platforms[platform]=preset.platforms[platform]||{};preset.platforms[platform][key]=input.type==='checkbox'?input.checked:input.value.trim();});preset.platforms.tiktok.enabled=false;if(index<0)presets.push(preset);else presets[index]=preset;const out=await save();if(out.ok)list();else $('#infoResult',mount).textContent='Fehler: '+(out.error||'?')};};
  list();
}
// Canonical Info3ditor UI. Keep every visible string explicit so the global
// fallback translator never produces mixed labels inside compound phrases.
function openInfo3ditorSettings(mount, values){
  let presets=[];
  try{const raw=JSON.parse(values.presets_json||'{"presets":[]}');presets=Array.isArray(raw.presets)?raw.presets:[];}catch(e){}
  const fields={
    twitch:[["title",L("Streamtitel","Stream title")],["category",L("Kategorie / Spiel","Category / game")],["tags","Tags"],["description",L("Beschreibung / Notiz","Description / note")]],
    youtube:[["title",L("Streamtitel","Stream title")],["category",L("Kategorie","Category")],["tags","Tags"],["description",L("Beschreibung","Description")]],
    kick:[["title",L("Streamtitel","Stream title")],["category",L("Kategorie","Category")],["tags","Tags"],["description",L("Beschreibung / Notiz","Description / note")]],
    tiktok:[["title",L("Live-Titel","Live title")],["category",L("Kategorie","Category")],["description",L("Nicht verfügbar","Not available")]],
  };
  const platformNames={twitch:"Twitch",youtube:"YouTube",kick:"Kick",tiktok:"TikTok"};
  const raw=()=>JSON.stringify({presets});
  const save=()=>api('/api/plugins/info3ditor/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({values:{autoconnect:true,presets_json:raw()}})});
  const send=preset=>api('/api/plugins/info3ditor/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:'send_web_preset',values:{autoconnect:true,presets_json:raw(),selected_preset_id:preset.id}})});
  const resultText=out=>out.ok?L("Vorgang erfolgreich.","Action completed."):`${L("Fehler","Error")}: ${out.error||'?'}`;
  const presetSummary=preset=>{
    const platforms=preset.platforms||{};
    const data=[platforms.twitch,platforms.youtube,platforms.kick,platforms.tiktok].find(item=>item&&(item.title||item.category))||{};
    return `<div class="infoPresetSummary"><span>${L("Streamtitel","Stream title")}: ${esc(data.title||'-')}</span><span>${L("Kategorie","Category")}: ${esc(data.category||'-')}</span></div>`;
  };
  const list=()=>{
    mount.innerHTML=`<section class="card pluginSettingsCard infoSettingsCard"><div class="pluginSettingsHead"><div><h3>Info3ditor ${L("Vorlagen","Presets")}</h3><div class="small">${L("Verwalte deine Spiel- und Plattforminformationen.","Manage your game and platform information.")}</div></div><button class="secondary" id="pluginSettingsClose">${L("Schließen","Close")}</button></div><div class="btnLine infoCreateLine"><button id="infoNew">${L("Vorlage anlegen","Create preset")}</button></div><div class="infoPresetList">${presets.map((preset,index)=>`<div class="infoPresetRow"><div class="infoPresetInfo"><b>${esc(preset.name||L("Unbenannt","Untitled"))}</b>${presetSummary(preset)}</div><div class="btnLine infoPresetActions"><button class="infoSendPreset" data-preset="${index}">${L("Senden","Send")}</button><button class="secondary infoEditPreset" data-preset="${index}">${L("Bearbeiten","Edit")}</button><button class="secondary infoDeletePreset" data-preset="${index}">${L("Löschen","Delete")}</button></div></div>`).join('')||`<div class="small">${L("Noch keine Vorlagen angelegt.","No presets created yet.")}</div>`}</div><div class="small" id="infoResult"></div></section>`;
    $('#pluginSettingsClose',mount).onclick=()=>mount.innerHTML='';
    $('#infoNew',mount).onclick=()=>editor({id:`preset_${Date.now()}`,name:L("Neue Vorlage","New preset"),platforms:{}},-1);
    $$('.infoSendPreset',mount).forEach(button=>button.onclick=async()=>{$('#infoResult',mount).textContent=L("Sende...","Sending...");const out=await send(presets[Number(button.dataset.preset)]);$('#infoResult',mount).textContent=out.ok?L("Sendevorgang gestartet.","Sending started."):resultText(out)});
    $$('.infoEditPreset',mount).forEach(button=>button.onclick=()=>editor(structuredClone(presets[Number(button.dataset.preset)]),Number(button.dataset.preset)));
    $$('.infoDeletePreset',mount).forEach(button=>button.onclick=async()=>{presets.splice(Number(button.dataset.preset),1);const out=await save();if(out.ok)list();else $('#infoResult',mount).textContent=resultText(out)});
  };
  const editor=(preset,index)=>{
    preset.platforms=preset.platforms||{};
    const blocks=Object.entries(fields).map(([platform,rows])=>{const d=preset.platforms[platform]||{};const locked=platform==='tiktok';return `<section class="infoPlatform"><div class="infoPlatformHead"><h3>${platformNames[platform]}</h3><label><input type="checkbox" data-info="${platform}.enabled" ${d.enabled?'checked':''} ${locked?'disabled':''}> ${locked?L("Noch nicht zum Senden verfügbar","Not available for sending yet"):L("Beim Senden aktiv","Enabled when sending")}</label></div><div class="platformForm">${rows.map(([key,label])=>`<label><div>${esc(label)}</div>${key==='description'?`<textarea data-info="${platform}.${key}" ${locked?'disabled':''}>${esc(locked?L("TikTok wird aktuell nicht unterstützt.","TikTok is not currently supported."):d[key]||'')}</textarea>`:`<input data-info="${platform}.${key}" value="${esc(d[key]||'')}" ${locked?'disabled':''}>`}</label>`).join('')}</div></section>`}).join('');
    mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>${index<0?L("Vorlage anlegen","Create preset"):L("Vorlage bearbeiten","Edit preset")}</h3><div class="small">${L("Titel, Kategorie und Aktivierung je Plattform festlegen.","Set title, category and activation for each platform.")}</div></div><button class="secondary" id="infoBack">${L("Zurück","Back")}</button></div><div class="platformForm"><label><div>${L("Vorlagenname","Preset name")}</div><input id="infoName" value="${esc(preset.name||'')}"></label></div>${blocks}<div class="btnLine"><button id="infoSave">${L("Vorlage speichern","Save preset")}</button><span class="small" id="infoResult"></span></div></section>`;
    $('#infoBack',mount).onclick=list;
    $('#infoSave',mount).onclick=async()=>{preset.name=$('#infoName',mount).value.trim()||L("Neue Vorlage","New preset");$$('[data-info]',mount).forEach(input=>{const [platform,key]=input.dataset.info.split('.');preset.platforms[platform]=preset.platforms[platform]||{};preset.platforms[platform][key]=input.type==='checkbox'?input.checked:input.value.trim();});preset.platforms.tiktok.enabled=false;if(index<0)presets.push(preset);else presets[index]=preset;const out=await save();if(out.ok)list();else $('#infoResult',mount).textContent=resultText(out)};
  };
  list();
}

async function openCommandsSettings(mount, values, defaults={}){
  const platformNames={twitch:"Twitch",tiktok:"TikTok",youtube:"YouTube",kick:"Kick"};
  const option=(items,selected="")=>items.map(([v,l])=>`<option value="${esc(v)}" ${String(v)===String(selected)?"selected":""}>${esc(l)}</option>`).join("");
  const actionLabels={text:L("Text schreiben","Write text"),show:L("Quelle einblenden","Show source"),hide:L("Quelle ausblenden","Hide source"),trigger:L("Trigger auslösen","Trigger event"),play:L("Medienquelle abspielen","Play media source"),scene:L("Szene aktivieren","Activate scene")};
  let automationTargets={obs:{connected:false,scenes:[],sources_by_scene:{}},meld:{connected:false,scenes:[],sources_by_scene:{}}};
  const automationTargetsLoad=api("/api/automation/targets").catch(()=>({targets:{}}));
  const targetOptions=()=>Object.entries(automationTargets).map(([key,value])=>[key,`${key.toUpperCase()}${value.connected?"":L(" (nicht verbunden)"," (not connected)")}`]);
  const empty=()=>({id:`cmd_${Date.now()}`,enabled:false,name:"",trigger:"!",cooldown_seconds:0,sources:{twitch:true,tiktok:true,youtube:true,kick:true},chat_enabled:true,response:"",reply_same_platform:true,targets:{twitch:false,tiktok:false,youtube:false,kick:false},obs_enabled:false,obs_hotkey:"",meld_enabled:false,meld_action:"",output_enabled:false,output_target:"obs",output_action:"show",output_scene:"",output_source:"",output_text:"{user}"});
  let state={enabled:values.enabled!==false,commands_enabled:true,default_cooldown_seconds:Number(values.default_cooldown_seconds??15)||0,commands:[]};
  const parse=raw=>{try{const d=JSON.parse(String(raw||""));return Array.isArray(d)?d:(Array.isArray(d.commands)?d.commands:[])}catch(_){return []}};
  state.commands=parse(values.commands_json);
  if(!state.commands.length)state.commands=parse(defaults.commands_json);
  const normalize=cmd=>{cmd={...empty(),...(cmd||{})};cmd.sources={twitch:true,tiktok:true,youtube:true,kick:true,...(cmd.sources||{})};cmd.targets={twitch:false,tiktok:false,youtube:false,kick:false,...(cmd.targets||{})};if(['callFunctionWithArgs:lurk-alert:triggerLurk:["{user}"]','switchScene:scn_13;evalJs:lyr_42:window.triggerLurk("{user}")'].includes(String(cmd.meld_action||"").trim()))cmd.meld_action='switchScene:scn_13;callFunctionWithArgs:lyr_42:triggerLurk:["{user}"]';cmd.output_target=["obs","meld"].includes(String(cmd.output_target||"").toLowerCase())?String(cmd.output_target).toLowerCase():"obs";cmd.output_action=["text","show","hide","trigger","play","scene"].includes(String(cmd.output_action||"").toLowerCase())?String(cmd.output_action).toLowerCase():"show";cmd.output_enabled=!!cmd.output_enabled;if(!String(cmd.trigger||"").trim())cmd.trigger="!";return cmd};
  state.commands=state.commands.map(normalize);
  let editing="";
  const save=async()=>api("/api/plugins/commands/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({values:{enabled:state.enabled,commands_enabled:true,default_cooldown_seconds:state.default_cooldown_seconds,commands_json:JSON.stringify({commands:state.commands})}})});
  const action=async key=>api("/api/plugins/commands/action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({key,values:{enabled:state.enabled,commands_enabled:true,default_cooldown_seconds:state.default_cooldown_seconds,commands_json:JSON.stringify({commands:state.commands})}})});
  const collect=()=>{const cmd=normalize(editing?(state.commands.find(x=>x.id===editing)||{}):empty());cmd.enabled=$("#cmdEnabled").checked;cmd.name=$("#cmdName").value.trim()||$("#cmdTrigger").value.trim()||"Command";cmd.trigger=$("#cmdTrigger").value.trim();if(cmd.trigger&&!"!/".includes(cmd.trigger[0]))cmd.trigger="!"+cmd.trigger;cmd.cooldown_seconds=Number($("#cmdCooldown").value)||0;cmd.chat_enabled=$("#cmdChatEnabled").checked;cmd.response=$("#cmdResponse").value.trim();cmd.reply_same_platform=$("#cmdReplySame").checked;cmd.output_enabled=$("#cmdOutputEnabled").checked;cmd.output_target=$("#cmdOutputTarget").value;cmd.output_action=$("#cmdOutputAction").value;cmd.output_scene=$("#cmdOutputScene").value;cmd.output_source=$("#cmdOutputSource").value;cmd.output_text=$("#cmdOutputText").value.trim();cmd.obs_enabled=$("#cmdObsEnabled").checked;cmd.obs_hotkey=$("#cmdObsHotkey").value.trim();cmd.meld_enabled=$("#cmdMeldEnabled").checked;cmd.meld_action=$("#cmdMeldAction").value.trim();["source","target"].forEach(kind=>{const key=kind==="source"?"sources":"targets";cmd[key]=cmd[key]||{};Object.keys(platformNames).forEach(p=>cmd[key][p]=$(`#cmd_${kind}_${p}`).checked)});return cmd};
  const refreshOutputSources=()=>{const target=automationTargets[$("#cmdOutputTarget").value]||{},scene=$("#cmdOutputScene").value,sources=(target.sources_by_scene||{})[scene]||[];$("#cmdOutputSource").innerHTML=option(sources.length?sources.map(x=>[x,x]):[["",L("Keine Quelle in dieser Szene","No source in this scene")]],$("#cmdOutputSource").dataset.value||"");$("#cmdOutputSource").dataset.value="";};
  const refreshOutputTargets=()=>{const target=automationTargets[$("#cmdOutputTarget").value]||{},scenes=target.scenes||[];$("#cmdOutputScene").innerHTML=option(scenes.length?scenes.map(x=>[x,x]):[["",L("Zuerst OBS/Meld verbinden","Connect OBS/Meld first")]],$("#cmdOutputScene").dataset.value||"");$("#cmdOutputScene").dataset.value="";refreshOutputSources();};
  const toggleOutputFields=()=>{const action=$("#cmdOutputAction").value;$("#cmdOutputScene").closest("label").hidden=!$("#cmdOutputEnabled").checked;$("#cmdOutputSource").closest("label").hidden=!$("#cmdOutputEnabled").checked||action==="scene";$("#cmdOutputText").closest("label").hidden=!$("#cmdOutputEnabled").checked||action!=="text";};
  const fill=cmd=>{cmd=normalize(cmd);editing=cmd.id||"";$("#commandsEditor").hidden=false;$("#cmdFormTitle").textContent=editing?L("Command bearbeiten","Edit command"):L("Neuen Command anlegen","Create command");$("#cmdEnabled").checked=!!cmd.enabled;$("#cmdName").value=cmd.name||"";$("#cmdTrigger").value=cmd.trigger||"!";$("#cmdCooldown").value=Number(cmd.cooldown_seconds||0);$("#cmdChatEnabled").checked=cmd.chat_enabled!==false;$("#cmdResponse").value=cmd.response||"";$("#cmdReplySame").checked=cmd.reply_same_platform!==false;$("#cmdOutputEnabled").checked=!!cmd.output_enabled;$("#cmdOutputTarget").value=cmd.output_target||"obs";$("#cmdOutputAction").value=cmd.output_action||"show";$("#cmdOutputScene").dataset.value=cmd.output_scene||"";$("#cmdOutputSource").dataset.value=cmd.output_source||"";refreshOutputTargets();$("#cmdOutputText").value=cmd.output_text||"{user}";toggleOutputFields();$("#cmdObsEnabled").checked=!!cmd.obs_enabled;$("#cmdObsHotkey").value=cmd.obs_hotkey||"";$("#cmdMeldEnabled").checked=!!cmd.meld_enabled;$("#cmdMeldAction").value=cmd.meld_action||"";Object.keys(platformNames).forEach(p=>{$(`#cmd_source_${p}`).checked=cmd.sources?.[p]!==false;$(`#cmd_target_${p}`).checked=cmd.targets?.[p]===true});$("#cmdCancel").hidden=false;};
  const reset=()=>{editing="";$("#commandsEditor").hidden=true;};
  const renderList=()=>{$("#commandsList").innerHTML=state.commands.map(raw=>{const cmd=normalize(raw);const output=cmd.output_enabled?` · ${esc((cmd.output_target||"").toUpperCase())} ${esc(actionLabels[cmd.output_action]||cmd.output_action)} ${esc(cmd.output_action==="scene"?(cmd.output_scene||"-"):`${cmd.output_scene||"-"} / ${cmd.output_source||"-"}`)}`:"";return `<div class="infoPresetRow"><div><b>${esc(cmd.trigger||"!")}</b><span>${esc(cmd.name||"Command")} · ${cmd.enabled?L("aktiv","enabled"):L("deaktiviert","disabled")} · ${Object.entries(cmd.sources||{}).filter(([,v])=>v!==false).map(([p])=>platformNames[p]||p).join(", ")}${output}</span></div><div class="btnLine"><button class="secondary commandTest" data-id="${esc(cmd.id)}">${L("Testen","Test")}</button><button class="secondary commandEdit" data-id="${esc(cmd.id)}">${L("Bearbeiten","Edit")}</button><button class="secondary commandDelete" data-id="${esc(cmd.id)}">${L("Löschen","Delete")}</button></div></div>`}).join("")||`<div class="small">${L("Noch keine Commands gespeichert.","No commands saved yet.")}</div>`;$$(".commandEdit",mount).forEach(b=>b.onclick=()=>{const cmd=state.commands.find(x=>x.id===b.dataset.id);if(cmd){fill(cmd);scrollTo({top:0,behavior:"smooth"})}});$$(".commandDelete",mount).forEach(b=>b.onclick=async()=>{if(!confirm(L("Command wirklich löschen?","Really delete this command?")))return;state.commands=state.commands.filter(x=>x.id!==b.dataset.id);const out=await save();$("#commandsResult").textContent=out.ok?L("Gelöscht.","Deleted."):resultText(out);renderList();});$$(".commandTest",mount).forEach(b=>b.onclick=async()=>{const old=b.textContent;b.disabled=true;b.textContent=L("Test läuft...","Testing...");if(editing&&editing===b.dataset.id&&!$("#commandsEditor").hidden){const cmd=collect();const idx=state.commands.findIndex(x=>x.id===cmd.id);if(idx>=0)state.commands[idx]=cmd;}const out=await action(`test_command:${b.dataset.id}`);b.disabled=false;b.textContent=out.ok?L("Getestet","Tested"):L("Fehler","Error");$("#commandsResult").textContent=out.detail||resultText(out);setTimeout(()=>b.textContent=old,1400);if(!out.ok)alert(out.error||out.detail||L("Test fehlgeschlagen","Test failed"));});};
  mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>Commands</h3><div class="small">${L("Eigene Chat-Commands ohne Limit verwalten.","Manage custom chat commands without a fixed limit.")}</div></div><button type="button" class="secondary" id="pluginSettingsClose">${L("Schließen","Close")}</button></div><div class="platformForm"><label class="settingsBool"><input type="checkbox" id="commandsEnabled" ${state.enabled?"checked":""}><span>${L("Plugin aktiv","Plugin enabled")}</span></label><label class="settingsBool"><input type="checkbox" id="commandsRun" ${state.commands_enabled?"checked":""}><span>${L("Commands ausführen","Run commands")}</span></label><label><div>${L("Standard-Cooldown Sekunden","Default cooldown seconds")}</div><input id="commandsCooldown" type="number" min="0" max="3600" value="${esc(state.default_cooldown_seconds)}"></label></div><form id="commandsForm"><section class="infoPlatform"><div class="infoPlatformHead"><h3 id="cmdFormTitle">${L("Neuen Command anlegen","Create command")}</h3><button type="button" class="secondary" id="cmdNew">+ Command</button></div><div class="platformForm"><label class="settingsBool"><input type="checkbox" id="cmdEnabled"><span>${L("Aktiv","Enabled")}</span></label><label><div>Name</div><input id="cmdName" placeholder="Lurk"></label><label><div>Trigger</div><input id="cmdTrigger" placeholder="!lurk oder /lurk"></label><label><div>Cooldown</div><input id="cmdCooldown" type="number" min="0" max="3600" value="0"></label></div><div class="timerPlatforms"><b>${L("Quellplattformen","Source platforms")}</b>${Object.entries(platformNames).map(([p,n])=>`<label><input type="checkbox" id="cmd_source_${p}"> ${n}</label>`).join("")}</div><label><div>${L("Antworttext","Reply text")}</div><textarea id="cmdResponse" placeholder="{user} verpieselt sich in die Hecke und beobachtet das Geschehen."></textarea></label><div class="platformForm"><label class="settingsBool"><input type="checkbox" id="cmdChatEnabled"><span>${L("Chatantwort senden","Send chat reply")}</span></label><label class="settingsBool"><input type="checkbox" id="cmdReplySame"><span>${L("Antwort in Ursprungschat","Reply in source chat")}</span></label></div><div class="timerPlatforms"><b>${L("Zusätzliche Zielplattformen","Additional target platforms")}</b>${Object.entries(platformNames).map(([p,n])=>`<label><input type="checkbox" id="cmd_target_${p}"> ${n}</label>`).join("")}</div><div class="platformForm"><label class="settingsBool"><input type="checkbox" id="cmdOutputEnabled"><span>OBS/Meld</span></label><label><div>${L("Ausgabe","Output")}</div><select id="cmdOutputTarget">${option(targetOptions())}</select></label><label><div>${L("Aktion","Action")}</div><select id="cmdOutputAction">${option(Object.entries(actionLabels))}</select></label><label><div>${L("Szene","Scene")}</div><select id="cmdOutputScene"></select></label><label><div>${L("Quelle","Source")}</div><select id="cmdOutputSource"></select></label><label><div>${L("Text","Text")}</div><input id="cmdOutputText" placeholder="{user}"></label></div><details><summary>${L("Erweitert: Hotkey / rohe Meld-Aktion","Advanced: hotkey / raw Meld action")}</summary><div class="platformForm"><label class="settingsBool"><input type="checkbox" id="cmdObsEnabled"><span>OBS Hotkey</span></label><label><div>OBS Hotkey</div><input id="cmdObsHotkey" placeholder="Shift+F10"></label><label class="settingsBool"><input type="checkbox" id="cmdMeldEnabled"><span>Meld Raw</span></label><label><div>Meld Aktion</div><input id="cmdMeldAction" placeholder='callFunctionWithArgs:lurk-alert:triggerLurk:["{user}"]'></label></div></details><div class="small">${L("Platzhalter","Placeholders")}: {user}, {platform}, {command}, {args}, {text}</div><div class="btnLine"><button type="submit" id="cmdSave">${L("Command speichern","Save command")}</button><button type="button" class="secondary" id="cmdCancel" hidden>${L("Abbrechen","Cancel")}</button><span class="small" id="commandsResult"></span></div></section></form></section><section class="card"><h3>${L("Gespeicherte Commands","Saved commands")}</h3><div id="commandsList" class="timerList"></div></section>`;
  $(".pluginSettingsHead h3",mount).textContent="commands";
  $(".pluginSettingsHead h3",mount).setAttribute("data-i18n-skip","");
  const runToggle=$("#commandsRun",mount);
  if(runToggle)runToggle.closest("label").remove();
  $("#commandsForm",mount).insertAdjacentHTML("beforebegin",`<div class="btnLine"><button type="button" id="cmdNewTop">+ Command</button><span class="small" id="commandsResult"></span></div>`);
  const editor=$(".infoPlatform",$("#commandsForm"));
  if(editor){editor.id="commandsEditor";editor.hidden=true;}
  const innerResult=$("#commandsResult",$("#commandsForm"));
  if(innerResult)innerResult.remove();
  const meldAction=$("#cmdMeldAction",mount);
  if(meldAction)meldAction.placeholder='switchScene:scn_13;callFunctionWithArgs:lyr_42:triggerLurk:["{user}"]';
  const reloadTargets=document.createElement("button");
  reloadTargets.type="button";
  reloadTargets.className="secondary";
  reloadTargets.textContent=L("Szenen & Quellen neu laden","Reload scenes & sources");
  reloadTargets.onclick=async()=>{await api("/api/automation/reload-targets",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});try{const targetData=await api("/api/automation/targets");automationTargets=targetData.targets||automationTargets;$("#cmdOutputTarget").innerHTML=option(targetOptions(),$("#cmdOutputTarget").value);refreshOutputTargets();}catch(_){}};
  $("#cmdOutputEnabled").closest(".platformForm").append(reloadTargets);
  $("#pluginSettingsClose").onclick=()=>mount.innerHTML="";
  $("#cmdNewTop").onclick=()=>fill(empty());$("#cmdNew").onclick=()=>fill(empty());$("#cmdCancel").onclick=reset;
  $("#cmdOutputEnabled").onchange=toggleOutputFields;$("#cmdOutputTarget").onchange=refreshOutputTargets;$("#cmdOutputScene").onchange=refreshOutputSources;$("#cmdOutputAction").onchange=toggleOutputFields;
  $("#commandsEnabled").onchange=e=>state.enabled=e.target.checked;$("#commandsCooldown").onchange=e=>state.default_cooldown_seconds=Number(e.target.value)||0;
  $("#commandsForm").onsubmit=async ev=>{ev.preventDefault();const cmd=collect();if(!cmd.trigger||!"!/".includes(cmd.trigger[0])){alert(L("Trigger muss mit ! oder / beginnen.","Trigger must start with ! or /."));return;}const idx=state.commands.findIndex(x=>x.id===cmd.id);if(idx>=0)state.commands[idx]=cmd;else state.commands.push(cmd);const out=await save();$("#commandsResult").textContent=out.ok?L("Gespeichert.","Saved."):resultText(out);if(out.ok){reset();renderList();}};
  refreshOutputTargets();toggleOutputFields();reset();renderList();
  automationTargetsLoad.then(targetData=>{
    if(!mount.isConnected||!$("#cmdOutputTarget",mount))return;
    const loaded=targetData?.targets||{};
    for(const key of ["obs","meld"])Object.assign(automationTargets[key],loaded[key]||{});
    const targetSelect=$("#cmdOutputTarget",mount);
    const selected=targetSelect.value;
    targetSelect.innerHTML=option(targetOptions(),selected);
    if(selected)targetSelect.value=selected;
    refreshOutputTargets();
  });
}

async function openPluginSettings(pluginId){
  if(pluginId==="twpointalot"){ window.open(gcaUrl("/twpointalot"),"_blank"); return; }
  if(pluginId==="soundalot"){ window.open(gcaUrl("/soundalot"),"_blank"); return; }
  if(pluginId==="godisautopromo"){ window.open(gcaUrl("/godisautopromo"),"_blank"); return; }
  if(pluginId==="botis3mpty"){ window.open(gcaUrl("/botis3mpty"),"_blank"); return; }
  const mount=$("#pluginSettingsMount");
  if(!mount) return;
  mount.innerHTML=`<section class="card pluginSettingsCard"><h3>Einstellungen werden geladen...</h3></section>`;
  const d=await api(`/api/plugins/${encodeURIComponent(pluginId)}/settings`);
  if(!d.ok){mount.innerHTML=`<section class="card pluginSettingsCard"><h3>Einstellungen</h3><div class="warnBox">${esc(d.error||"Einstellungen konnten nicht geladen werden")}</div></section>`;return;}
  if(pluginId==="info3ditor"){openInfo3ditorSettings(mount,d.values||{});return;}
  if(pluginId==="commands"){await openCommandsSettings(mount,d.values||{},d.defaults||{});return;}
  if(pluginId==="7d2d-w3bsock3t"){await open7d2dW3bsock3tSettings(mount,d.values||{},d.defaults||{});return;}
  let schema=d.schema||[];
  const values=d.values||{};
  schema=await enrichPluginSchema(pluginId,schema,values);
  const tabs=[...new Set(schema.map(schemaTab))];
  const groups=tabs.length?tabs:["Allgemein"];
  const tabButtons=groups.map((tab,i)=>`<button type="button" class="pluginSettingsTabBtn ${i===0?"active":""}" data-tab="${esc(tab)}">${esc(tab)}</button>`).join("");
  const body=groups.map((tab,i)=>`<div class="pluginSettingsGroup ${i===0?"active":""}" data-tab="${esc(tab)}"><div class="pluginSettingsFields">${schema.filter(f=>schemaTab(f)===tab || (!tabs.length&&true)).map(f=>renderPluginField(f,values)).join("")}</div></div>`).join("");
  mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>${esc(d.plugin_id)} ${L("Einstellungen","Settings")}</h3><div class="small">${L(`Wird in data/settings.json unter plugins/${esc(d.plugin_id)} gespeichert und danach neu gestartet.`,`Stored in data/settings.json under plugins/${esc(d.plugin_id)} and then restarted.`)}</div></div><button type="button" class="secondary" id="pluginSettingsClose">${L("Schließen","Close")}</button></div>${groups.length>1?`<div class="pluginSettingsTabs">${tabButtons}</div>`:""}<form id="pluginSettingsForm">${body||`<div class='small'>${L("Dieses Plugin hat kein Einstellungsschema.","This plugin has no settings schema.")}</div>`}<div class="btnLine"><button type="submit">${L("Speichern & neu starten","Save & restart")}</button><button type="button" class="secondary" id="pluginSettingsCancel">${L("Abbrechen","Cancel")}</button><span class="small" id="pluginSettingsResult"></span></div></form></section>`;
  $("#pluginSettingsClose").onclick=()=>mount.innerHTML="";
  $("#pluginSettingsCancel").onclick=()=>mount.innerHTML="";
  $$(".pluginSettingsTabBtn", mount).forEach(btn=>btn.onclick=()=>{
    const tab=btn.dataset.tab;
    $$(".pluginSettingsTabBtn", mount).forEach(b=>b.classList.toggle("active", b===btn));
    $$(".pluginSettingsGroup", mount).forEach(g=>g.classList.toggle("active", g.dataset.tab===tab));
  });
  initPluginEnhancedFields($("#pluginSettingsForm"));
  applyPluginSettingsVisibility($("#pluginSettingsForm"));
  $$(".pluginActionBtn", $("#pluginSettingsForm")).forEach(btn=>btn.onclick=async()=>{
    const form=$("#pluginSettingsForm");
    const result=$("#pluginSettingsResult");
    result.textContent="Führe Aktion aus...";
    const values=collectPluginSettings(form,schema);
    const out=await api(`/api/plugins/${encodeURIComponent(pluginId)}/action`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({key:btn.dataset.key,values})});
    result.textContent=out.ok?(out.detail||"Aktion ausgeführt."):`Fehler: ${out.error||out.detail||"Aktion fehlgeschlagen"}`;
  });
  $("#pluginSettingsForm").onsubmit=async(ev)=>{
    ev.preventDefault();
    const result=$("#pluginSettingsResult");
    result.textContent="Speichere...";
    const values=collectPluginSettings(ev.currentTarget,schema);
    const out=await api(`/api/plugins/${encodeURIComponent(pluginId)}/settings`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({values})});
    result.textContent=out.ok?"Gespeichert und neu gestartet.":`Fehler: ${out.error||"unbekannt"}`;
    if(out.ok) setTimeout(()=>{if(page===pluginId)location.reload();else{mount.innerHTML="";renderPlugins();}},700);
  };
  mount.scrollIntoView({behavior:"smooth",block:"start"});
}
async function open7d2dW3bsock3tSettings(mount,values,defaults){
  const cfg={enabled:true,host:"127.0.0.1",port:9000,reconnect_seconds:5,...defaults,...values};
  if(!String(cfg.overlay_players||"").trim())cfg.overlay_players="DefaultUser";
  const sevenFonts=["Segoe UI","Arial","Verdana","Tahoma","Trebuchet MS","Georgia","Times New Roman","Impact","Comic Sans MS","Courier New"];
  const sevenFontOptions=value=>sevenFonts.map(font=>`<option value="${esc(font)}" ${font===value?"selected":""}>${esc(font)}</option>`).join("");
  let sourceOverrides={};try{sourceOverrides=JSON.parse(cfg.source_overrides_json||"{}")||{}}catch(_){sourceOverrides={}}
  const eventNames=["ChatMessage","PlayerDeath","PlayerKillZombie","PlayerKillAnimal","PlayerJoin","PlayerLeave","PlayerSpawnIn","PlayerDamage","PlayerKillEntity"];
  const eventLabel=name=>name==="PlayerKillZombie"?L("Gegner-Kills","Enemy kills"):name;
  const resettableEvents=new Set(["PlayerDeath","PlayerKillZombie","PlayerKillAnimal","PlayerDamage","PlayerKillEntity"]);
  const expandedPlayers=new Set();
  mount.innerHTML=`<section class="card pluginSettingsCard"><div class="pluginSettingsHead"><div><h3>7d2d-w3bsock3t</h3><div class="small">${L("Live-Empfang und getrennte Meld-JSON-Dateien pro Spieler.","Live reception and separate Meld JSON files per player.")}</div></div><button type="button" class="secondary" id="pluginSettingsClose">${L("Schließen","Close")}</button></div>
    <form id="sevenDaysSettings" class="platformForm">
      <label><div>${L("Plugin aktiv","Plugin enabled")}</div><input name="enabled" type="checkbox" ${cfg.enabled!==false?"checked":""}></label>
      <label><div>${L("7D2D Server / Host","7D2D server / host")}</div><input name="host" value="${esc(cfg.host||"127.0.0.1")}" placeholder="127.0.0.1"></label>
      <label><div>${L("WebSocket-Port","WebSocket port")}</div><input name="port" type="number" min="1" max="65535" value="${esc(cfg.port||9000)}"></label>
      <label><div>${L("Neu verbinden nach Sekunden","Reconnect after seconds")}</div><input name="reconnect_seconds" type="number" min="1" max="300" value="${esc(cfg.reconnect_seconds||5)}"></label>
    </form>
    <details class="pluginSettingsGroup" open><summary><b>${L("Browserquelle gestalten","Style browser source")}</b></summary><div class="platformForm">
      <label><div>${L("Browserquelle aktiv","Browser source enabled")}</div><input name="overlay_enabled" form="sevenDaysSettings" type="checkbox" ${cfg.overlay_enabled!==false?"checked":""}></label>
      <label><div>${L("Browserquellen-Port","Browser source port")}</div><input name="overlay_port" form="sevenDaysSettings" type="number" min="1024" max="65535" value="${esc(cfg.overlay_port||17897)}"></label>
      <label><div>${L("Nur diese Spieler (kommagetrennt)","Only these players (comma-separated)")}</div><input name="overlay_players" form="sevenDaysSettings" value="${esc(cfg.overlay_players||"")}" placeholder="Alice, Bob"></label>
      <label><div>${L("Schriftart","Font family")}</div><select name="font_family" form="sevenDaysSettings">${sevenFontOptions(cfg.font_family||"Segoe UI")}</select></label>
      <label><div>${L("Textgröße","Font size")}</div><input name="font_size" form="sevenDaysSettings" type="number" min="10" max="120" value="${esc(cfg.font_size||30)}"></label>
      <label><div>${L("Textfarbe","Text color")}</div><input name="text_color" form="sevenDaysSettings" type="color" value="${esc(cfg.text_color||"#FFFFFF")}"></label>
      <label><div>${L("Akzentfarbe","Accent color")}</div><input name="accent_color" form="sevenDaysSettings" type="color" value="${esc(cfg.accent_color||"#FF8A00")}"></label>
      <label><div>${L("Hintergrundfelder anzeigen","Show background fields")}</div><input name="background_fields_enabled" form="sevenDaysSettings" type="checkbox" ${cfg.background_fields_enabled!==false?"checked":""}></label>
      <label><div>${L("Feld-Hintergrundfarbe (CSS)","Field background color (CSS)")}</div><input name="field_background_color" form="sevenDaysSettings" value="${esc(cfg.field_background_color||"rgba(15,15,18,0.72)")}"></label>
      <label style="grid-column:1/-1"><div>${L("Spieler-Avatare: eine Zeile Spieler=Bildpfad","Player avatars: one Player=image path per line")}</div><textarea name="avatars_text" form="sevenDaysSettings" rows="5" placeholder="Alice=C:/Bilder/alice.png&#10;Bob=C:/Bilder/bob.webp">${esc(cfg.avatars_text||"")}</textarea></label>
    </div></details>
    <details class="pluginSettingsGroup" open><summary><b>${L("Anzeige ein-/ausschalten","Enable / disable display elements")}</b></summary><div class="platformForm">${[["show_avatar",L("Avatar","Avatar")],["show_player_name",L("Spielername","Player name")],["show_kills","Kills"],["show_deaths","Deaths"],["show_zombie_kills",L("Gegner-Kills","Enemy kills")],["show_animal_kills",L("Tier-Kills","Animal kills")],["show_damage","Damage"],["show_last_event",L("Letztes Event","Last event")]].map(([key,label])=>`<label><div>${label}</div><input name="${key}" form="sevenDaysSettings" type="checkbox" ${cfg[key]!==false?"checked":""}></label>`).join("")}</div></details>
    <div class="btnLine"><button type="button" id="sevenDaysSave">${L("Speichern & neu starten","Save & restart")}</button><button type="button" class="secondary" id="sevenDaysOpenOverlay">${L("Browserquelle öffnen","Open browser source")}</button><button type="button" class="secondary" id="sevenDaysCopyOverlay">${L("URL kopieren","Copy URL")}</button><button type="button" class="secondary" id="sevenDaysResetAll">${L("Alle Spielstand-Counter zurücksetzen","Reset all savegame counters")}</button><span class="small" id="sevenDaysSaveResult"></span></div><div class="urlBox" id="sevenDaysOverlayUrl">http://127.0.0.1:${esc(cfg.overlay_port||17897)}/overlay</div></section>
    <section class="card"><div class="pluginSettingsHead"><div><h3>${L("Live-Status","Live status")}</h3><div class="small" id="sevenDaysOutputRoot">-</div></div><span class="pluginState" id="sevenDaysConnection">-</span></div><div id="sevenDaysError" class="warnBox" hidden></div><div class="pluginStats" id="sevenDaysStats"></div></section>
    <section class="card" id="sevenDaysSourceEditor" hidden></section>
    <section class="card"><h3>${L("Spieler, Eventdateien und Einzel-URLs","Players, event files and individual URLs")}</h3><div class="small">${L("Jede Spieler/Event-Kombination kann als eigene Meld-Browserquelle aktiviert und individuell gestaltet werden.","Every player/event combination can be enabled and styled as an individual Meld browser source.")}</div><div id="sevenDaysPlayers"></div></section>
    <section class="card"><h3>${L("Letzte empfangene Events","Most recent events")}</h3><div id="sevenDaysRecent" class="small">-</div></section>`;
  $("#pluginSettingsClose",mount).onclick=()=>mount.innerHTML="";
  $("#sevenDaysSave",mount).onclick=async()=>{
    const form=$("#sevenDaysSettings",mount),result=$("#sevenDaysSaveResult",mount);
    result.textContent=L("Speichere...","Saving...");
    const payload={enabled:form.elements.enabled.checked,host:form.elements.host.value.trim()||"127.0.0.1",port:Number(form.elements.port.value)||9000,reconnect_seconds:Number(form.elements.reconnect_seconds.value)||5,overlay_enabled:form.elements.overlay_enabled.checked,overlay_port:Number(form.elements.overlay_port.value)||17897,overlay_players:form.elements.overlay_players.value.trim(),font_family:form.elements.font_family.value.trim()||"Segoe UI",font_size:Number(form.elements.font_size.value)||30,text_color:form.elements.text_color.value,accent_color:form.elements.accent_color.value,background_fields_enabled:form.elements.background_fields_enabled.checked,field_background_color:form.elements.field_background_color.value.trim()||"rgba(15,15,18,0.72)",avatars_text:form.elements.avatars_text.value,source_overrides_json:JSON.stringify(sourceOverrides),...Object.fromEntries(["show_avatar","show_player_name","show_kills","show_deaths","show_zombie_kills","show_animal_kills","show_damage","show_last_event"].map(key=>[key,form.elements[key].checked]))};
    const out=await api("/api/plugins/7d2d-w3bsock3t/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({values:payload})});
    result.textContent=out.ok?L("Gespeichert und neu gestartet.","Saved and restarted."):`${L("Fehler","Error")}: ${out.error||"?"}`;
  };
  const overlayUrl=()=>`http://127.0.0.1:${Number($("#sevenDaysSettings",mount).elements.overlay_port.value)||17897}/overlay`;
  $("#sevenDaysOpenOverlay",mount).onclick=()=>window.open(overlayUrl(),"_blank","noopener");
  $("#sevenDaysCopyOverlay",mount).onclick=async()=>{await navigator.clipboard.writeText(overlayUrl());$("#sevenDaysSaveResult",mount).textContent=L("URL kopiert.","URL copied.")};
  const resetCounters=async(player="",event="")=>{
    const target=event?`${player} · ${event}`:(player?player:L("alle Spieler","all players"));
    if(!confirm(L(`Counter für ${target} wirklich auf 0 setzen? Diese Aktion kann nicht rückgängig gemacht werden.`,`Really reset counters for ${target} to 0? This action cannot be undone.`)))return;
    const result=$("#sevenDaysSaveResult",mount);result.textContent=L("Setze Counter zurück...","Resetting counters...");
    const out=await api("/api/plugins/7d2d-w3bsock3t/reset",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({player,event})});
    result.textContent=out.ok?L("Counter wurden zurückgesetzt.","Counters were reset."):`${L("Fehler","Error")}: ${out.error||"?"}`;
  };
  const setCounter=async(player,event,current)=>{
    const raw=prompt(L(`Neuer Wert für ${player} · ${event}:`,`New value for ${player} · ${event}:`),String(current));
    if(raw===null)return;
    const value=Number(raw);
    if(!Number.isInteger(value)||value<0){alert(L("Bitte eine nichtnegative ganze Zahl eingeben.","Enter a non-negative integer."));return}
    const result=$("#sevenDaysSaveResult",mount);result.textContent=L("Setze Counter...","Setting counter...");
    const out=await api("/api/plugins/7d2d-w3bsock3t/set-counter",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({player,event,value})});
    result.textContent=out.ok?L("Counterwert gespeichert.","Counter value saved."):`${L("Fehler","Error")}: ${out.error||"?"}`;
  };
  $("#sevenDaysResetAll",mount).onclick=()=>resetCounters();
  $("#sevenDaysSettings",mount).elements.overlay_port.oninput=()=>$("#sevenDaysOverlayUrl",mount).textContent=overlayUrl();
  const when=ts=>ts?new Date(Number(ts)*1000).toLocaleString():"-";
  const sourceKey=(player,event)=>`${player}\n${event}`;
  const openSourceEditor=(player,event,url)=>{
    const key=sourceKey(player,event),o={enabled:true,label:event,font_family:cfg.font_family||"Segoe UI",font_size:cfg.font_size||30,text_color:cfg.text_color||"#FFFFFF",accent_color:cfg.accent_color||"#FF8A00",background_fields_enabled:cfg.background_fields_enabled!==false,field_background_color:cfg.field_background_color||"rgba(15,15,18,0.72)",...(sourceOverrides[key]||{})},editor=$("#sevenDaysSourceEditor",mount);editor.hidden=false;
    editor.innerHTML=`<div class="pluginSettingsHead"><div><h3>${esc(player)} · ${esc(event)}</h3><div class="urlBox">${esc(url)}</div></div><button type="button" class="secondary" id="sevenSourceEditorClose">${L("Schließen","Close")}</button></div><div class="platformForm"><label><div>${L("Eigene Beschriftung","Custom label")}</div><input id="sevenSourceLabel" value="${esc(o.label||event)}"></label><label><div>${L("Schriftart","Font family")}</div><input id="sevenSourceFont" value="${esc(o.font_family||cfg.font_family||"Segoe UI")}"></label><label><div>${L("Textgröße","Font size")}</div><input id="sevenSourceSize" type="number" min="10" max="120" value="${esc(o.font_size||cfg.font_size||30)}"></label><label><div>${L("Textfarbe","Text color")}</div><input id="sevenSourceText" type="color" value="${esc(o.text_color||cfg.text_color||"#FFFFFF")}"></label><label><div>${L("Akzentfarbe","Accent color")}</div><input id="sevenSourceAccent" type="color" value="${esc(o.accent_color||cfg.accent_color||"#FF8A00")}"></label><label><div>${L("Hintergrundfeld","Background field")}</div><input id="sevenSourceBgEnabled" type="checkbox" ${o.background_fields_enabled!==false?"checked":""}></label><label><div>${L("Feld-Hintergrund (CSS)","Field background (CSS)")}</div><input id="sevenSourceBg" value="${esc(o.field_background_color||cfg.field_background_color||"rgba(15,15,18,0.72)")}"></label></div><div class="btnLine"><button type="button" id="sevenSourceApply">${L("Änderungen übernehmen","Apply changes")}</button><button type="button" class="secondary" id="sevenSourceOpen">${L("Vorschau öffnen","Open preview")}</button></div>`;
    $("#sevenSourceEditorClose",editor).onclick=()=>{editor.hidden=true;editor.innerHTML=""};
    $("#sevenSourceOpen",editor).onclick=()=>window.open(url,"_blank","noopener");
    $("#sevenSourceApply",editor).onclick=()=>{sourceOverrides[key]={...o,label:$("#sevenSourceLabel",editor).value.trim()||event,font_family:$("#sevenSourceFont",editor).value.trim()||"Segoe UI",font_size:Number($("#sevenSourceSize",editor).value)||30,text_color:$("#sevenSourceText",editor).value,accent_color:$("#sevenSourceAccent",editor).value,background_fields_enabled:$("#sevenSourceBgEnabled",editor).checked,field_background_color:$("#sevenSourceBg",editor).value.trim()||"transparent"};editor.hidden=true;editor.innerHTML="";$("#sevenDaysSaveResult",mount).textContent=L("Änderung vorgemerkt – jetzt oben speichern.","Change staged – save above.")};
    editor.scrollIntoView({behavior:"smooth",block:"start"});
  };
  const paint=async()=>{
    if(!mount.isConnected||!$("#sevenDaysConnection",mount))return;
    try{
      const out=await api("/api/plugins/7d2d-w3bsock3t/runtime",{timeoutMs:2500});
      const s=out.snapshot||{},connected=!!s.connected;
      const badge=$("#sevenDaysConnection",mount);badge.textContent=connected?L("Verbunden","Connected"):L("Getrennt","Disconnected");badge.classList.toggle("ok",connected);badge.classList.toggle("bad",!connected);
      $("#sevenDaysOutputRoot",mount).textContent=`${L("Ausgabeordner","Output folder")}: ${s.output_root||"-"}`;
      if(s.overlay_url)$("#sevenDaysOverlayUrl",mount).textContent=s.overlay_url;
      const error=$("#sevenDaysError",mount);error.hidden=!s.last_error;error.textContent=s.last_error||"";
      $("#sevenDaysStats",mount).innerHTML=`<div><b>${(s.players||[]).filter(player=>player.online).length}</b><span>${L("Spieler online","Players online")}</span></div><div><b>${Object.values(s.event_counts||{}).reduce((a,b)=>a+Number(b||0),0)}</b><span>Events</span></div><div><b>${esc(when(s.last_event_at))}</b><span>${L("Letztes Event","Last event")}</span></div>`;
      const players=(s.players||[]).filter(player=>player.online);
      const base=s.overlay_url||overlayUrl();
      $("#sevenDaysPlayers",mount).innerHTML=players.length?players.map(p=>`<details class="pluginSettingsGroup sevenPlayerUrls" data-player="${esc(p.name)}" ${expandedPlayers.has(p.name)?"open":""}><summary><b>${esc(p.name)}</b><button type="button" class="secondary sevenToggleUrls">${expandedPlayers.has(p.name)?L("URLs ausblenden","Hide URLs"):L("URLs anzeigen","Show URLs")}</button></summary><div class="small">${esc(p.folder)}</div><div class="btnLine"><button type="button" class="secondary sevenResetPlayer" data-player="${esc(p.name)}">${L("Alle Counter dieses Spielers zurücksetzen","Reset all counters for this player")}</button></div><div class="pluginSettingsFields">${eventNames.map(name=>{const count=Number((p.events||{})[name]||0),key=sourceKey(p.name,name),enabled=(sourceOverrides[key]||{}).enabled!==false,url=`${base}/player/${encodeURIComponent(p.name)}/${encodeURIComponent(name)}`;return `<label><div><input class="sevenSourceEnabled" data-key="${esc(key)}" type="checkbox" ${enabled?"checked":""}> ${esc(eventLabel(name))} · ${count}</div><div class="btnLine"><button type="button" class="secondary sevenSourceOpen" data-url="${esc(url)}">${L("Im Browser öffnen","Open in browser")}</button><button type="button" class="secondary sevenSourceEdit" data-player="${esc(p.name)}" data-event="${esc(name)}" data-url="${esc(url)}">${L("Bearbeiten","Edit")}</button><button type="button" class="secondary sevenSourceCopy" data-url="${esc(url)}">${L("URL kopieren","Copy URL")}</button>${resettableEvents.has(name)?`<button type="button" class="secondary sevenResetCounter" data-player="${esc(p.name)}" data-event="${esc(name)}">${L("Counter zurücksetzen","Reset counter")}</button>`:""}</div><small>${esc(url)}</small></label>`}).join("")}</div></details>`).join(""):`<div class="small">${L("Noch keine Spielerdaten empfangen.","No player data received yet.")}</div>`;
      $$(".sevenPlayerUrls",mount).forEach(group=>{const button=$(".sevenToggleUrls",group),player=group.dataset.player||"";button.onclick=event=>{event.preventDefault();group.open=!group.open};group.ontoggle=()=>{if(group.open)expandedPlayers.add(player);else expandedPlayers.delete(player);button.textContent=group.open?L("URLs ausblenden","Hide URLs"):L("URLs anzeigen","Show URLs")}});
      $$(".sevenSourceEnabled",mount).forEach(el=>el.onchange=()=>{sourceOverrides[el.dataset.key]={...(sourceOverrides[el.dataset.key]||{}),enabled:el.checked};$("#sevenDaysSaveResult",mount).textContent=L("Änderung vorgemerkt – jetzt oben speichern.","Change staged – save above.")});
      $$(".sevenSourceEnabled",mount).forEach(el=>{
        const [player,event]=(el.dataset.key||"").split("\n"),p=players.find(item=>item.name===player),value=Number((p?.events||{})[event]||0),line=el.closest("label")?.querySelector(".btnLine");
        if(line){const button=document.createElement("button");button.type="button";button.className="secondary sevenSetCounter";button.dataset.player=player;button.dataset.event=event;button.dataset.value=String(value);button.textContent=L("Wert setzen","Set value");line.appendChild(button)}
      });
      $$(".sevenSourceEdit",mount).forEach(btn=>btn.onclick=()=>openSourceEditor(btn.dataset.player,btn.dataset.event,btn.dataset.url));
      $$(".sevenSourceOpen",mount).forEach(btn=>btn.onclick=()=>window.open(btn.dataset.url,"_blank","noopener"));
      $$(".sevenSourceCopy",mount).forEach(btn=>btn.onclick=async()=>{await navigator.clipboard.writeText(btn.dataset.url);$("#sevenDaysSaveResult",mount).textContent=L("URL kopiert.","URL copied.")});
      $$(".sevenResetPlayer",mount).forEach(btn=>btn.onclick=()=>resetCounters(btn.dataset.player||""));
      $$(".sevenResetCounter",mount).forEach(btn=>btn.onclick=()=>resetCounters(btn.dataset.player||"",btn.dataset.event||""));
      $$(".sevenSetCounter",mount).forEach(btn=>btn.onclick=()=>setCounter(btn.dataset.player||"",btn.dataset.event||"",Number(btn.dataset.value||0)));
      $("#sevenDaysRecent",mount).innerHTML=(s.recent||[]).slice(0,15).map(e=>`<div><b>${esc(e.event)}</b> · ${esc(e.player)} · ${esc(when(e.received_at))}<br><span>${esc(e.file)}</span></div>`).join("")||"-";
    }catch(err){const error=$("#sevenDaysError",mount);if(error){error.hidden=false;error.textContent=String(err)}}
    if(mount.isConnected)setTimeout(paint,1500);
  };
  paint();
  mount.scrollIntoView({behavior:"smooth",block:"start"});
}
async function renderDedicatedPlugin(pluginId,title,description){
  shell(pluginId,title,description,`<div id="pluginSettingsMount"></div>`);
  await openPluginSettings(pluginId);
  const close=$("#pluginSettingsClose",$("#pluginSettingsMount"));
  if(close)close.hidden=true;
  const cancel=$("#pluginSettingsCancel",$("#pluginSettingsMount"));
  if(cancel)cancel.hidden=true;
}
async function togglePluginEnabled(pluginId, enabled){
  const d=await api(`/api/plugins/${encodeURIComponent(pluginId)}/settings`);
  if(!d.ok){alert(d.error||"Plugin-Einstellungen konnten nicht geladen werden");return;}
  const values={...(d.values||{}),enabled:!!enabled};
  const out=await api(`/api/plugins/${encodeURIComponent(pluginId)}/settings`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({values})});
  if(!out.ok){alert(out.error||"Plugin konnte nicht umgeschaltet werden");return;}
  setTimeout(renderPlugins,250);setTimeout(renderPlugins,1500);setTimeout(renderPlugins,4000);
}
async function restartPlugin(pluginId){
  const out=await api(`/api/plugins/${encodeURIComponent(pluginId)}/restart`,{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
  if(!out.ok){alert(out.error||"Plugin konnte nicht neu gestartet werden");return;}
  setTimeout(renderPlugins,250);setTimeout(renderPlugins,1500);setTimeout(renderPlugins,4000);
}
async function renderEasyslider(){
  const settings=normalizeEasysliderClient(((await api("/api/settings")).ui||{})["3asyslid3r"]);
  shell("easyslider","3asyslid3r","Schnellleiste am Fensterrand.",`
    <section class="card easysliderSettings">
      <form id="easysliderForm" class="platformForm">
        <label><div>${L("Aktiv","Enabled")}</div><select name="enabled"><option value="true" ${settings.enabled?"selected":""}>${L("Ja","Yes")}</option><option value="false" ${!settings.enabled?"selected":""}>${L("Nein","No")}</option></select></label>
        <label><div>${L("Bildschirmrand","Screen edge")}</div><select name="edge">${[["left",L("Links","Left")],["right",L("Rechts","Right")],["top",L("Oben","Top")],["bottom",L("Unten","Bottom")]].map(([v,l])=>`<option value="${v}" ${settings.edge===v?"selected":""}>${l}</option>`).join("")}</select></label>
        <label><div>${L("Verzögerung bis zum Öffnen (Sekunden)","Delay before opening (seconds)")}</div><input name="delaySeconds" type="number" min="0" max="120" step="0.5" value="${esc(settings.delaySeconds)}"></label>
        <label><div>${L("Transparenz","Opacity")}</div><input name="opacity" type="range" min="0" max="100" value="${esc(settings.opacity)}"></label>
        <div class="hint">${L("PNG-Ordner","PNG folder")}: assets\\pics\\3asyslid3r</div>
      </form>
    </section>
    <section class="card easysliderSettings">
      <h3>${L("Schaltflächen","Buttons")}</h3>
      <div id="easysliderButtons" class="easysliderButtonList"></div>
      <div class="btnLine"><button id="easysliderSave" type="button">${L("Speichern","Save")}</button><button id="easysliderTest" type="button" class="secondary">${L("Dashboard testen","Test dashboard")}</button><span id="easysliderResult" class="small"></span></div>
    </section>`);
  const form=$("#easysliderForm");
  const defaults=defaultEasysliderSettings().buttons;
  const byId=new Map((settings.buttons||[]).map(b=>[b.id,b]));
  const buttons=defaults.map(d=>({...d,...(byId.get(d.id)||{})}));
  $("#easysliderButtons").innerHTML=buttons.map((b,i)=>`<label class="easysliderButtonRow"><input type="checkbox" data-index="${i}" ${b.enabled!==false?"checked":""}><span class="easysliderCheckmark" aria-hidden="true"></span><span class="easysliderButtonIcon"><img src="/slider-asset/${encodeURIComponent(b.id)}.png?v=${encodeURIComponent(window.WEB_VERSION||"")}" alt="" onerror="this.remove()"></span><span class="easysliderButtonMeta"><b>${esc(b.label)}</b><small>${esc(b.path)}</small></span></label>`).join("");
  const collect=()=>normalizeEasysliderClient({
    enabled:form.elements.enabled.value==="true",
    edge:form.elements.edge.value,
    delaySeconds:Number(form.elements.delaySeconds.value)||0,
    opacity:Number(form.elements.opacity.value)||0,
    buttons:buttons.map((b,i)=>({...b,enabled:$(`input[data-index="${i}"]`,$("#easysliderButtons")).checked}))
  });
  $("#easysliderSave").onclick=async()=>{
    const result=$("#easysliderResult");
    result.textContent=L("Speichere...","Saving...");
    const out=await api("/api/3asyslid3r/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(collect())});
    result.textContent=out.ok?L("Gespeichert.","Saved."):`${L("Fehler","Error")}: ${out.error||L("unbekannt","unknown")}`;
    if(out.ok){settingsCache=null;}
  };
  $("#easysliderTest").onclick=async()=>{
    await api("/api/3asyslid3r/activate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({path:"/"}),timeoutMs:2500});
    location.href="/";
  };
}
async function renderEndstream(){
  const initial=await api("/api/3ndstr3am");
  const cfg={message:"",platforms:["twitch","tiktok","youtube","kick"],tools:["obs"],delay_seconds:60,...(initial.settings||{})};
  const platformLabels={twitch:"Twitch",tiktok:"TikTok",youtube:"YouTube",kick:"Kick"};
  shell("endstream","3ndstr3am",L("Stream kontrolliert beenden und Zuschauer verabschieden.","End the stream in a controlled way and say goodbye to viewers."),`
    <section class="card endstreamHero">
      <div><h3>${L("Stream-Abschluss","Stream ending")}</h3><p class="hint">${L("Die Nachricht wird beim Start sofort gesendet. Nach dem Countdown wird das ausgewählte Streamingtool gestoppt.","The message is sent immediately. The selected streaming tool stops after the countdown.")}</p></div>
      <div id="endstreamClock" class="endstreamClock">--:--</div>
    </section>
    <section class="card">
      <form id="endstreamForm" class="platformForm">
        <label class="endstreamWide"><div>${L("Abschiedsnachricht","Goodbye message")}</div><textarea name="message" rows="5" maxlength="1000" placeholder="${L("Danke fürs Zuschauen! Bis zum nächsten Stream.","Thanks for watching! See you next stream.")}">${esc(cfg.message||"")}</textarea></label>
        <fieldset class="endstreamWide"><legend>${L("Chatnachricht senden an","Send chat message to")}</legend><div class="endstreamChoices">${Object.entries(platformLabels).map(([id,label])=>`<label class="checkLine"><input type="checkbox" name="endPlatform" value="${id}" ${(cfg.platforms||[]).includes(id)?"checked":""}><span>${label}</span></label>`).join("")}</div></fieldset>
        <fieldset class="endstreamWide"><legend>${L("Streamingtool beenden","Stop streaming tool")}</legend><div class="endstreamChoices"><label class="checkLine"><input type="checkbox" name="endTool" value="obs" ${(cfg.tools||[]).includes("obs")?"checked":""}><span>OBS</span></label><label class="checkLine"><input type="checkbox" name="endTool" value="meld" ${(cfg.tools||[]).includes("meld")?"checked":""}><span>Meld</span></label></div></fieldset>
        <label><div>${L("Countdown bis Streamende (Sekunden)","Countdown until stream end (seconds)")}</div><input name="delay_seconds" type="number" min="0" max="86400" step="1" value="${esc(cfg.delay_seconds)}"></label>
      </form>
      <div class="btnLine"><button id="endstreamStart" type="button" class="danger">${L("Streamende starten","Start stream ending")}</button><button id="endstreamCancel" type="button" class="secondary">${L("Abbrechen","Cancel")}</button><button id="endstreamSave" type="button" class="secondary">${L("Einstellungen speichern","Save settings")}</button></div>
      <div id="endstreamResult" class="small"></div>
    </section>`);
  const form=$("#endstreamForm"),result=$("#endstreamResult"),clock=$("#endstreamClock");
  let status=initial.status||{state:"idle",ends_at:0};
  const payload=()=>({message:form.elements.message.value.trim(),platforms:$$('[name="endPlatform"]:checked',form).map(x=>x.value),tools:$$('[name="endTool"]:checked',form).map(x=>x.value),delay_seconds:Math.max(0,Number(form.elements.delay_seconds.value)||0)});
  const paint=()=>{const active=status.state==="countdown";const left=active?Math.max(0,Math.ceil(Number(status.ends_at||0)-Date.now()/1000)):0;clock.textContent=active?`${String(Math.floor(left/60)).padStart(2,"0")}:${String(left%60).padStart(2,"0")}`:"--:--";clock.classList.toggle("active",active);$("#endstreamStart").disabled=active;$("#endstreamCancel").disabled=!active;if(status.message)result.textContent=status.message;};
  const save=async()=>{const out=await api("/api/3ndstr3am/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload())});result.textContent=out.ok?L("Einstellungen gespeichert.","Settings saved."):out.error||L("Speichern fehlgeschlagen.","Save failed.");return out;};
  $("#endstreamSave").onclick=save;
  $("#endstreamStart").onclick=async()=>{if(!confirm(L("Streamende wirklich starten? Die Chatnachricht wird sofort gesendet.","Really start ending the stream? The chat message is sent immediately.")))return;const out=await api("/api/3ndstr3am/start",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload())});if(!out.ok){alert(out.error||L("Start fehlgeschlagen.","Start failed."));return;}status=out.status;paint();};
  $("#endstreamCancel").onclick=async()=>{const out=await api("/api/3ndstr3am/cancel",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});if(out.ok)status=out.status;else alert(out.error||L("Abbrechen fehlgeschlagen.","Cancel failed."));paint();};
  const poll=async()=>{try{const out=await api("/api/3ndstr3am",{timeoutMs:2000});if(out.ok)status=out.status||status;paint();}catch(_){ }if(document.body.contains(clock))setTimeout(poll,1000);};
  paint();setTimeout(poll,1000);
}
// Spiele stehen unter "Games" statt unter "Plugins". Wert = Elementtyp ihrer w3bbrows3r-Seite.
const GAME_PLUGINS={lauchtaler:"-",bombalot:"bombe",leekrun:"leekrun",leekmates:"leekmates"}; // "-" = ohne Overlay
function gameOverlayHtml(plugin,pages){
  if(plugin.id==="lauchtaler")return `<div class="btnLine"><button type="button" class="gameTest" data-plugin="lauchtaler" data-key="button_top" ${plugin.enabled?"":"disabled"}>${L("Bestenliste zeigen","Show leaderboard")}</button><span class="small gameResult"></span></div>`;
  const own=pages.filter(x=>(x.types||[]).includes(GAME_PLUGINS[plugin.id]));
  if(!own.length)return `<div class="small" style="margin-top:12px">${plugin.enabled?L("Noch keine Overlay-Seite. Lege in w3bbrows3r eine Seite mit dem Element des Spiels an.","No overlay page yet. Create a page with the game's element in w3bbrows3r."):L("Die Overlay-Seite entsteht, sobald du das Spiel aktivierst.","The overlay page is created once you enable the game.")}</div>`;
  return own.map(x=>`<div style="margin-top:14px"><div class="label">${L("Browserquelle für OBS/Meld","Browser source for OBS/Meld")} · ${esc(x.page||x.name)} (${esc(x.size||"")})</div><div class="urlBox">${esc(x.url)}</div><div class="btnLine"><button type="button" class="gameCopy" data-url="${esc(x.url)}">${L("URL kopieren","Copy URL")}</button><a class="btn secondary" target="_blank" href="${esc(x.url)}?preview=1">${L("Overlay öffnen","Open overlay")}</a><a class="btn secondary" target="_blank" href="${esc(x.url)}?edit=1">${L("Overlay bearbeiten","Edit overlay")}</a></div></div>`).join("")+`<div class="btnLine"><button type="button" class="gameTest" data-plugin="${esc(plugin.id)}" ${plugin.enabled?"":"disabled"}>▶ ${L("Im Browser testen","Test in browser")}</button><span class="small gameResult"></span></div>`;
}
function wireGameButtons(){
  $$(".gameCopy").forEach(b=>b.onclick=async()=>{const old=b.textContent;try{await navigator.clipboard.writeText(b.dataset.url);b.textContent=L("Kopiert","Copied");}catch(_){b.textContent=L("Bitte von Hand kopieren","Please copy manually");}setTimeout(()=>b.textContent=old,1500);});
  $$(".gameTest").forEach(b=>b.onclick=async()=>{const r=$(".gameResult",b.parentElement);r.textContent="…";const out=await api(`/api/plugins/${encodeURIComponent(b.dataset.plugin)}/action`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({key:b.dataset.key||"button_test",values:{}})});r.textContent=out.detail||out.error||"";});
}
async function renderPlugins(){
  const games=page==="games";
  const [s,urls]=await Promise.all([api("/api/plugins"),games?api("/api/overlay-urls"):{}]);
  // [server] w3bbrows3r hat einen eigenen Menuepunkt unter OBS/Meld und wird nicht mehr unter Plugins gelistet.
  const plugins=(s.plugins||[]).filter(p=>p.id!=="w3brows3r"&&!!GAME_PLUGINS[p.id]===games);
  const activeCount=plugins.filter(p=>p.enabled).length;
  const errorCount=plugins.filter(p=>["error","failed"].includes(String(p.state||"").toLowerCase())).length;
  const orderedPlugins=[...plugins.filter(p=>p.enabled),...plugins.filter(p=>!p.enabled)];
  if(games)orderedPlugins.sort((a,b)=>Object.keys(GAME_PLUGINS).indexOf(a.id)-Object.keys(GAME_PLUGINS).indexOf(b.id));
  const cards=orderedPlugins.map(p=>{
    const state=String(p.state||"ready");
    const status=String(p.status||p.message||L("Bereit","Ready"));
    const icon=pluginIconId(p);
    const searchable=[p.name,p.id].join(" ").toLowerCase();
    return `<section class="card pluginCard" data-plugin-card data-enabled="${p.enabled?"1":"0"}" data-state="${esc(state.toLowerCase())}" data-search="${esc(searchable)}"><div class="pluginHead"><div class="pluginIdentity"><span class="pluginGlyph icon-${esc(icon)}" aria-hidden="true"><img src="/platform-icon/${encodeURIComponent(icon)}" alt="" onerror="this.parentElement.classList.add('missingIcon');this.remove()"><b>${esc(String(p.name||p.id||"?").trim().slice(0,1).toUpperCase()||"?")}</b></span><div><h3>${esc(p.name)}</h3><div class="pluginMeta"><span>${L("Version","Version")} ${esc(p.version||"-")}</span><span>${esc(p.id||"")}</span></div></div></div><span class="pluginState ${pluginStateClass(p.state)}">${esc(state)}</span></div><div class="small pluginDescription">${esc(p.description||"")}</div><div class="pluginStatusLine"><span class="pluginEnabled ${p.enabled?"ok":"off"}">${p.enabled?L("Aktiv","Active"):L("Inaktiv","Inactive")}</span><span class="small pluginStatusText">${esc(status)}</span></div><div class="btnLine pluginActions"><button type="button" class="pluginSettingsBtn" data-plugin="${esc(p.id)}">${L("Einstellungen","Settings")}</button><a class="btn secondary" href="/dev" title="${L("Protokolle im DEV-Bereich prüfen","Check logs in DEV area")}">${L("Protokolle","Logs")}</a></div>${games?gameOverlayHtml(p,urls.main||[]):""}</section>`;
  }).join("");
  shell(games?"games":"plugins",games?"Games":L("Plugins","Plugins"),games?L("Chatspiele einschalten, testen und als Browserquelle einbinden.","Enable and test chat games and add them as a browser source."):L("Gefundene Plugins durchsuchen, prüfen und direkt konfigurieren.","Search, inspect and configure detected plugins."),`
    <div id="pluginSettingsMount"></div>
    <div class="pluginOverview">
      <div class="pluginStats" aria-label="${L("Plugin Übersicht","Plugin overview")}">
        <div><b>${plugins.length}</b><span>${L("Gefunden","Found")}</span></div>
        <div><b>${activeCount}</b><span>${L("Aktiv","Active")}</span></div>
        <div><b>${errorCount}</b><span>${L("Fehler","Errors")}</span></div>
      </div>
      <div class="pluginTools">
        <label class="pluginSearch"><span>${L("Suchen","Search")}</span><input id="pluginSearch" type="search" placeholder="${L("Plugin suchen...","Search plugins...")}"></label>
        <div class="pluginFilters" role="group" aria-label="${L("Plugin Filter","Plugin filters")}">
          <button type="button" class="secondary active" data-plugin-filter="all">${L("Alle","All")}</button>
          <button type="button" class="secondary" data-plugin-filter="active">${L("Aktiv","Active")}</button>
          <button type="button" class="secondary" data-plugin-filter="inactive">${L("Inaktiv","Inactive")}</button>
          <button type="button" class="secondary" data-plugin-filter="issues">${L("Fehler","Issues")}</button>
        </div>
      </div>
    </div>
    <div class="pluginGrid">${cards||`<section class="card pluginEmpty">${L("Keine Plugins gefunden.","No plugins found.")}</section>`}</div>`);
  $$(".pluginSettingsBtn").forEach(b=>b.onclick=()=>openPluginSettings(b.dataset.plugin));
  addPluginToggleButtons(s.plugins||[]);
  if(games)wireGameButtons();
  wirePluginListFilters();
}
function pluginIconId(plugin){
  const id=String(plugin?.id||"").toLowerCase();
  const name=String(plugin?.name||"").toLowerCase();
  if(["al3rtalot","botalot","bridg3alot","commands","gam3pick3r","info3ditor","modalot","tutorials"].includes(id))return "godisalotachat";
  if(["alertalot","bridgalot","gamepicker","infoeditor"].some(alias=>id.includes(alias)||name.includes(alias)))return "godisalotachat";
  if(id.includes("twitch")||name.includes("twitch"))return "twitch";
  if(id.includes("tiktok")||name.includes("tiktok"))return "tiktok";
  if(id.includes("youtube")||name.includes("youtube"))return "youtube";
  if(id.includes("kick")||name.includes("kick"))return "kick";
  if(id.includes("spotify")||id.includes("spoti")||name.includes("spotify")||name.includes("spoti"))return "spotify";
  if(id.includes("obs")||name.includes("obs"))return "obs";
  if(id.includes("meld")||name.includes("meld"))return "meld";
  if(id.includes("gpt")||name.includes("openai"))return "gpt";
  // [server] Unbekannte Plugins (z. B. 7d2d-w3bsock3t) bekommen das eigene Logo statt des ChatGPT-Icons.
  return "godisalotachat";
}
function wirePluginListFilters(){
  const search=$("#pluginSearch");
  const filters=$$("[data-plugin-filter]");
  const cards=$$("[data-plugin-card]");
  const apply=()=>{
    const query=String(search?.value||"").trim().toLowerCase();
    const mode=filters.find(b=>b.classList.contains("active"))?.dataset.pluginFilter||"all";
    cards.forEach(card=>{
      const state=String(card.dataset.state||"");
      const enabled=card.dataset.enabled==="1";
      const matchesText=!query || String(card.dataset.search||"").includes(query);
      const matchesMode=mode==="all" || (mode==="active"&&enabled) || (mode==="inactive"&&!enabled) || (mode==="issues"&&["error","failed"].includes(state));
      card.hidden=!(matchesText&&matchesMode);
    });
  };
  if(search)search.oninput=apply;
  filters.forEach(btn=>btn.onclick=()=>{filters.forEach(b=>b.classList.toggle("active",b===btn));apply();});
}
function addPluginToggleButtons(plugins){
  $$(".pluginSettingsBtn").forEach(btn=>{
    const p=(plugins||[]).find(x=>String(x.id)===String(btn.dataset.plugin));
    if(!p || btn.parentElement?.querySelector(".pluginToggleBtn")) return;
    const toggle=document.createElement("button");
    toggle.type="button";
    toggle.className=`pluginToggleBtn ${p.enabled?"disable":"enable"}`;
    toggle.textContent=p.enabled?"Deaktivieren":"Aktivieren";
    toggle.onclick=()=>togglePluginEnabled(p.id,!p.enabled);
    btn.parentElement?.insertBefore(toggle,btn);
    const restart=document.createElement("button");
    restart.type="button";
    restart.className="pluginRestartBtn secondary";
    restart.textContent="Neustart";
    restart.onclick=()=>restartPlugin(p.id);
    btn.parentElement?.insertBefore(restart,btn);
  });
}
const renderPluginsWithoutToggle=renderPlugins;
renderPlugins=async function(){
  await renderPluginsWithoutToggle();
  try{
    const wanted=new URLSearchParams(location.search).get("plugin");
    if(wanted) setTimeout(()=>openPluginSettings(wanted),150);
  }catch(_){}
};
function formatBytes(value){
  let n=Number(value||0); const units=["B","KB","MB","GB"];
  let i=0; while(n>=1024&&i<units.length-1){n/=1024;i++;}
  return `${n.toFixed(i?1:0)} ${units[i]}`;
}
function formatUptime(seconds){
  const s=Math.max(0,Number(seconds||0)); const h=Math.floor(s/3600); const m=Math.floor((s%3600)/60);
  return `${h}h ${m}m ${Math.floor(s%60)}s`;
}
async function renderDev(){
  shell("dev","DEV","Lokale Entwicklungsdiagnose. Geheimnisse werden in der Logansicht automatisch ausgeblendet.",`
    <div class="devGrid">
      <section class="card"><h3>Laufzeit</h3><div id="devRuntime" class="devFacts"></div></section>
      <section class="card"><h3>Zustand</h3><div id="devCounts" class="devFacts"></div></section>
      <section class="card"><h3>Plattformen</h3><div id="devPlatforms" class="devFacts"></div></section>
      <section class="card"><h3>Entwicklerlinks</h3><div class="devLinks">
        <a class="btn secondary" target="_blank" href="/debug">Ungefilterte Diagnose</a>
        <a class="btn secondary" target="_blank" href="/api/status">Status JSON</a>
        <a class="btn secondary" target="_blank" href="/api/dev/settings">Einstellungen-JSON (bereinigt)</a>
        <a class="btn secondary" target="_blank" href="/api/runtime">Laufzeit-JSON</a>
        <a class="btn secondary" target="_blank" href="/api/overlay-urls">Overlay JSON</a>
      </div></section>
    </div>
    <section class="card devLogCard">
      <div class="devLogHead"><div><h3>Live-Log</h3><div id="devLogMeta" class="small"></div></div><label class="devAuto"><input id="devAutoRefresh" type="checkbox" checked> automatisch aktualisieren</label></div>
      <div id="devLogFilters" class="devLogFilters"></div>
      <div id="devPluginFilters" class="devLogFilters devPluginFilters"></div>
      <div class="devLogFilters"><select id="devLogLevel"><option value="all">Alle Level</option><option value="error">Fehler</option><option value="warning">Warnungen</option><option value="status">Status</option><option value="metric">Metriken</option><option value="info">Info</option></select><input id="devLogSearch" type="search" placeholder="Log durchsuchen"></div>
      <textarea id="devLog" class="devLog" readonly spellcheck="false"></textarea>
      <div class="btnLine">
        <button id="devRefresh" type="button">Neu laden</button>
        <button id="devCopy" type="button" class="secondary">Log kopieren</button>
        <button id="devClear" type="button" class="secondary">Log löschen</button>
        <button class="secondary devEvent" data-level="info" type="button">Info-Test</button>
        <button class="secondary devEvent" data-level="warning" type="button">Warnungs-Test</button>
        <button class="secondary devEvent" data-level="error" type="button">Fehler-Test</button>
      </div>
    </section>`);
  let devLogFilter={scope:"all",id:"",label:"Alle"};
  let devLogLevel="all";
  let devLogSearch="";
  const setLogFilter=(scope,id,label)=>{
    devLogFilter={scope,id:id||"",label};
    $$(".devFilter").forEach(b=>b.classList.toggle("active",b.dataset.scope===scope&&(b.dataset.id||"")===(id||"")));
    $("#devPluginFilters").classList.toggle("visible",scope==="plugins"||scope==="plugin");
    refreshLog();
  };
  let lastFilterSignature="";
  const renderLogFilters=(d)=>{
    const platforms=d.log_filters?.platforms||[];
    const plugins=d.log_filters?.plugins||[];
    const sig=JSON.stringify({platforms,plugins});
    if(sig===lastFilterSignature) return;
    lastFilterSignature=sig;
    const current={...devLogFilter};
    $("#devLogFilters").innerHTML=[
      `<button type="button" class="secondary devFilter" data-scope="all">Alle</button>`,
      `<button type="button" class="secondary devFilter" data-scope="core">Main / Core</button>`,
      ...platforms.map(p=>`<button type="button" class="secondary devFilter" data-scope="platform" data-id="${esc(p)}">${esc(platformLabel(p))}</button>`),
      `<button type="button" class="secondary devFilter" data-scope="plugins">Plugins</button>`
    ].join("");
    $("#devPluginFilters").innerHTML=plugins.map(p=>`<button type="button" class="secondary devFilter" data-scope="plugin" data-id="${esc(p.id)}">${esc(p.name)}</button>`).join("");
    $$(".devFilter").forEach(b=>{
      b.onclick=()=>setLogFilter(b.dataset.scope,b.dataset.id||"",b.textContent.trim());
      b.classList.toggle("active",b.dataset.scope===current.scope&&(b.dataset.id||"")===(current.id||""));
    });
    $("#devPluginFilters").classList.toggle("visible",current.scope==="plugins"||current.scope==="plugin");
  };
  let devLogRequest=0;
  const refreshInfo=async()=>{
    const d=await api("/api/dev/info");
    let liveStatus={platforms:d.platforms||{}};
    try{
      const s=await api("/api/status");
      if(s && s.platforms) liveStatus=s;
    }catch(e){}
    if(d && d.error){
      $("#devRuntime").innerHTML=`<div><b>Fehler</b><span>${esc(d.error)}</span></div>`;
      return;
    }
    renderLogFilters(d);
    $("#devRuntime").innerHTML=[
      ["Version",d.version],["Uptime",formatUptime(d.uptime)],["Port",d.port],["PID",d.pid],
      ["Python",d.python],["Modus",d.frozen?"EXE":"Quellcode"],["Arbeitsordner",d.cwd],["Programmdatei",d.executable],
      ["Daten",d.paths?.data],["Log",d.paths?.log]
    ].map(x=>`<div><b>${esc(x[0])}</b><span>${esc(x[1])}</span></div>`).join("");
    $("#devCounts").innerHTML=[
      ["Nachrichten",d.counts?.messages],["Plugins",d.counts?.plugins],["Aktive Plugins",d.counts?.active_plugins],
      ["Auth-Dateien",d.counts?.auth_files],["Freier Speicher",formatBytes(d.disk_free)]
    ].map(x=>`<div><b>${esc(x[0])}</b><span>${esc(x[1])}</span></div>`).join("");
    $("#devPlatforms").innerHTML=Object.entries(liveStatus.platforms||{}).map(([name,cfg])=>`<div><b>${esc(platformLabel(name))}</b><span class="${cfg.status==="verbunden"?"devOk":""}">${localizedStatusValue(cfg.enabled?"active":"inactive")} · ${esc(localizedPlatformStatus(cfg,true))}</span></div>`).join("");
  };
  const refreshLog=async(keepPosition=false)=>{
    const box=$("#devLog"); if(!box)return;
    const atBottom=box.scrollHeight-box.scrollTop-box.clientHeight<30;
    const requested={...devLogFilter};
    const requestId=++devLogRequest;
    const level=devLogLevel;
    const search=devLogSearch;
    const query=`?scope=${encodeURIComponent(requested.scope)}&id=${encodeURIComponent(requested.id)}&level=${encodeURIComponent(level)}&q=${encodeURIComponent(search)}`;
    const d=await api("/api/dev/log"+query);
    if(requestId!==devLogRequest||requested.scope!==devLogFilter.scope||requested.id!==devLogFilter.id||level!==devLogLevel||search!==devLogSearch)return;
    if(d && d.error){ box.value=`Log laden fehlgeschlagen: ${d.error}`; return; }
    box.value=d.log||"";
    $("#devLogMeta").textContent=`${requested.label} · ${d.level||"all"}${d.search?" · Suche: "+d.search:""} · ${d.lines||0} Zeilen · ${formatBytes(d.bytes)} gesamt · bereinigte Anzeige · ${new Date().toLocaleTimeString()}`;
    if(!keepPosition||atBottom) box.scrollTop=box.scrollHeight;
  };
  $("#devLogLevel").onchange=()=>{devLogLevel=$("#devLogLevel").value||"all";refreshLog();};
  $("#devLogSearch").oninput=()=>{devLogSearch=$("#devLogSearch").value.trim();refreshLog();};
  $("#devRefresh").onclick=()=>{refreshInfo();refreshLog();};
  $("#devCopy").onclick=async()=>{await navigator.clipboard.writeText($("#devLog").value);$("#devCopy").textContent="Kopiert";setTimeout(()=>$("#devCopy").textContent="Log kopieren",1500);};
  $("#devClear").onclick=async()=>{if(!confirm("Logdatei wirklich leeren?"))return;await api("/api/dev/log/clear",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});await refreshLog();};
  $$(".devEvent").forEach(b=>b.onclick=async()=>{await api("/api/dev/log/event",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({level:b.dataset.level,message:`Manueller ${b.dataset.level}-Test aus der DEV-Seite`})});await refreshLog();});
  await refreshInfo(); await refreshLog();
  setInterval(()=>{if($("#devAutoRefresh")?.checked){refreshInfo();refreshLog(true);}},4000);
}
async function renderChattim3r(){
  shell("chattim3r","Chattim3r",L("Wiederkehrende Chatnachrichten automatisch an ausgewählte Plattformen senden.","Automatically send recurring chat messages to selected platforms."),`
    <section class="card timerEditor"><h3 id="timerFormTitle">${L("Neuen Eintrag anlegen","Create new entry")}</h3>
      <form id="timerForm"><div class="timerFields">
        <label><div>${L("Intervall in Minuten","Interval in minutes")}</div><input id="timerMinutes" type="number" min="1" step="1" value="30" required></label>
        <label class="timerText"><div>${L("Nachricht","Message")}</div><textarea id="timerText" data-i18n-skip rows="3" maxlength="1000" required></textarea></label>
      </div><div class="timerPlatforms"><b>${L("Plattformen","Platforms")}</b>${["twitch","tiktok","youtube","kick"].map(p=>`<label><input type="checkbox" name="timerPlatform" value="${p}"> ${platformLabel(p)}</label>`).join("")}</div>
      <div class="btnLine"><button type="submit" id="timerSave">${L("Speichern","Save")}</button><button type="button" class="secondary" id="timerCancel" hidden>${L("Abbrechen","Cancel")}</button></div></form>
    </section><section class="card"><h3>${L("Gespeicherte Einträge","Saved entries")}</h3><div id="timerList" class="timerList"></div></section>`);
  let entries=[], editing="";
  const load=async()=>{const out=await api("/api/chattim3r");entries=Array.isArray(out.entries)?out.entries:[];draw();};
  const reset=()=>{editing="";$("#timerForm").reset();$("#timerMinutes").value=30;$("#timerCancel").hidden=true;$("#timerFormTitle").textContent=L("Neuen Eintrag anlegen","Create new entry");};
  const draw=()=>{$("#timerList").innerHTML=entries.map(e=>`<div class="timerRow"><div><b data-i18n-skip>${esc(e.text)}</b><span>${esc(e.minutes)} min · ${(e.platforms||[]).map(platformLabel).join(", ")}</span></div><div class="btnLine"><button class="secondary timerEdit" data-id="${esc(e.id)}">${L("Bearbeiten","Edit")}</button><button class="secondary timerTest" data-id="${esc(e.id)}">${L("Testen","Test")}</button><button class="secondary timerDelete" data-id="${esc(e.id)}">${L("Löschen","Delete")}</button></div></div>`).join("")||`<div class="small">${L("Noch keine Einträge gespeichert.","No entries saved yet.")}</div>`;
    $$(".timerEdit").forEach(b=>b.onclick=()=>{const e=entries.find(x=>x.id===b.dataset.id);if(!e)return;editing=e.id;$("#timerMinutes").value=e.minutes;$("#timerText").value=e.text;$$('[name="timerPlatform"]').forEach(x=>x.checked=(e.platforms||[]).includes(x.value));$("#timerCancel").hidden=false;$("#timerFormTitle").textContent=L("Eintrag bearbeiten","Edit entry");scrollTo({top:0,behavior:"smooth"});});
    $$(".timerTest").forEach(b=>b.onclick=async()=>{const old=b.textContent;b.disabled=true;b.textContent=L("Wird gesendet…","Sending…");const out=await api("/api/chattim3r/test",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:b.dataset.id})});b.disabled=false;b.textContent=out.ok?L("Gesendet","Sent"):L("Fehlgeschlagen","Failed");setTimeout(()=>{b.textContent=old},1600);if(!out.ok)alert(out.error||L("Test fehlgeschlagen","Test failed"));});
    $$(".timerDelete").forEach(b=>b.onclick=async()=>{if(!confirm(L("Eintrag wirklich löschen?","Really delete this entry?")))return;const out=await api("/api/chattim3r/delete",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:b.dataset.id})});if(out.ok){entries=out.entries||[];draw();}});};
  $("#timerCancel").onclick=reset;
  $("#timerForm").onsubmit=async ev=>{ev.preventDefault();const platforms=$$('[name="timerPlatform"]:checked').map(x=>x.value);if(!platforms.length){alert(L("Bitte mindestens eine Plattform auswählen.","Please select at least one platform."));return;}const payload={id:editing,minutes:Number($("#timerMinutes").value),text:$("#timerText").value.trim(),platforms};const out=await api("/api/chattim3r",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});if(!out.ok){alert(out.error||L("Speichern fehlgeschlagen","Save failed"));return;}entries=out.entries||[];reset();draw();};
  await load();
}
const SOUND_ALERTS={
  twitch:[["twitch_follow","Follow"],["twitch_join",L("Beitritt","Join")],["twitch_sub","Sub"],["twitch_resub","Resub"],["twitch_subgift","Sub-Geschenk"],["twitch_raid","Raid"],["twitch_cheer","Cheer / Bits"]],
  tiktok:[["tiktok_follow","Follow"],["tiktok_join",L("Beitritt","Join")],["tiktok_like","Like"],["tiktok_gift",L("Geschenk","Gift")],["tiktok_share",L("Teilen","Share")]],
  youtube:[["youtube_superchat","Super Chat"],["youtube_supersticker","Super Sticker"],["youtube_member",L("Mitglied","Member")],["youtube_gift",L("Mitgliedschaftsgeschenk","Membership gift")]],
  kick:[["kick_follow","Follow"],["kick_sub","Sub"],["kick_gift",L("Sub-Geschenk","Sub gift")],["kick_raid","Raid"],["kick_join",L("Beitritt","Join")]]
};
function soundOptions(sounds,value){
  return `<option value="">${L("Stumm","Muted")}</option>`+sounds.map(name=>`<option value="${esc(name)}" ${name===value?"selected":""}>${esc(name)}</option>`).join("");
}
async function audioOutputDevices(){
  if(!navigator.mediaDevices?.enumerateDevices)return [];
  try{return (await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==="audiooutput");}catch(_){return []}
}
function resolveSavedDeviceId(devices,id,label){
  if(!id||id==="__default__"||devices.some(device=>device.deviceId===id))return id||"";
  const wanted=String(label||"").trim().toLocaleLowerCase();
  const match=wanted?devices.find(device=>String(device.label||"").trim().toLocaleLowerCase()===wanted):null;
  return match?.deviceId||id;
}
async function renderSettings(){
  const [all,soundData,devices]=await Promise.all([api("/api/settings"),api("/api/sounds"),audioOutputDevices()]);
  const cfg=all.general?.sound||{}, sounds=Array.isArray(soundData.sounds)?soundData.sounds:[], alerts=cfg.alerts||{};
  const volume=normalizedVolume(cfg.volume),uiCfg=all.ui||{},colorScheme=String(uiCfg.color_scheme||"system"),customColors={...DEFAULT_CUSTOM_COLORS,...(uiCfg.custom_colors||{})};
  applyColorScheme(colorScheme,customColors);
  cfg.output_device=resolveSavedDeviceId(devices,cfg.output_device,cfg.output_device_label);
  cfg.stream_output_device=resolveSavedDeviceId(devices,cfg.stream_output_device,cfg.stream_output_device_label);
  const deviceRows=devices.map((d,i)=>`<option value="${esc(d.deviceId)}">${esc(d.label||`${L("Audiogerät","Audio device")} ${i+1}`)}</option>`).join("");
  const knownDeviceIds=new Set(devices.map(d=>d.deviceId));
  const savedBroadcaster=cfg.output_device&&!knownDeviceIds.has(cfg.output_device)?`<option value="${esc(cfg.output_device)}">${esc(cfg.output_device_label||L("Gespeichertes Broadcaster-Gerät","Saved broadcaster device"))}</option>`:"";
  const savedStream=cfg.stream_output_device&&!['',"__default__"].includes(cfg.stream_output_device)&&!knownDeviceIds.has(cfg.stream_output_device)?`<option value="${esc(cfg.stream_output_device)}">${esc(cfg.stream_output_device_label||L("Gespeichertes Stream-Gerät","Saved stream device"))}</option>`:"";
  const deviceOptions=`<option value="">${L("System-Standardgerät","System default device")}</option>${savedBroadcaster}${deviceRows}`;
  const streamDeviceOptions=`<option value="">${L("Nicht ausgeben","No output")}</option><option value="__default__">${L("System-Standardgerät","System default device")}</option>${savedStream}${deviceRows}`;
  const tabs=[["general",L("Allgemein","General")],...Object.keys(SOUND_ALERTS).map(p=>[p,platformLabel(p)])];
  const groups=tabs.map(([tab,label],index)=>{
    if(tab==="general")return `<div class="soundSettingsGroup ${index===0?"active":""}" data-sound-tab="general"><div class="soundSettingsGrid"><label><div>${L("Broadcaster-Ausgabe (Chat + Alerts)","Broadcaster output (chat + alerts)")}</div><select id="soundDevice">${deviceOptions}</select></label><label><div>${L("Stream-Ausgabe (nur Alerts)","Stream output (alerts only)")}</div><select id="streamSoundDevice">${streamDeviceOptions}</select></label><label><div>${L("Alle eingehenden Chatnachrichten","All incoming chat messages")}</div><select id="chatSound">${soundOptions(sounds,cfg.chat_sound||"")}</select></label><label class="soundVolumeControl"><div>${L("Lautstärke","Volume")} <output id="soundVolumeValue">${volume}%</output></div><input id="soundVolume" type="range" min="0" max="100" step="1" value="${volume}"></label></div><div class="btnLine soundDeviceActions"><button type="button" class="secondary" id="authorizeSoundDevices">${L("Audiogeräte freigeben","Authorize audio devices")}</button><button type="button" class="secondary" id="loadSoundDevices">${L("Geräteliste aktualisieren","Refresh device list")}</button><button type="button" class="secondary" id="openSoundFolder">${L("Soundordner öffnen","Open sound folder")}</button><span class="small" id="soundDeviceHint">${L("Der Broadcaster hört Chat und Alerts. An den Stream werden ausschließlich Alerts ausgegeben.","The broadcaster hears chat and alerts. Only alerts are sent to the stream output.")}</span></div><div class="hint">${L("Sounddateien kommen aus assets/sound. Unterstützt werden MP3, WAV, OGG, M4A, AAC und FLAC.","Sound files are loaded from assets/sound. MP3, WAV, OGG, M4A, AAC and FLAC are supported.")}</div></div>`;
    const pCfg=alerts[tab]||{};
    return `<div class="soundSettingsGroup" data-sound-tab="${tab}"><div class="soundPlatformHead">${platformBadge(tab)}<h3>${label}</h3></div><div class="soundSettingsGrid">${SOUND_ALERTS[tab].map(([key,name])=>`<label><div>${esc(name)}</div><select data-sound-platform="${tab}" data-sound-event="${key}">${soundOptions(sounds,pCfg[key]||"")}</select></label>`).join("")}</div></div>`;
  }).join("");
  const themeOptions=[["system",L("Windows-Systemeinstellung","Windows system setting")],["dark",L("Dunkel","Dark")],["light",L("Hell","Light")],["neon","Neon"],["purple",L("Violett","Purple")],["ocean",L("Ozean","Ocean")],["forest",L("Wald","Forest")],["custom",L("Eigenes Farbschema","Custom color scheme")]];
  const colorField=(key,label)=>`<label><div>${label}</div><input type="color" data-custom-color="${key}" value="${esc(customColors[key])}"></label>`;
  shell("settings",L("Einstellungen","Settings"),L("Allgemeine Einstellungen für das gesamte Tool.","General settings for the entire tool."),`<section class="card pluginSettingsCard"><h3 class="settingsSectionTitle">${L("Sounds","Sounds")}</h3><div class="pluginSettingsTabs">${tabs.map(([key,label],i)=>`<button type="button" class="pluginSettingsTabBtn soundTab ${i===0?"active":""}" data-tab="${key}">${label}</button>`).join("")}</div><form id="soundSettingsForm">${groups}<div class="btnLine"><button type="submit">${L("Speichern","Save")}</button><button type="button" class="secondary" id="testSelectedSound">${L("Ausgewählten Sound testen","Test selected sound")}</button><span class="small" id="soundSettingsResult"></span></div></form></section><section class="card pluginSettingsCard colorSchemeCard"><h3 class="settingsSectionTitle">${L("Farbschema","Color scheme")}</h3><form id="colorSchemeForm"><div class="soundSettingsGrid"><label><div>${L("Farbschema auswählen","Select color scheme")}</div><select id="colorScheme">${themeOptions.map(([value,label])=>`<option value="${value}">${label}</option>`).join("")}</select></label></div><div id="customColorFields" class="customColorFields">${colorField("background",L("Hintergrund","Background"))}${colorField("panel",L("Flächen","Panels"))}${colorField("text",L("Text","Text"))}${colorField("accent",L("Akzentfarbe","Accent color"))}${colorField("secondary",L("Zweitfarbe","Secondary color"))}</div><div class="btnLine"><button type="submit">${L("Farbschema speichern","Save color scheme")}</button><span class="small" id="colorSchemeResult"></span></div></form></section>`);
  $("#soundDevice").value=cfg.output_device||"";
  $("#streamSoundDevice").value=cfg.stream_output_device||"";
  $("#colorScheme").value=COLOR_SCHEMES.includes(colorScheme)?colorScheme:"system";
  const collectCustomColors=()=>Object.fromEntries($$("[data-custom-color]").map(input=>[input.dataset.customColor,input.value]));
  const previewColorScheme=()=>{const scheme=$("#colorScheme").value;$("#customColorFields").hidden=scheme!=="custom";applyColorScheme(scheme,collectCustomColors());};
  $("#colorScheme").onchange=previewColorScheme;
  $$("[data-custom-color]").forEach(input=>input.oninput=previewColorScheme);
  previewColorScheme();
  $("#soundVolume").oninput=()=>{$("#soundVolumeValue").textContent=`${$("#soundVolume").value}%`;};
  $$(".soundTab").forEach(btn=>btn.onclick=()=>{$$(".soundTab").forEach(x=>x.classList.toggle("active",x===btn));$$(".soundSettingsGroup").forEach(x=>x.classList.toggle("active",x.dataset.soundTab===btn.dataset.tab));});
  $$('#soundSettingsForm select:not(#soundDevice)').forEach(select=>select.onchange=()=>{if(select.value&&select.value!=="__off__")playConfiguredSound(select.value,$("#soundDevice")?.value||"");});
  $("#openSoundFolder").onclick=async()=>{const out=await api("/api/sounds/open-folder",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});if(!out.ok)$("#soundDeviceHint").textContent=out.error||L("Soundordner konnte nicht geöffnet werden.","Could not open the sound folder.");};
  $("#loadSoundDevices").onclick=async()=>{
    const button=$("#loadSoundDevices"),hint=$("#soundDeviceHint"),select=$("#soundDevice");button.disabled=true;
    try{
      const streamSelect=$("#streamSoundDevice"),oldStream=streamSelect.value,oldStreamLabel=streamSelect.selectedOptions[0]?.textContent||"";
      const oldBroadcaster=select.value,oldBroadcasterLabel=select.selectedOptions[0]?.textContent||"";
      const found=await audioOutputDevices(),selected=resolveSavedDeviceId(found,oldBroadcaster,oldBroadcasterLabel);
      select.innerHTML=`<option value="">${L("System-Standardgerät","System default device")}</option>`+found.map((d,i)=>`<option value="${esc(d.deviceId)}">${esc(d.label||`${L("Audiogerät","Audio device")} ${i+1}`)}</option>`).join("");
      streamSelect.innerHTML=`<option value="">${L("Nicht ausgeben","No output")}</option><option value="__default__">${L("System-Standardgerät","System default device")}</option>`+found.map((d,i)=>`<option value="${esc(d.deviceId)}">${esc(d.label||`${L("Audiogerät","Audio device")} ${i+1}`)}</option>`).join("");
      select.value=selected;if(select.value!==selected&&selected)select.append(new Option(oldBroadcasterLabel||L("Gespeichertes Broadcaster-Gerät","Saved broadcaster device"),selected,true,true));
      streamSelect.value=oldStream;if(streamSelect.value!==oldStream&&oldStream)streamSelect.append(new Option(oldStreamLabel||L("Gespeichertes Stream-Gerät","Saved stream device"),oldStream,true,true));
      hint.textContent=found.length?L(`${found.length} Audiogerät(e) gefunden.`,`Found ${found.length} audio device(s).`):L("Keine Audiogeräte gefunden.","No audio devices found.");
    }catch(e){hint.textContent=L("Gerätefreigabe wurde abgebrochen oder vom Browser blockiert.","Device access was cancelled or blocked by the browser.");}
    finally{button.disabled=false;}
  };
  $("#authorizeSoundDevices").onclick=async()=>{
    const button=$("#authorizeSoundDevices"),hint=$("#soundDeviceHint"),saved=$("#soundDevice")?.value||"";button.disabled=true;
    try{
      if(typeof navigator.mediaDevices?.selectAudioOutput==="function")await navigator.mediaDevices.selectAudioOutput(saved?{deviceId:saved}:undefined);
      else if(typeof navigator.mediaDevices?.getUserMedia==="function"){const mediaStream=await navigator.mediaDevices.getUserMedia({audio:true});mediaStream.getTracks().forEach(track=>track.stop());}
      await $("#loadSoundDevices").onclick();
      hint.textContent=L("Audiogeräte wurden freigegeben und vollständig neu geladen.","Audio devices were authorized and fully reloaded.");
    }catch(e){hint.textContent=L("Gerätefreigabe wurde abgebrochen oder vom Browser blockiert.","Device access was cancelled or blocked by the browser.");}
    finally{button.disabled=false;}
  };
  $("#testSelectedSound").onclick=async()=>{
    const group=$(".soundSettingsGroup.active"),isChatTest=group?.dataset.soundTab==="general";
    const select=isChatTest?$("#chatSound"):group?.querySelector('[data-sound-event]');
    const name=select?.value;if(!name)return;
    const testVolume=Number($("#soundVolume")?.value??100);
    if(isChatTest)await playConfiguredSound(name,$("#soundDevice")?.value||"",true,true,false,testVolume);
    else await playSoundForAudience(name,true,{output_device:$("#soundDevice")?.value||"",stream_output_device:$("#streamSoundDevice")?.value||"",volume:testVolume},true);
  };
  $("#soundSettingsForm").onsubmit=async ev=>{ev.preventDefault();const broadcaster=$("#soundDevice"),stream=$("#streamSoundDevice");const next={enabled:true,output_device:broadcaster.value,output_device_label:broadcaster.selectedOptions[0]?.textContent||"",stream_output_device:stream.value,stream_output_device_label:stream.selectedOptions[0]?.textContent||"",chat_sound:$("#chatSound").value,volume:Number($("#soundVolume").value),alerts:{}};$$('[data-sound-platform]').forEach(el=>{const p=el.dataset.soundPlatform;next.alerts[p]=next.alerts[p]||{};next.alerts[p][el.dataset.soundEvent]=el.value;});const out=await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({general:{sound:next}})});$("#soundSettingsResult").textContent=out.ok?L("Gespeichert.","Saved."):out.error||L("Fehler beim Speichern.","Could not save.");if(out.ok)soundRuntimeConfig=next;};
  $("#colorSchemeForm").onsubmit=async ev=>{ev.preventDefault();const next={color_scheme:$("#colorScheme").value,custom_colors:collectCustomColors()};const out=await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ui:next})});$("#colorSchemeResult").textContent=out.ok?L("Gespeichert.","Saved."):out.error||L("Fehler beim Speichern.","Could not save.");if(out.ok)applyColorScheme(next.color_scheme,next.custom_colors);};
}
let soundRuntimeConfig=null;
let soundSeen=new Set();
let soundBaselineReady=false;
let soundPollBusy=false;
let visibleChatSoundPollBusy=false;
let incomingSoundQueue=Promise.resolve();
function soundMessageKey(item){return [item.id||"",item.message_id||"",item.platform||"",item.time||"",item.user||"",item.text||"",item.event_type||item.alert_type||item.message_type||""].join("|");}
function enqueueIncomingSound(name,isAlert,cfg){
  const snapshot={...cfg,alerts:{...(cfg.alerts||{})}};
  // A chat notification belongs to the instant its row appears; it must not
  // wait behind an older sound in the alert queue.
  if(!isAlert){playSoundForAudience(name,false,snapshot,false,false);return;}
  incomingSoundQueue=incomingSoundQueue.catch(()=>false).then(()=>playSoundForAudience(name,isAlert,snapshot,false,true));
}
async function playConfiguredSound(name,deviceId="",fallbackToDefault=false,requestPermission=false,waitUntilEnded=false,volume=100){
  if(!name||name==="__off__")return false;
  try{
    const audio=new Audio(`/sound-asset/${encodeURIComponent(name)}`);
    audio.volume=normalizedVolume(volume)/100;
    if(deviceId&&deviceId!=="__default__"&&typeof audio.setSinkId==="function"){
      try{await audio.setSinkId(deviceId);}
      catch(error){
        if(requestPermission&&typeof navigator.mediaDevices?.selectAudioOutput==="function"){
          try{
            const chosen=await navigator.mediaDevices.selectAudioOutput({deviceId});
            await audio.setSinkId(chosen.deviceId);
          }catch(permissionError){console.warn("Audiogerät wurde nicht freigegeben",permissionError);return false;}
        }else{console.warn("Audiogerät ist nicht verfügbar",error);return false;}
      }
    }
    await audio.play();
    if(waitUntilEnded)await new Promise(resolve=>{const done=()=>resolve();audio.addEventListener("ended",done,{once:true});audio.addEventListener("error",done,{once:true});setTimeout(done,30000);});
    return true;
  }catch(e){console.warn("Sound konnte nicht abgespielt werden",e);return false;}
}
async function playSoundForAudience(name,isAlert,cfg,requestPermission=false,waitUntilEnded=false){
  const broadcaster=cfg.output_device||"";
  const volume=normalizedVolume(cfg.volume);
  const broadcasterPlay=playConfiguredSound(name,broadcaster,true,requestPermission,waitUntilEnded,volume);
  if(!isAlert)return broadcasterPlay;
  const stream=cfg.stream_output_device||"";
  const sameDevice=stream==="__default__"?(broadcaster===""||broadcaster==="default"):(stream&&stream===broadcaster);
  const streamPlay=stream&&!sameDevice?playConfiguredSound(name,stream,false,requestPermission,waitUntilEnded,volume):Promise.resolve(true);
  const [played]=await Promise.all([broadcasterPlay,streamPlay]);
  return played;
}
function configuredSoundForMessage(item,cfg){
  const platform=String(item.platform||"").toLowerCase();
  if(!Object.prototype.hasOwnProperty.call(SOUND_ALERTS,platform))return "";
  const type=String(item.message_type||item.type||"chat").toLowerCase();
  if(["chat","message","comment"].includes(type))return cfg.chat_sound||"";
  const raw=String(item.event_type||item.alert_type||item.message_type||item.type||"").toLowerCase();
  const platformCfg=cfg.alerts?.[platform]||{};
  const prefixed=raw.startsWith(platform+"_")?raw:`${platform}_${raw}`;
  for(const key of [raw,prefixed]){if(Object.prototype.hasOwnProperty.call(platformCfg,key))return platformCfg[key]||"";}
  return "";
}
async function pollIncomingSounds(){
  if(soundPollBusy)return;
  soundPollBusy=true;
  try{
    if(!soundRuntimeConfig){
      const all=await api("/api/settings");soundRuntimeConfig=all.general?.sound||{};
      applyColorScheme(all.ui?.color_scheme||"system",all.ui?.custom_colors||null);
      const devices=await audioOutputDevices();
      soundRuntimeConfig.output_device=resolveSavedDeviceId(devices,soundRuntimeConfig.output_device,soundRuntimeConfig.output_device_label);
      soundRuntimeConfig.stream_output_device=resolveSavedDeviceId(devices,soundRuntimeConfig.stream_output_device,soundRuntimeConfig.stream_output_device_label);
    }
    const out=await api("/api/messages");
    const messages=Array.isArray(out.messages)?out.messages:[];
    if(!soundBaselineReady){messages.forEach(item=>soundSeen.add(soundMessageKey(item)));soundBaselineReady=true;return;}
    for(const item of messages){
      const key=soundMessageKey(item);if(soundSeen.has(key))continue;soundSeen.add(key);
      const type=String(item.message_type||item.type||"chat").toLowerCase();
      // Chat audio is triggered exclusively by the native desktop window once
      // the new row is rendered. This poller remains responsible for alerts.
      if(["chat","message","comment"].includes(type))continue;
      const name=configuredSoundForMessage(item,soundRuntimeConfig);
      const isAlert=!["chat","message","comment"].includes(type);
      if(name)enqueueIncomingSound(name,isAlert,soundRuntimeConfig);
    }
    if(soundSeen.size>600)soundSeen=new Set(messages.map(soundMessageKey));
  }catch(_){}finally{soundPollBusy=false;}
}
async function pollVisibleChatSounds(){
  if(visibleChatSoundPollBusy)return;
  visibleChatSoundPollBusy=true;
  try{
    const out=await api("/api/desktop-chat/sound-events");
    const events=Array.isArray(out.events)?out.events:[];
    if(!events.length)return;
    if(!soundRuntimeConfig){
      const all=await api("/api/settings");soundRuntimeConfig=all.general?.sound||{};
      const devices=await audioOutputDevices();
      soundRuntimeConfig.output_device=resolveSavedDeviceId(devices,soundRuntimeConfig.output_device,soundRuntimeConfig.output_device_label);
    }
    for(const item of events){
      const name=configuredSoundForMessage(item,soundRuntimeConfig);
      if(name)enqueueIncomingSound(name,false,soundRuntimeConfig);
    }
  }catch(_){}finally{visibleChatSoundPollBusy=false;}
}
async function bootPage(){
  try{
    await (({dashboard:renderDashboard,platforms:renderPlatforms,chat:renderChat,obs_meld:renderObsMeld,spotify:renderSpotify,easyslider:renderEasyslider,endstream:renderEndstream,overlays:renderOverlays,tutorials:renderTutorials,plugins:renderPlugins,games:renderPlugins,settings:renderSettings,chattim3r:renderChattim3r,commands:()=>renderDedicatedPlugin("commands","commands",L("Eigene Chat-Commands, Antworten und OBS/Meld-Aktionen verwalten.","Manage custom chat commands, replies and OBS/Meld actions.")),modalot:()=>renderDedicatedPlugin("modalot","Modalot",L("Moderation und Regeln zentral verwalten.","Manage moderation and rules centrally.")),info3ditor:()=>renderDedicatedPlugin("info3ditor","Info3ditor",L("Streaminformationen und Vorlagen verwalten.","Manage stream information and presets.")),gam3pick3r:()=>renderDedicatedPlugin("gam3pick3r","gam3pick3r",L("Spielauswahl, Voting und Picker verwalten.","Manage game selection, voting and picker.")),w3brows3r:()=>renderDedicatedPlugin("w3brows3r","w3bbrows3r",L("Frei gestaltbare Browserquellen für OBS und Meld mit Plattform-Ereignissen.","Fully customizable browser sources for OBS and Meld with platform events.")),dev:renderDev}[page]||renderDashboard)());
  }catch(e){
    try{
      await api("/api/client-error",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({level:"error",message:String(e&&e.stack||e)})});
    }catch(_){}
    shell(page,"Fehler","Die Oberfläche läuft weiter; Details stehen im DEV-Log.",`<section class="card"><div class="warnBox">${esc(String(e&&e.message||e||"Unbekannter Fehler"))}</div><div class="btnLine"><button onclick="location.reload()">Neu laden</button><a class="btn secondary" href="/dev">DEV-Log</a></div></section>`);
  }finally{
    if(page==="dashboard"){
      await finishStartupSplash();
      try{await api("/api/ui-ready",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}",timeoutMs:2000});}catch(_){ }
    }
  }
}
bootPage();
pollIncomingSounds();
pollVisibleChatSounds();
setInterval(pollIncomingSounds,1000);
setInterval(pollVisibleChatSounds,100);
setInterval(()=>{
  if(page==="dashboard"||page==="chat") refreshMessages().catch(()=>{});
  if(page==="dashboard"||page==="spotify") refreshNowPlaying().catch(()=>{});
  if(page==="dashboard") refreshDashboardPluginStatuses().catch(()=>{});
},2500);


// Main-UI heartbeat: dient nur noch zur Erkennung/Reparatur der Oberfläche.
// Der lokale Server darf davon niemals beendet werden. Es wird auch kein neuer
// Browser-Tab geöffnet: Reload passiert ausschließlich im bereits vorhandenen Tab.
let webbasedHeartbeatBusy = false;
let webbasedHeartbeatMisses = 0;
let webbasedLastReloadNonce = String(sessionStorage.getItem('webbasedLastReloadNonce') || '');
function webbasedReloadSameTab(nonce){
  const n = String(nonce || Date.now());
  if(webbasedLastReloadNonce === n) return;
  webbasedLastReloadNonce = n;
  try{ sessionStorage.setItem('webbasedLastReloadNonce', n); }catch(_){}
  const url = new URL(location.href);
  url.searchParams.set('reload', n);
  setTimeout(()=>{ location.replace(url.toString()); }, 250);
}
async function webbasedUiHeartbeat(){
  if(webbasedHeartbeatBusy) return;
  webbasedHeartbeatBusy = true;
  try{
    const r = await fetch('/api/ui-heartbeat',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',cache:'no-store'});
    if(!r.ok) throw new Error('heartbeat '+r.status);
    const data = await r.json().catch(()=>({}));
    webbasedHeartbeatMisses = 0;
    if(data && data.navigate && data.navigate_path){
      const target = String(data.navigate_path || "/");
      const here = gcaHere();
      if(here !== target) location.href = gcaUrl(target);
      return;
    }
    if(data && data.reload){
      webbasedReloadSameTab(data.reload_nonce);
      return;
    }
  }catch(_){
    webbasedHeartbeatMisses++;
    if(webbasedHeartbeatMisses >= 2){
      webbasedReloadSameTab('miss-'+Date.now());
    }
  }finally{
    webbasedHeartbeatBusy = false;
  }
}
webbasedUiHeartbeat();
setInterval(webbasedUiHeartbeat, 2500);
window.addEventListener('focus', webbasedUiHeartbeat);
document.addEventListener('visibilitychange', ()=>{ if(!document.hidden) webbasedUiHeartbeat(); });

/* =====================================================================
   [server] Cyber-UI Extras (2026-12-01)
   Navigations-Icons, Schnellsuche (Strg+K oder /), Licht unter der Maus
   auf Karten, weicher Seitenwechsel. Reine Bedienhilfen, keine Datenlogik.
   ===================================================================== */
function navIconSvg(id){
  const p={
    dashboard:'<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    platforms:'<circle cx="12" cy="12" r="2"/><path d="M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4M19 5a10 10 0 0 1 0 14M5 19A10 10 0 0 1 5 5"/>',
    chat:'<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20.5l1.4-4.9A8 8 0 1 1 21 12z"/><path d="M8.5 11h7M8.5 14h4"/>',
    obs_meld:'<rect x="2.5" y="6" width="13" height="12" rx="2"/><path d="m15.5 10.5 6-3.5v10l-6-3.5"/>',
    w3brows3r:'<rect x="2.5" y="3.5" width="19" height="17" rx="2"/><path d="M2.5 8h19"/><circle cx="5.5" cy="5.8" r=".6"/><circle cx="8" cy="5.8" r=".6"/><rect x="6" y="11" width="6" height="6" rx="1"/><path d="M14.5 12h4M14.5 15h3"/>',
    info3ditor:'<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
    gam3pick3r:'<path d="M6 8h12a4 4 0 0 1 4 4v1.5a3.5 3.5 0 0 1-6.3 2.1L14.5 14h-5l-1.2 1.6A3.5 3.5 0 0 1 2 13.5V12a4 4 0 0 1 4-4z"/><path d="M7 11v3M5.5 12.5h3"/><circle cx="16" cy="11.5" r=".6"/><circle cx="18" cy="13" r=".6"/>',
    chattim3r:'<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9.5 2.5h5"/>',
    commands:'<rect x="2.5" y="4" width="19" height="16" rx="2"/><path d="m7 9 3 3-3 3M12.5 15H17"/>',
    games:'<circle cx="10" cy="14.5" r="6.5"/><path d="m14.5 10 2-2M16 7.5c1-2.5 3-2.5 4-1M20 3v.5M22 7h-.5M22.3 3.6l-.6.5"/>',
    plugins:'<path d="M9 3v4M15 3v4"/><path d="M6 7h12v4a6 6 0 0 1-12 0z"/><path d="M12 17v4"/>',
    modalot:'<path d="M12 2.5 4 6v6c0 4.6 3.4 8.4 8 9.5 4.6-1.1 8-4.9 8-9.5V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    easyslider:'<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    endstream:'<path d="M12 3v8"/><path d="M6.3 6.8a8 8 0 1 0 11.4 0"/>',
    settings:'<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    tutorials:'<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H20v3H6.5"/>',
    dev:'<path d="m8 7-5 5 5 5M16 7l5 5-5 5M13.5 4l-3 16"/>',
    account:'<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    overlays:'<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    language:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    search:'<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    _:'<circle cx="12" cy="12" r="3"/>'
  };
  return `<svg class="navIco" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${p[id]||p._}</svg>`;
}
function cyberGo(href){
  const content=document.querySelector(".content");
  const calm=window.matchMedia&&window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if(content&&!calm){content.classList.add("pageLeaving");setTimeout(()=>{location.href=href;},140);}
  else location.href=href;
}
function cyberPaletteItems(){
  const items=$$(".nav a").map(a=>({label:(a.querySelector(".navText")||a).textContent.trim(),href:a.href,icon:a.dataset.nav||"_",hint:a.classList.contains("active")?L("aktuelle Seite","current page"):""}));
  const fix=u=>window.__gcaFix?window.__gcaFix(u):u;
  items.push({label:L("Overlay-/Browserquellen-URLs","Overlay / browser source URLs"),href:new URL(fix("/overlays"),location.href).href,icon:"overlays",hint:""});
  const account=$(".accountBtn");
  if(account) items.push({label:L("Konto & Passwort","Account & password"),href:account.href,icon:"account",hint:""});
  const lang=$("#appLanguage");
  if(lang) items.push({label:window.APP_LANGUAGE==="en"?"Sprache: Deutsch":"Language: English",action:()=>{lang.value=window.APP_LANGUAGE==="en"?"de":"en";lang.dispatchEvent(new Event("change"));},icon:"language",hint:""});
  return items;
}
function cyberPaletteScore(label,q){
  const s=label.toLocaleLowerCase(),t=q.toLocaleLowerCase().trim();
  if(!t)return 1;
  if(s.startsWith(t))return 100-s.length;
  const i=s.indexOf(t);if(i>=0)return 60-i;
  let pos=0;for(const ch of t){pos=s.indexOf(ch,pos);if(pos<0)return 0;pos++;}
  return 10;
}
function cyberPaletteOpen(){
  let box=document.getElementById("cmdPalette");
  if(!box){
    box=document.createElement("div");box.id="cmdPalette";box.className="cmdPalette";box.hidden=true;
    box.innerHTML=`<div class="cmdBackdrop" data-cmd-close></div><div class="cmdDialog" role="dialog" aria-modal="true" aria-label="${L("Schnellsuche","Quick search")}"><div class="cmdInputRow">${navIconSvg("search")}<input id="cmdInput" type="text" autocomplete="off" spellcheck="false" placeholder="${L("Wohin? Seite oder Funktion tippen …","Where to? Type a page or action …")}"><kbd>Esc</kbd></div><div class="cmdList" id="cmdList" role="listbox"></div><div class="cmdFoot"><span><kbd>↑</kbd><kbd>↓</kbd> ${L("auswählen","select")}</span><span><kbd>Enter</kbd> ${L("öffnen","open")}</span><span><kbd>Ctrl K</kbd> / <kbd>/</kbd> ${L("jederzeit öffnen","open anytime")}</span></div></div>`;
    document.body.appendChild(box);
    box.querySelectorAll("[data-cmd-close]").forEach(el=>el.addEventListener("click",cyberPaletteClose));
  }
  const input=box.querySelector("#cmdInput"),list=box.querySelector("#cmdList");
  const all=cyberPaletteItems();
  let shown=[],sel=0;
  const run=item=>{if(!item)return;cyberPaletteClose();if(item.action)item.action();else cyberGo(item.href);};
  const draw=()=>{
    shown=all.map(it=>({it,sc:cyberPaletteScore(it.label,input.value)})).filter(x=>x.sc>0).sort((a,b)=>b.sc-a.sc).map(x=>x.it);
    if(sel>=shown.length)sel=Math.max(0,shown.length-1);
    list.innerHTML=shown.length?shown.map((it,i)=>`<button type="button" class="cmdItem${i===sel?" sel":""}" data-i="${i}" role="option">${navIconSvg(it.icon)}<span>${esc(it.label)}</span>${it.hint?`<small>${esc(it.hint)}</small>`:""}</button>`).join(""):`<div class="cmdEmpty">${L("Nichts gefunden","Nothing found")}</div>`;
    list.querySelectorAll(".cmdItem").forEach(b=>{b.onclick=()=>run(shown[+b.dataset.i]);b.onmousemove=()=>{if(sel!==+b.dataset.i){sel=+b.dataset.i;mark();}};});
  };
  const mark=()=>list.querySelectorAll(".cmdItem").forEach((b,i)=>{b.classList.toggle("sel",i===sel);if(i===sel)b.scrollIntoView({block:"nearest"});});
  input.value="";sel=0;draw();
  input.oninput=()=>{sel=0;draw();};
  input.onkeydown=e=>{
    if(e.key==="ArrowDown"){e.preventDefault();sel=Math.min(shown.length-1,sel+1);mark();}
    else if(e.key==="ArrowUp"){e.preventDefault();sel=Math.max(0,sel-1);mark();}
    else if(e.key==="Enter"){e.preventDefault();run(shown[sel]);}
    else if(e.key==="Escape"){e.preventDefault();cyberPaletteClose();}
  };
  box.hidden=false;document.body.classList.add("modalOpen");
  requestAnimationFrame(()=>{box.classList.add("open");input.focus();});
}
function cyberPaletteClose(){
  const box=document.getElementById("cmdPalette");
  if(!box||box.hidden)return;
  box.classList.remove("open");document.body.classList.remove("modalOpen");
  setTimeout(()=>{box.hidden=true;},160);
}
function sideStatusRender(platforms){
  const box=$("#sideStatus");
  if(!box||!platforms)return;
  const list=["twitch","tiktok","youtube","kick","spotify","obs"];
  // [server] Nur aktive Plattformen zeigen: gruen = verbunden, rot = nicht verbunden, live = gruen + roter Pulsrahmen.
  const html=list.filter(p=>platforms[p]&&platforms[p].enabled).map(p=>{
    const cfg=platforms[p]||{};
    const state=cfg.status!=="verbunden"?"bad":cfg.live_state==="Live"?"on live":"on";
    const title=`${platformLabel(p)}: ${cfg.live_state==="Live"?"LIVE · ":""}${localizedPlatformStatus(cfg,false)}`;
    return `<a class="sideLamp ${state}" href="/plattformen" title="${esc(title)}" aria-label="${esc(title)}"><img src="/platform-icon/${p}" alt=""><i></i></a>`;
  }).join("");
  if(box.dataset.renderedStatus!==html){ box.innerHTML=html; box.dataset.renderedStatus=html; }
}
async function sideStatusPoll(){
  if(document.hidden||!$("#sideStatus"))return;
  try{const s=await api("/api/status");if(s&&s.platforms){window.__sideStatusData=s.platforms;sideStatusRender(s.platforms);}}catch(_){}
}
function hudClockTick(){
  const el=$("#hudClock");if(!el)return;
  const d=new Date(),z=n=>String(n).padStart(2,"0");
  el.innerHTML=`<b>${z(d.getHours())}<em>:</em>${z(d.getMinutes())}</b><small>${z(d.getSeconds())}</small>`;
}
function cyberUiInit(){
  const btn=$("#cmdOpen");if(btn)btn.onclick=cyberPaletteOpen;
  hudClockTick();
  if(window.__sideStatusData)sideStatusRender(window.__sideStatusData);
  if(window.__cyberUiReady)return;
  window.__cyberUiReady=true;
  sideStatusPoll();
  setInterval(sideStatusPoll,15000);
  setInterval(hudClockTick,1000);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)sideStatusPoll();});
  document.addEventListener("keydown",e=>{
    const tag=(e.target&&e.target.tagName)||"";
    const typing=/^(INPUT|TEXTAREA|SELECT)$/.test(tag)||(e.target&&e.target.isContentEditable);
    if(((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==="k")||(e.key==="/"&&!typing&&!e.ctrlKey&&!e.metaKey&&!e.altKey)){
      if(!$(".nav"))return;
      e.preventDefault();
      const box=document.getElementById("cmdPalette");
      if(box&&!box.hidden)cyberPaletteClose();else cyberPaletteOpen();
    }
  });
  document.addEventListener("click",e=>{
    const a=e.target.closest&&e.target.closest(".nav a");
    if(!a||e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey||a.target==="_blank")return;
    e.preventDefault();cyberGo(a.href);
  });
  let raf=0,last=null;
  document.addEventListener("pointermove",e=>{
    last=e;if(raf)return;
    raf=requestAnimationFrame(()=>{
      raf=0;const card=last.target&&last.target.closest?last.target.closest(".card"):null;
      if(!card)return;
      const r=card.getBoundingClientRect();
      card.style.setProperty("--mx",`${last.clientX-r.left}px`);
      card.style.setProperty("--my",`${last.clientY-r.top}px`);
    });
  },{passive:true});
  window.addEventListener("pageshow",ev=>{if(ev.persisted){const c=$(".content");if(c)c.classList.remove("pageLeaving");}});
}
