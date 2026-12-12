"""Exercise door-password auth, brute-force lockout, signed cookies, and unified multi-origin access."""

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

from auth import (
    LOCK_DURATION,
    MAX_FAILS_GLOBAL,
    MAX_FAILS_PER_CLIENT,
    PanelAuth,
    add_temp_password,
    clear_temp_passwords,
    save_auth_file,
)
from mijia import MijiaDirect
from server import make_server
from test_household import serve
from test_mijia import BASE_MAPPING, RAW_SPECS, FakeMijiaClient

SYNTHETIC_DOOR_PASS = "test-door-pass#1"


def request_raw(url, *, headers=None, data=None):
    req = Request(url, data=data, headers=headers or {})
    try:
        with urlopen(req, timeout=5) as res:
            return res.status, dict(res.headers.items()), res.read()
    except HTTPError as err:
        body = err.read()
        hdrs = dict(err.headers.items())
        code = err.code
        err.close()
        return code, hdrs, body


class PanelAuthUnitTests(unittest.TestCase):
    def test_save_load_verify_lockout_and_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            auth_path = Path(tmp) / "panel-auth.json"
            with self.assertRaises(ValueError):
                save_auth_file(auth_path, "short")

            save_auth_file(auth_path, SYNTHETIC_DOOR_PASS, iterations=120_000)
            raw = json.loads(auth_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["algorithm"], "pbkdf2_sha256")
            self.assertNotIn(SYNTHETIC_DOOR_PASS, json.dumps(raw))

            now = 1_000_000.0
            auth = PanelAuth.from_file(auth_path, ttl=3600, clock_fn=lambda: now)

            for _ in range(MAX_FAILS_PER_CLIENT):
                ok, retry = auth.verify_password("wrong-pass", "192.0.2.10")
                self.assertFalse(ok)
                self.assertEqual(retry, 0)

            ok, retry = auth.verify_password(SYNTHETIC_DOOR_PASS, "192.0.2.10")
            self.assertFalse(ok)
            self.assertEqual(retry, LOCK_DURATION)

            # Different client can still authenticate until global threshold
            ok_other, retry_other = auth.verify_password(SYNTHETIC_DOOR_PASS, "192.0.2.11")
            self.assertTrue(ok_other)
            self.assertEqual(retry_other, 0)

            # Locked client unlocks after LOCK_DURATION
            now += LOCK_DURATION + 1
            ok_after, retry_after = auth.verify_password(SYNTHETIC_DOOR_PASS, "192.0.2.10")
            self.assertTrue(ok_after)
            self.assertEqual(retry_after, 0)

            # Global lockout across distinct clients after MAX_FAILS_GLOBAL
            for idx in range(MAX_FAILS_GLOBAL):
                auth.verify_password("wrong-pass", f"198.51.100.{idx}")
            ok_glob, retry_glob = auth.verify_password(SYNTHETIC_DOOR_PASS, "203.0.113.5")
            self.assertFalse(ok_glob)
            self.assertEqual(retry_glob, LOCK_DURATION)

            now += LOCK_DURATION + 1
            token = auth.issue_token()
            self.assertTrue(auth.verify_token(token))
            self.assertTrue(auth.verify_cookie_header(f"other=1; {auth.cookie_name}={token}"))
            tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
            self.assertFalse(auth.verify_token(tampered))

            now += 3601
            self.assertFalse(auth.verify_token(token))

    def test_temporary_password_lifecycle_hot_reload_and_bounded_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            auth_path = Path(tmp) / "panel-auth.json"
            now = 1_500_000.0
            save_auth_file(auth_path, SYNTHETIC_DOOR_PASS, iterations=120_000)
            before = json.loads(auth_path.read_text(encoding="utf-8"))
            auth = PanelAuth.from_file(auth_path, ttl=14 * 86400, clock_fn=lambda: now)

            with self.assertRaises(ValueError):
                add_temp_password(auth_path, "123", iterations=120_000, now=now)

            info = add_temp_password(
                auth_path, "2468", ttl_seconds=86400, label="访客1天", iterations=120_000, now=now
            )
            self.assertEqual(info["expires_at"], int(now) + 86400)
            self.assertEqual(info["active_count"], 1)

            after_text = auth_path.read_text(encoding="utf-8")
            self.assertNotIn("2468", after_text)
            self.assertNotIn(SYNTHETIC_DOOR_PASS, after_text)
            after = json.loads(after_text)
            self.assertEqual(after["salt"], before["salt"])
            self.assertEqual(after["hash"], before["hash"])
            self.assertEqual(after["session_secret"], before["session_secret"])

            # Existing PanelAuth instance picks up temp password via hot-reload
            ok_p, retry_p, exp_p = auth.authenticate(SYNTHETIC_DOOR_PASS, "192.0.2.20")
            self.assertEqual((ok_p, retry_p, exp_p), (True, 0, None))
            tok_p, age_p = auth.issue_session(max_expires_at=exp_p)
            self.assertEqual(age_p, 14 * 86400)

            ok_t, retry_t, exp_t = auth.authenticate("2468", "192.0.2.21")
            self.assertEqual((ok_t, retry_t, exp_t), (True, 0, int(now) + 86400))
            tok_t, age_t = auth.issue_session(max_expires_at=exp_t)
            self.assertEqual(age_t, 86400)
            self.assertTrue(auth.verify_token(tok_t))

            # At exact 24h boundary both temp password and temp session expire; primary stays valid
            now += 86400
            self.assertEqual(auth.authenticate("2468", "192.0.2.21"), (False, 0, None))
            self.assertFalse(auth.verify_token(tok_t))
            self.assertEqual(auth.authenticate(SYNTHETIC_DOOR_PASS, "192.0.2.20"), (True, 0, None))
            self.assertTrue(auth.verify_token(tok_p))

            # Clear removes active temp passwords immediately on hot-reload
            add_temp_password(auth_path, "2468", ttl_seconds=86400, iterations=120_000, now=now)
            self.assertTrue(auth.verify_password("2468", "192.0.2.22")[0])
            self.assertEqual(clear_temp_passwords(auth_path), 1)
            self.assertFalse(auth.verify_password("2468", "192.0.2.22")[0])
            self.assertTrue(auth.verify_password(SYNTHETIC_DOOR_PASS, "192.0.2.22")[0])


class UnifiedAuthServerTests(unittest.TestCase):
    def test_unified_mijia_requires_auth_across_local_lan_tailscale_and_public(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            auth_path = tmp_dir / "panel-auth.json"
            save_auth_file(auth_path, SYNTHETIC_DOOR_PASS, iterations=120_000)
            now = 2_000_000.0
            auth = PanelAuth.from_file(auth_path, clock_fn=lambda: now)

            client = FakeMijiaClient()
            adapter = MijiaDirect(
                "unused.json",
                BASE_MAPPING,
                client=client,
                catalog_path=tmp_dir / "catalog.json",
                spec_fetcher=lambda st: RAW_SPECS[st],
                cache_ttl=0,
                sleep_fn=lambda _: None,
            )

            with self.assertRaises(ValueError):
                make_server(0, adapter, "https://panel.example:1286")

            public = "https://panel.example:1286"
            lan = "http://192.168.31.102:1286"
            ts_origins = [
                "http://100.89.168.97:18765",
                "http://sm-4070.tail29c968.ts.net:18765",
            ]
            srv = make_server(
                0,
                adapter,
                public,
                lan_origin=lan,
                tailscale_origins=ts_origins,
                auth=auth,
            )
            with serve(srv) as url:
                port = srv.server_port
                loopback = f"http://127.0.0.1:{port}"
                channels = [
                    (f"127.0.0.1:{port}", loopback, False),
                    ("192.168.31.102:1286", lan, False),
                    ("100.89.168.97:18765", "http://100.89.168.97:18765", False),
                    ("sm-4070:18765", "http://sm-4070:18765", False),
                    ("panel.example:1286", public, True),
                ]

                # Unauthenticated surface is strictly limited to login page + auth status
                for host, _origin, _secure in channels:
                    st, hdrs, body = request_raw(url + "/", headers={"Host": host})
                    self.assertEqual(st, 200)
                    self.assertIn(b'id="door-form"', body)
                    self.assertEqual(hdrs.get("Cache-Control"), "no-store")

                    st_status, _, body_status = request_raw(url + "/api/auth/status", headers={"Host": host})
                    self.assertEqual(st_status, 200)
                    self.assertEqual(json.loads(body_status), {"auth_required": True, "authenticated": False})

                    st_info, _, body_info = request_raw(url + "/api/info", headers={"Host": host})
                    info_json = json.loads(body_info)
                    self.assertEqual(st_info, 200)
                    self.assertTrue(info_json["auth_required"])
                    self.assertFalse(info_json["authenticated"])
                    self.assertNotIn("provider", info_json)
                    self.assertNotIn("mode", info_json)

                for public_asset in ("/mark.svg", "/login.css", "/login.js"):
                    st_a, _, _ = request_raw(url + public_asset, headers={"Host": "panel.example:1286"})
                    self.assertEqual(st_a, 200)

                for protected in (
                    "/api/home",
                    "/api/mijia/settings",
                    "/api/weather",
                    "/api/holidays",
                    "/floorplan.png",
                    "/app.js",
                    "/plan.js",
                ):
                    st_p, _, _ = request_raw(url + protected, headers={"Host": "panel.example:1286"})
                    self.assertEqual(st_p, 401, protected)

                st_cmd, _, _ = request_raw(
                    url + "/api/command",
                    headers={"Host": "panel.example:1286", "Origin": public, "X-Home-Panel": "1", "Content-Type": "application/json"},
                    data=b'{"id":"study_plug","action":"off"}',
                )
                self.assertEqual(st_cmd, 401)

                # Brute-force protection on public login (rate limited by X-Forwarded-For)
                pub_login_hdrs = {
                    "Host": "panel.example:1286",
                    "Origin": public,
                    "X-Home-Panel": "1",
                    "Content-Type": "application/json",
                    "X-Forwarded-For": "203.0.113.42",
                }
                for _ in range(MAX_FAILS_PER_CLIENT):
                    st_bad, _, _ = request_raw(
                        url + "/api/auth/login",
                        headers=pub_login_hdrs,
                        data=b'{"password":"bad-password"}',
                    )
                    self.assertEqual(st_bad, 401)
                st_lock, hdrs_lock, _ = request_raw(
                    url + "/api/auth/login",
                    headers=pub_login_hdrs,
                    data=json.dumps({"password": SYNTHETIC_DOOR_PASS}).encode(),
                )
                self.assertEqual(st_lock, 429)
                self.assertEqual(hdrs_lock.get("Retry-After"), str(LOCK_DURATION))

                # Login succeeds on every allowed channel with right Secure flag and unlocks full panel
                for host, origin, expect_secure in channels:
                    with self.subTest(host=host):
                        login_hdrs = {
                            "Host": host,
                            "Origin": origin,
                            "X-Home-Panel": "1",
                            "Content-Type": "application/json",
                            **({"X-Forwarded-For": "203.0.113.99"} if origin == public else {}),
                        }
                        st_ok, hdrs_ok, _ = request_raw(
                            url + "/api/auth/login",
                            headers=login_hdrs,
                            data=json.dumps({"password": SYNTHETIC_DOOR_PASS}).encode(),
                        )
                        self.assertEqual(st_ok, 200)
                        set_cookie = hdrs_ok["Set-Cookie"]
                        self.assertIn("HttpOnly", set_cookie)
                        self.assertIn("SameSite=Lax", set_cookie)
                        self.assertEqual("; Secure" in set_cookie, expect_secure)
                        cookie_pair = set_cookie.split(";", 1)[0]

                        authed_hdrs = {"Host": host, "Cookie": cookie_pair}
                        st_home, _, body_home = request_raw(url + "/api/home", headers=authed_hdrs)
                        self.assertEqual(st_home, 200)
                        snap = json.loads(body_home)
                        self.assertEqual(snap["provider"], "mijia")
                        self.assertTrue(snap["auth_required"])
                        self.assertTrue(snap["connected"])

                        st_idx, hdrs_idx, body_idx = request_raw(url + "/", headers=authed_hdrs)
                        self.assertEqual(st_idx, 200)
                        self.assertIn(b'id="workspace"', body_idx)
                        self.assertEqual(hdrs_idx.get("Cache-Control"), "no-store")

                        st_set, _, _ = request_raw(url + "/api/mijia/settings", headers=authed_hdrs)
                        self.assertEqual(st_set, 200)

                        st_run, _, _ = request_raw(
                            url + "/api/command",
                            headers={
                                **authed_hdrs,
                                "Origin": origin,
                                "X-Home-Panel": "1",
                                "Content-Type": "application/json",
                            },
                            data=b'{"id":"study_plug","action":"off"}',
                        )
                        self.assertEqual(st_run, 200)

                        st_out, hdrs_out, _ = request_raw(
                            url + "/api/auth/logout",
                            headers={
                                **authed_hdrs,
                                "Origin": origin,
                                "X-Home-Panel": "1",
                                "Content-Type": "application/json",
                            },
                            data=b"{}",
                        )
                        self.assertEqual(st_out, 200)
                        self.assertIn("Max-Age=0", hdrs_out["Set-Cookie"])

    def test_temporary_password_login_caps_cookie_and_expires(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            auth_path = tmp_dir / "panel-auth.json"
            now = 2_000_000.0
            save_auth_file(auth_path, SYNTHETIC_DOOR_PASS, iterations=120_000)
            add_temp_password(auth_path, "2468", ttl_seconds=86400, label="访客", iterations=120_000, now=now)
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
            srv = make_server(
                0,
                adapter,
                "https://panel.example:1286",
                lan_origin="http://192.168.31.102:1286",
                auth=auth,
            )
            with serve(srv) as url:
                port = srv.server_port
                host = f"127.0.0.1:{port}"
                origin = f"http://{host}"
                login_hdrs = {
                    "Host": host,
                    "Origin": origin,
                    "X-Home-Panel": "1",
                    "Content-Type": "application/json",
                }
                st, hdrs, body = request_raw(
                    url + "/api/auth/login",
                    headers=login_hdrs,
                    data=b'{"password":"2468"}',
                )
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(body), {"ok": True, "temporary": True, "expires_at": int(now) + 86400})
                self.assertIn("Max-Age=86400", hdrs["Set-Cookie"])
                cookie_pair = hdrs["Set-Cookie"].split(";", 1)[0]

                st_home, _, _ = request_raw(url + "/api/home", headers={"Host": host, "Cookie": cookie_pair})
                self.assertEqual(st_home, 200)

                now += 86401
                st_home_exp, _, _ = request_raw(url + "/api/home", headers={"Host": host, "Cookie": cookie_pair})
                self.assertEqual(st_home_exp, 401)
                st_login_exp, _, _ = request_raw(
                    url + "/api/auth/login",
                    headers=login_hdrs,
                    data=b'{"password":"2468"}',
                )
                self.assertEqual(st_login_exp, 401)

                st_prim, hdrs_prim, body_prim = request_raw(
                    url + "/api/auth/login",
                    headers=login_hdrs,
                    data=json.dumps({"password": SYNTHETIC_DOOR_PASS}).encode(),
                )
                self.assertEqual(st_prim, 200)
                self.assertNotIn("temporary", json.loads(body_prim))
                self.assertIn("Max-Age=1209600", hdrs_prim["Set-Cookie"])


if __name__ == "__main__":
    unittest.main()
