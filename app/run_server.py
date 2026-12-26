"""Server-Start und Verwaltung fuer godisalotachat (Linux).

Befehle:
  python run_server.py serve                 App + Login-Gateway starten
  python run_server.py adduser <name>        Benutzer anlegen / Passwort setzen
  python run_server.py deluser <name>        Benutzer loeschen
  python run_server.py users                 Benutzer auflisten
  python run_server.py overlay-token [label] Overlay-Schluessel fuer OBS erzeugen
  python run_server.py overlay-tokens        Overlay-Links anzeigen
  python run_server.py revoke-token <label|schluessel>
  python run_server.py setup-link <name>        Einmal-Link (24 h): Passwort im Browser festlegen
  python run_server.py first-login <name>       Einmal-Zugang fuer das erste Konto (nur solange es keins gibt)
  python run_server.py pair-device <geraet> [benutzer]  Geraet koppeln (z. B. Gaming-PC), gibt Adresse aus
  python run_server.py devices                  Gekoppelte Geraete mit letztem Kontakt
  python run_server.py revoke-device <geraet>   Geraet entkoppeln
  python run_server.py set-owner <name>         Konto, dem alle vorhandenen Daten gehoeren
"""
from __future__ import annotations

import getpass
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("GCA_SERVER_MODE", "1")

from core.server.auth import AuthStore  # noqa: E402
from core.server.config import load_config, load_env_file, server_data_dir  # noqa: E402

load_env_file(ROOT / "deploy" / "godisalotachat.env")


def _store() -> AuthStore:
    cfg = load_config()
    return AuthStore(server_data_dir(ROOT), cfg.session_ttl)


def _read_password() -> str:
    if not sys.stdin.isatty():
        # Fuer Skripte: Passwort ueber stdin (eine Zeile), nie als Argument.
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Passwort: ")
    second = getpass.getpass("Passwort wiederholen: ")
    if first != second:
        raise SystemExit("Passwoerter stimmen nicht ueberein.")
    return first


def cmd_serve() -> None:
    from core.server.gateway import start_gateway
    from core.runtime.webbased_server import run

    cfg = load_config()
    store = _store()
    httpd, gw = start_gateway(cfg, store)
    threading.Thread(target=httpd.serve_forever, daemon=True, name="gca-gateway").start()
    print(f"Gateway: http://{cfg.bind}:{cfg.port}{cfg.base_path}/  ->  oeffentlich {cfg.public_base}/", flush=True)
    if not store.has_users():
        print("WARNUNG: Noch kein Benutzer angelegt -> python run_server.py adduser <name>", flush=True)
    run(str(ROOT), open_browser=False)


def cmd_adduser(name: str) -> None:
    store = _store()
    existed = name in store.users()
    store.set_password(name, _read_password())
    print(("Passwort geaendert fuer " if existed else "Benutzer angelegt: ") + name)


def cmd_overlay_tokens() -> None:
    cfg = load_config()
    tokens = _store().overlay_tokens()
    if not tokens:
        print("Keine Overlay-Schluessel. Der Standard-Schluessel entsteht beim ersten Start.")
    for token, meta in tokens.items():
        print(f"{meta.get('label', '?'):<12} {cfg.public_base}/_o/{token}/")


def main(argv: list[str]) -> int:
    if not argv or argv[0] in {"-h", "--help", "help"}:
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == "serve":
            cmd_serve()
        elif cmd in {"adduser", "passwd"} and args:
            cmd_adduser(args[0])
        elif cmd == "deluser" and args:
            print("Geloescht." if _store().delete_user(args[0]) else "Benutzer nicht gefunden.")
        elif cmd == "users":
            for name, meta in _store().users().items():
                print(name)
        elif cmd == "overlay-token":
            cfg = load_config()
            token = _store().create_overlay_token(args[0] if args else "OBS")
            print(f"{cfg.public_base}/_o/{token}/")
        elif cmd == "overlay-tokens":
            cmd_overlay_tokens()
        elif cmd == "setup-link" and args:
            cfg = load_config()
            store = _store()
            if args[0] not in store.users():
                raise ValueError(f"Benutzer {args[0]} existiert nicht (erst adduser oder set-owner)")
            print(f"{cfg.public_base}/_gca/setup?t={store.create_setup_token(args[0])}")
            print("Gueltig 24 Stunden, nur einmal verwendbar.")
        elif cmd == "first-login" and args:
            store = _store()
            password, token = store.create_first_login(args[0])
            store.set_owner(args[0].strip())
            base = load_config().public_base
            print(f"URL={base}/\nUSER={args[0].strip()}\nPASSWORD={password}\nLINK={base}/_gca/setup?t={token}")
        elif cmd == "pair-device" and args:
            cfg = load_config()
            store = _store()
            user = args[1] if len(args) > 1 else (store.owner() or next(iter(store.users()), ""))
            token = store.create_device(user, args[0])
            print(f"Geraet '{args[0]}' gekoppelt mit Konto '{user}'.")
            print(f"Geraete-Adresse: {cfg.public_base}/_d/{token}/desktop-chat")
        elif cmd == "devices":
            import time as _t
            for meta in _store().devices().values():
                seen = _t.strftime("%Y-%m-%d %H:%M", _t.localtime(meta["last_seen"])) if meta.get("last_seen") else "nie"
                print(f"{meta.get('name', '?'):<16} Konto={meta.get('user')}  zuletzt={seen}  IP={meta.get('last_ip') or '-'}")
        elif cmd == "revoke-device" and args:
            print(f"{_store().revoke_device(args[0])} Geraet(e) entkoppelt.")
        elif cmd == "set-owner" and args:
            store = _store()
            if args[0] not in store.users():
                raise ValueError(f"Benutzer {args[0]} existiert nicht")
            store.set_owner(args[0])
            print(f"Alle vorhandenen Daten gehoeren jetzt dem Konto {args[0]}.")
        elif cmd == "revoke-token" and args:
            print(f"{_store().revoke_overlay_token(args[0])} Schluessel widerrufen.")
        else:
            print(__doc__)
            return 2
    except ValueError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
