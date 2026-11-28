"""Bake the committed apartment textures using the vendored Three.js and Playwright."""

import argparse
import base64
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
ORIGIN = "http://bake.invalid"
HTML = '<script type="importmap">{"imports":{"three":"/vendor/three/three.module.min.js"}}</script>'


def asset(route):
    path = urlsplit(route.request.url).path
    if path == "/":
        return route.fulfill(content_type="text/html", body=HTML)
    if path == "/bake-surfaces.js":
        file = Path(__file__).with_name("bake-surfaces.js")
    else:
        file = (WEB / path.lstrip("/")).resolve()
        if not file.is_relative_to(WEB) or file.suffix != ".js" or not file.is_file():
            return route.fulfill(status=404)
    route.fulfill(content_type="text/javascript", body=file.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", help="Use an installed Chromium browser, e.g. msedge")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True,
                                     args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page()
        page.route(ORIGIN + "/**", asset)
        page.goto(ORIGIN)
        maps = page.evaluate("async () => (await import('/bake-surfaces.js')).bakeSurfaces()")
        browser.close()
    target = WEB / "assets"
    target.mkdir(exist_ok=True)
    for name, url in maps.items():
        data = base64.b64decode(url.split(",", 1)[1], validate=True)
        if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            raise ValueError(f"Browser could not encode {name}")
        temp = (target / name).with_suffix(".tmp")
        temp.write_bytes(data)
        temp.replace(target / name)
        print(f"{name}  {len(data):,} bytes")


if __name__ == "__main__":
    main()
