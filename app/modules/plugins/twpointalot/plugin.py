from __future__ import annotations

"""TWPointalot - Twitch-Kanalpunkte fuer godisalotachat.

- liest alle Kanalpunkte-Belohnungen (auch die im Twitch-Dashboard angelegten)
- legt eigene Belohnungen an, bearbeitet und loescht sie (nur app-eigene, Twitch-Regel)
- empfaengt Einloesungen und Kategoriewechsel live per EventSub-WebSocket
- blendet app-eigene Belohnungen je nach Twitch-Kategorie ein/aus (oder pausiert sie)
- sendet pro Belohnung optional eine Chatnachricht in den Twitch-Chat (nie ueber die Bruecke)
- meldet jede Einloesung als Twitch-Ereignis "channel_points" an w3bbrows3r
"""

import asyncio
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

try:
    import websockets
except Exception:  # pragma: no cover
    websockets = None

from data.paths import data_dir
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin

PLUGIN_ID = "twpointalot"
PLUGIN_VERSION = "0.1"
HELIX = "https://api.twitch.tv/helix"
EVENTSUB_URL = "wss://eventsub.wss.twitch.tv/ws"
REQUIRED_SCOPES = ("channel:read:redemptions", "channel:manage:redemptions")
DATA_ROOT = data_dir(PLUGIN_ID)
CONFIG_FILE = DATA_ROOT / "rewards.json"          # lokale Zusatz-Einstellungen pro Belohnung
CACHE_FILE = DATA_ROOT / "rewards_cache.json"     # letzter Stand von Twitch (fuer Auswahllisten)
LOG_FILE = DATA_ROOT / "redemptions.jsonl"        # Verlauf der Einloesungen
REWARD_FIELDS = (
    "title", "cost", "prompt", "is_enabled", "background_color", "is_user_input_required",
    "is_max_per_stream_enabled", "max_per_stream", "is_max_per_user_per_stream_enabled", "max_per_user_per_stream",
    "is_global_cooldown_enabled", "global_cooldown_seconds", "is_paused", "should_redemptions_skip_request_queue",
)
CONFIG_DEFAULT = {
    "games": [],               # [{"id": "...", "name": "..."}]; leer = immer sichtbar
    "hide_mode": "disable",    # disable = ausblenden, pause = sichtbar aber nicht einloesbar
    "chat_enabled": False,
    "chat_template": "{user} hat {reward} eingeloest: {input}",
    "input_pattern": "",       # optionaler regulaerer Ausdruck fuer die Eingabe
    "refund_invalid": False,   # bei ungueltiger Eingabe Punkte zurueck (nur app-eigene)
    "invalid_reply": "@{user}, deine Eingabe \"{input}\" passt nicht - Punkte gibt es zurueck.",
}


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on", "ja"}


class TwitchApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"Twitch {status}: {message}")
        self.status = status
        self.message = message


class _Handler(BaseHTTPRequestHandler):
    server_version = "TWPointalot/" + PLUGIN_VERSION

    def log_message(self, *args: Any) -> None:
        pass

    @property
    def plugin(self) -> "TWPointalotPlugin":
        return self.server.plugin  # type: ignore[attr-defined]

    def _json(self, status: int, value: Any) -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        try:
            data = json.loads(self.rfile.read(min(length, 1_000_000)).decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _run(self, fn, *args: Any) -> None:
        try:
            self._json(200, {"ok": True, **(fn(*args) or {})})
        except TwitchApiError as exc:
            self._json(200, {"ok": False, "error": exc.message, "status": exc.status})
        except ValueError as exc:
            self._json(200, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._json(500, {"ok": False, "error": str(exc)})

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path.rstrip("/")
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if path in ("/api/state", "/twpointalot/api/state"):
            return self._json(200, {"ok": True, **self.plugin.state_snapshot()})
        if path in ("/api/rewards", "/twpointalot/api/rewards"):
            return self._json(200, {"ok": True, "rewards": self.plugin.reward_catalog()})
        if path in ("/api/categories", "/twpointalot/api/categories"):
            return self._run(lambda: {"categories": self.plugin.search_categories(str((query.get("q") or [""])[0]))})
        return self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path.rstrip("/")
        if path.startswith("/twpointalot"):
            path = path[len("/twpointalot"):]
        body = self._body()
        if path == "/api/refresh":
            return self._run(lambda: {"rewards": self.plugin.refresh_rewards(apply=True)})
        if path == "/api/rewards":
            return self._run(lambda: {"reward": self.plugin.create_reward(body)})
        m = re.fullmatch(r"/api/rewards/([^/]+)(/delete|/config)?", path)
        if m:
            reward_id, action = urllib.parse.unquote(m.group(1)), m.group(2) or ""
            if action == "/delete":
                return self._run(lambda: self.plugin.delete_reward(reward_id))
            if action == "/config":
                return self._run(lambda: {"config": self.plugin.save_reward_config(reward_id, body)})
            return self._run(lambda: {"reward": self.plugin.update_reward(reward_id, body)})
        return self._json(404, {"ok": False, "error": "not found"})


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port: int, plugin: "TWPointalotPlugin") -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.plugin = plugin


class TWPointalotPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"TWPointalot ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Twitch-Kanalpunkte: Belohnungen verwalten, Einloesungen empfangen"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._settings: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._server: _Server | None = None
        self._server_thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._token_cache: tuple[float, str, str, list[str]] = (0.0, "", "", [])
        self._broadcaster: dict[str, str] = {}
        self._rewards: list[dict[str, Any]] = []
        self._manageable: set[str] = set()
        self._config: dict[str, dict[str, Any]] = {}
        self._game: dict[str, str] = {"id": "", "name": ""}
        self._connected = False
        self._session_id = ""
        self._last_error = ""
        self._last_redemption: dict[str, Any] = {}
        self._seen_redemptions: dict[str, float] = {}
        self._gen = 0
        self._reconnecting = False

    # ------------------------------------------------------------------ settings
    def default_settings(self) -> dict[str, Any]:
        return {"enabled": True, "port": 17901, "apply_categories": True}

    def settings_schema(self) -> list[dict[str, Any]]:
        return [
            {"key": "enabled", "tab": "Allgemein", "tab_en": "General", "label": "Plugin aktiv", "label_en": "Plugin enabled", "type": "bool"},
            {"key": "apply_categories", "tab": "Allgemein", "tab_en": "General", "label": "Belohnungen je nach Twitch-Kategorie ein-/ausblenden", "label_en": "Show/hide rewards by Twitch category", "type": "bool"},
            {"key": "port", "tab": "Allgemein", "tab_en": "General", "label": "Interner Port", "label_en": "Internal port", "type": "number", "min": 1024, "max": 65535},
            {"key": "scope_hint", "tab": "Allgemein", "tab_en": "General", "label": "Benoetigte Twitch-Rechte (Hauptkonto)", "label_en": "Required Twitch scopes (main account)", "readonly": True, "placeholder": " ".join(REQUIRED_SCOPES)},
        ]

    # ------------------------------------------------------------------ lifecycle
    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self.stop()
        self._host = host
        self._settings = {**self.default_settings(), **dict(settings or {})}
        self._config = {str(k): {**CONFIG_DEFAULT, **v} for k, v in _read_json(CONFIG_FILE, {}).items() if isinstance(v, dict)}
        cache = _read_json(CACHE_FILE, {})
        if isinstance(cache, dict):
            self._rewards = [r for r in cache.get("rewards") or [] if isinstance(r, dict)]
            self._manageable = {str(x) for x in cache.get("manageable") or []}
            self._game = dict(cache.get("game") or self._game)
        if not _as_bool(self._settings.get("enabled"), True):
            host.set_status(PLUGIN_ID, PluginStatus("stopped", "Deaktiviert"))
            return
        port = int(self._settings.get("port") or 17901)
        try:
            self._server = _Server(port, self)
            self._server_thread = threading.Thread(target=self._server.serve_forever, daemon=True, name="twpointalot-http")
            self._server_thread.start()
        except OSError as exc:
            self._log(f"Interner Webserver auf Port {port} nicht startbar: {exc}")
        self._stop.clear()
        self._gen += 1
        self._thread = threading.Thread(target=self._thread_main, args=(self._gen,), daemon=True, name="twpointalot-eventsub")
        self._thread.start()
        self._status("connecting", "Verbinde mit Twitch ...")

    def _alive(self, gen: int) -> bool:
        return not self._stop.is_set() and gen == self._gen

    def stop(self, *args: Any, **kwargs: Any) -> None:
        self._stop.set()
        self._gen += 1
        loop = self._loop
        if loop is not None:
            try:
                loop.call_soon_threadsafe(lambda: None)
            except Exception:
                pass
        server, self._server = self._server, None
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive() and kwargs.get("wait"):
            thread.join(timeout=float(kwargs.get("timeout") or 3.0))
        self._connected = False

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

    # ------------------------------------------------------------------ auth / helix
    def _auth(self, force: bool = False) -> tuple[str, str, list[str]]:
        """(client_id, main_access_token, scopes) des Twitch-Hauptkontos."""
        ts, cid, token, scopes = self._token_cache
        if not force and token and time.time() - ts < 300:
            return cid, token, scopes
        cfg = {}
        if self._host is not None:
            getter = getattr(self._host, "platform_settings", None)
            cfg = getter("twitch") if callable(getter) else {}
        cid = str(cfg.get("client_id") or "").strip()
        token = str(cfg.get("main_access_token") or "").strip().removeprefix("oauth:")
        if not cid or not token:
            raise TwitchApiError(401, "Twitch-Hauptkonto ist nicht verbunden")
        scopes: list[str] = []
        try:
            req = urllib.request.Request("https://id.twitch.tv/oauth2/validate", headers={"Authorization": "OAuth " + token})
            with urllib.request.urlopen(req, timeout=10) as resp:
                info = json.loads(resp.read().decode("utf-8") or "{}")
            scopes = [str(s) for s in info.get("scopes") or []]
            if info.get("user_id") and not self._broadcaster.get("id"):
                self._broadcaster = {"id": str(info.get("user_id")), "login": str(info.get("login") or "")}
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and not force:
                return self._auth(force=True)
            raise TwitchApiError(exc.code, "Twitch-Token ungueltig - bitte Hauptkonto neu verbinden")
        self._token_cache = (time.time(), cid, token, scopes)
        return cid, token, scopes

    def missing_scopes(self) -> list[str]:
        try:
            _, _, scopes = self._auth(force=True)
        except TwitchApiError:
            return list(REQUIRED_SCOPES)
        return [s for s in REQUIRED_SCOPES if s not in scopes]

    def _helix(self, method: str, path: str, params: dict[str, Any] | None = None, body: Any = None, _retry: bool = True) -> dict[str, Any]:
        cid, token, _ = self._auth()
        url = HELIX + path
        if params:
            url += "?" + urllib.parse.urlencode([(k, v) for k, v in params.items() if v not in (None, "")], doseq=True)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Client-Id": cid, "Authorization": "Bearer " + token, "Content-Type": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8") or "{}").get("message") or exc.reason
            except Exception:
                detail = str(exc.reason)
            if exc.code == 401 and _retry:
                self._token_cache = (0.0, "", "", [])
                self._auth(force=True)
                return self._helix(method, path, params, body, _retry=False)
            raise TwitchApiError(exc.code, str(detail))
        except urllib.error.URLError as exc:
            raise TwitchApiError(0, f"Twitch nicht erreichbar: {exc.reason}")

    def _broadcaster_id(self) -> str:
        if not self._broadcaster.get("id"):
            self._auth(force=True)
        if not self._broadcaster.get("id"):
            data = self._helix("GET", "/users").get("data") or []
            if data:
                self._broadcaster = {"id": str(data[0]["id"]), "login": str(data[0].get("login") or "")}
        bid = self._broadcaster.get("id") or ""
        if not bid:
            raise TwitchApiError(401, "Twitch-Kanal unbekannt")
        return bid

    # ------------------------------------------------------------------ rewards
    def refresh_rewards(self, apply: bool = False) -> list[dict[str, Any]]:
        bid = self._broadcaster_id()
        rewards = self._helix("GET", "/channel_points/custom_rewards", {"broadcaster_id": bid}).get("data") or []
        own = self._helix("GET", "/channel_points/custom_rewards", {"broadcaster_id": bid, "only_manageable_rewards": "true"}).get("data") or []
        with self._lock:
            self._rewards = [r for r in rewards if isinstance(r, dict)]
            self._manageable = {str(r.get("id")) for r in own if isinstance(r, dict)}
            self._save_cache()
        self._finish_adoptions()
        if apply:
            self.apply_category()
        return self.reward_catalog()

    def _finish_adoptions(self) -> None:
        """Uebernommene Kopie bekommt ihren Originaltitel, sobald das Original bei Twitch geloescht ist."""
        with self._lock:
            pending = [(rid, str(cfg.get("pending_title") or "")) for rid, cfg in self._config.items()
                       if cfg.get("pending_title") and rid in self._manageable]
            titles = {str(r.get("id")): str(r.get("title") or "").casefold() for r in self._rewards}
        for rid, title in pending:
            if any(t == title.casefold() for other, t in titles.items() if other != rid):
                continue
            try:
                self._helix("PATCH", "/channel_points/custom_rewards", {"broadcaster_id": self._broadcaster_id(), "id": rid}, {"title": title})
            except TwitchApiError as exc:
                self._log(f"Uebernahme {title}: Umbenennen fehlgeschlagen: {exc}")
                continue
            with self._lock:
                self._config.get(rid, {}).pop("pending_title", None)
                _atomic_json(CONFIG_FILE, self._config)
                for r in self._rewards:
                    if str(r.get("id")) == rid:
                        r["title"] = title
                self._save_cache()
            self._log(f"Uebernahme abgeschlossen: {title}")

    def adopt_reward(self, reward_id: str) -> dict[str, Any]:
        """Dashboard-Belohnung als app-eigene Kopie neu anlegen (Twitch erlaubt sonst kein Aendern)."""
        if reward_id in self._manageable:
            raise ValueError("Diese Belohnung gehoert bereits zum Tool")
        old = next((r for r in self._rewards if str(r.get("id")) == reward_id), None)
        if old is None:
            raise ValueError("Belohnung nicht gefunden")
        title = str(old.get("title") or "").strip()
        mps = old.get("max_per_stream_setting") or {}
        mpu = old.get("max_per_user_per_stream_setting") or {}
        gcd = old.get("global_cooldown_setting") or {}
        body = {
            "title": (title[:41] + " NEU").strip(), "cost": int(old.get("cost") or 1), "prompt": str(old.get("prompt") or ""),
            "is_enabled": bool(old.get("is_enabled")), "background_color": str(old.get("background_color") or ""),
            "is_user_input_required": bool(old.get("is_user_input_required")),
            "is_max_per_stream_enabled": bool(mps.get("is_enabled")), "max_per_stream": int(mps.get("max_per_stream") or 0),
            "is_max_per_user_per_stream_enabled": bool(mpu.get("is_enabled")), "max_per_user_per_stream": int(mpu.get("max_per_user_per_stream") or 0),
            "is_global_cooldown_enabled": bool(gcd.get("is_enabled")), "global_cooldown_seconds": int(gcd.get("global_cooldown_seconds") or 0),
            "should_redemptions_skip_request_queue": bool(old.get("should_redemptions_skip_request_queue")),
        }
        body = {k: v for k, v in body.items() if not (k in ("max_per_stream", "max_per_user_per_stream", "global_cooldown_seconds") and not v)}
        if not body["background_color"]:
            body.pop("background_color")
        data = self._helix("POST", "/channel_points/custom_rewards", {"broadcaster_id": self._broadcaster_id()}, body).get("data") or []
        reward = data[0] if data else {}
        new_id = str(reward.get("id") or "")
        if new_id:
            with self._lock:
                cfg = {**CONFIG_DEFAULT, **self._config.get(reward_id, {})}
                cfg["pending_title"] = title
                cfg["replaces"] = reward_id
                self._config[new_id] = cfg
                _atomic_json(CONFIG_FILE, self._config)
        self._log(f"Belohnung uebernommen: {title} -> neue Kopie {new_id}")
        self.refresh_rewards(apply=True)
        return reward

    def refresh_game(self) -> dict[str, str]:
        bid = self._broadcaster_id()
        data = self._helix("GET", "/channels", {"broadcaster_id": bid}).get("data") or []
        if data:
            self._set_game(str(data[0].get("game_id") or ""), str(data[0].get("game_name") or ""))
        return dict(self._game)

    def _set_game(self, game_id: str, game_name: str) -> bool:
        with self._lock:
            changed = game_id != self._game.get("id")
            self._game = {"id": game_id, "name": game_name}
            self._save_cache()
        if changed:
            self._log(f"Twitch-Kategorie: {game_name or '-'} ({game_id or '-'})")
        return changed

    def _save_cache(self) -> None:
        _atomic_json(CACHE_FILE, {"rewards": self._rewards, "manageable": sorted(self._manageable), "game": self._game, "saved_at": time.time()})

    def reward_catalog(self) -> list[dict[str, Any]]:
        """Kompakte Liste fuer Auswahlfelder (w3bbrows3r usw.)."""
        with self._lock:
            out = []
            for r in self._rewards:
                rid = str(r.get("id") or "")
                out.append({
                    "id": rid, "title": str(r.get("title") or ""), "cost": r.get("cost"), "prompt": r.get("prompt") or "",
                    "is_enabled": bool(r.get("is_enabled")), "is_paused": bool(r.get("is_paused")),
                    "is_user_input_required": bool(r.get("is_user_input_required")),
                    "background_color": r.get("background_color") or "",
                    "image": ((r.get("image") or r.get("default_image") or {}) or {}).get("url_4x") or "",
                    "custom_image": bool(r.get("image")),
                    "should_redemptions_skip_request_queue": bool(r.get("should_redemptions_skip_request_queue")),
                    "is_max_per_stream_enabled": bool((r.get("max_per_stream_setting") or {}).get("is_enabled")),
                    "max_per_stream": int((r.get("max_per_stream_setting") or {}).get("max_per_stream") or 0),
                    "is_max_per_user_per_stream_enabled": bool((r.get("max_per_user_per_stream_setting") or {}).get("is_enabled")),
                    "max_per_user_per_stream": int((r.get("max_per_user_per_stream_setting") or {}).get("max_per_user_per_stream") or 0),
                    "is_global_cooldown_enabled": bool((r.get("global_cooldown_setting") or {}).get("is_enabled")),
                    "global_cooldown_seconds": int((r.get("global_cooldown_setting") or {}).get("global_cooldown_seconds") or 0),
                    "redeemed_current_stream": r.get("redemptions_redeemed_current_stream"),
                    "manageable": rid in self._manageable,
                    "config": {**CONFIG_DEFAULT, **self._config.get(rid, {})},
                })
            return sorted(out, key=lambda x: (int(x.get("cost") or 0), x["title"].casefold()))

    def _reward_body(self, raw: dict[str, Any], creating: bool) -> dict[str, Any]:
        body: dict[str, Any] = {}
        for key in REWARD_FIELDS:
            if key in raw:
                body[key] = raw[key]
        if creating:
            body.pop("is_paused", None)
            if not str(body.get("title") or "").strip():
                raise ValueError("Titel fehlt")
            if int(body.get("cost") or 0) < 1:
                raise ValueError("Kosten muessen mindestens 1 sein")
        if "title" in body:
            body["title"] = str(body["title"]).strip()[:45]
        if "prompt" in body:
            body["prompt"] = str(body["prompt"] or "")[:200]
        if "background_color" in body:
            color = str(body["background_color"] or "").strip().upper()
            if re.fullmatch(r"#[0-9A-F]{6}", color):
                body["background_color"] = color
            else:
                body.pop("background_color")
        for key in ("is_enabled", "is_paused", "is_user_input_required", "is_max_per_stream_enabled",
                    "is_max_per_user_per_stream_enabled", "is_global_cooldown_enabled", "should_redemptions_skip_request_queue"):
            if key in body:
                body[key] = _as_bool(body[key])
        for key in ("cost", "max_per_stream", "max_per_user_per_stream", "global_cooldown_seconds"):
            if key in body:
                body[key] = max(0, int(body[key] or 0))
        return body

    def create_reward(self, raw: dict[str, Any]) -> dict[str, Any]:
        body = self._reward_body(raw, creating=True)
        data = self._helix("POST", "/channel_points/custom_rewards", {"broadcaster_id": self._broadcaster_id()}, body).get("data") or []
        reward = data[0] if data else {}
        if isinstance(raw.get("config"), dict) and reward.get("id"):
            self.save_reward_config(str(reward["id"]), raw["config"])
        self.refresh_rewards(apply=True)
        self._log(f"Belohnung angelegt: {reward.get('title')} ({reward.get('cost')})")
        return reward

    def update_reward(self, reward_id: str, raw: dict[str, Any]) -> dict[str, Any]:
        if isinstance(raw.get("config"), dict):
            self.save_reward_config(reward_id, raw["config"])
        body = self._reward_body(raw, creating=False)
        reward: dict[str, Any] = {}
        if body:
            self._require_manageable(reward_id)
            data = self._helix("PATCH", "/channel_points/custom_rewards", {"broadcaster_id": self._broadcaster_id(), "id": reward_id}, body).get("data") or []
            reward = data[0] if data else {}
        self.refresh_rewards(apply=True)
        return reward

    def delete_reward(self, reward_id: str) -> dict[str, Any]:
        self._require_manageable(reward_id)
        self._helix("DELETE", "/channel_points/custom_rewards", {"broadcaster_id": self._broadcaster_id(), "id": reward_id})
        with self._lock:
            self._config.pop(reward_id, None)
            _atomic_json(CONFIG_FILE, self._config)
        self.refresh_rewards()
        self._log(f"Belohnung geloescht: {reward_id}")
        return {"deleted": reward_id}

    def _require_manageable(self, reward_id: str) -> None:
        if reward_id not in self._manageable:
            raise ValueError("Diese Belohnung wurde im Twitch-Dashboard angelegt. Twitch erlaubt Aendern/Loeschen nur fuer Belohnungen, die dieses Tool angelegt hat.")

    def save_reward_config(self, reward_id: str, raw: dict[str, Any]) -> dict[str, Any]:
        current = {**CONFIG_DEFAULT, **self._config.get(reward_id, {})}
        if "games" in raw:
            games = []
            for g in raw.get("games") or []:
                if isinstance(g, dict) and str(g.get("id") or "").strip():
                    games.append({"id": str(g["id"]).strip(), "name": str(g.get("name") or "")[:120]})
            current["games"] = games
        if "hide_mode" in raw:
            current["hide_mode"] = "pause" if str(raw.get("hide_mode")) == "pause" else "disable"
        for key in ("chat_enabled", "refund_invalid"):
            if key in raw:
                current[key] = _as_bool(raw.get(key))
        for key, limit in (("chat_template", 480), ("invalid_reply", 480), ("input_pattern", 300)):
            if key in raw:
                current[key] = str(raw.get(key) or "")[:limit]
        if current["input_pattern"]:
            try:
                re.compile(current["input_pattern"])
            except re.error as exc:
                raise ValueError(f"Eingabemuster ungueltig: {exc}")
        with self._lock:
            self._config[reward_id] = current
            _atomic_json(CONFIG_FILE, self._config)
        if "games" in raw or "hide_mode" in raw:
            try:
                self.apply_category()
            except TwitchApiError as exc:
                self._log(f"Kategorie-Abgleich fehlgeschlagen: {exc}")
        return current

    def search_categories(self, query: str) -> list[dict[str, str]]:
        query = query.strip()
        if not query:
            return []
        data = self._helix("GET", "/search/categories", {"query": query, "first": 20}).get("data") or []
        return [{"id": str(x.get("id")), "name": str(x.get("name") or ""), "box_art_url": str(x.get("box_art_url") or "")} for x in data]

    # ------------------------------------------------------------------ category visibility
    def apply_category(self) -> list[str]:
        """App-eigene Belohnungen mit Spiel-Liste an die aktuelle Kategorie anpassen."""
        if not _as_bool(self._settings.get("apply_categories"), True):
            return []
        changes: list[str] = []
        with self._lock:
            game_id = str(self._game.get("id") or "")
            todo = []
            for r in self._rewards:
                rid = str(r.get("id") or "")
                cfg = self._config.get(rid) or {}
                games = [str(g.get("id")) for g in cfg.get("games") or [] if isinstance(g, dict)]
                if not games or rid not in self._manageable:
                    continue
                active = game_id in games
                if cfg.get("hide_mode") == "pause":
                    want = {"is_paused": not active}
                    if not r.get("is_enabled"):
                        want["is_enabled"] = True
                else:
                    want = {"is_enabled": active}
                    if r.get("is_paused"):
                        want["is_paused"] = False
                if any(bool(r.get(k)) != v for k, v in want.items()):
                    todo.append((rid, str(r.get("title") or rid), want))
        if not todo:
            return changes
        bid = self._broadcaster_id()
        for rid, title, want in todo:
            try:
                self._helix("PATCH", "/channel_points/custom_rewards", {"broadcaster_id": bid, "id": rid}, want)
                changes.append(f"{title}: {want}")
            except TwitchApiError as exc:
                self._log(f"Belohnung {title} nicht umgeschaltet: {exc}")
        if changes:
            self._log("Kategorie " + (self._game.get("name") or "-") + " -> " + "; ".join(changes))
            try:
                self.refresh_rewards()
            except TwitchApiError:
                pass
        return changes

    # ------------------------------------------------------------------ redemptions
    def handle_redemption(self, event: dict[str, Any]) -> None:
        rid = str(event.get("id") or "")
        now = time.time()
        with self._lock:
            for key, ts in list(self._seen_redemptions.items()):
                if now - ts > 600:
                    self._seen_redemptions.pop(key, None)
            if rid and rid in self._seen_redemptions:
                return
            if rid:
                self._seen_redemptions[rid] = now
        reward = event.get("reward") if isinstance(event.get("reward"), dict) else {}
        reward_id = str(reward.get("id") or "")
        title = str(reward.get("title") or "")
        user = str(event.get("user_name") or event.get("user_login") or "")
        user_input = str(event.get("user_input") or "").strip()
        cost = reward.get("cost")
        cfg = {**CONFIG_DEFAULT, **self._config.get(reward_id, {})}
        record = {"at": now, "id": rid, "reward_id": reward_id, "reward": title, "cost": cost, "user": user,
                  "user_login": str(event.get("user_login") or ""), "user_id": str(event.get("user_id") or ""), "input": user_input,
                  "status": str(event.get("status") or "")}
        self._last_redemption = record
        try:
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception:
            pass
        self._log(f"Einloesung: {user} -> {title} ({cost})" + (f" | {user_input[:120]}" if user_input else ""))

        valid = True
        if user_input and cfg.get("input_pattern"):
            try:
                valid = re.fullmatch(str(cfg["input_pattern"]), user_input) is not None
            except re.error:
                valid = True
        values = {"user": user, "input": user_input, "reward": title, "cost": cost if cost is not None else "",
                  "game": self._game.get("name") or ""}
        if not valid:
            if cfg.get("refund_invalid") and reward_id in self._manageable and record["status"] == "unfulfilled" and rid:
                try:
                    self._helix("PATCH", "/channel_points/custom_rewards/redemptions",
                                {"broadcaster_id": self._broadcaster_id(), "reward_id": reward_id, "id": rid}, {"status": "CANCELED"})
                    self._log(f"Einloesung {title} von {user} storniert (ungueltige Eingabe), Punkte zurueck")
                except TwitchApiError as exc:
                    self._log(f"Stornieren fehlgeschlagen: {exc}")
            reply = self._format(str(cfg.get("invalid_reply") or ""), values)
            if reply:
                self._send_chat(reply)
            return

        # Ereignis an w3bbrows3r & Co. (Plattform twitch, eigener Typ, kein Chat-Routing)
        if self._host is not None:
            try:
                self._host.emit_message(PLUGIN_ID, {
                    "platform": "twitch", "message_type": "channel_points", "type": "channel_points", "event_type": "channel_points",
                    "username": user, "user_id": record["user_id"],
                    "text": user_input or title, "title": title, "value": reward_id, "args": user_input, "amount": cost, "rule_id": reward_id,
                    "source_plugin": PLUGIN_ID,
                    "raw": {"reward_id": reward_id, "reward_title": title, "redemption_id": rid, "user_input": user_input, "cost": cost},
                })
            except Exception as exc:
                self._log(f"Ereignis konnte nicht weitergegeben werden: {exc}")

        if cfg.get("chat_enabled") and user_input:
            text = self._format(str(cfg.get("chat_template") or ""), values)
            if text:
                self._send_chat(text)

    @staticmethod
    def _format(template: str, values: dict[str, Any]) -> str:
        out = template
        for key, value in values.items():
            out = out.replace("{" + key + "}", str(value))
        return out.strip()[:480]

    def _send_chat(self, text: str) -> bool:
        if self._host is None:
            return False
        try:
            return bool(self._host.send_platform_message("twitch", text, sender=PLUGIN_ID))
        except Exception as exc:
            self._log(f"Chatnachricht nicht gesendet: {exc}")
            return False

    # ------------------------------------------------------------------ eventsub
    def _thread_main(self, gen: int) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        try:
            loop.run_until_complete(self._eventsub_loop(gen))
        except Exception as exc:
            self._log(f"EventSub-Schleife beendet: {exc}")
        finally:
            try:
                loop.close()
            except Exception:
                pass
            self._loop = None

    async def _eventsub_loop(self, gen: int) -> None:
        delay = 5.0
        while self._alive(gen):
            if websockets is None:
                self._status("error", "Python-Paket 'websockets' fehlt")
                return
            try:
                missing = await asyncio.to_thread(self.missing_scopes)
                if missing:
                    self._connected = False
                    self._last_error = "Fehlende Twitch-Rechte: " + " ".join(missing) + " - Hauptkonto neu verbinden"
                    self._status("error", self._last_error)
                    await self._sleep(60, gen)
                    continue
                await asyncio.to_thread(self._initial_sync)
                await self._eventsub_session(EVENTSUB_URL, gen)
                delay = 5.0
            except TwitchApiError as exc:
                self._last_error = str(exc)
                self._status("error", self._last_error)
            except Exception as exc:
                self._last_error = f"{type(exc).__name__}: {exc}"
                self._status("disconnected", f"{self._last_error}; neuer Versuch in {int(delay)} s")
            if not self._alive(gen):
                return
            self._connected = False
            await self._sleep(delay, gen)
            delay = min(delay * 2, 120.0)

    async def _sleep(self, seconds: float, gen: int) -> None:
        end = time.time() + seconds
        while self._alive(gen) and time.time() < end:
            await asyncio.sleep(0.5)

    def _initial_sync(self) -> None:
        self.refresh_game()
        self.refresh_rewards(apply=True)

    async def _eventsub_session(self, url: str, gen: int) -> None:
        reconnect_url = ""
        async with websockets.connect(url, open_timeout=15, close_timeout=3, ping_interval=None, max_size=2**20) as ws:
            keepalive = 30.0
            last_msg = time.time()
            while self._alive(gen):
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                    last_msg = time.time()
                except asyncio.TimeoutError:
                    # kurze Timeouts, damit Stop/Neustart schnell greift
                    if time.time() - last_msg > keepalive + 15:
                        raise ConnectionError("Keine Keepalive-Nachricht von Twitch")
                    continue
                msg = json.loads(raw)
                meta = msg.get("metadata") or {}
                payload = msg.get("payload") or {}
                mtype = meta.get("message_type")
                if mtype == "session_welcome":
                    session = payload.get("session") or {}
                    keepalive = float(session.get("keepalive_timeout_seconds") or 30)
                    self._session_id = str(session.get("id") or "")
                    if not getattr(self, "_reconnecting", False):
                        await asyncio.to_thread(self._subscribe, self._session_id)
                    self._reconnecting = False
                    self._connected = True
                    self._last_error = ""
                    self._status("connected", f"Verbunden · {len(self._rewards)} Belohnungen · Kategorie: {self._game.get('name') or '-'}")
                elif mtype == "notification":
                    await asyncio.to_thread(self._on_notification, str(meta.get("subscription_type") or ""), payload.get("event") or {})
                elif mtype == "session_reconnect":
                    reconnect_url = str((payload.get("session") or {}).get("reconnect_url") or "")
                    break
                elif mtype == "revocation":
                    sub = payload.get("subscription") or {}
                    self._log(f"EventSub widerrufen: {sub.get('type')} ({sub.get('status')})")
                    raise ConnectionError(f"Abo widerrufen: {sub.get('status')}")
        if reconnect_url and self._alive(gen):
            self._reconnecting = True
            await self._eventsub_session(reconnect_url, gen)

    def _subscribe(self, session_id: str) -> None:
        bid = self._broadcaster_id()
        subs = [
            ("channel.channel_points_custom_reward_redemption.add", "1"),
            ("channel.channel_points_custom_reward.add", "1"),
            ("channel.channel_points_custom_reward.update", "1"),
            ("channel.channel_points_custom_reward.remove", "1"),
            ("channel.update", "2"),
        ]
        for sub_type, version in subs:
            try:
                self._helix("POST", "/eventsub/subscriptions", body={
                    "type": sub_type, "version": version, "condition": {"broadcaster_user_id": bid},
                    "transport": {"method": "websocket", "session_id": session_id},
                })
            except TwitchApiError as exc:
                if exc.status != 409:  # 409 = existiert bereits
                    self._log(f"EventSub-Abo {sub_type} fehlgeschlagen: {exc}")
                    if sub_type.endswith("redemption.add"):
                        raise

    def _on_notification(self, sub_type: str, event: dict[str, Any]) -> None:
        if sub_type == "channel.channel_points_custom_reward_redemption.add":
            self.handle_redemption(event)
        elif sub_type == "channel.update":
            if self._set_game(str(event.get("category_id") or ""), str(event.get("category_name") or "")):
                self.apply_category()
                self._status("connected", f"Verbunden · {len(self._rewards)} Belohnungen · Kategorie: {self._game.get('name') or '-'}")
        elif sub_type.startswith("channel.channel_points_custom_reward."):
            try:
                self.refresh_rewards()
            except TwitchApiError as exc:
                self._log(f"Belohnungsliste nicht aktualisiert: {exc}")

    # ------------------------------------------------------------------ snapshots
    def api(self, method: str, path: str, query: dict[str, list[str]] | None = None, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        """Schnittstelle fuer die Haupt-App (/api/twpointalot/...); nur mit Dashboard-Login erreichbar."""
        query, body = query or {}, body if isinstance(body, dict) else {}
        path = "/" + path.strip("/")

        def run(fn) -> tuple[int, dict[str, Any]]:
            try:
                return 200, {"ok": True, **(fn() or {})}
            except TwitchApiError as exc:
                return 200, {"ok": False, "error": exc.message, "status": exc.status}
            except ValueError as exc:
                return 200, {"ok": False, "error": str(exc)}
            except Exception as exc:
                return 500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

        if method == "GET":
            if path == "/state":
                return 200, {"ok": True, **self.state_snapshot(), "missing_scopes": self.missing_scopes() if not self._connected else []}
            if path == "/rewards":
                return 200, {"ok": True, "rewards": self.reward_catalog(), "game": dict(self._game)}
            if path == "/theme":
                return 200, self.theme()
            if path == "/categories":
                return run(lambda: {"categories": self.search_categories(str((query.get("q") or [""])[0]))})
            return 404, {"ok": False, "error": "not found"}
        if path == "/refresh":
            return run(lambda: {"rewards": self.refresh_rewards(apply=True), "game": self.refresh_game()})
        if path == "/rewards":
            return run(lambda: {"reward": self.create_reward(body)})
        m = re.fullmatch(r"/rewards/([^/]+)(/delete|/config|/adopt)?", path)
        if m:
            rid, action = urllib.parse.unquote(m.group(1)), m.group(2) or ""
            if action == "/delete":
                return run(lambda: self.delete_reward(rid))
            if action == "/config":
                return run(lambda: {"config": self.save_reward_config(rid, body)})
            if action == "/adopt":
                return run(lambda: {"reward": self.adopt_reward(rid)})
            return run(lambda: {"reward": self.update_reward(rid, body)})
        return 404, {"ok": False, "error": "not found"}

    def theme(self) -> dict[str, Any]:
        try:
            st = getattr(self._host, "state", None)
            ui = (st.settings() if st is not None else {}).get("ui") or {}
        except Exception:
            ui = {}
        colors = ui.get("custom_colors") if isinstance(ui, dict) else None
        language = "en" if str((ui or {}).get("language") or "de").lower().startswith("en") else "de"
        return {"scheme": str((ui or {}).get("color_scheme") or "system"), "custom_colors": colors if isinstance(colors, dict) else {}, "language": language}

    def manager_html(self) -> str:
        return MANAGER_HTML

    def state_snapshot(self) -> dict[str, Any]:
        return {
            "version": PLUGIN_VERSION, "connected": self._connected, "error": self._last_error,
            "broadcaster": dict(self._broadcaster), "game": dict(self._game),
            "reward_count": len(self._rewards), "manageable_count": len(self._manageable),
            "last_redemption": dict(self._last_redemption),
        }

    def runtime_snapshot(self) -> dict[str, Any]:
        return self.state_snapshot()


MANAGER_HTML = r'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TWPointalot</title><!-- eigene Zweisprachigkeit, kein automatisches i18n.js --><link rel="icon" href="/static/img/app.ico"><link rel="stylesheet" href="/static/css/app.css"><style>
html,body{height:100%;overflow-x:hidden}body{overflow-y:auto}.content{max-width:1280px;margin:0 auto;padding:18px 22px 40px}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;flex-wrap:wrap}.top h2{margin:0}.top .sub{color:var(--muted);margin-top:4px}
.topActions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.topActions select{width:auto;min-width:110px}.statusLine{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:14px 0 16px;color:var(--muted);font-size:13px}
.statusLine b{color:var(--text)}.dot{width:9px;height:9px;border-radius:50%;background:#e5484d;display:inline-block}.dot.ok{background:#3ecf8e;box-shadow:0 0 8px #3ecf8e}
.warnBox{margin:10px 0}
.rwGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
.rwCard{padding:14px;display:flex;flex-direction:column;gap:12px}.rwCard.off{opacity:.62}
.rwMain{display:grid;grid-template-columns:96px minmax(0,1fr);gap:14px;align-items:start}
.rwTile{width:96px;height:96px;border-radius:12px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;position:relative;box-shadow:inset 0 0 0 1px rgba(255,255,255,.12)}
.rwTile img{width:48px;height:48px;object-fit:contain;filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))}
.rwCost{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:999px;background:rgba(0,0,0,.45);color:#fff;font:700 12px/1.4 var(--ui-font,inherit)}
.rwCost svg{width:12px;height:12px}
.rwInfo b{display:block;font-size:15px;overflow-wrap:anywhere}.rwInfo small{display:block;color:var(--muted);margin-top:3px;overflow-wrap:anywhere}
.rwBadges{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.tag{display:inline-block;padding:2px 7px;border-radius:6px;font-size:11px;border:1px solid color-mix(in srgb,var(--line) 80%,transparent);color:var(--muted)}
.tag.ok{color:#3ecf8e;border-color:#3ecf8e55}.tag.warn{color:#f5a524;border-color:#f5a52455}.tag.bad{color:#e5484d;border-color:#e5484d55}.tag.cy{color:var(--cyan);border-color:color-mix(in srgb,var(--cyan) 40%,transparent)}
.rwCard .btnLine{margin-top:auto;display:flex;flex-wrap:wrap;gap:8px}
.rwCard .btnLine button{flex:0 0 auto}
dialog#editor{width:min(780px,96vw);max-height:92vh;overflow:hidden;padding:0;border:1px solid var(--line);border-radius:16px;background:var(--panel);color:var(--text)}
dialog#editor::backdrop{background:rgba(0,0,0,.6)}
#form{display:flex;flex-direction:column;max-height:92vh;min-width:0}.edHead{flex:0 0 auto;display:flex;gap:14px;align-items:center;padding:16px 18px;border-bottom:1px solid color-mix(in srgb,var(--line) 60%,transparent)}
.edHead h3{margin:0}.edBody{flex:1 1 auto;min-height:0;padding:6px 18px 10px;overflow-y:auto;overflow-x:hidden}.edBody *{min-width:0;max-width:100%;box-sizing:border-box}
.edFoot{flex:0 0 auto;display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap;padding:12px 18px;border-top:1px solid color-mix(in srgb,var(--line) 60%,transparent)}
.edFoot .left{margin-right:auto}
fieldset{border:1px solid color-mix(in srgb,var(--line) 60%,transparent);border-radius:12px;margin:12px 0;padding:10px 14px}
fieldset legend{padding:0 6px;font-weight:700;color:var(--cyan)}
fieldset[disabled]{opacity:.55}
.fRow{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px 14px}
.fRow label,.fCol label{display:block;font-size:12px;color:var(--muted)}
.fRow input:not([type=checkbox]):not([type=color]),.fRow select,.fCol input:not([type=checkbox]),.fCol textarea,.fCol select{width:100%;box-sizing:border-box;margin-top:4px}
.chk{display:flex!important;align-items:center;gap:8px;color:var(--text)!important;font-size:13px!important;margin:6px 0}
.chk input{width:auto}
.limit{display:grid;grid-template-columns:minmax(0,1fr) 90px;gap:8px;align-items:center}fieldset{min-width:0}
input[type=color]{width:52px;height:34px;padding:0;border:0;background:none;vertical-align:middle}
.hint{font-size:11.5px;color:var(--muted);margin:6px 0;line-height:1.45}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.chip{display:inline-flex;align-items:center;gap:6px;padding:3px 6px 3px 10px;border-radius:999px;border:1px solid var(--cyan);color:var(--cyan);font-size:12px}
body .chip button:not(#_):not(#_){min-height:0;padding:0 6px;font-size:12px;line-height:18px}
.catResults{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
body .catResults button:not(#_):not(#_){min-height:26px;padding:0 10px;font-size:11px}
.searchLine{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;align-items:end}
.notice{padding:10px 12px;border-radius:10px;border:1px solid #f5a52466;background:#f5a5240f;color:var(--text);font-size:12.5px;line-height:1.5;margin:10px 0}
.empty{padding:28px;text-align:center;color:var(--muted)}
body [hidden]:not(#_):not(#_):not(#_){display:none!important}#toast{position:fixed;right:18px;bottom:18px;padding:10px 14px;border-radius:10px;background:var(--panel);border:1px solid var(--line);opacity:0;transition:opacity .2s;z-index:99;pointer-events:none}#toast.show{opacity:1}
</style>
<script>(()=>{const media=matchMedia("(prefers-color-scheme: light)");let theme={scheme:"system"};function apply(t){const root=document.documentElement,scheme=String(t&&t.scheme||"system"),eff=scheme==="system"?(media.matches?"light":"dark"):scheme;root.dataset.colorScheme=eff;for(const n of ["--bg","--panel","--panel2","--soft","--line","--text","--muted","--purple","--cyan"])root.style.removeProperty(n);if(eff!=="custom")return;const c=Object.assign({background:"#070914",panel:"#111421",text:"#f7f8ff",accent:"#865cff",secondary:"#5fd7ff"},t.custom_colors||{}),set=(k,v)=>root.style.setProperty(k,v);set("--bg",c.background);set("--panel",c.panel);set("--panel2",c.panel);set("--soft",c.panel);set("--line",c.secondary);set("--text",c.text);set("--muted",c.text);set("--purple",c.accent);set("--cyan",c.secondary)}try{theme=JSON.parse(localStorage.getItem("w3bbrows3r-theme")||"null")||theme}catch(e){}apply(theme);fetch("/api/twpointalot/theme",{cache:"no-store"}).then(r=>r.json()).then(t=>{if(t&&t.scheme){theme=t;apply(t)}}).catch(()=>{})})()</script>
</head><body><main class="content">
<div class="top"><div><h2>TWPointalot</h2><div class="sub" data-de="Twitch-Kanalpunkte: alle Belohnungen auf einen Blick, anlegen und bearbeiten." data-en="Twitch channel points: all rewards at a glance, create and edit them."></div></div>
<div class="topActions"><select id="language"><option value="de">Deutsch</option><option value="en">English</option></select><a class="btn secondary" href="/plugins" id="back">← Dashboard</a><button type="button" class="secondary" id="reload" data-de="Von Twitch neu laden" data-en="Reload from Twitch"></button><button type="button" id="create" data-de="+ Neue Belohnung" data-en="+ New reward"></button></div></div>
<div class="statusLine" id="status"><span class="dot"></span> …</div>
<div id="warn"></div>
<div class="rwGrid" id="grid"></div>
</main>
<dialog id="editor"><form method="dialog" id="form" autocomplete="off">
<div class="edHead"><div class="rwTile" id="edTile"></div><div><h3 id="edTitle"></h3><div class="hint" id="edSub"></div></div></div>
<div class="edBody">
<div id="edNotice"></div>
<fieldset id="fsTwitch"><legend data-de="Kachel bei Twitch" data-en="Tile on Twitch"></legend>
<div class="fRow"><label><span data-de="Name (max. 45 Zeichen)" data-en="Name (max. 45 characters)"></span><input name="title" maxlength="45" required></label><label><span data-de="Kosten (Kanalpunkte)" data-en="Cost (channel points)"></span><input name="cost" type="number" min="1" step="1" required></label></div>
<div class="fCol"><label><span data-de="Beschreibung / Aufforderung (max. 200)" data-en="Description / prompt (max. 200)"></span><textarea name="prompt" maxlength="200" rows="2"></textarea></label></div>
<div class="fRow"><label><span data-de="Hintergrundfarbe" data-en="Background colour"></span><div><input name="background_color" type="color" value="#9147FF"> <span class="hint" id="colorHex"></span></div></label>
<div><label class="chk"><input type="checkbox" name="is_enabled"> <span data-de="Aktiv (für Zuschauer sichtbar)" data-en="Enabled (visible to viewers)"></span></label><label class="chk" id="pausedRow"><input type="checkbox" name="is_paused"> <span data-de="Pausiert (sichtbar, nicht einlösbar)" data-en="Paused (visible, cannot be redeemed)"></span></label></div></div>
<label class="chk"><input type="checkbox" name="is_user_input_required"> <span data-de="Zuschauer muss Text eingeben" data-en="Viewer must enter text"></span></label>
<label class="chk"><input type="checkbox" name="should_redemptions_skip_request_queue"> <span data-de="Sofort als erledigt markieren (nicht in die Warteschlange)" data-en="Mark as done immediately (skip the request queue)"></span></label>
<div class="fRow">
<div class="limit"><label class="chk"><input type="checkbox" name="is_max_per_stream_enabled"> <span data-de="Max. pro Stream" data-en="Max. per stream"></span></label><input name="max_per_stream" type="number" min="1"></div>
<div class="limit"><label class="chk"><input type="checkbox" name="is_max_per_user_per_stream_enabled"> <span data-de="Max. pro Zuschauer/Stream" data-en="Max. per viewer/stream"></span></label><input name="max_per_user_per_stream" type="number" min="1"></div>
<div class="limit"><label class="chk"><input type="checkbox" name="is_global_cooldown_enabled"> <span data-de="Abklingzeit (Sek.)" data-en="Cooldown (sec.)"></span></label><input name="global_cooldown_seconds" type="number" min="1"></div>
</div>
<div class="hint" data-de="Ein eigenes Bild kann die Twitch-Schnittstelle nicht setzen – nur die Farbe. Bilder bitte im Twitch-Dashboard hochladen." data-en="The Twitch API cannot set a custom image – only the colour. Please upload images in the Twitch dashboard."></div>
</fieldset>
<fieldset id="fsGames"><legend data-de="Nur bei bestimmten Spielen" data-en="Only for certain games"></legend>
<div class="hint" data-de="Leer = immer sichtbar. Sonst ist die Kachel nur sichtbar, solange deine Twitch-Kategorie eines dieser Spiele ist." data-en="Empty = always visible. Otherwise the tile is only visible while your Twitch category is one of these games."></div>
<div class="chips" id="gameChips"></div>
<div class="searchLine"><label class="fCol"><span data-de="Kategorie suchen" data-en="Search category"></span><input id="catQuery" data-ph-de="z. B. Trackmania" data-ph-en="e.g. Trackmania"></label><button type="button" class="secondary" id="catSearch" data-de="Suchen" data-en="Search"></button></div>
<div class="catResults" id="catResults"></div>
<div class="fRow"><label><span data-de="Außerhalb dieser Spiele" data-en="Outside these games"></span><select name="hide_mode"><option value="disable" data-de="ausblenden" data-en="hide"></option><option value="pause" data-de="pausieren (sichtbar, nicht einlösbar)" data-en="pause (visible, cannot be redeemed)"></option></select></label></div>
</fieldset>
<fieldset id="fsChat"><legend data-de="Chatnachricht (nur Twitch, über den Bot)" data-en="Chat message (Twitch only, via the bot)"></legend>
<label class="chk"><input type="checkbox" name="chat_enabled"> <span data-de="Nach Einlösung in den Twitch-Chat schreiben" data-en="Post to Twitch chat after redemption"></span></label>
<div class="fCol"><label><span data-de="Vorlage" data-en="Template"></span><input name="chat_template" maxlength="480"></label></div>
<div class="hint" data-de="Platzhalter: {user} {input} {reward} {cost} {game} – wird nur gesendet, wenn die Eingabe nicht leer ist." data-en="Placeholders: {user} {input} {reward} {cost} {game} – only sent when the input is not empty."></div>
<div class="fRow"><label><span data-de="Eingabe prüfen (regulärer Ausdruck, optional)" data-en="Validate input (regular expression, optional)"></span><input name="input_pattern" maxlength="300" placeholder="[A-Za-z0-9_-]{4,30}"></label></div>
<label class="chk" id="refundRow"><input type="checkbox" name="refund_invalid"> <span data-de="Bei ungültiger Eingabe Punkte zurückgeben" data-en="Refund points on invalid input"></span></label>
<div class="fCol"><label><span data-de="Antwort bei ungültiger Eingabe" data-en="Reply on invalid input"></span><input name="invalid_reply" maxlength="480"></label></div>
</fieldset>
</div>
<div class="edFoot"><button type="button" class="disconnect left" id="edDelete" data-de="Löschen" data-en="Delete"></button><button type="button" class="secondary left" id="edAdopt" data-de="Übernehmen (bearbeitbar machen)" data-en="Adopt (make editable)"></button><button type="button" class="secondary" id="edCancel" data-de="Abbrechen" data-en="Cancel"></button><button type="submit" id="edSave" value="save" data-de="Speichern" data-en="Save"></button></div>
</form></dialog>
<div id="toast"></div>
<script>
const q=id=>document.getElementById(id),form=q("form"),F=n=>form.elements[n];
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
const API=(p,o)=>fetch("/api/twpointalot"+p,Object.assign({cache:"no-store"},o||{})).then(r=>r.json()).catch(e=>({ok:false,error:String(e)}));
const POST=(p,b)=>API(p,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});
const pts='<svg viewBox="0 0 20 20"><path fill="currentColor" d="M10 2a8 8 0 1 0 8 8h-2a6 6 0 1 1-6-6V2Z"/><path fill="currentColor" d="M10 6a4 4 0 0 1 4 4h-2a2 2 0 0 0-2-2V6Z"/></svg>';
let rewards=[],game={},current=null,games=[],language=localStorage.getItem("twpointalot-language")||"";const L=(de,en)=>language==="en"?en:de;
function applyLang(){document.documentElement.lang=language;q("language").value=language;document.querySelectorAll("[data-de]").forEach(n=>n.textContent=language==="en"?n.dataset.en:n.dataset.de);document.querySelectorAll("[data-ph-de]").forEach(n=>n.placeholder=language==="en"?n.dataset.phEn:n.dataset.phDe)}
function toast(t){const n=q("toast");n.textContent=t;n.classList.add("show");clearTimeout(n._t);n._t=setTimeout(()=>n.classList.remove("show"),2600)}
function tile(r){const c=r.background_color||"#9147FF";return `<div class="rwTile" style="background:${esc(c)}">${r.image?`<img src="${esc(r.image)}" alt="">`:""}<span class="rwCost">${pts}${esc(r.cost??"")}</span></div>`}
function badges(r){const b=[],c=r.config||{};
 b.push(r.is_enabled?(r.is_paused?`<span class="tag warn">${L("pausiert","paused")}</span>`:`<span class="tag ok">${L("aktiv","enabled")}</span>`):`<span class="tag bad">${L("aus","off")}</span>`);
 b.push(r.manageable?`<span class="tag cy">${L("bearbeitbar","editable")}</span>`:'<span class="tag">Twitch-Dashboard</span>');
 if(r.is_user_input_required)b.push(`<span class="tag">${L("Eingabe","Input")}</span>`);
 if(r.is_global_cooldown_enabled)b.push(`<span class="tag">⏱ ${esc(r.global_cooldown_seconds)} s</span>`);
 if(r.is_max_per_stream_enabled)b.push(`<span class="tag">max ${esc(r.max_per_stream)}/${L("Stream","stream")}</span>`);
 (c.games||[]).forEach(g=>b.push(`<span class="tag cy">🎮 ${esc(g.name||g.id)}</span>`));
 if(c.chat_enabled)b.push('<span class="tag">💬 Chat</span>');
 if(c.pending_title)b.push(`<span class="tag warn">${L("wartet: Original bei Twitch löschen","waiting: delete original on Twitch")}</span>`);
 return b.join("")}
function render(){const g=q("grid");if(!rewards.length){g.innerHTML=`<section class="card empty">${L("Noch keine Belohnungen – lege mit „+ Neue Belohnung“ die erste an.","No rewards yet – create the first one with “+ New reward”.")}</section>`;return}
 g.innerHTML=rewards.map(r=>`<section class="card rwCard ${r.is_enabled?"":"off"}" data-id="${esc(r.id)}"><div class="rwMain">${tile(r)}<div class="rwInfo"><b>${esc(r.title)}</b>${r.prompt?`<small>${esc(r.prompt)}</small>`:""}<div class="rwBadges">${badges(r)}</div></div></div>
 <div class="btnLine"><button type="button" data-edit="${esc(r.id)}">${L("Bearbeiten","Edit")}</button>${r.manageable?`<button type="button" class="secondary" data-toggle="${esc(r.id)}">${r.is_enabled?L("Ausschalten","Disable"):L("Einschalten","Enable")}</button>`:`<button type="button" class="secondary" data-adopt="${esc(r.id)}">${L("Übernehmen","Adopt")}</button>`}</div></section>`).join("");
 g.querySelectorAll("[data-edit]").forEach(b=>b.onclick=()=>openEditor(rewards.find(r=>r.id===b.dataset.edit)));
 g.querySelectorAll("[data-toggle]").forEach(b=>b.onclick=async()=>{const r=rewards.find(x=>x.id===b.dataset.toggle);b.disabled=true;const out=await POST("/rewards/"+encodeURIComponent(r.id),{is_enabled:!r.is_enabled});toast(out.ok?L("Gespeichert","Saved"):L("Fehler: ","Error: ")+out.error);await load()});
 g.querySelectorAll("[data-adopt]").forEach(b=>b.onclick=()=>adopt(rewards.find(r=>r.id===b.dataset.adopt)))}
async function adopt(r){if(!confirm(L(`„${r.title}“ als bearbeitbare Kopie neu anlegen?\n\nDie Kopie heißt erst „${r.title} NEU“. Lösche danach das Original im Twitch-Dashboard – dann bekommt die Kopie automatisch wieder den alten Namen. Ein eigenes Bild musst du dort neu hochladen.`,`Create “${r.title}” again as an editable copy?\n\nThe copy is first called “${r.title} NEU”. Then delete the original in the Twitch dashboard – the copy automatically gets the old name back. A custom image has to be uploaded there again.`)))return;
 const out=await POST("/rewards/"+encodeURIComponent(r.id)+"/adopt");toast(out.ok?L("Kopie angelegt – Original jetzt bei Twitch löschen","Copy created – now delete the original on Twitch"):L("Fehler: ","Error: ")+out.error);if(current)q("editor").close();await load()}
async function status(){const s=await API("/state");const el=q("status");if(!s.ok){el.innerHTML='<span class="dot"></span> '+L("TWPointalot läuft nicht – im Dashboard unter Plugins aktivieren.","TWPointalot is not running – enable it under Plugins.");return}
 game=s.game||{};el.innerHTML=`<span class="dot ${s.connected?"ok":""}"></span> ${s.connected?L("Mit Twitch verbunden","Connected to Twitch"):L("Nicht verbunden","Not connected")} · ${L("Kanal","Channel")} <b>${esc((s.broadcaster||{}).login||"-")}</b> · ${L("Kategorie","Category")} <b>${esc(game.name||"-")}</b> · ${esc(s.reward_count)} ${L("Belohnungen, davon","rewards,")} ${esc(s.manageable_count)} ${L("bearbeitbar","editable")}`;
 q("warn").innerHTML=s.error?`<div class="warnBox">${esc(s.error)}</div>`:""}
async function load(){const d=await API("/rewards");if(d.ok){rewards=d.rewards||[];game=d.game||game}render();status()}
function setChk(n,v){F(n).checked=!!v}
function chips(){q("gameChips").innerHTML=games.length?games.map((g,i)=>`<span class="chip">${esc(g.name||g.id)}<button type="button" class="secondary" data-rm="${i}">×</button></span>`).join(""):`<span class="hint">${L("Immer sichtbar","Always visible")}</span>`;q("gameChips").querySelectorAll("[data-rm]").forEach(b=>b.onclick=()=>{games.splice(Number(b.dataset.rm),1);chips()})}
function preview(){const r={background_color:F("background_color").value,image:current&&current.image,cost:F("cost").value};q("edTile").outerHTML=tile(r).replace('class="rwTile"','class="rwTile" id="edTile"');q("colorHex").textContent=F("background_color").value.toUpperCase();q("edTitle").textContent=F("title").value||L("Neue Belohnung","New reward")}
function openEditor(r){current=r||null;const isNew=!r,own=isNew||r.manageable,c=(r&&r.config)||{};
 form.reset();F("title").value=r?r.title:"";F("cost").value=r?r.cost:100;F("prompt").value=r?r.prompt:"";F("background_color").value=(r&&r.background_color)||"#9147FF";
 setChk("is_enabled",r?r.is_enabled:true);setChk("is_paused",r&&r.is_paused);setChk("is_user_input_required",r&&r.is_user_input_required);setChk("should_redemptions_skip_request_queue",r&&r.should_redemptions_skip_request_queue);
 setChk("is_max_per_stream_enabled",r&&r.is_max_per_stream_enabled);F("max_per_stream").value=(r&&r.max_per_stream)||"";
 setChk("is_max_per_user_per_stream_enabled",r&&r.is_max_per_user_per_stream_enabled);F("max_per_user_per_stream").value=(r&&r.max_per_user_per_stream)||"";
 setChk("is_global_cooldown_enabled",r&&r.is_global_cooldown_enabled);F("global_cooldown_seconds").value=(r&&r.global_cooldown_seconds)||"";
 games=JSON.parse(JSON.stringify(c.games||[]));chips();q("catResults").innerHTML="";q("catQuery").value="";F("hide_mode").value=c.hide_mode||"disable";
 setChk("chat_enabled",c.chat_enabled);F("chat_template").value=c.chat_template||L("{user} hat {reward} eingelöst: {input}","{user} redeemed {reward}: {input}");F("input_pattern").value=c.input_pattern||"";setChk("refund_invalid",c.refund_invalid);F("invalid_reply").value=c.invalid_reply||"";
 q("fsTwitch").disabled=!own;q("fsGames").disabled=!own;q("refundRow").style.display=own?"":"none";q("pausedRow").style.display=isNew?"none":"";
 q("edDelete").hidden=isNew||!own;q("edAdopt").hidden=isNew||own;
 q("edSub").textContent=isNew?L("Wird über das Tool angelegt und ist danach voll bearbeitbar.","Created by the tool and fully editable afterwards."):(own?L("Über das Tool angelegt – alles bearbeitbar.","Created by the tool – fully editable."):L("Im Twitch-Dashboard angelegt","Created in the Twitch dashboard"));
 q("edNotice").innerHTML=own?"":'<div class="notice">'+L('Diese Kachel wurde im Twitch-Dashboard angelegt. Twitch erlaubt Tools nicht, sie zu ändern oder zu löschen. Die Chatnachricht unten funktioniert trotzdem. Mit <b>Übernehmen</b> legt das Tool eine bearbeitbare Kopie an.','This tile was created in the Twitch dashboard. Twitch does not let tools change or delete it. The chat message below still works. <b>Adopt</b> creates an editable copy.')+'</div>';
 if(own&&c.pending_title)q("edNotice").innerHTML='<div class="notice">'+L('Übernommene Kopie: Lösche das Original im Twitch-Dashboard, dann heißt diese Kachel automatisch wieder „','Adopted copy: delete the original in the Twitch dashboard and this tile automatically gets its name back: “')+esc(c.pending_title)+L('“.','”.')+'</div>';
 preview();q("editor").showModal()}
function config(){return{games,hide_mode:F("hide_mode").value,chat_enabled:F("chat_enabled").checked,chat_template:F("chat_template").value,input_pattern:F("input_pattern").value.trim(),refund_invalid:F("refund_invalid").checked,invalid_reply:F("invalid_reply").value}}
function twitchFields(isNew){const b={title:F("title").value.trim(),cost:Number(F("cost").value)||0,prompt:F("prompt").value,background_color:F("background_color").value.toUpperCase(),is_enabled:F("is_enabled").checked,is_user_input_required:F("is_user_input_required").checked,should_redemptions_skip_request_queue:F("should_redemptions_skip_request_queue").checked,is_max_per_stream_enabled:F("is_max_per_stream_enabled").checked,is_max_per_user_per_stream_enabled:F("is_max_per_user_per_stream_enabled").checked,is_global_cooldown_enabled:F("is_global_cooldown_enabled").checked};
 for(const[k,e]of[["max_per_stream","is_max_per_stream_enabled"],["max_per_user_per_stream","is_max_per_user_per_stream_enabled"],["global_cooldown_seconds","is_global_cooldown_enabled"]]){const v=Number(F(k).value)||0;if(b[e]){if(v<1)throw new Error(L("Bitte einen Wert ab 1 eintragen","Please enter a value of at least 1"));b[k]=v}}
 if(!isNew)b.is_paused=F("is_paused").checked;if(!b.title)throw new Error(L("Name fehlt","Name missing"));if(b.cost<1)throw new Error(L("Kosten müssen mindestens 1 sein","Cost must be at least 1"));return b}
form.onsubmit=async e=>{e.preventDefault();const isNew=!current,own=isNew||current.manageable;let out;
 try{if(isNew)out=await POST("/rewards",{...twitchFields(true),config:config()});else if(own)out=await POST("/rewards/"+encodeURIComponent(current.id),{...twitchFields(false),config:config()});else out=await POST("/rewards/"+encodeURIComponent(current.id)+"/config",config())}catch(err){toast(err.message);return}
 if(!out.ok){toast("Twitch: "+(out.error||"Error"));return}toast(L("Gespeichert","Saved"));q("editor").close();await load()};
q("edCancel").onclick=()=>q("editor").close();
q("edDelete").onclick=async()=>{if(!current||!confirm(L(`„${current.title}“ wirklich bei Twitch löschen?`,`Really delete “${current.title}” on Twitch?`)))return;const out=await POST("/rewards/"+encodeURIComponent(current.id)+"/delete");toast(out.ok?L("Gelöscht","Deleted"):L("Fehler: ","Error: ")+out.error);if(out.ok){q("editor").close();await load()}};
q("edAdopt").onclick=()=>current&&adopt(current);
q("catSearch").onclick=async()=>{const t=q("catQuery").value.trim();if(!t)return;const d=await API("/categories?q="+encodeURIComponent(t));q("catResults").innerHTML=(d.categories||[]).map((c,i)=>`<button type="button" class="secondary" data-i="${i}">${esc(c.name)}</button>`).join("")||'<span class="hint">'+esc(d.error||L("Nichts gefunden","Nothing found"))+'</span>';q("catResults").querySelectorAll("[data-i]").forEach(b=>b.onclick=()=>{const c=d.categories[Number(b.dataset.i)];if(!games.some(g=>g.id===c.id))games.push({id:c.id,name:c.name});chips()})};
q("catQuery").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();q("catSearch").click()}};
for(const n of["background_color","cost","title"])F(n).addEventListener("input",preview);
q("create").onclick=()=>openEditor(null);
q("reload").onclick=async()=>{q("reload").disabled=true;const out=await POST("/refresh");q("reload").disabled=false;toast(out.ok?L("Neu geladen","Reloaded"):L("Fehler: ","Error: ")+out.error);await load()};
q("language").onchange=()=>{language=q("language").value;localStorage.setItem("twpointalot-language",language);applyLang();render();status()};
(async()=>{if(!language){const t=await API("/theme");language=(t&&t.language==="en")?"en":"de"}applyLang();await load();setInterval(status,15000);const u=new URLSearchParams(location.search);if(u.get("new"))openEditor(null);else if(u.get("edit")){const r=rewards.find(x=>x.id===u.get("edit"));if(r)openEditor(r)}})();
</script></body></html>
'''


def create_plugin() -> TWPointalotPlugin:
    return TWPointalotPlugin()
