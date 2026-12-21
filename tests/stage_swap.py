"""Browser coverage for swapping exact active sprite sources and selected clips."""
import argparse
import json
import struct
import tempfile
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
A, B, HELD = (243,46,95,255), (13,141,237,255), (43,190,71,255)


def fixture(color, selected, count, fps, loop):
    def chunk(t,data):
        return struct.pack(">I",len(data))+t+data+struct.pack(">I",zlib.crc32(t+data))
    w,h = 64,64
    img = (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",w,h,8,6,0,0,0))
           +chunk(b"IDAT",zlib.compress((b"\0"+bytes(color)*w)*h))+chunk(b"IEND",b""))
    rects = [dict(x=(i%4)*16,y=(i//4)*16,w=16,h=16) for i in range(count)]
    manifest = {"game_input":"motion.png","frame_layout":{"rows":{"choose-another":rects[:1],selected:rects}},
                "animation":{"rows":{selected:dict(fps=fps,frames=count,loop=loop)}}}
    return img,json.dumps(manifest).encode()


def fill_import(page, img, manifest, name="manual.json"):
    page.locator("#png").set_input_files(dict(name="motion.png",mimeType="image/png",buffer=img))
    page.locator("#mode").select_option("manifest")
    page.locator("#json").set_input_files(dict(name=name,mimeType="application/json",buffer=manifest))
    page.locator("#apply").click()


def plan(page, path):
    with page.expect_download() as dl:
        page.locator("#export").click()
    dl.value.save_as(path)
    return json.loads(path.read_bytes())


def rgba(page, k):
    return tuple(page.locator("#cv-"+k).evaluate(
        "c=>[...c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data]"))


def reverse(value):
    a,b = value["assets"]
    return {**value,"assets":[{**b,"side":"a"},{**a,"side":"b"}]}


def put_sources(page, folder):
    # Same basename; different clips, pixel values, animation metadata and provenance.
    page.get_by_role("button",name="Import or configure reference sheet").click()
    fill_import(page,*fixture(A,"fine-ref",3,9,True))
    expect(page.locator("#importer")).not_to_be_visible()
    page.locator("#clip-a").select_option("fine-ref")
    page.get_by_role("button",name="Remove selected sheet from shelf").click()
    img,manifest=fixture(B,"fine-rev",7,24,False)
    nested=folder/"local-project"/"fx"
    nested.mkdir(parents=True)
    (nested/"motion.png").write_bytes(img)
    (nested/"candidate.json").write_bytes(manifest)
    page.locator("#gallery-open").click()
    page.locator("#gallery-folder").set_input_files(str(nested.parent))
    page.get_by_role("button",name="Select fine-rev",exact=False).click()
    page.get_by_role("button",name="Assign selected clip to B").click()
    expect(page.locator("#gallery")).not_to_be_visible()
    expect(page.locator("#clip-b")).to_have_value("fine-rev")


def run(args):
    uri = args.html.resolve().as_uri()
    with sync_playwright() as runner,tempfile.TemporaryDirectory() as tmp:
        browser=runner.chromium.launch(executable_path=args.binary,args=["--disable-gpu"])
        page=browser.new_page(viewport={"width":1280,"height":875})
        errors,requests=[],[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        page.goto(uri)
        swap=page.get_by_role("button",name="Swap reference A and revision B")
        expect(swap).to_be_enabled(timeout=2500)
        folder=Path(tmp)
        put_sources(page,folder)
        fps,target=page.locator("#fps"),page.locator("#target")
        fps.fill("17");target.fill("5")
        initial=plan(page,folder/"before.json")
        assert initial["fps"]==17 and initial["target_frames"]==5
        a,b=initial["assets"]
        assert (a["frames"],b["frames"],a["source_fps"],b["source_fps"],a["source_loop"],b["source_loop"])==(3,7,9,24,True,False)
        assert b["sheet_path"].endswith("/fx/motion.png") and b["manifest_path"].endswith("/fx/candidate.json")
        shelf=page.locator("#shelf-asset").inner_text()
        assert "motion.png" not in shelf
        expect(page.locator("#balance")).to_have_text("2 source frames extend beyond target.")
        assert rgba(page,"a")==A and rgba(page,"b")==B
        page.get_by_role("button",name="Revision frame 6",exact=True).click()
        expect(page.locator("#counter")).to_have_text("6 / 7")
        assert page.locator("#no-a").is_visible() and rgba(page,"b")==B
        swap.focus();swap.press("Enter")
        expect(swap).to_be_focused()
        expect(page.locator("#clip-a")).to_have_value("fine-rev")
        expect(page.locator("#clip-b")).to_have_value("fine-ref")
        expect(page.locator("#counter")).to_have_text("6 / 7")
        expect(page.locator("#balance")).to_have_text("2 more frames to reach the target.")
        expect(page.locator("#coverage")).to_have_text("60%")
        expect(page.locator("#edit-b")).to_be_disabled()
        assert page.locator("#no-b").is_visible() and rgba(page,"a")==B
        assert fps.input_value()=="17" and target.input_value()=="5"
        if args.screens:page.locator("#compare").screenshot(path=args.screens/"after-swap.png")
        assert plan(page,folder/"after.json")==reverse(initial)
        assert page.locator("#shelf-asset").inner_text()==shelf
        swap.click()
        expect(page.locator("#counter")).to_have_text("6 / 7")
        assert plan(page,folder/"roundtrip.json")==initial
        print("PASS keyboard focus, unequal clip gaps, absolute playhead, FPS/target, new B budget, exact export reversal")
        page.locator("#play").click()
        expect(page.locator("#play")).to_have_attribute("aria-pressed","true")
        phase=page.evaluate("""() => {
            const f=document.getElementById('counter'), before=f.textContent;
            document.getElementById('swap-sides').click(); return [before,f.textContent];
        }""")
        assert phase[0]==phase[1],phase
        expect(page.locator("#play")).to_have_attribute("aria-pressed","false")
        page.get_by_role("button",name="Import or configure reference sheet").click()
        page.evaluate("""() => {
            const pristine=File.prototype.text;
            File.prototype.text=function(){
                if(this.name!=='held.json')return pristine.call(this);
                File.prototype.text=pristine;
                return new Promise(resolve=>{
                    window.releaseHeld=()=>resolve(pristine.call(this));
                    document.documentElement.dataset.swapReadHeld='yes';
                });
            };
        }""")
        page.locator("#mode").select_option("manifest")
        _,manifest=fixture(HELD,"never-apply",5,30,True)
        page.locator("#json").set_input_files(dict(name="held.json",mimeType="application/json",buffer=manifest))
        page.locator("#apply").click()
        expect(page.locator("html")).to_have_attribute("data-swap-read-held","yes")
        expect(page.locator("#apply")).to_be_disabled()
        page.locator("#swap-sides").evaluate("b=>b.click()")
        expect(page.locator("#clip-a")).to_have_value("fine-rev")
        page.keyboard.press("Escape")
        expect(page.locator("#importer")).not_to_be_visible()
        swap.click()
        page.evaluate("() => window.releaseHeld()")
        expect(page.locator("#apply")).to_be_enabled()
        expect(page.locator("#clip-a")).to_have_value("fine-ref")
        assert plan(page,folder/"after-cancel.json")==initial
        assert page.locator("#shelf-asset").inner_text()==shelf
        print("PASS exact playback pause and canceled in-flight import after swap")
        page.locator("#scrub").fill("1")
        page.locator("#edit-a").click()
        expect(page.locator("#frame-editor")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#frame-editor")).not_to_be_visible()
        swap.click()
        assert rgba(page,"a")==B and rgba(page,"b")==A
        assert plan(page,folder/"after-editor.json")==reverse(initial)
        assert not errors and not any(r.startswith(("http:","https:")) for r in requests),(errors,requests)
        mobile=browser.new_page(viewport={"width":320,"height":568},is_mobile=True,has_touch=True,device_scale_factor=1)
        mobile.goto(uri)
        tap=mobile.get_by_role("button",name="Swap reference A and revision B")
        tap.tap()
        assert tap.bounding_box()["height"]>=44
        assert mobile.evaluate("document.documentElement.scrollWidth<=innerWidth")
        expect(mobile.locator('[aria-label="Reference sprite"] .file-name')).to_have_text("lantern-fox-b.png")
        if args.screens:mobile.locator("#compare").screenshot(path=args.screens/"swap-320.png")
        print("PASS disposed frame editor, retained colored pixels, 320px touch and offline behavior")
        browser.close()


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary")
    ap.add_argument("--html",type=Path,default=ROOT/"web"/"index.html")
    ap.add_argument("--screens",type=Path)
    args=ap.parse_args()
    if args.screens:args.screens.mkdir(parents=True,exist_ok=True)
    run(args)
