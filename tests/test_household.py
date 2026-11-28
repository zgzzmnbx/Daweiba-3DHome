"""Exercise the panel and HA over loopback with a synthetic household."""

import gzip
import json
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from home import CATALOG, SCENES, Assistant, ControlError, Demo, Household
from server import make_server


@contextmanager
def serve(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def call(url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    with urlopen(
        Request(url, data=data, headers={"Content-Type": "application/json", "X-Home-Panel": "1"}),
        timeout=8,
    ) as r:
        return json.load(r)


class FakeHA(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def result(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer fixture":
            return self.result(401, {})
        if self.path == "/api/states":
            return self.result(200, list(self.server.entities.values()))
        if self.path == "/api/config":
            return self.result(200, {"unit_system": {"temperature": "°C"}})
        entity = self.server.entities.get(self.path.removeprefix("/api/states/"))
        return self.result(200 if entity else 404, entity or {})

    def do_POST(self):
        if self.headers.get("Authorization") != "Bearer fixture":
            return self.result(401, {})
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        entity = self.server.entities[body["entity_id"]]
        self.server.calls.append((self.path, body))
        if entity["entity_id"] in self.server.failing:
            return self.result(503, {})
        if entity["entity_id"] not in self.server.delayed:
            attrs = entity["attributes"]
            if "brightness_pct" in body:
                attrs["brightness"] = round(body["brightness_pct"] * 255 / 100)
            if "position" in body:
                attrs["current_position"] = body["position"]
                entity["state"] = "open" if body["position"] else "closed"
            if self.path.endswith("/turn_on"):
                entity["state"] = "on"
            if self.path.endswith("/turn_off"):
                entity["state"] = "off"
            if "hvac_mode" in body:
                entity["state"] = body["hvac_mode"]
            if "temperature" in body:
                attrs["temperature"] = body["temperature"]
        return self.result(200, [])


class DemoTests(unittest.TestCase):
    def test_release_stamp_and_baked_surfaces(self):
        with tempfile.TemporaryDirectory() as tmp, serve(make_server(0, Demo(Path(tmp) / "state.db"))) as url:
            version = call(url + "/api/info")["version"]
            for entry in ("/", "/index.html"):
                with urlopen(url + entry, timeout=3) as res:
                    html = res.read().decode("utf-8")
                self.assertIn(f">v{version}</small>", html)
                self.assertNotIn("{{APP_VERSION}}", html)
            for name in ("a1-floor-clay", "a1-floor-cel"):
                with urlopen(f"{url}/assets/{name}.webp", timeout=3) as res:
                    self.assertEqual(res.headers.get_content_type(), "image/webp")
                    self.assertEqual(res.read(12)[8:], b"WEBP")
            engine = url + "/vendor/three/three.module.min.js"
            with urlopen(Request(engine, headers={"Accept-Encoding": "gzip;q=0, *;q=1"}), timeout=3) as plain:
                self.assertIsNone(plain.headers.get("Content-Encoding"))
                expected = plain.read()
            with urlopen(Request(engine, headers={"Accept-Encoding": "gzip"}), timeout=3) as packed:
                self.assertEqual(packed.headers["Content-Encoding"], "gzip")
                self.assertIn("Accept-Encoding", packed.headers["Vary"])
                self.assertEqual(gzip.decompress(packed.read()), expected)

    def test_public_demo_origin(self):
        origin = "https://panel.example:1286"
        headers = {"Host": "panel.example:1286", "Origin": origin,
                   "X-Home-Panel": "1", "Content-Type": "application/json"}
        data = b'{"id":"entry_light","action":"on"}'
        with tempfile.TemporaryDirectory() as tmp:
            adapter = Demo(Path(tmp) / "public.sqlite3")
            with serve(make_server(0, adapter, origin)) as url:
                with urlopen(Request(url + "/api/command", data, headers), timeout=3) as res:
                    self.assertEqual(json.load(res)["receipts"][0]["status"], "confirmed")
                for change in ({"Origin": "https://other.example"}, {"Origin": None},
                               {"X-Home-Panel": None}, {"Host": "other.example:1286"}):
                    altered = {k: v for k, v in (headers | change).items() if v is not None}
                    with self.subTest(change=change), self.assertRaises(HTTPError) as error:
                        urlopen(Request(url + "/api/command", data, altered), timeout=3)
                    self.assertEqual(error.exception.code, 403)
                    error.exception.close()
            with serve(make_server(0, adapter)) as url:
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(url + "/api/info", headers=headers), timeout=3)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()

    def test_lan_and_public_share_demo_and_require_their_own_origin(self):
        lan = "http://192.168.31.102:1286"
        public = "https://panel.example:1286"
        headers = {"Host": "192.168.31.102:1286", "X-Home-Panel": "1", "Content-Type": "application/json"}
        body = b'{"id":"entry_light","action":"on"}'
        with tempfile.TemporaryDirectory() as tmp:
            adapter = Demo(Path(tmp) / "shared.db")
            with serve(make_server(0, adapter, public, lan_origin=lan)) as url:
                with urlopen(Request(url + "/api/command", body, headers | {"Origin": lan})) as res:
                    self.assertEqual(json.load(res)["receipts"][0]["status"], "confirmed")
                with urlopen(Request(url + "/api/home", headers={"Host": "panel.example:1286"})) as res:
                    self.assertTrue(next(d for d in json.load(res)["devices"] if d["id"] == "entry_light")["on"])
                for extra in ({}, {"Origin": public}, {"Host": "other.example:1286", "Origin": lan}):
                    with self.subTest(extra=extra), self.assertRaises(HTTPError) as err:
                        urlopen(Request(url + "/api/command", body, headers | extra))
                    self.assertEqual(err.exception.code, 403)
                    err.exception.close()
            with self.assertRaises(ValueError):
                make_server(0, adapter, lan_origin=lan)
            with self.assertRaises(ValueError):
                make_server(0, adapter, public, lan_origin="http://1.1.1.1:1286")

    def test_persistence_and_scene_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.sqlite3"
            household = Household(Demo(path))
            result = household.run(next(s["steps"] for s in SCENES if s["id"] == "cinema"))
            self.assertEqual([r["status"] for r in result], ["confirmed", "confirmed"])
            second = Demo(path)
            self.assertEqual(second.states()["living_light"]["value"], 15)
            self.assertEqual(second.states()["living_curtain"]["value"], 0)
            Household(second).run([["study_plug", "on", None]])
            self.assertTrue(household.adapter.states()["study_plug"]["on"])

    def test_preflight_rejects_unavailable_action_before_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = Household(Demo(Path(tmp) / "demo.sqlite3"))
            for bad in [
                ["living_light", "level", 101],
                ["living_light", "level", True],
                ["balcony_temp", "off", None],
                ["master_ac", "level", 20],
                ["living_ac", "level", 23.5],
            ]:
                with self.subTest(bad=bad), self.assertRaises(ControlError):
                    h.run([["entry_light", "on", None], bad])
                self.assertFalse(h.adapter.states()["entry_light"]["on"])


class LiveTests(unittest.TestCase):
    def setUp(self):
        fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHA)
        self.fake = fake
        fake.calls = []
        fake.failing = set()
        fake.delayed = set()
        fake.entities = {}
        self.mapping = {}
        for slot in CATALOG:
            kind, key = slot["kind"], slot["id"]
            entity = kind + "." + key
            self.mapping[key] = entity
            attrs = {
                "light": {"brightness": 130, "supported_color_modes": ["brightness"]},
                "climate": {
                    "temperature": 24,
                    "min_temp": 16,
                    "max_temp": 30,
                    "target_temp_step": 0.5,
                    "supported_features": 1,
                    "hvac_modes": ["off", "cool"],
                },
                "sensor": {"unit_of_measurement": "%"},
                "cover": {"current_position": 60, "supported_features": 7},
                "switch": {},
            }[kind]
            fake.entities[entity] = {
                "entity_id": entity,
                "state": {"cover": "open", "sensor": "48", "climate": "cool"}.get(kind, "on"),
                "attributes": attrs,
            }
        ctx = serve(fake)
        self.url = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.adapter = Assistant(self.url, "fixture", self.mapping)
        self.home = Household(self.adapter)

    def test_public_origin_cannot_attach_to_live_adapter(self):
        with self.assertRaises(ValueError):
            make_server(0, self.adapter, "https://panel.example:1286")

    def test_browser_protocol_to_ha_and_readback(self):
        with serve(make_server(0, self.adapter)) as url:
            data = call(url + "/api/home")
            self.assertEqual(data["mode"], "live")
            self.assertTrue(data["connected"])
            self.assertEqual(
                next(d for d in data["devices"] if d["id"] == "living_ac")["unit"], "°C"
            )
            for key, action, value, service, field, expected in [
                ("living_light", "level", 42, "light/turn_on", "brightness_pct", 42),
                ("living_curtain", "level", 14, "cover/set_cover_position", "position", 14),
                ("living_ac", "level", 23.5, "climate/set_temperature", "temperature", 23.5),
                ("living_ac", "off", None, "climate/set_hvac_mode", "hvac_mode", "off"),
                ("study_plug", "off", None, "switch/turn_off", "entity_id", "switch.study_plug"),
            ]:
                result = call(url + "/api/command", {"id": key, "action": action, "value": value})
                self.assertEqual(result["receipts"][0]["status"], "confirmed")
                route, body = self.fake.calls[-1]
                self.assertEqual(route, "/api/services/" + service)
                self.assertEqual(body["entity_id"], self.mapping[key])
                self.assertEqual(body[field], expected)
            self.fake.entities["light.living_light"]["state"] = "off"
            new = call(url + "/api/home")
            self.assertFalse(next(d for d in new["devices"] if d["id"] == "living_light")["on"])

    def test_missing_binding_and_offline_are_separate(self):
        partial = Assistant(
            self.url,
            "fixture",
            {"living_light": "light.living_light", "study_light": "light.missing"},
        )
        snap = partial.states()
        self.assertTrue(snap["study_light"]["bound"])
        self.assertFalse(snap["study_light"]["online"])
        self.assertFalse(snap["living_curtain"]["bound"])
        self.fake.entities["light.living_light"]["state"] = "unavailable"
        self.assertIsNone(partial.states()["living_light"]["value"])
        with self.assertRaises(ControlError):
            Household(partial).run(SCENES[2]["steps"])
        self.assertFalse(self.fake.calls)

    def test_capability_and_boolean_validation(self):
        self.fake.entities["light.living_light"]["attributes"] = {
            "supported_color_modes": ["onoff"]
        }
        with self.assertRaises(ControlError):
            self.home.run([["living_light", "level", 50]])
        with self.assertRaises(ControlError):
            self.home.run([["living_curtain", "level", False]])
        self.assertFalse(self.fake.calls)
        with self.assertRaises(ValueError):
            Assistant(self.url, "fixture", {"living_light": "switch.living_light"})

    def test_scene_partial_failure_leaves_action_receipts(self):
        self.fake.failing.add("light.living_light")
        result = self.home.run(SCENES[0]["steps"])
        self.assertEqual([r["status"] for r in result], ["confirmed", "failed", "skipped"])
        self.assertEqual(len(self.fake.calls), 2)

    def test_unconfirmed_write_is_sent_once(self):
        self.fake.delayed.add("light.living_light")
        result = self.home.run(SCENES[2]["steps"])
        self.assertEqual([r["status"] for r in result], ["pending", "skipped"])
        self.assertEqual(len(self.fake.calls), 1)

    def test_auth_failure_keeps_live_mode_and_blocks_writes(self):
        broken = Assistant(self.url, "expired", self.mapping)
        with serve(make_server(0, broken)) as url:
            data = call(url + "/api/home")
            self.assertEqual(data["mode"], "live")
            self.assertFalse(data["connected"])
            self.assertTrue(all(not d["online"] and d["value"] is None for d in data["devices"]))
            with self.assertRaises(HTTPError) as caught:
                call(url + "/api/scene", {"id": "cinema"})
            self.assertEqual(caught.exception.code, 409)
            caught.exception.close()
            self.assertFalse(self.fake.calls)


if __name__ == "__main__":
    unittest.main()
