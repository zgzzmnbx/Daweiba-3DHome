"""Exercise the two WebGL finishes in Edge on an isolated simulated household."""

from pathlib import Path
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from home import Demo
from server import make_server
from test_household import serve


def frame(page):
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    return page.locator("canvas").screenshot()


def check(browser, origin):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    writes = []
    page.on("request", lambda req: writes.append(req.url) if req.method == "POST" else None)
    page.goto(origin)
    clay = page.get_by_role("button", name="白模", exact=True)
    studio = page.get_by_role("button", name="精装", exact=True)
    expect(clay).to_be_enabled()
    expect(clay).to_have_attribute("aria-pressed", "true")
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
    assert before != after and canvas.evaluate("c => c === document.querySelector('canvas')")
    assert labels.evaluate_all(positions) == anchors
    expect(page.locator("#height-button")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#room-name")).to_have_text("书房")
    expect(studio).to_have_attribute("aria-pressed", "true")
    clay.click()
    assert frame(page) == before
    studio.click()
    page.get_by_role("button", name="实户图", exact=True).click()
    expect(page.locator("#finish-selector")).to_be_hidden()
    page.get_by_role("button", name="俯视", exact=True).click()
    expect(studio).to_have_attribute("aria-pressed", "true")
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    expect(studio).to_be_enabled()
    expect(studio).to_have_attribute("aria-pressed", "true")
    expect(clay).to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(origin)
    expect(studio).to_have_attribute("aria-pressed", "true")
    page.goto(origin + "/?style=clay")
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
    private.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, serve(make_server(0, Demo(Path(tmp) / "demo.db"))) as origin:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                check(browser, origin)
            finally:
                browser.close()
    print("PASS dual finishes, camera and room retention, keyboard, mobile, persistence and private storage")
