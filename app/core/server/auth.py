"""Benutzer, Sitzungen, Login-Bremse und Overlay-Schluessel.

Nur Standardbibliothek: Passwoerter mit scrypt, Sitzungen serverseitig,
Dateien mit Rechten 0600. Es werden nie Klartext-Passwoerter gespeichert.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

_SCRYPT_N = 2 ** 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{2,32}$")
MIN_PASSWORD_LENGTH = 10


def _atomic_write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_hex, digest_hex = stored.split("$")
        if algo != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p), maxmem=64 * 1024 * 1024, dklen=len(digest_hex) // 2)
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        return False


# Fester Dummy-Hash, damit unbekannte Benutzer genauso lange brauchen wie bekannte.
_DUMMY_HASH = hash_password(secrets.token_hex(8))


class AuthStore:
    def __init__(self, directory: Path, session_ttl: int) -> None:
        self.dir = Path(directory)
        self.session_ttl = int(session_ttl)
        self._lock = threading.RLock()
        self._users_path = self.dir / "users.json"
        self._sessions_path = self.dir / "sessions.json"
        self._tokens_path = self.dir / "overlay_tokens.json"
        self._devices_path = self.dir / "devices.json"
        self._setup_path = self.dir / "setup_tokens.json"
        self._owner_path = self.dir / "owner.json"
        self._failures: dict[str, list[float]] = {}
        self._sessions: dict[str, dict[str, Any]] = _read_json(self._sessions_path, {})
        self._prune_sessions()

    # ---- Benutzer ---------------------------------------------------------
    def users(self) -> dict[str, dict[str, Any]]:
        data = _read_json(self._users_path, {})
        return data if isinstance(data, dict) else {}

    def has_users(self) -> bool:
        return bool(self.users())

    def set_password(self, username: str, password: str) -> None:
        username = username.strip()
        if not _USERNAME_RE.match(username):
            raise ValueError("Benutzername: 2-32 Zeichen, nur Buchstaben, Ziffern, _ . -")
        if len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Passwort muss mindestens {MIN_PASSWORD_LENGTH} Zeichen haben")
        with self._lock:
            users = self.users()
            entry = users.get(username, {"created": int(time.time())})
            entry["hash"] = hash_password(password)
            entry["changed"] = int(time.time())
            users[username] = entry
            _atomic_write_json(self._users_path, users)
            # Passwortwechsel beendet alle Browser-Sitzungen dieses Benutzers; Sitzungen gekoppelter
            # Geraete bleiben (die werden ueber revoke-device beendet).
            self._sessions = {k: v for k, v in self._sessions.items() if v.get("user") != username or v.get("device")}
            self._save_sessions()

    def delete_user(self, username: str) -> bool:
        with self._lock:
            users = self.users()
            if username not in users:
                return False
            users.pop(username)
            _atomic_write_json(self._users_path, users)
            self._sessions = {k: v for k, v in self._sessions.items() if v.get("user") != username}
            self._save_sessions()
            return True

    def check_login(self, username: str, password: str) -> bool:
        entry = self.users().get(username.strip())
        stored = str((entry or {}).get("hash") or _DUMMY_HASH)
        ok = verify_password(password, stored)
        return bool(entry) and ok

    # ---- Login-Bremse -------------------------------------------------------
    def is_locked(self, client: str, limit: int = 5, window: float = 900.0) -> bool:
        now = time.time()
        with self._lock:
            hits = [t for t in self._failures.get(client, []) if now - t < window]
            self._failures[client] = hits
            return len(hits) >= limit

    def record_failure(self, client: str) -> None:
        with self._lock:
            self._failures.setdefault(client, []).append(time.time())

    def clear_failures(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)

    # ---- Sitzungen ----------------------------------------------------------
    def _save_sessions(self) -> None:
        _atomic_write_json(self._sessions_path, self._sessions)

    def _prune_sessions(self) -> None:
        now = time.time()
        with self._lock:
            before = len(self._sessions)
            self._sessions = {k: v for k, v in self._sessions.items() if float(v.get("expires", 0)) > now}
            if len(self._sessions) != before:
                self._save_sessions()

    @staticmethod
    def _key(token: str) -> str:
        # Auf der Platte liegt nur ein Hash des Cookies, nicht das Cookie selbst.
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def create_session(self, username: str, device: str = "") -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            entry = {"user": username, "created": int(time.time()), "expires": int(time.time()) + self.session_ttl}
            if device:
                entry["device"] = device
            self._sessions[self._key(token)] = entry
            self._save_sessions()
        return token

    def session_user(self, token: str) -> str | None:
        if not token:
            return None
        with self._lock:
            entry = self._sessions.get(self._key(token))
            if not entry:
                return None
            if float(entry.get("expires", 0)) <= time.time():
                self._sessions.pop(self._key(token), None)
                self._save_sessions()
                return None
            if entry.get("user") not in self.users():
                return None
            return str(entry.get("user"))

    def session_info(self, token: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._sessions.get(self._key(token or ""))
            return dict(entry) if entry else None

    def refresh_session(self, token: str) -> bool:
        """Gleitende Verlaengerung: bei Nutzung (hoechstens einmal pro Tag) Laufzeit neu setzen.
        True, wenn der Browser ein erneuertes Cookie bekommen soll."""
        now = time.time()
        with self._lock:
            entry = self._sessions.get(self._key(token))
            if not entry or now - float(entry.get("refreshed", entry.get("created", 0))) < 86400:
                return False
            entry["refreshed"] = int(now)
            entry["expires"] = int(now) + self.session_ttl
            self._save_sessions()
            return True

    def end_session(self, token: str) -> None:
        with self._lock:
            if self._sessions.pop(self._key(token), None) is not None:
                self._save_sessions()

    # ---- Overlay-Schluessel (fuer OBS-Browserquellen ohne Login) -----------
    def overlay_tokens(self) -> dict[str, dict[str, Any]]:
        data = _read_json(self._tokens_path, {})
        return data if isinstance(data, dict) else {}

    def create_overlay_token(self, label: str) -> str:
        token = secrets.token_urlsafe(24)
        with self._lock:
            tokens = self.overlay_tokens()
            tokens[token] = {"label": label.strip()[:60] or "OBS", "created": int(time.time())}
            _atomic_write_json(self._tokens_path, tokens)
        return token

    def revoke_overlay_token(self, token_or_label: str) -> int:
        with self._lock:
            tokens = self.overlay_tokens()
            keep = {k: v for k, v in tokens.items() if k != token_or_label and v.get("label") != token_or_label}
            removed = len(tokens) - len(keep)
            if removed:
                _atomic_write_json(self._tokens_path, keep)
            return removed

    def overlay_token_valid(self, token: str) -> bool:
        if not token:
            return False
        tokens = self.overlay_tokens()
        return any(hmac.compare_digest(token, known) for known in tokens)


    # ---- Datenbesitzer (vorhandene Daten gehoeren diesem Konto) -------------
    def owner(self) -> str:
        data = _read_json(self._owner_path, {})
        return str(data.get("owner") or "") if isinstance(data, dict) else ""

    def set_owner(self, username: str) -> None:
        _atomic_write_json(self._owner_path, {"owner": username, "since": int(time.time()),
                                              "note": "Alle bereits gespeicherten Daten (Einstellungen, Tokens, Overlays) gehoeren diesem Konto."})

    # ---- Einrichtungs-/Passwortlinks (einmalig, 24 h) -----------------------
    def create_setup_token(self, username: str, hours: float = 24.0) -> str:
        token = secrets.token_urlsafe(24)
        with self._lock:
            data = _read_json(self._setup_path, {})
            now = time.time()
            data = {k: v for k, v in (data if isinstance(data, dict) else {}).items() if float(v.get("expires", 0)) > now}
            data[self._key(token)] = {"user": username, "expires": int(now + hours * 3600)}
            _atomic_write_json(self._setup_path, data)
        return token

    def setup_token_user(self, token: str) -> str | None:
        data = _read_json(self._setup_path, {})
        entry = data.get(self._key(token or "")) if isinstance(data, dict) else None
        if not entry or float(entry.get("expires", 0)) <= time.time():
            return None
        return str(entry.get("user") or "") or None

    def claim_setup_token(self, token: str) -> str | None:
        """Link oder Einmal-Passwort einloesen: gibt den Benutzer genau einmal zurueck.
        Alle weiteren offenen Links/Einmal-Passwoerter dieses Benutzers verfallen dabei."""
        with self._lock:
            user = self.setup_token_user(token)
            if not user:
                return None
            data = _read_json(self._setup_path, {})
            _atomic_write_json(self._setup_path, {k: v for k, v in data.items() if v.get("user") != user})
            return user

    def has_pending_setup(self) -> bool:
        data = _read_json(self._setup_path, {})
        return any(float(v.get("expires", 0)) > time.time() for v in data.values()) if isinstance(data, dict) else False

    # ---- Erste Anmeldung nach der Installation (Einmal-Passwort) ------------
    def create_first_login(self, username: str) -> tuple[str, str]:
        """(Einmal-Passwort, Link-Token) fuer das erste Konto; beides zusammen gilt genau einmal."""
        username = username.strip()
        if not _USERNAME_RE.match(username):
            raise ValueError("Benutzername: 2-32 Zeichen, nur Buchstaben, Ziffern, _ . -")
        if self.has_users():
            raise ValueError("Es gibt schon ein Konto. Neuer Zugang: setup-link <name>")
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # ohne I, O, 0, 1
        password = "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))
        with self._lock:
            _atomic_write_json(self._setup_path, {})  # fruehere Einmal-Zugaenge verfallen
            token = self.create_setup_token(username)
            data = _read_json(self._setup_path, {})
            data[self._key(self._one_time_key(username, password))] = {"user": username, "expires": int(time.time() + 86400)}
            _atomic_write_json(self._setup_path, data)
        return password, token

    @staticmethod
    def _one_time_key(username: str, password: str) -> str:
        return f"otp:{username.strip()}:{password.strip().upper()}"

    def exchange_one_time_password(self, username: str, password: str) -> str | None:
        """Einmal-Passwort sofort entwerten; dafuer gibt es einen 15 Minuten gueltigen Link zum Passwort-Festlegen."""
        with self._lock:
            user = self.claim_setup_token(self._one_time_key(username, password))
            return self.create_setup_token(user, hours=0.25) if user else None

    def set_password_allow_new(self, username: str, password: str) -> None:
        """Wie set_password, legt den Benutzer aber bei Bedarf an (Einrichtungslink)."""
        self.set_password(username, password)

    # ---- Geraete (fest mit einem Konto verknuepft, laufen nicht ab) --------
    def devices(self) -> dict[str, dict[str, Any]]:
        data = _read_json(self._devices_path, {})
        return data if isinstance(data, dict) else {}

    def create_device(self, username: str, name: str) -> str:
        if username not in self.users():
            raise ValueError(f"Benutzer {username} existiert nicht")
        token = secrets.token_urlsafe(32)
        with self._lock:
            data = self.devices()
            data[self._key(token)] = {"user": username, "name": name.strip()[:60] or "Geraet",
                                      "created": int(time.time()), "last_seen": 0, "last_ip": ""}
            _atomic_write_json(self._devices_path, data)
        return token

    def device(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        entry = self.devices().get(self._key(token))
        if not entry or entry.get("user") not in self.users():
            return None
        return entry

    def touch_device(self, token: str, ip: str) -> None:
        """Letzten Kontakt merken (hoechstens einmal pro Minute schreiben)."""
        now = time.time()
        with self._lock:
            data = self.devices()
            entry = data.get(self._key(token))
            if not entry:
                return
            if now - float(entry.get("last_seen") or 0) < 60 and entry.get("last_ip") == ip:
                return
            entry["last_seen"] = int(now)
            entry["last_ip"] = ip
            _atomic_write_json(self._devices_path, data)

    def revoke_device(self, name_or_token: str) -> int:
        with self._lock:
            data = self.devices()
            key = self._key(name_or_token)
            keep = {k: v for k, v in data.items() if k != key and v.get("name") != name_or_token}
            removed_names = {v.get("name") for k, v in data.items() if k not in keep}
            removed = len(data) - len(keep)
            if removed:
                _atomic_write_json(self._devices_path, keep)
                self._sessions = {k: v for k, v in self._sessions.items() if v.get("device") not in removed_names}
                self._save_sessions()
            return removed
