"""Verify the parked XPeng P7 (E29) 3D model, pin, panel calibration, and narrow toolbars in Edge."""

import math
from pathlib import Path
import re
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_turntable import pose
from home import Demo
from outdoor import Outdoor
from server import make_server
from test_household import serve
from test_outdoor import disconnected


def painted(page):
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")


def check_vehicle_flow(browser, origin):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    errors = []
    glb_statuses = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on(
        "response",
        lambda res: glb_statuses.append(res.status) if res.url.endswith("/assets/xpeng-p7-e29.glb") else None,
    )

    page.goto(origin)
    expect(page.locator("#finish-selector button[data-finish='clay']")).to_be_enabled(timeout=30000)
    assert glb_statuses and glb_statuses[0] == 200, glb_statuses

    pin = page.locator(".vehicle-pin")
    expect(pin).to_be_visible()
    expect(pin).to_contain_text("小鹏 P7")
    expect(pin).to_contain_text("82%")
    expect(pin).to_contain_text("672km")

    # Click floating vehicle pin -> opens vehicle panel without switching room.
    expect(page.locator("#room-name")).to_have_text("客厅")
    pin.click()
    expect(page.locator("#vehicle-panel")).to_be_visible()
    expect(page.locator("#vehicle-panel")).to_contain_text("82%")
    expect(page.locator("#vehicle-panel")).to_contain_text("672 km")
    expect(page.locator("#room-name")).to_have_text("客厅")

    # Close panel, then click directly on the 3D car body (projected from [11.30, 0.40, 4.85]).
    page.get_by_role("button", name="收起车况面板").click()
    expect(page.locator("#vehicle-panel")).to_be_hidden()
    painted(page)

    angle, scale, pitch, (px, py) = pose(page)
    lx, lz = page.evaluate("""async () => {
      const {rooms} = await import('/plan.js');
      return rooms.find(r => r.id === 'living').label;
    }""")
    dx, dz = 11.30 - lx, 4.85 - lz
    a = math.radians(angle)
    car_x = px + scale * (math.cos(a) * dx - math.sin(a) * dz)
    car_y = py + scale * (pitch * (math.sin(a) * dx + math.cos(a) * dz) + math.sqrt(1 - pitch**2) * (0.86 - 0.40))
    tag = page.evaluate("([x, y]) => document.elementFromPoint(x, y)?.tagName", [car_x, car_y])
    assert tag == "CANVAS", (tag, car_x, car_y)
    page.mouse.click(car_x, car_y)
    expect(page.locator("#vehicle-panel")).to_be_visible()
    expect(page.locator("#room-name")).to_have_text("客厅")

    # Test focus button ("特写") and appearance toggles.
    page.locator("#vehicle-focus").click()
    page.locator("#theme-select").select_option("cyber")
    page.locator("button[data-finish='studio']").click()
    page.locator("#night-toggle").click()
    expect(pin).to_be_visible()

    # Test weather preview + exploded view keep vehicle pin active, renovation hides it.
    page.locator("#outdoor-toggle").click()
    page.locator('button[data-sky="rain"]').click()
    page.locator('button[data-sky="snow"]').click()
    page.locator("#outdoor-close").click()
    page.get_by_role("button", name="爆炸视图").click()
    expect(pin).to_be_visible()
    page.get_by_role("button", name="立体", exact=True).click()

    page.locator("#ren-enter").click()
    expect(page.locator("#renovation")).to_be_visible()
    expect(pin).to_be_hidden()
    page.locator("#ren-exit").click()
    expect(pin).to_be_visible()

    # Submit manual calibration inside #vehicle-panel (also verify dock button toggle).
    expect(page.locator("#vehicle-panel")).to_be_visible()
    page.get_by_role("button", name="收起车况面板").click()
    expect(page.locator("#vehicle-panel")).to_be_hidden()
    page.get_by_role("button", name="小鹏 P7 车况", exact=True).click()
    expect(page.locator("#vehicle-panel")).to_be_visible()
    page.locator("#vehicle-calibrate-box > summary").click()
    page.locator("#veh-input-soc").fill("91")
    page.locator("#veh-input-range").fill("745")
    page.locator("#veh-input-charging").check()
    page.locator("#veh-input-power").fill("120")
    page.locator("#veh-input-note").fill("仪表对表测试")
    with page.expect_response(lambda r: r.url.endswith("/api/vehicle") and r.request.method == "POST"):
        page.locator("#veh-save-btn").click()

    expect(pin).to_contain_text("91%")
    expect(pin).to_contain_text("745km")
    expect(pin).to_have_class(re.compile(r"\bon\b"))

    page.locator("#vehicle-history-box > summary").click()
    expect(page.locator("#vehicle-history-box")).to_contain_text("+9%")
    expect(page.locator("#vehicle-history-box")).to_contain_text("+73 km")

    # Left monitor log records CAR event.
    expect(page.locator("#log-lines")).to_contain_text("CAR")
    expect(page.locator("#log-lines")).to_contain_text("91%")

    # Generate scoped push token.
    page.locator("#vehicle-api-box > summary").click()
    with page.expect_response(lambda r: r.url.endswith("/api/vehicle/token") and r.request.method == "POST"):
        page.locator("#veh-rotate-token").click()
    expect(page.locator(".vehicle-token-box code")).to_contain_text("jlw_veh_")

    # Verify narrow viewports (300 px and 320 px) keep top toolbar on one line with zero overflow.
    for width, height in [(300, 600), (320, 568), (390, 844)]:
        page.set_viewport_size({"width": width, "height": height})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        items = [page.locator(s).bounding_box() for s in (".brand", ".modes", ".dock", "#tools-toggle")]
        top = page.locator(".hud-top").bounding_box()
        assert all(top["y"] <= b["y"] and b["y"] + b["height"] <= top["y"] + top["height"] + 1 for b in items), (width, items)
        for a, b in zip(items, items[1:]):
            assert a["x"] + a["width"] <= b["x"] + 0.5, (width, a, b)

    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, serve(
        make_server(0, Demo(Path(tmp) / "demo.db"), outdoor=Outdoor(tmp, disconnected))
    ) as origin:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="msedge",
                args=["--no-proxy-server", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
            )
            try:
                check_vehicle_flow(browser, origin)
            finally:
                browser.close()
    print("PASS XPeng P7 3D vehicle, pin click, body pick, calibration, token generation, and narrow toolbar")
