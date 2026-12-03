"""Unit and server integration tests for the Synology DSM collector using mocks."""

import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from home import Demo
from mijia import MijiaDirect
from server import make_server
from synology import SynologyNas, load_synology_config
from test_household import call, serve
from test_mijia import FakeMijiaClient, RAW_SPECS


class FakeSynologyHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _reply(self, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        qs = parse_qs(urlsplit(self.path).query)
        api = (qs.get("api") or [""])[0]
        method = (qs.get("method") or [""])[0]
        sid = (qs.get("_sid") or [""])[0]
        self.server.calls.append((api, method, sid))

        if getattr(self.server, "fail_mode", False):
            self.send_error(503, "Unavailable")
            return

        if api == "SYNO.API.Info" and method == "query":
            return self._reply(
                {
                    "success": True,
                    "data": {
                        "SYNO.API.Auth": {"maxVersion": 6, "minVersion": 1, "path": "auth.cgi"},
                        "SYNO.DSM.Info": {"maxVersion": 2, "minVersion": 2, "path": "entry.cgi"},
                        "SYNO.Storage.CGI.Storage": {"maxVersion": 1, "minVersion": 1, "path": "entry.cgi"},
                        "SYNO.FileStation.List": {"maxVersion": 2, "minVersion": 1, "path": "entry.cgi"},
                    },
                }
            )

        if api == "SYNO.API.Auth" and method == "login":
            account = (qs.get("account") or [""])[0]
            passwd = (qs.get("passwd") or [""])[0]
            if account == "admin" and passwd == "syn-test-secret":
                self.server.login_count += 1
                self.server.active_sid = f"sid-{self.server.login_count}"
                return self._reply({"success": True, "data": {"sid": self.server.active_sid}})
            return self._reply({"success": False, "error": {"code": 400}})

        if sid != self.server.active_sid:
            return self._reply({"success": False, "error": {"code": 119}})

        if self.server.expire_next_call:
            self.server.expire_next_call = False
            self.server.active_sid = ""
            return self._reply({"success": False, "error": {"code": 119}})

        if api == "SYNO.DSM.Info":
            return self._reply(
                {
                    "success": True,
                    "data": {
                        "model": "DS220j",
                        "temperature": self.server.temperature,
                        "version_string": "DSM 6.2.3-25426",
                    },
                }
            )

        if api == "SYNO.Storage.CGI.Storage":
            return self._reply(
                {
                    "success": True,
                    "data": {
                        "volumes": [
                            {
                                "id": "volume_1",
                                "display_name": None,
                                "status": "normal",
                                "size": {"total": "2000000000000", "used": "1250000000000"},
                            }
                        ]
                    },
                }
            )

        if api == "SYNO.FileStation.List":
            return self._reply(
                {
                    "success": True,
                    "data": {
                        "shares": [
                            {
                                "name": "Backup",
                                "path": "/Backup",
                                "additional": {"volume_status": {"totalspace": 2000000000000, "freespace": 750000000000}},
                            },
                            {
                                "name": "photo",
                                "path": "/photo",
                                "additional": {"volume_status": {"totalspace": 2000000000000, "freespace": 750000000000}},
                            },
                            {
                                "name": "usbshare1",
                                "path": "/usbshare1",
                                "additional": {"volume_status": {"totalspace": 8000000000000, "freespace": 1120000000000}},
                            },
                            {
                                "name": "usbshare2",
                                "path": "/usbshare2",
                                "additional": {"volume_status": {"totalspace": 8000000000000, "freespace": self.server.usb2_free}},
                            },
                        ]
                    },
                }
            )

        return self._reply({"success": False, "error": {"code": 103}})


class SynologyTests(unittest.TestCase):
    def test_validates_config(self):
        for bad in (
            [],
            {},
            {"url": "ftp://192.168.31.100:5000", "username": "a", "password": "b"},
            {"url": "http://u:p@192.168.31.100:5000", "username": "a", "password": "b"},
            {"url": "http://192.168.31.100:5000", "username": "", "password": "b"},
            {"url": "http://192.168.31.100:5000", "username": "a", "password": "b", "include_usb": "yes"},
            {"url": "http://192.168.31.100:5000", "username": "a", "password": "b", "poll_interval": -1},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                load_synology_config(bad)

    def test_collects_volumes_usb_shares_alerts_and_session_relogin(self):
        fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeSynologyHandler)
        fake.calls = []
        fake.login_count = 0
        fake.active_sid = ""
        fake.expire_next_call = False
        fake.fail_mode = False
        fake.temperature = 40
        fake.usb2_free = 320000000000  # 96.0% used (>= 85% alert threshold)

        clock = [8000.0]
        with serve(fake) as syno_url, tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            nas = SynologyNas(
                {
                    "host": "群晖",
                    "url": syno_url,
                    "username": "admin",
                    "password": "syn-test-secret",
                    "include_usb": True,
                    "poll_interval": 60,
                },
                sync_fetch=True,
                clock_fn=lambda: clock[0],
            )
            adapter = MijiaDirect(
                "unused.json",
                {"living_light": {"did": "d_light", "props": {"on": [2, 1]}}},
                client=FakeMijiaClient(),
                catalog_path=tmp_dir / "cat.json",
                spec_cache_dir=tmp_dir / "specs",
                spec_fetcher=lambda st: RAW_SPECS[st],
                cache_ttl=0,
                device_list_ttl=0,
                sleep_fn=lambda _: None,
            )
            with patch("home.time.time", side_effect=lambda: clock[0]), serve(make_server(0, adapter, nas=nas)) as panel_url:
                snap1 = call(panel_url + "/api/home")["monitor"]
                self.assertTrue(snap1["configured"])
                self.assertEqual(snap1["nas"]["model"], "DS220j")
                self.assertEqual(snap1["nas"]["temperature"], 40)
                vols = {v["volume"]: v for v in snap1["volumes"]}
                self.assertEqual(set(vols), {"存储空间1", "usbshare1", "usbshare2"})
                self.assertAlmostEqual(vols["存储空间1"]["percent"], 62.5, places=1)
                self.assertAlmostEqual(vols["usbshare1"]["percent"], 86.0, places=1)
                self.assertAlmostEqual(vols["usbshare2"]["percent"], 96.0, places=1)
                self.assertEqual(fake.login_count, 1)

                # Secrets never leak into /api/home JSON
                serialized = json.dumps(snap1, ensure_ascii=False)
                self.assertNotIn("syn-test-secret", serialized)
                self.assertNotIn("sid-1", serialized)

                # Trigger session expiration (code 119) + second sample >= 85% to arm NAS capacity alert
                fake.expire_next_call = True
                clock[0] = 8065.0
                nas.fetch_now()
                self.assertEqual(fake.login_count, 2)

                snap2 = call(panel_url + "/api/home")["monitor"]
                vols2 = {v["volume"]: v for v in snap2["volumes"]}
                self.assertTrue(vols2["usbshare2"]["alert"])
                nas_events = [e for e in snap2["events"] if e["topic"] == "NAS" and e["level"] == "warn"]
                self.assertGreaterEqual(len(nas_events), 1)

                # Unreachable NAS fails gracefully without breaking /api/home and drops stale percentages
                fake.fail_mode = True
                clock[0] = 8300.0
                nas.fetch_now()
                snap3 = call(panel_url + "/api/home")["monitor"]
                self.assertEqual(snap3["nas"]["connected"], False)
                self.assertTrue(all(v["percent"] is None for v in snap3["volumes"]))

            with serve(make_server(0, Demo(tmp_dir / "demo.db"), nas=nas)) as demo_url:
                demo_snap = call(demo_url + "/api/home")["monitor"]
                self.assertEqual([v["host"] for v in demo_snap["volumes"]], ["群晖", "威联通"])
                self.assertNotIn("nas", demo_snap)


if __name__ == "__main__":
    unittest.main()
