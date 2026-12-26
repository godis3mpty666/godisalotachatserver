from __future__ import annotations

"""TWClipalot - Twitch-Clips per Knopfdruck (z. B. Stream Deck).

- GET/POST /api/clip (Haupt-App; ueber Overlay-Schluessel auch fuer das Stream Deck erreichbar)
- erstellt den Clip ueber Helix mit dem Twitch-Hauptkonto (Recht clips:edit)
- wartet, bis Twitch den Clip fertig hat, und postet den Link
  - in den Twitch-Chat (nur Twitch, nicht ueber die Bruecke)
  - an einen Discord-Webhook
"""

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from data.paths import data_dir
from shared.models import PluginStatus
from core.server.config import load_config as _load_config
from shared.plugin_base import PluginHost, ProviderPlugin

PLUGIN_ID = "twclipalot"
PLUGIN_VERSION = "0.1"
HELIX = "https://api.twitch.tv/helix"
REQUIRED_SCOPES = ("clips:edit",)
LOG_FILE = data_dir(PLUGIN_ID) / "clips.jsonl"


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


class TWClipalotPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"TWClipalot ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Twitch-Clips per Stream-Deck-Knopf, Link in Twitch-Chat und Discord"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._settings: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._busy = False
        self._last_start = 0.0
        self._last_clip: dict[str, Any] = {}
        self._last_error = ""
        self._broadcaster: dict[str, str] = {}

    # ------------------------------------------------------------------ settings
    def default_settings(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "cooldown_seconds": 30,
            "chat_enabled": True,
            "chat_template": "🎬 Neuer Clip: {url}",
            "discord_enabled": True,
            "discord_webhook_url": "",
            "discord_template": "🎬 Neuer Clip von **{channel}** – {title} ({game})\n{url}",
        }

    def settings_schema(self) -> list[dict[str, Any]]:
        return [
            {"key": "enabled", "tab": "Allgemein", "tab_en": "General", "label": "Plugin aktiv", "label_en": "Plugin enabled", "type": "bool"},
            {"key": "cooldown_seconds", "tab": "Allgemein", "tab_en": "General", "label": "Sperre zwischen zwei Clips (Sekunden)", "label_en": "Cooldown between clips (seconds)", "type": "number", "min": 5, "max": 600},
            {"key": "trigger_hint", "tab": "Allgemein", "tab_en": "General", "label": "Stream-Deck-Aufruf (Website, im Hintergrund)", "label_en": "Stream Deck call (website, in background)", "readonly": True, "placeholder": _load_config().public_base + "/_o/<Overlay-Schluessel>/api/clip"},
            {"key": "scope_hint", "tab": "Allgemein", "tab_en": "General", "label": "Benoetigtes Twitch-Recht (Hauptkonto)", "label_en": "Required Twitch scope (main account)", "readonly": True, "placeholder": " ".join(REQUIRED_SCOPES)},
            {"key": "chat_enabled", "tab": "Twitch-Chat", "tab_en": "Twitch chat", "label": "Link in den Twitch-Chat posten", "label_en": "Post link to Twitch chat", "type": "bool"},
            {"key": "chat_template", "tab": "Twitch-Chat", "tab_en": "Twitch chat", "label": "Chatnachricht ({url} {title} {game} {channel})", "label_en": "Chat message ({url} {title} {game} {channel})"},
            {"key": "discord_enabled", "tab": "Discord", "tab_en": "Discord", "label": "Link an Discord senden", "label_en": "Send link to Discord", "type": "bool"},
            {"key": "discord_webhook_url", "tab": "Discord", "tab_en": "Discord", "label": "Discord-Webhook-URL", "label_en": "Discord webhook URL", "type": "password"},
            {"key": "discord_template", "tab": "Discord", "tab_en": "Discord", "label": "Discord-Nachricht ({url} {title} {game} {channel})", "label_en": "Discord message ({url} {title} {game} {channel})"},
        ]

    # ------------------------------------------------------------------ lifecycle
    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self._host = host
        self._settings = {**self.default_settings(), **dict(settings or {})}
        if not _as_bool(self._settings.get("enabled"), True):
            self._status("stopped", "Deaktiviert")
            return
        self._status("running", "Bereit")
        threading.Thread(target=self._check_scopes, daemon=True, name="twclipalot-scopes").start()

    def stop(self, *args: Any, **kwargs: Any) -> None:
        pass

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

    def _check_scopes(self) -> None:
        try:
            _, _, scopes = self._auth()
            if "clips:edit" not in scopes:
                self._status("error", "Twitch-Hauptkonto neu verbinden (Recht clips:edit fehlt)")
            else:
                self._status("running", "Bereit")
        except TwitchApiError as exc:
            self._status("error", exc.message)

    # ------------------------------------------------------------------ twitch
    def _auth(self) -> tuple[str, str, list[str]]:
        cfg: dict[str, Any] = {}
        if self._host is not None:
            getter = getattr(self._host, "platform_settings", None)
            cfg = getter("twitch") if callable(getter) else {}
        cid = str(cfg.get("client_id") or "").strip()
        token = str(cfg.get("main_access_token") or "").strip().removeprefix("oauth:")
        if not cid or not token:
            raise TwitchApiError(401, "Twitch-Hauptkonto ist nicht verbunden")
        try:
            req = urllib.request.Request("https://id.twitch.tv/oauth2/validate", headers={"Authorization": "OAuth " + token})
            with urllib.request.urlopen(req, timeout=10) as resp:
                info = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            raise TwitchApiError(exc.code, "Twitch-Token ungueltig - bitte Hauptkonto neu verbinden")
        except urllib.error.URLError as exc:
            raise TwitchApiError(0, f"Twitch nicht erreichbar: {exc.reason}")
        self._broadcaster = {"id": str(info.get("user_id") or ""), "login": str(info.get("login") or "")}
        return cid, token, [str(s) for s in info.get("scopes") or []]

    def _helix(self, cid: str, token: str, method: str, path: str, params: dict[str, Any]) -> dict[str, Any]:
        url = HELIX + path + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, method=method, headers={"Client-Id": cid, "Authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8") or "{}").get("message") or exc.reason
            except Exception:
                detail = str(exc.reason)
            raise TwitchApiError(exc.code, str(detail))
        except urllib.error.URLError as exc:
            raise TwitchApiError(0, f"Twitch nicht erreichbar: {exc.reason}")

    # ------------------------------------------------------------------ clip
    def create_clip(self, source: str = "manual") -> dict[str, Any]:
        """Startet einen Clip. Antwortet sofort; Link-Versand laeuft im Hintergrund."""
        if not _as_bool(self._settings.get("enabled"), True):
            return {"ok": False, "error": "TWClipalot ist deaktiviert"}
        cooldown = max(5.0, float(self._settings.get("cooldown_seconds") or 30))
        with self._lock:
            now = time.time()
            if self._busy:
                return {"ok": False, "error": "Clip wird gerade erstellt"}
            if now - self._last_start < cooldown:
                return {"ok": False, "error": f"Sperre aktiv, noch {int(cooldown - (now - self._last_start)) + 1} s"}
            self._busy = True
            self._last_start = now
        try:
            cid, token, scopes = self._auth()
            if "clips:edit" not in scopes:
                raise TwitchApiError(401, "Recht clips:edit fehlt - Twitch-Hauptkonto im Dashboard neu verbinden")
            bid = self._broadcaster.get("id") or ""
            data = self._helix(cid, token, "POST", "/clips", {"broadcaster_id": bid}).get("data") or []
            if not data or not data[0].get("id"):
                raise TwitchApiError(0, "Twitch hat keinen Clip zurueckgegeben")
            clip_id = str(data[0]["id"])
        except TwitchApiError as exc:
            with self._lock:
                self._busy = False
                self._last_start = 0.0  # Fehlversuch sperrt nicht
            msg = exc.message
            if exc.status == 404:
                msg = "Kein Clip moeglich - Stream ist offline"
            self._last_error = msg
            self._log(f"Clip fehlgeschlagen ({source}): {msg}")
            return {"ok": False, "error": msg}
        self._log(f"Clip angefordert ({source}): {clip_id}")
        self._status("running", "Bereit · Clip wird erstellt")
        threading.Thread(target=self._finish_clip, args=(cid, token, bid, clip_id, source), daemon=True, name="twclipalot-finish").start()
        return {"ok": True, "clip_id": clip_id, "edit_url": f"https://clips.twitch.tv/{clip_id}/edit"}

    def _finish_clip(self, cid: str, token: str, bid: str, clip_id: str, source: str) -> None:
        try:
            clip: dict[str, Any] = {}
            deadline = time.time() + 20
            while time.time() < deadline:
                time.sleep(2.5)
                try:
                    rows = self._helix(cid, token, "GET", "/clips", {"id": clip_id}).get("data") or []
                except TwitchApiError:
                    rows = []
                if rows:
                    clip = rows[0]
                    break
            if not clip:
                self._last_error = "Twitch hat den Clip nicht fertiggestellt"
                self._log(f"Clip {clip_id}: nach 20 s nicht verfuegbar - nichts gepostet")
                return
            values = {
                "url": str(clip.get("url") or f"https://clips.twitch.tv/{clip_id}"),
                "title": str(clip.get("title") or ""),
                "channel": str(clip.get("broadcaster_name") or self._broadcaster.get("login") or ""),
                "game": "",
            }
            try:
                stream = (self._helix(cid, token, "GET", "/streams", {"user_id": bid}).get("data") or [{}])[0]
                values["game"] = str(stream.get("game_name") or "")
                values["title"] = values["title"] or str(stream.get("title") or "")
            except (TwitchApiError, IndexError):
                pass
            chat_ok = discord_ok = None
            if _as_bool(self._settings.get("chat_enabled"), True):
                chat_ok = self._send_chat(self._format(str(self._settings.get("chat_template") or "{url}"), values))
            if _as_bool(self._settings.get("discord_enabled"), True):
                discord_ok = self._send_discord(self._format(str(self._settings.get("discord_template") or "{url}"), values, limit=1900))
            self._last_clip = {"id": clip_id, "url": values["url"], "at": time.time(), "source": source, "chat": chat_ok, "discord": discord_ok}
            self._last_error = ""
            self._log(f"Clip fertig: {values['url']} (Twitch-Chat: {chat_ok}, Discord: {discord_ok})")
            self._status("running", "Bereit · letzter Clip " + time.strftime("%H:%M"))
            try:
                LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
                with LOG_FILE.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({**self._last_clip, "title": values["title"], "game": values["game"]}, ensure_ascii=False) + "\n")
            except Exception:
                pass
        finally:
            with self._lock:
                self._busy = False

    @staticmethod
    def _format(template: str, values: dict[str, Any], limit: int = 480) -> str:
        out = template
        for key, value in values.items():
            out = out.replace("{" + key + "}", str(value))
        return out.strip()[:limit]

    def _send_chat(self, text: str) -> bool:
        if self._host is None or not text:
            return False
        try:
            return bool(self._host.send_platform_message("twitch", text, sender=PLUGIN_ID))
        except Exception as exc:
            self._log(f"Twitch-Chatnachricht nicht gesendet: {exc}")
            return False

    def _send_discord(self, text: str) -> bool:
        url = str(self._settings.get("discord_webhook_url") or "").strip()
        if not url.startswith("https://discord.com/api/webhooks/") and not url.startswith("https://discordapp.com/api/webhooks/"):
            self._log("Discord: keine gueltige Webhook-URL eingetragen")
            return False
        body = json.dumps({"content": text, "allowed_mentions": {"parse": []}}).encode("utf-8")
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": "application/json", "User-Agent": "DiscordBot (https://example.com, 1.0)",
        })
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return 200 <= resp.status < 300
        except urllib.error.HTTPError as exc:
            self._log(f"Discord-Webhook Fehler {exc.code}")
        except urllib.error.URLError as exc:
            self._log(f"Discord nicht erreichbar: {exc.reason}")
        return False

    # ------------------------------------------------------------------ snapshots
    def state_snapshot(self) -> dict[str, Any]:
        return {"version": PLUGIN_VERSION, "busy": self._busy, "last_clip": dict(self._last_clip), "error": self._last_error}

    def runtime_snapshot(self) -> dict[str, Any]:
        return self.state_snapshot()


def create_plugin() -> TWClipalotPlugin:
    return TWClipalotPlugin()
