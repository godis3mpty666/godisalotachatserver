from __future__ import annotations

"""Soundalot - Soundboard fuer godisalotachat (Nachfolger von SoundboardPortable).

Der Server verwaltet die Sounds und entscheidet, WANN etwas spielt. Abgespielt wird auf dem
Gaming-PC vom Soundalot-Agenten (soundalot_agent.pyw): Ausgabe auf ein waehlbares Geraet
(z. B. "VBMatrix In 8") und waehrend des Sounds wird die Push-to-Talk-Taste gehalten, damit
der Ton auch im Spiel-Voicechat (Arc Raiders) zu hoeren ist - genau wie beim alten Soundboard.

Ausloeser:
- Chatbefehle (alle Chat-Plattformen, Rechte und Sperrzeiten pro Sound)
- Twitch-Kanalpunkte (Belohnung aus TWPointalot zuordnen)
- Stream Deck: GET /api/soundalot/play/<sound>  (ueber Overlay-Schluessel erreichbar)
- Hotkeys am PC (macht der Agent, z. B. F13 wie im alten Soundboard)

Schnittstellen (Haupt-App, /api/soundalot/...):
- Verwaltung (nur mit Login): state, sounds, save, delete, upload, settings, test
- Stream Deck / Agent (auch mit Overlay-Schluessel): play/<ref>, stop, agent/poll, agent/sounds,
  agent/file/<id>, agent/status (POST)
"""

import json
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
import wave
from collections import deque
from pathlib import Path
from typing import Any

from data.paths import data_dir
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin

PLUGIN_ID = "soundalot"
PLUGIN_VERSION = "0.1"
DATA_ROOT = data_dir(PLUGIN_ID)
MEDIA_DIR = DATA_ROOT / "media"
CONFIG_FILE = DATA_ROOT / "config.json"
LOG_FILE = DATA_ROOT / "plays.jsonl"
AUDIO_EXT = {".wav", ".mp3", ".ogg"}
MAX_UPLOAD = 48 * 1024 * 1024
AGENT_ONLINE_SECONDS = 45.0
W3B_PORT = 17899

DEFAULT_SETTINGS: dict[str, Any] = {
    "output_device": "VBMatrix In 8 (VB-Audio Matrix VAIO)",
    "ptt_enabled": True,
    "ptt_key": "f",
    "chat_enabled": True,
    "chat_platforms": ["twitch", "youtube", "kick", "tiktok"],
    "global_cooldown": 3,
    "list_command": "!sounds",
    "queue_max": 10,
}

SOUND_DEFAULT: dict[str, Any] = {
    "id": "", "name": "", "file": "", "volume": 0.8, "length": 0.0, "enabled": True,
    "command": "", "permission": "all", "cooldown": 30,
    "reward_id": "", "reward_title": "", "hotkey": "", "w3b_slug": "",
}

PERMISSION_RANK = {"all": 0, "sub": 1, "vip": 2, "mod": 3, "broadcaster": 4}


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on", "ja"}


def _clamp(value: Any, lo: float, hi: float, default: float) -> float:
    try:
        return max(lo, min(hi, float(str(value).replace(",", "."))))
    except (TypeError, ValueError):
        return default


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "", name.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
                  .replace("Ä", "Ae").replace("Ö", "Oe").replace("Ü", "Ue").replace("ß", "ss")).strip(" .")
    return re.sub(r"\s+", "-", stem)[:60] or "sound"


def _audio_length(path: Path) -> float:
    """Laenge in Sekunden: WAV direkt, sonst per ffprobe (falls vorhanden)."""
    try:
        if path.suffix.lower() == ".wav":
            with wave.open(str(path), "rb") as wf:
                return round(wf.getnframes() / float(wf.getframerate() or 1), 3)
    except Exception:
        pass
    try:
        import subprocess
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=15).stdout.strip()
        return round(float(out), 3) if out else 0.0
    except Exception:
        return 0.0


class SoundalotPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"Soundalot ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Soundboard: Chatbefehle, Kanalpunkte und Stream Deck spielen Sounds auf dem Gaming-PC"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self._sounds: list[dict[str, Any]] = []
        self._rev = 0
        self._seq = 0
        self._events: deque[dict[str, Any]] = deque(maxlen=200)
        self._last_play: dict[str, float] = {}
        self._last_any = 0.0
        self._agent: dict[str, Any] = {}
        self._agent_seen = 0.0
        self._last_event: dict[str, Any] = {}
        self._running = False

    # ------------------------------------------------------------------ plugin api
    def default_settings(self) -> dict[str, Any]:
        return {"enabled": True}

    def settings_schema(self) -> list[dict[str, Any]]:
        return [{"key": "enabled", "label": "Plugin aktiv", "label_en": "Plugin enabled", "type": "bool"}]

    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self._host = host
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        self._load()
        self._running = _as_bool((settings or {}).get("enabled"), True)
        if not self._running:
            self._status("stopped", "Deaktiviert")
            return
        self._status("running", f"Bereit · {len(self._sounds)} Sounds · PC-Agent noch nicht gemeldet")

    def stop(self, *args: Any, **kwargs: Any) -> None:
        self._running = False
        with self._cond:
            self._cond.notify_all()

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

    # ------------------------------------------------------------------ storage
    def _load(self) -> None:
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
        except Exception as exc:
            self._log(f"config.json unlesbar: {exc}")
            raw = {}
        with self._lock:
            self._settings = {**DEFAULT_SETTINGS, **(raw.get("settings") or {})}
            self._sounds = [{**SOUND_DEFAULT, **s} for s in (raw.get("sounds") or []) if isinstance(s, dict) and s.get("id")]
            self._rev = int(raw.get("rev") or 0)

    def _save(self) -> None:
        with self._lock:
            self._rev += 1
            data = {"rev": self._rev, "settings": self._settings, "sounds": self._sounds}
            tmp = CONFIG_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(CONFIG_FILE)
            self._cond.notify_all()  # Agent holt neue Liste/Einstellungen

    def _find(self, ref: str) -> dict[str, Any] | None:
        ref = urllib.parse.unquote(str(ref or "")).strip().lower()
        if not ref:
            return None
        with self._lock:
            for s in self._sounds:
                if s["id"].lower() == ref:
                    return s
            for s in self._sounds:
                if s["name"].strip().lower() == ref:
                    return s
            for s in self._sounds:
                if ref.lstrip("!") in self._commands(s):
                    return s
        return None

    @staticmethod
    def _commands(sound: dict[str, Any]) -> list[str]:
        return [c.strip().lower().lstrip("!") for c in str(sound.get("command") or "").replace(";", ",").split(",") if c.strip()]

    # ------------------------------------------------------------------ triggers
    def trigger(self, ref: str, source: str, mode: str = "toggle", user: str = "", check_cooldown: bool = False,
                local_played: bool = False) -> dict[str, Any]:
        if not self._running:
            return {"ok": False, "error": "Soundalot ist deaktiviert"}
        sound = self._find(ref)
        if sound is None:
            return {"ok": False, "error": f"Sound '{ref}' nicht gefunden"}
        if not sound.get("enabled", True):
            return {"ok": False, "error": f"Sound '{sound['name']}' ist ausgeschaltet"}
        now = time.time()
        with self._lock:
            if check_cooldown:
                gcd = _clamp(self._settings.get("global_cooldown"), 0, 3600, 3)
                if now - self._last_any < gcd:
                    return {"ok": False, "error": "Sperre aktiv (alle Sounds)", "cooldown": True}
                cd = _clamp(sound.get("cooldown"), 0, 86400, 30)
                left = cd - (now - self._last_play.get(sound["id"], 0.0))
                if left > 0:
                    return {"ok": False, "error": f"Sperre aktiv, noch {int(left) + 1} s", "cooldown": True}
            self._last_play[sound["id"]] = now
            self._last_any = now
            if not local_played:
                self._emit({"action": "play", "sound_id": sound["id"], "mode": mode, "source": source, "user": user})
        self._side_effects(sound)
        self._last_event = {"at": now, "sound": sound["name"], "source": source, "user": user}
        self._log(f"▶ {sound['name']} ({source}{', ' + user if user else ''})")
        try:
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({**self._last_event, "id": sound["id"]}, ensure_ascii=False) + "\n")
        except Exception:
            pass
        out: dict[str, Any] = {"ok": True, "sound": sound["name"], "id": sound["id"]}
        if not self.agent_online():
            out["warning"] = "PC-Agent ist nicht verbunden - der Sound spielt, sobald er wieder da ist, nicht nachtraeglich."
        return out

    def stop_all(self, source: str = "streamdeck") -> dict[str, Any]:
        with self._lock:
            self._emit({"action": "stop", "source": source})
        return {"ok": True}

    def _emit(self, event: dict[str, Any]) -> None:
        with self._cond:
            self._seq += 1
            self._events.append({**event, "seq": self._seq, "at": time.time()})
            self._cond.notify_all()

    def _side_effects(self, sound: dict[str, Any]) -> None:
        slug = str(sound.get("w3b_slug") or "").strip().strip("/")
        if not slug:
            return

        def run() -> None:
            try:
                url = f"http://127.0.0.1:{W3B_PORT}/api/trigger/{urllib.parse.quote(slug)}"
                urllib.request.urlopen(urllib.request.Request(url, method="POST", data=b"{}",
                                       headers={"Content-Type": "application/json"}), timeout=5).read()
            except Exception as exc:
                self._log(f"w3bbrows3r-Seite '{slug}' nicht ausgeloest: {exc}")

        threading.Thread(target=run, daemon=True, name="soundalot-w3b").start()

    # ---- Chat
    def on_message(self, item: dict[str, Any]) -> None:
        if not self._running or not _as_bool(self._settings.get("chat_enabled"), True):
            return
        platform = str(item.get("platform") or item.get("source_platform") or "").lower()
        if platform not in [str(p).lower() for p in self._settings.get("chat_platforms") or []]:
            return
        text = str(item.get("text") or "").strip()
        if not text.startswith("!"):
            return
        word = text.split()[0].lower()
        user = str(item.get("user") or item.get("username") or item.get("display_name") or "")
        list_cmd = str(self._settings.get("list_command") or "").strip().lower()
        if list_cmd and word == list_cmd:
            self._reply_list(platform, user)
            return
        cmd = word.lstrip("!")
        with self._lock:
            sound = next((s for s in self._sounds if s.get("enabled", True) and cmd in self._commands(s)), None)
        if sound is None:
            return
        if self._rank(item) < PERMISSION_RANK.get(str(sound.get("permission") or "all"), 0):
            return
        result = self.trigger(sound["id"], f"chat:{platform}", mode="queue", user=user, check_cooldown=True)
        if not result.get("ok") and not result.get("cooldown"):
            self._log(f"Chatbefehl {word} von {user}: {result.get('error')}")

    @staticmethod
    def _rank(item: dict[str, Any]) -> int:
        kinds: set[str] = set()
        for b in item.get("badges") or []:
            if isinstance(b, dict):
                kinds.add(str(b.get("kind") or b.get("id") or "").lower())
        tags = item.get("raw_tags") if isinstance(item.get("raw_tags"), dict) else {}
        for part in str(tags.get("badges") or "").split(","):
            if part:
                kinds.add(part.split("/")[0].lower())
        if _as_bool(tags.get("mod")):
            kinds.add("moderator")
        raw = item.get("raw") if isinstance(item.get("raw"), dict) else {}
        if _as_bool(raw.get("is_moderator")) or _as_bool(raw.get("isChatModerator")):
            kinds.add("moderator")
        if _as_bool(raw.get("isChatOwner")):
            kinds.add("broadcaster")
        if any(k in kinds for k in ("broadcaster", "owner")):
            return 4
        if any(k in kinds for k in ("moderator", "mod")):
            return 3
        if "vip" in kinds:
            return 2
        if any(k in kinds for k in ("subscriber", "founder", "sub", "member", "sponsor")):
            return 1
        return 0

    def _reply_list(self, platform: str, user: str) -> None:
        now = time.time()
        if now - getattr(self, "_last_list", 0.0) < 30:
            return
        self._last_list = now
        with self._lock:
            cmds = sorted({"!" + self._commands(s)[0] for s in self._sounds
                           if s.get("enabled", True) and self._commands(s) and s.get("permission", "all") == "all"})
        if not cmds or self._host is None:
            return
        text = "🔊 Sounds: " + " ".join(cmds)
        try:
            self._host.send_platform_message(platform, text[:480], sender=PLUGIN_ID)
        except Exception as exc:
            self._log(f"Soundliste nicht gesendet: {exc}")

    # ---- Kanalpunkte (von TWPointalot)
    def on_channel_points(self, item: dict[str, Any]) -> None:
        raw = item.get("raw") if isinstance(item.get("raw"), dict) else {}
        reward_id = str(raw.get("reward_id") or item.get("value") or item.get("rule_id") or "")
        title = str(raw.get("reward_title") or item.get("title") or "").strip().lower()
        with self._lock:
            sound = next((s for s in self._sounds if s.get("enabled", True) and (
                (s.get("reward_id") and s["reward_id"] == reward_id) or
                (not s.get("reward_id") and s.get("reward_title") and s["reward_title"].strip().lower() == title))), None)
        if sound is None:
            return
        self.trigger(sound["id"], "kanalpunkte", mode="queue", user=str(item.get("username") or ""))

    # ------------------------------------------------------------------ agent
    def agent_online(self) -> bool:
        return time.time() - self._agent_seen < AGENT_ONLINE_SECONDS

    def agent_poll(self, after: int, wait: float) -> dict[str, Any]:
        self._agent_seen = time.time()
        deadline = time.time() + max(0.0, min(wait, 25.0))
        with self._cond:
            rev = self._rev
            if after < 0 or after > self._seq:
                after = self._seq  # Neustart: alte Ereignisse nicht nachspielen
            while self._running and self._seq <= after and self._rev == rev:
                left = deadline - time.time()
                if left <= 0:
                    break
                self._cond.wait(left)
            events = [e for e in self._events if e["seq"] > after and time.time() - e["at"] < 30]
            seq = self._seq
            settings = {k: self._settings.get(k) for k in ("output_device", "ptt_enabled", "ptt_key", "queue_max")}
            rev = self._rev
        self._agent_seen = time.time()
        return {"ok": True, "seq": seq, "rev": rev, "events": events, "settings": settings}

    def agent_sounds(self) -> dict[str, Any]:
        with self._lock:
            sounds = []
            for s in self._sounds:
                path = MEDIA_DIR / s["file"]
                st = path.stat() if path.exists() else None
                sounds.append({"id": s["id"], "name": s["name"], "file": s["file"], "volume": s["volume"],
                               "length": s["length"], "hotkey": s["hotkey"], "enabled": s.get("enabled", True),
                               "size": st.st_size if st else 0, "mtime": int(st.st_mtime) if st else 0})
            return {"ok": True, "rev": self._rev, "sounds": sounds}

    def agent_file(self, sound_id: str) -> Path | None:
        sound = self._find(sound_id)
        if sound is None:
            return None
        path = (MEDIA_DIR / sound["file"]).resolve()
        if MEDIA_DIR.resolve() not in path.parents or not path.is_file():
            return None
        return path

    def agent_status(self, body: dict[str, Any]) -> dict[str, Any]:
        self._agent_seen = time.time()
        self._agent = {
            "at": self._agent_seen,
            "version": str(body.get("version") or "")[:20],
            "device": str(body.get("device") or "")[:200],
            "devices": [str(d)[:200] for d in (body.get("devices") or [])][:40],
            "playing": str(body.get("playing") or "")[:40],
            "queue": int(body.get("queue") or 0),
            "error": str(body.get("error") or "")[:300],
        }
        msg = f"Bereit · {len(self._sounds)} Sounds · PC-Agent verbunden"
        if self._agent["error"]:
            self._status("error", f"PC-Agent: {self._agent['error']}")
        else:
            self._status("running", msg)
        return {"ok": True}

    # ------------------------------------------------------------------ management
    def _rewards(self) -> list[dict[str, Any]]:
        try:
            st = getattr(self._host, "state", None)
            tw = (st.plugin_instances or {}).get("twpointalot") if st is not None else None
            catalog = tw.reward_catalog() if tw is not None and hasattr(tw, "reward_catalog") else []
            return [{"id": str(r.get("id") or ""), "title": str(r.get("title") or ""), "cost": r.get("cost")} for r in catalog]
        except Exception:
            return []

    def _app_base(self) -> str:
        # Das Gateway schreibt diese Adresse auf die oeffentliche URL mit Overlay-Schluessel um.
        try:
            port = int(getattr(getattr(self._host, "state", None), "port", 17890) or 17890)
        except Exception:
            port = 17890
        return f"http://127.0.0.1:{port}"

    def theme(self) -> dict[str, Any]:
        try:
            st = getattr(self._host, "state", None)
            ui = (st.settings() if st is not None else {}).get("ui") or {}
        except Exception:
            ui = {}
        colors = ui.get("custom_colors") if isinstance(ui, dict) else None
        return {"scheme": str((ui or {}).get("color_scheme") or "system"), "custom_colors": colors if isinstance(colors, dict) else {}}

    def state_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "version": PLUGIN_VERSION, "running": self._running, "settings": dict(self._settings),
                "sounds": [dict(s) for s in self._sounds], "agent": dict(self._agent), "agent_online": self.agent_online(),
                "last_event": dict(self._last_event), "base": self._app_base(),
            }

    def runtime_snapshot(self) -> dict[str, Any]:
        snap = self.state_snapshot()
        snap.pop("sounds", None)
        return snap

    def save_sound(self, body: dict[str, Any]) -> dict[str, Any]:
        sid = str(body.get("id") or "")
        with self._lock:
            sound = next((s for s in self._sounds if s["id"] == sid), None)
            if sound is None:
                raise ValueError("Sound nicht gefunden")
            if "name" in body:
                name = str(body["name"]).strip()[:60]
                if not name:
                    raise ValueError("Name fehlt")
                sound["name"] = name
            if "volume" in body:
                sound["volume"] = round(_clamp(body["volume"], 0, 1, 0.8), 2)
            if "cooldown" in body:
                sound["cooldown"] = int(_clamp(body["cooldown"], 0, 86400, 30))
            if "permission" in body and str(body["permission"]) in PERMISSION_RANK:
                sound["permission"] = str(body["permission"])
            if "enabled" in body:
                sound["enabled"] = _as_bool(body["enabled"], True)
            if "command" in body:
                cmds = [c.strip().lower().lstrip("!") for c in re.split(r"[,; ]+", str(body["command"])) if c.strip()]
                for c in cmds:
                    if not re.fullmatch(r"[a-z0-9äöüß_\-]{1,30}", c):
                        raise ValueError(f"Ungueltiger Befehl: !{c}")
                    other = next((s for s in self._sounds if s is not sound and c in self._commands(s)), None)
                    if other:
                        raise ValueError(f"!{c} gehoert schon zu '{other['name']}'")
                sound["command"] = ", ".join("!" + c for c in cmds)
            if "hotkey" in body:
                sound["hotkey"] = str(body["hotkey"]).strip().lower()[:30]
            if "reward_id" in body:
                rid = str(body["reward_id"] or "")
                sound["reward_id"] = rid
                title = str(body.get("reward_title") or "")
                if rid and not title:
                    title = next((r["title"] for r in self._rewards() if r["id"] == rid), "")
                sound["reward_title"] = title if rid else ""
            if "w3b_slug" in body:
                sound["w3b_slug"] = re.sub(r"[^A-Za-z0-9_\-]", "", str(body["w3b_slug"]))[:80]
            self._save()
            return {"sound": dict(sound)}

    def delete_sound(self, sid: str) -> dict[str, Any]:
        with self._lock:
            sound = next((s for s in self._sounds if s["id"] == sid), None)
            if sound is None:
                raise ValueError("Sound nicht gefunden")
            self._sounds.remove(sound)
            path = MEDIA_DIR / sound["file"]
            if path.exists() and not any(s["file"] == sound["file"] for s in self._sounds):
                trash = DATA_ROOT / "deleted"
                trash.mkdir(exist_ok=True)
                path.replace(trash / sound["file"])  # nicht endgueltig loeschen
            self._save()
        return {}

    def add_upload(self, filename: str, data: bytes, name: str = "") -> dict[str, Any]:
        ext = Path(filename or "").suffix.lower()
        if ext not in AUDIO_EXT:
            raise ValueError("Nur WAV, MP3 oder OGG")
        if not data or len(data) > MAX_UPLOAD:
            raise ValueError("Datei leer oder groesser als 48 MB")
        stem = _safe_name(Path(filename).stem)
        fname = f"{stem}-{secrets.token_hex(4)}{ext}"
        path = MEDIA_DIR / fname
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        sound = {**SOUND_DEFAULT, "id": secrets.token_hex(4), "name": (name or Path(filename).stem).strip()[:60] or stem,
                 "file": fname, "length": _audio_length(path)}
        with self._lock:
            self._sounds.append(sound)
            self._save()
        self._log(f"Sound hinzugefuegt: {sound['name']} ({len(data) // 1024} KB)")
        return {"sound": dict(sound)}

    def save_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            s = self._settings
            if "output_device" in body:
                s["output_device"] = str(body["output_device"] or "").strip()[:200]
            if "ptt_enabled" in body:
                s["ptt_enabled"] = _as_bool(body["ptt_enabled"], True)
            if "ptt_key" in body:
                key = str(body["ptt_key"] or "").strip().lower()[:20]
                if not key:
                    raise ValueError("Push-to-Talk-Taste fehlt")
                s["ptt_key"] = key
            if "chat_enabled" in body:
                s["chat_enabled"] = _as_bool(body["chat_enabled"], True)
            if "chat_platforms" in body and isinstance(body["chat_platforms"], list):
                s["chat_platforms"] = [p for p in ("twitch", "youtube", "kick", "tiktok") if p in body["chat_platforms"]]
            if "global_cooldown" in body:
                s["global_cooldown"] = round(_clamp(body["global_cooldown"], 0, 3600, 3), 1)
            if "list_command" in body:
                lc = str(body["list_command"] or "").strip().lower()
                s["list_command"] = ("!" + lc.lstrip("!")) if lc else ""
            if "queue_max" in body:
                s["queue_max"] = int(_clamp(body["queue_max"], 0, 50, 10))
            self._save()
            return {"settings": dict(s)}

    def api(self, method: str, path: str, query: dict[str, list[str]] | None = None,
            body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        query, body = query or {}, body if isinstance(body, dict) else {}
        path = "/" + path.strip("/")
        q = lambda k, d="": str((query.get(k) or [d])[0])

        def run(fn) -> tuple[int, dict[str, Any]]:
            try:
                return 200, {"ok": True, **(fn() or {})}
            except ValueError as exc:
                return 200, {"ok": False, "error": str(exc)}
            except Exception as exc:
                return 500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

        # Stream Deck + Agent (auch ueber Overlay-Schluessel erreichbar, siehe Gateway)
        m = re.fullmatch(r"/play/(.+)", path)
        if m:
            return 200, self.trigger(m.group(1), q("source", "streamdeck")[:30], mode=q("mode", "toggle") if q("mode") in ("toggle", "queue") else "toggle",
                                     local_played=q("played") == "1")
        if path == "/stop":
            return 200, self.stop_all()
        if path == "/agent/poll":
            try:
                after = int(q("after", "-1"))
            except ValueError:
                after = -1
            return 200, self.agent_poll(after, _clamp(q("wait", "20"), 0, 25, 20))
        if path == "/agent/sounds":
            return 200, self.agent_sounds()
        if path == "/agent/status" and method == "POST":
            return 200, self.agent_status(body)

        # Verwaltung (nur Login)
        if method == "GET":
            if path == "/state":
                return 200, {"ok": True, **self.state_snapshot()}
            if path == "/rewards":
                return 200, {"ok": True, "rewards": self._rewards()}
            if path == "/theme":
                return 200, self.theme()
            return 404, {"ok": False, "error": "not found"}
        if path == "/settings":
            return run(lambda: self.save_settings(body))
        if path == "/test":
            return run(lambda: self.trigger(str(body.get("id") or ""), "dashboard", mode="toggle"))
        m = re.fullmatch(r"/sounds/([0-9a-f]{8})(/delete)?", path)
        if m:
            if m.group(2):
                return run(lambda: self.delete_sound(m.group(1)))
            return run(lambda: self.save_sound({**body, "id": m.group(1)}))
        return 404, {"ok": False, "error": "not found"}

    def manager_html(self) -> str:
        return MANAGER_HTML


MANAGER_HTML = r'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Soundalot</title><link rel="icon" href="/static/img/app.ico"><link rel="stylesheet" href="/static/css/app.css"><style>
html,body{height:100%;overflow-x:hidden}body{overflow-y:auto}.content{max-width:1280px;margin:0 auto;padding:18px 22px 40px}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;flex-wrap:wrap}.top h2{margin:0}.top .sub{color:var(--muted);margin-top:4px}
.topActions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.statusLine{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:14px 0 16px;color:var(--muted);font-size:13px}.statusLine b{color:var(--text)}
.dot{width:9px;height:9px;border-radius:50%;background:#e5484d;display:inline-block;margin-right:6px}.dot.ok{background:#3ecf8e;box-shadow:0 0 8px #3ecf8e}
.card{padding:14px;margin-bottom:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:14px}
.snd{padding:14px;display:flex;flex-direction:column;gap:10px}.snd.off{opacity:.6}.snd.playing{outline:2px solid #3ecf8e}
.sndHead{display:flex;gap:10px;align-items:center}.sndHead input{flex:1;font-weight:700}
.sndHead .len{color:var(--muted);font-size:12px;white-space:nowrap}
.fRow{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px}.fRow label,.fCol label{display:block;font-size:12px;color:var(--muted)}
.fRow input,.fRow select,.fCol input,.fCol select{width:100%;box-sizing:border-box;margin-top:3px}
.vol{display:grid;grid-template-columns:auto 1fr 44px;gap:8px;align-items:center;font-size:12px;color:var(--muted)}
.btnLine{display:flex;gap:8px;flex-wrap:wrap}.btnLine button{flex:0 0 auto}
.url{display:grid;grid-template-columns:1fr auto;gap:6px}.url input{font-size:11px;color:var(--muted)}
.drop{border:2px dashed color-mix(in srgb,var(--cyan) 60%,transparent);border-radius:14px;padding:22px;text-align:center;color:var(--muted);margin-bottom:14px;cursor:pointer}
.drop.over{background:color-mix(in srgb,var(--cyan) 12%,transparent);color:var(--text)}
.setGrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px 14px}
.chk{display:flex!important;align-items:center;gap:8px;color:var(--text)!important;font-size:13px!important;margin:6px 0}.chk input{width:auto;margin:0}
.hint{font-size:11.5px;color:var(--muted);line-height:1.45}
details summary{cursor:pointer;font-weight:700;color:var(--cyan)}
#toast{position:fixed;right:18px;bottom:18px;padding:10px 14px;border-radius:10px;background:var(--panel);border:1px solid var(--line);opacity:0;transition:opacity .2s;z-index:99;pointer-events:none}#toast.show{opacity:1}
.empty{padding:28px;text-align:center;color:var(--muted)}
</style>
<script>(()=>{const media=matchMedia("(prefers-color-scheme: light)");function apply(t){const root=document.documentElement,scheme=String(t&&t.scheme||"system"),eff=scheme==="system"?(media.matches?"light":"dark"):scheme;root.dataset.colorScheme=eff;if(eff!=="custom")return;const c=Object.assign({background:"#070914",panel:"#111421",text:"#f7f8ff",accent:"#865cff",secondary:"#5fd7ff"},t.custom_colors||{}),set=(k,v)=>root.style.setProperty(k,v);set("--bg",c.background);set("--panel",c.panel);set("--panel2",c.panel);set("--soft",c.panel);set("--line",c.secondary);set("--text",c.text);set("--muted",c.text);set("--purple",c.accent);set("--cyan",c.secondary)}fetch("/api/soundalot/theme",{cache:"no-store"}).then(r=>r.json()).then(apply).catch(()=>{})})()</script>
</head><body><main class="content">
<div class="top"><div><h2>Soundalot</h2><div class="sub">Soundboard: Chatbefehle, Kanalpunkte und Stream Deck – abgespielt auf dem Gaming-PC (Spiel, Stream, Headset).</div></div>
<div class="topActions"><a class="btn secondary" href="/plugins">← Dashboard</a><button type="button" class="secondary" id="stopAll">⏹ Alles stoppen</button><button type="button" id="addBtn">+ Sound hinzufügen</button></div></div>
<div class="statusLine" id="status">…</div>
<section class="card"><details id="setBox"><summary>Einstellungen (Ausgabe, Push-to-Talk, Chat)</summary>
<div class="setGrid" style="margin-top:12px">
<div class="fCol"><label>Ausgabegerät am PC<select id="s_output_device"></select></label><div class="hint">Wie im alten Soundboard: „VBMatrix In 8“ verteilt den Ton auf Spiel-Mikro, Stream und Headset.</div></div>
<div class="fCol"><label class="chk"><input type="checkbox" id="s_ptt_enabled"> Push-to-Talk halten, solange ein Sound läuft</label><label>Push-to-Talk-Taste<input id="s_ptt_key" placeholder="f"></label><div class="hint">Damit der Sound im Arc-Raiders-Voicechat zu hören ist.</div></div>
<div class="fCol"><label class="chk"><input type="checkbox" id="s_chat_enabled"> Chatbefehle aktiv</label><div id="s_platforms"></div></div>
<div class="fCol"><label>Sperre zwischen zwei Chat-Sounds (s)<input id="s_global_cooldown" type="number" min="0" step="0.5"></label><label>Befehl für Soundliste<input id="s_list_command" placeholder="!sounds"></label><label>Warteschlange (Chat/Kanalpunkte) max.<input id="s_queue_max" type="number" min="0" max="50"></label></div>
</div><div class="btnLine" style="margin-top:10px"><button type="button" id="saveSet">Einstellungen speichern</button></div>
<div class="hint" style="margin-top:10px">Stream Deck: Aktion „Website“, Haken bei „Im Hintergrund“ (GET), URL vom jeweiligen Sound kopieren. Gleicher Knopf während der Sound läuft = Stopp (wie früher). Chat und Kanalpunkte stellen sich hinten an, damit keine Punkte verloren gehen.</div>
<div class="url" style="margin-top:6px"><input id="stopUrl" readonly><button type="button" class="secondary" data-copy="stopUrl">Stopp-URL kopieren</button></div>
</details></section>
<div class="drop" id="drop">WAV / MP3 / OGG hierher ziehen oder klicken (max. 48 MB)</div><input type="file" id="file" accept=".wav,.mp3,.ogg,audio/*" multiple hidden>
<div class="grid" id="grid"></div>
</main><div id="toast"></div>
<script>
const q=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
const API=(p,o)=>fetch("/api/soundalot"+p,Object.assign({cache:"no-store"},o||{})).then(r=>r.json()).catch(e=>({ok:false,error:String(e)}));
const POST=(p,b)=>API(p,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});
let S={sounds:[],settings:{},agent:{}},rewards=[],dirty=new Set();
const PERMS=[["all","Alle"],["sub","Abonnenten+"],["vip","VIP+"],["mod","Mods+"],["broadcaster","Nur ich"]];
const PLAT=[["twitch","Twitch"],["youtube","YouTube"],["kick","Kick"],["tiktok","TikTok"]];
function toast(t){const n=q("toast");n.textContent=t;n.classList.add("show");clearTimeout(n._t);n._t=setTimeout(()=>n.classList.remove("show"),2800)}
function fmt(s){s=Number(s)||0;return s>=60?Math.floor(s/60)+":"+String(Math.round(s%60)).padStart(2,"0")+" min":s.toFixed(1)+" s"}
function playUrl(s){return (S.base||"")+"/api/soundalot/play/"+encodeURIComponent(s.id)}
function status(){const a=S.agent||{},on=S.agent_online;const pl=a.playing?(S.sounds.find(s=>s.id===a.playing)||{}).name:"";
 q("status").innerHTML=`<span><span class="dot ${on?"ok":""}"></span><b>PC-Agent</b> ${on?"verbunden":"nicht verbunden"}${a.device?" · "+esc(a.device):""}</span>`+
 (a.error?`<span style="color:#e5484d">⚠ ${esc(a.error)}</span>`:"")+(pl?`<span>▶ <b>${esc(pl)}</b>${a.queue?" (+"+a.queue+" in Warteschlange)":""}</span>`:"")+
 `<span>${S.sounds.length} Sounds</span>`+(S.last_event&&S.last_event.sound?`<span>zuletzt: ${esc(S.last_event.sound)} · ${esc(S.last_event.source)}${S.last_event.user?" · "+esc(S.last_event.user):""}</span>`:"");
 document.querySelectorAll(".snd").forEach(c=>c.classList.toggle("playing",c.dataset.id===a.playing))}
function settingsForm(){const s=S.settings||{},devs=[...new Set([...(S.agent.devices||[]),s.output_device||""].filter(Boolean))];
 q("s_output_device").innerHTML=devs.map(d=>`<option ${d===s.output_device?"selected":""}>${esc(d)}</option>`).join("")||"<option>(PC-Agent meldet Geräte)</option>";
 q("s_ptt_enabled").checked=!!s.ptt_enabled;q("s_ptt_key").value=s.ptt_key||"";q("s_chat_enabled").checked=!!s.chat_enabled;
 q("s_platforms").innerHTML=PLAT.map(([k,l])=>`<label class="chk"><input type="checkbox" data-plat="${k}" ${(s.chat_platforms||[]).includes(k)?"checked":""}> ${l}</label>`).join("");
 q("s_global_cooldown").value=s.global_cooldown??3;q("s_list_command").value=s.list_command||"";q("s_queue_max").value=s.queue_max??10;
 q("stopUrl").value=(S.base||"")+"/api/soundalot/stop"}
function card(s){const rw=[`<option value="">— keine —</option>`].concat(rewards.map(r=>`<option value="${esc(r.id)}" ${r.id===s.reward_id?"selected":""}>${esc(r.title)} (${esc(r.cost)})</option>`));
 if(s.reward_id&&!rewards.some(r=>r.id===s.reward_id))rw.push(`<option value="${esc(s.reward_id)}" selected>${esc(s.reward_title||s.reward_id)}</option>`);
 return `<section class="card snd ${s.enabled?"":"off"}" data-id="${s.id}">
 <div class="sndHead"><input data-f="name" value="${esc(s.name)}"><span class="len">${fmt(s.length)}</span></div>
 <div class="vol">🔊<input type="range" min="0" max="1" step="0.01" data-f="volume" value="${s.volume}"><span>${Math.round(s.volume*100)}%</span></div>
 <div class="fRow"><label>Chatbefehl(e)<input data-f="command" value="${esc(s.command)}" placeholder="!loser"></label>
 <label>Wer darf<select data-f="permission">${PERMS.map(([k,l])=>`<option value="${k}" ${k===s.permission?"selected":""}>${l}</option>`).join("")}</select></label>
 <label>Sperre (s)<input type="number" min="0" data-f="cooldown" value="${s.cooldown}"></label>
 <label>Hotkey am PC<input data-f="hotkey" value="${esc(s.hotkey)}" placeholder="f13 / ctrl+f13"></label>
 <label>Kanalpunkte-Belohnung<select data-f="reward_id">${rw.join("")}</select></label>
 <label>w3bbrows3r-Seite (Slug)<input data-f="w3b_slug" value="${esc(s.w3b_slug)}" placeholder="optional"></label></div>
 <div class="url"><input readonly value="${esc(playUrl(s))}"><button type="button" class="secondary" data-copyval="${esc(playUrl(s))}">Stream-Deck-URL</button></div>
 <div class="btnLine"><button type="button" data-test>▶ Test</button><button type="button" class="secondary" data-save>Speichern</button><label class="chk"><input type="checkbox" data-f="enabled" ${s.enabled?"checked":""}> aktiv</label><button type="button" class="disconnect" data-del style="margin-left:auto">Löschen</button></div></section>`}
function render(){const g=q("grid");g.innerHTML=S.sounds.length?S.sounds.map(card).join(""):`<div class="empty">Noch keine Sounds.</div>`;
 g.querySelectorAll(".snd").forEach(c=>{const id=c.dataset.id;
  c.querySelectorAll("[data-f]").forEach(i=>{i.oninput=()=>{dirty.add(id);if(i.dataset.f==="volume")i.nextElementSibling.textContent=Math.round(i.value*100)+"%"};i.onchange=()=>{if(i.dataset.f==="volume"||i.dataset.f==="enabled"||i.tagName==="SELECT")save(c)}});
  c.querySelector("[data-save]").onclick=()=>save(c);
  c.querySelector("[data-test]").onclick=async()=>{const d=await POST("/test",{id});toast(d.ok?(d.warning||"▶ "+d.sound):d.error)};
  c.querySelector("[data-del]").onclick=async()=>{if(!confirm("Sound wirklich löschen?"))return;const d=await POST(`/sounds/${id}/delete`);toast(d.ok?"Gelöscht":d.error);load()};
 });status()}
async function save(c){const b={};c.querySelectorAll("[data-f]").forEach(i=>b[i.dataset.f]=i.type==="checkbox"?i.checked:i.value);
 const sel=c.querySelector("[data-f=reward_id]");b.reward_title=sel.value?sel.options[sel.selectedIndex].text.replace(/ \([^)]*\)$/,""):"";
 const d=await POST(`/sounds/${c.dataset.id}`,b);if(!d.ok){toast(d.error);return}dirty.delete(c.dataset.id);
 const i=S.sounds.findIndex(s=>s.id===d.sound.id);if(i>=0)S.sounds[i]=d.sound;c.classList.toggle("off",!d.sound.enabled);c.querySelector("[data-f=command]").value=d.sound.command;toast("Gespeichert")}
async function load(){const [d,r]=await Promise.all([API("/state"),API("/rewards")]);if(!d.ok){q("status").textContent=d.error||"Fehler";return}
 S=d;rewards=(r&&r.rewards)||[];settingsForm();render()}
async function refresh(){if(dirty.size)return;const d=await API("/state");if(!d.ok)return;const changed=JSON.stringify(d.sounds)!==JSON.stringify(S.sounds);
 const devs=JSON.stringify((d.agent||{}).devices||[])!==JSON.stringify((S.agent||{}).devices||[]);S=d;if(devs&&!q("setBox").open)settingsForm();if(changed)render();else status()}
document.addEventListener("click",e=>{const b=e.target.closest("[data-copy],[data-copyval]");if(!b)return;const v=b.dataset.copyval||q(b.dataset.copy).value;navigator.clipboard.writeText(v).then(()=>toast("URL kopiert")).catch(()=>prompt("URL",v))});
q("saveSet").onclick=async()=>{const d=await POST("/settings",{output_device:q("s_output_device").value,ptt_enabled:q("s_ptt_enabled").checked,ptt_key:q("s_ptt_key").value,
 chat_enabled:q("s_chat_enabled").checked,chat_platforms:[...document.querySelectorAll("[data-plat]:checked")].map(i=>i.dataset.plat),
 global_cooldown:q("s_global_cooldown").value,list_command:q("s_list_command").value,queue_max:q("s_queue_max").value});toast(d.ok?"Einstellungen gespeichert":d.error);if(d.ok){S.settings=d.settings;settingsForm()}};
q("stopAll").onclick=async()=>{await API("/stop");toast("Gestoppt")};
async function upload(files){for(const f of files){toast("Lade hoch: "+f.name);const r=await fetch("/api/soundalot/upload?name="+encodeURIComponent(f.name),{method:"POST",headers:{"Content-Type":"application/octet-stream"},body:f}).then(r=>r.json()).catch(e=>({ok:false,error:String(e)}));
 toast(r.ok?"Hinzugefügt: "+r.sound.name:(r.error||"Fehler"))}load()}
const drop=q("drop");q("addBtn").onclick=()=>q("file").click();drop.onclick=()=>q("file").click();q("file").onchange=e=>upload([...e.target.files]);
["dragenter","dragover"].forEach(t=>document.addEventListener(t,e=>{e.preventDefault();drop.classList.add("over")}));
["dragleave","drop"].forEach(t=>document.addEventListener(t,e=>{e.preventDefault();if(t==="drop"||e.target===drop)drop.classList.remove("over")}));
document.addEventListener("drop",e=>{if(e.dataTransfer&&e.dataTransfer.files.length)upload([...e.dataTransfer.files])});
load();setInterval(refresh,2000);
</script></body></html>'''


def create_plugin() -> SoundalotPlugin:
    return SoundalotPlugin()
