"""Run the local A1 household panel with Python 3.10+."""

import argparse
import base64
import gzip
import hashlib
import ipaddress
import json
import os
import re
import sqlite3
import sys
import webbrowser
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

from auth import PanelAuth
from home import SCENES, Assistant, ControlError, Demo, Household
from mijia import MijiaDirect
from outdoor import Outdoor
from synology import SynologyNas
from vehicle import VehicleStore

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
PROJECT_ID = hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
VERSION = "0.4.4"
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".glb": "model/gltf-binary",
}


def accepts_gzip(header):
    weights = {}
    for item in header.lower().split(","):
        coding, _, option = item.strip().partition(";")
        coding = coding.strip()
        if coding in ("gzip", "*"):
            quality = re.fullmatch(r"\s*q\s*=\s*(0(?:\.\d{0,3})?|1(?:\.0{0,3})?)\s*", option)
            weights[coding] = not option or (quality is not None and float(quality[1]) > 0)
    return weights.get("gzip", weights.get("*", False))


class Handler(BaseHTTPRequestHandler):
    server_version = f"JulongPanel/{VERSION}"

    def __init__(
        self,
        *args,
        home,
        outdoor,
        public_origin,
        lan_origin,
        tailscale_origins=(),
        tailscale_map=None,
        auth=None,
        **kwargs,
    ):
        self.home = home
        self.outdoor = outdoor
        self.public_origin = public_origin
        self.lan_origin = lan_origin
        self.tailscale_origins = tuple(tailscale_origins)
        self.tailscale_map = dict(tailscale_map or {})
        self.auth = auth
        super().__init__(*args, **kwargs)

    def respond(
        self,
        status,
        data,
        media="application/json; charset=utf-8",
        extra_headers=None,
        cache_control=None,
    ):
        payload = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        if len(payload) >= 1024 and (media.startswith(("text/", "image/svg+xml")) or media == "model/gltf-binary"):
            self.send_header("Vary", "Accept-Encoding")
            if accepts_gzip(self.headers.get("Accept-Encoding", "")):
                payload = gzip.compress(payload, compresslevel=4, mtime=0)
                self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header(
            "Cache-Control",
            cache_control or ("no-store" if media.startswith("application/json") else "no-cache"),
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'sha256-"
            + IMPORT_HASH
            + "'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        for key, value in extra_headers or ():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def is_authenticated(self):
        return self.auth is None or self.auth.verify_cookie_header(self.headers.get("Cookie", ""))

    def extract_vehicle_token(self):
        auth_header = self.headers.get("Authorization", "")
        if auth_header:
            scheme, _, token = auth_header.strip().partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
        x_tok = self.headers.get("X-Vehicle-Token", "").strip()
        return x_tok or None

    def client_rate_key(self, expected_origin):
        if expected_origin == self.public_origin:
            xff = self.headers.get("X-Forwarded-For", "")
            if xff:
                first = xff.split(",")[0].strip()
                try:
                    return str(ipaddress.ip_address(first))
                except ValueError:
                    pass
            return "public"
        return self.client_address[0]

    def csrf_ok(self, expected):
        origin = self.headers.get("Origin")
        # A TCP forward preserves Host but connects from loopback. A shared listener
        # therefore requires a matching Origin for writes, including loopback aliases.
        local_client = (
            self.lan_origin is None
            and not self.tailscale_origins
            and self.auth is None
            and expected is not None
            and expected != self.public_origin
        )
        return not (
            expected is None
            or (origin != expected and not (local_client and origin is None))
            or self.headers.get("X-Home-Panel") != "1"
        )

    def request_origin(self):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        if host in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return "http://" + host
        if self.public_origin and "https://" + host == self.public_origin:
            return self.public_origin
        if self.lan_origin and "http://" + host == self.lan_origin:
            return self.lan_origin
        return self.tailscale_map.get(host.lower())

    def do_GET(self):
        expected = self.request_origin()
        if expected is None:
            return self.respond(403, {"error": "访问地址未获允许"})
        path = unquote(urlsplit(self.path).path)
        authenticated = self.is_authenticated()
        if path == "/api/auth/status":
            return self.respond(
                200, {"auth_required": self.auth is not None, "authenticated": authenticated}
            )
        if path == "/api/vehicle":
            if self.home.vehicle is None:
                return self.respond(404, {"error": "接口不存在"})
            if not authenticated:
                raw_token = self.extract_vehicle_token()
                if not raw_token:
                    return self.respond(401, {"error": "请输入入户密码", "auth_required": True})
                ok, retry_after = self.home.vehicle.token_auth.verify(raw_token, self.client_rate_key(expected))
                if retry_after > 0:
                    return self.respond(
                        429,
                        {"error": f"令牌尝试次数过多，请 {retry_after} 秒后再试"},
                        extra_headers=[("Retry-After", str(retry_after))],
                    )
                if not ok:
                    return self.respond(401, {"error": "车况推送令牌无效"})
            return self.respond(200, self.home.vehicle.snapshot())
        if path == "/api/info":
            if self.auth is not None and not authenticated:
                return self.respond(
                    200,
                    {
                        "app": "julong-a1",
                        "version": VERSION,
                        "auth_required": True,
                        "authenticated": False,
                    },
                )
            return self.respond(
                200,
                {
                    "app": "julong-a1",
                    "project": PROJECT_ID,
                    "version": VERSION,
                    "mode": self.home.adapter.mode,
                    "provider": getattr(self.home.adapter, "provider", self.home.adapter.mode),
                    "public_origin": self.public_origin,
                    "tailscale_origins": list(self.tailscale_origins),
                    "auth_required": self.auth is not None,
                    "authenticated": authenticated,
                },
            )
        if not authenticated:
            if path in ("/", "/index.html"):
                login_file = (WEB / "login.html").resolve()
                payload = login_file.read_bytes().replace(b"{{APP_VERSION}}", VERSION.encode("ascii"))
                return self.respond(200, payload, MIME[".html"], cache_control="no-store")
            if path in ("/mark.svg", "/login.css", "/login.js"):
                asset = (WEB / path.lstrip("/")).resolve()
                if asset.is_file() and asset.is_relative_to(WEB):
                    return self.respond(200, asset.read_bytes(), MIME[asset.suffix])
            return self.respond(401, {"error": "请输入入户密码", "auth_required": True})
        if path == "/api/home":
            return self.respond(200, {**self.home.snapshot(), "auth_required": self.auth is not None})
        if path == "/api/mijia/settings":
            if getattr(self.home.adapter, "provider", "") != "mijia":
                return self.respond(404, {"error": "接口不存在"})
            try:
                return self.respond(200, self.home.mijia_settings())
            except ControlError as exc:
                return self.respond(409, {"error": str(exc)})
        if path == "/api/mijia/monitor":
            if getattr(self.home.adapter, "provider", "") != "mijia":
                return self.respond(404, {"error": "接口不存在"})
            try:
                return self.respond(200, self.home.mijia_monitor_settings())
            except ControlError as exc:
                return self.respond(409, {"error": str(exc)})
        if path == "/api/weather":
            return self.respond(200, self.outdoor.weather())
        if path == "/api/holidays":
            return self.respond(200, self.outdoor.calendar())
        if path == "/floorplan.png":
            file = ROOT / "聚龙湾-A1-边户.png"
        else:
            file = (WEB / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
            if not file.is_relative_to(WEB):
                return self.respond(404, {"error": "文件不存在"})
        if file.suffix not in MIME or not file.is_file():
            return self.respond(404, {"error": "文件不存在"})
        payload = file.read_bytes()
        cache = "no-store" if (self.auth is not None and file == WEB / "index.html") else None
        if file == WEB / "index.html":
            payload = payload.replace(b"{{APP_VERSION}}", VERSION.encode("ascii"))
        return self.respond(200, payload, MIME[file.suffix], cache_control=cache)

    def _read_json_body(self, max_bytes=4096):
        if self.headers.get_content_type() != "application/json":
            return None, (415, {"error": "需要 JSON 格式"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= max_bytes:
                raise ValueError("请求体大小超出限制")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise TypeError("需要 JSON 对象")
            return data, None
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            return None, (400, {"error": str(exc) or "请求参数有误"})

    def do_POST(self):
        expected = self.request_origin()
        if expected is None:
            return self.respond(403, {"error": "访问地址未获允许"})
        path = unquote(urlsplit(self.path).path)
        if path in ("/api/vehicle", "/api/vehicle/telemetry"):
            if self.home.vehicle is None:
                return self.respond(404, {"error": "接口不存在"})
            raw_token = self.extract_vehicle_token()
            if raw_token is not None:
                ok, retry_after = self.home.vehicle.token_auth.verify(raw_token, self.client_rate_key(expected))
                if retry_after > 0:
                    return self.respond(
                        429,
                        {"error": f"令牌尝试次数过多，请 {retry_after} 秒后再试"},
                        extra_headers=[("Retry-After", str(retry_after))],
                    )
                if not ok:
                    return self.respond(401, {"error": "车况推送令牌无效"})
                default_source = "phone_shortcut"
            else:
                if not self.csrf_ok(expected):
                    return self.respond(403, {"error": "请从当前家庭面板执行操作"})
                if not self.is_authenticated():
                    return self.respond(401, {"error": "请输入入户密码", "auth_required": True})
                default_source = "manual"
            data, err = self._read_json_body(4096)
            if err:
                return self.respond(err[0], err[1])
            try:
                return self.respond(200, self.home.record_vehicle(data, default_source=default_source))
            except ControlError as exc:
                return self.respond(409, {"error": str(exc)})
            except (ValueError, TypeError) as exc:
                return self.respond(400, {"error": str(exc) or "车况参数有误"})
        if not self.csrf_ok(expected):
            return self.respond(403, {"error": "请从当前家庭面板执行操作"})
        if path == "/api/auth/login":
            if self.auth is None:
                return self.respond(404, {"error": "接口不存在"})
            if self.headers.get_content_type() != "application/json":
                return self.respond(415, {"error": "需要 JSON 格式"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 1024:
                    raise ValueError("请求长度有误")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict) or not isinstance(data.get("password"), str):
                    raise ValueError("请输入入户密码")
            except (ValueError, TypeError, UnicodeDecodeError):
                return self.respond(400, {"error": "登录请求格式有误"})
            ok, retry_after, max_expires_at = self.auth.authenticate(
                data["password"], self.client_rate_key(expected)
            )
            if retry_after > 0:
                return self.respond(
                    429,
                    {"error": f"密码尝试次数过多，请 {retry_after} 秒后再试"},
                    extra_headers=[("Retry-After", str(retry_after))],
                )
            if not ok:
                return self.respond(401, {"error": "入户密码错误"})
            token, max_age = self.auth.issue_session(max_expires_at=max_expires_at)
            header = self.auth.cookie_header(
                token, secure=expected.startswith("https://"), max_age=max_age
            )
            payload = {"ok": True}
            if max_expires_at is not None:
                payload["temporary"] = True
                payload["expires_at"] = int(token.split(".", 1)[0])
            return self.respond(200, payload, extra_headers=[("Set-Cookie", header)])
        if path == "/api/auth/logout":
            if self.auth is None:
                return self.respond(404, {"error": "接口不存在"})
            header = self.auth.clear_cookie_header(secure=expected.startswith("https://"))
            return self.respond(200, {"ok": True}, extra_headers=[("Set-Cookie", header)])
        if not self.is_authenticated():
            return self.respond(401, {"error": "请输入入户密码", "auth_required": True})
        if path == "/api/vehicle/token":
            if self.home.vehicle is None:
                return self.respond(404, {"error": "接口不存在"})
            if self.headers.get("Content-Type") and self.headers.get_content_type() != "application/json":
                return self.respond(415, {"error": "需要 JSON 格式"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                if length < 0 or length > 2048:
                    raise ValueError("请求体大小超出限制")
                if length:
                    data = json.loads(self.rfile.read(length))
                    if not isinstance(data, dict):
                        raise TypeError("需要 JSON 对象")
                return self.respond(200, self.home.rotate_vehicle_token())
            except ControlError as exc:
                return self.respond(409, {"error": str(exc)})
            except (ValueError, TypeError, UnicodeDecodeError) as exc:
                return self.respond(400, {"error": str(exc) or "操作参数有误"})
        if path in ("/api/mijia/sync", "/api/mijia/mappings", "/api/mijia/pin", "/api/mijia/monitor"):
            if getattr(self.home.adapter, "provider", "") != "mijia":
                return self.respond(404, {"error": "接口不存在"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                if path == "/api/mijia/sync":
                    if length > 2048 or length < 0:
                        raise ValueError("请求体长度有误")
                    if length:
                        if self.headers.get_content_type() != "application/json":
                            return self.respond(415, {"error": "需要 JSON 格式"})
                        data = json.loads(self.rfile.read(length))
                        if not isinstance(data, dict):
                            raise TypeError("需要 JSON 对象")
                    return self.respond(200, self.home.mijia_sync())
                if self.headers.get_content_type() != "application/json":
                    return self.respond(415, {"error": "需要 JSON 格式"})
                if path == "/api/mijia/monitor":
                    if not 0 < length <= 2048:
                        raise ValueError("请求体大小超出限制")
                    data = json.loads(self.rfile.read(length))
                    if not isinstance(data, dict) or "router_did" not in data:
                        raise ValueError("请提供 router_did 参数")
                    return self.respond(200, self.home.mijia_save_monitor(data.get("router_did")))
                if path == "/api/mijia/pin":
                    if not 0 < length <= 4096:
                        raise ValueError("请求体大小超出限制")
                    data = json.loads(self.rfile.read(length))
                    if not isinstance(data, dict):
                        raise TypeError("需要 JSON 对象")
                    device_id = data.get("id")
                    if not isinstance(device_id, str) or not device_id.strip():
                        raise ValueError("缺少有效设备 id")
                    kwargs = {}
                    if "pin" in data:
                        kwargs["pin"] = data["pin"]
                    if "anchor" in data:
                        kwargs["anchor"] = data["anchor"]
                    if not kwargs:
                        raise ValueError("请提供 pin 或 anchor 更新参数")
                    return self.respond(200, self.home.mijia_update_pin(device_id.strip(), **kwargs))
                if not 0 < length <= 65536:
                    raise ValueError("映射配置大小超出限制")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise TypeError("需要 JSON 对象")
                return self.respond(200, self.home.mijia_save_mappings(data.get("items")))
            except ControlError as exc:
                return self.respond(409, {"error": str(exc)})
            except (ValueError, TypeError, UnicodeDecodeError) as exc:
                return self.respond(400, {"error": str(exc) or "操作参数有误"})
        if self.headers.get_content_type() != "application/json":
            return self.respond(415, {"error": "需要 JSON 格式"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 2048:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise TypeError()
            if path == "/api/command":
                if not isinstance(data.get("id"), str) or not isinstance(data.get("action"), str):
                    raise ValueError()
                steps = [[data["id"], data["action"], data.get("value")]]
            elif path == "/api/scene":
                scene = next((s for s in SCENES if s["id"] == data.get("id")), None)
                if not scene:
                    raise ControlError("未知场景")
                steps = scene["steps"]
            else:
                return self.respond(404, {"error": "接口不存在"})
            return self.respond(200, {"receipts": self.home.run(steps)})
        except ControlError as exc:
            return self.respond(409, {"error": str(exc)})
        except (ValueError, TypeError, UnicodeDecodeError):
            return self.respond(400, {"error": "操作参数有误"})

    def log_message(self, fmt, *args):
        if len(args) > 1 and str(args[1]).startswith(("4", "5")):
            super().log_message(fmt, *args)


# Only the exact import map in the shipped HTML may execute inline.
IMPORT_MAP = re.search(
    r'<script type="importmap">(.*?)</script>',
    (WEB / "index.html").read_text(encoding="utf-8"),
    re.DOTALL,
)
IMPORT_HASH = base64.b64encode(hashlib.sha256(IMPORT_MAP[1].encode()).digest()).decode()


def https_origin(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
        or parsed.path not in ("", "/") or parsed.query or parsed.fragment
        or any(char.isspace() for char in value)
    ):
        raise ValueError("请填写 HTTPS 站点根地址")
    host = parsed.hostname
    if ":" in host:
        host = f"[{host}]"
    if parsed.port is not None and parsed.port != 443:
        host += f":{parsed.port}"
    return "https://" + host


class PanelServer(ThreadingHTTPServer):
    # One page can request the viewer, its modules and both floor maps together.
    request_queue_size = max(32, ThreadingHTTPServer.request_queue_size)


def lan_demo_origin(value):
    parsed = urlsplit(value)
    addr = ipaddress.IPv4Address(parsed.hostname or "")
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if (parsed.scheme != "http" or not any(addr in ipaddress.IPv4Network(n) for n in networks)
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment or parsed.port == 0):
        raise ValueError("请填写家庭局域网 IPv4 的 HTTP 站点根地址")
    port = f":{parsed.port}" if parsed.port not in (None, 80) else ""
    return f"http://{addr}{port}"


TAILSCALE_IPV4_NET = ipaddress.IPv4Network("100.64.0.0/10")
TAILSCALE_IPV6_NET = ipaddress.IPv6Network("fd7a:115c:a1e0::/48")
TAILSCALE_FQDN_RE = re.compile(
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\.ts\.net"
)


def tailscale_origin(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or parsed.port == 0
        or any(char.isspace() for char in value)
    ):
        raise ValueError("请填写 Tailscale 私网 IP（100.64.0.0/10、fd7a:115c:a1e0::/48）或 *.ts.net 根地址")
    host_raw = parsed.hostname.lower()
    try:
        addr = ipaddress.ip_address(host_raw)
    except ValueError:
        if not TAILSCALE_FQDN_RE.fullmatch(host_raw):
            raise ValueError("请填写 Tailscale 私网 IP（100.64.0.0/10、fd7a:115c:a1e0::/48）或 *.ts.net 根地址")
        host_fmt = host_raw
    else:
        if addr.version == 4:
            if addr not in TAILSCALE_IPV4_NET:
                raise ValueError("请填写 Tailscale 私网 IP（100.64.0.0/10、fd7a:115c:a1e0::/48）或 *.ts.net 根地址")
            host_fmt = str(addr)
        else:
            if addr not in TAILSCALE_IPV6_NET:
                raise ValueError("请填写 Tailscale 私网 IP（100.64.0.0/10、fd7a:115c:a1e0::/48）或 *.ts.net 根地址")
            host_fmt = f"[{addr.compressed}]"
    default_port = 80 if parsed.scheme == "http" else 443
    port = f":{parsed.port}" if parsed.port not in (None, default_port) else ""
    return f"{parsed.scheme}://{host_fmt}{port}"


def _expand_tailscale_origins(origins):
    canonical = []
    seen = set()
    allowed = {}
    for raw in origins or ():
        origin = tailscale_origin(raw)
        if origin not in seen:
            seen.add(origin)
            canonical.append(origin)
        parsed = urlsplit(origin)
        netloc = parsed.netloc.lower()
        existing = allowed.get(netloc)
        if existing is not None and existing != origin:
            raise ValueError("同一 Tailscale 主机端口不能同时启用 HTTP 和 HTTPS")
        allowed[netloc] = origin
        if parsed.hostname and parsed.hostname.endswith(".ts.net"):
            parts = parsed.hostname.split(".")
            if len(parts) >= 3:
                default_port = 80 if parsed.scheme == "http" else 443
                port = f":{parsed.port}" if parsed.port not in (None, default_port) else ""
                short_netloc = f"{parts[0]}{port}"
                short_origin = f"{parsed.scheme}://{short_netloc}"
                short_existing = allowed.get(short_netloc)
                if short_existing is not None and short_existing != short_origin:
                    raise ValueError("同一 Tailscale 主机端口不能同时启用 HTTP 和 HTTPS")
                allowed[short_netloc] = short_origin
    return tuple(canonical), allowed


def make_server(
    port,
    adapter,
    public_origin=None,
    *,
    lan_origin=None,
    tailscale_origins=(),
    auth=None,
    outdoor=None,
    nas=None,
    vehicle=None,
):
    if public_origin is not None:
        if adapter.mode != "demo" and auth is None:
            raise ValueError("公网入口用于实户模式时必须启用入户密码")
        public_origin = https_origin(public_origin)
    if lan_origin is not None:
        if not public_origin and auth is None:
            raise ValueError("局域网转发仅支持独立演示或已启用入户密码的实例")
        lan_origin = lan_demo_origin(lan_origin)
    canonical_ts, ts_map = _expand_tailscale_origins(tailscale_origins)
    if outdoor is None:
        directory = adapter.path.parent if isinstance(adapter, Demo) else ROOT / "local"
        outdoor = Outdoor(directory)
    if vehicle is None:
        if isinstance(adapter, Demo):
            v_db = adapter.path.parent / (adapter.path.stem + "-vehicle.sqlite3")
            tok_override = os.environ.get("JULONG_VEHICLE_TOKEN")
            if tok_override:
                v_token = Path(tok_override)
            elif public_origin is not None and auth is None:
                v_token = None
            else:
                v_token = adapter.path.parent / (adapter.path.stem + "-vehicle-token.json")
        else:
            db_override = os.environ.get("JULONG_VEHICLE_DB")
            tok_override = os.environ.get("JULONG_VEHICLE_TOKEN")
            v_db = Path(db_override) if db_override else ROOT / "local" / "vehicle.sqlite3"
            v_token = Path(tok_override) if tok_override else ROOT / "local" / "vehicle-token.json"
        vehicle = VehicleStore(v_db, mode=adapter.mode, token_path=v_token)
    handler = partial(
        Handler,
        home=Household(adapter, nas=nas, vehicle=vehicle),
        outdoor=outdoor,
        public_origin=public_origin,
        lan_origin=lan_origin,
        tailscale_origins=canonical_ts,
        tailscale_map=ts_map,
        auth=auth,
    )
    return PanelServer(("127.0.0.1", port), handler)


def live_mapping(setting, filename):
    override = os.environ.get(setting)
    path = Path(override) if override else ROOT / "local" / filename
    if override or path.exists():
        return json.loads(path.read_text(encoding="utf-8-sig"))
    return {}


def main():
    cli = argparse.ArgumentParser(description="聚龙湾 A1 家庭控制台")
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--open", action="store_true", help="在默认浏览器打开控制台")
    cli.add_argument(
        "--public-origin",
        "--public-demo-origin",
        dest="public_origin",
        metavar="HTTPS_ORIGIN",
        type=https_origin,
        help="允许经指定 HTTPS 公网入口访问（非演示模式须同时启用 --auth-file）",
    )
    cli.add_argument(
        "--lan-origin",
        metavar="HTTP_LAN_ORIGIN",
        type=lan_demo_origin,
        help="允许经指定家庭局域网 HTTP 入口访问",
    )
    cli.add_argument(
        "--tailscale-origin",
        action="append",
        default=[],
        metavar="TAILSCALE_ORIGIN",
        type=tailscale_origin,
        help="允许经 Tailscale 私网访问的站点根地址（可重复指定）",
    )
    cli.add_argument(
        "--auth-file",
        metavar="AUTH_JSON",
        help="启用入户密码认证并从指定 JSON 文件加载凭据",
    )
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="使用已配置的小米 / HA 家庭")
    mode.add_argument("--mijia", action="store_true", help="使用米家云端直连模式（需先扫码登录并配置 local/mijia.json）")
    args = cli.parse_args()
    lan_origin = args.lan_origin
    auth = None
    nas = None
    try:
        if args.auth_file:
            auth = PanelAuth.from_file(Path(args.auth_file))
        if args.live or args.mijia:
            syno_override = os.environ.get("JULONG_SYNOLOGY_CONFIG")
            syno_path = Path(syno_override) if syno_override else ROOT / "local" / "synology.json"
            if syno_override or syno_path.is_file():
                nas = SynologyNas.from_file(syno_path, sync_fetch=False)
                nas.start()
        if args.live:
            adapter = Assistant(
                os.environ.get("JULONG_HA_URL", ""),
                os.environ.get("JULONG_HA_TOKEN", ""),
                live_mapping("JULONG_HA_MAP", "entities.json"),
                live_mapping("JULONG_MONITOR_MAP", "monitor.json"),
            )
        elif args.mijia:
            auth_override = os.environ.get("JULONG_MIJIA_AUTH")
            auth_path = Path(auth_override) if auth_override else ROOT / "local" / "mijia-auth.json"
            map_override = os.environ.get("JULONG_MIJIA_MAP")
            map_path = Path(map_override) if map_override else ROOT / "local" / "mijia.json"
            adapter = MijiaDirect(
                auth_path,
                live_mapping("JULONG_MIJIA_MAP", "mijia.json"),
                map_path=map_path,
                catalog_path=ROOT / "local" / "mijia-catalog.json",
                monitor_path=ROOT / "local" / "mijia-monitor.json",
                spec_cache_dir=ROOT / "local" / "spec-cache-raw",
            )
        else:
            database = "public-demo.sqlite3" if args.public_origin else "demo.sqlite3"
            adapter = Demo(ROOT / "local" / database)
        lan_config = ROOT / "local" / "lan-demo-origin.txt"
        if args.public_origin and lan_origin is None and lan_config.is_file():
            lan_origin = lan_config.read_text(encoding="utf-8-sig").strip()
    except ImportError:
        print("未检测到 mijiaAPI，请使用 .venv\\Scripts\\python.exe server.py --mijia 启动。", file=sys.stderr)
        return 2
    except (ValueError, OSError, sqlite3.Error) as exc:
        if args.mijia:
            print(f"配置读取失败：{exc}", file=sys.stderr)
        else:
            print(str(exc) or "配置读取失败，请核对 README 和本地配置。", file=sys.stderr)
        return 2
    url = f"http://127.0.0.1:{args.port}"
    try:
        canonical_ts, _ = _expand_tailscale_origins(args.tailscale_origin)
        server = make_server(
            args.port,
            adapter,
            args.public_origin,
            lan_origin=lan_origin,
            tailscale_origins=canonical_ts,
            auth=auth,
            nas=nas,
        )
    except ValueError as exc:
        print(str(exc) or "局域网演示地址无效，请核对 local/lan-demo-origin.txt。", file=sys.stderr)
        return 2
    except OSError:
        try:
            with urlopen(url + "/api/info", timeout=1) as res:
                info = json.load(res)
            same_unauthed = (
                auth is not None
                and info.get("auth_required") is True
                and info.get("app") == "julong-a1"
            )
            same_authed = (
                info.get("project") == PROJECT_ID
                and info.get("mode") == adapter.mode
                and info.get("provider", info.get("mode")) == getattr(adapter, "provider", adapter.mode)
                and info.get("public_origin") == args.public_origin
                and info.get("tailscale_origins", []) == list(canonical_ts)
            )
            if args.open and (same_unauthed or same_authed):
                webbrowser.open(url)
                return 0
        except (OSError, ValueError):
            pass
        print("端口已被占用，可用 --port 指定另一端口。", file=sys.stderr)
        return 1
    mode_label = getattr(adapter, "provider", adapter.mode)
    print(f"聚龙湾 A1  v{VERSION}  {url}  [{mode_label}]  Ctrl+C 停止", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
