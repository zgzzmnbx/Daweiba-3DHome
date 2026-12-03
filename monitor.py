"""Read-only household telemetry. All observations and receipts share the Household lock."""
from collections import deque
from datetime import datetime
import math
import re
import time
from uuid import uuid4

INTERVAL = 8
WINDOW = 300
MAX_AGE = 180
SENSORS = {"download", "upload", "received_bytes", "sent_bytes", "clients", "wifi", "wired"}
BYTE_UNITS = {"B": 1, "bytes": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12,
              "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}
RATE_UNITS = {"bit/s": 1e-6, "bps": 1e-6, "kbit/s": .001, "kbps": .001, "Kbps": .001,
              "Mbit/s": 1, "Mbps": 1, "Gbit/s": 1000, "Gbps": 1000,
              **{unit + "/s": factor * 8e-6 for unit, factor in BYTE_UNITS.items()}}


def bindings(config):
    if not isinstance(config, dict) or set(config) - (SENSORS | {"wan", "volumes"}):
        raise ValueError("家庭监测映射字段有误")
    def entity(text, domain):
        if not isinstance(text, str) or not re.fullmatch(domain + r"\.[a-z0-9_]+", text):
            raise ValueError("家庭监测实体类型有误")
        return text
    result = {k: entity(v, "binary_sensor" if k == "wan" else "sensor")
              for k, v in config.items() if k != "volumes"}
    volumes = config.get("volumes", [])
    if not isinstance(volumes, list):
        raise ValueError("存储卷必须为列表")
    seen = set()
    for v in volumes:
        if not isinstance(v, dict) or any(not isinstance(v.get(k), str) or not v[k].strip() for k in ("host", "volume")):
            raise ValueError("请填写 NAS 与卷名")
        key = v["host"].strip(), v["volume"].strip()
        if key in seen:
            raise ValueError("同一主机不能重复登记同名卷")
        seen.add(key)
        result.setdefault("volumes", []).append({"host": key[0], "volume": key[1], "entity": entity(v.get("entity"), "sensor")})
    return result


def sample_time(row):
    for key in ("last_reported", "last_updated"):
        stamp = row.get(key)
        if isinstance(stamp, str):
            try:
                value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                if value.tzinfo is not None:
                    return value.timestamp()
            except (ValueError, OSError, OverflowError):
                pass
    return None


def reading(row):
    try:
        raw = row.get("state")
        value = float(raw) if not isinstance(raw, bool) else -1
        return value if math.isfinite(value) and value >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def unit_of(row):
    attrs = row.get("attributes")
    unit = attrs.get("unit_of_measurement", "") if isinstance(attrs, dict) else ""
    return unit if isinstance(unit, str) else None


def demo_rates(stamp):
    t = stamp / INTERVAL
    burst = .5 + .5 * math.sin(.34*t + .8*math.sin(.11*t))
    return round(18 + 55*burst**2 + 8*math.sin(.87*t)**2, 1), round(4 + 15*(.5+.5*math.sin(.41*t-.8))**2, 1)


def terminal_counts(total, wifi, wired):
    if total is None and wifi is not None and wired is not None:
        total = wifi + wired
    known = (wifi or 0) + (wired or 0)
    if total is not None and known > total:
        wifi = wired = None
        known = 0
    return {"total": total, "wifi": wifi, "wired": wired, "other": None if total is None else total - known}


class Monitor:
    def __init__(self, mode, config=None):
        self.mode, self.config = mode, config or {}
        self.stream = uuid4().hex
        self.events = deque(maxlen=96)
        self.series = {key: deque(maxlen=96) for key in ("download", "upload")}
        self.counters, self.alarms = {}, {}
        self.sequence = 0
        self.tick = self.connected = self.wan = None

    def reconfigure(self, config):
        self.config = dict(config or {})
        for seq in self.series.values():
            seq.clear()
        self.counters.clear()
        self.wan = None
        self.tick = None

    def log(self, topic, level, text, stamp=None):
        self.sequence += 1
        self.events.append({"id": self.sequence, "time": int(stamp if stamp is not None else time.time()),
                            "topic": topic, "level": level, "text": text})

    def rate(self, key, index, now):
        count_key = "received_bytes" if key == "download" else "sent_bytes"
        for field in (key, count_key):
            row = index.get(self.config.get(field), {})
            value, unit = reading(row), unit_of(row)
            ts = sample_time(row)
            stamp = round(ts, 3) if ts is not None else now
            if value is None or not -5 <= now - stamp <= MAX_AGE:
                continue
            if field == key:
                if unit in RATE_UNITS:
                    rate = value * RATE_UNITS[unit]
                    if math.isfinite(rate):
                        return stamp, round(rate, 4)
                continue
            if unit not in BYTE_UNITS and unit != "":
                continue
            count = value * BYTE_UNITS.get(unit, 1)
            if not math.isfinite(count):
                continue
            previous = self.counters.get(key)
            result = None
            if previous:
                at, last, previous_rate = previous
                if stamp < at:
                    return now, None
                if ts is None and stamp - at < INTERVAL:
                    return at, previous_rate
                if stamp == at:
                    return stamp, previous_rate if count == last else None
                if stamp - at <= MAX_AGE and count >= last:
                    rate = (count - last) * 8e-6 / (stamp - at)
                    result = round(rate, 4) if math.isfinite(rate) else None
            self.counters[key] = (stamp, count, result)
            return stamp, result
        self.counters.pop(key, None)
        return now, None

    def add_point(self, key, point, now):
        series = self.series[key]
        while series and series[0][0] < now - WINDOW:
            series.popleft()
        if series and (point[0] <= series[-1][0] or point[1] is None and series[-1][1] is None):
            return
        if series and point[0] // INTERVAL == series[-1][0] // INTERVAL and None not in (point[1], series[-1][1]):
            series[-1] = point
            return
        series.append(point)

    def storage(self, volumes, now):
        for v in volumes:
            key = v["host"], v["volume"]
            active, streak, last = self.alarms.get(key, (False, 0, None))
            percent = v["percent"]
            if percent is None:
                streak = 0
            elif last != v["time"]:
                crossing = percent < 80 if active else percent >= 85
                streak = streak + 1 if crossing else 0
                if streak >= 2:
                    active, streak = not active, 0
                    self.log("NAS", "warn" if active else "ok",
                             f"{key[0]} · {key[1]} {'容量提醒' if active else '容量恢复'}，已用 {percent:g}%", now)
            self.alarms[key] = active, streak, v["time"]
            v["alert"] = active

    def snapshot(self, index, error, now, extra_volumes=None):
        now = int(now)
        tick = now // INTERVAL
        new_tick = tick != self.tick
        connected = not error
        if self.connected is None:
            self.log("SYS", "info", "演示家庭监测启动" if self.mode == "demo" else "实户监测启动", now)
        if self.connected != connected and (self.connected is not None or not connected):
            self.log("SYS", "ok" if connected else "warn", "家庭采样连接恢复" if connected else "家庭采样中断", now)
        self.connected = connected
        if self.mode == "demo":
            times = range((tick - WINDOW//INTERVAL) * INTERVAL, tick * INTERVAL + 1, INTERVAL)
            pairs = [(t, demo_rates(t)) for t in times if t >= now - WINDOW]
            history = {k: [[t, values[i]] for t, values in pairs] for i, k in enumerate(self.series)}
            down, up = pairs[-1][1]
            wifi = 16 + tick // 7 % 3
            clients = terminal_counts(wifi + 6, wifi, 5)
            wan = "online"
            volumes = [{"host": host, "volume": volume, "percent": percent, "time": tick * INTERVAL}
                       for host, volume, percent in (("群晖", "数据卷", 45), ("威联通", "媒体卷", 87))]
        else:
            index = index if connected else {}
            d, u = (self.rate(key, index, now) for key in self.series)
            for key, point in zip(self.series, (d, u)):
                self.add_point(key, point, now)
            history = {k: list(points) for k, points in self.series.items()}
            down, up = d[1], u[1]
            state = index.get(self.config.get("wan"), {}).get("state")
            wan = "online" if state == "on" else "offline" if state == "off" else "unknown" if "wan" in self.config else "unbound"
            counts = []
            for key in ("clients", "wifi", "wired"):
                val = reading(index.get(self.config.get(key), {}))
                counts.append(int(val) if val is not None and val.is_integer() else None)
            clients = terminal_counts(*counts)
            volumes = []
            for spec in self.config.get("volumes", []):
                row = index.get(spec["entity"], {})
                val = reading(row)
                volumes.append({"host": spec["host"], "volume": spec["volume"],
                                "percent": val if val is not None and val <= 100 and unit_of(row) in ("%", "") else None,
                                "time": sample_time(row) or (now if val is not None else None)})
            if extra_volumes:
                seen_vols = {(v["host"], v["volume"]) for v in volumes}
                for item in extra_volumes:
                    v = dict(item)
                    k = (v.get("host"), v.get("volume"))
                    if k not in seen_vols:
                        seen_vols.add(k)
                        volumes.append(v)
        if self.wan != wan and wan in ("online", "offline"):
            self.log("WAN", "ok" if wan == "online" else "warn", "外网已连接" if wan == "online" else "外网已断开", now)
        self.wan = wan
        if new_tick:
            if self.tick is None and volumes:
                self.log("NAS", "info", " / ".join(v["host"] + " " + ("待采样" if v["percent"] is None else f'{v["percent"]:g}%') for v in volumes), now)
            self.storage(volumes, now)
            rates = [f"{label} {value:g}" for label, value in (("下载", down), ("上传", up)) if value is not None]
            if rates:
                self.log("NET", "info", "  /  ".join(rates) + " Mbit/s", now)
            elif self.tick is None and not self.config:
                self.log("NET", "info", "等待绑定路由器与 NAS 传感器", now)
        else:
            for v in volumes:
                v["alert"] = self.alarms.get((v["host"], v["volume"]), (False,))[0]
        self.tick = tick
        return {"stream": self.stream, "source": self.mode, "configured": self.mode == "demo" or bool(self.config) or bool(volumes),
                "time": now, "window": WINDOW, "wan": wan, "download": down, "upload": up,
                "clients": clients, "volumes": volumes, "history": history, "events": list(self.events)}
