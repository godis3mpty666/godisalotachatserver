from __future__ import annotations

import copy
import json
import mimetypes
import re
import threading
import time
import zlib
import uuid
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from data.paths import app_root, data_dir
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin


PLUGIN_ID = "w3brows3r"
PLUGIN_VERSION = "0.02"
DATA_ROOT = data_dir(PLUGIN_ID)
PAGES_FILE = DATA_ROOT / "pages.json"
MEDIA_ROOT = DATA_ROOT / "media"
EVENT_CATALOG_FILE = DATA_ROOT / "event_catalog.json"
TIKTOK_GIFT_CATALOG = data_dir("tiktok_chat") / "gift_catalog.json"
PLATFORMS = {"all", "twitch", "youtube", "kick", "tiktok", "7d2d"}
EVENTS_BY_PLATFORM = {
    "all": {"command_executed"},
    "twitch": {"follow", "join", "viewer_streak", "sub", "resub", "subgift", "raid", "cheer"},
    "youtube": {"superchat", "supersticker", "member", "gift"},
    "kick": {"follow", "sub", "gift", "raid", "join"},
    "tiktok": {"follow", "like", "like_threshold", "global_like_threshold", "gift", "share", "join", "popularity", "top_liker", "top_gifter"},
    "7d2d": {"player_death", "zombie_kill", "animal_kill", "kill", "damage", "spawn", "join", "leave", "game_chat"},
}
ELEMENT_TYPES = {"text", "image", "video", "alert", "rectangle", "circle", "sound"}
VISIBILITY = {"static", "event", "timed"}
EFFECTS = {"none", "fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom"}


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _slug(value: Any) -> str:
    value = re.sub(r"[^a-z0-9-]+", "-", str(value or "").strip().lower()).strip("-")
    return value[:64] or "seite"


def _number(value: Any, default: float, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return default


def _default_page(slug: str = "meine-seite", name: str = "Meine Seite") -> dict[str, Any]:
    return {
        "slug": slug, "name": name, "width": 1920, "height": 1080, "background": "rgba(0,0,0,0)",
        "elements": [{
            "id": uuid.uuid4().hex, "type": "text", "name": "Willkommen", "x": 80, "y": 80,
            "w": 720, "h": 100, "z": 1, "text": "Meine Browserseite", "font": "Segoe UI",
            "fontSize": 54, "color": "#ffffff", "background": "rgba(0,0,0,0)", "align": "left",
            "visibility": "static", "duration": 6, "inEffect": "fade", "outEffect": "fade",
            "platforms": ["twitch", "youtube", "kick", "tiktok"], "events": ["*"]
        }]
    }


class _Handler(BaseHTTPRequestHandler):
    server_version = "w3bbrows3r/0.01"

    @property
    def plugin(self) -> "W3brows3rPlugin":
        return self.server.plugin  # type: ignore[attr-defined]

    def log_message(self, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/w3bbrows3r", "/w3brows3r"}:
            return self._send(200, self.plugin.index_html(), "text/html; charset=utf-8")
        match = re.fullmatch(r"/(?:w3bbrows3r|w3brows3r)/([^/]+)", parsed.path)
        if match:
            slug = unquote(match.group(1))
            if not self.plugin.page(slug):
                return self._send(404, b"Page not found", "text/plain; charset=utf-8")
            if str((parse_qs(parsed.query).get("edit") or [""])[0]).lower() in {"1", "true", "yes"}:
                return self._send(200, self.plugin.editor_html(slug), "text/html; charset=utf-8")
            return self._send(200, self.plugin.page_html(slug), "text/html; charset=utf-8")
        if parsed.path == "/api/pages":
            return self._json(200, {"pages": self.plugin.pages(), "baseUrl": self.plugin.overlay_url(), "triggerBase": self.plugin.trigger_base()})
        if parsed.path == "/api/event-catalog":
            return self._json(200, {"platforms": self.plugin.event_catalog(), "commands": self.plugin.command_catalog(), "rules": self.plugin.automation_catalog()})
        match = re.fullmatch(r"/static/(css|img(?:/leekmates)?)/([A-Za-z0-9._-]+)", parsed.path)
        if match:
            # Dashboard stylesheet + its images, so menu and editor share the dashboard look.
            static_root = (app_root() / "core" / "host" / "static" / match.group(1)).resolve()
            asset = (static_root / match.group(2)).resolve()
            if asset.parent != static_root or not asset.is_file():
                return self._send(404, b"Not found", "text/plain; charset=utf-8")
            return self._send(200, asset.read_bytes(), mimetypes.guess_type(asset.name)[0] or "application/octet-stream")
        match = re.fullmatch(r"/api/trigger/([^/]+)", parsed.path)
        if match:
            # Manual page trigger, e.g. a Stream Deck button (GET so simple "open URL in background" actions work).
            ok = self.plugin.trigger_page(unquote(match.group(1)), parse_qs(parsed.query))
            return self._json(200 if ok else 404, {"ok": ok})
        if parsed.path == "/api/7d2d-players":
            return self._json(200, self.plugin.seven_days_players())
        if parsed.path == "/api/theme":
            return self._json(200, self.plugin.theme())
        if parsed.path == "/api/spotify-duck":
            return self._json(200, _spotify_duck(parse_qs(parsed.query)))
        if parsed.path == "/api/gift-catalog":
            return self._json(200, {"gifts": self.plugin.gift_catalog()})
        match = re.fullmatch(r"/api/page/([^/]+)", parsed.path)
        if match:
            page = self.plugin.page(unquote(match.group(1)))
            return self._json(200 if page else 404, {"page": page})
        match = re.fullmatch(r"/api/events/([^/]+)", parsed.path)
        if match:
            since = int((parse_qs(parsed.query).get("since") or ["0"])[0] or 0)
            return self._json(200, {"events": self.plugin.events(unquote(match.group(1)), since), "now": self.plugin.event_serial, "time": time.time(), "build": _GAME_BUILD})
        match = re.fullmatch(r"/media/([a-zA-Z0-9._-]+)", parsed.path)
        if match:
            media = MEDIA_ROOT / match.group(1)
            if not media.is_file() or media.parent.resolve() != MEDIA_ROOT.resolve():
                return self._send(404, b"Not found", "text/plain; charset=utf-8")
            return self._send_media(media)
        self._send(404, b"Not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/page":
                return self._json(200, {"ok": True, "page": self.plugin.save_page(self._body_json())})
            match = re.fullmatch(r"/api/page/([^/]+)/delete", parsed.path)
            if match:
                return self._json(200, {"ok": self.plugin.delete_page(unquote(match.group(1)))})
            if parsed.path == "/api/upload":
                query = parse_qs(parsed.query)
                filename = str((query.get("filename") or ["media.bin"])[0])
                length = min(50 * 1024 * 1024, max(0, int(self.headers.get("Content-Length") or 0)))
                return self._json(200, {"ok": True, "url": self.plugin.save_media(filename, self.rfile.read(length))})
            match = re.fullmatch(r"/api/trigger/([^/]+)", parsed.path)
            if match:
                ok = self.plugin.trigger_page(unquote(match.group(1)), parse_qs(parsed.query))
                return self._json(200 if ok else 404, {"ok": ok})
            if parsed.path == "/api/client-log":
                return self._json(200, {"ok": self.plugin.client_log(self._body_json().get("entries"))})
            if parsed.path == "/api/test-event":
                payload = self._body_json()
                self.plugin.on_message({
                    "platform": payload.get("platform", "twitch"), "event_type": payload.get("event_type", "follow"),
                    "message_type": payload.get("event_type", "follow"), "type": payload.get("event_type", "follow"),
                    "user": payload.get("user", "TestUser"), "username": payload.get("user", "TestUser"),
                    "text": payload.get("text", "Test-Alert"), "title": payload.get("title", "Test"),
                    "amount": payload.get("amount", 100), "gift_name": payload.get("gift_name", "Rose"),
                    "gift_id": payload.get("gift_id", "test-gift"), "gift_count": payload.get("gift_count", 1),
                    "gift_value": payload.get("gift_value", 100), "command": payload.get("command", ""),
                    "command_name": payload.get("command_name", "Test command"), "args": payload.get("args", ""),
                    "rule_id": payload.get("rule_id", ""), "threshold": payload.get("threshold", 100),
                    "total": payload.get("total", 100), "reached_at": payload.get("reached_at", 100),
                    "value": payload.get("value", ""), "source_plugin": "w3brows3r_test",
                    **(self.plugin.seven_days_test(str(payload.get("user") or "TestUser"), str(payload.get("event_type") or "")) if str(payload.get("platform")) == "7d2d" else {}),
                })
                return self._json(200, {"ok": True})
            self._send(404, b"Not found", "text/plain; charset=utf-8")
        except Exception as exc:
            self._json(400, {"ok": False, "error": str(exc)})

    def _body_json(self) -> dict[str, Any]:
        length = min(2 * 1024 * 1024, max(0, int(self.headers.get("Content-Length") or 0)))
        value = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("JSON object expected")
        return value

    def _json(self, status: int, value: Any) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _send_media(self, media: Path) -> None:
        """Serve a media file with byte ranges (videos need them to start/seek) and long caching (names are unique)."""
        size = media.stat().st_size
        start, end = 0, size - 1
        status = 200
        wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", str(self.headers.get("Range") or "").strip())
        if wanted and size and (wanted.group(1) or wanted.group(2)):
            if wanted.group(1):
                start = int(wanted.group(1))
                end = min(int(wanted.group(2)), size - 1) if wanted.group(2) else size - 1
            else:
                start = max(0, size - int(wanted.group(2)))
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", mimetypes.guess_type(media.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        self.send_header("Content-Length", str(end - start + 1 if size else 0))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD" or not size:
            return
        with media.open("rb") as file:
            file.seek(start)
            remaining = end - start + 1
            try:
                while remaining > 0:
                    chunk = file.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the player aborted this range, that is normal

    def _send(self, status: int, body: str | bytes, content_type: str) -> None:
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, plugin: "W3brows3rPlugin") -> None:
        self.plugin = plugin
        super().__init__(("127.0.0.1", port), _Handler)


class W3brows3rPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"w3bbrows3r ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Custom browser source builder"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._settings: dict[str, Any] = {}
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._pages: dict[str, dict[str, Any]] = {}
        self._events: deque[dict[str, Any]] = deque(maxlen=300)
        self._observed_events: dict[str, set[str]] = {platform: set(events) for platform, events in EVENTS_BY_PLATFORM.items()}
        self._tiktok_leaders: dict[str, dict[str, int]] = {"like": {}, "gift": {}}
        self.event_serial = int(time.time() * 1000)  # nach Neustart hoeher als vorher, offene Overlays verpassen nichts

    def default_settings(self) -> dict[str, Any]:
        return {"enabled": True, "port": 17899}

    def settings_schema(self) -> list[dict[str, Any]]:
        return [
            {"key": "enabled", "tab": "Browser", "tab_en": "Browser", "label": "Plugin aktiv", "label_en": "Plugin enabled", "type": "bool"},
            {"key": "port", "tab": "Browser", "tab_en": "Browser", "label": "Browserquellen-Port", "label_en": "Browser source port", "type": "number", "min": 1024, "max": 65535},
            {"key": "button_open_menu", "tab": "Browser", "tab_en": "Browser", "type": "button", "label": "Festes Browserseiten-Menü", "label_en": "Permanent browser-page menu", "button_text": "Menü öffnen", "button_text_en": "Open menu", "help": "Öffnet die zentrale Verwaltung zum Anlegen, Löschen, Bearbeiten und Öffnen aller Seiten.", "help_en": "Opens the central manager for creating, deleting, editing and opening all pages."},
            {"key": "url_hint", "tab": "Browser", "tab_en": "Browser", "label": "Feste Menü-URL", "label_en": "Permanent menu URL", "readonly": True, "default": "http://127.0.0.1:17899/w3bbrows3r", "placeholder": "http://127.0.0.1:17899/w3bbrows3r"},
        ]

    def on_settings_button(self, key: str, host: PluginHost | None = None, parent: Any = None) -> tuple[bool, str]:
        if key != "button_open_menu":
            return False, "Unknown action"
        url = self.overlay_url()
        try:
            webbrowser.open(url, new=2, autoraise=True)
            return True, f"Menu opened: {url}"
        except Exception as exc:
            return False, str(exc)

    handle_settings_button = on_settings_button
    on_settings_action = on_settings_button

    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self.stop()
        self._host = host
        self._settings = {**self.default_settings(), **dict(settings or {})}
        DATA_ROOT.mkdir(parents=True, exist_ok=True)
        MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
        self._load()
        if not bool(self._settings.get("enabled", True)):
            host.set_status(PLUGIN_ID, PluginStatus("stopped", "Deaktiviert"))
            return
        port = int(_number(self._settings.get("port"), 17899, 1024, 65535))
        self._server = _Server(port, self)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True, name="w3brows3r-http")
        self._thread.start()
        host.set_status(PLUGIN_ID, PluginStatus("running", self.overlay_url()))
        host.log(PLUGIN_ID, f"Browserseiten bereit: {self.overlay_url()}")

    def stop(self, *args: Any, **kwargs: Any) -> None:
        server, self._server = self._server, None
        if server:
            try:
                server.shutdown(); server.server_close()
            except Exception:
                pass
        self._thread = None

    def overlay_url(self) -> str:
        port = self._server.server_address[1] if self._server else int(self._settings.get("port") or 17899)
        return f"http://127.0.0.1:{port}/w3bbrows3r"

    def page_urls(self) -> list[dict[str, str]]:
        """Public browser-source URLs of all pages that actually exist."""
        if self._server is None:
            return []
        base = self.overlay_url()
        return [{"slug": page["slug"], "name": str(page.get("name") or page["slug"]), "url": f"{base}/{quote(page['slug'])}",
                 "types": sorted({str(e.get("type")) for e in page.get("elements") or []}), "size": f"{page.get('width')}×{page.get('height')}"} for page in self.pages()]

    def trigger_base(self) -> str:
        port = self._server.server_address[1] if self._server else int(self._settings.get("port") or 17899)
        return f"http://127.0.0.1:{port}/api/trigger"

    def trigger_page(self, slug: str, query: dict[str, list[str]] | None = None) -> bool:
        """Fire every event element of one page, as if its page trigger had happened."""
        page = self.page(slug)
        if not page:
            return False
        arg = lambda key: str(((query or {}).get(key) or [""])[0])[:200]
        with self._lock:
            self._append_event({
                "created_at": time.time(), "platform": "manual", "event_type": "page_trigger", "target": page["slug"],
                "user": arg("user"), "text": arg("text"), "title": arg("title"), "amount": arg("amount") or None, "gift_name": "", "gift_count": None,
                "gift_id": "", "gift_unit_value": None, "gift_value": None, "gift_image_url": "", "color": "",
                "total": None, "threshold": None, "reached_at": None, "value": "", "rule_id": "",
                "source_plugin": "streamdeck", "command": "", "command_name": "", "args": "",
                # Manual (Stream Deck) trigger has no game data: {deaths} shows "RIP" instead of the 7D2D death count.
                "vars": {"deaths": arg("deaths") or "RIP"},
            })
        return True

    def game_event(self, kind: str, phase: str, data: dict[str, Any] | None = None) -> None:
        """Chatspiele: Ereignis fuer alle Elemente dieses Spiels (event_type = kind)."""
        with self._lock:
            self._append_event({"created_at": time.time(), "platform": "manual", "event_type": kind, "value": phase, "user": "", "data": data or {}})

    def bomb_event(self, phase: str, user: str = "", platform: str = "") -> bool:
        """Bombalot: start/throw/glow/boom/stop for all "bombe" elements. True if a page shows one."""
        with self._lock:
            self._append_event({"created_at": time.time(), "platform": "manual", "event_type": "bomb", "value": phase, "user": user, "from": platform})
            return any(e.get("type") == "bombe" and not e.get("hidden") for page in self._pages.values() for e in page.get("elements") or [])

    def theme(self) -> dict[str, Any]:
        """Dashboard colour scheme, so the editor looks like the main UI."""
        ui = self._global_settings().get("ui")
        ui = ui if isinstance(ui, dict) else {}
        colors = ui.get("custom_colors")
        return {"scheme": str(ui.get("color_scheme") or "system"), "custom_colors": colors if isinstance(colors, dict) else {}}

    def _load(self) -> None:
        try:
            catalog = json.loads(EVENT_CATALOG_FILE.read_text(encoding="utf-8"))
            if isinstance(catalog, dict):
                for platform, events in catalog.items():
                    if platform in PLATFORMS and isinstance(events, list):
                        self._observed_events[platform].update(str(event).strip().lower() for event in events if str(event).strip())
        except Exception:
            pass
        try:
            source = PAGES_FILE
            legacy_sources = [data_dir("w3brows3r") / "pages.json", data_dir("w3bbrowser") / "pages.json"]
            if not source.is_file():
                source = next((legacy for legacy in legacy_sources if legacy.is_file()), source)
            value = json.loads(source.read_text(encoding="utf-8"))
            pages = value.get("pages") if isinstance(value, dict) else []
            self._pages = {str(page["slug"]): page for page in pages if isinstance(page, dict) and page.get("slug")}
        except Exception:
            self._pages = {}
        if not self._pages:
            page = _default_page()
            self._pages[page["slug"]] = page
        self._persist()

    def _persist(self) -> None:
        _atomic_json(PAGES_FILE, {"pages": list(self._pages.values())})

    def pages(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(list(self._pages.values()))

    def page(self, slug: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._pages.get(_slug(slug))
            return copy.deepcopy(value) if value else None

    def save_page(self, raw: dict[str, Any]) -> dict[str, Any]:
        page = raw.get("page") if isinstance(raw.get("page"), dict) else raw
        old_slug = _slug(raw.get("oldSlug") or page.get("slug"))
        slug = _slug(page.get("slug") or page.get("name"))
        clean = {
            "slug": slug, "name": str(page.get("name") or slug)[:100],
            "width": int(_number(page.get("width"), 1920, 320, 7680)), "height": int(_number(page.get("height"), 1080, 180, 4320)),
            "background": str(page.get("background") or "rgba(0,0,0,0)")[:80],
            "backgroundColor": str(page.get("backgroundColor") or "#000000")[:20],
            "backgroundOpacity": _number(page.get("backgroundOpacity"), 100, 0, 100),
            "sound": {
                "enabled": bool((page.get("sound") or {}).get("enabled", False)) if isinstance(page.get("sound"), dict) else False,
                "src": str((page.get("sound") or {}).get("src") or "")[:500] if isinstance(page.get("sound"), dict) else "",
                "volume": _number((page.get("sound") or {}).get("volume"), 80, 0, 100) if isinstance(page.get("sound"), dict) else 80,
            },
            "elements": []
        }
        trigger = page.get("trigger")
        if isinstance(trigger, dict):
            platform = str(trigger.get("platform") or "all").lower()
            if platform not in PLATFORMS:
                platform = "all"
            event = str(trigger.get("event") or "command_executed").lower()[:80]
            if event == "chat_command":
                event = "command_executed"
            clean["trigger"] = {
                "platform": platform, "event": event,
                "chatCommand": str(trigger.get("chatCommand") or "").strip()[:120],
                "ruleId": str(trigger.get("ruleId") or "").strip()[:160],
                "giftName": str(trigger.get("giftName") or "")[:120],
                "giftId": str(trigger.get("giftId") or "")[:120],
                "player": str(trigger.get("player") or "").strip()[:300],
                "minGiftCount": _number(trigger.get("minGiftCount"), 1, 1, 1000000),
                "minGiftValue": _number(trigger.get("minGiftValue"), 0, 0, 100000000),
            }
        for index, item in enumerate(page.get("elements") or []):
            if not isinstance(item, dict) or str(item.get("type")) not in ELEMENT_TYPES:
                continue
            element = dict(item)
            if item.get("type") in {"image", "video"} and "crop" in item:
                raw_crop = item.get("crop") if isinstance(item.get("crop"), dict) else {}
                crop = {side: _number(raw_crop.get(side), 0, 0, 99) for side in ("left", "right", "top", "bottom")}
                crop["right"] = min(crop["right"], 99 - crop["left"])
                crop["bottom"] = min(crop["bottom"], 99 - crop["top"])
                element["crop"] = crop
            element["id"] = re.sub(r"[^a-zA-Z0-9_-]", "", str(item.get("id") or uuid.uuid4().hex))[:64]
            element["name"] = str(item.get("name") or item.get("type"))[:100]
            for key, default, low, high in (("x", 0, 0, 7680), ("y", 0, 0, 4320), ("w", 300, 20, 7680), ("h", 100, 20, 4320), ("fontSize", 36, 6, 400), ("duration", 6, .1, 3600), ("animationSpeed", .45, .05, 30), ("delay", 0, 0, 86400), ("interval", 600, 1, 86400), ("minGiftCount", 1, 1, 1000000), ("minGiftValue", 0, 0, 100000000)):
                element[key] = _number(item.get(key), default, low, high)
            element["z"] = int(_number(item.get("z"), index + 1, -9999, 9999))
            element["volume"] = _number(item.get("volume"), 80, 0, 100)
            element["duckSpotify"] = bool(item.get("duckSpotify", False)) and item.get("type") in {"sound", "video"}
            element["duckVolume"] = _number(item.get("duckVolume"), 20, 0, 100)
            element["duckFade"] = _number(item.get("duckFade"), 2, 0, 30)
            element["hidden"] = bool(item.get("hidden", False))
            element["durationAuto"] = bool(item.get("durationAuto", False)) and item.get("type") == "video"
            element["audio"] = bool(item.get("audio", False)) and item.get("type") == "video"
            element["chromaEnabled"] = bool(item.get("chromaEnabled", False)) and item.get("type") == "video"
            chroma_color = str(item.get("chromaColor") or "#00ff00").strip().lower()
            element["chromaColor"] = chroma_color if re.fullmatch(r"#[0-9a-f]{6}", chroma_color) else "#00ff00"
            for key, default in (("chromaSimilarity", 400), ("chromaSmoothness", 80), ("chromaSpill", 100)):
                element[key] = _number(item.get(key), default, 1, 1000)
            element["rotation"] = _number(item.get("rotation"), 0, -360, 360)
            element["shadowEnabled"] = bool(item.get("shadowEnabled", False)) and item.get("type") in {"text", "alert"}
            shadow_color = str(item.get("shadowColor") or "#000000").strip().lower()
            element["shadowColor"] = shadow_color if re.fullmatch(r"#[0-9a-f]{6}", shadow_color) else "#000000"
            element["shadowOpacity"] = _number(item.get("shadowOpacity"), 80, 0, 100)
            element["shadowBlur"] = _number(item.get("shadowBlur"), 6, 0, 200)
            element["shadowDistance"] = _number(item.get("shadowDistance"), 4, 0, 200)
            element["shadowDir"] = item.get("shadowDir") if item.get("shadowDir") in {"all", "t", "b", "l", "r", "tl", "tr", "bl", "br"} else "br"
            element["fontWeight"] = "bold" if item.get("fontWeight") == "bold" else "normal"
            element["cropFit"] = bool(item.get("cropFit", False)) and item.get("type") in {"image", "video"}
            element["backgroundColor"] = str(item.get("backgroundColor") or "#000000")[:20]
            element["backgroundOpacity"] = _number(item.get("backgroundOpacity"), 100, 0, 100)
            element["borderRadius"] = _number(item.get("borderRadius"), 0, 0, 5000)
            element["shapeMode"] = item.get("shapeMode") if item.get("shapeMode") in {"circle", "ellipse"} else ("circle" if item.get("type") == "circle" else "ellipse")
            element["gradientEnabled"] = bool(item.get("gradientEnabled", False))
            element["gradientColor"] = str(item.get("gradientColor") or "#ffffff")[:20]
            for key, default in (("gradientStartX", 10), ("gradientStartY", 50), ("gradientEndX", 90), ("gradientEndY", 50)):
                element[key] = _number(item.get(key), default, 0, 100)
            element["visibility"] = item.get("visibility") if item.get("visibility") in VISIBILITY else "static"
            element["inEffect"] = item.get("inEffect") if item.get("inEffect") in EFFECTS else "fade"
            element["outEffect"] = item.get("outEffect") if item.get("outEffect") in EFFECTS else "fade"
            legacy_platforms = [p for p in item.get("platforms", []) if p in PLATFORMS]
            legacy_events = [str(e).lower()[:80] for e in item.get("events", []) if str(e).strip()]
            element["platform"] = str(item.get("platform") or (legacy_platforms[0] if legacy_platforms else "twitch")).lower()
            if element["platform"] not in PLATFORMS:
                element["platform"] = "twitch"
            element["event"] = str(item.get("event") or (legacy_events[0] if legacy_events and legacy_events[0] != "*" else "follow")).lower()[:80]
            if element["event"] == "chat_command":
                element["event"] = "command_executed"
            if element["event"] not in EVENTS_BY_PLATFORM[element["platform"]]:
                element["event"] = sorted(EVENTS_BY_PLATFORM[element["platform"]])[0]
            element.pop("platforms", None)
            element.pop("events", None)
            element["giftName"] = str(item.get("giftName") or "")[:120]
            element["giftId"] = str(item.get("giftId") or "")[:120]
            element["chatCommand"] = str(item.get("chatCommand") or "").strip()[:120]
            element["ruleId"] = str(item.get("ruleId") or "").strip()[:160]
            clean["elements"].append(element)
        with self._lock:
            if old_slug != slug:
                self._pages.pop(old_slug, None)
            self._pages[slug] = clean
            self._persist()
        return copy.deepcopy(clean)

    def delete_page(self, slug: str) -> bool:
        with self._lock:
            removed = self._pages.pop(_slug(slug), None) is not None
            if removed:
                self._persist()
            return removed

    def save_media(self, filename: str, body: bytes) -> str:
        if not body:
            raise ValueError("Leere Datei")
        suffix = Path(filename).suffix.lower()[:10]
        if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".mp4", ".webm", ".ogg", ".mp3", ".wav", ".m4a", ".flac", ".aac"}:
            raise ValueError("Nicht unterstütztes Medienformat")
        stem = Path(filename).stem.translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}))
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", stem).strip("-._")[:60] or "media"
        name = f"{stem}-{uuid.uuid4().hex[:8]}{suffix}"
        MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
        (MEDIA_ROOT / name).write_bytes(body)
        if suffix in {".mp4", ".m4a"}:
            _faststart(MEDIA_ROOT / name)
        return f"/media/{name}"

    def on_message(self, message: dict[str, Any]) -> None:
        platform = str(message.get("platform") or message.get("source_platform") or "").lower()
        if platform not in PLATFORMS:
            return
        event_type = str(message.get("event_type") or message.get("type") or message.get("message_type") or "alert").lower()
        if event_type.startswith(platform + "_"):
            event_type = event_type[len(platform) + 1:]
        gift_image_url = str(message.get("gift_image_url") or "")
        if gift_image_url.startswith("/"):
            try:
                main_port = int(getattr(getattr(self._host, "state", None), "port", 17564) or 17564)
            except (TypeError, ValueError):
                main_port = 17564
            gift_image_url = f"http://127.0.0.1:{main_port}{gift_image_url}"
        with self._lock:
            known_event = event_type in self._observed_events.setdefault(platform, set())
            self._observed_events[platform].add(event_type)
            if not known_event:
                _atomic_json(EVENT_CATALOG_FILE, self.event_catalog())
            event = {
                "created_at": time.time(), "platform": platform, "event_type": event_type,
                "user": str(message.get("user") or message.get("username") or message.get("display_name") or ""),
                "text": str(message.get("text") or message.get("content") or ""), "title": str(message.get("alert_title") or message.get("title") or ""),
                "amount": message.get("amount"), "gift_name": str(message.get("gift_name") or ""), "gift_count": message.get("gift_count"),
                "gift_id": str(message.get("gift_id") or ""), "gift_unit_value": message.get("gift_unit_value"), "gift_value": message.get("gift_value"),
                "gift_image_url": gift_image_url, "color": str(message.get("color") or ""),
                "total": message.get("total"), "threshold": message.get("threshold"), "reached_at": message.get("reached_at"),
                "value": str(message.get("value") or ""), "rule_id": str(message.get("rule_id") or ""), "source_plugin": str(message.get("source_plugin") or "")
                , "command": str(message.get("command") or ""), "command_name": str(message.get("command_name") or ""), "args": str(message.get("args") or "")
                , "vars": _event_vars(message.get("game"))
            }
            self._append_event(event)
            if platform == "tiktok" and event_type in {"like", "gift"} and event["user"]:
                board = self._tiktok_leaders[event_type]
                increment = event.get("gift_value") or event.get("gift_count") or event.get("amount") or 1
                try:
                    increment = max(1, int(increment))
                except (TypeError, ValueError):
                    increment = 1
                board[event["user"]] = int(board.get(event["user"], 0)) + increment
                leader, total = max(board.items(), key=lambda item: item[1])
                self._append_event({**event, "event_type": "top_liker" if event_type == "like" else "top_gifter", "user": leader, "amount": total, "text": str(total)})

    def _append_event(self, event: dict[str, Any]) -> None:
        self.event_serial += 1
        self._events.append({**event, "serial": self.event_serial})

    def events(self, slug: str, since: int) -> list[dict[str, Any]]:
        if not self.page(slug):
            return []
        with self._lock:
            return copy.deepcopy([event for event in self._events if int(event["serial"]) > since])

    def event_catalog(self) -> dict[str, list[str]]:
        with self._lock:
            result = {platform: set(events) for platform, events in self._observed_events.items()}
        al3rtalot = self._plugin_instance("al3rtalot")
        schema = getattr(al3rtalot, "settings_schema", lambda: [])()
        for row in schema if isinstance(schema, list) else []:
            key = str(row.get("key") or "") if isinstance(row, dict) else ""
            match = re.fullmatch(r"(twitch|youtube|kick|tiktok)_([a-z0-9_]+)_enabled", key)
            if match:
                result.setdefault(match.group(1), set()).add(match.group(2))
        return {platform: sorted(events) for platform, events in result.items()}

    def _plugin_instance(self, plugin_id: str) -> Any:
        if self._host is None:
            return None
        getter = getattr(self._host, "get_plugin", None)
        if callable(getter):
            try:
                plugin = getter(plugin_id)
                if plugin is not None:
                    return plugin
            except Exception:
                pass
        state = getattr(self._host, "state", None)
        plugin = getattr(state, "plugin_instances", {}).get(plugin_id)
        if plugin is not None:
            return plugin
        manager = getattr(state, "plugin_manager", None)
        loader = getattr(manager, "load_plugin", None)
        if callable(loader):
            try:
                return loader(plugin_id)
            except Exception:
                pass
        return None

    def _global_settings(self) -> dict[str, Any]:
        state = getattr(self._host, "state", None) if self._host else None
        try:
            settings = state.settings() if state is not None and callable(getattr(state, "settings", None)) else {}
            return settings if isinstance(settings, dict) else {}
        except Exception:
            return {}

    def seven_days_test(self, user: str, event_type: str) -> dict[str, Any]:
        """Test event for the 7D2D trigger: real counters of the player plus sample values."""
        plugin = self._plugin_instance("7d2d-w3bsock3t")
        stats_of = getattr(plugin, "player_stats", None)
        try:
            game: dict[str, Any] = dict(stats_of(user)) if callable(stats_of) else {"player": user}
        except Exception:
            game = {"player": user}
        game.update({"entity": "ZombieTest", "weapon": "gunPistol", "headshot": "Ja", "damage": 10, "cause": "Test",
                     "spawn_type": "Died", "message": "Testnachricht"})
        texts = {"player_death": f"{user} ist gestorben ({game.get('deaths', 0)}. Tod)", "kill": f"{user} hat ZombieTest getoetet",
                 "zombie_kill": f"{user} hat ZombieTest getoetet", "animal_kill": f"{user} hat ein Tier getoetet",
                 "damage": f"{user}: -10 (Test)", "join": f"{user} betritt das Spiel", "leave": f"{user} verlaesst das Spiel",
                 "spawn": f"{user} ist gespawnt", "game_chat": "Testnachricht"}
        amount = {"player_death": "deaths", "zombie_kill": "zombie_kills", "animal_kill": "animal_kills", "kill": "kills",
                  "spawn": "spawns", "join": "joins", "game_chat": "chat_messages"}.get(event_type)
        return {"text": texts.get(event_type, "Test"), "title": "7 Days to Die (Test)", "amount": game.get(amount, 10) if amount else 10, "game": game}

    def seven_days_players(self) -> dict[str, Any]:
        plugin = self._plugin_instance("7d2d-w3bsock3t")
        fn = getattr(plugin, "w3b_players", None)
        if not callable(fn):
            return {"ok": False, "available": False, "connected": False, "players": []}
        try:
            return {"ok": True, "available": True, **fn()}
        except Exception as exc:
            return {"ok": False, "available": True, "connected": False, "players": [], "error": str(exc)}

    def automation_catalog(self) -> list[dict[str, Any]]:
        rules = self._global_settings().get("automation_rules")
        result: list[dict[str, Any]] = []
        for row in rules if isinstance(rules, list) else []:
            if not isinstance(row, dict) or str(row.get("parentTrigger") or row.get("parent_trigger") or "").strip():
                continue
            value = str(row.get("value") or "").strip().lower()
            event = {"like_total": "like_threshold", "global_like_total": "global_like_threshold"}.get(value)
            if not event:
                continue
            result.append({
                "id": str(row.get("id") or ""), "name": str(row.get("name") or value),
                "platform": str(row.get("platform") or "").lower(), "event": event, "value": value,
                "threshold": row.get("likeThreshold") or row.get("like_threshold") or 0,
                "user": str(row.get("likeUser") or row.get("like_user") or ""),
                "target": str(row.get("target") or ""),
            })
        return result

    def command_catalog(self) -> list[dict[str, Any]]:
        commands = self._plugin_instance("commands")
        if commands is None:
            return []
        try:
            state = getattr(self._host, "state", None)
            settings = state.plugin_settings("commands", commands) if state is not None and callable(getattr(state, "plugin_settings", None)) else commands._current_settings()
            rows = commands._commands(settings)
        except Exception:
            return []
        result: list[dict[str, Any]] = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            trigger = str(row.get("trigger") or "").strip()
            if not trigger:
                continue
            source_map = row.get("sources") if isinstance(row.get("sources"), dict) else {}
            sources = [platform for platform in ("twitch", "youtube", "kick", "tiktok") if bool(source_map.get(platform, True))]
            result.append({"trigger": trigger, "name": str(row.get("name") or trigger), "platforms": sources, "enabled": bool(row.get("enabled"))})
        return result

    def gift_catalog(self) -> list[dict[str, str]]:
        try:
            raw = json.loads(TIKTOK_GIFT_CATALOG.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        rows: dict[tuple[str, str], dict[str, str]] = {}
        values = list(raw.values()) if isinstance(raw, dict) else list(raw) if isinstance(raw, list) else []
        tiktok = getattr(getattr(self._host, "state", None), "plugin_instances", {}).get("tiktok_chat") if self._host else None
        live_catalog = getattr(tiktok, "_gift_catalog", None)
        if isinstance(live_catalog, dict):
            values.extend(live_catalog.values())
        for item in values:
            if not isinstance(item, dict):
                continue
            gift_id = str(item.get("id") or item.get("gift_id") or "").strip()
            name = str(item.get("name") or item.get("gift_name") or "").strip()
            if gift_id or name:
                image = str(item.get("source_url") or item.get("image_url") or "").strip()
                rows[(name.casefold(), gift_id)] = {"id": gift_id, "name": name or gift_id, "image": image}
        return sorted(rows.values(), key=lambda row: (row["name"].casefold(), row["id"]))

    def runtime_snapshot(self) -> dict[str, Any]:
        return {"overlay_url": self.overlay_url(), "pages": len(self._pages), "events": self.event_serial}

    def index_html(self) -> str:
        return MENU_HTML

    def editor_html(self, slug: str) -> str:
        return EDITOR_HTML.replace("__EDIT_SLUG__", json.dumps(_slug(slug)))

    def page_html(self, slug: str) -> str:
        test_script = """<style>.testToggle{position:fixed;right:12px;top:54px;z-index:99999;padding:9px 13px;border:0;border-radius:8px;background:#34384d;color:#fff;font:800 14px Segoe UI;cursor:pointer;opacity:0;transition:opacity .2s}body:hover .testToggle{opacity:.92}.elementTests{position:fixed;right:12px;top:96px;z-index:99998;display:none;max-height:70vh;overflow:auto;padding:8px;border-radius:9px;background:#151722;color:#fff;font:13px Segoe UI}.elementTests.open{display:block}.elementTests button{display:block;width:100%;margin:4px 0;padding:7px;border:0;border-radius:6px;background:#34384d;color:#fff}</style><button id='testToggle' class='testToggle' type='button'></button><div id='elementTests' class='elementTests'></div><script>setTimeout(async()=>{if(typeof window.show!=='function')return;const d=await fetch('/api/page/'+slug,{cache:'no-store'}).then(r=>r.json()),items=d.page.elements||[],panel=document.getElementById('elementTests'),toggle=document.getElementById('testToggle'),english=localStorage.getItem('w3bbrows3r-language')==='en';toggle.textContent=english?'▶ Test':'▶ Testen';toggle.onclick=()=>panel.classList.toggle('open');panel.innerHTML=`<button data-all>▶ ${english?'Test all':'Alle testen'}</button>`+items.map(e=>`<button data-id="${e.id}">▶ ${e.name}</button>`).join('');const run=e=>setTimeout(()=>{if(e.visibility!=='event'){window.show(e,{user:'TestUser',text:'Test alert',amount:100});return}const tr=(typeof page==='object'&&page&&page.trigger)||e,platform=tr.platform==='all'?'twitch':(tr.platform||'twitch'),payload={platform,event_type:tr.event||'follow',user:platform==='7d2d'?(String(tr.player||'').split(',')[0].trim()||'TestUser'):'TestUser',text:'Test alert',amount:100,gift_name:tr.giftName||'Test Gift',gift_id:tr.giftId||'test-gift',gift_count:3,gift_value:1000,command:tr.chatCommand||'!test',command_name:'Test command',rule_id:tr.ruleId||'',threshold:100,total:100,reached_at:100};fetch('/api/test-event',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})},Math.max(0,Number(e.delay||0))*1000);panel.querySelector('[data-all]').onclick=()=>{panel.classList.remove('open');items.forEach(run)};panel.querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>{panel.classList.remove('open');run(items.find(e=>e.id===b.dataset.id))});const id=new URLSearchParams(location.search).get('test');if(id){const e=items.find(item=>item.id===id);if(e)run(e)}},700)</script>"""
        # Test actions use the same page trigger as the live overlay.
        test_script = test_script.replace("const platform=e.platform==='all'?'twitch':(e.platform||'twitch')", "const trigger=d.page.trigger||e,platform=trigger.platform==='all'?'twitch':(trigger.platform||'twitch')")
        for field in ("event", "chatCommand", "ruleId", "giftName", "giftId"):
            test_script = test_script.replace("e." + field, "trigger." + field)
        # Seitenausloeser: "Alle testen" = EIN Ereignis (Seite verteilt Verzoegerungen selbst),
        # Einzeltest = nur dieses Element lokal anzeigen (sonst startet die ganze Seite mehrfach neu).
        _a = "panel.querySelector('[data-all]').onclick=()=>{panel.classList.remove('open');items.forEach(run)};"
        _b = "panel.querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>{panel.classList.remove('open');run(items.find(e=>e.id===b.dataset.id))});"
        if _a in test_script and _b in test_script:
            test_script = test_script.replace(_a, "const hasTr=()=>!!(typeof page==='object'&&page&&page.trigger&&page.trigger.platform);const one=e=>{if(!hasTr())return run(e);setTimeout(()=>window.show(e,{user:'TestUser',text:'Test alert',amount:100,vars:{}}),Math.max(0,Number(e.delay||0))*1000)};panel.querySelector('[data-all]').onclick=()=>{panel.classList.remove('open');if(hasTr()){const e=items.find(x=>x.visibility==='event');if(e)run(Object.assign({},e,{delay:0}));items.filter(x=>x.visibility!=='event').forEach(run)}else items.forEach(run)};", 1)
            test_script = test_script.replace(_b, "panel.querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>{panel.classList.remove('open');one(items.find(e=>e.id===b.dataset.id))});", 1)
            test_script = test_script.replace("if(e)run(e)}},700)", "if(e)one(e)}},700)", 1)
        html_page = PAGE_HTML.replace("__SLUG__", json.dumps(_slug(slug)))
        html_page = html_page.replace('class="el animate', 'class="el ${e.type} animate')
        html_page = html_page.replace("</style>", ".rectangle span,.circle span{display:none}.circle{border-radius:50%!important}</style>")
        html_page = html_page.replace("transform:scale(${Math.min(sx,sy)})", "transform:scale(${sx},${sy})")
        html_page = html_page.replace("background:${['text','alert','rectangle','circle'].includes(e.type)?gradient(e):'transparent'};border-radius:", "background:${['text','alert','rectangle','circle'].includes(e.type)?gradient(e):'transparent'};transition-duration:${Math.max(.05,Number(e.animationSpeed||.45))}s;border-radius:")
        html_page = html_page.replace("if(e.type==='video')return `<video src=\"${e.src||''}\" muted playsinline></video>`;return `<span>", "if(e.type==='video')return `<video src=\"${e.src||''}\" muted playsinline></video>`;if(e.type==='rectangle'||e.type==='circle')return '';return `<span>")
        return html_page.replace("</body>", test_script + "</body>")


MENU_HTML = r'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>w3brows3r</title><style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:#0d0e14;color:#f4f5fb;font:16px Segoe UI,Arial,sans-serif}header{padding:22px 28px;background:#151722;border-bottom:1px solid #292c3d;display:flex;align-items:center;gap:16px}h1{margin:0;color:#8be9fd}header p{margin:0;color:#aeb4ca;flex:1}button,input,select{font:inherit}button{border:0;border-radius:9px;padding:10px 14px;background:#34384d;color:#fff;cursor:pointer}.primary{background:#00bcd4;color:#061014;font-weight:800}.danger{background:#7e2634}.wrap{max-width:1050px;margin:30px auto;padding:0 20px}.create,.page{background:#171925;border:1px solid #2d3042;border-radius:14px;padding:18px}.create{display:grid;grid-template-columns:1fr auto;gap:12px;margin-bottom:20px}.create input{padding:11px;border:1px solid #41465e;border-radius:8px;background:#0e1018;color:#fff}.pages{display:grid;gap:12px}.page{display:grid;grid-template-columns:minmax(180px,1fr) auto;gap:16px;align-items:center}.page h3{margin:0 0 5px}.url{color:#9ca5c3;font-size:13px;word-break:break-all}.actions{display:flex;flex-wrap:wrap;gap:8px}.empty{text-align:center;padding:35px;color:#9ca5c3}@media(max-width:700px){header{align-items:flex-start;flex-wrap:wrap}.create,.page{grid-template-columns:1fr}.actions button{flex:1}}</style></head><body>
<header><h1>w3brows3r</h1><p id="subtitle"></p><select id="language"><option value="de">Deutsch</option><option value="en">English</option></select></header><main class="wrap"><section class="create"><input id="name" maxlength="100"><button id="create" class="primary"></button></section><div id="pages" class="pages"></div></main><script>
const q=id=>document.getElementById(id);let language=localStorage.getItem('w3brows3r-language')||((navigator.language||'de').toLowerCase().startsWith('de')?'de':'en'),pages=[];const L=(de,en)=>language==='en'?en:de;function labels(){document.documentElement.lang=language;q('language').value=language;q('subtitle').textContent=L('Zentrale Seitenverwaltung','Central page manager');q('name').placeholder=L('Name für eine neue Browserseite','Name for a new browser page');q('create').textContent=L('Seite anlegen','Create page');render()}q('language').onchange=()=>{language=q('language').value;localStorage.setItem('w3brows3r-language',language);labels()};const slug=n=>n.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,64)||'seite';const pageUrl=p=>location.origin+'/w3brows3r/'+p.slug;
function render(){if(!pages.length){q('pages').innerHTML=`<div class="empty">${L('Noch keine Seiten vorhanden.','No pages created yet.')}</div>`;return}q('pages').innerHTML=pages.map(p=>`<section class="page"><div><h3>${p.name}</h3><div class="url">${pageUrl(p)}</div></div><div class="actions"><button data-open="${p.slug}">${L('Öffnen','Open')}</button><button data-copy="${p.slug}">${L('URL kopieren','Copy URL')}</button><button class="danger" data-delete="${p.slug}">${L('Löschen','Delete')}</button></div></section>`).join('');q('pages').querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>window.open(pageUrl({slug:b.dataset.open}),'_blank'));q('pages').querySelectorAll('[data-copy]').forEach(b=>b.onclick=async()=>{await navigator.clipboard.writeText(pageUrl({slug:b.dataset.copy}));b.textContent=L('Kopiert ✓','Copied ✓')});q('pages').querySelectorAll('[data-delete]').forEach(b=>b.onclick=async()=>{const p=pages.find(x=>x.slug===b.dataset.delete);if(!confirm(L(`Seite „${p.name}“ wirklich löschen?`,`Really delete page “${p.name}”?`)))return;await fetch('/api/page/'+encodeURIComponent(p.slug)+'/delete',{method:'POST'});await load()})}
async function load(){pages=(await fetch('/api/pages',{cache:'no-store'}).then(r=>r.json())).pages||[];render()}q('create').onclick=async()=>{const name=q('name').value.trim();if(!name)return;q('create').disabled=true;const page={slug:slug(name),name,width:1920,height:1080,background:'rgba(0,0,0,0)',elements:[]};const d=await fetch('/api/page',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page})}).then(r=>r.json());q('create').disabled=false;if(!d.ok){alert(d.error||L('Seite konnte nicht angelegt werden.','Page could not be created.'));return}q('name').value='';await load()};q('name').onkeydown=e=>{if(e.key==='Enter')q('create').click()};labels();load();
</script></body></html>'''


EDITOR_HTML = r'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>w3brows3r Editor</title><style>
*{box-sizing:border-box}body{margin:0;background:#0d0e14;color:#f4f5fb;font:15px Segoe UI,Arial,sans-serif}header{padding:18px 24px;background:#151722;border-bottom:1px solid #292c3d;display:flex;gap:14px;align-items:center}h1{margin:0;color:#8be9fd}.app{display:grid;grid-template-columns:280px 1fr 340px;height:calc(100vh - 69px)}aside{padding:14px;background:#151722;overflow:auto}.left{border-right:1px solid #292c3d}.left>b:first-child,.left>.pages,.left>hr{display:none}.right{border-left:1px solid #292c3d}#newPage,#deletePage{display:none}button,input,select,textarea{font:inherit}button{border:0;border-radius:8px;padding:9px 12px;background:#34384d;color:#fff;cursor:pointer}button.primary{background:#00bcd4;color:#061014;font-weight:800}button.danger{background:#7e2634}.pages button{width:100%;text-align:left;margin:4px 0}.pages button.active{background:#00bcd4;color:#071014}.canvasWrap{overflow:auto;padding:25px;background-color:#20222d;background-image:linear-gradient(45deg,#262936 25%,transparent 25%),linear-gradient(-45deg,#262936 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#262936 75%),linear-gradient(-45deg,transparent 75%,#262936 75%);background-size:24px 24px;background-position:0 0,0 12px,12px -12px,-12px 0}.stage{position:relative;transform-origin:top left;background:transparent;box-shadow:0 8px 40px #000}.el{position:absolute;overflow:hidden;border:1px dashed #657;display:flex;align-items:center;user-select:none;touch-action:none}.el.selected{outline:3px solid #00bcd4}.el img,.el video{width:100%;height:100%;object-fit:contain}.resize{position:absolute;right:0;bottom:0;width:22px;height:22px;background:#00bcd4;cursor:nwse-resize;z-index:20}.gradient-handle{position:absolute;width:18px;height:18px;border:3px solid #fff;border-radius:50%;background:#00bcd4;transform:translate(-50%,-50%);z-index:19;cursor:move;box-shadow:0 1px 5px #000}.gradient-line{position:absolute;height:2px;background:#fff;transform-origin:0 50%;pointer-events:none;z-index:18}.field{display:block;margin:9px 0}.field>span{display:block;color:#aeb4ca;margin-bottom:4px}.field input,.field select,.field textarea{width:100%;padding:8px;border:1px solid #3b4057;border-radius:7px;background:#0f1119;color:#fff}.row{display:grid;grid-template-columns:1fr 1fr;gap:8px}.tools{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-bottom:12px}.layer{display:flex;gap:5px;align-items:center;padding:7px;background:#202331;margin:5px 0;border-radius:7px}.layer span{flex:1}.muted{color:#9ba2b9;font-size:12px;word-break:break-all}.hidden{display:none}.type-hidden{display:none!important}</style></head><body>
<header><h1>w3brows3r</h1><button id="newPage" class="primary">+ Neue Seite</button><button id="deletePage" class="danger">Seite löschen</button><button id="save" class="primary">Speichern</button><button id="open">Browserseite öffnen</button><button id="copy">OBS/Meld-URL kopieren</button><button id="testElement">Element testen</button><select id="language"><option value="de">Deutsch</option><option value="en">English</option></select><span id="status"></span></header><div class="app"><aside class="left"><b>Seiten</b><div id="pages" class="pages"></div><hr><div class="tools"><button data-add="text">+ Text</button><button data-add="image">+ Bild</button><button data-add="video">+ Video</button><button data-add="alert">+ Alert</button></div><b>Ebenen</b><div id="layers"></div></aside><main class="canvasWrap"><div id="stage" class="stage"></div></main><aside class="right"><div id="pageFields"><b>Seite</b><label class="field"><span>Name</span><input id="pageName"></label><label class="field"><span>URL-Name</span><input id="pageSlug"></label><div class="row"><label class="field"><span>Breite</span><input id="pageW" type="number"></label><label class="field"><span>Höhe</span><input id="pageH" type="number"></label></div><label class="field"><span>Hintergrund (CSS)</span><input id="pageBg"></label><label class="field"><input id="pageSoundEnabled" type="checkbox"> <span>Seitensound aktiv</span></label><label class="field"><span>Sounddatei</span><input id="pageSoundSrc"></label><label class="field"><span>Sound hochladen</span><input id="pageSoundFile" type="file" accept="audio/*"></label><label class="field"><span>Lautstärke (%)</span><input id="pageSoundVolume" type="number" min="0" max="100"></label></div><div id="elementFields" class="hidden"><b id="elementTitle">Element</b><label class="field"><span>Name</span><input id="elName"></label><div class="row"><label class="field"><span>X</span><input id="elX" type="number"></label><label class="field"><span>Y</span><input id="elY" type="number"></label><label class="field"><span>Breite</span><input id="elW" type="number"></label><label class="field"><span>Höhe</span><input id="elH" type="number"></label></div><label class="field type-text type-alert"><span>Text / Alert-Vorlage</span><textarea id="elText" rows="3"></textarea></label><label class="field type-image type-video"><span>Bild-/Video-URL</span><input id="elSrc"></label><label class="field type-image type-video"><span>Datei hochladen</span><input id="elFile" type="file"></label><label class="field type-text type-alert"><span>Systemschrift</span><select id="elFont"></select><button id="fontScan" type="button">Systemschriften laden</button></label><div class="row type-text type-alert"><label class="field"><span>Schriftgröße</span><input id="elSize" type="number"></label><label class="field"><span>Schriftstärke</span><select id="elWeight"><option value="normal">Normal</option><option value="bold">Fett</option></select></label><label class="field"><span>Ausrichtung</span><select id="elAlign"><option value="left">Links</option><option value="center">Mitte</option><option value="right">Rechts</option></select></label><label class="field"><span>Textfarbe</span><input id="elColor" type="color"></label><label class="field"><span>Hintergrund</span><input id="elBg" value="rgba(0,0,0,0)"></label></div><label class="field"><span>Sichtbarkeit</span><select id="elVisibility"><option value="static">Immer sichtbar</option><option value="event">Bei Ereignis</option><option value="timed">Zeitplan / Intervall</option></select></label><div id="scheduleFields" class="row"><label class="field"><span>Startverzögerung (Sekunden)</span><input id="elDelay" type="number" step="1"></label><label class="field"><span>Intervall (Sekunden)</span><input id="elInterval" type="number" step="1"></label></div><label id="durationField" class="field"><span>Anzeigedauer (Sekunden)</span><input id="elDuration" type="number" step="0.1"></label><div id="effectFields" class="row"><label class="field"><span>Einblenden</span><select id="elIn"><option>none</option><option>fade</option><option>slide-left</option><option>slide-right</option><option>slide-up</option><option>slide-down</option><option>zoom</option></select></label><label class="field"><span>Ausblenden</span><select id="elOut"><option>none</option><option>fade</option><option>slide-left</option><option>slide-right</option><option>slide-up</option><option>slide-down</option><option>zoom</option></select></label></div><label class="field type-alert"><span>Plattform</span><select id="elPlatform"><option value="all">Alle / All</option><option value="twitch">Twitch</option><option value="youtube">YouTube</option><option value="kick">Kick</option><option value="tiktok">TikTok</option></select></label><label class="field type-alert"><span>Ereignis</span><select id="elEvent"></select></label><div id="giftFields" class="type-alert"><label class="field"><span>Geschenk auswählen</span><select id="elGiftSelect"></select></label><label class="field"><span>Geschenk-ID (leer = alle)</span><input id="elGiftId"></label><div class="row"><label class="field"><span>Mindestanzahl</span><input id="elMinGiftCount" type="number" min="1"></label><label class="field"><span>Mindestwert (Diamanten)</span><input id="elMinGiftValue" type="number" min="0"></label></div></div><p class="muted type-alert">Variablen: {user}, {text}, {platform}, {event}, {amount}, {gift_name}, {gift_count}, {gift_value}. TikTok-Geschenkbilder erscheinen in Alert-Elementen automatisch.</p><button id="deleteEl" class="danger">Element löschen</button></div></aside></div><script>
const translations={'+ Neue Seite':'+ New page','Seite löschen':'Delete page','Speichern':'Save','Browserseite öffnen':'Open browser page','OBS/Meld-URL kopieren':'Copy OBS/Meld URL','Seiten':'Pages','+ Bild':'+ Image','+ Video':'+ Video','Ebenen':'Layers','Seite':'Page','URL-Name':'URL name','Breite':'Width','Höhe':'Height','Hintergrund (CSS)':'Background (CSS)','Seitensound aktiv':'Enable page sound','Sounddatei':'Sound file','Sound hochladen':'Upload sound','Lautstärke (%)':'Volume (%)','Text / Alert-Vorlage':'Text / alert template','Bild-/Video-URL':'Image/video URL','Datei hochladen':'Upload file','Systemschrift':'System font','Systemschriften laden':'Load system fonts','Schriftgröße':'Font size','Ausrichtung':'Alignment','Links':'Left','Mitte':'Center','Rechts':'Right','Textfarbe':'Text color','Hintergrund':'Background','Sichtbarkeit':'Visibility','Immer sichtbar':'Always visible','Bei Ereignis':'On event','Zeitplan / Intervall':'Schedule / interval','Startverzögerung (Sekunden)':'Start delay (seconds)','Intervall (Sekunden)':'Interval (seconds)','Anzeigedauer (Sekunden)':'Display duration (seconds)','Einblenden':'Show effect','Ausblenden':'Hide effect','Plattform':'Platform','Ereignis':'Event','Geschenkname (leer = alle)':'Gift name (empty = all)','Geschenk-ID (leer = alle)':'Gift ID (empty = all)','Mindestanzahl':'Minimum count','Mindestwert (Diamanten)':'Minimum value (diamonds)','Element löschen':'Delete element','Variablen: {user}, {text}, {platform}, {event}, {amount}, {gift_name}, {gift_count}, {gift_value}. TikTok-Geschenkbilder erscheinen in Alert-Elementen automatisch.':'Variables: {user}, {text}, {platform}, {event}, {amount}, {gift_name}, {gift_count}, {gift_value}. TikTok gift images appear automatically in alert elements.'};
let eventCatalog={all:[['chat_command','Chatbefehl','Chat command']],twitch:[['follow','Follow','Follow'],['join','Beitritt','Join'],['viewer_streak','Viewer-Streak','Viewer streak'],['sub','Abo','Subscription'],['resub','Erneutes Abo','Resubscription'],['subgift','Geschenk-Abo','Gift subscription'],['raid','Raid','Raid'],['cheer','Cheer / Bits','Cheer / Bits']],youtube:[['superchat','Super Chat','Super Chat'],['supersticker','Super Sticker','Super Sticker'],['member','Mitglied','Member'],['gift','Geschenk-Mitgliedschaft','Gift membership']],kick:[['follow','Follow','Follow'],['sub','Abo','Subscription'],['gift','Geschenk','Gift'],['raid','Raid','Raid'],['join','Beitritt','Join']],tiktok:[['follow','Follow','Follow'],['like','Like','Like'],['gift','Geschenk','Gift'],['share','Teilen','Share'],['join','Beitritt','Join'],['popularity','Popularität','Popularity'],['top_liker','Top-Liker Leader','Top liker leader'],['top_gifter','Top-Gifter Leader','Top gifter leader']]};
const fallbackFonts=['Segoe UI','Arial','Arial Black','Bahnschrift','Calibri','Cambria','Candara','Comic Sans MS','Consolas','Constantia','Corbel','Courier New','Franklin Gothic Medium','Gabriola','Georgia','Impact','Lucida Console','Microsoft Sans Serif','Palatino Linotype','Segoe Print','Segoe Script','Tahoma','Times New Roman','Trebuchet MS','Verdana'];
let language=localStorage.getItem('w3brows3r-language')||((navigator.language||'de').toLowerCase().startsWith('de')?'de':'en');const L=(de,en)=>language==='en'?en:de;function applyLanguage(){document.documentElement.lang=language;document.querySelectorAll('button,b,label>span,p.muted,option').forEach(el=>{if(el.children.length)return;if(!el.dataset.de)el.dataset.de=el.textContent;el.textContent=language==='en'?(translations[el.dataset.de]||el.dataset.de):el.dataset.de});document.getElementById('language').value=language;if(selected){const e=current();eventOptions(e.platform||'twitch',e.event||'follow')}}document.getElementById('language').onchange=ev=>{language=ev.target.value;localStorage.setItem('w3brows3r-language',language);applyLanguage()};
const q=id=>document.getElementById(id),clone=v=>JSON.parse(JSON.stringify(v));let pages=[],page=null,selected=null,action=null,oldSlug='';const uid=()=>crypto.randomUUID().replaceAll('-','');
document.querySelector('[data-add="alert"]').insertAdjacentHTML('afterend','<button data-add="rectangle">+ Rechteck</button><button data-add="circle">+ Kreis</button>');
q('elementTitle').insertAdjacentHTML('afterend',`<label class="field"><span>${L('Ebene','Layer')}</span><input id="elZ" type="number" min="-9999" max="9999"></label><div class="type-text type-alert type-rectangle type-circle"><label class="field"><span>${L('Hintergrundfarbe','Background color')}</span><input id="elBgColor" type="color" value="#000000"></label><label class="field"><span>${L('Hintergrundtransparenz','Background transparency')}: <b id="elBgOpacityValue">100%</b></span><input id="elBgOpacity" type="range" min="0" max="100" value="100"></label><label class="field"><span>${L('Eckenradius (px)','Corner radius (px)')}</span><input id="elRadius" type="number" min="0" max="5000" value="0"></label></div><label class="field type-circle"><span>${L('Kreisform','Circle shape')}</span><select id="elShapeMode"><option value="circle">${L('Vollkreis','Perfect circle')}</option><option value="ellipse">${L('Ellipse','Ellipse')}</option></select></label>`);
q('elShapeMode').closest('label').insertAdjacentHTML('afterend',`<div class="type-rectangle"><label class="field"><input id="elGradientEnabled" type="checkbox"> ${L('Farbverlauf aktiv','Enable gradient')}</label><label class="field"><span>${L('Zweite Verlaufsfarbe','Second gradient color')}</span><input id="elGradientColor" type="color" value="#ffffff"></label><p class="muted">${L('Die beiden Punkte auf dem Rechteck mit der Maus verschieben: Richtung = Ausrichtung, Abstand = Verlaufslänge.','Drag the two points on the rectangle: direction = orientation, distance = gradient length.')}</p></div>`);
q('elEvent').closest('label').insertAdjacentHTML('afterend',`<label id="chatCommandField" class="field"><span>${L('Chatbefehl','Chat command')}</span><input id="elChatCommand" placeholder="!lurk"><small class="muted">${L('Leer lassen, um auf jede Chatnachricht zu reagieren.','Leave empty to react to every chat message.')}</small></label>`);
q('effectFields').insertAdjacentHTML('afterend',`<label id="effectSpeedField" class="field"><span>${L('Effektgeschwindigkeit (Sekunden)','Effect speed (seconds)')}</span><input id="elAnimationSpeed" type="number" min="0.05" max="30" step="0.05" value="0.45"></label>`);
q('elBgOpacity').oninput=()=>{q('elBgOpacityValue').textContent=q('elBgOpacity').value+'%'};
q('elBg').closest('label').style.display='none';
q('pageBg').closest('label').insertAdjacentHTML('afterend',`<label class="field"><span>${L('Seitenhintergrundfarbe','Page background color')}</span><input id="pageBgColor" type="color" value="#000000"></label><label class="field"><span>${L('Seitenhintergrundtransparenz','Page background transparency')}: <b id="pageBgOpacityValue">100%</b></span><input id="pageBgOpacity" type="range" min="0" max="100" value="100"></label>`);q('pageBg').closest('label').style.display='none';q('pageBgOpacity').oninput=()=>q('pageBgOpacityValue').textContent=q('pageBgOpacity').value+'%';
q('copy').insertAdjacentHTML('afterend',`<button id="closeEditor" type="button">${L('Schließen','Close')}</button>`);q('closeEditor').onclick=()=>{if(page)location.href='/w3brows3r/'+encodeURIComponent(page.slug)};
new MutationObserver(()=>q('layers').querySelectorAll('.layer').forEach(row=>{if(row.querySelector('[data-layer-test]'))return;const select=row.querySelector('[data-sel]');if(!select)return;const button=document.createElement('button');button.type='button';button.dataset.layerTest=select.dataset.sel;button.textContent='▶';button.title=L('Element testen','Test element');button.onclick=()=>{selected=button.dataset.layerTest;q('testElement').click()};row.insertBefore(button,row.querySelector('[data-up]'))})).observe(q('layers'),{childList:true});
document.addEventListener('click',ev=>{const type=ev.target?.dataset?.add;if(!['rectangle','circle'].includes(type))return;setTimeout(()=>{const e=current();if(e&&e.type===type){e.backgroundColor='#000000';e.backgroundOpacity=35;e.borderRadius=0;e.shapeMode=type==='circle'?'circle':'ellipse';e.name=L(type==='circle'?'Kreis':'Rechteck',type==='circle'?'Circle':'Rectangle');render()}},0)},true);
async function load(){const [d,catalog,gifts]=await Promise.all([fetch('/api/pages').then(r=>r.json()),fetch('/api/event-catalog',{cache:'no-store'}).then(r=>r.json()),fetch('/api/gift-catalog',{cache:'no-store'}).then(r=>r.json())]);for(const [platform,events] of Object.entries(catalog.platforms||{})){const known=new Set((eventCatalog[platform]||[]).map(row=>row[0]));for(const event of events||[])if(!known.has(event))(eventCatalog[platform]||=[]).push([event,event.replaceAll('_',' '),event.replaceAll('_',' ')])}q('elGiftSelect').innerHTML=`<option value="">${L('Alle Geschenke','All gifts')}</option>`+(gifts.gifts||[]).map(g=>`<option value="${encodeURIComponent(g.id||'')}|${encodeURIComponent(g.name||'')}">${g.name}${g.id?' · '+g.id:''}</option>`).join('');pages=d.pages||[];if(!page&&pages.length){const requested=__EDIT_SLUG__;selectPage(pages.some(p=>p.slug===requested)?requested:pages[0].slug)}renderPages();applyLanguage()}
function selectPage(slug){page=clone(pages.find(p=>p.slug===slug));oldSlug=page.slug;selected=null;fillPage();render()}
function fillPage(){const sound=page.sound||{};q('pageName').value=page.name;q('pageSlug').value=page.slug;q('pageW').value=page.width;q('pageH').value=page.height;q('pageBg').value=page.background;q('pageBgColor').value=page.backgroundColor||'#000000';q('pageBgOpacity').value=page.backgroundOpacity??100;q('pageBgOpacityValue').textContent=q('pageBgOpacity').value+'%';q('pageSoundEnabled').checked=sound.enabled===true;q('pageSoundSrc').value=sound.src||'';q('pageSoundVolume').value=sound.volume??80}
function syncPage(){if(!page)return;page.name=q('pageName').value;page.slug=q('pageSlug').value;page.width=+q('pageW').value||1920;page.height=+q('pageH').value||1080;page.backgroundColor=q('pageBgColor').value;page.backgroundOpacity=+q('pageBgOpacity').value||0;page.sound={enabled:q('pageSoundEnabled').checked,src:q('pageSoundSrc').value.trim(),volume:+q('pageSoundVolume').value||0}}
function renderPages(){q('pages').innerHTML=pages.map(p=>`<button class="${page&&p.slug===page.slug?'active':''}" data-page="${p.slug}">${p.name}<small class="muted"> /w3brows3r/${p.slug}</small></button>`).join('');q('pages').querySelectorAll('button').forEach(b=>b.onclick=()=>selectPage(b.dataset.page))}
function color(hex,transparency=0){const n=parseInt((hex||'#000000').slice(1),16),a=1-(Number(transparency)/100);return `rgba(${n>>16},${n>>8&255},${n&255},${Math.max(0,Math.min(1,a))})`}function rgba(e){return color(e.backgroundColor,e.backgroundOpacity??100)}function gradient(e){if(e.type!=='rectangle'||!e.gradientEnabled)return rgba(e);const dx=e.gradientEndX-e.gradientStartX,dy=e.gradientEndY-e.gradientStartY,angle=Math.atan2(dy,dx)*180/Math.PI+90,length=Math.min(100,Math.hypot(dx,dy)),edge=(100-length)/2;return `linear-gradient(${angle}deg in oklab,${rgba(e)} ${edge}%,${color(e.gradientColor,e.backgroundOpacity??100)} ${100-edge}%)`}function dimensions(e){const perfect=e.type==='circle'&&e.shapeMode==='circle',size=Math.min(e.w,e.h);return perfect?[size,size]:[e.w,e.h]}function style(e){const [w,h]=dimensions(e),round=e.type==='circle'?'50%':Math.max(0,Number(e.borderRadius||0))+'px';return `left:${e.x}px;top:${e.y}px;width:${w}px;height:${h}px;z-index:${e.z};font:${e.fontSize}px ${e.font};color:${e.color};background:${['text','alert','rectangle','circle'].includes(e.type)?gradient(e):e.background};border-radius:${round};justify-content:${e.align==='center'?'center':e.align==='right'?'flex-end':'flex-start'} `}
function content(e){if(e.type==='image')return `<img src="${e.src||''}">`;if(e.type==='video')return `<video src="${e.src||''}" muted ${e.visibility==='static'?'loop autoplay':''}></video>`;if(e.type==='rectangle'||e.type==='circle')return '';return `<span>${(e.text||e.name).replaceAll('<','&lt;')}</span>`}
function gradientTools(e){if(e.type!=='rectangle'||!e.gradientEnabled||selected!==e.id)return '';const dx=e.gradientEndX-e.gradientStartX,dy=e.gradientEndY-e.gradientStartY,len=Math.hypot(dx,dy),angle=Math.atan2(dy,dx)*180/Math.PI;return `<i class="gradient-line" style="left:${e.gradientStartX}%;top:${e.gradientStartY}%;width:${len}%;transform:rotate(${angle}deg)"></i><i class="gradient-handle" data-gradient="start" style="left:${e.gradientStartX}%;top:${e.gradientStartY}%;background:${e.backgroundColor||'#000000'}"></i><i class="gradient-handle" data-gradient="end" style="left:${e.gradientEndX}%;top:${e.gradientEndY}%;background:${e.gradientColor||'#ffffff'}"></i>`}function render(){if(!page)return;q('stage').style.cssText=`width:${page.width}px;height:${page.height}px;background:${color(page.backgroundColor,page.backgroundOpacity??100)}`;q('stage').innerHTML=page.elements.sort((a,b)=>a.z-b.z).map(e=>`<div class="el ${selected===e.id?'selected':''}" data-id="${e.id}" style="${style(e)}">${content(e)}${gradientTools(e)}<i class="resize"></i></div>`).join('');wire();renderLayers();if(selected)fillElement();q('elementFields').classList.toggle('hidden',!selected)}
function wire(){q('stage').querySelectorAll('.el').forEach(el=>{el.onpointerdown=ev=>{ev.preventDefault();selected=el.dataset.id;q('stage').querySelectorAll('.el').forEach(n=>n.classList.toggle('selected',n===el));const e=current(),resize=ev.target.classList.contains('resize'),gradientPoint=ev.target.dataset.gradient;action={resize,gradientPoint,x:ev.clientX,y:ev.clientY,start:{x:e.x,y:e.y,w:e.w,h:e.h}};el.setPointerCapture(ev.pointerId);fillElement();renderLayers();q('elementFields').classList.remove('hidden')};el.onpointermove=ev=>{if(!action||selected!==el.dataset.id)return;const e=current(),dx=ev.clientX-action.x,dy=ev.clientY-action.y;if(action.gradientPoint){const rect=el.getBoundingClientRect(),prefix='gradient'+(action.gradientPoint==='start'?'Start':'End');e[prefix+'X']=Math.max(0,Math.min(100,((ev.clientX-rect.left)/rect.width)*100));e[prefix+'Y']=Math.max(0,Math.min(100,((ev.clientY-rect.top)/rect.height)*100));el.style.background=gradient(e);const handle=el.querySelector(`[data-gradient="${action.gradientPoint}"]`),line=el.querySelector('.gradient-line'),gx=e.gradientEndX-e.gradientStartX,gy=e.gradientEndY-e.gradientStartY;handle.style.left=e[prefix+'X']+'%';handle.style.top=e[prefix+'Y']+'%';line.style.left=e.gradientStartX+'%';line.style.top=e.gradientStartY+'%';line.style.width=Math.hypot(gx,gy)+'%';line.style.transform=`rotate(${Math.atan2(gy,gx)*180/Math.PI}deg)`;return}if(action.resize){if(e.type==='circle'&&e.shapeMode==='circle'){const size=Math.max(20,Math.max(action.start.w+dx,action.start.h+dy));e.w=size;e.h=size}else{e.w=Math.max(20,action.start.w+dx);e.h=Math.max(20,action.start.h+dy)}}else{e.x=Math.max(0,action.start.x+dx);e.y=Math.max(0,action.start.y+dy)}el.style.left=e.x+'px';el.style.top=e.y+'px';el.style.width=e.w+'px';el.style.height=e.h+'px';q('elX').value=Math.round(e.x);q('elY').value=Math.round(e.y);q('elW').value=Math.round(e.w);q('elH').value=Math.round(e.h)};el.onpointerup=()=>action=null})}
function current(){return page.elements.find(e=>e.id===selected)}function renderLayers(){q('layers').innerHTML=[...page.elements].sort((a,b)=>b.z-a.z).map(e=>`<div class="layer"><button data-sel="${e.id}">◉</button><span>${e.name}</span><button data-up="${e.id}">↑</button><button data-down="${e.id}">↓</button></div>`).join('');q('layers').querySelectorAll('[data-sel]').forEach(b=>b.onclick=()=>{selected=b.dataset.sel;render()});q('layers').querySelectorAll('[data-up]').forEach(b=>b.onclick=()=>{currentBy(b.dataset.up).z++;render()});q('layers').querySelectorAll('[data-down]').forEach(b=>b.onclick=()=>{currentBy(b.dataset.down).z--;render()})}function currentBy(id){return page.elements.find(e=>e.id===id)}
function eventOptions(platform,value){q('elEvent').innerHTML=(eventCatalog[platform]||[]).map(([v,de,en])=>`<option value="${v}">${L(de,en)}</option>`).join('');q('elEvent').value=value;if(!q('elEvent').value)q('elEvent').selectedIndex=0}
function typeFields(type){const selector=['text','alert','image','video','rectangle','circle'].map(name=>'.type-'+name).join(',');q('elementFields').querySelectorAll(selector).forEach(el=>el.classList.toggle('type-hidden',!el.classList.contains('type-'+type)))}
async function loadFonts(scan=false){const selected=q('elFont').value;let names=[...fallbackFonts];if(scan&&'queryLocalFonts' in window)try{const fonts=await window.queryLocalFonts();names.push(...fonts.map(f=>f.family))}catch(e){q('status').textContent=L('Zugriff auf Systemschriften wurde nicht erlaubt.','Access to system fonts was not allowed.')}names=[...new Set(names.filter(Boolean))].sort((a,b)=>a.localeCompare(b));q('elFont').innerHTML=names.map(name=>`<option value="${name.replaceAll('"','&quot;')}">${name}</option>`).join('');if(selected)q('elFont').value=selected}
function conditionalFields(e){const eventMode=e.visibility==='event';q('elPlatform').closest('label').classList.toggle('type-hidden',!eventMode);q('elEvent').closest('label').classList.toggle('type-hidden',!eventMode);q('chatCommandField').classList.toggle('type-hidden',!(eventMode&&e.event==='chat_command'));q('scheduleFields').classList.toggle('type-hidden',e.visibility!=='timed');q('durationField').classList.toggle('type-hidden',e.visibility==='static');q('effectFields').classList.toggle('type-hidden',e.visibility==='static');q('effectSpeedField').classList.toggle('type-hidden',e.visibility==='static');q('giftFields').classList.toggle('type-hidden',!(eventMode&&e.platform==='tiktok'&&e.event==='gift'))}
function fillElement(){const e=current();typeFields(e.type);q('elementTitle').textContent=`Element: ${e.type}`;for(const [id,key] of [['elName','name'],['elX','x'],['elY','y'],['elW','w'],['elH','h'],['elZ','z'],['elText','text'],['elSrc','src'],['elFont','font'],['elSize','fontSize'],['elAlign','align'],['elWeight','fontWeight'],['elColor','color'],['elBg','background'],['elBgColor','backgroundColor'],['elBgOpacity','backgroundOpacity'],['elRadius','borderRadius'],['elShapeMode','shapeMode'],['elGradientColor','gradientColor'],['elChatCommand','chatCommand'],['elVisibility','visibility'],['elDuration','duration'],['elDelay','delay'],['elInterval','interval'],['elGiftId','giftId'],['elMinGiftCount','minGiftCount'],['elMinGiftValue','minGiftValue'],['elIn','inEffect'],['elOut','outEffect']])q(id).value=e[key]??'';q('elGradientEnabled').checked=e.gradientEnabled===true;q('elBgColor').value=e.backgroundColor||'#000000';q('elGradientColor').value=e.gradientColor||'#ffffff';q('elBgOpacity').value=e.backgroundOpacity??100;q('elBgOpacityValue').textContent=q('elBgOpacity').value+'%';q('elShapeMode').value=e.shapeMode||(e.type==='circle'?'circle':'ellipse');q('elGiftSelect').value=encodeURIComponent(e.giftId||'')+'|'+encodeURIComponent(e.giftName||'');if(!q('elGiftSelect').value)q('elGiftSelect').value='';q('elPlatform').value=e.platform||'twitch';eventOptions(q('elPlatform').value,e.event||'follow');conditionalFields(e)}
function syncElement(){if(!selected)return;const e=current();for(const [id,key] of [['elName','name'],['elText','text'],['elSrc','src'],['elFont','font'],['elAlign','align'],['elWeight','fontWeight'],['elColor','color'],['elBg','background'],['elBgColor','backgroundColor'],['elShapeMode','shapeMode'],['elGradientColor','gradientColor'],['elChatCommand','chatCommand'],['elVisibility','visibility'],['elGiftId','giftId'],['elIn','inEffect'],['elOut','outEffect']])e[key]=q(id).value;e.gradientEnabled=q('elGradientEnabled').checked;for(const [id,key] of [['elX','x'],['elY','y'],['elW','w'],['elH','h'],['elZ','z'],['elSize','fontSize'],['elBgOpacity','backgroundOpacity'],['elRadius','borderRadius'],['elDuration','duration'],['elDelay','delay'],['elInterval','interval'],['elMinGiftCount','minGiftCount'],['elMinGiftValue','minGiftValue']])e[key]=+q(id).value||0;if(e.type==='circle'&&e.shapeMode==='circle'){const size=Math.min(e.w,e.h);e.w=size;e.h=size}q('elBgOpacityValue').textContent=e.backgroundOpacity+'%';const gift=q('elGiftSelect').value.split('|');e.giftId=decodeURIComponent(gift[0]||'');e.giftName=decodeURIComponent(gift[1]||'');e.platform=q('elPlatform').value;e.event=q('elEvent').value;conditionalFields(e);render()}
function updateGradientPreview(){const e=current(),el=e&&q('stage').querySelector(`[data-id="${e.id}"]`);if(!e||!el)return;el.style.background=gradient(e);const start=el.querySelector('[data-gradient="start"]'),end=el.querySelector('[data-gradient="end"]');if(start)start.style.background=e.backgroundColor||'#000000';if(end)end.style.background=e.gradientColor||'#ffffff'}q('elGradientEnabled').onchange=ev=>{ev.stopPropagation();const e=current();if(!e)return;e.gradientEnabled=ev.target.checked;render()};q('elGradientColor').oninput=ev=>{ev.stopPropagation();const e=current();if(!e)return;e.gradientColor=ev.target.value;updateGradientPreview()};q('elBgColor').oninput=ev=>{ev.stopPropagation();const e=current();if(!e)return;e.backgroundColor=ev.target.value;updateGradientPreview()};q('elBgOpacity').oninput=ev=>{ev.stopPropagation();const e=current();if(!e)return;e.backgroundOpacity=+ev.target.value;q('elBgOpacityValue').textContent=e.backgroundOpacity+'%';updateGradientPreview()};q('pageFields').oninput=()=>{syncPage();render()};q('elementFields').oninput=ev=>{if(['elGradientEnabled','elGradientColor','elBgColor','elBgOpacity'].includes(ev.target.id))return;syncElement()};q('elPlatform').onchange=()=>{const e=current();e.platform=q('elPlatform').value;eventOptions(e.platform,'');e.event=q('elEvent').value;conditionalFields(e);render()};q('elEvent').onchange=()=>{const e=current();e.event=q('elEvent').value;conditionalFields(e);render()};q('newPage').onclick=()=>{const n=prompt(L('Name der neuen Seite','Name of the new page'),L('Neue Seite','New page'));if(!n)return;const slug=n.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'')||'seite';page={slug,name:n,width:1920,height:1080,backgroundColor:'#000000',backgroundOpacity:100,elements:[]};oldSlug=slug;pages.push(clone(page));fillPage();renderPages();render()};document.querySelectorAll('[data-add]').forEach(b=>b.onclick=()=>{const type=b.dataset.add,e={id:uid(),type,name:type==='alert'?L('Plattform-Alert','Platform alert'):type,x:100,y:100,w:type==='circle'?300:500,h:type==='text'?100:300,z:page.elements.length+1,text:type==='alert'?'{user}: {text}':L('Neues Element','New element'),src:'',font:'Segoe UI',fontSize:40,color:'#ffffff',background:'rgba(0,0,0,0)',backgroundColor:'#000000',backgroundOpacity:100,borderRadius:0,shapeMode:type==='circle'?'circle':'ellipse',gradientEnabled:false,gradientColor:'#ffffff',gradientStartX:10,gradientStartY:50,gradientEndX:90,gradientEndY:50,align:'left',visibility:type==='alert'?'event':'static',duration:6,delay:0,interval:600,inEffect:'fade',outEffect:'fade',platform:'twitch',event:'follow',giftName:'',giftId:'',minGiftCount:1,minGiftValue:0};page.elements.push(e);selected=e.id;render()});
q('deleteEl').onclick=()=>{if(confirm(L('Element wirklich löschen?','Really delete this element?'))){page.elements=page.elements.filter(e=>e.id!==selected);selected=null;render()}};q('deletePage').onclick=async()=>{if(!page||!confirm(L(`Seite „${page.name}“ wirklich löschen?`,`Really delete page “${page.name}”?`)))return;await fetch('/api/page/'+encodeURIComponent(oldSlug)+'/delete',{method:'POST'});page=null;pages=[];await load()};q('save').onclick=async()=>{syncPage();const d=await fetch('/api/page',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({oldSlug,page})}).then(r=>r.json());if(!d.ok)throw Error(d.error);page=d.page;oldSlug=page.slug;await load();q('status').textContent=L('Gespeichert ✓','Saved ✓');setTimeout(()=>q('status').textContent='',1500)};const url=()=>location.origin+'/w3brows3r/'+page.slug;q('open').onclick=()=>window.open(url(),'_blank');q('copy').onclick=async()=>{await navigator.clipboard.writeText(url());q('status').textContent=L('URL kopiert ✓','URL copied ✓')};q('testElement').onclick=async()=>{if(!selected){q('status').textContent=L('Bitte zuerst ein Element auswählen.','Select an element first.');return}syncPage();const d=await fetch('/api/page',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({oldSlug,page})}).then(r=>r.json());if(!d.ok){q('status').textContent=d.error||'Error';return}page=d.page;oldSlug=page.slug;window.open(url()+'?test='+encodeURIComponent(selected),'_blank')};q('fontScan').onclick=()=>loadFonts(true).then(()=>{if(selected)fillElement()});q('pageSoundFile').onchange=async()=>{const f=q('pageSoundFile').files[0];if(!f)return;const d=await fetch('/api/upload?filename='+encodeURIComponent(f.name),{method:'POST',body:f}).then(r=>r.json());if(d.ok){q('pageSoundSrc').value=d.url;syncPage()}};q('elFile').onchange=async()=>{const f=q('elFile').files[0];if(!f)return;const d=await fetch('/api/upload?filename='+encodeURIComponent(f.name),{method:'POST',body:f}).then(r=>r.json());if(d.ok){q('elSrc').value=d.url;syncElement()}};loadFonts().then(load);
</script></body></html>'''


PAGE_HTML = r'''<!doctype html><html><head><meta charset="utf-8"><style>*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;overflow:hidden;background:transparent}.stage{position:absolute;left:0;top:0;transform-origin:top left}.el{position:absolute;overflow:hidden;display:flex;align-items:center;opacity:1;visibility:visible}.el img,.el video{width:100%;height:100%;object-fit:contain}.hidden{opacity:0;visibility:hidden;pointer-events:none}.animate{transition:opacity .45s ease,transform .45s ease,visibility .45s}.slide-left.hidden{transform:translateX(-110%)}.slide-right.hidden{transform:translateX(110%)}.slide-up.hidden{transform:translateY(-110%)}.slide-down.hidden{transform:translateY(110%)}.zoom.hidden{transform:scale(.4)}.edit{position:fixed;right:12px;top:12px;z-index:99999;padding:9px 13px;border-radius:8px;background:#00bcd4;color:#061014;font:800 14px Segoe UI;text-decoration:none;opacity:0;transition:opacity .2s}body:hover .edit{opacity:.92}</style></head><body><div id="stage" class="stage"></div><a id="edit" class="edit">✎ Bearbeiten</a><script>
const slug=__SLUG__,stage=document.getElementById('stage'),edit=document.getElementById('edit');edit.href='/w3brows3r/'+encodeURIComponent(slug)+'?edit=1';edit.textContent=(localStorage.getItem('w3brows3r-language')==='en'?'✎ Edit':'✎ Bearbeiten');let page=null,last=0,timers={},schedules=[],pageAudio=null;const esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));function color(hex,transparency=0){const n=parseInt((hex||'#000000').slice(1),16),a=1-Number(transparency)/100;return `rgba(${n>>16},${n>>8&255},${n&255},${Math.max(0,Math.min(1,a))})`}function rgba(e){return color(e.backgroundColor,e.backgroundOpacity??100)}function gradient(e){if(e.type!=='rectangle'||!e.gradientEnabled)return rgba(e);const dx=e.gradientEndX-e.gradientStartX,dy=e.gradientEndY-e.gradientStartY,angle=Math.atan2(dy,dx)*180/Math.PI+90,length=Math.min(100,Math.hypot(dx,dy)),edge=(100-length)/2;return `linear-gradient(${angle}deg in oklab,${rgba(e)} ${edge}%,${color(e.gradientColor,e.backgroundOpacity??100)} ${100-edge}%)`}function style(e){const perfect=e.type==='circle'&&e.shapeMode==='circle',size=Math.min(e.w,e.h),w=perfect?size:e.w,h=perfect?size:e.h,round=e.type==='circle'?'50%':Math.max(0,Number(e.borderRadius||0))+'px';return `left:${e.x}px;top:${e.y}px;width:${w}px;height:${h}px;z-index:${e.z};font:${e.fontSize}px ${e.font};color:${e.color};background:${['text','alert','rectangle','circle'].includes(e.type)?gradient(e):'transparent'};border-radius:${round};justify-content:${e.align==='center'?'center':e.align==='right'?'flex-end':'flex-start'}`};function base(e){if(e.type==='image')return `<img src="${e.src||''}">`;if(e.type==='video')return `<video src="${e.src||''}" muted playsinline></video>`;return `<span>${esc(e.text||e.name)}</span>`}function render(){const sx=innerWidth/page.width,sy=innerHeight/page.height;stage.style.cssText=`width:${page.width}px;height:${page.height}px;background:${color(page.backgroundColor,page.backgroundOpacity??100)};transform:scale(${Math.min(sx,sy)})`;stage.innerHTML=page.elements.map(e=>`<div id="e-${e.id}" class="el animate ${e.visibility==='event'||e.visibility==='timed'?'hidden':''} ${e.inEffect||'fade'}" style="${style(e)}">${base(e)}</div>`).join('');page.elements.forEach(e=>{const video=document.querySelector('#e-'+CSS.escape(e.id)+' video');if(!video)return;video.loop=e.visibility==='static';if(e.visibility==='static')video.play().catch(()=>{});else{video.pause();video.currentTime=0}})}function text(e,d){return (e.text||'{user}: {text}').replaceAll('{user}',d.user||'').replaceAll('{text}',d.text||'').replaceAll('{platform}',d.platform||'').replaceAll('{event}',d.event_type||'').replaceAll('{amount}',d.amount??'').replaceAll('{gift_name}',d.gift_name||'').replaceAll('{gift_count}',d.gift_count??'').replaceAll('{gift_value}',d.gift_value??'')}function playPageSound(){const s=page.sound||{};if(!s.enabled||!s.src)return;if(!pageAudio||pageAudio.src!==new URL(s.src,location.href).href)pageAudio=new Audio(s.src);pageAudio.volume=Math.max(0,Math.min(1,Number(s.volume??80)/100));pageAudio.currentTime=0;pageAudio.play().catch(()=>{})}function hide(e){const el=document.getElementById('e-'+e.id);if(!el)return;el.className=`el animate hidden ${e.outEffect||'fade'}`;const video=el.querySelector('video');if(video){video.pause();video.currentTime=0}}function show(e,d={}){const el=document.getElementById('e-'+e.id);if(!el)return;if(e.type==='alert'){el.innerHTML=(d.gift_image_url?`<img src="${d.gift_image_url}" style="width:auto;max-width:35%;height:100%;object-fit:contain;margin-right:18px">`:'')+`<span>${esc(text(e,d))}</span>`}else if(e.type==='text')el.innerHTML=`<span>${esc(text(e,d))}</span>`;const video=el.querySelector('video');if(video){video.loop=false;video.currentTime=0;video.play().catch(()=>{})}playPageSound();el.className=`el animate hidden ${e.inEffect||'fade'}`;requestAnimationFrame(()=>requestAnimationFrame(()=>el.classList.remove('hidden')));clearTimeout(timers[e.id]);timers[e.id]=setTimeout(()=>hide(e),Math.max(.1,e.duration||6)*1000)}function matches(e,d){const platform=e.platform||((e.platforms||[])[0]),event=e.event||((e.events||[])[0]),chatEvents=['chat','chat_no_alert','message'];if(platform!=='all'&&platform!==d.platform)return false;if(event==='chat_command'){if(!chatEvents.includes(d.event_type))return false;const command=String(e.chatCommand||'').trim().toLowerCase(),message=String(d.text||'').trim().toLowerCase();return !command||message===command||message.startsWith(command+' ')}if(!(event==='*'||event===d.event_type))return false;if(d.platform==='tiktok'&&event==='gift'){if(e.giftName&&e.giftName.toLowerCase()!==String(d.gift_name||'').toLowerCase())return false;if(e.giftId&&e.giftId!==String(d.gift_id||''))return false;if(Number(d.gift_count||0)<Number(e.minGiftCount||1))return false;if(Number(d.gift_value||0)<Number(e.minGiftValue||0))return false}return true}function schedule(){schedules.forEach(id=>{clearTimeout(id);clearInterval(id)});schedules=[];page.elements.filter(e=>e.visibility==='timed').forEach(e=>{const run=()=>show(e);const delay=Math.max(0,Number(e.delay||0))*1000,interval=Math.max(1,Number(e.interval||600))*1000,firstRun=delay||interval;schedules.push(setTimeout(()=>{run();schedules.push(setInterval(run,interval))},firstRun))})}async function poll(){try{const d=await fetch('/api/events/'+slug+'?since='+last,{cache:'no-store'}).then(r=>r.json());for(const ev of d.events||[]){last=Math.max(last,ev.serial);page.elements.filter(e=>e.visibility==='event'&&matches(e,ev)).forEach(e=>setTimeout(()=>show(e,ev),Math.max(0,Number(e.delay||0))*1000))}}catch(e){}setTimeout(poll,250)}async function init(){const d=await fetch('/api/page/'+slug,{cache:'no-store'}).then(r=>r.json());page=d.page;render();schedule();addEventListener('resize',()=>{render();schedule()});poll()}init();
</script></body></html>'''

MENU_HTML = MENU_HTML.replace("w3brows3r", "w3bbrows3r")
EDITOR_HTML = EDITOR_HTML.replace("w3brows3r", "w3bbrows3r")
EDITOR_HTML = EDITOR_HTML.replace("['chat_command','Chatbefehl','Chat command']", "['command_executed','Vorhandener Chatbefehl ausgeführt','Existing chat command executed']")
EDITOR_HTML = EDITOR_HTML.replace("e.event==='chat_command'", "e.event==='command_executed'")
EDITOR_HTML = EDITOR_HTML.replace("<input id=\"elChatCommand\" placeholder=\"!lurk\">", "<select id=\"elChatCommand\"><option value=\"\">Alle ausgeführten Befehle / All executed commands</option></select><small id=\"chatCommandInfo\" class=\"muted\"></small>")
EDITOR_HTML = EDITOR_HTML.replace("for(const [platform,events] of Object.entries(catalog.platforms||{}))", "window.currentCommandCatalog=catalog.commands||[];const commandSelect=q('elChatCommand');commandSelect.innerHTML=`<option value=\"\">${L('Alle ausgeführten Befehle','All executed commands')}</option>`;for(const c of window.currentCommandCatalog){const option=document.createElement('option');option.value=c.trigger;option.textContent=`${c.trigger} · ${c.name} · ${(c.platforms||[]).join(', ')}${c.enabled?'':` · ${L('inaktiv','inactive')}`}`;commandSelect.append(option)}for(const [platform,events] of Object.entries(catalog.platforms||{}))")
EDITOR_HTML = EDITOR_HTML.replace("q('elEvent').onchange=()=>", "q('elChatCommand').onchange=()=>{const command=(window.currentCommandCatalog||[]).find(c=>c.trigger===q('elChatCommand').value);q('chatCommandInfo').textContent=command?`${command.name} · ${(command.platforms||[]).join(', ')}${command.enabled?'':` · ${L('inaktiv','inactive')}`}`:'';syncElement()};q('elEvent').onchange=()=>")
EDITOR_HTML = EDITOR_HTML.replace("eventOptions(q('elPlatform').value,e.event||'follow');conditionalFields(e)", "if(e.event==='chat_command')e.event='command_executed';eventOptions(q('elPlatform').value,e.event||'follow');e.event=q('elEvent').value;conditionalFields(e)")
EDITOR_HTML = EDITOR_HTML.replace("Leave empty to react to every chat message.')}</small></label>", "Leave empty to react to every chat message.')}</small></label><label id=\"automationRuleField\" class=\"field\"><span>${L('Vorhandener Eintrag','Existing entry')}</span><select id=\"elRuleId\"></select></label>")
EDITOR_HTML = EDITOR_HTML.replace("window.currentCommandCatalog=catalog.commands||[];", "window.currentAutomationRules=catalog.rules||[];window.currentCommandCatalog=catalog.commands||[];")
EDITOR_HTML = EDITOR_HTML.replace("function eventOptions(platform,value)", "function updateAutomationRuleOptions(e){const select=q('elRuleId'),current=e.ruleId||'';const rows=(window.currentAutomationRules||[]).filter(r=>r.platform===e.platform&&r.event===e.event);select.innerHTML=`<option value=\"\">${L('Alle passenden Einträge','All matching entries')}</option>`;for(const r of rows){const option=document.createElement('option');option.value=r.id;option.textContent=`${r.name}${r.user?' · '+r.user:''}${r.threshold?' · '+r.threshold+' Likes':''}${r.target?' · '+String(r.target).toUpperCase():''}`;select.append(option)}select.value=current}function eventOptions(platform,value)")
EDITOR_HTML = EDITOR_HTML.replace("q('chatCommandField').classList.toggle('type-hidden',!(eventMode&&e.event==='command_executed'));", "q('chatCommandField').classList.toggle('type-hidden',!(eventMode&&e.event==='command_executed'));const ruleEvent=['like_threshold','global_like_threshold'].includes(e.event);q('automationRuleField').classList.toggle('type-hidden',!(eventMode&&ruleEvent));if(eventMode&&ruleEvent)updateAutomationRuleOptions(e);")
EDITOR_HTML = EDITOR_HTML.replace("['elChatCommand','chatCommand']", "['elChatCommand','chatCommand'],['elRuleId','ruleId']")
EDITOR_HTML = EDITOR_HTML.replace("['like','Like','Like']", "['like','Like','Like'],['like_threshold','Vorhandene persönliche Like-Schwelle','Existing personal like threshold'],['global_like_threshold','Vorhandene globale Like-Schwelle','Existing global like threshold']")
EDITOR_HTML = EDITOR_HTML.replace("${g.name}${g.id?' · '+g.id:''}</option>", "${g.name}${g.id?' · ID '+g.id:''}</option>")
EDITOR_HTML = EDITOR_HTML.replace("q('elGiftSelect').innerHTML=", "window.giftCatalog=gifts.gifts||[];q('elGiftSelect').innerHTML=")
EDITOR_HTML = EDITOR_HTML.replace("function eventOptions(platform,value)", "function updateGiftPreview(){const parts=q('elGiftSelect').value.split('|'),id=decodeURIComponent(parts[0]||''),name=decodeURIComponent(parts[1]||''),gift=(window.giftCatalog||[]).find(g=>String(g.id||'')===id&&String(g.name||'')===name),box=q('giftPreview');box.style.display=gift?'flex':'none';if(gift){q('giftPreviewText').textContent=`${gift.name}${gift.id?' · ID '+gift.id:''}`;q('giftPreviewImage').src=gift.image||'';q('giftPreviewImage').style.display=gift.image?'block':'none'}}q('elGiftSelect').onchange=()=>{updateGiftPreview();syncElement()};function eventOptions(platform,value)")
EDITOR_HTML = EDITOR_HTML.replace("conditionalFields(e)}\nfunction syncElement", "conditionalFields(e);updateGiftPreview()}\nfunction syncElement")
EDITOR_HTML = EDITOR_HTML.replace("</div></div><p class=\"muted type-alert\">Variablen:", "</div><div id=\"giftPreview\" class=\"field\" style=\"display:none;align-items:center;gap:10px;padding:9px;background:#202331;border-radius:8px\"><img id=\"giftPreviewImage\" style=\"width:56px;height:56px;object-fit:contain\"><span id=\"giftPreviewText\"></span></div></div><p class=\"muted type-alert\">Variablen:")
EDITOR_HTML = EDITOR_HTML.replace("q('elShapeMode').closest('label').insertAdjacentHTML", "q('elText').closest('label').insertAdjacentHTML('afterend',`<label class=\"field type-text type-alert\"><span>${L('Wert einfügen','Insert value')}</span><select id=\"elValueInsert\"><option value=\"\">${L('Wert auswählen …','Choose value …')}</option><option value=\"{user}\">{user} – ${L('Benutzername','Username')}</option><option value=\"{text}\">{text} – ${L('Nachricht','Message')}</option><option value=\"{platform}\">{platform} – ${L('Plattform','Platform')}</option><option value=\"{event}\">{event} – ${L('Ereignis','Event')}</option><option value=\"{title}\">{title} – ${L('Titel','Title')}</option><option value=\"{amount}\">{amount} – ${L('Betrag/Wert','Amount/value')}</option><option value=\"{gift_name}\">{gift_name} – ${L('Geschenkname','Gift name')}</option><option value=\"{gift_id}\">{gift_id} – ${L('Geschenk-ID','Gift ID')}</option><option value=\"{gift_count}\">{gift_count} – ${L('Geschenkanzahl','Gift count')}</option><option value=\"{gift_unit_value}\">{gift_unit_value} – ${L('Einzelwert','Unit value')}</option><option value=\"{gift_value}\">{gift_value} – ${L('Gesamtwert','Total value')}</option><option value=\"{color}\">{color} – ${L('Benutzerfarbe','User color')}</option></select></label>`);q('elValueInsert').onchange=()=>{const value=q('elValueInsert').value;if(!value)return;const input=q('elText'),start=input.selectionStart??input.value.length,end=input.selectionEnd??start;input.value=input.value.slice(0,start)+value+input.value.slice(end);input.selectionStart=input.selectionEnd=start+value.length;q('elValueInsert').value='';input.dispatchEvent(new Event('input',{bubbles:true}));input.focus()};q('elShapeMode').closest('label').insertAdjacentHTML")
EDITOR_HTML = EDITOR_HTML.replace("justify-content:${e.align==='center'?'center':e.align==='right'?'flex-end':'flex-start'} ", "justify-content:flex-start;text-align:${e.align||'left'} ")
EDITOR_HTML = EDITOR_HTML.replace(".el img,.el video{width:100%;height:100%;object-fit:contain}", ".el img,.el video{width:100%;height:100%;object-fit:contain}.el>span{display:block;width:100%;text-align:inherit}")
EDITOR_HTML = EDITOR_HTML.replace(".canvasWrap{overflow:auto;padding:25px;", ".canvasWrap{overflow:hidden;padding:25px;display:flex;align-items:center;justify-content:center;")
EDITOR_HTML = EDITOR_HTML.replace("let pages=[],page=null,selected=null,action=null,oldSlug='';", "let pages=[],page=null,selected=null,action=null,oldSlug='',editorScale=1;")
EDITOR_HTML = EDITOR_HTML.replace("q('stage').style.cssText=`width:${page.width}px;height:${page.height}px;background:${color(page.backgroundColor,page.backgroundOpacity??100)}`;", "const wrap=q('stage').parentElement;editorScale=Math.max(.05,Math.min((wrap.clientWidth-50)/page.width,(wrap.clientHeight-50)/page.height));q('stage').style.cssText=`width:${page.width}px;height:${page.height}px;background:${color(page.backgroundColor,page.backgroundOpacity??100)};zoom:${editorScale}`;")
EDITOR_HTML = EDITOR_HTML.replace("dx=ev.clientX-action.x,dy=ev.clientY-action.y", "dx=(ev.clientX-action.x)/editorScale,dy=(ev.clientY-action.y)/editorScale")
EDITOR_HTML = EDITOR_HTML.replace("loadFonts().then(load);", "const fillElementBase=fillElement;fillElement=()=>{fillElementBase();const e=current();if(e)q('elAnimationSpeed').value=e.animationSpeed??.45};q('elAnimationSpeed').oninput=()=>{const e=current();if(e)e.animationSpeed=Math.max(.05,+q('elAnimationSpeed').value||.45)};loadFonts().then(load);")
EDITOR_HTML = EDITOR_HTML.replace("loadFonts().then(load);", "addEventListener('resize',()=>render());loadFonts().then(load);")
PAGE_HTML = PAGE_HTML.replace("w3brows3r", "w3bbrows3r")
PAGE_HTML = PAGE_HTML.replace("event==='chat_command'", "event==='command_executed'")
PAGE_HTML = PAGE_HTML.replace("if(platform!=='all'&&platform!==d.platform)return false;if(event===", "if(platform!=='all'&&platform!==d.platform)return false;if(e.ruleId&&e.ruleId!==String(d.rule_id||''))return false;if(event===")
PAGE_HTML = PAGE_HTML.replace("if(!chatEvents.includes(d.event_type))return false;const command=String(e.chatCommand||'').trim().toLowerCase(),message=String(d.text||'').trim().toLowerCase();return !command||message===command||message.startsWith(command+' ')", "if(d.event_type!=='command_executed')return false;const command=String(e.chatCommand||'').trim().toLowerCase();return !command||String(d.command||'').trim().toLowerCase()===command")
EDITOR_HTML = EDITOR_HTML.replace("<option value=\"{color}\">", "<option value=\"{command}\">{command} – Ausgeführter Befehl</option><option value=\"{command_name}\">{command_name} – Befehlsname</option><option value=\"{args}\">{args} – Befehlsargumente</option><option value=\"{color}\">")
PAGE_HTML = PAGE_HTML.replace(".replaceAll('{color}',d.color||'')", ".replaceAll('{color}',d.color||'').replaceAll('{command}',d.command||'').replaceAll('{command_name}',d.command_name||'').replaceAll('{args}',d.args||'')")
PAGE_HTML = PAGE_HTML.replace("justify-content:${e.align==='center'?'center':e.align==='right'?'flex-end':'flex-start'}", "justify-content:flex-start;text-align:${e.align||'left'}")
PAGE_HTML = PAGE_HTML.replace(".el img,.el video{width:100%;height:100%;object-fit:contain}", ".el img,.el video{width:100%;height:100%;object-fit:contain}.el>span{display:block;width:100%;text-align:inherit}")
PAGE_HTML = PAGE_HTML.replace(".replaceAll('{gift_value}',d.gift_value??'')", ".replaceAll('{gift_value}',d.gift_value??'').replaceAll('{title}',d.title||'').replaceAll('{gift_id}',d.gift_id||'').replaceAll('{gift_unit_value}',d.gift_unit_value??'').replaceAll('{color}',d.color||'')")
EDITOR_HTML = EDITOR_HTML.replace("<option value=\"{color}\">", "<option value=\"{total}\">{total} – Aktueller vorhandener Zählerstand</option><option value=\"{threshold}\">{threshold} – Eingestelltes Intervall</option><option value=\"{reached_at}\">{reached_at} – Ausgelöste Stufe</option><option value=\"{value}\">{value} – Werttyp</option><option value=\"{source_plugin}\">{source_plugin} – Quell-Plugin</option><option value=\"{color}\">")
PAGE_HTML = PAGE_HTML.replace(".replaceAll('{color}',d.color||'')", ".replaceAll('{color}',d.color||'').replaceAll('{total}',d.total??d.amount??'').replaceAll('{threshold}',d.threshold??'').replaceAll('{reached_at}',d.reached_at??d.amount??'').replaceAll('{value}',d.value||'').replaceAll('{source_plugin}',d.source_plugin||'')")



# Resize handles live in the editor only; saved element data and overlay rendering stay unchanged.
_RESIZE_STYLE = """<style>
.el.selected{overflow:visible}.el.selected img,.el.selected video{border-radius:inherit}
.resize{display:none;position:absolute;right:auto;bottom:auto;width:20px;height:20px;transform:translate(-50%,-50%);background:#00bcd4;border:2px solid #fff;border-radius:4px;z-index:25;touch-action:none}
.el.selected .resize{display:block}.resize[data-dir=n]{left:50%;top:0;cursor:ns-resize}.resize[data-dir=s]{left:50%;top:100%;cursor:ns-resize}
.resize[data-dir=e]{left:100%;top:50%;cursor:ew-resize}.resize[data-dir=w]{left:0;top:50%;cursor:ew-resize}
.resize[data-dir=nw]{left:0;top:0;cursor:nwse-resize}.resize[data-dir=ne]{left:100%;top:0;cursor:nesw-resize}
.resize[data-dir=sw]{left:0;top:100%;cursor:nesw-resize}.resize[data-dir=se]{left:100%;top:100%;cursor:nwse-resize}
</style>"""
EDITOR_HTML = EDITOR_HTML.replace('</head>', _RESIZE_STYLE + '</head>', 1)
EDITOR_HTML = EDITOR_HTML.replace('<i class="resize"></i>', "${['nw','n','ne','e','se','s','sw','w'].map(dir=>`<i class=\"resize\" data-dir=\"${dir}\"></i>`).join('')}", 1)
EDITOR_HTML = EDITOR_HTML.replace(
    "const e=current(),resize=ev.target.classList.contains('resize'),gradientPoint=ev.target.dataset.gradient;",
    "const e=current(),resize=ev.target.closest('.resize')?.dataset.dir||'',gradientPoint=ev.target.dataset.gradient;",
    1,
)
_RESIZE_GEOMETRY_JS = r"""function resizeFromHandle(start,dir,dx,dy,circle){
  const min=20,max=7680,west=dir.includes('w'),east=dir.includes('e'),north=dir.includes('n'),south=dir.includes('s');
  if(circle){
    const base=Math.min(start.w,start.h),horizontal=west?-dx:east?dx:0,vertical=north?-dy:south?dy:0;
    const delta=(west||east)&&(north||south)?(Math.abs(horizontal)>=Math.abs(vertical)?horizontal:vertical):(west||east)?horizontal:vertical;
    const right=start.x+base,bottom=start.y+base,cx=start.x+base/2,cy=start.y+base/2;
    const limitX=west?right:east?max:2*cx,limitY=north?bottom:south?max:2*cy;
    const size=Math.max(min,Math.min(max,limitX,limitY,base+delta));
    return {x:west?right-size:east?start.x:cx-size/2,y:north?bottom-size:south?start.y:cy-size/2,w:size,h:size};
  }
  let x=start.x,y=start.y,w=start.w,h=start.h;
  if(east)w=Math.max(min,Math.min(max,start.w+dx));
  if(south)h=Math.max(min,Math.min(max,start.h+dy));
  if(west){x=Math.max(0,Math.min(start.x+start.w-min,start.x+dx));w=start.x+start.w-x;}
  if(north){y=Math.max(0,Math.min(start.y+start.h-min,start.y+dy));h=start.y+start.h-y;}
  return {x,y,w,h};
}
"""
EDITOR_HTML = EDITOR_HTML.replace('function wire(){', _RESIZE_GEOMETRY_JS + 'function wire(){', 1)
EDITOR_HTML = EDITOR_HTML.replace(
    "if(action.resize){if(e.type==='circle'&&e.shapeMode==='circle'){const size=Math.max(20,Math.max(action.start.w+dx,action.start.h+dy));e.w=size;e.h=size}else{e.w=Math.max(20,action.start.w+dx);e.h=Math.max(20,action.start.h+dy)}}else{e.x=Math.max(0,action.start.x+dx);e.y=Math.max(0,action.start.y+dy)}",
    "if(action.resize){Object.assign(e,resizeFromHandle(action.start,action.resize,dx,dy,e.type==='circle'&&e.shapeMode==='circle'))}else{e.x=Math.max(0,action.start.x+dx);e.y=Math.max(0,action.start.y+dy)}",
    1,
)
EDITOR_HTML = EDITOR_HTML.replace('el.onpointerup=()=>action=null', 'el.onpointerup=el.onpointercancel=()=>action=null', 1)
# Keep a drag working even when the editor redraws the element while it is held.
EDITOR_HTML = EDITOR_HTML.replace(
    "addEventListener('resize',()=>render());loadFonts().then(load);",
    "addEventListener('pointermove',ev=>{if(!action)return;const el=q('stage').querySelector('.el.selected');if(el&&!el.contains(ev.target)&&typeof el.onpointermove==='function')el.onpointermove(ev)});addEventListener('pointerup',()=>{action=null});addEventListener('pointercancel',()=>{action=null});addEventListener('resize',()=>render());loadFonts().then(load);",
    1,
)


# Crop is a non-destructive percentage inset of the media inside its existing frame.
_CROP_COMMON_JS = r"""function mediaCrop(e){
  const c=e.crop&&typeof e.crop==='object'?e.crop:{},n=v=>Math.max(0,Math.min(99,Number.isFinite(Number(v))?Number(v):0));
  const left=n(c.left),top=n(c.top);return {left,right:Math.min(n(c.right),99-left),top,bottom:Math.min(n(c.bottom),99-top)};
}
function cropClip(e){const c=mediaCrop(e);return `inset(${c.top}% ${c.right}% ${c.bottom}% ${c.left}%)`}
"""
_CROP_EDITOR_JS = r"""let cropModeId=null;
function cropHandleStyle(e,dir){
  if(cropModeId!==e.id)return '';
  const c=mediaCrop(e),l=c.left,r=100-c.right,t=c.top,b=100-c.bottom;
  const x=dir.includes('w')?l:dir.includes('e')?r:(l+r)/2,y=dir.includes('n')?t:dir.includes('s')?b:(t+b)/2;
  return `left:${x}%;top:${y}%`;
}
function updateCropVisual(el,e){
  const media=el.querySelector('img,video');if(media)media.style.clipPath=cropClip(e);
  el.querySelectorAll('.resize').forEach(handle=>{handle.style.cssText=cropHandleStyle(e,handle.dataset.dir)});
}
function cropFromHandle(start,dir,dx,dy,w,h){
  const c={...start},x=dx/Math.max(1,w)*100,y=dy/Math.max(1,h)*100,clamp=(v,max)=>Math.max(0,Math.min(max,v));
  if(dir.includes('w'))c.left=clamp(start.left+x,99-start.right);
  if(dir.includes('e'))c.right=clamp(start.right-x,99-start.left);
  if(dir.includes('n'))c.top=clamp(start.top+y,99-start.bottom);
  if(dir.includes('s'))c.bottom=clamp(start.bottom-y,99-start.top);
  return c;
}
"""
_CROP_STYLE = """<style>
.crop-toggle{display:none;position:absolute;left:50%;top:-12px;transform:translate(-50%,-100%);z-index:30;width:36px;height:36px;padding:0;border:2px solid #fff;border-radius:8px;background:#1a2939;color:#fff;font-size:21px;line-height:1;cursor:pointer;touch-action:none}
.el.selected .crop-toggle{display:grid;place-items:center}.el.crop-mode .crop-toggle{background:#d07800}.el.crop-mode .resize{background:#ef9c14}
</style>"""
EDITOR_HTML = EDITOR_HTML.replace('</head>', _CROP_STYLE + '</head>', 1)
EDITOR_HTML = EDITOR_HTML.replace('function content(e){', _CROP_COMMON_JS + _CROP_EDITOR_JS + 'function content(e){', 1)
PAGE_HTML = PAGE_HTML.replace('function base(e){', _CROP_COMMON_JS + 'function base(e){', 1)
for _tag in ('img', 'video'):
    # The same clip is used in the editor and in the browser source.
    _needle = f'<{_tag} src="${{e.src||\'\'}}"'
    _replacement = _needle + ' style="clip-path:${cropClip(e)}"'
    EDITOR_HTML = EDITOR_HTML.replace(_needle, _replacement, 1)
    PAGE_HTML = PAGE_HTML.replace(_needle, _replacement, 1)
EDITOR_HTML = EDITOR_HTML.replace(
    '${content(e)}${gradientTools(e)}',
    '${content(e)}${gradientTools(e)}${[\'image\',\'video\'].includes(e.type)?`<button type="button" class="crop-toggle" title="${L(\'Zuschneiden / Größe ändern\',\'Crop / resize\')}" aria-label="${L(\'Zuschneiden / Größe ändern\',\'Crop / resize\')}" aria-pressed="${cropModeId===e.id}">✂</button>`:\'\'}',
    1,
)
EDITOR_HTML = EDITOR_HTML.replace("${selected===e.id?'selected':''}\" data-id=", "${selected===e.id?'selected':''} ${cropModeId===e.id?'crop-mode':''}\" data-id=", 1)
EDITOR_HTML = EDITOR_HTML.replace('<i class="resize" data-dir="${dir}"></i>', '<i class="resize" data-dir="${dir}" style="${cropHandleStyle(e,dir)}"></i>', 1)
EDITOR_HTML = EDITOR_HTML.replace(
    "el.onpointerdown=ev=>{ev.preventDefault();selected=el.dataset.id;",
    "el.onpointerdown=ev=>{ev.preventDefault();if(ev.target.closest('.crop-toggle')){ev.stopPropagation();selected=el.dataset.id;cropModeId=cropModeId===selected?null:selected;render();return}if(cropModeId!==el.dataset.id){cropModeId=null;q('stage').querySelectorAll('.el.crop-mode').forEach(n=>{n.classList.remove('crop-mode');n.querySelectorAll('.resize').forEach(h=>h.removeAttribute('style'));n.querySelector('.crop-toggle')?.setAttribute('aria-pressed','false')})}selected=el.dataset.id;",
    1,
)
EDITOR_HTML = EDITOR_HTML.replace(
    "action={resize,gradientPoint,x:ev.clientX,y:ev.clientY,start:{x:e.x,y:e.y,w:e.w,h:e.h}};",
    "action={resize,gradientPoint,crop:!!resize&&cropModeId===e.id,startCrop:mediaCrop(e),x:ev.clientX,y:ev.clientY,start:{x:e.x,y:e.y,w:e.w,h:e.h}};",
    1,
)
EDITOR_HTML = EDITOR_HTML.replace(
    "if(action.resize){Object.assign(e,resizeFromHandle(action.start,action.resize,dx,dy,e.type==='circle'&&e.shapeMode==='circle'))}",
    "if(action.resize&&action.crop){e.crop=cropFromHandle(action.startCrop,action.resize,dx,dy,action.start.w,action.start.h);updateCropVisual(el,e);return}if(action.resize){Object.assign(e,resizeFromHandle(action.start,action.resize,dx,dy,e.type==='circle'&&e.shapeMode==='circle'))}",
    1,
)


# Shapes are backgrounds, not text; their internal editor name is never an overlay label.
PAGE_HTML = PAGE_HTML.replace(
    "return `<span>${esc(e.text||e.name)}</span>`}function render()",
    "if(e.type==='rectangle'||e.type==='circle')return '';return `<span>${esc(e.text||e.name)}</span>`}function render()",
    1,
)
# Event/timed videos can fit one complete playback to their configured display duration.
_VIDEO_DURATION_JS = r"""function fitVideoDuration(video,e){
  video.playbackRate=1;
  if(e.fitDuration===false||e.durationAuto)return;
  const apply=()=>{const length=Number(video.duration),seconds=Number(e.duration);if(Number.isFinite(length)&&length>0&&Number.isFinite(seconds)&&seconds>0){try{video.playbackRate=Math.max(0.0625,Math.min(16,length/seconds))}catch(_){video.playbackRate=1}}};
  if(video.readyState>=1)apply();else video.addEventListener('loadedmetadata',apply,{once:true});
}
"""
PAGE_HTML = PAGE_HTML.replace('function show(e,d={}){', _VIDEO_DURATION_JS + 'function show(e,d={}){', 1)
PAGE_HTML = PAGE_HTML.replace("video.loop=false;video.currentTime=0;video.play().catch(()=>{})", "video.loop=false;video.currentTime=0;fitVideoDuration(video,e);video.play().catch(()=>{})", 1)
_DURATION_FIELD = '<label id="durationField" class="field"><span>Anzeigedauer (Sekunden)</span><input id="elDuration" type="number" step="0.1"></label>'
_VIDEO_SPEED_FIELD = '<label id="videoSpeedField" class="field type-video"><span>Video an Anzeigedauer anpassen</span><select id="elFitDuration"><option value="yes">Ja</option><option value="no">Nein</option></select><span class="muted">Bei Ereignis oder Zeitplan wird die Abspielgeschwindigkeit an die Anzeigedauer angepasst.</span></label>'
EDITOR_HTML = EDITOR_HTML.replace(_DURATION_FIELD, _DURATION_FIELD + _VIDEO_SPEED_FIELD, 1)
EDITOR_HTML = EDITOR_HTML.replace("const translations={", "const translations={'Video an Anzeigedauer anpassen':'Fit video to display duration','Ja':'Yes','Nein':'No','Bei Ereignis oder Zeitplan wird die Abspielgeschwindigkeit an die Anzeigedauer angepasst.':'For event and scheduled videos, playback speed is adjusted to the display duration.',", 1)
EDITOR_HTML = EDITOR_HTML.replace("q('durationField').classList.toggle('type-hidden',e.visibility==='static');", "q('durationField').classList.toggle('type-hidden',e.visibility==='static');q('videoSpeedField').classList.toggle('type-hidden',e.type!=='video'||e.visibility==='static');", 1)
EDITOR_HTML = EDITOR_HTML.replace("q('elGradientEnabled').checked=e.gradientEnabled===true;", "q('elFitDuration').value=e.fitDuration===false?'no':'yes';q('elGradientEnabled').checked=e.gradientEnabled===true;", 1)
EDITOR_HTML = EDITOR_HTML.replace("e.gradientEnabled=q('elGradientEnabled').checked;", "if(e.type==='video')e.fitDuration=q('elFitDuration').value==='yes';e.gradientEnabled=q('elGradientEnabled').checked;", 1)


# A page trigger, when configured, is shared by all event-driven elements.
# Pages without it retain their legacy per-element triggers until explicitly unified.
PAGE_HTML = PAGE_HTML.replace(
    "const platform=e.platform||((e.platforms||[])[0]),event=e.event||((e.events||[])[0]),chatEvents=",
    "const trigger=page.trigger||e,platform=trigger.platform||((trigger.platforms||[])[0]),event=trigger.event||((trigger.events||[])[0]),chatEvents=",
    1,
)
for _field in ('ruleId', 'chatCommand', 'giftName', 'giftId', 'minGiftCount', 'minGiftValue'):
    PAGE_HTML = PAGE_HTML.replace('e.' + _field, 'trigger.' + _field)
MENU_HTML = MENU_HTML.replace("background:'rgba(0,0,0,0)',elements:[]", "background:'rgba(0,0,0,0)',trigger:{platform:'all',event:'command_executed',chatCommand:''},elements:[]", 1)
EDITOR_HTML = EDITOR_HTML.replace("backgroundOpacity:100,elements:[]};oldSlug", "backgroundOpacity:100,trigger:{platform:'all',event:'command_executed',chatCommand:''},elements:[]};oldSlug", 1)
EDITOR_HTML = EDITOR_HTML.replace("visibility:type==='alert'?'event':'static',duration:6", "visibility:page.trigger?'event':(type==='alert'?'event':'static'),duration:6", 1)
_PAGE_TRIGGER_HELP = r'''<style>
.pageTrigger{border:1px solid #40526c;border-radius:9px;padding:10px;margin:12px 0;background:#111726}.pageTrigger b{color:#8be9fd}.pageTrigger select,.pageTrigger input{width:100%;padding:7px;background:#0f1119;color:#fff;border:1px solid #3b4057;border-radius:6px}.pageTrigger label{display:block;margin:8px 0}.pageTrigger small{display:block;color:#aab8cf;line-height:1.4}.hasPageTrigger #elementFields label:has(#elPlatform),.hasPageTrigger #elementFields label:has(#elEvent),.hasPageTrigger #chatCommandField,.hasPageTrigger #automationRuleField,.hasPageTrigger #giftFields{display:none!important}
</style><script>
(()=>{
  const panel=document.createElement('section');panel.className='pageTrigger';
  panel.innerHTML=`<b>${L('Seitenauslöser','Page trigger')}</b><small id="ptNote"></small><label>${L('Plattform','Platform')}<select id="ptPlatform"><option value="all">${L('Alle Plattformen','All platforms')}</option><option value="twitch">Twitch</option><option value="tiktok">TikTok</option><option value="youtube">YouTube</option><option value="kick">Kick</option></select></label><label>${L('Ereignis','Event')}<select id="ptEvent"></select></label><label id="ptCommandField">${L('Chatbefehl','Chat command')}<select id="ptCommand"></select></label><label id="ptRuleField">${L('Vorhandener Eintrag','Existing entry')}<select id="ptRule"></select></label><div id="ptGiftFields"><label>${L('Geschenk-ID (leer = alle)','Gift ID (empty = all)')}<input id="ptGiftId"></label><label>${L('Geschenkname (leer = alle)','Gift name (empty = all)')}<input id="ptGiftName"></label><label>${L('Mindestanzahl','Minimum count')}<input id="ptGiftCount" type="number" min="1"></label><label>${L('Mindestwert','Minimum value')}<input id="ptGiftValue" type="number" min="0"></label></div>`;
  q('pageFields').append(panel);
  const get=id=>document.getElementById(id);
  function fromElement(e){return {platform:e.platform||'twitch',event:e.event||'follow',chatCommand:e.chatCommand||'',ruleId:e.ruleId||'',giftName:e.giftName||'',giftId:e.giftId||'',minGiftCount:e.minGiftCount||1,minGiftValue:e.minGiftValue||0}}
  function fillTrigger(){
    if(!page)return;
    const events=(page.elements||[]).filter(e=>e.visibility==='event').map(fromElement);
    const same=events.every(e=>JSON.stringify(e)===JSON.stringify(events[0]));
    if(!page.trigger&&(!events.length||same))page.trigger=events[0]||{platform:'all',event:'command_executed',chatCommand:''};
    const t=page.trigger||events[0]||{platform:'all',event:'command_executed'};
    document.body.classList.toggle('hasPageTrigger',!!page.trigger);
    get('ptNote').textContent=page.trigger?L('Gilt für alle Elemente mit Sichtbarkeit „Bei Ereignis“. Die Anzeigedauer bleibt pro Element einstellbar.','Applies to all elements set to “On event”. Display duration remains adjustable per element.'):L('Diese ältere Seite hat unterschiedliche Element-Auslöser. Sobald du hier einen Auslöser änderst, gilt er für alle Ereignis-Elemente.','This older page has different element triggers. Changing a trigger here applies it to all event elements.');
    const plat=get('ptPlatform');plat.value=t.platform||'all';if(!plat.value)plat.value='all';
    const ev=get('ptEvent');ev.innerHTML='';for(const row of eventCatalog[plat.value]||[]){const o=document.createElement('option');o.value=row[0];o.textContent=L(row[1],row[2]);ev.append(o)}if(t.event&&!Array.from(ev.options).some(o=>o.value===t.event)){const o=document.createElement('option');o.value=t.event;o.textContent=t.event;ev.append(o)}ev.value=t.event||'command_executed';
    const cmd=get('ptCommand');cmd.innerHTML='';const all=document.createElement('option');all.value='';all.textContent=L('Alle Befehle','All commands');cmd.append(all);for(const c of window.currentCommandCatalog||[]){const o=document.createElement('option');o.value=c.trigger;o.textContent=`${c.trigger} · ${c.name}`;cmd.append(o)}if(t.chatCommand&&!Array.from(cmd.options).some(o=>o.value===t.chatCommand)){const o=document.createElement('option');o.value=t.chatCommand;o.textContent=t.chatCommand;cmd.append(o)}cmd.value=t.chatCommand||'';
    const rule=get('ptRule');rule.innerHTML='';const any=document.createElement('option');any.value='';any.textContent=L('Alle passenden Einträge','All matching entries');rule.append(any);for(const r of window.currentAutomationRules||[]){if(r.platform!==plat.value||r.event!==ev.value)continue;const o=document.createElement('option');o.value=r.id;o.textContent=r.name;rule.append(o)}if(t.ruleId&&!Array.from(rule.options).some(o=>o.value===t.ruleId)){const o=document.createElement('option');o.value=t.ruleId;o.textContent=t.ruleId;rule.append(o)}rule.value=t.ruleId||'';
    get('ptGiftId').value=t.giftId||'';get('ptGiftName').value=t.giftName||'';get('ptGiftCount').value=t.minGiftCount||1;get('ptGiftValue').value=t.minGiftValue||0;
    get('ptCommandField').hidden=ev.value!=='command_executed';get('ptRuleField').hidden=!['like_threshold','global_like_threshold'].includes(ev.value);get('ptGiftFields').hidden=!(plat.value==='tiktok'&&ev.value==='gift');
  }
  function changed(e){
    if(!page)return;const previous=page.trigger||{};const platform=get('ptPlatform').value,event=get('ptEvent').value;
    page.trigger={...previous,platform,event,chatCommand:get('ptCommand').value,ruleId:get('ptRule').value,giftId:get('ptGiftId').value,giftName:get('ptGiftName').value,minGiftCount:Number(get('ptGiftCount').value)||1,minGiftValue:Number(get('ptGiftValue').value)||0};
    if(e.target.id==='ptPlatform'){page.trigger.event=(eventCatalog[platform]||[])[0]?.[0]||'command_executed';page.trigger.chatCommand='';page.trigger.ruleId=''}
    if(e.target.id==='ptEvent'){page.trigger.chatCommand='';page.trigger.ruleId=''}
    fillTrigger();
  }
  for(const id of ['ptPlatform','ptEvent','ptCommand','ptRule','ptGiftId','ptGiftName','ptGiftCount','ptGiftValue'])get(id).addEventListener('change',changed);
  const oldFillPage=fillPage;fillPage=function(){oldFillPage();fillTrigger()};
  document.getElementById('language')?.addEventListener('change',fillTrigger);
  if(page)fillTrigger();
})();
</script>'''
EDITOR_HTML = EDITOR_HTML.replace('</body></html>', _PAGE_TRIGGER_HELP + '</body></html>')

# Keep every variable offered by the editor in sync with the rendered overlay.
PAGE_HTML = PAGE_HTML.replace(
    ".replaceAll('{color}',d.color||'')",
    ".replaceAll('{color}',d.color||'').replaceAll('{command}',d.command||'').replaceAll('{command_name}',d.command_name||'').replaceAll('{args}',d.args||'').replaceAll('{rule_id}',d.rule_id||'').replaceAll('{gift_image_url}',d.gift_image_url||'')",
)

VARIABLES_HELP_HTML = r'''<style>
.variableHelp{grid-column:1/-1;margin:4px 0 12px;border:1px solid #3b4760;border-radius:9px;background:#111726;padding:10px}
.variableHelp summary{cursor:pointer;color:#8be9fd;font-weight:700}.variableHelp p{color:#b4bfd3;line-height:1.45;font-size:12px}.variableHelp .varScroll{overflow-x:auto;max-height:300px;overflow-y:auto}
.variableHelp table{width:100%;border-collapse:collapse;font-size:12px;min-width:550px}.variableHelp th,.variableHelp td{text-align:left;padding:6px;border-bottom:1px solid #30394c;vertical-align:top}.variableHelp th{color:#a7d8ee}.variableHelp button{font:inherit;padding:3px 6px;color:#8be9fd;background:#243047;border:1px solid #435775;border-radius:4px;cursor:pointer;white-space:nowrap}
</style><script>
(()=>{
  const select=document.getElementById('elValueInsert');if(!select)return;
  const rows=[
    ['user','Benutzername','Username','all'],['platform','Plattform','Platform','all'],['event','Ereignisart','Event type','all'],
    ['text','Nachricht oder Ereignistext','Message or event text','all'],['title','Ereignistitel','Event title','all'],['color','Benutzerfarbe','User color','all'],
    ['command','Ausgeführter Befehl, z. B. !lurk','Executed command, e.g. !lurk','command'],['command_name','Name des Befehls','Command name','command'],['args','Text nach dem Befehl','Text after the command','command'],
    ['amount','Betrag oder Anzahl','Amount or count','all'],['gift_name','Geschenkname','Gift name','gift'],['gift_id','Geschenk-ID','Gift ID','gift'],['gift_count','Anzahl der Geschenke','Gift count','gift'],['gift_unit_value','Wert eines Geschenks','Value of one gift','gift'],['gift_value','Gesamtwert der Geschenke','Total gift value','gift'],['gift_image_url','Adresse des Geschenkbilds','Gift image URL','gift'],
    ['total','Aktueller Gesamtzähler','Current total','counter'],['threshold','Eingestelltes Intervall','Configured interval','counter'],['reached_at','Erreichte Stufe','Reached milestone','counter'],['value','Art des Werts','Value type','counter'],['rule_id','ID des Automationseintrags','Automation entry ID','counter'],['source_plugin','Quell-Plugin','Source plugin','all']
  ];
  const panel=document.createElement('details');panel.className='variableHelp type-text type-alert';
  function renderVariableHelp(){
  panel.innerHTML=`<summary>${L('Variablenübersicht für alle Plattformen','Variable reference for all platforms')}</summary><p>${L('Klicke auf eine Variable, um sie am Cursor einzufügen. Werte hängen vom Ereignis und den gelieferten Daten ab; nicht gelieferte Werte bleiben leer. Befehlstext nach !lurk steht in {args}.','Click a variable to insert it at the cursor. Values depend on the event and the data supplied; unavailable values stay empty. Text after !lurk is available in {args}.')}</p><div class="varScroll"><table><thead><tr><th>${L('Variable','Variable')}</th><th>${L('Bedeutung','Meaning')}</th><th>Twitch</th><th>TikTok</th><th>YouTube</th><th>Kick</th></tr></thead><tbody></tbody></table></div>`;
  const body=panel.querySelector('tbody');
  for(const [key,de,en,kind] of rows){
    const variable='{'+key+'}';
    if(!Array.from(select.options).some(option=>option.value===variable)){const option=document.createElement('option');option.value=variable;option.textContent=variable+' – '+L(de,en);select.append(option)}
    const tr=document.createElement('tr');const first=document.createElement('td');const button=document.createElement('button');button.type='button';button.textContent=variable;button.onclick=()=>{select.value=variable;select.dispatchEvent(new Event('change',{bubbles:true}))};first.append(button);tr.append(first);
    const desc=document.createElement('td');desc.textContent=L(de,en);tr.append(desc);
    for(const platform of ['twitch','tiktok','youtube','kick']){const td=document.createElement('td');td.textContent=kind==='command'?L('Befehl','Command'):kind==='gift'?(platform==='tiktok'?L('Geschenk','Gift'):'*'):kind==='counter'?(platform==='tiktok'?L('Ereignis','Event'):'*'):L('Ereignis','Event');tr.append(td)}body.append(tr)
  }
  const note=document.createElement('p');note.textContent=L('* Nur wenn das jeweilige Ereignis diesen Wert liefert. Verfügbarkeit kann je nach Plattform und Ereignis variieren.','* Only when the event supplies this value. Availability varies by platform and event.');panel.append(note);
  }
  select.closest('label').after(panel);renderVariableHelp();
  document.getElementById('language')?.addEventListener('change',renderVariableHelp);
})();
</script>'''
EDITOR_HTML = EDITOR_HTML.replace('</body></html>', VARIABLES_HELP_HTML + '</body></html>')


# ---------------------------------------------------------------------------
# UI layer: dashboard look, context panel, sound elements.
# Everything below only adds to the markup/scripts above; all existing ids,
# handlers and stored data keep working unchanged.
# ---------------------------------------------------------------------------

THEME_CSS = r'''
:root{color-scheme:dark;--bg:#070914;--panel:#111421;--panel2:#171a29;--soft:#202442;--line:#2c3150;--text:#f7f8ff;--muted:#9ca6c9;--purple:#865cff;--cyan:#5fd7ff;--green:#2ee987;--red:#ff5577}
:root[data-color-scheme="light"]{color-scheme:light;--bg:#edf1f8;--panel:#ffffff;--panel2:#f4f6fb;--soft:#e2e7f2;--line:#c8d0e0;--text:#161b2c;--muted:#5e6880;--purple:#6544d8;--cyan:#087fa8;--green:#087b4a;--red:#c62f50}
:root[data-color-scheme="neon"]{--bg:#030609;--panel:#071116;--panel2:#0b1b22;--soft:#102a33;--line:#155162;--text:#edffff;--muted:#89cbd2;--purple:#ff4fd8;--cyan:#00f0ff;--green:#39ff88;--red:#ff3864}
:root[data-color-scheme="purple"]{--bg:#13091f;--panel:#21112f;--panel2:#301743;--soft:#45205d;--line:#653681;--text:#fff5ff;--muted:#c9a8d5;--purple:#d75cff;--cyan:#ff82d8}
:root[data-color-scheme="ocean"]{--bg:#03131c;--panel:#082431;--panel2:#0c3141;--soft:#10475a;--line:#17647a;--text:#edfcff;--muted:#8fc7d3;--purple:#1e9bff;--cyan:#36e4e1}
:root[data-color-scheme="forest"]{--bg:#07140e;--panel:#10251a;--panel2:#173524;--soft:#204b32;--line:#36704d;--text:#f0fff5;--muted:#9bc6a9;--purple:#52c878;--cyan:#b7e35b}
body{background:radial-gradient(circle at top left,color-mix(in srgb,var(--purple) 20%,var(--bg)) 0,var(--bg) 42%,color-mix(in srgb,var(--bg) 85%,#000) 100%);color:var(--text);font-family:Segoe UI,Inter,Arial,sans-serif}
header{background:color-mix(in srgb,var(--panel) 90%,transparent);border-bottom:1px solid var(--line);backdrop-filter:blur(8px)}
h1{background:linear-gradient(90deg,var(--cyan),var(--purple));-webkit-background-clip:text;background-clip:text;color:transparent}
button{border:1px solid color-mix(in srgb,var(--text) 12%,transparent);border-radius:10px;background:var(--soft);color:var(--text);font-weight:700;transition:transform .15s ease,box-shadow .15s ease,background .15s ease}
button:hover:not(:disabled){transform:translateY(-1px);box-shadow:0 4px 12px color-mix(in srgb,var(--purple) 35%,transparent)}
button:disabled{opacity:.45;cursor:default}
button.primary,.primary{background:linear-gradient(135deg,color-mix(in srgb,var(--purple) 78%,#fff),var(--purple));color:#fff;border-color:transparent;font-weight:900}
button.danger,.danger{background:color-mix(in srgb,var(--red) 28%,var(--soft));border-color:color-mix(in srgb,var(--red) 55%,transparent);color:var(--text)}
input,select,textarea{background:var(--bg);border:1px solid var(--line);color:var(--text);border-radius:10px}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--cyan);box-shadow:0 0 0 2px color-mix(in srgb,var(--cyan) 18%,transparent)}
input[type=range],input[type=checkbox]{accent-color:var(--purple)}
select option{background:var(--panel);color:var(--text)}
'''

THEME_JS = r'''<script>(()=>{const media=matchMedia('(prefers-color-scheme: light)');let theme={scheme:'system'};function apply(t){const root=document.documentElement,scheme=String(t&&t.scheme||'system'),eff=scheme==='system'?(media.matches?'light':'dark'):scheme;root.dataset.colorScheme=eff;for(const n of ['--bg','--panel','--panel2','--soft','--line','--text','--muted','--purple','--cyan'])root.style.removeProperty(n);if(eff!=='custom')return;const c=Object.assign({background:'#070914',panel:'#111421',text:'#f7f8ff',accent:'#865cff',secondary:'#5fd7ff'},t.custom_colors||{}),set=(k,v)=>root.style.setProperty(k,v);set('--bg',c.background);set('--panel',c.panel);set('--panel2',c.panel);set('--soft',c.panel);set('--line',c.secondary);set('--text',c.text);set('--muted',c.text);set('--purple',c.accent);set('--cyan',c.secondary)}try{theme=JSON.parse(localStorage.getItem('w3bbrows3r-theme')||'null')||theme}catch(e){}apply(theme);fetch('/api/theme',{cache:'no-store'}).then(r=>r.json()).then(t=>{theme=t;localStorage.setItem('w3bbrows3r-theme',JSON.stringify(t));apply(t)}).catch(()=>{});media.addEventListener&&media.addEventListener('change',()=>apply(theme))})()</script>'''

MENU_CSS = r'''
header{padding:16px 24px}.create,.page{background:linear-gradient(145deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;box-shadow:0 18px 50px rgba(0,0,0,.18)}
.create input{background:var(--bg);border-color:var(--line);color:var(--text)}header p,.url,.empty{color:var(--muted)}
.url{font-family:Consolas,monospace;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:6px 9px;margin-top:4px;display:inline-block}
'''

EDITOR_CSS = r'''
html,body{overflow:hidden;height:100%}
body{display:flex;flex-direction:column;height:100vh;font-family:var(--ui-font);font-size:13.5px}
header,.app{position:relative;z-index:1}
header{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:12px 20px;background:linear-gradient(180deg,color-mix(in srgb,var(--bg) 96%,transparent) 75%,color-mix(in srgb,var(--bg) 70%,transparent));border-bottom:1px solid transparent;border-image:linear-gradient(90deg,color-mix(in srgb,var(--cyan) 45%,transparent),color-mix(in srgb,var(--purple) 30%,transparent) 40%,transparent 85%) 1}
header h1{order:0;margin:0;font:700 20px/1.15 var(--ui-display);letter-spacing:.01em;color:var(--text);background:none;-webkit-text-fill-color:currentColor}
header h1::after{content:"";display:inline-block;width:.45em;height:2px;margin-left:.3em;vertical-align:.18em;background:var(--cyan);box-shadow:0 0 8px var(--cyan);animation:cyberBlink 1.2s steps(1) infinite}
.edSub{order:0;font:500 11.5px/1.3 var(--ui-mono);color:var(--muted);max-width:32vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#status{order:1;margin-right:auto;font:600 11.5px var(--ui-mono);color:var(--green)}
header>button,header>select{order:2}header>select{width:auto;min-width:110px}
.app{flex:1;min-height:0;height:auto;display:grid;grid-template-columns:240px minmax(0,1fr) 380px}
aside{padding:14px 12px;overflow:auto;background:color-mix(in srgb,var(--bg) 82%,transparent)}
.left{border-right:1px solid color-mix(in srgb,var(--line) 70%,transparent);box-shadow:inset -1px 0 0 color-mix(in srgb,var(--cyan) 8%,transparent)}
.right{border-left:1px solid color-mix(in srgb,var(--line) 70%,transparent);padding-top:0}
.left>b,.sideLabel{display:block;margin:16px 2px 8px;font:700 10.5px/1.3 var(--ui-mono);letter-spacing:.16em;text-transform:uppercase;color:var(--muted)}.sideLabel{margin-top:2px}
.tools{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:4px}
body .tools button:not(#_):not(#_){width:100%;min-height:30px;padding:0 8px;font-size:10.5px}
.layer{position:relative;display:flex;align-items:center;gap:4px;margin:3px 0;padding:6px 6px 6px 12px;border-radius:8px;border:1px solid transparent;background:transparent;transition:background .25s,border-color .2s}
.layer::before{content:"";position:absolute;left:3px;top:50%;width:3px;height:0;border-radius:3px;background:linear-gradient(var(--cyan),var(--purple));box-shadow:0 0 10px var(--cyan);transform:translateY(-50%);transition:height .25s var(--ease-out)}
.layer:hover{background:color-mix(in srgb,var(--cyan) 7%,transparent)}.layer:hover::before{height:40%}
.layer.active{background:linear-gradient(90deg,color-mix(in srgb,var(--purple) 26%,transparent),color-mix(in srgb,var(--cyan) 5%,transparent) 80%,transparent)}.layer.active::before{height:62%}
body :is(#newPage,#deletePage,.layer [data-sel],button.hidden,button[hidden],button.type-hidden):not(#_):not(#_){display:none}
.layerName{flex:1;min-width:0;cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12.5px;font-weight:600;color:color-mix(in srgb,var(--text) 80%,var(--muted))}.layer.active .layerName{color:var(--text);font-weight:700}
.layerName i{font-style:normal;display:inline-block;width:20px;text-align:center;color:var(--cyan)}.layer .dur{font:600 10.5px var(--ui-mono);color:var(--cyan)}
body :is(.layer button,.apPlay,.variableHelp button):not(#_):not(#_){min-height:0;height:auto;padding:3px 7px;border-radius:6px;clip-path:none;font:600 11px/1.2 var(--ui-font);letter-spacing:0;text-transform:none;color:var(--muted);background:transparent;border:1px solid color-mix(in srgb,var(--line) 80%,transparent);animation:none}
body :is(.layer button,.apPlay,.variableHelp button):not(#_):not(#_)::after{display:none}
body :is(.layer button,.apPlay,.variableHelp button):not(#_):not(#_):hover{color:var(--text);border-color:var(--cyan);text-shadow:0 0 8px color-mix(in srgb,var(--cyan) 60%,transparent)}
body .crop-toggle:not(#_):not(#_){display:none;position:absolute;left:50%;top:-12px;transform:translate(-50%,-100%);z-index:30;width:36px;height:36px;min-height:0;padding:0;clip-path:none;border:2px solid #fff;border-radius:8px;background:#1a2939;color:#fff;font:21px/1 var(--ui-font);letter-spacing:0;text-transform:none;animation:none}
body .crop-toggle:not(#_):not(#_)::after{display:none}body .el.selected .crop-toggle:not(#_):not(#_){display:grid;place-items:center}body .el.crop-mode .crop-toggle:not(#_):not(#_){background:#d07800}
.canvasWrap{background-color:color-mix(in srgb,var(--bg) 88%,#000);background-image:linear-gradient(45deg,color-mix(in srgb,var(--line) 45%,transparent) 25%,transparent 25%),linear-gradient(-45deg,color-mix(in srgb,var(--line) 45%,transparent) 25%,transparent 25%),linear-gradient(45deg,transparent 75%,color-mix(in srgb,var(--line) 45%,transparent) 75%),linear-gradient(-45deg,transparent 75%,color-mix(in srgb,var(--line) 45%,transparent) 75%)}
.stage{box-shadow:0 0 0 1px color-mix(in srgb,var(--cyan) 35%,transparent),0 18px 50px rgba(0,0,0,.45)}
.el{border-color:color-mix(in srgb,var(--muted) 60%,transparent)}.el.selected{outline:2px solid var(--cyan);box-shadow:0 0 18px color-mix(in srgb,var(--cyan) 35%,transparent)}
.soundTile{display:flex!important;align-items:center;justify-content:center;gap:.4em;width:100%;height:100%;padding:0 .5em;background:color-mix(in srgb,var(--purple) 26%,transparent);border:3px dashed var(--purple);border-radius:14px;color:#fff;font:800 30px var(--ui-display);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.panelHead{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:8px;margin:0 -12px 12px;padding:12px 14px;background:color-mix(in srgb,var(--bg) 94%,transparent);border-bottom:1px solid transparent;border-image:linear-gradient(90deg,color-mix(in srgb,var(--cyan) 45%,transparent),color-mix(in srgb,var(--purple) 30%,transparent) 50%,transparent) 1;backdrop-filter:blur(8px)}
.panelHead .ttl{flex:1;min-width:0;font:700 15px/1.2 var(--ui-display);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
body #pageSettingsBtn:not(#_){flex:0 0 auto;min-height:30px;padding:0 11px;font-size:10.5px}
.emptyHint{margin:6px 0 12px;padding:22px 18px;text-align:center;color:var(--muted);border:1px dashed color-mix(in srgb,var(--line) 85%,transparent);border-radius:12px;line-height:1.5;font-size:12.5px;background:color-mix(in srgb,var(--bg) 30%,transparent)}.emptyHint .emptyIcon{font-size:28px;color:var(--cyan);margin-bottom:6px;text-shadow:0 0 12px var(--cyan)}
#elementTitle,#pageFields>b{display:none}
details.group.card{display:block;margin:0 0 10px;padding:0 14px}details.group[hidden]{display:none}
details.group>summary{cursor:pointer;list-style:none;display:flex;align-items:center;padding:12px 0;font:700 12px/1.3 var(--ui-mono);letter-spacing:.14em;text-transform:uppercase;color:color-mix(in srgb,var(--text) 88%,var(--cyan))}
details.group>summary::-webkit-details-marker{display:none}
details.group>summary::before{content:"";display:inline-block;width:6px;height:6px;margin:0 9px .12em 1px;background:var(--cyan);box-shadow:0 0 8px var(--cyan);transform:rotate(45deg)}
details.group>summary::after{content:"";width:8px;height:8px;margin-left:auto;border-right:2px solid var(--muted);border-bottom:2px solid var(--muted);transform:rotate(45deg) translate(-2px,-2px);transition:transform .3s var(--ease-out),border-color .2s}
details.group[open]>summary::after{transform:rotate(225deg) translate(-2px,-2px);border-color:var(--cyan)}
details.group[open]>summary{border-bottom:1px solid color-mix(in srgb,var(--line) 55%,transparent);margin-bottom:4px}
.groupBody{padding-bottom:10px}
.field{display:block;margin:10px 0}.field>span{display:block;margin-bottom:4px;font-size:11.5px;font-weight:600;letter-spacing:.02em;color:color-mix(in srgb,var(--text) 85%,var(--muted))}
.field input,.field select,.field textarea{width:100%}
.row{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.field:has(>input[type=checkbox]){display:flex;align-items:center;gap:10px}.field:has(>input[type=checkbox])>span{display:inline;margin:0}
.field input[type=checkbox]{appearance:none;-webkit-appearance:none;position:relative;flex:0 0 38px;width:38px;height:22px;margin:0;padding:0;border:0;border-radius:999px;background:color-mix(in srgb,var(--muted) 30%,transparent);cursor:pointer;transition:background .25s}
.field input[type=checkbox]::before{content:"";position:absolute;left:3px;top:3px;width:16px;height:16px;border-radius:50%;background:#fff;box-shadow:0 2px 6px rgba(0,0,0,.4);transition:transform .25s var(--ease-out)}
.field input[type=checkbox]:checked{background:linear-gradient(90deg,var(--green),color-mix(in srgb,var(--green) 60%,var(--cyan)));box-shadow:0 0 10px color-mix(in srgb,var(--green) 40%,transparent)}.field input[type=checkbox]:checked::before{transform:translateX(16px)}
.field input[type=range]{padding:6px 0;border:0;background:transparent;accent-color:var(--cyan)}.field input[type=color]{height:36px;padding:3px}
.rangeRow{display:flex;align-items:center;gap:10px}.rangeRow input{flex:1}.rangeRow output{min-width:42px;text-align:right;font:700 12px var(--ui-mono);color:var(--cyan)}
.muted{color:var(--muted)}.groupBody p.muted,.emptyHint{word-break:normal;overflow-wrap:anywhere;line-height:1.45}.groupBody p.muted{font-size:11.5px}
.panelFoot{padding:4px 0 18px}body .panelFoot button:not(#_){width:100%}
.audioPreview{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:10px;align-items:center;padding:9px 10px;background:color-mix(in srgb,var(--bg) 60%,transparent);border:1px solid color-mix(in srgb,var(--line) 85%,transparent);border-radius:10px}
body .audioPreview button.apPlay:not(#_):not(#_){width:32px;height:32px;padding:0;border-radius:50%;display:grid;place-items:center;color:var(--cyan);border-color:color-mix(in srgb,var(--cyan) 55%,transparent)}.apPlay i{font-style:normal;font-size:12px}
.apBar{height:6px;border-radius:999px;background:color-mix(in srgb,var(--muted) 25%,transparent);overflow:hidden;cursor:pointer}.apBar span{display:block;height:100%;width:0;border-radius:inherit;background:linear-gradient(90deg,var(--cyan),var(--purple));box-shadow:0 0 8px var(--cyan)}
.apTime{font:600 11px var(--ui-mono);color:var(--muted);white-space:nowrap}
#pageTriggerGroup{margin-top:2px}.audioOff{display:none!important}.snapGuide{position:absolute;z-index:999;pointer-events:none;background:#ff2bd6;box-shadow:0 0 6px #ff2bd6}.snapGuide.v{top:0;bottom:0}.snapGuide.h{left:0;right:0}.snapHint{margin:10px 2px 0;font-size:11px;line-height:1.4;color:var(--muted)}body .layer button.playing:not(#_):not(#_){color:var(--cyan,#00d9ff);border-color:var(--cyan,#00d9ff)}.videoLengthHint{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:6px;font-size:11.5px;color:var(--muted)}.videoLengthHint[hidden]{display:none!important}body .videoLengthHint button:not(#_):not(#_){min-height:24px;padding:0 8px;font-size:10px}.el.layerOff{display:none!important}.layer[draggable=true]{cursor:grab}.layer.dragging{opacity:.4}.layer.dropAbove{box-shadow:inset 0 2px 0 var(--cyan,#00d9ff)}.layer.dropBelow{box-shadow:inset 0 -2px 0 var(--cyan,#00d9ff)}.layer.off .layerName{opacity:.45;text-decoration:line-through}body .layer button.layerEye:not(#_):not(#_){display:inline-flex;align-items:center;justify-content:center;padding:2px 4px;min-width:24px;color:var(--cyan,#00d9ff)}body .layer.off button.layerEye:not(#_):not(#_){color:var(--muted)}body aside.right:not(#_){overflow-x:hidden}aside.right input,aside.right select,aside.right textarea{max-width:100%;box-sizing:border-box}aside.right summary{overflow:hidden;text-overflow:ellipsis}body .variableHelp .varScroll:not(#_){overflow-x:hidden}body .variableHelp table:not(#_){min-width:0;table-layout:fixed;width:100%}.variableHelp th,.variableHelp td{overflow-wrap:anywhere;padding:5px 3px}.variableHelp th:nth-child(1),.variableHelp td:nth-child(1){width:30%}.variableHelp th:nth-child(n+3),.variableHelp td:nth-child(n+3){width:11%;text-align:center;font-size:10px}.canvasWrap.dropActive{outline:2px dashed var(--cyan,#00d9ff);outline-offset:-10px;background-color:color-mix(in srgb,var(--cyan,#00d9ff) 7%,transparent)}.canvasWrap.dropActive::after{content:'Datei hier ablegen: Bild, Video oder Sound';position:absolute;left:50%;top:18px;transform:translateX(-50%);padding:6px 14px;font:700 11px/1.4 var(--ui-mono,monospace);letter-spacing:.12em;text-transform:uppercase;color:var(--cyan,#00d9ff);background:rgba(4,10,20,.85);border:1px solid var(--cyan,#00d9ff);pointer-events:none;z-index:50}.canvasWrap{position:relative}.deckBox{margin-top:4px;padding-top:10px;border-top:1px dashed color-mix(in srgb,var(--line) 80%,transparent)}.deckTitle{font:700 10.5px/1.3 var(--ui-mono);letter-spacing:.16em;text-transform:uppercase;color:var(--muted)}.deckBtns{display:flex;gap:8px}body .deckBtns button:not(#_){flex:1;min-height:30px;padding:0 8px;font-size:10.5px}#pageTriggerHost [hidden]{display:none!important}#pageTriggerHost .pageTrigger{border:0;margin:0;padding:0 0 6px;background:transparent}#pageTriggerHost .pageTrigger>b{display:none}
#pageTriggerHost .pageTrigger small{color:var(--muted);margin:8px 0 4px;line-height:1.45}#pageTriggerHost .pageTrigger label{color:var(--muted);font-size:12px;font-weight:700;margin:9px 0}
#pageTriggerHost .pageTrigger select,#pageTriggerHost .pageTrigger input{margin-top:4px;padding:7px 10px;background:#090b16;color:var(--text);border:1px solid color-mix(in srgb,var(--line) 90%,transparent);border-radius:8px;font:400 13px var(--ui-font)}#pageTriggerHost .pageTrigger label{color:color-mix(in srgb,var(--text) 85%,var(--muted));font-size:11.5px;font-weight:600}
#elementFields .variableHelp{background:var(--bg);border-color:var(--line);border-radius:10px}#elementFields .variableHelp summary{color:var(--cyan)}#elementFields .variableHelp p{color:var(--muted)}
#elementFields .variableHelp th{color:var(--cyan)}#elementFields .variableHelp th,#elementFields .variableHelp td{border-color:var(--line)}#elementFields .variableHelp button{color:var(--cyan);background:var(--soft);border-color:var(--line)}
'''

EDITOR_UI_JS = r'''(()=>{
['open','copy','closeEditor','testElement','fontScan'].forEach(id=>q(id)&&q(id).classList.add('secondary'));document.querySelectorAll('.tools button').forEach(b=>b.classList.add('secondary'));
document.querySelector('header h1').insertAdjacentHTML('afterend','<span id="edSub" class="edSub"></span>');
Object.assign(translations,{'Datei-URL':'File URL','+ Rechteck':'+ Rectangle','+ Kreis':'+ Circle','+ Sound':'+ Sound','⚙ Seite & Global':'⚙ Page & global','Der Seitensound läuft bei jedem eingeblendeten Element mit.':'The page sound plays whenever any element is shown.','Kein sichtbarer Bereich: Der Sound spielt, sobald der Seitenauslöser auslöst (z. B. Follow), und läuft komplett durch. Die Länge wird automatisch erkannt.':'No visible area: the sound plays when the page trigger fires (e.g. follow) and runs to the end. Its length is detected automatically.'});
const right=document.querySelector('aside.right'),left=document.querySelector('aside.left');
left.querySelector('.tools').insertAdjacentHTML('beforebegin','<span class="sideLabel" data-de="Elemente hinzufügen" data-en="Add elements">Elemente hinzufügen</span>');
right.insertAdjacentHTML('afterbegin','<div class="panelHead"><span id="panelTitle" class="ttl"></span><button id="pageSettingsBtn" class="secondary" type="button" data-de="⚙ Seite & Global">⚙ Seite & Global</button></div><details class="group card" id="pageTriggerGroup" open><summary data-de="Seitenauslöser" data-en="Page trigger">Seitenauslöser</summary><div class="groupBody" id="pageTriggerHost"></div><div class="groupBody deckBox"><div class="deckTitle" data-de="Stream Deck / manuell auslösen" data-en="Stream Deck / manual trigger">Stream Deck / manuell auslösen</div><label class="field"><span>Auslöse-URL</span><input id="deckUrl" readonly></label><div class="deckBtns"><button id="deckCopy" type="button" class="secondary" data-de="URL kopieren">URL kopieren</button><button id="deckFire" type="button" class="secondary" data-de="Jetzt auslösen">Jetzt auslösen</button></div><p class="muted">Startet die komplette Szene dieser Seite (alle Elemente mit „Bei Ereignis“, inklusive Sound). Im Stream Deck die Aktion „Website“ mit „Im Hintergrund aufrufen (GET)“ verwenden. Vorher speichern.</p></div></details><div id="emptyHint" class="emptyHint hidden"><div class="emptyIcon">⬚</div><div id="emptyHintText"></div></div>');
const typeIcon=t=>({text:'T',image:'🖼',video:'🎬',alert:'🔔',rectangle:'▭',circle:'◯',sound:'♪'}[t]||'•');
const typeName=t=>({text:L('Text','Text'),image:L('Bild','Image'),video:'Video',alert:'Alert',rectangle:L('Rechteck','Rectangle'),circle:L('Kreis','Circle'),sound:'Sound'}[t]||t);
const fmt=s=>Number.isFinite(s)?`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`:'–:––';
const durations={};function trackDuration(src){src=String(src||'').trim();if(!src)return Promise.resolve(NaN);return durations[src]||(durations[src]=new Promise(res=>{const a=new Audio();a.preload='metadata';a.onloadedmetadata=()=>res(a.duration);a.onerror=()=>res(NaN);a.src=src}))}
function audioPreview(host,getSrc,getVolume){host.innerHTML='<div class="audioPreview"><button type="button" class="apPlay"><i>▶</i></button><div class="apBar"><span></span></div><small class="apTime">–:–– / –:––</small></div>';const audio=new Audio(),btn=host.querySelector('.apPlay'),bar=host.querySelector('.apBar'),fill=bar.firstElementChild,time=host.querySelector('.apTime');audio.preload='metadata';let raf=0,src='';const vol=()=>Math.max(0,Math.min(1,Number(getVolume())||0));const paint=()=>{cancelAnimationFrame(raf);const d=audio.duration;fill.style.width=(Number.isFinite(d)&&d>0?audio.currentTime/d*100:0)+'%';time.textContent=src?`${fmt(audio.currentTime)} / ${fmt(d)}`:L('Keine Datei','No file');btn.firstElementChild.textContent=audio.paused?'▶':'■';btn.disabled=!src;if(!audio.paused)raf=requestAnimationFrame(paint)};audio.onloadedmetadata=paint;audio.onplay=paint;audio.onpause=paint;audio.onended=()=>{audio.currentTime=0;paint()};audio.onerror=()=>{if(src)time.textContent=L('Datei nicht lesbar','File not readable')};btn.onclick=()=>{if(!src)return;if(audio.paused){audio.volume=vol();audio.play().catch(()=>{})}else{audio.pause();audio.currentTime=0}};bar.onpointerdown=ev=>{const d=audio.duration;if(!Number.isFinite(d))return;const r=bar.getBoundingClientRect();audio.currentTime=Math.max(0,Math.min(1,(ev.clientX-r.left)/r.width))*d;paint()};paint();return{refresh(){const next=String(getSrc()||'').trim();if(next!==src){audio.pause();src=next;if(src)audio.src=src;else{audio.removeAttribute('src');audio.load()}}audio.volume=vol();paint()},stop(){if(!audio.paused){audio.pause();audio.currentTime=0}}}}
function group(host,key,de,en,nodes){const d=document.createElement('details');d.className='group card';d.open=localStorage.getItem('w3bbrows3r-group-'+key)!=='closed';d.innerHTML=`<summary data-de="${de}" data-en="${en}">${L(de,en)}</summary><div class="groupBody"></div>`;const body=d.lastElementChild;nodes.filter(Boolean).forEach(n=>body.append(n));d.ontoggle=()=>localStorage.setItem('w3bbrows3r-group-'+key,d.open?'open':'closed');host.append(d);return d}
const lab=id=>q(id)&&q(id).closest('label');
/* element panel: sound fields + sections */
q('elFile').closest('label').insertAdjacentHTML('afterend','<label class="field type-sound"><span>Lautstärke (%)</span><div class="rangeRow"><input id="elVolume" type="range" min="0" max="100" value="80"><output id="elVolumeValue">80%</output></div></label><div id="elSoundPreview" class="field type-sound"></div><p class="muted type-sound">Kein sichtbarer Bereich: Der Sound spielt, sobald der Seitenauslöser auslöst (z. B. Follow), und läuft komplett durch. Die Länge wird automatisch erkannt.</p>');
const ef=q('elementFields');
group(ef,'general','Allgemein','General',[lab('elName'),lab('elZ')]);
group(ef,'layout','Position & Größe','Position & size',[q('elX').closest('.row')]);
group(ef,'content','Inhalt','Content',[lab('elText'),lab('elValueInsert'),lab('elSrc'),lab('elFile'),lab('elVolume'),q('elSoundPreview'),ef.querySelector('p.muted.type-sound'),ef.querySelector('p.muted.type-alert')]);
group(ef,'style','Darstellung','Appearance',[lab('elFont'),q('elSize').closest('.row'),q('elBgColor').closest('div'),lab('elShapeMode'),q('elGradientEnabled').closest('div')]);
group(ef,'trigger','Anzeige & Auslöser','Display & trigger',[lab('elVisibility'),q('scheduleFields'),q('durationField'),q('videoSpeedField'),q('effectFields'),q('effectSpeedField'),lab('elPlatform'),lab('elEvent'),q('chatCommandField'),q('automationRuleField'),q('giftFields')]);
const foot=document.createElement('div');foot.className='panelFoot';foot.append(q('deleteEl'));ef.append(foot);
/* page (global) panel */
const pf=q('pageFields');
lab('pageSoundVolume').insertAdjacentHTML('afterend','<div id="pageSoundPreview" class="field"></div><p class="muted">Der Seitensound läuft bei jedem eingeblendeten Element mit.</p>');
lab('pageName').insertAdjacentHTML('beforebegin','<label class="field"><span>OBS/Meld-URL</span><input id="pageLocalUrl" readonly></label>');group(pf,'page','Seite','Page',[lab('pageLocalUrl'),lab('pageName'),lab('pageSlug'),q('pageW').closest('.row')]);
group(pf,'background','Hintergrund','Background',[lab('pageBgColor'),lab('pageBgOpacity')]);
group(pf,'pageSound','Seitensound','Page sound',[lab('pageSoundEnabled'),lab('pageSoundSrc'),lab('pageSoundFile'),lab('pageSoundVolume'),q('pageSoundPreview'),q('pageSoundPreview').nextElementSibling]);
const elPreview=audioPreview(q('elSoundPreview'),()=>current()?.src,()=>(current()?.volume??80)/100);
const pagePreview=audioPreview(q('pageSoundPreview'),()=>q('pageSoundSrc').value,()=>(+q('pageSoundVolume').value||0)/100);
const pageVolumeLabel=()=>q('pageSoundVolumeValue').textContent=(q('pageSoundVolume').value||0)+'%';
/* visibility of sections and panels */
const shown=n=>!n.classList.contains('type-hidden')&&!n.classList.contains('hidden')&&getComputedStyle(n).display!=='none';
function refreshGroups(){ef.querySelectorAll('details.group').forEach(d=>d.hidden=![...d.lastElementChild.children].some(shown))}
let panelMode='element',lastSel=null;
function updatePanel(){if(!page)return;if(q('deckUrl'))q('deckUrl').value=(window.triggerBase||location.origin+'/api/trigger')+'/'+encodeURIComponent(oldSlug||page.slug);q('edSub').textContent=`${page.name||''} · /${page.slug||''}`;q('pageLocalUrl').value=localPageUrl();if(selected&&selected!==lastSel)panelMode='element';lastSel=selected;const el=selected?current():null,showPage=panelMode==='page';q('pageFields').classList.toggle('hidden',!showPage);ef.classList.toggle('hidden',showPage||!el);q('emptyHint').classList.toggle('hidden',showPage||!!el);q('pageSettingsBtn').classList.toggle('active',showPage);q('panelTitle').textContent=showPage?L('Seiteneinstellungen','Page settings'):el?`${typeIcon(el.type)} ${typeName(el.type)} · ${el.name||''}`:L('Kein Element ausgewählt','No element selected');q('emptyHintText').textContent=L('Klicke links auf eine Ebene oder direkt auf ein Element in der Vorschau. Seitenweite Einstellungen wie Größe, Hintergrund und Seitensound findest du oben über „⚙ Seite & Global“.','Click a layer on the left or an element in the preview. Page-wide settings such as size, background and page sound are available via “⚙ Page & global” above.');if(!showPage)pagePreview.stop();if(!el||el.type!=='sound')elPreview.stop();refreshGroups()}
q('pageSettingsBtn').onclick=()=>{panelMode=panelMode==='page'?'element':'page';updatePanel()};
const renderUiBase=render;render=function(){renderUiBase();if(page)page.elements.filter(e=>e.type==='sound').forEach(e=>{const n=q('stage').querySelector(`[data-id="${e.id}"]`);if(n)n.style.display='none'});updatePanel()};
const conditionalUiBase=conditionalFields;conditionalFields=function(e){conditionalUiBase(e);const sound=e.type==='sound';q('elX').closest('.row').classList.toggle('type-hidden',sound);if(sound){if(e.visibility!=='event'){e.visibility='event';q('elVisibility').value='event'}[lab('elVisibility'),q('durationField'),q('effectFields'),q('effectSpeedField'),q('videoSpeedField')].forEach(n=>n&&n.classList.add('type-hidden'))}else lab('elVisibility').classList.remove('type-hidden');q('scheduleFields').classList.toggle('type-hidden',e.visibility==='static');lab('elInterval').classList.toggle('type-hidden',e.visibility!=='timed');if(!q('elDelay').value)q('elDelay').value=0;refreshGroups()};
const fillUiBase=fillElement;fillElement=()=>{fillUiBase();const e=current();if(!e)return;q('elFile').accept=e.type==='sound'?'audio/*':e.type==='image'?'image/*':e.type==='video'?'video/*':'';q('elVolume').value=e.volume??80;q('elVolumeValue').textContent=Math.round(e.volume??80)+'%';if(e.type==='sound')elPreview.refresh();else elPreview.stop();refreshGroups()};
q('elVolume').oninput=()=>{const e=current();if(!e)return;e.volume=+q('elVolume').value;q('elVolumeValue').textContent=e.volume+'%';elPreview.refresh()};
const fillPageUiBase=fillPage;fillPage=()=>{fillPageUiBase();pageVolumeLabel();pagePreview.refresh()};
const pageUiRefresh=()=>{pageVolumeLabel();pagePreview.refresh()};pf.addEventListener('input',pageUiRefresh);const pageUploadBase=q('pageSoundFile').onchange;q('pageSoundFile').onchange=async()=>{await pageUploadBase();pageUiRefresh()};
/* layers: active row, type icon, click name to select, track length */
const renderLayersUiBase=renderLayers;renderLayers=function(){renderLayersUiBase();q('layers').querySelectorAll('.layer').forEach(row=>{const id=row.querySelector('[data-sel]')?.dataset.sel,e=id&&currentBy(id);if(!e)return;row.classList.toggle('active',id===selected);const name=row.querySelector(':scope>span');if(name){name.className='layerName';name.dataset.pick=id;name.title=e.name||'';name.insertAdjacentHTML('afterbegin',`<i>${typeIcon(e.type)}</i>`)}if(e.type==='sound'){const tag=document.createElement('small');tag.className='dur';tag.textContent='…';name&&name.after(tag);trackDuration(e.src).then(d=>tag.textContent=fmt(d))}})};
q('layers').addEventListener('click',ev=>{const pick=ev.target.closest('[data-pick]');if(pick){panelMode='element';selected=pick.dataset.pick;render();return}if(ev.target.closest('[data-sel]'))panelMode='element'},true);
/* stage: clicking an element opens its settings, clicking empty space deselects */
document.querySelector('.canvasWrap').addEventListener('pointerdown',ev=>{if(ev.target.closest('.el')){panelMode='element';lastSel=selected;updatePanel();return}if(selected){selected=null;render()}});
document.addEventListener('keydown',ev=>{if(ev.key!=='Escape'||ev.target.closest('input,textarea,select'))return;if(selected){selected=null;render()}else if(panelMode==='page'){panelMode='element';updatePanel()}});
Object.assign(translations,{'Auslöse-URL':'Trigger URL','URL kopieren':'Copy URL','Jetzt auslösen':'Trigger now','Startet die komplette Szene dieser Seite (alle Elemente mit „Bei Ereignis“, inklusive Sound). Im Stream Deck die Aktion „Website“ mit „Im Hintergrund aufrufen (GET)“ verwenden. Vorher speichern.':'Starts the whole scene of this page (all “On event” elements, including sound). In Stream Deck use the “Website” action with “Access in background (GET)”. Save first.','Startverzögerung (Sekunden)':'Start delay (seconds)'});
q('deckCopy').onclick=async()=>{await navigator.clipboard.writeText(q('deckUrl').value);q('status').textContent=L('Stream-Deck-URL kopiert ✓','Stream Deck URL copied ✓')};
q('deckFire').onclick=async()=>{const r=await fetch('/api/trigger/'+encodeURIComponent(oldSlug||page.slug),{cache:'no-store'}).then(r=>r.json()).catch(()=>({ok:false}));q('status').textContent=r.ok?L('Szene ausgelöst ✓ (in der Browserquelle sichtbar)','Scene triggered ✓ (visible in the browser source)'):L('Seite zuerst speichern','Save the page first')};
/* drag & drop of media files: upload to the server and create a fitting element at the drop point */
(()=>{const wrap=document.querySelector('.canvasWrap');const EXT={image:['png','jpg','jpeg','webp','gif','svg'],video:['mp4','webm'],sound:['mp3','wav','ogg','m4a','flac','aac']};
const kind=f=>{const t=String(f.type||''),x=(f.name.split('.').pop()||'').toLowerCase();if(t.startsWith('image/')||EXT.image.includes(x))return'image';if(t.startsWith('video/')||EXT.video.includes(x))return'video';if(t.startsWith('audio/')||EXT.sound.includes(x))return'sound';return''};
const label={image:['Bild','image'],video:['Video','video'],sound:['Sound','sound']};const hasFiles=ev=>[...(ev.dataTransfer?.types||[])].includes('Files');
const natural=(type,url)=>new Promise(res=>{if(type==='image'){const i=new Image();i.onload=()=>res([i.naturalWidth,i.naturalHeight]);i.onerror=()=>res(null);i.src=url}else if(type==='video'){const v=document.createElement('video');v.preload='metadata';v.muted=true;v.onloadedmetadata=()=>res([v.videoWidth,v.videoHeight]);v.onerror=()=>res(null);v.src=url}else res(null)});
let depth=0;const show=on=>wrap.classList.toggle('dropActive',on);
document.addEventListener('dragenter',ev=>{if(!hasFiles(ev))return;ev.preventDefault();depth++;show(true)});
document.addEventListener('dragleave',ev=>{if(!hasFiles(ev))return;depth=Math.max(0,depth-1);if(!depth)show(false)});
document.addEventListener('dragover',ev=>{if(!hasFiles(ev))return;ev.preventDefault();ev.dataTransfer.dropEffect=page?'copy':'none'});
document.addEventListener('drop',async ev=>{if(!hasFiles(ev))return;ev.preventDefault();depth=0;show(false);if(!page)return;
const files=[...ev.dataTransfer.files];const st=q('stage').getBoundingClientRect(),sc=st.width/(page.width||1920)||1;const onStage=ev.clientX>=st.left&&ev.clientX<=st.right&&ev.clientY>=st.top&&ev.clientY<=st.bottom;
let px=onStage?(ev.clientX-st.left)/sc:(page.width||1920)/2,py=onStage?(ev.clientY-st.top)/sc:(page.height||1080)/2;const done=[],bad=[];
for(const f of files){const type=kind(f);if(!type){bad.push(f.name);continue}
if(f.size>50*1024*1024){bad.push(f.name+' (>50 MB)');continue}
q('status').textContent=L('Lade hoch: ','Uploading: ')+f.name+' …';
const d=await fetch('/api/upload?filename='+encodeURIComponent(f.name),{method:'POST',body:f}).then(r=>r.json()).catch(()=>({ok:false}));
if(!d.ok){bad.push(f.name);continue}
const size=await natural(type,d.url);document.querySelector(`[data-add="${type}"]`).click();await new Promise(r=>setTimeout(r,0));const e=current();if(!e||e.type!==type)continue;
e.src=d.url;e.name=f.name.replace(/\.[^.]+$/,'')||label[type][0];
if(type!=='sound'){const W=page.width||1920,H=page.height||1080;let [w,h]=size&&size[0]&&size[1]?size:[e.w,e.h];const fit=Math.min(1,W/w,H/h);w=Math.round(w*fit);h=Math.round(h*fit);
e.w=w;e.h=h;e.x=Math.round(Math.max(0,Math.min(W-w,px-w/2)));e.y=Math.round(Math.max(0,Math.min(H-h,py-h/2)));px+=40;py+=40}
panelMode='element';render();done.push(f.name+' → '+L(label[type][0],label[type][1]))}
q('status').textContent=(done.length?L('Eingefügt: ','Added: ')+done.join(', ')+'. '+L('Speichern nicht vergessen.','Remember to save.'):'')+(bad.length?' '+L('Nicht unterstützt/fehlgeschlagen: ','Not supported/failed: ')+bad.join(', '):'')});
})();
/* layers: eye toggle (hidden layers are left out of the editor stage and the browser source), drag to reorder, arrows swap with the neighbour */
(()=>{const EYE='<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/></svg>',EYE_OFF='<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.9 17.9A10.4 10.4 0 0 1 12 19c-7 0-11-7-11-7a19.8 19.8 0 0 1 5.1-5.9M9.9 4.2A9.6 9.6 0 0 1 12 4c7 0 11 7 11 7a19.9 19.9 0 0 1-2.2 3.2M14.1 14.1a3 3 0 1 1-4.2-4.2"/><path d="M1 1l22 22"/></svg>';
const ordered=()=>page.elements.map((e,i)=>[e,i]).sort((a,b)=>(b[0].z-a[0].z)||(b[1]-a[1])).map(x=>x[0]);
function applyOrder(list){const n=list.length;list.forEach((e,i)=>e.z=n-i)}
function moveLayer(id,to){const list=ordered(),from=list.findIndex(e=>e.id===id);if(from<0)return;to=Math.max(0,Math.min(list.length-1,to));if(from===to)return;const [e]=list.splice(from,1);list.splice(to,0,e);applyOrder(list);render()}
const renderHideBase=render;render=function(){renderHideBase.apply(this,arguments);if(!page)return;page.elements.forEach(e=>{const n=q('stage').querySelector('.el[data-id="'+CSS.escape(e.id)+'"]');if(n)n.classList.toggle('layerOff',!!e.hidden)})};
let dragId=null;
const renderLayersOrderBase=renderLayers;renderLayers=function(){renderLayersOrderBase.apply(this,arguments);q('layers').querySelectorAll('.layer').forEach(row=>{const id=row.querySelector('[data-sel]')?.dataset.sel,e=id&&currentBy(id);if(!e)return;row.dataset.layer=id;row.draggable=true;row.classList.toggle('off',!!e.hidden);
const eye=document.createElement('button');eye.type='button';eye.className='layerEye';eye.innerHTML=e.hidden?EYE_OFF:EYE;eye.title=e.hidden?L('Ebene einblenden','Show layer'):L('Ebene ausblenden (auch in der Browserquelle)','Hide layer (also in the browser source)');eye.onclick=ev=>{ev.stopPropagation();e.hidden=!e.hidden;render()};row.prepend(eye);
const up=row.querySelector('[data-up]'),down=row.querySelector('[data-down]');if(up){up.title=L('Eine Ebene nach oben','Move up one layer');up.onclick=()=>moveLayer(id,ordered().findIndex(x=>x.id===id)-1)}if(down){down.title=L('Eine Ebene nach unten','Move down one layer');down.onclick=()=>moveLayer(id,ordered().findIndex(x=>x.id===id)+1)}})};
const box=q('layers');const clear=()=>box.querySelectorAll('.dropAbove,.dropBelow,.dragging').forEach(n=>n.classList.remove('dropAbove','dropBelow','dragging'));
box.addEventListener('dragstart',ev=>{const row=ev.target.closest?.('.layer');if(!row||!row.dataset.layer)return;dragId=row.dataset.layer;ev.dataTransfer.effectAllowed='move';ev.dataTransfer.setData('text/x-w3b-layer',dragId);row.classList.add('dragging')});
box.addEventListener('dragover',ev=>{if(!dragId)return;ev.preventDefault();ev.dataTransfer.dropEffect='move';const row=ev.target.closest('.layer');box.querySelectorAll('.dropAbove,.dropBelow').forEach(n=>n.classList.remove('dropAbove','dropBelow'));if(!row||row.dataset.layer===dragId)return;const r=row.getBoundingClientRect();row.classList.add(ev.clientY<r.top+r.height/2?'dropAbove':'dropBelow')});
box.addEventListener('drop',ev=>{if(!dragId)return;ev.preventDefault();ev.stopPropagation();const row=ev.target.closest('.layer');const id=dragId;dragId=null;clear();if(!row||row.dataset.layer===id)return;const list=ordered(),from=list.findIndex(x=>x.id===id);let to=list.findIndex(x=>x.id===row.dataset.layer);const r=row.getBoundingClientRect();if(ev.clientY>=r.top+r.height/2)to++;if(from<to)to--;moveLayer(id,to);selected=id;panelMode='element';render()});
box.addEventListener('dragend',()=>{dragId=null;clear()});
if(page)render();
})();
/* videos: display duration follows the original video length until the user types a duration */
(()=>{const lengths={};const videoLength=src=>{src=String(src||'').trim();if(!src)return Promise.resolve(NaN);return lengths[src]||(lengths[src]=new Promise(res=>{const v=document.createElement('video');v.preload='metadata';v.muted=true;v.onloadedmetadata=()=>res(Number(v.duration));v.onerror=()=>res(NaN);setTimeout(()=>res(NaN),20000);v.src=src}))};
const secs=len=>Math.ceil(len*10)/10,fmt=n=>String(n).replace('.',language==='en'?'.':',');
q('durationField').insertAdjacentHTML('beforeend','<div id="videoLengthHint" class="videoLengthHint type-video"><span id="videoLengthText"></span><button type="button" id="videoLengthUse" class="secondary"></button></div>');
function hint(e){const box=q('videoLengthHint');if(!e||e.type!=='video'){box.hidden=true;return}box.hidden=false;const btn=q('videoLengthUse');videoLength(e.src).then(len=>{if(current()!==e)return;if(!Number.isFinite(len)){q('videoLengthText').textContent=e.src?L('Videolänge wird ermittelt …','Reading video length …'):'';btn.hidden=true;return}
q('videoLengthText').textContent=e.durationAuto?L('Automatisch: Originallänge ','Automatic: original length ')+fmt(secs(len))+' s':L('Originallänge: ','Original length: ')+fmt(secs(len))+' s';btn.hidden=!!e.durationAuto;btn.textContent=L('Originallänge verwenden','Use original length')})}
function sync(){if(!page)return;page.elements.forEach(e=>{if(e.type!=='video'||!e.durationAuto||!e.src)return;videoLength(e.src).then(len=>{if(!Number.isFinite(len)||!e.durationAuto)return;const s=secs(len);if(e.duration!==s){e.duration=s;if(current()===e)q('elDuration').value=s}})});hint(current())}
const renderLenBase=render;render=function(){renderLenBase.apply(this,arguments);sync()};
q('elDuration').addEventListener('input',()=>{const e=current();if(e&&e.type==='video'&&e.durationAuto){e.durationAuto=false;hint(e)}});
q('videoLengthUse').onclick=()=>{const e=current();if(!e)return;e.durationAuto=true;sync()};
document.addEventListener('click',ev=>{if(ev.target?.dataset?.add!=='video')return;setTimeout(()=>{const e=current();if(e&&e.type==='video'){e.durationAuto=true;sync()}},0)},true);
for(const id of ['elSrc','elFile'])q(id)?.addEventListener('change',()=>setTimeout(sync,50));
Object.assign(translations,{'Video an Anzeigedauer anpassen':'Fit video to display duration'});
if(page)sync();
})();
/* editor preview: real video frame on the stage, play button plays video/sound right here (no output tab) */
(()=>{let playing=null;
const frameAt=d=>Math.min(Math.max(0,d-0.05),Math.max(0.5,d*0.25));
function showFrame(v){if(v.autoplay)return;v.preload='auto';const seek=()=>{if(!v.paused)return;const d=Number(v.duration);if(Number.isFinite(d)&&d>0)v.currentTime=frameAt(d)};if(v.readyState>=1)seek();else v.addEventListener('loadedmetadata',seek,{once:true})}
function mark(){q('layers').querySelectorAll('[data-layer-test]').forEach(b=>{const on=!!playing&&playing.id===b.dataset.layerTest;b.textContent=on?'■':'▶';b.classList.toggle('playing',on);const e=currentBy(b.dataset.layerTest);if(e&&['video','sound'].includes(e.type))b.title=on?L('Vorschau stoppen','Stop preview'):L('Hier im Editor abspielen','Play here in the editor')})}
function stop(){if(!playing)return;const p=playing;playing=null;try{p.media.pause()}catch(_){}if(p.kind==='video'){p.media.muted=true;showFrame(p.media)}mark()}
const renderPrevBase=render;render=function(){if(playing&&playing.kind==='video')stop();renderPrevBase.apply(this,arguments);q('stage').querySelectorAll('.el video').forEach(showFrame);setTimeout(mark,0)};
q('layers').addEventListener('click',ev=>{const b=ev.target.closest('[data-layer-test]');if(!b)return;const e=currentBy(b.dataset.layerTest);if(!e||!['video','sound'].includes(e.type))return;ev.preventDefault();ev.stopImmediatePropagation();
if(playing&&playing.id===e.id){stop();return}stop();if(!e.src){q('status').textContent=L('Keine Datei hinterlegt.','No file set.');return}
if(e.type==='video'){const v=q('stage').querySelector('.el[data-id="'+CSS.escape(e.id)+'"] video');if(!v)return;v.loop=false;v.currentTime=0;v.muted=!e.audio;v.volume=Math.max(0,Math.min(1,Number(e.volume??80)/100));v.playbackRate=(window.w3FitRate?window.w3FitRate(v,e):1);v.onended=()=>{if(playing&&playing.media===v)stop()};playing={id:e.id,media:v,kind:'video'};v.play().catch(()=>{v.muted=true;v.play().catch(()=>{})})}
else{const a=new Audio(e.src);a.volume=Math.max(0,Math.min(1,Number(e.volume??80)/100));a.onended=()=>{if(playing&&playing.media===a)stop()};playing={id:e.id,media:a,kind:'sound'};a.play().catch(()=>stop())}
mark()},true);
if(page)render();
})();
/* video sound switch, crop frame shrinks to the visible area, Shift snapping */
(()=>{
/* --- sound of videos --- */
const volLabel=q('elVolume').closest('label');volLabel.classList.add('type-video');
volLabel.insertAdjacentHTML('beforebegin','<label class="field type-video" id="elAudioField"><span>'+L('Ton des Videos','Video sound')+'</span><select id="elAudio"><option value="no">'+L('Stumm','Muted')+'</option><option value="yes">'+L('Mit Ton abspielen','Play with sound')+'</option></select></label>');
const audioUi=e=>volLabel.classList.toggle('audioOff',!!e&&e.type==='video'&&!e.audio);
const fillAudioBase=fillElement;fillElement=function(){const r=fillAudioBase.apply(this,arguments);const e=current();if(e){q('elAudio').value=e.audio?'yes':'no';audioUi(e)}return r};
const setAudio=()=>{const e=current();if(!e)return;e.audio=q('elAudio').value==='yes';audioUi(e)};q('elAudio').addEventListener('input',setAudio);q('elAudio').addEventListener('change',setAudio);
/* --- crop: outside crop mode the element frame is the visible (cropped) area --- */
const hasCrop=c=>c.left>0||c.right>0||c.top>0||c.bottom>0;
function fit(e){const c=mediaCrop(e);if(!hasCrop(c)){e.cropFit=false;return}const w=e.w,h=e.h;e.x+=w*c.left/100;e.y+=h*c.top/100;e.w=w*(100-c.left-c.right)/100;e.h=h*(100-c.top-c.bottom)/100;e.cropFit=true}
function unfit(e){const c=mediaCrop(e);e.w=e.w/((100-c.left-c.right)/100);e.h=e.h/((100-c.top-c.bottom)/100);e.x-=e.w*c.left/100;e.y-=e.h*c.top/100;e.cropFit=false}
function fields(e){if(current()!==e)return;q('elX').value=Math.round(e.x);q('elY').value=Math.round(e.y);q('elW').value=Math.round(e.w);q('elH').value=Math.round(e.h)}
function applyDom(e){const el=q('stage').querySelector('.el[data-id="'+CSS.escape(e.id)+'"]');if(!el)return;Object.assign(el.style,{left:e.x+'px',top:e.y+'px',width:e.w+'px',height:e.h+'px'});const m=el.querySelector('img,video');if(m)m.style.cssText='clip-path:'+cropClip(e)+';'+cropFrame(e);fields(e)}
function syncCrop(dom){if(!page)return;page.elements.forEach(e=>{if(!['image','video'].includes(e.type))return;if(e.id===cropModeId){if(e.cropFit){unfit(e);if(dom)applyDom(e)}}else if(!e.cropFit&&hasCrop(mediaCrop(e))){fit(e);if(dom)applyDom(e)}else if(e.cropFit&&!hasCrop(mediaCrop(e)))e.cropFit=false})}
/* --- Shift snapping --- */
const clearGuides=()=>q('stage').querySelectorAll('.snapGuide').forEach(n=>n.remove());
function guide(axis,pos){const g=document.createElement('i');g.className='snapGuide '+axis;const t=Math.max(1,2/(editorScale||1));if(axis==='v')Object.assign(g.style,{left:(pos-t/2)+'px',width:t+'px'});else Object.assign(g.style,{top:(pos-t/2)+'px',height:t+'px'});q('stage').append(g)}
function targets(e){const xs=[0,page.width/2,page.width],ys=[0,page.height/2,page.height];page.elements.forEach(o=>{if(o===e||o.hidden||o.type==='sound')return;xs.push(o.x,o.x+o.w/2,o.x+o.w);ys.push(o.y,o.y+o.h/2,o.y+o.h)});return {xs,ys}}
function best(anchors,cands,tol){let r=null;for(const a of anchors)for(const c of cands){const d=c-a;if(Math.abs(d)<=tol&&(!r||Math.abs(d)<Math.abs(r.d)))r={d,c}}return r}
function snap(el,e){clearGuides();const tol=12/(editorScale||1),{xs,ys}=targets(e),d=action.resize;
if(!d){const sx=best([e.x,e.x+e.w/2,e.x+e.w],xs,tol),sy=best([e.y,e.y+e.h/2,e.y+e.h],ys,tol);if(sx){e.x+=sx.d;guide('v',sx.c)}if(sy){e.y+=sy.d;guide('h',sy.c)}}
else if(!(e.type==='circle'&&e.shapeMode==='circle')){let s;if(d.includes('e')&&(s=best([e.x+e.w],xs,tol))){e.w+=s.d;guide('v',s.c)}if(d.includes('w')&&(s=best([e.x],xs,tol))){e.x+=s.d;e.w-=s.d;guide('v',s.c)}if(d.includes('s')&&(s=best([e.y+e.h],ys,tol))){e.h+=s.d;guide('h',s.c)}if(d.includes('n')&&(s=best([e.y],ys,tol))){e.y+=s.d;e.h-=s.d;guide('h',s.c)}}
e.x=Math.max(0,e.x);e.y=Math.max(0,e.y);e.w=Math.max(20,e.w);e.h=Math.max(20,e.h);Object.assign(el.style,{left:e.x+'px',top:e.y+'px',width:e.w+'px',height:e.h+'px'});fields(e)}
function wireSnap(){q('stage').querySelectorAll('.el').forEach(el=>{const base=el.onpointermove;if(!base||el.dataset.snap)return;el.dataset.snap='1';el.onpointermove=ev=>{base(ev);if(!action||action.gradientPoint||action.crop||selected!==el.dataset.id)return;if(ev.shiftKey)snap(el,current());else clearGuides()};el.addEventListener('pointerup',clearGuides);el.addEventListener('pointercancel',clearGuides)})}
/* --- hook into the editor --- */
const renderSnapBase=render;render=function(){syncCrop(false);renderSnapBase.apply(this,arguments);wireSnap()};
const renderLayersCropBase=renderLayers;renderLayers=function(){const r=renderLayersCropBase.apply(this,arguments);syncCrop(true);return r};
q('layers').insertAdjacentHTML('afterend','<p class="muted snapHint">'+L('Tipp: Beim Ziehen oder Skalieren Shift halten, dann rastet das Element an Seitenmitte, Rändern und anderen Elementen ein.','Tip: hold Shift while dragging or resizing to snap to the page centre, edges and other elements.')+'</p>');
if(page)render();
})();
/* font weight: missing value means normal */
(()=>{Object.assign(translations,{'Schriftstärke':'Font weight','Fett':'Bold'});const base=fillElement;fillElement=function(){const r=base.apply(this,arguments);const e=current();if(e)q('elWeight').value=e.fontWeight==='bold'?'bold':'normal';return r}})();
/* text fitting: whole words only, font shrinks only as much as needed (also live while resizing) */
(()=>{function fitText(el,max){const s=el&&el.querySelector(':scope>span');if(!s||!el.clientWidth||!el.clientHeight)return;max=Number(max)||40;el.style.fontSize=max+'px';const ok=()=>s.scrollWidth<=s.clientWidth+1&&s.scrollHeight<=el.clientHeight+1;if(ok())return;let lo=4,hi=max;for(let i=0;i<16&&hi-lo>0.2;i++){const mid=(lo+hi)/2;el.style.fontSize=mid+'px';if(ok())lo=mid;else hi=mid}el.style.fontSize=Math.floor(lo*10)/10+'px'}
const fitOne=el=>{const e=page&&page.elements.find(x=>x.id===el.dataset.id);if(e&&['text','alert'].includes(e.type))fitText(el,e.fontSize)};
const ro=new ResizeObserver(list=>list.forEach(x=>fitOne(x.target)));
const fitAll=()=>{ro.disconnect();q('stage').querySelectorAll('.el').forEach(el=>{fitOne(el);const e=page&&page.elements.find(x=>x.id===el.dataset.id);if(e&&['text','alert'].includes(e.type))ro.observe(el)})};
const renderFitBase=render;render=function(){renderFitBase.apply(this,arguments);if(page)fitAll()};
document.fonts&&document.fonts.ready.then(()=>{if(page)fitAll()});
if(page)fitAll();
})();
/* new sound elements */
document.addEventListener('click',ev=>{if(ev.target?.dataset?.add!=='sound')return;setTimeout(()=>{const e=current();if(e&&e.type==='sound'){Object.assign(e,{name:'Sound',text:'',w:420,h:90,volume:80,visibility:'event'});render()}},0)},true);
/* language switch for labels created here */
q('language').addEventListener('change',()=>{document.querySelectorAll('[data-en]').forEach(n=>n.textContent=language==='en'?n.dataset.en:n.dataset.de);updatePanel();if(page&&q('layers').children.length)renderLayers()});
if(localStorage.getItem('w3bbrows3r-group-pageTrigger')==='closed')q('pageTriggerGroup').open=false;q('pageTriggerGroup').ontoggle=()=>localStorage.setItem('w3bbrows3r-group-pageTrigger',q('pageTriggerGroup').open?'open':'closed');if(language==='en')document.querySelectorAll('[data-en]').forEach(n=>n.textContent=n.dataset.en);
})();
'''


def _patch(source: str, old: str, new: str) -> str:
    if source.count(old) != 1:
        raise RuntimeError(f"w3brows3r UI patch anchor not unique: {old[:60]!r}")
    return source.replace(old, new)


MENU_HTML = _patch(MENU_HTML, "</style>", THEME_CSS + MENU_CSS + "</style>" + THEME_JS)
EDITOR_HTML = _patch(EDITOR_HTML, ".type-hidden{display:none!important}</style>", ".type-hidden{display:none!important}</style><link rel=\"stylesheet\" href=\"/static/css/app.css\"><style>" + EDITOR_CSS + "</style>" + THEME_JS)
EDITOR_HTML = _patch(EDITOR_HTML, '<button data-add="alert">+ Alert</button></div>', '<button data-add="alert">+ Alert</button><button data-add="sound">+ Sound</button></div>')
EDITOR_HTML = _patch(EDITOR_HTML, '<label class="field type-image type-video"><span>Bild-/Video-URL</span>', '<label class="field type-image type-video type-sound"><span>Datei-URL</span>')
EDITOR_HTML = _patch(EDITOR_HTML, '<label class="field type-image type-video"><span>Datei hochladen</span>', '<label class="field type-image type-video type-sound"><span>Datei hochladen</span>')
EDITOR_HTML = _patch(EDITOR_HTML, '<span>Lautstärke (%)</span><input id="pageSoundVolume" type="number" min="0" max="100">', '<span>Lautstärke (%)</span><div class="rangeRow"><input id="pageSoundVolume" type="range" min="0" max="100"><output id="pageSoundVolumeValue">80%</output></div>')
EDITOR_HTML = _patch(EDITOR_HTML, "['text','alert','image','video','rectangle','circle'].map(name=>'.type-'+name)", "['text','alert','image','video','rectangle','circle','sound'].map(name=>'.type-'+name)")
EDITOR_HTML = _patch(EDITOR_HTML, "function content(e){if(e.type==='image')", "function content(e){if(e.type==='sound')return `<span class=\"soundTile\">♪ ${(e.name||'Sound').replaceAll('<','&lt;')}</span>`;if(e.type==='image')")
EDITOR_HTML = _patch(EDITOR_HTML, "addEventListener('resize',()=>render());loadFonts().then(load);", "addEventListener('resize',()=>render());" + EDITOR_UI_JS + "loadFonts().then(load);")

# Browser sources are used by OBS/Meld on this PC: always show/copy the local
# plugin URL, even when the manager itself is opened through another domain.
MENU_HTML = _patch(MENU_HTML, "const pageUrl=p=>location.origin+'/w3bbrows3r/'+p.slug;", "const pageUrl=p=>location.origin+'/w3bbrows3r/'+p.slug;let localBaseUrl='';const localUrl=p=>(localBaseUrl||location.origin+'/w3bbrows3r')+'/'+encodeURIComponent(p.slug);")
MENU_HTML = _patch(MENU_HTML, "pages=(await fetch('/api/pages',{cache:'no-store'}).then(r=>r.json())).pages||[];", "const pageData=await fetch('/api/pages',{cache:'no-store'}).then(r=>r.json());localBaseUrl=pageData.baseUrl||'';pages=pageData.pages||[];")
MENU_HTML = _patch(MENU_HTML, '<div class="url">${pageUrl(p)}</div>', '<div class="url">${localUrl(p)}</div>')
MENU_HTML = _patch(MENU_HTML, "await navigator.clipboard.writeText(pageUrl({slug:b.dataset.copy}))", "await navigator.clipboard.writeText(localUrl({slug:b.dataset.copy}))")
EDITOR_HTML = _patch(EDITOR_HTML, "q('pageFields').append(panel);", "(document.getElementById('pageTriggerHost')||q('pageFields')).append(panel);")
EDITOR_HTML = _patch(EDITOR_HTML, "pages=d.pages||[];", "pages=d.pages||[];window.localBaseUrl=d.baseUrl||'';window.triggerBase=d.triggerBase||'';")
EDITOR_HTML = _patch(EDITOR_HTML, "const url=()=>location.origin+'/w3bbrows3r/'+page.slug;", "const url=()=>location.origin+'/w3bbrows3r/'+page.slug,localPageUrl=()=>(window.localBaseUrl||location.origin+'/w3bbrows3r')+'/'+encodeURIComponent(page.slug);")
EDITOR_HTML = _patch(EDITOR_HTML, "q('copy').onclick=async()=>{await navigator.clipboard.writeText(url());", "q('copy').onclick=async()=>{await navigator.clipboard.writeText(localPageUrl());")

PAGE_SOUND_JS = r'''const soundVolume=e=>Math.max(0,Math.min(1,Number(e.volume??80)/100)),soundOf=e=>document.querySelector('#e-'+CSS.escape(e.id)+' audio');
const renderSoundBase=render;render=function(){renderSoundBase();page.elements.filter(e=>e.type==='sound').forEach(e=>{const a=soundOf(e);if(!a)return;a.volume=soundVolume(e);a.loop=e.visibility==='static';if(e.visibility==='static')a.play().catch(()=>{})})};
const hideSoundBase=hide;hide=function(e){hideSoundBase(e);if(e.type!=='sound')return;const a=soundOf(e);if(a){a.pause();a.currentTime=0}};
const showSoundBase=show;show=function(e,d={}){showSoundBase(e,d);if(e.type!=='sound')return;const a=soundOf(e);if(!a)return;clearTimeout(timers[e.id]);a.loop=false;a.volume=soundVolume(e);a.currentTime=0;a.onended=()=>hide(e);a.play().catch(()=>hide(e))};
'''
PAGE_HTML = _patch(PAGE_HTML, "function base(e){if(e.type==='image')", "function base(e){if(e.type==='sound')return `<audio src=\"${e.src||''}\" preload=\"auto\"></audio>`;if(e.type==='image')")
PAGE_HTML = _patch(PAGE_HTML, "poll()}init();", "poll()}" + PAGE_SOUND_JS + "init();")


# Page manager in the dashboard look (Plattformen-style cards). Replaces the legacy menu markup.
MENU_HTML = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>w3bbrows3r</title><link rel="stylesheet" href="/static/css/app.css"><style>
html,body{overflow:hidden;height:100%}.content{position:relative;z-index:1;height:100%;overflow:auto;max-width:1240px;margin:0 auto}
.top h2{margin:0}.top .sub{color:var(--muted)}.topActions select{width:auto;min-width:110px}
.w3bCreate{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;align-items:end;margin-bottom:14px}.w3bCreate label{display:block}
.w3bCreate h3{grid-column:1/-1;margin-bottom:2px}
.pfCard .pfHead{cursor:default;grid-template-columns:42px minmax(0,1fr) auto}.pfCard .pfHead:hover{background:none}
.pfIcon svg{width:24px;height:24px;fill:none;stroke:var(--cyan);stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round;filter:drop-shadow(0 0 6px color-mix(in srgb,var(--cyan) 50%,transparent))}
.pfTitle small{user-select:all}
.w3bActions{padding:12px 18px 14px;border-top:1px solid color-mix(in srgb,var(--line) 55%,transparent)}
.w3bActions.btnLine{margin-top:0}
.pfCard .btnLine > .w3bEdit{--ico:var(--ico-save)}.pfCard .btnLine > .w3bOpen{--ico:var(--ico-ext)}.pfCard .btnLine > .w3bCopy{--ico:var(--ico-login)}.pfCard .btnLine > .w3bDelete{--ico:var(--ico-logout);margin-left:auto}.pfCard .btnLine > .w3bDeck{--ico:var(--ico-login)}.pfCard .btnLine > .w3bFire{--ico:var(--ico-test)}body main.content:not(#_):not(#_){overflow-x:hidden;overflow-y:auto}
.w3bEmpty{padding:28px;text-align:center;color:var(--muted)}
@media(max-width:640px){.w3bCreate{grid-template-columns:1fr}.pfCard .btnLine > .w3bDelete{margin-left:0}}
</style>THEME_JS_PLACEHOLDER</head><body><main class="content">
<div class="top"><div><h2>w3bbrows3r</h2><div class="sub" id="subtitle"></div></div><div class="topActions"><select id="language"><option value="de">Deutsch</option><option value="en">English</option></select></div></div>
<section class="card w3bCreate"><h3 id="createTitle"></h3><label><div id="nameLabel"></div><input id="name" maxlength="100"></label><button id="create" type="button"></button></section>
<div class="pfToolbar"><span class="small" id="summary"></span></div>
<div id="pages"></div></main><script>
const q=id=>document.getElementById(id);let language=localStorage.getItem('w3bbrows3r-language')||((navigator.language||'de').toLowerCase().startsWith('de')?'de':'en'),pages=[],localBaseUrl='',triggerBase='';const L=(de,en)=>language==='en'?en:de;
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const slug=n=>n.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,64)||'seite';
const pageUrl=p=>location.origin+'/w3bbrows3r/'+encodeURIComponent(p.slug),localUrl=p=>(localBaseUrl||location.origin+'/w3bbrows3r')+'/'+encodeURIComponent(p.slug);
const icon='<svg viewBox="0 0 24 24"><rect x="2.5" y="3.5" width="19" height="17" rx="2"/><path d="M2.5 8h19"/><circle cx="5.5" cy="5.8" r=".6"/><circle cx="8" cy="5.8" r=".6"/><rect x="6" y="11" width="6" height="6" rx="1"/><path d="M14.5 12h4M14.5 15h3"/></svg>';
const platformName=p=>({all:L('Alle Plattformen','All platforms'),twitch:'Twitch',tiktok:'TikTok',youtube:'YouTube',kick:'Kick'}[p]||p);
const eventName=e=>String(e||'').replace(/_/g,' ');
function badges(p){const out=[],t=p.trigger,n=(p.elements||[]).length;if(t)out.push(`<span class="pfBadge ok">${esc(platformName(t.platform))} · ${esc(t.event==='command_executed'?(t.chatCommand||L('Chatbefehl','Chat command')):eventName(t.event))}</span>`);out.push(`<span class="pfBadge dim">${n} ${n===1?L('Element','element'):L('Elemente','elements')}</span>`);if(p.sound&&p.sound.enabled&&p.sound.src)out.push(`<span class="pfBadge dim">♪ ${L('Sound','Sound')}</span>`);return out.join('')}
function labels(){document.documentElement.lang=language;q('language').value=language;q('subtitle').textContent=L('Browserseiten für OBS und Meld anlegen, bearbeiten und als Browserquelle einbinden.','Create and edit browser pages and add them to OBS or Meld as browser sources.');q('createTitle').textContent=L('Neue Browserseite','New browser page');q('nameLabel').textContent=L('Name','Name');q('name').placeholder=L('z. B. TwitchFollow','e.g. TwitchFollow');q('create').textContent=L('Seite anlegen','Create page');render()}
q('language').onchange=()=>{language=q('language').value;localStorage.setItem('w3bbrows3r-language',language);labels()};
function render(){q('summary').innerHTML=`<span class="pfDot ${pages.length?'ok':''}"></span> ${pages.length} ${pages.length===1?L('Seite','page'):L('Seiten','pages')} · ${L('Links direkt als Browserquelle in OBS/Meld eintragen','Use the links directly as OBS/Meld browser sources')}`;if(!pages.length){q('pages').innerHTML=`<section class="card w3bEmpty">${L('Noch keine Seiten vorhanden.','No pages created yet.')}</section>`;return}
q('pages').innerHTML=pages.map(p=>`<section class="card platformCard pfCard pf-ok" data-slug="${esc(p.slug)}"><div class="pfHead"><span class="pfIcon">${icon}</span><span class="pfTitle"><b>${esc(p.name)}</b><small title="${esc(localUrl(p))}">${esc(localUrl(p))}</small></span><span class="pfBadges">${badges(p)}</span></div><div class="btnLine w3bActions"><button type="submit" class="w3bEdit" data-edit="${esc(p.slug)}">${L('Bearbeiten','Edit')}</button><button type="button" class="secondary w3bOpen" data-open="${esc(p.slug)}">${L('Öffnen','Open')}</button><button type="button" class="secondary w3bCopy" data-copy="${esc(p.slug)}">${L('URL kopieren','Copy URL')}</button><button type="button" class="secondary w3bDeck" data-deck="${esc(p.slug)}">${L('Stream-Deck-URL','Stream Deck URL')}</button><button type="button" class="secondary w3bFire" data-fire="${esc(p.slug)}">${L('Auslösen','Trigger')}</button><button type="button" class="disconnect w3bDelete" data-delete="${esc(p.slug)}">${L('Löschen','Delete')}</button></div></section>`).join('');
q('pages').querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>{location.href='/w3bbrows3r/'+encodeURIComponent(b.dataset.edit)+'?edit=1'});
q('pages').querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>window.open(pageUrl({slug:b.dataset.open}),'_blank'));
q('pages').querySelectorAll('[data-copy]').forEach(b=>b.onclick=async()=>{await navigator.clipboard.writeText(localUrl({slug:b.dataset.copy}));b.textContent=L('Kopiert ✓','Copied ✓');setTimeout(()=>b.textContent=L('URL kopieren','Copy URL'),1600)});
q('pages').querySelectorAll('[data-deck]').forEach(b=>b.onclick=async()=>{await navigator.clipboard.writeText((triggerBase||location.origin+'/api/trigger')+'/'+encodeURIComponent(b.dataset.deck));b.textContent=L('Kopiert ✓','Copied ✓');setTimeout(()=>b.textContent=L('Stream-Deck-URL','Stream Deck URL'),1600)});q('pages').querySelectorAll('[data-fire]').forEach(b=>b.onclick=async()=>{const r=await fetch('/api/trigger/'+encodeURIComponent(b.dataset.fire),{cache:'no-store'}).then(r=>r.json()).catch(()=>({ok:false}));b.textContent=r.ok?L('Ausgelöst ✓','Triggered ✓'):L('Fehler','Error');setTimeout(()=>b.textContent=L('Auslösen','Trigger'),1600)});q('pages').querySelectorAll('[data-delete]').forEach(b=>b.onclick=async()=>{const p=pages.find(x=>x.slug===b.dataset.delete);if(!confirm(L(`Seite „${p.name}“ wirklich löschen?`,`Really delete page “${p.name}”?`)))return;await fetch('/api/page/'+encodeURIComponent(p.slug)+'/delete',{method:'POST'});await load()})}
async function load(){const d=await fetch('/api/pages',{cache:'no-store'}).then(r=>r.json());localBaseUrl=d.baseUrl||'';triggerBase=d.triggerBase||'';pages=d.pages||[];render()}
q('create').onclick=async()=>{const name=q('name').value.trim();if(!name)return;q('create').disabled=true;const page={slug:slug(name),name,width:1920,height:1080,background:'rgba(0,0,0,0)',trigger:{platform:'all',event:'command_executed',chatCommand:''},elements:[]};const d=await fetch('/api/page',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page})}).then(r=>r.json());q('create').disabled=false;if(!d.ok){alert(d.error||L('Seite konnte nicht angelegt werden.','Page could not be created.'));return}q('name').value='';await load()};
q('name').onkeydown=e=>{if(e.key==='Enter')q('create').click()};labels();load();addEventListener('focus',()=>load().catch(()=>{}));
</script></body></html>""".replace("THEME_JS_PLACEHOLDER", THEME_JS)

# Manual (Stream Deck) trigger: fires all event elements of the addressed page only.
PAGE_HTML = _patch(PAGE_HTML, "function matches(e,d){", "function matches(e,d){if(d.event_type==='page_trigger')return String(d.target||'')===slug;")

# Hidden layers (eye toggle in the editor) are left out of the browser source.
PAGE_HTML = _patch(PAGE_HTML, "page=d.page;render();schedule();", "page=d.page;page.elements=(page.elements||[]).filter(e=>!e.hidden);render();schedule();")


def _faststart(path: Path) -> bool:
    """Move the MP4 index (moov) to the front without re-encoding, so playback starts before the whole file is loaded."""
    import shutil
    import subprocess
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    temp = path.with_name(path.stem + ".faststart" + path.suffix)
    try:
        result = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(path), "-map", "0", "-c", "copy", "-movflags", "+faststart", str(temp)],
                                capture_output=True, timeout=120)
        if result.returncode == 0 and temp.is_file() and temp.stat().st_size > 0:
            temp.replace(path)
            return True
    except Exception:
        pass
    temp.unlink(missing_ok=True)
    return False

# Cropped media whose frame was shrunk to the visible area (cropFit) is drawn larger and shifted inside it.
_CROP_FRAME_JS = r"""function cropFrame(e){if(!e.cropFit)return '';const c=mediaCrop(e),w=100-c.left-c.right,h=100-c.top-c.bottom;if(w<=0||h<=0)return '';return `position:absolute;max-width:none;max-height:none;width:${10000/w}%;height:${10000/h}%;left:${-c.left*100/w}%;top:${-c.top*100/h}%`}"""
EDITOR_HTML = _patch(EDITOR_HTML, "function cropClip(e){", _CROP_FRAME_JS + "function cropClip(e){")
PAGE_HTML = _patch(PAGE_HTML, "function cropClip(e){", _CROP_FRAME_JS + "function cropClip(e){")
EDITOR_HTML = EDITOR_HTML.replace('style="clip-path:${cropClip(e)}"', 'style="clip-path:${cropClip(e)};${cropFrame(e)}"')
PAGE_HTML = PAGE_HTML.replace('style="clip-path:${cropClip(e)}"', 'style="clip-path:${cropClip(e)};${cropFrame(e)}"')
# Video sound switch in the browser source (falls back to muted if the browser blocks sound).
PAGE_HTML = _patch(PAGE_HTML, "video.loop=e.visibility==='static';", "video.muted=!e.audio;video.volume=Math.max(0,Math.min(1,Number(e.volume??80)/100));video.loop=e.visibility==='static';")
PAGE_HTML = PAGE_HTML.replace("video.play().catch(()=>{})", "video.play().catch(()=>{video.muted=true;video.play().catch(()=>{})})")

# Font weight (bold/normal) in the editor and the browser source.
EDITOR_HTML = _patch(EDITOR_HTML, "font:${e.fontSize}px ${e.font};", "font:${e.fontWeight==='bold'?700:400} ${e.fontSize}px ${e.font};")
PAGE_HTML = _patch(PAGE_HTML, "font:${e.fontSize}px ${e.font};", "font:${e.fontWeight==='bold'?700:400} ${e.fontSize}px ${e.font};")

# Text fitting (whole words, shrink only as needed) in the browser source.
_FIT_PAGE_JS = r"""<script>/* text fitting in the browser source: whole words only, shrink just enough */
function fitText(el,max){const s=el&&el.querySelector(':scope>span');if(!s||!el.clientWidth||!el.clientHeight)return;max=Number(max)||40;el.style.fontSize=max+'px';const ok=()=>s.scrollWidth<=s.clientWidth+1&&s.scrollHeight<=el.clientHeight+1;if(ok())return;let lo=4,hi=max;for(let i=0;i<16&&hi-lo>0.2;i++){const mid=(lo+hi)/2;el.style.fontSize=mid+'px';if(ok())lo=mid;else hi=mid}el.style.fontSize=Math.floor(lo*10)/10+'px'}
(()=>{const fitId=id=>{const e=page&&page.elements.find(x=>x.id===id);const el=document.getElementById('e-'+id);if(e&&el&&['text','alert'].includes(e.type))fitText(el,e.fontSize)};
const fitAll=()=>page&&page.elements.forEach(e=>fitId(e.id));
const showFitBase=show;show=function(e){const r=showFitBase.apply(this,arguments);fitId(e.id);return r};
const renderFitBase=render;render=function(){const r=renderFitBase.apply(this,arguments);fitAll();return r};
document.fonts&&document.fonts.ready.then(fitAll);})();
</script></body>"""
PAGE_HTML = _patch(PAGE_HTML, "</body>", _FIT_PAGE_JS)
PAGE_HTML = _patch(PAGE_HTML, ".el>span{display:block;width:100%;text-align:inherit}", ".el>span{display:block;width:100%;text-align:inherit}.el>span{white-space:normal;word-break:normal;overflow-wrap:normal;hyphens:manual}")
EDITOR_HTML = _patch(EDITOR_HTML, ".el>span{display:block;width:100%;text-align:inherit}", ".el>span{display:block;width:100%;text-align:inherit}.el>span{white-space:normal;word-break:normal;overflow-wrap:normal;hyphens:manual}")


# --- [server] Twitch-Kanalpunkte (TWPointalot) als Seitenausloeser -------------------------------
# Belohnungen erscheinen als "Vorhandener Eintrag" beim Twitch-Ereignis channel_points; die Einloesung
# kommt von TWPointalot mit rule_id = Belohnungs-ID, die Browserseite vergleicht sie mit trigger.ruleId.
_w3b_automation_catalog = W3brows3rPlugin.automation_catalog


def _automation_catalog_with_points(self: W3brows3rPlugin) -> list[dict[str, Any]]:
    result = _w3b_automation_catalog(self)
    host = self._host
    getter = getattr(host, "get_plugin", None) if host is not None else None
    points = getter("twpointalot") if callable(getter) else None
    try:
        rewards = points.reward_catalog() if points is not None and hasattr(points, "reward_catalog") else []
    except Exception:
        rewards = []
    for reward in rewards:
        result.append({
            "id": str(reward.get("id") or ""), "name": f"{reward.get('title') or '?'} ({reward.get('cost')})",
            "platform": "twitch", "event": "channel_points", "value": "channel_points",
            "threshold": 0, "user": "", "target": "", "manageable": bool(reward.get("manageable")),
        })
    return result


W3brows3rPlugin.automation_catalog = _automation_catalog_with_points

EDITOR_HTML = _patch(EDITOR_HTML, "['cheer','Cheer / Bits','Cheer / Bits']]", "['cheer','Cheer / Bits','Cheer / Bits'],['channel_points','Kanalpunkte','Channel points']]")
EDITOR_HTML = _patch(EDITOR_HTML,
    "<label id=\"ptRuleField\">${L('Vorhandener Eintrag','Existing entry')}<select id=\"ptRule\"></select></label>",
    "<label id=\"ptRuleField\"><span id=\"ptRuleLabel\">${L('Vorhandener Eintrag','Existing entry')}</span><select id=\"ptRule\"></select></label>"
    "<div id=\"ptPointsBtns\" class=\"ptPointsBtns\"><button type=\"button\" class=\"secondary\" id=\"ptPointsNew\">${L('+ Neue Belohnung','+ New reward')}</button>"
    "<button type=\"button\" class=\"secondary\" id=\"ptPointsEdit\">${L('Bearbeiten','Edit')}</button>"
    "<button type=\"button\" class=\"secondary\" id=\"ptPointsReload\" title=\"${L('Liste neu laden','Reload list')}\">↻</button></div>")
EDITOR_HTML = _patch(EDITOR_HTML,
    "get('ptRuleField').hidden=!['like_threshold','global_like_threshold'].includes(ev.value);",
    "const isPoints=ev.value==='channel_points';get('ptRuleField').hidden=!(isPoints||['like_threshold','global_like_threshold'].includes(ev.value));"
    "get('ptPointsBtns').hidden=!isPoints;get('ptRuleLabel').textContent=isPoints?L('Kanalpunkte-Belohnung','Channel points reward'):L('Vorhandener Eintrag','Existing entry');"
    "if(isPoints&&rule.options[0])rule.options[0].textContent=L('Alle Belohnungen','All rewards');get('ptPointsEdit').disabled=!rule.value;")
EDITOR_HTML = _patch(EDITOR_HTML,
    "const ruleEvent=['like_threshold','global_like_threshold'].includes(e.event);",
    "const ruleEvent=['like_threshold','global_like_threshold','channel_points'].includes(e.event);")
EDITOR_HTML = EDITOR_HTML.replace("</body></html>", r"""<style>.ptPointsBtns{display:flex;gap:6px;margin:-2px 0 8px}.ptPointsBtns[hidden]{display:none!important}body .ptPointsBtns button:not(#_):not(#_){min-height:28px;padding:0 10px;font-size:10.5px}body .ptPointsBtns button:disabled:not(#_):not(#_){opacity:.45}</style><script>
(()=>{const get=id=>document.getElementById(id);if(!get('ptPointsBtns'))return;
 // Haupt-App (Login) unter dem Gateway-Pfad oeffnen, ohne den Plugin-Pfad-Shim (eigener Link-Klick)
 const openManager=params=>{const base=location.pathname.replace(/\/_(p|o|d)\/.*$/,'');const a=document.createElement('a');a.href=location.origin+base+'/twpointalot'+(params||'');a.target='_blank';a.rel='noopener';document.body.append(a);a.click();a.remove()};
 get('ptPointsNew').onclick=()=>openManager('?new=1');
 get('ptPointsEdit').onclick=()=>{const id=get('ptRule').value;if(id)openManager('?edit='+encodeURIComponent(id))};
 get('ptRule').addEventListener('change',()=>{get('ptPointsEdit').disabled=!get('ptRule').value});
 get('ptPointsReload').onclick=async()=>{const b=get('ptPointsReload');b.disabled=true;try{const c=await fetch('/api/event-catalog',{cache:'no-store'}).then(r=>r.json());window.currentAutomationRules=c.rules||[];get('ptRule').dispatchEvent(new Event('change'));}catch(e){}b.disabled=false};
 // Nach Rueckkehr aus dem TWPointalot-Tab die Liste automatisch auffrischen
 document.addEventListener('visibilitychange',()=>{if(!document.hidden&&get('ptEvent').value==='channel_points'){fetch('/api/event-catalog',{cache:'no-store'}).then(r=>r.json()).then(c=>{window.currentAutomationRules=c.rules||[];get('ptRule').dispatchEvent(new Event('change'))}).catch(()=>{})}});
})();
</script></body></html>""", 1)


# --- Chroma Key (Greenscreen) fuer Video-Elemente (2026-12-03) ---
CHROMA_CORE_JS = r"""window.W3Chroma=(()=>{
 /* Chroma Key fuer Video-Elemente: WebGL-Canvas ueber dem (unsichtbaren) Video, Algorithmus wie OBS (CbCr-Abstand, Aehnlichkeit/Glaettung/Spill) */
 const entries=new Map();
 const VS='attribute vec2 p;varying vec2 uv;void main(){uv=vec2(p.x*.5+.5,.5-p.y*.5);gl_Position=vec4(p,0.,1.);}';
 const FS='precision mediump float;varying vec2 uv;uniform sampler2D t;uniform vec2 key;uniform float sim,smo,spill;'+
  'vec2 cbcr(vec3 c){return vec2(dot(c,vec3(-.168736,-.331264,.5)),dot(c,vec3(.5,-.418688,-.081312)));}'+
  'void main(){vec4 c=texture2D(t,uv);float b=distance(cbcr(c.rgb),key)-sim;'+
  'float a=pow(clamp(b/max(smo,.0001),0.,1.),1.5);float s=pow(clamp(b/max(spill,.0001),0.,1.),1.5);'+
  'float l=dot(c.rgb,vec3(.2126,.7152,.0722));vec3 rgb=mix(vec3(l),c.rgb,s);a*=c.a;gl_FragColor=vec4(rgb*a,a);}';
 const num=(v,d,lo,hi)=>{v=Number(v);return Number.isFinite(v)?Math.max(lo,Math.min(hi,v)):d};
 const hexRgb=h=>{const m=/^#?([0-9a-f]{6})$/i.exec(String(h||''));const n=m?parseInt(m[1],16):0x00ff00;return[(n>>16&255)/255,(n>>8&255)/255,(n&255)/255]};
 const keyCbCr=h=>{const[r,g,b]=hexRgb(h);return[-.168736*r-.331264*g+.5*b,.5*r-.418688*g-.081312*b]};
 function params(e){return{color:/^#[0-9a-f]{6}$/i.test(e.chromaColor||'')?e.chromaColor:'#00ff00',sim:num(e.chromaSimilarity,400,1,1000)/1000,smo:num(e.chromaSmoothness,80,1,1000)/1000,spill:num(e.chromaSpill,100,1,1000)/1000}}
 function make(){
  const canvas=document.createElement('canvas');canvas.className='w3ck';
  const gl=canvas.getContext('webgl',{premultipliedAlpha:true,alpha:true,antialias:false});if(!gl)return null;
  const sh=(type,src)=>{const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);return s};
  const prog=gl.createProgram();gl.attachShader(prog,sh(gl.VERTEX_SHADER,VS));gl.attachShader(prog,sh(gl.FRAGMENT_SHADER,FS));gl.linkProgram(prog);
  if(!gl.getProgramParameter(prog,gl.LINK_STATUS))return null;
  gl.useProgram(prog);
  const buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);
  const loc=gl.getAttribLocation(prog,'p');gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
  const tex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,tex);
  for(const[k,v]of[[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR]])gl.texParameteri(gl.TEXTURE_2D,k,v);
  const u=n=>gl.getUniformLocation(prog,n);
  return{canvas,gl,u:{key:u('key'),sim:u('sim'),smo:u('smo'),spill:u('spill')},last:''}
 }
 function drop(id){const en=entries.get(id);if(!en)return;en.canvas.remove();if(en.video)en.video.classList.remove('w3ck-src');try{en.gl.getExtension('WEBGL_lose_context')?.loseContext()}catch(_){}entries.delete(id)}
 function draw(en){
  const v=en.video;if(en.failed||!v||!v.isConnected||v.readyState<2||!v.videoWidth)return;
  const style=v.getAttribute('style')||'';if(en.canvas.getAttribute('style')!==style)en.canvas.setAttribute('style',style);
  const p=params(en.e),sig=[v.currentTime,v.videoWidth,v.videoHeight,p.color,p.sim,p.smo,p.spill].join('|');
  if(sig===en.last&&v.paused&&en.same>30)return;en.same=sig===en.last?(en.same||0)+1:0;en.last=sig;
  const gl=en.gl,c=en.canvas;if(c.width!==v.videoWidth||c.height!==v.videoHeight){c.width=v.videoWidth;c.height=v.videoHeight}
  gl.viewport(0,0,c.width,c.height);
  try{gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,v)}catch(_){en.failed=true;v.classList.remove('w3ck-src');en.canvas.remove();return}
  const k=keyCbCr(p.color);gl.uniform2f(en.u.key,k[0],k[1]);gl.uniform1f(en.u.sim,p.sim);gl.uniform1f(en.u.smo,p.smo);gl.uniform1f(en.u.spill,p.spill);
  gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
 }
 let running=false;
 function loop(){for(const en of entries.values())draw(en);if(entries.size)requestAnimationFrame(loop);else running=false}
 /* items: [{e, video}] — nach jedem Neuaufbau der Elemente aufrufen */
 function sync(items){
  const keep=new Set();
  for(const{e,video}of items){
   if(!e||e.type!=='video'||!e.chromaEnabled||!video)continue;
   let en=entries.get(e.id);
   if(!en){const made=make();if(!made)continue;en=made;entries.set(e.id,en)}
   keep.add(e.id);
   if(en.video&&en.video!==video)en.video.classList.remove('w3ck-src');
   en.e=e;en.video=video;en.last='';en.failed=false;
   if(video.preload!=='auto')video.preload='auto';if(!video._w3ck){video._w3ck=1;const again=()=>{const x=entries.get(e.id);if(x&&x.video===video){x.last='';x.same=0}};for(const t of['loadeddata','seeked','playing','canplay'])video.addEventListener(t,again)}
   video.classList.add('w3ck-src');
   if(en.canvas.previousSibling!==video)video.after(en.canvas);
   en.canvas.setAttribute('style',video.getAttribute('style')||'');
  }
  for(const id of[...entries.keys()])if(!keep.has(id))drop(id);
  if(entries.size&&!running){running=true;requestAnimationFrame(loop)}
 }
 const css='.el canvas.w3ck{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:contain;pointer-events:none}.el video.w3ck-src{opacity:0!important}';
 const st=document.createElement('style');st.textContent=css;(document.head||document.documentElement).append(st);
 return{sync,CSS:'.el canvas.w3ck{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:contain;pointer-events:none}.el video.w3ck-src{opacity:0!important}'};
})();
"""
CHROMA_EDITOR_JS = r"""/* --- chroma key (greenscreen) for videos --- */
(()=>{
const ef=q('elementFields');
const d=document.createElement('details');d.className='group card';d.open=localStorage.getItem('w3bbrows3r-group-chroma')!=='closed';
d.innerHTML=`<summary data-de="Chroma Key (Greenscreen)" data-en="Chroma key (green screen)">${L('Chroma Key (Greenscreen)','Chroma key (green screen)')}</summary><div class="groupBody">`+
`<label class="field type-video"><span>${L('Chroma Key','Chroma key')}</span><select id="elChroma"><option value="no">${L('Aus','Off')}</option><option value="yes">${L('An','On')}</option></select></label>`+
`<div class="field type-video ckOpt"><span>${L('Schlüsselfarbe','Key color')}</span><div class="ckColorRow"><input id="elChromaColor" type="color" value="#00ff00"><button type="button" class="secondary" id="elChromaPick" title="${L('Klicke danach ins Video, um die Farbe aufzunehmen','Then click into the video to pick the color')}">🎯 ${L('Pipette','Pick')}</button><button type="button" class="secondary" data-ck="#00ff00">${L('Grün','Green')}</button><button type="button" class="secondary" data-ck="#0000ff">${L('Blau','Blue')}</button></div></div>`+
[['elChromaSim','chromaSimilarity',400,L('Ähnlichkeit','Similarity')],['elChromaSmooth','chromaSmoothness',80,L('Glättung','Smoothness')],['elChromaSpill','chromaSpill',100,L('Farbüberlauf-Reduktion','Key color spill reduction')]].map(([id,,def,label])=>
`<label class="field type-video ckOpt"><span>${label}</span><div class="rangeRow"><input id="${id}" type="range" min="1" max="1000" value="${def}"><output id="${id}Value">${def}</output></div></label>`).join('')+
`<div class="field type-video ckOpt ckFoot"><button type="button" class="secondary" id="elChromaReset">${L('Standardwerte','Defaults')}</button><small class="muted">${L('Werte wie beim OBS-Chroma-Key.','Values like the OBS chroma key.')}</small></div>`+
`</div>`;
d.ontoggle=()=>localStorage.setItem('w3bbrows3r-group-chroma',d.open?'open':'closed');
const content=[...ef.querySelectorAll('details.group')].find(g=>g.querySelector('summary')?.dataset.de==='Inhalt');
if(content)content.after(d);else ef.querySelector('.panelFoot')?ef.querySelector('.panelFoot').before(d):ef.append(d);
const sliders=[['elChromaSim','chromaSimilarity',400],['elChromaSmooth','chromaSmoothness',80],['elChromaSpill','chromaSpill',100]];
const ui=e=>{const on=!!e&&e.type==='video'&&!!e.chromaEnabled;d.querySelectorAll('.ckOpt').forEach(n=>n.classList.toggle('ckOff',!on))};
const fill=e=>{q('elChroma').value=e.chromaEnabled?'yes':'no';q('elChromaColor').value=/^#[0-9a-f]{6}$/i.test(e.chromaColor||'')?e.chromaColor:'#00ff00';
 for(const[id,key,def]of sliders){const v=Math.round(Number(e[key]??def));q(id).value=v;q(id+'Value').textContent=v}ui(e)};
const fillBase=fillElement;fillElement=function(){const r=fillBase.apply(this,arguments);const e=current();if(e&&e.type==='video')fill(e);return r};
const sel=q('elChroma'),toggle=()=>{const e=current();if(!e)return;e.chromaEnabled=sel.value==='yes';if(e.chromaEnabled){e.chromaColor=e.chromaColor||'#00ff00';for(const[,key,def]of sliders)if(e[key]==null)e[key]=def}render()};
sel.addEventListener('input',toggle);sel.addEventListener('change',toggle);
const setColor=c=>{const e=current();if(!e)return;e.chromaColor=c.toLowerCase();q('elChromaColor').value=e.chromaColor;if(!e.chromaEnabled){e.chromaEnabled=true;render()}else ui(e)};
q('elChromaColor').addEventListener('input',ev=>setColor(ev.target.value));
d.querySelectorAll('[data-ck]').forEach(b=>b.onclick=()=>setColor(b.dataset.ck));
for(const[id,key]of sliders)q(id).addEventListener('input',()=>{const e=current();if(!e)return;e[key]=Number(q(id).value);q(id+'Value').textContent=q(id).value});
q('elChromaReset').onclick=()=>{const e=current();if(!e)return;for(const[,key,def]of sliders)e[key]=def;fill(e)};
/* pipette: next click on the selected video picks the averaged colour (5x5 px) */
let picking=false;const pickBtn=q('elChromaPick'),stage=q('stage');
const stopPick=()=>{picking=false;pickBtn.classList.remove('ckPicking');stage.classList.remove('ckPickMode')};
pickBtn.onclick=()=>{if(picking){stopPick();return}const e=current();if(!e||e.type!=='video')return;picking=true;pickBtn.classList.add('ckPicking');stage.classList.add('ckPickMode')};
document.addEventListener('keydown',ev=>{if(picking&&ev.key==='Escape')stopPick()});
document.addEventListener('pointerdown',ev=>{if(!picking)return;if(ev.target===pickBtn)return;const e=current();
 const video=e&&stage.querySelector('.el[data-id="'+CSS.escape(e.id)+'"] video');
 if(!video||!stage.contains(ev.target)){stopPick();return}
 ev.preventDefault();ev.stopPropagation();stopPick();
 const vw=video.videoWidth,vh=video.videoHeight;if(!vw||!vh)return;
 const r=video.getBoundingClientRect(),s=Math.min(r.width/vw,r.height/vh),ox=r.left+(r.width-vw*s)/2,oy=r.top+(r.height-vh*s)/2;
 const px=Math.round((ev.clientX-ox)/s),py=Math.round((ev.clientY-oy)/s);if(px<0||py<0||px>=vw||py>=vh)return;
 try{const c=document.createElement('canvas');c.width=5;c.height=5;const g=c.getContext('2d',{willReadFrequently:true});
  g.drawImage(video,Math.max(0,px-2),Math.max(0,py-2),5,5,0,0,5,5);const p=g.getImageData(0,0,5,5).data;let rr=0,gg=0,bb=0;
  for(let i=0;i<p.length;i+=4){rr+=p[i];gg+=p[i+1];bb+=p[i+2]}const n=p.length/4,h=v=>Math.round(v/n).toString(16).padStart(2,'0');
  setColor('#'+h(rr)+h(gg)+h(bb))}catch(_){}
},true);
})();
"""
PAGE_HTML = _patch(PAGE_HTML, "</head>", "<script>" + CHROMA_CORE_JS + "</script></head>")
FX_CORE_JS = "/* --- W3FX: rotation + text shadow --- */\nwindow.W3FX=(()=>{\nconst DIRS={all:[0,0],t:[0,-1],b:[0,1],l:[-1,0],r:[1,0],tl:[-.7071,-.7071],tr:[.7071,-.7071],bl:[-.7071,.7071],br:[.7071,.7071]};\nconst num=(v,d)=>{v=Number(v);return Number.isFinite(v)?v:d};\nfunction rgba(hex,op){const m=/^#([0-9a-f]{6})$/i.exec(hex||'');const n=parseInt(m?m[1]:'000000',16);return `rgba(${n>>16&255},${n>>8&255},${n&255},${Math.max(0,Math.min(100,num(op,80)))/100})`}\nfunction shadow(e){if(!e||!e.shadowEnabled||!['text','alert'].includes(e.type))return 'none';\n const c=rgba(e.shadowColor,e.shadowOpacity),blur=Math.max(0,num(e.shadowBlur,6)),dist=Math.max(0,num(e.shadowDistance,4)),dir=DIRS[e.shadowDir]?e.shadowDir:'br';\n if(dir==='all'){if(dist<=0)return `0 0 ${blur}px ${c},0 0 ${blur}px ${c}`;\n  return Object.entries(DIRS).filter(([k])=>k!=='all').map(([,v])=>`${(v[0]*dist).toFixed(2)}px ${(v[1]*dist).toFixed(2)}px ${blur}px ${c}`).join(',')}\n const [x,y]=DIRS[dir];return `${(x*dist).toFixed(2)}px ${(y*dist).toFixed(2)}px ${blur}px ${c}`}\nfunction css(e){const r=num(e&&e.rotation,0);return `;rotate:${r}deg;text-shadow:${shadow(e)}`}\nreturn{shadow,css,num}})();\n"
PAGE_HTML = _patch(PAGE_HTML, "</head>", "<script>" + FX_CORE_JS + "</script></head>")
PAGE_HTML = _patch(PAGE_HTML,
    "page.elements.forEach(e=>{const video=document.querySelector('#e-'+CSS.escape(e.id)+' video');if(!video)return;",
    "W3Chroma.sync(page.elements.map(e=>({e,video:document.querySelector('#e-'+CSS.escape(e.id)+' video')})));"
    "page.elements.forEach(e=>{const video=document.querySelector('#e-'+CSS.escape(e.id)+' video');if(!video)return;")
EDITOR_HTML = _patch(EDITOR_HTML, "</head>", "<script>" + CHROMA_CORE_JS + "</script><style>.ckColorRow{display:flex;flex-wrap:wrap;gap:6px;align-items:center;min-width:0}.ckColorRow input{flex:1 1 100%;min-width:0;width:100%}body .ckColorRow button:not(#_):not(#_){flex:1 1 0;min-width:0;overflow:hidden;text-overflow:ellipsis}body .ckColorRow button:not(#_):not(#_),body .ckFoot button:not(#_):not(#_){min-height:30px;padding:0 9px;font-size:10.5px;white-space:nowrap}body .ckColorRow button.ckPicking:not(#_):not(#_){background:#d07800;color:#fff}aside.left{overflow-x:hidden}.ckFoot{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;min-width:0}.ckOff{opacity:.45}.ckPickMode,.ckPickMode .el,.ckPickMode .el *{cursor:crosshair!important}</style></head>")
EDITOR_HTML = _patch(EDITOR_HTML,
    "</div>`).join('');wire();renderLayers();if(selected)fillElement();",
    "</div>`).join('');W3Chroma.sync(page.elements.map(e=>({e,video:q('stage').querySelector('.el[data-id=\"'+CSS.escape(e.id)+'\"] video')})));wire();renderLayers();if(selected)fillElement();")
EDITOR_HTML = _patch(EDITOR_HTML,
    "/* --- crop: outside crop mode the element frame is the visible (cropped) area --- */",
    CHROMA_EDITOR_JS + "/* --- crop: outside crop mode the element frame is the visible (cropped) area --- */")


# --- Eigene Schriften (Server-Schriftenordner data/w3brows3r/fonts) (2026-12-03) ---
FONTS_ROOT = DATA_ROOT / "fonts"
_FONT_TYPES = {".ttf": ("font/ttf", "truetype"), ".otf": ("font/otf", "opentype"), ".woff": ("font/woff", "woff"), ".woff2": ("font/woff2", "woff2")}
_FONT_WEIGHTS = {"thin": 100, "extralight": 200, "light": 300, "regular": 400, "book": 400, "medium": 500, "semibold": 600, "bold": 700, "extrabold": 800, "black": 900, "heavy": 900}


def _server_fonts() -> list[dict[str, Any]]:
    """Schriftdateien im Ordner; Familienname aus dem Dateinamen (PulpFictionFont-Regular.ttf -> PulpFictionFont)."""
    fonts = []
    if not FONTS_ROOT.is_dir():
        return fonts
    for path in sorted(FONTS_ROOT.iterdir()):
        if not path.is_file() or path.suffix.lower() not in _FONT_TYPES or not re.fullmatch(r"[A-Za-z0-9._-]+", path.name):
            continue
        stem, _, style = path.stem.partition("-")
        family = stem.replace("_", " ").strip()  # Name exakt wie im Dateinamen (z. B. PulpFictionFont)
        style_key = style.lower().replace("italic", "")
        fonts.append({
            "file": path.name, "family": family,
            "weight": _FONT_WEIGHTS.get(style_key, 400),
            "italic": "italic" in style.lower(),
            "format": _FONT_TYPES[path.suffix.lower()][1],
        })
    return fonts


def _fonts_head() -> str:
    fonts = _server_fonts()
    if not fonts:
        return ""
    faces = "".join(
        "@font-face{font-family:%s;src:url(\"../w3bfonts/%s\") format(\"%s\");font-weight:%d;font-style:%s;font-display:block}"
        % (json.dumps(f["family"]), f["file"], f["format"], f["weight"], "italic" if f["italic"] else "normal")
        for f in fonts
    )
    families = sorted({f["family"] for f in fonts})
    return "<style>" + faces + "</style><script>window.w3ServerFonts=" + json.dumps(families) + ";</script>"


_fonts_orig_editor_html = W3brows3rPlugin.editor_html
_fonts_orig_page_html = W3brows3rPlugin.page_html


def _fonts_editor_html(self, slug: str) -> str:
    return _fonts_orig_editor_html(self, slug).replace("</head>", _fonts_head() + "</head>", 1)


def _fonts_page_html(self, slug: str) -> str:
    return _fonts_orig_page_html(self, slug).replace("</head>", _fonts_head() + "</head>", 1)


W3brows3rPlugin.editor_html = _fonts_editor_html
W3brows3rPlugin.page_html = _fonts_page_html

_fonts_orig_do_get = _Handler.do_GET


def _fonts_do_get(self) -> None:
    match = re.fullmatch(r"/w3bfonts/([A-Za-z0-9._-]+)", urlparse(self.path).path)
    if not match:
        return _fonts_orig_do_get(self)
    font = (FONTS_ROOT / match.group(1)).resolve()
    if font.parent != FONTS_ROOT.resolve() or not font.is_file() or font.suffix.lower() not in _FONT_TYPES:
        return self._send(404, b"Not found", "text/plain; charset=utf-8")
    body = font.read_bytes()
    self.send_response(200)
    self.send_header("Content-Type", _FONT_TYPES[font.suffix.lower()][0])
    self.send_header("Content-Length", str(len(body)))
    self.send_header("Cache-Control", "public, max-age=86400")
    self.send_header("Access-Control-Allow-Origin", "*")
    self.end_headers()
    self.wfile.write(body)


_Handler.do_GET = _fonts_do_get
EDITOR_HTML = _patch(EDITOR_HTML, "let names=[...fallbackFonts];", "let names=[...fallbackFonts,...(window.w3ServerFonts||[])];")


# --- Video-Timeline mit Pause im Editor (2026-12-03) ---
VIDEO_TIMELINE_JS = r"""/* --- video timeline + pause for the selected video element (editor only) --- */
(()=>{
const wrap=q('stage').closest('.canvasWrap')||q('stage').parentElement;
const bar=document.createElement('div');bar.className='vtl';bar.hidden=true;
bar.innerHTML=`<button type="button" class="secondary" data-v="start" title="${L('Zum Anfang','To start')}">⏮</button>`+
`<button type="button" class="secondary" data-v="back" title="${L('1 Bild zurück','1 frame back')}">◀︎|</button>`+
`<button type="button" class="vtlPlay" data-v="play" title="${L('Abspielen / Pause (Leertaste)','Play / pause (space)')}">▶</button>`+
`<button type="button" class="secondary" data-v="fwd" title="${L('1 Bild vor','1 frame forward')}">|▶︎</button>`+
`<div class="vtlBar"><div class="vtlTrack"><div class="vtlFill"></div></div><div class="vtlThumb"></div></div>`+
`<span class="vtlTime">0:00.00 / 0:00.00</span>`;
wrap.append(bar);
const fill=bar.querySelector('.vtlFill'),thumb=bar.querySelector('.vtlThumb'),track=bar.querySelector('.vtlBar'),time=bar.querySelector('.vtlTime'),playBtn=bar.querySelector('[data-v="play"]');
const FRAME=1/30;let touched=null,drag=null;
const rateOf=(v,e)=>{if(!e||e.fitDuration===false||e.durationAuto||!['event','timed'].includes(e.visibility))return 1;const len=Number(v.duration),sec=Number(e.duration);return Number.isFinite(len)&&len>0&&Number.isFinite(sec)&&sec>0?Math.max(0.0625,Math.min(16,len/sec)):1};
window.w3FitRate=rateOf;
const vidOf=id=>q('stage').querySelector('.el[data-id="'+CSS.escape(id)+'"] video');
const sel=()=>{let e=null;try{e=page?current():null}catch(_){e=null}return e&&e.type==='video'?e:null};
const fmt=s=>{s=Number.isFinite(s)?Math.max(0,s):0;const m=Math.floor(s/60);return m+':'+(s-m*60).toFixed(2).padStart(5,'0')};
function play(v,e){v.loop=false;v.playbackRate=rateOf(v,e);v.muted=!e.audio;v.volume=Math.max(0,Math.min(1,Number(e.volume??80)/100));if(v.ended||v.currentTime>=v.duration-0.01)v.currentTime=0;v.play().catch(()=>{v.muted=true;v.play().catch(()=>{})})}
function seek(v,t){const d=Number(v.duration);if(!Number.isFinite(d))return;v.currentTime=Math.max(0,Math.min(d,t))}
bar.addEventListener('pointerdown',ev=>ev.stopPropagation());
bar.addEventListener('click',ev=>{const b=ev.target.closest('[data-v]');const e=sel();if(!b||!e)return;const v=vidOf(e.id);if(!v)return;touched=e.id;
 const k=b.dataset.v;if(k==='play'){if(v.paused)play(v,e);else v.pause()}else{v.pause();if(k==='start')seek(v,0);else seek(v,v.currentTime+(k==='fwd'?FRAME:-FRAME))}});
const at=(ev,v)=>{const r=track.getBoundingClientRect();return Math.max(0,Math.min(1,(ev.clientX-r.left)/r.width))*(Number(v.duration)||0)};
track.addEventListener('pointerdown',ev=>{const e=sel();const v=e&&vidOf(e.id);if(!v||!Number.isFinite(v.duration))return;touched=e.id;drag={v,e,was:!v.paused};v.pause();track.setPointerCapture(ev.pointerId);seek(v,at(ev,v))});
track.addEventListener('pointermove',ev=>{if(drag)seek(drag.v,at(ev,drag.v))});
const endDrag=()=>{if(!drag)return;const d=drag;drag=null;if(d.was)play(d.v,d.e)};
track.addEventListener('pointerup',endDrag);track.addEventListener('pointercancel',endDrag);
document.addEventListener('keydown',ev=>{if(ev.code!=='Space'||bar.hidden)return;const t=ev.target;if(t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(t.tagName)))return;const e=sel();const v=e&&vidOf(e.id);if(!v)return;ev.preventDefault();touched=e.id;if(v.paused)play(v,e);else v.pause()});
/* keep position and play state when the editor rebuilds the stage */
const renderTlBase=render;render=function(){const e=sel();let st=null;if(e&&touched===e.id){const v=vidOf(e.id);if(v&&v.readyState>=1)st={id:e.id,t:v.currentTime,play:!v.paused}}
 const r=renderTlBase.apply(this,arguments);
 if(st){const v=vidOf(st.id);if(v){const apply=()=>{v.currentTime=st.t;if(st.play){const x=sel();if(x)play(v,x)}};if(v.readyState>=1)apply();else v.addEventListener('loadedmetadata',apply,{once:true})}}
 return r};
function paint(){try{const e=sel();const v=e&&vidOf(e.id);bar.hidden=!v;
 if(v){const d=Number(v.duration),t=v.currentTime,p=Number.isFinite(d)&&d>0?t/d*100:0;fill.style.width=p+'%';thumb.style.left=p+'%';
  const rate=rateOf(v,e);if(!v.paused&&Math.abs(v.playbackRate-rate)>0.001)v.playbackRate=rate;
  time.textContent=fmt(t/rate)+' / '+fmt(d/rate)+(Math.abs(rate-1)>0.001?' · '+(Math.round(rate*100)/100).toString().replace('.',',')+'×':'');const icon=v.paused?'▶':'⏸';if(playBtn.textContent!==icon)playBtn.textContent=icon;playBtn.classList.toggle('on',!v.paused)}}catch(_){}
 requestAnimationFrame(paint)}
requestAnimationFrame(paint);
})();
"""
assert EDITOR_HTML.count("</body></html>") == 1
EDITOR_HTML = EDITOR_HTML.replace("</body></html>", "<style>.vtl{position:absolute;left:50%;transform:translateX(-50%);bottom:14px;width:min(760px,calc(100% - 32px));display:flex;align-items:center;gap:6px;padding:8px 12px;border-radius:12px;background:rgba(8,10,22,.9);border:1px solid color-mix(in srgb,var(--cyan,#22d3ee) 40%,transparent);box-shadow:0 6px 24px rgba(0,0,0,.45);z-index:60;backdrop-filter:blur(6px);box-sizing:border-box}.vtl[hidden]{display:none!important}body .vtl button:not(#_):not(#_){min-height:30px;min-width:34px;padding:0 8px;font-size:13px;flex:0 0 auto}body .vtl button.on:not(#_):not(#_){background:#d07800;color:#fff}.vtlBar{flex:1;min-width:80px;height:24px;position:relative;cursor:pointer;touch-action:none;margin:0 6px}.vtlTrack{position:absolute;left:0;right:0;top:10px;height:4px;border-radius:2px;background:rgba(255,255,255,.18);overflow:hidden}.vtlFill{height:100%;width:0;background:var(--cyan,#22d3ee)}.vtlThumb{position:absolute;top:5px;left:0;width:14px;height:14px;border-radius:50%;background:#fff;box-shadow:0 0 0 3px color-mix(in srgb,var(--cyan,#22d3ee) 45%,transparent);transform:translateX(-50%);pointer-events:none}.vtlTime{font:700 12px var(--ui-mono,monospace);color:var(--cyan,#22d3ee);white-space:nowrap;min-width:118px;text-align:right}</style><script>" + VIDEO_TIMELINE_JS + "</script></body></html>")


# --- Drehung + Textschatten (Overlay und Editor) ---
assert PAGE_HTML.count("</body></html>") == 1
PAGE_HTML = PAGE_HTML.replace("</body></html>", "<script>" + "if(typeof style==='function'&&!style.w3fx){const _w3StyleBase=style;style=function(e){return _w3StyleBase.apply(this,arguments)+W3FX.css(e)};style.w3fx=true}" + "</script></body></html>")
assert EDITOR_HTML.count("</body></html>") == 1
EDITOR_HTML = EDITOR_HTML.replace("</head>", "<script>" + FX_CORE_JS + "</script>" + "<style>.fxRow{display:flex;gap:6px;align-items:center}.fxRow input{flex:1;min-width:0}body .fxRow button:not(#_):not(#_){min-height:30px;padding:0 10px;flex:0 0 auto}.fxDirs{display:grid;grid-template-columns:repeat(3,38px);gap:5px}body .fxDirs button:not(#_):not(#_){min-height:34px;min-width:0;padding:0;font-size:16px}body .fxDirs button.on:not(#_):not(#_){background:#d07800;color:#fff}.fxRot{position:absolute;width:calc(30px*var(--fxS,1));height:calc(30px*var(--fxS,1));border-radius:50%;border:2px solid #fff;background:#7c3aed;box-shadow:0 0 0 2px rgba(0,0,0,.35);z-index:26;cursor:grab;touch-action:none;transform:translate(-50%,-50%)}.fxRot::after{content:'⟳';position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#fff;font:700 calc(17px*var(--fxS,1)) sans-serif}.fxRot[data-rc=nw]{left:calc(-24px*var(--fxS,1));top:calc(-24px*var(--fxS,1))}.fxRot[data-rc=ne]{left:calc(100% + 24px*var(--fxS,1));top:calc(-24px*var(--fxS,1))}.fxRot[data-rc=se]{left:calc(100% + 24px*var(--fxS,1));top:calc(100% + 24px*var(--fxS,1))}.fxRot[data-rc=sw]{left:calc(-24px*var(--fxS,1));top:calc(100% + 24px*var(--fxS,1))}.crop-mode .fxRot{display:none}body.fxRotating,body.fxRotating *{cursor:grabbing!important;user-select:none}</style>" + "</head>", 1)
EDITOR_HTML = EDITOR_HTML.replace("</body></html>", "<script>" + '(()=>{\nif(typeof style===\'function\'&&!style.w3fx){const _w3StyleBase=style;style=function(e){return _w3StyleBase.apply(this,arguments)+W3FX.css(e)};style.w3fx=true}\nconst ef=q(\'elementFields\');\nconst groupBy=de=>[...ef.querySelectorAll(\'details.group\')].find(g=>g.querySelector(\'summary\')?.dataset.de===de);\n/* Drehung im Bereich Position & Groesse */\nconst layout=groupBy(\'Position & Größe\');\nconst rotField=document.createElement(\'div\');rotField.className=\'field fxRotField\';\nrotField.innerHTML=`<span>${L(\'Drehung (Grad)\',\'Rotation (degrees)\')}</span><div class="fxRow"><input id="elRotation" type="number" step="1" min="-360" max="360" value="0"><button type="button" class="secondary" id="elRotationReset">0°</button></div><small class="muted">${L(\'Oder an den runden Griffen außerhalb der Ecken ziehen (Shift = 15°-Schritte).\',\'Or drag the round handles outside the corners (Shift = 15° steps).\')}</small>`;\n(layout?layout.querySelector(\'.groupBody\'):ef).append(rotField);\n/* Schatten-Gruppe nach "Darstellung" */\nconst d=document.createElement(\'details\');d.className=\'group card type-text type-alert\';d.open=localStorage.getItem(\'w3bbrows3r-group-shadow\')!==\'closed\';\nconst dirs=[[\'tl\',\'↖\'],[\'t\',\'↑\'],[\'tr\',\'↗\'],[\'l\',\'←\'],[\'all\',\'◉\'],[\'r\',\'→\'],[\'bl\',\'↙\'],[\'b\',\'↓\'],[\'br\',\'↘\']];\nconst dirTitle={tl:L(\'oben links\',\'top left\'),t:L(\'oben\',\'top\'),tr:L(\'oben rechts\',\'top right\'),l:L(\'links\',\'left\'),all:L(\'rundum (gesamt)\',\'all around\'),r:L(\'rechts\',\'right\'),bl:L(\'unten links\',\'bottom left\'),b:L(\'unten\',\'bottom\'),br:L(\'unten rechts\',\'bottom right\')};\nd.innerHTML=`<summary data-de="Schatten" data-en="Shadow">${L(\'Schatten\',\'Shadow\')}</summary><div class="groupBody">`+\n`<label class="field"><span>${L(\'Schatten\',\'Shadow\')}</span><select id="elShadow"><option value="no">${L(\'Aus\',\'Off\')}</option><option value="yes">${L(\'An\',\'On\')}</option></select></label>`+\n`<div class="field fxOpt"><span>${L(\'Schattenfarbe\',\'Shadow color\')}</span><input id="elShadowColor" type="color" value="#000000"></div>`+\n[[\'elShadowOpacity\',\'shadowOpacity\',80,0,100,\'%\',L(\'Deckkraft\',\'Opacity\')],[\'elShadowBlur\',\'shadowBlur\',6,0,60,\'px\',L(\'Größe / Weichheit\',\'Size / softness\')],[\'elShadowDistance\',\'shadowDistance\',4,0,60,\'px\',L(\'Abstand\',\'Distance\')]].map(([id,,def,min,max,unit,label])=>\n`<label class="field fxOpt"><span>${label}</span><div class="rangeRow"><input id="${id}" type="range" min="${min}" max="${max}" value="${def}"><output id="${id}Value">${def}${unit}</output></div></label>`).join(\'\')+\n`<div class="field fxOpt"><span>${L(\'Ausrichtung\',\'Direction\')}</span><div class="fxDirs">${dirs.map(([k,ic])=>`<button type="button" class="secondary" data-sdir="${k}" title="${dirTitle[k]}">${ic}</button>`).join(\'\')}</div><small class="muted" id="elShadowDirText"></small></div>`+\n`</div>`;\nd.ontoggle=()=>localStorage.setItem(\'w3bbrows3r-group-shadow\',d.open?\'open\':\'closed\');\nconst look=groupBy(\'Darstellung\');if(look)look.after(d);else ef.append(d);\nconst sliders=[[\'elShadowOpacity\',\'shadowOpacity\',80,\'%\'],[\'elShadowBlur\',\'shadowBlur\',6,\'px\'],[\'elShadowDistance\',\'shadowDistance\',4,\'px\']];\nconst elOf=e=>q(\'stage\').querySelector(\'.el[data-id="\'+CSS.escape(e.id)+\'"]\');\nconst live=e=>{const el=elOf(e);if(el){el.style.textShadow=W3FX.shadow(e);el.style.rotate=(W3FX.num(e.rotation,0))+\'deg\'}};\nconst ui=e=>{const on=!!e&&!!e.shadowEnabled;d.querySelectorAll(\'.fxOpt\').forEach(n=>n.classList.toggle(\'ckOff\',!on));\n const dir=(e&&e.shadowDir)||\'br\';d.querySelectorAll(\'[data-sdir]\').forEach(b=>b.classList.toggle(\'on\',b.dataset.sdir===dir));q(\'elShadowDirText\').textContent=dirTitle[dir]||\'\'};\nconst fill=e=>{q(\'elRotation\').value=Math.round(W3FX.num(e.rotation,0)*10)/10;\n q(\'elShadow\').value=e.shadowEnabled?\'yes\':\'no\';q(\'elShadowColor\').value=/^#[0-9a-f]{6}$/i.test(e.shadowColor||\'\')?e.shadowColor:\'#000000\';\n for(const[id,key,def,unit]of sliders){const v=Math.round(W3FX.num(e[key],def));q(id).value=v;q(id+\'Value\').textContent=v+unit}ui(e)};\nconst fillBase=fillElement;fillElement=function(){const r=fillBase.apply(this,arguments);const e=current();if(e)fill(e);return r};\nconst defaults=e=>{if(e.shadowColor==null)e.shadowColor=\'#000000\';for(const[,key,def]of sliders)if(e[key]==null)e[key]=def;if(!e.shadowDir)e.shadowDir=\'br\'};\nconst toggle=()=>{const e=current();if(!e)return;e.shadowEnabled=q(\'elShadow\').value===\'yes\';if(e.shadowEnabled)defaults(e);ui(e);live(e)};\nq(\'elShadow\').addEventListener(\'input\',toggle);q(\'elShadow\').addEventListener(\'change\',toggle);\nconst turnOn=e=>{if(!e.shadowEnabled){e.shadowEnabled=true;defaults(e);q(\'elShadow\').value=\'yes\'}};\nq(\'elShadowColor\').addEventListener(\'input\',ev=>{const e=current();if(!e)return;turnOn(e);e.shadowColor=ev.target.value.toLowerCase();ui(e);live(e)});\nfor(const[id,key,,unit]of sliders)q(id).addEventListener(\'input\',()=>{const e=current();if(!e)return;turnOn(e);e[key]=Number(q(id).value);q(id+\'Value\').textContent=q(id).value+unit;ui(e);live(e)});\nd.querySelectorAll(\'[data-sdir]\').forEach(b=>b.onclick=()=>{const e=current();if(!e)return;turnOn(e);e.shadowDir=b.dataset.sdir;ui(e);live(e)});\nconst setRot=(e,v)=>{v=W3FX.num(v,0);while(v>180)v-=360;while(v<-180)v+=360;e.rotation=Math.round(v*10)/10;q(\'elRotation\').value=e.rotation;live(e)};\nq(\'elRotation\').addEventListener(\'input\',()=>{const e=current();if(e)setRot(e,q(\'elRotation\').value)});\nq(\'elRotationReset\').onclick=()=>{const e=current();if(e)setRot(e,0)};\n/* Drehgriffe an den Ecken des ausgewaehlten Elements */\nconst renderFxBase=render;render=function(){const r=renderFxBase.apply(this,arguments);q("stage").style.setProperty("--fxS",String(1/Math.max(.05,typeof editorScale==="number"?editorScale:1)));const e=selected&&current();const el=e&&e.type!=="sound"&&elOf(e);\n if(el&&!el.querySelector(\'.fxRot\'))el.insertAdjacentHTML(\'beforeend\',[\'nw\',\'ne\',\'se\',\'sw\'].map(c=>`<i class="fxRot" data-rc="${c}" title="${L(\'Drehen (Shift = 15°)\',\'Rotate (Shift = 15°)\')}"></i>`).join(\'\'));return r};\nlet rot=null;\nq(\'stage\').addEventListener(\'pointerdown\',ev=>{const h=ev.target.closest(\'.fxRot\');if(!h)return;ev.preventDefault();ev.stopPropagation();\n const el=h.closest(\'.el\'),e=(typeof currentBy===\'function\'?currentBy(el.dataset.id):null)||current();if(!e)return;const b=el.getBoundingClientRect();\n rot={e,el,cx:b.left+b.width/2,cy:b.top+b.height/2,start:W3FX.num(e.rotation,0),a0:Math.atan2(ev.clientY-(b.top+b.height/2),ev.clientX-(b.left+b.width/2))};\n document.body.classList.add(\'fxRotating\')},true);\naddEventListener(\'pointermove\',ev=>{if(!rot)return;ev.preventDefault();const a=Math.atan2(ev.clientY-rot.cy,ev.clientX-rot.cx);let v=rot.start+(a-rot.a0)*180/Math.PI;\n if(ev.shiftKey)v=Math.round(v/15)*15;else{const n=Math.round(v/90)*90;if(Math.abs(v-n)<3)v=n}setRot(rot.e,v)});\nconst endRot=()=>{if(!rot)return;rot=null;document.body.classList.remove(\'fxRotating\')};\naddEventListener(\'pointerup\',endRot);addEventListener(\'pointercancel\',endRot);\nif(typeof page!==\'undefined\'&&page)render();\n})();\n' + "</script></body></html>")


def _spotify_duck(query: dict[str, list[str]]) -> dict[str, Any]:
    """Forwards duck/restore from a browser source to the spotis3mptify plugin (same process, local port)."""
    import urllib.error
    import urllib.request
    arg = lambda name, default="": str((query.get(name) or [default])[0])
    action = arg("action")
    if action not in {"duck", "restore", "state"}:
        return {"ok": False, "error": "unknown action"}
    port, secret = 17891, ""
    try:
        cfg = json.loads((app_root() / "data" / "settings.json").read_text(encoding="utf-8"))
        spot = (cfg.get("plugins") or {}).get("spotis3mptify") or {}
        port = int(spot.get("port") or 17891)
        secret = str(spot.get("shared_secret") or "")
    except Exception:
        pass
    body: dict[str, Any] = {"key": arg("key", "w3brows3r")[:200]}
    if action == "duck":
        body.update(target=_number(arg("target", "20"), 20, 0, 100), max_sec=_number(arg("max", "120"), 120, 1, 3600), fade_sec=_number(arg("fade", "2"), 2, 0, 30))
    elif action == "restore" and arg("fade"):
        body["fade_sec"] = _number(arg("fade"), 2, 0, 30)
    path = {"duck": "/volume/duck", "restore": "/volume/restore", "state": "/volume/duck-state"}[action]
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    if secret:
        req.add_header("X-Auth", secret)
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        return {"ok": False, "error": f"Spotis3mptify antwortet {exc.code}"}
    except Exception as exc:
        return {"ok": False, "error": f"Spotis3mptify nicht erreichbar: {exc}"}


# --- Spotify leiser bei Sounds/Videos (ueber Spotis3mptify) ---
assert PAGE_HTML.count("</body></html>") == 1
PAGE_HTML = PAGE_HTML.replace("</body></html>", "<script>" + '(()=>{/* Spotify leiser (Spotis3mptify), solange ein Sound/Video mit dieser Einstellung laeuft */\nconst active={};const keyOf=e=>slug+\':\'+e.id;\nconst elOf=m=>{const n=m&&m.closest&&m.closest(\'.el[id^="e-"]\');if(!n||!page)return null;const id=n.id.slice(2);return (page.elements||[]).find(x=>x.id===id)||null};\nconst wants=e=>!!e&&e.duckSpotify&&[\'sound\',\'video\'].includes(e.type)&&e.visibility!==\'static\';\nconst call=(q,keep)=>fetch(\'/api/spotify-duck?\'+new URLSearchParams(q),{cache:\'no-store\',keepalive:!!keep}).catch(()=>{});\nconst duck=ev=>{const m=ev.target;if(!(m instanceof HTMLMediaElement)||m.paused)return;const e=elOf(m);if(!wants(e))return;const d=Number(m.duration),rate=m.playbackRate||1;const left=Number.isFinite(d)&&d>0?(d-m.currentTime)/rate:Number(e.duration)||60;active[e.id]=e;call({action:\'duck\',key:keyOf(e),target:e.duckVolume??20,fade:e.duckFade??2,max:Math.ceil(Math.max(1,left)+3)})};\nconst release=ev=>{const m=ev.target;if(!(m instanceof HTMLMediaElement))return;const e=elOf(m);if(!e||!active[e.id])return;delete active[e.id];call({action:\'restore\',key:keyOf(e),fade:e.duckFade??2})};\n[\'playing\',\'seeked\'].forEach(t=>document.addEventListener(t,duck,true));\n[\'pause\',\'ended\'].forEach(t=>document.addEventListener(t,release,true));\naddEventListener(\'pagehide\',()=>{Object.values(active).forEach(e=>call({action:\'restore\',key:keyOf(e),fade:e.duckFade??2},true))});\n})();' + "</script></body></html>")

assert EDITOR_HTML.count("</body></html>") == 1
EDITOR_HTML = EDITOR_HTML.replace("</body></html>", "<script>" + '(()=>{/* Einstellung: Spotify leiser (Spotis3mptify) fuer Sounds und Videos */\nconst volLabel=q(\'elVolume\').closest(\'label\');\nvolLabel.insertAdjacentHTML(\'afterend\',\'<div id="duckFields" class="type-sound type-video">\'\n+\'<label class="field"><span>\'+L(\'Spotify leiser (Spotis3mptify)\',\'Lower Spotify (Spotis3mptify)\')+\'</span><select id="elDuck"><option value="no">\'+L(\'Nein\',\'No\')+\'</option><option value="yes">\'+L(\'Ja\',\'Yes\')+\'</option></select></label>\'\n+\'<label class="field duckOpt"><span>\'+L(\'Spotify währenddessen auf (%)\',\'Spotify meanwhile at (%)\')+\'</span><div class="rangeRow"><input id="elDuckVolume" type="range" min="0" max="100" value="20"><output id="elDuckVolumeValue">20%</output></div></label>\'\n+\'<label class="field duckOpt"><span>\'+L(\'Danach einblenden (Sekunden)\',\'Fade back in (seconds)\')+\'</span><input id="elDuckFade" type="number" min="0" max="30" step="0.5" value="2"></label>\'\n+\'<p class="muted duckOpt">\'+L(\'Solange der Sound bzw. das Video läuft, wird Spotify über Spotis3mptify auf diesen Wert gesenkt und danach auf die vorherige Lautstärke eingeblendet. Wirkt nur bei „Bei Ereignis“ oder Zeitplan und braucht ein aktives Spotify-Gerät (Premium).\',\'While the sound or video plays, Spotify is lowered to this value via Spotis3mptify and then faded back to the previous volume. Only for “On event” or schedule; needs an active Spotify device (Premium).\')+\'</p></div>\');\nconst ui=e=>{const on=!!e&&!!e.duckSpotify;q(\'duckFields\').querySelectorAll(\'.duckOpt\').forEach(n=>n.style.display=on?\'\':\'none\')};\nconst fillDuckBase=fillElement;fillElement=function(){const r=fillDuckBase.apply(this,arguments);const e=current();if(e){q(\'elDuck\').value=e.duckSpotify?\'yes\':\'no\';q(\'elDuckVolume\').value=e.duckVolume??20;q(\'elDuckVolumeValue\').textContent=Math.round(e.duckVolume??20)+\'%\';q(\'elDuckFade\').value=e.duckFade??2;ui(e)}return r};\nconst set=()=>{const e=current();if(!e)return;e.duckSpotify=q(\'elDuck\').value===\'yes\';e.duckVolume=+q(\'elDuckVolume\').value;e.duckFade=Math.max(0,Math.min(30,+q(\'elDuckFade\').value||0));q(\'elDuckVolumeValue\').textContent=e.duckVolume+\'%\';ui(e)};\n[\'elDuck\',\'elDuckVolume\',\'elDuckFade\'].forEach(id=>{q(id).addEventListener(\'input\',set);q(id).addEventListener(\'change\',set)});\n})();' + "</script></body></html>")


def _event_vars(value: Any) -> dict[str, str]:
    """Extra placeholders delivered by game plugins (e.g. 7D2D counters)."""
    if not isinstance(value, dict):
        return {}
    out: dict[str, str] = {}
    for key, item in list(value.items())[:80]:
        key = re.sub(r"[^a-z0-9_]", "", str(key).lower())[:40]
        if key and isinstance(item, (str, int, float, bool)):
            out[key] = str(item)[:300]
    return out


# --- 7 Days to Die als Seitenausloeser (Spielerfilter, Spiel-Platzhalter) ---
assert PAGE_HTML.count("</body></html>") == 1
PAGE_HTML = PAGE_HTML.replace("</body></html>", "<script>" + "(()=>{/* 7D2D: Spielerfilter + Spiel-Platzhalter */\nif(typeof matches==='function'&&!matches.w3b7d){const _m=matches;matches=function(e,d){if(d&&d.platform==='7d2d'){const t=page.trigger||e;if((t.platform||'')!=='7d2d')return false;const who=String(t.player||'').split(',').map(s=>s.trim().toLowerCase()).filter(Boolean);if(who.length&&!who.includes(String(d.user||'').trim().toLowerCase()))return false}return _m.apply(this,arguments)};matches.w3b7d=true}\nif(typeof text==='function'&&!text.w3b7d){const _t=text;text=function(e,d){const s=_t.apply(this,arguments);const v=d&&d.vars;return v?String(s).replace(/\\{([a-z0-9_]+)\\}/g,(all,k)=>Object.prototype.hasOwnProperty.call(v,k)?v[k]:all):s};text.w3b7d=true}\n})();" + "</script></body></html>")
assert EDITOR_HTML.count("</body></html>") == 1
EDITOR_HTML = EDITOR_HTML.replace("</body></html>", "<script>" + '(()=>{/* 7D2D als Seitenauslöser: Spielerwahl + Datenliste */\nconst get=id=>document.getElementById(id),plat=get(\'ptPlatform\');if(!plat)return;\neventCatalog[\'7d2d\']=[[\'player_death\',\'Spieler gestorben\',\'Player died\'],[\'zombie_kill\',\'Zombie/Gegner getötet\',\'Zombie/enemy killed\'],[\'animal_kill\',\'Tier getötet\',\'Animal killed\'],[\'kill\',\'Kill (mit Waffe/Headshot)\',\'Kill (with weapon/headshot)\'],[\'damage\',\'Schaden erhalten\',\'Damage taken\'],[\'spawn\',\'Gespawnt (auch nach Tod)\',\'Spawned (also after death)\'],[\'join\',\'Spiel betreten\',\'Joined game\'],[\'leave\',\'Spiel verlassen\',\'Left game\'],[\'game_chat\',\'Chatnachricht im Spiel\',\'In-game chat message\']];\nif(![...plat.options].some(o=>o.value===\'7d2d\')){const o=document.createElement(\'option\');o.value=\'7d2d\';o.textContent=\'7 Days to Die\';plat.append(o)}\nconst VARS=[[\'user\',\'Spielername\',\'Player name\',\'*\'],[\'deaths\',\'Tode gesamt (wie oft gestorben)\',\'Total deaths\',\'*\'],[\'zombie_kills\',\'Zombie-/Gegner-Kills gesamt\',\'Total zombie/enemy kills\',\'*\'],[\'animal_kills\',\'Tier-Kills gesamt\',\'Total animal kills\',\'*\'],[\'kills\',\'Kills gesamt (alle Wesen)\',\'Total kills (all entities)\',\'*\'],[\'damage_hits\',\'Treffer erhalten (Anzahl)\',\'Hits taken (count)\',\'*\'],[\'total_damage\',\'Schaden erhalten gesamt\',\'Total damage taken\',\'*\'],[\'spawns\',\'Spawns gesamt\',\'Total spawns\',\'*\'],[\'joins\',\'Beitritte gesamt\',\'Total joins\',\'*\'],[\'chat_messages\',\'Chatnachrichten gesamt\',\'Total chat messages\',\'*\'],[\'online_players\',\'Spieler online (Anzahl)\',\'Players online (count)\',\'*\'],[\'online_names\',\'Namen der Spieler online\',\'Names of online players\',\'*\'],[\'amount\',\'Zähler passend zum Ereignis (z. B. Tode beim Tod)\',\'Counter matching the event (e.g. deaths on death)\',\'*\'],[\'text\',\'Fertiger Ereignistext\',\'Ready-made event text\',\'*\'],[\'entity\',\'Getötetes Wesen\',\'Killed entity\',\'zombie_kill, animal_kill, kill\'],[\'weapon\',\'Waffe\',\'Weapon\',\'kill\'],[\'headshot\',\'Headshot (Ja/Nein)\',\'Headshot (yes/no)\',\'kill\'],[\'damage\',\'Schaden dieses Treffers\',\'Damage of this hit\',\'damage\'],[\'cause\',\'Schadensursache\',\'Damage cause\',\'damage\'],[\'spawn_type\',\'Spawn-Art (z. B. Died, LoadedGame)\',\'Spawn type (e.g. Died, LoadedGame)\',\'spawn\'],[\'message\',\'Chatnachricht\',\'Chat message\',\'game_chat\']];\nconst style=document.createElement(\'style\');style.textContent=\'.pt7Row{display:flex;gap:6px}.pt7Row select{flex:1}.pageTrigger .pt7Row button{flex:0 0 auto;padding:0 10px}.pt7Vars{margin-top:8px}.pt7Vars summary{cursor:pointer;color:#8be9fd;font-weight:700}.pt7Vars .pt7Scroll{max-height:320px;overflow:auto}.pt7Vars table{width:100%;border-collapse:collapse;font-size:12px}.pt7Vars th,.pt7Vars td{text-align:left;padding:5px;border-bottom:1px solid #30394c;vertical-align:top}.pt7Vars th{color:#a7d8ee}.pt7Vars button{font:inherit;padding:2px 6px;color:#8be9fd;background:#243047;border:1px solid #435775;border-radius:4px;cursor:pointer;white-space:nowrap}.pt7Vars tr.pt7Hit td{background:rgba(139,233,253,.08)}\';document.head.append(style);\nget(\'ptEvent\').closest(\'label\').insertAdjacentHTML(\'afterend\',\'<div id="pt7d" hidden><label>\'+L(\'Spieler (Name, mehrere mit Komma, leer = alle)\',\'Player (name, comma separated, empty = all)\')+\'<input id="ptPlayer" placeholder="godis3mpty"></label><label>\'+L(\'Gerade auf dem Server\',\'Currently on the server\')+\'<div class="pt7Row"><select id="ptPlayerOnline"></select><button type="button" id="ptPlayerReload" title="\'+L(\'Neu laden\',\'Reload\')+\'">↻</button></div></label><small id="pt7Status"></small><details class="pt7Vars" open><summary>\'+L(\'Daten aus dem Spiel (Platzhalter für Texte)\',\'Game data (placeholders for texts)\')+\'</summary><small>\'+L(\'Klick auf eine Variable kopiert sie. In Text-/Alert-Elementen einsetzen, z. B. „{user} ist zum {deaths}. Mal gestorben“.\',\'Click a variable to copy it. Use it in text/alert elements, e.g. “{user} died for the {deaths}. time”.\')+\'</small><div class="pt7Scroll"><table><thead><tr><th>Variable</th><th>\'+L(\'Bedeutung\',\'Meaning\')+\'</th><th>\'+L(\'Bei\',\'On\')+\'</th><th>\'+L(\'Aktuell\',\'Current\')+\'</th></tr></thead><tbody id="pt7Body"></tbody></table></div></details></div>\');\nlet data={players:[],connected:false},timer=0;\nconst names=()=>String(get(\'ptPlayer\').value||\'\').split(\',\').map(s=>s.trim()).filter(Boolean);\nfunction current(){const n=names()[0];const list=data.players||[];return (n&&list.find(p=>p.name.toLowerCase()===n.toLowerCase()))||(!n&&list.find(p=>p.online))||null}\nfunction table(){const p=current(),ev=get(\'ptEvent\').value,body=get(\'pt7Body\');body.innerHTML=\'\';for(const [k,de,en,on] of VARS){const tr=document.createElement(\'tr\');if(on!==\'*\'&&on.split(\', \').includes(ev))tr.className=\'pt7Hit\';const b=document.createElement(\'button\');b.type=\'button\';b.textContent=\'{\'+k+\'}\';b.onclick=async()=>{try{await navigator.clipboard.writeText(\'{\'+k+\'}\');b.textContent=L(\'kopiert\',\'copied\');setTimeout(()=>b.textContent=\'{\'+k+\'}\',900)}catch(e){}};const c1=document.createElement(\'td\');c1.append(b);const c2=document.createElement(\'td\');c2.textContent=L(de,en);const c3=document.createElement(\'td\');c3.textContent=on===\'*\'?L(\'immer\',\'always\'):on;const c4=document.createElement(\'td\');const s=p&&p.stats||{};c4.textContent=k===\'user\'?(p?p.name:\'–\'):(k in s?String(s[k]):\'–\');tr.append(c1,c2,c3,c4);body.append(tr)}}\nfunction onlineSelect(){const sel=get(\'ptPlayerOnline\'),online=(data.players||[]).filter(p=>p.online);sel.innerHTML=\'\';const first=document.createElement(\'option\');first.value=\'\';first.textContent=!data.available&&data.available!==undefined?L(\'7D2D-Plugin nicht verfügbar\',\'7D2D plugin unavailable\'):online.length?L(\'– Spieler auswählen –\',\'– choose player –\'):(data.connected?L(\'Niemand online\',\'Nobody online\'):L(\'Spiel nicht verbunden – Namen oben eintippen\',\'Game not connected – type the name above\'));sel.append(first);for(const p of online){const o=document.createElement(\'option\');o.value=p.name;o.textContent=p.name;sel.append(o)}const known=(data.players||[]).filter(p=>!p.online);if(known.length){const g=document.createElement(\'optgroup\');g.label=L(\'Bekannt, gerade offline\',\'Known, currently offline\');for(const p of known){const o=document.createElement(\'option\');o.value=p.name;o.textContent=p.name;g.append(o)}sel.append(g)}sel.disabled=!(data.players||[]).length;get(\'pt7Status\').textContent=data.connected?L(\'Spiel verbunden · \',\'Game connected · \')+online.length+L(\' online\',\' online\'):L(\'Spiel nicht verbunden. Spielername einfach eintippen.\',\'Game not connected. Just type the player name.\')}\nasync function load(){try{data=await fetch(\'/api/7d2d-players\',{cache:\'no-store\'}).then(r=>r.json())}catch(e){data={players:[],connected:false}}onlineSelect();table()}\nfunction refresh(){const on=plat.value===\'7d2d\';get(\'pt7d\').hidden=!on;if(!on){clearInterval(timer);timer=0;return}get(\'ptPlayer\').value=(page&&page.trigger&&page.trigger.player)||\'\';if(!timer){load();timer=setInterval(()=>{if(!document.hidden&&plat.value===\'7d2d\')load()},10000)}else table()}\nget(\'ptPlayer\').addEventListener(\'input\',()=>{if(page&&page.trigger)page.trigger.player=get(\'ptPlayer\').value;table()});\nget(\'ptPlayerOnline\').addEventListener(\'change\',()=>{const v=get(\'ptPlayerOnline\').value;if(!v)return;get(\'ptPlayer\').value=v;if(page&&page.trigger)page.trigger.player=v;get(\'ptPlayerOnline\').value=\'\';table()});\nget(\'ptPlayerReload\').onclick=load;\nplat.addEventListener(\'change\',()=>{if(page&&page.trigger&&plat.value!==\'7d2d\')delete page.trigger.player;refresh()});get(\'ptEvent\').addEventListener(\'change\',refresh);\nconst fp=fillPage;fillPage=function(){const r=fp.apply(this,arguments);refresh();return r};\nconst ins=get(\'elValueInsert\');if(ins){for(const [k,de,en] of VARS.slice(1)){if([\'text\',\'amount\'].includes(k)||[...ins.options].some(o=>o.value===\'{\'+k+\'}\'))continue;const o=document.createElement(\'option\');o.value=\'{\'+k+\'}\';o.textContent=\'{\'+k+\'} – 7D2D: \'+L(de,en);ins.append(o)}}\nif(page)refresh();\n})();' + "</script></body></html>")
assert MENU_HTML.count("kick:'Kick'}[p]||p)") == 1
MENU_HTML = MENU_HTML.replace("kick:'Kick'}[p]||p)", "kick:'Kick','7d2d':'7 Days to Die'}[p]||p)")


def _w3b_client_log(self, entries: Any) -> bool:
    """Timing-Log der Browserseiten (Stocken/Laden von Medien nachvollziehen)."""
    if not isinstance(entries, list):
        return False
    path = DATA_ROOT / "client.log"
    try:
        if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
            path.replace(path.with_suffix(".log.1"))
        lines = []
        for item in entries[:500]:
            if isinstance(item, dict):
                stamp = time.strftime("%H:%M:%S", time.localtime(float(item.get("t", 0)) / 1000 or time.time()))
                ms = int(float(item.get("t", 0)) % 1000)
                rest = {k: v for k, v in item.items() if k != "t"}
                lines.append(f"{stamp}.{ms:03d} " + json.dumps(rest, ensure_ascii=False)[:2000])
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + ("\n" if lines else ""))
        return True
    except Exception:
        return False


W3brows3rPlugin.client_log = _w3b_client_log


# ---------------------------------------------------------------------------
# [server 2026-12-16] Weitere Ausloeser + Chatbefehle mit Like-Kosten ("Befehle & Likes")
# Jeder Eintrag startet eine Seite ueber trigger_page (wie der Stream-Deck-Ausloeser), dadurch
# kann eine Seite beliebig viele Ausloeser haben. Chatbefehle koennen auf TikTok Likes kosten:
# Guthaben = Likes des Zuschauers in diesem Stream (Zaehler von al3rtalot) minus ausgegebene Likes.
# ---------------------------------------------------------------------------
W3C_FILE = DATA_ROOT / "commands.json"
W3C_SPENT_FILE = DATA_ROOT / "like_spent.json"
W3C_PLATFORMS = ("twitch", "youtube", "kick", "tiktok")
W3C_TEXT_KEYS = ("success", "insufficient", "cooldown", "user_cooldown")
W3C_DEFAULT_SETTINGS = {
    "balance_command": "!likes",
    "balance_text": "{user}, du hast gerade {likes} Likes Guthaben.",
    "balance_platforms": ["tiktok"],
}


def _w3c_state(self) -> dict[str, Any]:
    if getattr(self, "_w3c", None) is not None:
        return self._w3c
    with self._lock:
        return _w3c_init(self)


def _w3c_init(self) -> dict[str, Any]:
    st = getattr(self, "_w3c", None)
    if st is None:
        st = {"lock": threading.RLock(), "data": None, "last": {}, "last_user": {}, "seen": {},
              "spent": {}, "global_seen": 0, "room": "", "earned": {}, "names": {},
              "like_ids": set(), "comment_ids": set(), "notified": {}}
        try:
            raw = json.loads(W3C_SPENT_FILE.read_text(encoding="utf-8"))
            st["spent"] = {str(k): int(v) for k, v in (raw.get("spent") or {}).items()}
            st["room"] = str(raw.get("room") or "")
            if st["room"]:
                st["earned"] = dict(raw.get("earned", {}))
                st["names"] = dict(raw.get("names", {}))
                st["like_ids"] = set(raw.get("like_ids", []))
                st["global_seen"] = sum(st["earned"].values())
        except Exception:
            pass
        self._w3c = st
    return st


def _w3c_clean_entry(item: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    kind = "event" if item.get("type") == "event" else "command"
    entry = {
        "id": re.sub(r"[^a-f0-9]", "", str(item.get("id") or ""))[:16] or uuid.uuid4().hex[:8],
        "name": str(item.get("name") or "").strip()[:80],
        "enabled": bool(item.get("enabled", True)),
        "type": kind,
        "page": _slug(item.get("page") or "") if item.get("page") else "",
        "cooldown": int(_number(item.get("cooldown"), 0, 0, 86400)),
        "user_cooldown": int(_number(item.get("user_cooldown"), 0, 0, 86400)),
    }
    if kind == "command":
        cmd = str(item.get("command") or "").strip().lower().split(" ")[0][:40]
        if cmd and not cmd.startswith("!"):
            cmd = "!" + cmd
        entry["command"] = cmd
        platforms = item.get("platforms") if isinstance(item.get("platforms"), list) else ["tiktok"]
        entry["platforms"] = [p for p in W3C_PLATFORMS if p in platforms]
        entry["like_cost"] = int(_number(item.get("like_cost"), 0, 0, 100000000))
        texts = item.get("texts") if isinstance(item.get("texts"), dict) else {}
        entry["texts"] = {k: str(texts.get(k) or "")[:400] for k in W3C_TEXT_KEYS}
    else:
        platform = str(item.get("platform") or "all").lower()
        entry["platform"] = platform if platform in PLATFORMS else "all"
        entry["event"] = str(item.get("event") or "").strip().lower()[:80]
        entry["gift_name"] = str(item.get("gift_name") or "").strip()[:120]
        entry["min_gift_count"] = int(_number(item.get("min_gift_count"), 1, 1, 1000000))
    return entry


def _w3c_data(self) -> dict[str, Any]:
    st = _w3c_state(self)
    with st["lock"]:
        if st["data"] is None:
            try:
                raw = json.loads(W3C_FILE.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
            entries = [e for e in (_w3c_clean_entry(i) for i in (raw.get("entries") or [])) if e]
            settings = {**W3C_DEFAULT_SETTINGS, **(raw.get("settings") if isinstance(raw.get("settings"), dict) else {})}
            st["data"] = {"entries": entries, "settings": settings}
        return copy.deepcopy(st["data"])


def _w3c_save(self, raw: dict[str, Any]) -> dict[str, Any]:
    entries = [e for e in (_w3c_clean_entry(i) for i in (raw.get("entries") or [])) if e]
    seen: dict[str, str] = {}
    for e in entries:
        if e["type"] != "command" or not e["enabled"]:
            continue
        if not re.fullmatch(r"![a-z0-9äöüß_\-]{1,30}", e["command"] or ""):
            raise ValueError(f"Ungueltiger Befehl bei '{e['name'] or e['id']}': {e['command'] or '(leer)'}")
        for p in e["platforms"]:
            key = f"{p}|{e['command']}"
            if key in seen:
                raise ValueError(f"{e['command']} ist auf {p} doppelt vergeben ('{seen[key]}' und '{e['name']}')")
            seen[key] = e["name"] or e["id"]
    s = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
    bal = str(s.get("balance_command") or "").strip().lower().split(" ")[0][:40]
    settings = {
        "balance_command": ("!" + bal.lstrip("!")) if bal else "",
        "balance_text": str(s.get("balance_text") or "")[:400],
        "balance_platforms": [p for p in W3C_PLATFORMS if p in (s.get("balance_platforms") or [])],
    }
    st = _w3c_state(self)
    with st["lock"]:
        st["data"] = {"entries": entries, "settings": settings}
        _atomic_json(W3C_FILE, st["data"])
    return copy.deepcopy(st["data"])


# ---- Like-Guthaben ------------------------------------------------------------
def _w3c_room(self, room: str) -> None:
    st = _w3c_state(self)
    with st["lock"]:
        if room and room != st["room"]:
            for name in ("spent", "earned", "names", "like_ids", "comment_ids", "notified"):
                st[name].clear()
            st["room"] = room
            st["global_seen"] = 0
            _w3c_persist_spent(self)


def _w3c_likes(self, identity, user, count):
    uid, mid, room = identity["uid"], identity["mid"], identity["room"]
    if not uid or not mid or not room or type(count) is not int or count <= 0:
        return
    st = _w3c_state(self)
    with st["lock"]:
        if not st["room"]:
            _w3c_room(self, room)
        if room != st["room"] or mid in st["like_ids"]:
            return
        st["like_ids"].add(mid)
        st["earned"][uid] = st["earned"].get(uid, 0) + count
        st["names"][uid] = user
        st["global_seen"] += count


W3brows3rPlugin.command_room = _w3c_room
W3brows3rPlugin.command_likes = _w3c_likes


def _w3c_balance(self, identity) -> tuple[str, int, int]:
    st = _w3c_state(self)
    with st["lock"]:
        key = identity.get("uid", "")
        earned = st["earned"].get(key, 0) if identity.get("room") == st["room"] else 0
        return key, earned, max(0, earned - st["spent"].get(key, 0))


def _w3c_persist_spent(self) -> None:
    st = _w3c_state(self)
    try:
        _atomic_json(W3C_SPENT_FILE, {
            "spent": st["spent"], "room": st["room"], "earned": st["earned"],
            "names": st["names"], "like_ids": list(st["like_ids"]),
        })
    except Exception as exc:
        if self._host:
            self._host.log(PLUGIN_ID, f"Befehle & Likes: Speichern fehlgeschlagen: {exc}")


# ---- Verarbeitung ---------------------------------------------------------------
def _w3c_format(template: str, values: dict[str, Any]) -> str:
    out = str(template or "")
    for key, value in values.items():
        out = out.replace("{" + key + "}", str(value))
    return out.strip()[:480]


def _w3c_reply(self, platform: str, template: str, values: dict[str, Any]) -> None:
    text = _w3c_format(template, values)
    if not text or self._host is None:
        return
    try:
        if platform == "tiktok":
            # Match the sender's length limit before registering the echo.
            text = " ".join(text.split())
            if len(text) > 240:
                text = text[:237].rstrip() + "..."
        self._host.send_platform_message(platform, text, sender="w3c_tiktok" if platform == "tiktok" else PLUGIN_ID)
    except Exception as exc:
        self._host.log(PLUGIN_ID, f"Befehle & Likes: Antwort nicht gesendet ({platform}): {exc}")


def _w3c_fire(self, entry: dict[str, Any], user: str, text: str, amount: Any) -> bool:
    if not entry.get("page") or not self.page(entry["page"]):
        if self._host:
            self._host.log(PLUGIN_ID, f"Befehle & Likes: '{entry.get('name')}' hat keine gueltige Seite")
        return False
    query = {"user": [user], "text": [text], "title": [entry.get("name") or ""], "amount": ["" if amount is None else str(amount)]}
    return bool(self.trigger_page(entry["page"], query))


def _w3c_lookup(data, platform, word):
    settings = data["settings"]
    if word and word == settings.get("balance_command") and platform in settings.get("balance_platforms", []):
        return True, None
    entry = next((e for e in data["entries"] if e["type"] == "command" and e["enabled"]
                  and e["command"] == word and platform in e["platforms"]), None)
    return False, entry


def _w3c_owns_tiktok_command(self, text):
    word = text.strip().partition(" ")[0].lower()
    if not word.startswith("!"):
        return False
    balance, entry = _w3c_lookup(_w3c_data(self), "tiktok", word)
    return balance or entry is not None


W3brows3rPlugin.owns_tiktok_command = _w3c_owns_tiktok_command


def _w3c_handle(self, message: dict[str, Any]) -> None:
    platform = str(message.get("platform") or message.get("source_platform") or "").lower()
    if platform not in W3C_PLATFORMS:
        return
    event_type = str(message.get("event_type") or message.get("type") or message.get("message_type") or "").lower()
    if event_type.startswith(platform + "_"):
        event_type = event_type[len(platform) + 1:]
    message_type = str(message.get("message_type") or "").lower()
    user = str(message.get("user") or message.get("username") or message.get("display_name") or "")
    text = str(message.get("text") or message.get("content") or "").strip()
    data = _w3c_data(self)
    st = _w3c_state(self)
    now = time.time()
    is_chat = message_type in {"chat", "message", "comment"} or event_type in {"chat", "message", "comment"}

    if is_chat:
        if not text.startswith("!"):
            return
        # Chatnachrichten kommen ueber zwei Wege an dieses Plugin -> nur einmal verarbeiten.
        tt = platform == "tiktok"
        identity = (message.get("raw") or {}).get("w3c", {}) if tt else {}
        if tt and (not identity or message.get("source_plugin_id") != "tiktok_chat"):
            return
        mid = str(message.get("message_id") or "")
        key = ("id|" + mid) if mid else f"{platform}|{user}|{text}"
        if tt:
            mid = identity.get("mid") or mid
            key = ("tt|" + mid) if mid else f"tt|{identity.get('uid')}|{text}"
        window = 30.0 if mid else 1.5  # ohne ID nur die quasi gleichzeitige Doppelzustellung abfangen
        with st["lock"]:
            if tt and mid:
                if mid in st["comment_ids"]:
                    return
                st["comment_ids"].add(mid)
            for k, ts in list(st["seen"].items()):
                if now - ts > 30:
                    st["seen"].pop(k, None)
            if key in st["seen"] and now - st["seen"][key] < window:
                return
            st["seen"][key] = now
        word, _, args = text.partition(" ")
        word = word.lower()
        settings = data["settings"]
        is_balance, entry = _w3c_lookup(data, platform, word)
        if is_balance:
            _, earned, balance = _w3c_balance(self, identity)
            _w3c_reply(self, platform, settings.get("balance_text") or "", {"user": user, "likes": balance, "earned": earned})
            return
        if entry is None:
            return
        texts = entry["texts"]
        cost = entry["like_cost"] if platform == "tiktok" else 0
        values = {"user": user, "command": entry["command"], "name": entry["name"], "cost": cost, "likes": "", "missing": 0, "seconds": 0}
        viewer = identity.get("uid") or user.casefold()
        ukey = f"{entry['id']}|{platform}|{viewer}"
        command_key = (platform, entry["id"]) if tt else entry["id"]
        with st["lock"]:
            for kind, last in (("cooldown", st["last"].get(command_key, 0)),
                               ("user_cooldown", st["last_user"].get(ukey, 0))):
                until = last + entry[kind]
                if until <= now:
                    continue
                if tt:
                    if st["notified"].get(ukey, 0) > now:
                        return
                    st["notified"][ukey] = max(until, st["last_user"].get(ukey, 0) + entry["user_cooldown"])
                values["seconds"] = int(until - now) + 1
                _w3c_reply(self, platform, texts.get(kind), values)
                return
            if cost > 0:
                key, earned, balance = _w3c_balance(self, identity)
                values["likes"] = balance
                if balance < cost:
                    values["missing"] = cost - balance
                    _w3c_reply(self, platform, texts.get("insufficient"), values)
                    return
            if not _w3c_fire(self, entry, user, args.strip(), cost or None):
                return
            if cost > 0:
                st["spent"][key] = int(st["spent"].get(key, 0)) + cost
                values["likes"] = balance - cost
                _w3c_persist_spent(self)
            st["last"][command_key] = now
            st["last_user"][ukey] = now
        self._host and self._host.log(PLUGIN_ID, f"Befehle & Likes: {user} -> {entry['command']} ({entry['name']}, {platform}"
                                      + (f", {cost} Likes" if cost else "") + ")")
        _w3c_reply(self, platform, texts.get("success"), values)
        return

    # weitere Ereignis-Ausloeser
    gift_name = str(message.get("gift_name") or "").strip().casefold()
    try:
        gift_count = int(message.get("gift_count") or message.get("amount") or 1)
    except (TypeError, ValueError):
        gift_count = 1
    for entry in data["entries"]:
        if entry["type"] != "event" or not entry["enabled"] or not entry["event"]:
            continue
        if entry["platform"] not in ("all", platform) or entry["event"] != event_type:
            continue
        if entry["gift_name"] and entry["gift_name"].casefold() != gift_name:
            continue
        if entry["event"] in {"gift", "gifts"} and gift_count < entry["min_gift_count"]:
            continue
        with st["lock"]:
            if now - st["last"].get(entry["id"], 0) < entry["cooldown"]:
                continue
            st["last"][entry["id"]] = now
        _w3c_fire(self, entry, user, text, message.get("amount"))


_w3c_orig_on_message = W3brows3rPlugin.on_message


def _w3c_on_message(self, message: dict[str, Any]) -> None:
    _w3c_orig_on_message(self, message)
    try:
        _w3c_handle(self, message)
    except Exception as exc:
        if self._host is not None:
            self._host.log(PLUGIN_ID, f"Befehle & Likes Fehler: {type(exc).__name__}: {exc}")


W3brows3rPlugin.on_message = _w3c_on_message


def _w3c_api_state(self) -> dict[str, Any]:
    data = _w3c_data(self)
    st = _w3c_state(self)
    with st["lock"]:
        board, names = st["earned"].copy(), st["names"].copy()
        global_total, spent = st["global_seen"], st["spent"].copy()
    top = sorted(board.items(), key=lambda kv: -kv[1])[:15]
    return {"ok": True, **data, "pages": [{"slug": p["slug"], "name": p.get("name") or p["slug"]} for p in self.pages()],
            "catalog": self.event_catalog(), "global_likes": global_total,
            "balances": [{"user": names.get(k, k), "earned": v, "spent": int(spent.get(k, 0)), "balance": max(0, v - int(spent.get(k, 0)))} for k, v in top]}


# ---- HTTP + Oberflaeche -------------------------------------------------------------
_w3c_orig_do_get = _Handler.do_GET
_w3c_orig_do_post = _Handler.do_POST


def _w3c_do_get(self) -> None:
    path = urlparse(self.path).path
    if path in ("/w3bbrows3r-befehle", "/w3brows3r-befehle"):
        return self._send(200, W3C_HTML, "text/html; charset=utf-8")
    if path == "/api/commands":
        return self._json(200, _w3c_api_state(self.plugin))
    return _w3c_orig_do_get(self)


def _w3c_do_post(self) -> None:
    path = urlparse(self.path).path
    if path == "/api/commands":
        try:
            saved = _w3c_save(self.plugin, self._body_json())
            return self._json(200, {"ok": True, **saved})
        except ValueError as exc:
            return self._json(200, {"ok": False, "error": str(exc)})
    match = re.fullmatch(r"/api/commands/test/([a-f0-9]+)", path)
    if match:
        entry = next((e for e in _w3c_data(self.plugin)["entries"] if e["id"] == match.group(1)), None)
        ok = bool(entry) and _w3c_fire(self.plugin, entry, "TestUser", "Test", entry.get("like_cost") or None)
        return self._json(200, {"ok": ok, "error": "" if ok else "Seite fehlt oder Eintrag nicht gespeichert"})
    return _w3c_orig_do_post(self)


_Handler.do_GET = _w3c_do_get
_Handler.do_POST = _w3c_do_post

_w3c_orig_index_html = W3brows3rPlugin.index_html
_w3c_orig_editor_html = W3brows3rPlugin.editor_html


def _w3c_index_html(self) -> str:
    html = _w3c_orig_index_html(self)
    return html.replace('<div class="topActions">', '<div class="topActions"><a class="btn secondary" href="/w3bbrows3r-befehle">💬 Befehle &amp; Likes</a>', 1)


W3C_EDITOR_JS = r'''<script>(()=>{let last="",data=null;const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
async function load(){try{data=await fetch("/api/commands",{cache:"no-store"}).then(r=>r.json())}catch(e){data=null}}
function slug(){try{return (typeof oldSlug!=="undefined"&&oldSlug)||(typeof page!=="undefined"&&page&&page.slug)||""}catch(e){return ""}}
function render(){const host=document.getElementById("pageTriggerGroup");if(!host)return;let box=document.getElementById("w3cBox");
 if(!box){box=document.createElement("div");box.id="w3cBox";box.className="groupBody deckBox";host.appendChild(box)}
 const s=slug(),list=((data&&data.entries)||[]).filter(e=>e.page===s);
 box.innerHTML=`<div class="deckTitle">Weitere Auslöser &amp; Chatbefehle</div>`+(list.length?list.map(e=>`<div class="muted" style="margin:3px 0">${e.enabled?"●":"○"} ${e.type==="command"?`<b>${esc(e.command)}</b> ${esc(e.name)} · ${esc((e.platforms||[]).join(", "))}${e.like_cost?` · ${e.like_cost} Likes`:""}`:`${esc(e.name||"Ereignis")} · ${esc(e.platform)} / ${esc(e.event)}${e.gift_name?" · "+esc(e.gift_name):""}`}</div>`).join(""):`<p class="muted">Keine. Hier kannst du der Seite beliebig viele weitere Auslöser geben, z. B. TikTok-Chatbefehle mit Like-Kosten.</p>`)+
 `<div class="deckBtns"><a class="btn secondary" href="${"/"}w3bbrows3r-befehle?page=${encodeURIComponent(s)}" target="_blank">Befehle &amp; Likes bearbeiten</a></div>`}
setInterval(async()=>{const s=slug();if(s!==last||!data||Date.now()-(window.__w3cT||0)>10000){last=s;window.__w3cT=Date.now();await load();render()}else if(!document.getElementById("w3cBox"))render()},1500);
document.addEventListener("visibilitychange",async()=>{if(!document.hidden){await load();render()}});})()</script>'''


def _w3c_editor_html(self, slug: str) -> str:
    html = _w3c_orig_editor_html(self, slug)
    return html.replace("</body>", W3C_EDITOR_JS + "</body>", 1) if "</body>" in html else html + W3C_EDITOR_JS


W3brows3rPlugin.index_html = _w3c_index_html
W3brows3rPlugin.editor_html = _w3c_editor_html

W3C_HTML = r'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Befehle & Likes · w3bbrows3r</title><link rel="stylesheet" href="/static/css/app.css"><style>
html,body{height:100%;overflow-x:hidden}body{overflow-y:auto}.content{max-width:1280px;margin:0 auto;padding:18px 22px 40px}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;flex-wrap:wrap}.top h2{margin:0}.sub{color:var(--muted);margin-top:4px}
.topActions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.topActions select{width:auto}
.card{padding:14px;margin:14px 0}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(380px,1fr));gap:14px}
.ent{padding:14px;display:flex;flex-direction:column;gap:10px}.ent.off{opacity:.6}.ent.dirty{outline:2px solid #f5a524}
.head{display:flex;gap:8px;align-items:center}.head input{flex:1;font-weight:700}.badge{font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid var(--cyan);color:var(--cyan);white-space:nowrap}
.fRow{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px}.fRow.three{grid-template-columns:1fr 1fr 1fr}label{display:block;font-size:12px;color:var(--muted)}
label input:not([type=checkbox]),label select,label textarea{width:100%;box-sizing:border-box;margin-top:3px}label textarea{min-height:44px;resize:vertical}
.chks{display:flex;gap:12px;flex-wrap:wrap}.chk{display:inline-flex!important;align-items:center;gap:6px;color:var(--text)!important;font-size:13px!important}.chk input{width:auto;margin:0}
.btnLine{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.hint{font-size:11.5px;color:var(--muted);line-height:1.5}
details summary{cursor:pointer;color:var(--cyan);font-size:13px}.bal{display:flex;flex-wrap:wrap;gap:6px}.bal span{font-size:12px;padding:3px 8px;border-radius:8px;border:1px solid var(--line)}
#toast{position:fixed;right:18px;bottom:18px;padding:10px 14px;border-radius:10px;background:var(--panel);border:1px solid var(--line);opacity:0;transition:opacity .2s;z-index:99;pointer-events:none}#toast.show{opacity:1}
.empty{padding:26px;text-align:center;color:var(--muted)}
</style><script>fetch("/api/theme",{cache:"no-store"}).then(r=>r.json()).then(t=>{const m=matchMedia("(prefers-color-scheme: light)"),s=String(t&&t.scheme||"system"),eff=s==="system"?(m.matches?"light":"dark"):s,root=document.documentElement;root.dataset.colorScheme=eff;if(eff!=="custom")return;const c=Object.assign({background:"#070914",panel:"#111421",text:"#f7f8ff",accent:"#865cff",secondary:"#5fd7ff"},t.custom_colors||{});for(const [k,v] of [["--bg",c.background],["--panel",c.panel],["--panel2",c.panel],["--soft",c.panel],["--line",c.secondary],["--text",c.text],["--muted",c.text],["--purple",c.accent],["--cyan",c.secondary]])root.style.setProperty(k,v)}).catch(()=>{})</script>
</head><body><main class="content">
<div class="top"><div><h2>Befehle &amp; Likes</h2><div class="sub">Weitere Auslöser für deine w3bbrows3r-Seiten: Chatbefehle (auf TikTok mit Like-Kosten) und zusätzliche Ereignisse.</div></div>
<div class="topActions"><a class="btn secondary" href="/w3bbrows3r">← w3bbrows3r</a><select id="filter"><option value="">Alle Seiten</option></select><button type="button" class="secondary" id="addEvent">+ Ereignis</button><button type="button" id="addCmd">+ Chatbefehl</button></div></div>
<section class="card"><details><summary>Like-Guthaben &amp; Kontostand-Befehl</summary>
<p class="hint">Guthaben = Likes, die ein Zuschauer in diesem TikTok-Stream gegeben hat, minus eingelöste Likes. Beim TikTok-Livegang startet jeder wieder bei 0. Like-Kosten gelten nur auf TikTok; auf anderen Plattformen ist ein Befehl kostenlos.</p>
<div class="fRow"><label>Kontostand-Befehl (leer = aus)<input id="balCmd" placeholder="!likes"></label><label>Plattformen<span class="chks" id="balPlat"></span></label></div>
<label>Antwort ({user}, {likes} = Guthaben, {earned} = Likes gesamt)<textarea id="balText"></textarea></label>
<div class="btnLine" style="margin-top:8px"><button type="button" id="saveSet">Speichern</button><span class="hint" id="glob"></span></div>
<div class="bal" id="balances" style="margin-top:8px"></div></details></section>
<div class="grid" id="grid"></div></main><div id="toast"></div>
<script>
const q=id=>document.getElementById(id),esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
const PL=[["twitch","Twitch"],["youtube","YouTube"],["kick","Kick"],["tiktok","TikTok"]];
const TX=[["success","Antwort bei Erfolg"],["insufficient","Antwort bei zu wenig Likes"],["cooldown","Antwort wenn gesperrt (alle)"],["user_cooldown","Antwort wenn gesperrt (pro Zuschauer)"]];
let D={entries:[],settings:{},pages:[],catalog:{}},dirty=new Set();const TT=new URLSearchParams(location.search).get("platform")==="tiktok";const isTT=e=>e.type==="command"?(e.platforms||[]).includes("tiktok"):(e.platform==="tiktok"||e.platform==="all");
function toast(t){const n=q("toast");n.textContent=t;n.classList.add("show");clearTimeout(n._t);n._t=setTimeout(()=>n.classList.remove("show"),3000)}
const uid=()=>Math.random().toString(16).slice(2,10);
function pageOpts(sel){return `<option value="">— Seite wählen —</option>`+D.pages.map(p=>`<option value="${esc(p.slug)}" ${p.slug===sel?"selected":""}>${esc(p.name)}</option>`).join("")}
function evOpts(pf,sel){const set=new Set();(pf==="all"?Object.values(D.catalog).flat():(D.catalog[pf]||[])).forEach(e=>set.add(e));if(sel)set.add(sel);return [...set].sort().map(e=>`<option ${e===sel?"selected":""}>${esc(e)}</option>`).join("")}
function card(e){const p=`<label>Alert-Seite<select data-f="page">${pageOpts(e.page)}</select></label>`;
 const common=`<div class="fRow"><label>Sperre alle (s)<input type="number" min="0" data-f="cooldown" value="${e.cooldown||0}"></label>${e.type==="command"?`<label>Sperre pro Zuschauer (s)<input type="number" min="0" data-f="user_cooldown" value="${e.user_cooldown||0}"></label>`:"<span></span>"}</div>`;
 let body;
 if(e.type==="command"){body=`<div class="fRow"><label>Chatbefehl<input data-f="command" value="${esc(e.command)}" placeholder="!konfetti"></label>${p}</div>
 <div class="fRow"><label>${TT?"Like-Kosten (0 = kostenlos)":"Like-Kosten (TikTok, 0 = kostenlos)"}<input type="number" min="0" data-f="like_cost" value="${e.like_cost||0}"></label>${TT?"<span></span>":`<label>Plattformen<span class="chks">${PL.map(([k,l])=>`<label class="chk"><input type="checkbox" data-plat="${k}" ${(e.platforms||[]).includes(k)?"checked":""}>${l}</label>`).join("")}</span></label>`}</div>${common}
 <details ${Object.values(e.texts||{}).some(Boolean)?"":"open"}><summary>Antworten im Chat (leer = keine Antwort)</summary>${TX.map(([k,l])=>`<label>${l}<textarea data-t="${k}" placeholder="${esc(ph(k))}">${esc((e.texts||{})[k]||"")}</textarea></label>`).join("")}
 <p class="hint">Variablen: {user}, {command}, {name}, {cost} = Kosten, {likes} = Guthaben, {missing} = fehlende Likes, {seconds} = Restsperre</p></details>`}
 else{body=`<div class="fRow three">${TT?`<input type="hidden" data-f="platform" value="tiktok"><span></span>`:`<label>Plattform<select data-f="platform"><option value="all">Alle</option>${PL.map(([k,l])=>`<option value="${k}" ${k===e.platform?"selected":""}>${l}</option>`).join("")}</select></label>`}<label>Ereignis<select data-f="event">${evOpts(e.platform||"all",e.event)}</select></label>${p}</div>
 <div class="fRow"><label>Geschenkname (leer = alle)<input data-f="gift_name" value="${esc(e.gift_name)}"></label><label>Mindestanzahl Geschenke<input type="number" min="1" data-f="min_gift_count" value="${e.min_gift_count||1}"></label></div>${common}`}
 return `<section class="card ent ${e.enabled?"":"off"} ${dirty.has(e.id)?"dirty":""}" data-id="${e.id}"><div class="head"><input data-f="name" value="${esc(e.name)}" placeholder="Name, z. B. Konfetti"><span class="badge">${e.type==="command"?"Chatbefehl":"Ereignis"}</span></div>${body}
 <div class="btnLine"><button type="button" data-save>Speichern</button><button type="button" class="secondary" data-test>▶ Testen</button><label class="chk"><input type="checkbox" data-f="enabled" ${e.enabled?"checked":""}> aktiv</label><button type="button" class="disconnect" data-del style="margin-left:auto">Löschen</button></div></section>`}
const DEFTX={"success": "{user} hat {cost} Likes für {name} eingelöst! Rest: {likes}", "insufficient": "{user}, dir fehlen noch {missing} Likes für {command} (du hast {likes}).", "cooldown": "{command} ist noch {seconds} s gesperrt.", "user_cooldown": "{user}, du kannst {command} in {seconds} s wieder nutzen."};function ph(k){return DEFTX[k]}
function read(c){const e=D.entries.find(x=>x.id===c.dataset.id);c.querySelectorAll("[data-f]").forEach(i=>{e[i.dataset.f]=i.type==="checkbox"?i.checked:(i.type==="number"?Number(i.value)||0:i.value)});
 if(e.type==="command"){if(!TT)e.platforms=[...c.querySelectorAll("[data-plat]:checked")].map(i=>i.dataset.plat);e.texts={};c.querySelectorAll("[data-t]").forEach(t=>e.texts[t.dataset.t]=t.value)}return e}
function render(){const f=q("filter").value,list=D.entries.filter(e=>(!f||e.page===f)&&(!TT||isTT(e)));q("grid").innerHTML=list.length?list.map(card).join(""):`<div class="empty">Noch keine Einträge${f?" für diese Seite":""}. Lege oben einen Chatbefehl oder ein Ereignis an.</div>`;
 q("grid").querySelectorAll(".ent").forEach(c=>{const id=c.dataset.id;
  c.addEventListener("input",ev=>{dirty.add(id);c.classList.add("dirty");if(ev.target.dataset.f==="platform"){c.querySelector("[data-f=event]").innerHTML=evOpts(ev.target.value,"")}});
  c.querySelector("[data-save]").onclick=()=>{read(c);save()};
  c.querySelector("[data-test]").onclick=async()=>{if(dirty.has(id)){toast("Erst speichern");return}const r=await fetch("/api/commands/test/"+id,{method:"POST"}).then(r=>r.json()).catch(()=>({ok:false}));toast(r.ok?"Seite ausgelöst ✓":(r.error||"Fehler"))};
  c.querySelector("[data-del]").onclick=()=>{if(!confirm("Eintrag löschen?"))return;D.entries=D.entries.filter(x=>x.id!==id);dirty.delete(id);save()};
 })}
async function save(){document.querySelectorAll(".ent.dirty").forEach(read);const r=await fetch("/api/commands",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({entries:D.entries,settings:readSet()})}).then(r=>r.json()).catch(e=>({ok:false,error:String(e)}));
 if(!r.ok){toast(r.error||"Fehler");return}D.entries=r.entries;D.settings=r.settings;dirty.clear();toast("Gespeichert");render()}
function readSet(){return {balance_command:q("balCmd").value,balance_text:q("balText").value,balance_platforms:[...document.querySelectorAll("[data-balplat]:checked")].map(i=>i.dataset.balplat)}}
function setForm(){const s=D.settings||{};q("balCmd").value=s.balance_command||"";q("balText").value=s.balance_text||"";q("balPlat").innerHTML=PL.map(([k,l])=>`<label class="chk"><input type="checkbox" data-balplat="${k}" ${(s.balance_platforms||[]).includes(k)?"checked":""}>${l}</label>`).join("");stats()}
function stats(){q("glob").textContent=D.global_likes!=null?`Likes in diesem Stream: ${D.global_likes}`:"";q("balances").innerHTML=(D.balances||[]).map(b=>`<span>${esc(b.user)}: <b>${b.balance}</b> (${b.earned} − ${b.spent})</span>`).join("")}
function add(type){const f=q("filter").value;const e=type==="command"?{id:uid(),type,name:"",enabled:true,command:"",platforms:["tiktok"],like_cost:0,cooldown:0,user_cooldown:0,page:f,texts:Object.assign({},DEFTX)}:{id:uid(),type,name:"",enabled:true,platform:"tiktok",event:"",gift_name:"",min_gift_count:1,cooldown:0,page:f};D.entries.unshift(e);dirty.add(e.id);render();q("grid").querySelector("input").focus()}
q("addCmd").onclick=()=>add("command");q("addEvent").onclick=()=>add("event");q("saveSet").onclick=save;q("filter").onchange=render;
(async()=>{if(TT){document.title="TikTok-Befehle & Likes";document.querySelector(".top h2").textContent="TikTok-Befehle & Likes";document.querySelector(".top .sub").textContent="Chatbefehle mit Like-Kosten und weitere TikTok-Auslöser für deine w3bbrows3r-Seiten."}D=await fetch("/api/commands",{cache:"no-store"}).then(r=>r.json());q("filter").innerHTML+=D.pages.map(p=>`<option value="${esc(p.slug)}">${esc(p.name)}</option>`).join("");q("filter").value=new URLSearchParams(location.search).get("page")||"";setForm();render()})();
setInterval(async()=>{const d=await fetch("/api/commands",{cache:"no-store"}).then(r=>r.json()).catch(()=>null);if(d&&d.ok){D.global_likes=d.global_likes;D.balances=d.balances;stats()}},5000);
</script></body></html>'''


# --- Bauchbinde (lower third) element -------------------------------------
ELEMENT_TYPES.add("bauchbinde")
W3LT_JS = "<script>" + r'''window.W3LT=(()=>{
const PL={twitch:['Twitch','#9146FF'],tiktok:['TikTok','#FE2C55'],youtube:['YouTube','#FF0033'],kick:['Kick','#53FC18'],'7d2d':['7D2D','#d35400']};
const LABEL={follow:'Follow',follower:'Follow',new_follow:'Follow',new_follower:'Follow',subscribe:'Sub',sub:'Sub',subscription:'Sub',resub:'Resub',gift:'Gift',gifts:'Gift',sub_gift:'Gift-Sub',gift_sub:'Gift-Sub',raid:'Raid',bits:'Bits',cheer:'Bits',donation:'Tip',donate:'Tip',tip:'Tip',share:'Share',shares:'Share',like:'Likes',likes:'Likes',like_threshold:'Likes',global_like_threshold:'Likes',member:'Member',membership:'Member',sponsor:'Member',superchat:'SuperChat',super_chat:'SuperChat',supersticker:'Sticker',channel_points:'Punkte',join:'Join',chat:'Chat',message:'Chat',comment:'Chat',top_liker:'Top',top_gifter:'Top',viewer_streak:'Streak',watch_streak:'Streak'};
const TPL={follow:'{user} folgt jetzt!',subscribe:'{user} hat abonniert!',sub:'{user} hat abonniert!',subscription:'{user} hat abonniert!',resub:'{user} ist wieder dabei!',gift:'{user} schickt {gift_count}× {gift_name}',sub_gift:'{user} verschenkt {amount} Subs!',raid:'{user} raidet mit {amount} Zuschauern!',bits:'{user} cheert {amount} Bits!',cheer:'{user} cheert {amount} Bits!',donation:'{user} spendet {amount}!',tip:'{user} spendet {amount}!',share:'{user} hat den Stream geteilt!',like:'{user} schickt {amount} Likes',like_threshold:'{user} hat {amount} Likes erreicht!',global_like_threshold:'Wir haben {amount} Likes!',member:'{user} ist jetzt Mitglied!',membership:'{user} ist jetzt Mitglied!',superchat:'{user}: {text}',super_chat:'{user}: {text}',channel_points:'{user} löst {title} ein',join:'{user} ist da!',chat:'{user}: {text}',message:'{user}: {text}',comment:'{user}: {text}',viewer_streak:'{user} schaut seit {amount} Streams!',_:'{user} · {event}'};
const CHAT=['chat','message','comment','chat_no_alert'];
const NOISE=['like','join','top_liker','top_gifter','popularity','viewer_count','viewers','command_executed','page_trigger','bomb','leekrun','leekmates','stream_online','stream_offline'];
const DEF={source:'mix',mode:'queue',dir:'left',exit:'through',style:'neon',fx:'wipe',duration:6,speed:140,accent:'#00e5ff',accent2:'#ff2bd6',textColor:'#ffffff',bg:'#0b0d1a',bgOpacity:85,fontSize:44,font:'',radius:14,badge:true,chip:true,platforms:[],events:[],chat:false,templates:{},tickerMax:12,idle:'',maxQueue:30};
const STYLES=[['neon','Neon'],['glitch','Glitch'],['cyber','Cyber'],['glass','Glas'],['wave','Welle'],['clean','Clean']];
const FX=[['wipe','Wischen'],['slide','Gleiten'],['glitch','Glitch'],['neon','Neon-Flackern'],['bounce','Federn'],['flip','Drehen'],['zoom','Zoom'],['random','Zufall']];
const LTCSS=`.w3lt-host{position:absolute;inset:0;overflow:hidden;pointer-events:none;container-type:size}
.lt-item{position:absolute;inset:0;display:flex;align-items:center;font-size:var(--fs);color:var(--t);font-weight:800;line-height:1.1;will-change:transform,opacity,filter}
.lt-bar{position:absolute;inset:0;background:var(--bg);border-radius:var(--r);overflow:hidden}
.lt-content{position:relative;display:flex;align-items:center;gap:.4em;padding:0 .7em;width:100%;min-width:0;height:100%;white-space:nowrap}
.lt-badge{flex:0 0 auto;font-size:.4em;letter-spacing:.14em;text-transform:uppercase;padding:.38em .75em;border-radius:999px;background:var(--p);color:#fff;font-weight:900;box-shadow:0 0 .9em color-mix(in srgb,var(--p) 70%,transparent)}
.lt-chip{flex:0 0 auto;font-size:.4em;letter-spacing:.2em;text-transform:uppercase;padding:.3em .65em;border:.12em solid var(--a);color:var(--a);border-radius:.45em;font-weight:900}
.lt-textwrap{position:relative;flex:1 1 auto;min-width:0;overflow:hidden}
.lt-text{display:inline-block;position:relative;white-space:nowrap;will-change:transform}
.lt-shine{position:absolute;inset:0;border-radius:var(--r);pointer-events:none;overflow:hidden}
.s-neon .lt-bar{border:.06em solid var(--a);animation:ltNeon 2.6s ease-in-out infinite}
.s-neon .lt-text{text-shadow:0 0 .18em var(--a),0 0 .5em color-mix(in srgb,var(--b) 70%,transparent)}
@keyframes ltNeon{0%,50%,100%{box-shadow:0 0 .25em var(--a),0 0 .8em color-mix(in srgb,var(--a) 55%,transparent),inset 0 0 .45em color-mix(in srgb,var(--a) 35%,transparent);border-color:var(--a)}
18%,68%{box-shadow:0 0 .4em var(--b),0 0 1.4em color-mix(in srgb,var(--b) 70%,transparent),inset 0 0 .7em color-mix(in srgb,var(--b) 40%,transparent);border-color:var(--b)}}
.s-glitch .lt-bar{border-left:.14em solid var(--a);border-right:.14em solid var(--b)}
.s-glitch .lt-text::before,.s-glitch .lt-text::after{content:attr(data-text);position:absolute;left:0;top:0;opacity:.85;mix-blend-mode:screen;pointer-events:none}
.s-glitch .lt-text::before{color:var(--a);animation:ltGlA 3.2s steps(1) infinite}
.s-glitch .lt-text::after{color:var(--b);animation:ltGlB 3.2s steps(1) infinite}
@keyframes ltGlA{0%,86%,100%{transform:none;clip-path:inset(0 0 0 0);opacity:0}88%{transform:translate(-.06em,.02em);clip-path:inset(10% 0 55% 0);opacity:.9}91%{transform:translate(.05em,-.03em);clip-path:inset(60% 0 8% 0);opacity:.9}94%{transform:translate(-.03em,0);clip-path:inset(30% 0 35% 0);opacity:.9}}
@keyframes ltGlB{0%,86%,100%{transform:none;clip-path:inset(0 0 0 0);opacity:0}89%{transform:translate(.06em,-.02em);clip-path:inset(50% 0 20% 0);opacity:.9}92%{transform:translate(-.05em,.03em);clip-path:inset(5% 0 70% 0);opacity:.9}95%{transform:translate(.03em,0);clip-path:inset(40% 0 25% 0);opacity:.9}}
.s-cyber .lt-bar{background:linear-gradient(100deg,var(--a),var(--b));border-radius:0;clip-path:polygon(0 0,calc(100% - .9em) 0,100% 50%,calc(100% - .9em) 100%,0 100%,.5em 50%)}
.s-cyber .lt-content{padding:0 1.4em 0 1.1em}.s-cyber .lt-chip{border-color:var(--t);color:var(--t)}.s-cyber .lt-text{text-shadow:0 .06em .12em rgba(0,0,0,.45)}
.s-cyber .lt-shine,.s-wave .lt-shine{clip-path:inherit}
.s-cyber .lt-shine::after,.s-glass .lt-shine::after,.s-wave .lt-shine::after{content:"";position:absolute;top:-50%;bottom:-50%;width:30%;left:-40%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.55),transparent);transform:skewX(-20deg);animation:ltShine 3.8s ease-in-out infinite}
@keyframes ltShine{0%,55%{left:-40%}85%,100%{left:120%}}
.s-glass .lt-bar{background:color-mix(in srgb,var(--bg) 35%,rgba(255,255,255,.12));backdrop-filter:blur(14px) saturate(1.5);border:.03em solid rgba(255,255,255,.35);box-shadow:0 .2em .7em rgba(0,0,0,.35)}
.s-glass .lt-bar::after{content:"";position:absolute;left:0;right:0;bottom:0;height:.09em;background:linear-gradient(90deg,var(--a),var(--b))}
.s-wave .lt-bar{background:linear-gradient(90deg,var(--a),var(--b),var(--a));background-size:200% 100%;animation:ltFlow 7s linear infinite}
.s-wave .lt-bar::after{content:"";position:absolute;left:0;right:0;bottom:0;height:35%;opacity:.35;background:radial-gradient(circle at 50% 120%,rgba(255,255,255,.9) 0 30%,transparent 32%) 0 0/1.6em 100% repeat-x;animation:ltWave 2.2s linear infinite}
.s-wave .lt-text{text-shadow:0 .06em .14em rgba(0,0,0,.4)}.s-wave .lt-chip{border-color:var(--t);color:var(--t)}
@keyframes ltFlow{to{background-position:200% 0}}@keyframes ltWave{to{background-position:1.6em 0}}
.s-clean .lt-bar{border-left:.3em solid var(--a)}
.lt-ticker .lt-track{position:absolute;left:0;top:0;height:100%;display:flex;align-items:center;white-space:nowrap;will-change:transform}
.lt-ticker .lt-tk{display:inline-flex;align-items:center;gap:.4em;padding:0 .35em}
.lt-ticker .lt-sep{color:var(--a);padding:0 .5em;font-size:.6em;opacity:.9}
.lt-ticker .lt-tk.lt-new .lt-text{animation:ltNew 1.6s ease-out 2}
@keyframes ltNew{0%{text-shadow:0 0 .1em #fff,0 0 .6em var(--a),0 0 1.2em var(--b)}100%{text-shadow:none}}
.lt-idle{font-weight:800}`;
function css(){if(document.getElementById('w3lt-css'))return;const s=document.createElement('style');s.id='w3lt-css';s.textContent=LTCSS;document.head.appendChild(s)}
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function cfg(e){const c=Object.assign({},DEF,(e&&e.lt)||{});c.templates=Object.assign({},c.templates||{});return c}
function evType(d){let t=String(d.event_type||d.type||'').toLowerCase();const p=String(d.platform||'').toLowerCase();if(t.startsWith(p+'_'))t=t.slice(p.length+1);return t}
function own(c){if(c.source==='alerts')return [];return String(c.idle||'').split(/\r?\n/).map(x=>x.trim()).filter(Boolean)}
function wants(c,d){if(c.source==='text')return false;const p=String(d.platform||'').toLowerCase(),t=evType(d);if(!PL[p])return false;if(c.platforms.length?!c.platforms.includes(p):p==='7d2d')return false;
 if(CHAT.includes(t))return !!c.chat&&!!String(d.text||'').trim();if(c.events.length)return c.events.includes(t);return !NOISE.includes(t)}
function fmt(c,d){const t=evType(d),tpl=(c.templates[t]||'').trim()||TPL[t]||TPL._;const v={user:d.user||d.username||'',text:d.text||'',amount:d.amount??'',gift_name:d.gift_name||'',gift_count:d.gift_count??'',gift_value:d.gift_value??'',title:d.title||'',platform:(PL[d.platform]||[d.platform])[0],event:LABEL[t]||t};
 return tpl.replace(/\{(\w+)\}/g,(m,k)=>k in v?String(v[k]):m).replace(/\s+/g,' ').trim()}
function hexA(hex,op){const n=parseInt(String(hex||'#000').replace('#','').padEnd(6,'0').slice(0,6),16);return `rgba(${n>>16},${n>>8&255},${n&255},${Math.max(0,Math.min(1,Number(op??100)/100))})`}
function vars(c){return `--a:${c.accent};--b:${c.accent2};--t:${c.textColor};--bg:${hexA(c.bg,c.bgOpacity)};--fs:${Number(c.fontSize)||44}px;--r:${Number(c.radius)||0}px;font-family:${c.font?`"${esc(c.font).replace(/"/g,'')}",`:''}'Segoe UI',Inter,Roboto,system-ui,sans-serif;font-style:normal;`}
function parts(c,d){if(d.idle)return `<span class="lt-textwrap"><span class="lt-text lt-idle" data-text="${esc(d.text)}">${esc(d.text)}</span></span>`;const p=PL[d.platform]||['','#888'],t=evType(d),text=fmt(c,d);
 return (c.badge&&p[0]?`<span class="lt-badge" style="--p:${p[1]}">${esc(p[0])}</span>`:'')+(c.chip?`<span class="lt-chip">${esc(LABEL[t]||t)}</span>`:'')+`<span class="lt-textwrap"><span class="lt-text" data-text="${esc(text)}">${esc(text)}</span></span>`}
function itemNode(c,d){const n=document.createElement('div');n.className=`lt-item s-${c.style}`;n.style.cssText=vars(c);n.innerHTML=`<div class="lt-bar"></div><div class="lt-content">${parts(c,d)}</div><div class="lt-shine"></div>`;return n}
const pick=a=>a[Math.floor(Math.random()*a.length)];
const OFF={left:['-115%','0px'],right:['115%','0px'],top:['0px','-140%'],bottom:['0px','140%']};
const OPP={left:'right',right:'left',top:'bottom',bottom:'top'};
function glitchFrames(out){const f=[];for(let i=0;i<9;i++){const a=Math.random()*70,b=Math.random()*(90-a);f.push({clipPath:`inset(${a}% 0 ${b}% 0)`,transform:`translate(${(Math.random()-.5)*14}%,${(Math.random()-.5)*20}%)`,filter:`hue-rotate(${Math.random()*360}deg) saturate(2)`,opacity:out?1-i/9:i/9})}f.push(out?{clipPath:'inset(50% 0 50% 0)',opacity:0,transform:'none',filter:'none'}:{clipPath:'inset(0 0 0 0)',transform:'none',filter:'none',opacity:1});return f}
function enter(n,c,dir){const fx=c.fx==='random'?pick(['wipe','slide','glitch','neon','bounce','flip','zoom']):c.fx,o=OFF[dir],horiz=dir==='left'||dir==='right',bar=n.querySelector('.lt-bar'),content=n.querySelector('.lt-content');
 const E='cubic-bezier(.16,1,.3,1)';
 if(fx==='wipe'){bar.style.transformOrigin=horiz?(dir==='left'?'left center':'right center'):(dir==='top'?'center top':'center bottom');
  bar.animate([{transform:horiz?'scaleX(0)':'scaleY(0)'},{transform:'none'}],{duration:480,easing:E,fill:'both'});
  return content.animate([{opacity:0,transform:`translate(${o[0]==='0px'?'0px':(dir==='left'?'-30%':'30%')},${o[1]==='0px'?'0px':(dir==='top'?'-60%':'60%')})`,filter:'blur(6px)'},{opacity:1,transform:'none',filter:'blur(0)'}],{duration:560,delay:230,easing:E,fill:'both'}).finished}
 if(fx==='slide')return n.animate([{transform:`translate(${o[0]},${o[1]})`,opacity:0},{offset:.7,opacity:1},{transform:'none',opacity:1}],{duration:700,easing:E,fill:'both'}).finished;
 if(fx==='bounce')return n.animate([{transform:`translate(${o[0]},${o[1]})`},{offset:.55,transform:`translate(${horiz?(dir==='left'?'4%':'-4%'):'0px'},${horiz?'0px':(dir==='top'?'12%':'-12%')})`},{offset:.75,transform:`translate(${horiz?(dir==='left'?'-1.5%':'1.5%'):'0px'},${horiz?'0px':(dir==='top'?'-4%':'4%')})`},{transform:'none'}],{duration:900,easing:'ease-out',fill:'both'}).finished;
 if(fx==='flip'){n.parentElement.style.perspective='900px';return n.animate([{transform:horiz?`rotateY(${dir==='left'?-95:95}deg)`:`rotateX(${dir==='top'?95:-95}deg)`,opacity:0},{offset:.6,opacity:1},{transform:'none',opacity:1}],{duration:800,easing:E,fill:'both'}).finished}
 if(fx==='zoom')return n.animate([{transform:'scale(.35)',opacity:0,filter:'blur(10px)'},{offset:.7,transform:'scale(1.04)',opacity:1,filter:'blur(0)'},{transform:'none',opacity:1}],{duration:650,easing:E,fill:'both'}).finished;
 if(fx==='neon')return n.animate([{opacity:0,filter:'brightness(3)'},{offset:.08,opacity:1},{offset:.14,opacity:.1},{offset:.24,opacity:1},{offset:.3,opacity:.25},{offset:.42,opacity:1,filter:'brightness(2)'},{opacity:1,filter:'brightness(1)'}],{duration:900,easing:'linear',fill:'both'}).finished;
 return n.animate(glitchFrames(false),{duration:520,easing:'steps(10,end)',fill:'both'}).finished}
function leave(n,c,dir){const ex=c.exit==='fade'?null:(c.exit==='back'?dir:OPP[dir]);
 if(c.fx==='glitch')return n.animate(glitchFrames(true),{duration:420,easing:'steps(10,end)',fill:'both'}).finished;
 if(!ex)return n.animate([{opacity:1,filter:'blur(0)'},{opacity:0,filter:'blur(8px)'}],{duration:450,fill:'both'}).finished;
 const o=OFF[ex];return n.animate([{transform:'none',opacity:1},{offset:.25,opacity:1},{transform:`translate(${o[0]},${o[1]})`,opacity:0}],{duration:560,easing:'cubic-bezier(.7,0,.84,0)',fill:'both'}).finished}
function scrollLong(n,ms){const wrap=n.querySelector('.lt-textwrap'),txt=n.querySelector('.lt-text');if(!wrap||!txt)return;const over=txt.scrollWidth-wrap.clientWidth;if(over<=4)return;const run=Math.max(1200,ms-1800);txt.animate([{transform:'none'},{offset:.15,transform:'none'},{offset:.85,transform:`translateX(${-over}px)`},{transform:`translateX(${-over}px)`}],{duration:run,delay:700,easing:'ease-in-out',fill:'both'})}
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const states={};
function st(id){return states[id]||(states[id]={queue:[],busy:false,items:[],fresh:null,x:0,raf:0,rot:0,host:null,e:null})}
const waitOr=(ms,stop)=>new Promise(r=>{const t0=Date.now();const iv=setInterval(()=>{if(stop()||Date.now()-t0>=ms){clearInterval(iv);r()}},120)});
async function runQueue(s){if(s.busy)return;s.busy=true;const gen=s.gen=(s.gen||0)+1;let oi=s.oi||0;try{while(s.host&&s.host.isConnected&&s.gen===gen){const c=cfg(s.e),o=own(c);let d;if(s.queue.length)d=s.queue.shift();else if(o.length){d={idle:true,text:o[oi%o.length]};oi++;s.oi=oi}else break;
 const dir=c.dir==='random'?pick(['left','right','top','bottom']):c.dir,n=itemNode(c,d);s.host.innerHTML='';s.host.appendChild(n);const ms=Math.max(1,Number(c.duration)||6)*1000;
 await enter(n,c,dir).catch(()=>{});scrollLong(n,ms);if(d.idle)await waitOr(ms,()=>s.queue.length>0||s.gen!==gen);else await wait(ms);if(!n.isConnected||s.gen!==gen)break;await leave(n,c,dir).catch(()=>{});n.remove();await wait(160)}}finally{if(s.gen===gen)s.busy=false}}
function tickerBuild(s){const c=cfg(s.e),host=s.host;if(!host)return;const vertical=c.dir==='top'||c.dir==='bottom';cancelAnimationFrame(s.raf);clearTimeout(s.rot);
 host.innerHTML=`<div class="lt-item lt-ticker s-${c.style}" style="${vars(c)}"><div class="lt-bar"></div><div class="lt-content" style="padding:0;overflow:hidden"></div><div class="lt-shine"></div></div>`;
 const box=host.querySelector('.lt-content'),items=(c.source==='text'?[]:s.items).concat(own(c).map(t=>({idle:true,text:t})));host.firstChild.style.opacity=items.length?1:0;if(!items.length)return;
 const one=d=>d.idle?`<span class="lt-tk">${parts(c,d)}</span>`:`<span class="lt-tk ${d===s.fresh?'lt-new':''}">${parts(c,d)}</span>`;
 if(vertical){let i=0;const show=async()=>{if(!host.isConnected)return;const d=items[i%items.length];i++;const n=document.createElement('div');n.className='lt-content';n.style.cssText='position:absolute;inset:0';n.innerHTML=parts(c,d);const old=box.lastElementChild;box.appendChild(n);
  const from=c.dir==='bottom'?'110%':'-110%',to=c.dir==='bottom'?'-110%':'110%';if(old)old.animate([{transform:'none',opacity:1},{transform:`translateY(${to})`,opacity:0}],{duration:520,easing:'cubic-bezier(.7,0,.3,1)',fill:'both'}).finished.then(()=>old.remove()).catch(()=>{});
  n.animate([{transform:`translateY(${from})`,opacity:0},{transform:'none',opacity:1}],{duration:620,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});s.rot=setTimeout(show,Math.max(1.5,Number(c.duration)||6)*1000)};show();return}
 const track=document.createElement('div');track.className='lt-track';box.appendChild(track);const unit=items.map(one).join('<span class="lt-sep">◆</span>')+'<span class="lt-sep">◆</span>';track.innerHTML=unit;const P=track.scrollWidth||1;const copies=Math.max(2,Math.ceil(host.clientWidth*2/P)+1);track.innerHTML=unit.repeat(copies);
 const right=c.dir==='right',sp=Math.max(10,Number(c.speed)||140);let lastT=performance.now();s.x=((s.x%P)+P)%P;
 const step=t=>{if(!track.isConnected)return;const dt=Math.min(.1,(t-lastT)/1000);lastT=t;s.x=(s.x+(right?-sp:sp)*dt+P)%P;track.style.transform=`translateX(${-s.x}px)`;s.raf=requestAnimationFrame(step)};s.raf=requestAnimationFrame(step)}
function mount(page,root){css();(page.elements||[]).filter(e=>e.type==='bauchbinde').forEach(e=>{const host=(root||document).querySelector(`[data-lt="${CSS.escape(e.id)}"]`);if(!host)return;const s=st(e.id);const changed=s.host!==host;s.host=host;s.e=e;const c=cfg(e);
 if(c.mode==='ticker'){if(changed)tickerBuild(s)}else if(changed){host.innerHTML='';s.gen=(s.gen||0)+1;s.busy=false;runQueue(s)}})}
function push(page,d){(page.elements||[]).filter(e=>e.type==='bauchbinde'&&!e.hidden).forEach(e=>{const c=cfg(e);if(!wants(c,d))return;const s=st(e.id);s.e=e;
 if(c.mode==='ticker'){s.items.unshift(d);s.items=s.items.slice(0,Math.max(1,Number(c.tickerMax)||12));s.fresh=d;tickerBuild(s)}else{if(s.queue.length<(Number(c.maxQueue)||30))s.queue.push(d);runQueue(s)}})}
const SAMPLES=[{platform:'twitch',event_type:'follow',user:'NeonNacho'},{platform:'tiktok',event_type:'gift',user:'Lilly_Lou',gift_name:'Rose',gift_count:12},{platform:'twitch',event_type:'raid',user:'CaptainKaos',amount:42},{platform:'youtube',event_type:'superchat',user:'Mr. Moneybags',text:'Grüße aus Köln, geiler Stream!',amount:'5,00 €'},{platform:'kick',event_type:'subscribe',user:'Pixelpaul'}];
function prevItems(c){const o=own(c).map(t=>({idle:true,text:t}));if(c.source==='text')return o.length?o:[{idle:true,text:'Dein eigener Text …'}];return c.source==='alerts'?SAMPLES.slice(0,4):o.concat(SAMPLES.slice(0,3))}
function preview(e,host){css();const c=cfg(e);host.innerHTML='';const items=prevItems(c);if(c.mode==='ticker'){const s={items:[],host,e:{lt:Object.assign({},c,{source:'alerts'})},x:0};s.items=items;tickerBuild(s);cancelAnimationFrame(s.raf);clearTimeout(s.rot);return}host.appendChild(itemNode(c,items[0]))}
function demo(e,host){css();const s=st('demo-'+e.id);s.gen=(s.gen||0)+1;s.busy=false;s.host=host;s.e=e;s.queue=[];s.items=[];s.oi=0;const c=cfg(e);cancelAnimationFrame(s.raf);clearTimeout(s.rot);
 const smp=c.source==='text'?[]:SAMPLES.slice(0,3).map(x=>Object.assign({},x));
 if(c.mode==='ticker'){tickerBuild(s);smp.forEach((d,i)=>setTimeout(()=>{s.items.unshift(d);s.fresh=d;tickerBuild(s)},600+i*900));return}s.queue=smp;host.innerHTML='';runQueue(s)}
function test(page,e,d){d=Object.assign({platform:'twitch',event_type:'follow',user:'TestUser'},d&&d.platform?d:{});const s=st(e.id);s.e=e;const c=cfg(e);
 if(c.source==='text'){if(c.mode==='ticker')tickerBuild(s);else{s.gen=(s.gen||0)+1;s.busy=false;s.host&&(s.host.innerHTML='');runQueue(s)}return}
 if(c.mode==='ticker'){s.items.unshift(d);s.items=s.items.slice(0,Math.max(1,Number(c.tickerMax)||12));s.fresh=d;tickerBuild(s)}else{s.queue.push(d);runQueue(s)}}
return {css,mount,push,preview,demo,test,own,cfg,DEF,TPL,LABEL,STYLES,FX,PL,NOISE,CHAT}})();
''' + "</script>"
W3LT_EDITOR_JS = r'''<script>(()=>{if(!window.W3LT)return;W3LT.css();
const X=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const st=document.createElement('style');st.textContent=`.ltHide{display:none!important}#w3ltGroup .ltGrid{display:grid;grid-template-columns:1fr 1fr;gap:6px 8px}#w3ltGroup label.field{margin:0}#w3ltGroup .ltChecks{display:flex;flex-wrap:wrap;gap:4px 10px;margin:4px 0 8px}#w3ltGroup .ltChecks label{display:flex;align-items:center;gap:4px;font-size:12px;cursor:pointer}#w3ltGroup .ltSub{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--cyan,#0ff);margin:10px 0 4px}#w3ltGroup .ltBtns{display:flex;gap:6px;margin:10px 0 4px}#w3ltGroup .ltBtns button{flex:1}#w3ltGroup input[type=color]{width:100%;height:30px;padding:0}#w3ltGroup details summary{cursor:pointer;font-size:12px;margin-top:8px}#w3ltGroup .ltTpl{margin:4px 0}#w3ltGroup .ltTpl span{font-size:11px}`;document.head.appendChild(st);
const sb=document.querySelector('[data-add="sound"]');
if(sb&&!document.querySelector('[data-add="bauchbinde"]')){const b=document.createElement('button');b.dataset.add='bauchbinde';b.textContent='+ Bauchbinde';sb.after(b);
 b.onclick=()=>{if(!page)return;const w=Math.max(300,Math.min(1400,page.width-120)),h=110;const e={id:uid(),type:'bauchbinde',name:'Bauchbinde',x:60,y:Math.max(0,page.height-h-80),w,h,z:page.elements.length+1,text:'',src:'',font:'Segoe UI',fontSize:40,color:'#ffffff',background:'rgba(0,0,0,0)',backgroundColor:'#000000',backgroundOpacity:0,borderRadius:0,align:'left',visibility:'static',duration:6,delay:0,interval:600,inEffect:'fade',outEffect:'fade',platform:'twitch',event:'follow',lt:JSON.parse(JSON.stringify(W3LT.DEF))};page.elements.push(e);selected=e.id;render()}}
const _ti=typeof typeFields==='function'?typeFields:null;
const _c=content;content=function(e){if(e&&e.type==='bauchbinde')return `<div class="w3lt-host" data-lt="${X(e.id)}"></div>`;return _c.apply(this,arguments)};
function hostOf(e){return document.querySelector('#stage .el[data-id="'+CSS.escape(e.id)+'"] .w3lt-host')}
function prev(e){const h=hostOf(e);if(h)try{W3LT.preview(e,h)}catch(x){console.error(x)}}
const _r=render;render=function(){const r=_r.apply(this,arguments);try{if(page)page.elements.filter(e=>e.type==='bauchbinde').forEach(prev)}catch(x){}return r};
const LBL=(()=>{const m={};for(const [k,v] of Object.entries(W3LT.LABEL)){if(v==='Chat')continue;(m[v]=m[v]||[]).push(k)}return m})();
const TPLKEYS=['follow','subscribe','resub','gift','sub_gift','raid','bits','donation','share','like_threshold','global_like_threshold','member','superchat','channel_points','viewer_streak','chat','_'];
const opt=(list,v)=>list.map(([k,t])=>`<option value="${X(k)}"${String(v)===String(k)?' selected':''}>${X(t)}</option>`).join('');
let built='';
function panel(){const ef=q('elementFields'),e=selected&&current();const isLT=!!(e&&e.type==='bauchbinde');
 ef.querySelectorAll(':scope > details.group').forEach(d=>{const s=d.querySelector('summary');const k=s&&s.dataset.de;if(['Inhalt','Darstellung','Anzeige & Auslöser','Chroma Key (Greenscreen)','Schatten'].includes(k))d.classList.toggle('ltHide',isLT)});
 let g=q('w3ltGroup');if(!g){g=document.createElement('details');g.className='group card';g.id='w3ltGroup';g.open=localStorage.getItem('w3bbrows3r-group-bauchbinde')!=='closed';g.innerHTML=`<summary data-de="Bauchbinde" data-en="Lower third">${L('Bauchbinde','Lower third')}</summary><div class="groupBody"></div>`;g.ontoggle=()=>localStorage.setItem('w3bbrows3r-group-bauchbinde',g.open?'open':'closed');ef.append(g);const lay=[...ef.querySelectorAll(':scope > details.group')].find(d=>d.querySelector('summary')?.dataset.de==='Position & Größe');if(lay)lay.after(g);
  g.addEventListener('input',ev=>{ev.stopPropagation();apply(ev)},true);g.addEventListener('change',ev=>{ev.stopPropagation();apply(ev)},true)}
 g.classList.toggle('ltHide',!isLT);if(!isLT){built='';return}
 if(!e.lt||typeof e.lt!=='object')e.lt={};if(built===e.id)return;built=e.id;build(g.querySelector('.groupBody'),e)}
function build(body,e){const c=W3LT.cfg(e);const fonts=q('elFont')?[...q('elFont').options].map(o=>[o.value,o.textContent]):[];
 const num=(k,de,min,max,step)=>`<label class="field"><span>${de}</span><input type="number" data-k="${k}" min="${min}" max="${max}" step="${step||1}" value="${X(c[k])}"></label>`;
 const col=(k,de)=>`<label class="field"><span>${de}</span><input type="color" data-k="${k}" value="${X(c[k])}"></label>`;
 const chk=(k,de)=>`<label><input type="checkbox" data-k="${k}"${c[k]?' checked':''}> ${de}</label>`;
 body.innerHTML=`<div class="ltGrid">
<label class="field" style="grid-column:1/-1"><span>Inhalt</span><select data-k="source" data-rebuild="1">${opt([['mix','Eigener Text + Alerts'],['text','Nur eigener Text'],['alerts','Nur Alerts']],c.source)}</select></label>
<label class="field" style="grid-column:1/-1${c.source==='alerts'?';display:none':''}"><span>Eigener Text (jede Zeile = ein Eintrag)</span><textarea data-k="idle" rows="3" style="width:100%;resize:vertical" placeholder="z. B. Neue Chatbefehle für TikTok: !lurk, !winke, !good">${X(c.idle)}</textarea></label>
<label class="field"><span>Modus</span><select data-k="mode" data-rebuild="1">${opt([['queue','Nacheinander'],['ticker','Laufband (Ticker)']],c.mode)}</select></label>
<label class="field"><span>Stil</span><select data-k="style">${opt(W3LT.STYLES,c.style)}</select></label>
<label class="field"><span>Kommt von</span><select data-k="dir">${opt([['left','links'],['right','rechts'],['top','oben'],['bottom','unten'],['random','zufällig']],c.dir)}</select></label>
<label class="field"><span>Geht</span><select data-k="exit">${opt([['through','durchlaufen'],['back','zurück'],['fade','ausblenden']],c.exit)}</select></label>
<label class="field"><span>Animation</span><select data-k="fx">${opt(W3LT.FX,c.fx)}</select></label>
${num('duration','Anzeigedauer (s)',1,120,.5)}
${num('speed','Ticker-Tempo (px/s)',20,800,10)}
${num('tickerMax','Ticker: max. Einträge',1,50)}
${num('maxQueue','Warteschlange max.',1,200)}
${num('fontSize','Schriftgröße',10,200)}
${num('radius','Rundung',0,80)}
<label class="field"><span>Schrift</span><select data-k="font"><option value="">Standard</option>${opt(fonts,c.font)}</select></label>
${col('accent','Akzent 1')}${col('accent2','Akzent 2')}${col('textColor','Textfarbe')}${col('bg','Hintergrund')}
<label class="field" style="grid-column:1/-1"><span>Hintergrund-Deckkraft <output data-o="bgOpacity">${c.bgOpacity}%</output></span><input type="range" min="0" max="100" data-k="bgOpacity" value="${X(c.bgOpacity)}"></label>
</div>
<div${c.source==='text'?' style="display:none"':''}><div class="ltChecks">${chk('badge','Plattform-Badge')}${chk('chip','Ereignis-Chip')}${chk('chat','Chatnachrichten zeigen')}</div>
<div class="ltSub">Plattformen <span class="muted">(keine = alle)</span></div>
<div class="ltChecks">${Object.entries(W3LT.PL).map(([k,[n]])=>`<label><input type="checkbox" data-pl="${k}"${c.platforms.includes(k)?' checked':''}> ${X(n)}</label>`).join('')}</div>
<div class="ltSub">Alerts <span class="muted">(keine = alle außer Likes/Beitritte)</span></div>
<div class="ltChecks">${Object.entries(LBL).map(([n,keys])=>`<label><input type="checkbox" data-ev="${X(keys.join(','))}"${keys.some(k=>c.events.includes(k))?' checked':''}> ${X(n)}</label>`).join('')}</div>
<details><summary>Texte pro Alert (leer = Vorlage)</summary><p class="muted" style="font-size:11px">Variablen: {user} {amount} {gift_name} {gift_count} {text} {title} {platform} {event}</p>
${TPLKEYS.map(k=>`<label class="field ltTpl"><span>${X(k==='_'?'Alle anderen':(W3LT.LABEL[k]||k)+' · '+k)}</span><input data-tpl="${k}" value="${X(c.templates[k]||'')}" placeholder="${X(W3LT.TPL[k]||'')}"></label>`).join('')}</details></div>
<div class="ltBtns"><button type="button" data-act="demo">▶ Vorschau</button><button type="button" class="secondary" data-act="reset">⟲ Standard</button></div>
<p class="muted" style="font-size:11px">Die Bauchbinde läuft dauerhaft (wie ein Video im Loop): einfach die Browserseite in Meld/OBS als Quelle einfügen. Eigener Text rotiert bzw. läuft durch, Alerts werden dazwischen eingeblendet. Speichern nicht vergessen.</p>`;
 body.querySelectorAll('[data-act]').forEach(b=>b.onclick=ev=>{ev.preventDefault();const e=current();if(!e)return;if(b.dataset.act==='demo'){const h=hostOf(e);if(h)W3LT.demo(e,h)}else{e.lt=JSON.parse(JSON.stringify(W3LT.DEF));built='';panel();prev(e)}})}
function apply(ev){const e=current();if(!e||e.type!=='bauchbinde')return;const t=ev.target;e.lt=e.lt||{};const lt=e.lt;
 if(t.dataset.k){const k=t.dataset.k;let v=t.type==='checkbox'?t.checked:t.value;if(t.type==='number'||t.type==='range'){v=Number(v);if(!isFinite(v))return}lt[k]=v;if(t.dataset.rebuild){built='';panel()}const o=t.closest('label')?.querySelector('[data-o]');if(o)o.textContent=v+'%'}
 else if(t.dataset.pl){const s=new Set(lt.platforms||[]);t.checked?s.add(t.dataset.pl):s.delete(t.dataset.pl);lt.platforms=[...s]}
 else if(t.dataset.ev){const s=new Set(lt.events||[]);t.dataset.ev.split(',').forEach(k=>t.checked?s.add(k):s.delete(k));lt.events=[...s]}
 else if(t.dataset.tpl){lt.templates=Object.assign({},lt.templates||{});const v=t.value.trim();if(v)lt.templates[t.dataset.tpl]=t.value;else delete lt.templates[t.dataset.tpl]}
 else return;clearTimeout(apply.t);apply.t=setTimeout(()=>prev(e),ev.type==='input'&&t.type!=='checkbox'?150:0)}
const _f=fillElement;fillElement=function(){const r=_f.apply(this,arguments);try{panel()}catch(x){console.error(x)}return r};
if(page&&q('stage'))try{render()}catch(x){}
})()</script>
'''
W3LT_PAGE_JS = r'''<script>(()=>{if(!window.W3LT)return;W3LT.css();
const _b=base;base=function(e){if(e&&e.type==='bauchbinde')return `<div class="w3lt-host" data-lt="${String(e.id).replace(/[^\w-]/g,'')}"></div>`;return _b.apply(this,arguments)};
if(typeof show==='function'){const _s=show;show=function(e,d){if(e&&e.type==='bauchbinde'){try{const el=(page.elements||[]).find(x=>x.id===e.id)||e;W3LT.test(page,el,d)}catch(x){console.error(x)}return}return _s.apply(this,arguments)};window.show=show}
const _r=render;render=function(){const r=_r.apply(this,arguments);try{W3LT.mount(page)}catch(x){console.error(x)}return r};
})()</script>
'''
_lt_orig_editor_html = W3brows3rPlugin.editor_html
_lt_orig_page_html = W3brows3rPlugin.page_html


def _lt_inject(html: str, glue: str) -> str:
    payload = W3LT_JS + glue
    return html.replace("</body>", payload + "</body>", 1) if "</body>" in html else html + payload


def _lt_editor_html(self, slug: str) -> str:
    html = _lt_orig_editor_html(self, slug)
    html = html.replace("sound:'\u266a'}[t]||'\u2022')", "sound:'\u266a',bauchbinde:'\u25ac'}[t]||'\u2022')", 1)
    html = html.replace("sound:'Sound'}[t]||t)", "sound:'Sound',bauchbinde:L('Bauchbinde','Lower third')}[t]||t)", 1)
    return _lt_inject(html, W3LT_EDITOR_JS)


def _lt_page_html(self, slug: str) -> str:
    html = _lt_orig_page_html(self, slug)
    hook = "last=Math.max(last,ev.serial);"
    if html.count(hook) == 1:
        html = html.replace(hook, hook + "if(window.W3LT)W3LT.push(page,ev);", 1)
    return _lt_inject(html, W3LT_PAGE_JS)


W3brows3rPlugin.editor_html = _lt_editor_html
W3brows3rPlugin.page_html = _lt_page_html

# ---- Element "Bombe" (Spiel Bombalot): Code in bombe.js / bombe_editor.js -------------------
ELEMENT_TYPES.update({"bombe", "leekrun", "leekmates"})  # je <name>.js und <name>_editor.js
_BOMB_JS = "<script>" + (Path(__file__).with_name("bombe.js")).read_text(encoding="utf-8") + "</script>"
_BOMB_EDITOR_JS = "<script>" + (Path(__file__).with_name("bombe_editor.js")).read_text(encoding="utf-8") + "</script>"
_LEEK_JS = "<script>" + (Path(__file__).with_name("leekrun.js")).read_text(encoding="utf-8") + "</script>"
_LEEK_EDITOR_JS = "<script>" + (Path(__file__).with_name("leekrun_editor.js")).read_text(encoding="utf-8") + "</script>"
_MATE_JS = "".join("<script>" + Path(__file__).with_name(f).read_text(encoding="utf-8") + "</script>" for f in ("leekmates.js", "leekmates_arena.js"))
_MATE_EDITOR_JS = "<script>" + (Path(__file__).with_name("leekmates_editor.js")).read_text(encoding="utf-8") + "</script>"
_GAME_BUILD = format(zlib.crc32((_BOMB_JS + _LEEK_JS + _MATE_JS).encode("utf-8")), "x")  # neue Fassung: offene Spielseiten laden sich neu
_BOMB_PAGE_JS = "<script>window.__w3build='" + _GAME_BUILD + "'</script>" + r"""<script>(()=>{
if(new URLSearchParams(location.search).get('preview'))document.documentElement.style.background='#26313f'; // nur Ansicht im Browser
const _b=base;base=function(e){return e&&e.type==='bombe'?W3BOMB.html(e):e&&e.type==='leekrun'?W3LEEK.html(e):e&&e.type==='leekmates'?W3MATE.html(e):_b.apply(this,arguments)};
const _s=show;show=function(e){if(e&&e.type==='bombe')return W3BOMB.demo(e);if(e&&(e.type==='leekrun'||e.type==='leekmates'))return;return _s.apply(this,arguments)};
const _r=render;render=function(){const r=_r.apply(this,arguments);try{W3BOMB.mount(page);if(W3LEEK.mount(page).length+W3MATE.mount(page).length)document.documentElement.style.background=''}catch(x){console.error(x)}return r};
})()</script>"""


def _bomb_editor_html(self, slug: str) -> str:
    html = _lt_editor_html(self, slug)
    html = html.replace("bauchbinde:'\u25ac'}", "bauchbinde:'\u25ac',bombe:'\U0001f4a3',leekrun:'\U0001f3c1',leekmates:'\U0001f331'}", 1)
    html = html.replace("bauchbinde:L('Bauchbinde','Lower third')}", "bauchbinde:L('Bauchbinde','Lower third'),bombe:L('Bombe','Bomb'),leekrun:'Leek Run',leekmates:'Leekmates'}", 1)
    return html.replace("</body>", _BOMB_JS + _LEEK_JS + _MATE_JS + _BOMB_EDITOR_JS + _LEEK_EDITOR_JS + _MATE_EDITOR_JS + "</body>", 1)


def _bomb_page_html(self, slug: str) -> str:
    html = _lt_page_html(self, slug)
    hook = "last=Math.max(last,ev.serial);"
    html = html.replace(hook, hook + "if(window.W3BOMB)W3BOMB.push(page,ev);if(window.W3LEEK)W3LEEK.push(page,ev);if(window.W3MATE)W3MATE.push(page,ev);", 1)
    return html.replace("</body>", _BOMB_JS + _LEEK_JS + _MATE_JS + _BOMB_PAGE_JS + "</body>", 1)


W3brows3rPlugin.editor_html = _bomb_editor_html
W3brows3rPlugin.page_html = _bomb_page_html

def create_plugin() -> W3brows3rPlugin:
    return W3brows3rPlugin()


# Client-Timing-Log (Stocken analysieren) -> data/w3brows3r/client.log
PAGE_HTML = PAGE_HTML.replace("</body></html>", "<script>/* w3b-client-log */\n(()=>{const slug=decodeURIComponent(location.pathname.split('/').filter(Boolean).pop()||'');const buf=[];let tEv=0;\nconst log=(m,x)=>buf.push(Object.assign({t:Date.now(),since:tEv?Math.round(performance.now()-tEv):null,slug,m},x||{}));window.w3log=log;\nsetInterval(()=>{if(!buf.length)return;const b=buf.splice(0);fetch('/api/client-log',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({entries:b}),keepalive:true}).catch(()=>{})},1000);\nconst of=e=>({id:String(e.id).slice(0,6),type:e.type,name:e.name});\nconst watch=(m,e)=>{if(m.__w3log)return;m.__w3log=1;let lastT=null,lastWall=0,gaps=0,maxGap=0;\n['loadstart','loadedmetadata','loadeddata','canplay','canplaythrough','playing','waiting','stalled','seeking','seeked','pause','ended','error','ratechange'].forEach(n=>m.addEventListener(n,()=>{if(!m.__active&&!['ended','pause'].includes(n))return;log('media:'+n,Object.assign(of(e),{ct:+m.currentTime.toFixed(3),rs:m.readyState,ns:m.networkState,rate:m.playbackRate,muted:m.muted,dur:+Number(m.duration||0).toFixed(3),buf:m.buffered.length?+m.buffered.end(m.buffered.length-1).toFixed(2):0,err:m.error&&m.error.code}));if(n==='ended'||n==='pause'){const q=m.getVideoPlaybackQuality?m.getVideoPlaybackQuality():null;log('media:summary',Object.assign(of(e),{gaps,maxGapMs:maxGap,frames:q&&q.totalVideoFrames,dropped:q&&q.droppedVideoFrames}));m.__active=0}}));\nconst tick=()=>{if(m.__active&&!m.paused){const now=performance.now();if(lastT!==null&&m.currentTime===lastT){const g=now-lastWall;if(g>200){gaps++;maxGap=Math.max(maxGap,Math.round(g))}}else{lastT=m.currentTime;lastWall=now}}requestAnimationFrame(tick)};requestAnimationFrame(tick);\nm.__reset=()=>{lastT=null;lastWall=performance.now();gaps=0;maxGap=0}};\nconst showBase=show;show=function(e,d){const el=document.getElementById('e-'+e.id);const m=el&&el.querySelector('video,audio');if(m){watch(m,e);m.__reset();m.__active=1}\nconst t=performance.now();const r=showBase.apply(this,arguments);log('show',Object.assign(of(e),{delay:e.delay,duration:e.duration,jsMs:+(performance.now()-t).toFixed(1),rs:m?m.readyState:null,rate:m?m.playbackRate:null,mediaDur:m?+Number(m.duration||0).toFixed(3):null}));\nlet n=0;const lag=()=>{const a=performance.now();requestAnimationFrame(()=>{const f=performance.now()-a;if(f>100)log('frame-lag',Object.assign(of(e),{ms:Math.round(f)}));if(++n<60)lag()})};lag();return r};\nconst hideBase=hide;hide=function(e){log('hide',of(e));return hideBase.apply(this,arguments)};\nconst f0=window.fetch;window.fetch=function(u,o){const url=String(u&&u.url||u);if(url.includes('/api/events/')){return f0.apply(this,arguments).then(r=>{const c=r.clone();c.json().then(j=>{const ev=(j&&(j.events||j))||[];if(Array.isArray(ev)&&ev.length){tEv=performance.now();log('event',{n:ev.length,platform:ev[0].platform,event:ev[0].event_type,user:ev[0].user})}}).catch(()=>{});return r})}\nif(url.includes('spotify-duck')){const a=performance.now();return f0.apply(this,arguments).then(r=>{log('duck',{url:url.split('?')[1],ms:Math.round(performance.now()-a),status:r.status});return r},err=>{log('duck-error',{ms:Math.round(performance.now()-a),err:String(err)});throw err})}\nreturn f0.apply(this,arguments)};\nlog('page-load',{ua:navigator.userAgent.slice(0,80)});})();\n</script>" + "</body></html>")


# Kommazahlen (5,4) in Verzoegerung/Anzeigedauer/Fade-Feldern
EDITOR_HTML = EDITOR_HTML.replace("</body></html>", "<script>/* w3b-decimal-inputs */\n(()=>{const IDS=['elDelay','elDuration','elInterval','elAnimationSpeed','elDuckFade'];\nconst desc=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value');\nconst fix=el=>{if(!el||el.__dec)return;el.__dec=1;el.type='text';el.setAttribute('inputmode','decimal');el.setAttribute('autocomplete','off');\nObject.defineProperty(el,'value',{configurable:true,get(){return String(desc.get.call(this)).trim().replace(/\\s/g,'').replace(',','.')},set(v){desc.set.call(this,v==null?'':String(v).replace('.',','))}});\nconst cur=desc.get.call(el);if(cur)desc.set.call(el,String(cur).replace('.',','));\nel.addEventListener('keydown',ev=>{if(ev.key==='ArrowUp'||ev.key==='ArrowDown'){ev.preventDefault();const st=ev.shiftKey?1:(el.id==='elAnimationSpeed'?.05:.1);const n=Math.max(0,Math.round(((+el.value||0)+(ev.key==='ArrowUp'?st:-st))*100)/100);el.value=n;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))}})};\nconst run=()=>IDS.forEach(id=>document.querySelectorAll('#'+id).forEach(fix));\nrun();new MutationObserver(run).observe(document.documentElement,{childList:true,subtree:true});})();\n</script>" + "</body></html>")

# Beim Oeffnen/Neuladen keine alten Ereignisse erneut abspielen: erster Abruf setzt nur den Zaehlerstand.
_POLL_OLD = "const d=await fetch('/api/events/'+slug+'?since='+last,{cache:'no-store'}).then(r=>r.json());for(const ev of d.events||[])"
assert PAGE_HTML.count(_POLL_OLD) == 1
PAGE_HTML = PAGE_HTML.replace(_POLL_OLD, "const d=await fetch('/api/events/'+slug+'?since='+last,{cache:'no-store'}).then(r=>r.json());if(window.W3LEEK)W3LEEK.sync(()=>page,d);if(!window.__w3cursor){window.__w3cursor=1;if(last===0){if(window.W3LEEK)W3LEEK.resume(()=>page,d);if(window.W3MATE)W3MATE.resume(()=>page,d);last=Math.max(0,Number(d.now)||0);d.events=[]}}for(const ev of d.events||[])", 1)


# Variablen-Auswahl nach Plattform (und bei 7D2D nach Ereignis) filtern
EDITOR_HTML = EDITOR_HTML.replace("</body></html>", "<script>/* w3b-var-filter */\n(()=>{const get=id=>document.getElementById(id);const sel=get('elValueInsert');if(!sel)return;\nconst COMMON=['user','platform','event','title','text','amount'];\nconst SEVEN={deaths:'*',zombie_kills:'*',animal_kills:'*',kills:'*',damage_hits:'*',total_damage:'*',spawns:'*',joins:'*',chat_messages:'*',online_players:'*',online_names:'*',entity:'zombie_kill,animal_kill,kill',weapon:'kill',headshot:'kill',damage:'damage',cause:'damage',spawn_type:'spawn',message:'game_chat'};\nconst COMMAND=['command','command_name','args'],GIFT=['gift_name','gift_id','gift_count','gift_unit_value','gift_value','gift_image_url'];\nconst ctx=()=>{let e=null;try{e=typeof current==='function'?current():null}catch(_){}const tr=(typeof page==='object'&&page&&page.trigger&&page.trigger.platform)?page.trigger:null;\n const plat=String((tr&&tr.platform)||(e&&(e.platform||(e.platforms||[])[0]))||'all'),ev=String((tr&&tr.event)||(e&&(e.event||(e.events||[])[0]))||'*');return {plat,ev}};\nconst wanted=(key,c)=>{if(c.plat==='all'||!c.plat)return true;if(COMMON.includes(key))return true;\n if(c.plat==='7d2d'){if(!(key in SEVEN))return false;const evs=SEVEN[key];return evs==='*'||c.ev==='*'||evs.split(',').includes(c.ev)}\n if(key in SEVEN)return false;\n if(COMMAND.includes(key))return ['command_executed','chat_command','*'].includes(c.ev);\n if(GIFT.includes(key))return c.plat==='tiktok';\n return true};\nconst apply=()=>{const c=ctx();let shown=0;\n for(const o of sel.options){if(!o.value){o.hidden=false;continue}const key=o.value.replace(/[{}]/g,'');const ok=wanted(key,c);o.hidden=!ok;o.disabled=!ok;if(ok)shown++}\n const help=document.querySelector('.variableHelp');if(help){help.hidden=c.plat==='7d2d';help.querySelectorAll('tbody tr').forEach(tr=>{const b=tr.querySelector('button');const key=b?b.textContent.replace(/[{}]/g,''):'';tr.hidden=!!key&&!wanted(key,c)})}\n const first=sel.options[0];if(first&&!first.__base)first.__base=first.textContent;if(first)first.textContent=first.__base+(c.plat&&c.plat!=='all'?' ('+({twitch:'Twitch',tiktok:'TikTok',youtube:'YouTube',kick:'Kick','7d2d':'7 Days to Die'}[c.plat]||c.plat)+')':'')};\nwindow.w3VarFilter=apply;\nconst later=()=>setTimeout(apply,0);\nfor(const id of ['ptPlatform','ptEvent','elPlatform','elEvent'])get(id)&&get(id).addEventListener('change',later);\ndocument.addEventListener('change',ev=>{if(ev.target&&/^(pt|el)(Platform|Event)$/.test(ev.target.id||''))later()},true);\nif(typeof fillPage==='function'){const fp=fillPage;fillPage=function(){const r=fp.apply(this,arguments);later();return r}}\nif(typeof fillElement==='function'){const fe=fillElement;fillElement=function(){const r=fe.apply(this,arguments);later();return r}}\nsel.addEventListener('focus',apply);sel.addEventListener('mousedown',apply);\ndocument.getElementById('language')?.addEventListener('change',()=>setTimeout(()=>{const f=sel.options[0];if(f)f.__base=null;apply()},50));\nlater();})();\n</script>" + "</body></html>")
