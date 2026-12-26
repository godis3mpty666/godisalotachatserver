from __future__ import annotations

import importlib.util
import json
import random
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from shared import chat_games

ROOT = Path(__file__).resolve().parents[1] / "modules" / "plugins"


def load(name):
    spec = importlib.util.spec_from_file_location(f"test_{name}_mod", ROOT / name / "plugin.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


class Host:
    def __init__(self): self.events, self.sent, self.plugins, self.state = [], [], {}, SimpleNamespace(metrics={})
    def get_plugin(self, name): return self if name == "w3brows3r" else self.plugins.get(name)
    def game_event(self, kind, phase, data=None, **k): json.dumps(data); self.events.append((phase, data)); return True
    def platform_settings(self, _): return {"bot": "MyBot"}
    def send_platform_message(self, p, m, **k): self.sent.append(m); return True
    def set_status(self, *a): pass
    def log(self, *a): pass


class LeekRunTests(unittest.TestCase):
    def setUp(self):
        chat_games._stage = ""
        self.host, self.p = Host(), load("leekrun").create_plugin()
        self.p._host, self.p._settings = self.host, {"enabled": True}
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.p.__class__.__init__.__globals__["STATE_FILE"] = self.state = Path(tmp.name) / "state.json"
        lt = load("lauchtaler"); lt.ACCOUNTS_FILE = Path(tmp.name) / "a.json"
        self.bank = self.host.plugins["lauchtaler"] = lt.create_plugin()
        self.bank.start({"enabled": True, "announce_welcome": False}, self.host); self.addCleanup(self.bank.stop)

    def say(self, user, text, **kw): self.p.on_message({"platform": "twitch", "user": user, "text": text, **kw})
    def next(self): self.p.tick(self.p._race["until"])
    def total(self): return sum(a["points"] for a in self.bank._accounts.values())

    def test_simulation_is_consistent_and_varied(self):
        race, winners = self.p.__class__.__init__.__globals__["race"], {}
        for seed in range(600):
            runs = race.simulate(random.Random(seed), 6, 32)
            order = race.ranking(runs); winners[order[0]] = winners.get(order[0], 0) + 1
            self.assertEqual(len({r["fin"] for r in runs}), 6)
            self.assertTrue(all(24 < r["fin"] < 46 for r in runs), [r["fin"] for r in runs])
            for r in runs:
                self.assertEqual((r["kf"][0], r["kf"][-1][1]), ([0.0, 0.0], 1.0))
                self.assertTrue(all(a[0] <= b[0] and a[1] <= b[1] for a, b in zip(r["kf"], r["kf"][1:])))
        self.assertTrue(all(60 < winners[i] < 140 for i in range(6)), winners)

    def test_countdown_reminders_and_busy_answer(self):
        self.say("Anna", "!leekrun"); self.say("Bob", "!join"); time.sleep(.05)
        self.assertIn("starts in 1 minute. Type !join", self.host.sent[-1]); self.assertIn("entry 10 Lauchtaler", self.host.sent[-1])
        until, before = self.p._race["until"], len(self.host.sent)
        for left in (45, 30, 29.8, 20, 10, 9.8, 1): self.p.tick(until - left)
        time.sleep(.05); new = self.host.sent[before:]
        self.assertEqual(len(new), 2, new); self.assertIn("in 30 seconds!", new[0]); self.assertIn("in 10 seconds!", new[1]); self.assertIn("so far: 2", new[0])
        self.next(); before = len(self.host.sent); self.say("Cleo", "!join"); self.say("Cleo", "!leekrun"); time.sleep(.05)
        self.assertEqual([m for m in self.host.sent[before:] if "still running" in m], ["🟣 @Cleo, another game is still running. Try again in a moment!"])
        self.assertEqual(self.p._span(90), "1 minute 30 seconds")

    def test_full_race_pays_pot(self):
        self.say("Bob", "!join"); self.assertIsNone(self.p._race)  # ohne Rennen stumm
        self.say("Anna", "!leekrun"); self.say("Bob", "!join"); self.say("Bob", "!join"); self.say("MyBot", "!join")
        self.say("Cleo", "!join"); self.say("Dan", "!leekrun")
        self.assertEqual([r["name"] for r in self.p._race["runners"]], ["Anna", "Bob", "Cleo", "Dan"])
        self.assertEqual(self.total(), 400 - 40)
        self.next(); self.say("Eve", "!join"); self.assertEqual(len(self.p._race["runners"]), 4)
        self.next(); self.assertEqual(self.total(), 360 + 60)  # Topf 4 x (10 + 5)
        time.sleep(.05); self.assertEqual([p for p, _ in self.host.events], ["open", "join", "join", "join", "go", "result"])
        self.assertIn("wins the Leek Run", self.host.sent[-2]); self.assertIn("wins 30 Lauchtaler and now has 120", self.host.sent[-1])
        self.next(); self.assertIsNone(self.p._race); self.assertEqual(chat_games._stage, "")
        self.say("Bob", "!leekrun"); self.assertIsNone(self.p._race)  # Pause

    def test_never_same_winner_twice(self):
        self.p._settings.update(cooldown_minutes=0); last = None
        for _ in range(60):
            self.bank.ensure(("twitch", "anna"), "Anna"); self.bank.add(("twitch", "anna"), 50)
            self.bank.ensure(("twitch", "bob"), "Bob"); self.bank.add(("twitch", "bob"), 50)
            self.p._race_end = 0; self.say("Anna", "!leekrun"); self.say("Bob", "!join"); self.next()
            winner = self.p._race["runners"][self.p._race["order"][0]]["name"]
            self.assertNotEqual(winner, last); last = winner; self.next(); self.next()

    def test_alone_cancelled_and_one_game_at_a_time(self):
        self.assertTrue(chat_games.claim_stage("bombalot"))
        self.say("Anna", "!leekrun"); self.assertIsNone(self.p._race); time.sleep(.05); self.assertIn("another game", self.host.sent[-1])
        chat_games.release_stage("bombalot"); self.say("Anna", "!leekrun"); self.assertFalse(chat_games.claim_stage("bombalot"))
        self.next(); self.assertIsNone(self.p._race); self.assertEqual(self.bank.balance(("twitch", "anna")), 100)  # allein: Absage, Geld zurueck
        time.sleep(.05); self.assertIn("Nobody dared", self.host.sent[-1]); self.assertEqual(self.host.events[-1][0], "stop")
        self.say("Anna", "!leekrun"); self.say("Bob", "!join"); self.next(); self.assertEqual(sorted(r["name"] for r in self.p._race["runners"]), ["Anna", "Bob"])
        self.p.stop(); self.assertEqual(self.bank.balance(("twitch", "anna")), 100)  # Abbruch: Geld zurueck
        self.assertTrue(chat_games.claim_stage("bombalot"))

    def test_playable_every_30_minutes(self):
        mod = {"raw_tags": {"badges": "broadcaster/1"}}
        def ask(ago, user="Anna", platform="kick", **kw):
            self.p._race_end, self.p._last_hint, before = time.time() - ago, 0, len(self.host.sent)
            self.p.on_message({"platform": platform, "user": user, "text": "!leekrun", **kw}); time.sleep(.05)
            return self.host.sent[before:]
        self.assertEqual(ask(60 * 5 - 1), ["⏳ 🟢 @Anna, the leeks are worn out! The next Leek Run is possible in 26 minutes."])
        self.assertIn("in 20 seconds.", ask(60 * 30 - 20 + .5, platform="youtube")[0]); self.assertIn("🔴 @Boss", ask(60, "Boss", "youtube", **mod)[0])
        self.assertIsNone(self.p._race)
        self.p._settings["cooldown_for_mods"] = False; self.assertIn("🟣 Boss opens", ask(60, "Boss", "twitch", **mod)[0]); self.p.stop(); self.p._stop.clear()
        self.assertIn("🟢 Anna opens", ask(60 * 30)[0]); self.say("Bob", "!join"); self.next(); self.next(); time.sleep(.05)
        self.assertIn("🟣 Bob", " ".join(self.host.sent)); self.assertAlmostEqual(json.loads(self.state.read_text())["race_end"], self.p._race_end)
        again = type(self.p)(); again.start({"enabled": False}, self.host); self.assertGreater(again._race_end, 0)  # uebersteht Neustart

    def test_poor_cannot_start(self):
        self.bank._settings["welcome_amount"] = 3
        self.say("Anna", "!leekrun"); self.assertIsNone(self.p._race); self.assertEqual(chat_games._stage, "")
        time.sleep(.05); self.assertIn("only have 3", self.host.sent[-1])


if __name__ == "__main__":
    unittest.main()
