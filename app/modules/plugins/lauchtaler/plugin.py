from __future__ import annotations

"""Lauchtaler - dauerhafte Punkte fuer alle Chatspiele.

Spiele holen sich dieses Plugin ueber host.get_plugin("lauchtaler") und nutzen
amount(), ensure(), balance(), spend(), take() und add(). Konten gelten je Plattform und Name.
"""

import json
import os
import threading
import time
from typing import Any

from data.paths import data_dir
from shared.chat_games import PLATFORMS, Key, as_bool, command_rest, fill, ignored_names, say, sender_of
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin

PLUGIN_ID = "lauchtaler"
PLUGIN_VERSION = "0.1"
ACCOUNTS_FILE = data_dir(PLUGIN_ID) / "accounts.json"


class LauchtalerPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"Lauchtaler ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Punktesystem für alle Chatspiele"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._settings: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._accounts: dict[str, dict[str, Any]] = {}
        self._earned_at: dict[str, float] = {}
        self._asked_at: dict[str, float] = {}
        self._dirty = False
        self._running = False

    # ------------------------------------------------------------------ settings
    def default_settings(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "welcome_amount": 100,
            "message_amount": 2,
            "message_seconds": 30,
            "bomb_start_cost": 25,
            "bomb_loss": 50,
            "bomb_win": 15,
            "bomb_starter_win": 50,
            "leek_cost": 10,
            "leek_bonus": 5,
            "mate_feed": 2,
            "mate_train": 5,
            "mate_rescue": 5,
            "mate_streak": 5,
            "mate_stake": 20,
            "balance_command": "!lauchtaler, !taler",
            "top_command": "!toptaler",
            "ignored_users": "nightbot, streamelements, streamlabs, moobot, wizebot, sery_bot",
            "announce_welcome": True,
            "announce_twitch": True,
            "announce_youtube": True,
            "announce_kick": True,
            "announce_tiktok": False,
            "text_welcome": "🥬 Welcome @{user}! You get {amount} Lauchtaler and can play right away: !bomb @name",
            "text_balance": "🥬 @{user}, you have {balance} Lauchtaler.",
            "text_top": "🥬 Top Lauchtaler: {list}",
        }

    def settings_schema(self) -> list[dict[str, Any]]:
        def row(tab: str, tab_en: str, key: str, label: str, label_en: str, **extra: Any) -> dict[str, Any]:
            return {"key": key, "tab": tab, "tab_en": tab_en, "label": label, "label_en": label_en, **extra}
        earn, bomb, chat = ("Verdienen", "Earning"), ("Hot Bomb", "Hot Bomb"), ("Chat", "Chat")
        num = {"type": "number", "min": 0, "max": 1000000}
        return [
            row(*earn, "enabled", "Lauchtaler aktiv (aus = alle Spiele kostenlos)", "Lauchtaler enabled (off = all games are free)", type="bool"),
            row(*earn, "welcome_amount", "Einmalig für die allererste Nachricht", "One-time bonus for the very first message", **num),
            row(*earn, "message_amount", "Pro weitere Nachricht", "Per further message", **num),
            row(*earn, "message_seconds", "Höchstens einmal alle (Sekunden), gegen Spam", "At most once every (seconds), against spam", **num),
            row(*bomb, "bomb_start_cost", "Kosten, um eine Runde zu starten", "Cost to start a round", **num),
            row(*bomb, "bomb_loss", "Abzug, wenn die Bombe bei jemandem explodiert", "Loss when the bomb explodes on someone", **num),
            row(*bomb, "bomb_win", "Gewinn für alle, die sie losgeworden sind", "Reward for everyone who got rid of it", **num),
            row(*bomb, "bomb_starter_win", "Gewinn für den, der gestartet hat (Kosten sind schon weg)", "Reward for the starter (cost already paid)", **num),
            row("Leek Run", "Leek Run", "leek_cost", "Startgeld pro Läufer", "Entry fee per runner", **num),
            row("Leek Run", "Leek Run", "leek_bonus", "Zuschuss in den Topf pro Lauch (Topf: 50 % / 30 % / 20 % für Platz 1 bis 3)", "Bonus added to the pot per leek (pot: 50% / 30% / 20% for places 1 to 3)", **num),
            row("Leekmates", "Leekmates", "mate_feed", "Füttern kostet", "Feeding costs", **num),
            row("Leekmates", "Leekmates", "mate_train", "Training kostet", "Training costs", **num),
            row("Leekmates", "Leekmates", "mate_rescue", "Belohnung für einen schnell beantworteten Hilferuf", "Reward for quickly answering a call for help", **num),
            row("Leekmates", "Leekmates", "mate_streak", "Belohnung pro Stream in Folge (höchstens 5-fach)", "Reward per stream in a row (at most 5 times)", **num),
            row("Leekmates", "Leekmates", "mate_stake", "Einsatz pro Lauch in der Arena (der Sieger bekommt beide)", "Stake per leek in the arena (the winner takes both)", **num),
            row(*chat, "balance_command", "Befehle für den Kontostand (Komma)", "Balance commands (comma)"),
            row(*chat, "top_command", "Befehl für die Bestenliste", "Leaderboard command"),
            row(*chat, "ignored_users", "Diese Namen bekommen nichts (Komma)", "These names earn nothing (comma)"),
            row(*chat, "announce_welcome", "Startguthaben im Chat ansagen", "Announce the welcome bonus in chat", type="bool"),
            *[row(*chat, f"announce_{p}", f"Nachrichten im {n}-Chat", f"Messages in {n} chat", type="bool")
              for p, n in (("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"), ("tiktok", "TikTok"))],
            row(*chat, "text_welcome", "Text Startguthaben ({user} {amount} {balance})", "Welcome text ({user} {amount} {balance})"),
            row(*chat, "text_balance", "Text Kontostand ({user} {balance})", "Balance text ({user} {balance})"),
            row(*chat, "text_top", "Text Bestenliste ({list})", "Leaderboard text ({list})"),
        ]

    def _get(self, key: str) -> Any:
        value = self._settings.get(key)
        return self.default_settings().get(key) if value is None else value

    def amount(self, key: str) -> int:
        try:
            return max(0, int(float(self._get(key))))
        except (TypeError, ValueError, OverflowError):
            return int(self.default_settings()[key])

    # ------------------------------------------------------------------ lifecycle
    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self.stop()
        self._host = host
        self._settings = {**self.default_settings(), **dict(settings or {})}
        if not as_bool(self._get("enabled")):
            self._status("stopped", "Deaktiviert")
            return
        self._load()
        self._running = True
        self._stop = threading.Event()
        threading.Thread(target=self._loop, args=(self._stop,), daemon=True, name="lauchtaler").start()
        self._report()

    def stop(self, *args: Any, **kwargs: Any) -> None:
        self._stop.set()
        self._running = False
        self._save()

    def _loop(self, stop: threading.Event) -> None:
        while not stop.wait(5):
            try:
                self._save()
            except OSError as exc:
                self._status("error", f"Speichern fehlgeschlagen: {exc}")

    def _status(self, state: str, message: str) -> None:
        if self._host is not None:
            self._host.set_status(PLUGIN_ID, PluginStatus(state, message))

    def _report(self) -> None:
        self._status("running", f"{len(self._accounts)} accounts")

    # ------------------------------------------------------------------ Speicher
    def _load(self) -> None:
        """Haupt- oder Sicherungsdatei. Sind beide kaputt, startet das Plugin nicht und ueberschreibt nichts."""
        backup = ACCOUNTS_FILE.with_suffix(".bak.json")
        found = [f for f in (ACCOUNTS_FILE, backup) if f.exists()]
        for file in found:
            try:
                accounts = {str(k): {**v, "points": max(0, int(v["points"]))} for k, v in json.loads(file.read_text(encoding="utf-8")).items()}
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                if self._host is not None:
                    self._host.log(PLUGIN_ID, f"{file.name} nicht lesbar: {exc}")
                continue
            if file is backup and ACCOUNTS_FILE.exists():
                ACCOUNTS_FILE.replace(ACCOUNTS_FILE.with_suffix(f".corrupt-{int(time.time())}.json"))
            self._accounts = accounts
            if file is ACCOUNTS_FILE:
                self._write(backup)
            return
        if found:
            raise RuntimeError("Kontodateien nicht lesbar, bitte data/lauchtaler pruefen")
        self._accounts = {}

    def _write(self, file: Any) -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(self._accounts, fh, ensure_ascii=False, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        tmp.replace(file)

    def _save(self) -> None:
        with self._lock:
            if self._dirty:
                self._write(ACCOUNTS_FILE)
                self._dirty = False

    # ------------------------------------------------------------------ Kasse (fuer Spiele)
    @property
    def active(self) -> bool:
        return self._running

    def balance(self, key: Key) -> int:
        with self._lock:
            return int(self._accounts.get(":".join(key), {}).get("points", 0))

    def ensure(self, key: Key, name: str) -> bool:
        """Konto beim allerersten Schreiben anlegen. True, wenn es neu ist."""
        with self._lock:
            account = self._accounts.get(":".join(key))
            if account is not None:
                account["name"] = name
                return False
            bonus = self.amount("welcome_amount")
            self._accounts[":".join(key)] = {"name": name, "points": bonus, "since": int(time.time())}
            self._dirty = True
            self._save()
        self._report()
        if bonus and as_bool(self._get("announce_welcome")):
            self._say(key[0], "text_welcome", user=name, amount=bonus, balance=bonus)
        return True

    def _change(self, key: Key, delta: int, save: bool = True) -> int:
        account = self._accounts[":".join(key)]
        account["points"] = max(0, int(account["points"]) + delta)
        self._dirty = True
        if save:
            self._save()
        return account["points"]

    def spend(self, key: Key, amount: int) -> bool:
        """Nur abbuchen, wenn genug da ist."""
        with self._lock:
            if self.balance(key) < amount:
                return False
            if amount:
                self._change(key, -amount)
            return True

    def take(self, key: Key, amount: int) -> int:
        """Bis zu amount abziehen, nie unter 0. Ohne Konto passiert nichts."""
        with self._lock:
            taken = min(amount, self.balance(key))
            if taken:
                self._change(key, -taken)
            return taken

    def add(self, key: Key, amount: int) -> int:
        with self._lock:
            return self._change(key, amount) if ":".join(key) in self._accounts else 0

    # ------------------------------------------------------------------ Chat
    def on_message(self, item: dict[str, Any]) -> None:
        sender = sender_of(item) if self._running else None
        if sender is None or sender[0][1] in ignored_names(self._host, self._get("ignored_users")):
            return
        key, user, text = sender
        account, now = ":".join(key), time.time()
        new = self.ensure(key, user)
        if command_rest(self._get("balance_command"), text) is not None:
            if now - self._asked_at.get(account, 0) >= 5:
                self._asked_at[account] = now
                self._say(key[0], "text_balance", user=user, balance=self.balance(key))
        elif command_rest(self._get("top_command"), text) is not None:
            if now - self._asked_at.get("top", 0) >= 15:
                self._asked_at["top"] = now
                self._say(key[0], "text_top", list=self.top(5))
        elif not new and not text.startswith("!") and now - self._earned_at.get(account, 0) >= self.amount("message_seconds"):
            self._earned_at[account] = now
            with self._lock:
                self._change(key, self.amount("message_amount"), save=False)

    def top(self, count: int) -> str:
        with self._lock:
            best = sorted(self._accounts.values(), key=lambda a: -a["points"])[:count]
        return " · ".join(f"{i}. {a.get('name', '?')} {a['points']}" for i, a in enumerate(best, 1)) or "nobody yet"

    def _say(self, platform: str, text_key: str, **values: Any) -> None:
        if as_bool(self._get(f"announce_{platform}")):
            say(self._host, PLUGIN_ID, [platform], [fill(self._get(text_key), values)])

    # ------------------------------------------------------------------ Dashboard
    def on_settings_button(self, key: str, host: PluginHost | None = None, parent: Any = None) -> tuple[bool, str]:
        if key != "button_top":
            return False, "Unknown action"
        return (True, self.top(20)) if self._running else (False, "Please enable Lauchtaler first.")

    def runtime_snapshot(self) -> dict[str, Any]:
        return {"version": PLUGIN_VERSION, "accounts": len(self._accounts)}

    state_snapshot = runtime_snapshot


def create_plugin() -> LauchtalerPlugin:
    return LauchtalerPlugin()
