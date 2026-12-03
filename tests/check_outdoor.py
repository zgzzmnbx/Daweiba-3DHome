"""Exercise the atmospheric display and calendar through the real desktop and touch controls."""

from datetime import datetime
from pathlib import Path
import sys
import tempfile
import time

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from home import Demo
from outdoor import Outdoor, normalize_weather
from server import make_server
from test_household import serve
from test_outdoor import fake_weather, disconnected


def check(browser, origin, phone=False):
    width, height = (320, 568) if phone else (1152, 720)
    page = browser.new_page(viewport={"width": width, "height": height}, has_touch=phone, is_mobile=phone,
                            reduced_motion="reduce" if phone else "no-preference")
    errors, writes = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda r: writes.append(r.url) if r.method == "POST" else None)
    page.goto(origin + "/?style=studio&time=night")
    expect(page.locator("#workspace")).to_have_attribute("data-weather", "rain", timeout=20000)
    expect(page.locator("#turntable-controls")).not_to_have_attribute("hidden", "")
    panel = page.locator("#outdoor-card")
    trigger = page.get_by_role("button", name="天气与节日")
    if phone:
        trigger.tap()
    else:
        trigger.focus()
        page.keyboard.press("Enter")
    expect(panel).to_be_visible()
    expect(panel.get_by_role("heading", name="天津市滨海新区")).to_be_visible()
    expect(page.locator("#hourly-rain li")).to_have_count(6)
    expect(page.locator("#holiday-list li")).to_have_count(3)
    n = panel.locator('[data-sky="snow"]')
    n.tap() if phone else n.click()
    expect(page.locator("#workspace")).to_have_attribute("data-weather", "snow")
    expect(page.locator("#current-description")).to_have_text("小雨")
    expect(page.locator("#weather-mode-note")).to_have_text("下雪预览")
    expect(page.locator(".rain-air")).to_be_visible()
    flake = page.locator(".rain-air .flake").first
    pose = "e => getComputedStyle(e).transform"
    first = flake.evaluate(pose)
    if phone:
        expect(flake).to_have_css("animation-play-state", "paused")
        page.wait_for_timeout(170)
        assert flake.evaluate(pose) == first
    else:
        expect(flake).not_to_have_css("transform", first)
    box = panel.bounding_box()
    assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    if not phone:
        expect(trigger).to_be_focused()
    labels = page.locator(".map-label")
    points = "els => els.map(e => [e.style.left, e.style.top])"
    anchors = labels.evaluate_all(points)
    page.locator("#tools-toggle").click()
    page.get_by_role("button", name="夜景", exact=True).click()
    page.get_by_role("button", name="白模", exact=True).click()
    expect(page.locator("#workspace")).to_have_attribute("data-weather", "snow")
    assert labels.evaluate_all(points) == anchors
    page.locator("#tools-toggle").click()
    trigger.click()
    panel.locator('[data-sky="rain"]').click()
    expect(page.locator(".rain-air .drop").first).to_be_attached()
    panel.locator('[data-sky="clear"]').click()
    expect(page.locator(".rain-air")).to_be_hidden()
    panel.locator('[data-sky="live"]').click()
    expect(page.locator("#workspace")).to_have_attribute("data-weather", "rain")
    assert "weather=" not in page.url
    panel.get_by_role("button", name="收起天气与节日").click()
    page.get_by_role("button", name="实户图", exact=True).click()
    expect(page.locator(".rain-air")).to_be_hidden()
    trigger.click()
    expect(page.locator("#holiday-list")).to_be_visible()
    if phone:
        page.touchscreen.tap(width - 12, height - 12)
        expect(panel).to_be_hidden()
    else:
        page.mouse.move(width * 0.65, height * 0.5)
        page.mouse.wheel(0, -120)
        expect(panel).to_be_hidden()
        trigger.click()
        expect(panel).to_be_visible()
        page.mouse.click(width * 0.65, height * 0.5, button="right")
        expect(panel).to_be_hidden()
        trigger.click()
        expect(panel).to_be_visible()
        page.mouse.move(width * 0.65, height * 0.5)
        expect(panel).to_be_hidden(timeout=4500)
    assert not errors and not writes, (errors, writes)
    page.close()


def check_offline(browser, origin):
    page = browser.new_page()
    page.route("**/api/weather", lambda route: route.abort())
    page.goto(origin + "/?weather=snow")
    page.get_by_role("button", name="天气与节日").click()
    expect(page.locator("#current-description")).to_have_text("暂无天气")
    expect(page.locator("#workspace")).to_have_attribute("data-weather", "snow")
    expect(page.locator("#holiday-list li")).to_have_count(3)
    page.locator('[data-sky="live"]').click()
    expect(page.locator(".rain-air")).to_be_hidden()
    page.unroute("**/api/weather")
    page.evaluate("window.dispatchEvent(new Event('online'))")
    expect(page.locator("#workspace")).to_have_attribute("data-weather", "rain")
    packet = page.request.get(origin + "/api/weather").json()
    page.route("**/api/weather", lambda route: route.fulfill(json=packet))
    for code, rain, snow, effect in [(75, 0, 1, "snow"), (71, 1, .2, "mixed"), (0, 0, 0, "clear")]:
        packet["current"] = normalize_weather(fake_weather(int(time.time()), code, rain, snow))
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(page.locator("#workspace")).to_have_attribute("data-weather", effect)
        if effect == "mixed":
            expect(page.locator(".rain-air .flake").first).to_be_visible()
            expect(page.locator(".rain-air .drop").first).to_be_visible()
    page.close()


def check_beijing_midnight(browser, origin, root):
    day = ["2027-02-19"]
    calendar = Outdoor(root, disconnected, lambda: datetime.fromisoformat(day[0] + "T12:00:00+08:00").timestamp())
    page = browser.new_page(timezone_id="America/New_York", reduced_motion="reduce")
    page.clock.install(time="2027-02-19T15:58:00Z")
    page.route("**/api/holidays", lambda r: r.fulfill(json=calendar.calendar()))
    page.goto(origin)
    page.get_by_role("button", name="天气与节日").click()
    lantern = page.locator("#holiday-list li").filter(has_text="元宵节")
    expect(lantern).to_contain_text("明天")
    page.clock.pause_at("2027-02-19T15:59:58Z")
    day[0] = "2027-02-20"
    page.clock.fast_forward(4000)
    expect(lantern).to_contain_text("今天")
    page.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        def fetch(url):
            return fake_weather(int(time.time())) if "forecast" in url else disconnected(url)
        server = make_server(0, Demo(root / "demo.db"), outdoor=Outdoor(root, fetch))
        with serve(server) as origin, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", args=[
                "--no-proxy-server", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
            ])
            try:
                check(browser, origin)
                check(browser, origin, True)
                check_offline(browser, origin)
                check_beijing_midnight(browser, origin, root)
            finally:
                browser.close()
    print("PASS weather sync, rain and snow, manual previews, reduced motion, holiday panel and offline fallback")
