"""Device catalogue, demo household and Home Assistant adapter for the A1 plan."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from monitor import Monitor, bindings as monitor_bindings


class ControlError(Exception):
    """A diagnostic suitable for display in the local panel."""


class NoResponse(ControlError):
    """The server might have accepted a write before the connection failed."""


def device(key, room, kind, name, on=None, value=None, unit=""):
    return {
        "id": key,
        "room": room,
        "kind": kind,
        "name": name,
        "on": on,
        "value": value,
        "unit": unit,
    }


CATALOG = [
    device("living_light", "living", "light", "客厅主灯", True, 75, "%"),
    device("living_curtain", "living", "cover", "客厅窗帘", True, 65, "%"),
    device("living_ac", "living", "climate", "客厅空调", True, 25, "°C"),
    device("dining_light", "dining", "light", "餐厅吊灯", True, 80, "%"),
    device("entry_light", "entry", "light", "玄关灯", False, 60, "%"),
    device("kitchen_light", "kitchen", "light", "厨房灯", False, 100, "%"),
    device("bath_light", "bath", "light", "镜前灯", False, 80, "%"),
    device("study_light", "study", "light", "书房台灯", True, 68, "%"),
    device("study_plug", "study", "switch", "书桌插座", False),
    device("master_light", "master", "light", "主卧吸顶灯", False, 55, "%"),
    device("master_curtain", "master", "cover", "主卧窗帘", True, 80, "%"),
    device("master_ac", "master", "climate", "主卧空调", False, 25, "°C"),
    device("bedroom_light", "bedroom", "light", "次卧吸顶灯", False, 70, "%"),
    device("balcony_light", "balcony", "light", "阳台灯", False, 100, "%"),
    device("balcony_temp", "balcony", "sensor", "温度传感器", None, 23.6, "°C"),
    device("balcony_humidity", "balcony", "sensor", "湿度传感器", None, 48, "%"),
]
SLOTS = {d["id"]: d for d in CATALOG}

SCENES = [
    {
        "id": "arrive",
        "name": "回家",
        "icon": "home",
        "note": "点亮玄关，打开客厅窗帘",
        "steps": [
            ["entry_light", "on", None],
            ["living_light", "level", 80],
            ["living_curtain", "level", 85],
        ],
    },
    {
        "id": "leave",
        "name": "离家",
        "icon": "out",
        "note": "关闭公共区灯光与空调",
        "steps": [
            ["entry_light", "off", None],
            ["living_light", "off", None],
            ["dining_light", "off", None],
            ["living_ac", "off", None],
            ["study_plug", "off", None],
        ],
    },
    {
        "id": "cinema",
        "name": "观影",
        "icon": "film",
        "note": "调暗主灯，合上窗帘",
        "steps": [["living_light", "level", 15], ["living_curtain", "level", 0]],
    },
    {
        "id": "night",
        "name": "晚安",
        "icon": "moon",
        "note": "收起客厅灯光，主卧留灯",
        "steps": [
            ["living_light", "off", None],
            ["master_curtain", "level", 0],
            ["master_light", "level", 12],
        ],
    },
]


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def unavailable(slot, bound):
    return {
        **slot,
        "bound": bound,
        "online": False,
        "on": None,
        "value": None,
        "cap": [],
        "state": "offline" if bound else "unbound",
        "unit": "",
    }


def validate(d, action, value):
    if not d["bound"]:
        raise ControlError("设备尚未绑定")
    if not d["online"]:
        raise ControlError("设备离线或状态未知")
    if action not in d["cap"]:
        raise ControlError("设备不支持此操作")
    if action == "level":
        if not number(value) or not d["min"] <= value <= d["max"]:
            raise ControlError("设定值超出设备范围")
        ticks = (value - d["min"]) / d["step"]
        if abs(ticks - round(ticks)) > 0.00001:
            raise ControlError("设定值与设备步长不符")
        if d["kind"] == "climate" and not d["on"]:
            raise ControlError("请先开启空调")
        if d["kind"] == "humidifier" and not d["on"]:
            raise ControlError("请先开启加湿器")
    elif action == "mode":
        if isinstance(value, bool) or not isinstance(value, int) or not any(
            opt["value"] == value for opt in (d.get("modes") or [])
        ):
            raise ControlError("设备不支持该档位或模式")
        if not d["on"]:
            raise ControlError("请先开启设备")
    elif action == "set_prop":
        if not isinstance(value, dict) or not isinstance(value.get("prop"), str):
            raise ControlError("缺少设置项标识")
        prop_id = value["prop"]
        ctrl = next((c for c in (d.get("controls") or []) if c.get("id") == prop_id), None)
        if not ctrl:
            raise ControlError(f"设备不支持设置项: {prop_id}")
        if ctrl.get("requiresOn") and not d.get("on"):
            raise ControlError("请先开启设备")
        target = value.get("value")
        ctype = ctrl.get("type")
        if ctype == "bool":
            if not isinstance(target, bool):
                raise ControlError("该设置项需要布尔开关值")
        elif ctype == "range":
            cmin, cmax, cstep = ctrl["min"], ctrl["max"], ctrl["step"]
            if not number(target) or not cmin <= target <= cmax:
                raise ControlError("设定值超出设备范围")
            ticks = (target - cmin) / cstep
            if abs(ticks - round(ticks)) > 0.00001:
                raise ControlError("设定值与设备步长不符")
        elif ctype == "enum":
            if isinstance(target, bool) or not any(
                opt.get("value") == target for opt in (ctrl.get("options") or [])
            ):
                raise ControlError("设备不支持该选项")
        else:
            raise ControlError("不支持的设置项类型")


class Demo:
    mode = "demo"
    provider = "demo"

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS device_state (id TEXT PRIMARY KEY, power INTEGER, level REAL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO device_state VALUES (?,?,?)",
                [(d["id"], d["on"], d["value"]) for d in CATALOG],
            )

    def states(self):
        try:
            with closing(sqlite3.connect(self.path)) as db:
                saved = {
                    key: (power, level)
                    for key, power, level in db.execute("SELECT id,power,level FROM device_state")
                }
        except sqlite3.Error as exc:
            raise ControlError("无法读取本机演示状态") from exc
        devices = {}
        for slot in CATALOG:
            d = {**slot, "online": True, "bound": True, "state": "available"}
            kind = d["kind"]
            d["cap"] = {
                "light": ["on", "off", "level"],
                "cover": ["open", "close", "level"],
                "climate": ["on", "off", "level"],
                "switch": ["on", "off"],
                "sensor": [],
            }[kind]
            d["min"], d["max"], d["step"] = (
                (16, 30, 1) if kind == "climate" else (int(kind == "light"), 100, 1)
            )
            power, level = saved.get(d["id"], (d["on"], d["value"]))
            d["on"] = None if power is None else bool(power)
            d["value"] = int(level) if isinstance(level, float) and level.is_integer() else level
            devices[d["id"]] = d
        return devices

    def execute(self, d, action, value):
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                if action in ("on", "off"):
                    db.execute(
                        "UPDATE device_state SET power=? WHERE id=?", (action == "on", d["id"])
                    )
                else:
                    level = {"open": 100, "close": 0}.get(action, value)
                    db.execute(
                        "UPDATE device_state SET power=?,level=? WHERE id=?",
                        (level > 0, level, d["id"]),
                    )
        except sqlite3.Error as exc:
            raise ControlError("演示状态保存失败，请检查本地目录") from exc
        return "confirmed", "已保存"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize(slot, entity):
    d = unavailable(slot, True)
    if not entity or entity.get("state") in (None, "unknown", "unavailable"):
        return d
    state, attrs = entity["state"], entity.get("attributes") or {}
    kind = slot["kind"]
    d.update(online=True, state=state, min=0, max=100, step=1)
    features = attrs.get("supported_features") or 0
    if not isinstance(features, int):
        features = 0
    if kind == "light":
        d.update(on=state == "on", cap=["on", "off"], min=1)
        modes = set(attrs.get("supported_color_modes") or [])
        if modes - {"onoff", "unknown"} or (not modes and features & 1):
            d["cap"].append("level")
            raw = attrs.get("brightness")
            d.update(value=round(raw * 100 / 255) if number(raw) else None, unit="%")
    elif kind == "cover":
        d["cap"] = [act for bit, act in [(1, "open"), (2, "close"), (4, "level")] if features & bit]
        pos = attrs.get("current_position")
        d.update(
            value=pos if number(pos) and 0 <= pos <= 100 else None, on=state != "closed", unit="%"
        )
    elif kind == "climate":
        modes = attrs.get("hvac_modes") or []
        preferred = next(
            (m for m in ["cool", "heat_cool", "auto", "heat", "fan_only", "dry"] if m in modes),
            None,
        )
        d.update(
            on=state != "off",
            startMode=preferred,
            cap=(["on"] if preferred else []) + (["off"] if "off" in modes else []),
        )
        low, high, step = [attrs.get(k) for k in ("min_temp", "max_temp", "target_temp_step")]
        if features & 1 and number(low) and number(high) and low < high:
            d["cap"].append("level")
            d.update(min=low, max=high, step=step if number(step) and step > 0 else 1)
        d.update(
            value=attrs.get("temperature") if number(attrs.get("temperature")) else None,
            unit=attrs.get("temperature_unit") or "",
        )
    elif kind == "switch":
        d.update(on=state == "on", cap=["on", "off"])
    elif kind == "sensor":
        d.update(value=state, unit=attrs.get("unit_of_measurement") or "")
    return d


class Assistant:
    mode = "live"
    provider = "ha"

    def __init__(self, url, token, mapping, monitor_config=None):
        self.monitor_config = monitor_bindings({} if monitor_config is None else monitor_config)
        self.monitor_ids = {v for k, v in self.monitor_config.items() if k != "volumes"}
        self.monitor_ids.update(v["entity"] for v in self.monitor_config.get("volumes", []))
        self.monitor_rows = {}
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or not token
        ):
            raise ValueError("请设置有效的 Home Assistant 地址和服务端令牌")
        if not isinstance(mapping, dict) or not (mapping or self.monitor_ids):
            raise ValueError("请至少绑定一个设备或监测实体")
        for key, entity in mapping.items():
            if (
                key not in SLOTS
                or not isinstance(entity, str)
                or not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity)
                or entity.split(".")[0] != SLOTS[key]["kind"]
            ):
                raise ValueError("实体映射中的槽位或实体类型有误")
        if len(set(mapping.values())) != len(mapping):
            raise ValueError("同一实体不能重复绑定")
        self.url, self.token, self.mapping = url.rstrip("/"), token, dict(mapping)
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.temperature_unit = ""

    def api(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(
            self.url + "/api/" + path,
            data=data,
            headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"},
        )
        try:
            with self.opener.open(req, timeout=4) as res:
                return json.load(res)
        except HTTPError as exc:
            message = {401: "HA 令牌无效", 403: "HA 拒绝访问", 404: "HA 实体或服务不存在"}.get(
                exc.code, f"HA 请求失败（HTTP {exc.code}）"
            )
            exc.close()
            raise ControlError(message) from exc
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            raise NoResponse("无法取得 HA 回应，请检查连接") from exc

    def states(self):
        rows = self.api("states")
        if not isinstance(rows, list):
            raise ControlError("HA 返回的设备状态格式有误")
        index = {x["entity_id"]: x for x in rows if isinstance(x, dict) and isinstance(x.get("entity_id"), str)}
        self.monitor_rows = {key: index[key] for key in self.monitor_ids if key in index}
        if not self.temperature_unit and any(SLOTS[k]["kind"] == "climate" for k in self.mapping):
            try:
                self.temperature_unit = (
                    self.api("config").get("unit_system", {}).get("temperature", "")
                )
            except ControlError:
                pass
        result = {}
        for key, slot in SLOTS.items():
            d = (
                normalize(slot, index.get(self.mapping[key]))
                if key in self.mapping
                else unavailable(slot, False)
            )
            if slot["kind"] == "climate" and d["online"] and not d["unit"]:
                d["unit"] = self.temperature_unit
            result[key] = d
        return result

    def execute(self, d, action, value):
        key, kind = d["id"], d["kind"]
        body = {"entity_id": self.mapping[key]}
        if kind == "climate" and action in ("on", "off"):
            service = "set_hvac_mode"
            body["hvac_mode"] = d["startMode"] if action == "on" else "off"
        elif action in ("on", "off"):
            service = "turn_" + action
        elif action in ("open", "close"):
            service = action + "_cover"
        else:
            service, field = {
                "light": ("turn_on", "brightness_pct"),
                "cover": ("set_cover_position", "position"),
                "climate": ("set_temperature", "temperature"),
            }[kind]
            body[field] = value
        try:
            self.api("services/" + kind + "/" + service, body)
        except NoResponse:
            return "pending", "未取得调用回执，请同步核对"
        for attempt in range(3):
            if attempt:
                time.sleep(0.25)
            try:
                actual = normalize(SLOTS[key], self.api("states/" + self.mapping[key]))
            except ControlError:
                break
            if not actual["online"]:
                break
            if (
                action in ("on", "off")
                and actual["on"] == (action == "on")
                and (kind != "climate" or actual["state"] == body["hvac_mode"])
            ):
                return "confirmed", "已回读"
            if (
                action in ("open", "close")
                and actual["state"] == {"open": "open", "close": "closed"}[action]
                and (actual["value"] is None or actual["value"] == (100 if action == "open" else 0))
            ):
                return "confirmed", "已回读"
            tolerance = 1 if kind == "light" else 0.001
            if (
                action == "level"
                and number(actual["value"])
                and abs(actual["value"] - value) <= tolerance
                and (kind != "light" or actual["on"])
            ):
                return "confirmed", "已回读"
        return "pending", "已发送，等待设备反馈"


class Household:
    def __init__(self, adapter, nas=None, vehicle=None):
        self.adapter = adapter
        self.nas = nas
        self.vehicle = vehicle
        self.lock = Lock()
        self.monitor = Monitor(adapter.mode, getattr(adapter, "monitor_config", {}))

    def snapshot(self):
        with self.lock:
            try:
                states = self.adapter.states()
                error = ""
            except ControlError as exc:
                if hasattr(self.adapter, "fallback_states"):
                    states = self.adapter.fallback_states()
                else:
                    bound = set(self.adapter.mapping) if self.adapter.mode == "live" else set(SLOTS)
                    states = {k: unavailable(d, k in bound) for k, d in SLOTS.items()}
                error = str(exc)
            now = time.time()
            if getattr(self.adapter, "provider", "") == "mijia" and self.adapter.monitor_config != self.monitor.config:
                self.monitor.reconfigure(self.adapter.monitor_config)
            nas_snap = self.nas.snapshot() if (self.adapter.mode == "live" and self.nas is not None) else None
            extra_vols = nas_snap.get("volumes") if isinstance(nas_snap, dict) else None
            monitor_snap = self.monitor.snapshot(getattr(self.adapter, "monitor_rows", {}), error, now, extra_volumes=extra_vols)
            if isinstance(nas_snap, dict) and nas_snap.get("meta"):
                monitor_snap["nas"] = dict(nas_snap["meta"])
            router = getattr(self.adapter, "monitor_router", None)
            if router is not None:
                monitor_snap["router"] = dict(router)
            snap = {
                "mode": self.adapter.mode,
                "provider": getattr(self.adapter, "provider", self.adapter.mode),
                "connected": not error,
                "error": error,
                "devices": list(states.values()),
                "scenes": SCENES,
                "synced": now,
                "monitor": monitor_snap,
            }
            if self.vehicle is not None:
                snap["vehicle"] = self.vehicle.summary()
            return snap

    def run(self, steps):
        with self.lock:
            try:
                states = self.adapter.states()
            except ControlError as exc:
                self.monitor.log("CTRL", "warn", "动作预检中断 · " + str(exc))
                raise
            # Validate every target before the first physical side effect.
            for key, action, value in steps:
                if key not in states:
                    raise ControlError("未知设备")
                try:
                    validate(states[key], action, value)
                except ControlError as exc:
                    self.monitor.log("CTRL", "warn", states[key]["name"] + " · " + str(exc))
                    raise ControlError(states[key]["name"] + " · " + str(exc)) from exc
            receipts = []
            halted = False
            for key, action, value in steps:
                status, message = "skipped", "未执行"
                if not halted:
                    try:
                        status, message = self.adapter.execute(states[key], action, value)
                    except ControlError as exc:
                        status, message = "failed", str(exc)
                    halted = status != "confirmed"
                receipts.append({"id": key, "status": status, "message": message})
                verb = {
                    "on": "开启",
                    "off": "关闭",
                    "open": "打开",
                    "close": "合拢",
                    "level": "调节",
                    "mode": "切换档位",
                    "indicator_on": "开启指示灯",
                    "indicator_off": "关闭指示灯",
                    "alarm_on": "开启提示音",
                    "alarm_off": "关闭提示音",
                }.get(action, action)
                if action == "level":
                    verb += f" {value:g}" + states[key].get("unit", "")
                elif action == "mode":
                    label = next(
                        (opt["label"] for opt in (states[key].get("modes") or []) if opt["value"] == value),
                        str(value),
                    )
                    verb += f" {label}"
                elif action == "set_prop" and isinstance(value, dict):
                    prop_id = value.get("prop")
                    ctrl = next(
                        (c for c in (states[key].get("controls") or []) if c.get("id") == prop_id),
                        None,
                    )
                    cname = ctrl["label"] if ctrl else str(prop_id or "设置")
                    target = value.get("value")
                    if ctrl and ctrl.get("type") == "bool":
                        verb = f"{cname} {'开启' if target else '关闭'}"
                    elif ctrl and ctrl.get("type") == "enum":
                        label = next(
                            (opt["label"] for opt in (ctrl.get("options") or []) if opt.get("value") == target),
                            str(target),
                        )
                        verb = f"{cname} 设为 {label}"
                    elif ctrl and ctrl.get("type") == "range":
                        unit = ctrl.get("unit") or ""
                        val_text = f"{target:g}" if isinstance(target, (int, float)) else str(target)
                        verb = f"{cname} 设为 {val_text}{unit}"
                    else:
                        verb = f"{cname} 设为 {target}"
                level = "ok" if status == "confirmed" else "info" if status == "skipped" else "warn"
                self.monitor.log("CTRL", level, f"{states[key]['name']} · {verb} · {message}")
            return receipts

    def _require_mijia(self):
        if getattr(self.adapter, "provider", "") != "mijia":
            raise ControlError("当前未启用米家直连模式")
        return self.adapter

    def mijia_settings(self):
        with self.lock:
            return self._require_mijia().get_settings()

    def mijia_sync(self):
        with self.lock:
            result = self._require_mijia().sync_catalog()
            total = len({item["did"] for item in result.get("items", [])})
            self.monitor.log("SYS", "info", f"已同步米家设备目录 · 共 {total} 台")
            return result

    def mijia_save_mappings(self, items):
        with self.lock:
            result = self._require_mijia().save_mappings(items)
            self.monitor.log("SYS", "info", f"已更新米家设备映射 · 共 {result['count']} 项")
            return result

    def mijia_update_pin(self, device_id, **kwargs):
        with self.lock:
            result = self._require_mijia().update_device_pin(device_id, **kwargs)
            self.monitor.log("SYS", "info", f"已更新设备沙盘标签 · {device_id}")
            return result

    def mijia_monitor_settings(self):
        with self.lock:
            return self._require_mijia().get_monitor_settings()

    def mijia_save_monitor(self, router_did):
        with self.lock:
            adapter = self._require_mijia()
            result = adapter.save_monitor_settings(router_did)
            self.monitor.reconfigure(adapter.monitor_config)
            router = getattr(adapter, "monitor_router", None)
            if router:
                self.monitor.log("SYS", "info", f"家庭网络已绑定小米路由器 · {router['name']}")
            else:
                self.monitor.log("SYS", "info", "家庭网络已解除路由器绑定")
            return result

    def record_vehicle(self, payload, *, default_source="manual"):
        with self.lock:
            if self.vehicle is None:
                raise ControlError("车况中转槽位未启用")
            snap = self.vehicle.record(payload, default_source=default_source)
            parts = [snap["name"]]
            if snap.get("soc") is not None:
                parts.append(f"电量 {snap['soc']}%")
            if snap.get("range_km") is not None:
                parts.append(f"续航 {snap['range_km']} km")
            if snap.get("charging") is True:
                pw = f" {snap['charge_power_kw']} kW" if snap.get("charge_power_kw") is not None else ""
                parts.append("充电中" + pw)
            elif snap.get("charging") is False:
                parts.append("未充电")
            parts.append(snap.get("source_label") or default_source)
            self.monitor.log("CAR", "info", " · ".join(parts), snap.get("received_at"))
            return snap

    def rotate_vehicle_token(self):
        with self.lock:
            if self.vehicle is None:
                raise ControlError("车况中转槽位未启用")
            result = self.vehicle.rotate_token()
            self.monitor.log("SYS", "info", f"已轮换车况推送令牌 · {result['status'].get('prefix') or ''}")
            return result
