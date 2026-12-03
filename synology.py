"""Read-only Synology DSM storage and health collector for household monitoring."""

from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from threading import Lock, Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from home import NoRedirect

DEFAULT_HOST = "群晖"
DEFAULT_POLL_INTERVAL = 60
RETRY_AFTER_ERROR = 30
STALE_VOLUME_MAX_AGE = 180
SESSION_ERROR_CODES = {105, 106, 107, 119}
USB_SHARE_PATTERN = re.compile(r"^(?:usbshare|satashare)\d*$", re.IGNORECASE)


def _positive_number(raw):
    try:
        val = float(raw) if not isinstance(raw, bool) else -1
    except (TypeError, ValueError, OverflowError):
        return None
    return val if math.isfinite(val) and val >= 0 else None


def load_synology_config(raw_or_path):
    if isinstance(raw_or_path, (str, Path)):
        raw = json.loads(Path(raw_or_path).read_text(encoding="utf-8-sig"))
    else:
        raw = raw_or_path
    if not isinstance(raw, dict):
        raise ValueError("群晖 NAS 配置必须为 JSON 对象")

    url = raw.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ValueError("群晖 NAS 配置缺少 url")
    parsed = urlsplit(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("群晖 NAS 的 url 须为 http/https 且不能内嵌账号密码")

    username = raw.get("username")
    password = raw.get("password")
    if not isinstance(username, str) or not username.strip() or not isinstance(password, str) or not password:
        raise ValueError("群晖 NAS 配置缺少有效的 username 或 password")

    host = raw.get("host", DEFAULT_HOST)
    if not isinstance(host, str) or not host.strip():
        raise ValueError("群晖 NAS 的 host 须为非空字符串")

    include_usb = raw.get("include_usb", True)
    if not isinstance(include_usb, bool):
        raise ValueError("群晖 NAS 的 include_usb 必须为布尔值")

    poll_interval = raw.get("poll_interval", DEFAULT_POLL_INTERVAL)
    if isinstance(poll_interval, bool) or not isinstance(poll_interval, (int, float)) or not math.isfinite(poll_interval) or poll_interval < 0:
        raise ValueError("群晖 NAS 的 poll_interval 必须为非负数字")
    if poll_interval > 0:
        poll_interval = max(5.0, float(poll_interval))

    return {
        "url": url.strip().rstrip("/"),
        "username": username.strip(),
        "password": password,
        "host": host.strip(),
        "include_usb": include_usb,
        "poll_interval": float(poll_interval),
    }


def _volume_label(vol_id, display_name, description):
    if isinstance(display_name, str) and display_name.strip():
        return display_name.strip()
    m = re.fullmatch(r"volume_(\d+)", str(vol_id or ""))
    if m:
        return f"存储空间{m.group(1)}"
    if isinstance(description, str) and description.strip():
        return description.strip()
    return str(vol_id or "存储空间")


class SynologyNas:
    """Thread-safe read-only collector for Synology DSM volumes and USB shares."""

    def __init__(
        self,
        config,
        *,
        sync_fetch=False,
        timeout=4.0,
        clock_fn=time.time,
        opener=None,
    ):
        self.config = load_synology_config(config)
        self.sync_fetch = bool(sync_fetch)
        self.timeout = float(timeout)
        self._clock = clock_fn
        self._opener = opener if opener is not None else build_opener(ProxyHandler({}), NoRedirect())
        self._lock = Lock()
        self._api_info = None
        self._sid = None
        self._volumes = []
        self._meta = {"host": self.config["host"], "connected": False}
        self._last_attempt = 0.0
        self._last_success = 0.0
        self._last_error = ""
        self._refreshing = False

    @classmethod
    def from_file(cls, path, **kwargs):
        return cls(load_synology_config(path), **kwargs)

    def start(self):
        if self._refreshing:
            return
        thread = Thread(target=self.fetch_now, name="synology-poll", daemon=True)
        with self._lock:
            if self._refreshing:
                return
            self._refreshing = True
        thread.start()

    def _request_json(self, cgi_path, params):
        query = urlencode(params)
        req = Request(f"{self.config['url']}/webapi/{cgi_path}?{query}")
        try:
            with self._opener.open(req, timeout=self.timeout) as res:
                return json.load(res)
        except HTTPError as exc:
            exc.close()
            raise RuntimeError("无法连接群晖 NAS") from exc
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            raise RuntimeError("无法连接群晖 NAS") from exc

    def _ensure_api_info(self):
        if self._api_info is not None:
            return self._api_info
        resp = self._request_json(
            "query.cgi",
            {
                "api": "SYNO.API.Info",
                "version": 1,
                "method": "query",
                "query": "SYNO.API.Auth,SYNO.DSM.Info,SYNO.Storage.CGI.Storage,SYNO.FileStation.List",
            },
        )
        data = resp.get("data") if isinstance(resp, dict) and resp.get("success") else None
        if not isinstance(data, dict) or "SYNO.API.Auth" not in data:
            raise RuntimeError("群晖 DSM 接口索引读取失败")
        self._api_info = data
        return data

    def _login(self, force=False):
        if self._sid and not force:
            return self._sid
        info = self._ensure_api_info()["SYNO.API.Auth"]
        ver = min(3, int(info.get("maxVersion", 1)))
        resp = self._request_json(
            info["path"],
            {
                "api": "SYNO.API.Auth",
                "version": ver,
                "method": "login",
                "account": self.config["username"],
                "passwd": self.config["password"],
                "session": "JulongMonitor",
                "format": "sid",
            },
        )
        sid = (resp.get("data") or {}).get("sid") if isinstance(resp, dict) and resp.get("success") else None
        if not sid:
            code = (resp.get("error") or {}).get("code") if isinstance(resp, dict) else None
            raise RuntimeError(f"群晖登录失败（错误码 {code}）" if code else "群晖登录失败")
        self._sid = sid
        return sid

    def _call_authed(self, api_name, method, extra=None, *, max_ver=2):
        meta = self._ensure_api_info().get(api_name)
        if not meta:
            return None
        ver = min(max_ver, int(meta.get("maxVersion", 1)))
        for attempt in range(2):
            sid = self._login(force=attempt > 0)
            params = {"api": api_name, "version": ver, "method": method, "_sid": sid}
            if extra:
                params.update(extra)
            resp = self._request_json(meta["path"], params)
            if isinstance(resp, dict) and resp.get("success"):
                return resp.get("data") or {}
            code = (resp.get("error") or {}).get("code") if isinstance(resp, dict) else None
            if attempt == 0 and code in SESSION_ERROR_CODES:
                self._sid = None
                continue
            raise RuntimeError(f"群晖接口 {api_name} 调用失败（错误码 {code}）" if code else f"群晖接口 {api_name} 调用失败")
        return None

    def _poll_once(self):
        now = int(self._clock())
        volumes = []
        meta = {"host": self.config["host"], "connected": True}

        dsm = self._call_authed("SYNO.DSM.Info", "getinfo", max_ver=2)
        if isinstance(dsm, dict):
            if isinstance(dsm.get("model"), str) and dsm["model"].strip():
                meta["model"] = dsm["model"].strip()
            temp = dsm.get("temperature")
            if isinstance(temp, (int, float)) and not isinstance(temp, bool) and math.isfinite(temp):
                meta["temperature"] = int(temp) if float(temp).is_integer() else round(float(temp), 1)
            if isinstance(dsm.get("version_string"), str) and dsm["version_string"].strip():
                meta["version"] = dsm["version_string"].strip()

        storage = self._call_authed("SYNO.Storage.CGI.Storage", "load_info", max_ver=1)
        if isinstance(storage, dict):
            for vol in storage.get("volumes") or []:
                if not isinstance(vol, dict):
                    continue
                size = vol.get("size") or {}
                total = _positive_number(size.get("total"))
                used = _positive_number(size.get("used"))
                if total is None or total <= 0 or used is None:
                    continue
                used = min(used, total)
                percent = round(used * 100.0 / total, 1)
                volumes.append(
                    {
                        "host": self.config["host"],
                        "volume": _volume_label(vol.get("id"), vol.get("display_name"), vol.get("description")),
                        "percent": percent,
                        "used_bytes": int(used),
                        "total_bytes": int(total),
                        "time": now,
                    }
                )

        if self.config["include_usb"]:
            shares_data = self._call_authed(
                "SYNO.FileStation.List",
                "list_share",
                {"additional": '["volume_status"]'},
                max_ver=2,
            )
            if isinstance(shares_data, dict):
                seen_usb = {v["volume"] for v in volumes}
                for share in shares_data.get("shares") or []:
                    if not isinstance(share, dict):
                        continue
                    name = str(share.get("name") or "").strip()
                    if not USB_SHARE_PATTERN.match(name) or name in seen_usb:
                        continue
                    vs = (share.get("additional") or {}).get("volume_status") or {}
                    total = _positive_number(vs.get("totalspace"))
                    free = _positive_number(vs.get("freespace"))
                    if total is None or total <= 0 or free is None:
                        continue
                    used = max(0.0, total - min(free, total))
                    percent = round(used * 100.0 / total, 1)
                    seen_usb.add(name)
                    volumes.append(
                        {
                            "host": self.config["host"],
                            "volume": name,
                            "percent": percent,
                            "used_bytes": int(used),
                            "total_bytes": int(total),
                            "time": now,
                        }
                    )

        return volumes, meta

    def fetch_now(self):
        started = float(self._clock())
        try:
            volumes, meta = self._poll_once()
            finished = float(self._clock())
            with self._lock:
                self._volumes = volumes
                self._meta = meta
                self._last_attempt = finished
                self._last_success = finished
                self._last_error = ""
                self._refreshing = False
        except Exception as exc:
            finished = float(self._clock())
            with self._lock:
                self._last_attempt = started if started > 0 else finished
                self._last_error = str(exc) or "群晖 NAS 读取失败"
                self._meta = {**self._meta, "host": self.config["host"], "connected": False}
                self._refreshing = False

    def snapshot(self, now=None):
        current = float(self._clock() if now is None else now)
        need_sync_fetch = False
        spawn_thread = False

        with self._lock:
            connected = bool(self._last_success and not self._last_error)
            interval = self.config["poll_interval"] if connected else min(RETRY_AFTER_ERROR, max(5.0, self.config["poll_interval"]))
            due = (self._last_attempt == 0.0) or (self.config["poll_interval"] == 0.0) or (current - self._last_attempt >= interval)
            if due and not self._refreshing:
                if self.sync_fetch:
                    need_sync_fetch = True
                else:
                    self._refreshing = True
                    self._last_attempt = current
                    spawn_thread = True

        if need_sync_fetch:
            self.fetch_now()
        elif spawn_thread:
            Thread(target=self.fetch_now, name="synology-poll", daemon=True).start()

        with self._lock:
            fresh = bool(self._last_success and (current - self._last_success <= STALE_VOLUME_MAX_AGE))
            if fresh:
                vols = [dict(v) for v in self._volumes]
            else:
                vols = [
                    {"host": v["host"], "volume": v["volume"], "percent": None, "time": None}
                    for v in self._volumes
                ]
            return {
                "volumes": vols,
                "meta": dict(self._meta),
                "connected": bool(self._last_success and not self._last_error),
                "error": self._last_error,
            }
