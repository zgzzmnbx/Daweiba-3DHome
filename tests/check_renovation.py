"""Exercise the same saved layout through the 2D and 3D renovation views."""
import json
import re
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_exploded import painted
from home import Demo
from outdoor import Outdoor
from server import make_server
from test_household import serve
from test_outdoor import disconnected


def set_number(page, field, value):
    control = page.locator("#ren-" + field)
    control.fill(str(value))
    control.press("Enter")
    assert float(control.input_value()) == value


def item_id(page):
    return page.locator("#ren-items").input_value()


def save_as(page, name):
    files = page.locator("#ren-files")
    if not files.evaluate("e=>e.open"):
        files.locator("summary").click()
    page.locator("#ren-preset-name").fill(name)
    page.locator("#ren-save").click()
    expect(page.locator("#ren-save-state")).to_have_text("已保存")
    files.locator("summary").click()
    return page.locator("#ren-presets").input_value()


def select_item(page, id):
    page.locator("#ren-items").select_option(id)


def desktop(browser, url, folder, screenshot=False):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    errors, writes = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: writes.append(r.url) if r.method == "POST" else None)
    page.goto(url + "/?style=studio&time=day&weather=clear")
    expect(page.locator("#night-toggle")).to_be_enabled(timeout=30000)
    page.locator("#ren-enter").click()
    expect(page.locator("#workspace")).to_have_attribute("data-renview", "three")
    expect(page.locator("#ren-plan")).to_be_hidden()
    expect(page.locator("#ren-tags [data-mark^='room-']")).to_have_count(9)
    initial = page.locator("#ren-items option").count()
    assert initial == 36
    sofa = item_id(page)
    assert sofa == "living-sofa-1"
    initial_size = [float(page.locator("#ren-num-" + k).input_value()) for k in "lwh"]
    assert 224 <= initial_size[0] <= 225 and 75 < initial_size[2] < 100, initial_size
    set_number(page, "num-l", 190)
    expect(page.locator("#ren-slide-l")).to_have_value("190")
    page.locator("#ren-slide-w").focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Tab")
    assert float(page.locator("#ren-num-w").input_value()) > initial_size[1]
    page.locator("#ren-copy").click()
    copied = item_id(page)
    assert copied != sofa
    expect(page.locator("#ren-items option")).to_have_count(initial + 1)
    page.locator("#ren-delete").click()
    expect(page.locator("#ren-items option")).to_have_count(initial)
    page.locator("#ren-undo").click()
    assert item_id(page) == copied
    page.locator("#ren-delete").click()
    page.locator("#ren-add").click()
    box_id = item_id(page)
    page.locator("#ren-name").fill("试摆矮柜")
    page.locator("#ren-name").press("Tab")
    page.locator("#ren-position summary").click()
    for field, value in (("num-l", 120), ("num-w", 52), ("num-h", 92), ("x", 765), ("z", 637)):
        set_number(page, field, value)
    page.locator("#ren-flat").click()
    rect = page.locator(f"#ren-plan [data-item-id='{box_id}'] .rp-foot")
    expect(rect).to_have_attribute("width", "1.2")
    expect(rect).to_have_attribute("height", "0.52")
    tgt = rect.bounding_box()
    x, y = tgt["x"] + tgt["width"]/2, tgt["y"] + tgt["height"]/2
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x-40,y+22,steps=7)
    page.mouse.up()
    assert float(page.locator("#ren-x").input_value()) < 720
    assert float(page.locator("#ren-z").input_value()) > 653
    page.locator("#ren-plan").focus()
    start_x = float(page.locator("#ren-x").input_value())
    page.keyboard.press("Shift+ArrowRight")
    assert round(float(page.locator("#ren-x").input_value()) - start_x, 1) == 10
    page.locator("#ren-turn").click()
    expect(rect.locator("..")).to_have_attribute("transform", re.compile(r"rotate\(90\)"))
    page.locator("#ren-size-tab").click()
    page.locator("#ren-search").fill("餐厅")
    page.locator("#ren-list button").filter(has_text="餐厅").first.click()
    expect(page.locator("#ren-measure-detail")).to_contain_text("估算墙高 270 cm")
    expect(page.locator("#ren-plan [data-dimension='room-edge']")).to_have_count(6)
    page.locator("#ren-edit-tab").click()
    select_item(page, box_id)
    page.locator("#ren-three").click()
    label = page.locator(f"#ren-tags [data-mark='item-{box_id}']")
    expect(label).to_contain_text("120 × 52 × 92 cm")
    for name, text in (("length","长 120 cm"), ("width","宽 52 cm"), ("height","高 92 cm")):
        expect(page.locator(f".ren-3d-dimensions [data-dimension='{name}']")).to_have_text(text)
    # Drag the actual box in 3D, at its exposed upper volume below the projected label.
    painted(page)
    tag = label.bounding_box()
    x, y = tag["x"] + tag["width"]/2, tag["y"]+tag["height"]+13
    assert page.evaluate("([x,y])=>document.elementFromPoint(x,y)?.tagName",[x,y]) == "CANVAS"
    start_x = float(page.locator("#ren-x").input_value())
    page.mouse.move(x,y); page.mouse.down(); page.mouse.move(x-23,y+10,steps=6); page.mouse.up()
    assert item_id(page) == box_id
    assert abs(float(page.locator("#ren-x").input_value()) - start_x) > 2
    preset_a = save_as(page, "客厅矮柜布局")
    a = {k:page.locator("#ren-"+k).input_value() for k in ("x","z","num-l","num-w","num-h")}
    select_item(page, sofa)
    page.locator("#ren-delete").click()
    preset_b = save_as(page, "客厅留空")
    assert preset_a != preset_b
    expect(page.locator(f"#ren-items option[value='{sofa}']")).to_have_count(0)
    page.locator("#ren-presets").select_option(preset_a)
    expect(page.locator(f"#ren-items option[value='{sofa}']")).to_have_count(1)
    expect(page.locator("#ren-num-l")).to_have_value("190")
    select_item(page, box_id)
    for key, value in a.items():
        expect(page.locator("#ren-"+key)).to_have_value(value)
    if screenshot:
        expect(page.locator("#toast")).to_be_empty(timeout=5000)
        painted(page)
        page.screenshot(path=folder/"renovation-desktop.png")
        page.locator("#ren-flat").click()
        expect(page.locator("#ren-plan [data-dimension='width']")).to_have_text("宽 52 cm")
        expect(page.locator("#ren-elevation [data-dimension='height']")).to_have_text("高 92 cm")
        painted(page)
        page.screenshot(path=folder/"renovation-plan.png")
    page.locator("#ren-files summary").click()
    with page.expect_download() as event:
        page.locator("#ren-export").click()
    download=event.value
    exported=folder/"preset.json"
    download.save_as(exported)
    payload=json.loads(exported.read_text(encoding="utf-8"))
    assert len(payload["items"])==initial+1
    page.locator("#ren-exit").click()
    expect(page.locator("#ren-enter")).to_be_focused()
    expect(page.locator("#room-panel")).to_be_visible()
    page.reload()
    page.locator("#ren-enter").click()
    expect(page.locator("#ren-presets")).to_have_value(preset_a)
    assert item_id(page)==box_id
    separate=browser.new_page(reduced_motion="reduce")
    separate.goto(url+"/?mode=renovation")
    expect(separate.locator("#ren-presets option")).to_have_count(1)
    separate.locator("#ren-file").set_input_files(exported)
    expect(separate.locator("#ren-save-state")).to_have_text("未保存")
    expect(separate.locator("#ren-items option")).to_have_count(initial+1)
    separate.close()
    assert not errors and not writes, (errors,writes)
    page.close()


def mobile(browser, url, folder):
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,reduced_motion="reduce")
    page.goto(url + "/?mode=renovation&style=studio")
    expect(page.locator("#renovation")).to_be_visible()
    expect(page.locator("#ren-three")).to_be_enabled(timeout=30000)
    page.locator("#ren-flat").tap()
    page.locator("#ren-add").tap()
    page.locator("#ren-collapse").tap()
    expect(page.locator("#ren-add")).to_be_hidden()
    rect=page.locator(f"#ren-plan [data-item-id='{item_id(page)}'] .rp-foot")
    box=rect.bounding_box()
    assert box and 0 < box["x"] < 390 and 70 < box["y"] < 730
    cdp=page.context.new_cdp_session(page)
    x,y=box["x"]+box["width"]/2,box["y"]+box["height"]/2
    initial=float(page.locator("#ren-x").input_value())
    def touch(kind,x,y):
        cdp.send("Input.dispatchTouchEvent", {"type":kind,"touchPoints":[] if kind=="touchEnd" else [{"x":x,"y":y}]})
    touch("touchStart",x,y)
    for step in range(1,6):
        touch("touchMove",x-step*8,y+step*2)
    touch("touchEnd",x-40,y+10)
    assert float(page.locator("#ren-x").input_value())<initial-50
    page.locator("#ren-collapse").tap()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    painted(page)
    page.screenshot(path=folder/"renovation-mobile.png")
    page.close()


def fallback(browser, url):
    page=browser.new_page(viewport={"width":360,"height":680},reduced_motion="reduce")
    page.add_init_script("""const native = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type, ...args) {
      return type.startsWith('webgl') ? null : native.call(this,type,...args);
    };""")
    page.goto(url+"/?mode=renovation")
    expect(page.locator("#ren-plan")).to_be_visible()
    expect(page.locator("#ren-three")).to_be_disabled()
    page.locator("#ren-size-tab").click()
    page.locator("#ren-search").fill("窗帘")
    page.locator("#ren-list button").filter(has_text="客厅窗帘").click()
    expect(page.locator("#ren-measure-detail")).to_contain_text("安装跨度")
    page.locator("#ren-edit-tab").click()
    page.locator("#ren-add").click()
    page.locator("#ren-position summary").click()
    set_number(page,"x",0)
    expect(page.locator("#ren-fit")).to_contain_text("超出户型轮廓")
    page.locator("#ren-exit").click()
    expect(page.locator('#source-plan')).to_be_visible()
    page.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder=Path(sys.argv[1]) if len(sys.argv)>1 else Path(tmp)
        folder.mkdir(parents=True,exist_ok=True)
        browser=pw.chromium.launch(channel="msedge",args=["--no-proxy-server","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
        try:
            with serve(make_server(0,Demo(Path(tmp)/"demo.db"),outdoor=Outdoor(tmp,disconnected))) as url:
                desktop(browser,url,folder,len(sys.argv)>1)
                mobile(browser,url,folder)
                fallback(browser,url)
        finally:
            browser.close()
    print("PASS renovation dimensions, 2D/3D dragging, touch, resize, copy, delete, undo, presets and file transfer")
