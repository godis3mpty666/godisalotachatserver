"""Login-Gateway vor der eigentlichen App.

Aufgaben:
- Login/Logout und Sitzungs-Cookies
- Overlay-Zugriff fuer OBS ohne Login ueber /_o/<schluessel>/... (nur freigegebene Pfade)
- Weiterleitung an die App (127.0.0.1:17890) und an Plugin-Webserver (/_p/<port>/...)
- Umschreiben von http://127.0.0.1:<port>-Adressen und absoluten Pfaden auf die
  oeffentliche Adresse unter dem Unterpfad (z. B. https://example.com/chatalot)

nginx davor uebernimmt HTTPS und leitet /chatalot/ unveraendert (mit Praefix) weiter.
"""
from __future__ import annotations

import html
import http.client
import json
import re
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from core.server import pages
from core.server.auth import AuthStore
from core.server.config import ServerConfig

SESSION_COOKIE = "gca_session"

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
    "transfer-encoding", "upgrade", "content-length", "content-encoding", "host",
}

# Pfade, die ohne Login erreichbar sein muessen (OAuth-Rueckspruenge, Webhooks).
PUBLIC_EXACT = {"/callback", "/callback/", "/kick/callback", "/kick/callback/", "/static/img/app.ico", "/static/img/app.png"}
PUBLIC_PREFIX = ("/oauth/callback/",)
PUBLIC_POST_EXACT = {
    "/api/webhooks/kick", "/api/kick/events", "/api/kick/webhook",
    "/api/godisautopromo/agent", "/api/godisautopromo/agent/image",  # PC-Helfer: eigener Schluessel im Header, prueft das Plugin
}

# Was ein Overlay-Schluessel in der Haupt-App lesen darf (keine Einstellungen, keine Tokens).
OVERLAY_GET_PREFIX = (
    "/static/", "/platform-icon/", "/spotify-cover/", "/sound-asset/", "/video-asset/", "/cached-media/",
    "/slider-asset/", "/overlay/", "/browser/",
    "/api/soundalot/play/", "/api/soundalot/agent/",  # Soundalot: Stream Deck + PC-Agent
)
OVERLAY_GET_EXACT = {
    "/chat-browser", "/customoverlay", "/desktop-chat", "/api/chat-state", "/api/nowplaying",
    "/api/spotis3mptify/overlay-state", "/api/system-fonts", "/api/desktop-chat/state",
    "/api/desktop-chat/layout", "/api/desktop-chat/sound-events", "/api/overlay-urls",
    "/api/runtime",  # Desktop-Chatfenster auf dem Gaming-PC (Version/Sprache)
    "/api/3asyslid3r/settings",  # 3asyslid3r-Leiste auf dem Gaming-PC (nur Slider-Einstellungen)
    "/api/clip",  # TWClipalot: Stream-Deck-Knopf erstellt Twitch-Clip
    "/api/soundalot/stop",  # Soundalot: Stream-Deck-Knopf stoppt alle Sounds
}
# Desktop-Chatfenster darf Layout und Bearbeitungsmodus speichern (rein optisch).
OVERLAY_POST_EXACT = {
    "/api/spotis3mptify/overlay-state", "/api/desktop-chat/message-visible",
    "/api/desktop-chat/layout", "/api/desktop-chat/edit",
    "/api/desktop-chat/close",  # Live-Waechter schliesst das Fenster nach Stream-Ende
    "/api/clip",  # TWClipalot (Stream Deck per POST)
    "/api/soundalot/agent/status",  # Soundalot: PC-Agent meldet Geraete/Wiedergabe
}

# Nur fuer Schluessel des Gaming-PCs (Label beginnt mit "desktop-pc"): Spiel-Events einliefern.
PC_ONLY_POST_EXACT = {"/api/plugins/7d2d-w3bsock3t/relay"}

REWRITE_TYPES = ("text/html", "javascript", "text/css", "application/json", "text/plain")

_ATTR_RE = re.compile(r"""(\s(?:href|src|action|poster|data-src)\s*=\s*)(["'])/(?!/)""", re.IGNORECASE)
_CSS_URL_RE = re.compile(r"""url\(\s*(["']?)/(?!/)""", re.IGNORECASE)
_HEAD_RE = re.compile(r"<head(\s[^>]*)?>", re.IGNORECASE)
_LOCATION_JS_RE = re.compile(r"""(location\.(?:href\s*=|assign\(|replace\()\s*)(["'`])/(?!/)""")


def _shim_js(prefix: str) -> str:
    """Kleines Skript, das absolute Pfade im Browser auf den Unterpfad umbiegt."""
    return """<script>(function(){if(window.__gcaShim)return;window.__gcaShim=1;var P=%s;window.__GCA_PREFIX=P;
function fx(u){if(typeof u!=="string")return u;if(/^(blob|data|about|javascript|mailto):/i.test(u))return u;if(u.charAt(0)==="/"&&u.charAt(1)!=="/"&&u!==P&&u.indexOf(P+"/")!==0)return P+u;
try{var x=new URL(u,location.href);if((x.protocol==="http:"||x.protocol==="https:")&&x.origin===location.origin&&x.pathname.indexOf(P+"/")!==0&&x.pathname!==P){return P+x.pathname+x.search+x.hash;}}catch(e){}return u;}
window.__gcaFix=fx;
var F=window.fetch;if(F){window.fetch=function(i,o){try{if(typeof i==="string")i=fx(i);else if(i&&i.url){var n=fx(i.url);if(n!==i.url)i=new Request(n,i);}}catch(e){}return F.call(this,i,o);};}
var XO=XMLHttpRequest.prototype.open;XMLHttpRequest.prototype.open=function(m,u){arguments[1]=fx(String(u));return XO.apply(this,arguments);};
var WO=window.open;window.open=function(u){if(u)arguments[0]=fx(String(u));return WO.apply(this,arguments);};
if(window.EventSource){var ES=window.EventSource;window.EventSource=function(u,c){return new ES(fx(String(u)),c);};window.EventSource.prototype=ES.prototype;}
["pushState","replaceState"].forEach(function(k){var o=history[k];history[k]=function(s,t,u){if(u)arguments[2]=fx(String(u));return o.apply(this,arguments);};});
var A={src:1,href:1,action:1,poster:1};var SA=Element.prototype.setAttribute;Element.prototype.setAttribute=function(n,v){if(A[String(n).toLowerCase()])v=fx(String(v));return SA.call(this,n,v);};
[[window.HTMLImageElement,"src"],[window.HTMLScriptElement,"src"],[window.HTMLLinkElement,"href"],[window.HTMLAnchorElement,"href"],[window.HTMLIFrameElement,"src"],[window.HTMLSourceElement,"src"],[window.HTMLMediaElement,"src"],[window.HTMLFormElement,"action"]].forEach(function(p){try{var d=Object.getOwnPropertyDescriptor(p[0].prototype,p[1]);if(!d||!d.set)return;Object.defineProperty(p[0].prototype,p[1],{configurable:true,enumerable:d.enumerable,get:d.get,set:function(v){return d.set.call(this,fx(String(v)));}});}catch(e){}});
var RX=/(\\s(?:src|href|action|poster)\\s*=\\s*["'])\\/(?!\\/)/gi;function fh(s){return typeof s==="string"?s.replace(RX,function(m,a){return a+P+"/";}):s;}
try{var ih=Object.getOwnPropertyDescriptor(Element.prototype,"innerHTML");Object.defineProperty(Element.prototype,"innerHTML",{configurable:true,get:ih.get,set:function(v){return ih.set.call(this,fh(v));}});
var oh=Object.getOwnPropertyDescriptor(Element.prototype,"outerHTML");Object.defineProperty(Element.prototype,"outerHTML",{configurable:true,get:oh.get,set:function(v){return oh.set.call(this,fh(v));}});
var IA=Element.prototype.insertAdjacentHTML;Element.prototype.insertAdjacentHTML=function(w,s){return IA.call(this,w,fh(s));};}catch(e){}
var Au=window.Audio;if(Au){window.Audio=function(u){return u===undefined?new Au():new Au(fx(String(u)));};window.Audio.prototype=Au.prototype;}
})();</script>""" % json.dumps(prefix)


LOGIN_PAGE = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>godisalotachat Anmeldung</title><link rel="icon" href="{base}/static/img/app.ico">
<style>
:root{{--bg:#0f1115;--card:#181b22;--fg:#e8eaf0;--muted:#9aa3b2;--accent:#8b5cf6;--err:#f87171;--line:#2a2f3a}}
@media (prefers-color-scheme: light){{:root{{--bg:#f4f5f8;--card:#fff;--fg:#151821;--muted:#5b6472;--line:#dfe3ea}}}}
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:16px}}
form{{width:100%;max-width:360px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:28px}}
h1{{margin:0 0 4px;font-size:20px}}p{{margin:0 0 20px;color:var(--muted)}}label{{display:block;margin:14px 0 6px;font-weight:600}}
input{{width:100%;padding:10px 12px;border-radius:8px;border:1px solid var(--line);background:transparent;color:inherit;font:inherit}}
button{{margin-top:20px;width:100%;padding:11px;border:0;border-radius:8px;background:var(--accent);color:#fff;font-weight:700;font:inherit;cursor:pointer}}
.err{{color:var(--err);margin-top:14px;min-height:1.5em}}
</style></head><body><form method="post" action="{base}/_gca/login">
<img src="{base}/static/img/app.png" alt="" width="48" height="48" style="border-radius:10px">
<h1>godisalotachat</h1><p>Bitte anmelden</p>
<input type="hidden" name="next" value="{next}">
<label for="u">Benutzername</label><input id="u" name="username" autocomplete="username" required autofocus>
<label for="p">Passwort</label><input id="p" name="password" type="password" autocomplete="current-password" required>
<button type="submit">Anmelden</button><div class="err" role="alert">{error}</div></form></body></html>"""


SETUP_PAGE = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>godisalotachat Konto</title><link rel="icon" href="{base}/static/img/app.ico">
<style>
:root{{--bg:#0f1115;--card:#181b22;--fg:#e8eaf0;--muted:#9aa3b2;--accent:#8b5cf6;--err:#f87171;--line:#2a2f3a}}
@media (prefers-color-scheme: light){{:root{{--bg:#f4f5f8;--card:#fff;--fg:#151821;--muted:#5b6472;--line:#dfe3ea}}}}
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:16px}}
form{{width:100%;max-width:380px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:28px}}
h1{{margin:0 0 4px;font-size:20px}}p{{margin:0 0 16px;color:var(--muted)}}label{{display:block;margin:14px 0 6px;font-weight:600}}
input{{width:100%;padding:10px 12px;border-radius:8px;border:1px solid var(--line);background:transparent;color:inherit;font:inherit}}
input[readonly]{{opacity:.75}}
button{{margin-top:20px;width:100%;padding:11px;border:0;border-radius:8px;background:var(--accent);color:#fff;font-weight:700;font:inherit;cursor:pointer}}
.err{{color:var(--err);margin-top:14px;min-height:1.5em}}
</style></head><body><form method="post" action="{base}/_gca/setup?t={token}">
<h1>Konto einrichten</h1><p>Lege dein Passwort fest. Dein Browser kann es danach speichern; du bleibst dauerhaft angemeldet.</p>
<label for="u">Benutzername</label><input id="u" name="username" value="{user}" autocomplete="username" readonly>
<label for="p1">Neues Passwort (mind. 10 Zeichen)</label><input id="p1" name="password" type="password" autocomplete="new-password" minlength="10" required autofocus>
<label for="p2">Passwort wiederholen</label><input id="p2" name="password2" type="password" autocomplete="new-password" minlength="10" required>
<button type="submit">Passwort speichern und anmelden</button><div class="err" role="alert">{error}</div></form></body></html>"""


class Gateway:
    def __init__(self, cfg: ServerConfig, auth: AuthStore) -> None:
        self.cfg = cfg
        self.auth = auth
        self._default_overlay_token = ""
        self._ensure_default_overlay_token()

    def _ensure_default_overlay_token(self) -> None:
        tokens = self.auth.overlay_tokens()
        for token, meta in tokens.items():
            if meta.get("label") == "standard":
                self._default_overlay_token = token
                return
        self._default_overlay_token = self.auth.create_overlay_token("standard")

    @property
    def default_overlay_token(self) -> str:
        if not self.auth.overlay_token_valid(self._default_overlay_token):
            self._ensure_default_overlay_token()
        return self._default_overlay_token

    # ---- Umschreiben -------------------------------------------------------
    def public_for_port(self, port: int, overlay: bool) -> str | None:
        base = self.cfg.public_base
        if overlay:
            base += f"/_o/{self.default_overlay_token}"
        if port == self.cfg.app_port:
            return base
        if port in self.cfg.plugin_ports:
            return f"{base}/_p/{port}"
        return None

    def rewrite_local_urls(self, text: str) -> str:
        """http://127.0.0.1:<port> -> oeffentliche URL (mit Overlay-Schluessel, damit OBS sie direkt nutzen kann)."""
        def repl(match: re.Match) -> str:
            slash = match.group(1)
            port = int(match.group(3))
            target = self.public_for_port(port, overlay=True)
            if target is None:
                return match.group(0)
            return target.replace("/", slash) if slash != "/" else target

        return re.sub(r"https?:(/|\\/)\1(127\.0\.0\.1|localhost|\[::1\]):(\d{2,5})", repl, text)

    def rewrite_body(self, body: bytes, ctype: str, prefix: str) -> bytes:
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            return body
        text = self.rewrite_local_urls(text)
        if "text/html" in ctype:
            text = _ATTR_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{prefix}/", text)
            text = _CSS_URL_RE.sub(lambda m: f"url({m.group(1)}{prefix}/", text)
            text = _LOCATION_JS_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{prefix}/", text)
            shim = _shim_js(prefix)
            match = _HEAD_RE.search(text)
            if match:
                text = text[: match.end()] + shim + text[match.end():]
            else:
                text = shim + text
        elif "javascript" in ctype:
            text = _LOCATION_JS_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{prefix}/", text)
        elif "text/css" in ctype:
            text = _CSS_URL_RE.sub(lambda m: f"url({m.group(1)}{prefix}/", text)
        return text.encode("utf-8")

    def rewrite_location(self, value: str, prefix: str) -> str:
        if value.startswith("/") and not value.startswith("//"):
            return prefix + value
        return self.rewrite_local_urls(value)


def make_handler(gw: Gateway):
    cfg = gw.cfg

    class GatewayHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "GCAGateway"
        sys_version = ""

        def log_message(self, fmt: str, *args: Any) -> None:  # leise; nginx loggt Zugriffe
            pass

        # ---- Hilfen -----------------------------------------------------------
        def client_ip(self) -> str:
            ip = self.client_address[0]
            if ip in {"127.0.0.1", "::1"}:
                ip = (self.headers.get("X-Real-IP") or ip).strip()
            return ip

        def session_token(self) -> str:
            raw = self.headers.get("Cookie") or ""
            for part in raw.split(";"):
                name, _, value = part.strip().partition("=")
                if name == SESSION_COOKIE:
                    return value.strip()
            return ""

        def cookie_header(self, token: str, max_age: int) -> str:
            path = cfg.base_path or "/"
            flags = f"{SESSION_COOKIE}={token}; Path={path}; HttpOnly; SameSite=Lax; Max-Age={max_age}"
            if cfg.secure_cookies:
                flags += "; Secure"
            return flags

        def send_plain(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", headers: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def redirect(self, location: str, extra: dict[str, str] | None = None) -> None:
            headers = {"Location": location}
            headers.update(extra or {})
            self.send_plain(303, b"", headers=headers)

        def same_origin(self) -> bool:
            # Sec-Fetch-Site setzt der Browser selbst (nicht per Skript faelschbar) und unabhaengig
            # von der Referrer-Policy. nginx setzt fuer die Domain "no-referrer" (Nextcloud), dann
            # schickt der Browser "Origin: null" und keinen Referer.
            fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if fetch_site:
                return fetch_site == "same-origin"
            origin = self.headers.get("Origin")
            if origin and origin != "null":
                return origin.rstrip("/") == cfg.public_origin
            referer = self.headers.get("Referer") or ""
            return referer.startswith(cfg.public_origin + "/")

        def read_body(self) -> bytes:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 50 * 1024 * 1024:
                raise ValueError("Anfrage zu gross")
            return self.rfile.read(length) if length > 0 else b""

        def lang(self) -> str:
            forced = getattr(self, "_lang_override", "")
            if forced in pages.LANGS:
                return forced
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == "gca_lang" and value in pages.LANGS:
                    return value
            accept = (self.headers.get("Accept-Language") or "").lower()
            return "en" if accept.startswith("en") else "de"

        def self_path(self) -> str:
            parsed = urllib.parse.urlsplit(self.path)
            query = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query) if k != "lang"]
            return parsed.path + (("?" + urllib.parse.urlencode(query)) if query else "")

        def send_page(self, code: int, body: str, extra: dict[str, str] | None = None) -> None:
            headers = {"X-Frame-Options": "DENY"}
            if getattr(self, "_lang_override", "") in pages.LANGS:
                headers["Set-Cookie"] = f"gca_lang={self._lang_override}; Path={cfg.base_path or '/'}; Max-Age=34560000; SameSite=Lax"
            headers.update(extra or {})
            self.send_plain(code, body.encode("utf-8"), headers=headers)

        def login_page(self, next_path: str = "", error: str = "", code: int = 200) -> None:
            self.send_page(code, pages.login_html(self.lang(), cfg.base_path, next_path, error, self.self_path()))

        # ---- Einstieg ---------------------------------------------------------
        def do_GET(self) -> None:
            self.dispatch()

        def do_HEAD(self) -> None:
            self.dispatch()

        def do_POST(self) -> None:
            self.dispatch()

        def do_PUT(self) -> None:
            self.dispatch()

        def do_DELETE(self) -> None:
            self.dispatch()

        def do_OPTIONS(self) -> None:
            self.dispatch()

        def dispatch(self) -> None:
            try:
                self._dispatch()
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:  # nie Interna nach aussen geben
                try:
                    self.send_plain(502, f"Gateway-Fehler: {type(exc).__name__}".encode("utf-8"), "text/plain; charset=utf-8")
                except Exception:
                    pass

        def _dispatch(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            base = cfg.base_path
            if base:
                if path == base:
                    self.redirect(base + "/")
                    return
                if not path.startswith(base + "/"):
                    self.send_plain(404, b"Not found", "text/plain")
                    return
                path = path[len(base):]
            query = parsed.query
            self._lang_override = (urllib.parse.parse_qs(query).get("lang") or [""])[0]

            if path == "/_gca/help":
                self.send_page(200, pages.help_html(self.lang(), cfg.base_path, self.self_path()))
                return
            if path == "/_gca/account":
                self.handle_account()
                return

            # Login / Logout
            if path == "/_gca/login":
                self.handle_login(query)
                return
            if path == "/_gca/logout":
                token = self.session_token()
                if token:
                    gw.auth.end_session(token)
                self.redirect(f"{base}/_gca/login", {"Set-Cookie": self.cookie_header("", 0)})
                return

            if path == "/_gca/setup":
                self.handle_setup(query)
                return

            # Geraeteschluessel (Gaming-PC): fest mit einem Konto verknuepft, laeuft nicht ab.
            device_token = ""
            if path.startswith("/_d/"):
                rest = path[4:]
                device_token, _, remainder = rest.partition("/")
                device = gw.auth.device(device_token)
                if not device:
                    self.send_plain(403, b"Geraet nicht (mehr) gekoppelt", "text/plain; charset=utf-8")
                    return
                gw.auth.touch_device(device_token, self.client_ip())
                path = "/" + remainder
                if path == "/_gca/device-login":
                    # Dashboard-Fenster auf dem Geraet ohne Passwort anmelden (dauerhafte Sitzung).
                    nxt = (urllib.parse.parse_qs(query).get("next") or ["/"])[0]
                    token = gw.auth.create_session(str(device["user"]), device=str(device.get("name") or "Geraet"))
                    self.redirect(base + self.safe_next(nxt), {"Set-Cookie": self.cookie_header(token, cfg.session_ttl)})
                    return

            # Overlay-Schluessel im Pfad
            overlay_token = ""
            if not device_token and path.startswith("/_o/"):
                rest = path[4:]
                overlay_token, _, remainder = rest.partition("/")
                if not gw.auth.overlay_token_valid(overlay_token):
                    self.send_plain(403, b"Overlay-Schluessel ungueltig", "text/plain; charset=utf-8")
                    return
                path = "/" + remainder

            # Ziel bestimmen
            port = cfg.app_port
            upstream_path = path
            if path.startswith("/_p/"):
                rest = path[4:]
                port_text, _, remainder = rest.partition("/")
                if not port_text.isdigit() or int(port_text) not in cfg.plugin_ports:
                    self.send_plain(404, b"Unbekannter Dienst", "text/plain; charset=utf-8")
                    return
                port = int(port_text)
                upstream_path = "/" + remainder

            key_prefix = f"/_d/{device_token}" if device_token else (f"/_o/{overlay_token}" if overlay_token else "")
            prefix = base + key_prefix + (f"/_p/{port}" if port != cfg.app_port else "")
            extra_headers: dict[str, str] = {}

            if device_token:
                # Geraet: alles, was Overlays duerfen, plus PC-Funktionen (7D2D-Weiterleitung usw.).
                pc_post = self.command == "POST" and port == cfg.app_port and upstream_path in PC_ONLY_POST_EXACT
                if not (pc_post or self.overlay_allowed(port, upstream_path)):
                    self.send_plain(403, b"Fuer Geraete nicht freigegeben", "text/plain; charset=utf-8")
                    return
            elif overlay_token:
                if self.command == "POST" and port == cfg.app_port and upstream_path in PC_ONLY_POST_EXACT:
                    label = str((gw.auth.overlay_tokens().get(overlay_token) or {}).get("label") or "")
                    if not label.startswith("desktop-pc"):
                        self.send_plain(403, b"Nur fuer den Gaming-PC-Schluessel freigegeben", "text/plain; charset=utf-8")
                        return
                elif not self.overlay_allowed(port, upstream_path):
                    self.send_plain(403, b"Fuer Overlay-Links nicht freigegeben", "text/plain; charset=utf-8")
                    return
            elif not self.is_public(port, upstream_path):
                session = self.session_token()
                user = gw.auth.session_user(session)
                if not user:
                    if self.command in {"GET", "HEAD"} and "text/html" in (self.headers.get("Accept") or "text/html"):
                        nxt = path + (f"?{query}" if query else "")
                        self.redirect(f"{base}/_gca/login?next={urllib.parse.quote(nxt, safe='')}")
                    else:
                        self.send_plain(401, b'{"ok":false,"error":"login required"}', "application/json")
                    return
                if self.command not in {"GET", "HEAD", "OPTIONS"} and not self.same_origin():
                    self.send_plain(403, b'{"ok":false,"error":"origin check failed"}', "application/json")
                    return
                if gw.auth.refresh_session(session):
                    # Gleitende Verlaengerung: wer die Seite nutzt, bleibt angemeldet.
                    extra_headers["Set-Cookie"] = self.cookie_header(session, cfg.session_ttl)

            self.proxy(port, upstream_path + (f"?{query}" if query else ""), prefix, extra_headers)

        def is_public(self, port: int, path: str) -> bool:
            if port != cfg.app_port:
                return False
            if path in PUBLIC_EXACT or path.startswith(PUBLIC_PREFIX):
                return True
            return self.command == "POST" and path in PUBLIC_POST_EXACT

        def overlay_allowed(self, port: int, path: str) -> bool:
            if port != cfg.app_port:
                # Plugin-Webserver sind reine Overlay-/Browserquellen-Server.
                return True
            if self.command in {"GET", "HEAD"}:
                return path in OVERLAY_GET_EXACT or path.startswith(OVERLAY_GET_PREFIX)
            if self.command == "POST":
                return path in OVERLAY_POST_EXACT
            return False

        # ---- Login ------------------------------------------------------------
        def handle_login(self, query: str) -> None:
            params = urllib.parse.parse_qs(query)
            next_path = (params.get("next") or [""])[0]
            if self.command in {"GET", "HEAD"}:
                if gw.auth.session_user(self.session_token()):
                    self.redirect(cfg.base_path + self.safe_next(next_path))
                    return
                if not gw.auth.has_users() and not gw.auth.has_pending_setup():
                    self.login_page(next_path, "err_no_user")
                    return
                self.login_page(next_path)
                return
            if self.command != "POST":
                self.send_plain(405, b"", "text/plain")
                return
            if not self.same_origin():
                self.login_page(next_path, "err_foreign", 403)
                return
            client = self.client_ip()
            if gw.auth.is_locked(client):
                self.login_page(next_path, "err_locked", 429)
                return
            form = urllib.parse.parse_qs(self.read_body().decode("utf-8", "replace"))
            username = (form.get("username") or [""])[0]
            password = (form.get("password") or [""])[0]
            next_path = (form.get("next") or [next_path])[0]
            if gw.auth.check_login(username, password):
                gw.auth.clear_failures(client)
                token = gw.auth.create_session(username.strip())
                self.redirect(cfg.base_path + self.safe_next(next_path), {"Set-Cookie": self.cookie_header(token, cfg.session_ttl)})
                return
            setup_token = gw.auth.exchange_one_time_password(username, password)
            if setup_token:
                # Einmal-Passwort aus der Installation: ab jetzt wertlos, weiter zum eigenen Passwort.
                gw.auth.clear_failures(client)
                self.redirect(f"{cfg.base_path}/_gca/setup?t={setup_token}")
                return
            gw.auth.record_failure(client)
            time.sleep(0.8)
            self.login_page(next_path, "err_wrong", 401)

        def handle_account(self) -> None:
            session = self.session_token()
            user = gw.auth.session_user(session)
            if not user:
                self.redirect(f"{cfg.base_path}/_gca/login?next=%2F_gca%2Faccount")
                return
            device = bool((gw.auth.session_info(session) or {}).get("device"))

            def page(error: str = "", saved: bool = False, code: int = 200) -> None:
                self.send_page(code, pages.account_html(self.lang(), cfg.base_path, user, device, error, saved, self.self_path()))

            if self.command in {"GET", "HEAD"}:
                page()
                return
            if self.command != "POST" or not self.same_origin():
                page("err_foreign", code=403)
                return
            client = self.client_ip()
            if gw.auth.is_locked(client):
                page("err_locked", code=429)
                return
            form = urllib.parse.parse_qs(self.read_body().decode("utf-8", "replace"))
            old = (form.get("old_password") or [""])[0]
            pw1 = (form.get("password") or [""])[0]
            pw2 = (form.get("password2") or [""])[0]
            if not device and not gw.auth.check_login(user, old):
                gw.auth.record_failure(client)
                page("err_old", code=400)
                return
            if pw1 != pw2:
                page("err_mismatch", code=400)
                return
            if len(pw1) < 10:
                page("err_short", code=400)
                return
            gw.auth.set_password(user, pw1)
            # Diese Sitzung bleibt bestehen (Passwortwechsel beendet sonst alle Browser-Sitzungen).
            new_session = gw.auth.create_session(user, device=str((gw.auth.session_info(session) or {}).get("device") or "")) if not device else session
            extra = {} if device else {"Set-Cookie": self.cookie_header(new_session, cfg.session_ttl)}
            self.send_page(200, pages.account_html(self.lang(), cfg.base_path, user, device, "", True, self.self_path()), extra)

        def handle_setup(self, query: str) -> None:
            token = (urllib.parse.parse_qs(query).get("t") or [""])[0]
            user = gw.auth.setup_token_user(token)

            def page(error: str = "", code: int = 200) -> None:
                self.send_page(code, pages.setup_html(self.lang(), cfg.base_path, token, user or "", error, self.self_path()))

            if not user:
                self.send_page(410, pages.help_html(self.lang(), cfg.base_path, self.self_path()).replace(
                    "<p>", f'<p class="err">{html.escape(pages.tr(self.lang(), "err_link"))}</p><p>', 1))
                return
            if self.command in {"GET", "HEAD"}:
                page()
                return
            if self.command != "POST" or not self.same_origin():
                page("err_foreign", 403)
                return
            form = urllib.parse.parse_qs(self.read_body().decode("utf-8", "replace"))
            pw1 = (form.get("password") or [""])[0]
            pw2 = (form.get("password2") or [""])[0]
            if pw1 != pw2:
                page("err_mismatch", 400)
                return
            if len(pw1) < 10:
                page("err_short", 400)
                return
            # Erst einloesen, dann speichern: zwei gleichzeitige Anfragen koennen den Link nicht doppelt nutzen.
            if gw.auth.claim_setup_token(token) != user:
                self.redirect(f"{cfg.base_path}/_gca/login")
                return
            gw.auth.set_password(user, pw1)
            session = gw.auth.create_session(user)
            self.redirect(cfg.base_path + "/", {"Set-Cookie": self.cookie_header(session, cfg.session_ttl)})

        @staticmethod
        def safe_next(value: str) -> str:
            if not value.startswith("/") or value.startswith("//") or value.startswith("/_gca/"):
                return "/"
            return value

        # ---- Weiterleitung ------------------------------------------------------
        def proxy(self, port: int, upstream_path: str, prefix: str, extra_headers: dict[str, str] | None = None) -> None:
            body = self.read_body() if self.command not in {"GET", "HEAD", "OPTIONS"} else b""
            headers: dict[str, str] = {}
            for key, value in self.headers.items():
                low = key.lower()
                if low in HOP_BY_HOP or low in {"accept-encoding", "x-real-ip", "x-forwarded-for", "x-forwarded-proto", "x-forwarded-host"}:
                    continue
                if low == "cookie":
                    value = "; ".join(p for p in value.split(";") if not p.strip().startswith(SESSION_COOKIE + "="))
                    if not value.strip():
                        continue
                if low in {"origin", "referer"}:
                    # Die App erwartet lokale Herkunft.
                    value = value.replace(cfg.public_origin + prefix, f"http://127.0.0.1:{port}").replace(cfg.public_origin, f"http://127.0.0.1:{port}")
                headers[key] = value
            headers["Host"] = f"127.0.0.1:{port}"
            headers["X-Forwarded-Proto"] = "https" if cfg.public_origin.startswith("https") else "http"
            headers["X-Forwarded-Prefix"] = prefix
            if body:
                headers["Content-Length"] = str(len(body))

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
            try:
                try:
                    conn.request(self.command, upstream_path, body=body or None, headers=headers)
                    resp = conn.getresponse()
                except (ConnectionRefusedError, socket.timeout, OSError):
                    self.send_plain(503, "Dienst gerade nicht erreichbar (Plugin aus?)".encode("utf-8"), "text/plain; charset=utf-8")
                    return
                ctype = resp.getheader("Content-Type") or ""
                rewrite = any(t in ctype for t in REWRITE_TYPES)
                self.send_response(resp.status, resp.reason)
                for key, value in resp.getheaders():
                    low = key.lower()
                    if low in HOP_BY_HOP:
                        continue
                    if low == "location":
                        value = gw.rewrite_location(value, prefix)
                    elif low == "set-cookie":
                        value = re.sub(r"(?i)path=/(?!\w)", f"Path={prefix or '/'}/".replace("//", "/"), value)
                    self.send_header(key, value)
                for key, value in (extra_headers or {}).items():
                    self.send_header(key, value)
                if rewrite:
                    data = resp.read()
                    data = gw.rewrite_body(data, ctype, prefix)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(data)
                    return
                length = resp.getheader("Content-Length")
                if length is not None:
                    self.send_header("Content-Length", length)
                    self.end_headers()
                    if self.command != "HEAD":
                        while True:
                            chunk = resp.read(64 * 1024)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                else:
                    # Unbekannte Laenge: in Teilstuecken weitergeben.
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    while True:
                        chunk = resp.read(64 * 1024)
                        if not chunk:
                            break
                        if self.command != "HEAD":
                            self.wfile.write(f"{len(chunk):X}\r\n".encode("ascii") + chunk + b"\r\n")
                    if self.command != "HEAD":
                        self.wfile.write(b"0\r\n\r\n")
            finally:
                conn.close()

    return GatewayHandler


class GatewayServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_gateway(cfg: ServerConfig, auth: AuthStore) -> tuple[GatewayServer, Gateway]:
    gw = Gateway(cfg, auth)
    httpd = GatewayServer((cfg.bind, cfg.port), make_handler(gw))
    return httpd, gw
