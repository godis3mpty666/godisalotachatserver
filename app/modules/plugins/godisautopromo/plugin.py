from __future__ import annotations

"""godisAutoPromo - macht aus einem Gameplay-Bild animierte Hochkant-Videos (TikTok + YouTube Shorts).

Version 0.2: Veroeffentlicht ueber Zernio (API v2), aber nur nach ausdruecklicher Freigabe jedes einzelnen Videos im Browser
und nur, wenn der Hauptschalter "posting_enabled" an ist (Standard: aus = Testmodus). 
Version 0.3: Automatik (Standard: aus) nach dem Livegang: Bild, Videos und auf Wunsch YouTube. TikTok geht dabei hoechstens
als Entwurf in die TikTok-App (dort sieht der Benutzer es an und postet selbst); oeffentlich nur mit Freigabe des einzelnen Videos.
Das Rendern uebernimmt renderer.py als eigener Prozess (niedrige Prioritaet, immer nur einer).
Schnittstellen (/godisautopromo, /api/godisautopromo/...) brauchen den Login; Overlay-Schluessel reichen nicht.
Ausnahme: /agent und /agent/image (PC-Helfer) pruefen hier den eigenen Helfer-Schluessel (nur als Hash gespeichert).
"""

import hashlib
import hmac
import importlib.util
import io
import json
import os
import random
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, ImageStat

from data.paths import data_dir
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin

_spec = importlib.util.spec_from_file_location("godisautopromo_library", Path(__file__).with_name("library.py"))
library = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(library)
_spec = importlib.util.spec_from_file_location("godisautopromo_push", Path(__file__).with_name("push.py"))
push = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(push)

PLUGIN_ID = "godisautopromo"
PLUGIN_VERSION = "1.3"
ZERNIO_API = "https://api.zernio.com/v2"
POST_BUSY = {"uploading", "sending", "processing"}
POST_DONE = {"published", "draft"}
ROOT = data_dir(PLUGIN_ID)
DIRS = {k: ROOT / k for k in ("images", "music", "clips", "renders", "work", "deleted")}
CONFIG_FILE = ROOT / "config.json"
OWN_LIST = ROOT / "library_streambeats.json"
RENDERER = Path(__file__).with_name("renderer.py")
PAGE = Path(__file__).with_name("page.html")
PHONE = {"phone": ("phone.html", "text/html; charset=utf-8"), "sw.js": ("phone_sw.js", "text/javascript; charset=utf-8"),
         "app.webmanifest": ("phone.webmanifest", "application/manifest+json; charset=utf-8")}
PUSH_KEY = ROOT / "vapid.pem"
MAX_PHONES = 5
AGENT = Path(__file__).with_name("pc_agent.pyw")
STARTER = Path(__file__).with_name("pc_start.cmd")  # Batch-Kopf, zugleich gueltiger Python-Text
AUTO_DEFAULT: dict[str, Any] = {"enabled": False, "delay": 10, "since": 0.0, "template": "", "palette": "", "music": {"all": "random"}, "duration": 12,
                                "tiktok": "wait", "tiktok_account_id": "", "tiktok_account": "",
                                "youtube": False, "privacy": "", "kids": None, "account_id": "", "account": "",
                                "facebook": "", "facebook_account_id": "", "instagram": False, "instagram_account_id": ""}
TEST_LINES = ["This video made itself. My own tool did it.", "Test video. My own tool made this. I just watched.", "My own tool made this. Please clap.",
              "My own tool is now smarter than me.", "My own tool made this while I got snacks.", "Only a test. My own tool is very proud of it."]
TEST_TEXT = "Test video: picture, animation, text and upload all done by my own self-built tool. What could go wrong?"
AUTO_NEW_STREAM = 1800  # erst nach 30 min offline zaehlt es als neuer Stream
AUTO_WINDOW = 2700  # so lange wird versucht, ein Bild zu bekommen
CAPTURE_WAIT = 25
AGENT_VERSION = "4"
AGENT_OK = {"3", "4"}  # 3 liefert Bilder, erkennt aber das Spiel am PC noch nicht
MAX_UPLOAD = 48 * 1024 * 1024
MIN_FREE = 2 * 1024 ** 3
TEMPLATES = {"kino": "Kino", "rahmen": "Rahmen", "glitch": "Glitch"}
PALETTES = {"neon": "Neon", "feuer": "Feuer", "gift": "Gift", "pink": "Pink"}
PLATFORMS = ("tiktok", "youtube", "instagram", "facebook")
NAMES = {"tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook"}
TARGETS_DEFAULT = {"tiktok": True, "youtube": True, "instagram": False, "facebook": False}
LISTS = ("tiktok", "youtube")  # Musiklisten; Instagram und Facebook nutzen die freie Liste von YouTube mit
AUDIO_EXT = {".mp3", ".wav", ".ogg", ".m4a"}
OPEN = {"queued", "rendering", "validating"}

PROFILE_DEFAULT: dict[str, Any] = {
    "id": "", "name": "", "aliases": "", "headlines": [], "hashtags": "", "focus": [0.5, 0.5], "template": "", "cta_youtube": "Live now - come hang out",
}
DEFAULT_PROFILES = [
    {"id": "fallback", "name": "Alle anderen Spiele", "headlines": ["One more round. Probably.", "This can only go well.", "What could go wrong?", "Skill issue incoming."], "hashtags": "#gaming #livestream"},
    {"id": "arcraiders", "name": "ARC Raiders", "aliases": "arc raiders", "hashtags": "#arcraiders #gaming", "headlines": ["Another raid. Another questionable decision.", "Will I extract this time?", "The loot was worth it. Maybe.", "I heard footsteps. I panicked."]},
    {"id": "trackmania", "name": "Trackmania", "aliases": "trackmania", "hashtags": "#trackmania #gaming", "headlines": ["One more try. I promise.", "So close. Again.", "The wall came out of nowhere.", "Full speed. Zero plan."]},
    {"id": "7dtd", "name": "7 Days to Die", "aliases": "7 days to die, 7dtd", "hashtags": "#7daystodie #gaming", "headlines": ["The horde is coming. I am not ready.", "My base will hold. Right?", "Day 7. Wish me luck.", "Who left the door open?"]},
]


def _num(value: Any, lo: float, hi: float, default: float) -> float:
    try:
        v = float(str(value).replace(",", "."))
        return max(lo, min(hi, v)) if v == v else default
    except (TypeError, ValueError):
        return default


def _text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _focus(value: Any, default: list[float]) -> list[float]:
    if isinstance(value, list) and len(value) == 2:
        return [round(_num(v, 0, 1, 0.5), 3) for v in value]
    return list(default)


def _probe(path: Path) -> dict[str, Any]:
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,pix_fmt",
                          "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
    return json.loads(res.stdout or "{}") if res.returncode == 0 else {}


class ZernioError(Exception):
    """retry=True: Ergebnis unbekannt oder voruebergehend, derselbe Aufruf darf mit gleichem Idempotency-Key wiederholt werden."""

    def __init__(self, message: str, retry: bool = False, wait: float = 0.0) -> None:
        super().__init__(message)
        self.retry, self.wait = retry, wait


def _zernio(key: str, method: str, path: str, body: dict[str, Any] | None = None, idem: str = "") -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": "godisalotachat"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if idem:
        headers["Idempotency-Key"] = idem
    req = urllib.request.Request(ZERNIO_API + path, method=method, headers=headers, data=None if body is None else json.dumps(body, sort_keys=True).encode("utf-8"))
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
            return data if isinstance(data, dict) else {}
    except urllib.error.HTTPError as exc:
        err: dict[str, Any] = {}
        try:
            err = json.loads(exc.read().decode("utf-8", "replace")).get("error") or {}
        except Exception:
            pass
        code = str(err.get("code") or "") if isinstance(err, dict) else ""
        text = str(err.get("message") or f"HTTP {exc.code}") if isinstance(err, dict) else f"HTTP {exc.code}"
        retry = exc.code in {429, 500, 502, 503, 504} or code == "idempotency_conflict"
        raise ZernioError(f"Zernio: {text}"[:300], retry, _num(exc.headers.get("Retry-After"), 0, 120, 0)) from None
    except (OSError, ValueError) as exc:
        raise ZernioError(f"Zernio nicht erreichbar ({type(exc).__name__})", True) from None


class _Upload(io.BytesIO):
    """Meldet beim Lesen, wie viel Prozent schon verschickt sind."""

    def __init__(self, data: bytes, report: Any) -> None:
        super().__init__(data)
        self._size, self._report = max(1, len(data)), report

    def read(self, size: int = -1) -> bytes:
        chunk = super().read(size)
        self._report(self.tell() * 100 // self._size)
        return chunk


class AutoPromoPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"godisAutoPromo ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Animierte Hochkant-Videos aus Gameplay-Bildern (Testmodus)"

    def __init__(self) -> None:
        self._notice: dict[str, Any] = {}
        self._host: PluginHost | None = None
        self._lock = threading.RLock()
        self._wake = threading.Condition(self._lock)
        self._db: dict[str, Any] = {"profiles": [], "images": [], "music": [], "picks": {"tiktok": [], "youtube": []}, "targets": dict(TARGETS_DEFAULT), "jobs": [], "agent_key": "", "posting_enabled": False, "auto": dict(AUTO_DEFAULT), "auto_run": {}, "test_run": {}, "meld_dir": "", "push": []}
        self._agent_version = ""
        self._pc: dict[str, Any] = {"app": "", "games": []}  # laut PC-Helfer, nur im Speicher
        self._poll_no = 0
        self._rows: dict[str, dict[str, dict[str, Any]]] = {p: {} for p in LISTS}
        self._rows_at = dict.fromkeys(LISTS, 0.0)
        self._accounts: tuple[float, dict[str, Any]] = (0.0, {})
        self._lib_lock = threading.Lock()
        self._bad_clips: set[str] = set()
        self._agent_seen = 0.0
        self._capture: dict[str, Any] = {}
        self._running = False
        self._proc: subprocess.Popen | None = None
        self._sent: dict[str, int] = {}  # Upload-Fortschritt in Prozent, nur im Speicher
        self._active = ""

    # ------------------------------------------------------------------ lifecycle
    def default_settings(self) -> dict[str, Any]:
        return {"enabled": True}

    def settings_schema(self) -> list[dict[str, Any]]:
        return [{"key": "enabled", "label": "Plugin aktiv", "label_en": "Plugin enabled", "type": "bool"}]

    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self._host = host
        for d in DIRS.values():
            d.mkdir(parents=True, exist_ok=True)
        self._load()
        self._running = str((settings or {}).get("enabled", True)).lower() not in {"false", "0", "off"}
        if not self._running:
            return self._status("stopped", "Deaktiviert")
        threading.Thread(target=self._worker, daemon=True, name="autopromo-render").start()
        threading.Thread(target=self._stock_loop, daemon=True, name="autopromo-music").start()
        threading.Thread(target=self._auto_loop, daemon=True, name="autopromo-auto").start()
        for j in self._db["jobs"]:
            if (j.get("post") or {}).get("state") in {"sending", "processing"}:  # gleicher Idempotency-Key, daher kein Doppelpost
                threading.Thread(target=self._publish_worker, args=(j,), daemon=True, name="autopromo-post").start()
        self._ready()

    def stop(self, *args: Any, **kwargs: Any) -> None:
        with self._wake:
            self._running = False
            if self._proc is not None:
                self._proc.terminate()
            self._wake.notify_all()

    def _status(self, state: str, message: str) -> None:
        if self._host is not None:
            try:
                self._host.set_status(PLUGIN_ID, PluginStatus(state, message))
            except Exception:
                pass

    def _ready(self) -> None:
        self._status("running", "Bereit · Posten nur nach Freigabe" if self._db["posting_enabled"] else "Bereit · Testmodus (postet nichts)")

    def _log(self, message: str) -> None:
        if self._host is not None:
            try:
                self._host.log(PLUGIN_ID, message)
            except Exception:
                pass

    # ------------------------------------------------------------------ storage
    def _load(self) -> None:
        raw: dict[str, Any] = {}
        if CONFIG_FILE.exists():
            # Unlesbare Datei: Start bricht mit Fehler ab, statt sie mit Standardwerten zu ueberschreiben.
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        with self._lock:
            profiles = raw.get("profiles") or DEFAULT_PROFILES
            self._db = {"profiles": [{**PROFILE_DEFAULT, **p} for p in profiles], "images": raw.get("images") or [],
                        "music": raw.get("music") or [], "picks": {p: list((raw.get("picks") or {}).get(p) or []) for p in LISTS}, "targets": {**TARGETS_DEFAULT, **(raw.get("targets") or {})}, "jobs": raw.get("jobs") or [], "agent_key": str(raw.get("agent_key") or ""),
                        "posting_enabled": raw.get("posting_enabled") is True,
                        "auto": {**AUTO_DEFAULT, **(raw.get("auto") or {})}, "auto_run": raw.get("auto_run") or {}, "test_run": raw.get("test_run") or {}, "meld_dir": str(raw.get("meld_dir") or ""), "push": [str(x) for x in raw.get("push") or []]}
            music = self._db["auto"]["music"]
            if "all" not in music:  # frueher getrennt fuer TikTok und YouTube
                self._db["auto"]["music"] = {"all": str(music.get("youtube") or "")}
            for j in self._db["jobs"]:
                if j["status"] in OPEN:  # Neustart mitten im Rendern: noch einmal von vorn
                    j.update(status="queued", progress=0)
                if (j.get("post") or {}).get("state") == "uploading":  # noch nichts abgeschickt
                    j["post"].update(state="failed", error="Server wurde neu gestartet, bitte noch einmal freigeben")

    def _save(self) -> None:
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._db, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(CONFIG_FILE)

    def _get(self, kind: str, ident: str) -> dict[str, Any]:
        item = next((x for x in self._db[kind] if x["id"] == ident), None)
        if item is None:
            raise ValueError("Eintrag nicht gefunden")
        return item

    def file_path(self, kind: str, ident: str) -> tuple[Path, str, str] | None:
        """(Pfad, MIME, Downloadname) fuer Bild/Musik/Video."""
        if kind == "clip":
            try:
                return (self.clip(ident), "audio/mpeg", f"{ident}.mp3") if re.fullmatch(r"(?:inc|sb)[0-9a-f]{12}", ident) else None
            except (ValueError, OSError, subprocess.SubprocessError):
                return None
        with self._lock:
            try:
                if kind == "image":
                    return DIRS["images"] / self._get("images", ident)["file"], "image/jpeg", "bild.jpg"
                if kind == "music":
                    m = self._get("music", ident)
                    mime = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".m4a": "audio/mp4"}
                    return DIRS["music"] / m["file"], mime[Path(m["file"]).suffix], m["file"]
                if kind == "video":
                    j = self._get("jobs", ident)
                    if j["status"] != "ready":
                        return None
                    game = re.sub(r"[^A-Za-z0-9]+", "-", j["game"]).strip("-") or "promo"
                    return DIRS["renders"] / j["file"], "video/mp4", f"{game}-{j['platform']}-{ident}.mp4"
            except ValueError:
                pass
        return None

    # ------------------------------------------------------------------ uploads
    def add_image(self, raw: bytes, source: str = "upload") -> dict[str, Any]:
        if not raw or len(raw) > MAX_UPLOAD:
            raise ValueError("Bild leer oder größer als 48 MB")
        try:
            img = Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"])
            if img.width * img.height > 40_000_000:
                raise ValueError("Bild hat zu viele Pixel")
            img = ImageOps.exif_transpose(img).convert("RGB")
        except ValueError:
            raise
        except Exception:
            raise ValueError("Nur PNG, JPG oder WEBP") from None
        if min(img.size) < 480:
            raise ValueError(f"Bild zu klein ({img.width}×{img.height}), mindestens 480 Pixel pro Seite")
        stat = ImageStat.Stat(img.resize((64, 64)).convert("L"))
        if stat.mean[0] < 8 or stat.stddev[0] < 3:
            raise ValueError("Das Bild ist schwarz oder einfarbig")
        img.thumbnail((2560, 2560), Image.LANCZOS)
        ident = secrets.token_hex(4)
        img.save(DIRS["images"] / f"{ident}.jpg", quality=95, subsampling=0)  # neu kodiert, ohne Metadaten
        item = {"id": ident, "file": f"{ident}.jpg", "w": img.width, "h": img.height, "at": time.time(), "source": source}
        with self._lock:
            self._db["images"].insert(0, item)
            self._save()
        return {"image": item}

    def add_music(self, filename: str, raw: bytes) -> dict[str, Any]:
        ext = Path(filename or "").suffix.lower()
        if ext not in AUDIO_EXT:
            raise ValueError("Nur MP3, WAV, OGG oder M4A")
        if not raw or len(raw) > MAX_UPLOAD:
            raise ValueError("Datei leer oder größer als 48 MB")
        ident = secrets.token_hex(4)
        path = DIRS["music"] / f"{ident}{ext}"
        path.write_bytes(raw)
        info = _probe(path)
        length = _num((info.get("format") or {}).get("duration"), 0, 86400, 0)
        if length < 3 or not any(s.get("codec_type") == "audio" for s in info.get("streams") or []):
            path.unlink()
            raise ValueError("Keine gültige Musikdatei (mindestens 3 Sekunden)")
        item = {"id": ident, "file": path.name, "title": _text(Path(filename).stem, 80), "length": round(length, 1), "license": "",
                "attribution": "", "platforms": [], "start": 0.0, "volume": 0.8}
        with self._lock:
            self._db["music"].append(item)
            self._save()
        return {"music": item}

    def upload(self, kind: str, filename: str, raw: bytes) -> dict[str, Any]:
        if not self._running:
            raise ValueError("godisAutoPromo ist deaktiviert")
        if kind == "image":
            return self.add_image(raw)
        if kind == "music":
            return self.add_music(filename, raw)
        if kind == "music-youtube":  # Knopf "Titel aus der YouTube Audio-Mediathek"
            item = self.add_music(filename, raw)["music"]
            with self._lock:
                item.update(license="YouTube Audio-Mediathek", platforms=["youtube"])
                self._save()
            return {"music": item}
        if kind == "music-streambeats":
            return self.add_streambeats(filename, raw)
        raise ValueError("Unbekannter Upload")

    def add_streambeats(self, filename: str, raw: bytes) -> dict[str, Any]:
        """Titel in die gemeinsame Musikliste aufnehmen und gleich anhaken; gespeichert wird nur der Ausschnitt."""
        ext = Path(filename or "").suffix.lower()
        if ext not in AUDIO_EXT | {".flac"}:
            raise ValueError("Nur MP3, WAV, FLAC, OGG oder M4A")
        if not raw or len(raw) > MAX_UPLOAD:
            raise ValueError("Datei leer oder größer als 48 MB")
        tmp = DIRS["work"] / f"import-{secrets.token_hex(4)}{ext}"
        try:
            tmp.write_bytes(raw)
            row = library.streambeats(tmp, filename, DIRS["clips"])
        finally:
            tmp.unlink(missing_ok=True)
        with self._lib_lock:
            rows = [row] + [x for x in self._own_rows() if x["id"] != row["id"]]
            part = OWN_LIST.with_suffix(".tmp")
            part.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            part.replace(OWN_LIST)
            if self._rows["youtube"]:
                self._rows["youtube"] = {row["id"]: row, **{k: v for k, v in self._rows["youtube"].items() if k != row["id"]}}
        with self._lock:
            if row["id"] not in self._db["picks"]["youtube"]:
                self._db["picks"]["youtube"].append(row["id"])
                self._save()
        return {"title": row["title"]}

    def _own_rows(self) -> list[dict[str, Any]]:
        return json.loads(OWN_LIST.read_text(encoding="utf-8")) if OWN_LIST.exists() else []

    # ------------------------------------------------------------------ pc helper
    def agent_download(self) -> bytes:
        """Helfer mit frischem Schluessel; der vorige wird damit ungueltig."""
        from core.server.config import load_config
        key = secrets.token_urlsafe(32)
        with self._wake:
            self._db["agent_key"] = hashlib.sha256(key.encode()).hexdigest()
            self._agent_seen = 0.0
            self._save()
            self._wake.notify_all()
        source = STARTER.read_text(encoding="utf-8") + AGENT.read_text(encoding="utf-8")
        return source.replace("\r\n", "\n").replace("\n", "\r\n").replace("@@SERVER@@", load_config().public_base).replace("@@KEY@@", key).encode("utf-8")

    def agent_auth(self, key: str) -> bool:
        want = self._db.get("agent_key") or ""
        return bool(want) and hmac.compare_digest(want, hashlib.sha256(str(key or "").encode()).hexdigest())

    def agent_online(self) -> bool:
        busy = self._capture.get("state") == "taken"
        return time.time() - self._agent_seen < (CAPTURE_WAIT + 60 if busy else 40)

    def _capture_view(self) -> dict[str, Any]:
        c = self._capture
        if c.get("state") in {"waiting", "taken"} and time.time() - c["at"] > CAPTURE_WAIT + 60:
            c.update(state="failed", error="Keine Antwort vom PC-Helfer")
        return {k: c.get(k, "") for k in ("id", "state", "error", "image_id")}

    def _meld(self) -> Any:
        return self._host.state.plugin_instances.get("meld_control")

    def _meld_screenshot(self, cap: dict[str, Any]) -> None:
        """Meld speichert das Hochkant-Bild auf dem PC, der Helfer wartet dort schon darauf."""
        time.sleep(1.5)
        try:
            ok, detail = self._meld().send_command("meld.screenshot.vertical", timeout=5.0)
        except Exception as exc:
            ok, detail = False, type(exc).__name__
        with self._lock:
            if not ok and cap["state"] == "taken":
                cap.update(state="failed", error="Meld hat kein Bild gemacht")
                self._log(f"Meld-Bild: {detail}")

    def save_meld_dir(self, b: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._db["meld_dir"] = _text(b.get("dir"), 300)
            self._save()
        return {}

    def request_capture(self, b: dict[str, Any]) -> dict[str, Any]:
        with self._wake:
            if not self._running:
                raise ValueError("godisAutoPromo ist deaktiviert")
            if not self.agent_online():
                raise ValueError("Der PC-Helfer ist nicht verbunden")
            if self._capture_view()["state"] in {"waiting", "taken"}:
                raise ValueError("Es läuft schon eine Aufnahme")
            if self._agent_version not in AGENT_OK:
                raise ValueError("Der PC-Helfer ist veraltet, bitte unten neu herunterladen und starten")
            meld = self._meld()
            if meld is None or not meld.is_connected():
                raise ValueError("Meld ist nicht verbunden")
            self._capture = {"id": secrets.token_hex(8), "state": "waiting", "at": time.time(), "error": "", "image_id": ""}
            self._wake.notify_all()
            return {"capture": self._capture_view()}

    def agent_poll(self, key: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        with self._wake:
            if not self.agent_auth(key):
                return 403, {"ok": False, "error": "Schluessel ungueltig"}
            if not self.agent_online():
                self._log("PC-Helfer verbunden")
            self._agent_seen = time.time()
            self._agent_version = _text(body.get("version"), 10)
            pc = body.get("pc") if isinstance(body.get("pc"), dict) else {}
            games = [g for g in (pc.get("games") if isinstance(pc.get("games"), list) else []) if isinstance(g, dict) and _text(g.get("name"), 80)][:5]
            self._pc = {"app": _text(pc.get("app"), 60), "games": [{"id": _text(g.get("id"), 80), "name": re.sub(r"\s*[™®©]", "", _text(g["name"], 80)), "front": g.get("front") is True} for g in games]}
            msg = _text(body.get("message"), 200)
            if msg and self._capture.get("state") == "taken":
                self._capture.update(state="failed", error=msg)
            self._poll_no += 1  # nur die neueste Anfrage zaehlt; abgerissene alte duerfen keinen Auftrag wegnehmen
            mine = self._poll_no
            self._wake.notify_all()
            end = time.time() + 20
            while mine == self._poll_no and self._running and self._capture.get("state") != "waiting" and time.time() < end:
                self._wake.wait(max(0.05, end - time.time()))
            if not self.agent_auth(key):
                return 403, {"ok": False, "error": "Schluessel ungueltig"}
            if mine != self._poll_no:
                return 200, {"ok": True}
            self._agent_seen = time.time()
            if self._capture.get("state") == "waiting":
                self._capture["state"] = "taken"
                threading.Thread(target=self._meld_screenshot, args=(self._capture,), daemon=True, name="autopromo-meld").start()
                return 200, {"ok": True, "task": {"id": self._capture["id"], "dir": self._db["meld_dir"], "wait": CAPTURE_WAIT}}
            return 200, {"ok": True}

    def agent_image(self, key: str, task: str, raw: bytes) -> tuple[int, dict[str, Any]]:
        with self._lock:
            if not self.agent_auth(key):
                return 403, {"ok": False, "error": "Schluessel ungueltig"}
            c = self._capture
            if not task or c.get("id") != task or c.get("state") != "taken":
                return 200, {"ok": False, "error": "Aufnahme wurde nicht angefordert"}
            c["state"] = "processing"  # jede Anforderung nimmt genau ein Bild an
        self._agent_seen = time.time()
        try:
            item = self.add_image(raw, "meld")["image"]
        except ValueError as exc:
            c.update(state="failed", error=str(exc))
            return 200, {"ok": False, "error": str(exc)}
        c.update(state="done", image_id=item["id"])
        return 200, {"ok": True}

    # ------------------------------------------------------------------ editing
    def save_music(self, ident: str, b: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            m = self._get("music", ident)
            license_ = _text(b.get("license"), 200)
            platforms = [p for p in PLATFORMS if p in (b.get("platforms") or [])]
            if platforms and not license_:
                raise ValueError("Bitte zuerst Quelle/Lizenz eintragen, dann freigeben")
            m.update(title=_text(b.get("title"), 80) or m["title"], license=license_, attribution=_text(b.get("attribution"), 500),
                     platforms=platforms, start=round(_num(b.get("start"), 0, max(0, m["length"] - 3), 0), 1),
                     volume=round(_num(b.get("volume"), 0, 1, 0.8), 2))
            self._save()
            return {"music": m}

    def save_profile(self, b: dict[str, Any]) -> dict[str, Any]:
        name = _text(b.get("name"), 60)
        lines = b.get("headlines")
        lines = [_text(x, 90) for x in (lines if isinstance(lines, list) else str(lines or "").splitlines())]
        lines = [x for x in lines if x][:60]
        if not name or not lines:
            raise ValueError("Name und mindestens ein Text sind nötig")
        with self._lock:
            ident = str(b.get("id") or "")
            if ident:
                p = self._get("profiles", ident)
            else:
                p = {**PROFILE_DEFAULT, "id": secrets.token_hex(4)}
                self._db["profiles"].append(p)
            p.update(name=name, aliases=_text(b.get("aliases"), 300), headlines=lines, hashtags=_text(b.get("hashtags"), 200),
                     cta_youtube=_text(b.get("cta_youtube"), 50), template=b.get("template") if b.get("template") in TEMPLATES else "",
                     focus=_focus(b.get("focus"), p["focus"]))
            self._save()
            return {"profile": p}

    def delete(self, kind: str, ident: str) -> dict[str, Any]:
        with self._lock:
            if kind == "profiles" and ident == "fallback":
                raise ValueError("Das Ersatzprofil wird immer gebraucht")
            item = self._get(kind, ident)
            ref = {"images": "image_id", "music": "music_id"}.get(kind)
            if ref and any(j.get(ref) == ident and j["status"] in OPEN for j in self._db["jobs"]):
                raise ValueError("Wird gerade für ein Video benutzt")
            if kind == "jobs" and item["status"] in OPEN:
                raise ValueError("Bitte zuerst abbrechen")
            if kind == "jobs" and (item.get("post") or {}).get("state") in POST_BUSY:
                raise ValueError("Wird gerade veröffentlicht")
            self._db[kind].remove(item)
            folder = {"images": "images", "music": "music", "jobs": "renders"}.get(kind)
            if folder and item.get("file") and (DIRS[folder] / item["file"]).exists():
                (DIRS[folder] / item["file"]).replace(DIRS["deleted"] / item["file"])  # nicht endgueltig loeschen
            self._save()
        return {}

    # ------------------------------------------------------------------ game + texts
    def twitch_game(self) -> str:
        try:
            tw = self._host.state.plugin_instances.get("twpointalot")  # kennt die aktuelle Twitch-Kategorie
            return str((getattr(tw, "_game", None) or {}).get("name") or "")
        except Exception:
            return ""

    def _pc_view(self) -> dict[str, str]:
        """Laufendes Spiel laut PC-Helfer: Vordergrund zuerst, sonst eins mit eigenem Profil, sonst das erste."""
        if not self.agent_online():
            return {"app": "", "game": "", "id": ""}
        games = self._pc["games"]
        hit = next((g for g in games if g["front"]), None) or next((g for g in games if self.match_profile(g["name"]) != "fallback"), None) or (games[0] if games else None)
        if hit is None and self.match_profile(self._pc["app"]) != "fallback":  # Spiel ausserhalb der bekannten Ordner: Programmname steht im Profil
            hit = {"id": "", "name": self._get("profiles", self.match_profile(self._pc["app"]))["name"]}
        return {"app": self._pc["app"], "game": hit["name"] if hit else "", "id": hit["id"] if hit else ""}

    def current_game(self) -> str:
        return self._pc_view()["game"] or self.twitch_game()

    def match_profile(self, game: str) -> str:
        def flat(x: str) -> str:
            return re.sub(r"[\W_]+", "", x.lower())
        g = flat(game)
        for p in self._db["profiles"]:
            if g and g in [flat(a) for a in (p["name"] + "," + p["aliases"]).split(",")]:
                return p["id"]
        return "fallback"

    def library(self, platform: str) -> dict[str, dict[str, Any]]:
        """Titelliste der Plattform; wird einmal am Tag (YouTube: pro Woche) aufgefrischt."""
        with self._lib_lock:
            age = 86400 if platform == "tiktok" else 7 * 86400
            if not self._rows[platform] or time.time() - self._rows_at[platform] > 3600:
                def tiktok() -> list[dict[str, Any]]:
                    key = self._zernio_key()
                    acc = self._account(key, "tiktok")["id"]
                    return library.tiktok(lambda c: [t for t in _zernio(key, "GET", f"/accounts/{acc}/sounds?countryCode={c}").get("data") or [] if isinstance(t, dict)])
                try:
                    rows = library.cached(ROOT / f"library_{platform}{'_clips' if platform == 'youtube' else ''}.json", age, tiktok if platform == "tiktok" else library.youtube, set(self._db["picks"][platform]))
                except (ZernioError, OSError, ValueError) as exc:
                    rows = []
                    if platform == "youtube" and self._own_rows():
                        self._log(f"Kevin-MacLeod-Liste nicht erreichbar: {exc}")
                    else:
                        raise ValueError(f"Musikliste nicht erreichbar: {exc}") from None
                if platform == "youtube":
                    rows = [*self._own_rows(), *(x for x in rows if not x["id"].startswith("sb"))]
                self._rows[platform], self._rows_at[platform] = {r["id"]: r for r in rows}, time.time()
            return self._rows[platform]

    def pick(self, b: dict[str, Any]) -> dict[str, Any]:
        platform, ids = str(b.get("platform") or ""), b.get("ids")
        if platform not in LISTS or not isinstance(ids, list):
            raise ValueError("Ungültige Auswahl")
        known, ids = self.library(platform), {str(i) for i in ids}
        with self._lock:
            now = [i for i in self._db["picks"][platform] if i not in ids]
            self._db["picks"][platform] = now + sorted(i for i in ids if i in known) if b.get("on") is True else now
            self._save()
        return {}

    def clip(self, ident: str) -> Path:
        """Musikausschnitt fuer Hoerprobe und Video; fehlt er noch, wird er sofort geholt."""
        path = DIRS["clips"] / f"{ident}.mp3"
        if not path.exists():
            row = self.library("youtube").get(ident)
            if row is None:
                raise ValueError("Titel nicht gefunden")
            library.clip(row, path)
        return path

    def _stock(self) -> bool:
        """Legt die naechsten drei fehlenden Ausschnitte an (angehakte zuerst, dann die gaengigen Richtungen). False = alles da."""
        rows = self.library("youtube")
        missing = [i for i in dict.fromkeys([*self._db["picks"]["youtube"], *sorted(rows, key=lambda i: not {"electronic", "hiphop", "rock", "pop"} & set(rows[i]["groups"]))]) if i in rows and i not in self._bad_clips and not (DIRS["clips"] / f"{i}.mp3").exists()]
        if not missing:
            return False

        def one(ident: str) -> None:
            try:
                self.clip(ident)
            except (ValueError, subprocess.SubprocessError):
                self._bad_clips.add(ident)
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(one, missing[:3]))
        return True

    def _stock_loop(self) -> None:
        pause = 5.0
        while self._running:
            time.sleep(pause)
            try:
                pause = 60.0 if self._is_live() or self._pc_view()["game"] else 5.0 if self._stock() else 600.0  # beim Streamen und Spielen keine Bandbreite verbrauchen
            except Exception as exc:
                self._log(f"Musikvorrat: {exc}, neuer Versuch in 5 min")
                pause = 300.0

    def _pick_music(self, platform: str, wish: str, rng: random.Random, avoid: set[str] | None = None, common: bool = False) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
        """(eigene Datei, TikTok-Sound, YouTube-Titel): Dateien werden ins Video gerendert, den Sound legt TikTok beim Posten darunter."""
        free, avoid, src = self._rows["youtube"], avoid or set(), "tiktok" if platform == "tiktok" and not common else "youtube"
        if platform == "tiktok" and not common and (wish == "free" or wish in free):  # freie Musik (CC BY) fest ins TikTok-Video, geht auch bei Entwuerfen
            pool = [free[wish]] if wish in free else [free[i] for i in self._db["picks"]["youtube"] if i in free]
            pool = [t for t in pool if t["id"] not in avoid] or pool
            return None, None, dict(rng.choice(pool)) if pool else None
        files = [m for m in self._db["music"] if platform in m["platforms"]]
        rows = self._rows[src]
        listed = [rows[i] for i in self._db["picks"][src] if i in rows]
        pool = files + listed if wish == "random" else [m for m in files + listed if m["id"] == wish]
        if not pool and wish and (common or platform in {"instagram", "facebook"}):  # eigene Datei ist fuer diese Plattform nicht freigegeben: dann ein anderer erlaubter Titel
            pool, wish = files + listed, "random"
        if not pool:
            return None, None, None
        if wish == "random" and src == "youtube":  # schon geladene Titel zuerst, falls die Quelle gerade klemmt
            pool = [m for m in pool if m in files or (DIRS["clips"] / f"{m['id']}.mp3").exists()] or pool
            pool = [m for m in pool if m["id"] not in avoid] or pool  # beide Videos moeglichst mit verschiedenen Titeln
        hit = rng.choice(pool)
        if hit in files:
            return hit, None, None
        return (None, dict(hit), None) if src == "tiktok" else (None, None, dict(hit))

    def generate(self, b: dict[str, Any]) -> dict[str, Any]:
        if not self._running:
            raise ValueError("godisAutoPromo ist deaktiviert")
        targets = [p for p in PLATFORMS if self._db["targets"][p]]
        if not targets:
            raise ValueError("Bitte oben mindestens eine Plattform anhaken")
        st = os.statvfs(ROOT)
        if st.f_bavail * st.f_frsize < MIN_FREE:
            raise ValueError("Zu wenig Speicherplatz auf dem Server")
        wish = b.get("music") if isinstance(b.get("music"), dict) else {}
        common = "all" in wish  # eine Auswahl fuer alle Plattformen, Musik immer fest im Video
        if common:
            wish = dict.fromkeys(PLATFORMS, wish["all"])
        wish = {**wish, "instagram": wish.get("youtube"), "facebook": wish.get("youtube")}
        for p in LISTS:
            if any(wish.values()) and self._db["picks"][p]:
                try:
                    self.library(p)
                except ValueError as exc:
                    self._log(str(exc))
        with self._lock:
            image = self._get("images", str(b.get("image_id") or ""))
            game = self.current_game()
            prof = self._get("profiles", str(b.get("profile_id") or "") or self.match_profile(game))
            if sum(j["status"] in OPEN for j in self._db["jobs"]) >= 10:
                raise ValueError("Es warten schon 10 Videos")
            duration = int(_num(b.get("duration"), 5, 30, 12))
            own = _text(b.get("headline"), 90)
            test = b.get("test") is True
            title_game = prof["name"] if prof["id"] != "fallback" else game
            recent = [(j["headline"], j["template"], j["palette"]) for j in self._db["jobs"][:24]]
            used_now: set[str] = set()
            batch, made = secrets.token_hex(4), []
            taken = {str(wish.get("youtube") or "")}
            for platform in targets:
                seed = secrets.randbelow(2 ** 31)
                rng = random.Random(seed)
                tpls = [b["template"]] if b.get("template") in TEMPLATES else [prof["template"]] if prof["template"] in TEMPLATES else list(TEMPLATES)
                pals = [b["palette"]] if b.get("palette") in PALETTES else list(PALETTES)
                heads = [h for h in TEST_LINES if h not in used_now] if test else [own] if own else ([h for h in prof["headlines"] if h not in used_now] or prof["headlines"])
                combos = [(h, t, p) for h in heads for t in tpls for p in pals]
                fresh_heads = {h for h in heads if h not in [r[0] for r in recent[:6]]}
                pool = [c for c in combos if c not in recent and c[0] in fresh_heads] or [c for c in combos if c not in recent] or combos
                head, tpl, pal = rng.choice(pool)
                used_now.add(head)
                use_music, sound, track = self._pick_music(platform, str(wish.get(platform) or ""), rng, taken, common)
                note = ""
                if common and wish[platform] and not (use_music or track):
                    note = "Ohne Musik: Bitte unter Musik ein paar Titel anhaken"
                if not common and platform == "tiktok" and b.get("draft") is True and wish.get(platform) and not (use_music or track):  # Entwuerfe uebernehmen keine Titel aus der TikTok-Bibliothek
                    use_music, sound, track = self._pick_music(platform, "free", rng, taken)
                    note = "" if track else "Ohne Musik: Für TikTok-Entwürfe bitte links bei YouTube freie Titel anhaken"
                taken.add((use_music or track or {}).get("id", ""))
                credit = (use_music or track or {}).get("attribution", "")
                tags = re.sub(r"#\s+(?=\w)", "#", prof["hashtags"])  # "# english" ist sonst kein Hashtag
                if platform == "instagram":  # Instagram laesst nur wenige Hashtags zu
                    tags = re.match(r"(?:[^#]*#[^#]*){0,5}", tags).group(0).strip()
                job = {"id": secrets.token_hex(4), "batch": batch, "platform": platform, "status": "queued", "progress": 0, "error": "",
                       "at": time.time(), "game": title_game, "profile_id": prof["id"], "image_id": image["id"],
                       "music_id": use_music["id"] if use_music else "", "sound": sound, "track": track, "template": tpl, "palette": pal, "seed": seed, "headline": head,
                       "duration": duration, "focus": _focus(b.get("focus"), prof["focus"]), "file": "",
                       # TikTok: bewusst keine Werbe-Einblendung im Bild (Content-Sharing-Richtlinien)
                       "cta": prof["cta_youtube"] if platform != "tiktok" and not test else "",
                       "note": note}
                if platform == "youtube":
                    job["title"] = (f"{head} | {title_game}" if title_game and len(head) + len(title_game) < 97 else head)[:100]
                    job["text"] = "\n\n".join(x for x in (head, TEST_TEXT if test else "", tags, credit) if x)[:5000]
                else:
                    job["title"] = head if platform == "facebook" else ""
                    job["text"] = "\n".join(x for x in (f"{head} {tags}".strip(), TEST_TEXT if test else "", credit) if x)
                made.append(job)
            self._db["jobs"][:0] = made
            self._save()
            self._wake.notify_all()
        return {"jobs": made}

    def cancel(self, ident: str) -> dict[str, Any]:
        with self._lock:
            j = self._get("jobs", ident)
            if j["status"] in OPEN:
                j.update(status="canceled", progress=0)
                if self._active == ident and self._proc is not None:
                    self._proc.terminate()
                self._save()
        return {}

    # ------------------------------------------------------------------ render worker
    def _worker(self) -> None:
        while True:
            with self._wake:
                job = None
                while self._running:
                    job = next((j for j in reversed(self._db["jobs"]) if j["status"] == "queued"), None)
                    if job:
                        break
                    self._wake.wait(30)
                if not self._running:
                    return
                job.update(status="rendering", progress=0)
                self._active = job["id"]
            self._status("running", f"Rendert {job['platform']} …")
            t0 = time.time()
            try:
                self._render(job)
                self._log(f"Video fertig: {job['game']} {job['platform']} ({time.time() - t0:.0f} s)")
            except Exception as exc:
                with self._lock:
                    if self._running and job["status"] != "canceled":
                        job.update(status="failed", error=str(exc)[:300])
                        self._log(f"Rendern fehlgeschlagen: {exc}")
            finally:
                with self._lock:
                    self._active, self._proc = "", None
                    if self._running:
                        self._save()
                        self._ready()

    def _render(self, job: dict[str, Any]) -> None:
        tmp, scene_file = DIRS["work"] / f"{job['id']}.mp4", DIRS["work"] / f"{job['id']}.json"
        err_file = DIRS["work"] / f"{job['id']}.log"
        track, track_file = job.get("track"), None
        if track:
            job["step"] = "music"
            try:
                track_file = self.clip(track["id"])
            except (OSError, ValueError, subprocess.SubprocessError) as exc:  # lieber ein stummes Video als keins
                self._log(f"Musik nicht geladen: {exc}")
                with self._lock:
                    job.update(track=None, note="Musik konnte nicht geladen werden, das Video ist stumm", text=job["text"].replace(track["attribution"], "").strip())
                track_file = None
        job["step"] = ""
        with self._lock:
            scene = {k: job[k] for k in ("platform", "template", "palette", "seed", "headline", "game", "cta", "duration", "focus")}
            scene.update(image=str(DIRS["images"] / self._get("images", job["image_id"])["file"]), out=str(tmp))
            if job["music_id"]:
                m = self._get("music", job["music_id"])
                scene["music"] = {"path": str(DIRS["music"] / m["file"]), "start": m["start"], "volume": m["volume"]}
        if track_file:
            scene["music"] = {"path": str(track_file), "start": 0, "volume": 0.8}
            if job["platform"] == "tiktok" and track["attribution"]:
                scene["credit"] = f'Music: "{track["title"]}" by Kevin MacLeod (incompetech.com), CC BY 4.0'
        scene_file.write_text(json.dumps(scene, ensure_ascii=False), encoding="utf-8")
        try:
            with err_file.open("w+", encoding="utf-8", errors="replace") as err:
                with self._lock:
                    if job["status"] == "canceled" or not self._running:
                        return
                    self._proc = proc = subprocess.Popen(["nice", "-n", "12", sys.executable, str(RENDERER), str(scene_file)],
                                                         stdout=subprocess.PIPE, stderr=err, text=True)
                killer = threading.Timer(600, proc.kill)
                killer.start()
                try:
                    for line in proc.stdout:
                        if line.startswith("P "):
                            job["progress"] = int(line[2:])
                    code = proc.wait()
                finally:
                    killer.cancel()
                if code != 0:
                    err.seek(0)
                    raise RuntimeError((err.read().strip().splitlines() or ["Renderer abgebrochen"])[-1])
            with self._lock:
                if job["status"] == "canceled":
                    return
                job["status"] = "validating"
            info = _probe(tmp)
            v = next((s for s in info.get("streams") or [] if s.get("codec_type") == "video"), {})
            a = any(s.get("codec_name") == "aac" for s in info.get("streams") or [])
            length = _num((info.get("format") or {}).get("duration"), 0, 999, 0)
            if (v.get("codec_name"), v.get("width"), v.get("height"), v.get("pix_fmt")) != ("h264", 1080, 1920, "yuv420p") or not a \
                    or abs(length - job["duration"]) > 0.3:
                raise RuntimeError("Fertiges Video hat die Prüfung nicht bestanden")
            with self._lock:
                if job["status"] == "canceled":
                    return
                tmp.replace(DIRS["renders"] / f"{job['id']}.mp4")
                job.update(status="ready", progress=100, file=f"{job['id']}.mp4", size=(DIRS["renders"] / f"{job['id']}.mp4").stat().st_size)
        finally:
            for f in (tmp, scene_file, err_file):
                f.unlink(missing_ok=True)

    # ------------------------------------------------------------------ publishing (nur nach Freigabe)
    def set_posting(self, b: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._db["posting_enabled"] = b.get("enabled") is True
            self._save()
        self._ready()
        self._log("Posten erlaubt" if self._db["posting_enabled"] else "Posten gesperrt (Testmodus)")
        return {}

    def _zernio_key(self) -> str:
        cfg = (self._host.state.settings().get("platforms") or {}).get("zernio") or {}
        if not cfg.get("enabled") or cfg.get("main_disconnected_at") or not str(cfg.get("api_key") or "").strip():
            raise ValueError("Zernio ist nicht verbunden (unter Plattformen einrichten)")
        return str(cfg["api_key"]).strip()

    def _account(self, key: str, platform: str) -> dict[str, Any]:
        """Genau ein Konto je Plattform, sonst lieber gar nicht posten."""
        rows = [a for a in (_zernio(key, "GET", "/accounts?limit=100").get("data") or []) if isinstance(a, dict) and a.get("platform") == platform]
        label = NAMES[platform]
        if len(rows) != 1:
            raise ValueError(f"Bei Zernio ist kein {label}-Konto verbunden" if not rows else f"Bei Zernio sind mehrere {label}-Konten verbunden")
        if rows[0].get("isActive") is False or rows[0].get("needsReconnection"):
            raise ValueError(f"{label} muss bei Zernio neu verbunden werden")
        return rows[0]

    def accounts(self) -> dict[str, Any]:
        """Verbindungsstatus je Plattform fuer die Anzeige, hoechstens alle 30 s frisch."""
        if time.time() - self._accounts[0] > 30:
            try:
                rows = [a for a in (_zernio(self._zernio_key(), "GET", "/accounts?limit=100").get("data") or []) if isinstance(a, dict)]
            except ZernioError as exc:
                raise ValueError(str(exc)) from None
            out = {}
            for p in PLATFORMS:
                hit = [a for a in rows if a.get("platform") == p]
                bad = len(hit) == 1 and (hit[0].get("isActive") is False or hit[0].get("needsReconnection"))
                out[p] = {"state": "missing" if not hit else "many" if len(hit) > 1 else "reconnect" if bad else "ok",
                          "name": str(hit[0].get("displayName") or hit[0].get("username") or "") if hit else ""}
            self._accounts = (time.time(), out)
        return {"accounts": self._accounts[1]}

    def set_target(self, b: dict[str, Any]) -> dict[str, Any]:
        if b.get("platform") not in PLATFORMS or not isinstance(b.get("on"), bool):
            raise ValueError("Ungültige Auswahl")
        with self._lock:
            self._db["targets"][b["platform"]] = b["on"]
            self._save()
        self._log(f"{NAMES[b['platform']]} {'an' if b['on'] else 'aus'}")
        return {}

    def _is_live(self) -> bool:
        try:
            return any(m.get("is_live") is True and time.time() - float(m.get("is_live_ts") or 0) < 180 for m in self._host.state.metrics.values())
        except Exception:
            return False

    def publish_info(self, ident: str) -> dict[str, Any]:
        """Alles, was der Freigabe-Dialog zeigen muss (bei TikTok live von TikTok gelesen)."""
        with self._lock:
            job = dict(self._get("jobs", ident))
        if not self._db["targets"][job["platform"]]:
            raise ValueError(f"{NAMES[job['platform']]} ist oben ausgeschaltet")
        key = self._zernio_key()
        try:
            acc = self._account(key, job["platform"])
            out = {"account": {"id": acc["id"], "name": str(acc.get("displayName") or acc.get("username") or ""), "user": str(acc.get("username") or "")},
                   "live": self._is_live(), "enabled": self._db["posting_enabled"]}
            if job["platform"] == "tiktok":
                lim = _zernio(key, "GET", f"/accounts/{acc['id']}/publishing-limits")
                inter = (lim.get("postingLimits") or {}).get("interactionSettings") or {}
                out.update(account={**out["account"], "name": str((lim.get("creator") or {}).get("nickname") or out["account"]["name"])},
                           can_post=lim.get("canPostMore") is not False, privacy=[str(p.get("value")) for p in lim.get("privacyLevels") or []],
                           interactions={k: bool((inter.get("allow_" + k) or {}).get("enabled")) for k in ("comment", "duet", "stitch")},
                           max_seconds=_num((lim.get("postingLimits") or {}).get("maxVideoDurationSec"), 0, 1e6, 600))
            return out
        except ZernioError as exc:
            raise ValueError(str(exc)) from None

    def publish(self, ident: str, b: dict[str, Any], auto: bool = False, test: bool = False) -> dict[str, Any]:
        if b.get("confirmed") is not True:
            raise ValueError("Bitte Vorschau ansehen und Freigabe bestätigen")
        if not self._db["posting_enabled"] and not test:  # der Testknopf ist selbst die Zustimmung (nur privat/Entwurf)
            raise ValueError("Testmodus: Posten ist ausgeschaltet")
        info = self.publish_info(ident)
        if str(b.get("account_id") or "") != info["account"]["id"]:
            raise ValueError("Das Konto hat sich geändert, bitte neu öffnen")
        with self._lock:
            job = self._get("jobs", ident)
            if not self._running or job["status"] != "ready":
                raise ValueError("Das Video ist nicht fertig")
            if (job.get("post") or {}).get("state") in POST_BUSY | POST_DONE | {"unknown"}:
                raise ValueError("Dieses Video wurde schon freigegeben")
            tiktok = job["platform"] == "tiktok"
            text = str(b.get("text") or "").strip()
            if len(text) > (5000 if job["platform"] == "youtube" else 2200):
                raise ValueError("Der Text ist zu lang")
            mode = "direct"
            if tiktok:
                if not info["can_post"]:
                    raise ValueError("TikTok nimmt gerade keine weiteren Posts an")
                if job["duration"] > info["max_seconds"]:
                    raise ValueError("Das Video ist für dieses TikTok-Konto zu lang")
                mode = "draft" if b.get("mode") == "draft" else "direct" if b.get("mode") == "direct" else ""
                if not mode:
                    raise ValueError("Bitte wählen, wie das Video zu TikTok soll")
                # Automatik: nur Entwurf, und ohne zu behaupten, der Benutzer haette das Video schon angesehen
                options: dict[str, Any] = {} if auto else {"contentPreviewConfirmed": True, "expressConsentGiven": True}
                if auto and mode != "draft":
                    raise ValueError("TikTok automatisch nur als Entwurf")
                if mode == "draft":
                    options["draft"] = True
                else:
                    if b.get("privacy") not in info["privacy"]:
                        raise ValueError("Bitte Sichtbarkeit wählen")
                    commercial = b.get("commercial") if b.get("commercial") in {"brand_organic", "brand_content"} else "none"
                    if commercial == "brand_content" and b["privacy"] == "SELF_ONLY":
                        raise ValueError("Bezahlte Partnerschaften dürfen auf TikTok nicht privat sein")
                    options.update(privacyLevel=b["privacy"], commercialContentType=commercial, videoMadeWithAi=False,
                                   **{"allow" + k.capitalize(): b.get(k) is True and info["interactions"][k] for k in ("comment", "duet", "stitch")})
                    sound = next((x for x in (self._rows["tiktok"].get(str(b.get("sound") or "")), job.get("sound")) if x and x["id"] == b.get("sound")), None)
                    if sound and not job["music_id"] and not job.get("track"):
                        end = min(job["duration"], sound["length"] or job["duration"])
                        options["musicSoundInfo"] = {"musicSoundId": sound["id"], "musicSoundVolume": 70, "musicSoundStart": 0, "musicSoundEnd": int(end * 1000)}
                    job["sound"] = dict(sound) if sound else None
            elif job["platform"] == "instagram":  # ein einzelnes Video wird dort immer ein oeffentliches Reel
                options = {}
            elif job["platform"] == "facebook":
                mode = b.get("mode") if b.get("mode") in {"draft", "direct"} else ""
                if not mode:
                    raise ValueError("Bitte wählen, wie das Video zu Facebook soll")
                job["title"] = _text(b.get("title"), 100)
                options = {"contentType": "reel", **({"title": job["title"]} if job["title"] else {}), **({"draft": True} if mode == "draft" else {})}
            else:
                title = _text(b.get("title"), 200)
                if not title or len(title) > 100 or re.search("[<>]", title + text):
                    raise ValueError("YouTube: Titel mit 1 bis 100 Zeichen, in Titel und Beschreibung kein < oder >")
                if b.get("privacy") not in {"public", "unlisted", "private"}:
                    raise ValueError("Bitte Sichtbarkeit wählen")
                if not isinstance(b.get("kids"), bool):
                    raise ValueError("Bitte angeben, ob das Video speziell für Kinder ist")
                options = {"title": title, "visibility": b["privacy"], "madeForKids": b["kids"], "categoryId": "20"}
                job["title"] = title
            job["text"] = text
            video = DIRS["renders"] / job["file"]
            job["post"] = {"state": "uploading", "test": test, "error": "", "url": "", "id": "", "mode": mode, "privacy": str(b.get("privacy") or "") or ("public" if mode == "direct" else ""), "approved_at": time.time(),
                           "account_id": info["account"]["id"], "account": info["account"]["name"], "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
                           "idem": secrets.token_hex(16), "body": {"content": text, "publishNow": True, "platforms": [
                               {"platform": job["platform"], "accountId": info["account"]["id"], "platformOptions": options}]}}
            self._save()
        self._log(f"{'Automatik' if auto else 'Freigegeben'}: {job['platform']} · {info['account']['name']} · {mode} {job['post']['privacy']}")
        threading.Thread(target=self._publish_worker, args=(job,), daemon=True, name="autopromo-post").start()
        return {}

    def recheck(self, ident: str) -> dict[str, Any]:
        """Unklares Ergebnis: exakt derselbe Aufruf mit demselben Idempotency-Key, dadurch entsteht kein zweiter Post."""
        with self._lock:
            job = self._get("jobs", ident)
            if not (self._db["posting_enabled"] or (job.get("post") or {}).get("test")) or (job.get("post") or {}).get("state") != "unknown":
                raise ValueError("Posten ist ausgeschaltet oder es gibt nichts zu prüfen")
            self._post_state(job, state="sending", error="")
        threading.Thread(target=self._publish_worker, args=(job,), daemon=True, name="autopromo-post").start()
        return {}

    def _post_state(self, job: dict[str, Any], **values: Any) -> None:
        with self._lock:
            job["post"].update(values)
            self._save()

    def _publish_worker(self, job: dict[str, Any]) -> None:
        post = job["post"]
        try:
            key = self._zernio_key()
            if post["state"] == "uploading":
                data = (DIRS["renders"] / job["file"]).read_bytes()
                if hashlib.sha256(data).hexdigest() != post["video_sha256"]:
                    raise ZernioError("Das Video wurde nach der Freigabe verändert")
                up = _zernio(key, "POST", "/media/uploads", {"filename": f"promo-{job['id']}.mp4", "contentType": "video/mp4", "size": len(data)}, secrets.token_hex(16))
                if not str(up.get("uploadUrl") or "").startswith("https://"):
                    raise ZernioError("Zernio hat keine Upload-Adresse geliefert")
                body_file = _Upload(data, lambda pct: self._sent.__setitem__(job["id"], pct))
                with urllib.request.urlopen(urllib.request.Request(up["uploadUrl"], data=body_file, method="PUT",
                                                                   headers={"Content-Type": "video/mp4", "Content-Length": str(len(data))}), timeout=180):
                    pass
                done = _zernio(key, "POST", f"/media/uploads/{up['id']}/complete", {}, secrets.token_hex(16))
                body = {**post["body"], "mediaItems": [{"type": "video", "url": str(done.get("url") or up["url"])}]}
                check = _zernio(key, "POST", "/posts/validations", body)
                if check.get("valid") is not True:
                    raise ZernioError("Zernio: " + "; ".join(str(i.get("message")) for i in check.get("issues") or [] if i.get("severity") == "error")[:280])
                with self._lock:
                    if not (self._db["posting_enabled"] or post.get("test")) or not self._running:
                        raise ZernioError("Posten wurde vor dem Absenden ausgeschaltet")
                    self._post_state(job, state="sending", body=body)
            if post["state"] == "sending":
                if time.time() - float(post["approved_at"]) > 23 * 3600:  # Idempotency-Key gilt nur 24 Stunden
                    raise ZernioError("Ergebnis unklar. Bitte erst auf der Plattform nachsehen, ob das Video schon da ist.")
                for attempt in range(5):
                    try:
                        res = _zernio(key, "POST", "/posts", post["body"], post["idem"])
                        break
                    except ZernioError as exc:
                        if not exc.retry:
                            raise
                        if attempt == 4:
                            self._post_state(job, state="unknown", error=str(exc)[:300])
                            self._log(f"Posten ({job['platform']}): Ergebnis unklar, {exc}")
                            self._notify_result(job, "unknown")
                            return
                        time.sleep(max(exc.wait, 3 * 2 ** attempt))
                found = res if res.get("id") and "platforms" in res else res.get("post") or res.get("data") or res
                pid = str(found.get("id") or res.get("id") or "").removeprefix("job_post_")
                if not pid:
                    raise ZernioError("Zernio hat den Post angenommen, aber keine Nummer geliefert. Bitte auf der Plattform nachsehen.")
                self._post_state(job, state="processing", id=pid, sent_at=time.time())
            self._watch_post(job, key)
        except (ZernioError, ValueError, OSError) as exc:
            self._post_state(job, state="failed", error=str(exc)[:300])
            self._log(f"Posten fehlgeschlagen ({job['platform']}): {exc}")
            self._notify_result(job, "failed")
        except Exception as exc:
            self._post_state(job, state="unknown" if post["state"] == "sending" else "failed", error=f"Interner Fehler ({type(exc).__name__}). Bitte erst auf der Plattform nachsehen.")
            self._log(f"Posten: {type(exc).__name__}: {exc}")
            self._notify_result(job, post["state"])

    def _watch_post(self, job: dict[str, Any], key: str) -> None:
        post = job["post"]
        delay = 4.0
        while self._running:
            age = time.time() - float(post.get("sent_at") or 0)
            try:
                data = _zernio(key, "GET", f"/posts/{post['id']}")
                leg = next((p for p in (data.get("platforms") or (data.get("data") or {}).get("platforms") or []) if p.get("accountId") == post["account_id"]), {})
                state, url = str(leg.get("status") or ""), str(leg.get("platformPostUrl") or "")
                url = url if url.startswith("https://") else ""
                if state == "published":
                    if post["state"] == "processing":
                        self._post_state(job, state="draft" if post["mode"] == "draft" else "published", url=url)
                        self._log(f"{'Entwurf zugestellt' if post['mode'] == 'draft' else 'Veroeffentlicht'}: {job['platform']} {url}")
                        self._notify_result(job, "published")
                    if url or post["mode"] == "draft" or age > 1800:  # TikTok liefert den Link oft erst Minuten spaeter
                        if url != post["url"]:
                            self._post_state(job, url=url)
                        return
                elif state in {"failed", "cancelled"}:
                    err = leg.get("error")
                    text = err.get("message") if isinstance(err, dict) else err
                    self._log(f"Ablehnung {job['platform']}: {' '.join(str(text).split())[:300]}")
                    if isinstance(err, dict) and err.get("category") == "auth_expired":
                        raise ZernioError("Die Plattform verweigert den Zugriff. Bitte prüfen, ob du mit diesem Konto dort selbst ein Video hochladen kannst. Wenn ja: Konto bei Zernio trennen und neu verbinden.")
                    raise ZernioError(re.split(r"[\n{]", str(text or ""))[0].strip() or "Die Plattform hat das Video abgelehnt")
            except ZernioError as exc:
                if not exc.retry:
                    if post["state"] in POST_DONE:
                        return
                    raise
            if age > 86400:
                raise ZernioError("Nach 24 Stunden keine Bestätigung. Bitte auf der Plattform nachsehen.")
            time.sleep(delay)
            delay = min(60.0, delay * 1.4)

    # ------------------------------------------------------------------ Automatik beim Livegang
    def save_auto(self, b: dict[str, Any]) -> dict[str, Any]:
        new = {"enabled": b.get("enabled") is True, "delay": int(_num(b.get("delay"), 0, 240, 10)), "duration": int(_num(b.get("duration"), 5, 30, 12)),
               "template": b.get("template") if b.get("template") in TEMPLATES else "", "palette": b.get("palette") if b.get("palette") in PALETTES else "",
               "music": {"all": _text(b["music"].get("all", b["music"].get("youtube")), 30) if isinstance(b.get("music"), dict) else "random"},
               "tiktok": b.get("tiktok") if b.get("tiktok") in {"draft", "phone"} else "wait", "tiktok_account_id": "", "tiktok_account": "", "youtube": b.get("youtube") is True, "privacy": "", "kids": None, "account_id": "", "account": "",
               "facebook": b.get("facebook") if b.get("facebook") in {"draft", "direct"} else "", "facebook_account_id": "", "instagram": b.get("instagram") is True, "instagram_account_id": ""}
        on, old = self._db["targets"], self._db["auto"]
        for p in ("tiktok", "youtube", "facebook", "instagram"):  # ausgeschaltete Plattform: Einstellung unveraendert behalten
            if not on[p]:
                new.update({k: old[k] for k in {"tiktok": ("tiktok", "tiktok_account_id", "tiktok_account"), "youtube": ("youtube", "privacy", "kids", "account_id", "account"),
                                                "facebook": ("facebook", "facebook_account_id"), "instagram": ("instagram", "instagram_account_id")}[p]})
        for p in ("facebook", "instagram"):
            if on[p] and new[p]:
                try:
                    new[p + "_account_id"] = str(self._account(self._zernio_key(), p)["id"])
                except ZernioError as exc:
                    raise ValueError(str(exc)) from None
        if on["tiktok"] and new["tiktok"] == "draft":
            try:
                acc = self._account(self._zernio_key(), "tiktok")
            except ZernioError as exc:
                raise ValueError(str(exc)) from None
            new.update(tiktok_account_id=str(acc["id"]), tiktok_account=str(acc.get("displayName") or acc.get("username") or ""))
        if on["youtube"] and new["youtube"]:
            if b.get("privacy") not in {"public", "unlisted", "private"}:
                raise ValueError("Bitte Sichtbarkeit wählen")
            if not isinstance(b.get("kids"), bool):
                raise ValueError("Bitte angeben, ob das Video speziell für Kinder ist")
            new.update(privacy=b["privacy"], kids=b["kids"])
            try:
                acc = self._account(self._zernio_key(), "youtube")  # die Zustimmung gilt nur fuer dieses Konto
            except ZernioError as exc:
                raise ValueError(str(exc)) from None
            new.update(account_id=str(acc["id"]), account=str(acc.get("displayName") or acc.get("username") or ""))
        with self._lock:
            old = self._db["auto"]
            new["since"] = old["since"] if old["enabled"] and new["enabled"] else time.time()
            self._db["auto"] = new
            run = self._db["auto_run"]
            if not new["enabled"] and run.get("state") in {"waiting", "capture", "render"}:
                run.update(state="waiting", note="")
            self._save()
        self._log(f"Automatik {'an' if new['enabled'] else 'aus'}: {new['delay']} min, YouTube {new['privacy'] or 'aus'}, TikTok {new['tiktok']}, Facebook {new['facebook'] or 'aus'}, Instagram {'an' if new['instagram'] else 'aus'}")
        return {"auto": new}

    def _auto_loop(self) -> None:
        while self._running:
            for step in (self._auto_tick, self._test_tick):
                try:
                    step()
                except Exception as exc:
                    self._log(f"Automatik: {type(exc).__name__}: {exc}")
                    if step == self._test_tick:
                        self._auto_set(self._db["test_run"], state="failed", note=str(exc)[:200])
            time.sleep(2 if self._db["test_run"].get("state") in {"capture", "render"} else 5)

    def _clear_videos(self) -> None:
        """Neuer Stream: alte Videos hier loeschen (Gepostetes bleibt auf den Plattformen). Laufendes und Unklares bleibt."""
        old = [j for j in self._db["jobs"] if j["status"] not in OPEN and (j.get("post") or {}).get("state") not in POST_BUSY | {"unknown"}]
        for j in old:
            if j.get("file"):
                (DIRS["renders"] / j["file"]).unlink(missing_ok=True)
        self._db["jobs"] = [j for j in self._db["jobs"] if j not in old]
        if old:
            self._log(f"Neuer Stream: {len(old)} alte Videos gelöscht")

    def _auto_set(self, run: dict[str, Any], **values: Any) -> None:
        with self._lock:
            if any(run.get(k) != v for k, v in values.items()):
                run.update(values)
                self._save()

    def _auto_tick(self) -> None:
        now, live = time.time(), self._is_live()
        with self._lock:
            auto, run = self._db["auto"], self._db["auto_run"]
            if not live:
                return  # ohne laufenden Stream passiert nie etwas
            if not run or now - float(run.get("last") or 0) > AUTO_NEW_STREAM:
                run = self._db["auto_run"] = {"state": "waiting", "start": now, "last": now, "note": "", "image_id": "", "capture_id": "", "jobs": [], "next": 0.0}
                if auto["enabled"]:
                    self._clear_videos()
                self._save()
            elif now - float(run["last"]) > 60:
                run["last"] = now
                self._save()
        if not auto["enabled"] or run["state"] in {"done", "failed"}:
            return
        due = max(float(run["start"]), float(auto["since"])) + auto["delay"] * 60
        if run["state"] == "waiting":
            if now < due:
                return
            self._auto_set(run, state="capture", until=now + AUTO_WINDOW, capture_id="", next=0.0)
            self._log("Automatik: Stream läuft, hole Hochkant-Bild aus Meld")
        self._auto_work(run, auto, now)

    def start_test(self) -> dict[str, Any]:
        """Kompletter Probelauf ohne Stream: Bild aus Meld, beide Videos, YouTube privat, TikTok/Facebook als Entwurf. Instagram kennt nur oeffentlich, dort wird nichts verschickt."""
        if not self._running:
            raise ValueError("godisAutoPromo ist deaktiviert")
        if self._db["test_run"].get("state") in {"capture", "render"}:
            raise ValueError("Der Test läuft schon")
        on = self._db["targets"]
        if not any(on.values()):
            raise ValueError("Bitte oben mindestens eine Plattform anhaken")
        try:
            key = self._zernio_key()
            cfg: dict[str, Any] = {"youtube": on["youtube"], "privacy": "private", "kids": False, "tiktok": "wait" if not on["tiktok"] else "phone" if self._db["auto"]["tiktok"] == "phone" else "draft",
                                   "facebook": "draft" if on["facebook"] else "", "instagram": False}
            for p, field in (("youtube", "account_id"), ("tiktok", "tiktok_account_id"), ("facebook", "facebook_account_id")):
                cfg[field] = str(self._account(key, p)["id"]) if on[p] else ""
        except ZernioError as exc:
            raise ValueError(str(exc)) from None
        run = {"state": "capture", "until": time.time() + 120, "note": "", "image_id": "", "capture_id": "", "jobs": [], "next": 0.0, "test": True, "send": cfg}
        with self._lock:
            if self._db["test_run"].get("state") in {"capture", "render"}:
                raise ValueError("Der Test läuft schon")
            cid = self.request_capture({})["capture"]["id"]  # meldet sofort, wenn Helfer oder Meld fehlen
            run["capture_id"] = cid
            self._db["test_run"] = run
            self._save()
        self._log("Test gestartet")
        return {}

    def _test_tick(self) -> None:
        run = self._db["test_run"]
        if run.get("state") in {"capture", "render"}:
            self._auto_work(run, {**self._db["auto"], **run["send"]}, time.time())

    def _auto_work(self, run: dict[str, Any], auto: dict[str, Any], now: float) -> None:
        """Bild -> Videos -> Verschicken; gemeinsam fuer Automatik und Test."""
        if run["state"] == "capture":
            cap = self._capture_view()
            if run["capture_id"] and cap["id"] == run["capture_id"]:
                if cap["state"] == "done":
                    try:  # Kategorie frisch von Twitch, damit Texte zum laufenden Spiel passen
                        self._host.state.plugin_instances["twpointalot"].refresh_game()
                    except Exception:
                        pass
                    try:
                        made = self.generate({"image_id": cap["image_id"], "profile_id": self.match_profile(self.current_game()), "template": auto["template"],
                                              "palette": auto["palette"], "duration": auto["duration"],
                                              "music": auto["music"], "draft": auto["tiktok"] == "draft", "test": run.get("test") is True})["jobs"]
                    except ValueError as exc:
                        return self._auto_set(run, state="failed", note=str(exc))
                    return self._auto_set(run, state="render", image_id=cap["image_id"], jobs=[j["id"] for j in made], note="")
                if cap["state"] != "failed":
                    return
                if run.get("test"):
                    return self._auto_set(run, state="failed", note=cap["error"])
                self._auto_set(run, capture_id="", next=now + 30, note=cap["error"])
            elif run.get("test"):
                return self._auto_set(run, state="failed", note="Der Test wurde unterbrochen, bitte noch einmal starten")
            if now > float(run["until"]):
                self._log(f"Automatik: kein Bild bekommen ({run['note']})")
                return self._auto_set(run, state="failed", note=run["note"] or "Kein Bild bekommen")
            if now < float(run["next"]):
                return
            try:
                cid = self.request_capture({})["capture"]["id"]
                self._auto_set(run, capture_id=cid, note="")
            except ValueError as exc:
                self._auto_set(run, note=str(exc), next=now + 15)
            return
        if run["state"] == "render":
            jobs = [j for j in self._db["jobs"] if j["id"] in run["jobs"]]
            if any(j["status"] in OPEN for j in jobs):
                return
            note = "" if jobs and all(j["status"] == "ready" for j in jobs) else "Nicht alle Videos sind fertig geworden"
            self._auto_set(run, state="done", note=note)  # vor dem Posten, damit es pro Stream nur einen Versuch gibt
            todo = []
            if auto["youtube"]:
                todo.append(("youtube", {"account_id": auto["account_id"], "privacy": auto["privacy"], "kids": auto["kids"]}))
            if auto["tiktok"] == "draft":
                todo.append(("tiktok", {"account_id": auto["tiktok_account_id"], "mode": "draft"}))
            if auto.get("facebook"):
                todo.append(("facebook", {"account_id": auto["facebook_account_id"], "mode": auto["facebook"]}))
            if auto.get("instagram"):
                todo.append(("instagram", {"account_id": auto["instagram_account_id"]}))
            notes = [note] if note else []
            for platform, extra in todo:
                job = next((j for j in jobs if j["platform"] == platform and j["status"] == "ready" and not j.get("post")), None)
                if job and self._db["targets"][platform]:
                    try:
                        self.publish(job["id"], {"confirmed": True, "title": job["title"], "text": job["text"], **extra}, auto=True, test=run.get("test") is True)
                    except ValueError as exc:
                        notes.append(f"{NAMES[platform]}: {exc}")
            if auto["tiktok"] == "phone" and self._db["targets"]["tiktok"] and any(j["platform"] == "tiktok" and j["status"] == "ready" for j in jobs):
                if not self._notify():
                    notes.append("Das TikTok-Video wartet auf der Handy-Seite, der Hinweis kam aber bei keinem Handy an")
            self._auto_set(run, note=" · ".join(notes))

    # ------------------------------------------------------------------ handy
    def _notify_result(self, job: dict[str, Any], kind: str) -> None:
        """Sagt dem Handy, wie ein dort freigegebener TikTok-Post ausging. Eigener Thread, damit das Posten nie daran haengt."""
        if job["platform"] == "tiktok" and job["post"].get("mode") == "direct" and self._db["push"]:
            threading.Thread(target=self._notify, args=(kind, job["id"]), daemon=True, name="autopromo-hinweis").start()

    def _notify(self, kind: str = "ready", ident: str = "") -> int:
        """Hinweis an alle angemeldeten Handys; liefert, wie viele ihn angenommen bekamen."""
        self._notice = {"kind": kind, "id": ident, "at": time.time()}  # holt sich der Service Worker, der Hinweis selbst ist leer
        sent = 0
        for endpoint in list(self._db["push"]):
            try:
                if push.send(PUSH_KEY, endpoint):
                    sent += 1
                    continue
                with self._lock:
                    if endpoint in self._db["push"]:
                        self._db["push"].remove(endpoint)
                        self._save()
                self._log("Handy-Hinweis: ein Handy hat sich abgemeldet")
            except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
                self._log(f"Handy-Hinweis fehlgeschlagen: {str(exc)[:120] or type(exc).__name__}")
        if sent:
            self._log(f"Handy-Hinweis verschickt ({sent})")
        return sent

    def phone_push(self, b: dict[str, Any]) -> dict[str, Any]:
        """Handy fuer Hinweise an- oder abmelden, oder einen Probehinweis schicken."""
        if b.get("action") == "test":
            if not self._db["push"]:
                raise ValueError("Es ist noch kein Handy angemeldet")
            if not self._notify("test"):
                raise ValueError("Der Hinweis kam bei keinem Handy an")
            return {}
        endpoint = str(b.get("endpoint") or "")
        if not push.valid(endpoint):
            raise ValueError("Dieser Browser wird für Hinweise nicht unterstützt")
        with self._lock:
            phones = [x for x in self._db["push"] if x != endpoint]
            if b.get("action") in {"on", "keep"}:  # keep: die Seite meldet sich bei jedem Oeffnen
                phones = (phones + [endpoint])[-MAX_PHONES:]
                if b["action"] == "on" and self._db["auto"]["tiktok"] == "draft":  # steht so auf der Handy-Seite am Knopf
                    self._db["auto"]["tiktok"] = "phone"
            if set(phones) != set(self._db["push"]) or b.get("action") == "on":
                self._db["push"] = phones
                self._save()
        return {"phones": len(phones)}

    def phone_state(self) -> dict[str, Any]:
        with self._lock:
            tests = self._db["test_run"].get("jobs") or []
            jobs = [{**{k: j.get(k) for k in ("id", "status", "progress", "error", "at", "game", "headline", "text", "duration")}, "test": j["id"] in tests, "music": bool(j.get("music_id") or j.get("track")),
                     "post": {**{k: j["post"].get(k, "") for k in ("state", "error", "url", "mode")}, "progress": self._sent.get(j["id"], 0)} if j.get("post") else None}
                    for j in self._db["jobs"] if j["platform"] == "tiktok" and j["status"] not in {"failed", "canceled"}][:5]
            out = {"version": PLUGIN_VERSION, "posting_enabled": self._db["posting_enabled"], "target": self._db["targets"]["tiktok"], "auto": self._db["auto"]["tiktok"], "phones": len(self._db["push"]), "notice": self._notice, "jobs": jobs}
        try:
            out["key"] = push.public_key(PUSH_KEY)
        except (OSError, subprocess.SubprocessError):
            out["key"] = ""
        return out

    def phone_file(self, name: str) -> tuple[str, str] | None:
        """(Inhalt, MIME) der Handy-Seite und ihrer zwei Begleitdateien."""
        if name not in PHONE:
            return None
        file, mime = PHONE[name]
        return Path(__file__).with_name(file).read_text(encoding="utf-8"), mime

    # ------------------------------------------------------------------ http
    def theme(self) -> dict[str, Any]:
        try:
            ui = self._host.state.settings().get("ui") or {}
        except Exception:
            ui = {}
        colors = ui.get("custom_colors")
        return {"scheme": str(ui.get("color_scheme") or "system"), "custom_colors": colors if isinstance(colors, dict) else {}}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            game = self.current_game()
            return {"ok": True, "version": PLUGIN_VERSION, "running": self._running, "game": game, "game_profile": self.match_profile(game),
                    "templates": TEMPLATES, "palettes": PALETTES, "agent_online": self.agent_online(), "agent_old": self.agent_online() and self._agent_version not in AGENT_OK, "agent_update": self.agent_online() and self._agent_version == "3",
                    "pc": self._pc_view(), "twitch_game": self.twitch_game(), "live": self._is_live(), "now": time.time(), "capture": self._capture_view(),
                    **json.loads(json.dumps({k: v for k, v in self._db.items() if k not in {"agent_key", "jobs", "push"}})), "phones": len(self._db["push"]),
                    "jobs": [{**j, "post": {k: j["post"].get(k, "") for k in ("state", "error", "url", "mode", "privacy", "account", "sent_at")} | {"progress": self._sent.get(j["id"], 0)} if j.get("post") else None}
                             for j in self._db["jobs"]]}

    def runtime_snapshot(self) -> dict[str, Any]:
        return {"version": PLUGIN_VERSION, "running": self._running}

    def manager_html(self) -> str:
        return PAGE.read_text(encoding="utf-8")

    def api(self, method: str, path: str, query: dict[str, list[str]] | None = None, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        body = body if isinstance(body, dict) else {}
        path = "/" + path.strip("/")
        if method == "GET":
            if path == "/state":
                return 200, self.snapshot()
            if path == "/phone":
                return 200, {"ok": True, **self.phone_state()}
            if path == "/theme":
                return 200, self.theme()
            if path == "/accounts":
                try:
                    return 200, {"ok": True, **self.accounts()}
                except ValueError as exc:
                    return 200, {"ok": False, "error": str(exc)}
            m = re.fullmatch(r"/library/(tiktok|youtube)", path)
            if m:
                try:
                    return 200, {"ok": True, "rows": [{k: v for k, v in r.items() if k not in {"attribution", "size"} and (k != "url" or m.group(1) == "tiktok")} for r in self.library(m.group(1)).values()]}
                except ValueError as exc:
                    return 200, {"ok": False, "error": str(exc)}
            m = re.fullmatch(r"/jobs/([0-9a-f]{8})/publish-info", path)
            if m:
                try:
                    return 200, {"ok": True, **self.publish_info(m.group(1))}
                except ValueError as exc:
                    return 200, {"ok": False, "error": str(exc)}
            return 404, {"ok": False, "error": "not found"}
        try:
            if path == "/generate":
                return 200, {"ok": True, **self.generate(body)}
            if path == "/posting":
                return 200, {"ok": True, **self.set_posting(body)}
            if path == "/targets":
                return 200, {"ok": True, **self.set_target(body)}
            if path == "/push":
                return 200, {"ok": True, **self.phone_push(body)}
            if path == "/pick":
                return 200, {"ok": True, **self.pick(body)}
            if path == "/test":
                return 200, {"ok": True, **self.start_test()}
            if path == "/meld-dir":
                return 200, {"ok": True, **self.save_meld_dir(body)}
            if path == "/auto":
                return 200, {"ok": True, **self.save_auto(body)}
            if path == "/capture":
                return 200, {"ok": True, **self.request_capture(body)}
            if path == "/profiles":
                return 200, {"ok": True, **self.save_profile(body)}
            m = re.fullmatch(r"/(images|music|jobs|profiles)/([0-9a-z]{1,20})/(delete|cancel|save|publish|recheck)", path)
            if m:
                kind, ident, action = m.groups()
                if action == "delete":
                    return 200, {"ok": True, **self.delete(kind, ident)}
                if action == "recheck" and kind == "jobs":
                    return 200, {"ok": True, **self.recheck(ident)}
                if action == "publish" and kind == "jobs":
                    return 200, {"ok": True, **self.publish(ident, body)}
                if action == "cancel" and kind == "jobs":
                    return 200, {"ok": True, **self.cancel(ident)}
                if action == "save" and kind == "music":
                    return 200, {"ok": True, **self.save_music(ident, body)}
        except ValueError as exc:
            return 200, {"ok": False, "error": str(exc)}
        except Exception as exc:
            return 500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        return 404, {"ok": False, "error": "not found"}


def create_plugin() -> AutoPromoPlugin:
    return AutoPromoPlugin()
