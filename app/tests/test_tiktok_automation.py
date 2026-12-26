from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from modules.integrations.tiktok_chat.plugin import TikTokChatPlugin
from modules.plugins.al3rtalot.plugin import Al3rtalotPlugin


class TikTokAutomationTests(unittest.TestCase):
    def test_ambiguous_composer_does_not_submit_message_twice(self) -> None:
        plugin = TikTokChatPlugin()
        plugin._ensure_sender_live_tab = Mock(return_value=(
            True, "bot", {"webSocketDebuggerUrl": "ws://tiktok-test"},
        ))
        plugin._cdp_call = Mock(side_effect=[
            {"result": {"result": {"value": {"ok": True}}}},
            {},
            {},
            {},
            {"result": {"result": {"value": {
                "cleared": False, "current": "timer text", "error": "",
            }}}},
        ])

        with patch("modules.integrations.tiktok_chat.plugin.time.sleep"):
            ok, detail = plugin.send_message("timer text", settings={
                "write_enabled": True,
                "unique_id": "creator",
            })

        self.assertTrue(ok)
        self.assertIn("submitted once", detail)
        self.assertEqual(plugin._cdp_call.call_count, 5)

    def test_like_event_uses_user_delta_not_room_total(self) -> None:
        plugin = TikTokChatPlugin()
        event = SimpleNamespace(count=37, total=12_345)

        self.assertEqual(plugin._like_count(event, "person-a"), 37)

    def test_personal_leaderboard_and_global_total_are_separate(self) -> None:
        plugin = Al3rtalotPlugin()
        plugin._write_live_value_exports = Mock()
        plugin._apply_like_threshold_rules = Mock()
        plugin._apply_global_like_threshold_rules = Mock()
        plugin._apply_automation_value = Mock()

        plugin._update_live_values({
            "platform": "tiktok", "event_type": "like",
            "username": "Person A", "user_id": "person_a", "amount": 600,
        })
        plugin._update_live_values({
            "platform": "tiktok", "event_type": "like",
            "username": "Person B", "user_id": "person_b", "amount": 800,
        })
        plugin._update_live_values({
            "platform": "tiktok", "event_type": "like",
            "username": "Person A", "user_id": "person_a", "amount": 300,
        })

        self.assertEqual(plugin._leaderboards["tiktok"]["likes"], {
            "person_a": 900,
            "person_b": 800,
        })
        self.assertEqual(plugin._tiktok_global_likes, 1_700)
        live = plugin._export_state["live_values"]["tiktok"]
        self.assertEqual(live["top_liker"]["user"], "Person A")
        self.assertEqual(live["top_liker"]["amount"], 900)
        self.assertEqual(live["global_like_total"]["amount"], 1_700)
        top_calls = [
            call.args[2:4]
            for call in plugin._apply_automation_value.call_args_list
            if call.args[1] == "top_liker"
        ]
        self.assertEqual(top_calls, [
            ("Person A", 600),
            ("Person B", 800),
            ("Person A", 900),
        ])

    def test_global_like_threshold_fires_each_bucket_once(self) -> None:
        plugin = Al3rtalotPlugin()
        rule = {
            "id": "global-1000", "platform": "tiktok",
            "value": "global_like_total", "likeThreshold": 1_000,
            "target": "meld", "action": "play", "scene": "Alerts", "source": "Global.mp4",
        }
        plugin._global_settings = Mock(return_value={"automation_rules": [rule]})
        plugin._run_automation_rule = Mock(return_value=True)

        plugin._apply_global_like_threshold_rules(2_050)
        plugin._apply_global_like_threshold_rules(2_900)

        self.assertEqual(plugin._run_automation_rule.call_count, 2)

    def test_new_live_resets_like_session(self) -> None:
        plugin = Al3rtalotPlugin()
        plugin._leaderboards["tiktok"]["likes"]["person_a"] = 900
        plugin._leaderboard_names["tiktok"]["likes"]["person_a"] = "Person A"
        plugin._tiktok_global_likes = 900
        plugin._like_threshold_fired.add("old-bucket")

        plugin.on_tiktok_live_state(True)

        self.assertEqual(plugin._leaderboards["tiktok"]["likes"], {})
        self.assertEqual(plugin._leaderboard_names["tiktok"]["likes"], {})
        self.assertEqual(plugin._tiktok_global_likes, 0)
        self.assertEqual(plugin._like_threshold_fired, set())

    def test_direct_follow_runs_latest_follower_automation(self) -> None:
        plugin = Al3rtalotPlugin()
        plugin._enabled = True
        plugin._apply_alert_automation = Mock()
        plugin._platforms["tiktok"].should_alert = Mock(return_value=False)

        plugin.on_message({
            "platform": "tiktok",
            "event_type": "tiktok_follow",
            "username": "New Follower",
            "user_id": "new_follower",
            "direct_bridge": True,
            "text": "followed the stream",
        })

        plugin._apply_alert_automation.assert_called_once()
        event = plugin._apply_alert_automation.call_args.args[0]
        self.assertEqual(event["event_type"], "follow")
        self.assertEqual(event["username"], "New Follower")


if __name__ == "__main__":
    unittest.main()
