"""Verify the visible three-layer model and real mouse/touch camera gestures in Edge."""
import math
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from home import Demo
from outdoor import Outdoor
from server import make_server
from check_turntable import check_angle, pose
from test_household import serve
from test_outdoor import disconnected


def painted(page):
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")


def pan(page, x, y, dx, dy, target="CANVAS"):
    assert page.evaluate("([x,y]) => document.elementFromPoint(x,y).tagName", [x, y]) == target
    before = pose(page)
    page.mouse.move(x, y)
    page.mouse.down(button="right")
    page.mouse.move(x + dx, y + dy, steps=5)
    page.mouse.up(button="right")
    painted(page)
    after = pose(page)
    check_angle(before, after, 0)
    assert math.dist(after[3], [before[3][0] + dx, before[3][1] + dy]) < .1, (before, after)
    return after


def pan_in_frame(page, dx, dy):
    frame = page.locator("#model-frame").bounding_box()
    return pan(page, frame["x"] + frame["width"] * .10, frame["y"] + frame["height"] * .25, dx, dy)


def desktop(browser, origin):
    page = browser.new_page(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    errors, writes = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: writes.append(r.url) if r.method == "POST" else None)
    page.goto(origin + "/?style=studio&time=night&weather=snow")
    expect(page.locator("#night-toggle")).to_be_enabled(timeout=30000)
    page.get_by_role("button", name="放大", exact=True).click()
    painted(page)
    pan_in_frame(page, 72, 36)
    label = page.locator(".map-label.selected").bounding_box()
    home = pan(page, label["x"] + label["width"]/2, label["y"] + label["height"]/2, 14, 9, "BUTTON")
    expect(page.locator("#room-name")).to_have_text("客厅")
    page.get_by_role("button", name="爆炸视图").click()
    notes = page.locator(".layer-note")
    expect(page.locator(".layer-note:visible")).to_have_count(3)
    assert notes.all_text_contents() == ["墙体门窗", "家具陈设", "地坪底座"]
    def distance():
        return notes.last.bounding_box()["y"] - notes.first.bounding_box()["y"]
    maximum = distance()
    assert maximum > 210
    slider = page.get_by_role("slider", name="分层间距")
    slider.focus()
    page.keyboard.press("Home")
    expect(notes.first).to_be_hidden()
    for _ in range(5):
        page.keyboard.press("PageUp")
    painted(page)
    expect(slider).to_have_value("50")
    assert 0 < distance() < maximum * .8
    page.keyboard.press("End")
    painted(page)
    assert abs(distance() - maximum) < .1

    # Project the actual centre of the master bed from three live label positions.
    # The bed remains on its room's original X/Z coordinates when the furniture layer rises.
    angle, scale, pitch, (px, py) = pose(page)
    dx, dz = page.evaluate("""async () => {
      const {referencePlan,rooms,homeFrame}=await import('/plan.js');
      const [, ,x,z]=referencePlan.furniture.find(([r,k])=>r==='master' && k==='bed');
      const [lx,lz]=rooms.find(r=>r.id==='living').label;
      return [homeFrame.offsetX+homeFrame.scaleX*x-lx,z-lz];
    }""")
    a = math.radians(angle)
    bx = px + scale * (math.cos(a) * dx - math.sin(a) * dz)
    by = py + scale * (pitch * (math.sin(a) * dx + math.cos(a) * dz) + math.sqrt(1 - pitch**2) * (.86 - .47))
    assert page.evaluate("([x,y]) => document.elementFromPoint(x,y).tagName", [bx, by]) == "CANVAS"
    page.mouse.click(bx, by, button="right")
    expect(page.locator("#room-name")).to_have_text("客厅")
    page.mouse.click(bx, by)
    expect(page.locator("#room-name")).to_have_text("主卧")
    page.locator("#hotspots-button").click()
    painted(page)
    curtain = page.get_by_role("button", name="定位主卧窗帘", exact=True)
    lamp = page.get_by_role("button", name="定位主卧吸顶灯", exact=True)
    expect(curtain).to_be_visible()
    assert curtain.bounding_box()["y"] + 90 < lamp.bounding_box()["y"]
    curtain.click()
    assert page.locator("#room-devices [data-slot='master_curtain']").evaluate("e=>e===document.activeElement")

    pan_in_frame(page, -45, 16)
    page.locator('[data-turn="1"]').click()
    page.get_by_role("button", name="白模", exact=True).click()
    expect(page.locator("#workspace")).to_have_attribute("data-weather", "snow")
    page.get_by_role("button", name="立体", exact=True).click()
    painted(page)
    restored = pose(page)
    check_angle(home, restored, 0)
    assert math.dist(restored[3], home[3]) < .1
    expect(notes.first).to_be_hidden()
    expect(slider).to_be_hidden()
    page.get_by_role("button", name="俯视", exact=True).click()
    painted(page)
    pan_in_frame(page, -40, 29)
    for button in ("实户图", "原图"):
        page.get_by_role("button", name=button, exact=True).click()
        expect(page.locator("#source-plan")).to_be_visible()
        expect(slider).to_be_hidden()
    assert not errors and not writes, (errors, writes)
    page.close()


def animated(browser, origin):
    page = browser.new_page(viewport={"width": 960, "height": 650}, reduced_motion="no-preference")
    page.clock.install(time="2026-01-01T08:00:00Z")
    page.goto(origin)
    expect(page.locator("#night-toggle")).to_be_enabled(timeout=30000)
    page.clock.pause_at("2026-01-01T09:00:00Z")
    def advance(ms):
        page.clock.fast_forward(ms - 32)
        page.clock.run_for(32)
    def choose(view):
        page.locator('[data-view="' + view + '"]').click(force=True)
    def gap():
        labels = page.locator(".layer-note")
        return labels.last.bounding_box()["y"] - labels.first.bounding_box()["y"]
    advance(64)
    home = pose(page)
    choose("exploded")
    advance(320)
    partial = gap()
    advance(460)
    assert gap() > partial + 15
    initial = pose(page)
    advance(7500)
    page.clock.run_for(1500)
    turned = pose(page)
    delta = (turned[0] - initial[0] + 180) % 360 - 180
    assert 6.0 <= delta <= 12.0, (initial, turned, delta)
    for x, y in zip(initial[1:3], turned[1:3]):
        assert math.isclose(x, y, rel_tol=0.0001), (initial, turned)
    # Reverse the animation twice before it settles; the initial assembled camera survives.
    choose("iso")
    advance(280)
    choose("exploded")
    advance(230)
    choose("iso")
    advance(750)
    restored = pose(page)
    check_angle(home, restored, 0)
    assert math.dist(home[3], restored[3]) < .1
    expect(page.locator(".layer-note:visible")).to_have_count(0)
    page.close()


def touch(browser, origin):
    page = browser.new_page(viewport={"width": 320, "height": 568}, has_touch=True, is_mobile=True, reduced_motion="reduce")
    page.goto(origin + "/?view=exploded")
    expect(page.locator(".layer-note:visible")).to_have_count(3, timeout=30000)
    modes, dock = (page.locator(s).bounding_box() for s in (".modes", ".dock"))
    assert modes["x"] + modes["width"] < dock["x"]
    before = pose(page)
    client = page.context.new_cdp_session(page)
    def fingers(kind, dx=0, dy=0, widen=0):
        points = [{"x": x + dx + sign*widen, "y": 230 + dy, "id": i}
                  for i, (x, sign) in enumerate([(90, -1), (155, 1)], 1)]
        client.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [] if kind == "touchEnd" else points})
    fingers("touchStart")
    for step in range(1, 6):
        fingers("touchMove", step * 4, step * 2.4)
    painted(page)
    moved = pose(page)
    check_angle(before, moved, 0)
    assert math.dist(moved[3], [before[3][0] + 20, before[3][1] + 12]) < 1, (before, moved)
    fingers("touchMove", 20, 12, 8)
    fingers("touchEnd")
    painted(page)
    assert pose(page)[1] > moved[1] * 1.1
    expect(page.locator("#room-panel")).to_be_hidden()
    page.get_by_role("button", name="立体", exact=True).tap()
    expect(page.locator("#spread-control")).to_be_hidden()
    page.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, serve(make_server(0, Demo(Path(tmp)/"house.db"), outdoor=Outdoor(tmp, disconnected))) as origin:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", args=["--no-proxy-server", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                desktop(browser, origin)
                touch(browser, origin)
                animated(browser, origin)
            finally:
                browser.close()
    print("PASS exploded assembly, right-drag pan, spacing, room picking, device anchors, camera restoration and touch")
