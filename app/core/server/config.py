"""Konfiguration des Server-Betriebs ueber Umgebungsvariablen.

Alle Werte haben sichere Standards: Das Gateway lauscht nur lokal, nginx
uebernimmt TLS und die oeffentliche Erreichbarkeit.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return str(os.environ.get(name, default) or "").strip()


def _env_bool(name: str, default: bool = False) -> bool:
    raw = _env(name, "1" if default else "0").lower()
    return raw in {"1", "true", "yes", "on", "ja"}


def _ports(raw: str) -> tuple[int, ...]:
    out: list[int] = []
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit() and 0 < int(part) < 65536:
            out.append(int(part))
    return tuple(dict.fromkeys(out))


def load_env_file(path: Path) -> None:
    """deploy/godisalotachat.env einlesen, damit Befehle im Terminal dieselbe Adresse kennen wie der Dienst.
    Bereits gesetzte Umgebungsvariablen haben Vorrang."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip())


def server_mode() -> bool:
    """True, wenn die App als Server-Dienst laeuft (kein Desktop, kein lokaler Browser)."""
    return _env_bool("GCA_SERVER_MODE", False)


@dataclass(frozen=True)
class ServerConfig:
    # Oeffentliche Basis-URL ohne abschliessenden Slash, z. B. https://chat.example.com
    public_origin: str = "http://127.0.0.1:8795"
    # Unterpfad, unter dem nginx die App ausliefert, z. B. /chatalot (leer = Domain-Wurzel)
    base_path: str = ""
    # Gateway-Adresse (hinter nginx nur lokal)
    bind: str = "127.0.0.1"
    port: int = 8795
    # Interner Port der eigentlichen App
    app_port: int = 17890
    # Interne Plugin-Webserver (Overlays usw.), die ueber /_p/<port>/ erreichbar sind
    plugin_ports: tuple[int, ...] = field(default=(17564, 17566, 17623, 17891, 17897, 17899, 18766))
    # Cookies nur ueber HTTPS senden
    secure_cookies: bool = True
    # Sitzungsdauer in Sekunden (400 Tage, gleitend verlaengert = praktisch nie abgemeldet)
    session_ttl: int = 400 * 24 * 3600  # Browser-Hoechstwert; verlaengert sich bei Nutzung

    @property
    def public_base(self) -> str:
        return f"{self.public_origin}{self.base_path}"


def load_config() -> ServerConfig:
    base_path = _env("GCA_BASE_PATH", "")
    if base_path in {"/", ""}:
        base_path = ""
    else:
        base_path = "/" + base_path.strip("/")
    origin = _env("GCA_PUBLIC_ORIGIN", ServerConfig.public_origin).rstrip("/")
    defaults = ServerConfig()
    return ServerConfig(
        public_origin=origin,
        base_path=base_path,
        bind=_env("GCA_BIND", defaults.bind),
        port=int(_env("GCA_PORT", str(defaults.port)) or defaults.port),
        app_port=int(_env("GCA_APP_PORT", str(defaults.app_port)) or defaults.app_port),
        plugin_ports=_ports(_env("GCA_PLUGIN_PORTS", ",".join(str(p) for p in defaults.plugin_ports))),
        secure_cookies=_env_bool("GCA_SECURE_COOKIES", origin.startswith("https://")),
        session_ttl=int(_env("GCA_SESSION_TTL", str(defaults.session_ttl)) or defaults.session_ttl),
    )


def server_data_dir(app_base: Path) -> Path:
    """Ablage fuer Benutzer, Sitzungen und Overlay-Schluessel (nie in Git)."""
    path = Path(app_base) / "data" / "server"
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def public_url_for_local(path: str) -> str:
    """Oeffentliche URL fuer einen App-Pfad (z. B. OAuth-Callbacks) im Server-Modus."""
    cfg = load_config()
    if not path.startswith("/"):
        path = "/" + path
    return f"{cfg.public_base}{path}"
