import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from urllib.request import urlopen

from home import Demo
from outdoor import CHINA, CONFIG, Outdoor, lunar_dates, normalize_weather
from server import make_server
from test_household import serve


def fake_weather(stamp, code=61, rain=1, snow=0):
    hour = stamp - stamp % 3600
    return {"current": {"time": stamp, "temperature_2m": 3.2, "weather_code": code, "rain": rain,
                        "snowfall": snow, "wind_speed_10m": 7.3},
            "hourly": {"time": [hour + i * 3600 for i in range(8)], "precipitation": [0, 1, None, 2, 0, 0, 0, 1]},
            "daily": {"time": [stamp], "temperature_2m_min": [-1], "temperature_2m_max": [6]}}


def disconnected(_url):
    raise OSError("offline fixture")


class OutdoorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = int(datetime(2026, 11, 28, 13, 10, tzinfo=CHINA).timestamp())

    def test_precipitation_codes_actual_amounts_and_partial_forecast(self):
        for code, rain, snow, effect in ((0, 0, 0, "clear"), (45, 0, 0, "clear"), (66, 0, 0, "rain"),
                                       (95, 0, 0, "rain"), (86, 0, 0, "snow"), (71, 1, .2, "mixed")):
            with self.subTest(code=code):
                reading = normalize_weather(fake_weather(self.now, code, rain, snow))
                self.assertEqual(reading["effect"], effect)
                self.assertEqual(len(reading["hours"]), 6)
                self.assertIsNone(reading["hours"][1]["mm"])
                self.assertEqual((reading["low"], reading["high"]), (-1, 6))
        with self.assertRaises(ValueError):
            normalize_weather(fake_weather(self.now) | {"current": {"time": self.now, "temperature_2m": None, "weather_code": 0}})

    def test_concurrent_weather_and_last_good_after_restart(self):
        urls, waiting = [], Event()
        def fetch(url):
            urls.append(url)
            waiting.wait(1)
            return fake_weather(self.now)
        service = Outdoor(self.root, fetch, lambda: self.now)
        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs = [pool.submit(service.weather) for _ in range(5)]
            waiting.set()
            self.assertTrue(all(job.result()["status"] == "fresh" for job in jobs))
        self.assertEqual(len(urls), 1)
        self.assertIn("latitude=39.01", urls[0])
        self.assertIn("longitude=117.71", urls[0])
        self.now += 1000
        restart = Outdoor(self.root, disconnected, lambda: self.now)
        stale = restart.weather()
        self.assertEqual(stale["status"], "stale")
        self.assertEqual(stale["retrieved"], self.now - 1000)
        self.now += 80
        restart.fetch = lambda url: fake_weather(self.now, 75, 0, 1)
        self.assertEqual(restart.weather()["current"]["effect"], "snow")
        self.now += 1000
        restart.fetch = lambda url: fake_weather(self.now - 9000)
        self.assertEqual(restart.weather()["status"], "stale")

    def test_published_holidays_workdays_and_local_midnight(self):
        service = Outdoor(self.root, disconnected, lambda: self.now)
        self.now = int(datetime(2026, 12, 31, 23, 59, tzinfo=CHINA).timestamp())
        cal = service.calendar()
        self.assertEqual(cal["today"], "2026-12-31")
        self.assertEqual(cal["sources"][1]["status"], "bundled")
        self.assertEqual(cal["events"][0], {"name": "元旦", "kind": "holiday", "start": "2027-01-01",
                                            "end": "2027-01-03", "inDays": 1})
        self.now += 120
        today = service.calendar()
        self.assertEqual(today["events"][0]["inDays"], 0)
        self.assertEqual(today["sources"][1]["status"], "unavailable")
        self.assertTrue(any(e["kind"] == "work" and e["name"] == "春节" for e in today["events"]))

    def test_http_feeds_stay_independent_of_house_devices(self):
        def fetch(url):
            if "forecast" in url:
                return disconnected(url)
            return json.loads((CONFIG / "holidays" / url.rsplit("/", 1)[1]).read_text(encoding="utf8"))
        service = Outdoor(self.root, fetch, lambda: self.now)
        with serve(make_server(0, Demo(self.root / "house.db"), outdoor=service)) as origin:
            def read(path):
                with urlopen(origin + path, timeout=3) as r:
                    return json.load(r)
            self.assertEqual(read("/api/weather"), {"location": "天津市滨海新区", "status": "unavailable", "retrieved": None, "current": None})
            self.assertTrue(all(s["status"] == "fresh" for s in read("/api/holidays")["sources"]))
            self.assertEqual(len(read("/api/home")["devices"]), 16)

    def test_official_lunar_dates_leap_month_and_cross_year(self):
        service = Outdoor(self.root, disconnected, lambda: self.now)
        for day, name, festival in [
                ("2026-09-01", "中秋节", "2026-09-25"), ("2027-02-19", "元宵节", "2027-02-20"),
                ("2027-04-01", "清明节", "2027-04-05"), ("2028-01-01", "腊八节", "2028-01-04")]:
            with self.subTest(day=day):
                self.now = int(datetime.fromisoformat(day + "T12:00:00+08:00").timestamp())
                self.assertTrue(any(e["name"] == name and e["start"] == festival
                                    for e in service.calendar()["events"]))
        sample = "\n".join(["2027年2月6日 正月 星期六", "2027年4月5日 廿九 星期一 清明",
                            "2027年6月5日 五月 星期六", "2027年8月2日 七月 星期一",
                            "2027年9月1日 八月 星期三", "2027年9月30日 九月 星期四",
                            "2027年10月30日 閏九月 星期六", "2027年12月28日 十二月 星期二"])
        events = lunar_dates(sample, 2027)["dates"]
        self.assertEqual([e["date"] for e in events if e["name"] == "重阳节"], ["2027-10-08"])
        self.assertIn({"name": "腊八节", "date": "2028-01-04"}, events)
