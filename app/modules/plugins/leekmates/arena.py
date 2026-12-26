from __future__ import annotations

"""Leek & Destroy - die Arena von Leekmates.

!arena @name (um Lauchtaler) oder !allin @name (um den Lauch), der andere sagt !accept oder !decline.
Runde 1 waehlt der Herausforderer einen Wert (!power ...), Runde 2 der Gegner, bei 1:1 wird Runde 3 ausgelost.
Zahlen erscheinen nie. Der Kampf liegt nur im Speicher: bricht er ab, gibt es den Einsatz zurueck.
"""

import copy
import time
from typing import Any

from shared import chat_games
from shared.chat_games import Key, as_bool, fill, norm, say

INTRO, CLASH, FINISH = 6.0, 7.5, 11.0  # Sekunden im Overlay
STABLE = 3  # so viele Lauche darf jemand haben, der aktive zaehlt mit
STAT_ICONS = {"power": "👊", "speed": "⚡", "brain": "🧠", "stink": "💨", "luck": "🍀", "tough": "🛡️", "charm": "💖", "guts": "🔥"}


class ArenaMixin:
    """Braucht vom Plugin: _data, _lock, _get, _num, _amount, _bank, _tell, _title, _find, _command, _live, _w3b, _rng, leek, ICONS."""

    PLUGIN_ID = "leekmates"
    fight: dict[str, Any] | None = None

    # ------------------------------------------------------------------ Befehle
    def _arena_command(self, command: str, key: Key, user: str, rest: str, now: float) -> None:
        kid = ":".join(key)
        if command in ("arena", "allin"):
            self._challenge(key, user, rest, now, command == "allin")
        elif command in ("accept", "decline"):
            fight = self.fight
            if fight and fight["phase"] == "asked" and fight["sides"][1]["id"] == kid:
                fight["sides"][1]["user"] = user
                self._accept(now) if command == "accept" else self._cancel("text_declined")
        elif command == "stable":
            self._tell("text_stable", key, user, list=self._stable_list(kid), pick_command=self._command("pick"), free_command=self._command("free"))
        else:
            self._stable_change(command, key, user, rest)

    def _pick_stat(self, kid: str, text: str, now: float) -> bool:
        """"!power" und Co. gelten nur fuer den, der gerade waehlen darf."""
        fight, word = self.fight, text[1:].strip().casefold()
        if not fight or fight["phase"] != "pick" or word not in self.leek.STATS or fight["sides"][fight["turn"]]["id"] != kid:
            return False
        if word not in fight["used"]:
            self._clash(word, now)
        return True

    def _fit(self, kid: str, now: float, allin: bool) -> tuple[str, dict[str, Any]] | None:
        """Grund, warum dieser Lauch nicht kaempfen kann, sonst None."""
        pet = self._data["leeks"][kid]
        if self.leek.stage(pet) != "adult":
            return "text_too_young", {}
        if (wait := pet.get("rest_until", 0) - now) > 0:
            return "text_resting", {"time": f"{int(wait // 60) + 1} min"}
        if allin and len(self._data["stables"].get(kid, [])) >= STABLE - 1:
            return "text_stable_full", {"free_command": self._command("free")}
        return None

    def _challenge(self, key: Key, user: str, rest: str, now: float, allin: bool) -> None:
        kid, rival = ":".join(key), self._find(key, rest) if rest else None
        if not rest:
            self._tell("text_arena_how", key, user, arena_command=self._command("allin" if allin else "arena"))
        elif rival is None:
            self._tell("text_no_rival", key, user, rival=rest.lstrip("@")[:30], leek_command=self._command("leek"))
        elif rival["id"] == kid:
            self._tell("text_arena_how", key, user, arena_command=self._command("allin" if allin else "arena"))
        elif self.fight or chat_games._stage:
            self._tell("text_arena_busy", key, user)
        else:
            for who in (kid, rival["id"]):
                if problem := self._fit(who, now, allin):
                    self._tell(problem[0], key, user, self._data["leeks"][who], **problem[1])
                    return
            stake = 0 if allin else self._amount("mate_stake")
            bank = self._bank()
            if bank:
                bank.ensure(key, user)
            if bank and stake and bank.balance(key) < stake:
                self._tell("text_poor", key, user, cost=stake, balance=bank.balance(key))
                return
            self.fight = {"phase": "asked", "until": now + 60, "allin": allin, "stake": stake, "paid": False, "used": [], "score": [0, 0], "turn": 0,
                          "sides": [{"id": kid, "user": user}, {"id": rival["id"], "user": rival["owner"]}]}
            self._shout("text_allin" if allin else "text_challenge", stake=stake)
            self._arena_log(f"{kid} fordert {rival['id']} heraus{' (All in)' if allin else ''}")

    def _accept(self, now: float) -> None:
        fight = self.fight
        for side in fight["sides"]:  # seit der Frage kann sich etwas geaendert haben
            if side["id"] not in self._data["leeks"] or self._fit(side["id"], now, fight["allin"]):
                self._cancel("text_declined")
                return
        if not chat_games.claim_stage(self.PLUGIN_ID):
            self._tell("text_arena_busy", self._key(fight["sides"][1]), fight["sides"][1]["user"])
            return
        bank, paid = self._bank(), []
        for side in fight["sides"] if bank and fight["stake"] else ():
            key = self._key(side)
            bank.ensure(key, side["user"])
            if not bank.spend(key, fight["stake"]):
                for other in paid:
                    bank.add(other, fight["stake"])
                chat_games.release_stage(self.PLUGIN_ID)
                self._tell("text_poor", key, side["user"], cost=fight["stake"], balance=bank.balance(key))
                self.fight = None
                return
            paid.append(key)
        fight["paid"] = bool(paid)
        for side in fight["sides"]:
            pet = self._data["leeks"][side["id"]]
            # Kopie: Pflege waehrend des Kampfes aendert nichts mehr
            side.update(stats=dict(pet["stats"]), shape=self._shape(pet), show={"name": self._title(pet), "owner": pet["owner"], "platform": pet["platform"], "stage": "adult", "layers": self.leek.layers(pet)})
        self._phase("intro", now, INTRO)

    def _shape(self, pet: dict[str, Any]) -> float:
        """Verfassung: ein vernachlaessigter Lauch kaempft schlechter."""
        worst = min(pet["needs"].values())
        return .7 if worst < 20 else .85 if worst < self.leek.LOW else 1.0

    # ------------------------------------------------------------------ Ablauf
    def _arena_tick(self, now: float) -> None:
        with self._lock:
            fight = self.fight
            if not fight or now < fight["until"]:
                return
            phase = fight["phase"]
            if phase == "asked":
                self._cancel("text_expired")
            elif phase == "pick":
                self._clash(self._rng.choice(self._left()), now)  # nicht gewaehlt: Zufall
            elif phase == "finish":
                self.fight = None
                chat_games.release_stage(self.PLUGIN_ID)
            elif 2 in fight["score"]:
                self._finish(now)
            elif len(fight["used"]) < 2:
                fight["turn"] = len(fight["used"])
                self._phase("pick", now, self._num("pick_seconds", 10, 120))
                side = fight["sides"][fight["turn"]]
                self._shout("text_pick", only=side, user=side["user"], icon=self.ICONS[self._key(side)[0]], stats=" ".join(f"!{s}" for s in self._left()), seconds=int(self._num("pick_seconds", 10, 120)))
            else:
                self._clash(self._rng.choice(self._left()), now, drawn=True)

    def _left(self) -> list[str]:
        return [s for s in self.leek.STATS if s not in self.fight["used"]]

    def _phase(self, name: str, now: float, seconds: float, **extra: Any) -> None:
        fight = self.fight
        fight.update(phase=name, until=now + seconds)
        w3b = self._w3b()
        if w3b is None:
            return
        data = {"phase": name, "seconds": seconds, "sides": [s["show"] for s in fight["sides"]], "score": list(fight["score"]), "used": list(fight["used"]), "stats": list(self.leek.STATS),
                "turn": fight["turn"], "allin": fight["allin"], "stake": fight["stake"], **extra}
        try:
            w3b.game_event("leekmates", "arena", data=copy.deepcopy(data))
        except Exception as exc:
            self._arena_log(f"Overlay nicht erreichbar: {exc}")

    def _clash(self, stat: str, now: float, drawn: bool = False) -> None:
        fight = self.fight
        a, b = (s["stats"][stat] * s["shape"] for s in fight["sides"])
        winner = (0 if a > b else 1) if a != b else self._rng.randrange(2)
        fight["used"].append(stat)
        fight["score"][winner] += 1
        self._phase("clash", now, CLASH, stat=stat, winner=winner, drawn=drawn)
        fight["news"] = (now + 5, stat, winner)  # erst verraten, wenn das Overlay so weit ist

    def _arena_news(self, now: float) -> None:
        with self._lock:
            fight = self.fight
            if fight and fight.get("news") and now >= fight["news"][0]:
                _, stat, winner = fight.pop("news")
                sides = fight["sides"]
                self._shout("text_round", stat_icon=STAT_ICONS[stat], stat=stat.upper(), leek=sides[winner]["show"]["name"], rival_leek=sides[1 - winner]["show"]["name"],
                            score=f"{fight['score'][winner]}:{fight['score'][1 - winner]}")

    def _finish(self, now: float) -> None:
        fight = self.fight
        winner = fight["score"].index(2)
        won, lost = fight["sides"][winner], fight["sides"][1 - winner]
        rest = int(now + self._num("fight_rest_minutes", 0, 240) * 60)
        for side, field in ((won, "wins"), (lost, "losses")):
            pet = self._data["leeks"][side["id"]]
            pet[field] = pet.get(field, 0) + 1
            pet["rest_until"] = rest
        prize, bank = 0, self._bank()
        if fight["paid"] and bank:
            prize = fight["stake"] * 2
            bank.add(self._key(won), prize)
        fight["paid"] = False
        names = {"leek": won["show"]["name"], "rival_leek": lost["show"]["name"], "user": won["user"], "icon": self.ICONS[self._key(won)[0]], "rival": lost["user"], "rival_icon": self.ICONS[self._key(lost)[0]]}
        if fight["allin"]:
            taken = self._data["leeks"].pop(lost["id"])
            taken.update(id=won["id"], name=taken["name"] or self._title(taken)[:16])
            self._data["stables"].setdefault(won["id"], []).append(taken)
            self._sow(self._key(lost), lost["user"], now)
            self._shout("text_allin_won", stable_command=self._command("stable"), **names)
        else:
            self._shout("text_won", prize=prize, balance=bank.balance(self._key(won)) if bank else 0, **names)
        self._dirty = True
        self._save()
        self._phase("finish", now, FINISH, winner=winner, prize=prize)
        self._arena_log(f"{won['id']} besiegt {lost['id']}{' und bekommt den Lauch' if fight['allin'] else ''}")

    def _cancel(self, text: str) -> None:
        self._shout(text)
        self.fight = None

    def _arena_stop(self) -> None:
        """Plugin haelt an: Einsatz zurueck, Buehne frei."""
        fight, self.fight = self.fight, None
        if fight and fight["phase"] != "asked":
            bank = self._bank()
            if fight["paid"] and bank:
                for side in fight["sides"]:
                    bank.add(self._key(side), fight["stake"])
            try:
                self._w3b().game_event("leekmates", "arena", data={"phase": "stop"})
            except Exception:
                pass
            chat_games.release_stage(self.PLUGIN_ID)

    # ------------------------------------------------------------------ Stall
    def _stable_list(self, kid: str) -> str:
        pets = [p for p in (self._data["leeks"].get(kid), *self._data["stables"].get(kid, [])) if p]
        return ", ".join(f"{n}. {self._title(p)} ({self.leek.stage(p)}{', active' if n == 1 else ''})" for n, p in enumerate(pets, 1)) or "empty"

    def _stable_change(self, command: str, key: Key, user: str, rest: str) -> None:
        kid = ":".join(key)
        stable, number = self._data["stables"].get(kid, []), int(rest) - 2 if rest.isdigit() and len(rest) < 3 else -1
        if self.fight and any(s["id"] == kid for s in self.fight["sides"]):
            self._tell("text_arena_busy", key, user)
        elif not 0 <= number < len(stable):
            self._tell("text_stable", key, user, list=self._stable_list(kid), pick_command=self._command("pick"), free_command=self._command("free"))
        elif command == "pick":
            self._calls.pop(kid, None)
            stable[number], self._data["leeks"][kid] = self._data["leeks"][kid], stable[number]
            pet = self._data["leeks"][kid]
            pet.update(owner=user, platform=key[0], last_stream=0)
            pet.pop("wish_at", None)
            self._dirty = True
            self._show(pet, "show")
            self._tell("text_picked", key, user, pet)
        else:
            gone = stable.pop(number)
            self._dirty = True
            self._tell("text_freed", key, user, gone)
            self._arena_log(f"{kid} laesst {self._title(gone)} frei")

    # ------------------------------------------------------------------ Helfer
    @staticmethod
    def _key(side: dict[str, Any]) -> Key:
        platform, name = side["id"].split(":", 1)
        return platform, name

    def _arena_log(self, message: str) -> None:
        self._log(f"Arena: {message}")

    def _shout(self, text: str, only: dict[str, Any] | None = None, **values: Any) -> None:
        """Meldung auf den Plattformen beider Gegner."""
        a, b = self.fight["sides"]
        pets = self._data["leeks"]
        base = {"icon": self.ICONS[self._key(a)[0]], "user": a["user"], "rival_icon": self.ICONS[self._key(b)[0]], "rival": b["user"],
                "accept_command": self._command("accept"), "decline_command": self._command("decline"), "stake": self.fight["stake"]}
        for name, side in (("leek", a), ("rival_leek", b)):
            base[name] = side["show"]["name"] if "show" in side else self._title(pets[side["id"]]) if side["id"] in pets else ""
        platforms = {self._key(s)[0] for s in ([only] if only else (a, b))}
        say(self._host, self.PLUGIN_ID, [p for p in platforms if as_bool(self._get(f"announce_{p}"))], [fill(self._get(text), {**base, **values})])

    ARENA_TEXTS = {
        "text_challenge": "⚔️ {icon} @{user} challenges {rival_icon} @{rival} to LEEK & DESTROY: {leek} vs {rival_leek}, {stake} Lauchtaler each! @{rival}, type {accept_command} or {decline_command} within 60s",
        "text_allin": "💀 ALL IN! {icon} @{user} vs {rival_icon} @{rival}: {leek} against {rival_leek}. The winner TAKES THE LOSER'S LEEK! @{rival}, type {accept_command} only if you dare, or {decline_command} (60s)",
        "text_declined": "🐔 The fight between {leek} and {rival_leek} is off.",
        "text_expired": "⌛ {rival_icon} {rival} didn't show up. The fight is off.",
        "text_pick": "🎯 {icon} @{user}, choose your weapon within {seconds}s: {stats}",
        "text_round": "{stat_icon} {stat}: {leek} beats {rival_leek}! {score}",
        "text_won": "🏆 {icon} @{user} wins LEEK & DESTROY: {leek} beats {rival_leek}! +{prize} Lauchtaler, now {balance}",
        "text_allin_won": "🏆💀 {icon} @{user} wins it all: {leek} beats {rival_leek} and takes it home! See your leeks with {stable_command}. {rival_icon} @{rival} starts again with a fresh seed 🌱",
        "text_arena_how": "{icon} @{user}, challenge someone with {arena_command} @name",
        "text_no_rival": "{icon} @{user}, {rival} has no leek yet. {leek_command} plants one!",
        "text_too_young": "{icon} @{user}, {leek} is still a {stage}. Only fully grown leeks may fight!",
        "text_resting": "{icon} @{user}, {leek} is still recovering from the last fight. Ready in {time}.",
        "text_arena_busy": "{icon} @{user}, the arena is busy right now. Try again in a moment!",
        "text_stable": "{icon} @{user}, your leeks: {list}. Switch with {pick_command} 2, let one go with {free_command} 2",
        "text_stable_full": "{icon} @{user}, {leek} belongs to a full stable. No all in until a leek is let go with {free_command}.",
        "text_picked": "{icon} @{user}, {leek} is your active leek now!",
        "text_freed": "🕊️ {icon} @{user} let {leek} go. Farewell, little leek!",
    }
    ARENA_LABELS = {
        "challenge": ("Herausforderung", "Challenge"), "allin": ("Herausforderung All in", "All in challenge"), "declined": ("Abgelehnt", "Declined"), "expired": ("Nicht geantwortet", "No answer"), "pick": ("Wert wählen", "Choose a stat"),
        "round": ("Runde gewonnen", "Round won"), "won": ("Kampf gewonnen", "Fight won"), "allin_won": ("All in gewonnen", "All in won"), "arena_how": ("Ohne Gegner", "Without an opponent"), "no_rival": ("Gegner ohne Lauch", "Opponent without a leek"),
        "too_young": ("Zu jung zum Kämpfen", "Too young to fight"), "resting": ("Ruht sich aus", "Recovering"), "arena_busy": ("Arena belegt", "Arena busy"), "stable": ("Stall", "Stable"), "stable_full": ("Stall voll", "Stable full"), "picked": ("Lauch gewechselt", "Leek switched"), "freed": ("Freigelassen", "Let go")}
    ARENA_COMMANDS = {"arena": ("Herausfordern", "Challenge"), "allin": ("Um den Lauch kämpfen", "Fight for the leek"), "accept": ("Annehmen", "Accept"), "decline": ("Ablehnen", "Decline"),
                      "stable": ("Stall zeigen", "Show the stable"), "pick": ("Lauch wechseln", "Switch leeks"), "free": ("Lauch freilassen", "Let a leek go")}

    # ------------------------------------------------------------------ Vorfuehrung
    def _arena_demo(self, stop: Any) -> None:
        """Ganzer Kampf mit erfundenen Lauchen, ohne Chat, Speicher und Lauchtaler."""
        shows = []
        for platform, owner, name in (("twitch", "Anna", "Sir Leek"), ("kick", "Kiwi_22", "Hulk")):
            pet = {**self.leek.new(self._rng), "xp": 200, "owner": owner, "platform": platform, "name": name}
            pet["needs"].update(dict.fromkeys(pet["needs"], 90))
            for s in self._rng.sample(self.leek.STATS, 4):
                pet["stats"][s] = self._rng.randint(50, 95)
            shows.append({"show": {"name": name, "owner": owner, "platform": platform, "stage": "adult", "layers": self.leek.layers(pet)}, "stats": pet["stats"], "shape": 1.0, "id": f"demo:{owner}", "user": owner})
        with self._lock:
            self.fight = {"phase": "demo", "until": time.time() + 999, "allin": False, "stake": 20, "paid": False, "used": [], "score": [0, 0], "turn": 0, "sides": shows}
        fight = self.fight
        stop.wait(2.5)
        steps = [("intro", INTRO)]
        try:
            while not stop.is_set() and self.fight is fight and steps:
                name, seconds = steps.pop()
                with self._lock:
                    now = time.time()
                    if name == "clash":
                        self._clash(self._rng.choice(self._left()), now, drawn=len(fight["used"]) == 2)
                        fight.pop("news", None)
                        steps = [("finish", FINISH)] if 2 in fight["score"] else [("pick", 5.0)] if len(fight["used"]) < 2 else [("clash", CLASH)]
                    elif name == "finish":
                        self._phase("finish", now, FINISH, winner=fight["score"].index(2), prize=40)
                    else:
                        fight["turn"] = min(1, len(fight["used"]))
                        self._phase(name, now, seconds)
                        steps = [("clash", CLASH)] if name == "pick" else [("pick", 5.0)]
                    fight.update(phase="demo", until=now + 999)
                stop.wait(seconds)
        finally:
            with self._lock:
                if self.fight is fight:
                    self.fight = None
                    chat_games.release_stage(self.PLUGIN_ID)
