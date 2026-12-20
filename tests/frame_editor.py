"""Local frame editor regression: python tests/frame_editor.py [--binary PATH] [--html STUDIO]."""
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


def check_frame_downloads(page, dest, key, stem, sheet, box, edited_stem=None):
    """A real download must identify the chosen clip and still contain its exact pixels."""
    page.locator("#clip-b").select_option(key)
    page.get_by_role("button", name="Revision frame 1", exact=True).click()
    page.locator("#edit-b").click()
    page.locator("#frame-prepare").click()
    original = page.get_by_role("link", name="Download original PNG")
    with page.expect_download() as event:
        original.click()
    dl = event.value
    assert dl.suggested_filename == stem+".png", (key, dl.suggested_filename)
    dl.save_as(dest/dl.suggested_filename)
    crop = sheet.crop(box)
    with Image.open(dest/dl.suggested_filename) as saved:
        assert saved.size == crop.size and saved.tobytes() == crop.tobytes()

    candidate, pixels = png(*crop.size, seed=91)
    upload(page.locator("#frame-file"), "pose.png", candidate)
    with page.expect_download() as event:
        page.get_by_role("button", name="Download edited sheet").click()
    dl = event.value
    assert dl.suggested_filename == (edited_stem or stem)+".edited.png", (key, dl.suggested_filename)
    assert len(dl.suggested_filename.encode("utf-8")) <= 255
    dl.save_as(dest/dl.suggested_filename)
    expected = sheet.copy()
    expected.paste(Image.frombytes("RGBA", crop.size, pixels), box)
    with Image.open(dest/dl.suggested_filename) as saved:
        assert saved.size == sheet.size and saved.tobytes() == expected.tobytes()
    page.keyboard.press("Escape")


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary")
    parser.add_argument("--html", type=Path, default=ROOT/"web/index.html")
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
        page.goto(args.html.resolve().as_uri())
        page.wait_for_selector("#cv-b")
        def load_manifest(m):
            page.get_by_role("button",name="Import or configure revision sheet").click()
            upload(page.locator("#png"), m["game_input"], src)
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
        assert dl.suggested_filename=="artist.walk.frame-2.edited.png"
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
        # Filename-safe shortening must not merge distinct clip labels on the same sheet.
        long = "반"*28
        cases = [("달리기/왼쪽", "달리기_왼쪽~1"), ("달리기:왼쪽", "달리기_왼쪽~2"),
                 (long+"가", long+"~3"), (long+"나", long+"~4"),
                 ("Idle", "Idle~5"), ("idle", "idle~6"), ("점프", "점프"),
                 ("Straße", "Straße~8"), ("STRAẞE", "STRAẞE~9")]
        rows = {key: [dict(x=i*2, y=0, w=2, h=2)] for i,(key,_) in enumerate(cases)}
        load_manifest({"game_input":"여우 시트.PNG", "frame_layout":{"rows":rows}})
        source = Image.frombytes("RGBA", (w,h), pixels)
        for i,(key,segment) in enumerate(cases):
            check_frame_downloads(page, path, key, "여우_시트."+segment+".frame-1",
                                  source, (i*2,0,i*2+2,2))
        # Edited sheets previously retained long revision names, unlike the short original-frame names.
        for color in ["blue", "red"]:
            name = "lantern-fox-character-production-revision-"+color
            load_manifest({"game_input":name+".png", "frame_layout":{"rows":{"walk":rows["점프"]}}})
            check_frame_downloads(page, path, "walk", name[:28]+".walk.frame-1", source,
                                  (12,0,14,2), edited_stem=name+".walk.frame-1")
        # Preserve the trailing revision tag and every four-byte clip character at the 255-byte boundary.
        key = "𐐁"*28
        tail = "."+key+".frame-1"
        room = 255-len((tail+".edited.png").encode("utf-8"))
        for revision in ["-blue", "-red"]:
            name = "𐐀"*53+revision
            load_manifest({"game_input":name+".png", "frame_layout":{"rows":{key:rows["점프"]}}})
            left = "𐐀"*((room-1)//2//4)
            right = "𐐀"*((room-1-len(left.encode("utf-8"))-len(revision))//4)+revision
            check_frame_downloads(page, path, key, name[:28]+tail, source, (12,0,14,2),
                                  edited_stem=left+"~"+right+tail)
        # Very long ASCII sources also keep their revision instead of silently losing it at character 100.
        for revision in ["-blue", "-red"]:
            name = "lantern-"+"x"*200+revision
            load_manifest({"game_input":name+".png", "frame_layout":{"rows":{key:rows["점프"]}}})
            half = (room-1)//2
            check_frame_downloads(page, path, key, name[:28]+tail, source, (12,0,14,2),
                                  edited_stem=name[:half]+"~"+name[-(room-1-half):]+tail)
        # Built-in demo: walk and idle have a frame 1 on separate rows of the same sheet.
        page.locator("#reset").click();expect(page.locator("#study")).to_contain_text("DEMO")
        with Image.open(ROOT/"examples/lantern-fox/lantern-fox-b.png") as demo:
            for key,top in [("walk",64), ("idle",0)]:
                check_frame_downloads(page, path, key, "lantern-fox-b."+key+".frame-1",
                                      demo, (0,top,64,top+64))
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
        print("Frame editor passed: exact full RGBA and PNG metadata, manifest, stale inputs, keyboard, overlap, offline demo and clip-specific downloads.")


if __name__=="__main__":
    run()
