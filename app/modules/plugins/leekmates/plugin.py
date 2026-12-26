from __future__ import annotations

"""Leekmates - Lauch-Haustiere fuer den Chat.

- "!leek" pflanzt den eigenen Lauch, danach zeigt es ihn; "!leek @name" zeigt einen fremden
- Der Lauch aeussert Wuensche (Durst, Hunger, Langeweile, Schmutz), der Besitzer erfuellt sie; davon waechst er
- !water !feed !pet !wash !train <Wert> !name <Name>; Mods: !leekunname @name
- Die Werte sieht niemand, sie zeigen sich nur ungefaehr im Aussehen (leek.py)
- Wuensche und Hunger gibt es nur, solange der Besitzer im Chat ist; wer weg ist, dem passiert nichts
- Gezeigt wird ueber das w3bbrows3r-Element "leekmates", Preise und Belohnungen laufen ueber Lauchtaler
"""

import importlib.util
import json
import random
import re
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

from data.paths import data_dir
from shared import chat_games
from shared.chat_games import PLATFORMS, Key, as_bool, command_rest, fill, ignored_names, is_mod, norm, say, sender_of
from shared.models import PluginStatus
from shared.plugin_base import PluginHost, ProviderPlugin

_spec = importlib.util.spec_from_file_location("leekmates_leek", Path(__file__).with_name("leek.py"))
leek = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(leek)

_spec = importlib.util.spec_from_file_location("leekmates_arena", Path(__file__).with_name("arena.py"))
arena = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(arena)

PLUGIN_ID = "leekmates"
PLUGIN_VERSION = "0.1"
PAGE = "leekmates"
LEEKS_FILE = data_dir(PLUGIN_ID) / "leeks.json"
ICONS = {"twitch": "🟣", "youtube": "🔴", "kick": "🟢", "tiktok": "🎵"}
PRESENT = 30 * 60       # so lange gilt jemand nach seiner letzten Nachricht als anwesend
STREAM_GAP = 3 * 3600   # laengere Pause = neuer Stream
ANSWER_TIME = 120       # Sekunden fuer die Belohnung nach einem Hilferuf
ACTIONS = {"water": "water", "feed": "food", "pet": "fun", "wash": "clean"}


class LeekmatesPlugin(arena.ArenaMixin, ProviderPlugin):
    leek, ICONS = leek, ICONS
    plugin_id = PLUGIN_ID
    display_name = f"Leekmates ver. {PLUGIN_VERSION}"
    version = PLUGIN_VERSION
    description = "Lauch-Haustiere im Chat"

    def __init__(self) -> None:
        self._host: PluginHost | None = None
        self._settings: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._rng = random.SystemRandom()
        self._data: dict[str, Any] = {"leeks": {}, "stables": {}, "stream": 0, "live_at": 0.0}
        self._loaded = self._dirty = False
        self._seen: dict[str, float] = {}      # letzte Nachricht je Besitzer
        self._calls: dict[str, tuple[str, float]] = {}  # offene Hilferufe: Beduerfnis, bis wann
        self._said: dict[str, float] = {}
        self._last_tick = self._last_call = 0.0

    # ------------------------------------------------------------------ settings
    def default_settings(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "stay_seconds": 25,
            "max_visible": 5,
            "wish_minutes": 3,
            "call_gap_seconds": 45,
            "hunger_percent": 100,
            "only_live": False,
            "train_minutes": 5,
            "pick_seconds": 25,
            "fight_rest_minutes": 10,
            **{f"cmd_{c}": f"!{c}" for c in self.ARENA_COMMANDS},
            **self.ARENA_TEXTS,
            "care_replies": True,
            "cmd_leek": "!leek", "cmd_water": "!water", "cmd_feed": "!feed", "cmd_pet": "!pet", "cmd_wash": "!wash", "cmd_train": "!train",
            "cmd_name": "!name, !leekname", "cmd_unname": "!leekunname", "cmd_help": "!leekhelp",
            "ignored_users": "nightbot, streamelements, streamlabs, moobot, wizebot, sery_bot",
            "announce_twitch": True, "announce_youtube": True, "announce_kick": True, "announce_tiktok": False,
            "text_new": "🌱 {icon} @{user} planted a leek! It will tell you what it wants, so listen closely and give it {water}, {feed}, {pet} or {wash}. Name it with {name_command}",
            "text_status": "{icon} @{user}, {leek} ({stage}) {mood} {progress}",
            "text_other": "{icon} {leek} ({stage}) belongs to {owner} and {mood}",
            "text_care": "{icon} @{user} {did} {leek}! {mood} {progress}",
            "text_full": "{icon} @{user}, {leek} doesn't need that right now. {mood}",
            "text_call": "🆘 {icon} @{user}, {leek} is {feeling}! Type {command} within {seconds}s for {reward} extra Lauchtaler!",
            "text_saved": "💚 {icon} @{user} came to the rescue! {leek} is happy, +{reward} Lauchtaler. {progress}",
            "text_hatched": "🐣 {icon} @{user}, {leek} has hatched! Say hello to your baby leek. Name it with {name_command}",
            "text_grown": "🎉 {icon} @{user}, {leek} grew into {stage}!",
            "text_streak": "🔥 {icon} @{user} cared for {leek} {count} streams in a row, +{reward} Lauchtaler",
            "text_train": "💪 {icon} {leek} trained {stat}. {result}",
            "text_train_how": "{icon} @{user}, choose what to train: {command} {stats}",
            "text_train_wait": "{icon} @{user}, {leek} is worn out. Train again in {time}.",
            "text_train_young": "{icon} @{user}, {leek} is too young to train. Keep caring for it!",
            "text_poor": "{icon} @{user}, that costs {cost} Lauchtaler, but you only have {balance}. Keep chatting to earn more!",
            "text_named": "🏷️ {icon} @{user}, your leek is now called {leek}!",
            "text_name_how": "{icon} @{user}, use {command} followed by a name with up to 16 letters.",
            "text_none": "{icon} @{user}, you have no leek yet. Type {command} to plant one!",
            "text_help": "🥬 Leekmates: {leek_command} shows your leek, then {water} {feed} {pet} {wash} {train} and {name_command}. Fight with {arena_command} @name. Its stats are secret, watch how it looks!",
        }

    def settings_schema(self) -> list[dict[str, Any]]:
        def row(tab: str, tab_en: str, key: str, label: str, label_en: str, **extra: Any) -> dict[str, Any]:
            return {"key": key, "tab": tab, "tab_en": tab_en, "label": label, "label_en": label_en, **extra}
        game, cmd, chat = ("Lauche", "Leeks"), ("Befehle", "Commands"), ("Chat", "Chat")
        num = lambda lo, hi: {"type": "number", "min": lo, "max": hi}
        texts = {
            "new": ("Neuer Lauch", "New leek"), "status": ("Eigener Lauch", "Own leek"), "other": ("Fremder Lauch", "Someone else's leek"), "care": ("Nach dem Pflegen", "After caring"),
            "full": ("Braucht er gerade nicht", "Not needed right now"), "call": ("Hilferuf", "Call for help"), "saved": ("Hilferuf beantwortet", "Call answered"), "hatched": ("Geschlüpft", "Hatched"), "grown": ("Gewachsen", "Grown"),
            "streak": ("Mehrere Streams hintereinander", "Several streams in a row"), "train": ("Training", "Training"), "train_how": ("Training ohne Wert", "Training without a stat"),
            "train_wait": ("Training zu früh", "Training too early"), "train_young": ("Zu jung zum Trainieren", "Too young to train"), "poor": ("Zu wenig Lauchtaler", "Not enough Lauchtaler"),
            "named": ("Neuer Name", "New name"), "name_how": ("Name ungültig", "Invalid name"), "none": ("Noch kein Lauch", "No leek yet"), "help": ("Hilfe", "Help"), **self.ARENA_LABELS}
        commands = {"leek": ("Lauch holen und zeigen", "Get and show the leek"), "water": ("Gießen", "Water"), "feed": ("Füttern", "Feed"), "pet": ("Streicheln", "Pet"), "wash": ("Waschen", "Wash"),
                    "train": ("Trainieren", "Train"), "name": ("Namen geben", "Name it"), "unname": ("Namen löschen (nur Mods und du)", "Remove a name (mods and you only)"), "help": ("Hilfe", "Help"), **self.ARENA_COMMANDS}
        defaults = self.default_settings()
        return [
            row(*game, "enabled", "Plugin aktiv", "Plugin enabled", type="bool"),
            row(*game, "stay_seconds", "So lange bleibt ein Lauch im Bild (Sekunden)", "How long a leek stays on screen (seconds)", **num(8, 3600)),
            row(*game, "max_visible", "Höchstens so viele Lauche gleichzeitig im Bild", "Maximum number of leeks on screen", **num(1, 8)),
            row(*game, "wish_minutes", "Junge Lauche wünschen sich etwa alle so viele Minuten etwas, Babys halb so oft, große ein Drittel so oft (0 = nie)", "Young leeks want something about every so many minutes, babies half as often, adults a third as often (0 = never)", **num(0, 120)),
            row(*game, "call_gap_seconds", "Mindestabstand zwischen zwei Wünschen im Chat (Sekunden)", "Minimum time between two wishes in chat (seconds)", **num(5, 900)),
            row(*game, "hunger_percent", "Wie schnell sie hungrig und durstig werden (Prozent)", "How fast they get hungry and thirsty (percent)", **num(0, 1000)),
            row(*game, "only_live", "Wünsche und Hunger nur bei laufendem Stream", "Wishes and hunger only while streaming", type="bool"),
            row(*game, "train_minutes", "Pause zwischen zwei Trainings (Minuten)", "Break between two trainings (minutes)", **num(0, 240)),
            row(*game, "button_test", "Im Overlay testen", "Test in the overlay", type="button"),
            row("Arena", "Arena", "pick_seconds", "Zeit zum Wählen eines Werts (Sekunden)", "Time to choose a stat (seconds)", **num(10, 120)),
            row("Arena", "Arena", "fight_rest_minutes", "Pause nach einem Kampf (Minuten)", "Rest after a fight (minutes)", **num(0, 240)),
            row("Arena", "Arena", "button_arena", "Kampf im Overlay testen", "Test a fight in the overlay", type="button"),
            *[row(*cmd, f"cmd_{k}", f"{de} (Komma)", f"{en} (comma)") for k, (de, en) in commands.items()],
            row(*cmd, "ignored_users", "Diese Namen spielen nicht mit (Komma)", "These names never play (comma)"),
            *[row(*chat, f"announce_{p}", f"Meldungen im {n}-Chat", f"Messages in {n} chat", type="bool") for p, n in (("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"), ("tiktok", "TikTok"))],
            row(*chat, "care_replies", "Auch normales Pflegen im Chat bestätigen", "Confirm ordinary care in chat too", type="bool"),
            *[row(*chat, f"text_{k}", f"Text: {de} ({self._holders(defaults[f'text_{k}'])})", f"Text: {en} ({self._holders(defaults[f'text_{k}'])})") for k, (de, en) in texts.items()],
        ]

    @staticmethod
    def _holders(text: str) -> str:
        return " ".join(dict.fromkeys(re.findall(r"\{\w+\}", text)))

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
        if not as_bool(self._get("enabled")):
            self._status("stopped", "Deaktiviert")
            return
        self._load()
        self._stop = threading.Event()
        self._last_tick = time.time()
        threading.Thread(target=self._loop, args=(self._stop,), daemon=True, name="leekmates").start()
        self._report()

    def stop(self, *args: Any, **kwargs: Any) -> None:
        self._stop.set()
        with self._lock:
            self._arena_stop()
        self._save()

    def _loop(self, stop: threading.Event) -> None:
        page_ok = False
        while not stop.wait(.25):
            try:
                now = time.time()
                self._arena_news(now)
                self._arena_tick(now)
                if now - self._last_tick < 2:
                    continue
                page_ok = page_ok or self._create_page()
                self.tick(now)
                self._save()
            except Exception as exc:
                self._log(f"Fehler: {exc}")
                stop.wait(10)

    def _status(self, state: str, message: str) -> None:
        if self._host is not None:
            self._host.set_status(PLUGIN_ID, PluginStatus(state, message))

    def _report(self) -> None:
        self._status("running", f"{len(self._data['leeks'])} leeks")

    def _log(self, message: str) -> None:
        if self._host is not None:
            self._host.log(PLUGIN_ID, message)

    # ------------------------------------------------------------------ Speicher
    def _load(self) -> None:
        backup = LEEKS_FILE.with_suffix(".bak.json")
        for file in (f for f in (LEEKS_FILE, backup) if f.exists()):
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
                assert isinstance(data["leeks"], dict)
            except (OSError, ValueError, KeyError, TypeError, AssertionError) as exc:
                self._log(f"{file.name} nicht lesbar: {exc}")
                continue
            if file is LEEKS_FILE:
                self._write(backup, data)
            elif LEEKS_FILE.exists():
                LEEKS_FILE.replace(LEEKS_FILE.with_suffix(f".corrupt-{int(time.time())}.json"))
            self._data = {"leeks": {}, "stables": {}, "stream": 0, "live_at": 0.0, **data}
            for pet in (*self._data["leeks"].values(), *(p for s in self._data["stables"].values() for p in s)):
                self._dirty = leek.upgrade(pet, self._rng) or self._dirty
            break
        else:
            if LEEKS_FILE.exists():  # nichts lesbar: Datei aufheben statt ueberschreiben
                LEEKS_FILE.replace(LEEKS_FILE.with_suffix(f".corrupt-{int(time.time())}.json"))
        self._loaded = True

    @staticmethod
    def _write(file: Path, data: dict[str, Any]) -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(file)

    def _save(self) -> None:
        with self._lock:
            if self._loaded and self._dirty:
                self._write(LEEKS_FILE, self._data)
                self._dirty = False

    # ------------------------------------------------------------------ Chat
    def on_message(self, item: dict[str, Any]) -> None:
        if self._stop.is_set() or not as_bool(self._get("enabled")):
            return
        sender = sender_of(item)
        if sender is None:
            return
        key, user, text = sender
        now, kid = time.time(), ":".join(key)
        with self._lock:
            if kid in self._data["leeks"]:
                self._seen[kid] = now
            if not text.startswith("!") or self._pick_stat(kid, text, now):
                return
            rests = {c: command_rest(self._get(f"cmd_{c}"), text) for c in ("leek", "water", "feed", "pet", "wash", "train", "name", "unname", "help", *self.ARENA_COMMANDS)}
            command = next((c for c, rest in rests.items() if rest is not None), None)
            if command is None or key[1] in ignored_names(self._host, self._get("ignored_users")):
                return
            rest = rests[command]
            if command == "help":
                self._tell("text_help", key, user)
            elif command == "unname":
                self._unname(key, user, rest, is_mod(item))
            elif command == "leek" and rest:
                self._show_other(key, user, rest)
            elif kid not in self._data["leeks"]:
                if command in ("accept", "decline"):
                    return
                self._plant(key, user, now) if command == "leek" else self._tell("text_none", key, user, command=self._command("leek"))
            else:
                pet = self._data["leeks"][kid]
                pet["owner"] = user
                if command == "leek":
                    self._show(pet, "show")
                    self._tell("text_status", key, user, pet, mood=self._mood(pet), progress=self._progress(pet))
                elif command in self.ARENA_COMMANDS:
                    self._arena_command(command, key, user, rest, now)
                elif command == "name":
                    self._name(key, user, pet, rest)
                elif command == "train":
                    self._train(key, user, pet, rest, now)
                else:
                    self._care(key, user, pet, command, now)

    def _sow(self, key: Key, user: str, now: float) -> dict[str, Any]:
        pet = {**leek.new(self._rng), "id": ":".join(key), "owner": user, "platform": key[0], "name": "", "born": int(now), "streak": 0, "last_stream": 0, "trained_at": 0}
        self._data["leeks"][pet["id"]] = pet
        self._seen[pet["id"]] = now
        self._calls.pop(pet["id"], None)
        self._dirty = True
        return pet

    def _plant(self, key: Key, user: str, now: float) -> None:
        pet = self._sow(key, user, now)
        self._show(pet, "new")
        self._tell("text_new", key, user, pet, force=True)
        self._log(f"Neuer Lauch fuer {pet['id']}")
        self._report()

    def _care(self, key: Key, user: str, pet: dict[str, Any], action: str, now: float) -> None:
        need, before = ACTIONS[action], leek.stage(pet)
        call = self._calls.get(pet["id"])
        if pet["needs"][need] >= 85:
            self._tell("text_full", key, user, pet, mood=self._mood(pet, "It "))
            return
        if not self._pay(key, user, {"feed": "mate_feed"}.get(action)):
            return
        leek.care(pet, need)
        self._dirty = True
        self._show(pet, action, grown=leek.stage(pet) != before)
        rescued = bool(call and call[0] == need and now <= call[1])
        if rescued:
            del self._calls[pet["id"]]
            pet["xp"] += leek.WISH_XP - 10
            self._next_wish(pet, now)
            self._tell("text_saved", key, user, pet, force=True, progress=self._progress(pet) if leek.stage(pet) == before else "", reward=self._reward(key, user, "mate_rescue"))
        self._after(key, user, pet, before)
        if not rescued and leek.stage(pet) == before and as_bool(self._get("care_replies")):
            did = {"water": "watered", "feed": "fed", "pet": "cuddled", "wash": "washed"}[action]
            self._tell("text_care", key, user, pet, did=did, mood=self._mood(pet, "It "), progress=self._progress(pet))

    def _after(self, key: Key, user: str, pet: dict[str, Any], before: str) -> None:
        """Wachstum und Serie nach Pflege oder Training."""
        grown = leek.stage(pet)
        if grown != before:
            self._tell("text_hatched" if grown == "baby" else "text_grown", key, user, pet, force=True, stage={"adult": "an adult"}.get(grown, f"a {grown}"))
            self._log(f"{pet['id']} ist jetzt {grown}")
        stream = self._data["stream"]
        if stream and pet["last_stream"] != stream:
            pet["streak"] = pet["streak"] + 1 if pet["last_stream"] == stream - 1 else 1
            pet["last_stream"] = stream
            if pet["streak"] > 1:
                reward = self._reward(key, user, "mate_streak", min(pet["streak"], 5))
                self._tell("text_streak", key, user, pet, force=True, count=pet["streak"], reward=reward)

    def _train(self, key: Key, user: str, pet: dict[str, Any], rest: str, now: float) -> None:
        stat, before = rest.casefold().strip(), leek.stage(pet)
        if before in ("seed", "sprout"):
            self._tell("text_train_young", key, user, pet)
        elif stat not in leek.STATS:
            self._tell("text_train_how", key, user, pet)
        elif (wait := pet["trained_at"] + self._num("train_minutes", 0, 240) * 60 - now) > 0:
            self._tell("text_train_wait", key, user, pet, time=f"{int(wait // 60) + 1} min" if wait > 60 else f"{int(wait) + 1}s")
        elif self._pay(key, user, "mate_train"):
            gain = leek.train(pet, stat, self._rng)
            pet["trained_at"] = int(now)
            self._dirty = True
            self._show(pet, "train", stat=stat, grown=leek.stage(pet) != before)
            result = "Nothing left to learn here!" if not gain else "It was too weak to concentrate." if gain == 1 else "That felt like a breakthrough!" if gain >= 4 else "It seems to be getting better."
            self._tell("text_train", key, user, pet, stat=stat, result=result)
            self._after(key, user, pet, before)

    def _name(self, key: Key, user: str, pet: dict[str, Any], rest: str) -> None:
        name = " ".join(rest.split())
        if not 1 <= len(name) <= 16 or not all(c.isalnum() or c in " -'_" for c in name) or not any(c.isalnum() for c in name):
            self._tell("text_name_how", key, user)
            return
        pet["name"] = name
        self._dirty = True
        self._show(pet, "show")
        self._tell("text_named", key, user, pet)
        self._log(f"{pet['id']} heisst jetzt {name}")

    def _unname(self, key: Key, user: str, rest: str, mod: bool) -> None:
        pet = self._find(key, rest)
        if mod and pet:
            pet["name"] = ""
            self._dirty = True
            self._show(pet, "show")
            self._tell("text_other", key, user, pet, owner=pet["owner"], mood=self._mood(pet))

    def _find(self, key: Key, name: str) -> dict[str, Any] | None:
        """Lauch einer anderen Person, die eigene Plattform zuerst."""
        wanted = norm(name)
        return next((self._data["leeks"][f"{p}:{wanted}"] for p in (key[0], *PLATFORMS) if f"{p}:{wanted}" in self._data["leeks"]), None)

    def _show_other(self, key: Key, user: str, rest: str) -> None:
        pet = self._find(key, rest)
        if pet:
            self._show(pet, "show")
            self._tell("text_other", key, user, pet, icon=ICONS[pet["platform"]], owner=pet["owner"], mood=self._mood(pet))

    # ------------------------------------------------------------------ Ablauf
    def tick(self, now: float) -> None:
        with self._lock:
            minutes, self._last_tick = min(5.0, max(0.0, (now - self._last_tick) / 60)), now
            live = bool(self._live(now))
            if live:
                if now - self._data["live_at"] > STREAM_GAP:
                    self._data["stream"] += 1
                if now - self._data["live_at"] > 60:
                    self._data["live_at"], self._dirty = now, True
            if not live and as_bool(self._get("only_live")):
                return
            here = [self._data["leeks"][k] for k, t in self._seen.items() if now - t < PRESENT and k in self._data["leeks"]]
            for pet in here:
                leek.decay(pet, minutes * self._num("hunger_percent", 0, 1000) / 100)
            self._dirty = self._dirty or bool(here)
            self._calls = {k: c for k, c in self._calls.items() if now <= c[1]}
            if not self._num("wish_minutes", 0, 120):
                return
            for pet in here:
                if "wish_at" not in pet:
                    self._next_wish(pet, now)
            if now - self._last_call >= self._num("call_gap_seconds", 5, 900) and not chat_games._stage:
                self._call([p for p in here if p["wish_at"] <= now and p["id"] not in self._calls], now)

    def _next_wish(self, pet: dict[str, Any], now: float) -> None:
        minutes = self._num("wish_minutes", 0, 120) * leek.WISH_PACE[leek.stage(pet)] * self._rng.uniform(.7, 1.3)
        pet["wish_at"] = int(now + minutes * 60)

    def _call(self, here: list[dict[str, Any]], now: float) -> None:
        """Ein Lauch wuenscht sich etwas; wer am laengsten wartet, kommt zuerst."""
        if not here:
            return
        pet = min(here, key=lambda p: p["wish_at"])
        need = leek.wish(pet, self._rng)
        self._last_call, self._dirty = now, True
        self._next_wish(pet, now + ANSWER_TIME)
        self._calls[pet["id"]] = (need, now + ANSWER_TIME)
        self._show(pet, "call")
        self._tell("text_call", (pet["platform"], norm(pet["owner"])), pet["owner"], pet, force=True, feeling=leek.FEELING[need],
                   command=self._command(leek.CURE[need]), seconds=ANSWER_TIME, reward=self._amount("mate_rescue"))

    # ------------------------------------------------------------------ Lauchtaler
    def _bank(self) -> Any:
        getter = getattr(self._host, "get_plugin", None)
        bank = getter("lauchtaler") if callable(getter) else None
        return bank if getattr(bank, "active", False) else None

    def _amount(self, key: str) -> int:
        bank = self._bank()
        return bank.amount(key) if bank else 0

    def _pay(self, key: Key, user: str, what: str | None) -> bool:
        bank, cost = self._bank(), self._amount(what) if what else 0
        if not bank or not cost:
            return True
        bank.ensure(key, user)
        if bank.spend(key, cost):
            return True
        self._tell("text_poor", key, user, cost=cost, balance=bank.balance(key))
        return False

    def _reward(self, key: Key, user: str, what: str, times: int = 1) -> int:
        bank, amount = self._bank(), self._amount(what) * times
        if bank and amount:
            bank.ensure(key, user)
            bank.add(key, amount)
        return amount

    # ------------------------------------------------------------------ Texte
    def _command(self, name: str) -> str:
        return str(self._get(f"cmd_{name}")).split(",")[0].strip()

    @staticmethod
    def _title(pet: dict[str, Any]) -> str:
        return pet["name"] or f"{pet['owner']}'s leek"

    def _mood(self, pet: dict[str, Any], start: str = "") -> str:
        bad = leek.feelings(pet)
        if not bad:
            return f"{start}feels great! 💚"
        return f"{start}is {' and '.join(leek.FEELING[n] for n in bad[:3])}. Try {' '.join(self._command(leek.CURE[n]) for n in bad[:3])}"

    @staticmethod
    def _progress(pet: dict[str, Any]) -> str:
        if pet.get("wins") or pet.get("losses"):
            return f"Arena: {pet.get('wins', 0)} won, {pet.get('losses', 0)} lost."
        step, wishes = leek.to_go(pet)
        what = {"sprout": "sprouts", "baby": "hatches", "adult": "is fully grown"}.get(step)
        return f"It {what} after about {wishes} more {'wish' if wishes == 1 else 'wishes'}." if what else ""

    def _tell(self, text: str, key: Key, user: str, pet: dict[str, Any] | None = None, force: bool = False, **values: Any) -> None:
        """Antwort auf der Plattform des Besitzers. Alltaegliches hoechstens alle 3 s je Plattform, damit der Chat nicht volllaeuft."""
        now = time.time()
        if not force and now - self._said.get(key[0], 0) < 3:
            return
        self._said[key[0]] = now
        if not as_bool(self._get(f"announce_{key[0]}")):
            return
        base = {"icon": ICONS.get(key[0], ""), "user": user, "name_command": self._command("name"), "leek_command": self._command("leek"), "arena_command": self._command("arena"), "stats": ", ".join(leek.STATS),
                **{c: self._command(c) for c in ("water", "feed", "pet", "wash", "train")}}
        if pet:
            base.update(leek=self._title(pet), stage=leek.stage(pet))
        base["command"] = self._command("train" if text == "text_train_how" else "name")
        say(self._host, PLUGIN_ID, [key[0]], [fill(self._get(text), {**base, **values})])

    def _live(self, now: float) -> set[str]:
        metrics = getattr(getattr(self._host, "state", None), "metrics", {}) or {}
        return {p for p, m in list(metrics.items()) if m.get("is_live") is True and now - float(m.get("is_live_ts") or 0) < 180}

    # ------------------------------------------------------------------ Overlay
    def _w3b(self) -> Any:
        getter = getattr(self._host, "get_plugin", None)
        return getter("w3brows3r") if callable(getter) else None

    def _show(self, pet: dict[str, Any], action: str, **extra: Any) -> None:
        w3b = self._w3b()
        if w3b is None or chat_games._stage:  # waehrend Bombe oder Rennen bleibt das Bild frei
            return
        bad = leek.feelings(pet)
        data = {"id": pet["id"], "name": self._title(pet), "owner": pet["owner"], "platform": pet["platform"], "stage": leek.stage(pet), "layers": leek.layers(pet),
                "mood": leek.FEELING[bad[0]] if bad else "", "action": action, "stay": self._num("stay_seconds", 8, 3600), "max": int(self._num("max_visible", 1, 8)), **extra}
        try:
            w3b.game_event("leekmates", "show", data=data)
        except Exception as exc:
            self._log(f"Overlay nicht erreichbar: {exc}")

    def _create_page(self) -> bool:
        """Overlay-Seite einmalig anlegen; ist sie da, bleibt sie unangetastet."""
        w3b = self._w3b()
        if w3b is None or getattr(w3b, "_server", None) is None:
            return False
        if not any("leekmates" in p["types"] for p in w3b.page_urls()) and not w3b.page(PAGE):
            w3b.save_page({"slug": PAGE, "name": "Leekmates", "width": 1920, "height": 1080, "backgroundOpacity": 100, "elements": [
                {"type": "leekmates", "name": "Leekmates", "x": 0, "y": 640, "w": 1920, "h": 440, "visibility": "static", "leekmates": {}}]})
            self._log("w3bbrows3r-Seite Leekmates angelegt")
        return True

    # ------------------------------------------------------------------ Test-Knopf
    def on_settings_button(self, key: str, host: PluginHost | None = None, parent: Any = None) -> tuple[bool, str]:
        if key not in ("button_test", "button_arena"):
            return False, "Unknown action"
        w3b = self._w3b()
        pages = [p for p in w3b.page_urls() if "leekmates" in p["types"]] if w3b is not None else []
        if not pages or self._stop.is_set():
            return False, "No w3bbrows3r page with Leekmates found. Please enable the plugin first."
        if chat_games._stage or self.fight:
            return False, "Another game is running, please try again in a moment"
        if key == "button_arena":
            chat_games.claim_stage(PLUGIN_ID)
            webbrowser.open(pages[0]["url"], new=2)
            threading.Thread(target=self._arena_demo, args=(self._stop,), daemon=True, name="leekmates-arena-test").start()
            return True, "Demo fight running, the overlay opens in a new tab"
        webbrowser.open(pages[0]["url"], new=2)  # der Server reicht den Link an den Browser des Nutzers weiter

        def run() -> None:
            """Vorfuehrung mit erfundenen Lauchen, ohne Speicher, Chat und Lauchtaler."""
            stop, pets = self._stop, []
            for platform, owner, name, xp in (("twitch", "Anna", "Sir Leek", 200), ("youtube", "Lena", "", 55), ("tiktok", "MaxMuster", "Hulk", 200)):
                pets.append({**leek.new(self._rng), "id": f"demo:{owner}", "owner": owner, "platform": platform, "name": name, "xp": xp})
            pets[0]["needs"].update(water=10, food=60)
            pets[2]["stats"]["power"] = 95
            stop.wait(2.5)
            for pet, action, wait in ((pets[0], "call", 4), (pets[1], "show", 3), (pets[0], "water", 5), (pets[1], "feed", 6), (pets[2], "train", 5), (pets[2], "wash", 5), (pets[0], "pet", 1)):
                if stop.is_set():
                    return
                before = leek.stage(pet)
                if action in ACTIONS:
                    leek.care(pet, ACTIONS[action])
                self._show(pet, action, stat="power", grown=leek.stage(pet) != before)
                stop.wait(wait)
        threading.Thread(target=run, daemon=True, name="leekmates-test").start()
        return True, "Demo running, the overlay opens in a new tab"

    # ------------------------------------------------------------------ snapshots
    def runtime_snapshot(self) -> dict[str, Any]:
        return {"version": PLUGIN_VERSION, "leeks": len(self._data["leeks"])}

    state_snapshot = runtime_snapshot


def create_plugin() -> LeekmatesPlugin:
    return LeekmatesPlugin()
