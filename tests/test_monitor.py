"""Network and NAS observations through the household API, with no physical devices."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

from home import Assistant, Demo
from monitor import INTERVAL, WINDOW, Monitor, bindings, terminal_counts
from server import live_mapping, make_server
from test_household import FakeHA, call, serve


def sensor(value, unit="", at=None):
    row = {"state": str(value), "attributes": {"unit_of_measurement": unit}}
    if at is not None:
        row["last_reported"] = datetime.fromtimestamp(at, timezone.utc).isoformat()
    return row


class MonitorTests(unittest.TestCase):
    def test_explicit_sensor_file_must_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "monitor.json"
            with patch.dict(os.environ, {"JULONG_MONITOR_MAP": str(path)}):
                with self.assertRaises(FileNotFoundError):
                    live_mapping("JULONG_MONITOR_MAP", "monitor.json")
                path.write_text('{"wifi": "sensor.clients"}', encoding="utf-8-sig")
                self.assertEqual(live_mapping("JULONG_MONITOR_MAP", "monitor.json"), {"wifi":"sensor.clients"})

    def test_demo_is_shared_and_bounded(self):
        m = Monitor("demo")
        first = m.snapshot({"sensor.private": sensor(99)}, "", 8000)
        self.assertEqual(len(first["history"]["download"]), WINDOW // INTERVAL + 1)
        self.assertNotEqual(first["history"]["download"], first["history"]["upload"])
        repeat = m.snapshot({}, "", 8001)
        self.assertEqual((first["stream"], first["events"]), (repeat["stream"], repeat["events"]))
        for t in range(8008, 9000, INTERVAL):
            last = m.snapshot({}, "", t)
        self.assertEqual(len(last["events"]), 96)
        ids = [e["id"] for e in last["events"]]
        self.assertEqual(ids, list(range(ids[0], ids[0] + 96)))
        self.assertGreaterEqual(last["history"]["download"][0][0], last["time"] - WINDOW)
        self.assertEqual([v["alert"] for v in last["volumes"]], [False, True])

    def test_conversion_direct_rates_and_missing_data(self):
        m = Monitor("live", {"download": "sensor.d", "received_bytes": "sensor.rx", "upload": "sensor.u"})
        data = {"sensor.rx": sensor(5e7, "B", 7992), "sensor.d": sensor(1024, "KiB/s", 8000),
                "sensor.u": sensor(0, "Mbit/s", 8000)}
        first = m.snapshot(data, "", 8000)
        self.assertAlmostEqual(first["download"], 8.3886, places=4)
        self.assertEqual(first["upload"], 0)
        missing = m.snapshot(data, "", 8190)
        self.assertIsNone(missing["download"])
        self.assertEqual(missing["history"]["upload"][-1][1], None)
        for bad in ("nan", "inf", "unknown", "unavailable", "-2"):
            data = {"sensor.d": sensor(bad, "Mbps"), "sensor.u": sensor(99, "°C")}
            self.assertIsNone(m.snapshot(data, "", 8200)["download"])
            self.assertIsNone(m.snapshot(data, "", 8200)["upload"])
        self.assertIsNone(first["clients"]["total"])
        self.assertEqual(first["wan"], "unbound")

    def test_byte_deltas_resets_reconnect_and_simultaneous_clients(self):
        m = Monitor("live", {"received_bytes": "sensor.rx"})
        def observe(at, amount, report=None):
            return m.snapshot({"sensor.rx": sensor(amount, "MB", report)}, "", at)["download"]
        self.assertIsNone(observe(8000, 10))
        self.assertIsNone(observe(8002, 11))
        self.assertEqual(observe(8010, 20), 8)
        self.assertEqual(observe(8011, 20), 8)
        self.assertIsNone(observe(8020, 1, 8020))
        self.assertEqual(observe(8030, 2, 8030), .8)
        self.assertEqual(observe(8032, 2, 8030), .8)
        lost = m.snapshot({}, "HA 连接中断", 8040)
        self.assertIsNone(lost["download"])
        m.snapshot({}, "HA 连接中断", 8041)
        self.assertIsNone(observe(8050, 4, 8050))
        self.assertEqual(observe(8060, 5, 8060), .8)
        self.assertEqual([p["level"] for p in m.events if "采样连接" in p["text"] or "采样中断" in p["text"]], ["warn", "ok"])

    def test_volumes_require_two_distinct_samples_and_recover(self):
        volumes = [{"host": h, "volume": "卷一", "entity": e} for h,e in (("群晖","sensor.a"),("威联通","sensor.b"))]
        m = Monitor("live", bindings({"volumes": volumes}))
        def observe(now, val, reported):
            return m.snapshot({"sensor.a": sensor(42, "%"), "sensor.b": sensor(val, "%", reported)}, "", now)["volumes"]
        self.assertFalse(observe(8000, 87, 8000)[1]["alert"])
        self.assertFalse(observe(8008, 87, 8000)[1]["alert"])
        self.assertTrue(observe(8016, 87, 8016)[1]["alert"])
        self.assertTrue(observe(8024, 84, 8024)[1]["alert"])
        self.assertTrue(observe(8032, 75, 8032)[1]["alert"])
        self.assertFalse(observe(8040, 75, 8040)[1]["alert"])
        self.assertEqual([e["level"] for e in m.events if "容量" in e["text"]], ["warn", "ok"])
        self.assertIsNone(observe(8048, 120, 8048)[1]["percent"])
        with self.assertRaises(ValueError):
            bindings({"volumes": volumes * 2})
        with self.assertRaises(ValueError):
            bindings({"clients": "switch.wifi"})
        self.assertEqual(terminal_counts(None, 0, 3), {"wifi": 0, "wired": 3, "total": 3, "other": 0})
        self.assertEqual(terminal_counts(8, 3, None)["other"], 5)
        self.assertIsNone(terminal_counts(None, 3, None)["total"])

    def test_monitor_only_ha_reads_same_snapshot_without_exposing_entities(self):
        class CountHA(FakeHA):
            def do_GET(self):
                self.server.reads.append(self.path)
                super().do_GET()
        fake = ThreadingHTTPServer(("127.0.0.1", 0), CountHA)
        fake.reads, fake.calls = [], []
        fake.entities = {key: dict(sensor(state, unit), entity_id=key) for key,state,unit in (
            ("sensor.home_down", 2048, "kbit/s"), ("sensor.wifi_clients", 0, ""), ("sensor.private_unused", 99, ""))}
        with serve(fake) as ha:
            adapter = Assistant(ha, "fixture", {}, {"download":"sensor.home_down", "wifi":"sensor.wifi_clients"})
            with serve(make_server(0, adapter)) as url:
                packet = call(url + "/api/home")
            self.assertEqual(fake.reads, ["/api/states"])
            self.assertEqual(fake.calls, [])
            self.assertTrue(packet["connected"])
            self.assertEqual(packet["monitor"]["source"], "live")
            self.assertEqual(packet["monitor"]["clients"]["wifi"], 0)
            self.assertEqual(packet["monitor"]["download"], 2.048)
            self.assertIsNone(packet["monitor"]["upload"])
            self.assertNotIn("sensor.home_down", json.dumps(packet))
            self.assertNotIn("sensor.private_unused", adapter.monitor_rows)

    def test_device_receipts_visible_to_other_clients(self):
        with tempfile.TemporaryDirectory() as tmp, serve(make_server(0, Demo(Path(tmp)/"home.db"))) as url:
            initial = call(url + "/api/home")["monitor"]
            receipt = call(url + "/api/command", {"id":"living_light", "action":"off"})["receipts"][0]
            after = call(url + "/api/home")["monitor"]
            self.assertEqual(initial["stream"], after["stream"])
            self.assertEqual(receipt["status"], "confirmed")
            latest = [e for e in after["events"] if e["topic"] == "CTRL"][-1]
            self.assertEqual(latest["level"], "ok")
            self.assertIn(receipt["message"], latest["text"])
