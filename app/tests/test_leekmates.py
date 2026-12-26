from __future__ import annotations

import json
import random
import tempfile
import time
import unittest
from pathlib import Path

from shared import chat_games
from tests.test_leekrun import Host, load

ART = Path(__file__).resolve().parents[1] / "core/host/static/img/leekmates"


class LeekmatesTests(unittest.TestCase):
    def setUp(self):
        chat_games._stage = ""
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.mod = load("leekmates"); self.mod.LEEKS_FILE = self.file = Path(tmp.name) / "leeks.json"
        self.host, self.p, self.leek = Host(), self.mod.create_plugin(), self.mod.leek
        self.p._host, self.p._settings, self.p._loaded = self.host, {"enabled": True}, True
        lt = load("lauchtaler"); lt.ACCOUNTS_FILE = Path(tmp.name) / "a.json"
        self.bank = self.host.plugins["lauchtaler"] = lt.create_plugin()
        self.bank.start({"enabled": True, "announce_welcome": False}, self.host); self.addCleanup(self.bank.stop)

    def say(self, user, text, platform="twitch", **kw):
        before = len(self.host.sent); self.p._said.clear()
        self.p.on_message({"platform": platform, "user": user, "text": text, **kw}); time.sleep(.03)
        return self.host.sent[before:]

    def live(self, now): self.host.state.metrics = {"twitch": {"is_live": True, "is_live_ts": now}}
    def pet(self, kid="twitch:anna"): return self.p._data["leeks"][kid]

    def test_every_look_has_pictures(self):
        rng = random.Random(1); looks = set()
        for _ in range(1500):
            pet = self.leek.new(rng); pet["xp"] = rng.choice((0, 30, 90, 200))
            for s in self.leek.STATS: pet["stats"][s] = rng.randint(0, 100)
            for n in self.leek.NEEDS: pet["needs"][n] = rng.randint(0, 100)
            looks.update(self.leek.layers(pet))
        self.assertEqual([n for n in looks if not (ART / f"{n}.png").exists()], []); self.assertGreater(len(looks), 250)

    def test_plant_care_grow(self):
        self.assertIn("no leek yet", self.say("Anna", "!water")[0]); self.assertEqual(self.p._data["leeks"], {})
        self.assertIn("🟣 @Anna planted a leek", self.say("Anna", "!leek")[0]); self.assertEqual(self.leek.stage(self.pet()), "seed")
        self.assertIn("Anna's leek", self.say("Anna", "!water")[0]); self.assertIn("grew into a sprout", " ".join(self.say("Anna", "!feed")))
        self.assertEqual(self.bank.balance(("twitch", "anna")), 98); self.assertIn("too young", self.say("Anna", "!train power")[0])
        self.assertIn("doesn't need", self.say("Anna", "!water")[0])
        self.pet()["xp"] = 155; self.assertIn("grew into an adult", " ".join(self.say("Anna", "!pet")))
        json.dumps(self.host.events); self.assertNotIn("stats", json.dumps(self.host.events))
        self.p._save(); self.assertEqual(json.loads(self.file.read_text())["leeks"]["twitch:anna"]["xp"], 165)
        again = self.mod.create_plugin(); again._host = self.host; again._load(); self.assertEqual(again._data["leeks"], self.p._data["leeks"])

    def test_training_is_secret_and_limited(self):
        self.say("Anna", "!leek"); self.pet().update(xp=200); self.pet()["stats"]["brain"] = 20
        self.assertIn("choose what to train", self.say("Anna", "!train")[0])
        out = self.say("Anna", "!train brain")[0]; self.assertGreater(self.pet()["stats"]["brain"], 20); self.assertFalse(any(c.isdigit() for c in out), out)
        self.assertIn("worn out", self.say("Anna", "!train brain")[0]); self.assertEqual(self.bank.balance(("twitch", "anna")), 95)

    def test_names(self):
        self.say("Anna", "!leek"); self.assertIn("called Sir Leek", self.say("Anna", "!leekname Sir  Leek")[0])
        for bad in ("", "x" * 17, "a.com/b", "<b>", "@Bob"): self.assertIn("up to 16", self.say("Anna", f"!leekname {bad}")[0])
        self.assertEqual(self.say("Bob", "!leekunname @Anna"), []); self.assertEqual(self.pet()["name"], "Sir Leek")
        self.assertIn("belongs to Anna", self.say("Bob", "!leek @anna", platform="kick")[0])
        self.say("Mo", "!leekunname @Anna", raw_tags={"badges": "moderator/1"}); self.assertEqual(self.pet()["name"], "")

    def test_hunger_only_while_owner_is_here(self):
        self.say("Anna", "!leek"); self.say("Bob", "!leek"); now = time.time(); self.p._last_tick = now
        self.p._seen["twitch:bob"] = now - 7200; self.p.tick(now + 60)
        self.assertLess(self.pet()["needs"]["water"], 45); self.assertEqual(self.pet("twitch:bob")["needs"]["water"], 45)
        self.p._settings["only_live"] = True; water = self.pet()["needs"]["water"]
        self.p.tick(now + 120); self.assertEqual(self.pet()["needs"]["water"], water)
        self.live(now + 180); self.p.tick(now + 180); self.assertLess(self.pet()["needs"]["water"], water)

    def test_wishes_hatch_the_leek(self):
        """Wie beim ersten echten Versuch: alles einmal gemacht, danach muessen Wuensche kommen, bis er schluepft."""
        cure = {"thirsty": "!water", "hungry": "!feed", "bored": "!pet", "dirty": "!wash"}
        self.say("Anna", "!leek")
        for c in cure.values(): self.say("Anna", c)
        self.assertEqual(self.pet()["xp"], 40); self.assertIn("about 2 more wishes", self.say("Anna", "!leek")[0])
        now, minutes, wishes = time.time(), 0, 0; self.p._last_tick = now
        chat_games.claim_stage("leekrun"); self.pet()["wish_at"] = now; self.p.tick(now); self.assertEqual(self.p._calls, {}); chat_games.release_stage("leekrun")
        self.p._next_wish(self.pet(), now)
        while self.leek.stage(self.pet()) != "baby":
            minutes += 1; before = len(self.host.sent); self.p._seen["twitch:anna"] = now + minutes * 60; self.p.tick(now + minutes * 60); time.sleep(.02)
            if self.p._calls:
                wishes += 1; feeling = self.host.events[-1][1]["mood"]; self.assertIn(f"is {feeling}! Type {cure[feeling]}", self.host.sent[before])
                self.p._calls["twitch:anna"] = (self.p._calls["twitch:anna"][0], time.time() + 99)
                money = self.bank.balance(("twitch", "anna")); out = " ".join(self.say("Anna", cure[feeling])); self.assertIn("came to the rescue", out)
                self.assertEqual(self.bank.balance(("twitch", "anna")), money + 5 - 2 * (feeling == "hungry")); self.assertEqual(self.p._calls, {})
        self.assertEqual(wishes, 2); self.assertLess(minutes, 11); self.assertIn("has hatched", out); self.assertIn("!name", out)
        self.assertIn("called Hulk", self.say("Anna", "!name Hulk")[0]); self.assertIn("followed by a name", self.say("Anna", "!name")[0])

    def test_many_leeks_take_turns(self):
        now = time.time()
        for n in range(6): self.say(f"U{n}", "!leek"); self.pet(f"twitch:u{n}")["wish_at"] = now - n
        for n in range(6): self.p.tick(now + n * 46); self.p.tick(now + n * 46 + 5)
        self.assertEqual([d["id"][-1] for _, d in self.host.events if d["action"] == "call"], list("543210"))

    # ---- Arena
    def arena(self, a=None, b=None, now=None):
        for user, stats in (("Anna", a or {}), ("Bob", b or {})):
            if f"twitch:{user.lower()}" not in self.p._data["leeks"]: self.say(user, "!leek")
            pet = self.pet(f"twitch:{user.lower()}"); pet["xp"] = 200; pet["needs"].update(dict.fromkeys(pet["needs"], 90)); pet["stats"].update(dict.fromkeys(self.leek.STATS, 30)); pet["stats"].update(stats); pet.pop("rest_until", None)
    def step(self): self.p._arena_news(self.p.fight["until"]); self.p._arena_tick(self.p.fight["until"]); time.sleep(.03)
    def money(self, user): return self.bank.balance(("twitch", user))

    def test_fight_for_lauchtaler(self):
        self.arena({"brain": 80, "guts": 80}, {"stink": 80})
        out = self.say("Anna", "!arena @Bob")[0]; self.assertIn("🟣 @Anna challenges 🟣 @Bob to LEEK & DESTROY: Anna's leek vs Bob's leek", out); self.assertIn("20 Lauchtaler each", out)
        self.assertEqual((self.money("anna"), self.say("Cleo", "!accept"), self.p.fight["phase"]), (100, [], "asked"))
        self.say("Bob", "!accept"); self.assertEqual((self.money("anna"), self.money("bob"), chat_games._stage), (80, 80, "leekmates"))
        before = len(self.host.events); self.say("Anna", "!pet"); self.assertEqual(len(self.host.events), before)  # Bild gehoert dem Kampf
        self.step(); self.assertEqual(self.p.fight["phase"], "pick"); self.assertIn("!tough !charm !guts", self.host.sent[-1])
        self.say("Bob", "!stink"); self.assertEqual(self.p.fight["phase"], "pick")  # nicht dran
        self.say("Anna", "!brain"); self.assertEqual(self.p.fight["score"], [1, 0]); self.step(); self.assertIn("BRAIN: Anna's leek beats Bob's leek! 1:0", " ".join(self.host.sent))
        self.say("Bob", "!brain"); self.assertEqual(self.p.fight["phase"], "pick")  # schon benutzt
        self.say("Bob", "!stink"); self.assertEqual(self.p.fight["score"], [1, 1])
        self.p._rng = type("R", (random.Random,), {"choice": lambda s, x: "guts"})(); self.step(); self.assertEqual((self.p.fight["score"], self.p.fight["used"][-1]), ([2, 1], "guts"))
        self.step(); self.assertEqual((self.money("anna"), self.money("bob")), (120, 80)); self.assertIn("+40 Lauchtaler, now 120", self.host.sent[-1])
        self.step(); self.assertIsNone(self.p.fight); self.assertEqual(chat_games._stage, ""); self.assertIn("recovering", self.say("Anna", "!arena Bob")[0])
        data = json.dumps(self.host.events); self.assertNotIn('"stats": {', data); self.assertNotIn("shape\"", data)
        self.assertIn("Arena: 1 won, 0 lost", self.say("Anna", "!leek")[0])

    def test_allin_moves_the_leek(self):
        self.arena({"power": 90, "speed": 90}, {}); self.pet("twitch:bob")["name"] = "Hulk"; self.p._data["stream"] = 1
        self.assertIn("TAKES THE LOSER'S LEEK", self.say("Anna", "!allin @bob")[0]); self.say("Bob", "!accept"); self.step(); self.say("Anna", "!power"); self.step(); self.say("Bob", "!speed"); self.step()
        self.assertEqual(self.leek.stage(self.pet("twitch:bob")), "seed"); self.assertEqual([p["name"] for p in self.p._data["stables"]["twitch:anna"]], ["Hulk"]); self.assertEqual(self.money("anna"), 100)
        self.assertEqual(json.loads(self.file.read_text())["stables"]["twitch:anna"][0]["name"], "Hulk"); self.step()
        self.assertIn("1. Anna's leek (adult, active), 2. Hulk (adult)", self.say("Anna", "!stable")[0]); self.say("Anna", "!pick 2"); self.assertEqual(self.pet()["name"], "Hulk")
        self.say("Anna", "!free 1"); self.assertEqual(len(self.p._data["stables"]["twitch:anna"]), 1)
        self.p._data["stables"]["twitch:anna"].append(self.leek.new(random.Random())); self.arena(); self.assertIn("full stable", self.say("Anna", "!allin bob")[0]); self.p._data["stables"]["twitch:anna"].pop()
        self.assertIn("let Anna's leek go", self.say("Anna", "!free 2")[0]); self.assertEqual(self.p._data["stables"]["twitch:anna"], [])

    def test_arena_refusals(self):
        self.say("Anna", "!leek"); self.assertIn("still a seed", (self.say("Bob", "!leek"), self.say("Anna", "!arena Bob"))[1][0]); self.assertIn("no leek yet", self.say("Anna", "!arena Nobody")[0])
        self.arena(); self.assertIn("challenge someone", self.say("Anna", "!arena")[0]); self.assertIn("challenge someone", self.say("Anna", "!arena anna")[0])
        chat_games.claim_stage("bombalot"); self.assertIn("busy", self.say("Anna", "!arena bob")[0]); chat_games.release_stage("bombalot")
        self.say("Anna", "!arena bob"); self.assertIn("is off", self.say("Bob", "!decline")[0]); self.say("Anna", "!arena bob"); self.step(); self.assertIn("didn't show up", self.host.sent[-1]); self.assertIsNone(self.p.fight)
        self.bank.ensure(("twitch", "bob"), "Bob"); self.bank.spend(("twitch", "bob"), 95); self.say("Anna", "!arena bob"); self.assertIn("costs 20", self.say("Bob", "!accept")[0]); self.assertEqual((self.money("anna"), self.p.fight, chat_games._stage), (100, None, ""))

    def test_stop_refunds_and_neglect_weakens(self):
        self.arena({"power": 50}, {"power": 45}); self.pet()["needs"]["water"] = 5
        self.say("Anna", "!arena bob"); self.say("Bob", "!accept"); self.step(); self.step(); self.assertEqual(len(self.p.fight["used"]), 1)  # nicht gewaehlt: Zufall
        self.p.stop(); self.assertEqual((self.money("anna"), self.money("bob"), chat_games._stage), (100, 100, "")); self.p._stop.clear()
        self.say("Anna", "!arena bob"); self.say("Bob", "!accept"); self.step(); self.say("Anna", "!power"); self.assertEqual(self.p.fight["score"], [0, 1]); self.p.stop()

    def test_old_leeks_get_new_stats(self):
        self.say("Anna", "!leek"); pet = self.pet(); old = {s: pet["stats"][s] for s in ("power", "speed", "brain", "stink", "luck")}
        for d in ("stats", "blur"): pet[d] = {k: v for k, v in pet[d].items() if k in old}
        del self.p._data["stables"]; self.p._dirty = True; self.p._save()
        again = self.mod.create_plugin(); again._host = self.host; again._load(); new = again._data["leeks"]["twitch:anna"]["stats"]
        self.assertEqual({s: new[s] for s in old}, old); self.assertEqual(set(new), set(self.leek.STATS)); self.assertTrue(again._dirty)

    def test_streak(self):
        self.say("Anna", "!leek"); now = time.time()
        for n, expected in ((1, 1), (2, 2), (3, 3), (5, 1)):
            self.p._data["stream"] = n; self.pet()["needs"]["water"] = 50; out = " ".join(self.say("Anna", "!water"))
            self.assertEqual(self.pet()["streak"], expected); self.assertEqual("in a row" in out, expected > 1)
        self.p._data.update(stream=5, live_at=now); self.live(now + 60); self.p.tick(now + 60); self.assertEqual(self.p._data["stream"], 5)
        self.live(now + 20000); self.p.tick(now + 20000); self.assertEqual(self.p._data["stream"], 6)

    def test_broken_file_uses_backup(self):
        self.say("Anna", "!leek"); self.p._save(); self.p._load(); self.file.write_text("{kaputt")
        again = self.mod.create_plugin(); again._host = self.host; again._load()
        self.assertIn("twitch:anna", again._data["leeks"]); self.assertTrue(list(self.file.parent.glob("*corrupt*")))


if __name__ == "__main__":
    unittest.main()
