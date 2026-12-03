"""Exercise the Mijia direct adapter, spec discovery, live mapping, and HTTP API with mocks."""

import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from home import CATALOG, SCENES, Assistant, ControlError, Demo, Household
from mijia import MijiaDirect, _apply_client_timeouts, extract_endpoints, normalize_mapping
from server import make_server, tailscale_origin
from test_household import FakeHA, call, serve
from http.server import ThreadingHTTPServer


class LoginError(Exception):
    pass


class APIError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(f"code: {code}, message: {message}")


class FakeHTTPError(Exception):
    def __init__(self, status_code):
        class Resp:
            def __init__(self, code):
                self.status_code = code

        self.response = Resp(status_code)
        super().__init__(f"HTTP {status_code}")


RAW_SPECS = {
    "urn:miot-spec-v2:device:light:0000A001:yeelight-lamp1:1": {
        "services": [
            {
                "iid": 2,
                "type": "urn:miot-spec-v2:service:light:00007802:yeelight-lamp1:1",
                "properties": [
                    {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:yeelight-lamp1:1", "format": "bool", "access": ["read", "write"]},
                    {"iid": 2, "type": "urn:miot-spec-v2:property:brightness:0000000D:yeelight-lamp1:1", "format": "uint8", "access": ["read", "write"], "value-range": [1, 255, 1]},
                    {"iid": 3, "type": "urn:miot-spec-v2:property:color-temperature:0000000F:yeelight-lamp1:1", "format": "uint32", "access": ["read", "write"], "value-range": [2700, 6500, 1], "unit": "kelvin"},
                    {"iid": 4, "type": "urn:miot-spec-v2:property:mode:00000008:yeelight-lamp1:1", "format": "uint8", "access": ["write"], "value-list": [{"value": 0, "description": "Reading"}, {"value": 1, "description": "Computer"}]},
                ],
            }
        ]
    },
    "urn:miot-spec-v2:device:curtain:0000A00C:dooya-m1:1": {
        "services": [
            {
                "iid": 2,
                "type": "urn:miot-spec-v2:service:curtain:00007816:dooya-m1:1",
                "properties": [
                    {"iid": 1, "type": "urn:miot-spec-v2:property:motor-control:00000038:dooya-m1:1", "format": "uint8", "access": ["write"], "value-list": [{"value": 1, "description": "Open"}, {"value": 2, "description": "Close"}]},
                    {"iid": 2, "type": "urn:miot-spec-v2:property:target-position:0000003A:dooya-m1:1", "format": "uint8", "access": ["write"], "value-range": [0, 100, 1]},
                    {"iid": 3, "type": "urn:miot-spec-v2:property:current-position:00000039:dooya-m1:1", "format": "uint8", "access": ["read"], "value-range": [0, 100, 1]},
                ],
            }
        ]
    },
    "urn:miot-spec-v2:device:air-conditioner:0000A004:lumi-v2:1": {
        "services": [
            {
                "iid": 2,
                "type": "urn:miot-spec-v2:service:air-conditioner:0000780F:lumi-v2:1",
                "properties": [
                    {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:lumi-v2:1", "format": "bool", "access": ["read", "write"]},
                    {"iid": 2, "type": "urn:miot-spec-v2:property:mode:00000008:lumi-v2:1", "format": "uint8", "access": ["read", "write"], "value-list": [{"value": 0, "description": "Auto"}, {"value": 1, "description": "Cool"}, {"value": 3, "description": "Heat"}]},
                    {"iid": 3, "type": "urn:miot-spec-v2:property:target-temperature:00000021:lumi-v2:1", "format": "float", "access": ["read", "write"], "value-range": [17, 30, 1]},
                ],
            },
            {
                "iid": 3,
                "type": "urn:miot-spec-v2:service:fan-control:00007809:lumi-v2:1",
                "properties": [
                    {"iid": 1, "type": "urn:miot-spec-v2:property:fan-level:00000016:lumi-v2:1", "format": "uint8", "access": ["read", "write"], "value-list": [{"value": 0, "description": "Auto"}, {"value": 1, "description": "Low"}, {"value": 2, "description": "Medium"}, {"value": 3, "description": "High"}]},
                    {"iid": 2, "type": "urn:miot-spec-v2:property:vertical-swing:00000018:lumi-v2:1", "format": "bool", "access": ["read", "write"]},
                ],
            },
        ]
    },
    "urn:miot-spec-v2:device:outlet:0000A002:cuco-v3:2": {
        "services": [
            {"iid": 1, "type": "urn:miot-spec-v2:service:device-information:00007801:cuco-v3:1", "properties": []},
            {"iid": 2, "type": "urn:miot-spec-v2:service:switch:0000780C:cuco-v3:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:cuco-v3:1", "format": "bool", "access": ["read", "write", "notify"]},
                {"iid": 2, "type": "urn:miot-spec-v2:property:default-power-on-state:00000164:cuco-v3:1", "format": "uint8", "access": ["read", "write"], "value-range": [0, 2, 1]},
                {"iid": 3, "type": "urn:miot-spec-v2:property:fault:00000009:cuco-v3:1", "format": "uint8", "access": ["read"], "value-list": [{"value": 0, "description": "No Faults"}, {"value": 1, "description": "Over Temperature"}]},
            ]},
            {"iid": 7, "type": "urn:miot-spec-v2:service:physical-controls-locked:00007807:cuco-v3:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:physical-controls-locked:0000001D:cuco-v3:1", "format": "bool", "access": ["read", "write"]},
            ]},
            {"iid": 11, "type": "urn:miot-spec-v2:service:power-consumption:0000780E:cuco-v3:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:power-consumption:0000002F:cuco-v3:1", "format": "uint16", "access": ["read"], "value-range": [0, 65535, 1]},
                {"iid": 2, "type": "urn:miot-spec-v2:property:electric-power:00000066:cuco-v3:1", "format": "float", "access": ["read", "notify"], "unit": "watt"},
            ]},
            {"iid": 13, "type": "urn:miot-spec-v2:service:indicator-light:00007803:cuco-v3:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:cuco-v3:1", "format": "bool", "access": ["read", "write"]},
            ]},
            {"iid": 4, "type": "urn:cuco-spec:service:charging-protection:00007802:cuco-v3:1", "properties": [
                {"iid": 1, "type": "urn:cuco-spec:property:on:00000001:cuco-v3:1", "format": "bool", "access": ["read", "write"]},
                {"iid": 2, "type": "urn:cuco-spec:property:power:00000002:cuco-v3:1", "format": "uint8", "access": ["read", "write"], "value-range": [2, 10, 1]},
            ]},
            {"iid": 5, "type": "urn:cuco-spec:service:cycle:00007803:cuco-v3:1", "properties": [
                {"iid": 1, "type": "urn:cuco-spec:property:status:00000001:cuco-v3:1", "format": "bool", "access": ["read", "write"]},
                {"iid": 2, "type": "urn:cuco-spec:property:data-value:00000002:cuco-v3:1", "format": "string", "access": ["read", "write"]},
            ]},
            {"iid": 8, "type": "urn:cuco-spec:service:quick-countdown:00007805:cuco-v3:1", "properties": [
                {"iid": 1, "type": "urn:cuco-spec:property:on:00000001:cuco-v3:1", "format": "bool", "access": ["read", "write"]},
            ]},
            {"iid": 9, "type": "urn:cuco-spec:service:max-power-limit:00007806:cuco-v3:1", "properties": [
                {"iid": 1, "type": "urn:cuco-spec:property:on:00000001:cuco-v3:1", "format": "bool", "access": ["read", "write"]},
                {"iid": 2, "type": "urn:cuco-spec:property:power:00000002:cuco-v3:1", "format": "uint16", "access": ["read", "write"], "value-range": [1500, 2500, 100], "unit": "watt"},
            ]},
            {"iid": 12, "type": "urn:cuco-spec:service:on-off-count:00007804:cuco-v3:1", "properties": [
                {"iid": 2, "type": "urn:cuco-spec:property:temperature:00000002:cuco-v3:1", "format": "uint8", "access": ["read"], "unit": "celsius"},
            ]},
        ]
    },
    "urn:miot-spec-v2:device:outlet:0000A002:chuangmi-v1:1": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:switch:0000780C:chuangmi-v1:1", "description": "Power Switch Status", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:chuangmi-v1:1", "format": "bool", "access": ["read", "write"]},
            ]},
            {"iid": 3, "type": "urn:miot-spec-v2:service:switch:0000780C:chuangmi-v1:1", "description": "USB Switch Status", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:chuangmi-v1:1", "format": "bool", "access": ["read", "write"]},
            ]},
        ]
    },
    "urn:miot-spec-v2:device:camera:0000A01C:chuangmi-ipc009:1": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:camera-control:0000782F:chuangmi-ipc009:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:chuangmi-ipc009:1", "format": "bool", "access": ["read", "write"]},
                {"iid": 3, "type": "urn:miot-spec-v2:property:night-shot:00000057:chuangmi-ipc009:1", "format": "uint8", "access": ["read", "write"], "value-list": [{"value": 0, "description": "Off"}, {"value": 1, "description": "On"}, {"value": 2, "description": "Auto"}]},
            ]}
        ]
    },
    "urn:miot-spec-v2:device:camera:0000A01C:chuangmi-81ac1:3": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:camera-control:0000782F:chuangmi-81ac1:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:chuangmi-81ac1:1", "format": "bool", "access": ["read", "write"]},
                {"iid": 2, "type": "urn:miot-spec-v2:property:image-rollover:00000058:chuangmi-81ac1:1", "format": "uint16", "access": ["read", "write"], "value-range": [0, 180, 180]},
            ]},
            {"iid": 4, "type": "urn:miot-spec-v2:service:memory-card-management:0000784E:chuangmi-81ac1:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:status:00000007:chuangmi-81ac1:1", "format": "uint8", "access": ["read"], "value-list": [{"value": 0, "description": "Normal"}, {"value": 1, "description": "Non Existent"}]},
                {"iid": 6, "type": "urn:miot-spec-v2:property:remaining-recording-duration:0000018E:chuangmi-81ac1:1", "format": "uint32", "access": ["read"], "unit": "minutes"},
            ]},
            {"iid": 8, "type": "urn:miot-spec-v2:service:ai-detection:000078C8:chuangmi-81ac1:1", "properties": [
                {"iid": 22, "type": "urn:miot-spec-v2:property:detection-sensitivity:00000090:chuangmi-81ac1:1", "description": "Sound Detection Sensitivity", "format": "uint8", "access": ["read", "write"], "value-list": [{"value": 0, "description": "Low"}, {"value": 2, "description": "High"}]},
                {"iid": 23, "type": "urn:miot-spec-v2:property:detection-sensitivity:00000090:chuangmi-81ac1:1", "description": "Move Detection Sensitivity", "format": "uint8", "access": ["read", "write"], "value-list": [{"value": 0, "description": "Low"}, {"value": 2, "description": "High"}]},
            ]},
            {"iid": 9, "type": "urn:miot-spec-v2:service:p2p-stream:00007881:chuangmi-81ac1:1", "properties": [
                {"iid": 2, "type": "urn:miot-spec-v2:property:audio-codec:0000012B:chuangmi-81ac1:1", "format": "uint8", "access": ["read"]},
            ]},
        ]
    },
    "urn:miot-spec-v2:device:remote-control:0000A021:lumi-mcn001:1": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:battery:00007805:lumi-mcn001:1", "properties": [
                {"iid": 1003, "type": "urn:miot-spec-v2:property:battery-level:00000014:lumi-mcn001:1", "format": "uint8", "access": ["read"]},
            ]},
            {"iid": 3, "type": "urn:miot-spec-v2:service:switch-sensor-for-ble:000078B0:lumi-mcn001:1", "properties": [
                {"iid": 1020, "type": "urn:miot-spec-v2:property:mode:00000008:lumi-mcn001:1", "format": "uint8", "access": ["read"], "value-list": [{"value": 0, "description": "Multiple Click"}, {"value": 1, "description": "Quick Single Click"}]},
            ]},
        ]
    },
    "urn:miot-spec-v2:device:router:0000A036:xiaomi-rd08:1": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:router:00007864:xiaomi-rd08:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:download-speed:0000009E:xiaomi-rd08:1", "format": "uint32", "access": ["read"]},
                {"iid": 2, "type": "urn:miot-spec-v2:property:upload-speed:0000009F:xiaomi-rd08:1", "format": "uint32", "access": ["read"]},
                {"iid": 3, "type": "urn:miot-spec-v2:property:connected-device-number:000000A0:xiaomi-rd08:1", "format": "uint16", "access": ["read"]},
                {"iid": 20, "type": "urn:miot-spec-v2:property:connect-device-ids:000000FE:xiaomi-rd08:1", "format": "string", "access": ["read"]},
            ]},
            {"iid": 5, "type": "urn:miot-spec-v2:service:indicator-light:00007803:xiaomi-rd08:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:xiaomi-rd08:1", "format": "bool", "access": ["read", "write"]},
            ]},
        ]
    },
    "urn:miot-spec-v2:device:speaker:0000A015:xiaomi-lx5a:2": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:speaker:0000781C:xiaomi-lx5a:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:volume:00000013:xiaomi-lx5a:1", "format": "uint8", "access": ["read", "write"], "value-range": [12, 100, 1], "unit": "percentage"},
                {"iid": 2, "type": "urn:miot-spec-v2:property:mute:00000040:xiaomi-lx5a:1", "format": "bool", "access": ["read", "write"]},
            ]},
            {"iid": 3, "type": "urn:miot-spec-v2:service:play-control:0000781D:xiaomi-lx5a:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:playing-state:00000041:xiaomi-lx5a:1", "format": "uint8", "access": ["read"], "value-list": [{"value": 0, "description": "Pause"}, {"value": 1, "description": "Playing"}]},
            ]},
            {"iid": 5, "type": "urn:miot-spec-v2:service:intelligent-speaker:0000789B:xiaomi-lx5a:1", "properties": [
                {"iid": 3, "type": "urn:miot-spec-v2:property:sleep-mode:0000017A:xiaomi-lx5a:1", "format": "bool", "access": ["read", "write"]},
            ]},
        ]
    },
    "urn:miot-spec-v2:device:television:0000A010:miir-ir01:1": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:ir-tv-control:0000781F:miir-ir01:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:volume-increase:0000004A:miir-ir01:1", "format": "uint8", "access": ["write"], "value-range": [1, 20, 1]},
            ]},
        ]
    },
    "urn:miot-spec-v2:device:remote-control:0000A021:chuangmi-v2:1": {
        "services": [],
    },
    "urn:miot-spec-v2:device:humidifier:0000A00E:deerma-jsqs:3": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:humidifier:00007818:deerma-jsqs:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:deerma-jsqs:1", "format": "bool", "access": ["read", "write", "notify"]},
                {"iid": 5, "type": "urn:miot-spec-v2:property:fan-level:00000016:deerma-jsqs:1", "format": "uint8", "access": ["read", "write", "notify"], "value-list": [{"value": 1, "description": "Level1"}, {"value": 2, "description": "Level2"}, {"value": 3, "description": "Level3"}, {"value": 4, "description": "Humidity"}]},
                {"iid": 6, "type": "urn:miot-spec-v2:property:target-humidity:00000022:deerma-jsqs:1", "format": "uint8", "access": ["read", "write", "notify"], "unit": "percentage", "value-range": [40, 80, 1]},
            ]},
            {"iid": 3, "type": "urn:miot-spec-v2:service:environment:0000780A:deerma-jsqs:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:relative-humidity:0000000C:deerma-jsqs:1", "format": "uint8", "access": ["read", "notify"], "unit": "percentage", "value-range": [0, 100, 1]},
                {"iid": 7, "type": "urn:miot-spec-v2:property:temperature:00000020:deerma-jsqs:1", "format": "int8", "access": ["read", "notify"], "unit": "celsius", "value-range": [-30, 100, 1]},
            ]},
            {"iid": 5, "type": "urn:miot-spec-v2:service:alarm:00007804:deerma-jsqs:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:alarm:00000012:deerma-jsqs:1", "format": "bool", "access": ["read", "write", "notify"]},
            ]},
            {"iid": 6, "type": "urn:miot-spec-v2:service:indicator-light:00007803:deerma-jsqs:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:deerma-jsqs:1", "format": "bool", "access": ["read", "write", "notify"]},
            ]},
            {"iid": 8, "type": "urn:miot-spec-v2:service:filter:0000780B:deerma-jsqs:3", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:filter-life-level:0000001E:deerma-jsqs:3", "format": "uint8", "access": ["read", "notify"], "unit": "percentage", "value-range": [0, 100, 1]},
            ]},
            {"iid": 7, "type": "urn:deerma-spec:service:custom:00007801:deerma-jsqs:1", "properties": [
                {"iid": 1, "type": "urn:deerma-spec:property:water-shortage-fault:00000001:deerma-jsqs:1", "format": "bool", "access": ["read", "notify"]},
            ]},
        ]
    },
    "urn:miot-spec-v2:device:humidifier:0000A00E:zhimi-ca1:1": {
        "services": [
            {"iid": 2, "type": "urn:miot-spec-v2:service:humidifier:00007818:zhimi-ca1:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:zhimi-ca1:1", "format": "bool", "access": ["read", "write", "notify"]},
                {"iid": 2, "type": "urn:miot-spec-v2:property:fan-level:00000016:zhimi-ca1:1", "format": "uint8", "access": ["read", "write", "notify"], "value-list": [{"value": 0, "description": "Auto"}, {"value": 1, "description": "Level1"}, {"value": 2, "description": "Level2"}, {"value": 3, "description": "Level3"}]},
                {"iid": 3, "type": "urn:miot-spec-v2:property:water-level:0000003D:zhimi-ca1:1", "format": "uint8", "access": ["read", "notify"], "value-range": [0, 127, 1]},
            ]},
            {"iid": 3, "type": "urn:miot-spec-v2:service:environment:0000780A:zhimi-ca1:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:relative-humidity:0000000C:zhimi-ca1:1", "format": "uint8", "access": ["read", "notify"]},
                {"iid": 2, "type": "urn:miot-spec-v2:property:temperature:00000020:zhimi-ca1:1", "format": "float", "access": ["read", "notify"]},
            ]},
            {"iid": 4, "type": "urn:miot-spec-v2:service:alarm:00007804:zhimi-ca1:1", "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:alarm:00000012:zhimi-ca1:1", "format": "bool", "access": ["read", "write", "notify"]},
            ]},
        ]
    },
}


class FakeMijiaClient:
    def __init__(self):
        self.auth_data = {
            "userId": "1001",
            "cUserId": "c1001",
            "serviceToken": "tok",
            "ssecurity": "sec",
            "ua": "ua",
        }
        self.homes = [
            {
                "id": "9001",
                "name": "测试之家",
                "roomlist": [
                    {"name": "公寓", "dids": ["d_light", "830047947", "356396", "772568669", "blt.3.1j"]},
                    {"name": "卧室", "dids": ["d_ac", "262319297"]},
                    {"name": "次卧", "dids": ["315062864"]},
                ],
            },
            {
                "id": "902",
                "name": "902",
                "roomlist": [
                    {"name": "办公室", "dids": ["458207179"]},
                ],
            },
        ]
        self.devices = [
            {"did": "d_light", "home_id": "9001", "name": "客厅主灯", "model": "yeelink.light.c1", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:light:0000A001:yeelight-lamp1:1"},
            {"did": "d_gang", "home_id": "9001", "name": "双键开关", "model": "xiaomi.switch.b2", "isOnline": True},
            {"did": "d_curtain", "home_id": "9001", "name": "客厅窗帘", "model": "dooya.curtain.m1", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:curtain:0000A00C:dooya-m1:1"},
            {"did": "d_motor", "home_id": "9001", "name": "主卧窗帘", "model": "miot.curtain.motor", "isOnline": True},
            {"did": "d_ac", "home_id": "9001", "name": "客厅空调", "model": "xiaomi.aircondition.mc5", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:air-conditioner:0000A004:lumi-v2:1"},
            {"did": "d_plug", "home_id": "9001", "name": "书桌插座", "model": "cuco.plug.cp1", "isOnline": True},
            {"did": "d_sensor", "home_id": "9001", "name": "阳台温湿度", "model": "miaomiaoce.sensor_ht.t2", "isOnline": True},
            {"did": "d_offline", "home_id": "9001", "name": "次卧吸顶灯", "model": "yeelink.light.c2", "isOnline": False},
            {"did": "830047947", "home_id": "9001", "name": "公寓-智能插座", "model": "cuco.plug.v3", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:outlet:0000A002:cuco-v3:2"},
            {"did": "356396", "home_id": "9001", "name": "Mi Smart Power Plug", "model": "chuangmi.plug.v1", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:outlet:0000A002:chuangmi-v1:1"},
            {"did": "262319297", "home_id": "9001", "name": "摄像机", "model": "chuangmi.camera.ipc009", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:camera:0000A01C:chuangmi-ipc009:1"},
            {"did": "blt.3.1j", "home_id": "9001", "name": "无线开关", "model": "lumi.remote.mcn001", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:remote-control:0000A021:lumi-mcn001:1"},
            {"did": "772568669", "home_id": "9001", "name": "Xiaomi_sm", "model": "xiaomi.router.rd08", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:router:0000A036:xiaomi-rd08:1"},
            {"did": "327760570", "home_id": "9001", "name": "小爱音箱万能遥控版", "model": "xiaomi.wifispeaker.lx5a", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:speaker:0000A015:xiaomi-lx5a:2"},
            {"did": "458207179", "home_id": "902", "name": "Mi Smart Humidifer S", "model": "deerma.humidifier.jsqs", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:humidifier:0000A00E:deerma-jsqs:3"},
            {"did": "315062864", "home_id": "9001", "name": "加湿器", "model": "zhimi.humidifier.ca1", "isOnline": True, "spec_type": "urn:miot-spec-v2:device:humidifier:0000A00E:zhimi-ca1:1"},
        ]
        self.props = {
            ("d_light", 2, 1): False,
            ("d_light", 2, 2): 128,
            ("d_gang", 2, 1): True,
            ("d_gang", 3, 1): False,
            ("d_curtain", 2, 3): 65,
            ("d_ac", 2, 1): True,
            ("d_ac", 2, 2): 2,
            ("d_ac", 2, 4): 24.5,
            ("d_ac", 2, 3): 25,
            ("d_plug", 2, 1): True,
            ("d_sensor", 2, 1): 23.6,
            ("d_sensor", 2, 2): 48,
            ("830047947", 2, 1): True,
            ("830047947", 11, 2): 42.5,
            ("356396", 2, 1): True,
            ("356396", 3, 1): False,
            ("262319297", 2, 1): True,
            ("blt.3.1j", 2, 1003): 94,
            ("blt.3.1j", 3, 1020): 0,
            ("772568669", 2, 1): 123456,
            ("772568669", 2, 2): 65432,
            ("772568669", 2, 3): 12,
            ("772568669", 5, 1): True,
            ("327760570", 2, 1): 40,
            ("327760570", 2, 2): False,
            ("327760570", 3, 1): 0,
            ("327760570", 5, 3): False,
            ("830047947", 2, 2): 1,
            ("830047947", 2, 3): 0,
            ("830047947", 7, 1): False,
            ("830047947", 11, 1): 128,
            ("830047947", 13, 1): True,
            ("830047947", 4, 1): True,
            ("830047947", 4, 2): 3,
            ("830047947", 5, 1): False,
            ("830047947", 8, 1): False,
            ("830047947", 9, 1): True,
            ("830047947", 9, 2): 2200,
            ("830047947", 12, 2): 34,
            ("458207179", 2, 1): True,
            ("458207179", 2, 5): 2,
            ("458207179", 2, 6): 60,
            ("458207179", 3, 1): 43,
            ("458207179", 3, 7): 23,
            ("458207179", 5, 1): True,
            ("458207179", 6, 1): True,
            ("458207179", 8, 1): 100,
            ("458207179", 7, 1): False,
            ("315062864", 2, 1): True,
            ("315062864", 2, 2): 0,
            ("315062864", 2, 3): 64,
            ("315062864", 3, 1): 47,
            ("315062864", 3, 2): 22.4,
            ("315062864", 4, 1): True,
        }
        self.list_calls = 0
        self.get_calls = []
        self.set_calls = []
        self.failing_dids = set()
        self.delayed_dids = set()
        self.queued_dids = set()
        self.next_error = None
        self.write_error = None

    def get_homes_list(self):
        return [dict(h) for h in self.homes]

    def get_devices_list(self):
        if self.next_error is not None:
            raise self.next_error
        self.list_calls += 1
        return [dict(d) for d in self.devices]

    def get_devices_prop(self, data):
        if self.next_error is not None:
            raise self.next_error
        items = [data] if isinstance(data, dict) else list(data)
        self.get_calls.append(items)
        out = []
        for item in items:
            key = (item["did"], item["siid"], item["piid"])
            if key in self.props:
                out.append({"did": item["did"], "siid": item["siid"], "piid": item["piid"], "value": self.props[key], "code": 0})
            else:
                out.append({"did": item["did"], "siid": item["siid"], "piid": item["piid"], "code": -704030013})
        return out[0] if isinstance(data, dict) and len(out) == 1 else out

    def set_devices_prop(self, data):
        if self.write_error is not None:
            raise self.write_error
        items = [data] if isinstance(data, dict) else list(data)
        self.set_calls.append(items)
        out = []
        for item in items:
            did = item["did"]
            if did in self.failing_dids:
                out.append({"did": did, "siid": item["siid"], "piid": item["piid"], "code": -704042011, "message": "设备离线"})
                continue
            if did not in self.delayed_dids:
                key = (did, item["siid"], item["piid"])
                if (did, item["siid"], item["piid"]) == ("d_curtain", 2, 2):
                    self.props[("d_curtain", 2, 3)] = item["value"]
                else:
                    self.props[key] = item["value"]
            code = 1 if did in self.queued_dids else 0
            out.append({"did": did, "siid": item["siid"], "piid": item["piid"], "code": code, "message": "成功"})
        return out[0] if isinstance(data, dict) and len(out) == 1 else out


BASE_MAPPING = {
    "living_light": {
        "did": "d_light",
        "props": {"on": [2, 1], "level": {"siid": 2, "piid": 2, "scale": [1, 255]}},
    },
    "entry_light": {"did": "d_gang", "props": {"on": [2, 1]}},
    "dining_light": {"did": "d_gang", "props": {"on": [3, 1]}},
    "living_curtain": {"did": "d_curtain", "props": {"level": [2, 2], "current_level": [2, 3]}},
    "master_curtain": {"did": "d_motor", "props": {"motor": {"siid": 2, "piid": 1, "open": 1, "close": 2}}},
    "living_ac": {
        "did": "d_ac",
        "props": {
            "on": [2, 1],
            "mode": {"siid": 2, "piid": 2, "start": 2, "map": {"2": "cool", "3": "heat"}},
            "level": {"siid": 2, "piid": 4, "min": 16, "max": 30, "step": 0.5, "unit": "°C"},
        },
    },
    "study_plug": {"did": "d_plug", "props": {"on": [2, 1]}},
    "balcony_temp": {"did": "d_sensor", "props": {"value": {"siid": 2, "piid": 1, "unit": "°C"}}},
    "balcony_humidity": {"did": "d_sensor", "props": {"value": {"siid": 2, "piid": 2, "unit": "%"}}},
    "bedroom_light": {"did": "d_offline", "props": {"on": [2, 1]}},
    "master_light": {"did": "d_missing", "props": {"on": [2, 1]}},
}


class MijiaMappingTests(unittest.TestCase):
    def test_validates_slots_props_and_duplicates(self):
        for bad in [
            {},
            [],
            {"BadKey": {"did": "x", "room": "living", "kind": "switch", "name": "A", "props": {"on": [2, 1]}}},
            {"custom_sw": {"did": "x", "room": "yard", "kind": "switch", "name": "A", "props": {"on": [2, 1]}}},
            {"custom_sw": {"did": "x", "room": "living", "kind": "switch", "name": "", "props": {"on": [2, 1]}}},
            {"custom_sw": {"did": "x", "room": "living", "kind": "switch", "name": "x" * 61, "props": {"on": [2, 1]}}},
            {"living_light": {"did": "", "props": {"on": [2, 1]}}},
            {"living_light": {"did": "x", "props": {"level": [2, 2]}}},
            {"study_plug": {"did": "x", "props": {"on": [2, 1], "level": [2, 2]}}},
            {"living_curtain": {"did": "x", "props": {"current_level": [2, 3]}}},
            {"living_ac": {"did": "x", "props": {"on": [2, 1], "level": [2, 4]}}},
            {"balcony_temp": {"did": "x", "props": {"on": [2, 1]}}},
            {
                "entry_light": {"did": "same", "props": {"on": [2, 1]}},
                "dining_light": {"did": "same", "props": {"on": [2, 1]}},
            },
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize_mapping(bad)

        self.assertEqual(normalize_mapping({}, allow_empty=True), {})

        ok = normalize_mapping(
            {
                "entry_light": {"did": "gang", "props": {"on": [2, 1]}},
                "dining_light": {"did": "gang", "props": {"on": [3, 1]}},
                "custom_plug": {"did": "p1", "room": "study", "kind": "switch", "name": "测试插座", "props": {"on": [2, 1]}},
                "balcony_temp": {"did": "th", "props": {"value": {"siid": 2, "piid": 1, "unit": "°C"}}},
                "balcony_humidity": {"did": "th", "props": {"value": {"siid": 2, "piid": 2, "unit": "%"}}},
            }
        )
        self.assertEqual(ok["custom_plug"]["room"], "study")
        self.assertEqual(ok["custom_plug"]["name"], "测试插座")

    def test_extract_endpoints_filters_private_and_splits_channels(self):
        cuco = extract_endpoints(
            {"did": "830047947", "name": "公寓-智能插座", "model": "cuco.plug.v3", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:outlet:0000A002:cuco-v3:2"],
        )
        self.assertEqual(len(cuco), 2)
        sw, pwr = cuco
        self.assertEqual(sw["kind"], "switch")
        self.assertEqual(sw["allowed_kinds"], ["switch", "light"])
        self.assertEqual(sw["props"]["on"], [2, 1])
        self.assertIn("s7_p1_physical_controls_locked", sw["props"]["extra"])
        self.assertIn("s13_p1_on", sw["props"]["extra"])
        self.assertIn("s4_p1_on", sw["props"]["extra"])
        self.assertIn("s9_p2_power", sw["props"]["extra"])
        self.assertIn("s5_p1_status", sw["props"]["extra"])
        # String properties (cuco cycle.data-value) must not become controls
        self.assertNotIn("s5_p2_data_value", sw["props"]["extra"])
        self.assertIn("s12_p2_temperature", sw["props"]["metrics"])
        self.assertEqual(pwr["kind"], "sensor")
        self.assertEqual(pwr["props"]["value"], {"siid": 11, "piid": 2, "unit": "W"})

        dual = extract_endpoints(
            {"did": "356396", "name": "Mi Smart Power Plug", "model": "chuangmi.plug.v1", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:outlet:0000A002:chuangmi-v1:1"],
        )
        self.assertEqual([e["key"] for e in dual], ["mijia_356396_s2", "mijia_356396_s3"])
        self.assertEqual([e["default_name"] for e in dual], ["Mi Smart Power Plug · 电源开关", "Mi Smart Power Plug · USB开关"])
        self.assertEqual([e["props"]["on"] for e in dual], [[2, 1], [3, 1]])

        cam = extract_endpoints(
            {"did": "262319297", "name": "摄像机", "model": "chuangmi.camera.ipc009", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:camera:0000A01C:chuangmi-ipc009:1"],
        )
        self.assertEqual(cam[0]["kind"], "camera")
        self.assertEqual(cam[0]["allowed_kinds"], ["camera", "switch"])
        self.assertIn("s2_p3_night_shot", cam[0]["props"]["extra"])

        btn = extract_endpoints(
            {"did": "blt.3.1j", "name": "无线开关", "model": "lumi.remote.mcn001", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:remote-control:0000A021:lumi-mcn001:1"],
        )
        self.assertEqual(btn[0]["kind"], "sensor")
        self.assertEqual(btn[0]["props"]["value"]["unit"], "%")
        self.assertIn("s3_p1020_mode", btn[0]["props"]["metrics"])
        self.assertIn("无实体通断控制", btn[0]["device_note"])

        router = extract_endpoints(
            {"did": "772568669", "name": "Xiaomi_sm", "model": "xiaomi.router.rd08", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:router:0000A036:xiaomi-rd08:1"],
        )
        self.assertTrue(router[0]["supported"])
        self.assertEqual(router[0]["kind"], "router")
        self.assertIn("s5_p1_on", router[0]["props"]["extra"])
        self.assertNotIn("s2_p20_connect_device_ids", router[0]["props"].get("metrics", {}))

        ac = extract_endpoints(
            {"did": "133150572", "name": "卧室空调", "model": "lumi.acpartner.v2", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:air-conditioner:0000A004:lumi-v2:1"],
        )
        self.assertEqual(ac[0]["kind"], "climate")
        self.assertEqual(ac[0]["props"]["mode"]["start"], 1)
        self.assertEqual(ac[0]["props"]["level"]["min"], 17)
        self.assertTrue(ac[0]["props"]["extra"]["s2_p2_mode"]["requires_on"])
        self.assertTrue(ac[0]["props"]["extra"]["s3_p1_fan_level"]["requires_on"])
        self.assertTrue(ac[0]["props"]["extra"]["s3_p2_vertical_swing"]["requires_on"])

    def test_extract_endpoints_syncs_camera_speaker_light_and_ir_reasons(self):
        lamp = extract_endpoints(
            {"did": "71538313", "name": "台灯", "model": "yeelink.light.lamp1", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:light:0000A001:yeelight-lamp1:1"],
        )[0]
        self.assertEqual(lamp["kind"], "light")
        self.assertEqual(lamp["props"]["extra"]["s2_p3_color_temperature"]["unit"], "K")
        self.assertFalse(lamp["props"]["extra"]["s2_p4_mode"].get("readable", True))

        c700 = extract_endpoints(
            {"did": "1146011558", "name": "Camera C700", "model": "chuangmi.camera.81ac1", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:camera:0000A01C:chuangmi-81ac1:3"],
        )[0]
        self.assertEqual(c700["kind"], "camera")
        self.assertEqual(c700["props"]["extra"]["s8_p22_detection_sensitivity"]["label"], "声音检测灵敏度")
        self.assertEqual(c700["props"]["extra"]["s8_p23_detection_sensitivity"]["label"], "移动检测灵敏度")
        self.assertEqual(c700["props"]["extra"]["s2_p2_image_rollover"]["type"], "enum")
        self.assertIn("s4_p1_status", c700["props"]["metrics"])
        self.assertNotIn("s9_p2_audio_codec", c700["props"]["metrics"])

        speaker = extract_endpoints(
            {"did": "327760570", "name": "音箱", "model": "xiaomi.wifispeaker.lx5a", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:speaker:0000A015:xiaomi-lx5a:2"],
        )[0]
        self.assertEqual(speaker["kind"], "speaker")
        self.assertNotIn("on", speaker["props"])
        self.assertIn("s2_p1_volume", speaker["props"]["extra"])
        self.assertIn("s5_p3_sleep_mode", speaker["props"]["extra"])
        self.assertIn("s3_p1_playing_state", speaker["props"]["metrics"])

        ir_tv = extract_endpoints(
            {"did": "ir.111", "name": "电视", "model": "miir.tv.ir01", "isOnline": False},
            RAW_SPECS["urn:miot-spec-v2:device:television:0000A010:miir-ir01:1"],
        )[0]
        self.assertFalse(ir_tv["supported"])
        self.assertIn("红外遥控", ir_tv["reason"])

        omni_remote = extract_endpoints(
            {"did": "124532138", "name": "万能遥控器", "model": "chuangmi.remote.v2", "isOnline": False},
            RAW_SPECS["urn:miot-spec-v2:device:remote-control:0000A021:chuangmi-v2:1"],
        )[0]
        self.assertFalse(omni_remote["supported"])
        self.assertIn("遥控", omni_remote["reason"])

    def test_extra_mapping_validation_and_kind_downgrade(self):
        # Owner != key prevents two slots from binding same extra control, while same key can bind mode + extra
        with self.assertRaises(ValueError):
            normalize_mapping(
                {
                    "plug_a": {
                        "did": "same",
                        "room": "study",
                        "kind": "switch",
                        "name": "A",
                        "props": {
                            "on": [2, 1],
                            "extra": {"s7_p1_lock": {"siid": 7, "piid": 1, "label": "童锁", "type": "bool"}},
                        },
                    },
                    "plug_b": {
                        "did": "same",
                        "room": "study",
                        "kind": "switch",
                        "name": "B",
                        "props": {"on": [7, 1]},
                    },
                }
            )
        same_ok = normalize_mapping(
            {
                "ac_1": {
                    "did": "d_ac",
                    "room": "master",
                    "kind": "climate",
                    "name": "卧室空调",
                    "props": {
                        "on": [2, 1],
                        "mode": {"siid": 2, "piid": 2, "start": 1},
                        "level": {"siid": 2, "piid": 3, "min": 17, "max": 30, "step": 1},
                        "extra": {
                            "s2_p2_mode": {
                                "siid": 2,
                                "piid": 2,
                                "label": "运行模式",
                                "type": "enum",
                                "requires_on": True,
                                "options": [{"value": 1, "label": "制冷"}, {"value": 3, "label": "制热"}],
                            }
                        },
                    },
                }
            }
        )
        self.assertIn("s2_p2_mode", same_ok["ac_1"]["props"]["extra"])


class MijiaAdapterTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.client = FakeMijiaClient()
        self.adapter = MijiaDirect(
            "unused.json",
            BASE_MAPPING,
            client=self.client,
            cache_ttl=6.0,
            device_list_ttl=60.0,
            sleep_fn=lambda _: None,
            clock_fn=lambda: self.now,
        )
        self.home = Household(self.adapter)

    def test_batch_read_cache_and_device_states(self):
        first = self.adapter.states()
        self.assertEqual(self.client.list_calls, 1)
        self.assertEqual(len(self.client.get_calls), 1)
        queried = {(r["did"], r["siid"], r["piid"]) for r in self.client.get_calls[0]}
        self.assertNotIn(("d_curtain", 2, 2), queried)
        self.assertIn(("d_curtain", 2, 3), queried)

        self.assertEqual(first["living_light"]["value"], 50)
        self.assertFalse(first["living_light"]["on"])
        self.assertTrue(first["entry_light"]["on"])
        self.assertFalse(first["dining_light"]["on"])
        self.assertEqual(first["living_curtain"]["value"], 65)
        self.assertEqual(first["master_curtain"]["cap"], ["open", "close"])
        self.assertEqual(first["living_ac"]["state"], "cool")
        self.assertEqual(first["living_ac"]["value"], 24.5)
        self.assertEqual(first["living_ac"]["unit"], "°C")
        self.assertEqual(first["balcony_temp"]["value"], 23.6)
        self.assertEqual(first["balcony_humidity"]["value"], 48)
        self.assertTrue(first["bedroom_light"]["bound"])
        self.assertFalse(first["bedroom_light"]["online"])
        self.assertTrue(first["master_light"]["bound"])
        self.assertFalse(first["master_light"]["online"])
        self.assertFalse(first["kitchen_light"]["bound"])

        self.now += 4.0
        self.adapter.states()
        self.assertEqual(self.client.list_calls, 1)
        self.assertEqual(len(self.client.get_calls), 1)

        self.now += 3.0
        self.adapter.states()
        self.assertEqual(self.client.list_calls, 1)
        self.assertEqual(len(self.client.get_calls), 2)

    def test_controls_scaling_and_motor_cover(self):
        res = self.home.run([["living_light", "level", 15]])
        self.assertEqual(res[0]["status"], "confirmed")
        self.assertEqual(
            self.client.set_calls[-1],
            [
                {"did": "d_light", "siid": 2, "piid": 1, "value": True},
                {"did": "d_light", "siid": 2, "piid": 2, "value": 37},
            ],
        )
        self.assertTrue(self.adapter.states()["living_light"]["on"])
        self.assertEqual(self.adapter.states()["living_light"]["value"], 15)

        motor_res = self.home.run([["master_curtain", "close", None]])
        self.assertEqual(motor_res[0]["status"], "confirmed")
        self.assertEqual(self.client.set_calls[-1], [{"did": "d_motor", "siid": 2, "piid": 1, "value": 2}])

        self.assertEqual(self.home.run([["living_ac", "off", None]])[0]["status"], "confirmed")
        self.assertEqual(self.home.run([["living_ac", "on", None]])[0]["status"], "confirmed")
        self.assertEqual(
            self.client.set_calls[-1],
            [
                {"did": "d_ac", "siid": 2, "piid": 1, "value": True},
                {"did": "d_ac", "siid": 2, "piid": 2, "value": 2},
            ],
        )
        self.assertEqual(self.home.run([["living_ac", "level", 22.5]])[0]["status"], "confirmed")
        self.assertEqual(self.adapter.states()["living_ac"]["value"], 22.5)

    def test_error_classification_and_partial_scene_failures(self):
        self.client.failing_dids.add("d_light")
        receipts = self.home.run(SCENES[0]["steps"])
        self.assertEqual([r["status"] for r in receipts], ["confirmed", "failed", "skipped"])
        self.assertEqual(len(self.client.set_calls), 2)

        self.client.failing_dids.clear()
        self.client.delayed_dids.add("d_light")
        receipts = self.home.run(SCENES[2]["steps"])
        self.assertEqual([r["status"] for r in receipts], ["pending", "skipped"])

        self.client.queued_dids.add("d_motor")
        self.assertEqual(self.home.run([["master_curtain", "open", None]])[0]["status"], "pending")

        self.client.write_error = TimeoutError("timed out")
        self.assertEqual(self.home.run([["study_plug", "off", None]])[0]["status"], "pending")
        self.client.write_error = None

        for err, fragment in [
            (LoginError("expired"), "凭据已失效"),
            (APIError(429, "too many requests"), "过于频繁"),
            (FakeHTTPError(429), "过于频繁"),
            (TimeoutError("timeout"), "无法连接米家云端"),
        ]:
            self.now += 100
            self.client.next_error = err
            with self.subTest(err=err), self.assertRaises(ControlError) as caught:
                self.adapter.states()
            self.assertIn(fragment, str(caught.exception))

        # Fallback states preserve dynamic mappings when cloud fails.
        self.client.next_error = None
        snap = self.home.snapshot()
        self.assertTrue(snap["connected"])

    def test_http_server_protocol_and_public_guard(self):
        with self.assertRaises(ValueError):
            make_server(0, self.adapter, "https://panel.example:1286")

        with serve(make_server(0, self.adapter)) as url:
            info = call(url + "/api/info")
            self.assertEqual(info["mode"], "live")
            self.assertEqual(info["provider"], "mijia")

            snap = call(url + "/api/home")
            self.assertEqual(snap["mode"], "live")
            self.assertEqual(snap["provider"], "mijia")
            self.assertTrue(snap["connected"])
            self.assertEqual(snap["monitor"]["source"], "live")

            res = call(url + "/api/scene", {"id": "cinema"})
            self.assertEqual([r["status"] for r in res["receipts"]], ["confirmed", "confirmed"])

            after = call(url + "/api/home")
            light = next(d for d in after["devices"] if d["id"] == "living_light")
            curtain = next(d for d in after["devices"] if d["id"] == "living_curtain")
            self.assertTrue(light["on"])
            self.assertEqual(light["value"], 15)
            self.assertEqual(curtain["value"], 0)

    def test_settings_sync_hot_reload_and_non_mijia_404(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            map_path = tmp_dir / "mijia.json"
            catalog_path = tmp_dir / "mijia-catalog.json"
            initial_map = {
                "study_light": {"did": "d_light", "name": "书房台灯", "props": {"on": [2, 1], "level": {"siid": 2, "piid": 2, "scale": [1, 255]}}}
            }
            adapter = MijiaDirect(
                "unused.json",
                initial_map,
                client=self.client,
                map_path=map_path,
                catalog_path=catalog_path,
                spec_cache_dir=tmp_dir / "specs",
                spec_fetcher=lambda st: RAW_SPECS[st],
                cache_ttl=0,
                device_list_ttl=0,
                sleep_fn=lambda _: None,
            )

            with serve(make_server(0, adapter)) as url:
                # Empty POST /api/mijia/sync succeeds
                req = Request(url + "/api/mijia/sync", data=b"", headers={"X-Home-Panel": "1"})
                with urlopen(req, timeout=5) as res:
                    synced = json.load(res)
                self.assertTrue(catalog_path.is_file())
                self.assertTrue(any(x["key"] == "mijia_830047947" for x in synced["items"]))

                settings = call(url + "/api/mijia/settings")
                lamp_row = next(x for x in settings["items"] if x["did"] == "d_light")
                self.assertTrue(lamp_row["enabled"])
                self.assertEqual(lamp_row["mapped_id"], "study_light")

                # Save large (> 2048 bytes) mapping payload including multi-channel plug, light-mapped switch, AC, and padding
                large_items = [
                    {"key": "mijia_d_light", "enabled": True, "name": "保留台灯", "room": "study", "kind": "light"},
                    {"key": "mijia_830047947", "enabled": True, "name": "客厅墙面灯控", "room": "living", "kind": "light", "extra": "x" * 1800},
                    {"key": "mijia_356396_s2", "enabled": True, "name": "插孔通道", "room": "kitchen", "kind": "switch"},
                    {"key": "mijia_356396_s3", "enabled": True, "name": "USB通道", "room": "kitchen", "kind": "switch"},
                    {"key": "mijia_d_ac", "enabled": True, "name": "卧室空调", "room": "master", "kind": "climate"},
                ]
                self.assertGreater(len(json.dumps({"items": large_items}).encode()), 2048)
                saved = call(url + "/api/mijia/mappings", {"items": large_items})
                self.assertEqual(saved["count"], 5)
                self.assertTrue(map_path.is_file())
                persisted = json.loads(map_path.read_text(encoding="utf-8"))
                self.assertIn("study_light", persisted)
                self.assertIn("mijia_830047947", persisted)
                self.assertEqual(persisted["mijia_830047947"]["kind"], "light")
                self.assertEqual(persisted["mijia_830047947"]["room"], "living")

                # Immediately reflected in /api/home and controllable via /api/command
                home_data = call(url + "/api/home")
                plug_light = next(d for d in home_data["devices"] if d["id"] == "mijia_830047947")
                self.assertEqual(plug_light["kind"], "light")
                self.assertEqual(plug_light["room"], "living")
                self.assertTrue(plug_light["on"])

                cmd = call(url + "/api/command", {"id": "mijia_830047947", "action": "off"})
                self.assertEqual(cmd["receipts"][0]["status"], "confirmed")
                self.assertFalse(self.client.props[("830047947", 2, 1)])

                # Unmap plug_light and confirm it disappears immediately
                call(url + "/api/mijia/mappings", {"items": [large_items[0]]})
                after_unmap = call(url + "/api/home")
                self.assertFalse(any(d["id"] == "mijia_830047947" for d in after_unmap["devices"]))

            # Demo and HA servers must reject /api/mijia/* with 404
            fake_ha = ThreadingHTTPServer(("127.0.0.1", 0), FakeHA)
            fake_ha.entities = {"light.living_light": {"entity_id": "light.living_light", "state": "on", "attributes": {}}}
            fake_ha.calls = []
            with serve(fake_ha) as ha_url:
                for non_mijia in (Demo(tmp_dir / "d.db"), Assistant(ha_url, "fixture", {"living_light": "light.living_light"})):
                    with serve(make_server(0, non_mijia)) as non_url:
                        for endpoint, payload in [
                            ("/api/mijia/settings", None),
                            ("/api/mijia/sync", {}),
                            ("/api/mijia/mappings", {"items": []}),
                        ]:
                            with self.subTest(mode=non_mijia.provider, endpoint=endpoint), self.assertRaises(HTTPError) as err:
                                call(non_url + endpoint, payload)
                            self.assertEqual(err.exception.code, 404)
                            err.exception.close()

    def test_humidifier_extraction_controls_and_kind_switch(self):
        deerma = extract_endpoints(
            {"did": "458207179", "name": "Mi Smart Humidifer S", "model": "deerma.humidifier.jsqs", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:humidifier:0000A00E:deerma-jsqs:3"],
        )
        self.assertEqual([e["kind"] for e in deerma], ["humidifier", "sensor", "sensor"])
        hum_ep = deerma[0]
        self.assertEqual(hum_ep["allowed_kinds"], ["humidifier", "switch"])
        self.assertEqual(
            hum_ep["cap_labels"],
            ["开关", "风量档位", "目标湿度", "指示灯", "提示音", "滤芯", "缺水监测"],
        )
        self.assertEqual(
            hum_ep["props"]["fan_level"]["options"],
            [
                {"value": 1, "label": "1档"},
                {"value": 2, "label": "2档"},
                {"value": 3, "label": "3档"},
                {"value": 4, "label": "恒湿"},
            ],
        )
        self.assertEqual(hum_ep["props"]["level"], {"siid": 2, "piid": 6, "min": 40, "max": 80, "step": 1, "unit": "%"})

        zhimi = extract_endpoints(
            {"did": "315062864", "name": "加湿器", "model": "zhimi.humidifier.ca1", "isOnline": True},
            RAW_SPECS["urn:miot-spec-v2:device:humidifier:0000A00E:zhimi-ca1:1"],
        )
        self.assertEqual(zhimi[0]["props"]["fan_level"]["options"][0], {"value": 0, "label": "自动"})
        self.assertEqual(zhimi[0]["props"]["water_level"]["scale"], [0, 127])

        for bad in [
            {"h1": {"did": "x", "room": "study", "kind": "humidifier", "name": "加湿", "props": {"fan_level": {"siid": 2, "piid": 5, "options": [{"value": 1, "label": "1档"}]}}}},
            {"h1": {"did": "x", "room": "study", "kind": "humidifier", "name": "加湿", "props": {"on": [2, 1], "fan_level": [2, 5]}}},
            {"h1": {"did": "x", "room": "study", "kind": "humidifier", "name": "加湿", "props": {"on": [2, 1], "level": [2, 6]}}},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize_mapping(bad)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            map_path = tmp_dir / "mijia.json"
            catalog_path = tmp_dir / "mijia-catalog.json"
            adapter = MijiaDirect(
                "unused.json",
                {},
                client=self.client,
                map_path=map_path,
                catalog_path=catalog_path,
                spec_cache_dir=tmp_dir / "specs",
                spec_fetcher=lambda st: RAW_SPECS[st],
                cache_ttl=0,
                device_list_ttl=0,
                sleep_fn=lambda _: None,
            )
            with serve(make_server(0, adapter)) as url:
                req = Request(url + "/api/mijia/sync", data=b"{}", headers={"X-Home-Panel": "1", "Content-Type": "application/json"})
                with urlopen(req, timeout=5) as res:
                    synced = json.load(res)
                self.assertEqual(next(x["kind"] for x in synced["items"] if x["did"] == "458207179"), "humidifier")

                saved = call(
                    url + "/api/mijia/mappings",
                    {
                        "items": [
                            {"key": "mijia_458207179", "enabled": True, "name": "办公室加湿器", "room": "study", "kind": "humidifier"},
                            {"key": "mijia_315062864", "enabled": True, "name": "次卧加湿器", "room": "bedroom", "kind": "humidifier"},
                        ]
                    },
                )
                self.assertEqual(saved["count"], 2)

                snap = call(url + "/api/home")
                hum = next(d for d in snap["devices"] if d["id"] == "mijia_458207179")
                hum2 = next(d for d in snap["devices"] if d["id"] == "mijia_315062864")
                self.assertEqual(hum["kind"], "humidifier")
                self.assertEqual(hum["mode"], 2)
                self.assertEqual(hum["modeLabel"], "2档")
                self.assertEqual(hum["value"], 60)
                self.assertEqual((hum["min"], hum["max"]), (40, 80))
                self.assertTrue(hum["indicator"])
                self.assertTrue(hum["alarm"])
                self.assertEqual(hum["humidity"], 43)
                self.assertEqual(hum["temperature"], 23)
                self.assertEqual(hum["filterLife"], 100)
                self.assertIs(hum["waterShortage"], False)
                self.assertEqual(hum2["waterLevel"], 50)
                self.assertEqual(hum2["modeLabel"], "自动")

                for payload in [
                    {"id": "mijia_458207179", "action": "mode", "value": 4},
                    {"id": "mijia_458207179", "action": "level", "value": 65},
                    {"id": "mijia_458207179", "action": "indicator_off"},
                    {"id": "mijia_458207179", "action": "alarm_off"},
                ]:
                    res = call(url + "/api/command", payload)
                    self.assertEqual(res["receipts"][0]["status"], "confirmed")

                self.assertEqual(self.client.props[("458207179", 2, 5)], 4)
                self.assertEqual(self.client.props[("458207179", 2, 6)], 65)
                self.assertFalse(self.client.props[("458207179", 6, 1)])
                self.assertFalse(self.client.props[("458207179", 5, 1)])

                logs_text = " ".join(e["text"] for e in call(url + "/api/home")["monitor"]["events"])
                self.assertIn("切换档位 恒湿", logs_text)
                self.assertIn("调节 65%", logs_text)
                self.assertIn("关闭指示灯", logs_text)
                self.assertIn("关闭提示音", logs_text)

                with self.assertRaises(HTTPError) as bad_mode:
                    call(url + "/api/command", {"id": "mijia_458207179", "action": "mode", "value": 99})
                self.assertEqual(bad_mode.exception.code, 409)
                bad_mode.exception.close()

                call(url + "/api/command", {"id": "mijia_458207179", "action": "off"})
                for blocked in [
                    {"id": "mijia_458207179", "action": "mode", "value": 1},
                    {"id": "mijia_458207179", "action": "level", "value": 55},
                ]:
                    with self.assertRaises(HTTPError) as err_off:
                        call(url + "/api/command", blocked)
                    self.assertEqual(err_off.exception.code, 409)
                    err_off.exception.close()

                # Downgrade to simple switch strips non-switch props cleanly, then restore
                call(
                    url + "/api/mijia/mappings",
                    {"items": [{"key": "mijia_458207179", "enabled": True, "name": "办公室加湿器", "room": "study", "kind": "switch"}]},
                )
                persisted = json.loads(map_path.read_text(encoding="utf-8"))
                self.assertEqual(persisted["mijia_458207179"]["props"], {"on": [2, 1]})
                call(
                    url + "/api/mijia/mappings",
                    {"items": [{"key": "mijia_458207179", "enabled": True, "name": "办公室加湿器", "room": "study", "kind": "humidifier"}]},
                )
                restored = next(d for d in call(url + "/api/home")["devices"] if d["id"] == "mijia_458207179")
                self.assertIn("mode", restored["cap"])
                self.assertIn("level", restored["cap"])

    def test_tailscale_origins_allow_mijia_and_enforce_origin(self):
        self.assertEqual(tailscale_origin("http://100.89.168.97:8766"), "http://100.89.168.97:8766")
        self.assertEqual(tailscale_origin("http://[fd7a:115c:a1e0::2f36:a862]:8766/"), "http://[fd7a:115c:a1e0::2f36:a862]:8766")
        self.assertEqual(tailscale_origin("http://SM-4070.tail29c968.ts.net:8766"), "http://sm-4070.tail29c968.ts.net:8766")
        self.assertEqual(tailscale_origin("https://sm-4070.tail29c968.ts.net:443"), "https://sm-4070.tail29c968.ts.net")

        for bad in (
            "http://118.196.107.182:8766",
            "http://192.168.31.102:8766",
            "https://example.com",
            "https://foo.ts.net",
            "http://[2001:db8::1]:8766",
            "ftp://100.89.168.97:8766",
            "http://100.89.168.97:8766/path",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tailscale_origin(bad)

        with self.assertRaises(ValueError):
            make_server(
                0,
                self.adapter,
                tailscale_origins=["http://100.89.168.97:8766", "https://100.89.168.97:8766"],
            )

        origins = [
            "http://100.89.168.97:8766",
            "http://sm-4070.tail29c968.ts.net:8766",
            "http://[fd7a:115c:a1e0::2f36:a862]:8766",
        ]
        with serve(make_server(0, self.adapter, tailscale_origins=origins)) as url:
            info = call(url + "/api/info")
            self.assertEqual(info["provider"], "mijia")
            self.assertEqual(info["tailscale_origins"], origins)

            for host, expected_origin in [
                ("100.89.168.97:8766", "http://100.89.168.97:8766"),
                ("sm-4070.tail29c968.ts.net:8766", "http://sm-4070.tail29c968.ts.net:8766"),
                ("sm-4070:8766", "http://sm-4070:8766"),
                ("[fd7a:115c:a1e0::2f36:a862]:8766", "http://[fd7a:115c:a1e0::2f36:a862]:8766"),
            ]:
                with self.subTest(host=host):
                    with urlopen(Request(url + "/api/info", headers={"Host": host}), timeout=3) as res:
                        self.assertEqual(json.load(res)["provider"], "mijia")

                    cmd_body = b'{"id":"study_plug","action":"on"}'
                    ok_headers = {
                        "Host": host,
                        "Origin": expected_origin,
                        "X-Home-Panel": "1",
                        "Content-Type": "application/json",
                    }
                    with urlopen(Request(url + "/api/command", cmd_body, ok_headers), timeout=3) as res:
                        self.assertEqual(json.load(res)["receipts"][0]["status"], "confirmed")

                    for change in (
                        {"Origin": None},
                        {"Origin": "https://evil.example"},
                        {"X-Home-Panel": None},
                    ):
                        bad_headers = {k: v for k, v in (ok_headers | change).items() if v is not None}
                        with self.assertRaises(HTTPError) as err:
                            urlopen(Request(url + "/api/command", cmd_body, bad_headers), timeout=3)
                        self.assertEqual(err.exception.code, 403)
                        err.exception.close()

            # Loopback writes must also provide Origin when tailscale_origins is active
            with self.assertRaises(HTTPError) as missing_origin:
                call(url + "/api/command", {"id": "study_plug", "action": "off"})
            self.assertEqual(missing_origin.exception.code, 403)
            missing_origin.exception.close()

            with urlopen(
                Request(
                    url + "/api/command",
                    b'{"id":"study_plug","action":"off"}',
                    {"Origin": url, "X-Home-Panel": "1", "Content-Type": "application/json"},
                ),
                timeout=3,
            ) as res:
                self.assertEqual(json.load(res)["receipts"][0]["status"], "confirmed")

            for denied_host in ("evil.example:8766", "192.168.31.102:8766", "118.196.107.182:1286"):
                with self.assertRaises(HTTPError) as err:
                    urlopen(Request(url + "/api/info", headers={"Host": denied_host}), timeout=3)
                self.assertEqual(err.exception.code, 403)
                err.exception.close()


    def test_fetch_props_chunks_batches_of_15(self):
        client = FakeMijiaClient()
        queries = [{"did": "830047947", "siid": 2, "piid": i} for i in range(1, 35)]
        for i in range(1, 35):
            client.props[("830047947", 2, i)] = i
        adapter = MijiaDirect("unused.json", BASE_MAPPING, client=client)
        rows = adapter._fetch_props(queries)
        self.assertEqual(len(rows), 34)
        self.assertEqual([len(c) for c in client.get_calls], [15, 15, 4])

    def test_set_prop_execution_validation_and_write_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            map_path = tmp_dir / "mijia.json"
            cat_path = tmp_dir / "mijia-catalog.json"
            adapter = MijiaDirect(
                "unused.json",
                BASE_MAPPING,
                client=self.client,
                map_path=map_path,
                catalog_path=cat_path,
                spec_cache_dir=tmp_dir / "raw",
                spec_fetcher=lambda st: RAW_SPECS[st],
                sleep_fn=lambda _: None,
            )
            adapter.sync_catalog()
            adapter.save_mappings([
                {"key": "mijia_830047947", "enabled": True, "name": "公寓插座", "room": "study", "kind": "switch"},
                {"key": "mijia_d_light", "enabled": True, "name": "书桌台灯", "room": "study", "kind": "light"},
                {"key": "mijia_d_ac", "enabled": True, "name": "卧室空调", "room": "master", "kind": "climate"},
                {"key": "mijia_327760570", "enabled": True, "name": "小爱音箱", "room": "living", "kind": "speaker"},
                {"key": "mijia_blt_3_1j_battery", "enabled": True, "name": "无线开关", "room": "living", "kind": "sensor"},
            ])
            self.client.props[("d_light", 2, 3)] = 4000
            self.client.props[("d_light", 2, 1)] = True
            self.client.props[("d_ac", 2, 1)] = False

            house = Household(adapter)
            snap = house.snapshot()
            by_id = {d["id"]: d for d in snap["devices"]}
            plug = by_id["mijia_830047947"]
            self.assertEqual(plug["deviceName"], "公寓-智能插座")
            self.assertIn("set_prop", plug["cap"])
            self.assertTrue(any(m["label"] == "机身温度" and m["value"] == 34 for m in plug["metrics"]))

            speaker = by_id["mijia_327760570"]
            self.assertEqual(speaker["kind"], "speaker")
            self.assertIsNone(speaker["on"])
            self.assertIn("set_prop", speaker["cap"])
            self.assertEqual(speaker["metrics"][0]["value"], "暂停")

            btn = by_id["mijia_blt_3_1j_battery"]
            self.assertEqual(btn["metrics"][0]["label"], "按键模式")
            self.assertEqual(btn["metrics"][0]["value"], "多击模式")

            # bool, range, enum & write-only HTTP execution
            with serve(make_server(0, adapter)) as url:
                # Plug child lock bool toggle
                res = call(url + "/api/command", {
                    "id": "mijia_830047947",
                    "action": "set_prop",
                    "value": {"prop": "s7_p1_physical_controls_locked", "value": True},
                })
                self.assertEqual(res["receipts"][0]["status"], "confirmed")
                self.assertTrue(self.client.props[("830047947", 7, 1)])

                # Speaker range volume without primary on
                res = call(url + "/api/command", {
                    "id": "mijia_327760570",
                    "action": "set_prop",
                    "value": {"prop": "s2_p1_volume", "value": 55},
                })
                self.assertEqual(res["receipts"][0]["status"], "confirmed")
                self.assertEqual(self.client.props[("327760570", 2, 1)], 55)

                # Lamp write-only mode skips readback cleanly
                before_gets = len(self.client.get_calls)
                res = call(url + "/api/command", {
                    "id": "mijia_d_light",
                    "action": "set_prop",
                    "value": {"prop": "s2_p4_mode", "value": 1},
                })
                self.assertEqual(res["receipts"][0]["status"], "confirmed")
                self.assertEqual(self.client.props[("d_light", 2, 4)], 1)
                new_queries = [item for batch in self.client.get_calls[before_gets:] for item in batch]
                self.assertNotIn(("d_light", 2, 4), {(r["did"], r["siid"], r["piid"]) for r in new_queries})
                self.assertTrue(all(len(batch) <= 15 for batch in self.client.get_calls[before_gets:]))

                # Validation errors: AC off rejects requiresOn prop, out-of-range, bad enum, unknown prop
                for payload in (
                    {"id": "mijia_d_ac", "action": "set_prop", "value": {"prop": "s2_p2_mode", "value": 3}},
                    {"id": "mijia_d_light", "action": "set_prop", "value": {"prop": "s2_p3_color_temperature", "value": 9999}},
                    {"id": "mijia_d_light", "action": "set_prop", "value": {"prop": "s2_p4_mode", "value": 99}},
                    {"id": "mijia_830047947", "action": "set_prop", "value": {"prop": "s7_p1_physical_controls_locked", "value": "yes"}},
                    {"id": "mijia_830047947", "action": "set_prop", "value": {"prop": "missing", "value": True}},
                ):
                    with self.subTest(payload=payload), self.assertRaises(HTTPError) as err:
                        call(url + "/api/command", payload)
                    self.assertEqual(err.exception.code, 409)
                    err.exception.close()

            # Camera downgrade to switch drops camera-only kinds cleanly while retaining extra controls
            saved_cam = adapter.save_mappings([
                {"key": "mijia_262319297", "enabled": True, "name": "阳台相机", "room": "balcony", "kind": "switch"},
            ])
            self.assertEqual(saved_cam["count"], 1)
            cam_entry = adapter.mapping["mijia_262319297"]
            self.assertEqual(cam_entry["kind"], "switch")
            self.assertIn("s2_p3_night_shot", cam_entry["props"]["extra"])


    def test_apply_client_timeouts_and_offline_fallback(self):
        class FakeSession:
            def __init__(self):
                self.calls = []

            def request(self, method, url, **kwargs):
                self.calls.append((method, url, kwargs))
                return "ok"

        class FakeRawClient:
            def __init__(self):
                self._init_session()

            def _init_session(self):
                self.session = FakeSession()

        raw = FakeRawClient()
        _apply_client_timeouts(raw, timeout=(2, 4))
        raw.session.request("GET", "https://example.invalid")
        raw.session.request("POST", "https://example.invalid", timeout=9)
        self.assertEqual(raw.session.calls[0][2]["timeout"], (2, 4))
        self.assertEqual(raw.session.calls[1][2]["timeout"], 9)

        raw._init_session()
        raw.session.request("GET", "https://after.reinit")
        self.assertEqual(raw.session.calls[0][2]["timeout"], (2, 4))

        failing_client = FakeMijiaClient()
        failing_client.next_error = TimeoutError("timed out")
        legacy_mapping = {
            "mijia_458207179": {
                "did": "458207179",
                "name": "加湿器",
                "room": "living",
                "kind": "humidifier",
                "props": {"on": [2, 1]},
            },
            "mijia_458207179_temp": {
                "did": "458207179",
                "name": "加湿器 · 温度",
                "room": "living",
                "kind": "sensor",
                "props": {"value": [3, 7]},
            },
        }
        adapter = MijiaDirect("unused.json", legacy_mapping, client=failing_client)
        snap = Household(adapter).snapshot()
        self.assertFalse(snap["connected"])
        by_id = {d["id"]: d for d in snap["devices"]}
        self.assertEqual(by_id["mijia_458207179"]["did"], "458207179")
        self.assertEqual(by_id["mijia_458207179_temp"]["did"], "458207179")
        self.assertEqual(by_id["mijia_458207179_temp"]["deviceName"], "加湿器")

    def test_device_pin_and_anchor_validation_and_persistence(self):
        # Reject out-of-range or malformed anchors in normalize_mapping
        for bad_anchor in (
            [1.0, 2.0],
            [-0.1, 0.5, 1.0],
            [9.5, 0.5, 1.0],
            [1.0, 3.1, 1.0],
            [1.0, 0.5, 9.0],
            [True, 0.5, 1.0],
        ):
            with self.subTest(bad_anchor=bad_anchor), self.assertRaises(ValueError):
                normalize_mapping({
                    "mijia_bad": {
                        "did": "123",
                        "name": "Bad",
                        "room": "living",
                        "kind": "switch",
                        "pin": True,
                        "anchor": bad_anchor,
                        "props": {"on": [2, 1]},
                    }
                })

        with self.assertRaises(ValueError):
            normalize_mapping({
                "mijia_bad_pin": {
                    "did": "123",
                    "name": "BadPin",
                    "room": "living",
                    "kind": "switch",
                    "pin": "yes",
                    "props": {"on": [2, 1]},
                }
            })

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            map_path = tmp_dir / "mijia.json"
            catalog_path = tmp_dir / "mijia-catalog.json"
            adapter = MijiaDirect(
                "unused.json",
                dict(BASE_MAPPING),
                client=self.client,
                map_path=map_path,
                catalog_path=catalog_path,
                spec_cache_dir=tmp_dir / "specs",
                spec_fetcher=lambda st: RAW_SPECS[st],
                cache_ttl=0,
                device_list_ttl=0,
                sleep_fn=lambda _: None,
            )
            with serve(make_server(0, adapter)) as url:
                saved = call(
                    url + "/api/mijia/mappings",
                    {
                        "items": [
                            {
                                "key": "mijia_458207179",
                                "enabled": True,
                                "name": "客厅加湿器",
                                "room": "living",
                                "kind": "humidifier",
                                "pin": True,
                                "anchor": [7.5, 0.85, 5.4],
                            },
                            {
                                "key": "mijia_458207179_humidity",
                                "enabled": True,
                                "name": "客厅加湿器 · 湿度",
                                "room": "living",
                                "kind": "sensor",
                                "pin": False,
                            },
                        ]
                    },
                )
                self.assertEqual(saved["count"], 2)
                s_hum = next(x for x in saved["settings"]["items"] if x["key"] == "mijia_458207179")
                self.assertTrue(s_hum["mapped_pin"])
                self.assertEqual(s_hum["mapped_anchor"], [7.5, 0.85, 5.4])

                # Omitting anchor preserves custom anchor on subsequent save_mappings
                saved2 = call(
                    url + "/api/mijia/mappings",
                    {
                        "items": [
                            {"key": "mijia_458207179", "enabled": True, "name": "客厅加湿器", "room": "living", "kind": "humidifier"},
                        ]
                    },
                )
                s_hum2 = next(x for x in saved2["settings"]["items"] if x["key"] == "mijia_458207179")
                self.assertEqual(s_hum2["mapped_anchor"], [7.5, 0.85, 5.4])
                self.assertTrue(s_hum2["mapped_pin"])

                # Update pin + anchor via /api/mijia/pin
                updated = call(url + "/api/mijia/pin", {"id": "mijia_458207179", "pin": False, "anchor": [8.1234, 1.25, 6.2]})
                self.assertEqual(updated, {"ok": True, "id": "mijia_458207179", "pin": False, "anchor": [8.123, 1.25, 6.2]})
                snap = call(url + "/api/home")
                dev = next(d for d in snap["devices"] if d["id"] == "mijia_458207179")
                self.assertFalse(dev["pin"])
                self.assertEqual(dev["anchor"], [8.123, 1.25, 6.2])

                # Clear anchor with null and re-enable pin
                cleared = call(url + "/api/mijia/pin", {"id": "mijia_458207179", "pin": True, "anchor": None})
                self.assertEqual(cleared, {"ok": True, "id": "mijia_458207179", "pin": True, "anchor": None})
                persisted = json.loads(map_path.read_text(encoding="utf-8"))
                self.assertTrue(persisted["mijia_458207179"]["pin"])
                self.assertNotIn("anchor", persisted["mijia_458207179"])

                # Reject invalid coordinates on /api/mijia/pin
                with self.assertRaises(HTTPError) as bad:
                    call(url + "/api/mijia/pin", {"id": "mijia_458207179", "anchor": [99, 1, 1]})
                self.assertEqual(bad.exception.code, 400)
                bad.exception.close()

        # Non-mijia Demo mode rejects /api/mijia/pin and /api/mijia/monitor with 404
        from home import Demo
        with tempfile.TemporaryDirectory() as tmp2, serve(make_server(0, Demo(Path(tmp2) / "demo.db"))) as demo_url:
            with self.assertRaises(HTTPError) as not_mijia:
                call(demo_url + "/api/mijia/pin", {"id": "living_light", "pin": True})
            self.assertEqual(not_mijia.exception.code, 404)
            not_mijia.exception.close()
            with self.assertRaises(HTTPError) as not_mon:
                call(demo_url + "/api/mijia/monitor")
            self.assertEqual(not_mon.exception.code, 404)
            not_mon.exception.close()

    def test_mijia_router_monitor_binding_and_telemetry(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            map_path = tmp_dir / "mijia.json"
            catalog_path = tmp_dir / "mijia-catalog.json"
            monitor_path = tmp_dir / "mijia-monitor.json"
            # Intentionally map only the light so the router telemetry proves it works even when unmapped
            light_only = {"living_light": dict(BASE_MAPPING["living_light"])}
            adapter = MijiaDirect(
                "unused.json",
                light_only,
                client=self.client,
                map_path=map_path,
                catalog_path=catalog_path,
                monitor_path=monitor_path,
                spec_cache_dir=tmp_dir / "specs",
                spec_fetcher=lambda st: RAW_SPECS[st],
                cache_ttl=0,
                device_list_ttl=0,
                sleep_fn=lambda _: None,
            )
            with serve(make_server(0, adapter)) as url:
                listed = call(url + "/api/mijia/monitor")
                self.assertEqual(listed["router_did"], "")
                router = next(r for r in listed["routers"] if r["did"] == "772568669")
                self.assertEqual(router["name"], "Xiaomi_sm")
                self.assertIn("下载速率", router["caps"])
                self.assertIn("上传速率", router["caps"])
                self.assertIn("在线终端", router["caps"])

                saved = call(url + "/api/mijia/monitor", {"router_did": "772568669"})
                self.assertTrue(saved["ok"])
                self.assertEqual(saved["router_did"], "772568669")
                self.assertEqual(json.loads(monitor_path.read_text(encoding="utf-8"))["router_did"], "772568669")

                snap = call(url + "/api/home")["monitor"]
                self.assertTrue(snap["configured"])
                self.assertEqual(snap["wan"], "online")
                self.assertEqual(snap["router"]["name"], "Xiaomi_sm")
                self.assertAlmostEqual(snap["download"], round(123456 * 8e-6, 4), places=4)
                self.assertAlmostEqual(snap["upload"], round(65432 * 8e-6, 4), places=4)
                self.assertEqual(snap["clients"]["total"], 12)

                unbound = call(url + "/api/mijia/monitor", {"router_did": ""})
                self.assertEqual(unbound["router_did"], "")
                snap_after = call(url + "/api/home")["monitor"]
                self.assertFalse(snap_after["configured"])
                self.assertEqual(snap_after["wan"], "unbound")
                self.assertIsNone(snap_after.get("router"))

                with self.assertRaises(HTTPError) as bad_router:
                    call(url + "/api/mijia/monitor", {"router_did": "nonexistent_router"})
                self.assertEqual(bad_router.exception.code, 400)
                bad_router.exception.close()


if __name__ == "__main__":
    unittest.main()
