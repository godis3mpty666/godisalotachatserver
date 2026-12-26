from __future__ import annotations

"""Bombalot - "Heisse Bombe" fuer den Chat.

- "!bomb @name" wirft die Bombe jemandem zu, der wirft sie mit "!throw @name" weiter
- Einsatz, Verlust und Gewinn laufen ueber das Plugin Lauchtaler (aus = kostenlos)
- alles ist Zufall: Zuendzeit, ab wann sie rot glueht, Flugbahn und Landeplatz (Overlay)
- startet auf Wunsch auch von selbst, wenn der Chat waehrend eines Streams ruhig wird
- Anzeige: Element "Bombe" in w3bbrows3r; die Seite wird beim ersten Start angelegt und
  danach nie ueberschrieben. Das Overlay erfaehrt nie, wie lange die Runde noch dauert.
"""

import json
import random
import re
import threading
import time
import webbrowser
from typing import Any

from data.paths import data_dir
from shared.chat_games import PLATFORMS, Key, as_bool, claim_stage, command_rest, fill, ignored_names, norm, release_stage, say, sender_of
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin

PLUGIN_ID = "bombalot"
PLUGIN_VERSION = "0.1"
STATE_FILE = data_dir(PLUGIN_ID) / "state.json"
MAX_FUSE = 600


class BombalotPlugin(ProviderPlugin):
    plugin_id = PLUGIN_ID
    display_name = f"Bombalot ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Heiße Bombe im Chat mit w3bbrows3r-Alerts"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._settings: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._rng = random.SystemRandom()
        self._players: dict[Key, tuple[str, float]] = {}  # (Plattform, Name) -> Anzeigename, zuletzt aktiv
        self._last_chat = 0.0
        self._last_end = 0.0  # fuer die Automatik, zaehlt auch ab dem Laden
        self._round_end = 0.0  # fuer die Pause, zaehlt nur nach echten Runden
        self._last_note = 0.0
        self._last_hint = 0.0
        self._round: dict[str, Any] | None = None
        self._testing = False
        self._state: dict[str, Any] = {"pages_created": False, "losses": {}}

    # ------------------------------------------------------------------ settings
    def default_settings(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "auto_enabled": True,
            "auto_quiet_minutes": 4,
            "auto_pause_minutes": 20,
            "min_players": 2,
            "active_minutes": 30,
            "start_command": "!bomb, !start bomb, !start bombe",
            "pass_command": "!throw",
            "everyone_can_start": True,
            "cooldown_seconds": 60,
            "fuse_min": 20,
            "fuse_max": 90,
            "hop_seconds": 0,
            "ignored_users": "nightbot, streamelements, streamlabs, moobot, wizebot, sery_bot",
            "announce_twitch": True,
            "announce_youtube": True,
            "announce_kick": True,
            "announce_tiktok": False,
            "text_start": "💣 {from} throws the bomb to @{user}! Quick, pass it on: {command} @name",
            "text_pass": "💣 {from} ➜ @{user}! Throw it on: {command} @name",
            "text_unknown": "@{user}, that person isn't active in chat right now. Pick someone who has been chatting.",
            "text_alone": "@{user}, nobody else is active in chat right now. Just say something to join the game!",
            "text_running": "@{user}, the bomb is already in play. {holder} has it right now.",
            "text_cooldown": "@{user}, short break! The next bomb is ready in {seconds}s.",
            "text_busy": "@{user}, another game is still running. Try again in a moment!",
            "text_poor": "@{user}, starting a game costs {cost} Lauchtaler, but you only have {balance}. Keep chatting to earn more!",
            "text_boom_lost": "💥 BOOM! {user} blew up, loses {lost} Lauchtaler and now has {balance}.",
            "text_win": "@{user} wins {amount} Lauchtaler and now has {balance}",
            "text_refund": "Nobody threw the bomb, so @{user} gets the {cost} Lauchtaler back.",
            "text_boom": "💥 BOOM! {user} blew up (total: {count}×)",
        }

    def settings_schema(self) -> list[dict[str, Any]]:
        def row(tab: str, tab_en: str, key: str, label: str, label_en: str, **extra: Any) -> dict[str, Any]:
            return {"key": key, "tab": tab, "tab_en": tab_en, "label": label, "label_en": label_en, **extra}
        game, chat, page = ("Spiel", "Game"), ("Chat", "Chat"), ("w3bbrows3r", "w3bbrows3r")
        num = lambda lo, hi: {"type": "number", "min": lo, "max": hi}
        return [
            row(*game, "enabled", "Plugin aktiv", "Plugin enabled", type="bool"),
            row(*game, "auto_enabled", "Von selbst starten, wenn der Chat ruhig ist (nur live)", "Start by itself when chat is quiet (live only)", type="bool"),
            row(*game, "auto_quiet_minutes", "Ruhig heißt: keine Nachricht seit (Minuten)", "Quiet means: no message for (minutes)", **num(1, 60)),
            row(*game, "auto_pause_minutes", "Mindestpause zwischen automatischen Runden (Minuten)", "Minimum pause between automatic rounds (minutes)", **num(1, 240)),
            row(*game, "min_players", "Mindestanzahl Mitspieler", "Minimum number of players", **num(2, 20)),
            row(*game, "active_minutes", "Mitspieler ist, wer geschrieben hat in den letzten (Minuten)", "Players are chatters from the last (minutes)", **num(5, 240)),
            row(*game, "fuse_min", "Zündzeit mindestens (Sekunden)", "Fuse at least (seconds)", **num(10, MAX_FUSE)),
            row(*game, "fuse_max", "Zündzeit höchstens (Sekunden)", "Fuse at most (seconds)", **num(10, MAX_FUSE)),
            row(*game, "hop_seconds", "Bombe springt weiter, wenn niemand reagiert (Sekunden, 0 = nie)", "Bomb jumps on if the holder does nothing (seconds, 0 = never)", **num(0, MAX_FUSE)),
            row(*chat, "start_command", "Befehle zum Starten (Komma)", "Start commands (comma)"),
            row(*chat, "pass_command", "Befehle zum Werfen (Komma)", "Throw commands (comma)"),
            row(*chat, "everyone_can_start", "Alle dürfen starten (sonst nur Mods und du)", "Everyone may start (otherwise only mods and you)", type="bool"),
            row(*chat, "cooldown_seconds", "Pause zwischen Runden, außer für Mods und dich (Sekunden)", "Pause between rounds, except for mods and you (seconds)", **num(0, 3600)),
            row(*chat, "ignored_users", "Diese Namen spielen nicht mit (Komma)", "These names never play (comma)"),
            *[row(*chat, f"announce_{p}", f"Ansagen im {n}-Chat", f"Announce in {n} chat", type="bool")
              for p, n in (("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"), ("tiktok", "TikTok"))],
            row(*chat, "text_start", "Text beim Start ({from} {user} {command})", "Start text ({from} {user} {command})"),
            row(*chat, "text_pass", "Text beim Werfen ({from} {user} {command})", "Throw text ({from} {user} {command})"),
            row(*chat, "text_unknown", "Text, wenn das Ziel nicht aktiv ist ({user})", "Text if the target is not active ({user})"),
            row(*chat, "text_alone", "Text, wenn Mitspieler fehlen ({user})", "Text if players are missing ({user})"),
            row(*chat, "text_running", "Text, wenn schon eine Runde läuft ({user} {holder})", "Text if a round is already running ({user} {holder})"),
            row(*chat, "text_cooldown", "Text während der Pause ({user} {seconds})", "Text during the pause ({user} {seconds})"),
            row(*chat, "text_busy", "Text, wenn ein anderes Spiel läuft ({user})", "Text if another game is running ({user})"),
            row(*chat, "text_poor", "Text bei zu wenig Lauchtalern ({user} {cost} {balance})", "Text if there are not enough Lauchtaler ({user} {cost} {balance})"),
            row(*chat, "text_boom_lost", "Text bei der Explosion mit Verlust ({user} {lost} {balance} {count})", "Explosion text with loss ({user} {lost} {balance} {count})"),
            row(*chat, "text_boom", "Text bei der Explosion ohne Verlust ({user} {count})", "Explosion text without loss ({user} {count})"),
            row(*chat, "text_win", "Text pro Gewinner ({user} {amount} {balance})", "Text per winner ({user} {amount} {balance})"),
            row(*chat, "text_refund", "Text, wenn niemand geworfen hat ({user} {cost})", "Text if nobody threw the bomb ({user} {cost})"),
            row(*page, "button_test", "Bombe testen", "Test bomb", type="button"),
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
            self._state.update(json.loads(STATE_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        if not as_bool(self._get("enabled")):
            self._status("stopped", "Deaktiviert")
            return
        self._last_chat = self._last_end = time.time()
        self._stop = threading.Event()
        threading.Thread(target=self._loop, args=(self._stop,), daemon=True, name="bombalot").start()
        self._status("running", "Bereit")

    def stop(self, *args: Any, **kwargs: Any) -> None:
        self._stop.set()
        with self._lock:
            running, self._round = self._round, None
            release_stage(PLUGIN_ID)
        if running:
            self._show("stop")
            self._refund(running)

    def _loop(self, stop: threading.Event) -> None:
        while not stop.wait(0.25):
            try:
                if not self._state.get("pages_created"):
                    self._create_pages()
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

    def _save_state(self) -> None:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STATE_FILE)

    # ------------------------------------------------------------------ Chat
    def _ignored(self) -> set[str]:
        return ignored_names(self._host, self._get("ignored_users"))

    @staticmethod
    def _is_mod(item: dict[str, Any]) -> bool:
        tags = item.get("raw_tags") if isinstance(item.get("raw_tags"), dict) else {}
        raw = item.get("raw") if isinstance(item.get("raw"), dict) else {}
        kinds = {str(b.get("kind") or b.get("id") or "").lower() for b in item.get("badges") or [] if isinstance(b, dict)}
        kinds |= {part.split("/")[0].lower() for part in str(tags.get("badges") or "").split(",")}
        return bool(kinds & {"broadcaster", "owner", "moderator", "mod"}) or any(
            as_bool(v) for v in (tags.get("mod"), raw.get("is_moderator"), raw.get("isChatModerator"), raw.get("isChatOwner")))

    def on_message(self, item: dict[str, Any]) -> None:
        if self._stop.is_set() or not as_bool(self._get("enabled")):
            return
        sender = sender_of(item)
        if sender is None or sender[0][1] in self._ignored():
            return
        key, user, text = sender
        now = time.time()
        with self._lock:
            self._players[key] = (user, now)
            self._last_chat = now
        if (rest := command_rest(self._get("pass_command"), text)) is not None:
            self._pass(key, user, re.sub(r"(?i)^bombe?(\s+|$)", "", rest), now)
        elif (rest := command_rest(self._get("start_command"), text)) is not None:
            mod = self._is_mod(item)
            pause = self._round_end + self._num("cooldown_seconds", 0, 3600) - now
            if not mod and not as_bool(self._get("everyone_can_start")):
                return
            if self._round is None and pause > 3 and not mod:
                self._hint("text_cooldown", key, user, now, seconds=int(pause) + 1)
            else:
                self.start_round(now, starter=key, wanted=rest, starter_name=user, mod=mod)

    def _active(self, now: float) -> dict[Key, str]:
        limit = now - self._num("active_minutes", 5, 240) * 60
        self._players = {k: v for k, v in self._players.items() if v[1] >= limit}
        return {k: v[0] for k, v in self._players.items()}

    # ------------------------------------------------------------------ Spiel
    def _is_live(self, now: float) -> bool:
        metrics = getattr(getattr(self._host, "state", None), "metrics", {}) or {}
        return any(m.get("is_live") is True and now - float(m.get("is_live_ts") or 0) < 180 for m in list(metrics.values()))

    def start_round(self, now: float, starter: Key | None = None, wanted: str = "", starter_name: str = "", mod: bool = False) -> bool:
        with self._lock:
            players = self._active(now)
            if self._round or self._testing:
                self._hint("text_running", starter, starter_name, now, holder=self._round["name"] if self._round else "Test")
                return False
            # Du und Mods duerfen jeden nennen, auch wer noch nicht geschrieben hat. Fuer alle anderen
            # gelten nur aktive Chatter, sonst koennte jeder beliebigen Text ins Bild bringen.
            guest = re.match(r"@\s*([\w.]{2,30})(?:\s|$)", wanted) if mod and starter else None
            if guest and self._find(wanted, players) is None and norm(guest[1]) not in self._ignored():
                key = (starter[0], norm(guest[1]))
                players[key] = guest[1]
                self._players[key] = (guest[1], now)
            elif len(players) < int(self._num("min_players", 2, 20)):
                self._hint("text_alone", starter, starter_name, now)
                return False
            others = {k: n for k, n in players.items() if k != starter}
            holder = self._find(wanted, others) if wanted else self._rng.choice(list(others))
            if holder is None:
                self._hint("text_unknown", starter, starter_name, now)
                return False
            if not claim_stage(PLUGIN_ID):
                self._hint("text_busy", starter, starter_name, now)
                return False
            bank, stake = self._bank(), 0
            if bank and starter:
                bank.ensure(starter, starter_name)  # wer mit !bomb zum ersten Mal schreibt, hat sofort Startguthaben
                stake = bank.amount("bomb_start_cost")
                if not bank.spend(starter, stake):
                    release_stage(PLUGIN_ID)
                    self._hint("text_poor", starter, starter_name, now, cost=stake, balance=bank.balance(starter))
                    return False
            low = self._num("fuse_min", 10, MAX_FUSE)
            fuse = self._rng.uniform(low, max(low, self._num("fuse_max", 10, MAX_FUSE)))
            self._round = {"holder": holder, "name": players[holder], "since": now, "boom": now + fuse,
                           "glow": now + fuse * self._rng.uniform(0.35, 0.9), "passes": 0,
                           "starter": starter, "starter_name": starter_name, "stake": stake, "held": {holder: players[holder]}}
            name = players[holder]
        self._log(f"Runde gestartet, Bombe bei {holder[0]}:{name}")
        self._show("start", name, holder[0])
        self._announce("text_start", name, self._platforms(now, holder), **{"from": starter_name or "Fate"})
        return True

    def _find(self, wanted: str, players: dict[Key, str]) -> Key | None:
        """"@Max Mustermann bitte" -> laengster passender Name, sonst eindeutiger Wortanfang."""
        wanted = norm(wanted)
        exact = [k for k in players if wanted == k[1] or wanted.startswith(k[1] + " ")]
        if exact:
            return max(exact, key=lambda k: len(k[1]))
        first = wanted.split(" ")[0]
        partial = [k for k in players if len(first) >= 3 and k[1].startswith(first)]
        return partial[0] if len(partial) == 1 else None

    def _pass(self, sender: Key, sender_name: str, wanted: str, now: float) -> None:
        with self._lock:
            if not self._round or self._round["holder"] != sender or now >= self._round["boom"]:
                return  # bewusst ohne Meldung im Chat
            others = {k: n for k, n in self._active(now).items() if k != sender}
            if not others:
                self._hint("text_alone", sender, sender_name, now)
                return
            target = self._find(wanted, others) if wanted else self._rng.choice(list(others))
            if target is None:
                self._hint("text_unknown", sender, sender_name, now)
                return
            self._give(target, others[target], now)
        self._after_give(target, others[target], now, sender, sender_name)

    def _hint(self, text: str, sender: Key | None, name: str, now: float, **values: Any) -> None:
        """Sagt im Chat, warum ein Befehl nicht ging (hoechstens alle 5 s)."""
        if sender and now - self._last_hint >= 5:
            self._last_hint = now
            self._announce(text, name, {sender[0]}, **values)

    def _give(self, target: Key, name: str, now: float) -> None:
        self._round["held"][target] = name
        self._round.update(holder=target, name=name, since=now, passes=self._round["passes"] + 1)

    def _after_give(self, target: Key, name: str, now: float, sender: Key | None = None, sender_name: str = "Fate") -> None:
        self._show("throw", name, target[0])
        if now - self._last_note >= 3:  # schnelle Wechsel nicht alle in den Chat schreiben
            self._last_note = now
            self._announce("text_pass", name, {target[0], (sender or target)[0]}, **{"from": sender_name})

    def tick(self, now: float) -> None:
        jump = boom = None
        glow = False
        with self._lock:
            current = self._round
            if current and now >= current["boom"]:
                boom, self._round, self._last_end, self._round_end = current, None, now, now
                release_stage(PLUGIN_ID)
                loser = ":".join(current["holder"])
                count = int(self._state["losses"].get(loser, 0)) + 1
                self._state["losses"][loser] = count
            elif current:
                if now >= current["glow"]:
                    current["glow"], glow = float("inf"), True
                hop = self._num("hop_seconds", 0, MAX_FUSE)
                if hop and now - current["since"] >= hop:
                    others = {k: n for k, n in self._active(now).items() if k != current["holder"]}
                    if others:
                        target = self._rng.choice(list(others))
                        jump = (target, others[target])
                        self._give(*jump, now)
                    else:
                        current["since"] = now
        if boom:
            self._log(f"Explodiert bei {boom['holder'][0]}:{boom['name']} nach {boom['passes']} Weitergaben")
            self._show("boom", boom["name"], boom["holder"][0])
            self._say(self._platforms(now, boom["holder"]), *self._settle(boom, count))
            self._save_state()
            return
        if glow:
            self._show("glow")
        if jump:
            self._after_give(*jump, now)
        elif current is None and as_bool(self._get("auto_enabled")):
            if (now - self._last_chat >= self._num("auto_quiet_minutes", 1, 60) * 60
                    and now - self._last_end >= self._num("auto_pause_minutes", 1, 240) * 60 and self._is_live(now)):
                self.start_round(now)

    # ------------------------------------------------------------------ Lauchtaler
    def _bank(self) -> Any:
        getter = getattr(self._host, "get_plugin", None)
        bank = getter("lauchtaler") if callable(getter) else None
        return bank if getattr(bank, "active", False) else None

    def _refund(self, game: dict[str, Any]) -> bool:
        bank = self._bank()
        if not (bank and game["starter"] and game["stake"]):
            return False
        bank.add(game["starter"], game["stake"])
        return True

    def _settle(self, game: dict[str, Any], count: int) -> list[str]:
        """Bucht Verlust und Gewinne und liefert die Chattexte dazu."""
        bank, loser, starter = self._bank(), game["holder"], game["starter"]
        lost = bank.take(loser, bank.amount("bomb_loss")) if bank else 0
        texts = [self._text("text_boom_lost" if lost else "text_boom", user=game["name"], count=count, lost=lost,
                            balance=bank.balance(loser) if bank else 0)]
        if not bank:
            return texts
        if not game["passes"]:
            # Ohne Wurf kein Gewinn, sonst liesse sich an Abwesenden Geld verdienen.
            if starter != loser and self._refund(game):
                texts.append(self._text("text_refund", user=game["starter_name"], cost=game["stake"]))
            return texts
        wins = {k: (n, bank.amount("bomb_win")) for k, n in game["held"].items()}
        if starter:
            wins = {starter: (game["starter_name"], bank.amount("bomb_starter_win")), **{k: v for k, v in wins.items() if k != starter}}
        wins.pop(loser, None)
        line = ""
        for key, (name, amount) in wins.items():
            if not amount or not (balance := bank.add(key, amount)):
                continue
            part = self._text("text_win", user=name, amount=amount, balance=balance)
            if line and len(line) + len(part) > 380:
                texts.append(line)
                line = ""
            line = f"{line} · {part}" if line else f"🥬 {part}"
        return texts + [line]

    # ------------------------------------------------------------------ Ausgabe
    def _platforms(self, now: float, holder: Key) -> set[str]:
        """Nur dort ansagen, wo gerade jemand mitspielt."""
        with self._lock:
            return {k[0] for k in self._active(now)} | {holder[0]}

    def _text(self, key: str, **values: Any) -> str:
        values.setdefault("command", str(self._get("pass_command")).split(",")[0].strip())
        return fill(self._get(key), values)

    def _announce(self, key: str, user: str, platforms: set[str], **values: Any) -> None:
        self._say(platforms, self._text(key, user=user, **values))

    def _say(self, platforms: set[str], *texts: str) -> None:
        say(self._host, PLUGIN_ID, [p for p in PLATFORMS if p in platforms and as_bool(self._get(f"announce_{p}"))], texts)

    def _w3b(self) -> Any:
        getter = getattr(self._host, "get_plugin", None)
        return getter("w3brows3r") if callable(getter) else None

    def _show(self, phase: str, user: str = "", platform: str = "") -> bool:
        w3b = self._w3b()
        return bool(w3b is not None and w3b.bomb_event(phase, user, platform))

    def _create_pages(self) -> None:
        w3b = self._w3b()
        if w3b is None or getattr(w3b, "_server", None) is None:
            return  # w3bbrows3r startet evtl. spaeter
        if not w3b.page("heisse-bombe"):
            w3b.save_page({"slug": "heisse-bombe", "name": "Hot Bomb", "width": 1920, "height": 1080, "backgroundOpacity": 100, "elements": [
                {"type": "bombe", "name": "Bombe", "x": 0, "y": 0, "w": 1920, "h": 1080, "visibility": "static", "bomb": {}}]})
        self._state["pages_created"] = True
        self._save_state()
        self._log("w3bbrows3r-Seite „Heiße Bombe“ angelegt")

    # ------------------------------------------------------------------ Test-Knopf
    def on_settings_button(self, key: str, host: PluginHost | None = None, parent: Any = None) -> tuple[bool, str]:
        if key != "button_test":
            return False, "Unknown action"
        with self._lock:
            if self._round or self._testing:
                return False, "A round is already running"
            self._testing = True
        w3b = self._w3b()
        pages = [p for p in w3b.page_urls() if "bombe" in p["types"]] if w3b is not None else []
        if not pages:
            self._testing = False
            return False, "No w3bbrows3r page with a bomb found. Please enable the plugin first."
        webbrowser.open(pages[0]["url"] + "?preview=1", new=2)  # der Server reicht den Link an den Browser des Nutzers weiter

        def run() -> None:
            try:
                time.sleep(2.5)  # Zeit zum Laden der Seite
                for phase, name, platform in (("start", "Anna", "twitch"), ("throw", "MaxMuster", "tiktok"), ("throw", "Lena", "youtube"),
                                              ("throw", "Kiwi_22", "kick"), ("glow", "", ""), ("boom", "Kiwi_22", "kick")):
                    self._show(phase, name, platform)
                    time.sleep(self._rng.uniform(2.4, 3.6))
            finally:
                self._testing = False
        threading.Thread(target=run, daemon=True, name="bombalot-test").start()
        return True, "Test running, the overlay opens in a new tab"

    # ------------------------------------------------------------------ snapshots
    def runtime_snapshot(self) -> dict[str, Any]:
        with self._lock:
            holder = self._round["name"] if self._round else ""
            return {"version": PLUGIN_VERSION, "running": bool(self._round), "holder": holder, "players": len(self._players)}

    state_snapshot = runtime_snapshot


def create_plugin() -> BombalotPlugin:
    return BombalotPlugin()
