"""Exercise full-screen composition, floating controls and both finishes in Edge."""

from base64 import b64encode
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from home import Demo
from outdoor import Outdoor
from server import VERSION, make_server
from test_household import serve
from test_outdoor import disconnected


def frame(page):
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    box = page.locator("#model-frame").bounding_box()
    return page.screenshot(clip={"x": box["x"] + box["width"] * .12, "y": box["y"] + box["height"] * .12,
                                 "width": box["width"] * .76, "height": box["height"] * .76})


def changed_pixels(page, first, second):
    """Fraction of the central image that changed beyond minor rasterization noise."""
    if first == second:
        return 0
    return page.evaluate("""async images => {
      const [a, b] = await Promise.all(images.map(async text => {
        const bytes = Uint8Array.from(atob(text), ch => ch.charCodeAt(0));
        const image = await createImageBitmap(new Blob([bytes], {type: 'image/png'}));
        const ctx = new OffscreenCanvas(image.width, image.height).getContext('2d');
        ctx.drawImage(image, 0, 0);
        return ctx.getImageData(0, 0, image.width, image.height).data;
      }));
      if (a.length !== b.length) return 1;
      let count = 0;
      for (let i = 0; i < a.length; i += 4)
        if (Math.max(...[0,1,2].map(k => Math.abs(a[i+k] - b[i+k]))) > 4) count++;
      return count / (a.length / 4);
    }""", [b64encode(shot).decode("ascii") for shot in (first, second)])


def check(browser, origin):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    writes = []
    page.on("request", lambda req: writes.append(req.url) if req.method == "POST" else None)
    page.goto(origin)
    clay = page.get_by_role("button", name="白模", exact=True)
    studio = page.get_by_role("button", name="精装", exact=True)
    expect(clay).to_be_enabled()
    expect(clay).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="房间导航").click()
    page.get_by_role("button", name="进入书房").click()
    page.locator("#height-button").click()
    page.locator("#zoom-in").click()
    page.locator("#labels-button").click()
    labels = page.locator(".map-label")
    positions = "nodes => nodes.map(n => [n.style.left, n.style.top, n.hidden])"
    before = frame(page)
    anchors = labels.evaluate_all(positions)
    canvas = page.locator("canvas").element_handle()
    studio.focus()
    page.keyboard.press("Space")
    after = frame(page)
    assert changed_pixels(page, before, after) > .03
    assert canvas.evaluate("c => c === document.querySelector('canvas')")
    assert labels.evaluate_all(positions) == anchors
    expect(page.locator("#height-button")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#room-name")).to_have_text("书房")
    expect(studio).to_have_attribute("aria-pressed", "true")
    clay.click()
    assert changed_pixels(page, before, frame(page)) < .002
    studio.click()
    page.get_by_role("button", name="实户图", exact=True).click()
    expect(page.locator("#finish-selector")).to_be_hidden()
    page.get_by_role("button", name="俯视", exact=True).click()
    expect(studio).to_have_attribute("aria-pressed", "true")
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    page.locator("#tools-toggle").click()
    expect(studio).to_be_enabled()
    expect(studio).to_have_attribute("aria-pressed", "true")
    expect(clay).to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(origin)
    page.locator("#tools-toggle").click()
    expect(studio).to_have_attribute("aria-pressed", "true")
    page.goto(origin + "/?style=clay")
    page.locator("#tools-toggle").click()
    expect(clay).to_be_enabled()
    expect(clay).to_have_attribute("aria-pressed", "true")
    studio.click()
    assert "style=studio" in page.url
    assert not writes, writes
    page.close()

    private = browser.new_page()
    private.add_init_script("Object.defineProperty(window, 'localStorage', {get() { throw new Error('blocked') }})")
    private.goto(origin + "/?style=studio")
    expect(private.locator('[data-finish="studio"]')).to_have_attribute("aria-pressed", "true")
    private.get_by_role("button", name="白模", exact=True).click()
    expect(private.locator('[data-finish="clay"]')).to_have_attribute("aria-pressed", "true")
    private.get_by_role("button", name="夜景", exact=True).click()
    expect(private.locator("#night-toggle")).to_have_attribute("aria-pressed", "true")
    assert "time=night" in private.url
    private.close()


def check_workspace(browser, origin):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(origin)
    view = page.get_by_role("button", name="立体", exact=True)
    view.focus()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("button", name="爆炸视图")).to_be_focused()
    page.keyboard.press("Home")
    expect(view).to_be_focused()
    expect(page.locator("[data-finish=clay]")).to_be_enabled()
    canvas = page.locator("canvas").element_handle()
    assert canvas.bounding_box() == {"x": 0, "y": 0, "width": 1440, "height": 900}
    expect(page.locator("#room-panel")).to_be_visible()
    page.get_by_role("button", name="收起房间控制").click()
    expect(page.locator("#panel-host")).to_be_hidden()

    # Orbit through the empty overlay, open and close a card, and compare the restored framing.
    page.get_by_role("button", name="放大", exact=True).click()
    untouched = frame(page)
    page.mouse.move(650, 355)
    page.mouse.down()
    page.mouse.move(740, 390, steps=8)
    page.mouse.up()
    rotated = frame(page)
    assert changed_pixels(page, untouched, rotated) > .03
    page.get_by_role("button", name="设备清单", exact=True).click()
    panel = page.locator("#inventory").bounding_box()
    assert 0 < panel["x"] < 1440 - panel["width"] and 0 < panel["y"] < 900 - panel["height"]
    expect(page.locator("#inventory-rows tr")).to_have_count(16)
    page.keyboard.press("Escape")
    assert changed_pixels(page, rotated, frame(page)) < .002
    assert canvas.evaluate("c => c === document.querySelector('canvas')")

    page.get_by_role("button", name="设备清单", exact=True).click()
    page.get_by_role("searchbox", name="查找设备").fill("窗帘")
    page.locator("#filter-room").select_option("living")
    expect(page.locator("#inventory-rows tr")).to_have_count(1)
    page.get_by_role("button", name="定位客厅窗帘").click()
    expect(page.locator('[data-slot="living_curtain"]')).to_be_focused()
    light = page.get_by_role("switch", name="客厅主灯开关")
    initial = light.get_attribute("aria-checked")
    light.click()
    expect(light).to_have_attribute("aria-checked", "false" if initial == "true" else "true")
    page.get_by_role("button", name="快捷场景", exact=True).click()
    page.get_by_role("button", name="查看观影场景").click()
    page.get_by_role("button", name="执行场景").click()
    expect(page.locator(".receipt.confirmed")).to_have_count(2)
    page.keyboard.press("Escape")
    expect(page.locator("#scenes")).to_be_visible()
    page.get_by_role("button", name="净览沙盘").click()
    expect(page.locator(".dock")).to_be_hidden()
    expect(page.locator("#labels")).to_be_hidden()
    expect(page.locator(".app-version")).to_have_text("v" + VERSION)
    page.keyboard.press("Escape")
    expect(page.locator("#scenes")).to_be_visible()
    expect(page.locator("#clean-enter")).to_be_focused()

    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    expect(page.locator("[data-finish=clay]")).to_be_enabled()
    expect(page.locator("#panel-host")).to_be_hidden()
    page.get_by_role("button", name="选择客厅").click()
    expect(page.locator("#room-panel")).to_be_visible()
    for width, height in [(390, 844), (320, 568), (568, 320), (621, 375), (740, 360), (820, 1180)]:
        page.set_viewport_size({"width": width, "height": height})
        box = page.locator("#model-frame").bounding_box()
        panel = page.locator("#panel-host").bounding_box()
        assert box["width"] > 180 and box["height"] > 90, (width, height, box)
        assert panel["x"] >= 0 and panel["x"] + panel["width"] <= width, panel
        assert panel["y"] > 0 and panel["y"] + panel["height"] < height, panel
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth && document.documentElement.scrollHeight === innerHeight")
        buttons = [page.locator(s).bounding_box() for s in (".brand", ".modes", ".dock", "#tools-toggle")]
        top = page.locator(".hud-top").bounding_box()
        assert all(top["y"] <= b["y"] < b["y"] + b["height"] <= box["y"] for b in buttons)
        assert 0 <= buttons[0]["x"] and buttons[-1]["x"] + buttons[-1]["width"] <= width
        for a, b in zip(buttons, buttons[1:]):
            assert a["x"] + a["width"] <= b["x"], (width,a,b)
        expect(page.locator("#view-tools")).to_be_hidden()
        version = page.locator(".app-version").bounding_box()
        assert version["x"] < 35 and version["y"] > height - 35
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name="沙盘工具", exact=True).click()
    page.get_by_role("button", name="净览沙盘").click()
    page.get_by_role("button", name="退出净览").click()
    expect(page.locator("#room-panel")).to_be_visible()
    expect(page.locator("#tools-toggle")).to_be_focused()
    page.get_by_role("button", name="俯视", exact=True).click()
    point = page.locator(".map-label").filter(has_text="书房").evaluate(
        "el => [parseFloat(el.style.left), parseFloat(el.style.top)]")
    assert page.evaluate("([x, y]) => document.elementFromPoint(x, y).tagName === 'CANVAS'", point)
    page.mouse.click(*point)
    expect(page.locator("#room-name")).to_have_text("书房")
    assert not errors, errors
    page.close()


def check_fallback(browser, origin):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.add_init_script("""{
      const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function(type, ...args) {
        return type.includes('webgl') ? null : get.call(this, type, ...args);
      };
    }""")
    page.goto(origin + "/?view=exploded")
    expect(page.locator('[data-view="plan"]')).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("button", name="爆炸视图")).to_be_disabled()
    expect(page.locator("#spread-control")).to_be_hidden()
    expect(page.locator("#gesture-text")).to_contain_text("三维不可用")
    expect(page.locator("#night-toggle")).to_be_hidden()
    page.locator('[data-sheet="home"] [data-room="study"]').click()
    expect(page.locator("#room-name")).to_have_text("书房")
    page.get_by_role("button", name="收起房间控制").click()
    page.get_by_role("button", name="原图", exact=True).click()
    page.locator('[data-sheet="source"] [data-room="master"]').click()
    expect(page.locator("#room-name")).to_have_text("主卧")
    page.close()


def room_luminance(page, name):
    # Sample just below the room label in the overhead view, inside the real WebGL scene.
    x, y = page.locator(".map-label").filter(has_text=name).evaluate(
        "el => [parseFloat(el.style.left), parseFloat(el.style.top)]")
    image = page.screenshot(clip={"x": x + 8, "y": y + 12, "width": 26, "height": 26})
    return page.evaluate("""async encoded => {
      const data = Uint8Array.from(atob(encoded), ch => ch.charCodeAt(0));
      const image = await createImageBitmap(new Blob([data], {type:'image/png'}));
      const ctx = new OffscreenCanvas(image.width, image.height).getContext('2d');
      ctx.drawImage(image, 0, 0);
      const pixels = ctx.getImageData(0, 0, image.width, image.height).data;
      let sum = 0;
      for (let i = 0; i < pixels.length; i += 4)
        sum += .2126 * pixels[i] + .7152 * pixels[i+1] + .0722 * pixels[i+2];
      return sum * 4 / pixels.length;
    }""", b64encode(image).decode("ascii"))


def check_night(browser, origin):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    errors, writes = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("request", lambda req: writes.append(req.url) if req.method == "POST" else None)
    page.goto(origin + "/?style=studio&time=night&weather=rain")
    night = page.get_by_role("button", name="夜景", exact=True)
    expect(night).to_be_enabled()
    expect(night).to_have_attribute("aria-pressed", "true")
    assert page.locator(".rain-air").evaluate("e => getComputedStyle(e, '::before').animationName") == "none"
    canvas = page.locator("canvas").element_handle()
    labels = page.locator(".map-label")
    positions = "ns => ns.map(n => [n.style.left,n.style.top])"
    whole = frame(page)
    page.get_by_role("button", name="房间特写").click()
    close = frame(page)
    assert changed_pixels(page, whole, close) > .05
    anchors = labels.evaluate_all(positions)
    for style in ["clay", "studio"]:
        page.locator("[data-finish=" + style + "]").click()
        dark = frame(page)
        night.focus()
        page.keyboard.press("Space")
        assert changed_pixels(page, dark, frame(page)) > .2
        night.click()
        assert changed_pixels(page, dark, frame(page)) < .002
        assert labels.evaluate_all(positions) == anchors
    assert canvas.evaluate("c => c === document.querySelector('canvas')") and not writes
    page.goto(origin)
    expect(night).to_have_attribute("aria-pressed", "true")
    page.goto(origin + "/?time=day")
    expect(night).to_be_enabled()
    expect(night).to_have_attribute("aria-pressed", "false")
    night.click()
    page.locator('[data-view="plan"]').click()
    expect(night).to_be_hidden()
    expect(page.locator(".rain-air")).to_be_hidden()
    page.locator('[data-view="top"]').click()
    expect(night).to_have_attribute("aria-pressed", "true")
    level = page.locator("#level-living_light")
    switch = page.get_by_role("switch", name="客厅主灯开关")
    expect(switch).to_have_attribute("aria-checked", "true")
    level.press("End")
    expect(level).to_have_value("100")
    expect(level).to_be_enabled()
    bright = room_luminance(page, "客厅")
    unlit = room_luminance(page, "主卧")
    with page.expect_response(lambda r: r.url.endswith("/api/command") and r.request.method == "POST"):
        level.evaluate("""el => { el.value = '20'; el.dispatchEvent(new Event('change', {bubbles:true})); }""")
    expect(level).to_be_enabled()
    dim = room_luminance(page, "客厅")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    off = room_luminance(page, "客厅")
    assert bright > dim + 12 and dim > off + 4, (bright, dim, off)
    assert abs(room_luminance(page, "主卧") - unlit) < 2
    assert not errors, errors
    print("Night lighting / living room luminance, 100%, 20%, off:", *(round(v, 1) for v in [bright, dim, off]))
    page.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, serve(make_server(0, Demo(Path(tmp) / "demo.db"), outdoor=Outdoor(tmp, disconnected))) as origin:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", args=["--no-proxy-server", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                check(browser, origin)
                check_night(browser, origin)
                check_workspace(browser, origin)
                check_fallback(browser, origin)
            finally:
                browser.close()
    print("PASS night lighting, room close-up, immersive viewport, floating controls, fallback, dual finishes and mobile layouts")
