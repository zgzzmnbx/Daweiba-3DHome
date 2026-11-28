"""District weather and Chinese holiday schedules. Both feeds are independent of household control."""

from datetime import date, datetime, timedelta, timezone
import json
from http.client import HTTPException
from math import isfinite
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

CONFIG = Path(__file__).resolve().parent / "config"
CHINA = timezone(timedelta(hours=8))
WEATHER = "https://api.open-meteo.com/v1/forecast"
CALENDAR = "https://raw.githubusercontent.com/NateScarlet/holiday-cn/master/{}.json"
LUNAR_TABLE = "https://www.hko.gov.hk/tc/gts/time/calendar/text/files/T{}c.txt"
LUNAR_INDEX = "https://www.hko.gov.hk/tc/gts/time/conversion.htm"
SOLAR_FESTIVALS = ((1, 1, "元旦"), (5, 1, "劳动节"), (6, 1, "儿童节"), (9, 10, "教师节"), (10, 1, "国庆节"))
LUNAR_FESTIVALS = {
    "正月": ((1, "春节"), (15, "元宵节")), "五月": ((5, "端午节"),), "七月": ((7, "七夕"),),
    "八月": ((15, "中秋节"),), "九月": ((9, "重阳节"),), "十二月": ((8, "腊八节"),),
}
CODES = {
    0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾凇",
    51: "小毛毛雨", 53: "毛毛雨", 55: "密毛毛雨", 56: "冻毛毛雨", 57: "冻毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "强冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒", 80: "小阵雨", 81: "阵雨", 82: "强阵雨",
    85: "阵雪", 86: "强阵雪", 95: "雷雨", 96: "雷雨伴冰雹", 97: "强雷雨", 99: "强雷雨伴冰雹",
}


def online_data(url):
    request = Request(url, headers={"User-Agent": "Daweiba-3DHome/0.1 (+https://github.com/zgzzmnbx/Daweiba-3DHome)"})
    with urlopen(request, timeout=6) as response:
        payload = response.read(384_001)
    if len(payload) > 384_000:
        raise ValueError("Unexpected upstream size")
    if urlsplit(url).hostname == "www.hko.gov.hk":
        return payload.decode("utf-8-sig")
    return json.loads(payload)


def local_json(file):
    try:
        return json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def save_json(file, data):
    file.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=file.parent, delete=False) as tmp:
            name = Path(tmp.name)
            json.dump(data, tmp, ensure_ascii=False, allow_nan=False)
        os.replace(name, file)
    finally:
        if name is not None:
            name.unlink(missing_ok=True)


class Feed:
    """One lock per source, a last-good disk copy and a separate retry interval after failure."""

    def __init__(self, file, ttl, retry):
        self.file, self.ttl, self.retry = file, ttl, retry
        saved = local_json(file)
        self.value = saved.get("value") if isinstance(saved, dict) else None
        self.at = saved.get("at") if isinstance(saved, dict) else None
        if not isinstance(self.at, (int, float)) or not isinstance(self.value, dict):
            self.value = self.at = None
        self.due = (self.at or 0) + ttl if self.value is not None else 0
        self.failed = False
        self.lock = threading.Lock()

    def read(self, now, load):
        with self.lock:
            if now >= self.due or (self.at is not None and self.at > now + 60):
                try:
                    value = load()
                except (OSError, HTTPException, ValueError, KeyError, TypeError, IndexError, OverflowError):
                    self.failed = True
                    self.due = now + self.retry
                else:
                    self.value, self.at, self.failed = value, now, False
                    self.due = now + self.ttl
                    try:
                        save_json(self.file, {"value": value, "at": now})
                    except OSError:
                        pass  # Read-only deployments still use the in-memory cache.
            status = "unavailable" if self.value is None else "stale" if self.failed else "fresh"
            return self.value, self.at, status


def number(value):
    return value if isinstance(value, (float, int)) and not isinstance(value, bool) and isfinite(value) else None


def normalize_weather(raw):
    current = raw["current"]
    stamp, temp, code = number(current["time"]), number(current["temperature_2m"]), current["weather_code"]
    if stamp is None or temp is None or number(code) is None:
        raise ValueError("Missing current conditions")
    snow = (number(current.get("snowfall")) or 0) > 0
    rain = (number(current.get("rain")) or 0) + (number(current.get("showers")) or 0) > 0
    snowy = code in (71, 73, 75, 77, 85, 86)
    rainy = code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 97, 99)
    if (snow or snowy) and (rain or rainy):
        effect, label = "mixed", "雨夹雪"
    elif snow or snowy:
        effect, label = "snow", CODES[code] if snowy else "降雪"
    elif rain or rainy or (number(current.get("precipitation")) or 0) > 0:
        effect, label = "rain", CODES[code] if rainy else "降雨"
    else:
        effect, label = "clear", CODES.get(code, "天气未分类")
    strength = 3 if code in (55, 57, 65, 67, 75, 82, 86, 96, 97, 99) else 1 if code in (51, 56, 61, 71, 77, 80, 85) else 2
    hours = raw.get("hourly") or {}
    upcoming = [{"time": t, "mm": number(mm)} for t, mm in zip(hours.get("time", []), hours.get("precipitation", []))
                if number(t) is not None and stamp < t <= stamp + 6 * 3600]
    daily = raw.get("daily") or {}
    day = datetime.fromtimestamp(stamp, CHINA).date()
    limits = next(((number(lo), number(hi)) for t, lo, hi in zip(daily.get("time", []),
                   daily.get("temperature_2m_min", []), daily.get("temperature_2m_max", []))
                   if number(t) is not None and datetime.fromtimestamp(t, CHINA).date() == day), (None, None))
    return {"time": stamp, "temperature": temp, "label": label, "effect": effect, "strength": strength,
            "wind": number(current.get("wind_speed_10m")), "low": limits[0], "high": limits[1], "hours": upcoming[:6]}


def validate_year(raw, year):
    if raw["year"] != year or not raw["days"]:
        raise ValueError("Missing published holiday schedule")
    rows = []
    for item in raw["days"]:
        day = date.fromisoformat(item["date"])
        if not isinstance(item["isOffDay"], bool) or not isinstance(item["name"], str) or not item["name"].strip():
            raise ValueError("Invalid holiday entry")
        rows.append({"date": day.isoformat(), "name": item["name"], "off": item["isOffDay"]})
    papers = [p for p in raw.get("papers", []) if isinstance(p, str) and urlsplit(p).scheme == "https"
              and urlsplit(p).hostname in ("www.gov.cn", "gov.cn")]
    return {"days": rows, "papers": papers}


def reminders(rows, today):
    by_day = {row["date"]: row for row in rows}
    periods = []
    for stamp, row in sorted(by_day.items()):
        day = date.fromisoformat(stamp)
        if (periods and periods[-1]["name"] == row["name"] and periods[-1]["off"] == row["off"]
                and day == periods[-1]["end"] + timedelta(days=1)):
            periods[-1]["end"] = day
        else:
            periods.append({"name": row["name"], "off": row["off"], "start": day, "end": day})
    return [{"name": p["name"], "kind": "holiday" if p["off"] else "work",
             "start": p["start"].isoformat(), "end": p["end"].isoformat(),
             "inDays": max(0, (p["start"] - today).days)}
            for p in periods if p["end"] >= today][:6]


def lunar_dates(table, year):
    """Use HKO's first day of each regular lunar month. A December month may extend into January."""
    if not isinstance(table, str):
        raise ValueError("Missing Gregorian/lunar calendar table")
    dates = []
    for line in table.splitlines():
        entry = re.match(r"^(\d{4})年(\d+)月(\d+)日\s+(\S+)\s+(.*)", line)
        if not entry or int(entry[1]) != year:
            continue
        first = date(year, int(entry[2]), int(entry[3]))
        for day, name in LUNAR_FESTIVALS.get(entry[4], ()):
            dates.append({"name": name, "date": (first + timedelta(days=day - 1)).isoformat()})
        if "清明" in entry[5].split():
            dates.append({"name": "清明节", "date": first.isoformat()})
    if not {"春节", "元宵节", "清明节", "端午节", "中秋节", "七夕", "重阳节"}.issubset(e["name"] for e in dates):
        raise ValueError("Incomplete Gregorian/lunar calendar table")
    return {"dates": sorted(dates, key=lambda e: e["date"])}


class Outdoor:
    def __init__(self, directory, fetch=online_data, clock=time.time):
        self.fetch, self.clock = fetch, clock
        self.location = local_json(CONFIG / "weather-location.json") or {}
        self.directory = Path(directory) / "outdoor-cache"
        site = self.location
        self.weather_feed = None
        if (isinstance(site, dict) and isinstance(site.get("name"), str)
                and number(site.get("latitude")) is not None and -90 <= site["latitude"] <= 90
                and number(site.get("longitude")) is not None and -180 <= site["longitude"] <= 180):
            self.weather_feed = Feed(self.directory / f"weather-{site['latitude']}-{site['longitude']}.json", 900, 75)
        self.years = {}
        self.year_lock = threading.Lock()
        self.lunar_seed = local_json(CONFIG / "holidays" / "lunar.json") or {}

    def year_feed(self, key, ttl):
        with self.year_lock:
            if key not in self.years:
                self.years[key] = Feed(self.directory / f"{key}.json", ttl, 3600)
            return self.years[key]

    def weather(self):
        site, now = self.location, int(self.clock())
        if self.weather_feed is None:
            return {"location": "地点待配置", "status": "unavailable", "retrieved": None, "current": None}
        query = urlencode({"latitude": site["latitude"], "longitude": site["longitude"], "timezone": "Asia/Shanghai",
                           "timeformat": "unixtime", "forecast_days": 2, "hourly": "precipitation",
                           "daily": "temperature_2m_min,temperature_2m_max",
                           "current": "temperature_2m,weather_code,wind_speed_10m,precipitation,rain,showers,snowfall"})
        def latest():
            result = normalize_weather(self.fetch(WEATHER + "?" + query))
            previous = self.weather_feed.value
            if previous and result["time"] < previous["time"]:
                raise ValueError("Provider returned an older forecast")
            return result

        current, at, status = self.weather_feed.read(now, latest)
        if current and not -1800 <= now - current["time"] <= 7200:
            status = "stale"
        return {"location": site["name"], "status": status, "retrieved": at, "current": current}

    def calendar(self):
        now = int(self.clock())
        today = datetime.fromtimestamp(now, CHINA).date()
        rows, sources, festivals = [], [], []
        for year in (today.year, today.year + 1):
            feed = self.year_feed(f"calendar-{year}", 86400)
            value, at, status = feed.read(now, lambda: validate_year(self.fetch(CALENDAR.format(year)), year))
            if value is None:
                seed = local_json(CONFIG / "holidays" / f"{year}.json")
                if seed:
                    value, status = validate_year(seed, year), "bundled"
            if value:
                rows.extend(value["days"])
            sources.append({"year": year, "status": status, "retrieved": at, "papers": value["papers"] if value else []})
            festivals.extend({"name": name, "date": date(year, m, d).isoformat()} for m, d, name in SOLAR_FESTIVALS)

        # Only a lunar December that began the preceding year can contribute dates in early January.
        first_year = today.year - 1 if today.month == 1 and today.day <= 7 else today.year
        lunar_complete = True
        for year in range(first_year, today.year + 2):
            dates = self.lunar_seed.get(str(year))
            if dates is None:
                feed = self.year_feed(f"lunar-{year}", 365 * 86400)
                table, _, _ = feed.read(now, lambda: lunar_dates(self.fetch(LUNAR_TABLE.format(year)), year))
                if table is None:
                    lunar_complete = False
                    continue
                dates = table["dates"]
            festivals.extend(dates)
        events = reminders(rows, today)
        covered = {(e["name"], e["start"]) for e in events if e["kind"] == "holiday"}
        for item in festivals:
            stamp, name = item["date"], item["name"]
            days = (date.fromisoformat(stamp) - today).days
            if 0 <= days < 120 and (name, stamp) not in covered:
                events.append({"name": name, "kind": "festival", "start": stamp, "end": stamp, "inDays": days})
        events.sort(key=lambda e: (e["inDays"], e["start"]))
        return {"today": today.isoformat(), "sources": sources, "lunarSource": LUNAR_INDEX,
                "lunarComplete": lunar_complete, "events": events}
