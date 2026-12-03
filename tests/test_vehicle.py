"""Unit and HTTP integration tests for XPeng P7 vehicle relay slot and scoped push auth."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from auth import PanelAuth, save_auth_file
from home import Demo
from mijia import MijiaDirect
from server import make_server
from test_household import serve
from test_mijia import BASE_MAPPING, RAW_SPECS, FakeMijiaClient
from vehicle import STALE_AFTER_SECONDS, TOKEN_MAX_FAILS, VehicleStore, parse_vehicle_text

SYNTHETIC_DOOR_PASS = "test-door-pass#2"


def request_raw(url, *, headers=None, data=None, method=None):
    req = Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urlopen(req, timeout=5) as res:
            return res.status, dict(res.headers.items()), res.read()
    except HTTPError as err:
        body = err.read()
        hdrs = dict(err.headers.items())
        code = err.code
        err.close()
        return code, hdrs, body


class ParseVehicleTextTests(unittest.TestCase):
    def test_parse_charging_and_range_notifications(self):
        res1 = parse_vehicle_text("您的爱车小鹏P7正在充电，当前电量76%，剩余续航580km，充电功率110kW")
        self.assertEqual(res1["soc"], 76)
        self.assertEqual(res1["range_km"], 580)
        self.assertEqual(res1["charge_power_kw"], 110)
        self.assertIs(res1["charging"], True)

        res2 = parse_vehicle_text("小鹏汽车：充电完成，当前电量100%，可行驶820公里，已锁车")
        self.assertEqual(res2["soc"], 100)
        self.assertEqual(res2["range_km"], 820)
        self.assertIs(res2["charging"], False)
        self.assertIs(res2["locked"], True)

        res3 = parse_vehicle_text("充电上限 90%，当前电量65.5%")
        self.assertEqual(res3["soc"], 65.5)

        res4 = parse_vehicle_text("90%充电上限，仅提醒")
        self.assertEqual(res4, {})

    def test_parse_rejects_out_of_range_or_empty(self):
        self.assertEqual(parse_vehicle_text(""), {})
        self.assertEqual(parse_vehicle_text("电量 150%，续航 9999km"), {})

    def test_parse_xpeng_device_notifications(self):
        self.assertEqual(parse_vehicle_text("手机钥匙：车辆已锁"), {"locked": True})
        self.assertEqual(parse_vehicle_text("手机钥匙：车辆已解锁"), {"locked": False})
        self.assertEqual(
            parse_vehicle_text("极速降温已开启，当前车内温度 26.5°C"),
            {"ac_on": True, "cabin_temp": 26.5},
        )
        self.assertEqual(parse_vehicle_text("空调已关闭"), {"ac_on": False})


class VehicleStoreTests(unittest.TestCase):
    def test_demo_seed_vs_live_empty_and_persistence(self):
        now = 1_700_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            demo_db = Path(tmp) / "demo-vehicle.sqlite3"
            demo = VehicleStore(demo_db, mode="demo", clock_fn=lambda: now)
            snap_demo = demo.snapshot()
            self.assertTrue(snap_demo["configured"])
            self.assertEqual(snap_demo["soc"], 82)
            self.assertEqual(snap_demo["range_km"], 672)
            self.assertEqual(snap_demo["source"], "demo")

            live_db = Path(tmp) / "live-vehicle.sqlite3"
            tok_path = Path(tmp) / "vehicle-token.json"
            live = VehicleStore(live_db, mode="live", token_path=tok_path, clock_fn=lambda: now)
            snap_live = live.snapshot()
            self.assertFalse(snap_live["configured"])
            self.assertIsNone(snap_live["soc"])
            self.assertFalse(snap_live["token_configured"])

            with self.assertRaises(ValueError):
                live.record({"text": "无关消息"})
            with self.assertRaises(ValueError):
                live.record({"soc": 105})
            with self.assertRaises(ValueError):
                live.record({"soc": 80, "source": "invalid_source"})

            now += 60
            s1 = live.record(
                {"soc": 70, "range_km": 560, "charging": True, "charge_power_kw": 88.5, "location": "地库"},
                default_source="manual",
            )
            self.assertTrue(s1["configured"])
            self.assertEqual(s1["soc"], 70)
            self.assertEqual(s1["charge_power_kw"], 88.5)
            self.assertIsNone(s1["history"][0]["soc_delta"])

            now += 1800
            s2 = live.record({"text": "小鹏P7充电完成，当前电量85%，剩余续航690km", "soc": 86}, default_source="phone_shortcut")
            self.assertEqual(s2["soc"], 86)  # explicit soc overrides parsed text 85
            self.assertEqual(s2["range_km"], 690)
            self.assertIs(s2["charging"], False)
            self.assertIsNone(s2["charge_power_kw"])  # cleared when charging transitions to False
            self.assertEqual(s2["location"], "地库")  # preserved partial field
            self.assertEqual(s2["history"][0]["soc_delta"], 16)
            self.assertEqual(s2["history"][0]["range_delta"], 130)

            reopened = VehicleStore(live_db, mode="live", token_path=tok_path, clock_fn=lambda: now + STALE_AFTER_SECONDS + 10)
            stale_snap = reopened.snapshot()
            self.assertTrue(stale_snap["stale"])
            self.assertEqual(stale_snap["soc"], 86)

    def test_non_regressing_sampled_at_and_history_dedup(self):
        now = 1_700_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            store = VehicleStore(Path(tmp) / "dedup.sqlite3", mode="live", clock_fn=lambda: now)
            s1 = store.record(
                {
                    "soc": 37,
                    "range_km": 208,
                    "note": "更新于 12/04 02:32",
                    "source": "widget_bridge",
                    "sampled_at": now - 60,
                }
            )
            self.assertEqual(len(s1["history"]), 1)
            self.assertFalse(s1["stale"])

            # Identical non-manual telemetry does not insert duplicate history rows
            now += 15
            s2 = store.record(
                {
                    "soc": 37,
                    "range_km": 208,
                    "note": "更新于 12/04 02:32",
                    "source": "widget_bridge",
                    "sampled_at": now - 75,
                }
            )
            self.assertEqual(len(s2["history"]), 1)
            self.assertEqual(s2["received_at"], now)

            # Older sampled_at from long-lived BLE notification cannot pull sampled_at backward
            now += 15
            s3 = store.record(
                {
                    "text": "手机钥匙：车辆已锁",
                    "source": "phone_notify",
                    "sampled_at": now - STALE_AFTER_SECONDS - 5000,
                }
            )
            self.assertIs(s3["locked"], True)
            self.assertEqual(s3["sampled_at"], s1["sampled_at"])
            self.assertFalse(s3["stale"])
            self.assertEqual(len(s3["history"]), 2)


class VehicleServerAuthTests(unittest.TestCase):
    def test_vehicle_endpoints_token_scoping_and_lockout(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            auth_path = tmp_dir / "panel-auth.json"
            save_auth_file(auth_path, SYNTHETIC_DOOR_PASS, iterations=120_000)
            now = 2_000_000.0
            auth = PanelAuth.from_file(auth_path, clock_fn=lambda: now)

            adapter = MijiaDirect(
                "unused.json",
                BASE_MAPPING,
                client=FakeMijiaClient(),
                catalog_path=tmp_dir / "catalog.json",
                spec_fetcher=lambda st: RAW_SPECS[st],
                cache_ttl=0,
                sleep_fn=lambda _: None,
            )
            vehicle = VehicleStore(
                tmp_dir / "vehicle.sqlite3",
                mode="live",
                token_path=tmp_dir / "vehicle-token.json",
                clock_fn=lambda: now,
            )
            srv = make_server(0, adapter, auth=auth, vehicle=vehicle)

            with serve(srv) as origin:
                # 1. Unauthenticated access must be rejected
                code, _, _ = request_raw(origin + "/api/vehicle")
                self.assertEqual(code, 401)
                code, _, _ = request_raw(
                    origin + "/api/vehicle",
                    headers={"Content-Type": "application/json", "Origin": origin, "X-Home-Panel": "1"},
                    data=b'{"soc":80}',
                )
                self.assertEqual(code, 401)

                # 2. Door login + CSRF rotates token (disk only stores salted hash)
                code, hdrs, _ = request_raw(
                    origin + "/api/auth/login",
                    headers={"Content-Type": "application/json", "Origin": origin, "X-Home-Panel": "1"},
                    data=json.dumps({"password": SYNTHETIC_DOOR_PASS}).encode(),
                )
                self.assertEqual(code, 200)
                cookie = hdrs["Set-Cookie"].split(";", 1)[0]

                code, _, body = request_raw(
                    origin + "/api/vehicle/token",
                    headers={
                        "Content-Type": "application/json",
                        "Cookie": cookie,
                        "Origin": origin,
                        "X-Home-Panel": "1",
                    },
                    data=b"{}",
                )
                self.assertEqual(code, 200)
                tok_payload = json.loads(body)
                raw_token = tok_payload["token"]
                self.assertTrue(raw_token.startswith("jlw_veh_"))

                disk_tok = json.loads((tmp_dir / "vehicle-token.json").read_text(encoding="utf-8"))
                self.assertNotIn(raw_token, json.dumps(disk_tok))

                # 3. External push via Bearer / X-Vehicle-Token needs NO Cookie and NO CSRF Origin/X-Home-Panel
                code, _, body = request_raw(
                    origin + "/api/vehicle",
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {raw_token}",
                    },
                    data=json.dumps({"text": "小鹏P7正在充电，当前电量77%，剩余续航615km，充电功率96kW"}).encode(),
                )
                self.assertEqual(code, 200)
                pushed = json.loads(body)
                self.assertEqual(pushed["soc"], 77)
                self.assertEqual(pushed["range_km"], 615)
                self.assertIs(pushed["charging"], True)
                self.assertEqual(pushed["source"], "phone_notify")

                # Alias /api/vehicle/telemetry with X-Vehicle-Token
                code, _, body = request_raw(
                    origin + "/api/vehicle/telemetry",
                    headers={"Content-Type": "application/json", "X-Vehicle-Token": raw_token},
                    data=json.dumps({"soc": 79, "range_km": 630}).encode(),
                )
                self.assertEqual(code, 200)
                self.assertEqual(json.loads(body)["source"], "phone_shortcut")

                # GET /api/vehicle with X-Vehicle-Token works
                code, _, body = request_raw(origin + "/api/vehicle", headers={"X-Vehicle-Token": raw_token})
                self.assertEqual(code, 200)
                self.assertEqual(json.loads(body)["soc"], 79)

                # 4. Least privilege: VehicleToken MUST NOT access /api/home, /api/command, or /api/vehicle/token
                code, _, _ = request_raw(origin + "/api/home", headers={"Authorization": f"Bearer {raw_token}"})
                self.assertEqual(code, 401)
                code, _, _ = request_raw(
                    origin + "/api/command",
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {raw_token}",
                        "Origin": origin,
                        "X-Home-Panel": "1",
                    },
                    data=b'{"id":"living_light","action":"on"}',
                )
                self.assertEqual(code, 401)
                code, _, _ = request_raw(
                    origin + "/api/vehicle/token",
                    headers={
                        "Content-Type": "application/json",
                        "X-Vehicle-Token": raw_token,
                        "Origin": origin,
                        "X-Home-Panel": "1",
                    },
                    data=b"{}",
                )
                self.assertEqual(code, 401)

                # 5. Authenticated /api/home carries vehicle summary + CAR event log
                code, _, body = request_raw(origin + "/api/home", headers={"Cookie": cookie})
                self.assertEqual(code, 200)
                home_snap = json.loads(body)
                self.assertEqual(home_snap["vehicle"]["soc"], 79)
                self.assertTrue(any(e["topic"] == "CAR" and "79%" in e["text"] for e in home_snap["monitor"]["events"]))

                # 6. Dual-track merge regression: widget_bridge snapshot + phone_notify BLE lock text
                code, _, body = request_raw(
                    origin + "/api/vehicle",
                    headers={"Content-Type": "application/json", "X-Vehicle-Token": raw_token},
                    data=json.dumps(
                        {
                            "soc": 37,
                            "range_km": 208,
                            "source": "widget_bridge",
                            "sampled_at": int(now) - 120,
                        }
                    ).encode(),
                )
                self.assertEqual(code, 200)
                code, _, body = request_raw(
                    origin + "/api/vehicle",
                    headers={"Content-Type": "application/json", "X-Vehicle-Token": raw_token},
                    data=json.dumps(
                        {
                            "text": "手机钥匙：车辆已锁",
                            "source": "phone_notify",
                        }
                    ).encode(),
                )
                self.assertEqual(code, 200)
                merged = json.loads(body)
                self.assertEqual(merged["soc"], 37)
                self.assertEqual(merged["range_km"], 208)
                self.assertIs(merged["locked"], True)

                # 7. Brute-force invalid vehicle tokens trigger 429 lockout
                for _ in range(TOKEN_MAX_FAILS):
                    c, _, _ = request_raw(origin + "/api/vehicle", headers={"X-Vehicle-Token": "jlw_veh_wrong"})
                    self.assertEqual(c, 401)
                c, hdrs, _ = request_raw(origin + "/api/vehicle", headers={"Authorization": f"Bearer {raw_token}"})
                self.assertEqual(c, 429)
                self.assertIn("Retry-After", hdrs)

    def test_demo_server_includes_vehicle_and_manual_update(self):
        with tempfile.TemporaryDirectory() as tmp, serve(make_server(0, Demo(Path(tmp) / "demo.db"))) as origin:
            code, _, body = request_raw(origin + "/api/home")
            self.assertEqual(code, 200)
            snap = json.loads(body)
            self.assertEqual(snap["vehicle"]["soc"], 82)
            self.assertEqual(snap["vehicle"]["range_km"], 672)


if __name__ == "__main__":
    unittest.main()
