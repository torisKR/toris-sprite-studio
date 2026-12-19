"""Local browser regression test: python tests/frame_editor.py [--binary /path/to/chrome]."""
import argparse
import io
import json
import struct
import tempfile
import zlib
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def png(w, h, seed=1, profile=False):
    """Synthetic exact-RGBA oracle. Cover all five PNG filters and hidden RGB/low alpha."""
    pixels = bytes(v for y in range(h) for x in range(w) for v in (
        (13*x + seed) % 256, (27*y + seed) % 256, (3*x + 5*y + seed) % 256,
        (0, 1, 7, 129, 255)[(x + y) % 5]))
    def paeth(a, b, c):
        p = a + b - c
        return min([a, b, c], key=lambda k: abs(k - p))
    filtered = bytearray()
    for y in range(h):
        f = y % 5
        filtered.append(f)
        for dx in range(4*w):
            at = y*4*w + dx
            a = pixels[at-4] if dx >= 4 else 0
            b = pixels[at-4*w] if y else 0
            c = pixels[at-4*w-4] if dx >= 4 and y else 0
            filtered.append((pixels[at] - [0, a, b, (a+b)//2, paeth(a,b,c)][f]) % 256)
    packed = zlib.compress(filtered)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w,h,8,6,0,0,0))
            + (chunk(b"sRGB", b"\x00") if profile else b"")
            + chunk(b"pHYs", struct.pack(">IIB", 72,72,0)) + chunk(b"IDAT", packed[:4])
            + chunk(b"IDAT", packed[4:]) + chunk(b"tEXt", b"extra\x00keep me")
            + chunk(b"IEND", b""))
    return data, pixels


def non_idat(data):
    items = []
    pos = 8
    while pos < len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos+8])
        if typ != b"IDAT":
            items.append(data[pos:pos+n+12])
        pos += 12+n
    return items


def upload(locator, name, data, mime="image/png"):
    locator.set_input_files(dict(name=name, mimeType=mime, buffer=data))


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary")
    args = parser.parse_args()
    w,h,x,y,cw,ch = 23,17,2,3,6,7
    src,pixels = png(w,h,14)
    candidate,new_pixels = png(cw,ch,80)
    rects = [dict(x=13,y=3,w=4,h=4), dict(x=x,y=y,w=cw,h=ch)]
    doc = {"game_input":"artist.png","frame_layout":{"sheetWidth":w,"sheetHeight":h,"rows":{"walk":rects}},
           "animation":{"rows":{"walk":{"fps":8,"loop":False,"frames":2}}}}
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        path=Path(tmp)
        browser = pw.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width":390,"height":844})
        errors=[]; requests=[]; downloads=[]
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: requests.append(req.url))
        page.on("download", lambda dl: downloads.append(dl.suggested_filename))
        page.goto((ROOT/"web/index.html").as_uri())
        page.wait_for_selector("#cv-b")
        def load_manifest(m):
            page.get_by_role("button",name="Import or configure revision sheet").click()
            upload(page.locator("#png"), "artist.png", src)
            page.locator("#mode").select_option("manifest")
            upload(page.locator("#json"), "author.json", json.dumps(m).encode(), "application/json")
            page.locator("#apply").click()
            expect(page.locator("#importer")).not_to_be_visible()
        load_manifest(doc)
        page.get_by_role("button",name="Revision frame 3, missing source").click()
        expect(page.locator("#edit-b")).to_be_disabled()
        page.get_by_role("button",name="Revision frame 2",exact=True).click()
        page.locator("#edit-b").focus();page.keyboard.press("Enter")
        expect(page.locator("#frame-context")).to_contain_text("frame 2 · 6 × 7 px at (2, 3)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.keyboard.press("ArrowRight")
        expect(page.locator("#counter")).to_have_text("2 / 12")
        upload(page.locator("#frame-file"),"wrong.png",png(cw+1,ch)[0])
        expect(page.locator("#frame-error")).to_contain_text("will not be scaled")
        expect(page.locator("#frame-download")).to_be_disabled()
        upload(page.locator("#frame-file"),"corrupt.png",b"not a png")
        expect(page.locator("#frame-error")).to_contain_text("not a PNG")
        upload(page.locator("#frame-file"),"color.png",png(cw,ch,80,True)[0])
        expect(page.locator("#frame-error")).to_contain_text("color profiles differ")
        expect(page.locator("#frame-download")).to_be_disabled()
        upload(page.locator("#frame-file"),"pose.png",candidate)
        expect(page.locator("#frame-preview")).to_be_visible()
        expect(page.locator("#frame-download")).to_be_enabled()
        page.keyboard.press("Escape")
        expect(page.locator("#edit-b")).to_be_focused()
        assert downloads==[]
        # Delayed validation cannot populate a cancelled, reopened editor.
        page.evaluate("""() => {const before=window.Worker.prototype.postMessage;
          window.Worker.prototype.postMessage=function(msg,...rest){if(msg.file?.name==='slow.png'){
            this._sendLater=()=>before.call(this,msg,...rest);window.delayedWorker=this;
          }else before.call(this,msg,...rest);};}""")
        page.locator("#edit-b").click();upload(page.locator("#frame-file"),"slow.png",candidate)
        page.wait_for_function("!!window.delayedWorker")
        page.keyboard.press("Escape");page.locator("#edit-b").click()
        page.evaluate("window.delayedWorker._sendLater()")
        expect(page.locator("#frame-download")).to_be_disabled()
        upload(page.locator("#frame-file"),"pose.png",candidate)
        expect(page.locator("#frame-download")).to_be_enabled()
        # A failed new candidate must invalidate the previously exportable result.
        upload(page.locator("#frame-file"),"bad-update.png",png(cw,ch+1)[0])
        expect(page.locator("#frame-error")).to_contain_text("will not be scaled")
        expect(page.locator("#frame-download")).to_be_disabled()
        upload(page.locator("#frame-file"),"pose.png",candidate)
        expect(page.locator("#frame-download")).to_be_enabled()
        with page.expect_download() as event:
            page.locator("#frame-download").focus();page.keyboard.press("Enter")
        dl=event.value
        assert dl.suggested_filename=="artist.frame-2.edited.png"
        out=path/dl.suggested_filename;dl.save_as(out);data=out.read_bytes()
        expected=bytearray(pixels)
        for dy in range(ch):
            at=((y+dy)*w+x)*4
            expected[at:at+cw*4]=new_pixels[dy*cw*4:(dy+1)*cw*4]
        assert Image.open(io.BytesIO(data)).tobytes()==expected
        assert non_idat(src)==non_idat(data)
        assert page.evaluate("async()=>[...new Uint8Array(await state.assets[1].source.arrayBuffer())]")==list(src)
        assert page.evaluate("state.assets[1].raw")==doc
        page.locator("#frame-close").click()
        expect(page.locator("#counter")).to_have_text("2 / 12")
        # Other clip (partially) references the same pixels: do not allow a write to its frame.
        overlap=json.loads(json.dumps(doc))
        overlap["frame_layout"]["rows"]["other"]=[dict(x=x+1,y=y+1,w=1,h=1)]
        load_manifest(overlap)
        page.get_by_role("button",name="Revision frame 2",exact=True).click()
        page.locator("#edit-b").click()
        expect(page.locator("#frame-error")).to_contain_text("Another frame")
        expect(page.locator("#frame-file")).to_be_disabled()
        page.keyboard.press("Escape")
        # A folder assignment retains the original sheet bytes even when it is not on the shelf.
        folder=path/"local-gallery";folder.mkdir()
        (folder/"artist.png").write_bytes(src)
        (folder/"manifest.json").write_text(json.dumps(doc))
        page.get_by_role("button",name="Browse folder").click()
        page.locator("#gallery-folder").set_input_files(str(folder))
        expect(page.locator("#catalog-summary")).to_contain_text("1 ready clips")
        page.get_by_role("button",name="Assign selected clip to A").click()
        expect(page.locator("#gallery")).not_to_be_visible()
        page.get_by_role("button",name="Reference frame 2",exact=True).click()
        page.locator("#edit-a").click();upload(page.locator("#frame-file"),"pose.png",candidate)
        expect(page.locator("#frame-download")).to_be_enabled()
        page.keyboard.press("Escape")
        assert (folder/"artist.png").read_bytes()==src
        assert (folder/"manifest.json").read_text()==json.dumps(doc)
        # Built-in demo also has retrievable original bytes; use a replacement of its true size.
        page.locator("#reset").click();expect(page.locator("#study")).to_contain_text("DEMO")
        page.locator("#edit-a").click()
        upload(page.locator("#frame-file"),"demo-pose.png",png(64,64)[0])
        expect(page.locator("#frame-download")).to_be_enabled()
        # Indexed pictures are safe to compare, but this export path cannot preserve their palette.
        indexed=io.BytesIO()
        Image.new("P",(64,64)).save(indexed,format="PNG")
        upload(page.locator("#frame-file"),"indexed.png",indexed.getvalue())
        expect(page.locator("#frame-error")).to_contain_text("8-bit RGBA")
        expect(page.locator("#frame-download")).to_be_disabled()
        page.keyboard.press("Escape")
        page.evaluate("window.Worker=undefined")
        page.locator("#edit-a").click()
        expect(page.locator("#frame-file")).to_be_disabled()
        expect(page.locator("#frame-error")).to_contain_text("local workers")
        page.keyboard.press("Escape")
        assert not errors, errors
        assert not any(url.startswith(("http:","https:","ws:","wss:")) for url in requests)
        browser.close()
        print("Frame editor passed: exact full RGBA and PNG metadata, manifest, stale inputs, keyboard, overlap, offline demo and separate download.")


if __name__=="__main__":
    run()
