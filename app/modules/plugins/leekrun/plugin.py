from __future__ import annotations

"""Leek Run - Lauchrennen im Chat.

- "!leekrun" oeffnet die Startboxen, mit "!join" laeuft jeder mit (mindestens 2, sonst Absage und Geld zurueck)
- race.py rechnet das Rennen vor, das w3bbrows3r-Element "leekrun" spielt es ab
- Startgeld und Gewinne laufen ueber Lauchtaler (aus = kostenlos)
"""

import importlib.util
import json
import random
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

from shared.chat_games import (PLATFORMS, Key, as_bool, claim_stage, command_rest, fill, ignored_names, is_mod,
                               release_stage, say, sender_of)
from data.paths import data_dir
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin

_spec = importlib.util.spec_from_file_location("leekrun_race", Path(__file__).with_name("race.py"))
race = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(race)

PLUGIN_ID = "leekrun"
STATE_FILE = data_dir(PLUGIN_ID) / "state.json"
ICONS = {"twitch": "🟣", "youtube": "🔴", "kick": "🟢", "tiktok": "🎵"}  # Chat kann keine Logos, nur Emojis
PLUGIN_VERSION = "0.1"
PAGE = "leek-run"
LOOKS = ("happy", "bunny", "love", "rock")
COUNTDOWN = 4.0  # Sekunden 3-2-1 im Overlay, bevor die Rennzeit beginnt


class LeekRunPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"Leek Run ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Lauchrennen im Chat"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._settings: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._rng = random.SystemRandom()
        self._race: dict[str, Any] | None = None
        self._race_end = 0.0
        self._last_hint = 0.0
        self._last_winner: Key | None = None

    # ------------------------------------------------------------------ settings
    def default_settings(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "join_seconds": 60,
            "remind_at": "30, 10",
            "race_seconds": 32,
            "max_runners": 12,
            "chaos": 100,
            "no_repeat_winner": True,
            "cooldown_minutes": 30,
            "cooldown_for_mods": True,
            "everyone_can_start": True,
            "start_command": "!leekrun",
            "join_command": "!join",
            "ignored_users": "nightbot, streamelements, streamlabs, moobot, wizebot, sery_bot",
            "announce_twitch": True,
            "announce_youtube": True,
            "announce_kick": True,
            "announce_tiktok": False,
            "text_open": "🏁 {icon} {user} opens the LEEK RUN! It starts in {time}. Type {command} to race along, entry {cost} Lauchtaler!",
            "text_remind": "⏰ Leek Run starts in {time}! Type {command} to race along, entry {cost} Lauchtaler. Runners so far: {count}",
            "text_go": "🥬 And they're off! {count} leeks are running: {list}",
            "text_result": "🏆 {icon} {winner} wins the Leek Run!",
            "text_prize": "{place} {icon} @{user} wins {amount} Lauchtaler and now has {balance}",
            "text_poor": "{icon} @{user}, the entry fee is {cost} Lauchtaler, but you only have {balance}. Keep chatting to earn more!",
            "text_alone": "🥬 Nobody dared to race against {icon} {user}, so the Leek Run is cancelled. The entry fee is refunded.",
            "text_full": "{icon} @{user}, sorry, all lanes are taken. Be quicker next time!",
            "text_busy": "{icon} @{user}, another game is still running. Try again in a moment!",
            "text_cooldown": "⏳ {icon} @{user}, the leeks are worn out! The next Leek Run is possible in {time}.",
        }

    def settings_schema(self) -> list[dict[str, Any]]:
        def row(tab: str, tab_en: str, key: str, label: str, label_en: str, **extra: Any) -> dict[str, Any]:
            return {"key": key, "tab": tab, "tab_en": tab_en, "label": label, "label_en": label_en, **extra}
        game, chat = ("Rennen", "Race"), ("Chat", "Chat")
        num = lambda lo, hi: {"type": "number", "min": lo, "max": hi}
        return [
            row(*game, "enabled", "Plugin aktiv", "Plugin enabled", type="bool"),
            row(*game, "join_seconds", "Zeit zum Mitmachen (Sekunden)", "Time to join (seconds)", **num(10, 300)),
            row(*game, "remind_at", "Erinnerung im Chat, so viele Sekunden vor dem Start (Komma, leer = keine)", "Chat reminder, this many seconds before the start (comma, empty = none)"),
            row(*game, "race_seconds", "Renndauer ungefähr (Sekunden)", "Race length, roughly (seconds)", **num(15, 90)),
            row(*game, "max_runners", "Höchstens so viele Läufer", "Maximum number of runners", **num(2, 12)),
            row(*game, "chaos", "Chaos in Prozent (0 = keine Hindernisse)", "Chaos in percent (0 = no obstacles)", **num(0, 200)),
            row(*game, "no_repeat_winner", "Niemand gewinnt zweimal hintereinander", "Nobody wins twice in a row", type="bool"),
            row(*game, "cooldown_minutes", "Nur alle so viele Minuten spielbar (0 = keine Sperre)", "Playable only every so many minutes (0 = no limit)", **num(0, 1440)),
            row(*game, "cooldown_for_mods", "Sperre gilt auch für Mods und dich", "The limit also applies to mods and you", type="bool"),
            row(*game, "button_test", "Rennen testen", "Test race", type="button"),
            row(*chat, "start_command", "Befehle zum Starten (Komma)", "Start commands (comma)"),
            row(*chat, "join_command", "Befehle zum Mitlaufen (Komma)", "Join commands (comma)"),
            row(*chat, "everyone_can_start", "Alle dürfen starten (sonst nur Mods und du)", "Everyone may start (otherwise only mods and you)", type="bool"),
            row(*chat, "ignored_users", "Diese Namen spielen nicht mit (Komma)", "These names never play (comma)"),
            *[row(*chat, f"announce_{p}", f"Ansagen im {n}-Chat", f"Announce in {n} chat", type="bool")
              for p, n in (("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"), ("tiktok", "TikTok"))],
            row(*chat, "text_open", "Text beim Öffnen ({icon} {user} {command} {cost} {time})", "Opening text ({icon} {user} {command} {cost} {time})"),
            row(*chat, "text_remind", "Text der Erinnerung ({time} {command} {cost} {count})", "Reminder text ({time} {command} {cost} {count})"),
            row(*chat, "text_go", "Text beim Start ({count} {list})", "Start text ({count} {list})"),
            row(*chat, "text_result", "Text im Ziel ({icon} {winner})", "Finish text ({icon} {winner})"),
            row(*chat, "text_prize", "Text pro Gewinner ({icon} {place} {user} {amount} {balance})", "Text per prize ({icon} {place} {user} {amount} {balance})"),
            row(*chat, "text_poor", "Text bei zu wenig Lauchtalern ({icon} {user} {cost} {balance})", "Text if there are not enough Lauchtaler ({icon} {user} {cost} {balance})"),
            row(*chat, "text_alone", "Text, wenn niemand mitmacht ({icon} {user})", "Text if nobody joins ({icon} {user})"),
            row(*chat, "text_full", "Text, wenn alles voll ist ({icon} {user})", "Text if the race is full ({icon} {user})"),
            row(*chat, "text_busy", "Text, wenn ein anderes Spiel läuft ({icon} {user})", "Text if another game is running ({icon} {user})"),
            row(*chat, "text_cooldown", "Text während der Pause ({icon} {user} {time})", "Text during the pause ({icon} {user} {time})"),
        ]

    def _get(self, key: str) -> Any:
        value = self._settings.get(key)
        return self.default_settings().get(key) if value is None else value

    def _num(self, key: str, low: float, high: float) -> float:
        try:
            return max(low, min(high, float(self._get(key))))
        except (TypeError, ValueError):
            return float(self.default_settings()[key])

    # ------------------------------------------------------------------ lifecycle
    def start(self, settings: dict[str, Any], host: PluginHost) -> None:
        self.stop()
        self._host = host
        self._settings = {**self.default_settings(), **dict(settings or {})}
        try:
            self._race_end = min(time.time(), float(json.loads(STATE_FILE.read_text(encoding="utf-8"))["race_end"]))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if not as_bool(self._get("enabled")):
            self._status("stopped", "Deaktiviert")
            return
        self._stop = threading.Event()
        threading.Thread(target=self._loop, args=(self._stop,), daemon=True, name="leekrun").start()
        self._status("running", "Bereit")

    def stop(self, *args: Any, **kwargs: Any) -> None:
        self._stop.set()
        with self._lock:
            current, self._race = self._race, None
        if current:
            self._refund(current)
            self._show("stop")
            release_stage(PLUGIN_ID)

    def _loop(self, stop: threading.Event) -> None:
        page_ok = False
        while not stop.wait(0.2):
            try:
                page_ok = page_ok or self._create_page()
                self.tick(time.time())
            except Exception as exc:
                self._log(f"Fehler: {exc}")
                stop.wait(5)

    def _status(self, state: str, message: str) -> None:
        if self._host is not None:
            self._host.set_status(PLUGIN_ID, PluginStatus(state, message))

    def _log(self, message: str) -> None:
        if self._host is not None:
            self._host.log(PLUGIN_ID, message)

    # ------------------------------------------------------------------ Chat
    def on_message(self, item: dict[str, Any]) -> None:
        if self._stop.is_set() or not as_bool(self._get("enabled")):
            return
        sender = sender_of(item)
        if sender is None:
            return
        key, user, text = sender
        starts = command_rest(self._get("start_command"), text) is not None
        if not starts and command_rest(self._get("join_command"), text) is None:
            return
        if key[1] in ignored_names(self._host, self._get("ignored_users")):
            return
        now = time.time()
        with self._lock:
            if starts and self._race is not None and self._race["phase"] != "open":
                self._hint("text_busy", key, user, now)
            elif self._race is not None:
                self._join(key, user, now)  # !leekrun waehrend der Anmeldung zaehlt wie !join
            elif starts:
                self._open(key, user, now, is_mod(item))

    def _open(self, key: Key, user: str, now: float, mod: bool) -> None:
        if not mod and not as_bool(self._get("everyone_can_start")):
            return
        pause = self._race_end + self._num("cooldown_minutes", 0, 1440) * 60 - now
        if pause > 3 and (not mod or as_bool(self._get("cooldown_for_mods"))):
            left = int(pause) + 1 if pause <= 60 else -int(-pause // 60) * 60  # ab einer Minute auf volle Minuten aufrunden
            self._hint("text_cooldown", key, user, now, seconds=left, time=self._span(left))
            return
        if not claim_stage(PLUGIN_ID):
            self._hint("text_busy", key, user, now)
            return
        seconds = self._num("join_seconds", 10, 300)
        self._race = {"phase": "open", "until": now + seconds, "runners": [], "starter": key,
                      "remind": [m for m in self._reminders() if m <= seconds - 5]}
        if not self._join(key, user, now):
            self._race = None
            release_stage(PLUGIN_ID)
            return
        self._show("open", seconds=seconds, cost=self._cost(), command=self._command(), runners=self._public())
        self._log(f"Rennen geoeffnet von {key[0]}:{user}")
        self._say({key[0]} | self._live(now), self._text("text_open", icon=ICONS.get(key[0], ""), user=user, cost=self._cost(), seconds=int(seconds), time=self._span(seconds)))

    def _join(self, key: Key, user: str, now: float) -> bool:
        current = self._race
        if current["phase"] != "open" or any(r["key"] == key for r in current["runners"]):
            return False
        if len(current["runners"]) >= int(self._num("max_runners", 2, 12)):
            self._hint("text_full", key, user, now)
            return False
        bank, stake = self._bank(), self._cost()
        if bank:
            bank.ensure(key, user)
            if not bank.spend(key, stake):
                self._hint("text_poor", key, user, now, cost=stake, balance=bank.balance(key))
                return False
        self._add(key, user, stake)
        if len(current["runners"]) > 1:
            self._show("join", seconds=max(1, current["until"] - now), cost=stake, command=self._command(), runners=self._public())
        return True

    def _add(self, key: Key | None, name: str, stake: int = 0) -> None:
        runners = self._race["runners"]
        used = [r["look"] for r in runners]
        look = min(self._rng.sample(LOOKS, len(LOOKS)), key=used.count)  # Aussehen gleichmaessig mischen
        runners.append({"key": key, "name": name, "stake": stake, "look": look})

    def _public(self) -> list[dict[str, str]]:
        return [{"name": r["name"], "platform": r["key"][0] if r["key"] else "", "look": r["look"]} for r in self._race["runners"]]

    # ------------------------------------------------------------------ Ablauf
    def tick(self, now: float) -> None:
        with self._lock:
            current = self._race
            if current is None:
                return
            if now < current["until"]:
                self._remind(current, current["until"] - now)
                return
            if current["phase"] == "open":
                self._go(now)
            elif current["phase"] == "run":
                self._finish(now)
            else:  # Siegerehrung vorbei
                self._race = None
                release_stage(PLUGIN_ID)

    def _reminders(self) -> list[int]:
        """Sekunden vor dem Start, groesste zuerst."""
        parts = str(self._get("remind_at")).replace(";", ",").split(",")
        return sorted({int(p) for p in parts if p.strip().isdigit() and int(p) > 0}, reverse=True)

    @staticmethod
    def _span(seconds: float) -> str:
        minutes, rest = divmod(int(round(seconds)), 60)
        words = [f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in ((minutes, "minute"), (rest, "second")) if n]
        return " ".join(words) or "0 seconds"

    def _remind(self, current: dict[str, Any], left: float) -> None:
        marks = current.get("remind") or []
        if current["phase"] != "open" or not marks or left > marks[0]:
            return
        mark = marks[0]
        current["remind"] = [m for m in marks if m < left]  # verpasste Marken nicht nachholen
        self._say(self._crowd() | self._live(time.time()), self._text("text_remind", time=self._span(mark), seconds=mark, cost=self._cost(), count=len(current["runners"])))

    def _go(self, now: float) -> None:
        current = self._race
        if len(current["runners"]) < 2:
            self._refund(current)
            self._say(self._crowd(), self._text("text_alone", **self._who(current["runners"][0] if current["runners"] else None)))
            self._log("Rennen abgesagt: nur ein Laeufer")
            self._race = None
            self._show("stop")
            release_stage(PLUGIN_ID)
            return
        runners = current["runners"]
        self._rng.shuffle(runners)
        script = race.simulate(self._rng, len(runners), self._num("race_seconds", 15, 90), self._num("chaos", 0, 200) / 100)
        order = race.ranking(script)
        champion = runners[order[0]]["key"]
        if as_bool(self._get("no_repeat_winner")) and champion is not None and champion == self._last_winner:
            script[order[0]], script[order[1]] = script[order[1]], script[order[0]]  # Lauf mit dem Zweiten tauschen
            order = race.ranking(script)
        current.update(phase="run", order=order, until=now + COUNTDOWN + max(r["fin"] for r in script) + 1.2)
        self._show("go", countdown=COUNTDOWN, runners=[{**p, **s} for p, s in zip(self._public(), script)])
        self._log(f"Rennen gestartet mit {len(runners)} Laeufern")
        if not current.get("demo"):
            self._say(self._crowd(), self._text("text_go", count=len(runners), list=", ".join("{icon} {user}".format(**self._who(r)) for r in runners)))

    def _finish(self, now: float) -> None:
        current = self._race
        ranked = [current["runners"][i] for i in current["order"]]
        self._last_winner = ranked[0]["key"] if not current.get("demo") else self._last_winner
        prizes = self._pay(ranked, current)
        self._show("result", order=[{"i": i, "prize": prizes.get(n, (0, 0))[0]} for n, i in enumerate(current["order"])])
        self._log(f"Rennen gewonnen von {ranked[0]['name']}")
        if not current.get("demo"):
            parts = [self._text("text_prize", place=("🥇", "🥈", "🥉")[n], **self._who(ranked[n]), amount=amount, balance=balance)
                     for n, (amount, balance) in prizes.items()]
            self._say(self._crowd(), self._text("text_result", icon=self._who(ranked[0])["icon"], winner=ranked[0]["name"]), " · ".join(parts))
            self._race_end = now
            self._save_state()
        current.update(phase="podium", until=now + 11)

    # ------------------------------------------------------------------ Lauchtaler
    def _bank(self) -> Any:
        getter = getattr(self._host, "get_plugin", None)
        bank = getter("lauchtaler") if callable(getter) else None
        return bank if getattr(bank, "active", False) else None

    def _cost(self) -> int:
        bank = self._bank()
        return bank.amount("leek_cost") if bank else 0

    def _refund(self, current: dict[str, Any]) -> None:
        bank = self._bank()
        if bank and current["phase"] != "podium":
            for r in current["runners"]:
                if r["key"] and r["stake"]:
                    bank.add(r["key"], r["stake"])

    def _pay(self, ranked: list[dict[str, Any]], current: dict[str, Any]) -> dict[int, tuple[int, int]]:
        """Topf = (Startgeld + Zuschuss) je Lauch, verteilt auf die ersten Plaetze."""
        bank = self._bank()
        if not bank or current.get("demo"):
            return {}
        pot = len(ranked) * (bank.amount("leek_cost") + bank.amount("leek_bonus"))
        shares = (50, 30, 20)[:max(1, min(3, len(ranked) - 1))]
        prizes = {}
        for n, share in enumerate(shares):
            amount = pot * share // sum(shares)
            if ranked[n]["key"] and amount:
                prizes[n] = (amount, bank.add(ranked[n]["key"], amount))
        return prizes

    # ------------------------------------------------------------------ Ausgabe
    def _command(self) -> str:
        return str(self._get("join_command")).split(",")[0].strip()

    def _text(self, key: str, **values: Any) -> str:
        return fill(self._get(key), {"command": self._command(), **values})

    def _hint(self, text: str, key: Key, user: str, now: float, **values: Any) -> None:
        if now - self._last_hint >= 5:
            self._last_hint = now
            self._say({key[0]}, self._text(text, icon=ICONS.get(key[0], ""), user=user, **values))

    @staticmethod
    def _who(runner: dict[str, Any] | None) -> dict[str, str]:
        key = runner["key"] if runner else None
        return {"icon": ICONS.get(key[0], "") if key else "", "user": runner["name"] if runner else ""}

    def _save_state(self) -> None:
        """Ende des letzten Rennens merken, damit die Sperre einen Neustart uebersteht."""
        try:
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"race_end": self._race_end}), encoding="utf-8")
            tmp.replace(STATE_FILE)
        except OSError as exc:
            self._log(f"Rennzeit nicht gespeichert: {exc}")

    def _live(self, now: float) -> set[str]:
        """Plattformen, auf denen gerade gestreamt wird: dort sollen alle vom Rennen erfahren."""
        metrics = getattr(getattr(self._host, "state", None), "metrics", {}) or {}
        return {p for p, m in list(metrics.items()) if m.get("is_live") is True and now - float(m.get("is_live_ts") or 0) < 180}

    def _crowd(self) -> set[str]:
        return {r["key"][0] for r in self._race["runners"] if r["key"]}

    def _say(self, platforms: set[str], *texts: str) -> None:
        say(self._host, PLUGIN_ID, [p for p in PLATFORMS if p in platforms and as_bool(self._get(f"announce_{p}"))], texts)

    def _w3b(self) -> Any:
        getter = getattr(self._host, "get_plugin", None)
        return getter("w3brows3r") if callable(getter) else None

    def _show(self, phase: str, **data: Any) -> None:
        w3b = self._w3b()
        if w3b is not None:
            w3b.game_event("leekrun", phase, data=data)

    def _create_page(self) -> bool:
        """Overlay-Seite einmalig anlegen; ist sie da, bleibt sie unangetastet."""
        w3b = self._w3b()
        if w3b is None or getattr(w3b, "_server", None) is None:
            return False
        if not any("leekrun" in p["types"] for p in w3b.page_urls()) and not w3b.page(PAGE):
            w3b.save_page({"slug": PAGE, "name": "Leek Run", "width": 1920, "height": 1080, "backgroundOpacity": 100, "elements": [
                {"type": "leekrun", "name": "Leek Run", "x": 0, "y": 520, "w": 1920, "h": 560, "visibility": "static", "leekrun": {}}]})
            self._log("w3bbrows3r-Seite Leek Run angelegt")
        return True

    # ------------------------------------------------------------------ Test-Knopf
    def on_settings_button(self, key: str, host: PluginHost | None = None, parent: Any = None) -> tuple[bool, str]:
        if key != "button_test":
            return False, "Unknown action"
        w3b = self._w3b()
        pages = [p for p in w3b.page_urls() if "leekrun" in p["types"]] if w3b is not None else []
        if not pages or self._stop.is_set():
            return False, "No w3bbrows3r page with a leek race found. Please enable the plugin first."
        with self._lock:
            if self._race is not None or not claim_stage(PLUGIN_ID):
                return False, "A game is already running"
            self._race = {"phase": "open", "until": time.time() + 9, "runners": [], "starter": None, "demo": True}
        webbrowser.open(pages[0]["url"], new=2)  # der Server reicht den Link an den Browser des Nutzers weiter

        def run() -> None:
            time.sleep(2.5)  # Zeit zum Laden der Seite
            guests = (("twitch", "Anna"), ("tiktok", "MaxMuster"), ("youtube", "Lena"), ("kick", "Kiwi_22"), ("twitch", "Porree_Paul"), ("tiktok", "leeklover"))
            for n, (platform, name) in enumerate(guests):
                with self._lock:
                    if self._race is None or self._race["phase"] != "open":
                        return
                    self._add((platform, name.casefold()), name)
                    self._show("join" if n else "open", seconds=6.5, command=self._command(), runners=self._public())
                time.sleep(0.8)
        threading.Thread(target=run, daemon=True, name="leekrun-test").start()
        return True, "Test race running, the overlay opens in a new tab"

    # ------------------------------------------------------------------ snapshots
    def runtime_snapshot(self) -> dict[str, Any]:
        current = self._race
        return {"version": PLUGIN_VERSION, "phase": current["phase"] if current else "", "runners": len(current["runners"]) if current else 0}

    state_snapshot = runtime_snapshot


def create_plugin() -> LeekRunPlugin:
    return LeekRunPlugin()
