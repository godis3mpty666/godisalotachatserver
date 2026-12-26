from __future__ import annotations

import importlib.util
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

FILE = Path(__file__).resolve().parents[1] / "modules" / "plugins" / "bombalot" / "plugin.py"
spec = importlib.util.spec_from_file_location("test_bombalot_plugin", FILE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class W3b:
    def __init__(self): self.calls = []
    def bomb_event(self, phase, user="", platform=""): self.calls.append((phase, user, platform)); return True


class Host:
    def __init__(self):
        self.w3b, self.sent = W3b(), []
        self.state = SimpleNamespace(metrics={})
        self.bank = None
    def get_plugin(self, name): return self.w3b if name == "w3brows3r" else self.bank
    def platform_settings(self, _): return {"bot": "MyBot"}
    def send_platform_message(self, p, m, **k): self.sent.append((p, m)); return True
    def set_status(self, *a): pass
    def log(self, *a): pass


class BombalotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        p = patch.object(module, "STATE_FILE", Path(tmp.name) / "state.json"); p.start(); self.addCleanup(p.stop)
        self.host, self.p = Host(), module.BombalotPlugin()
        self.p._host, self.p._settings = self.host, {"enabled": True}
        self.now = time.time()

    def say(self, user, text="hi", platform="twitch", **kw):
        self.p.on_message({"platform": platform, "user": user, "text": text, **kw})

    def begin(self):
        self.say("Anna"); self.say("Max Muster", platform="tiktok")
        self.say("Chef", "!bomb @anna", badges=[{"kind": "broadcaster"}])
        self.assertEqual(self.p._round["holder"], ("twitch", "anna"))

    def hold(self, platform, name):
        self.p._round.update(holder=(platform, name.casefold()), name=name)

    def test_anyone_starts_bots_do_not_play(self):
        self.p._settings["everyone_can_start"] = False
        self.say("Anna"); self.say("MyBot"); self.say("nightbot")
        self.say("Bert", "!bomb @Anna"); self.assertIsNone(self.p._round)
        self.p._settings["everyone_can_start"] = True
        self.say("Bert", "!bomb @MyBot"); self.assertIsNone(self.p._round)
        self.say("Bert", "!bomb @ Anna"); self.assertEqual(self.p._round["name"], "Anna")
        self.assertEqual(len(self.p._players), 2)

    def test_throw_only_by_holder_across_platforms(self):
        self.begin()
        self.say("Chef", "!throw bomb @Anna"); self.assertEqual(self.p._round["passes"], 0)
        self.say("Anna", "!throw bomb @Unbekannt"); self.assertEqual(self.p._round["name"], "Anna")
        self.say("Anna", "!throw bomb @Anna"); self.assertEqual(self.p._round["name"], "Anna")
        self.say("Anna", "!THROW @max muster hihi"); self.assertEqual(self.p._round["holder"], ("tiktok", "max muster"))
        self.say("Max Muster", "!throw", platform="tiktok"); self.assertNotEqual(self.p._round["name"], "Max Muster")

    def test_glow_then_boom_and_no_time_sent(self):
        self.begin(); r = self.p._round
        self.assertTrue(self.now < r["glow"] < r["boom"] <= time.time() + 90)
        self.p.tick(r["glow"]); self.p.tick(r["glow"] if r["glow"] != float("inf") else self.now + 1)
        self.p.tick(r["boom"]); self.assertIsNone(self.p._round)
        self.assertEqual(self.host.w3b.calls, [("start", "Anna", "twitch"), ("glow", "", ""), ("boom", "Anna", "twitch")])

    def wait_sent(self, n):
        for _ in range(100):
            if len(self.host.sent) >= n: break
            time.sleep(.01)
        return self.host.sent

    def test_streamer_can_target_silent_user(self):
        self.say("Chef", "!bomb @viewer_one \u034f\U000e0000", badges=[{"kind": "broadcaster"}])
        self.assertEqual(self.p._round["holder"], ("twitch", "viewer_one"))
        self.assertEqual(self.wait_sent(1), [("twitch", "💣 Chef throws the bomb to @viewer_one! Quick, pass it on: !throw @name")])
        self.say("viewer_one", "!throw bomb @Chef"); self.assertEqual(self.p._round["name"], "Chef")
        self.assertIn("viewer_one ➜ @Chef", self.wait_sent(2)[1][1])
        self.p.tick(self.p._round["boom"]); self.assertIn("BOOM! Chef", self.wait_sent(3)[2][1])

    def test_every_refusal_is_explained(self):
        self.say("Bert", "!bomb @niemand"); self.assertIn("nobody else", self.wait_sent(1)[0][1])
        self.p._last_hint = 0; self.say("Anna"); self.say("Bert", "!bomb @niemand")
        self.assertIn("isn't active", self.wait_sent(2)[1][1]); self.assertIsNone(self.p._round)
        self.p._last_hint = 0; self.p._round_end = time.time(); self.say("Bert", "!bomb @Anna")
        self.assertRegex(self.wait_sent(3)[2][1], r"in \d+s\.")
        self.p._last_hint = self.p._round_end = 0; self.say("Bert", "!bomb @Anna"); self.wait_sent(4)
        self.say("Bert", "!bomb @Anna"); self.assertIn("Anna has it", self.wait_sent(5)[4][1])

    def test_old_spellings_work_and_stray_throw_is_silent(self):
        self.say("Streamer1"); self.say("viewer_one", "!throw bomb Streamer1")
        time.sleep(.05); self.assertEqual(self.host.sent, [])
        self.say("viewer_one", "!Start bomb Streamer1"); self.assertEqual(self.p._round["name"], "Streamer1")
        self.say("viewer_one", "!throw @Streamer1"); self.assertEqual(self.p._round["passes"], 0)
        self.say("Streamer1", "!throw bomb viewer_one"); self.assertEqual(self.p._round["name"], "viewer_one")
        self.say("viewer_one", "!throw bomb"); self.assertEqual(self.p._round["name"], "Streamer1")

    def test_optional_hop(self):
        self.begin(); r = self.p._round; r.update(since=self.now, glow=self.now + 98, boom=self.now + 99)
        self.p.tick(self.now + 50); self.assertEqual(r["name"], "Anna")
        self.p._settings["hop_seconds"] = 20
        self.p.tick(self.now + 51); self.assertNotEqual(r["name"], "Anna")

    def test_auto_start_needs_quiet_pause_and_live(self):
        self.say("Anna"); self.say("Bert"); self.p._last_end = self.now
        self.p.tick(self.now + 21 * 60); self.assertIsNone(self.p._round)  # nicht live
        self.host.state.metrics["twitch"] = {"is_live": True, "is_live_ts": self.now + 21 * 60}
        self.p._last_chat = self.now + 20 * 60
        self.p.tick(self.now + 21 * 60); self.assertIsNone(self.p._round)  # Chat aktiv
        self.p._last_chat = self.now
        self.p.tick(self.now + 21 * 60); self.assertIsNotNone(self.p._round)


    # ---- Lauchtaler
    def bank(self, **settings):
        file = Path(__file__).resolve().parents[1] / "modules" / "plugins" / "lauchtaler" / "plugin.py"
        s = importlib.util.spec_from_file_location("test_lauchtaler_plugin", file)
        self.lt = importlib.util.module_from_spec(s); s.loader.exec_module(self.lt)
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.lt.ACCOUNTS_FILE = Path(tmp.name) / "accounts.json"
        return self.reopen({"enabled": True, **settings})

    def reopen(self, settings):
        if self.host.bank: self.host.bank.stop()
        b = self.host.bank = self.lt.create_plugin(); b.start(settings, self.host); self.addCleanup(b.stop)
        return b

    def both(self, user, text="hi", **kw):
        self.say(user, text, **kw)  # Spiel vor Kasse: unguenstigste Reihenfolge
        self.host.bank.on_message({"platform": "twitch", "user": user, "text": text, **kw})

    def points(self, *names): return [self.host.bank.balance(("twitch", n.lower())) for n in names]

    def test_welcome_once_message_points_and_persistence(self):
        b = self.bank()
        self.both("Anna"); self.assertEqual(self.points("Anna"), [100])
        self.assertIn("You get 100 Lauchtaler", self.wait_sent(1)[0][1])
        self.both("Anna", "hello"); self.both("Anna", "spam"); self.both("Anna", "!throw"); self.both("MyBot")
        self.assertEqual(self.points("Anna", "MyBot"), [102, 0])
        b = self.reopen({"enabled": True}); self.both("Anna", "!taler")
        self.assertEqual(self.points("Anna"), [102]); self.assertIn("you have 102 Lauchtaler", [m for _, m in self.wait_sent(3)][-1])
        self.lt.ACCOUNTS_FILE.write_text("{kaputt"); b._dirty = False
        self.reopen({"enabled": True}); self.assertEqual(self.points("Anna"), [102])  # aus der Sicherung

    def test_round_pays_starter_more_and_charges_loser(self):
        self.bank(announce_welcome=False)
        self.both("Bert"); self.both("Cleo"); self.p._last_end = time.time()  # frisch geladen: trotzdem keine Pause
        self.both("Anna", "!bomb @Bert")
        self.assertEqual(self.points("Anna", "Bert", "Cleo"), [75, 100, 100])
        self.both("Bert", "!throw bomb @Cleo"); self.assertEqual(self.p._round["name"], "Cleo")
        self.p.tick(self.p._round["boom"])
        self.assertEqual(self.points("Anna", "Bert", "Cleo"), [125, 115, 50])
        sent = [m for _, m in self.wait_sent(4)]
        self.assertEqual(sent[-2:], ["💥 BOOM! Cleo blew up, loses 50 Lauchtaler and now has 50.",
                                     "🥬 @Anna wins 50 Lauchtaler and now has 125 · @Bert wins 15 Lauchtaler and now has 115"])

    def test_no_throw_refunds_and_starter_can_lose(self):
        self.bank(announce_welcome=False); self.both("Bert"); self.p._last_end = time.time()  # frisch geladen: trotzdem keine Pause
        self.both("Anna", "!bomb @Bert"); self.p.tick(self.p._round["boom"])
        self.assertEqual(self.points("Anna", "Bert"), [100, 50])
        self.p._round_end = 0; self.both("Anna", "!bomb @Bert"); self.both("Bert", "!throw @Anna")
        self.p.tick(self.p._round["boom"]); self.assertEqual(self.points("Anna", "Bert"), [25, 65])

    def test_too_poor_and_never_negative(self):
        self.bank(announce_welcome=False, welcome_amount=10); self.both("Bert"); self.p._last_end = time.time()  # frisch geladen: trotzdem keine Pause
        self.both("Anna", "!bomb @Bert"); self.assertIsNone(self.p._round)
        self.assertIn("costs 25 Lauchtaler, but you only have 10", self.wait_sent(1)[0][1])
        self.assertEqual(self.host.bank.take(("twitch", "anna"), 50), 10); self.assertEqual(self.points("Anna"), [0])


if __name__ == "__main__":
    unittest.main()
