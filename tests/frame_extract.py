"""Exercise the complete offline export/edit/return path with a native-pixel oracle."""
import argparse
import io
import json
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from frame_editor import ROOT, non_idat, png, upload


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary")
    ap.add_argument("--screen", type=Path, help="Capture the built-in demo dialog")
    args = ap.parse_args()
    w, h = 23, 17
    x, y, cw, ch = 7, 10, 16, 7  # Deliberately flush with the lower and right edges.
    src, pixels = png(w, h, seed=73, profile=True)
    doc = {"game_input": "artist.png", "frame_layout": {"rows": {
        "walk": [dict(x=0, y=0, w=1, h=1), dict(x=x, y=y, w=cw, h=ch)]
    }}}
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 320, "height": 740})
        errors, requests, downloads = [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url))
        page.on("download", lambda dl: downloads.append(dl.suggested_filename))
        page.goto((ROOT/"web/index.html").as_uri())
        page.get_by_role("button", name="Try a replacement frame in B").click()
        prepare = page.get_by_role("button", name="Prepare original PNG")
        link = page.get_by_role("link", name="Download original PNG")
        expect(prepare).to_be_visible()
        expect(link).not_to_be_visible()
        if args.screen:
            page.set_viewport_size({"width": 900, "height": 800})
            page.locator("#frame-editor").screenshot(path=args.screen)
            page.set_viewport_size({"width": 320, "height": 740})
        expect(page.locator("#frame-editor")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth && "
                             "document.querySelector('#frame-editor').scrollWidth<=document.querySelector('#frame-editor').clientWidth")
        prepare.click()
        expect(link).to_be_visible()
        with page.expect_download() as event:
            link.click()
        demo = event.value
        assert demo.suggested_filename == "lantern-fox-b.walk.frame-1.png"
        out = Path(tmp)/"original.png"
        demo.save_as(out)
        sheet = Image.open(ROOT/"examples/lantern-fox/lantern-fox-b.png")
        assert Image.open(out).tobytes() == sheet.crop((0,64,64,128)).tobytes()
        page.keyboard.press("Escape")

        def load(data, manifest):
            page.get_by_role("button", name="Import or configure revision sheet").click()
            upload(page.locator("#png"), "artist.png", data)
            page.locator("#mode").select_option("manifest")
            upload(page.locator("#json"), "m.json", json.dumps(manifest).encode(), "application/json")
            page.locator("#apply").click()
            expect(page.locator("#importer")).not_to_be_visible()
            page.get_by_role("button", name="Revision frame 2", exact=True).click()
            page.get_by_role("button", name="Try a replacement frame in B").click()

        load(src, doc)
        prepare.focus()
        page.keyboard.press("Enter")
        expect(link).to_be_focused()
        with page.expect_download() as event:
            page.keyboard.press("Enter")
        dl = event.value
        assert dl.suggested_filename == "artist.walk.frame-2.png"
        dl.save_as(out)
        image = Image.open(out)
        assert image.size == (cw, ch)
        expected = b"".join(pixels[((y+i)*w+x)*4:((y+i)*w+x+cw)*4] for i in range(ch))
        assert image.mode == "RGBA" and image.tobytes() == expected
        assert 0 in expected[3::4] and 1 in expected[3::4]
        source_meta = [c for c in non_idat(src) if c[4:8] in (b"sRGB", b"pHYs")]
        extracted_meta = [c for c in non_idat(out.read_bytes()) if c[4:8] not in (b"IHDR", b"IEND")]
        assert source_meta == extracted_meta and len(source_meta) == 2
        # Reapply the unmodified frame: the entire source raster and annotations must survive.
        page.locator("#frame-file").set_input_files(str(out))
        with page.expect_download() as event:
            page.get_by_role("button", name="Download edited sheet").click()
        returned = Path(tmp)/"returned.png"
        event.value.save_as(returned)
        assert Image.open(returned).tobytes() == pixels
        assert non_idat(returned.read_bytes()) == non_idat(src)
        assert page.evaluate("async()=>[...new Uint8Array(await state.assets[1].source.arrayBuffer())]") == list(src)
        page.keyboard.press("Escape")

        # A shared rectangle is readable but never writable. No download is automatic.
        doc["frame_layout"]["rows"]["shared"] = [dict(x=x+1,y=y+1,w=1,h=1)]
        load(src, doc)
        expect(page.locator("#frame-file")).to_be_disabled()
        prepare.click()
        expect(link).to_be_visible()
        expect(page.locator("#frame-error")).to_contain_text("Another frame")
        page.keyboard.press("Escape")

        # Deliver a stale worker reply AFTER the next editor opens. It must not expose a link.
        page.evaluate("""() => {
          const Original=window.Worker;
          window.Worker=class extends Original{
            postMessage(msg,...rest){
              if(msg.operation==='extract'){
                window.lateExtract=()=>this.onmessage({data:{blob:new Blob(['old'])}});
              } else super.postMessage(msg,...rest);
            }
          }
        }""")
        page.locator("#edit-b").click()
        prepare.click()
        page.wait_for_function("typeof window.lateExtract==='function'")
        page.keyboard.press("Escape")
        page.locator("#edit-a").click()
        page.evaluate("window.lateExtract()")
        expect(link).not_to_be_visible()
        expect(prepare).to_be_enabled()
        page.keyboard.press("Escape")
        # Reload stock worker and check unsupported source format and missing capability paths.
        page.reload()
        indexed = io.BytesIO()
        Image.new("P", (w,h)).save(indexed, format="PNG")
        load(indexed.getvalue(), doc)
        prepare.click()
        expect(page.locator("#frame-extract-status")).to_contain_text("8-bit RGBA")
        expect(link).not_to_be_visible()
        page.keyboard.press("Escape")
        page.evaluate("window.Worker=undefined")
        page.locator("#edit-a").click()
        expect(prepare).to_be_disabled()
        expect(link).not_to_be_visible()
        assert len(downloads) == 3
        assert not errors, errors
        assert not any(r.startswith(("http:", "https:", "ws:", "wss:")) for r in requests)
        print("Frame extraction passed: demo + boundary/native RGBA, round trip, metadata, shared read-only, keyboard, stale reply, limits and zero external requests.")
        browser.close()


if __name__ == "__main__":
    run()
