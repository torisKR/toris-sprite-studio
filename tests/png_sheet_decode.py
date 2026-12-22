"""Check that broken local PNGs never replace the current A/B comparison."""
import argparse
import json
import struct
import tempfile
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HOT = (230, 52, 119, 255)
COLD = (12, 134, 225, 255)
PASSES = ((0,0,8,8),(4,0,8,8),(0,4,4,8),(2,0,4,4),(0,2,2,4),(1,0,2,2),(0,1,1,2))


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def png(width, height, bits, kind, stream, interlaced=False, palette=b""):
    n = len(stream) // 2
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB",width,height,bits,kind,0,0,int(interlaced)))
            + (chunk(b"PLTE", palette) if palette else b"")
            + chunk(b"IDAT", stream[:n]) + chunk(b"IDAT", stream[n:]) + chunk(b"IEND", b""))


def files(root):
    root.mkdir()
    rows = b"".join(b"\0"+bytes(c)*4 for c in (HOT, HOT, COLD, COLD))
    stream = zlib.compress(rows)
    # The PNG metadata is intact, but local pixel data is broken. This mirrors
    # a damaged image; neither file encodes active content or extra output.
    broken = stream[:2] + b"\xff"*17 + stream[-4:]
    (root/"broken.png").write_bytes(png(4,4,8,6,broken))
    (root/"short.png").write_bytes(png(4,4,8,6,zlib.compress(rows[:17])))
    (root/"good.png").write_bytes(png(4,4,8,6,stream))
    # Solid index 1 on each nonempty row of a 9x7 Adam7 1-bit indexed image.
    palette = bytes((14,31,52,76,178,194))
    scan = b""
    for x,y,dx,dy in PASSES:
        cols = len(range(x,9,dx))
        if cols:
            scan += (b"\0"+b"\xff"*((cols+7)//8))*len(range(y,7,dy))
    (root/"valid-adam.png").write_bytes(png(9,7,1,3,zlib.compress(scan),True,palette))
    for name in ("broken","short","good","valid-adam"):
        rows = [{"x":0,"y":0,"w":2,"h":2},{"x":0,"y":2,"w":2,"h":2}]
        (root/(name+".json")).write_text(json.dumps({"game_input":name+".png","frame_layout":{"rows":{name:rows}}}))


def sample(page, side):
    return tuple(page.locator("#cv-"+side).evaluate(
        "c=>[...c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data]"))


def plan(page):
    with page.expect_download() as grab:
        page.locator("#export").click()
    return json.loads(Path(grab.value.path()).read_text())


def direct(page, root, name, side="a", opening=True):
    if opening:
        page.get_by_role("button", name="Import or configure "+("reference" if side=="a" else "revision")+" sheet").click()
    page.locator("#png").set_input_files(str(root/(name+".png")))
    page.locator("#mode").select_option("manifest")
    page.locator("#json").set_input_files(str(root/(name+".json")))
    page.locator("#apply").click()


def gallery(page, root):
    page.locator("#gallery-open").click()
    with page.expect_file_chooser() as choose:
        page.locator("#gallery-folder").click()
    choose.value.set_files(str(root))


def check(page, root, strict):
    direct(page, root, "good")
    expect(page.locator("#importer")).not_to_be_visible()
    page.locator("#scrub").fill("2")
    assert sample(page,"a")==COLD
    first=plan(page)
    shelf=page.locator("#shelf-asset").inner_text()
    if strict:
        for i,name in enumerate(("broken","short")):
            direct(page,root,name,opening=(i==0))
            expect(page.locator("#import-err")).to_contain_text("Could not decode this PNG",timeout=1600)
            expect(page.locator("#importer")).to_be_visible()
        page.locator("#cancel").click()
        expect(page.locator("#counter")).to_have_text("2 / 12")
        assert plan(page)==first and sample(page,"a")==COLD and page.locator("#shelf-asset").inner_text()==shelf
        gallery(page,root)
        page.get_by_role("button",name="Select broken",exact=False).click()
        page.get_by_role("button",name="Assign selected clip to B").click()
        expect(page.locator("#catalog-action-error")).to_contain_text("Could not decode this PNG",timeout=1600)
        expect(page.locator("#gallery")).to_be_visible()
        page.locator("#gallery-close").click()
        expect(page.locator("#counter")).to_have_text("2 / 12")
        assert plan(page)==first and sample(page,"a")==COLD and page.locator("#shelf-asset").inner_text()==shelf
    gallery(page,root)
    page.get_by_role("button",name="Select valid-adam",exact=False).click()
    page.get_by_role("button",name="Assign selected clip to B").click()
    expect(page.locator("#gallery")).not_to_be_visible()
    assert sample(page,"b")== (76,178,194,255)
    p=plan(page)
    assert (p["assets"][1]["file"],p["assets"][1]["width"],p["assets"][1]["height"],p["assets"][1]["frames"])==("valid-adam.png",9,7,2)
    direct(page,root,"valid-adam")
    expect(page.locator("#importer")).not_to_be_visible()
    assert sample(page,"a")== (76,178,194,255)


def run():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--html",type=Path,default=ROOT/"web/index.html")
    p.add_argument("--binary")
    p.add_argument("--mode",choices=("native","no-worker","no-image-bitmap","legacy"),action="append")
    args=p.parse_args()
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)/"local-atlas"
        files(root)
        browser=pw.chromium.launch(executable_path=args.binary,args=["--disable-gpu","--disk-cache-size=4096","--renderer-process-limit=2"])
        for mode in args.mode or ("native","no-worker","no-image-bitmap","legacy"):
            page=browser.new_page(viewport={"width":320 if mode=="no-worker" else 1280,"height":800})
            if mode=="no-worker":
                page.add_init_script("window.Worker=undefined;window.createImageBitmap=undefined;")
            if mode=="no-image-bitmap":
                page.add_init_script("window.createImageBitmap=undefined;")
            if mode=="legacy":
                page.add_init_script("window.createImageBitmap=undefined;window.ImageDecoder=undefined;")
            errors, requests=[], []
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda r: requests.append(r.url) if r.url.startswith(("http:","https:","ws:","wss:")) else None)
            page.goto(args.html.resolve().as_uri())
            expect(page.locator("#clip-b")).to_have_value("walk")
            if mode in ("no-worker","no-image-bitmap"):
                assert page.evaluate("() => ImageDecoder.isTypeSupported('image/png')")
            check(page,root,mode!="legacy")
            assert not errors and not requests,(errors,requests)
            page.close()
            print(mode, "PASS: no remote requests; regular and Adam7 indexed PNGs load;" +
                  (" damaged image retains A/B pixels, playhead, shelf and plan." if mode!="legacy" else " original valid-image fallback preserved."),flush=True)
        browser.close()


if __name__=="__main__":
    run()
