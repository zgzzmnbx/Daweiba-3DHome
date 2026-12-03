"""Vehicle telemetry relay store, Chinese notification parser, and scoped push-token auth."""

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
from threading import Lock
import time

VEHICLE_ID = "p7_e29"
VEHICLE_NAME = "小鹏 P7"
VEHICLE_MODEL = "第二代 P7 (E29)"
VEHICLE_PAINT = "星瀚绿"
STALE_AFTER_SECONDS = 86400
MAX_HISTORY_ROWS = 50
RETURN_HISTORY_ROWS = 10

SOURCE_LABELS = {
    "manual": "手动对表",
    "phone_shortcut": "手机捷径",
    "phone_notify": "手机通知",
    "widget_bridge": "小组件桥接",
    "obd": "OBD 直读",
    "ha": "Home Assistant",
    "demo": "演示数据",
}

TELEMETRY_FIELDS = (
    "soc",
    "range_km",
    "charging",
    "charge_power_kw",
    "charge_limit",
    "locked",
    "cabin_temp",
    "ac_on",
    "odometer_km",
    "location",
)

TOKEN_PREFIX = "jlw_veh_"
TOKEN_MAX_FAILS = 10
TOKEN_FAIL_WINDOW = 300
TOKEN_LOCK_DURATION = 300

_SOC_KEYWORD_RE = re.compile(
    r"(?:电量|SOC|充至|剩余电量)[^0-9]{0,6}(\d{1,3}(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)
_SOC_ANY_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_RANGE_KEYWORD_RE = re.compile(
    r"(?:续航|里程|可行驶)[^0-9]{0,6}(\d{1,4}(?:\.\d+)?)\s*(?:km|公里)?",
    re.IGNORECASE,
)
_RANGE_UNIT_RE = re.compile(r"(\d{2,4}(?:\.\d+)?)\s*(?:km|公里)", re.IGNORECASE)
_POWER_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:kW|千瓦)", re.IGNORECASE)
_CABIN_TEMP_RE = re.compile(
    r"(?:车内|座舱|舱内)温度[^0-9\-]{0,6}(-?\d{1,2}(?:\.\d+)?)\s*(?:°C|℃|度)",
    re.IGNORECASE,
)


def _finite_number(raw):
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    val = float(raw)
    return val if math.isfinite(val) else None


def _clean_num(val):
    if val is None:
        return None
    if isinstance(val, float) and val.is_integer():
        return int(val)
    return round(float(val), 1)


def _parse_bool(raw, field_name):
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    raise ValueError(f"{field_name} 必须为布尔值")


def _parse_range_number(raw, field_name, lo, hi, *, integer=False):
    if raw is None:
        return None
    val = _finite_number(raw)
    if val is None:
        raise ValueError(f"{field_name} 必须为有效数字")
    if not (lo <= val <= hi):
        raise ValueError(f"{field_name} 超出范围 ({lo}–{hi})")
    if integer:
        return int(round(val))
    return round(val, 1)


def _parse_str(raw, field_name, max_len):
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError(f"{field_name} 必须为文本")
    cleaned = raw.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} 长度不能超过 {max_len} 个字符")
    return cleaned


def _format_delta(curr, prev):
    if curr is None or prev is None:
        return None
    diff = round(float(curr) - float(prev), 1)
    return int(diff) if diff.is_integer() else diff


def parse_vehicle_text(text: str) -> dict:
    """Extract normalized XPeng vehicle fields from Chinese app notification or widget text."""
    if not isinstance(text, str) or not text.strip():
        return {}
    cleaned = text.strip()
    parsed: dict = {}

    soc_match = _SOC_KEYWORD_RE.search(cleaned)
    if soc_match:
        val = float(soc_match.group(1))
        if 0.0 <= val <= 100.0:
            parsed["soc"] = _clean_num(val)
    else:
        for m in _SOC_ANY_RE.finditer(cleaned):
            before = cleaned[max(0, m.start() - 6) : m.start()]
            after = cleaned[m.end() : m.end() + 6]
            if any(word in before or word in after for word in ("上限", "限制", "限值")):
                continue
            val = float(m.group(1))
            if 0.0 <= val <= 100.0:
                parsed["soc"] = _clean_num(val)
                break

    range_match = _RANGE_KEYWORD_RE.search(cleaned) or _RANGE_UNIT_RE.search(cleaned)
    if range_match:
        val = float(range_match.group(1))
        if 0.0 <= val <= 1200.0:
            parsed["range_km"] = _clean_num(val)

    power_match = _POWER_RE.search(cleaned)
    if power_match:
        val = float(power_match.group(1))
        if 0.0 <= val <= 600.0:
            parsed["charge_power_kw"] = _clean_num(val)

    if any(kw in cleaned for kw in ("充电完成", "已充满", "停止充电", "拔枪", "充电结束")):
        parsed["charging"] = False
    elif any(kw in cleaned for kw in ("正在充电", "充电中", "开始充电")):
        parsed["charging"] = True

    if any(kw in cleaned for kw in ("已锁车", "已落锁", "车门已锁", "车辆已锁", "已上锁")):
        parsed["locked"] = True
    elif any(kw in cleaned for kw in ("已解锁", "未落锁", "车门未锁", "车辆已解锁", "车辆未锁", "未锁车")):
        parsed["locked"] = False

    if any(kw in cleaned for kw in ("空调已开启", "空调已打开", "极速降温已开启", "极速升温已开启", "驻车空调已开启")):
        parsed["ac_on"] = True
    elif any(kw in cleaned for kw in ("空调已关闭", "极速降温已关闭", "极速升温已关闭", "驻车空调已关闭")):
        parsed["ac_on"] = False

    temp_match = _CABIN_TEMP_RE.search(cleaned)
    if temp_match:
        val = float(temp_match.group(1))
        if -30.0 <= val <= 80.0:
            parsed["cabin_temp"] = _clean_num(val)

    return parsed


class VehicleTokenAuth:
    """Scoped push-token verifier storing only salted SHA-256 hashes on disk."""

    def __init__(self, path: Path | None, *, clock_fn=time.time):
        self.path = Path(path) if path else None
        self._clock = clock_fn
        self._lock = Lock()
        self._salt: bytes | None = None
        self._hash: bytes | None = None
        self._prefix: str | None = None
        self._updated_at: int | None = None
        self._fails: dict[str, list[float]] = {}
        self._locks: dict[str, float] = {}
        if self.path and self.path.is_file():
            self._load_from_file()

    def _load_from_file(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"无法读取车况推送令牌文件: {self.path}") from exc
        if not isinstance(data, dict) or data.get("algorithm") != "sha256_salted":
            raise ValueError("车况推送令牌文件格式无效")
        try:
            salt = bytes.fromhex(str(data.get("salt", "")))
            digest = bytes.fromhex(str(data.get("hash", "")))
        except ValueError as exc:
            raise ValueError("车况推送令牌摘要格式无效") from exc
        if len(salt) < 16 or len(digest) != 32:
            raise ValueError("车况推送令牌长度不足")
        self._salt = salt
        self._hash = digest
        self._prefix = str(data.get("prefix") or "") or None
        raw_ts = data.get("updated_at")
        self._updated_at = int(raw_ts) if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool) else None

    def configured(self) -> bool:
        with self._lock:
            return self._salt is not None and self._hash is not None

    def status(self) -> dict:
        with self._lock:
            return {
                "configured": self._salt is not None and self._hash is not None,
                "prefix": self._prefix,
                "updated_at": self._updated_at,
            }

    def rotate(self) -> dict:
        if self.path is None:
            raise ValueError("未配置令牌存储路径")
        raw_token = TOKEN_PREFIX + secrets.token_hex(16)
        salt = secrets.token_bytes(16)
        digest = hashlib.sha256(salt + raw_token.encode("utf-8")).digest()
        prefix = raw_token[:12] + "…"
        updated_at = int(self._clock())
        payload = {
            "algorithm": "sha256_salted",
            "salt": salt.hex(),
            "hash": digest.hex(),
            "prefix": prefix,
            "updated_at": updated_at,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
        with self._lock:
            self._salt = salt
            self._hash = digest
            self._prefix = prefix
            self._updated_at = updated_at
            self._fails.clear()
            self._locks.clear()
            status = {
                "configured": True,
                "prefix": self._prefix,
                "updated_at": self._updated_at,
            }
        return {"token": raw_token, "status": status}

    def _active_lock_locked(self, client_key: str, now: float) -> int:
        cutoff = now - TOKEN_FAIL_WINDOW
        for key in list(self._fails):
            kept = [t for t in self._fails[key] if t >= cutoff]
            if kept:
                self._fails[key] = kept
            else:
                del self._fails[key]
        for key in list(self._locks):
            if now >= self._locks[key]:
                del self._locks[key]
        until = self._locks.get(client_key, 0.0)
        return max(1, math.ceil(until - now)) if now < until else 0

    def verify(self, raw_token: str, client_key: str = "default") -> tuple[bool, int]:
        key = str(client_key or "default")
        with self._lock:
            retry_after = self._active_lock_locked(key, self._clock())
            if retry_after > 0:
                return False, retry_after
            salt, expected = self._salt, self._hash
        if not salt or not expected or not isinstance(raw_token, str) or not raw_token:
            matched = False
        else:
            candidate = hashlib.sha256(salt + raw_token.strip().encode("utf-8")).digest()
            matched = hmac.compare_digest(candidate, expected)
        with self._lock:
            now = self._clock()
            retry_after = self._active_lock_locked(key, now)
            if retry_after > 0:
                return False, retry_after
            if matched:
                self._fails.pop(key, None)
                self._locks.pop(key, None)
                return True, 0
            fails = self._fails.setdefault(key, [])
            fails.append(now)
            if len(fails) >= TOKEN_MAX_FAILS:
                self._locks[key] = now + TOKEN_LOCK_DURATION
            return False, 0


class VehicleStore:
    """SQLite-backed relay slot for XPeng E29 vehicle telemetry and calibration history."""

    def __init__(
        self,
        db_path: Path,
        *,
        mode: str = "live",
        token_path: Path | None = None,
        clock_fn=time.time,
    ):
        self.db_path = Path(db_path)
        self.mode = "demo" if mode == "demo" else "live"
        self._clock = clock_fn
        self._lock = Lock()
        self.token_auth = VehicleTokenAuth(token_path, clock_fn=clock_fn)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS vehicle_state (
                    id TEXT PRIMARY KEY,
                    configured INTEGER NOT NULL DEFAULT 0,
                    soc REAL,
                    range_km REAL,
                    charging INTEGER,
                    charge_power_kw REAL,
                    charge_limit INTEGER,
                    locked INTEGER,
                    cabin_temp REAL,
                    ac_on INTEGER,
                    odometer_km REAL,
                    location TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    sampled_at REAL,
                    received_at REAL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS vehicle_history (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    soc REAL,
                    range_km REAL,
                    charging INTEGER,
                    charge_power_kw REAL,
                    locked INTEGER,
                    location TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    sampled_at REAL NOT NULL,
                    received_at REAL NOT NULL
                )
                """
            )
            row = db.execute("SELECT id FROM vehicle_state WHERE id=?", (VEHICLE_ID,)).fetchone()
            if row is None:
                if self.mode == "demo":
                    now = float(self._clock())
                    ts = now - 300.0
                    db.execute(
                        """
                        INSERT INTO vehicle_state (
                            id, configured, soc, range_km, charging, charge_power_kw,
                            charge_limit, locked, cabin_temp, ac_on, odometer_km,
                            location, note, source, sampled_at, received_at
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            VEHICLE_ID,
                            1,
                            82.0,
                            672.0,
                            0,
                            None,
                            90,
                            1,
                            22.0,
                            0,
                            None,
                            "聚龙湾地库 B1",
                            "演示驻车样本",
                            "demo",
                            ts,
                            ts,
                        ),
                    )
                    hist_count = db.execute("SELECT COUNT(*) FROM vehicle_history").fetchone()[0]
                    if hist_count == 0:
                        db.execute(
                            """
                            INSERT INTO vehicle_history (
                                soc, range_km, charging, charge_power_kw, locked,
                                location, note, source, sampled_at, received_at
                            ) VALUES (?,?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                82.0,
                                672.0,
                                0,
                                None,
                                1,
                                "聚龙湾地库 B1",
                                "演示驻车样本",
                                "demo",
                                ts,
                                ts,
                            ),
                        )
                else:
                    db.execute(
                        "INSERT INTO vehicle_state (id, configured) VALUES (?, 0)",
                        (VEHICLE_ID,),
                    )

    @staticmethod
    def _row_to_state(row) -> dict:
        if row is None:
            return {
                "configured": False,
                "soc": None,
                "range_km": None,
                "charging": None,
                "charge_power_kw": None,
                "charge_limit": None,
                "locked": None,
                "cabin_temp": None,
                "ac_on": None,
                "odometer_km": None,
                "location": "",
                "note": "",
                "source": "",
                "sampled_at": None,
                "received_at": None,
            }
        return {
            "configured": bool(row[1]),
            "soc": _clean_num(row[2]),
            "range_km": _clean_num(row[3]),
            "charging": None if row[4] is None else bool(row[4]),
            "charge_power_kw": _clean_num(row[5]),
            "charge_limit": row[6],
            "locked": None if row[7] is None else bool(row[7]),
            "cabin_temp": _clean_num(row[8]),
            "ac_on": None if row[9] is None else bool(row[9]),
            "odometer_km": _clean_num(row[10]),
            "location": row[11] or "",
            "note": row[12] or "",
            "source": row[13] or "",
            "sampled_at": row[14],
            "received_at": row[15],
        }

    def _build_base(self, state: dict, now: float) -> dict:
        configured = bool(state["configured"])
        sampled_at = state["sampled_at"]
        age = max(0.0, now - float(sampled_at)) if (configured and sampled_at is not None) else None
        source = state["source"] or ("demo" if self.mode == "demo" and configured else "")
        return {
            "id": VEHICLE_ID,
            "name": VEHICLE_NAME,
            "model": VEHICLE_MODEL,
            "paint": VEHICLE_PAINT,
            "mode": self.mode,
            "configured": configured,
            "soc": state["soc"],
            "range_km": state["range_km"],
            "charging": state["charging"],
            "charge_power_kw": state["charge_power_kw"],
            "charge_limit": state["charge_limit"],
            "locked": state["locked"],
            "cabin_temp": state["cabin_temp"],
            "ac_on": state["ac_on"],
            "odometer_km": state["odometer_km"],
            "location": state["location"],
            "note": state["note"],
            "source": source,
            "source_label": SOURCE_LABELS.get(source, "未对表" if not configured else source),
            "sampled_at": sampled_at,
            "received_at": state["received_at"],
            "age_seconds": None if age is None else int(round(age)),
            "stale": bool(configured and age is not None and age > STALE_AFTER_SECONDS),
        }

    def summary(self) -> dict:
        with self._lock, closing(sqlite3.connect(self.db_path)) as db:
            row = db.execute(
                """
                SELECT id, configured, soc, range_km, charging, charge_power_kw,
                       charge_limit, locked, cabin_temp, ac_on, odometer_km,
                       location, note, source, sampled_at, received_at
                FROM vehicle_state WHERE id=?
                """,
                (VEHICLE_ID,),
            ).fetchone()
            return self._build_base(self._row_to_state(row), float(self._clock()))

    def snapshot(self) -> dict:
        with self._lock, closing(sqlite3.connect(self.db_path)) as db:
            row = db.execute(
                """
                SELECT id, configured, soc, range_km, charging, charge_power_kw,
                       charge_limit, locked, cabin_temp, ac_on, odometer_km,
                       location, note, source, sampled_at, received_at
                FROM vehicle_state WHERE id=?
                """,
                (VEHICLE_ID,),
            ).fetchone()
            hist_rows = db.execute(
                """
                SELECT seq, soc, range_km, charging, charge_power_kw, locked,
                       location, note, source, sampled_at, received_at
                FROM vehicle_history
                ORDER BY seq DESC
                LIMIT ?
                """,
                (RETURN_HISTORY_ROWS + 1,),
            ).fetchall()
            base = self._build_base(self._row_to_state(row), float(self._clock()))

        history = []
        for idx, hrow in enumerate(hist_rows[:RETURN_HISTORY_ROWS]):
            prev = hist_rows[idx + 1] if idx + 1 < len(hist_rows) else None
            soc_val = _clean_num(hrow[1])
            range_val = _clean_num(hrow[2])
            prev_soc = _clean_num(prev[1]) if prev else None
            prev_range = _clean_num(prev[2]) if prev else None
            src = hrow[8] or ""
            history.append(
                {
                    "id": hrow[0],
                    "soc": soc_val,
                    "range_km": range_val,
                    "soc_delta": _format_delta(soc_val, prev_soc),
                    "range_delta": _format_delta(range_val, prev_range),
                    "charging": None if hrow[3] is None else bool(hrow[3]),
                    "charge_power_kw": _clean_num(hrow[4]),
                    "locked": None if hrow[5] is None else bool(hrow[5]),
                    "location": hrow[6] or "",
                    "note": hrow[7] or "",
                    "source": src,
                    "source_label": SOURCE_LABELS.get(src, src),
                    "sampled_at": hrow[9],
                    "received_at": hrow[10],
                }
            )
        token_status = self.token_auth.status()
        base["history"] = history
        base["token_configured"] = token_status["configured"]
        base["token_prefix"] = token_status["prefix"]
        base["token_updated_at"] = token_status["updated_at"]
        return base

    def record(self, payload: dict, *, default_source: str = "manual") -> dict:
        if not isinstance(payload, dict):
            raise ValueError("车况请求体须为 JSON 对象")
        raw_text = payload.get("text")
        if raw_text is not None and not isinstance(raw_text, str):
            raise ValueError("text 必须为字符串")
        parsed_text = parse_vehicle_text(raw_text) if raw_text else {}

        merged = dict(parsed_text)
        explicit_keys = set()
        for key in TELEMETRY_FIELDS:
            if key in payload:
                merged[key] = payload[key]
                explicit_keys.add(key)

        validated: dict = {}
        if "soc" in merged:
            validated["soc"] = _parse_range_number(merged["soc"], "电量 (soc)", 0, 100)
        if "range_km" in merged:
            validated["range_km"] = _parse_range_number(merged["range_km"], "续航 (range_km)", 0, 1200)
        if "charging" in merged:
            validated["charging"] = _parse_bool(merged["charging"], "充电状态 (charging)")
        if "charge_power_kw" in merged:
            validated["charge_power_kw"] = _parse_range_number(
                merged["charge_power_kw"], "充电功率 (charge_power_kw)", 0, 600
            )
        if "charge_limit" in merged:
            validated["charge_limit"] = _parse_range_number(
                merged["charge_limit"], "充电上限 (charge_limit)", 50, 100, integer=True
            )
        if "locked" in merged:
            validated["locked"] = _parse_bool(merged["locked"], "门锁状态 (locked)")
        if "cabin_temp" in merged:
            validated["cabin_temp"] = _parse_range_number(
                merged["cabin_temp"], "车内温度 (cabin_temp)", -30, 80
            )
        if "ac_on" in merged:
            validated["ac_on"] = _parse_bool(merged["ac_on"], "车内空调 (ac_on)")
        if "odometer_km" in merged:
            validated["odometer_km"] = _parse_range_number(
                merged["odometer_km"], "总里程 (odometer_km)", 0, 2_000_000
            )
        if "location" in merged:
            validated["location"] = _parse_str(merged["location"], "停放位置 (location)", 40)

        has_effective_telemetry = any(
            (k == "location" and bool(validated.get(k)))
            or (k != "location" and validated.get(k) is not None)
            for k in TELEMETRY_FIELDS
        )
        if not has_effective_telemetry:
            raise ValueError("未识别到有效车况读数")

        source = payload.get("source")
        if source is None:
            source = "phone_notify" if (raw_text and default_source == "phone_shortcut") else default_source
        if not isinstance(source, str) or source not in SOURCE_LABELS:
            raise ValueError("不支持的车况数据来源")

        note_present = "note" in payload
        note = _parse_str(payload.get("note"), "备注 (note)", 120) if note_present else None

        now = float(self._clock())
        raw_sampled = payload.get("sampled_at")
        if raw_sampled is None:
            sampled_at = now
        else:
            sampled_val = _finite_number(raw_sampled)
            if sampled_val is None or sampled_val <= 0:
                raise ValueError("sampled_at 须为有效的 Unix 时间戳")
            sampled_at = sampled_val

        with self._lock, closing(sqlite3.connect(self.db_path)) as db, db:
            prev_row = db.execute(
                """
                SELECT id, configured, soc, range_km, charging, charge_power_kw,
                       charge_limit, locked, cabin_temp, ac_on, odometer_km,
                       location, note, source, sampled_at, received_at
                FROM vehicle_state WHERE id=?
                """,
                (VEHICLE_ID,),
            ).fetchone()
            prev = self._row_to_state(prev_row)

            effective_sampled_at = sampled_at
            if (
                prev["configured"]
                and prev["source"] != "demo"
                and prev["sampled_at"] is not None
                and sampled_at < float(prev["sampled_at"])
            ):
                effective_sampled_at = float(prev["sampled_at"])

            next_state = dict(prev)
            for key, val in validated.items():
                if key in explicit_keys or val is not None:
                    next_state[key] = val

            if validated.get("charging") is False and "charge_power_kw" not in merged:
                next_state["charge_power_kw"] = None

            if note_present:
                next_state["note"] = note
            elif raw_text:
                next_state["note"] = raw_text.strip()[:80]
            else:
                next_state["note"] = ""

            next_state["configured"] = True
            next_state["source"] = source
            next_state["sampled_at"] = effective_sampled_at
            next_state["received_at"] = now

            db.execute(
                """
                INSERT INTO vehicle_state (
                    id, configured, soc, range_km, charging, charge_power_kw,
                    charge_limit, locked, cabin_temp, ac_on, odometer_km,
                    location, note, source, sampled_at, received_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    configured=excluded.configured,
                    soc=excluded.soc,
                    range_km=excluded.range_km,
                    charging=excluded.charging,
                    charge_power_kw=excluded.charge_power_kw,
                    charge_limit=excluded.charge_limit,
                    locked=excluded.locked,
                    cabin_temp=excluded.cabin_temp,
                    ac_on=excluded.ac_on,
                    odometer_km=excluded.odometer_km,
                    location=excluded.location,
                    note=excluded.note,
                    source=excluded.source,
                    sampled_at=excluded.sampled_at,
                    received_at=excluded.received_at
                """,
                (
                    VEHICLE_ID,
                    1,
                    next_state["soc"],
                    next_state["range_km"],
                    None if next_state["charging"] is None else int(bool(next_state["charging"])),
                    next_state["charge_power_kw"],
                    next_state["charge_limit"],
                    None if next_state["locked"] is None else int(bool(next_state["locked"])),
                    next_state["cabin_temp"],
                    None if next_state["ac_on"] is None else int(bool(next_state["ac_on"])),
                    next_state["odometer_km"],
                    next_state["location"],
                    next_state["note"],
                    source,
                    effective_sampled_at,
                    now,
                ),
            )
            last_hist = db.execute(
                """
                SELECT soc, range_km, charging, charge_power_kw, locked,
                       location, note, source, sampled_at
                FROM vehicle_history
                ORDER BY seq DESC
                LIMIT 1
                """
            ).fetchone()
            curr_hist_row = (
                next_state["soc"],
                next_state["range_km"],
                None if next_state["charging"] is None else int(bool(next_state["charging"])),
                next_state["charge_power_kw"],
                None if next_state["locked"] is None else int(bool(next_state["locked"])),
                next_state["location"],
                next_state["note"],
                source,
                effective_sampled_at,
            )
            is_duplicate = (
                source != "manual"
                and last_hist is not None
                and tuple(last_hist) == curr_hist_row
            )
            if not is_duplicate:
                db.execute(
                    """
                    INSERT INTO vehicle_history (
                        soc, range_km, charging, charge_power_kw, locked,
                        location, note, source, sampled_at, received_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        next_state["soc"],
                        next_state["range_km"],
                        None if next_state["charging"] is None else int(bool(next_state["charging"])),
                        next_state["charge_power_kw"],
                        None if next_state["locked"] is None else int(bool(next_state["locked"])),
                        next_state["location"],
                        next_state["note"],
                        source,
                        effective_sampled_at,
                        now,
                    ),
                )
                db.execute(
                    """
                    DELETE FROM vehicle_history
                    WHERE seq NOT IN (
                        SELECT seq FROM vehicle_history ORDER BY seq DESC LIMIT ?
                    )
                    """,
                    (MAX_HISTORY_ROWS,),
                )

        return self.snapshot()

    def rotate_token(self) -> dict:
        return self.token_auth.rotate()


def main() -> int:
    cli = argparse.ArgumentParser(description="聚龙湾 A1 小鹏 P7 车况中转令牌配置")
    cli.add_argument(
        "--init-token",
        dest="path",
        metavar="TOKEN_JSON",
        required=True,
        help="生成或轮换车况推送令牌并保存哈希到指定 JSON",
    )
    args = cli.parse_args()
    auth = VehicleTokenAuth(Path(args.path))
    result = auth.rotate()
    print(f"已更新车况推送令牌哈希: {args.path}")
    print(f"推送令牌 (仅显示一次): {result['token']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
