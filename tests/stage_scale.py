"""Verify shared CSS scale from a local file, with no artwork or export changes."""
import argparse
import base64
import json
import struct
import tempfile
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def png(w,h,color):
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",w,h,8,6,0,0,0))
            +chunk(b"IDAT",zlib.compress((b"\0"+bytes(color)*w)*h))+chunk(b"IEND",b""))


def load(page, side, name, image, clips):
    page.get_by_role("button",name=f"Import or configure {side} sheet").click()
    page.locator("#png").set_input_files(dict(name=name,mimeType="image/png",buffer=image))
    page.locator("#mode").select_option("manifest")
    data=dict(game_input=name,frame_layout=dict(rows=clips))
    page.locator("#json").set_input_files(dict(name="sizes.json",mimeType="application/json",buffer=json.dumps(data).encode()))
    page.locator("#apply").click()
    expect(page.locator("#importer")).not_to_be_visible()
    expect(page.locator("#clip-a" if side=="reference" else "#clip-b")).to_be_visible()


def rect(x,y,w,h):
    return dict(x=x,y=y,w=w,h=h)


def snapshot(page):
    return page.evaluate("""() => Object.fromEntries(['a','b'].map(k=>{
        const el=document.getElementById('cv-'+k), b=el.getBoundingClientRect(),
              stage=el.closest('.stage').getBoundingClientRect();
        return [k, {w:b.width, h:b.height,
            centerX:b.left+b.width/2-stage.left-stage.width/2,
            centerY:b.top+b.height/2-stage.top-stage.height/2,
            stageW:stage.width, stageH:stage.height,
            buffer:[el.width,el.height], hidden:el.hidden}];
        }))""")


def fitted_width(data, w, h):
    return min(data["w"],data["h"]*w/h)


def verify_size(sample, width, height, scale):
    assert not sample["hidden"], sample
    assert abs(sample["w"]-width*scale)<0.04 and abs(sample["h"]-height*scale)<0.04, sample
    assert abs(sample["centerX"])<0.04 and abs(sample["centerY"])<0.04, sample
    assert sample["w"]<=sample["stageW"]*.821
    assert sample["h"]<=sample["stageH"]*.721


def zoom(page):
    return float(page.locator("#compare").evaluate("el=>el.style.getPropertyValue('--shared-stage-scale')"))


def plan(page,dest):
    with page.expect_download() as dl:page.locator("#export").click()
    dl.value.save_as(dest)
    return dest.read_bytes()


def colored_pixels(page, stage, output=None):
    shot=stage.screenshot(path=output,scale="device")
    encoded=base64.b64encode(shot).decode("ascii")
    return page.evaluate("""async data => {
        const pic=new Image();pic.src='data:image/png;base64,'+data;await pic.decode();
        const cv=document.createElement('canvas'), w=cv.width=pic.width,h=cv.height=pic.height;
        const ctx=cv.getContext('2d');ctx.drawImage(pic,0,0);
        const {data:rgba}=ctx.getImageData(0,0,w,h);
        let x0=w,y0=h,x1=-1,y1=-1;
        for(let y=0;y<h;y++)for(let x=0;x<w;x++){
            const k=4*(y*w+x);
            // Bright magenta of the fixture, including antialiased edges but not the slate stage.
            if(rgba[k]>=145 && rgba[k+1]<115 && rgba[k+2]>=125){
                x0=Math.min(x0,x);y0=Math.min(y0,y);
                x1=Math.max(x1,x);y1=Math.max(y1,y);
            }
        }
        return {x:Math.max(0,x1-x0+1),y:Math.max(0,y1-y0+1),dpr:devicePixelRatio};
    }""",encoded)


def verify_extremes(browser,args):
    page=browser.new_page(viewport={"width":1280,"height":900},device_scale_factor=4)
    page.goto(args.html.resolve().as_uri())
    launch=page.get_by_role("combobox",name="Preview scale")
    launch.select_option("shared")
    cases=[
        ("wide","x",[(4096,20),(8192,20)],[256,1]),
        ("tall","y",[(20,4096),(20,8192)],[1,256]),
    ]
    for name,axis,sizes,buffer in cases:
        for side,(w,h) in zip(("reference","revision"),sizes):
            load(page,side,f"{name}-{side}.png",png(w,h,(247,12,175,255)),
                 {"review":[rect(0,0,w,h)]})
        counts=[]
        for k,(w,h) in zip(("a","b"),sizes):
            sample=snapshot(page)[k]
            verify_size(sample,w,h,zoom(page))
            assert sample["buffer"]==buffer
            stage=page.locator(f".stage[data-side={k}]")
            output=args.screens/f"pixels-{name}-{k}.png" if args.screens else None
            pixels=colored_pixels(page,stage,output)
            logical=(sample["w"] if axis=="x" else sample["h"])*pixels["dpr"]
            assert abs(pixels[axis]-logical)<=3, f"{name} {k}: screenshot {pixels[axis]}px vs CSS box {logical:.2f}px"
            counts.append(pixels[axis])
        assert abs(counts[1]-2*counts[0])<=6, (name,counts)
        print(f"PASS {name} 1:2 source dimensions: artwork spans {counts} device pixels at DPR 4")
    launch.select_option("fit")
    assert page.locator("#cv-b").evaluate("e=>getComputedStyle(e).objectFit")=="contain"
    page.close()


def run(args):
    with sync_playwright() as runner,tempfile.TemporaryDirectory() as folder:
        browser=runner.chromium.launch(executable_path=args.binary,args=["--disable-gpu"])
        page=browser.new_page(viewport={"width":1280,"height":900})
        requests,errors=[],[]
        page.on("request",lambda req:requests.append(req.url))
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.goto(args.html.resolve().as_uri())
        launcher=page.get_by_role("combobox",name="Preview scale")
        expect(launcher).to_be_visible(timeout=2500)
        expect(launcher).to_have_value("fit")
        load(page,"reference","32x32-A.png",png(100,64,(42,200,122,255)),
             {"review":[rect(0,0,32,32),rect(52,5,24,48)]})
        load(page,"revision","64x64-B.png",png(256,272,(236,154,24,255)),
             {"review":[rect(0,0,64,64),rect(75,0,112,16),rect(0,68,200,200)],
              "small":[rect(212,68,32,32),rect(208,120,32,32)]})
        page.locator("#target").fill("5")
        at=page.locator("#counter")
        expect(at).to_have_text("1 / 5")
        before=plan(page,Path(folder)/"before.json")
        shelf=page.locator("#shelf-asset").inner_text()
        fit=snapshot(page)
        assert abs(fitted_width(fit["a"],32,32)-fitted_width(fit["b"],64,64))<1
        # Exercise the native select with the keyboard, not a click-only custom control.
        launcher.focus()
        launcher.press("End")
        expect(launcher).to_have_value("shared")
        expect(launcher).to_be_focused()
        expect(page.locator("#stage-scale-note")).to_contain_text("fixed across both clips")
        desktop=zoom(page)
        first=snapshot(page)
        verify_size(first["a"],32,32,desktop)
        verify_size(first["b"],64,64,desktop)
        assert first["b"]["w"]/first["a"]["w"]==2, first
        assert [first[x]["buffer"] for x in ("a","b")]==[fit[x]["buffer"] for x in ("a","b")]
        assert plan(page,Path(folder)/"after.json")==before
        assert page.locator("#shelf-asset").inner_text()==shelf
        if args.screens:page.locator("#compare").screenshot(path=args.screens/"shared-desktop.png")
        # Odd aspect ratios, track/target gaps and a loop back cannot change the scale.
        page.get_by_role("button",name="Revision frame 2",exact=True).click()
        second=snapshot(page)
        verify_size(second["a"],24,48,desktop)
        verify_size(second["b"],112,16,desktop)
        assert zoom(page)==desktop
        page.get_by_role("button",name="Revision frame 3",exact=True).click()
        third=snapshot(page)
        assert third["a"]["hidden"] and page.locator("#no-a").is_visible()
        verify_size(third["b"],200,200,desktop)
        page.get_by_role("button",name="Revision frame 5, missing source",exact=True).click()
        assert all(d["hidden"] for d in snapshot(page).values()) and zoom(page)==desktop
        page.get_by_role("button",name="Reference frame 1",exact=True).click()
        verify_size(snapshot(page)["a"],32,32,desktop)
        assert zoom(page)==desktop
        print("PASS shared 32:64 ratio, all-frame fit, mixed aspects and missing poses, keyboard toggle and byte-exact plan")
        # Changing clips recomputes once, and phone sizing never clips the bigger frame.
        page.locator("#clip-b").select_option("small")
        larger=zoom(page)
        assert larger>desktop
        verify_size(snapshot(page)["b"],32,32,larger)
        page.locator("#clip-b").select_option("review")
        assert zoom(page)==desktop
        page.set_viewport_size({"width":320,"height":568})
        page.wait_for_function("""desktop => Number(document.querySelector('#compare').style.getPropertyValue('--shared-stage-scale')) < desktop""",arg=desktop)
        phone=zoom(page)
        assert 0<phone<desktop
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert launcher.bounding_box()["height"]>=44
        verify_size(snapshot(page)["b"],64,64,phone)
        page.get_by_role("button",name="Revision frame 3",exact=True).click()
        verify_size(snapshot(page)["b"],200,200,phone)
        page.get_by_role("button",name="Reference frame 1",exact=True).click()
        if args.screens:page.locator("#compare").screenshot(path=args.screens/"shared-320.png")
        launcher.focus()
        launcher.press("Home")
        expect(launcher).to_have_value("fit")
        note=page.locator("#stage-scale-note")
        expect(note).to_have_text("Each frame is fitted separately.")
        default=snapshot(page)
        assert abs(fitted_width(default["a"],32,32)-fitted_width(default["b"],64,64))<1
        assert not errors and not any(r.startswith(("http:", "https:")) for r in requests), (errors,requests)
        print("PASS clip switch, resize to 320px, no overflow, restore independent-fit and no network")
        verify_extremes(browser,args)
        browser.close()


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary")
    ap.add_argument("--html",type=Path,default=ROOT/"web"/"index.html")
    ap.add_argument("--screens",type=Path)
    args=ap.parse_args()
    if args.screens:args.screens.mkdir(parents=True,exist_ok=True)
    run(args)
