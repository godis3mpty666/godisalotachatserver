import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from unittest import TestCase
from modules.plugins.w3brows3r import plugin as w


class TikTokCommands(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        files = patch.object(w, "W3C_SPENT_FILE", Path(tmp.name)/"spent.json")
        files.start()
        self.addCleanup(files.stop)
        self.p = w.W3brows3rPlugin()
        self.p._host = Mock()
        self.p.page = Mock(return_value=True)
        self.p.trigger_page = Mock(return_value=True)
        self.send = self.p._host.send_platform_message
        self.entry = dict(id="x", type="command", enabled=True, command="!x", name="X", page="x",
                          platforms=["tiktok"], like_cost=50, cooldown=60, user_cooldown=0,
                          texts=dict(success="ok {likes}", insufficient="need {missing}", cooldown="wait"))
        w._w3c_state(self.p)["data"] = dict(entries=[self.entry], settings={})
        self.p.command_room("1")

    def chat(self, mid, uid="a", platform="tiktok"):
        w._w3c_handle(self.p, dict(platform=platform, source_plugin_id=platform+"_chat", message_type="chat",
                                   user="same", text="!x", raw=dict(w3c=dict(uid=uid, mid=mid, room="1"))))

    def credit(self, mid, count):
        self.p.command_likes(dict(uid="a", mid=mid, room="1"), "same", count)

    def test_strict_credit(self):
        self.credit("1", 49)
        self.credit("1", 49)
        self.credit("2", 0)
        self.credit("", 999)
        self.chat("c")
        self.assertEqual(self.send.call_args.args, ("tiktok", "need 1"))
        self.credit("3", 1)
        self.chat("d", "b")
        self.assertEqual(self.send.call_args.args, ("tiktok", "need 50"))
        self.chat("e", platform="twitch")
        self.p.trigger_page.assert_not_called()
        self.entry["cooldown"] = 0
        self.chat("f")
        self.chat("g")
        self.p.trigger_page.assert_called_once()
        self.assertEqual(self.send.call_args.args, ("tiktok", "need 50"))

    def test_retry(self):
        self.credit("1", 100)
        self.chat("c")
        self.chat("c")
        self.send.assert_called_once_with("tiktok", "ok 50", sender="w3c_tiktok")
        self.chat("d")
        self.chat("e")
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.send.call_args.args, ("tiktok", "wait"))
        with patch.object(w.time, "time", return_value=w.time.time()+61):
            self.chat("f")
        self.assertEqual(self.send.call_args.args, ("tiktok", "ok 0"))

    def test_rooms(self):
        self.credit("1", 100)
        self.p.command_room("1")
        self.chat("c")
        self.p.trigger_page.assert_called_once()
        self.p.command_room("2")
        self.credit("2", 100)
        self.assertFalse(w._w3c_state(self.p)["earned"])

    def test_reload_and_replay(self):
        self.credit("1", 80)
        self.chat("c")
        reloaded = w.W3brows3rPlugin()
        reloaded.command_room("1")
        ident = dict(uid="a", mid="1", room="1")
        reloaded.command_likes(ident, "same", 80)
        self.assertEqual(w._w3c_balance(reloaded, ident), ("a", 80, 30))
        with patch.object(w.time, "time", return_value=w.time.time()+90):
            self.chat("c")
        self.send.assert_called_once()

    def test_personal_cooldown(self):
        self.entry.update(cooldown=0, user_cooldown=80)
        self.entry["texts"]["user_cooldown"] = "personal"
        self.credit("1", 100)
        for mid in ("c", "d", "e"):
            self.chat(mid)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.send.call_args.args, ("tiktok", "personal"))

    def test_current_sender_submits_once(self):
        from modules.integrations.tiktok_chat import plugin as tt
        sender = tt.TikTokChatPlugin()
        sender._ensure_sender_live_tab = Mock(return_value=(
            True, "bot", {"webSocketDebuggerUrl": "ws://test", "url": "https://www.tiktok.com/@creator/live"}))
        report = dict(focused=True, composer=dict(cleared=False), requests=[dict(chat=True, http=200)])
        with (patch.object(tt, "_w3_cdp_session_send", return_value=report) as send,
              patch.object(tt, "_w3_diag"), patch.object(tt, "_w3_expect_public")):
            ok, detail = sender.send_message("wait", settings=dict(write_enabled=True, unique_id="creator"))
        self.assertTrue(ok, detail)
        send.assert_called_once()

    def test_platform_dispatch(self):
        from types import SimpleNamespace
        from core.runtime.webbased_server import WebbasedPluginHost
        legacy, bridge, observer = Mock(), Mock(), Mock()
        plugins = dict(w3brows3r=self.p, commands=legacy, bridg3alot=bridge, other=observer)
        host = WebbasedPluginHost(SimpleNamespace(plugin_instances=plugins))
        data = w._w3c_state(self.p)["data"]
        data["settings"] = dict(balance_command="!likes", balance_platforms=["tiktok"])
        self.entry.update(command="!lurk")
        def route(platform, text, mid, exclusive):
            legacy.reset_mock()
            bridge.reset_mock()
            observer.reset_mock()
            pid = platform + "_chat"
            msg = dict(platform=platform, source_plugin_id=pid, message_type="chat", text=text,
                       user="A", raw=dict(w3c=dict(uid="a", mid=mid, room="1")))
            host._dispatch_w3brows3r_message(pid, msg)
            with patch("core.runtime.webbased_server.threading.Thread") as thread:
                thread.side_effect = lambda **kw: SimpleNamespace(start=kw["target"])
                host._dispatch_chat_message(pid, msg)
            self.assertEqual(legacy.on_message.call_count, int(not exclusive), text)
            self.assertEqual(bridge.on_message.call_count, int(not exclusive), text)
            observer.on_message.assert_called_once()
        route("tiktok", "!lurk", "one", True)
        self.p.trigger_page.assert_not_called()
        self.assertEqual(self.send.call_args.args, ("tiktok", "need 50"))
        self.credit("like", 100)
        route("tiktok", "!LURK extra", "two", True)
        route("tiktok", "!lurk", "three", True)
        self.p.trigger_page.assert_called_once()
        self.assertEqual(self.send.call_args.args, ("tiktok", "wait"))
        route("tiktok", "!likes", "four", True)
        route("tiktok", "!lurk2", "five", False)
        route("tiktok", "normal", "six", False)
        route("twitch", "!lurk", "seven", False)
        self.entry.update(enabled=False)
        route("tiktok", "!lurk", "eight", False)
