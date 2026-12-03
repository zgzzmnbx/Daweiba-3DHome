"""Exercise charts and the terminal on a real WebGL page and a monitor-only HA fixture."""
import re
import sys
import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from home import Assistant, Demo
from outdoor import Outdoor
from server import VERSION, make_server
from test_household import FakeHA, serve
from test_outdoor import disconnected


def desktop(browser, origin):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(origin + "/?time=night&style=studio")
    expect(page.locator("#night-toggle")).to_be_enabled(timeout=30000)
    theme = page.get_by_role("combobox", name="界面主题")
    expect(theme).to_have_value("classic")
    def cards():
        return page.locator(".monitor-card, #room-panel").evaluate_all(
            """elements=>elements.map(e=>{
              const s=getComputedStyle(e);
              return [s.backgroundColor,s.borderColor,s.borderRadius].join('|');
            })""")
    classic = cards()
    assert len(classic) == 4 and len(set(classic)) == 1, classic
    expect(page.locator("#monitor-source")).to_have_text("演示数据")
    classic_ring = page.locator("#clients-ring").evaluate("e=>getComputedStyle(e).backgroundImage")
    theme.select_option("cyber")
    expect(page.locator("body")).to_have_attribute("data-theme", "cyber")
    cyber = cards()
    assert len(set(cyber)) == 1 and cyber != classic, cyber
    assert page.locator("#clients-ring").evaluate("e=>getComputedStyle(e).backgroundImage") != classic_ring
    expect(page.locator("#night-toggle")).to_have_attribute("aria-pressed", "true")
    page.goto(origin + "/?time=night&style=studio")
    expect(theme).to_have_value("cyber")
    theme.select_option("classic")
    assert cards() == classic
    expect(page.locator("#monitor-source")).to_have_text("演示数据")
    expect(page.locator("#nas-meters meter")).to_have_count(2)
    assert page.locator("#clients-ring").evaluate("e=>getComputedStyle(e).backgroundImage.includes('conic-gradient')")
    total, *groups = [int(page.locator("#clients-" + k).inner_text()) for k in ("total", "wifi", "wired", "other")]
    assert total == sum(groups)
    down, up = [page.locator("#wan-" + k + "-line").get_attribute("d") for k in ("down", "up")]
    assert down != up and down.count("C") >= 35 and up.count("C") >= 35
    expect(page.locator("#panel-rtt")).to_have_text(re.compile(r"\d+ ms"))
    frame = page.locator("#model-frame").bounding_box()
    rail = page.locator(".meter-rail").bounding_box()
    feed = page.locator("#event-card").bounding_box()
    assert rail["x"] == feed["x"] and rail["width"] == feed["width"]
    assert rail["y"] + rail["height"] <= feed["y"] and feed["x"] + feed["width"] <= frame["x"]
    assert feed["y"] + feed["height"] <= frame["y"] + frame["height"]
    assert frame["width"] > 720 and frame["height"] > 610
    page.get_by_role("button", name="爆炸视图").click()
    expect(page.locator(".layer-note:visible")).to_have_count(3)
    page.get_by_role("button", name="立体", exact=True).click()
    lines = page.locator("#log-lines")
    follow = page.locator("#log-follow")
    # Wait for an actual second server sampling tick.
    expect(page.locator("#wan-down-line")).not_to_have_attribute("d", down, timeout=18000)
    expect(page.locator("#response-line")).to_have_attribute("d", re.compile("C"))
    expect(page.locator("#log-lines li[data-topic=NET]").nth(1)).to_be_attached(timeout=18000)
    follow.click()
    expect(follow).to_have_text("继续滚动")
    before = lines.inner_text()
    page.get_by_role("switch", name="客厅主灯开关").click()
    expect(page.get_by_role("switch", name="客厅主灯开关")).to_have_attribute("aria-checked", "false")
    assert before == lines.inner_text()
    follow.click()
    expect(lines).to_contain_text("客厅主灯")
    page.locator("#log-filter").select_option("CTRL")
    expect(lines.locator("li")).to_have_count(1)
    expect(lines.locator("li")).to_have_attribute("data-level", "ok")
    page.locator("#log-filter").select_option("warn")
    expect(lines).to_contain_text("容量提醒")
    page.locator("#log-filter").select_option("all")
    # Keyboard users can read older messages; new arrivals stay frozen until resumed.
    lines.locator("li").last.wait_for()
    page.locator("#log-scroll").focus()
    page.keyboard.press("Home")
    expect(follow).to_have_text("继续滚动")
    follow.click()
    page.route("**/api/home", lambda route: route.abort())
    page.locator("#refresh").click()
    expect(page.locator("#wan-state")).to_contain_text("同步中断")
    expect(lines.locator('li[data-topic=WEB][data-level=warn]')).to_have_count(1)
    page.locator("#refresh").click()
    expect(lines.locator('li[data-topic=WEB][data-level=warn]')).to_have_count(1)
    page.unroute("**/api/home")
    page.locator("#refresh").click()
    expect(lines).to_contain_text("面板连接恢复")
    expect(page.locator("#wan-state")).to_contain_text("已连接")
    page.get_by_role("button", name="净览沙盘").click()
    expect(page.locator("#event-card")).to_be_hidden()
    page.locator("#clean-exit").click()
    expect(page.locator("#event-card")).to_be_visible()
    page.locator("#monitor-close").click()
    expect(page.locator("#monitor-toggle")).to_be_focused()
    page.reload()
    expect(page.locator("#monitor-toggle")).to_be_visible()
    page.locator("#monitor-toggle").click()
    expect(page.locator("#log-scroll")).to_be_visible()
    expect(page.locator(".app-version")).to_contain_text(VERSION)
    page.set_viewport_size({"width": 1160, "height": 650})
    page.locator("#monitor-close").click()
    page.locator("#monitor-toggle").click()
    for show_panel in (True, False):
        if not show_panel:
            page.locator('button[data-panel="room-panel"]').click()
        frame = page.locator("#model-frame").bounding_box()
        feed = page.locator("#event-card").bounding_box()
        assert feed["x"] + feed["width"] <= frame["x"]
        assert feed["y"] + feed["height"] <= frame["y"] + frame["height"]
        assert page.locator("#log-scroll").evaluate("e=>e.clientHeight > 50 && e.scrollWidth === e.clientWidth")
    assert not errors, errors
    page.close()


def phone(browser, origin, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, is_mobile=True, has_touch=True, reduced_motion="reduce")
    page.goto(origin)
    chip = page.get_by_role("button", name="打开运行监测")
    expect(chip).to_be_visible()
    page.locator("#tools-toggle").tap()
    theme = page.get_by_role("combobox", name="界面主题")
    tools = page.locator("#view-tools").bounding_box()
    assert 0 <= tools["x"] and tools["x"] + tools["width"] <= width
    theme.select_option("cyber")
    expect(page.locator("body")).to_have_attribute("data-theme", "cyber")
    page.locator("#tools-toggle").tap()
    expect(page.locator("#monitoring")).to_be_hidden()
    chip.tap()
    expect(page.locator("#monitor-source")).to_have_text("演示数据")
    box = page.locator("#monitoring").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height
    page.locator("#log-follow").tap()
    expect(page.locator("#log-follow")).to_have_text("继续滚动")
    page.keyboard.press("Escape")
    expect(chip).to_be_focused()
    expect(page.locator("#monitoring")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.close()


def live(browser, root):
    fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHA)
    fake.entities = {"sensor.wifi": {"entity_id":"sensor.wifi", "state":"0", "attributes":{}}}
    fake.calls = []
    with serve(fake) as fixture:
        adapter = Assistant(fixture, "fixture", {}, {"wifi":"sensor.wifi"})
        with serve(make_server(0, adapter, outdoor=Outdoor(root, disconnected))) as origin:
            page = browser.new_page(viewport={"width":1280, "height":800}, reduced_motion="reduce")
            page.goto(origin)
            expect(page.locator("#monitor-source")).to_have_text("实户 · HA")
            expect(page.locator("#wan-state")).to_contain_text("未绑定")
            expect(page.locator("#net-down")).to_have_text("—")
            expect(page.locator("#clients-wifi")).to_have_text("0")
            expect(page.locator("#clients-total")).to_have_text("—")
            expect(page.locator("#wan-down-line")).to_have_attribute("d", "")
            expect(page.locator("#nas-meters")).to_have_text("存储卷未绑定")
            page.locator("#log-filter").select_option("CTRL")
            expect(page.locator("#log-lines")).to_contain_text("尚无设备动作")
            assert not fake.calls
            page.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", args=["--no-proxy-server","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
        try:
            with serve(make_server(0, Demo(Path(tmp)/"state.db"), outdoor=Outdoor(tmp, disconnected))) as url:
                desktop(browser, url)
                phone(browser, url, 390, 844)
                phone(browser, url, 320, 568)
            live(browser, tmp)
        finally:
            browser.close()
    print("PASS live waves, client totals, storage, HTTP timing, terminal follow/pause/filter, reconnect, clean view and touch drawer")
