"""Fernansicht eines Browsers auf dem Server (z. B. TikTok-Login) im Dashboard.

Der Server-Chrome laeuft im virtuellen Bildschirm (xvfb) mit DevTools-Port auf 127.0.0.1.
Das Dashboard holt Bilder (Page.captureScreenshot) und schickt Klicks/Tasten/Text
(Input.dispatch*) zurueck. So kann man sich z. B. per QR-Code bei TikTok anmelden.
"""
from __future__ import annotations

import base64
import json
import threading
import urllib.request
from typing import Any

_lock = threading.Lock()
_active: dict[int, str] = {}  # Port -> targetId des aktuellen Login-Tabs


def _targets(port: int) -> list[dict[str, Any]]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/json", timeout=1.5) as res:
            data = json.loads(res.read().decode("utf-8"))
            return data if isinstance(data, list) else []
    except Exception:
        return []


def _page(port: int) -> dict[str, Any] | None:
    pages = [t for t in _targets(port) if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    if not pages:
        return None
    active = [t for t in pages if t.get("id") == _active.get(port)]
    if active:
        # Anmelde-Popups (Apple/Google/Facebook) dieses Tabs zuerst zeigen, danach wieder den Tab.
        popup = _popup_of(port, active[0]["id"], pages)
        return popup or active[0]
    login = [t for t in pages if "tiktok.com" in str(t.get("url") or "") and "/live" not in str(t.get("url") or "")]
    if login:
        _active[int(port)] = login[0]["id"]  # ab jetzt diesem Tab (und seinen Popups) folgen
        return _popup_of(port, login[0]["id"], pages) or login[0]
    tiktok = [t for t in pages if "tiktok.com" in str(t.get("url") or "")]
    return (tiktok or pages)[0]


def _popup_of(port: int, opener_id: str, pages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Neuestes offenes Popup, das vom Login-Tab geoeffnet wurde (z. B. Apple-/Google-Anmeldung)."""
    try:
        infos = _cdp(_browser_ws(port), [("Target.getTargets", {})], timeout=3)[0].get("targetInfos") or []
    except Exception:
        return None
    children = {i.get("targetId") for i in infos if i.get("type") == "page" and i.get("openerId") == opener_id}
    popups = [t for t in pages if t.get("id") in children]
    return popups[0] if popups else None


def _browser_ws(port: int) -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/json/version", timeout=1.5) as res:
        return str(json.loads(res.read().decode("utf-8")).get("webSocketDebuggerUrl") or "")


def fresh_login_tab(port: int, url: str = "https://www.tiktok.com/login") -> bool:
    """Neuen Login-Tab oeffnen und alte Login-Tabs schliessen (haengende Tabs nehmen keine Eingaben an)."""
    ws = _browser_ws(port)
    if not ws:
        return False
    old = [t["id"] for t in _targets(port) if t.get("type") == "page" and "tiktok.com" in str(t.get("url") or "") and "/live" not in str(t.get("url") or "")]
    with _lock:
        new_id = _cdp(ws, [("Target.createTarget", {"url": url})])[0].get("targetId")
        for tid in old:
            try:
                _cdp(ws, [("Target.closeTarget", {"targetId": tid})], timeout=3)
            except Exception:
                pass
    if new_id:
        _active[int(port)] = new_id
    return bool(new_id)


def _cdp(ws_url: str, calls: list[tuple[str, dict]], timeout: float = 6.0) -> list[dict]:
    from websockets.sync.client import connect

    results: list[dict] = []
    with connect(ws_url, open_timeout=4, close_timeout=1, max_size=None, origin=None) as ws:
        for i, (method, params) in enumerate(calls, start=1):
            ws.send(json.dumps({"id": i, "method": method, "params": params}))
            while True:
                msg = json.loads(ws.recv(timeout=timeout))
                if msg.get("id") == i:
                    results.append(msg.get("result") or {"error": msg.get("error")})
                    break
    return results


def available(port: int) -> bool:
    return _page(port) is not None


def frame(port: int, quality: int = 55) -> tuple[bytes, dict[str, Any]] | None:
    """JPEG-Bild der Seite und Viewport-Groesse (CSS-Pixel) fuer die Klick-Umrechnung."""
    page = _page(port)
    if not page:
        return None
    with _lock:
        shot, metrics = _cdp(page["webSocketDebuggerUrl"], [
            ("Page.captureScreenshot", {"format": "jpeg", "quality": int(quality), "optimizeForSpeed": True}),
            ("Page.getLayoutMetrics", {}),
        ])
    data = base64.b64decode(shot.get("data") or b"")
    vp = metrics.get("cssLayoutViewport") or metrics.get("layoutViewport") or {}
    return data, {"width": vp.get("clientWidth"), "height": vp.get("clientHeight"), "url": page.get("url", ""), "title": page.get("title", "")}


# ---- Echte Eingaben im virtuellen Bildschirm (X11/XTEST) ------------------
# TikTok verwirft auf der Identitaetspruefung per DevTools erzeugte Eingaben. Echte
# Bildschirm-Eingaben ueber XTEST sind davon nicht zu unterscheiden.
_X_KEYS = {"Enter": "Return", "Backspace": "BackSpace", "Tab": "Tab", "Escape": "Escape", "ArrowLeft": "Left",
           "ArrowUp": "Up", "ArrowRight": "Right", "ArrowDown": "Down", "Delete": "Delete", "Home": "Home", "End": "End"}
_x_disp = None


def _x():
    """X-Display des virtuellen Bildschirms (DISPLAY/XAUTHORITY kommen von xvfb-run) oder None."""
    global _x_disp
    if _x_disp is not None:
        return _x_disp
    import os
    if not os.environ.get("DISPLAY"):
        return None
    try:
        from Xlib import display
        d = display.Display()
        if not d.has_extension("XTEST"):
            return None
        _x_disp = d
    except Exception:
        _x_disp = None
    return _x_disp


_origin_cache: dict[str, tuple[float, float, float]] = {}


def _origin_cached(ws_url: str) -> tuple[float, float]:
    import time as _t
    hit = _origin_cache.get(ws_url)
    if hit and _t.time() - hit[2] < 3.0:
        return hit[0], hit[1]
    ox, oy = _screen_origin(ws_url)
    _origin_cache[ws_url] = (ox, oy, _t.time())
    return ox, oy


def _screen_origin(ws_url: str) -> tuple[float, float]:
    """Bildschirmposition der linken oberen Ecke des Seiteninhalts."""
    expr = "JSON.stringify({sx:screenX,sy:screenY,ow:outerWidth,oh:outerHeight,iw:innerWidth,ih:innerHeight})"
    m = json.loads(_cdp(ws_url, [("Runtime.evaluate", {"expression": expr, "returnByValue": True})])[0]["result"]["value"])
    return m["sx"] + (m["ow"] - m["iw"]) / 2.0, m["sy"] + (m["oh"] - m["ih"])


def _browser_pid(port: int) -> int:
    """Hauptprozess des Chrome mit diesem DevTools-Port (nicht die Renderer-Kindprozesse)."""
    import os
    needle = f"--remote-debugging-port={int(port)}".encode()
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            cmd = open(f"/proc/{entry}/cmdline", "rb").read()
        except OSError:
            continue
        if needle in cmd and b"--type=" not in cmd:
            return int(entry)
    return 0


def _x_raise(d, port: int) -> bool:
    """Browserfenster dieses Ports nach oben holen (mehrere Konten teilen sich den Bildschirm)."""
    from Xlib import X
    pid = _browser_pid(port)
    if not pid:
        return False
    atom = d.intern_atom("_NET_WM_PID")
    raised = False
    for w in d.screen().root.query_tree().children:
        try:
            if w.get_attributes().map_state != X.IsViewable:
                continue
            prop = w.get_full_property(atom, 0)
            if prop and int(prop.value[0]) == pid:
                w.configure(stack_mode=X.Above)
                d.set_input_focus(w, X.RevertToParent, X.CurrentTime)
                raised = True
        except Exception:
            continue
    d.sync()
    return raised


_pointer = [0.0, 0.0]


def _x_move(d, x: float, y: float, steps: int = 1, delay: float = 0.0) -> None:
    """Zeiger in mehreren Schritten bewegen (Seiten mit Bot-Schutz verlangen eine Bewegungsspur)."""
    import time as _t
    from Xlib import X
    from Xlib.ext import xtest
    sx, sy = _pointer
    steps = max(1, steps)
    for i in range(1, steps + 1):
        f = i / steps
        f = f * f * (3 - 2 * f)  # weich beschleunigen/abbremsen
        xtest.fake_input(d, X.MotionNotify, x=int(sx + (x - sx) * f), y=int(sy + (y - sy) * f))
        d.sync()
        if delay:
            _t.sleep(delay)
    _pointer[0], _pointer[1] = float(x), float(y)


def _x_click(d, x: int, y: int, button: int = 1) -> None:
    import time as _t
    from Xlib import X
    from Xlib.ext import xtest
    if button == 1:
        _x_move(d, x, y, steps=10, delay=0.012)
        _t.sleep(0.06)
    else:
        _x_move(d, x, y)
    xtest.fake_input(d, X.ButtonPress, button)
    d.sync()
    _t.sleep(0.08 if button == 1 else 0.01)
    xtest.fake_input(d, X.ButtonRelease, button)
    d.sync()


def _x_key(d, keysym_name: str) -> bool:
    from Xlib import X, XK
    from Xlib.ext import xtest
    keysym = XK.string_to_keysym(keysym_name)
    if not keysym:
        return False
    codes = list(d.keysym_to_keycodes(keysym))
    if not codes:
        return False
    code, index = codes[0]
    shift = d.keysym_to_keycode(XK.string_to_keysym("Shift_L"))
    if index % 2 == 1:
        xtest.fake_input(d, X.KeyPress, shift)
    xtest.fake_input(d, X.KeyPress, code)
    xtest.fake_input(d, X.KeyRelease, code)
    if index % 2 == 1:
        xtest.fake_input(d, X.KeyRelease, shift)
    d.sync()
    return True


_CHAR_KEYSYMS = {" ": "space", "@": "at", ".": "period", "-": "minus", "_": "underscore", "+": "plus", "!": "exclam",
                 "?": "question", ",": "comma", ":": "colon", ";": "semicolon", "#": "numbersign", "$": "dollar",
                 "%": "percent", "&": "ampersand", "*": "asterisk", "(": "parenleft", ")": "parenright", "/": "slash",
                 "=": "equal", "'": "apostrophe", '"': "quotedbl", "<": "less", ">": "greater", "[": "bracketleft",
                 "]": "bracketright", "{": "braceleft", "}": "braceright", "\\": "backslash", "|": "bar", "~": "asciitilde",
                 "^": "asciicircum", "`": "grave"}


def _x_type(d, text: str) -> str:
    """Tippt ASCII per echter Tastatur; gibt nicht tippbare Zeichen zurueck."""
    rest = []
    for ch in text:
        name = ch if (ch.isascii() and ch.isalnum()) else _CHAR_KEYSYMS.get(ch, "")
        if not name or not _x_key(d, name):
            rest.append(ch)
    return "".join(rest)


_KEYS = {
    "Enter": ("Enter", 13), "Backspace": ("Backspace", 8), "Tab": ("Tab", 9), "Escape": ("Escape", 27),
    "ArrowLeft": ("ArrowLeft", 37), "ArrowUp": ("ArrowUp", 38), "ArrowRight": ("ArrowRight", 39),
    "ArrowDown": ("ArrowDown", 40), "Delete": ("Delete", 46), "Home": ("Home", 36), "End": ("End", 35),
}


def send_input(port: int, event: dict[str, Any]) -> dict[str, Any]:
    page = _page(port)
    if not page:
        return {"ok": False, "error": "Kein Browserfenster offen"}
    kind = str(event.get("type") or "")
    d = _x() if kind in ("click", "scroll", "text", "key", "move") else None
    if d is not None:
        try:
            with _lock:
                ws = page["webSocketDebuggerUrl"]
                _x_raise(d, port)
                if kind == "move":
                    ox, oy = _origin_cached(ws)
                    _x_move(d, ox + float(event.get("x") or 0), oy + float(event.get("y") or 0), steps=3, delay=0.005)
                    return {"ok": True, "via": "x11"}
                if kind in ("click", "scroll"):
                    ox, oy = _origin_cached(ws)
                    sx, sy = ox + float(event.get("x") or 0), oy + float(event.get("y") or 0)
                    if kind == "click":
                        _x_click(d, sx, sy, 1)
                    else:
                        delta = float(event.get("deltaY") or 0)
                        from Xlib import X
                        from Xlib.ext import xtest
                        xtest.fake_input(d, X.MotionNotify, x=int(sx), y=int(sy))
                        for _ in range(max(1, min(10, int(abs(delta) / 100) or 1))):
                            _x_click(d, sx, sy, 5 if delta > 0 else 4)
                    return {"ok": True, "via": "x11"}
                if kind == "key":
                    name = _X_KEYS.get(str(event.get("key") or ""))
                    if name and _x_key(d, name):
                        return {"ok": True, "via": "x11"}
                if kind == "text":
                    rest = _x_type(d, str(event.get("text") or "")[:2000])
                    if not rest:
                        return {"ok": True, "via": "x11"}
                    event = {"type": "text", "text": rest}  # Sonderzeichen (z. B. Umlaute) ueber DevTools
        except Exception:
            pass  # Rueckfall auf DevTools-Eingabe
    calls: list[tuple[str, dict]] = []
    if kind == "click":
        x, y = float(event.get("x") or 0), float(event.get("y") or 0)
        calls = [
            ("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y}),
            ("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1}),
            ("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1}),
        ]
    elif kind == "scroll":
        calls = [("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": float(event.get("x") or 10), "y": float(event.get("y") or 10),
                                                 "deltaX": 0, "deltaY": float(event.get("deltaY") or 0)})]
    elif kind == "text":
        text = str(event.get("text") or "")[:2000]
        if text:
            calls = [("Input.insertText", {"text": text})]
    elif kind == "key":
        key = str(event.get("key") or "")
        if key not in _KEYS:
            return {"ok": False, "error": "Taste nicht unterstuetzt"}
        name, code = _KEYS[key]
        base = {"key": name, "code": name, "windowsVirtualKeyCode": code, "nativeVirtualKeyCode": code}
        down = dict(base, type="keyDown")
        if name == "Enter":
            down["text"] = "\r"
        calls = [("Input.dispatchKeyEvent", down), ("Input.dispatchKeyEvent", dict(base, type="keyUp"))]
    elif kind == "navigate":
        url = str(event.get("url") or "")
        if not url.startswith("https://"):
            return {"ok": False, "error": "Nur https-Adressen"}
        calls = [("Page.navigate", {"url": url})]
    elif kind == "back":
        calls = [("Runtime.evaluate", {"expression": "history.back()"})]
    elif kind == "reload":
        calls = [("Page.reload", {})]
    elif kind == "move":
        return {"ok": True, "via": "none"}
    elif kind == "fresh":
        return {"ok": fresh_login_tab(port)}
    else:
        return {"ok": False, "error": "Unbekannte Aktion"}
    if calls:
        with _lock:
            _cdp(page["webSocketDebuggerUrl"], calls)
    return {"ok": True}


def close_browser(port: int) -> bool:
    """Ganzen Browser ueber DevTools beenden (Linux-Ersatz fuer das Fensterschliessen unter Windows)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/json/version", timeout=1.5) as res:
            ws = json.loads(res.read().decode("utf-8")).get("webSocketDebuggerUrl")
        if ws:
            _cdp(ws, [("Browser.close", {})], timeout=3)
            return True
    except Exception:
        pass
    return False


PAGE_HTML = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TikTok</title><link rel="icon" href="/static/img/app.ico"><!-- eigene Uebersetzung, ohne i18n.js -->
<style>
:root{--bg:#0f1115;--card:#181b22;--fg:#e8eaf0;--muted:#9aa3b2;--accent:#8b5cf6;--ok:#4ade80;--err:#f87171;--line:#2a2f3a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,Segoe UI,Roboto,sans-serif;padding:12px 16px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px}
h1{font-size:18px;margin:0 12px 0 0}button{background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:7px 12px;font:inherit;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
#status{margin-left:auto;color:var(--muted)}#status.ok{color:var(--ok);font-weight:700}#status.err{color:var(--err)}
.hint{color:var(--muted);margin:0 0 10px}
.screen{position:relative;max-width:1000px;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:#000;outline:none}
.screen:focus{border-color:var(--accent)}
#img{display:block;width:100%;height:auto;cursor:pointer;user-select:none;-webkit-user-drag:none}
.type{display:flex;gap:8px;margin-top:10px;max-width:1000px}.type input{flex:1;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:transparent;color:inherit;font:inherit}
</style></head><body>
<div class="bar"><h1 id="h"></h1>
<button id="qr" class="primary"></button><button id="back"></button><button id="reload"></button><button id="fresh"></button>
<span id="status"></span></div>
<p class="hint" id="hint"></p>
<div class="screen" id="screen" tabindex="0"><img id="img" alt=""></div>
<div class="type"><input id="text" autocomplete="off"><button id="send"></button><button id="enter">Enter</button></div>
<script>
const LANG="__LANG__"==="en"?"en":"de";
const TXT={de:{title:"TikTok anmelden",main:"Hauptkonto",bot:"Bot-Konto",qr:"QR-Code anzeigen",back:"Zurück",reload:"Neu laden",fresh:"Neu starten",send:"Senden",
 hint:"Klicke ins Bild, um dort zu klicken. Tippen geht direkt (vorher ins Bild klicken) oder über das Textfeld unten. Am einfachsten: „QR-Code anzeigen“ und mit der TikTok-App auf dem Handy scannen.",
 ph:"Text senden (z. B. E-Mail, Passwort, Code)",alt:"Browser auf dem Server",connecting:"Verbinde…",waiting:"Warte auf Anmeldung…",
 nobrowser:"Kein Browserfenster auf dem Server – Anmeldung im Dashboard neu starten",done:"Angemeldet ✓ – dieses Fenster kann geschlossen werden"},
 en:{title:"Sign in to TikTok",main:"main account",bot:"bot account",qr:"Show QR code",back:"Back",reload:"Reload",fresh:"Restart",send:"Send",
 hint:"Click into the picture to click there. Type directly (click into the picture first) or use the text field below. Easiest: “Show QR code” and scan it with the TikTok app on your phone.",
 ph:"Send text (e.g. e-mail, password, code)",alt:"Browser on the server",connecting:"Connecting…",waiting:"Waiting for sign-in…",
 nobrowser:"No browser window on the server – restart the sign-in from the dashboard",done:"Signed in ✓ – you can close this window"}}[LANG];
const acc=new URLSearchParams(location.search).get("account")==="bot"?"bot":"main";
document.title=TXT.title;document.getElementById("qr").textContent=TXT.qr;document.getElementById("back").textContent=TXT.back;
document.getElementById("reload").textContent=TXT.reload;document.getElementById("fresh").textContent=TXT.fresh;
document.getElementById("fresh").title=LANG==="en"?"Open a fresh sign-in tab (if clicks do nothing)":"Frischen Anmelde-Tab öffnen (falls Klicks nichts bewirken)";document.getElementById("send").textContent=TXT.send;
document.getElementById("hint").textContent=TXT.hint;document.getElementById("text").placeholder=TXT.ph;
document.getElementById("img").alt=TXT.alt;document.getElementById("status").textContent=TXT.connecting;
const api=(p)=>(window.__gcaFix?window.__gcaFix(p):p);
const img=document.getElementById("img"),st=document.getElementById("status"),screen=document.getElementById("screen");
document.getElementById("h").textContent=TXT.title+" ("+(acc==="bot"?TXT.bot:TXT.main)+")";
let vp={width:0,height:0},busy=false,done=false;
let kick=0;async function post(ev){kick=Date.now();await fetch(api("/api/tiktok/remote/"+acc+"/input"),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(ev)});kick=Date.now();tick();}
async function tick(){if(busy||done)return;busy=true;try{
 const r=await fetch(api("/api/tiktok/remote/"+acc+"/frame?t="+Date.now()),{cache:"no-store"});
 if(r.ok){if(st.className==="err"){st.textContent=TXT.waiting;st.className="";}const w=Number(r.headers.get("X-Viewport-Width")||0),h=Number(r.headers.get("X-Viewport-Height")||0);if(w)vp={width:w,height:h};
  const b=await r.blob();const u=URL.createObjectURL(b);const old=img.src;img.src=u;if(old.startsWith("blob:"))URL.revokeObjectURL(old);}
 else{st.textContent=TXT.nobrowser;st.className="err";}
}catch(e){}busy=false;}
async function status(){try{const r=await fetch(api("/api/tiktok/remote/"+acc+"/status"),{cache:"no-store"});const d=await r.json();
 if(d.logged_in){done=true;st.textContent=TXT.done;st.className="ok";return;}
 if(st.className!=="err"){st.textContent=TXT.waiting;st.className="";}}catch(e){}setTimeout(status,2500);}
img.addEventListener("click",e=>{screen.focus();const r=img.getBoundingClientRect();const sx=(vp.width||img.naturalWidth)/r.width,sy=(vp.height||img.naturalHeight)/r.height;post({type:"click",x:(e.clientX-r.left)*sx,y:(e.clientY-r.top)*sy});});
let lastMove=0;img.addEventListener("mousemove",e=>{const now=Date.now();if(now-lastMove<90)return;lastMove=now;const r=img.getBoundingClientRect();const sx=(vp.width||img.naturalWidth)/r.width,sy=(vp.height||img.naturalHeight)/r.height;
 fetch(api("/api/tiktok/remote/"+acc+"/input"),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({type:"move",x:(e.clientX-r.left)*sx,y:(e.clientY-r.top)*sy})}).catch(()=>{});});
img.addEventListener("wheel",e=>{e.preventDefault();const r=img.getBoundingClientRect();post({type:"scroll",x:(e.clientX-r.left),y:(e.clientY-r.top),deltaY:e.deltaY});},{passive:false});
screen.addEventListener("keydown",e=>{if(e.ctrlKey||e.metaKey||e.altKey)return;const special=["Enter","Backspace","Tab","Escape","ArrowLeft","ArrowUp","ArrowRight","ArrowDown","Delete","Home","End"];
 if(special.includes(e.key)){e.preventDefault();post({type:"key",key:e.key});}else if(e.key.length===1){e.preventDefault();post({type:"text",text:e.key});}});
screen.addEventListener("paste",e=>{const t=(e.clipboardData||window.clipboardData).getData("text");if(t){e.preventDefault();post({type:"text",text:t});}});
document.getElementById("send").onclick=()=>{const i=document.getElementById("text");if(i.value){post({type:"text",text:i.value});i.value="";}};
document.getElementById("text").addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();document.getElementById("send").click();}});
document.getElementById("enter").onclick=()=>post({type:"key",key:"Enter"});
document.getElementById("back").onclick=()=>post({type:"back"});document.getElementById("fresh").onclick=()=>post({type:"fresh"});document.getElementById("reload").onclick=()=>post({type:"reload"});
document.getElementById("qr").onclick=()=>post({type:"navigate",url:"https://www.tiktok.com/login/qrcode"});
// Bilder fortlaufend holen: direkt nach einer Eingabe schnell, sonst etwas ruhiger.
async function loop(){await tick();const fresh=Date.now()-kick<4000;setTimeout(loop,document.hidden?1500:(fresh?60:250));}
loop();status();
</script></body></html>"""
