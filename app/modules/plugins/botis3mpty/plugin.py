"""botis3mpty - TikTok-Kommentarassistent.

Nur offizieller Weg: TikTok Social MCP mit Dynamic Client Registration,
OAuth 2.0 + PKCE (S256). Antwort-Ablauf in botis3mpty_assistant.py
(Entscheidung Benutzer 2026-12-24: automatischer Modus ohne Entwurfsstufe).
Der freie Werkzeugtest in der Diagnose bleibt nur lesend; geschrieben wird
ausschliesslich ueber den Antwort-Ablauf (nur account_user_comment_reply_create).

Zugangsdaten liegen in data/botis3mpty/ (Ordner 0700, Dateien 0600), nie im
Browser, nie im Log. Tokens werden in Antworten an die Oberflaeche nicht
ausgegeben.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import sys

if str(Path(__file__).resolve().parent) not in sys.path:  # Nachbarmodul auch ohne Plugin-Lader finden
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from botis3mpty_assistant import AssistantMixin, REPLY_TOOL  # noqa: E402
from data.paths import data_dir
from shared.models import PluginStatus
from core.server.config import load_config as _load_config
from shared.plugin_base import PluginHost, ProviderPlugin

PLUGIN_ID = "botis3mpty"
PLUGIN_VERSION = "1.0"
MCP_URL = "https://business-api.tiktok.com/open_mcp/tt-ads-mcp-organic-social"
OAUTH_META_URL = MCP_URL + "/oauth/.well-known/openid-configuration"
DEFAULT_PUBLIC_BASE = _load_config().public_base
CALLBACK_PATH = "/api/botis3mpty/oauth/callback"
# Minimal noetige Rechte. comment.list.manage wird schon jetzt angefragt, damit fuer den
# spaeteren, einzeln freigegebenen Antworttest keine zweite Anmeldung noetig ist.
SCOPES = ["user.info.basic", "user.info.username", "user.account.type", "comment.list", "comment.list.manage"]
MCP_PROTOCOL = "2025-06-18"
KEY_TOOLS = ["account_user_mention_comment_list_get", "account_user_mention_comment_get", "account_user_comment_reply_create"]
PAGE = Path(__file__).with_name("page.html")
UA = "botis3mpty/1.0"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


READ_SUFFIXES = ("get", "search")


def _is_write_tool(name: str) -> bool:
    """Sicher statt bequem: lesend ist nur, was auf _get oder _search endet
    (z. B. account_user_mention_comment_list_get). Alles andere (create, delete,
    update, publish, add, ...) gilt als schreibend und ist gesperrt."""
    last = str(name or "").lower().rsplit("_", 1)[-1]
    return last not in READ_SUFFIXES


def _redact(obj: Any) -> Any:
    """Entfernt alles, was nach Zugangsdaten aussieht, bevor etwas angezeigt/gespeichert wird."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            lk = str(k).lower()
            if any(w in lk for w in ("token", "secret", "authorization", "code_verifier", "password")):
                out[k] = "***"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(obj, list):
        return [_redact(x) for x in obj]
    return obj


class HttpError(Exception):
    def __init__(self, status: int, body: str, headers: Any = None) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = body
        self.headers = headers


def _http(method: str, url: str, *, data: bytes | None = None, headers: dict[str, str] | None = None, timeout: float = 20.0) -> tuple[int, dict[str, str], str]:
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", UA)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        raise HttpError(e.code, body, e.headers) from None


class Botis3mptyPlugin(AssistantMixin, ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"botis3mpty ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "TikTok-Kommentarassistent: beantwortet Markierungen automatisch"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._lock = threading.RLock()
        self._settings: dict[str, Any] = {}
        self._dir: Path | None = None
        self._pending: dict[str, dict[str, Any]] = {}   # state -> {verifier, created}, nur im Speicher
        self._session_id = ""
        self._log_rows: list[dict[str, Any]] = []

    # ------------------------------------------------------------ lifecycle
    def default_settings(self) -> dict[str, Any]:
        return {"enabled": True, "public_base": DEFAULT_PUBLIC_BASE}

    def settings_schema(self) -> list[dict[str, Any]]:
        return [
            {"key": "enabled", "label": "Plugin aktiv", "label_en": "Plugin enabled", "type": "bool", "default": True},
            {"key": "public_base", "label": "Oeffentliche Adresse des Tools (fuer die TikTok-Rueckleitung)", "label_en": "Public address of the tool (for the TikTok redirect)", "default": DEFAULT_PUBLIC_BASE, "wide": True},
        ]

    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self._host = host
        self._settings = dict(settings or {})
        self._dir = data_dir(PLUGIN_ID)
        try:
            os.chmod(self._dir, 0o700)
        except OSError:
            pass
        if str(self._settings.get("enabled", True)).lower() in {"false", "0", "off"}:
            return self._status("stopped", "Deaktiviert")
        self._refresh_status()
        self.start_worker()

    def _refresh_status(self) -> None:
        tok = self._read("tokens.json")
        if not tok.get("access_token"):
            return self._status("running", "Nicht mit TikTok verbunden")
        mode = self.cfg().get("mode")
        self._status("running", "Aktiv: beantwortet Markierungen automatisch" if mode == "auto" else "Verbunden, Bot ist aus")

    def stop(self, *args: Any, **kwargs: Any) -> None:
        self.stop_worker()

    def _status(self, state: str, message: str) -> None:
        if self._host is not None:
            try:
                self._host.set_status(PLUGIN_ID, PluginStatus(state, message))
            except Exception:
                pass

    def _log(self, message: str) -> None:
        if self._host is not None:
            try:
                self._host.log(PLUGIN_ID, message)
            except Exception:
                pass

    def _event(self, kind: str, ok: bool, detail: Any) -> None:
        row = {"at": int(time.time()), "kind": kind, "ok": bool(ok), "detail": _redact(detail)}
        with self._lock:
            self._log_rows.append(row)
            del self._log_rows[:-40]
            hist = self._read("history.json").get("rows") or []
            hist.append(row)
            self._write("history.json", {"rows": hist[-200:]})

    # ------------------------------------------------------------ storage
    def _path(self, name: str) -> Path:
        if self._dir is None:
            self._dir = data_dir(PLUGIN_ID)
        return self._dir / name

    def _read(self, name: str) -> dict[str, Any]:
        p = self._path(name)
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except Exception:
            return {}

    def _write(self, name: str, data: dict[str, Any]) -> None:
        p = self._path(name)
        tmp = p.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o600)
        tmp.replace(p)

    def _public_base(self) -> str:
        return str(self._settings.get("public_base") or DEFAULT_PUBLIC_BASE).strip().rstrip("/")

    def _redirect_uri(self) -> str:
        return self._public_base() + CALLBACK_PATH

    # ------------------------------------------------------------ OAuth
    def _meta(self) -> dict[str, Any]:
        cached = self._read("oauth_meta.json")
        if cached.get("fetched_at", 0) > time.time() - 86400 and cached.get("meta"):
            return cached["meta"]
        _, _, body = _http("GET", OAUTH_META_URL, headers={"Accept": "application/json"})
        meta = json.loads(body)
        self._write("oauth_meta.json", {"fetched_at": int(time.time()), "meta": meta})
        return meta

    def _client(self) -> dict[str, Any]:
        """Einmalige Registrierung (DCR). Neu nur, wenn sich die Rueckleitungsadresse aendert."""
        cl = self._read("client.json")
        if cl.get("client_id") and cl.get("redirect_uri") == self._redirect_uri():
            return cl
        meta = self._meta()
        payload = {
            "client_name": "botis3mpty",
            "redirect_uris": [self._redirect_uri()],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": " ".join(SCOPES),
        }
        try:
            _, _, body = _http("POST", meta["registration_endpoint"], data=json.dumps(payload).encode(),
                               headers={"Content-Type": "application/json", "Accept": "application/json"})
        except HttpError as e:
            self._event("dcr", False, {"http_status": e.status, "body": e.body[:600]})
            raise RuntimeError(f"TikTok-Registrierung abgelehnt (HTTP {e.status}): {e.body[:300]}") from None
        reg = json.loads(body)
        if not reg.get("client_id"):
            self._event("dcr", False, {"body": reg})
            raise RuntimeError("TikTok-Registrierung ohne client_id")
        cl = {"client_id": reg["client_id"], "redirect_uri": self._redirect_uri(), "registered_at": int(time.time()),
              "response": _redact(reg)}
        self._write("client.json", cl)
        self._event("dcr", True, {"client_id_suffix": str(reg["client_id"])[-6:], "redirect_uri": self._redirect_uri()})
        return cl

    def oauth_start(self) -> dict[str, Any]:
        meta = self._meta()
        cl = self._client()
        verifier = _b64url(secrets.token_bytes(48))
        challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
        state = _b64url(secrets.token_bytes(24))
        now = time.time()
        with self._lock:
            self._pending = {k: v for k, v in self._pending.items() if now - v["created"] < 600}
            self._pending[state] = {"verifier": verifier, "created": now}
        params = {
            "response_type": "code", "client_id": cl["client_id"], "redirect_uri": cl["redirect_uri"],
            "scope": " ".join(SCOPES), "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256", "resource": MCP_URL,
        }
        self._event("oauth_start", True, {"scopes": SCOPES})
        return {"ok": True, "url": meta["authorization_endpoint"] + "?" + urllib.parse.urlencode(params)}

    def _token_request(self, form: dict[str, str]) -> dict[str, Any]:
        meta = self._meta()
        _, _, body = _http("POST", meta["token_endpoint"], data=urllib.parse.urlencode(form).encode(),
                           headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
        data = json.loads(body)
        # TikTok packt Antworten teils in {"data": {...}}
        if isinstance(data.get("data"), dict) and not data.get("access_token"):
            data = {**data["data"], **{k: v for k, v in data.items() if k != "data"}}
        return data

    def _store_tokens(self, data: dict[str, Any], old: dict[str, Any] | None = None) -> dict[str, Any]:
        old = old or {}
        now = int(time.time())
        tok = {
            "access_token": data.get("access_token") or "",
            "refresh_token": data.get("refresh_token") or old.get("refresh_token") or "",
            "expires_at": now + int(data.get("expires_in") or 86400),
            "refresh_expires_at": now + int(data["refresh_expires_in"]) if data.get("refresh_expires_in") else old.get("refresh_expires_at", 0),
            "scope": data.get("scope") or old.get("scope") or "",
            "open_id": data.get("open_id") or old.get("open_id") or "",
            "saved_at": now,
        }
        self._write("tokens.json", tok)
        return tok

    def oauth_callback(self, query: dict[str, list[str]]) -> str:
        """Rueckleitung von TikTok. Liefert eine kleine HTML-Seite."""
        def page(ok: bool, title: str, text: str) -> str:
            color = "#38d39f" if ok else "#ff6b6b"
            return (f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                    f"<title>botis3mpty</title><body style='background:#0e1116;color:#e6e6e6;font:16px system-ui;padding:30px'>"
                    f"<h2 style='color:{color}'>{html.escape(title)}</h2><p>{html.escape(text)}</p>"
                    f"<p><a style='color:#4cc9f0' href='../../../botis3mpty'>Zur botis3mpty-Seite / back to botis3mpty</a></p></body>")
        g = lambda k: str((query.get(k) or [""])[0])
        state, code, err = g("state"), g("code"), g("error") or g("error_type")
        with self._lock:
            pend = self._pending.pop(state, None) if state else None
        if not pend or time.time() - pend["created"] > 600:
            self._event("oauth_callback", False, {"reason": "state ungueltig oder abgelaufen"})
            return page(False, "Anmeldung abgelehnt", "Ungueltige oder abgelaufene Anmeldung (state). Bitte auf der botis3mpty-Seite neu starten.")
        if err or not code:
            detail = {"error": err, "error_description": g("error_description")[:300]}
            self._event("oauth_callback", False, detail)
            return page(False, "TikTok hat die Anmeldung nicht bestaetigt", f"{err} {g('error_description')[:200]}".strip())
        cl = self._read("client.json")
        try:
            data = self._token_request({
                "grant_type": "authorization_code", "code": code, "redirect_uri": cl.get("redirect_uri", self._redirect_uri()),
                "client_id": cl.get("client_id", ""), "code_verifier": pend["verifier"], "resource": MCP_URL,
            })
        except HttpError as e:
            self._event("token", False, {"http_status": e.status, "body": e.body[:600]})
            return page(False, "Token-Abruf fehlgeschlagen", f"HTTP {e.status}: {e.body[:200]}")
        except Exception as e:
            self._event("token", False, {"error": str(e)[:300]})
            return page(False, "Token-Abruf fehlgeschlagen", str(e)[:200])
        if not data.get("access_token"):
            self._event("token", False, {"body": data})
            return page(False, "Token-Abruf fehlgeschlagen", "Antwort ohne access_token: " + json.dumps(_redact(data))[:200])
        tok = self._store_tokens(data)
        self._session_id = ""
        self._event("token", True, {"scope": tok["scope"], "expires_at": tok["expires_at"]})
        self._refresh_status()
        self._log("TikTok-Anmeldung erfolgreich, Rechte: " + (tok["scope"] or "(keine Angabe)"))
        threading.Thread(target=self._safe_discover, daemon=True, name="botis3mpty-discover").start()
        return page(True, "Mit TikTok verbunden", "Die Werkzeugliste wird jetzt geladen. Du kannst dieses Fenster schliessen.")

    def _access_token(self) -> str:
        tok = self._read("tokens.json")
        if not tok.get("access_token"):
            raise RuntimeError("Nicht mit TikTok verbunden")
        if tok.get("expires_at", 0) - 120 > time.time():
            return tok["access_token"]
        if not tok.get("refresh_token"):
            raise RuntimeError("Zugang abgelaufen, bitte neu verbinden")
        cl = self._read("client.json")
        try:
            data = self._token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cl.get("client_id", ""), "resource": MCP_URL})
        except HttpError as e:
            self._event("refresh", False, {"http_status": e.status, "body": e.body[:400]})
            if e.status in (400, 401):
                raise RuntimeError("Zugang abgelaufen oder widerrufen, bitte neu verbinden") from None
            raise RuntimeError(f"Token-Erneuerung fehlgeschlagen (HTTP {e.status})") from None
        if not data.get("access_token"):
            self._event("refresh", False, {"body": data})
            raise RuntimeError("Token-Erneuerung ohne access_token")
        tok = self._store_tokens(data, tok)
        self._session_id = ""
        self._event("refresh", True, {"expires_at": tok["expires_at"]})
        return tok["access_token"]

    def disconnect(self) -> dict[str, Any]:
        tok = self._read("tokens.json")
        cl = self._read("client.json")
        revoked = None
        if tok.get("access_token"):
            try:
                meta = self._meta()
                form = {"token": tok.get("refresh_token") or tok["access_token"], "client_id": cl.get("client_id", "")}
                _http("POST", meta["revocation_endpoint"], data=urllib.parse.urlencode(form).encode(),
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
                revoked = True
            except Exception as e:
                revoked = False
                self._event("revoke", False, {"error": str(e)[:200]})
        try:
            self._path("tokens.json").unlink()
        except FileNotFoundError:
            pass
        self._session_id = ""
        self._event("disconnect", True, {"revoked_at_tiktok": revoked})
        self._status("running", "Nicht mit TikTok verbunden")
        return {"ok": True, "revoked": revoked}

    # ------------------------------------------------------------ MCP (Streamable HTTP, JSON-RPC)
    def _rpc(self, method: str, params: dict[str, Any] | None = None, notify: bool = False) -> dict[str, Any]:
        at = self._access_token()
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            msg["id"] = secrets.randbelow(10**9)
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "Authorization": "Bearer " + at, "MCP-Protocol-Version": MCP_PROTOCOL}
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        t0 = time.time()
        status, hdrs, body = _http("POST", MCP_URL, data=json.dumps(msg).encode(), headers=headers, timeout=40)
        if hdrs.get("mcp-session-id"):
            self._session_id = hdrs["mcp-session-id"]
        if notify:
            return {}
        result: dict[str, Any] | None = None
        if "text/event-stream" in hdrs.get("content-type", ""):
            for line in body.splitlines():
                if line.startswith("data:"):
                    try:
                        obj = json.loads(line[5:].strip())
                    except Exception:
                        continue
                    if obj.get("id") == msg["id"]:
                        result = obj
        else:
            result = json.loads(body) if body.strip() else {}
        result = result or {}
        result["_ms"] = int((time.time() - t0) * 1000)
        return result

    def _ensure_session(self) -> dict[str, Any]:
        if self._session_id:
            return {}
        init = self._rpc("initialize", {"protocolVersion": MCP_PROTOCOL, "capabilities": {},
                                        "clientInfo": {"name": "botis3mpty", "version": PLUGIN_VERSION}})
        if init.get("error"):
            raise RuntimeError("MCP initialize: " + json.dumps(init["error"])[:300])
        try:
            self._rpc("notifications/initialized", None, notify=True)
        except Exception:
            pass
        return init

    def _safe_discover(self) -> None:
        try:
            self.discover()
        except Exception as e:
            self._event("tools_list", False, {"error": str(e)[:300]})

    def discover(self) -> dict[str, Any]:
        try:
            init = self._ensure_session()
            tools: list[dict[str, Any]] = []
            cursor = None
            for _ in range(10):
                res = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
                if res.get("error"):
                    raise RuntimeError("tools/list: " + json.dumps(res["error"])[:300])
                r = res.get("result") or {}
                tools.extend(r.get("tools") or [])
                cursor = r.get("nextCursor")
                if not cursor:
                    break
        except HttpError as e:
            self._session_id = ""
            self._event("tools_list", False, {"http_status": e.status, "body": e.body[:600]})
            raise RuntimeError(f"MCP-Server: HTTP {e.status} {e.body[:200]}") from None
        server = (init.get("result") or {}).get("serverInfo") if init else None
        slim = [{"name": t.get("name"), "description": str(t.get("description") or "")[:600],
                 "inputSchema": t.get("inputSchema") or {}, "write": _is_write_tool(t.get("name", ""))} for t in tools]
        saved = {"checked_at": int(time.time()), "server": server or self._read("tools.json").get("server"), "tools": slim}
        self._write("tools.json", saved)
        names = {t["name"] for t in slim}
        self._event("tools_list", True, {"count": len(slim), "key_tools": {k: (k in names) for k in KEY_TOOLS}})
        return {"ok": True, **saved}

    def _tool_raw(self, name: str, args: dict[str, Any], allow_write: bool = False) -> dict[str, Any]:
        """MCP-Werkzeug aufrufen. Schreiben nur, wenn ausdruecklich erlaubt und nur das Antwort-Werkzeug."""
        if _is_write_tool(name) and not (allow_write and name == REPLY_TOOL):
            raise RuntimeError("Schreibendes Werkzeug nicht erlaubt: " + name)
        try:
            self._ensure_session()
            res = self._rpc("tools/call", {"name": name, "arguments": args or {}})
        except HttpError as e:
            self._session_id = ""
            if e.status in (401, 404) and not allow_write:
                # Sitzung abgelaufen: einmal neu verbinden (nur bei lesenden Aufrufen)
                self._ensure_session()
                res = self._rpc("tools/call", {"name": name, "arguments": args or {}})
            else:
                raise RuntimeError(f"MCP HTTP {e.status}: {e.body[:200]}") from None
        if res.get("error"):
            return {"ok": False, "rpc_error": res["error"], "error": json.dumps(res["error"])[:300], "ms": res.get("_ms")}
        result = res.get("result") or {}
        content = result.get("content") or []
        text = "\n".join(str(c.get("text") or "") for c in content if isinstance(c, dict) and c.get("type") == "text")
        parsed: Any = result.get("structuredContent")
        if parsed is None:
            try:
                parsed = json.loads(text) if text.strip().startswith(("{", "[")) else None
            except Exception:
                parsed = None
        return {"ok": not result.get("isError"), "parsed": parsed, "text": text[:20000], "ms": res.get("_ms"),
                "error": (text[:300] if result.get("isError") else "")}

    def call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        tools = {t["name"]: t for t in (self._read("tools.json").get("tools") or [])}
        if name not in tools:
            return {"ok": False, "error": "Werkzeug unbekannt, bitte zuerst die Werkzeugliste laden"}
        if _is_write_tool(name):
            # G0: kein Schreibzugriff. Der Antworttest kommt als eigener, einzeln freigegebener Schritt.
            return {"ok": False, "error": "Schreibende Werkzeuge sind im Machbarkeitstest gesperrt"}
        try:
            self._ensure_session()
            res = self._rpc("tools/call", {"name": name, "arguments": args or {}})
        except HttpError as e:
            self._session_id = ""
            self._event("tool:" + name, False, {"http_status": e.status, "body": e.body[:600]})
            return {"ok": False, "error": f"HTTP {e.status}", "body": e.body[:600]}
        except Exception as e:
            self._event("tool:" + name, False, {"error": str(e)[:300]})
            return {"ok": False, "error": str(e)[:300]}
        if res.get("error"):
            self._event("tool:" + name, False, {"rpc_error": res["error"], "ms": res.get("_ms")})
            return {"ok": False, "error": res["error"], "ms": res.get("_ms")}
        result = res.get("result") or {}
        is_err = bool(result.get("isError"))
        content = result.get("content") or []
        text = "\n".join(str(c.get("text") or "") for c in content if isinstance(c, dict) and c.get("type") == "text")
        parsed: Any = None
        try:
            parsed = json.loads(text) if text.strip().startswith(("{", "[")) else None
        except Exception:
            parsed = None
        # Ergebnis nur gekuerzt protokollieren (kann Kommentartexte fremder Nutzer enthalten).
        self._event("tool:" + name, not is_err, {"ms": res.get("_ms"), "chars": len(text), "args": args})
        return {"ok": not is_err, "ms": res.get("_ms"), "result": _redact(parsed) if parsed is not None else text[:20000],
                "structured": _redact(result.get("structuredContent")) if result.get("structuredContent") else None}

    # ------------------------------------------------------------ UI / API
    def manager_html(self) -> str:
        return PAGE.read_text(encoding="utf-8")

    def snapshot(self) -> dict[str, Any]:
        tok = self._read("tokens.json")
        cl = self._read("client.json")
        tools = self._read("tools.json")
        names = {t.get("name") for t in tools.get("tools") or []}
        granted = [s for s in str(tok.get("scope") or "").replace(",", " ").split() if s]
        meta = self._read("oauth_meta.json").get("meta") or {}
        offered = meta.get("scopes_supported") or []
        with self._lock:
            events = list(self._log_rows[-25:])
        if not events:
            events = (self._read("history.json").get("rows") or [])[-25:]
        return {
            "ok": True, "version": PLUGIN_VERSION, "redirect_uri": self._redirect_uri(), "mcp_url": MCP_URL,
            "client_registered": bool(cl.get("client_id")), "client_registered_at": cl.get("registered_at"),
            "connected": bool(tok.get("access_token")), "expires_at": tok.get("expires_at"),
            "refresh_expires_at": tok.get("refresh_expires_at"), "open_id_suffix": str(tok.get("open_id") or "")[-6:],
            "requested_scopes": SCOPES, "granted_scopes": granted, "offered_scopes": offered,
            "brand_insights_offered": "biz.brand.insights" in offered,
            "tools_checked_at": tools.get("checked_at"), "server": tools.get("server"),
            "tools": [{**t, "write": _is_write_tool(t.get("name", ""))} for t in tools.get("tools") or []], "key_tools": {k: (k in names) for k in KEY_TOOLS},
            "events": events, "reply_tool": REPLY_TOOL,
        }

    def api(self, method: str, path: str, query: dict[str, list[str]] | None = None, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        body = body if isinstance(body, dict) else {}
        path = "/" + path.strip("/")
        try:
            if method == "GET" and path == "/state":
                return 200, {**self.snapshot(), **self.assistant_snapshot()}
            if method == "POST" and path == "/config":
                res = self.save_cfg(body)
                self._refresh_status()
                return 200, res
            if method == "POST" and path == "/poll":
                return 200, self.poll()
            if method == "POST" and path == "/stop":
                res = self.emergency_stop()
                self._refresh_status()
                return 200, res
            if method == "POST" and path.startswith("/item/"):
                return 200, self.item_action(path[len("/item/"):], body)
            if method == "POST" and path == "/oauth/start":
                return 200, self.oauth_start()
            if method == "POST" and path == "/discover":
                return 200, self.discover()
            if method == "POST" and path == "/tool":
                args = body.get("args") or {}
                if not isinstance(args, dict):
                    return 400, {"ok": False, "error": "args muss ein JSON-Objekt sein"}
                return 200, self.call_tool(str(body.get("name") or ""), args)
            if method == "POST" and path == "/disconnect":
                return 200, self.disconnect()
        except HttpError as e:
            self._event("api" + path, False, {"http_status": e.status, "body": e.body[:400]})
            return 200, {"ok": False, "error": f"HTTP {e.status}: {e.body[:300]}"}
        except Exception as e:
            return 200, {"ok": False, "error": str(e)[:400]}
        return 404, {"ok": False, "error": "unbekannter Pfad"}


def create_plugin() -> Botis3mptyPlugin:
    return Botis3mptyPlugin()
