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

from home import SCENES, Assistant, ControlError, Demo, Household
from outdoor import Outdoor

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
PROJECT_ID = hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
VERSION = "0.2.0"
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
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

    def __init__(self, *args, home, outdoor, public_origin, lan_origin, **kwargs):
        self.home = home
        self.outdoor = outdoor
        self.public_origin = public_origin
        self.lan_origin = lan_origin
        super().__init__(*args, **kwargs)

    def respond(self, status, data, media="application/json; charset=utf-8"):
        payload = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        if len(payload) >= 1024 and media.startswith(("text/", "image/svg+xml")):
            self.send_header("Vary", "Accept-Encoding")
            if accepts_gzip(self.headers.get("Accept-Encoding", "")):
                payload = gzip.compress(payload, compresslevel=4, mtime=0)
                self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header(
            "Cache-Control", "no-store" if media.startswith("application/json") else "no-cache"
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'sha256-"
            + IMPORT_HASH
            + "'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def request_origin(self):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        if host in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return "http://" + host
        if self.public_origin and "https://" + host == self.public_origin:
            return self.public_origin
        if self.lan_origin and "http://" + host == self.lan_origin:
            return self.lan_origin
        return None

    def do_GET(self):
        if self.request_origin() is None:
            return self.respond(403, {"error": "访问地址未获允许"})
        path = unquote(urlsplit(self.path).path)
        if path == "/api/info":
            return self.respond(
                200,
                {
                    "app": "julong-a1",
                    "project": PROJECT_ID,
                    "version": VERSION,
                    "mode": self.home.adapter.mode,
                    "public_origin": self.public_origin,
                },
            )
        if path == "/api/home":
            return self.respond(200, self.home.snapshot())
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
        if file == WEB / "index.html":
            payload = payload.replace(b"{{APP_VERSION}}", VERSION.encode("ascii"))
        return self.respond(200, payload, MIME[file.suffix])

    def do_POST(self):
        expected = self.request_origin()
        origin = self.headers.get("Origin")
        # A TCP forward preserves Host but connects from loopback. A shared listener
        # therefore requires a matching Origin for writes, including loopback aliases.
        local_client = self.lan_origin is None and expected is not None and expected != self.public_origin
        if (
            expected is None
            or (origin != expected and not (local_client and origin is None))
            or self.headers.get("X-Home-Panel") != "1"
        ):
            return self.respond(403, {"error": "请从当前家庭面板执行操作"})
        if self.headers.get_content_type() != "application/json":
            return self.respond(415, {"error": "需要 JSON 格式"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 2048:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise TypeError()
            if self.path == "/api/command":
                if not isinstance(data.get("id"), str) or not isinstance(data.get("action"), str):
                    raise ValueError()
                steps = [[data["id"], data["action"], data.get("value")]]
            elif self.path == "/api/scene":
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


def make_server(port, adapter, public_origin=None, *, lan_origin=None, outdoor=None):
    if public_origin is not None:
        if adapter.mode != "demo":
            raise ValueError("公网入口仅支持演示家庭")
        public_origin = https_origin(public_origin)
    if lan_origin is not None:
        if not public_origin:
            raise ValueError("局域网转发仅支持独立演示家庭")
        lan_origin = lan_demo_origin(lan_origin)
    if outdoor is None:
        directory = adapter.path.parent if isinstance(adapter, Demo) else ROOT / "local"
        outdoor = Outdoor(directory)
    handler = partial(Handler, home=Household(adapter), outdoor=outdoor, public_origin=public_origin, lan_origin=lan_origin)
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
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="使用已配置的小米 / HA 家庭")
    mode.add_argument("--public-demo-origin", metavar="HTTPS_ORIGIN", type=https_origin,
                      help="通过指定 HTTPS 入口发布独立演示家庭")
    args = cli.parse_args()
    lan_origin = None
    try:
        if args.live:
            adapter = Assistant(
                os.environ.get("JULONG_HA_URL", ""),
                os.environ.get("JULONG_HA_TOKEN", ""),
                live_mapping("JULONG_HA_MAP", "entities.json"),
                live_mapping("JULONG_MONITOR_MAP", "monitor.json"),
            )
        else:
            database = "public-demo.sqlite3" if args.public_demo_origin else "demo.sqlite3"
            adapter = Demo(ROOT / "local" / database)
            lan_config = ROOT / "local" / "lan-demo-origin.txt"
            if args.public_demo_origin and lan_config.is_file():
                lan_origin = lan_config.read_text(encoding="utf-8-sig").strip()
    except (ValueError, OSError, sqlite3.Error):
        print("配置读取失败，请核对 README 和本地配置。", file=sys.stderr)
        return 2
    url = f"http://127.0.0.1:{args.port}"
    try:
        server = make_server(args.port, adapter, args.public_demo_origin, lan_origin=lan_origin)
    except ValueError:
        print("局域网演示地址无效，请核对 local/lan-demo-origin.txt。", file=sys.stderr)
        return 2
    except OSError:
        try:
            with urlopen(url + "/api/info", timeout=1) as res:
                info = json.load(res)
            if (args.open and info.get("project") == PROJECT_ID and info.get("mode") == adapter.mode
                    and info.get("public_origin") == args.public_demo_origin):
                webbrowser.open(url)
                return 0
        except (OSError, ValueError):
            pass
        print("端口已被占用，可用 --port 指定另一端口。", file=sys.stderr)
        return 1
    print(f"聚龙湾 A1  v{VERSION}  {url}  [{adapter.mode}]  Ctrl+C 停止", flush=True)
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
