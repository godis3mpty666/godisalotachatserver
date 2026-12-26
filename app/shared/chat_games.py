from __future__ import annotations

"""Gemeinsame Helfer fuer Chatspiele (Bombalot, Lauchtaler)."""

import re
import threading
import unicodedata
from typing import Any, Iterable

PLATFORMS = ("twitch", "tiktok", "youtube", "kick")
Key = tuple[str, str]  # (Plattform, normalisierter Name)


def as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on", "ja"}


def norm(name: Any) -> str:
    return " ".join(str(name or "").split()).lstrip("@ ").casefold()


def visible(text: Any) -> str:
    """Ohne unsichtbare Zeichen: Twitch-Clients haengen sie an, um gleiche Nachrichten zu wiederholen."""
    return "".join(c for c in str(text or "") if c != "\u034f" and unicodedata.category(c) not in {"Cf", "Cn", "Co"}).strip()


def fill(template: Any, values: dict[str, Any]) -> str:
    """In einem Durchgang ersetzen, damit Platzhalter in Namen nicht nochmal ersetzt werden."""
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), str(template)).strip()[:430]


def command_rest(commands: Any, text: str) -> str | None:
    """Text hinter einem der Befehle (Komma-Liste), "" ohne weiteren Text, None wenn es keiner ist."""
    text = " ".join(text.split())
    for command in sorted((" ".join(c.split()) for c in str(commands).split(",")), key=len, reverse=True):
        if command and (text + " ").casefold().startswith(command.casefold() + " "):
            return text[len(command):].strip()
    return None


def ignored_names(host: Any, extra: Any) -> set[str]:
    """Eigene Bot-Konten und die eingetragenen Namen."""
    names = {norm(n) for n in str(extra or "").split(",")}
    getter = getattr(host, "platform_settings", None)
    for platform in PLATFORMS if callable(getter) else ():
        cfg = getter(platform) or {}
        names |= {norm(cfg.get(k)) for k in ("bot", "bot_account", "bot_username", "bot_channel_title")}
    return names - {""}


def sender_of(item: dict[str, Any]) -> tuple[Key, str, str] | None:
    """(Schluessel, Anzeigename, Text) einer Chatnachricht oder None."""
    platform = str(item.get("platform") or item.get("source_platform") or "").lower()
    user = " ".join(str(item.get("user") or item.get("username") or "").split()).lstrip("@")
    text = visible(item.get("text"))
    return ((platform, norm(user)), user, text) if platform in PLATFORMS and user and text else None


def say(host: Any, plugin_id: str, platforms: Iterable[str], texts: Iterable[str]) -> None:
    """Texte im Hintergrund der Reihe nach senden."""
    platforms, texts = list(platforms), [t for t in texts if t]
    if host is None or not platforms or not texts:
        return

    def run() -> None:
        for text in texts:
            for platform in platforms:
                try:
                    host.send_platform_message(platform, text, sender=plugin_id)
                except Exception as exc:
                    host.log(plugin_id, f"{platform}: nicht gesendet: {exc}")
    threading.Thread(target=run, daemon=True, name=f"{plugin_id}-chat").start()


# ---- Immer nur ein Spiel gleichzeitig: wer die Buehne hat, muss sie wieder freigeben ----
_stage_lock = threading.Lock()
_stage = ""


def claim_stage(game: str) -> bool:
    global _stage
    with _stage_lock:
        if _stage not in ("", game):
            return False
        _stage = game
        return True


def release_stage(game: str) -> None:
    global _stage
    with _stage_lock:
        if _stage == game:
            _stage = ""


def is_mod(item: dict[str, Any]) -> bool:
    tags = item.get("raw_tags") if isinstance(item.get("raw_tags"), dict) else {}
    raw = item.get("raw") if isinstance(item.get("raw"), dict) else {}
    kinds = {str(b.get("kind") or b.get("id") or "").lower() for b in item.get("badges") or [] if isinstance(b, dict)}
    kinds |= {part.split("/")[0].lower() for part in str(tags.get("badges") or "").split(",")}
    return bool(kinds & {"broadcaster", "owner", "moderator", "mod"}) or any(
        as_bool(v) for v in (tags.get("mod"), raw.get("is_moderator"), raw.get("isChatModerator"), raw.get("isChatOwner")))
