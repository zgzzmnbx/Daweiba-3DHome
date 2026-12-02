"""Measure the running WebGL camera through the screen positions of three room labels."""

import math
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from home import Demo
from outdoor import Outdoor
from server import make_server
from test_household import serve
from test_outdoor import disconnected


def pose(page):
    rows = page.evaluate("""async () => {
      const {rooms} = await import('/plan.js');
      return ['living','master','study'].map(id => {
        const room = rooms.find(r => r.id === id);
        const el = document.querySelector('[aria-label="选择' + room.name + '"]');
        return [...room.label, parseFloat(el.style.left), parseFloat(el.style.top)];
      });
    }""")
    a, b, c = rows
    bx, bz = b[0] - a[0], b[1] - a[1]
    cx, cz = c[0] - a[0], c[1] - a[1]
    det = bx * cz - bz * cx

    def gradient(column):
        db, dc = b[column] - a[column], c[column] - a[column]
        return (db * cz - dc * bz) / det, (bx * dc - cx * db) / det

    ux, uz = gradient(2)
    scale = math.hypot(ux, uz)
    pitch = math.hypot(*gradient(3)) / scale
    return math.degrees(math.atan2(-uz, ux)), scale, pitch, a[2:]


def check_angle(before, after, degrees):
    error = (after[0] - before[0] - degrees + 180) % 360 - 180
    assert abs(error) < .03, (before[0], after[0], degrees)
    for x, y in zip(before[1:3], after[1:3]):
        assert math.isclose(x, y, rel_tol=.0001), (before, after)


def check(browser, origin):
    page = browser.new_page(viewport={"width": 1280, "height": 600}, reduced_motion="no-preference")
    errors, writes = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda r: writes.append(r.url) if r.method == "POST" else None)
    page.clock.install(time="2026-01-01T08:00:00Z")
    page.goto(origin)
    auto = page.get_by_role("button", name="自动巡转")
    expect(auto).to_be_visible(timeout=30000)
    expect(auto).to_have_attribute("aria-pressed", "true")
    page.clock.pause_at("2026-01-01T09:00:00Z")

    # Advance a real browser's timers and paint the resulting WebGL frames.
    def advance(ms):
        page.clock.fast_forward(ms - 32)
        page.clock.run_for(32)
        return pose(page)

    def stream(ms):
        page.clock.run_for(ms)
        return pose(page)

    def click(selector):
        page.locator(selector).click(force=True)

    page.mouse.move(4, 4)
    base = advance(64)
    check_angle(base, advance(7800), 0)
    advance(250)
    # Continuous smooth rotation: three consecutive 1s windows should advance steadily at ~6 deg/s with no dwell.
    s1 = stream(1000)
    s2 = stream(1000)
    s3 = stream(1000)
    for prev_pose, next_pose in ((base, s1), (s1, s2), (s2, s3)):
        delta = (next_pose[0] - prev_pose[0] + 180) % 360 - 180
        assert 4.5 <= delta <= 7.5, (prev_pose, next_pose, delta)
        for x, y in zip(prev_pose[1:3], next_pose[1:3]):
            assert math.isclose(x, y, rel_tol=0.0001), (prev_pose, next_pose)

    # Moving the mouse stops continuous rotation immediately with zero extra-frame drift and resets idle delay.
    page.mouse.move(5, 4)
    check_angle(s3, advance(7200), 0)
    advance(850)
    resumed = stream(1000)
    delta_resumed = (resumed[0] - s3[0] + 180) % 360 - 180
    assert 4.5 <= delta_resumed <= 7.5, (s3, resumed, delta_resumed)

    # Holding the mouse and working in a modal suspend the full idle interval.
    page.mouse.down()
    held = pose(page)
    check_angle(held, stream(1000), 0)
    check_angle(held, advance(15000), 0)
    page.mouse.up()
    click("#connection")
    check_angle(held, advance(15000), 0)
    page.keyboard.press("Escape")
    check_angle(held, advance(7700), 0)

    # A manual orbit sets a new starting bearing. Test paired presses across ±π,
    # a full eight-stop revolution, and a room-centred orbit after zooming in.
    click("#auto-turn")
    expect(auto).to_have_attribute("aria-pressed", "false")
    page.mouse.move(345, 230)
    page.mouse.down()
    page.mouse.move(419, 258, steps=5)
    page.mouse.up()
    click("#zoom-in")
    click("#focus-room")
    base = advance(650)
    right, left = '[data-turn="1"]', '[data-turn="-1"]'
    click(right)
    advance(160)
    click(right)
    after = advance(600)
    check_angle(base, after, 90)
    assert math.dist(base[3], after[3]) < .02, (base, after)
    for index in range(6):
        click(right)
        check_angle(base, advance(600), 45 * (3 + index))
    page.locator(left).focus()
    page.keyboard.press("Space")
    check_angle(base, advance(600), -45)
    check_angle(base, advance(16000), -45)
    page.reload()
    expect(auto).to_be_visible(timeout=30000)
    expect(auto).to_have_attribute("aria-pressed", "false")
    before_toggle = advance(64)
    click("#auto-turn")
    expect(auto).to_have_attribute("aria-pressed", "true")
    after_toggle = stream(1000)
    delta_toggle = (after_toggle[0] - before_toggle[0] + 180) % 360 - 180
    assert 4.5 <= delta_toggle <= 7.5, (before_toggle, after_toggle, delta_toggle)
    click('[data-view="top"]')
    expect(auto).to_be_hidden()
    top = advance(64)
    check_angle(top, advance(16000), 0)
    for mode in ["plan", "source"]:
        click('[data-view="' + mode + '"]')
        expect(page.locator("#turntable-controls")).to_be_hidden()
    click('[data-view="iso"]')
    click('[data-panel="inventory"]')
    page.locator("#filter-query").focus()
    editing = advance(64)
    check_angle(editing, advance(16000), 0)

    assert not errors and not writes, (errors, writes)
    page.close()


def check_mobile(browser, origin):
    page = browser.new_page(viewport={"width": 320, "height": 568}, is_mobile=True,
                            has_touch=True, reduced_motion="reduce")
    page.goto(origin + "/?style=studio&time=night")
    page.get_by_role("button", name="沙盘工具", exact=True).tap()
    auto = page.get_by_role("button", name="自动巡转")
    expect(auto).to_be_visible(timeout=30000)
    expect(auto).to_have_attribute("aria-pressed", "false")
    box = page.locator("#view-tools").bounding_box()
    assert 0 <= box["x"] < box["x"] + box["width"] <= 320
    before = pose(page)
    page.get_by_role("button", name="向左旋转45度").tap()
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    check_angle(before, pose(page), -45)
    page.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, serve(make_server(0, Demo(Path(tmp) / "camera.db"), outdoor=Outdoor(tmp, disconnected))) as origin:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", args=[
                "--no-proxy-server", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
            ])
            try:
                check(browser, origin)
                check_mobile(browser, origin)
            finally:
                browser.close()
    print("PASS idle steps, dwell, input takeover, eight angles, close-up, touch and reduced motion")
