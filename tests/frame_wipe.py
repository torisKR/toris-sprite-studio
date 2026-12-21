"""Offline Chromium UI/pixel acceptance for the frame wipe.
python tests/frame_wipe.py [--binary /path/to/chromium] [--html CLI-export.html]
"""
import argparse
import json
import struct
import tempfile
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PNG = b"\x89PNG\r\n\x1a\n"
RED, GREEN, BLUE, GOLD = [(230, 12, 32, 255), (5, 190, 42, 255),
                           (3, 31, 240, 255), (219, 164, 5, 255)]
CLEAR = (0, 0, 0, 0)


def png(w, h, pixel):
    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data))
    data = b"".join(b"\0" + bytes(c for x in range(w) for c in pixel(x, y)) for y in range(h))
    return PNG + chunk(b"IHDR", struct.pack(">2I5B", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(data)) + chunk(b"IEND", b"")


def load(page, side, name, image, cols, rows=1):
    page.get_by_role("button", name=f"Import or configure {side} sheet").click()
    page.locator("#png").set_input_files({"name": name, "mimeType": "image/png", "buffer": image})
    page.locator("#mode").select_option("grid")
    page.locator("#cols").fill(str(cols))
    page.locator("#rows").fill(str(rows))
    page.locator("#apply").click()
    expect(page.locator("#importer")).not_to_be_visible()


def manifest(page, side, name, image, rects):
    page.get_by_role("button", name=f"Import or configure {side} sheet").click()
    page.locator("#png").set_input_files({"name": name, "mimeType": "image/png", "buffer": image})
    page.locator("#mode").select_option("manifest")
    data = {"game_input": name, "frame_layout": {"rows": {"asymmetric": rects}}}
    page.locator("#json").set_input_files({"name": "rects.json", "mimeType": "application/json", "buffer": json.dumps(data).encode()})
    page.locator("#apply").click()
    expect(page.locator("#importer")).not_to_be_visible()


def raw(page):
    return page.locator("#wipe-canvas").evaluate("""c=>({size:[c.width,c.height],rows:Array.from(c.getContext('2d').getImageData(0,0,c.width,c.height).data)})""")


def expected(rows):
    return [c for row in rows for px in row for c in px]


def export_plan(page, temp):
    with page.expect_download() as dl:
        page.locator("#export").click()
    path = temp / "plan.json"
    dl.value.save_as(path)
    return json.loads(path.read_text())


def run(args):
    target = args.html.resolve().as_uri()
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as temp:
        browser = pw.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1024, "height": 720})
        errors, requests = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url))
        page.goto(target)
        op = page.get_by_role("button", name="Frame wipe…")
        expect(op).to_be_visible(timeout=2500)
        expect(op).to_be_enabled()
        slider = page.get_by_role("slider", name="Divider position")
        close = page.get_by_role("button", name="Close wipe")
        # Pause is immediate and sticks after Escape or button close; no navigation or write on inspection.
        page.locator("#play").click()
        expect(page.locator("#play")).to_have_attribute("aria-pressed", "true")
        op.click()
        expect(page.locator("#play")).to_have_attribute("aria-pressed", "false")
        at = page.locator("#counter").inner_text()
        expect(slider).to_be_focused()
        slider.press("Home"); expect(slider).to_have_attribute("aria-valuetext", "Only revision B")
        slider.press("End"); expect(slider).to_have_attribute("aria-valuetext", "Only reference A")
        expect(page.locator("#counter")).to_have_text(at)
        page.keyboard.press("Escape"); expect(op).to_be_focused()
        expect(page.locator("#play")).to_have_attribute("aria-pressed", "false")
        # Missing one or both sides is explicit, never a held-last-frame substitution.
        for f, msg in [(7, "No source frame in A."), (9, "No source frame in A and B.")]:
            page.get_by_role("button", name=f"Revision frame {f}" + (", missing source" if f == 9 else ""), exact=True).click()
            op.click(); expect(page.locator("#wipe-reason")).to_contain_text(msg)
            expect(page.locator("#wipe-canvas")).not_to_be_visible()
            expect(slider).not_to_be_visible(); expect(close).to_be_focused()
            close.click(); expect(op).to_be_focused()
        print("PASS playback pause, focus, Escape, range endpoints and missing-source states")
        # Individual atlases have asymmetric frame offsets; impossible to pass by using the whole sheet,
        # swapping tracks, stretching a slice, or painting transparent B directly on top of A.
        rects_a = [dict(x=0,y=0,w=5,h=3), dict(x=3,y=4,w=5,h=3)]
        rects_b = [dict(x=0,y=0,w=5,h=3), dict(x=1,y=2,w=5,h=3)]
        def a(x,y): return (RED, GOLD, CLEAR)[(x+y)%3]
        def b(x,y): return (CLEAR, BLUE, GREEN)[(x+2*y)%3]
        manifest(page, "reference", "baseline.png", png(9, 8, lambda x,y: a(x-3,y-4) if 3<=x<8 and 4<=y<7 else GREEN), rects_a)
        manifest(page, "revision", "candidate.png", png(8, 6, lambda x,y: b(x-1,y-2) if 1<=x<6 and 2<=y<5 else RED), rects_b)
        page.get_by_role("button",name="Revision frame 2",exact=True).click()
        before = export_plan(page, Path(temp)); shelf = page.locator("#shelf-asset").inner_text()
        op.click(); expect(page.locator("#wipe-context")).to_contain_text("Frame 2")
        expect(page.locator("#wipe-context")).to_contain_text("baseline.png / asymmetric")
        expect(page.locator("#wipe-context")).to_contain_text("candidate.png / asymmetric")
        slider.press("Home")
        for cut in range(6):
            if cut: slider.press("ArrowRight")
            assert slider.input_value() == str(cut)
            data = raw(page)
            assert data["size"] == [5,3]
            assert data["rows"] == expected([[a(x,y) if x<cut else b(x,y) for x in range(5)] for y in range(3)]), cut
            expect(page.locator("#counter")).to_have_text("2 / 12")
        # A real pointer drag starts off-center and continues beyond the right edge after pointer capture.
        img = page.locator("#wipe-image"); box = img.bounding_box()
        x,y = box["x"],box["y"]+box["height"]*0.5
        page.mouse.move(x+0.2*box["width"],y); page.mouse.down()
        assert slider.input_value() == "1"
        page.mouse.move(x+box["width"]+15,y,steps=5); page.mouse.up()
        assert slider.input_value() == "5"
        if args.screens:
            slider.press("ArrowLeft"); slider.press("ArrowLeft")
            page.locator("#wipe").screenshot(path=args.screens/"wipe-fixture.png")
        close.click()
        assert before == export_plan(page, Path(temp)) and shelf == page.locator("#shelf-asset").inner_text()
        print("PASS exact RGBA for all 6 dividers in 5×3 offset frame, alpha, pointer capture, export/shelf unchanged")
        # Invalid comparison after a valid one must hide all previous imagery.
        load(page, "revision", "odd.png", png(7, 2, lambda x,y: BLUE), 1)
        op.click(); expect(page.locator("#wipe-reason")).to_contain_text("A 5×3 px; B 7×2 px")
        expect(slider).not_to_be_visible(); expect(img).not_to_be_visible(); close.click()
        page.get_by_role("button",name="Reference frame 2",exact=True).click()
        op.click(); expect(page.locator("#wipe-reason")).to_contain_text("No source frame in B.")
        close.click()
        # Very wide large sources still have bounded bitmaps; edges and metadata stay truthful.
        for side,color in [("reference",RED),("revision",BLUE)]:
            load(page,side,"wide-"+side+".png",png(1200,3,lambda x,y: color),1)
        op.click(); expect(page.locator("#wipe-reason")).to_contain_text("preview reduced to 512×1")
        assert raw(page)["size"] == [512,1]
        slider.press("Home"); assert raw(page)["rows"] == list(BLUE)*512
        slider.press("End"); assert raw(page)["rows"] == list(RED)*512
        close.click()
        print("PASS mismatch, missing B, no stale preview, large-frame bound and endpoints")
        assert not errors, errors
        assert not any(u.startswith(("http:", "https:")) for u in requests), requests
        mobile = browser.new_page(viewport={"width":320,"height":568},is_mobile=True,has_touch=True,device_scale_factor=1)
        mobile.goto(target); mobile.get_by_role("button",name="Frame wipe…").tap()
        s = mobile.get_by_role("slider",name="Divider position")
        expect(s).to_be_visible()
        assert mobile.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert mobile.locator("#wipe").evaluate("d=>d.scrollWidth===d.clientWidth")
        controls = mobile.evaluate("""() => {
            const d=document.querySelector('#wipe').getBoundingClientRect();
            const parts=['#wipe-close','#wipe-position','#wipe-help'];
            return parts.every(id=>{const b=document.querySelector(id).getBoundingClientRect();
                return b.top>=d.top && b.bottom<=d.bottom && b.bottom<=innerHeight;});
        }""")
        assert controls, "Close, slider, and help must fit the 320×568 dialog without scrolling"
        br=mobile.locator("#wipe-image").bounding_box()
        mobile.touchscreen.tap(br["x"]+br["width"]*0.75,br["y"]+br["height"]*0.5)
        assert abs(int(s.input_value())-48)<=1, s.input_value()
        if args.screens: mobile.locator("#wipe").screenshot(path=args.screens/"wipe-demo-320.png")
        mobile.get_by_role("button",name="Close wipe").tap()
        print("PASS 320px mobile touch, no horizontal overflow, offline; no native/device or other-engine claim")
        browser.close()


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--binary")
    p.add_argument("--html",type=Path,default=ROOT/"web"/"index.html")
    p.add_argument("--screens",type=Path)
    args=p.parse_args()
    if args.screens:args.screens.mkdir(parents=True,exist_ok=True)
    run(args)
