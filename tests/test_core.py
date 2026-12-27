import asyncio
import base64
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock
from http.server import ThreadingHTTPServer

os.environ.setdefault("LED_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import led_web_server as ls


def at(wday, hour, minute):
    return time.struct_time((2026, 12, 7 + wday, hour, minute, 0, wday, 0, 0))


class ScheduleTests(unittest.TestCase):
    def test_simple_window(self):
        s = {"start": "07:30", "end": "14:00", "days": [0, 1, 2, 3, 4]}
        self.assertTrue(ls.schedule_active(s, at(0, 8, 0)))
        self.assertFalse(ls.schedule_active(s, at(0, 14, 0)))
        self.assertFalse(ls.schedule_active(s, at(5, 8, 0)))

    def test_overnight_window_uses_start_day(self):
        s = {"start": "22:00", "end": "06:00", "days": [4]}
        self.assertTrue(ls.schedule_active(s, at(4, 23, 0)))
        self.assertTrue(ls.schedule_active(s, at(5, 5, 59)))
        self.assertFalse(ls.schedule_active(s, at(5, 6, 0)))
        self.assertFalse(ls.schedule_active(s, at(4, 5, 0)))

    def test_disabled_and_invalid(self):
        self.assertFalse(ls.schedule_active({"start": "07:00", "end": "08:00", "enabled": False}, at(0, 7, 30)))
        self.assertFalse(ls.schedule_active({"start": "7:00", "end": "08:00"}, at(0, 7, 30)))
        self.assertFalse(ls.schedule_active({"start": "07:00", "end": "07:00"}, at(0, 7, 0)))


class HelperTests(unittest.TestCase):
    def test_clean_hex(self):
        self.assertEqual(ls.clean_hex("#FF00aa"), "#ff00aa")
        self.assertEqual(ls.clean_hex("red"), "#ff8a3d")
        self.assertEqual(ls.clean_hex("#ff[/]x", "#000000"), "#000000")

    def test_clean_text_and_clamp(self):
        self.assertEqual(ls.clean_text("  a   b \n c "), "a b c")
        self.assertEqual(len(ls.clean_text("x" * 500)), ls.MAX_TEXT)
        self.assertEqual(ls.clamp_int("abc", 5, 100, 65), 65)
        self.assertEqual(ls.clamp_int(500, 5, 100, 65), 100)


class StoreTests(unittest.TestCase):
    def test_atomic_save_and_backup_fallback(self):
        path = os.path.join(tempfile.mkdtemp(), "s.json")
        store = ls.ConfigStore(path)
        store.data["appearance"]["manual_text"] = "ERSTER"
        store.save()
        store.data["appearance"]["manual_text"] = "ZWEITER"
        store.save()
        with open(path, "w", encoding="utf-8") as f:
            f.write("{kaputt")
        again = ls.ConfigStore(path)
        self.assertEqual(again.data["appearance"]["manual_text"], "ERSTER")


class AppTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.app = ls.LedWebServerApp(os.path.join(self.dir, "s.json"), start_threads=False)

    def act(self, **kw):
        return self.app.handle_action(kw)

    def test_bad_input_does_not_crash(self):
        self.assertFalse(self.act(action="apply_preset", index="x")["ok"])
        self.assertTrue(self.act(action="set_brightness", value="zzz")["ok"])
        self.assertEqual(self.app.store.data["display"]["brightness"], 65)
        self.assertFalse(self.act(action="nope")["ok"])
        self.assertFalse(self.app.handle_action("kein dict")["ok"])

    def capture_sends(self):
        sent = []
        self.app.display_worker.queue_latest = lambda fn, *a, **kw: sent.append((a, kw))
        self.app.connected = True
        return sent

    def test_gif_modes_send_bytes(self):
        sent = self.capture_sends()
        for mode in ("gif_border", "audio_beat"):
            self.app.store.data["appearance"]["anim_mode"] = mode
            self.app.send_unified_output("HALLO", "#ff0000")
            (method, data, ext), _kw = sent[-1]
            self.assertEqual((method, ext), ("send_image_hex", ".gif"))
            self.assertTrue(bytes.fromhex(data).startswith(b"GIF8"))

    def test_hw_effects_use_send_text(self):
        sent = self.capture_sends()
        for mode, anim in (("hw_scroll", 1), ("hw_blink", 5), ("hw_fade", 6), ("hw_snow", 7), ("hw_rainbow", 1)):
            self.app.store.data["appearance"]["anim_mode"] = mode
            self.app.send_unified_output("HALLO", "#ff0000")
            (method, _text), kw = sent[-1]
            self.assertEqual((method, kw["animation"]), ("send_text", anim))
        self.assertEqual(kw["rainbow_mode"], 1)

    def test_countdown_coarse_for_gif(self):
        self.assertEqual(self.app.countdown_str(125), "02:05")
        self.app.store.data["appearance"]["anim_mode"] = "gif_scroll"
        self.assertEqual(self.app.countdown_str(125), "3 MIN")
        self.assertEqual(self.app.countdown_str(60), "1 MIN")

    def test_device_size_and_resend_on_connect(self):
        sent = self.capture_sends()
        self.app.store.data["live_activity"]["enabled"] = False
        self.app.store.data["appearance"]["anim_mode"] = "hw_scroll"
        self.app.send_unified_output("HALLO", "#ff0000")
        sent.clear()
        self.app.display_worker.device_size = (64, 16)
        self.app.on_display_state(True, "AA:BB:CC:DD:EE:FF", "Test")
        self.assertEqual(self.app.store.data["display"]["width"], 64)
        self.assertEqual(len(sent), 1)

    def test_preset_crud(self):
        n = len(self.app.store.data["door_presets"])
        self.assertTrue(self.act(action="save_preset", label="Test", text="HALLO", color="#123456")["ok"])
        self.assertEqual(len(self.app.store.data["door_presets"]), n + 1)
        self.assertTrue(self.act(action="edit_preset", index=n, label="Neu", text="X", color="kaputt")["ok"])
        self.assertEqual(self.app.store.data["door_presets"][n]["color"], "#ff8a3d")
        self.act(action="delete_preset", index=n)
        self.assertEqual(len(self.app.store.data["door_presets"]), n)

    def test_set_text_with_color_and_power_state(self):
        self.act(action="set_text", text="HALLO", color="#3dd6ff")
        self.assertEqual(self.app.store.data["appearance"]["color"], "#3dd6ff")
        self.act(action="power", state=False)
        self.assertFalse(self.app.snapshot()["powered"])

    def test_find_preset(self):
        self.assertEqual(self.app.store.data["door_presets"][self.app.find_preset("schlafen")]["label"], "Schlafen")
        self.assertIsNone(self.app.find_preset("gibtsnicht"))

    def test_schedule_applies_and_reverts(self):
        r = self.act(action="save_schedule", name="Schule", preset="Lernen", start="07:00", end="08:00", days=[0])
        self.assertTrue(r["ok"])
        self.assertFalse(self.act(action="save_schedule", start="7", end="8")["ok"])
        self.app.check_schedules(at(0, 7, 30))
        self.assertFalse(self.app.store.data["live_activity"]["enabled"])
        self.assertEqual(self.app.store.data["appearance"]["manual_text"], "LERNEN | RUHE")
        self.app.check_schedules(at(0, 9, 0))
        self.assertTrue(self.app.store.data["live_activity"]["enabled"])

    def test_playlist_rotates_and_manual_stops_it(self):
        self.act(action="save_playlist", enabled=True, interval=5, labels=["Schlafen", "Komm rein"])
        self.assertTrue(self.app.store.data["playlist"]["enabled"])
        self.app.playlist_tick(now=100.0)
        first = self.app.store.data["appearance"]["manual_text"]
        self.app.playlist_tick(now=101.0)
        self.assertEqual(self.app.store.data["appearance"]["manual_text"], first)
        self.app.playlist_tick(now=106.0)
        self.assertNotEqual(self.app.store.data["appearance"]["manual_text"], first)
        self.act(action="set_text", text="HALLO")
        self.assertFalse(self.app.store.data["playlist"]["enabled"])

    def test_token_hidden_in_snapshot(self):
        tok = self.act(action="set_token")["token"]
        snap = json.dumps(self.app.snapshot())
        self.assertNotIn(tok, snap)
        self.assertTrue(self.app.snapshot()["settings"]["security"]["token_set"])

    def test_set_settings_validates(self):
        r = self.act(action="set_settings", values={
            "display.width": "9999", "timer.after": "bogus", "alert.flashes": "4",
            "ui.accent": "nothex", "behavior.scroll_dir": "right", "unknown.key": 1,
        })
        self.assertTrue(r["ok"])
        d = self.app.store.data
        self.assertEqual(d["display"]["width"], 256)
        self.assertEqual(d["timer"]["after"], "live")
        self.assertEqual(d["alert"]["flashes"], 4)
        self.assertEqual(d["ui"]["accent"], "#2f6fed")
        self.assertEqual(d["behavior"]["scroll_dir"], "right")

    def test_old_style_setting_is_ignored(self):
        r = self.act(action="set_settings", values={"ui.style": "retro", "ui.theme": "nord"})
        self.assertTrue(r["ok"])
        self.assertEqual(self.app.store.data["ui"]["theme"], "nord")
        self.assertNotIn("style", self.app.store.data["ui"])

    def test_themes_match_the_page(self):
        with open(os.path.join(ls.WEB_DIR, "index.html"), encoding="utf-8") as f:
            page = f.read()
        for theme in ls.SETTING_SPECS["ui.theme"][1]:
            self.act(action="set_settings", values={"ui.theme": theme})
            self.assertEqual(self.app.store.data["ui"]["theme"], theme)
            if theme not in ("auto", "light", "dark"):
                self.assertIn(f'[data-look="{theme}"]', page)
                self.assertIn(f'["{theme}", ', page)
        self.act(action="set_settings", values={"ui.theme": "bogus"})
        self.assertEqual(self.app.store.data["ui"]["theme"], theme)

    def test_mc_disabled_without_host(self):
        self.act(action="set_settings", values={"smart_features.mc_enabled": True, "smart_features.mc_server_host": ""})
        self.assertFalse(self.app.store.data["smart_features"]["mc_enabled"])

    def test_defaults_contain_no_addresses(self):
        blob = json.dumps(ls.DEFAULT_SETTINGS)
        self.assertNotRegex(blob, r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")
        self.assertNotIn("192.168.", blob)

    def test_reconnect_backoff(self):
        calls = []
        self.app.queue_display_connect = lambda: calls.append(1)
        self.app.store.data["display"]["mac"] = "AA:BB:CC:DD:EE:FF"
        orig = ls.HW_AVAILABLE
        ls.HW_AVAILABLE = True
        try:
            self.assertTrue(self.app.reconnect_tick(now=1000))
            self.assertFalse(self.app.reconnect_tick(now=1010))
            self.assertTrue(self.app.reconnect_tick(now=1000 + 31))
            self.assertGreater(self.app.next_reconnect - 1031, 31)
            self.app.on_display_state(True, "AA:BB:CC:DD:EE:FF", "x")
            self.assertEqual(self.app.reconnect_fails, 0)
            self.assertFalse(self.app.reconnect_tick(now=5000))
            self.app.connected = False
            self.app.manual_disconnect = True
            self.assertFalse(self.app.reconnect_tick(now=9000))
        finally:
            ls.HW_AVAILABLE = orig
        self.assertEqual(len(calls), 2)

    def test_failed_connect_leaves_no_loop_thread(self):
        class FakeClient:
            def __init__(self, mac):
                self._loop = asyncio.new_event_loop()
                self._loop_thread = threading.Thread(target=self._loop.run_forever, daemon=True)
                self._loop_thread.start()
                made.append(self)

            def connect(self):
                raise RuntimeError("not found")

            def disconnect(self):
                pass

        made = []
        worker = ls.DisplayWorker(lambda *a: None, lambda *a: None)
        with mock.patch.multiple(ls, HW_AVAILABLE=True, Client=FakeClient):
            worker.start()
            for _ in range(3):
                worker.queue_latest(worker.connect, "AA:BB:CC:DD:EE:FF")
                deadline = time.time() + 5
                while (worker.pending or worker.busy or not worker.last_error) and time.time() < deadline:
                    time.sleep(0.01)
                time.sleep(0.05)
        self.assertEqual(len(made), 3)
        self.assertFalse([c for c in made if c._loop_thread.is_alive() or not c._loop.is_closed()])

    def test_release_stale_rejects_bad_mac(self):
        self.assertFalse(ls.release_stale_ble("--help"))
        self.assertFalse(ls.release_stale_ble(""))

    def test_move_preset(self):
        first = self.app.store.data["door_presets"][0]["label"]
        self.act(action="move_preset", index=0, delta=1)
        self.assertEqual(self.app.store.data["door_presets"][1]["label"], first)
        self.act(action="move_preset", index=0, delta=-1)
        self.assertEqual(self.app.store.data["door_presets"][1]["label"], first)

    def test_languages(self):
        texts = ls.page_texts()
        self.assertGreater(len(texts), 250)
        with open(os.path.join(ls.WEB_DIR, "index.html"), encoding="utf-8") as f:
            page = f.read()
        table = re.search(r'id="sprachen">(.*?)</script>', page, re.S)[1].strip().splitlines()
        self.assertEqual(len(table), len(texts), "Zeile doppelt oder nicht sechs Sprachen")
        for row in texts.values():
            self.assertTrue(all(cell.strip() for cell in row), row[0])
            self.assertEqual({cell.count("{}") for cell in row}, {row[0].count("{}")}, row[0])
        for word in [w for _, w in ls.WEATHER_WORDS] + ls.WEEKDAYS + list(ls.ANIM_MODES) + list(ls.PIXEL_ICONS) + list(ls.FONTS_MAP):
            self.assertIn(word, texts)
        for word in re.findall(r"\btr(?:Msg)?\('([^'{}]+)'", page):
            self.assertIn(word, texts)
        self.app.weather_cache = ("4C", "REGEN")
        self.act(action="set_settings", values={"ui.language": "fr"})
        self.assertEqual(self.app.resolve_placeholders("{weather}"), "PLUIE")
        self.act(action="set_settings", values={"ui.language": "xx"})
        self.assertEqual(self.app.store.data["ui"]["language"], "fr")
        self.act(action="set_settings", values={"ui.language": "auto"})
        self.assertEqual(self.app.resolve_placeholders("{weather}"), "REGEN")

    def test_weather_word_and_placeholder(self):
        self.assertEqual(ls.weather_word(0), "KLAR")
        self.assertEqual(ls.weather_word(61), "REGEN")
        self.assertEqual(ls.weather_word(95), "GEWITTER")
        self.app.weather_cache = ("4C", "REGEN")
        self.assertEqual(self.app.resolve_placeholders("{temp} {weather}"), "4C REGEN")

    def test_render_preview_does_not_touch_display_state(self):
        before = (self.app.preview_version, self.app.store.data["appearance"]["manual_text"])
        self.app.weather_cache = ("7C", "KLAR")
        r = self.act(action="render_preview", text="drau{temp}en {weather}", mode="gif_rainbow", icon="Herz", color="#00ff00")
        self.assertTrue(r["ok"])
        self.assertEqual(r["text"], "DRAU7CEN KLAR")
        self.assertTrue(base64.b64decode(r["image"]).startswith(b"GIF8"))
        self.assertEqual(before, (self.app.preview_version, self.app.store.data["appearance"]["manual_text"]))
        r = self.act(action="render_preview", text="x", mode="audio_beat")
        self.assertEqual(r["mime"], "image/png")

    def test_placeholders(self):
        out = self.app.resolve_placeholders("{weekday} {time} {countdown}")
        self.assertNotIn("{", out)

    def test_night_mode_window(self):
        self.app.apply_night_mode(hour=23)
        self.assertTrue(self.app.night_dimmed)
        self.assertEqual(self.app.current_brightness(), 15)
        self.app.apply_night_mode(hour=12)
        self.assertFalse(self.app.night_dimmed)

    def wall_jobs(self):
        jobs = []
        while not self.app.wall_light.jobs.empty():
            jobs.append(self.app.wall_light.jobs.get())
        return jobs

    def test_queue_keeps_each_kind_of_command(self):
        worker = self.app.display_worker
        worker.queue_latest(worker.send_cmd, "send_text", "ALT")
        worker.queue_latest(worker.send_cmd, "send_text", "NEU")
        worker.queue_latest(worker.send_cmd, "set_brightness", 15)
        worker.queue_latest(worker.send_cmd, "set_power", True)
        worker.queue_latest(worker.connect, "AA:BB:CC:DD:EE:FF")
        got = [worker.next_task()[1] for _ in range(4)]
        self.assertEqual(got, [("AA:BB:CC:DD:EE:FF",), ("set_power", True), ("set_brightness", 15), ("send_text", "NEU")])
        self.assertFalse(worker.event.is_set())
        self.assertIsNone(worker.next_task())

    def test_power_off_discards_waiting_text(self):
        worker = self.app.display_worker
        worker.queue_latest(worker.send_cmd, "send_text", "ALT")
        worker.queue_latest(worker.send_cmd, "set_power", False)
        self.assertEqual(list(worker.pending), ["power"])

    def test_power_off_stays_off_until_on(self):
        sent = self.capture_sends()
        self.act(action="power", state=False)
        sent.clear()
        self.wall_jobs()
        self.act(action="set_text", text="SPAETER", color="#123456")
        self.act(action="set_color", color="#654321")
        self.assertEqual((sent, self.wall_jobs()), ([], []))
        self.act(action="power", state=True)
        self.assertEqual([a[0] for a, _ in sent], ["set_power", "send_text"])
        self.assertIn("SPAETER", sent[1][0][1])
        self.assertEqual([kind for kind, _ in self.wall_jobs()], ["power", "color"])

    def test_reconnect_keeps_power_off(self):
        sent = self.capture_sends()
        self.act(action="power", state=False)
        sent.clear()
        self.app.on_display_state(True, "AA:BB:CC:DD:EE:FF", "Test")
        self.assertEqual([a for a, _ in sent], [("set_power", False)])

    def test_wall_light_stays_off_at_night(self):
        self.capture_sends()
        self.app.store.data["smart_features"]["night_wall_off"] = True
        self.app.apply_night_mode(hour=23)
        self.assertEqual(self.wall_jobs(), [("power", False)])
        self.act(action="set_text", text="NACHT", color="#123456")
        self.assertEqual(self.wall_jobs(), [])
        self.app.apply_night_mode(hour=12)
        self.assertEqual([kind for kind, _ in self.wall_jobs()], ["power", "color"])

    def test_wall_light_ignores_morning_when_powered_off(self):
        self.capture_sends()
        self.app.store.data["smart_features"]["night_wall_off"] = True
        self.app.apply_night_mode(hour=23)
        self.act(action="power", state=False)
        self.wall_jobs()
        self.app.apply_night_mode(hour=12)
        self.assertEqual(self.wall_jobs(), [("power", False)])

    def test_stop_timer_leaves_no_countdown_on_the_sign(self):
        self.act(action="start_timer", minutes=5)
        self.app.live_tick()
        self.act(action="stop_timer")
        self.assertTrue(self.app.store.data["live_activity"]["enabled"])

        self.act(action="set_text", text="HALLO")
        self.app.store.data["timer"]["after"] = "keep"
        self.act(action="start_timer", minutes=5)
        self.app.live_tick()
        self.act(action="stop_timer")
        self.assertFalse(self.app.store.data["live_activity"]["enabled"])
        self.assertEqual(self.app.last_output[0], "HALLO")

    def test_stop_without_timer_changes_nothing(self):
        self.act(action="set_text", text="HALLO")
        self.act(action="stop_timer")
        self.assertFalse(self.app.store.data["live_activity"]["enabled"])

    def test_disabling_running_schedule_ends_it(self):
        plan = {"id": "a", "name": "Test", "preset": "Schlafen", "start": "00:00", "end": "23:59", "enabled": True}
        with mock.patch.object(ls.time, "localtime", return_value=at(0, 12, 0)):
            self.act(action="save_schedule", **plan)
            self.assertEqual(self.app.active_schedule, "a")
            self.assertFalse(self.app.store.data["live_activity"]["enabled"])
            self.act(action="save_schedule", **{**plan, "preset": "Lernen"})
            self.assertEqual(self.app.store.data["appearance"]["manual_text"], "LERNEN | RUHE")
            self.act(action="save_schedule", **{**plan, "enabled": False})
        self.assertIsNone(self.app.active_schedule)
        self.assertTrue(self.app.store.data["live_activity"]["enabled"])

    def test_color_change_does_not_hide_live_text(self):
        self.app.store.data["live_activity"].update(enabled=True, fallback_text="FEST")
        self.app.live_tick()
        self.act(action="set_color", color="#00ff00")
        self.app.live_tick()
        self.assertEqual(self.app.last_output[0], "FEST")

    def test_text_set_during_alert_survives(self):
        self.app.store.data["alert"].update(flashes=1, interval=0)
        self.act(action="set_text", text="ALT")
        real = self.app.send_unified_output

        def send(text, color):
            real(text, color)
            if text == "ALARM":
                self.act(action="set_text", text="NEU")

        self.app.send_unified_output = send
        self.app.trigger_alert_flash("ALARM")
        deadline = time.time() + 5
        while (self.app.alert_running or self.app.last_output[0] != "NEU") and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(self.app.last_output[0], "NEU")

    def test_live_stops_playlist(self):
        for action in ({"action": "set_live", "state": True}, {"action": "toggle_live"}):
            self.act(action="save_playlist", enabled=True, interval=5, labels=["Schlafen", "Komm rein"])
            self.app.handle_action(action)
            self.app.playlist_tick(now=1e12)
            self.assertTrue(self.app.store.data["live_activity"]["enabled"])

    def test_schedule_pauses_playlist(self):
        self.act(action="save_playlist", enabled=True, interval=5, labels=["Komm rein"])
        self.app.store.data["schedules"] = [{"id": "a", "name": "x", "preset": "Schlafen", "start": "07:00", "end": "08:00", "days": [0]}]
        self.app.check_schedules(at(0, 7, 30))
        self.app.playlist_tick(now=1e12)
        self.assertEqual(self.app.store.data["appearance"]["manual_text"], "SCHLAFE | BITTE RUHE")
        self.app.check_schedules(at(0, 9, 0))
        self.app.playlist_tick(now=1e12)
        self.assertEqual(self.app.store.data["appearance"]["manual_text"], "TUER OFFEN | KOMM REIN")


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ls.LedWebServerApp(os.path.join(tempfile.mkdtemp(), "s.json"), start_threads=False)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), ls.make_handler(cls.app))
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def call(self, path, body=None, headers=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_index_state_and_shortcuts(self):
        code, raw = self.call("/")
        self.assertEqual(code, 200)
        self.assertIn(b"LED Studio", raw)
        code, raw = self.call("/api/state")
        self.assertEqual(code, 200)
        self.assertIn("settings", json.loads(raw))
        code, raw = self.call("/preset/schlafen")
        self.assertEqual(json.loads(raw)["status"], "ok")
        self.assertEqual(json.loads(self.call("/preset/gibtsnicht")[1])["status"], "error")
        self.assertEqual(self.call("/unbekannt")[0], 404)

    def test_preview_is_image(self):
        self.call("/text/HALLO")
        code, raw = self.call("/api/preview")
        self.assertEqual(code, 200)
        self.assertTrue(raw.startswith(b"GIF8"))

    def test_token_protects_everything_but_page_and_health(self):
        self.app.handle_action({"action": "set_token"})
        token = self.app.store.data["security"]["api_token"]
        try:
            self.assertEqual(self.call("/api/state")[0], 401)
            self.assertEqual(self.call("/color/ff0000")[0], 401)
            self.assertEqual(self.call("/api/action", {"action": "power", "state": True})[0], 401)
            self.assertEqual(self.call("/api/state", headers={"X-Token": "falsch"})[0], 401)
            self.assertEqual(self.call("/api/state", headers={"X-Token": token})[0], 200)
            self.assertEqual(self.call(f"/api/state?token={token}")[0], 200)
            self.assertEqual(self.call("/api/state", headers={"Authorization": f"Bearer {token}"})[0], 200)
            self.assertEqual(self.call("/")[0], 200)
            self.assertEqual(self.call("/api/health")[0], 200)
        finally:
            self.app.handle_action({"action": "set_token", "clear": True})

    def test_foreign_pages_are_rejected(self):
        host = self.base.removeprefix("http://")
        body = {"action": "set_live", "state": False}
        for bad in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Referer": "https://evil.example/x"}):
            self.assertEqual(self.call("/api/action", body, bad)[0], 403, bad)
            self.assertEqual(self.call("/text/HALLO", headers=bad)[0], 403, bad)
            self.assertEqual(self.call("/", headers=bad)[0], 200, bad)
        for good in ({}, {"Origin": self.base}, {"Referer": self.base + "/"}, {"Host": "Schild.Tail.ts.net", "Origin": "https://schild.tail.ts.net"}, {"Host": host, "Referer": self.base + "/#text"}):
            self.assertEqual(self.call("/api/action", body, good)[0], 200, good)
            self.assertEqual(self.call("/api/state", headers=good)[0], 200, good)

    def test_pc_status_and_oversized_body(self):
        self.call("/api/pc_status", {"active": True, "text": "ON AIR", "color": "javascript:x", "source": "OBS"})
        self.assertEqual(self.app.remote_pc_color, "#ff8a3d")
        try:
            code, _ = self.call("/api/action", {"action": "set_text", "text": "x" * (ls.MAX_BODY + 10)})
            self.assertEqual(code, 413)
        except ConnectionError:
            pass


if __name__ == "__main__":
    unittest.main()
