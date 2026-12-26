"""Rauchtest gegen ein laufendes Gateway (run_server.py serve).

Aufruf: GCA_TEST_USER=... GCA_TEST_PASS=... python tests/gateway_smoke.py http://127.0.0.1:8795/chatalot
Nur Standardbibliothek. Gibt je Pruefung OK/FEHLER aus.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import sys
import urllib.parse

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8795/chatalot").rstrip("/")
U = urllib.parse.urlsplit(BASE)
ORIGIN = f"{U.scheme}://{U.netloc}"
PREFIX = U.path
results: list[tuple[bool, str]] = []


def req(method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None):
    conn = http.client.HTTPConnection(U.hostname, U.port or 80, timeout=20)
    conn.request(method, PREFIX + path, body=body, headers=headers or {})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, dict((k.lower(), v) for k, v in resp.getheaders()), data


def check(ok: bool, label: str) -> None:
    results.append((ok, label))
    print(("OK      " if ok else "FEHLER  ") + label)


user = os.environ.get("GCA_TEST_USER", "tester")
password = os.environ.get("GCA_TEST_PASS", "")

# 1. Ohne Login -> Weiterleitung zur Anmeldung
s, h, _ = req("GET", "/", headers={"Accept": "text/html"})
check(s == 303 and "/_gca/login" in h.get("location", ""), f"ohne Login wird umgeleitet ({s})")
s, h, _ = req("GET", "/api/settings", headers={"Accept": "application/json"})
check(s == 401, f"API ohne Login gesperrt ({s})")

# 2. Login ohne passende Herkunft -> abgelehnt
form = urllib.parse.urlencode({"username": user, "password": password, "next": "/"}).encode()
s, _, _ = req("POST", "/_gca/login", form, {"Content-Type": "application/x-www-form-urlencoded", "Origin": "https://evil.example"})
check(s == 403, f"Login von fremder Herkunft abgelehnt ({s})")

# 3. Falsches Passwort
bad = urllib.parse.urlencode({"username": user, "password": "falsch-falsch", "next": "/"}).encode()
s, _, _ = req("POST", "/_gca/login", bad, {"Content-Type": "application/x-www-form-urlencoded", "Origin": ORIGIN})
check(s == 401, f"falsches Passwort abgelehnt ({s})")

# 4. Richtiger Login
s, h, _ = req("POST", "/_gca/login", form, {"Content-Type": "application/x-www-form-urlencoded", "Origin": ORIGIN})
cookie = (h.get("set-cookie") or "").split(";")[0]
check(s == 303 and cookie.startswith("gca_session=") and "HttpOnly" in h.get("set-cookie", ""), f"Login erfolgreich, Cookie gesetzt ({s})")
auth = {"Cookie": cookie, "Accept": "text/html"}

# 5. Dashboard ueber Gateway, Pfade umgeschrieben, Shim eingefuegt
s, h, body = req("GET", "/", headers=auth)
text = body.decode("utf-8", "replace")
check(s == 200 and "__gcaShim" in text, f"Dashboard geladen, Shim eingefuegt ({s})")
check(f'src="{PREFIX}/static/js/app.js' in text and 'src="/static/' not in text, "Asset-Pfade auf Unterpfad umgeschrieben")
s, h, body = req("GET", "/static/js/app.js", headers=auth)
check(s == 200 and b"gcaHere" in body, f"app.js mit Server-Anpassungen ausgeliefert ({s})")

# 6. API mit Login
s, h, body = req("GET", "/api/status", headers={"Cookie": cookie})
check(s == 200 and body.strip().startswith(b"{"), f"API mit Login erreichbar ({s})")
check(b"127.0.0.1:17890" not in body and b"127.0.0.1:5173" not in body, "keine lokalen 127.0.0.1-Adressen in API-Antwort")

# 7. POST ohne Origin -> CSRF-Schutz
s, _, _ = req("POST", "/api/ui-heartbeat", b"{}", {"Cookie": cookie, "Content-Type": "application/json"})
check(s == 403, f"POST ohne Origin blockiert ({s})")
s, _, body = req("POST", "/api/ui-heartbeat", b"{}", {"Cookie": cookie, "Content-Type": "application/json", "Origin": ORIGIN})
check(s == 200, f"POST mit Origin erlaubt ({s})")

# 8. Settings: Redirect-URIs zeigen auf oeffentliche Adresse
s, _, body = req("GET", "/api/settings", headers={"Cookie": cookie})
try:
    settings = json.loads(body)
    tw = settings.get("platforms", {}).get("twitch", {}).get("redirect_uri", "")
    check(tw.startswith(ORIGIN + PREFIX), f"Twitch-Redirect oeffentlich: {tw}")
except ValueError:
    check(False, "Settings nicht lesbar")

# 9. Overlay-Schluessel aus Overlay-URLs
s, _, body = req("GET", "/api/overlay-urls", headers={"Cookie": cookie})
match = re.search(rb"/_o/([A-Za-z0-9_-]{20,})/", body)
check(s == 200 and bool(match), f"Overlay-URLs enthalten Schluessel ({s})")
if match:
    tok = match.group(1).decode()
    s, _, body = req("GET", f"/_o/{tok}/overlay/chat", headers={"Accept": "text/html"})
    check(s == 200 and b"__gcaShim" in body, f"Chat-Overlay mit Schluessel ohne Login ({s})")
    s, _, _ = req("GET", f"/_o/{tok}/api/chat-state")
    check(s == 200, f"Overlay darf Chat-Status lesen ({s})")
    s, _, _ = req("GET", f"/_o/{tok}/api/settings")
    check(s == 403, f"Overlay darf Einstellungen NICHT lesen ({s})")
    s, _, _ = req("GET", f"/_o/{tok}/")
    check(s == 403, f"Overlay darf Dashboard NICHT oeffnen ({s})")
s, _, _ = req("GET", "/_o/falscherschluessel123456789/overlay/chat")
check(s == 403, f"falscher Overlay-Schluessel abgelehnt ({s})")

# 10. Oeffentliche OAuth-Callbacks erreichbar (ohne Login, App antwortet selbst)
s, _, _ = req("GET", "/callback?error=access_denied")
check(s not in (401, 303), f"OAuth-Callback ohne Login erreichbar ({s})")

# 11. Unbekannte Ports nicht erreichbar
s, _, _ = req("GET", "/_p/22/", headers={"Cookie": cookie})
check(s == 404, f"nicht freigegebener Port gesperrt ({s})")

# 12. Logout
s, h, _ = req("GET", "/_gca/logout", headers={"Cookie": cookie})
s2, _, _ = req("GET", "/api/status", headers={"Cookie": cookie, "Accept": "application/json"})
check(s == 303 and s2 == 401, f"Logout beendet Sitzung ({s}/{s2})")

failed = [label for ok, label in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} bestanden")
sys.exit(1 if failed else 0)
