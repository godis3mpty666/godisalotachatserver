from __future__ import annotations

import asyncio
import copy
import os
import hashlib
import html
import json
import mimetypes
import re
import socket
import threading
import time
from collections import Counter, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from data.paths import data_dir

def _server_mode() -> bool:
    return str(os.environ.get("GCA_SERVER_MODE") or "").strip().lower() in {"1", "true", "yes", "on", "ja"}
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin

try:
    import websockets
except Exception:  # pragma: no cover - reported as a runtime status
    websockets = None


PLUGIN_ID = "7d2d-w3bsock3t"
PLUGIN_VERSION = "0.12"
PLAYER_SNAPSHOT_EVENT = "PlayerSnapshot"
PLAYER_ROSTER_EVENT = "PlayerRoster"
EVENTS = (
    "ChatMessage",
    "PlayerDeath",
    "PlayerKillZombie",
    "PlayerKillAnimal",
    "PlayerJoin",
    "PlayerLeave",
    "PlayerSpawnIn",
    "PlayerDamage",
    "PlayerKillEntity",
)
EVENT_SET = frozenset(EVENTS)
PLAYER_DEATH_ALERT = "PlayerDeathAlert"
SOURCE_EVENTS = (*EVENTS, PLAYER_DEATH_ALERT)
SOURCE_EVENT_SET = frozenset(SOURCE_EVENTS)
RESETTABLE_EVENTS = frozenset(("PlayerDeath", "PlayerKillZombie", "PlayerKillAnimal", "PlayerDamage", "PlayerKillEntity"))
SETTABLE_EVENTS = EVENT_SET
# Spielereignisse -> w3bbrows3r-Ereignisnamen (Plattform "7d2d")
W3B_EVENT_NAMES = {
    "PlayerDeath": "player_death", "PlayerKillZombie": "zombie_kill", "PlayerKillAnimal": "animal_kill",
    "PlayerKillEntity": "kill", "PlayerDamage": "damage", "PlayerJoin": "join", "PlayerLeave": "leave",
    "PlayerSpawnIn": "spawn", "ChatMessage": "game_chat",
}
SWARM_ENEMY_ENTITIES = frozenset({"beeswarm", "animalbeeswarm", "insectswarm", "animalinsectswarm"})
OUTPUT_ROOT = data_dir(PLUGIN_ID) / "players"
SOURCE_OVERRIDES_FILE = data_dir(PLUGIN_ID) / "overlay_sources.json"
AVATAR_DIR = data_dir(PLUGIN_ID) / "avatars"
DEATH_MEDIA_DIR = data_dir(PLUGIN_ID) / "death_media"


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on", "ja"}


def _avatar_map(text: Any) -> dict[str, Path]:
    result: dict[str, Path] = {}
    for line in str(text or "").splitlines():
        name, separator, raw_path = line.partition("=")
        if separator and name.strip() and raw_path.strip():
            result[name.strip()] = Path(raw_path.strip().strip('"'))
    return result


class _OverlayHandler(BaseHTTPRequestHandler):
    server_version = "7d2d-w3bsock3t/0.11"

    def log_message(self, *args: Any) -> None:
        return

    @property
    def plugin(self) -> "SevenDaysWebsocketPlugin":
        return self.server.plugin  # type: ignore[attr-defined]

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        source_match = re.fullmatch(r"/7d2d-w3bsock3t/player/([^/]+)/([^/]+)", parsed.path)
        if source_match:
            player_name = unquote(source_match.group(1))
            event_name = unquote(source_match.group(2))
            if event_name not in SOURCE_EVENT_SET:
                return self._send(404, b"Unknown event", "text/plain; charset=utf-8")
            if event_name == PLAYER_DEATH_ALERT:
                return self._send(200, self.plugin.player_death_alert_html(player_name).encode("utf-8"), "text/html; charset=utf-8")
            return self._send(200, self.plugin.overlay_html_v3(player_name, event_name).encode("utf-8"), "text/html; charset=utf-8")
        if parsed.path == "/overlay":
            return self._send(200, self.plugin.source_index_html("DefaultUser").encode("utf-8"), "text/html; charset=utf-8")
        if parsed.path in {"/", "/7d2d-w3bsock3t"}:
            return self._send(200, self.plugin.overlay_html().encode("utf-8"), "text/html; charset=utf-8")
        if parsed.path == "/state":
            query = parse_qs(parsed.query)
            payload = self.plugin.overlay_snapshot(
                str((query.get("player") or [""])[0]),
                str((query.get("event") or [""])[0]),
            )
            return self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if parsed.path == "/avatar":
            query = parse_qs(parsed.query)
            name = str((query.get("player") or [""])[0])
            event = str((query.get("event") or [""])[0])
            avatar = self.plugin.avatar_path(name, event)
            if avatar is None:
                return self._send(404, b"Avatar not found", "text/plain; charset=utf-8")
            return self._send(200, avatar.read_bytes(), mimetypes.guess_type(avatar.name)[0] or "application/octet-stream")
        if parsed.path == "/death-media":
            query = parse_qs(parsed.query)
            media = self.plugin.death_media_path(str((query.get("player") or [""])[0]))
            if media is None:
                return self._send(404, b"Media not found", "text/plain; charset=utf-8")
            return self._send(200, media.read_bytes(), mimetypes.guess_type(media.name)[0] or "application/octet-stream")
        return self._send(404, b"Not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/death-media-upload":
            try:
                query = parse_qs(parsed.query)
                player = str((query.get("player") or [""])[0]).strip()
                filename = str((query.get("filename") or ["media.bin"])[0])
                length = min(100 * 1024 * 1024, max(0, int(self.headers.get("Content-Length") or 0)))
                if not player or length <= 0:
                    raise ValueError("Ungültiger Medien-Upload")
                path = self.plugin.save_death_media(player, filename, self.rfile.read(length))
                url = f"/death-media?player={quote(player, safe='')}&v={path.stat().st_mtime_ns}"
                return self._send(200, json.dumps({"ok": True, "url": url}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            except Exception as exc:
                return self._send(400, json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if parsed.path == "/avatar-upload":
            try:
                query = parse_qs(parsed.query)
                player = str((query.get("player") or [""])[0]).strip()
                event = str((query.get("event") or [""])[0]).strip()
                filename = str((query.get("filename") or ["avatar.png"])[0])
                length = min(10 * 1024 * 1024, max(0, int(self.headers.get("Content-Length") or 0)))
                if not player or event not in SOURCE_EVENT_SET or length <= 0:
                    raise ValueError("Ungültiger Avatar-Upload")
                path = self.plugin.save_avatar(player, event, filename, self.rfile.read(length))
                return self._send(200, json.dumps({"ok": True, "path": str(path)}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            except Exception as exc:
                return self._send(400, json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if parsed.path != "/source-settings":
            return self._send(404, b"Not found", "text/plain; charset=utf-8")
        try:
            length = min(65536, max(0, int(self.headers.get("Content-Length") or 0)))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            player = str(payload.get("player") or "").strip()
            event = str(payload.get("event") or "").strip()
            settings = payload.get("settings")
            if not player or event not in SOURCE_EVENT_SET or not isinstance(settings, dict):
                raise ValueError("player, event oder settings ungültig")
            saved = self.plugin.save_source_override(player, event, settings)
            return self._send(200, json.dumps({"ok": True, "settings": saved}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        except Exception as exc:
            return self._send(400, json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.end_headers()
        self.wfile.write(body)


class _OverlayServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, plugin: "SevenDaysWebsocketPlugin") -> None:
        self.plugin = plugin
        super().__init__(("127.0.0.1", port), _OverlayHandler)


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _player_folder(name: str) -> str:
    readable = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip()).strip(" ._") or "Unknown"
    readable = readable[:80]
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return f"{readable}__{digest}"


class SevenDaysWebsocketPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"7d2d-w3bsock3t ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "7 Days to Die WebSocket event recorder"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._settings: dict[str, Any] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._connected = False
        self._last_error = ""
        self._last_connected_at: float | None = None
        self._last_event_at: float | None = None
        self._event_counts: Counter[str] = Counter()
        self._players: dict[str, dict[str, Any]] = {}
        self._recent: deque[dict[str, Any]] = deque(maxlen=40)
        self._overlay_server: _OverlayServer | None = None
        self._overlay_thread: threading.Thread | None = None
        self._overlay_port = 0
        self._ui_language = "de"
        # [server] Weiterleitung vom Gaming-PC (Waechter verbindet sich lokal mit dem Spiel)
        self._relay_seen_at = 0.0
        self._relay_game_uri = ""
        self._death_trigger_at: dict[str, float] = {}
        self._w3b_death_at: dict[str, float] = {}

    def default_settings(self) -> dict[str, Any]:
        return {
            "enabled": True,
            # [server] "pc" = Events kommen vom Waechter auf dem Gaming-PC, "direct" = Plugin verbindet sich selbst
            "connection_mode": "pc" if _server_mode() else "direct",
            "host": "127.0.0.1",
            "port": 9000,
            "reconnect_seconds": 5,
            "overlay_enabled": True,
            "overlay_port": 17897,
            "overlay_players": "DefaultUser",
            "font_family": "Segoe UI",
            "font_size": 30,
            "text_color": "#FFFFFF",
            "accent_color": "#FF8A00",
            "background_fields_enabled": True,
            "field_background_color": "rgba(15,15,18,0.72)",
            "avatars_text": "",
            "show_avatar": True,
            "show_player_name": True,
            "show_label": True,
            "show_counter": True,
            "show_kills": True,
            "show_deaths": True,
            "show_zombie_kills": True,
            "show_animal_kills": True,
            "show_damage": True,
            "show_last_event": True,
            "source_overrides_json": "{}",
            # Spielertod -> w3bbrows3r-Seite automatisch ausloesen
            "death_trigger_enabled": False,
            "death_trigger_player": "",
            "death_trigger_page": "",
        }

    def settings_schema(self) -> list[dict[str, Any]]:
        return [
            {"key": "enabled", "tab": "Verbindung", "tab_en": "Connection", "label": "Plugin aktiv", "label_en": "Plugin enabled", "type": "bool"},
            {"key": "connection_mode", "tab": "Verbindung", "tab_en": "Connection", "label": "Verbindung", "label_en": "Connection", "type": "select",
             "options": [{"value": "pc", "label": "Ueber Gaming-PC (Waechter leitet weiter)"}, {"value": "direct", "label": "Direkt vom Server zu Host/Port"}]},
            {"key": "host", "tab": "Verbindung", "tab_en": "Connection", "label": "7D2D Server / Host", "label_en": "7D2D server / host", "placeholder": "127.0.0.1"},
            {"key": "port", "tab": "Verbindung", "tab_en": "Connection", "label": "WebSocket-Port", "label_en": "WebSocket port", "type": "number", "min": 1, "max": 65535},
            {"key": "reconnect_seconds", "tab": "Verbindung", "tab_en": "Connection", "label": "Neu verbinden nach Sekunden", "label_en": "Reconnect after seconds", "type": "number", "min": 1, "max": 300},
            {"key": "output_hint", "tab": "Ausgabe", "tab_en": "Output", "label": "Meld-Dateien", "label_en": "Meld files", "readonly": True, "placeholder": str(OUTPUT_ROOT)},
            {"key": "event_hint", "tab": "Ausgabe", "tab_en": "Output", "label": "Unterstützte Events", "label_en": "Supported events", "readonly": True, "placeholder": ", ".join(EVENTS)},
            {"key": "overlay_enabled", "tab": "Browser", "label": "Browserquelle aktiv", "label_en": "Browser source enabled", "type": "bool"},
            {"key": "overlay_port", "tab": "Browser", "label": "Browserquellen-Port", "label_en": "Browser source port", "type": "number", "min": 1024, "max": 65535},
            {"key": "death_trigger_enabled", "tab": "w3bbrows3r", "label": "Bei Spielertod w3bbrows3r-Seite ausloesen", "label_en": "Trigger w3bbrows3r page on player death", "type": "bool"},
            {"key": "death_trigger_player", "tab": "w3bbrows3r", "label": "Spieler (mehrere mit Komma)", "label_en": "Player (comma separated)", "placeholder": "player1, player2"},
            {"key": "death_trigger_page", "tab": "w3bbrows3r", "label": "w3bbrows3r-Seite (Slug)", "label_en": "w3bbrows3r page (slug)", "placeholder": "my-page"},
        ]

    def set_ui_language(self, language: str) -> None:
        self._ui_language = "en" if str(language or "").lower().startswith("en") else "de"

    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self.stop(wait=True)
        self._settings = {**self.default_settings(), **dict(settings or {})}
        self._host = host
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        self._load_existing()
        self._start_overlay()
        self._stop.clear()
        if not bool(self._settings.get("enabled", True)):
            host.set_status(PLUGIN_ID, PluginStatus("stopped", "Deaktiviert"))
            return
        self._thread = threading.Thread(target=self._thread_main, daemon=True, name=PLUGIN_ID)
        self._thread.start()

    def _load_existing(self) -> None:
        event_counts: Counter[str] = Counter()
        players: dict[str, dict[str, Any]] = {}
        last_event_at: float | None = None
        for event_file in OUTPUT_ROOT.glob("*/*.json"):
            if event_file.stem not in EVENT_SET:
                continue
            try:
                record = json.loads(event_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(record, dict):
                continue
            name = str(record.get("player") or "").strip()
            if not name:
                continue
            count = max(0, int(record.get("count") or 0))
            received_at = float(record.get("last_received_at") or 0) or None
            event_counts[event_file.stem] += count
            state = players.setdefault(name, {"folder": event_file.parent.name, "events": Counter(), "event_times": {}, "last_event_at": None})
            state["events"][event_file.stem] = count
            state["event_times"][event_file.stem] = received_at
            if received_at and (state["last_event_at"] is None or received_at > state["last_event_at"]):
                state["last_event_at"] = received_at
            if received_at and (last_event_at is None or received_at > last_event_at):
                last_event_at = received_at
        with self._lock:
            for name, state in players.items():
                previous = self._players.get(name) or {}
                if previous.get("snapshot_online"):
                    state["snapshot_online"] = True
            for name, previous in self._players.items():
                if name not in players and previous.get("snapshot_online"):
                    players[name] = {**previous, "events": Counter(previous.get("events") or {}), "event_times": dict(previous.get("event_times") or {})}
            self._event_counts = event_counts
            self._players = players
            self._last_event_at = last_event_at
            self._recent.clear()

    def stop(self, wait: bool = False, timeout: float = 3.0) -> None:
        self._stop.set()
        self._stop_overlay()
        thread = self._thread
        if wait and thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=max(0.1, timeout))
        self._thread = None
        with self._lock:
            self._connected = False

    def _start_overlay(self) -> None:
        self._stop_overlay()
        if not _as_bool(self._settings.get("overlay_enabled"), True):
            return
        port = max(1024, min(65535, int(self._settings.get("overlay_port") or 17897)))
        try:
            server = _OverlayServer(port, self)
        except OSError as exc:
            self._log(f"Browserquelle konnte Port {port} nicht öffnen: {exc}")
            return
        self._overlay_server = server
        self._overlay_port = int(server.server_address[1])
        self._overlay_thread = threading.Thread(target=server.serve_forever, daemon=True, name=f"{PLUGIN_ID}-overlay")
        self._overlay_thread.start()
        self._log(f"Browserquelle bereit: {self.overlay_url()}")

    def _stop_overlay(self) -> None:
        server = self._overlay_server
        self._overlay_server = None
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        self._overlay_thread = None
        self._overlay_port = 0

    def overlay_url(self) -> str:
        port = self._overlay_port or int(self._settings.get("overlay_port") or 17897)
        return f"http://127.0.0.1:{port}/7d2d-w3bsock3t"

    def source_url(self, player_name: str, event: str) -> str:
        return f"{self.overlay_url()}/player/{quote(player_name, safe='')}/{quote(event, safe='')}"

    def source_index_html(self, player_name: str = "DefaultUser") -> str:
        english = self._ui_language == "en"
        open_label = "Open / edit" if english else "Öffnen / Bearbeiten"
        copy_label = "Copy URL" if english else "URL kopieren"
        intro = "All available player/event browser sources. Open a source to edit it directly in the browser." if english else "Alle verfügbaren Spieler-/Event-Browserquellen. Öffne eine Quelle, um sie direkt im Browser zu bearbeiten."
        rows = []
        for event in SOURCE_EVENTS:
            url = self.source_url(player_name, event)
            safe_url = html.escape(url, quote=True)
            event_open_label = ("Open / configure" if english else "Öffnen / Einstellen") if event == PLAYER_DEATH_ALERT else open_label
            rows.append(f"<section><div><b>{html.escape(event)}</b><small>{safe_url}</small></div><a href='{safe_url}'>{event_open_label}</a><button data-url='{safe_url}'>{copy_label}</button></section>")
        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>7d2d-w3bsock3t URLs</title><style>*{box-sizing:border-box}body{margin:0;padding:24px;background:#101014;color:#fff;font:16px 'Segoe UI',sans-serif}main{max-width:1100px;margin:auto}h1{color:#ff8a00}p{color:#bbb}section{display:grid;grid-template-columns:minmax(180px,1fr) auto auto;gap:12px;align-items:center;margin:10px 0;padding:14px;border-radius:12px;background:#1c1c22}small{display:block;margin-top:5px;color:#aaa;word-break:break-all}a,button{border:0;border-radius:8px;padding:9px 12px;background:#ff8a00;color:#111;text-decoration:none;font-weight:750;cursor:pointer}button{background:#34343e;color:#fff}@media(max-width:760px){section{grid-template-columns:1fr}a,button{text-align:center}}</style></head><body><main><h1>DefaultUser</h1><p>""" + html.escape(intro) + """</p>""" + "".join(rows) + """</main><script>document.querySelectorAll('button[data-url]').forEach(button=>button.onclick=async()=>{const old=button.textContent;await navigator.clipboard.writeText(button.dataset.url);button.textContent='✓';setTimeout(()=>button.textContent=old,1200)})</script></body></html>"""

    def _source_overrides(self) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        try:
            value = json.loads(str(self._settings.get("source_overrides_json") or "{}"))
            if isinstance(value, dict):
                result.update({str(k): dict(v) for k, v in value.items() if isinstance(v, dict)})
        except Exception:
            pass
        try:
            value = json.loads(SOURCE_OVERRIDES_FILE.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                result.update({str(k): dict(v) for k, v in value.items() if isinstance(v, dict)})
        except Exception:
            pass
        return result

    def save_source_override(self, player_name: str, event: str, settings: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "enabled", "label", "font_family", "font_size", "text_color", "accent_color",
            "background_fields_enabled", "field_background_color", "position_x", "position_y",
            "avatar_path", "show_avatar", "show_player_name", "show_label", "show_counter", "layout", "elements",
            "death_display_type", "death_media_url", "death_text", "death_duration", "death_player",
        }
        clean = {key: value for key, value in settings.items() if key in allowed}
        clean["enabled"] = _as_bool(clean.get("enabled"), True)
        clean["font_size"] = max(10, min(160, int(clean.get("font_size") or 30)))
        clean["position_x"] = max(0, int(float(clean.get("position_x") or 16)))
        clean["position_y"] = max(0, int(float(clean.get("position_y") or 16)))
        if "death_display_type" in clean:
            clean["death_display_type"] = str(clean.get("death_display_type") or "text") if str(clean.get("death_display_type") or "text") in {"text", "image", "video"} else "text"
        if "death_media_url" in clean:
            clean["death_media_url"] = str(clean.get("death_media_url") or "")[:2048]
        if "death_text" in clean:
            clean["death_text"] = str(clean.get("death_text") or "")[:1000]
        if "death_duration" in clean:
            clean["death_duration"] = max(0.1, min(3600.0, float(clean.get("death_duration") or 6)))
        stored: dict[str, Any] = {}
        try:
            loaded = json.loads(SOURCE_OVERRIDES_FILE.read_text(encoding="utf-8"))
            stored = loaded if isinstance(loaded, dict) else {}
        except Exception:
            stored = {}
        source_key = self._source_key(player_name, event)
        previous = stored.get(source_key) if isinstance(stored.get(source_key), dict) else {}
        stored[source_key] = {**previous, **clean}
        _atomic_json(SOURCE_OVERRIDES_FILE, stored)
        return stored[source_key]

    def save_avatar(self, player_name: str, event: str, filename: str, content: bytes) -> Path:
        suffix = Path(filename).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
            raise ValueError("Nur PNG, JPG, WEBP, GIF oder BMP sind erlaubt")
        AVATAR_DIR.mkdir(parents=True, exist_ok=True)
        target = AVATAR_DIR / f"{_player_folder(player_name)}__{event}{suffix}"
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(content)
        temporary.replace(target)
        overrides = self._source_overrides()
        current = dict(overrides.get(self._source_key(player_name, event), {}))
        current["avatar_path"] = str(target)
        self.save_source_override(player_name, event, current)
        return target

    def save_death_media(self, player_name: str, filename: str, content: bytes) -> Path:
        suffix = Path(filename).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".mp4", ".webm", ".ogg"}:
            raise ValueError("Nur Bild- oder Videodateien sind erlaubt")
        DEATH_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        prefix = _player_folder(player_name)
        target = DEATH_MEDIA_DIR / f"{prefix}{suffix}"
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(content)
        temporary.replace(target)
        for old_path in DEATH_MEDIA_DIR.glob(prefix + ".*"):
            if old_path != target and old_path.is_file():
                try:
                    old_path.unlink()
                except OSError:
                    pass
        current = dict(self._source_overrides().get(self._source_key(player_name, PLAYER_DEATH_ALERT), {}))
        current["death_media_url"] = f"/death-media?player={quote(player_name, safe='')}&v={target.stat().st_mtime_ns}"
        self.save_source_override(player_name, PLAYER_DEATH_ALERT, current)
        return target

    def death_media_path(self, player_name: str) -> Path | None:
        prefix = _player_folder(player_name)
        try:
            candidates = [path for path in DEATH_MEDIA_DIR.glob(prefix + ".*") if path.is_file() and not path.name.endswith(".tmp")]
            return max(candidates, key=lambda path: path.stat().st_mtime_ns) if candidates else None
        except Exception:
            return None

    @staticmethod
    def _source_key(player_name: str, event: str) -> str:
        return f"{player_name}\n{event}"

    def avatar_path(self, player_name: str, event: str = "") -> Path | None:
        override = self._source_overrides().get(self._source_key(player_name, event), {}) if event else {}
        candidate = Path(str(override.get("avatar_path") or "").strip().strip('"')) if str(override.get("avatar_path") or "").strip() else _avatar_map(self._settings.get("avatars_text")).get(player_name)
        if candidate is None:
            return None
        try:
            resolved = candidate.expanduser().resolve()
            if resolved.is_file() and resolved.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
                return resolved
        except Exception:
            pass
        return None

    def overlay_snapshot(self, source_player: str = "", source_event: str = "") -> dict[str, Any]:
        snapshot = self.runtime_snapshot()
        selected_names = [part.strip() for part in str(self._settings.get("overlay_players") or "").split(",") if part.strip()] or ["DefaultUser"]
        selected = {name.casefold() for name in selected_names}
        players = list(snapshot["players"])
        existing = {player["name"].casefold() for player in players}
        for name in selected_names:
            if name.casefold() not in existing:
                players.append({"name": name, "folder": str(OUTPUT_ROOT / _player_folder(name)), "events": {}, "last_event_at": None})
                existing.add(name.casefold())
        if source_player and not (source_event == PLAYER_DEATH_ALERT and source_player.casefold() == "defaultuser"):
            players = [player for player in players if player["name"] == source_player]
        recent_by_player: dict[str, str] = {}
        for item in snapshot["recent"]:
            recent_by_player.setdefault(str(item.get("player") or ""), str(item.get("event") or ""))
        for player in players:
            events = player.get("events") or {}
            player["kills"] = int(events.get("PlayerKillEntity") or 0)
            player["deaths"] = int(events.get("PlayerDeath") or 0)
            player["zombie_kills"] = int(events.get("PlayerKillZombie") or 0)
            player["animal_kills"] = int(events.get("PlayerKillAnimal") or 0)
            player["damage_events"] = int(events.get("PlayerDamage") or 0)
            player["total_damage"] = 0
            try:
                damage_record = json.loads((Path(player["folder"]) / "PlayerDamage.json").read_text(encoding="utf-8"))
                if isinstance(damage_record, dict):
                    player["total_damage"] = int(damage_record.get("total_damage") or 0)
            except Exception:
                pass
            player["last_event"] = recent_by_player.get(player["name"], "")
            avatar_event = source_event if source_player else ""
            avatar_path = self.avatar_path(player["name"], avatar_event)
            avatar_version = ""
            if avatar_path is not None:
                try:
                    avatar_version = str(avatar_path.stat().st_mtime_ns)
                except Exception:
                    avatar_version = "1"
            player["avatar_url"] = f"/avatar?player={quote(player['name'], safe='')}&event={quote(avatar_event, safe='')}&v={quote(avatar_version, safe='')}" if avatar_path else ""
            player["source_urls"] = {event: self.source_url(player["name"], event) for event in SOURCE_EVENTS}
            player["player_death_received_at"] = float((player.get("event_times") or {}).get("PlayerDeath") or 0)
        all_overrides = self._source_overrides()
        own_override = all_overrides.get(self._source_key(source_player, source_event), {}) if source_player and source_event else {}
        own_override = own_override if isinstance(own_override, dict) else {}
        override: dict[str, Any] = {}
        if source_player and source_event and source_player.casefold() != "defaultuser":
            template = all_overrides.get(self._source_key("DefaultUser", source_event), {})
            if isinstance(template, dict):
                override = copy.deepcopy(template)
                # Avatars are intentionally always player-specific.
                override.pop("avatar_path", None)
        override.update(copy.deepcopy(own_override))
        if source_event in {"PlayerJoin", "PlayerLeave"} and not isinstance(override.get("elements"), list):
            override["elements"] = [
                {"id":"avatar","type":"avatar","x":20,"y":20,"w":130,"h":130,"z":20,"font_size":30,"color":"#ffffff","fill":"#000000","opacity":0,"radius":65},
                {"id":"name","type":"text","text":"","x":170,"y":35,"w":410,"h":70,"z":20,"font_size":46,"font":"Segoe UI","color":"#ff8a00","fill":"#333333","opacity":82,"radius":16},
                {"id":"label","type":"label","text":"","x":170,"y":112,"w":260,"h":55,"z":20,"font_size":30,"font":"Segoe UI","color":"#ffffff","fill":"#333333","opacity":82,"radius":14},
            ]
        if source_player and source_event and not _as_bool(override.get("enabled"), True):
            players = []
        style = {
            "font_family": str(self._settings.get("font_family") or "Segoe UI"),
            "font_size": max(10, min(120, int(self._settings.get("font_size") or 30))),
            "text_color": str(self._settings.get("text_color") or "#FFFFFF"),
            "accent_color": str(self._settings.get("accent_color") or "#FF8A00"),
            "background_fields_enabled": _as_bool(self._settings.get("background_fields_enabled"), True),
            "field_background_color": str(self._settings.get("field_background_color") or "rgba(15,15,18,0.72)"),
        }
        for key in ("font_family", "font_size", "text_color", "accent_color", "background_fields_enabled", "field_background_color", "position_x", "position_y"):
            if key in override:
                style[key] = override[key]
        visible = {key: _as_bool(self._settings.get(key), True) for key in (
            "show_avatar", "show_player_name", "show_kills", "show_deaths", "show_zombie_kills",
            "show_animal_kills", "show_damage", "show_last_event",
        )}
        visible.setdefault("show_label", True)
        visible.setdefault("show_counter", True)
        for key in ("show_avatar", "show_player_name", "show_label", "show_counter"):
            if key in override:
                visible[key] = _as_bool(override.get(key), True)
        return {
            "players": players,
            "style": style,
            "visible": visible,
            "source_player": source_player,
            "source_event": source_event,
            "source_label": str(override.get("label") or ("Gegner-Kills" if source_event == "PlayerKillZombie" else source_event)),
            "source_settings": override,
            "language": self._ui_language,
        }

    def overlay_html_v3(self, source_player: str, source_event: str) -> str:
        query = f"?player={quote(source_player, safe='')}&event={quote(source_event, safe='')}"
        en = self._ui_language == "en"
        t = {
            "edit": "Edit", "title": "Layout editor", "add_text": "Add text", "add_rect": "Add rectangle", "add_circle": "Add circle",
            "delete": "Delete element", "font": "Font", "size": "Font size", "text": "Text / label", "color": "Text color",
            "fill": "Background / fill color", "opacity": "Fill opacity", "radius": "Corner radius", "layer": "Layer",
            "avatar": "Choose avatar", "save": "Save", "close": "Close", "saved": "Saved.",
            "align": "Text alignment", "left": "Left", "center": "Center", "right": "Right", "load_fonts": "Load system fonts",
        }
        if not en:
            t.update({"edit":"Bearbeiten","title":"Layout-Editor","add_text":"Text hinzufügen","add_rect":"Rechteck hinzufügen","add_circle":"Kreis hinzufügen","delete":"Element löschen","font":"Schriftart","size":"Schriftgröße","text":"Text / Beschriftung","color":"Textfarbe","fill":"Hintergrund-/Füllfarbe","opacity":"Transparenz der Füllung","radius":"Eckenradius","layer":"Ebene","avatar":"Avatar auswählen","save":"Speichern","close":"Schließen","saved":"Gespeichert.","align":"Textausrichtung","left":"Links","center":"Mittig","right":"Rechts","load_fonts":"Systemschriftarten laden"})
        template = """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>7d2d layout</title><style>
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;overflow:hidden;background:transparent!important}.stage{position:fixed;inset:0}.item{position:absolute;display:flex;align-items:center;overflow:visible;white-space:nowrap;user-select:none;touch-action:none}.item img{width:100%;height:100%;object-fit:contain}.item.shape{display:block}.editing .item{outline:1px dashed #ff8a00;cursor:move}.editing .item.selected{outline:3px solid #ff8a00}.handle{display:none;position:absolute;right:-8px;bottom:-8px;width:17px;height:17px;background:#ff8a00;border-radius:3px;cursor:nwse-resize}.editing .selected .handle{display:block}.edit{position:fixed;right:12px;top:12px;z-index:10001;padding:10px 14px;border:0;border-radius:9px;background:#ff8a00;color:#111;font-weight:800}.panel{display:none;position:fixed;right:12px;top:60px;z-index:10000;width:min(370px,calc(100% - 24px));max-height:calc(100vh - 72px);overflow:auto;padding:15px;background:rgba(18,18,22,.98);color:#fff;border-radius:13px;font:14px 'Segoe UI',sans-serif}.editing .panel{display:block}.panel label{display:block;margin:9px 0}.panel input,.panel select{width:100%;padding:7px}.panel button{padding:8px 10px;margin:5px 4px 5px 0}.row{display:flex;flex-wrap:wrap;gap:4px}.selected{color:#ff8a00;font-weight:800}</style></head><body><div id='stage' class='stage'></div><button id='edit' class='edit'>✎</button><aside id='panel' class='panel'><h3 id='title'></h3><div class='row'><button id='addText'></button><button id='addRect'></button><button id='addCircle'></button></div><div id='selected' class='selected'></div><label id='textL'></label><input id='text'><label id='fontL'></label><select id='font'><option>Segoe UI</option><option>Arial</option><option>Verdana</option><option>Tahoma</option><option>Trebuchet MS</option><option>Georgia</option><option>Times New Roman</option><option>Impact</option><option>Comic Sans MS</option><option>Courier New</option></select><label id='sizeL'></label><input id='size' type='number' min='8' max='250'><label id='colorL'></label><input id='color' type='color'><label id='fillL'></label><input id='fill' type='color'><label id='opacityL'></label><input id='opacity' type='range' min='0' max='100'><label id='radiusL'></label><input id='radius' type='range' min='0' max='200'><label id='layerL'></label><input id='layer' type='number' min='-1000' max='1000'><label id='avatarL'></label><input id='avatar' type='file' accept='image/png,image/jpeg,image/webp,image/gif,image/bmp'><div class='row'><button id='delete'></button><button id='save'></button><button id='close'></button></div><div id='result'></div></aside><script>
const T=__T__,Q=__Q__,q=id=>document.getElementById(id),stage=q('stage');for(const [id,key] of [['title','title'],['addText','add_text'],['addRect','add_rect'],['addCircle','add_circle'],['textL','text'],['fontL','font'],['sizeL','size'],['colorL','color'],['fillL','fill'],['opacityL','opacity'],['radiusL','radius'],['layerL','layer'],['avatarL','avatar'],['delete','delete'],['save','save'],['close','close']])q(id).textContent=T[key];q('edit').textContent='✎ '+T.edit;
let state=null,elements=[],selected='',editing=false,action=null;const base=()=>[{id:'avatar',type:'avatar',x:20,y:20,w:130,h:130,z:20,font_size:30,color:'#ffffff',fill:'#000000',opacity:0,radius:65},{id:'name',type:'text',text:'',x:170,y:25,w:410,h:70,z:20,font_size:46,font:'Segoe UI',color:'#ff8a00',fill:'#333333',opacity:82,radius:16},{id:'label',type:'label',text:'',x:170,y:105,w:230,h:55,z:20,font_size:30,font:'Segoe UI',color:'#ffffff',fill:'#333333',opacity:82,radius:14},{id:'counter',type:'counter',x:420,y:105,w:150,h:55,z:20,font_size:40,font:'Segoe UI',color:'#ff8a00',fill:'#333333',opacity:82,radius:14}];function rgba(hex,a){const n=parseInt(String(hex||'#000000').slice(1),16);return `rgba(${(n>>16)&255},${(n>>8)&255},${n&255},${Math.max(0,Math.min(100,Number(a||0)))/100})`}function value(p,e){const m={ChatMessage:p.events.ChatMessage||0,PlayerDeath:p.deaths,PlayerKillZombie:p.zombie_kills,PlayerKillAnimal:p.animal_kills,PlayerJoin:p.events.PlayerJoin||0,PlayerLeave:p.events.PlayerLeave||0,PlayerSpawnIn:p.events.PlayerSpawnIn||0,PlayerDamage:p.total_damage,PlayerKillEntity:p.kills};return m[e]??0}function content(el,p){if(el.type==='avatar')return p.avatar_url?`<img src='${p.avatar_url}&v=${Date.now()}'>`:'';if(el.type==='counter')return value(p,state.source_event);if(el.id==='name')return p.name;if(el.id==='label')return state.source_label;return el.text||''}function render(){if(!state)return;const p=(state.players||[])[0];if(!p){stage.innerHTML='';return}stage.innerHTML=elements.slice().sort((a,b)=>(a.z||0)-(b.z||0)).map(el=>`<div class='item ${el.type==='shape'?'shape':''} ${editing&&selected===el.id?'selected':''}' data-id='${el.id}' style='left:${el.x}px;top:${el.y}px;width:${el.w}px;height:${el.h}px;z-index:${el.z||0};font:${el.font_size||30}px ${JSON.stringify(el.font||'Segoe UI')};color:${el.color||'#fff'};background:${rgba(el.fill,el.opacity)};border-radius:${el.type==='circle'?'50%':(el.radius||0)+'px'}'>${content(el,p)}<i class='handle'></i></div>`).join('');wire()}function current(){return elements.find(x=>x.id===selected)}function select(id){selected=id;const el=current();if(!el)return;q('selected').textContent=el.id;q('text').value=el.text||'';q('font').value=el.font||'Segoe UI';q('size').value=el.font_size||30;q('color').value=el.color||'#ffffff';q('fill').value=el.fill||'#000000';q('opacity').value=el.opacity??0;q('radius').value=el.radius??0;q('layer').value=el.z??0}function wire(){stage.querySelectorAll('.item').forEach(node=>{node.onpointerdown=ev=>{if(!editing)return;ev.preventDefault();select(node.dataset.id);render();const fresh=stage.querySelector(`[data-id="${selected}"]`),el=current();action={resize:ev.target.classList.contains('handle'),sx:ev.clientX,sy:ev.clientY,start:{...el}};fresh.setPointerCapture(ev.pointerId)};node.onpointermove=ev=>{if(!editing||!action)return;const el=current(),dx=ev.clientX-action.sx,dy=ev.clientY-action.sy;if(action.resize){el.w=Math.max(16,action.start.w+dx);el.h=Math.max(16,action.start.h+dy)}else{el.x=Math.max(0,action.start.x+dx);el.y=Math.max(0,action.start.y+dy)}const n=stage.querySelector(`[data-id="${el.id}"]`);if(n){n.style.left=el.x+'px';n.style.top=el.y+'px';n.style.width=el.w+'px';n.style.height=el.h+'px'}};node.onpointerup=()=>action=null})}function add(type){const id=type+'_'+Date.now(),z=Math.max(0,...elements.map(x=>Number(x.z||0)))+1,e={id,type:type==='rect'||type==='circle'?'shape':'text',text:type==='text'?'New label':'',x:100,y:180,w:type==='text'?230:180,h:type==='text'?55:120,z,font_size:30,font:'Segoe UI',color:'#ffffff',fill:'#ff8a00',opacity:type==='text'?0:75,radius:type==='circle'?90:12};if(type==='circle')e.type='circle';elements.push(e);select(id);render()}function update(){const el=current();if(!el)return;el.text=q('text').value;el.font=q('font').value;el.font_size=Number(q('size').value)||30;el.color=q('color').value;el.fill=q('fill').value;el.opacity=Number(q('opacity').value);el.radius=Number(q('radius').value);el.z=Number(q('layer').value)||0;render()}for(const id of ['text','font','size','color','fill','opacity','radius','layer'])q(id).oninput=update;q('addText').onclick=()=>add('text');q('addRect').onclick=()=>add('rect');q('addCircle').onclick=()=>add('circle');q('delete').onclick=()=>{elements=elements.filter(x=>x.id!==selected);selected=elements[0]?.id||'';if(selected)select(selected);render()};q('edit').onclick=()=>{editing=true;document.body.classList.add('editing');if(!selected&&elements.length)select(elements[0].id);render()};q('close').onclick=()=>{editing=false;document.body.classList.remove('editing');render()};q('save').onclick=async()=>{const settings={...(state.source_settings||{}),enabled:true,elements};const out=await fetch('/source-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({player:state.source_player,event:state.source_event,settings})}).then(r=>r.json());q('result').textContent=out.ok?T.saved:('Error: '+(out.error||'?'));if(out.ok)state.source_settings=out.settings};q('avatar').onchange=async()=>{const f=q('avatar').files[0];if(!f)return;const u='/avatar-upload?player='+encodeURIComponent(state.source_player)+'&event='+encodeURIComponent(state.source_event)+'&filename='+encodeURIComponent(f.name);const out=await fetch(u,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f}).then(r=>r.json());if(out.ok){state=await fetch('/state'+Q+'&a='+Date.now()).then(r=>r.json());render();q('result').textContent=T.saved}};async function poll(){if(!editing)try{state=await fetch('/state'+Q+'&t='+Date.now(),{cache:'no-store'}).then(r=>r.json());elements=Array.isArray(state.source_settings?.elements)?structuredClone(state.source_settings.elements):base();render()}catch(e){}setTimeout(poll,500)}poll();
let stateSig='';function applyLive(next){state=next;const p=(next.players||[])[0];if(!p)return;const texts={name:p.name,label:next.source_label,counter:value(p,next.source_event)};for(const [id,val] of Object.entries(texts)){const n=stage.querySelector(`[data-id="${id}"]`);if(n&&n.firstChild&&n.firstChild.nodeType===3&&n.firstChild.nodeValue!==String(val))n.firstChild.nodeValue=String(val)}const img=stage.querySelector('[data-id="avatar"] img');if(img&&p.avatar_url&&img.dataset.stableSrc!==p.avatar_url){img.dataset.stableSrc=p.avatar_url;img.src=p.avatar_url}}async function stablePoll(){try{const next=await fetch('/state'+Q+'&sync='+Date.now(),{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error('state '+r.status);return r.json()});const nextElements=Array.isArray(next.source_settings?.elements)?next.source_settings.elements:base(),sig=JSON.stringify(nextElements);if(!editing&&sig!==stateSig){state=next;elements=structuredClone(nextElements);stateSig=sig;render()}else if(!editing)applyLive(next)}catch(e){}setTimeout(stablePoll,1000)}poll=stablePoll;document.addEventListener('visibilitychange',()=>{if(!document.hidden)stablePoll()});window.addEventListener('pageshow',stablePoll);window.addEventListener('online',stablePoll);
q('font').insertAdjacentHTML('afterend',`<button id='loadFonts' type='button'>${T.load_fonts}</button><label id='alignL'>${T.align}</label><select id='align'><option value='left'>${T.left}</option><option value='center'>${T.center}</option><option value='right'>${T.right}</option></select>`);const ensureFont=family=>{const name=String(family||'Segoe UI');if(![...q('font').options].some(o=>o.value===name)){const o=document.createElement('option');o.value=o.textContent=name;q('font').appendChild(o)}q('font').value=name};async function loadFonts(){try{if(typeof window.queryLocalFonts!=='function')throw new Error('Local Font Access API unavailable');const selectedFont=current()?.font||q('font').value||'Segoe UI',fonts=await window.queryLocalFonts(),families=[...new Set(fonts.map(f=>f.family).filter(Boolean))].sort((a,b)=>a.localeCompare(b));q('font').replaceChildren(...families.map(name=>{const o=document.createElement('option');o.value=o.textContent=name;return o}));ensureFont(selectedFont);q('result').textContent=families.length+' '+T.font}catch(e){q('result').textContent=String(e.message||e)}}q('loadFonts').onclick=loadFonts;const renderWithAlignment=render;render=function(){renderWithAlignment();for(const node of stage.querySelectorAll('.item')){const el=elements.find(x=>x.id===node.dataset.id),align=el?.align||'left';node.style.justifyContent=align==='center'?'center':align==='right'?'flex-end':'flex-start';node.style.textAlign=align}};const fillWithAlignment=select;select=function(id){fillWithAlignment(id);const el=current();if(el){ensureFont(el.font||'Segoe UI');q('align').value=el.align||'left'}};q('align').onchange=()=>{const el=current();if(!el)return;el.align=q('align').value;render()};
function fitAutoWidths(){requestAnimationFrame(()=>{for(const node of stage.querySelectorAll('.item')){const el=elements.find(x=>x.id===node.dataset.id);if(!el||['avatar','shape','circle'].includes(el.type))continue;const minimum=Math.max(16,Number(el.w)||16);node.style.width=minimum+'px';const needed=Math.ceil(node.scrollWidth)+16;node.style.width=Math.max(minimum,needed)+'px'}})}const renderWithAutoWidth=render;render=function(){renderWithAutoWidth();fitAutoWidths()};const applyLiveWithAutoWidth=applyLive;applyLive=function(next){applyLiveWithAutoWidth(next);fitAutoWidths()};
</script></body></html>"""
        hover_style = "<style>.edit{opacity:0;pointer-events:none;transition:opacity .2s}body:hover .edit,.editing .edit{opacity:.92;pointer-events:auto}</style>"
        return template.replace("</head>", hover_style + "</head>").replace("__T__", json.dumps(t, ensure_ascii=False)).replace("__Q__", json.dumps(query))

    def player_death_alert_html(self, player_name: str) -> str:
        english = self._ui_language == "en"
        words = {
            "edit": "Edit" if english else "Bearbeiten", "title": "Player death display" if english else "Spielertod-Anzeige",
            "type": "Display type" if english else "Anzeigeart", "text": "Text" if english else "Text",
            "image": "Image" if english else "Bild", "video": "Video" if english else "Video",
            "content": "Text" if english else "Text", "url": "Image/video URL" if english else "Bild-/Video-URL",
            "file": "Upload image/video" if english else "Bild/Video hochladen",
            "player": "Player" if english else "Spieler",
            "duration": "Display duration (seconds)" if english else "Anzeigedauer (Sekunden)",
            "save": "Save" if english else "Speichern", "close": "Close" if english else "Schließen",
            "test": "Test display" if english else "Anzeige testen", "saved": "Saved." if english else "Gespeichert.",
        }
        template = r'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PlayerDeathAlert</title><style>*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;overflow:hidden;background:transparent}.display{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;opacity:0;visibility:hidden;transition:opacity .25s}.display.show{opacity:1;visibility:visible}.display img,.display video{width:100%;height:100%;object-fit:contain}.display .text{color:#fff;font:800 64px Segoe UI;text-align:center;text-shadow:0 3px 9px #000}.edit{position:fixed;right:12px;top:12px;z-index:5;padding:9px 13px;border:0;border-radius:8px;background:#ff8a00;color:#111;font-weight:800}.panel{display:none;position:fixed;right:12px;top:58px;z-index:4;width:350px;padding:15px;border-radius:12px;background:#15151b;color:#fff;font:14px Segoe UI}.panel.open{display:block}.panel label{display:block;margin:9px 0}.panel input,.panel select{width:100%;padding:7px}.panel button{padding:8px 11px;margin:6px 4px 0 0}</style></head><body><div id="display" class="display"></div><button id="edit" class="edit"></button><aside id="panel" class="panel"><b id="title"></b><label><span id="playerL"></span><select id="deathPlayer"></select></label><label><span id="typeL"></span><select id="type"><option value="text"></option><option value="image"></option><option value="video"></option></select></label><label><span id="textL"></span><input id="text"></label><label><span id="urlL"></span><input id="url"></label><label><span id="fileL"></span><input id="file" type="file" accept="image/*,video/*"></label><label><span id="durationL"></span><input id="duration" type="number" min="0.1" max="3600" step="0.1"></label><button id="save"></button><button id="test"></button><button id="close"></button><div id="result"></div></aside><script>
const W=__WORDS__,configPlayer=__PLAYER__,q=id=>document.getElementById(id),display=q('display'),panel=q('panel');q('edit').textContent='✎ '+W.edit;q('title').textContent=W.title;q('playerL').textContent=W.player;q('typeL').textContent=W.type;q('textL').textContent=W.content;q('urlL').textContent=W.url;q('fileL').textContent=W.file;q('durationL').textContent=W.duration;q('save').textContent=W.save;q('test').textContent=W.test;q('close').textContent=W.close;q('type').options[0].textContent=W.text;q('type').options[1].textContent=W.image;q('type').options[2].textContent=W.video;let state=null,lastDeath=0,hideTimer=null,ready=false,activePlayer='';function settings(){return state?.source_settings||{}}function players(){return(state?.players||[]).filter(p=>String(p.name||'').toLowerCase()!=='defaultuser')}function selectedPlayer(){return q('deathPlayer').value||settings().death_player||players()[0]?.name||''}function refreshPlayers(){const wanted=settings().death_player||activePlayer||players()[0]?.name||'';q('deathPlayer').innerHTML=players().map(p=>`<option></option>`).join('');players().forEach((p,i)=>{q('deathPlayer').options[i].value=p.name;q('deathPlayer').options[i].textContent=p.name});if([...q('deathPlayer').options].some(o=>o.value===wanted))q('deathPlayer').value=wanted;activePlayer=selectedPlayer()}function fill(){const s=settings();refreshPlayers();q('type').value=s.death_display_type||'text';q('text').value=s.death_text||'{player} ist gestorben';q('url').value=s.death_media_url||'';q('duration').value=s.death_duration||6}function show(deadPlayer=selectedPlayer()){const s=settings(),type=s.death_display_type||'text',url=s.death_media_url||'';display.innerHTML=type==='video'?`<video src="${url}" autoplay playsinline></video>`:type==='image'?`<img src="${url}">`:`<div class="text"></div>`;if(type==='text')display.firstChild.textContent=(s.death_text||'{player} ist gestorben').replaceAll('{player}',deadPlayer);display.classList.add('show');const video=display.querySelector('video');if(video){video.currentTime=0;video.play().catch(()=>{})}clearTimeout(hideTimer);hideTimer=setTimeout(()=>{display.classList.remove('show');if(video){video.pause();video.currentTime=0}},Math.max(.1,Number(s.death_duration||6))*1000)}q('edit').onclick=()=>{fill();panel.classList.add('open')};q('close').onclick=()=>panel.classList.remove('open');q('test').onclick=()=>show();q('deathPlayer').onchange=()=>{activePlayer=selectedPlayer();const p=players().find(x=>x.name===activePlayer);lastDeath=Number(p?.player_death_received_at||0);ready=true};q('file').onchange=async()=>{const f=q('file').files[0];if(!f)return;const out=await fetch('/death-media-upload?player='+encodeURIComponent(configPlayer)+'&filename='+encodeURIComponent(f.name),{method:'POST',body:f}).then(r=>r.json());if(out.ok)q('url').value=out.url;else q('result').textContent=out.error||'Error'};q('save').onclick=async()=>{const s={...settings(),enabled:true,death_player:selectedPlayer(),death_display_type:q('type').value,death_text:q('text').value,death_media_url:q('url').value.trim(),death_duration:Number(q('duration').value)||6};const out=await fetch('/source-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({player:configPlayer,event:'PlayerDeathAlert',settings:s})}).then(r=>r.json());if(out.ok){state.source_settings=out.settings;activePlayer=s.death_player;const p=players().find(x=>x.name===activePlayer);lastDeath=Number(p?.player_death_received_at||0);ready=true;q('result').textContent=W.saved}else q('result').textContent=out.error||'Error'};async function poll(){try{const next=await fetch('/state?player='+encodeURIComponent(configPlayer)+'&event=PlayerDeathAlert&t='+Date.now(),{cache:'no-store'}).then(r=>r.json());state=next;const configured=settings().death_player||activePlayer||players()[0]?.name||'';if(configured!==activePlayer){activePlayer=configured;ready=false}const p=players().find(x=>x.name===activePlayer),stamp=Number(p?.player_death_received_at||0);if(!ready){lastDeath=stamp;ready=true}else if(stamp>lastDeath){lastDeath=stamp;show(activePlayer)}}catch(e){}setTimeout(poll,300)}poll();
</script></body></html>'''
        hover_style = "<style>.edit{opacity:0;pointer-events:none;transition:opacity .2s}body:hover .edit{opacity:.92;pointer-events:auto}</style>"
        return template.replace("</head>", hover_style + "</head>").replace("__WORDS__", json.dumps(words, ensure_ascii=False)).replace("__PLAYER__", json.dumps(player_name, ensure_ascii=False))

    def overlay_html_v2(self, source_player: str, source_event: str) -> str:
        source_query = f"?player={quote(source_player, safe='')}&event={quote(source_event, safe='')}"
        english = self._ui_language == "en"
        words = {
            "edit": "Edit" if english else "Bearbeiten", "title": "Edit browser source" if english else "Browserquelle bearbeiten",
            "select": "Click an element, then drag or resize it with the lower-right handle." if english else "Element anklicken, dann ziehen oder am Griff unten rechts skalieren.",
            "font": "Font" if english else "Schriftart", "text_size": "Selected element font size" if english else "Schriftgröße des Elements",
            "text": "Text color" if english else "Textfarbe", "accent": "Accent color" if english else "Akzentfarbe",
            "background": "Background field" if english else "Hintergrundfeld", "background_color": "Background color (CSS)" if english else "Hintergrundfarbe (CSS)",
            "avatar": "Choose avatar" if english else "Avatar auswählen", "show_avatar": "Show avatar" if english else "Avatar anzeigen",
            "show_name": "Show player name" if english else "Spielername anzeigen", "label": "Label" if english else "Beschriftung",
            "show_label": "Show label" if english else "Label anzeigen", "show_counter": "Show counter" if english else "Counter anzeigen",
            "hide_selected": "Hide selected element" if english else "Ausgewähltes Element ausblenden",
            "save": "Save" if english else "Speichern", "close": "Close" if english else "Schließen", "saved": "Saved." if english else "Gespeichert.",
        }
        template = """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>7d2d-w3bsock3t</title><style>
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;overflow:hidden;background:transparent!important}.stage{position:fixed;inset:0}.el{position:absolute;color:var(--text);font-family:var(--font);font-size:var(--size);display:flex;align-items:center;overflow:visible;user-select:none;touch-action:none}.el.avatar img{width:100%;height:100%;object-fit:cover;border-radius:50%;border:3px solid var(--accent)}.el.name,.el.label,.el.counter{text-shadow:0 2px 5px rgba(0,0,0,.8);white-space:nowrap}.el.name,.el.counter{color:var(--accent);font-weight:800}.field-bg{background:var(--field-bg);border-radius:12px;padding:8px}.editing .el{outline:1px dashed rgba(255,138,0,.65);cursor:move}.editing .el.selected{outline:3px solid #ff8a00}.resize{display:none;position:absolute;right:-7px;bottom:-7px;width:16px;height:16px;border-radius:3px;background:#ff8a00;cursor:nwse-resize}.editing .selected .resize{display:block}.editBtn{position:fixed;right:12px;top:12px;z-index:1002;border:0;border-radius:9px;padding:9px 12px;background:#ff8a00;color:#111;font-weight:800}.panel{display:none;position:fixed;right:12px;top:58px;z-index:1001;width:min(360px,calc(100% - 24px));max-height:calc(100vh - 70px);overflow:auto;padding:15px;border-radius:12px;background:rgba(18,18,22,.98);color:white;font:14px 'Segoe UI',sans-serif}.editing .panel{display:block}.panel label{display:block;margin:9px 0}.panel input,.panel select{width:100%;padding:7px}.panel input[type=checkbox]{width:auto}.panel button{padding:8px 12px;margin:8px 5px 0 0}.hint{color:#bbb;margin:7px 0}.selectedName{color:#ff8a00;font-weight:800}</style></head><body><div id='stage' class='stage'></div><button id='editBtn' class='editBtn'></button><aside id='panel' class='panel'><b id='panelTitle'></b><div class='hint' id='hint'></div><div class='selectedName' id='selectedName'>-</div><label id='fontLabel'></label><select id='font'><option>Segoe UI</option><option>Arial</option><option>Verdana</option><option>Tahoma</option><option>Trebuchet MS</option><option>Georgia</option><option>Times New Roman</option><option>Impact</option><option>Comic Sans MS</option><option>Courier New</option></select><label id='sizeLabel'></label><input id='fontSize' type='number' min='8' max='200'><label id='textLabel'></label><input id='textColor' type='color'><label id='accentLabel'></label><input id='accentColor' type='color'><label><input id='bgEnabled' type='checkbox'> <span id='bgLabel'></span></label><label id='bgColorLabel'></label><input id='bgColor'><label id='labelLabel'></label><input id='customLabel'><label><input id='showAvatar' type='checkbox'> <span id='showAvatarLabel'></span></label><label><input id='showName' type='checkbox'> <span id='showNameLabel'></span></label><label id='avatarLabel'></label><input id='avatarFile' type='file' accept='image/png,image/jpeg,image/webp,image/gif,image/bmp'><button id='save'></button><button id='close'></button><div id='result'></div></aside><script>
const I=__I18N__,sourceQuery=__SOURCE_QUERY__,stage=document.getElementById('stage'),q=id=>document.getElementById(id);q('editBtn').textContent='✎ '+I.edit;q('panelTitle').textContent=I.title;q('hint').textContent=I.select;q('fontLabel').textContent=I.font;q('sizeLabel').textContent=I.text_size;q('textLabel').textContent=I.text;q('accentLabel').textContent=I.accent;q('bgLabel').textContent=I.background;q('bgColorLabel').textContent=I.background_color;q('labelLabel').textContent=I.label;q('showAvatarLabel').textContent=I.show_avatar;q('showNameLabel').textContent=I.show_name;q('avatarLabel').textContent=I.avatar;q('save').textContent=I.save;q('close').textContent=I.close;
q('showName').closest('label').insertAdjacentHTML('afterend',`<label><input id='showLabel' type='checkbox'> ${I.show_label}</label><label><input id='showCounter' type='checkbox'> ${I.show_counter}</label>`);q('save').insertAdjacentHTML('beforebegin',`<button id='hideSelected' type='button'>${I.hide_selected}</button>`);
let state=null,editing=false,selected='name',action=null,draftLayout={};const defaults={avatar:{x:18,y:18,w:110,h:110,font_size:30,background_enabled:false},name:{x:145,y:24,w:340,h:52,font_size:34,background_enabled:false},label:{x:145,y:82,w:180,h:44,font_size:25,background_enabled:true},counter:{x:335,y:82,w:150,h:44,font_size:34,background_enabled:true}};function metric(p,e){const m={ChatMessage:p.events.ChatMessage||0,PlayerDeath:p.deaths,PlayerKillZombie:p.zombie_kills,PlayerKillAnimal:p.animal_kills,PlayerJoin:p.events.PlayerJoin||0,PlayerLeave:p.events.PlayerLeave||0,PlayerSpawnIn:p.events.PlayerSpawnIn||0,PlayerDamage:p.total_damage,PlayerKillEntity:p.kills};return m[e]??0}function layout(){return{...defaults,...((state&&state.source_settings&&state.source_settings.layout)||{}),...draftLayout}}function render(){if(!state)return;const p=(state.players||[])[0],s=state.style||{},v=state.visible||{},l=layout();document.documentElement.style.setProperty('--font',s.font_family||'Segoe UI');document.documentElement.style.setProperty('--text',s.text_color||'#fff');document.documentElement.style.setProperty('--accent',s.accent_color||'#ff8a00');document.documentElement.style.setProperty('--field-bg',s.field_background_color||'rgba(15,15,18,.72)');if(!p){stage.innerHTML='';return}const item=(id,content,cls='')=>{const a=l[id]||defaults[id],background=a.background_enabled===true?' field-bg':'';return `<div class='el ${id} ${cls}${background} ${selected===id&&editing?'selected':''}' data-id='${id}' style='left:${a.x}px;top:${a.y}px;width:${a.w}px;height:${a.h}px;font-size:${a.font_size||30}px'>${content}<i class='resize'></i></div>`};stage.innerHTML=(v.show_avatar&&p.avatar_url?item('avatar',`<img src='${p.avatar_url}&t=${Date.now()}'>`,'avatar'):'')+(v.show_player_name?item('name',p.name,'name'):'')+(v.show_label?item('label',state.source_label,'label'):'')+(v.show_counter?item('counter',metric(p,state.source_event),'counter'):'');wire()}
function wire(){stage.querySelectorAll('.el').forEach(el=>{el.onpointerdown=e=>{if(!editing)return;e.preventDefault();selected=el.dataset.id;fillSelected();render();const fresh=stage.querySelector(`[data-id="${selected}"]`),a=layout()[selected],resize=e.target.classList.contains('resize');action={id:selected,resize,startX:e.clientX,startY:e.clientY,start:{...a}};fresh.setPointerCapture(e.pointerId)};el.onpointermove=e=>{if(!editing||!action)return;const dx=e.clientX-action.startX,dy=e.clientY-action.startY,n={...action.start};if(action.resize){n.w=Math.max(20,n.w+dx);n.h=Math.max(20,n.h+dy)}else{n.x=Math.max(0,n.x+dx);n.y=Math.max(0,n.y+dy)}draftLayout[action.id]=n;const target=stage.querySelector(`[data-id="${action.id}"]`);if(target){target.style.left=n.x+'px';target.style.top=n.y+'px';target.style.width=n.w+'px';target.style.height=n.h+'px'}};el.onpointerup=()=>{action=null}})}function fillSelected(){const a=layout()[selected]||defaults[selected];q('selectedName').textContent=selected;q('fontSize').value=a.font_size||30}q('editBtn').onclick=()=>{editing=true;document.body.classList.add('editing');const s=state.style||{},o=state.source_settings||{};q('font').value=s.font_family||'Segoe UI';q('textColor').value=s.text_color||'#ffffff';q('accentColor').value=s.accent_color||'#ff8a00';q('bgEnabled').checked=s.background_fields_enabled!==false;q('bgColor').value=s.field_background_color||'rgba(15,15,18,.72)';q('customLabel').value=state.source_label||state.source_event;q('showAvatar').checked=state.visible.show_avatar!==false;q('showName').checked=state.visible.show_player_name!==false;fillSelected();render()};q('close').onclick=()=>{editing=false;document.body.classList.remove('editing');render()};q('fontSize').oninput=()=>{const a={...(layout()[selected]||defaults[selected]),font_size:Number(q('fontSize').value)||30};draftLayout[selected]=a;render()};q('save').onclick=async()=>{const settings={...(state.source_settings||{}),enabled:true,label:q('customLabel').value.trim()||state.source_event,font_family:q('font').value,font_size:Number(q('fontSize').value)||30,text_color:q('textColor').value,accent_color:q('accentColor').value,background_fields_enabled:q('bgEnabled').checked,field_background_color:q('bgColor').value.trim()||'transparent',show_avatar:q('showAvatar').checked,show_player_name:q('showName').checked,layout:layout()};const out=await fetch('/source-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({player:state.source_player,event:state.source_event,settings})}).then(r=>r.json());q('result').textContent=out.ok?I.saved:('Error: '+(out.error||'?'));if(out.ok){state.source_settings=out.settings;draftLayout={}}};q('avatarFile').onchange=async()=>{const file=q('avatarFile').files[0];if(!file)return;const url='/avatar-upload?player='+encodeURIComponent(state.source_player)+'&event='+encodeURIComponent(state.source_event)+'&filename='+encodeURIComponent(file.name);const out=await fetch(url,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file}).then(r=>r.json());q('result').textContent=out.ok?I.saved:('Error: '+(out.error||'?'))};async function poll(){if(!editing)try{state=await fetch('/state'+sourceQuery+'&t='+Date.now(),{cache:'no-store'}).then(r=>r.json());render()}catch(e){}setTimeout(poll,500)}poll();
fillSelected=function(){const a=layout()[selected]||defaults[selected];q('selectedName').textContent=selected;q('fontSize').value=a.font_size||30;q('bgEnabled').checked=a.background_enabled===true};q('editBtn').onclick=()=>{editing=true;document.body.classList.add('editing');const s=state.style||{};q('font').value=s.font_family||'Segoe UI';q('textColor').value=s.text_color||'#ffffff';q('accentColor').value=s.accent_color||'#ff8a00';q('bgColor').value=s.field_background_color||'rgba(15,15,18,.72)';q('customLabel').value=state.source_label||state.source_event;q('showAvatar').checked=state.visible.show_avatar!==false;q('showName').checked=state.visible.show_player_name!==false;q('showLabel').checked=state.visible.show_label!==false;q('showCounter').checked=state.visible.show_counter!==false;fillSelected();render()};q('bgEnabled').onchange=()=>{draftLayout[selected]={...(layout()[selected]||defaults[selected]),background_enabled:q('bgEnabled').checked};render()};q('hideSelected').onclick=()=>{const ids={avatar:'showAvatar',name:'showName',label:'showLabel',counter:'showCounter'};const input=q(ids[selected]);if(input){input.checked=false;state.visible['show_'+(selected==='name'?'player_name':selected)]=false;render()}};q('save').onclick=async()=>{const settings={...(state.source_settings||{}),enabled:true,label:q('customLabel').value.trim()||state.source_event,font_family:q('font').value,text_color:q('textColor').value,accent_color:q('accentColor').value,field_background_color:q('bgColor').value.trim()||'transparent',show_avatar:q('showAvatar').checked,show_player_name:q('showName').checked,show_label:q('showLabel').checked,show_counter:q('showCounter').checked,layout:layout()};const out=await fetch('/source-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({player:state.source_player,event:state.source_event,settings})}).then(r=>r.json());q('result').textContent=out.ok?I.saved:('Error: '+(out.error||'?'));if(out.ok){state.source_settings=out.settings;state.visible.show_avatar=settings.show_avatar;state.visible.show_player_name=settings.show_player_name;state.visible.show_label=settings.show_label;state.visible.show_counter=settings.show_counter;draftLayout={};render()}};q('avatarFile').onchange=async()=>{const file=q('avatarFile').files[0];if(!file)return;const url='/avatar-upload?player='+encodeURIComponent(state.source_player)+'&event='+encodeURIComponent(state.source_event)+'&filename='+encodeURIComponent(file.name);const out=await fetch(url,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file}).then(r=>r.json());q('result').textContent=out.ok?I.saved:('Error: '+(out.error||'?'));if(out.ok){state=await fetch('/state'+sourceQuery+'&avatar='+Date.now(),{cache:'no-store'}).then(r=>r.json());q('showAvatar').checked=true;state.visible.show_avatar=true;render()}};
</script></body></html>"""
        return template.replace("__I18N__", json.dumps(words, ensure_ascii=False)).replace("__SOURCE_QUERY__", json.dumps(source_query))

    def overlay_html(self, source_player: str = "", source_event: str = "") -> str:
        source_query = f"?player={quote(source_player, safe='')}&event={quote(source_event, safe='')}" if source_player and source_event else ""
        return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>7d2d-w3bsock3t</title><style>
*{box-sizing:border-box}html,body{margin:0;width:100%;min-height:100%;overflow:hidden;background:transparent!important}#players{display:flex;flex-wrap:wrap;gap:16px;padding:16px}.player{display:flex;align-items:center;gap:16px;padding:16px 20px;border-radius:16px;color:var(--text);font-family:var(--font);font-size:var(--size);text-shadow:0 2px 5px rgba(0,0,0,.8)}.player.with-bg{background:var(--field-bg);box-shadow:0 5px 20px rgba(0,0,0,.28)}.avatar{width:3em;height:3em;border-radius:50%;object-fit:cover;border:3px solid var(--accent)}.name{font-weight:800;color:var(--accent);margin-bottom:.25em}.stats{display:flex;flex-wrap:wrap;gap:.3em .8em}.stat b{color:var(--accent)}.last{font-size:.65em;opacity:.85;margin-top:.35em}.sourceEditButton{display:none;position:fixed;right:12px;top:12px;z-index:1001;border:0;border-radius:9px;padding:9px 12px;background:#ff8a00;color:#111;font-weight:800;opacity:0}body:hover .sourceEditButton{opacity:.9}.sourceEditor{display:none;position:fixed;right:12px;top:56px;width:min(340px,calc(100% - 24px));max-height:calc(100vh - 68px);overflow:auto;z-index:1000;padding:14px;border-radius:12px;background:rgba(18,18,22,.97);color:#fff;font:14px 'Segoe UI',sans-serif}.sourceEditor.open{display:block}.sourceEditor label{display:block;margin:8px 0}.sourceEditor input{width:100%;padding:7px}.sourceEditor input[type=checkbox]{width:auto}.sourceEditor button{padding:8px 12px;margin:8px 6px 0 0}.sourceDragging{outline:2px dashed #ff8a00;cursor:move!important}</style></head><body><div id='players'></div><button id='sourceEditButton' class='sourceEditButton'>✎ Bearbeiten</button><aside id='sourceEditor' class='sourceEditor'><b>Browserquelle bearbeiten</b><label>Beschriftung<input id='seLabel'></label><label>Textgröße<input id='seSize' type='number' min='10' max='160'></label><label>Schriftart<input id='seFont'></label><label>Textfarbe<input id='seText' type='color'></label><label>Akzentfarbe<input id='seAccent' type='color'></label><label><input id='seBgEnabled' type='checkbox'> Hintergrundfeld</label><label>Hintergrundfarbe (CSS)<input id='seBg'></label><label><input id='seAvatarEnabled' type='checkbox'> Avatar anzeigen</label><label>Avatar-Bildpfad<input id='seAvatar' placeholder='C:/Bilder/player.png'></label><label><input id='seNameEnabled' type='checkbox'> Spielername anzeigen</label><label>X-Position<input id='seX' type='number' min='0'></label><label>Y-Position<input id='seY' type='number' min='0'></label><button id='seSave'>Speichern</button><button id='seClose'>Schließen</button><div id='seResult'></div></aside><script>
const root=document.getElementById('players');const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const sourceQuery=__SOURCE_QUERY__;function eventValue(p,e){const m={ChatMessage:p.events.ChatMessage||0,PlayerDeath:p.deaths,PlayerKillZombie:p.zombie_kills,PlayerKillAnimal:p.animal_kills,PlayerJoin:p.events.PlayerJoin||0,PlayerLeave:p.events.PlayerLeave||0,PlayerSpawnIn:p.events.PlayerSpawnIn||0,PlayerDamage:p.total_damage,PlayerKillEntity:p.kills};return m[e]??0}
if(sourceQuery){document.getElementById('sourceEditButton').style.opacity='.95'}
async function tick(){try{const join=sourceQuery?(sourceQuery+'&t='+Date.now()):('?t='+Date.now());const d=await fetch('/state'+join,{cache:'no-store'}).then(r=>r.json()),s=d.style||{},v=d.visible||{};document.documentElement.style.setProperty('--font',s.font_family||'Segoe UI');document.documentElement.style.setProperty('--size',(s.font_size||30)+'px');document.documentElement.style.setProperty('--text',s.text_color||'#fff');document.documentElement.style.setProperty('--accent',s.accent_color||'#ff8a00');document.documentElement.style.setProperty('--field-bg',s.field_background_color||'rgba(15,15,18,.72)');root.innerHTML=(d.players||[]).map(p=>d.source_event?`<section class='player ${s.background_fields_enabled?'with-bg':''}'>${v.show_avatar&&p.avatar_url?`<img class='avatar' src='${p.avatar_url}&t=${Date.now()}'>`:''}<div>${v.show_player_name?`<div class='name'>${esc(p.name)}</div>`:''}<div class='stats'><span class='stat'>${esc(d.source_label)} <b>${eventValue(p,d.source_event)}</b></span></div></div></section>`:`<section class='player ${s.background_fields_enabled?'with-bg':''}'>${v.show_avatar&&p.avatar_url?`<img class='avatar' src='${p.avatar_url}&t=${Date.now()}'>`:''}<div>${v.show_player_name?`<div class='name'>${esc(p.name)}</div>`:''}<div class='stats'>${v.show_kills?`<span class='stat'>Entity-Kills <b>${p.kills}</b></span>`:''}${v.show_deaths?`<span class='stat'>Deaths <b>${p.deaths}</b></span>`:''}${v.show_zombie_kills?`<span class='stat'>Zombies <b>${p.zombie_kills}</b></span>`:''}${v.show_animal_kills?`<span class='stat'>Animals <b>${p.animal_kills}</b></span>`:''}${v.show_damage?`<span class='stat'>Damage <b>${p.total_damage}</b></span>`:''}</div>${v.show_last_event?`<div class='last'>${esc(p.last_event||'')}</div>`:''}</div></section>`).join('')}catch(e){}setTimeout(tick,500)}tick();
let sourceState=null,editorOpen=false,drag=null;const q=id=>document.getElementById(id),editButton=q('sourceEditButton'),editor=q('sourceEditor');if(sourceQuery)editButton.style.display='block';function applySourcePosition(){if(!sourceState||!sourceState.source_event)return;const el=root.querySelector('.player');if(!el)return;const s=sourceState.style||{};el.style.position='fixed';el.style.left=Number(s.position_x??16)+'px';el.style.top=Number(s.position_y??16)+'px';el.onpointerdown=e=>{if(!editorOpen)return;drag={dx:e.clientX-el.offsetLeft,dy:e.clientY-el.offsetTop};el.classList.add('sourceDragging');el.setPointerCapture(e.pointerId)};el.onpointermove=e=>{if(!drag)return;const x=Math.max(0,e.clientX-drag.dx),y=Math.max(0,e.clientY-drag.dy);el.style.left=x+'px';el.style.top=y+'px';q('seX').value=Math.round(x);q('seY').value=Math.round(y)};el.onpointerup=()=>{drag=null;el.classList.remove('sourceDragging')}}new MutationObserver(applySourcePosition).observe(root,{childList:true});function fillEditor(){const d=sourceState,s=d.style||{},o=d.source_settings||{};q('seLabel').value=d.source_label||d.source_event;q('seSize').value=s.font_size||30;q('seFont').value=s.font_family||'Segoe UI';q('seText').value=s.text_color||'#ffffff';q('seAccent').value=s.accent_color||'#ff8a00';q('seBgEnabled').checked=s.background_fields_enabled!==false;q('seBg').value=s.field_background_color||'rgba(15,15,18,.72)';q('seAvatarEnabled').checked=d.visible.show_avatar!==false;q('seAvatar').value=o.avatar_path||'';q('seNameEnabled').checked=d.visible.show_player_name!==false;q('seX').value=s.position_x??16;q('seY').value=s.position_y??16}editButton.onclick=()=>{if(!sourceState)return;editorOpen=true;editor.classList.add('open');fillEditor();applySourcePosition()};q('seClose').onclick=()=>{editorOpen=false;editor.classList.remove('open')};q('seSave').onclick=async()=>{const settings={enabled:true,label:q('seLabel').value.trim(),font_size:Number(q('seSize').value)||30,font_family:q('seFont').value.trim()||'Segoe UI',text_color:q('seText').value,accent_color:q('seAccent').value,background_fields_enabled:q('seBgEnabled').checked,field_background_color:q('seBg').value.trim()||'transparent',show_avatar:q('seAvatarEnabled').checked,avatar_path:q('seAvatar').value.trim(),show_player_name:q('seNameEnabled').checked,position_x:Number(q('seX').value)||0,position_y:Number(q('seY').value)||0};const out=await fetch('/source-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({player:sourceState.source_player,event:sourceState.source_event,settings})}).then(r=>r.json());q('seResult').textContent=out.ok?'Gespeichert.':'Fehler: '+(out.error||'?');if(out.ok){editorOpen=false;editor.classList.remove('open')}};async function sourceEditorPoll(){if(sourceQuery)try{sourceState=await fetch('/state'+sourceQuery+'&editor='+Date.now(),{cache:'no-store'}).then(r=>r.json());applySourcePosition()}catch(e){}setTimeout(sourceEditorPoll,500)}sourceEditorPoll();
</script></body></html>""".replace("__SOURCE_QUERY__", json.dumps(source_query))

    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    def _status(self, state: str, message: str) -> None:
        if self._host:
            self._host.set_status(PLUGIN_ID, PluginStatus(state, message))

    def _log(self, message: str) -> None:
        if self._host:
            self._host.log(PLUGIN_ID, message)

    def _relay_mode(self) -> bool:
        return str(self._settings.get("connection_mode") or ("pc" if _server_mode() else "direct")).lower() == "pc"

    def _relay_watch(self) -> None:
        """[server] Status aus den Meldungen des Waechters ableiten."""
        last_state = None
        while not self._stop.is_set():
            age = time.time() - self._relay_seen_at if self._relay_seen_at else None
            with self._lock:
                game = self._connected
            if age is None or age > 45:
                state = ("disconnected", "Warte auf Gaming-PC (Waechter nicht verbunden)")
                with self._lock:
                    self._connected = False
            elif game:
                state = ("connected", f"Verbunden ueber Gaming-PC mit {self._relay_game_uri or '7D2D'}")
            else:
                state = ("connecting", "Gaming-PC verbunden, 7D2D-WebSocket nicht erreichbar (Spiel aus?)")
            if state != last_state:
                self._status(*state)
                last_state = state
            self._stop.wait(3.0)

    def relay_ingest(self, payload: dict[str, Any]) -> dict[str, Any]:
        """[server] Events vom Waechter auf dem Gaming-PC verarbeiten (gleiche Logik wie direkt)."""
        if not self._relay_mode():
            return {"ok": False, "error": "connection_mode ist nicht 'pc'"}
        game_connected = bool(payload.get("game_connected"))
        self._relay_seen_at = time.time()
        self._relay_game_uri = str(payload.get("game_uri") or "")[:120]
        with self._lock:
            was = self._connected
            self._connected = game_connected
            if game_connected and not was:
                self._last_connected_at = time.time()
                self._last_error = ""
        accepted = 0
        messages = payload.get("messages")
        for raw in (messages if isinstance(messages, list) else [])[:500]:
            if isinstance(raw, str) and self.process_message(raw):
                accepted += 1
        return {"ok": True, "accepted": accepted}

    def _thread_main(self) -> None:
        if self._relay_mode():
            self._relay_watch()
            return
        if websockets is None:
            self._last_error = "Python-Paket 'websockets' fehlt"
            self._status("error", self._last_error)
            return
        try:
            asyncio.run(self._connection_loop())
        except Exception as exc:  # pragma: no cover - final loop guard
            self._last_error = str(exc)
            self._status("error", self._last_error)

    async def _connection_loop(self) -> None:
        host = str(self._settings.get("host") or "127.0.0.1").strip()
        port = max(1, min(65535, int(self._settings.get("port") or 9000)))
        delay = max(1.0, float(self._settings.get("reconnect_seconds") or 5))
        uri = f"ws://{host}:{port}/"
        while not self._stop.is_set():
            self._status("connecting", f"Verbinde mit {uri}")
            try:
                async with websockets.connect(uri, open_timeout=8, close_timeout=2, ping_interval=20, ping_timeout=20) as socket:
                    with self._lock:
                        self._connected = True
                        self._last_error = ""
                        self._last_connected_at = time.time()
                    self._status("connected", f"Verbunden mit {uri}")
                    while not self._stop.is_set():
                        try:
                            raw = await asyncio.wait_for(socket.recv(), timeout=1.0)
                        except asyncio.TimeoutError:
                            continue
                        self.process_message(raw)
            except Exception as exc:
                with self._lock:
                    self._connected = False
                    self._last_error = str(exc)
                if not self._stop.is_set():
                    self._status("disconnected", f"{exc}; neuer Versuch in {delay:g}s")
            if not self._stop.is_set():
                await asyncio.sleep(delay)
        with self._lock:
            self._connected = False

    def process_message(self, raw: str | bytes) -> bool:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        text = str(raw or "").strip()
        event, separator, payload_text = text.partition(" ")
        if not separator or (event not in EVENT_SET and event not in {PLAYER_SNAPSHOT_EVENT, PLAYER_ROSTER_EVENT}):
            self._log(f"Ignorierte unbekannte WebSocket-Nachricht: {text[:200]}")
            return False
        try:
            payload = json.loads(payload_text)
        except Exception as exc:
            self._log(f"Ungültiges JSON für {event}: {exc}")
            return False
        if not isinstance(payload, dict):
            self._log(f"Ungültiger Payload für {event}: Objekt erwartet")
            return False
        if event == PLAYER_ROSTER_EVENT:
            raw_players = payload.get("players")
            if not isinstance(raw_players, list):
                self._log("Ungültiger Payload für PlayerRoster: players-Liste fehlt")
                return False
            names = {str(item.get("name") if isinstance(item, dict) else "").strip() for item in raw_players}
            names.discard("")
            with self._lock:
                for state in self._players.values():
                    state["snapshot_online"] = False
                for name in names:
                    state = self._players.setdefault(name, {"folder": _player_folder(name), "events": Counter(), "event_times": {}, "last_event_at": None, "snapshot_online": True})
                    state["snapshot_online"] = True
            for item in raw_players:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                for key, counter_event in (
                    ("enemy_kills", "PlayerKillZombie"),
                    ("deaths", "PlayerDeath"),
                ):
                    if item.get(key) is not None:
                        self._set_counter_value(name, counter_event, item.get(key), source="game")
            return True
        player = payload.get("player")
        player_name = str(player.get("name") if isinstance(player, dict) else "").strip()
        if not player_name:
            self._log(f"Ungültiger Payload für {event}: player.name fehlt")
            return False
        if event == PLAYER_SNAPSHOT_EVENT:
            with self._lock:
                state = self._players.setdefault(player_name, {"folder": _player_folder(player_name), "events": Counter(), "event_times": {}, "last_event_at": None, "snapshot_online": True})
                state["snapshot_online"] = True
            self._log(f"Online-Spieler synchronisiert: {player_name}")
            return True
        self._store_event(player_name, event, payload)
        self._publish_w3b(player_name, event, payload)
        if event == "PlayerDeath":
            self._fire_death_trigger(player_name, "event")
        entity_name = str(payload.get("entity") or "").strip().casefold()
        if event == "PlayerKillAnimal" and entity_name in SWARM_ENEMY_ENTITIES:
            # Bee and insect swarms are animal entities on the websocket, but
            # current vanilla 7DTD advances the same opponent counter used for
            # zombies. Keep the animal event and mirror these two confirmed
            # exceptions into the existing opponent/zombie counter.
            self._store_event(
                player_name,
                "PlayerKillZombie",
                {**payload, "enemy": True, "swarm": True},
            )
            self._publish_w3b(player_name, "PlayerKillZombie", {**payload, "enemy": True, "swarm": True})
        return True

    def _store_event(self, player_name: str, event: str, payload: dict[str, Any]) -> None:
        now = time.time()
        folder_name = _player_folder(player_name)
        player_dir = OUTPUT_ROOT / folder_name
        event_file = player_dir / f"{event}.json"
        previous: dict[str, Any] = {}
        if event_file.is_file():
            try:
                loaded = json.loads(event_file.read_text(encoding="utf-8"))
                previous = loaded if isinstance(loaded, dict) else {}
            except Exception:
                previous = {}
        record: dict[str, Any] = {
            "event": event,
            "player": player_name,
            "count": int(previous.get("count") or 0) + 1,
            "last_received_at": now,
            "last_payload": payload,
        }
        if event == "PlayerDamage":
            try:
                damage = int(payload.get("damage") or 0)
            except (TypeError, ValueError):
                damage = 0
            record["total_damage"] = int(previous.get("total_damage") or 0) + damage
        _atomic_json(event_file, record)
        with self._lock:
            self._last_event_at = now
            self._event_counts[event] += 1
            state = self._players.setdefault(player_name, {"folder": folder_name, "events": Counter(), "event_times": {}, "last_event_at": None, "snapshot_online": False})
            state["events"][event] += 1
            state["event_times"][event] = now
            state["last_event_at"] = now
            if event == "PlayerJoin":
                state["snapshot_online"] = True
            elif event == "PlayerLeave":
                state["snapshot_online"] = False
            self._recent.appendleft({"event": event, "player": player_name, "received_at": now, "file": str(event_file), "payload": payload})

    def runtime_snapshot(self) -> dict[str, Any]:
        with self._lock:
            players = []
            for name, state in sorted(self._players.items(), key=lambda item: item[0].casefold()):
                players.append({
                    "name": name,
                    "folder": str(OUTPUT_ROOT / str(state["folder"])),
                    "events": dict(state["events"]),
                    "event_times": dict(state.get("event_times") or {}),
                    "online": bool(state.get("snapshot_online")) or float((state.get("event_times") or {}).get("PlayerJoin") or 0) > float((state.get("event_times") or {}).get("PlayerLeave") or 0),
                    "last_event_at": state["last_event_at"],
                })
            return {
                "connected": self._connected,
                "last_error": self._last_error,
                "last_connected_at": self._last_connected_at,
                "last_event_at": self._last_event_at,
                "output_root": str(OUTPUT_ROOT),
                "supported_events": list(EVENTS),
                "event_counts": dict(self._event_counts),
                "players": players,
                "recent": list(self._recent),
                "overlay_url": self.overlay_url() if self._overlay_server else "",
            }

    def reset_counters(self, player_name: str = "", event: str = "") -> dict[str, Any]:
        player_name = str(player_name or "").strip()
        event = str(event or "").strip()
        if event and event not in RESETTABLE_EVENTS:
            raise ValueError(f"Nicht zurücksetzbarer Counter: {event}")
        reset_files: list[str] = []
        with self._lock:
            for event_file in OUTPUT_ROOT.glob("*/*.json"):
                if event_file.stem not in RESETTABLE_EVENTS or (event and event_file.stem != event):
                    continue
                try:
                    record = json.loads(event_file.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if not isinstance(record, dict):
                    continue
                stored_player = str(record.get("player") or "").strip()
                if player_name and stored_player != player_name:
                    continue
                record["count"] = 0
                if event_file.stem == "PlayerDamage":
                    record["total_damage"] = 0
                record["reset_at"] = time.time()
                _atomic_json(event_file, record)
                reset_files.append(str(event_file))
            self._load_existing()
        self._log(f"Counter zurückgesetzt: player={player_name or '*'} event={event or '*'} files={len(reset_files)}")
        return {"player": player_name, "event": event, "reset_files": reset_files, "count": len(reset_files)}

    def _fire_death_trigger(self, player_name: str, via: str) -> bool:
        """Spielertod -> konfigurierte w3bbrows3r-Seite ausloesen (wie Stream-Deck-Knopf)."""
        if not _as_bool(self._settings.get("death_trigger_enabled"), True):
            return False
        wanted = {n.strip().casefold() for n in str(self._settings.get("death_trigger_player") or "").split(",") if n.strip()}
        slug = str(self._settings.get("death_trigger_page") or "").strip()
        key = str(player_name or "").strip().casefold()
        if not slug or not key or key not in wanted:
            return False
        now = time.time()
        with self._lock:
            # Ereignis und Roster-Abgleich melden denselben Tod oft beide: nur einmal ausloesen.
            if now - self._death_trigger_at.get(key, 0.0) < 15.0:
                return False
            self._death_trigger_at[key] = now
        target = None
        host = self._host
        getter = getattr(host, "get_plugin", None)
        if callable(getter):
            try:
                target = getter("w3brows3r")
            except Exception:
                target = None
        if target is None:
            target = getattr(getattr(host, "state", None), "plugin_instances", {}).get("w3brows3r")
        page_of = getattr(target, "page", None)
        try:
            target_page = page_of(slug) if callable(page_of) else None
        except Exception:
            target_page = None
        if isinstance(target_page, dict) and str((target_page.get("trigger") or {}).get("platform") or "") == "7d2d":
            return False  # Seite hat eigenen 7D2D-Ausloeser in w3bbrows3r
        fire = getattr(target, "trigger_page", None)
        if not callable(fire):
            self._log(f"Spielertod {player_name}: w3bbrows3r nicht verfuegbar, Seite {slug} nicht ausgeloest")
            return False
        try:
            ok = bool(fire(slug, {"user": [player_name], "text": [f"{player_name} ist gestorben"], "title": ["7 Days to Die"]}))
        except Exception as exc:
            self._log(f"Spielertod {player_name}: Ausloesen von {slug} fehlgeschlagen: {exc}")
            return False
        self._log(f"Spielertod {player_name} ({via}): w3bbrows3r-Seite {slug} " + ("ausgeloest" if ok else "nicht gefunden"))
        return ok

    # ---- w3bbrows3r: 7D2D als Ausloeser-Plattform ----------------------------------
    @staticmethod
    def _state_online(state: dict[str, Any]) -> bool:
        times = state.get("event_times") or {}
        return bool(state.get("snapshot_online")) or float(times.get("PlayerJoin") or 0) > float(times.get("PlayerLeave") or 0)

    def player_stats(self, player_name: str) -> dict[str, Any]:
        """Alle Zaehler eines Spielers (fuer Platzhalter in w3bbrows3r)."""
        name = str(player_name or "").strip()
        with self._lock:
            state = self._players.get(name)
            if state is None:
                state = next((s for n, s in self._players.items() if n.casefold() == name.casefold()), None) or {}
            events = dict(state.get("events") or {})
            folder = str(state.get("folder") or _player_folder(name))
            connected = self._connected
            online = sorted((n for n, s in self._players.items() if self._state_online(s)), key=str.casefold) if connected else []
        total_damage = 0
        try:
            record = json.loads((OUTPUT_ROOT / folder / "PlayerDamage.json").read_text(encoding="utf-8"))
            total_damage = int(record.get("total_damage") or 0)
        except Exception:
            pass
        return {
            "player": name,
            "deaths": int(events.get("PlayerDeath") or 0),
            "zombie_kills": int(events.get("PlayerKillZombie") or 0),
            "animal_kills": int(events.get("PlayerKillAnimal") or 0),
            "kills": int(events.get("PlayerKillEntity") or 0),
            "damage_hits": int(events.get("PlayerDamage") or 0),
            "total_damage": total_damage,
            "spawns": int(events.get("PlayerSpawnIn") or 0),
            "joins": int(events.get("PlayerJoin") or 0),
            "chat_messages": int(events.get("ChatMessage") or 0),
            "online_players": len(online),
            "online_names": ", ".join(online),
        }

    def w3b_players(self) -> dict[str, Any]:
        """Spielerliste fuer den w3bbrows3r-Editor (online nur, wenn das Spiel verbunden ist)."""
        with self._lock:
            connected = self._connected
            rows = [(n, self._state_online(s)) for n, s in self._players.items()]
        players = [{"name": n, "online": bool(connected and online), "stats": self.player_stats(n)} for n, online in sorted(rows, key=lambda r: r[0].casefold())]
        return {"connected": connected, "players": players}

    def _w3b_target(self) -> Any:
        host = self._host
        getter = getattr(host, "get_plugin", None)
        if callable(getter):
            try:
                target = getter("w3brows3r")
                if target is not None:
                    return target
            except Exception:
                pass
        return getattr(getattr(host, "state", None), "plugin_instances", {}).get("w3brows3r")

    def _publish_w3b(self, player_name: str, event: str, payload: dict[str, Any]) -> None:
        """Spielereignis an w3bbrows3r melden (Plattform 7d2d) - inkl. aller Zaehler als Platzhalter."""
        try:
            event_type = W3B_EVENT_NAMES.get(event)
            target = self._w3b_target()
            receive = getattr(target, "on_message", None)
            if not event_type or not callable(receive):
                return
            key = str(player_name or "").casefold()
            if event == "PlayerDeath":
                now = time.time()
                with self._lock:
                    # Ereignis und Roster-Abgleich melden denselben Tod oft beide: nur einmal melden.
                    if now - self._w3b_death_at.get(key, 0.0) < 15.0:
                        return
                    self._w3b_death_at[key] = now
            payload = payload if isinstance(payload, dict) else {}
            values: dict[str, Any] = {k: v for k, v in self.player_stats(player_name).items()}
            for raw_key, value in payload.items():
                if raw_key == "player" or not isinstance(value, (str, int, float, bool)):
                    continue
                clean = re.sub(r"(?<!^)(?=[A-Z])", "_", str(raw_key)).lower()
                clean = re.sub(r"[^a-z0-9_]", "", clean)[:40]
                if clean:
                    values[clean] = ("Ja" if value else "Nein") if isinstance(value, bool) else value
            values["player"] = player_name
            values["entity"] = str(payload.get("entity") or "")
            values["weapon"] = str(payload.get("weaponType") or payload.get("weapon") or "")
            values["headshot"] = "Ja" if payload.get("headshot") is True else ("Nein" if payload.get("headshot") is False else "")
            values["cause"] = str(payload.get("cause") or "")
            values["damage"] = payload.get("damage") if payload.get("damage") is not None else ""
            values["spawn_type"] = str(payload.get("type") or "") if event == "PlayerSpawnIn" else ""
            values["message"] = str(payload.get("message") or payload.get("msg") or payload.get("text") or "") if event == "ChatMessage" else ""
            texts = {
                "PlayerDeath": f"{player_name} ist gestorben ({values['deaths']}. Tod)",
                "PlayerKillZombie": f"{player_name} hat {values['entity'] or 'einen Zombie'} getoetet",
                "PlayerKillAnimal": f"{player_name} hat {values['entity'] or 'ein Tier'} getoetet",
                "PlayerKillEntity": f"{player_name} hat {values['entity'] or 'etwas'} getoetet",
                "PlayerDamage": f"{player_name}: -{values['damage']} ({values['cause']})",
                "PlayerJoin": f"{player_name} betritt das Spiel",
                "PlayerLeave": f"{player_name} verlaesst das Spiel",
                "PlayerSpawnIn": f"{player_name} ist gespawnt",
                "ChatMessage": values["message"],
            }
            amount = {"PlayerDeath": "deaths", "PlayerKillZombie": "zombie_kills", "PlayerKillAnimal": "animal_kills",
                      "PlayerKillEntity": "kills", "PlayerDamage": "damage", "PlayerSpawnIn": "spawns", "PlayerJoin": "joins",
                      "ChatMessage": "chat_messages"}.get(event)
            receive({
                "platform": "7d2d", "event_type": event_type, "user": player_name, "text": texts.get(event, ""),
                "title": "7 Days to Die", "amount": values.get(amount) if amount else None,
                "source_plugin": PLUGIN_ID, "game": values,
            })
        except Exception as exc:
            self._log(f"w3bbrows3r-Meldung fuer {event}/{player_name} fehlgeschlagen: {exc}")

    def set_counter(self, player_name: str, event: str, value: int) -> dict[str, Any]:
        return self._set_counter_value(player_name, event, value, source="manual")

    def _set_counter_value(self, player_name: str, event: str, value: int, source: str) -> dict[str, Any]:
        player_name = str(player_name or "").strip()
        event = str(event or "").strip()
        if not player_name:
            raise ValueError("Spieler fehlt")
        if event not in SETTABLE_EVENTS:
            raise ValueError(f"Unbekannter Counter: {event}")
        try:
            clean_value = max(0, int(value))
        except (TypeError, ValueError):
            raise ValueError("Counterwert muss eine nichtnegative Ganzzahl sein")

        event_file = OUTPUT_ROOT / _player_folder(player_name) / f"{event}.json"
        with self._lock:
            record: dict[str, Any] = {}
            if event_file.is_file():
                try:
                    loaded = json.loads(event_file.read_text(encoding="utf-8"))
                    record = loaded if isinstance(loaded, dict) else {}
                except Exception:
                    record = {}
            if int(record.get("count") or 0) == clean_value and event != "PlayerDamage":
                return {"player": player_name, "event": event, "value": clean_value, "file": str(event_file), "changed": False}
            death_increase = event == "PlayerDeath" and source == "game" and "count" in record and clean_value > int(record.get("count") or 0)
            record.update({
                "event": event,
                "player": player_name,
                "count": clean_value,
                "last_sync_source": source,
                "last_synced_at": time.time(),
            })
            if event == "PlayerDamage":
                record["total_damage"] = clean_value
            _atomic_json(event_file, record)
            self._load_existing()
        if death_increase:
            self._publish_w3b(player_name, "PlayerDeath", {})
            self._fire_death_trigger(player_name, "roster")
        if source == "manual":
            self._log(f"Counter gesetzt: player={player_name} event={event} value={clean_value}")
        return {"player": player_name, "event": event, "value": clean_value, "file": str(event_file), "changed": True}


def create_plugin() -> SevenDaysWebsocketPlugin:
    return SevenDaysWebsocketPlugin()
