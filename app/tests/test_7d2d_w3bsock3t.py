from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch


PLUGIN_FILE = Path(__file__).resolve().parents[1] / "modules" / "plugins" / "7d2d-w3bsock3t" / "plugin.py"


def _module():
    spec = importlib.util.spec_from_file_location("test_7d2d_plugin", PLUGIN_FILE)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class SevenDaysWebsocketTests(unittest.TestCase):
    def test_player_snapshot_registers_online_player_without_counting_event(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            self.assertTrue(plugin.process_message('PlayerSnapshot {"player":{"name":"Alice"}}'))
            snapshot = plugin.runtime_snapshot()
            self.assertEqual([player["name"] for player in snapshot["players"]], ["Alice"])
            self.assertTrue(snapshot["players"][0]["online"])
            self.assertEqual(snapshot["event_counts"], {})
            self.assertEqual(snapshot["recent"], [])

    def test_player_roster_atomically_updates_online_players(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            plugin.process_message('PlayerRoster {"players":[{"name":"Alice"},{"name":"Bob"}]}')
            self.assertEqual([player["name"] for player in plugin.runtime_snapshot()["players"] if player["online"]], ["Alice", "Bob"])
            plugin.process_message('PlayerRoster {"players":[{"name":"Bob"}]}')
            self.assertEqual([player["name"] for player in plugin.runtime_snapshot()["players"] if player["online"]], ["Bob"])

    def test_enhanced_roster_syncs_scoreboard_counters_exactly(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            message = 'PlayerRoster {"players":[{"name":"Alice","enemy_kills":16,"player_kills":0,"deaths":4,"level":3,"game_stage":3}]}'

            self.assertTrue(plugin.process_message(message))
            self.assertTrue(plugin.process_message(message))

            events = plugin.runtime_snapshot()["players"][0]["events"]
            self.assertEqual(events["PlayerKillZombie"], 16)
            self.assertEqual(events["PlayerDeath"], 4)

    def test_events_are_stored_separately_per_player(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            self.assertTrue(plugin.process_message('PlayerKillEntity {"player":{"name":"Alice"},"entity":"zombieArlene","animal":false,"zombie":true,"weaponType":"gunPistol","headshot":true}'))
            self.assertTrue(plugin.process_message('PlayerKillEntity {"player":{"name":"Bob"},"entity":"zombieMoe","animal":false,"zombie":true,"weaponType":"meleeClub","headshot":false}'))
            self.assertTrue(plugin.process_message('PlayerDeath {"player":{"name":"Alice"}}'))
            snapshot = plugin.runtime_snapshot()
            alice = next(player for player in snapshot["players"] if player["name"] == "Alice")
            bob = next(player for player in snapshot["players"] if player["name"] == "Bob")
            alice_kill = json.loads((Path(alice["folder"]) / "PlayerKillEntity.json").read_text(encoding="utf-8"))
            alice_death = json.loads((Path(alice["folder"]) / "PlayerDeath.json").read_text(encoding="utf-8"))
            bob_kill = json.loads((Path(bob["folder"]) / "PlayerKillEntity.json").read_text(encoding="utf-8"))
            self.assertEqual(alice_kill["count"], 1)
            self.assertEqual(alice_death["count"], 1)
            self.assertEqual(bob_kill["count"], 1)
            self.assertNotEqual(alice["folder"], bob["folder"])

    def test_damage_accumulates_and_unknown_events_are_rejected(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            self.assertTrue(plugin.process_message('PlayerDamage {"player":{"name":"A/B"},"damage":12,"cause":"fall"}'))
            self.assertTrue(plugin.process_message('PlayerDamage {"player":{"name":"A/B"},"damage":"8","cause":"fall"}'))
            self.assertFalse(plugin.process_message('MadeUpEvent {"player":{"name":"A/B"}}'))
            player = plugin.runtime_snapshot()["players"][0]
            record = json.loads((Path(player["folder"]) / "PlayerDamage.json").read_text(encoding="utf-8"))
            self.assertEqual(record["count"], 2)
            self.assertEqual(record["total_damage"], 20)
            self.assertNotIn("/", Path(player["folder"]).name)
            result = plugin.reset_counters("A/B", "PlayerDamage")
            reset_record = json.loads((Path(player["folder"]) / "PlayerDamage.json").read_text(encoding="utf-8"))
            self.assertEqual(result["count"], 1)
            self.assertEqual(reset_record["count"], 0)
            self.assertEqual(reset_record["total_damage"], 0)
            self.assertIn("reset_at", reset_record)

    def test_vanilla_swarms_also_advance_opponent_counter(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            for entity in ("BeeSwarm", "InsectSwarm"):
                self.assertTrue(plugin.process_message(
                    f'PlayerKillEntity {{"player":{{"name":"Alice"}},"entity":"{entity}","animal":true,"zombie":false}}'
                ))
                self.assertTrue(plugin.process_message(
                    f'PlayerKillAnimal {{"player":{{"name":"Alice"}},"entity":"{entity}"}}'
                ))

            events = plugin.runtime_snapshot()["players"][0]["events"]
            self.assertEqual(events["PlayerKillEntity"], 2)
            self.assertEqual(events["PlayerKillAnimal"], 2)
            self.assertEqual(events["PlayerKillZombie"], 2)

    def test_normal_animal_does_not_advance_opponent_counter(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            self.assertTrue(plugin.process_message(
                'PlayerKillAnimal {"player":{"name":"Alice"},"entity":"Wolf"}'
            ))

            events = plugin.runtime_snapshot()["players"][0]["events"]
            self.assertEqual(events["PlayerKillAnimal"], 1)
            self.assertEqual(events.get("PlayerKillZombie", 0), 0)

    def test_counter_can_be_set_to_exact_value(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            result = plugin.set_counter("Alice", "PlayerKillZombie", 123)

            self.assertEqual(result["value"], 123)
            self.assertEqual(plugin.runtime_snapshot()["players"][0]["events"]["PlayerKillZombie"], 123)
            record = json.loads(Path(result["file"]).read_text(encoding="utf-8"))
            self.assertEqual(record["count"], 123)

    def test_damage_setter_updates_displayed_total(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            result = plugin.set_counter("Alice", "PlayerDamage", 456)

            record = json.loads(Path(result["file"]).read_text(encoding="utf-8"))
            self.assertEqual(record["count"], 456)
            self.assertEqual(record["total_damage"], 456)

    def test_counter_reset_is_scoped_and_does_not_reset_join_leave(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            plugin = module.SevenDaysWebsocketPlugin()
            plugin.process_message('PlayerDeath {"player":{"name":"Alice"}}')
            plugin.process_message('PlayerDeath {"player":{"name":"Bob"}}')
            plugin.process_message('PlayerJoin {"player":{"name":"Alice"}}')
            result = plugin.reset_counters("Alice")
            snapshot = plugin.runtime_snapshot()
            alice = next(player for player in snapshot["players"] if player["name"] == "Alice")
            bob = next(player for player in snapshot["players"] if player["name"] == "Bob")
            self.assertEqual(result["count"], 1)
            self.assertEqual(alice["events"]["PlayerDeath"], 0)
            self.assertEqual(alice["events"]["PlayerJoin"], 1)
            self.assertEqual(bob["events"]["PlayerDeath"], 1)

    def test_transparent_overlay_serves_state_and_avatar(self):
        module = _module()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, "OUTPUT_ROOT", Path(temporary) / "players"), patch.object(module, "SOURCE_OVERRIDES_FILE", Path(temporary) / "sources.json"):
            avatar = Path(temporary) / "alice.png"
            avatar.write_bytes(b"test-image")
            plugin = module.SevenDaysWebsocketPlugin()
            plugin._settings = {**plugin.default_settings(), "overlay_port": 0, "avatars_text": f"Alice={avatar}"}
            plugin.process_message('PlayerDeath {"player":{"name":"Alice"}}')
            plugin._overlay_server = module._OverlayServer(0, plugin)
            plugin._overlay_port = int(plugin._overlay_server.server_address[1])
            plugin._overlay_thread = __import__("threading").Thread(target=plugin._overlay_server.serve_forever, daemon=True)
            plugin._overlay_thread.start()
            try:
                origin = f"http://127.0.0.1:{plugin._overlay_port}"
                html = urllib.request.urlopen(plugin.overlay_url(), timeout=2).read().decode("utf-8")
                index_html = urllib.request.urlopen(origin + "/overlay", timeout=2).read().decode("utf-8")
                state = json.loads(urllib.request.urlopen(origin + "/state", timeout=2).read())
                image = urllib.request.urlopen(origin + "/avatar?player=Alice", timeout=2).read()
                specific_html = urllib.request.urlopen(plugin.source_url("Alice", "PlayerDeath"), timeout=2).read().decode("utf-8")
                request = urllib.request.Request(origin + "/source-settings", data=json.dumps({"player": "Alice", "event": "PlayerDeath", "settings": {"font_size": 52, "position_x": 123, "position_y": 45, "avatar_path": str(avatar)}}).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
                saved = json.loads(urllib.request.urlopen(request, timeout=2).read())
                edited = json.loads(urllib.request.urlopen(origin + "/state?player=Alice&event=PlayerDeath", timeout=2).read())
                self.assertIn("background:transparent", html)
                self.assertIn("DefaultUser", index_html)
                self.assertEqual(index_html.count("Öffnen / Bearbeiten"), len(module.EVENTS))
                self.assertIn("PlayerDeath", specific_html)
                self.assertIn("queryLocalFonts", specific_html)
                self.assertIn("id='align'", specific_html)
                self.assertIn("fitAutoWidths", specific_html)
                self.assertEqual(state["players"][0]["deaths"], 1)
                self.assertEqual(image, b"test-image")
                self.assertTrue(saved["ok"])
                self.assertEqual(edited["style"]["font_size"], 52)
                self.assertEqual(edited["style"]["position_x"], 123)
            finally:
                plugin._stop_overlay()


if __name__ == "__main__":
    unittest.main()
