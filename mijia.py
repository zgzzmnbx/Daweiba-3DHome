"""Mijia cloud direct adapter, MIoT spec discovery, and live slot mapping for the A1 household."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from home import SLOTS, ControlError, NoResponse, number, unavailable

_UNSET = object()


def _parse_anchor(raw, key):
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        raise ValueError(f"槽位 {key} 的 anchor 必须为 [x, y, z] 三元坐标")
    coords = []
    for axis, val, lo, hi in zip(("x", "y", "z"), raw, (0.0, 0.0, 0.0), (9.4, 3.0, 8.85)):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise ValueError(f"槽位 {key} 的 anchor.{axis} 必须为有限数字")
        if not (lo <= float(val) <= hi):
            raise ValueError(f"槽位 {key} 的 anchor.{axis} 超出范围 ({lo}–{hi})")
        coords.append(round(float(val), 3))
    return coords


def _extract_router_telemetry(props):
    metrics = (props or {}).get("metrics") or {}
    if not isinstance(metrics, dict):
        return {}
    out = {}
    for mid, mspec in metrics.items():
        if not isinstance(mspec, dict):
            continue
        siid, piid = mspec.get("siid"), mspec.get("piid")
        if not (_is_pos_int(siid) and _is_pos_int(piid)):
            continue
        key_l = str(mid).lower()
        lbl = str(mspec.get("label") or "")
        unit = mspec.get("unit", "")
        if "download" not in out and ("download_speed" in key_l or "下载" in lbl):
            out["download"] = {"siid": siid, "piid": piid, "unit": unit or "B/s", "label": "下载速率"}
        elif "upload" not in out and ("upload_speed" in key_l or "上传" in lbl):
            out["upload"] = {"siid": siid, "piid": piid, "unit": unit or "B/s", "label": "上传速率"}
        elif "clients" not in out and ("connected_device_number" in key_l or "在线设备" in lbl or "在线终端" in lbl):
            out["clients"] = {"siid": siid, "piid": piid, "unit": "", "label": "在线终端"}
    return out

REQUIRED_AUTH_KEYS = ("ssecurity", "userId", "cUserId", "serviceToken")
VALID_ROOMS = ("living", "dining", "entry", "kitchen", "bath", "study", "master", "bedroom", "balcony")
ROOM_LABELS = {
    "living": "客厅",
    "dining": "餐厅",
    "entry": "玄关",
    "kitchen": "厨房",
    "bath": "卫生间",
    "study": "书房",
    "master": "主卧",
    "bedroom": "次卧",
    "balcony": "阳台",
}
VALID_KINDS = ("light", "cover", "climate", "humidifier", "switch", "camera", "speaker", "router", "sensor")
ALLOWED_PROPS = {
    "light": {"on", "level", "extra", "metrics"},
    "cover": {"level", "current_level", "motor", "extra", "metrics"},
    "climate": {"on", "mode", "level", "extra", "metrics"},
    "humidifier": {
        "on",
        "fan_level",
        "level",
        "alarm",
        "indicator",
        "humidity",
        "temperature",
        "filter_life",
        "water_shortage",
        "water_level",
        "extra",
        "metrics",
    },
    "switch": {"on", "extra", "metrics"},
    "camera": {"on", "extra", "metrics"},
    "speaker": {"on", "extra", "metrics"},
    "router": {"on", "extra", "metrics"},
    "sensor": {"value", "extra", "metrics"},
}
READ_ONLY_PROPS = {
    "current_level",
    "value",
    "humidity",
    "temperature",
    "filter_life",
    "water_shortage",
    "water_level",
    "metrics",
}
DYNAMIC_ID_RE = re.compile(r"[a-z][a-z0-9_]{1,63}")
SPEC_URL = "https://miot-spec.org/miot-spec-v2/instance"
SWITCH_EXTRA_SERVICES = {
    "fan",
    "air-purifier",
    "heater",
    "dehumidifier",
    "water-heater",
    "electric-blanket",
    "outlet",
}
SKIP_SERVICES = {
    "device-information",
    "virtual-service",
    "p2p-stream",
    "camera-stream-for-amazon-alexa",
    "camera-stream-for-google-home",
    "camera-ipc-cloud",
    "light-extension",
    "family-guard",
    "other-functions",
    "customized-service-for-ble",
}
SKIP_PROPERTIES = {
    "dialog-ejected",
    "key-call-status",
    "storage-total-space",
    "storage-free-space",
    "storage-used-space",
    "ptz-camera",
    "motion-tracking",
    "stream-status",
    "active-fav-area",
    "silent-execution",
}
NUMERIC_FORMATS = {"bool", "uint8", "int8", "uint16", "int16", "uint32", "int32", "float"}
UNIT_MAP = {
    "percentage": "%",
    "celsius": "°C",
    "kelvin": "K",
    "watt": "W",
    "minutes": "分钟",
    "seconds": "秒",
    "hours": "小时",
    "arcdegrees": "°",
    "B/s": "B/s",
    "lux": "lux",
}
SERVICE_PROP_LABELS = {
    ("indicator-light", "on"): "指示灯",
    ("indicator-light", "mode"): "指示灯定时",
    ("indicator-light", "start-time"): "指示灯开启时间",
    ("indicator-light", "end-time"): "指示灯关闭时间",
    ("alarm", "alarm"): "提示音",
    ("speaker", "mute"): "扬声器静音",
    ("speaker", "volume"): "扬声器音量",
    ("microphone", "mute"): "麦克风静音",
    ("play-control", "playing-state"): "播放状态",
    ("intelligent-speaker", "sleep-mode"): "睡眠模式",
    ("charging-protection", "on"): "充电保护",
    ("charging-protection", "power"): "充电保护功率",
    ("charging-protection", "protect-time"): "充电保护延时",
    ("charge-prt-ext", "power"): "断电保护功率",
    ("charge-prt-ext", "protect-time"): "断电保护延时",
    ("quick-countdown", "on"): "快捷倒计时",
    ("quick-countdown", "duration"): "倒计时时长",
    ("quick-countdown", "left-time"): "倒计时剩余",
    ("max-power-limit", "on"): "功率上限保护",
    ("max-power-limit", "power"): "最大功率",
    ("power-limit-ext", "power-ext"): "扩展功率上限",
    ("over-use-ele-alert", "on"): "超额用电提醒",
    ("over-use-ele-alert", "over-ele-day"): "日用电阈值",
    ("over-use-ele-alert", "over-ele-month"): "月用电阈值",
    ("cycle", "status"): "循环定时",
    ("on-off-count", "on-off-count"): "开关次数",
    ("on-off-count", "temperature"): "机身温度",
    ("power-consumption", "power-consumption"): "累计用电",
    ("power-consumption", "electric-power"): "当前功率",
    ("memory-card-management", "status"): "存储卡状态",
    ("memory-card-management", "remaining-recording-duration"): "可录像时长",
    ("nas", "status"): "NAS 状态",
    ("nas", "nas-direct-storage"): "NAS 直存",
    ("switch-sensor-for-ble", "mode"): "按键模式",
    ("laptop", "status"): "运行状态",
    ("cpu-management", "temperature"): "CPU 温度",
    ("battery", "battery-level"): "电池电量",
    ("battery", "charging-state"): "供电方式",
    ("fan-control", "fan-level"): "风速",
    ("fan-control", "vertical-swing"): "上下扫风",
    ("air-conditioner", "mode"): "运行模式",
    ("light", "mode"): "灯光模式",
}
PROP_LABELS = {
    "color-temperature": "色温",
    "mode": "运行模式",
    "default-power-on-state": "通电默认状态",
    "physical-controls-locked": "童锁",
    "fault": "故障状态",
    "image-rollover": "画面旋转",
    "night-shot": "夜视模式",
    "time-watermark": "时间水印",
    "wdr-mode": "宽动态",
    "glimmer-full-color": "微光全彩",
    "recording-mode": "录制模式",
    "human-tracking": "人形追踪",
    "hdr-mode": "HDR 模式",
    "image-distortion-correction": "畸变校正",
    "motion-detection": "移动侦测",
    "alarm-interval": "报警间隔",
    "detection-sensitivity": "侦测灵敏度",
    "face-detection-switch": "人脸识别",
    "pet-detection-switch": "宠物识别",
    "hand-gesture-detection-switch": "手势识别",
    "human-detection": "人形侦测",
    "move-detection": "画面变化侦测",
    "babycry-detection-switch": "哭声侦测",
    "sound-detection-switch": "声音侦测",
    "pet-tracking": "宠物追踪",
    "human-close-up": "人形特写",
    "cruise-switch": "定时巡航",
    "cruise-cycle": "巡航间隔",
    "cruise-mode": "巡航模式",
    "virtual-fence-switch": "虚拟围栏",
    "download-speed": "下载速率",
    "upload-speed": "上传速率",
    "connected-device-number": "在线设备",
    "filter-left-time": "滤芯剩余",
    "filter-used-time": "滤芯已用",
    "water-shortage-fault": "缺水状态",
    "the-tank-filed": "水箱在位",
    "set-overwet-protect": "防过湿保护",
    "other-sensors": "关联传感器",
    "no-motion-duration": "无人移动",
    "custom-no-motion-time": "超时时间",
    "illumination": "光照度",
    "relative-humidity": "环境湿度",
    "temperature": "温度",
}
DESC_PROP_LABELS = {
    "sound detection sensitivity": "声音检测灵敏度",
    "move detection sensitivity": "移动检测灵敏度",
    "people fence in switch": "入界提醒",
    "people fence out switch": "出界提醒",
}
ENUM_LABELS = {
    "auto": "自动",
    "cool": "制冷",
    "dry": "除湿",
    "heat": "制热",
    "fan": "送风",
    "low": "低",
    "middle": "中",
    "medium": "中",
    "high": "高",
    "on": "开启",
    "off": "关闭",
    "pause": "暂停",
    "idle": "空闲",
    "playing": "播放中",
    "reading": "阅读",
    "computer": "电脑",
    "nightreading": "夜间阅读",
    "antiblue": "防蓝光",
    "effectivework": "高效工作",
    "candle": "烛光",
    "twinkle": "闪烁",
    "lighting": "照明",
    "nightlight": "夜灯",
    "tv": "观影",
    "warmth": "温馨",
    "norecord": "不录制",
    "notrecording": "不录制",
    "motionrecord": "移动录制",
    "allrecord": "全天录制",
    "panoramiccruise": "全景巡航",
    "fixedpointcruise": "定点巡航",
    "nofaults": "正常",
    "overtemperature": "过温",
    "overload": "过载",
    "normal": "正常",
    "nonexistent": "未插卡",
    "full": "已满",
    "formatting": "格式化中",
    "ejected": "已弹出",
    "fixing": "修复中",
    "ejecting": "弹出中",
    "uninitialized": "未初始化",
    "notenoughspace": "空间不足",
    "fileerr": "文件异常",
    "incompatible": "不兼容",
    "broken": "损坏",
    "busy": "忙碌",
    "delay": "延迟",
    "multipleclick": "多击模式",
    "quicksingleclick": "快速单击",
    "wakingup": "唤醒中",
    "poweroff": "已关机",
    "sleep": "睡眠",
    "shuttingdown": "关机中",
    "goingsleep": "进入睡眠",
    "running": "运行中",
    "acpower": "交流供电",
    "batterypower": "电池供电",
    "thecurrentdevice": "本机传感器",
    "otherdevice": "外部传感器",
    "available": "可用",
    "inuse": "使用中",
    "unavailable": "不可用",
}
FAN_LEVEL_LABELS = {
    "auto": "自动",
    "humidity": "恒湿",
    "constanthumidity": "恒湿",
    "constant": "恒湿",
    "silent": "睡眠",
    "sleep": "睡眠",
    "quiet": "睡眠",
    "low": "低档",
    "medium": "中档",
    "mid": "中档",
    "high": "高档",
    "strong": "强力",
    "turbo": "强力",
    "max": "强力",
}


def _prop_id(siid, piid, name):
    slug = re.sub(r"[^a-z0-9]+", "_", str(name or "prop").lower()).strip("_") or "prop"
    return f"s{siid}_p{piid}_{slug}"[:64].rstrip("_")


def _enum_label(description, value):
    raw = str(description or "").strip()
    compact = re.sub(r"[\s_-]+", "", raw.lower())
    if compact in ENUM_LABELS:
        return ENUM_LABELS[compact]
    return (raw or str(value))[:32]


def _resolve_prop_label(svc_name, prop_name, prop_desc):
    desc_key = re.sub(r"\s+", " ", str(prop_desc or "").strip().lower())
    if desc_key in DESC_PROP_LABELS:
        return DESC_PROP_LABELS[desc_key]
    if (svc_name, prop_name) in SERVICE_PROP_LABELS:
        return SERVICE_PROP_LABELS[(svc_name, prop_name)]
    if prop_name in PROP_LABELS:
        return PROP_LABELS[prop_name]
    return (str(prop_desc or prop_name).strip() or prop_name)[:32]


def _fan_level_label(description, value):
    raw = str(description or "").strip()
    compact = re.sub(r"[\s_-]+", "", raw.lower())
    if compact in FAN_LEVEL_LABELS:
        return FAN_LEVEL_LABELS[compact]
    matched = re.fullmatch(r"level(\d+)", compact)
    if matched:
        return f"{matched.group(1)}档"
    return (raw or f"{value}档")[:24]


def _is_pos_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _safe_key(did, suffix=""):
    stem = re.sub(r"[^a-z0-9]+", "_", str(did).lower()).strip("_") or "dev"
    full = f"mijia_{stem}{suffix}"
    if len(full) <= 64:
        return full
    digest = hashlib.sha1(f"{did}{suffix}".encode("utf-8")).hexdigest()[:8]
    keep = max(4, 64 - len("mijia_") - len(suffix) - 1 - len(digest))
    return f"mijia_{stem[:keep]}_{digest}{suffix}"


def _atomic_write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _parse_scale(raw, name):
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)) or len(raw) != 2 or not all(number(x) for x in raw):
        raise ValueError(f"{name}.scale 必须为两个有限数字")
    if raw[0] == raw[1]:
        raise ValueError(f"{name}.scale 上下限不能相等")
    return float(raw[0]), float(raw[1])


def _parse_prop(raw, kind, prop_name):
    if isinstance(raw, (list, tuple)):
        if len(raw) != 2 or not all(_is_pos_int(x) for x in raw):
            raise ValueError(f"属性 {prop_name} 简写必须为 [siid, piid]")
        spec = {"siid": raw[0], "piid": raw[1]}
    elif isinstance(raw, dict):
        siid, piid = raw.get("siid"), raw.get("piid")
        if not _is_pos_int(siid) or not _is_pos_int(piid):
            raise ValueError(f"属性 {prop_name} 缺少有效的 siid/piid")
        spec = {"siid": siid, "piid": piid}
        if "scale" in raw:
            spec["scale"] = _parse_scale(raw["scale"], prop_name)
        if "unit" in raw:
            if not isinstance(raw["unit"], str):
                raise ValueError(f"{prop_name}.unit 必须为字符串")
            spec["unit"] = raw["unit"]
        for key in ("min", "max", "step"):
            if key in raw:
                if not number(raw[key]):
                    raise ValueError(f"{prop_name}.{key} 必须为数字")
                spec[key] = raw[key]
        if prop_name == "motor":
            if not _is_int(raw.get("open")) or not _is_int(raw.get("close")):
                raise ValueError("cover.motor 必须提供整数型 open 和 close")
            spec["open"] = raw["open"]
            spec["close"] = raw["close"]
        if prop_name == "mode":
            if not _is_int(raw.get("start")):
                raise ValueError("climate.mode 必须提供整数型 start")
            spec["start"] = raw["start"]
            if "map" in raw:
                if not isinstance(raw["map"], dict) or not all(
                    isinstance(v, str) for v in raw["map"].values()
                ):
                    raise ValueError("climate.mode.map 格式有误")
                spec["map"] = {str(k): v for k, v in raw["map"].items()}
        if prop_name == "fan_level":
            raw_opts = raw.get("options")
            if not isinstance(raw_opts, list) or not raw_opts:
                raise ValueError("humidifier.fan_level 必须提供非空 options 列表")
            options = []
            seen_vals = set()
            for opt in raw_opts:
                if not isinstance(opt, dict) or not _is_int(opt.get("value")):
                    raise ValueError("fan_level.options[].value 必须为整数")
                lbl = opt.get("label")
                if not isinstance(lbl, str) or not lbl.strip() or len(lbl.strip()) > 24:
                    raise ValueError("fan_level.options[].label 必须为 1–24 字字符串")
                val = opt["value"]
                if val in seen_vals:
                    raise ValueError(f"fan_level.options 存在重复档位值: {val}")
                seen_vals.add(val)
                options.append({"value": val, "label": lbl.strip()})
            spec["options"] = options
    else:
        raise ValueError(f"属性 {prop_name} 格式有误")

    if prop_name == "motor" and ("open" not in spec or "close" not in spec):
        raise ValueError("cover.motor 必须提供 open 和 close")
    if prop_name == "mode" and "start" not in spec:
        raise ValueError("climate.mode 必须提供 start")
    if prop_name == "fan_level" and "options" not in spec:
        raise ValueError("humidifier.fan_level 必须提供 options")

    if kind == "light" and prop_name == "level":
        spec.setdefault("min", 1)
        spec.setdefault("max", 100)
        spec.setdefault("step", 1)
        spec.setdefault("unit", "%")
    elif kind == "cover" and prop_name == "level":
        spec.setdefault("min", 0)
        spec.setdefault("max", 100)
        spec.setdefault("step", 1)
        spec.setdefault("unit", "%")
    elif kind == "climate" and prop_name == "level":
        if "min" not in spec or "max" not in spec:
            raise ValueError("climate.level 必须指定 min 和 max")
        spec.setdefault("step", 1)
        spec.setdefault("unit", "°C")
    elif kind == "humidifier" and prop_name == "level":
        if "min" not in spec or "max" not in spec:
            raise ValueError("humidifier.level 必须指定 min 和 max")
        spec.setdefault("step", 1)
        spec.setdefault("unit", "%")
    elif prop_name == "water_level":
        if "scale" in spec:
            spec.setdefault("min", 0)
            spec.setdefault("max", 100)
            spec.setdefault("step", 1)
        spec.setdefault("unit", "%")
    elif prop_name in ("filter_life", "humidity"):
        spec.setdefault("unit", "%")
    elif prop_name == "temperature":
        spec.setdefault("unit", "°C")
    elif kind == "sensor" and prop_name == "value":
        spec.setdefault("unit", "")

    if "min" in spec or "max" in spec or "step" in spec:
        low, high, step = spec.get("min"), spec.get("max"), spec.get("step", 1)
        if not number(low) or not number(high) or not number(step) or low >= high or step <= 0:
            raise ValueError(f"属性 {prop_name} 的 min/max/step 范围无效")
    return spec


def _parse_extra_controls(raw_extra, key):
    if not isinstance(raw_extra, dict):
        raise ValueError(f"槽位 {key}.props.extra 必须为对象")
    parsed = {}
    for cid, raw in raw_extra.items():
        if not isinstance(cid, str) or not DYNAMIC_ID_RE.fullmatch(cid):
            raise ValueError(f"槽位 {key} extra 设置项标识无效: {cid}")
        if not isinstance(raw, dict):
            raise ValueError(f"槽位 {key} extra.{cid} 必须为对象")
        siid, piid = raw.get("siid"), raw.get("piid")
        if not _is_pos_int(siid) or not _is_pos_int(piid):
            raise ValueError(f"槽位 {key} extra.{cid} 缺少有效的 siid/piid")
        label = raw.get("label")
        if not isinstance(label, str) or not label.strip() or len(label.strip()) > 36:
            raise ValueError(f"槽位 {key} extra.{cid}.label 无效（须为 1–36 字）")
        ctype = raw.get("type")
        if ctype not in ("bool", "range", "enum"):
            raise ValueError(f"槽位 {key} extra.{cid}.type 不支持: {ctype}")
        spec = {
            "siid": siid,
            "piid": piid,
            "label": label.strip(),
            "type": ctype,
            "readable": bool(raw.get("readable", True)),
            "requires_on": bool(raw.get("requires_on", False)),
        }
        if ctype == "range":
            low, high = raw.get("min"), raw.get("max")
            step = raw.get("step", 1)
            if not number(low) or not number(high) or not number(step) or low >= high or step <= 0:
                raise ValueError(f"槽位 {key} extra.{cid} 的 min/max/step 范围无效")
            unit = raw.get("unit", "")
            if not isinstance(unit, str):
                raise ValueError(f"槽位 {key} extra.{cid}.unit 必须为字符串")
            spec.update(min=low, max=high, step=step, unit=unit)
            if "scale" in raw:
                spec["scale"] = _parse_scale(raw["scale"], f"{key}.{cid}")
        elif ctype == "enum":
            raw_opts = raw.get("options")
            if not isinstance(raw_opts, list) or not raw_opts:
                raise ValueError(f"槽位 {key} extra.{cid} 必须提供非空 options")
            options, seen_vals = [], set()
            for opt in raw_opts:
                if not isinstance(opt, dict) or isinstance(opt.get("value"), bool) or not isinstance(opt.get("value"), (int, str)):
                    raise ValueError(f"槽位 {key} extra.{cid}.options[].value 无效")
                lbl = opt.get("label")
                if not isinstance(lbl, str) or not lbl.strip() or len(lbl.strip()) > 32:
                    raise ValueError(f"槽位 {key} extra.{cid}.options[].label 无效")
                val = opt["value"]
                if val in seen_vals:
                    raise ValueError(f"槽位 {key} extra.{cid}.options 存在重复值: {val}")
                seen_vals.add(val)
                options.append({"value": val, "label": lbl.strip()})
            spec["options"] = options
        parsed[cid] = spec
    return parsed


def _parse_metrics(raw_metrics, key):
    if not isinstance(raw_metrics, dict):
        raise ValueError(f"槽位 {key}.props.metrics 必须为对象")
    parsed = {}
    for mid, raw in raw_metrics.items():
        if not isinstance(mid, str) or not DYNAMIC_ID_RE.fullmatch(mid):
            raise ValueError(f"槽位 {key} metrics 指标标识无效: {mid}")
        if not isinstance(raw, dict):
            raise ValueError(f"槽位 {key} metrics.{mid} 必须为对象")
        siid, piid = raw.get("siid"), raw.get("piid")
        if not _is_pos_int(siid) or not _is_pos_int(piid):
            raise ValueError(f"槽位 {key} metrics.{mid} 缺少有效的 siid/piid")
        label = raw.get("label")
        if not isinstance(label, str) or not label.strip() or len(label.strip()) > 36:
            raise ValueError(f"槽位 {key} metrics.{mid}.label 无效（须为 1–36 字）")
        unit = raw.get("unit", "")
        if not isinstance(unit, str):
            raise ValueError(f"槽位 {key} metrics.{mid}.unit 必须为字符串")
        spec = {"siid": siid, "piid": piid, "label": label.strip(), "unit": unit}
        if "scale" in raw:
            spec["scale"] = _parse_scale(raw["scale"], f"{key}.{mid}")
        if "map" in raw:
            if not isinstance(raw["map"], dict) or not all(isinstance(v, str) for v in raw["map"].values()):
                raise ValueError(f"槽位 {key} metrics.{mid}.map 格式有误")
            spec["map"] = {str(k): v for k, v in raw["map"].items()}
        parsed[mid] = spec
    return parsed


def _parse_props_dict(raw_props, kind, key):
    props = {}
    for p_name, p_raw in raw_props.items():
        if p_name == "extra":
            parsed_extra = _parse_extra_controls(p_raw, key)
            if parsed_extra:
                props["extra"] = parsed_extra
        elif p_name == "metrics":
            parsed_metrics = _parse_metrics(p_raw, key)
            if parsed_metrics:
                props["metrics"] = parsed_metrics
        else:
            props[p_name] = _parse_prop(p_raw, kind, p_name)
    return props


def normalize_mapping(mapping, *, allow_empty=False):
    """Validate and normalize local/mijia.json built-in or dynamic device bindings."""
    if not isinstance(mapping, dict) or (not mapping and not allow_empty):
        raise ValueError("请至少绑定一个米家设备")

    normalized = {}
    write_endpoints = {}
    for key, raw in mapping.items():
        if not isinstance(key, str) or (key not in SLOTS and not DYNAMIC_ID_RE.fullmatch(key)):
            raise ValueError(f"设备槽位标识无效: {key}")
        if not isinstance(raw, dict):
            raise ValueError(f"槽位 {key} 配置必须为对象")
        did = raw.get("did")
        if not isinstance(did, str) or not did.strip():
            raise ValueError(f"槽位 {key} 缺少有效的 did")
        did = did.strip()

        base = SLOTS.get(key)
        room = raw.get("room", base["room"] if base else None)
        if room not in VALID_ROOMS:
            raise ValueError(f"槽位 {key} 的房间无效: {room}")
        kind = raw.get("kind", base["kind"] if base else None)
        if kind not in VALID_KINDS:
            raise ValueError(f"槽位 {key} 的设备类型无效: {kind}")

        name = raw.get("name", base["name"] if base else None)
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
            raise ValueError(f"槽位 {key} 的名称无效（须为 1–60 字）")

        raw_props = raw.get("props")
        if not isinstance(raw_props, dict) or not raw_props:
            raise ValueError(f"槽位 {key} 缺少 props 属性映射")
        unknown = set(raw_props) - ALLOWED_PROPS[kind]
        if unknown:
            raise ValueError(f"槽位 {key} ({kind}) 包含不支持的属性: {', '.join(sorted(unknown))}")

        if kind in ("light", "switch", "climate", "humidifier") and "on" not in raw_props:
            raise ValueError(f"槽位 {key} ({kind}) 必须配置 on 属性")
        if kind == "sensor" and "value" not in raw_props:
            raise ValueError(f"槽位 {key} (sensor) 必须配置 value 属性")
        if kind == "cover" and not ({"level", "motor"} & set(raw_props)):
            raise ValueError(f"槽位 {key} (cover) 必须配置 level 或 motor 属性")
        if kind in ("camera", "speaker", "router") and (
            "on" not in raw_props and not raw_props.get("extra") and not raw_props.get("metrics")
        ):
            raise ValueError(f"槽位 {key} ({kind}) 必须配置 on、extra 或 metrics 属性")

        props = _parse_props_dict(raw_props, kind, key)
        if kind == "cover" and "current_level" in props and "level" in props:
            for inherited in ("min", "max", "step", "scale"):
                if inherited not in props["current_level"] and inherited in props["level"]:
                    props["current_level"][inherited] = props["level"][inherited]

        for p_name, spec in props.items():
            if p_name in READ_ONLY_PROPS:
                continue
            if p_name == "extra":
                for cspec in spec.values():
                    endpoint = (did, cspec["siid"], cspec["piid"])
                    owner = write_endpoints.get(endpoint)
                    if owner is not None and owner != key:
                        raise ValueError(f"同一设备写属性不能重复绑定: {did} ({cspec['siid']}.{cspec['piid']})")
                    write_endpoints[endpoint] = key
                continue
            endpoint = (did, spec["siid"], spec["piid"])
            owner = write_endpoints.get(endpoint)
            if owner is not None and owner != key:
                raise ValueError(f"同一设备写属性不能重复绑定: {did} ({spec['siid']}.{spec['piid']})")
            write_endpoints[endpoint] = key

        entry = {
            "id": key,
            "room": room,
            "kind": kind,
            "did": did,
            "name": name.strip(),
            "model": raw.get("model", "") if isinstance(raw.get("model"), str) else "",
            "props": props,
        }
        if isinstance(raw.get("device_name"), str) and raw["device_name"].strip():
            entry["device_name"] = raw["device_name"].strip()
        if "pin" in raw and raw["pin"] is not None:
            if not isinstance(raw["pin"], bool):
                raise ValueError(f"槽位 {key} 的 pin 必须为布尔值")
            entry["pin"] = raw["pin"]
        if "anchor" in raw and raw["anchor"] is not None:
            entry["anchor"] = _parse_anchor(raw["anchor"], key)
        normalized[key] = entry
    return normalized


def _serialize_prop(spec):
    out = {"siid": spec["siid"], "piid": spec["piid"]}
    for field in ("min", "max", "step", "unit", "open", "close", "start", "map", "options"):
        if field in spec:
            out[field] = spec[field]
    if "scale" in spec:
        out["scale"] = [int(x) if float(x).is_integer() else x for x in spec["scale"]]
    if len(out) == 2:
        return [spec["siid"], spec["piid"]]
    return out


def _serialize_extra_control(spec):
    out = {
        "siid": spec["siid"],
        "piid": spec["piid"],
        "label": spec["label"],
        "type": spec["type"],
    }
    if not spec.get("readable", True):
        out["readable"] = False
    if spec.get("requires_on"):
        out["requires_on"] = True
    if spec["type"] == "range":
        out.update(min=spec["min"], max=spec["max"], step=spec["step"])
        if spec.get("unit"):
            out["unit"] = spec["unit"]
        if "scale" in spec:
            out["scale"] = [int(x) if float(x).is_integer() else x for x in spec["scale"]]
    elif spec["type"] == "enum":
        out["options"] = [dict(opt) for opt in spec["options"]]
    return out


def _serialize_metric(spec):
    out = {"siid": spec["siid"], "piid": spec["piid"], "label": spec["label"]}
    if spec.get("unit"):
        out["unit"] = spec["unit"]
    if "scale" in spec:
        out["scale"] = [int(x) if float(x).is_integer() else x for x in spec["scale"]]
    if "map" in spec:
        out["map"] = dict(spec["map"])
    return out


def _serialize_entry(entry):
    serialized_props = {}
    for k, v in entry["props"].items():
        if k == "extra":
            serialized_props["extra"] = {cid: _serialize_extra_control(cs) for cid, cs in v.items()}
        elif k == "metrics":
            serialized_props["metrics"] = {mid: _serialize_metric(ms) for mid, ms in v.items()}
        else:
            serialized_props[k] = _serialize_prop(v)
    out = {
        "did": entry["did"],
        "name": entry["name"],
        "room": entry["room"],
        "kind": entry["kind"],
        **({"device_name": entry["device_name"]} if entry.get("device_name") else {}),
        **({"model": entry["model"]} if entry.get("model") else {}),
        **({"pin": entry["pin"]} if "pin" in entry else {}),
        **({"anchor": list(entry["anchor"])} if entry.get("anchor") else {}),
        "props": serialized_props,
    }
    return out


def _primary_signature(did, kind, props):
    if "on" in props:
        p = props["on"]
        return (did, p["siid"], p["piid"])
    if kind == "cover":
        p = props.get("level") or props.get("motor") or props.get("current_level")
        if p:
            return (did, p["siid"], p["piid"])
    if kind == "sensor" and "value" in props:
        p = props["value"]
        return (did, p["siid"], p["piid"])
    for bag_name in ("extra", "metrics"):
        bag = props.get(bag_name)
        if isinstance(bag, dict) and bag:
            p = next(iter(bag.values()))
            return (did, p["siid"], p["piid"])
    return None


def _urn_info(urn):
    if not isinstance(urn, str):
        return "", "", ""
    parts = urn.split(":")
    if len(parts) < 4 or parts[0] != "urn":
        return "", "", ""
    return parts[1], parts[2], parts[3]


def _default_spec_fetcher(spec_type):
    url = f"{SPEC_URL}?type={urllib.parse.quote(spec_type, safe=':')}"
    req = urllib.request.Request(url, headers={"User-Agent": "julong-a1/0.3.0"})
    with urllib.request.urlopen(req, timeout=8) as res:
        return json.load(res)


def fetch_raw_spec(spec_type, cache_dir=None, fetcher=None):
    """Fetch and cache raw miot-spec-v2 instance JSON for a spec_type URN."""
    if not spec_type:
        return None
    cache_file = None
    if cache_dir is not None:
        cache_file = Path(cache_dir) / f"{spec_type.replace(':', '_')}.raw.json"
        if cache_file.is_file():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if isinstance(cached, dict) and isinstance(cached.get("services"), list):
                    return cached
            except (OSError, ValueError):
                pass
    fn = fetcher or _default_spec_fetcher
    data = fn(spec_type)
    if not isinstance(data, dict) or not isinstance(data.get("services"), list):
        raise ValueError("MIoT 规格返回格式无效")
    if cache_file is not None:
        _atomic_write_json(cache_file, data)
    return data


def _find_prop(service, target_name, *, need_read=False, need_write=False, fmt=None):
    for prop in service.get("properties") or []:
        ns, kind, name = _urn_info(prop.get("type", ""))
        if ns != "miot-spec-v2" or kind != "property" or name != target_name:
            continue
        access = set(prop.get("access") or [])
        if need_read and "read" not in access:
            continue
        if need_write and "write" not in access:
            continue
        if fmt is not None and prop.get("format") != fmt:
            continue
        if _is_pos_int(prop.get("iid")):
            return prop
    return None


def _make_endpoint(
    device,
    *,
    key,
    name,
    kind,
    allowed_kinds,
    props,
    cap_labels,
    device_note="",
):
    ep = {
        "key": key,
        "did": str(device["did"]),
        "default_name": name,
        "device_name": device.get("name", "") or str(device["did"]),
        "model": device.get("model", "") or "",
        "home_id": str(device.get("home_id", "")),
        "home": device.get("home", "") or "",
        "mijia_room": device.get("room", "") or "未分配房间",
        "online": bool(device.get("isOnline")),
        "supported": True,
        "kind": kind,
        "allowed_kinds": list(allowed_kinds),
        "props": props,
        "cap_labels": list(cap_labels),
    }
    if device_note:
        ep["device_note"] = device_note
    if device.get("spec_type"):
        ep["spec_type"] = str(device["spec_type"])
    return ep


def _collect_device_extras(
    services,
    *,
    skip_endpoints=None,
    requires_on_services=None,
):
    """Collect writable extra controls and read-only telemetry metrics from MIoT services."""
    skipped = set(skip_endpoints or ())
    req_svcs = set(requires_on_services or ())
    extra = {}
    metrics = {}
    extra_labels = []

    for svc, (ns, skind, sname) in services:
        if skind != "service":
            continue
        if sname in SKIP_SERVICES or sname.startswith("ir-"):
            continue
        siid = svc["iid"]
        for prop in svc.get("properties") or []:
            piid = prop.get("iid")
            if not _is_pos_int(piid) or (siid, piid) in skipped:
                continue
            fmt = prop.get("format")
            if fmt not in NUMERIC_FORMATS:
                continue
            _, pkind, pname = _urn_info(prop.get("type", ""))
            if pkind != "property" or not pname or pname in SKIP_PROPERTIES:
                continue
            access = set(prop.get("access") or [])
            can_read = "read" in access
            can_write = "write" in access
            if not can_read and not can_write:
                continue

            label = _resolve_prop_label(sname, pname, prop.get("description", ""))
            cid = _prop_id(siid, piid, pname)
            raw_unit = prop.get("unit") or ""
            unit = UNIT_MAP.get(raw_unit, raw_unit if raw_unit in ("%", "°C", "K", "W", "B/s", "lux") else "")
            if not unit and pname in ("download-speed", "upload-speed"):
                unit = "B/s"

            if can_write:
                ctrl = None
                if fmt == "bool":
                    ctrl = {
                        "siid": siid,
                        "piid": piid,
                        "label": label,
                        "type": "bool",
                    }
                elif isinstance(prop.get("value-list"), list) and prop["value-list"]:
                    opts, seen_vals = [], set()
                    for item in prop["value-list"]:
                        val = item.get("value")
                        if not _is_int(val) or val in seen_vals:
                            continue
                        seen_vals.add(val)
                        opts.append({"value": val, "label": _enum_label(item.get("description", ""), val)})
                    if opts:
                        ctrl = {
                            "siid": siid,
                            "piid": piid,
                            "label": label,
                            "type": "enum",
                            "options": opts,
                        }
                elif isinstance(prop.get("value-range"), list) and len(prop["value-range"]) >= 2:
                    rng = prop["value-range"]
                    if number(rng[0]) and number(rng[1]) and rng[0] < rng[1]:
                        step = rng[2] if len(rng) >= 3 and number(rng[2]) and rng[2] > 0 else 1
                        if pname == "image-rollover" and rng[0] == 0 and rng[1] == 180 and step == 180:
                            ctrl = {
                                "siid": siid,
                                "piid": piid,
                                "label": label,
                                "type": "enum",
                                "options": [{"value": 0, "label": "正常"}, {"value": 180, "label": "倒置 180°"}],
                            }
                        else:
                            ctrl = {
                                "siid": siid,
                                "piid": piid,
                                "label": label,
                                "type": "range",
                                "min": rng[0],
                                "max": rng[1],
                                "step": step,
                                **({"unit": unit} if unit else {}),
                            }
                if ctrl is not None:
                    if not can_read:
                        ctrl["readable"] = False
                    if sname in req_svcs:
                        ctrl["requires_on"] = True
                    extra[cid] = ctrl
                    if label not in extra_labels:
                        extra_labels.append(label)
            elif can_read:
                mspec = {"siid": siid, "piid": piid, "label": label}
                if unit:
                    mspec["unit"] = unit
                if isinstance(prop.get("value-list"), list) and prop["value-list"]:
                    mmap = {}
                    for item in prop["value-list"]:
                        val = item.get("value")
                        if val is not None:
                            mmap[str(val)] = _enum_label(item.get("description", ""), val)
                    if mmap:
                        mspec["map"] = mmap
                elif fmt == "bool":
                    if pname == "water-shortage-fault":
                        mspec["map"] = {"true": "缺水", "false": "正常", "True": "缺水", "False": "正常"}
                    elif pname == "the-tank-filed":
                        mspec["map"] = {"true": "在位", "false": "未放置", "True": "在位", "False": "未放置"}
                    else:
                        mspec["map"] = {"true": "开启", "false": "关闭", "True": "开启", "False": "关闭"}
                metrics[cid] = mspec
                if label not in extra_labels:
                    extra_labels.append(label)

    return extra, metrics, extra_labels


def _attach_extras(
    props,
    caps,
    services,
    *,
    skip_endpoints=None,
    keep_endpoints=None,
    requires_on_services=None,
):
    used = set(skip_endpoints or ())
    for k, v in props.items():
        if isinstance(v, list) and len(v) == 2:
            used.add((v[0], v[1]))
        elif isinstance(v, dict) and _is_pos_int(v.get("siid")) and _is_pos_int(v.get("piid")):
            used.add((v["siid"], v["piid"]))
    if keep_endpoints:
        used -= set(keep_endpoints)
    extra, metrics, extra_labels = _collect_device_extras(
        services,
        skip_endpoints=used,
        requires_on_services=requires_on_services,
    )
    if extra:
        props["extra"] = extra
    if metrics:
        props["metrics"] = metrics
    for lbl in extra_labels:
        if lbl not in caps:
            caps.append(lbl)


def _extract_humidifier(device, svc, std, services, suffix):
    on_prop = _find_prop(svc, "on", need_read=True, need_write=True, fmt="bool")
    if not on_prop:
        return None
    siid = svc["iid"]
    props = {"on": [siid, on_prop["iid"]]}
    caps = ["开关"]

    fan_prop = _find_prop(svc, "fan-level", need_read=True, need_write=True)
    if fan_prop and isinstance(fan_prop.get("value-list"), list):
        options, seen_vals = [], set()
        for item in fan_prop["value-list"]:
            val = item.get("value")
            if not _is_int(val) or val in seen_vals:
                continue
            seen_vals.add(val)
            options.append({"value": val, "label": _fan_level_label(item.get("description", ""), val)})
        if options:
            props["fan_level"] = {"siid": siid, "piid": fan_prop["iid"], "options": options}
            caps.append("风量档位")

    target_hum = _find_prop(svc, "target-humidity", need_read=True, need_write=True)
    if target_hum and isinstance(target_hum.get("value-range"), list) and len(target_hum["value-range"]) >= 2:
        rng = target_hum["value-range"]
        if number(rng[0]) and number(rng[1]) and rng[0] < rng[1]:
            step = rng[2] if len(rng) >= 3 and number(rng[2]) and rng[2] > 0 else 1
            props["level"] = {"siid": siid, "piid": target_hum["iid"], "min": rng[0], "max": rng[1], "step": step, "unit": "%"}
            caps.append("目标湿度")

    water_prop = _find_prop(svc, "water-level", need_read=True)
    if water_prop:
        rng = water_prop.get("value-range")
        if isinstance(rng, list) and len(rng) >= 2 and number(rng[0]) and number(rng[1]) and rng[0] < rng[1] and (rng[0], rng[1]) != (0, 100):
            props["water_level"] = {"siid": siid, "piid": water_prop["iid"], "min": 0, "max": 100, "step": 1, "scale": [rng[0], rng[1]], "unit": "%"}
        else:
            props["water_level"] = {"siid": siid, "piid": water_prop["iid"], "unit": "%"}
        caps.append("水位")

    for sibling, sname in std:
        if sname == "environment":
            rh = _find_prop(sibling, "relative-humidity", need_read=True)
            if rh and "humidity" not in props:
                props["humidity"] = {"siid": sibling["iid"], "piid": rh["iid"], "unit": "%"}
            temp = _find_prop(sibling, "temperature", need_read=True)
            if temp and "temperature" not in props:
                props["temperature"] = {"siid": sibling["iid"], "piid": temp["iid"], "unit": "°C"}
        elif sname == "indicator-light" and "indicator" not in props:
            ind = _find_prop(sibling, "on", need_read=True, need_write=True, fmt="bool")
            if ind:
                props["indicator"] = [sibling["iid"], ind["iid"]]
        elif sname == "alarm" and "alarm" not in props:
            alm = _find_prop(sibling, "alarm", need_read=True, need_write=True, fmt="bool")
            if alm:
                props["alarm"] = [sibling["iid"], alm["iid"]]
        elif sname == "filter" and "filter_life" not in props:
            flt = _find_prop(sibling, "filter-life-level", need_read=True)
            if flt:
                props["filter_life"] = {"siid": sibling["iid"], "piid": flt["iid"], "unit": "%"}

    for sibling, (_, skind, _) in services:
        if skind != "service" or "water_shortage" in props:
            continue
        for prop in sibling.get("properties") or []:
            if (
                _is_pos_int(prop.get("iid"))
                and prop.get("format") == "bool"
                and "read" in (prop.get("access") or [])
                and _urn_info(prop.get("type", ""))[2] == "water-shortage-fault"
            ):
                props["water_shortage"] = [sibling["iid"], prop["iid"]]
                break

    for prop_key, label in (
        ("indicator", "指示灯"),
        ("alarm", "提示音"),
        ("filter_life", "滤芯"),
        ("water_shortage", "缺水监测"),
    ):
        if prop_key in props:
            caps.append(label)

    _attach_extras(props, caps, services)

    did = str(device.get("did", "")).strip()
    dev_name = (device.get("name") or did).strip()
    return _make_endpoint(
        device,
        key=_safe_key(did, suffix),
        name=dev_name,
        kind="humidifier",
        allowed_kinds=["humidifier", "switch"],
        props=props,
        cap_labels=caps,
    )


def _switch_channel_label(svc, idx, total):
    desc = str(svc.get("description") or "").strip().lower()
    if "usb" in desc:
        return "USB开关"
    if "power" in desc and total > 1:
        return "电源开关"
    if "left" in desc:
        return "左键"
    if "right" in desc:
        return "右键"
    if "middle" in desc or "center" in desc:
        return "中键"
    return f"通道{idx}"


def extract_endpoints(device, raw_spec):
    """Extract mappable home endpoints from raw miot-spec-v2 services."""
    did = str(device.get("did", "")).strip()
    dev_name = (device.get("name") or did).strip()
    if not raw_spec or not isinstance(raw_spec.get("services"), list):
        is_ir = did.startswith("ir.") or "remote" in str(device.get("model", "")).lower()
        return [
            {
                "key": _safe_key(did),
                "did": did,
                "default_name": dev_name,
                "device_name": dev_name,
                "model": device.get("model", "") or "",
                "home_id": str(device.get("home_id", "")),
                "home": device.get("home", "") or "",
                "mijia_room": device.get("room", "") or "未分配房间",
                "online": bool(device.get("isOnline")),
                "supported": False,
                "reason": "红外/遥控设备（仅支持按键动作，无实体开关属性）" if is_ir else "未取得设备规格",
                **({"spec_type": str(device["spec_type"])} if device.get("spec_type") else {}),
            }
        ]

    services = [
        (svc, _urn_info(svc.get("type", "")))
        for svc in raw_spec["services"]
        if isinstance(svc, dict) and _is_pos_int(svc.get("iid"))
    ]
    std = [(svc, name) for svc, (ns, skind, name) in services if ns == "miot-spec-v2" and skind == "service"]

    endpoints = []
    attached_extras_done = False

    # 1. Lights
    for svc, name in std:
        if name != "light":
            continue
        on_prop = _find_prop(svc, "on", need_read=True, need_write=True, fmt="bool")
        if not on_prop:
            continue
        siid = svc["iid"]
        props = {"on": [siid, on_prop["iid"]]}
        caps = ["开关"]
        bright = _find_prop(svc, "brightness", need_read=True, need_write=True)
        if bright:
            rng = bright.get("value-range")
            if isinstance(rng, list) and len(rng) >= 2 and number(rng[0]) and number(rng[1]) and rng[0] < rng[1] and (rng[0], rng[1]) != (1, 100):
                props["level"] = {"siid": siid, "piid": bright["iid"], "scale": [rng[0], rng[1]]}
            else:
                props["level"] = [siid, bright["iid"]]
            caps.append("亮度")
        if not attached_extras_done:
            _attach_extras(props, caps, services)
            attached_extras_done = True
        suffix = f"_s{siid}" if endpoints else ""
        endpoints.append(
            _make_endpoint(device, key=_safe_key(did, suffix), name=dev_name, kind="light",
                           allowed_kinds=["light"], props=props, cap_labels=caps)
        )

    # 2. Covers / Curtains
    for svc, name in std:
        if name not in ("curtain", "window-opener"):
            continue
        siid = svc["iid"]
        target = _find_prop(svc, "target-position", need_write=True)
        current = _find_prop(svc, "current-position", need_read=True)
        motor = _find_prop(svc, "motor-control", need_write=True)
        props, caps = {}, []
        if target:
            rng = target.get("value-range")
            if isinstance(rng, list) and len(rng) >= 2 and number(rng[0]) and number(rng[1]) and rng[0] < rng[1] and (rng[0], rng[1]) != (0, 100):
                props["level"] = {"siid": siid, "piid": target["iid"], "scale": [rng[0], rng[1]]}
            else:
                props["level"] = [siid, target["iid"]]
            if current and current["iid"] != target["iid"]:
                crng = current.get("value-range")
                if isinstance(crng, list) and len(crng) >= 2 and number(crng[0]) and number(crng[1]) and crng[0] < crng[1] and (crng[0], crng[1]) != (0, 100):
                    props["current_level"] = {"siid": siid, "piid": current["iid"], "scale": [crng[0], crng[1]]}
                else:
                    props["current_level"] = [siid, current["iid"]]
            caps.extend(["开合", "位置"])
        elif motor and isinstance(motor.get("value-list"), list):
            open_val = close_val = None
            for item in motor["value-list"]:
                desc = str(item.get("description", "")).lower()
                if open_val is None and any(tok in desc for tok in ("open", "up")) and _is_int(item.get("value")):
                    open_val = item["value"]
                if close_val is None and any(tok in desc for tok in ("close", "down")) and _is_int(item.get("value")):
                    close_val = item["value"]
            if open_val is not None and close_val is not None:
                props["motor"] = {"siid": siid, "piid": motor["iid"], "open": open_val, "close": close_val}
                caps.append("开合")
                if current:
                    props["current_level"] = [siid, current["iid"]]
        if props:
            if not attached_extras_done:
                _attach_extras(props, caps, services)
                attached_extras_done = True
            suffix = f"_s{siid}" if endpoints else ""
            endpoints.append(
                _make_endpoint(device, key=_safe_key(did, suffix), name=dev_name, kind="cover",
                               allowed_kinds=["cover"], props=props, cap_labels=caps)
            )

    # 3. Air conditioners
    for svc, name in std:
        if name != "air-conditioner":
            continue
        on_prop = _find_prop(svc, "on", need_read=True, need_write=True, fmt="bool")
        if not on_prop:
            continue
        siid = svc["iid"]
        props = {"on": [siid, on_prop["iid"]]}
        caps = ["开关"]
        mode_prop = _find_prop(svc, "mode", need_write=True)
        if mode_prop and isinstance(mode_prop.get("value-list"), list):
            mode_map, start_val = {}, None
            for item in mode_prop["value-list"]:
                val = item.get("value")
                if not _is_int(val):
                    continue
                desc = str(item.get("description", "")).lower()
                mapped = next(
                    (ha for tok, ha in (("cool", "cool"), ("heat", "heat"), ("dry", "dry"), ("fan", "fan_only"), ("auto", "auto")) if tok in desc),
                    None,
                )
                if mapped:
                    mode_map[str(val)] = mapped
                if start_val is None and mapped == "cool":
                    start_val = val
            if start_val is None:
                start_val = next((int(k) for k, v in mode_map.items() if v == "auto"), None)
            if start_val is None:
                start_val = next((item["value"] for item in mode_prop["value-list"] if _is_int(item.get("value"))), None)
            if start_val is not None:
                props["mode"] = {"siid": siid, "piid": mode_prop["iid"], "start": start_val, **({"map": mode_map} if mode_map else {})}
        temp_prop = _find_prop(svc, "target-temperature", need_read=True, need_write=True)
        if temp_prop and isinstance(temp_prop.get("value-range"), list) and len(temp_prop["value-range"]) >= 2:
            rng = temp_prop["value-range"]
            if number(rng[0]) and number(rng[1]) and rng[0] < rng[1]:
                step = rng[2] if len(rng) >= 3 and number(rng[2]) and rng[2] > 0 else 1
                props["level"] = {"siid": siid, "piid": temp_prop["iid"], "min": rng[0], "max": rng[1], "step": step, "unit": "°C"}
                caps.append("调温")
        if not attached_extras_done:
            _attach_extras(
                props,
                caps,
                services,
                keep_endpoints={(siid, mode_prop["iid"])} if "mode" in props and mode_prop else None,
                requires_on_services={"air-conditioner", "fan-control"},
            )
            attached_extras_done = True
        suffix = f"_s{siid}" if endpoints else ""
        endpoints.append(
            _make_endpoint(device, key=_safe_key(did, suffix), name=dev_name, kind="climate",
                           allowed_kinds=["climate"], props=props, cap_labels=caps)
        )

    # 3.5 Humidifiers
    for svc, name in std:
        if name != "humidifier":
            continue
        suffix = f"_s{svc['iid']}" if endpoints else ""
        ep = _extract_humidifier(device, svc, std, services, suffix)
        if ep is not None:
            endpoints.append(ep)
            attached_extras_done = True

    # 3.8 Cameras (strictly camera-control -> kind "camera")
    for svc, name in std:
        if name != "camera-control":
            continue
        on_prop = _find_prop(svc, "on", need_read=True, need_write=True, fmt="bool")
        if not on_prop:
            continue
        siid = svc["iid"]
        props = {"on": [siid, on_prop["iid"]]}
        caps = ["开关"]
        if not attached_extras_done:
            _attach_extras(props, caps, services)
            attached_extras_done = True
        suffix = f"_s{siid}" if endpoints else ""
        endpoints.append(
            _make_endpoint(device, key=_safe_key(did, suffix), name=dev_name, kind="camera",
                           allowed_kinds=["camera", "switch"], props=props, cap_labels=caps)
        )

    # 4. Switches / Outlets (strictly urn:miot-spec-v2:service:switch:*)
    switch_svcs = [
        (svc, on_prop["iid"])
        for svc, name in std
        if name == "switch" and (on_prop := _find_prop(svc, "on", need_read=True, need_write=True, fmt="bool"))
    ]
    switch_skip = {(svc["iid"], piid) for svc, piid in switch_svcs}
    for idx, (svc, piid) in enumerate(switch_svcs, 1):
        siid = svc["iid"]
        multi = len(switch_svcs) > 1 or bool(endpoints)
        key = _safe_key(did, f"_s{siid}" if multi else "")
        ep_name = f"{dev_name} · {_switch_channel_label(svc, idx, len(switch_svcs))}" if len(switch_svcs) > 1 else dev_name
        props = {"on": [siid, piid]}
        caps = ["开关"]
        if not attached_extras_done:
            _attach_extras(props, caps, services, skip_endpoints=switch_skip)
            attached_extras_done = True
        endpoints.append(
            _make_endpoint(device, key=key, name=ep_name, kind="switch",
                           allowed_kinds=["switch", "light"], props=props, cap_labels=caps)
        )

    # 5. Other controllable standard services (fan, purifier, heater, etc.)
    for svc, name in std:
        if name not in SWITCH_EXTRA_SERVICES:
            continue
        on_prop = _find_prop(svc, "on", need_read=True, need_write=True, fmt="bool")
        if not on_prop:
            continue
        siid = svc["iid"]
        props = {"on": [siid, on_prop["iid"]]}
        caps = ["开关"]
        if not attached_extras_done:
            _attach_extras(props, caps, services)
            attached_extras_done = True
        key = _safe_key(did, f"_s{siid}" if endpoints else "")
        endpoints.append(
            _make_endpoint(device, key=key, name=dev_name, kind="switch",
                           allowed_kinds=["switch"], props=props, cap_labels=caps)
        )

    # 5.5 Speakers & Routers (may have no main 'on', controlled via extra & monitored via metrics)
    if not endpoints:
        for target_svc, target_kind in (("speaker", "speaker"), ("router", "router")):
            if not any(name == target_svc for _, name in std):
                continue
            props, caps = {}, []
            _attach_extras(props, caps, services)
            if props:
                endpoints.append(
                    _make_endpoint(
                        device,
                        key=_safe_key(did),
                        name=dev_name,
                        kind=target_kind,
                        allowed_kinds=[target_kind],
                        props=props,
                        cap_labels=caps or ["设置"],
                    )
                )
                attached_extras_done = True
                break

    # 6. Environment & power sensors
    sensor_specs = [
        ("temperature", "temp", "温度", "°C"),
        ("relative-humidity", "humidity", "湿度", "%"),
        ("illumination", "lux", "光照", "lux"),
        ("electric-power", "power", "功率", "W"),
    ]
    sensor_endpoints = []
    sensor_prop_ids = set()
    for svc, name in std:
        if name in ("device-information", "air-conditioner", "on-off-count"):
            continue
        siid = svc["iid"]
        for prop_name, key_tag, label_zh, unit in sensor_specs:
            if prop_name == "electric-power" and name != "power-consumption":
                continue
            prop = _find_prop(svc, prop_name, need_read=True)
            if not prop:
                continue
            sensor_prop_ids.add((siid, prop["iid"]))
            ep = _make_endpoint(
                device,
                key=_safe_key(did, f"_{key_tag}"),
                name=f"{dev_name} · {label_zh}",
                kind="sensor",
                allowed_kinds=["sensor"],
                props={"value": {"siid": siid, "piid": prop["iid"], "unit": unit}},
                cap_labels=[f"{label_zh}({unit})" if unit else label_zh],
                device_note="笔记本状态监测（仅上报运行状态，无远程开关）" if any(n == "laptop" for _, n in std) else "",
            )
            sensor_endpoints.append(ep)

    if sensor_endpoints:
        if not endpoints and not attached_extras_done:
            primary_sensor = sensor_endpoints[0]
            _attach_extras(
                primary_sensor["props"],
                primary_sensor["cap_labels"],
                services,
                skip_endpoints=sensor_prop_ids,
            )
            attached_extras_done = True
        endpoints.extend(sensor_endpoints)

    # 7. Battery / remote fallback for buttons / remotes with no controllable or env endpoints
    if not endpoints:
        for svc, name in std:
            bat = _find_prop(svc, "battery-level", need_read=True)
            if bat:
                is_btn = any("switch-sensor" in n for _, n in std)
                props = {"value": {"siid": svc["iid"], "piid": bat["iid"], "unit": "%"}}
                caps = ["电量(%)"]
                _attach_extras(props, caps, services, skip_endpoints={(svc["iid"], bat["iid"])})
                endpoints.append(
                    _make_endpoint(
                        device,
                        key=_safe_key(did, "_battery"),
                        name=f"{dev_name} · 电量",
                        kind="sensor",
                        allowed_kinds=["sensor"],
                        props=props,
                        cap_labels=caps,
                        device_note="无线按键开关（仅上报电量/按键模式，无实体通断控制）" if is_btn else "",
                    )
                )
                break

    if not endpoints:
        spec_type_lower = str(raw_spec.get("type", "")).lower()
        model_lower = str(device.get("model", "")).lower()
        is_ir = any(n.startswith("ir-") for _, n in std) or did.startswith("ir.")
        is_btn = any("switch-sensor" in n for _, n in std)
        is_remote = "remote-control" in spec_type_lower or "remote" in model_lower or any(n == "remote-control" for _, n in std)
        if is_ir:
            reason = "红外遥控设备（仅支持按键动作，无实体开关或状态属性）"
        elif is_btn:
            reason = "无线按键开关（仅上报按键事件，无开关或状态属性）"
        elif is_remote:
            reason = "红外/万能遥控设备（仅支持按键动作，无实体开关或状态属性）"
        else:
            reason = "当前无可映射的控制或传感属性"
        endpoints.append(
            {
                "key": _safe_key(did),
                "did": did,
                "default_name": dev_name,
                "device_name": dev_name,
                "model": device.get("model", "") or "",
                "home_id": str(device.get("home_id", "")),
                "home": device.get("home", "") or "",
                "mijia_room": device.get("room", "") or "未分配房间",
                "online": bool(device.get("isOnline")),
                "supported": False,
                "reason": reason,
                **({"spec_type": str(device["spec_type"])} if device.get("spec_type") else {}),
            }
        )
    return endpoints


def discover_catalog(client, cache_dir=None, spec_fetcher=None):
    """Fetch homes/devices from Mijia and expand each device into mappable catalog entries."""
    homes = client.get_homes_list() or []
    devices = list(client.get_devices_list() or [])
    if hasattr(client, "get_shared_devices_list"):
        seen_dids = {d.get("did") for d in devices if isinstance(d, dict)}
        try:
            for shared in client.get_shared_devices_list() or []:
                if isinstance(shared, dict) and shared.get("did") not in seen_dids:
                    devices.append(shared)
                    seen_dids.add(shared.get("did"))
        except Exception:
            pass

    did_location = {}
    home_names = {}
    for home in homes:
        hid = str(home.get("id", ""))
        hname = home.get("name", hid or "未知家庭")
        home_names[hid] = hname
        for room in home.get("roomlist", []) or []:
            rname = room.get("name", "未分配房间")
            for d_id in room.get("dids", []) or []:
                did_location[d_id] = (hname, rname)

    specs = {}
    catalog = []
    for dev in devices:
        if not isinstance(dev, dict) or not dev.get("did"):
            continue
        did = str(dev["did"])
        hid = str(dev.get("home_id", ""))
        default_home = home_names.get(hid, "共享设备" if hid == "shared" else "未知家庭")
        home_name, room_name = did_location.get(did, (default_home, "未分配房间"))
        enriched = {**dev, "home": home_name, "room": room_name}

        spec_type = dev.get("spec_type") or ""
        raw_spec = None
        if spec_type:
            if spec_type not in specs:
                try:
                    specs[spec_type] = fetch_raw_spec(spec_type, cache_dir=cache_dir, fetcher=spec_fetcher)
                except Exception:
                    specs[spec_type] = None
            raw_spec = specs[spec_type]
        catalog.extend(extract_endpoints(enriched, raw_spec))

    return {
        "synced_at": int(time.time()),
        "homes": [{"id": str(h.get("id", "")), "name": h.get("name", "")} for h in homes],
        "catalog": catalog,
    }


def _suggest_room(mijia_room, name, kind):
    text = f"{mijia_room or ''} {name or ''}"
    for key, label in ROOM_LABELS.items():
        if label in text:
            return key
    if "卧" in text:
        return "master"
    if "桌" in text or "电脑" in text or "台灯" in text:
        return "study"
    if "门" in text or "鞋" in text:
        return "entry"
    if "餐" in text:
        return "dining"
    if "卫" in text or "浴" in text:
        return "bath"
    if "厨" in text:
        return "kitchen"
    return "living"


def _panel_to_raw(spec, value):
    if "scale" not in spec:
        if _is_int(spec.get("step")) and number(value) and float(value).is_integer():
            return int(round(value))
        return value
    p_min, p_max = spec["min"], spec["max"]
    r_min, r_max = spec["scale"]
    ratio = (float(value) - p_min) / (p_max - p_min)
    raw = r_min + ratio * (r_max - r_min)
    low, high = min(r_min, r_max), max(r_min, r_max)
    raw = max(low, min(high, raw))
    if float(r_min).is_integer() and float(r_max).is_integer():
        return int(round(raw))
    return round(raw, 3)


def _raw_to_panel(spec, raw):
    if not number(raw):
        return None
    if "scale" not in spec:
        if isinstance(raw, float) and raw.is_integer():
            return int(raw)
        return round(raw, 2) if isinstance(raw, float) else raw
    p_min, p_max = spec["min"], spec["max"]
    r_min, r_max = spec["scale"]
    ratio = (float(raw) - r_min) / (r_max - r_min)
    val = p_min + ratio * (p_max - p_min)
    val = max(p_min, min(p_max, val))
    if _is_int(spec.get("step", 1)):
        return int(round(val))
    return round(val, 2)


def _read_value(prop_rows, did, spec):
    row = prop_rows.get((did, spec["siid"], spec["piid"]))
    if not row or row.get("code", 0) != 0:
        return None, False
    return row.get("value"), True


def _apply_client_timeouts(client, timeout=(3, 5)):
    """Ensure underlying mijiaAPI HTTP requests never stall without a socket timeout."""

    def wrap_session(sess):
        if sess is None or getattr(sess, "_julong_timeout_wrapped", False):
            return
        orig_request = sess.request

        def timed_request(method, url, **kwargs):
            kwargs.setdefault("timeout", timeout)
            return orig_request(method, url, **kwargs)

        sess.request = timed_request
        sess._julong_timeout_wrapped = True

    wrap_session(getattr(client, "session", None))
    orig_init = getattr(client, "_init_session", None)
    if callable(orig_init) and not getattr(orig_init, "_julong_timeout_wrapped", False):
        def wrapped_init(*args, **kwargs):
            res = orig_init(*args, **kwargs)
            wrap_session(getattr(client, "session", None))
            return res

        wrapped_init._julong_timeout_wrapped = True
        client._init_session = wrapped_init

    try:
        import mijiaAPI.apis as _mijia_apis

        req_mod = getattr(_mijia_apis, "requests", None)
        if req_mod is not None and not getattr(req_mod, "_julong_get_wrapped", False):
            orig_get = req_mod.get

            def timed_get(url, **kwargs):
                kwargs.setdefault("timeout", timeout)
                return orig_get(url, **kwargs)

            req_mod.get = timed_get
            req_mod._julong_get_wrapped = True
    except Exception:
        pass
    return client


def _load_mijia_client(auth_path):
    path = Path(auth_path)
    if not path.is_file():
        raise ValueError("请先扫码登录米家账号（缺少认证文件）")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError("米家认证文件无法读取，请重新扫码登录") from exc
    if not isinstance(data, dict) or any(not data.get(k) for k in REQUIRED_AUTH_KEYS):
        raise ValueError("米家认证文件无效，请重新运行扫码登录")
    from mijiaAPI import mijiaAPI

    return _apply_client_timeouts(mijiaAPI(auth_data_path=str(path)))


def _classify_exception(exc):
    if isinstance(exc, ControlError):
        return exc
    name = type(exc).__name__
    msg = str(exc)
    lower = msg.lower()
    code = getattr(exc, "code", None)
    resp = getattr(exc, "response", None)
    status = getattr(resp, "status_code", None)

    if name == "LoginError" or status in (401, 403) or code in (401, -10020, -10030):
        return ControlError("米家登录凭据已失效，请重新运行扫码登录")
    if status == 429 or code in (429, -429) or "429" in lower or "too many" in lower or "频繁" in msg:
        return ControlError("米家云端请求过于频繁，请稍后再试")
    if name == "APIError":
        if any(tok in lower for tok in ("401", "token", "auth", "未授权", "登录")):
            return ControlError("米家登录凭据已失效，请重新运行扫码登录")
        return ControlError(f"米家云端请求失败（{msg}）")
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)) or "request" in type(exc).__module__.lower():
        return NoResponse("无法连接米家云端，请检查网络")
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return ControlError("米家云端返回异常或登录状态失效，请检查网络或重新扫码登录")
    return ControlError(f"米家云端请求失败（{msg}）")


class MijiaDirect:
    mode = "live"
    provider = "mijia"

    def __init__(
        self,
        auth_path,
        mapping,
        *,
        client=None,
        map_path=None,
        catalog_path=None,
        monitor_path=None,
        spec_cache_dir=None,
        spec_fetcher=None,
        cache_ttl=6.0,
        device_list_ttl=60.0,
        sleep_fn=time.sleep,
        clock_fn=time.monotonic,
    ):
        self.mapping = normalize_mapping(mapping, allow_empty=True)
        self.monitor_config = {}
        self.monitor_rows = {}
        self.monitor_router_did = None
        self.monitor_router = None
        self._router_telemetry = {}
        self._prop_cache_wall_time = None
        self.map_path = Path(map_path) if map_path else None
        self.catalog_path = Path(catalog_path) if catalog_path else None
        self.monitor_path = Path(monitor_path) if monitor_path else None
        self.spec_cache_dir = Path(spec_cache_dir) if spec_cache_dir else None
        self._spec_fetcher = spec_fetcher
        self.cache_ttl = float(cache_ttl)
        self.device_list_ttl = float(device_list_ttl)
        self._sleep = sleep_fn
        self._clock = clock_fn
        self._device_cache = None
        self._prop_cache = None
        self._catalog = None
        self.client = client if client is not None else _load_mijia_client(auth_path)
        self._load_monitor_binding()

    def _load_disk_catalog(self):
        if self._catalog is not None:
            return self._catalog
        if self.catalog_path and self.catalog_path.is_file():
            try:
                loaded = json.loads(self.catalog_path.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict) and isinstance(loaded.get("catalog"), list):
                    self._catalog = loaded
                    return loaded
            except (OSError, ValueError):
                pass
        return None

    def _router_candidates(self, allow_cloud=False):
        doc = self._load_or_sync_catalog() if allow_cloud else self._load_disk_catalog()
        device_idx = self._device_cache[1] if self._device_cache is not None else {}
        by_did = {}
        for raw in (doc or {}).get("catalog", []):
            if not raw.get("supported") or raw.get("kind") != "router":
                continue
            did = raw.get("did")
            telemetry = _extract_router_telemetry(raw.get("props"))
            if not did or not telemetry:
                continue
            live_dev = device_idx.get(did)
            caps = [telemetry[k]["label"] for k in ("download", "upload", "clients") if k in telemetry]
            by_did[did] = {
                "did": did,
                "name": raw.get("device_name") or raw.get("default_name") or did,
                "model": raw.get("model", ""),
                "home": raw.get("home", ""),
                "mijia_room": raw.get("mijia_room", ""),
                "online": bool(live_dev.get("isOnline")) if isinstance(live_dev, dict) else bool(raw.get("online")),
                "caps": caps,
                "_telemetry": telemetry,
            }
        for entry in self.mapping.values():
            if entry.get("kind") != "router":
                continue
            did = entry["did"]
            if did in by_did:
                continue
            telemetry = _extract_router_telemetry(entry.get("props"))
            if not telemetry:
                continue
            live_dev = device_idx.get(did)
            caps = [telemetry[k]["label"] for k in ("download", "upload", "clients") if k in telemetry]
            by_did[did] = {
                "did": did,
                "name": entry.get("device_name") or entry.get("name") or did,
                "model": entry.get("model", ""),
                "home": "",
                "mijia_room": ROOM_LABELS.get(entry.get("room"), entry.get("room", "")),
                "online": bool(live_dev.get("isOnline")) if isinstance(live_dev, dict) else True,
                "caps": caps,
                "_telemetry": telemetry,
            }
        return sorted(by_did.values(), key=lambda r: (not r["online"], str(r["name"])))

    def _sync_router_monitor_config(self, allow_cloud=False):
        if not self.monitor_router_did:
            self.monitor_config = {}
            self.monitor_rows = {}
            self.monitor_router = None
            self._router_telemetry = {}
            return
        match = next(
            (r for r in self._router_candidates(allow_cloud=allow_cloud) if r["did"] == self.monitor_router_did),
            None,
        )
        if not match:
            self.monitor_config = {}
            self.monitor_rows = {}
            self.monitor_router = None
            self._router_telemetry = {}
            return
        self._router_telemetry = dict(match["_telemetry"])
        self.monitor_router = {"did": match["did"], "name": match["name"], "model": match["model"]}
        cfg = {"wan": "binary_sensor.mijia_router_wan"}
        for key in ("download", "upload", "clients"):
            if key in self._router_telemetry:
                cfg[key] = f"sensor.mijia_router_{key}"
        self.monitor_config = cfg

    def _load_monitor_binding(self):
        if not self.monitor_path or not self.monitor_path.is_file():
            return
        try:
            loaded = json.loads(self.monitor_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return
        if isinstance(loaded, dict):
            did = loaded.get("router_did")
            if isinstance(did, str) and did.strip():
                self.monitor_router_did = did.strip()
                self._sync_router_monitor_config(allow_cloud=False)

    def _call_api(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            raise _classify_exception(exc) from exc

    def _ensure_auth(self):
        auth_data = getattr(self.client, "auth_data", None)
        if auth_data is not None and isinstance(auth_data, dict):
            if any(not auth_data.get(k) for k in REQUIRED_AUTH_KEYS):
                raise ControlError("米家登录凭据已失效，请重新运行扫码登录")

    def _resolve_device_name(self, entry):
        name = entry.get("device_name")
        if isinstance(name, str) and name.strip():
            return name.strip()
        did = entry["did"]
        if isinstance(self._catalog, dict):
            for cat in self._catalog.get("catalog") or []:
                if cat.get("did") == did and isinstance(cat.get("device_name"), str) and cat["device_name"].strip():
                    return cat["device_name"].strip()
        if self._device_cache is not None:
            dev = self._device_cache[1].get(did)
            if isinstance(dev, dict) and isinstance(dev.get("name"), str) and dev["name"].strip():
                return dev["name"].strip()
        return str(entry["name"]).split(" · ")[0]

    def _slot_meta(self, key, entry=None):
        if entry is not None:
            return {
                "id": key,
                "did": entry["did"],
                "deviceName": self._resolve_device_name(entry),
                "room": entry["room"],
                "kind": entry["kind"],
                "name": entry["name"],
                "pin": entry["pin"] if "pin" in entry else (entry["kind"] != "sensor"),
                "anchor": list(entry["anchor"]) if entry.get("anchor") else None,
                "on": None,
                "value": None,
                "unit": "",
            }
        return SLOTS[key]

    def fallback_states(self):
        result = {
            key: unavailable(self._slot_meta(key, self.mapping.get(key)), key in self.mapping)
            for key in SLOTS
        }
        for key, entry in self.mapping.items():
            if key not in result:
                result[key] = unavailable(self._slot_meta(key, entry), True)
        return result

    def _device_index(self):
        now = self._clock()
        if (
            self._device_cache is not None
            and self.device_list_ttl > 0
            and now - self._device_cache[0] < self.device_list_ttl
        ):
            return self._device_cache[1]
        devices = self._call_api(self.client.get_devices_list)
        if not isinstance(devices, list):
            raise ControlError("米家返回的设备列表格式有误")
        index = {d["did"]: d for d in devices if isinstance(d, dict) and isinstance(d.get("did"), str)}
        missing = any(entry["did"] not in index for entry in self.mapping.values())
        if self.monitor_router_did and self.monitor_router_did not in index:
            missing = True
        if missing and hasattr(self.client, "get_shared_devices_list"):
            shared = self._call_api(self.client.get_shared_devices_list)
            if isinstance(shared, list):
                for d in shared:
                    if isinstance(d, dict) and isinstance(d.get("did"), str) and d["did"] not in index:
                        index[d["did"]] = d
        self._device_cache = (now, index)
        return index

    def _fetch_props(self, query_params):
        if not query_params:
            return {}
        rows = {}
        for idx in range(0, len(query_params), 15):
            chunk = query_params[idx : idx + 15]
            raw_rows = self._call_api(self.client.get_devices_prop, chunk)
            if isinstance(raw_rows, dict):
                raw_rows = [raw_rows]
            if not isinstance(raw_rows, list):
                raise ControlError("米家返回的属性格式有误")
            for row in raw_rows:
                if isinstance(row, dict) and "did" in row and "siid" in row and "piid" in row:
                    rows[(row["did"], row["siid"], row["piid"])] = row
        return rows

    def _read_params_for_keys(self, keys):
        seen = set()
        params = []

        def add_spec(did, spec):
            endpoint = (did, spec["siid"], spec["piid"])
            if endpoint not in seen:
                seen.add(endpoint)
                params.append({"did": did, "siid": spec["siid"], "piid": spec["piid"]})

        for key in keys:
            entry = self.mapping[key]
            did, kind, props = entry["did"], entry["kind"], entry["props"]
            for p_name, spec in props.items():
                if p_name == "motor":
                    continue
                if kind == "cover" and p_name == "level" and "current_level" in props:
                    continue
                if p_name == "extra":
                    for cspec in spec.values():
                        if cspec.get("readable", True):
                            add_spec(did, cspec)
                    continue
                if p_name == "metrics":
                    for mspec in spec.values():
                        add_spec(did, mspec)
                    continue
                add_spec(did, spec)
        return params

    def _read_params_for_target(self, key, action, value):
        entry = self.mapping[key]
        did, kind, props = entry["did"], entry["kind"], entry["props"]
        specs = []
        if action == "set_prop" and isinstance(value, dict):
            cspec = (props.get("extra") or {}).get(value.get("prop"))
            if not cspec or not cspec.get("readable", True):
                return []
            specs.append(cspec)
            if "on" in props:
                specs.append(props["on"])
        elif action in ("on", "off") and "on" in props:
            specs.append(props["on"])
            if kind == "climate" and "mode" in props:
                specs.append(props["mode"])
        elif action == "mode" and "fan_level" in props:
            specs.append(props["fan_level"])
            if "on" in props:
                specs.append(props["on"])
        elif action == "level":
            pos = props.get("current_level") or props.get("level")
            if pos:
                specs.append(pos)
            if "on" in props:
                specs.append(props["on"])
        elif action in ("open", "close"):
            pos = props.get("current_level") or props.get("level")
            if pos:
                specs.append(pos)
        elif action in ("indicator_on", "indicator_off") and "indicator" in props:
            specs.append(props["indicator"])
            if "on" in props:
                specs.append(props["on"])
        elif action in ("alarm_on", "alarm_off") and "alarm" in props:
            specs.append(props["alarm"])
            if "on" in props:
                specs.append(props["on"])
        else:
            return self._read_params_for_keys([key])

        seen = set()
        params = []
        for spec in specs:
            ep = (did, spec["siid"], spec["piid"])
            if ep not in seen:
                seen.add(ep)
                params.append({"did": did, "siid": spec["siid"], "piid": spec["piid"]})
        return params

    def _prop_index(self, online_keys, extra_params=None):
        now = self._clock()
        if (
            self._prop_cache is not None
            and self.cache_ttl > 0
            and now - self._prop_cache[0] < self.cache_ttl
        ):
            return self._prop_cache[1]

        params = self._read_params_for_keys(online_keys)
        if extra_params:
            seen = {(p["did"], p["siid"], p["piid"]) for p in params}
            for p in extra_params:
                ep = (p["did"], p["siid"], p["piid"])
                if ep not in seen:
                    seen.add(ep)
                    params.append(p)
        rows = self._fetch_props(params)
        self._prop_cache = (now, rows)
        self._prop_cache_wall_time = time.time()
        return rows

    def _attach_runtime_extras(self, d, did, props, prop_rows):
        controls = []
        for ctrl_id, cspec in (props.get("extra") or {}).items():
            cur_val = None
            if cspec.get("readable", True):
                raw_v, ok_v = _read_value(prop_rows, did, cspec)
                if ok_v:
                    if cspec["type"] == "range" and number(raw_v):
                        cur_val = _raw_to_panel(cspec, raw_v)
                    else:
                        cur_val = raw_v
            ctrl = {
                "id": ctrl_id,
                "label": cspec["label"],
                "type": cspec["type"],
                "value": cur_val,
                "readable": bool(cspec.get("readable", True)),
                "requiresOn": bool(cspec.get("requires_on", False)),
            }
            if cspec["type"] == "range":
                ctrl.update(min=cspec["min"], max=cspec["max"], step=cspec["step"], unit=cspec.get("unit", ""))
            elif cspec["type"] == "enum":
                ctrl["options"] = [dict(opt) for opt in cspec["options"]]
            controls.append(ctrl)
        if controls:
            d["controls"] = controls
            if "set_prop" not in d["cap"]:
                d["cap"].append("set_prop")

        metrics = []
        for m_id, mspec in (props.get("metrics") or {}).items():
            raw_v, ok_v = _read_value(prop_rows, did, mspec)
            if not ok_v or raw_v is None:
                continue
            unit = mspec.get("unit", "")
            if "map" in mspec:
                val = mspec["map"].get(str(raw_v), mspec["map"].get(str(raw_v).lower(), raw_v))
                if isinstance(val, str) and not str(raw_v).isdigit():
                    unit = ""
                elif isinstance(val, str):
                    unit = ""
            elif isinstance(raw_v, bool):
                val = "是" if raw_v else "否"
                unit = ""
            elif number(raw_v):
                val = _raw_to_panel(mspec, raw_v)
            else:
                val = raw_v
            metrics.append({"id": m_id, "label": mspec["label"], "value": val, "unit": unit})
        if metrics:
            d["metrics"] = metrics

    def _build_device(self, key, prop_rows):
        entry = self.mapping[key]
        slot = self._slot_meta(key, entry)
        did, kind, props = entry["did"], entry["kind"], entry["props"]
        d = unavailable(slot, True)

        if kind == "light":
            raw_on, ok = _read_value(prop_rows, did, props["on"])
            if not ok or not isinstance(raw_on, bool):
                return d
            d.update(online=True, on=raw_on, state="on" if raw_on else "off", cap=["on", "off"], min=1, max=100, step=1)
            if "level" in props:
                d["cap"].append("level")
                raw_lvl, ok_lvl = _read_value(prop_rows, did, props["level"])
                val = _raw_to_panel(props["level"], raw_lvl) if ok_lvl else None
                d.update(value=val, unit=props["level"].get("unit", "%"))
            self._attach_runtime_extras(d, did, props, prop_rows)
            return d

        if kind == "switch":
            raw_on, ok = _read_value(prop_rows, did, props["on"])
            if not ok or not isinstance(raw_on, bool):
                return d
            d.update(online=True, on=raw_on, state="on" if raw_on else "off", cap=["on", "off"], min=0, max=100, step=1)
            self._attach_runtime_extras(d, did, props, prop_rows)
            return d

        if kind in ("camera", "speaker", "router"):
            if "on" in props:
                raw_on, ok = _read_value(prop_rows, did, props["on"])
                if not ok or not isinstance(raw_on, bool):
                    return d
                d.update(online=True, on=raw_on, state="on" if raw_on else "off", cap=["on", "off"], min=0, max=100, step=1)
            else:
                readable_specs = [
                    *[cs for cs in (props.get("extra") or {}).values() if cs.get("readable", True)],
                    *(props.get("metrics") or {}).values(),
                ]
                any_ok = not readable_specs or any(_read_value(prop_rows, did, sp)[1] for sp in readable_specs)
                if not any_ok:
                    return d
                d.update(online=True, on=None, state="available", cap=[], min=0, max=100, step=1)
            self._attach_runtime_extras(d, did, props, prop_rows)
            return d

        if kind == "cover":
            has_level = "level" in props
            cap = ["open", "close", "level"] if has_level else ["open", "close"]
            pos_spec = props.get("current_level") or props.get("level")
            pos_val = None
            if pos_spec is not None:
                raw_pos, ok_pos = _read_value(prop_rows, did, pos_spec)
                if ok_pos and number(raw_pos):
                    pos_val = _raw_to_panel(pos_spec, raw_pos)
                elif not has_level and "motor" not in props:
                    return d
            if has_level:
                lvl = props["level"]
                d.update(min=lvl["min"], max=lvl["max"], step=lvl["step"], unit=lvl.get("unit", "%"))
            else:
                d.update(min=0, max=100, step=1, unit="%")
            d.update(
                online=True,
                cap=cap,
                value=pos_val,
                on=None if pos_val is None else (pos_val > 0),
                state="available" if pos_val is None else ("open" if pos_val > 0 else "closed"),
            )
            self._attach_runtime_extras(d, did, props, prop_rows)
            return d

        if kind == "climate":
            raw_on, ok = _read_value(prop_rows, did, props["on"])
            if not ok or not isinstance(raw_on, bool):
                return d
            state = "off"
            if raw_on:
                state = "on"
                if "mode" in props:
                    raw_mode, ok_mode = _read_value(prop_rows, did, props["mode"])
                    if ok_mode and raw_mode is not None and "map" in props["mode"]:
                        state = props["mode"]["map"].get(str(raw_mode), "on")
            d.update(online=True, on=raw_on, state=state, cap=["on", "off"], min=0, max=100, step=1)
            if "level" in props:
                lvl = props["level"]
                d["cap"].append("level")
                raw_temp, ok_temp = _read_value(prop_rows, did, lvl)
                val = _raw_to_panel(lvl, raw_temp) if ok_temp else None
                d.update(min=lvl["min"], max=lvl["max"], step=lvl["step"], value=val, unit=lvl.get("unit", "°C"))
            self._attach_runtime_extras(d, did, props, prop_rows)
            return d

        if kind == "humidifier":
            raw_on, ok = _read_value(prop_rows, did, props["on"])
            if not ok or not isinstance(raw_on, bool):
                return d
            d.update(online=True, on=raw_on, state="on" if raw_on else "off", cap=["on", "off"], min=0, max=100, step=1)
            if "fan_level" in props:
                fl = props["fan_level"]
                d["cap"].append("mode")
                d["modes"] = [dict(opt) for opt in fl["options"]]
                raw_mode, ok_mode = _read_value(prop_rows, did, fl)
                if ok_mode and _is_int(raw_mode):
                    d["mode"] = raw_mode
                    label = next((opt["label"] for opt in fl["options"] if opt["value"] == raw_mode), None)
                    if raw_on and label:
                        d["modeLabel"] = label
                else:
                    d["mode"] = None
            if "level" in props:
                lvl = props["level"]
                d["cap"].append("level")
                raw_lvl, ok_lvl = _read_value(prop_rows, did, lvl)
                val = _raw_to_panel(lvl, raw_lvl) if ok_lvl else None
                d.update(min=lvl["min"], max=lvl["max"], step=lvl["step"], value=val, unit=lvl.get("unit", "%"))
            if "indicator" in props:
                d["cap"].extend(["indicator_on", "indicator_off"])
                raw_ind, ok_ind = _read_value(prop_rows, did, props["indicator"])
                d["indicator"] = raw_ind if (ok_ind and isinstance(raw_ind, bool)) else None
            if "alarm" in props:
                d["cap"].extend(["alarm_on", "alarm_off"])
                raw_alm, ok_alm = _read_value(prop_rows, did, props["alarm"])
                d["alarm"] = raw_alm if (ok_alm and isinstance(raw_alm, bool)) else None
            for prop_key, out_key in (
                ("humidity", "humidity"),
                ("temperature", "temperature"),
                ("filter_life", "filterLife"),
                ("water_level", "waterLevel"),
            ):
                if prop_key in props:
                    raw_v, ok_v = _read_value(prop_rows, did, props[prop_key])
                    if ok_v and number(raw_v):
                        d[out_key] = _raw_to_panel(props[prop_key], raw_v)
            if "water_shortage" in props:
                raw_ws, ok_ws = _read_value(prop_rows, did, props["water_shortage"])
                if ok_ws and isinstance(raw_ws, bool):
                    d["waterShortage"] = raw_ws
            self._attach_runtime_extras(d, did, props, prop_rows)
            return d

        if kind == "sensor":
            raw_val, ok = _read_value(prop_rows, did, props["value"])
            if not ok or raw_val is None:
                return d
            val = _raw_to_panel(props["value"], raw_val) if number(raw_val) else raw_val
            d.update(online=True, state="available", value=val, unit=props["value"].get("unit", ""))
            self._attach_runtime_extras(d, did, props, prop_rows)
            return d

        return d

    def _update_monitor_rows(self, devices, prop_rows):
        if not self.monitor_router_did:
            self.monitor_rows = {}
            return
        if not self.monitor_config:
            self._sync_router_monitor_config(allow_cloud=False)
        if not self.monitor_config:
            self.monitor_rows = {}
            return
        did = self.monitor_router_did
        router_dev = devices.get(did)
        is_online = bool(router_dev and router_dev.get("isOnline"))
        if isinstance(router_dev, dict) and isinstance(router_dev.get("name"), str) and router_dev["name"].strip():
            if self.monitor_router is not None:
                self.monitor_router["name"] = router_dev["name"].strip()
        rows = {self.monitor_config["wan"]: {"state": "on" if is_online else "off"}}
        if is_online:
            poll_now = self._prop_cache_wall_time or time.time()
            for key, spec in self._router_telemetry.items():
                entity_id = self.monitor_config.get(key)
                if not entity_id:
                    continue
                row = prop_rows.get((did, spec["siid"], spec["piid"]))
                if not row or row.get("code", 0) != 0:
                    continue
                val = row.get("value")
                if not number(val):
                    continue
                raw_ts = row.get("updateTime")
                if number(raw_ts) and -5 <= poll_now - float(raw_ts) <= 150:
                    stamp = float(raw_ts)
                else:
                    stamp = poll_now
                rows[entity_id] = {
                    "state": str(val),
                    "attributes": {"unit_of_measurement": spec.get("unit", "")},
                    "last_reported": datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                }
        self.monitor_rows = rows

    def states(self):
        self._ensure_auth()
        devices = self._device_index()
        online_keys = [
            key
            for key, entry in self.mapping.items()
            if (dev := devices.get(entry["did"])) is not None and bool(dev.get("isOnline"))
        ]
        router_params = []
        if self.monitor_router_did:
            if not self._router_telemetry:
                self._sync_router_monitor_config(allow_cloud=False)
            router_dev = devices.get(self.monitor_router_did)
            if router_dev and router_dev.get("isOnline"):
                for spec in self._router_telemetry.values():
                    router_params.append({"did": self.monitor_router_did, "siid": spec["siid"], "piid": spec["piid"]})
        prop_rows = self._prop_index(online_keys, extra_params=router_params)
        self._update_monitor_rows(devices, prop_rows)

        result = {}
        for key, slot in SLOTS.items():
            if key not in self.mapping:
                result[key] = unavailable(slot, False)
            elif key not in online_keys:
                result[key] = unavailable(self._slot_meta(key, self.mapping[key]), True)
            else:
                result[key] = self._build_device(key, prop_rows)
        for key, entry in self.mapping.items():
            if key in result:
                continue
            if key not in online_keys:
                result[key] = unavailable(self._slot_meta(key, entry), True)
            else:
                result[key] = self._build_device(key, prop_rows)
        return result

    def _load_or_sync_catalog(self):
        if self._catalog is not None:
            return self._catalog
        if self.catalog_path and self.catalog_path.is_file():
            try:
                loaded = json.loads(self.catalog_path.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict) and isinstance(loaded.get("catalog"), list):
                    self._catalog = loaded
                    return loaded
            except (OSError, ValueError):
                pass
        return self._refresh_catalog()

    def _refresh_catalog(self):
        self._ensure_auth()
        catalog = self._call_api(
            discover_catalog,
            self.client,
            cache_dir=self.spec_cache_dir,
            spec_fetcher=self._spec_fetcher,
        )
        self._catalog = catalog
        self._device_cache = None
        self._prop_cache = None
        if self.catalog_path is not None:
            _atomic_write_json(self.catalog_path, catalog)
        return catalog

    def get_settings(self):
        catalog_doc = self._load_or_sync_catalog()
        by_id = dict(self.mapping)
        by_sig = {}
        for mid, entry in self.mapping.items():
            sig = _primary_signature(entry["did"], entry["kind"], entry["props"])
            if sig is not None:
                by_sig[sig] = (mid, entry)

        items = []
        for raw in catalog_doc.get("catalog", []):
            item = {
                "key": raw["key"],
                "did": raw["did"],
                "device_name": raw.get("device_name", raw["default_name"]),
                "default_name": raw["default_name"],
                "model": raw.get("model", ""),
                "home": raw.get("home", ""),
                "mijia_room": raw.get("mijia_room", ""),
                "online": bool(raw.get("online")),
                "supported": bool(raw.get("supported")),
            }
            if raw.get("device_note"):
                item["device_note"] = raw["device_note"]
            if not item["supported"]:
                item["reason"] = raw.get("reason", "暂不支持映射")
                item["enabled"] = False
                items.append(item)
                continue

            item["kind"] = raw["kind"]
            item["allowed_kinds"] = list(raw.get("allowed_kinds") or [raw["kind"]])
            item["cap_labels"] = list(raw.get("cap_labels") or [])
            norm_props = _parse_props_dict(raw["props"], raw["kind"], raw["key"])
            sig = _primary_signature(raw["did"], raw["kind"], norm_props)

            matched = None
            if raw["key"] in by_id and by_id[raw["key"]]["did"] == raw["did"]:
                matched = (raw["key"], by_id[raw["key"]])
            elif sig is not None and sig in by_sig:
                matched = by_sig[sig]

            if matched is not None:
                mid, entry = matched
                item.update(
                    enabled=True,
                    mapped_id=mid,
                    mapped_name=entry["name"],
                    mapped_room=entry["room"],
                    mapped_kind=entry["kind"],
                    mapped_pin=entry["pin"] if "pin" in entry else (entry["kind"] != "sensor"),
                    mapped_anchor=list(entry["anchor"]) if entry.get("anchor") else None,
                )
            else:
                item.update(
                    enabled=False,
                    mapped_id="",
                    mapped_name=raw["default_name"],
                    mapped_room=_suggest_room(raw.get("mijia_room", ""), raw["default_name"], raw["kind"]),
                    mapped_kind=raw["kind"],
                    mapped_pin=raw["kind"] != "sensor",
                    mapped_anchor=None,
                )
            items.append(item)

        return {
            "synced_at": catalog_doc.get("synced_at", 0),
            "homes": catalog_doc.get("homes", []),
            "rooms": [{"id": r, "name": ROOM_LABELS[r]} for r in VALID_ROOMS],
            "items": items,
        }

    def sync_catalog(self):
        self._refresh_catalog()
        if self.monitor_router_did:
            self._sync_router_monitor_config(allow_cloud=False)
        return self.get_settings()

    def get_monitor_settings(self):
        candidates = self._router_candidates(allow_cloud=True)
        routers = [{k: v for k, v in r.items() if k != "_telemetry"} for r in candidates]
        return {
            "router_did": self.monitor_router_did or "",
            "routers": routers,
        }

    def save_monitor_settings(self, router_did):
        if router_did is None:
            clean_did = ""
        elif isinstance(router_did, str):
            clean_did = router_did.strip()
        else:
            raise ValueError("router_did 必须为字符串或空值")
        if clean_did:
            candidates = self._router_candidates(allow_cloud=True)
            if not any(r["did"] == clean_did for r in candidates):
                raise ValueError("未找到可用的小米路由器")
        self.monitor_router_did = clean_did or None
        self._sync_router_monitor_config(allow_cloud=False)
        self._prop_cache = None
        if self.monitor_path is not None:
            _atomic_write_json(self.monitor_path, {"router_did": self.monitor_router_did or ""})
        return {"ok": True, **self.get_monitor_settings()}

    def save_mappings(self, items):
        if not isinstance(items, list):
            raise ValueError("设备映射参数必须为列表")

        catalog_doc = self._load_or_sync_catalog()
        by_key = {entry["key"]: entry for entry in catalog_doc.get("catalog", [])}

        # Track existing signature -> mapped_id so unchanged built-in slots keep their slot ID.
        existing_sig = {}
        for mid, entry in self.mapping.items():
            sig = _primary_signature(entry["did"], entry["kind"], entry["props"])
            if sig is not None:
                existing_sig[sig] = mid

        new_mapping = {}
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("设备映射项格式有误")
            if item.get("enabled") is False:
                continue
            key = item.get("key")
            if not isinstance(key, str) or key not in by_key:
                raise ValueError(f"未找到米家设备条目: {key}")
            cat = by_key[key]
            if not cat.get("supported"):
                raise ValueError(f"设备 {cat.get('default_name', key)} 暂不支持接入主面板")

            room = item.get("room")
            if room not in VALID_ROOMS:
                raise ValueError(f"目标房间无效: {room}")
            name = item.get("name")
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
                raise ValueError("设备名称须为 1–60 个字符")
            kind = item.get("kind", cat["kind"])
            allowed_kinds = cat.get("allowed_kinds") or [cat["kind"]]
            if kind not in allowed_kinds:
                raise ValueError(f"设备 {name.strip()} 不支持切换为 {kind} 类型")

            norm_props = _parse_props_dict(cat["props"], cat["kind"], key)
            sig = _primary_signature(cat["did"], cat["kind"], norm_props)
            target_id = key
            prev_id = existing_sig.get(sig)
            if prev_id in SLOTS and room == SLOTS[prev_id]["room"] and kind == SLOTS[prev_id]["kind"]:
                target_id = prev_id
            if target_id in new_mapping:
                raise ValueError(f"设备映射 ID 重复: {target_id}")

            filtered_props = {p: v for p, v in cat["props"].items() if p in ALLOWED_PROPS[kind]}
            prev_entry = self.mapping.get(target_id) or (self.mapping.get(prev_id) if prev_id else None)
            if "pin" in item:
                if not isinstance(item["pin"], bool):
                    raise ValueError(f"设备 {name.strip()} 的 pin 必须为布尔值")
                pin_val = item["pin"]
            elif prev_entry and "pin" in prev_entry:
                pin_val = prev_entry["pin"]
            else:
                pin_val = kind != "sensor"

            if "anchor" in item:
                anchor_val = _parse_anchor(item["anchor"], target_id)
            elif prev_entry and prev_entry.get("anchor"):
                anchor_val = list(prev_entry["anchor"])
            else:
                anchor_val = None

            mapped_entry = {
                "did": cat["did"],
                "name": name.strip(),
                "room": room,
                "kind": kind,
                **({"device_name": cat["device_name"]} if cat.get("device_name") else {}),
                "model": cat.get("model", ""),
                "pin": pin_val,
                "props": filtered_props,
            }
            if anchor_val is not None:
                mapped_entry["anchor"] = anchor_val
            new_mapping[target_id] = mapped_entry

        normalized = normalize_mapping(new_mapping, allow_empty=True)
        if self.map_path is not None:
            serialized = {mid: _serialize_entry(entry) for mid, entry in normalized.items()}
            _atomic_write_json(self.map_path, serialized)
        self.mapping = normalized
        self._prop_cache = None
        return {"ok": True, "count": len(normalized), "settings": self.get_settings()}

    def update_device_pin(self, device_id, *, pin=_UNSET, anchor=_UNSET):
        if not isinstance(device_id, str) or device_id not in self.mapping:
            raise ValueError(f"未找到已映射设备: {device_id}")
        raw_mapping = {mid: _serialize_entry(entry) for mid, entry in self.mapping.items()}
        target = dict(raw_mapping[device_id])
        if pin is not _UNSET:
            if not isinstance(pin, bool):
                raise ValueError("pin 必须为布尔值")
            target["pin"] = pin
        if anchor is not _UNSET:
            parsed = _parse_anchor(anchor, device_id)
            if parsed is None:
                target.pop("anchor", None)
            else:
                target["anchor"] = parsed
        raw_mapping[device_id] = target
        normalized = normalize_mapping(raw_mapping, allow_empty=True)
        if self.map_path is not None:
            serialized = {mid: _serialize_entry(entry) for mid, entry in normalized.items()}
            _atomic_write_json(self.map_path, serialized)
        self.mapping = normalized
        self._prop_cache = None
        updated = normalized[device_id]
        return {
            "ok": True,
            "id": device_id,
            "pin": updated["pin"] if "pin" in updated else (updated["kind"] != "sensor"),
            "anchor": list(updated["anchor"]) if updated.get("anchor") else None,
        }

    def _write_params(self, key, action, value):
        entry = self.mapping[key]
        did, kind, props = entry["did"], entry["kind"], entry["props"]

        def item(spec, val):
            return {"did": did, "siid": spec["siid"], "piid": spec["piid"], "value": val}

        if action == "set_prop" and isinstance(value, dict):
            cspec = (props.get("extra") or {}).get(value.get("prop"))
            if not cspec:
                raise ControlError("设备不支持此设置项")
            target = value.get("value")
            raw_val = _panel_to_raw(cspec, target) if cspec["type"] == "range" else target
            return [item(cspec, raw_val)]

        if kind == "light":
            if action in ("on", "off"):
                return [item(props["on"], action == "on")]
            return [item(props["on"], True), item(props["level"], _panel_to_raw(props["level"], value))]

        if kind in ("switch", "camera", "speaker", "router"):
            if action not in ("on", "off") or "on" not in props:
                raise ControlError("设备不支持主电源开关")
            return [item(props["on"], action == "on")]

        if kind == "cover":
            if action == "level":
                return [item(props["level"], _panel_to_raw(props["level"], value))]
            if "level" in props:
                target = 100 if action == "open" else 0
                return [item(props["level"], _panel_to_raw(props["level"], target))]
            motor = props["motor"]
            return [item(motor, motor[action])]

        if kind == "climate":
            if action == "off":
                return [item(props["on"], False)]
            if action == "on":
                params = [item(props["on"], True)]
                if "mode" in props:
                    params.append(item(props["mode"], props["mode"]["start"]))
                return params
            return [item(props["level"], _panel_to_raw(props["level"], value))]

        if kind == "humidifier":
            if action in ("on", "off"):
                return [item(props["on"], action == "on")]
            if action == "mode":
                return [item(props["fan_level"], value)]
            if action == "level":
                return [item(props["level"], _panel_to_raw(props["level"], value))]
            if action in ("indicator_on", "indicator_off"):
                return [item(props["indicator"], action == "indicator_on")]
            if action in ("alarm_on", "alarm_off"):
                return [item(props["alarm"], action == "alarm_on")]

        raise ControlError("设备不支持此操作")

    def _matches_readback(self, actual, kind, action, value):
        if not actual["online"]:
            return False
        if action == "set_prop" and isinstance(value, dict):
            prop_id = value.get("prop")
            target = value.get("value")
            ctrl = next((c for c in (actual.get("controls") or []) if c.get("id") == prop_id), None)
            if not ctrl:
                return False
            if not ctrl.get("readable", True):
                return True
            cur = ctrl.get("value")
            if ctrl.get("type") == "range":
                return number(cur) and abs(cur - target) <= 0.001
            return cur == target
        if action in ("on", "off"):
            return actual["on"] == (action == "on")
        if action == "mode":
            return actual.get("mode") == value and bool(actual["on"])
        if action in ("indicator_on", "indicator_off"):
            return actual.get("indicator") == (action == "indicator_on")
        if action in ("alarm_on", "alarm_off"):
            return actual.get("alarm") == (action == "alarm_on")
        if action in ("open", "close"):
            target = 100 if action == "open" else 0
            return actual["value"] is not None and abs(actual["value"] - target) <= 1
        tolerance = 1 if kind in ("light", "cover") else 0.001
        return (
            number(actual["value"])
            and abs(actual["value"] - value) <= tolerance
            and (kind not in ("light", "humidifier") or bool(actual["on"]))
        )

    def execute(self, d, action, value):
        self._ensure_auth()
        key, kind = d["id"], d["kind"]
        params = self._write_params(key, action, value)
        self._prop_cache = None
        try:
            res = self._call_api(
                self.client.set_devices_prop,
                params[0] if len(params) == 1 else params,
            )
        except NoResponse:
            return "pending", "未取得调用回执，请同步核对"

        rets = [res] if isinstance(res, dict) else list(res or [])
        for ret in rets:
            code = ret.get("code", 0)
            if code not in (0, 1):
                detail = ret.get("message") or f"错误码 {code}"
                raise ControlError(f"米家设备执行失败（{detail}）")

        queued_only = any(ret.get("code", 0) == 1 for ret in rets)
        read_params = self._read_params_for_target(key, action, value)
        if not read_params:
            return ("pending", "已发送，等待设备反馈") if queued_only else ("confirmed", "已执行")

        for attempt in range(3):
            if attempt:
                self._sleep(0.35)
            try:
                rows = self._fetch_props(read_params)
            except ControlError:
                break
            actual = self._build_device(key, rows)
            if not actual["online"]:
                break
            if self._matches_readback(actual, kind, action, value):
                self._prop_cache = None
                return "confirmed", "已回读"
        return "pending", "已发送，等待设备反馈"
