"""Exercise exact-name A/B matching through the local Studio workbench."""
import argparse
import json
import struct
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
LONG = "별" * 105 + " / study"
A = {"walk": 3, "idle": 2, "달빛": 4, LONG: 1, "A only": 2, "Rise": 1}
B = {"idle": 5, "B only": 3, "달빛": 2, "walk": 4, LONG: 1, "rise": 1}


def payload(data, name, kind):
    return {"name": name, "mimeType": kind, "buffer": data}


def atlas(states, seed):
    """Original colored 2×2-pixel cells; each input has the same basename."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    colors, rows, meta, first = [], {}, {}, {}
    for k, (name, count) in enumerate(states.items()):
        first[name] = (seed, 15 + 18 * k, 75 + k, 255)
        rows[name] = []
        for j in range(count):
            rows[name].append(dict(x=2 * len(colors), y=0, w=2, h=2))
            colors.append((seed, 15 + 18 * k, 75 + k + j, 255))
        meta[name] = dict(frames=count, fps=8 + k, loop=bool(k % 2))
    width = len(colors) * 2
    row = b"".join(bytes(c) * 2 for c in colors)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", width, 2, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress((b"\0" + row) * 2)) + chunk(b"IEND", b""))
    m = {"game_input":"atlas.png", "frame_layout":{"rows":rows}, "animation":{"rows":meta}}
    return png, json.dumps(m, ensure_ascii=False).encode(), first


def put(page, side, states, seed):
    png, metadata, first = atlas(states, seed)
    page.get_by_role("button", name="Import or configure " + ("reference" if side=="a" else "revision") + " sheet").click()
    page.locator("#png").set_input_files(payload(png, "atlas.png", "image/png"))
    page.locator("#mode").select_option("manifest")
    page.locator("#json").set_input_files(payload(metadata, side + ".json", "application/json"))
    page.locator("#apply").click()
    expect(page.locator("#importer")).not_to_be_visible()
    return first


def plan(page):
    with page.expect_download() as download:
        page.get_by_role("button", name="Export plan").click()
    return json.loads(Path(download.value.path()).read_text())


def sample(page, side):
    return tuple(page.locator("#cv-" + side).evaluate(
        "c=>[...c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data]"))


def check(page):
    common = page.get_by_role("combobox", name="Compare same clip")
    expect(common).to_have_count(1, timeout=1600)
    expect(common).to_have_value("walk")
    note = page.locator("#clip-pair-note")
    ca, cb = page.locator("#clip-a"), page.locator("#clip-b")
    fa, fb = put(page, "a", A, 31), put(page, "b", B, 183)
    assert common.locator("option:not(:disabled)").all_text_contents() == ["walk", "idle", "달빛", LONG]
    if page.viewport_size["width"] == 320:
        rail = page.locator("#tracks")

        def first_frames_visible():
            return rail.evaluate("""r => {
                const bounds = r.getBoundingClientRect();
                const first = [...r.querySelectorAll('.thumb.selected[data-index="0"]')];
                return first.length === 2 && first.every(b => {
                    const box = b.getBoundingClientRect();
                    const label = b.parentElement.firstElementChild.getBoundingClientRect();
                    return box.left >= label.right - 1 && box.right <= bounds.right + 1;
                });
            }""")

        for selector, name in ((ca, "idle"), (common, "달빛")):
            selector.focus()
            rail.evaluate("r => r.scrollLeft = r.scrollWidth")
            expect(page.locator("#counter")).to_have_text("1 / 12")
            assert not first_frames_visible(), "the test must pan frame 1 out of view"
            selector.select_option(name)
            expect(page.locator("#counter")).to_have_text("1 / 12")
            expect(selector).to_be_focused()
            assert first_frames_visible(), f"new clip {name} did not reveal frame 1"

    ca.select_option("A only"); cb.select_option("B only")
    expect(common).to_have_value("")
    expect(note).to_contain_text("Different clips"); expect(note).to_contain_text("A only"); expect(note).to_contain_text("B only")
    page.locator("#fps").fill("19"); page.locator("#target").fill("31")
    separate = plan(page)
    assert [a["state"] for a in separate["assets"]] == ["A only", "B only"]
    shelf = page.locator("#shelf-asset").inner_text()
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-pressed", "true")
    # Keyboard-only change: from the placeholder, Home activates the first eligible name.
    common.focus(); common.press("Home")
    expect(common).to_be_focused(); expect(common).to_have_value("walk")
    expect(ca).to_have_value("walk"); expect(cb).to_have_value("walk")
    expect(page.locator("#play")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#counter")).to_have_text("1 / 31")
    # Neither previously selected clip exists in the other sheet, but a third common clip does.
    ca.select_option("A only"); cb.select_option("B only"); page.locator("#fps").fill("19")
    page.locator("#scrub").fill("17")
    common.select_option("달빛")
    expect(page.locator("#counter")).to_have_text("1 / 31"); expect(note).not_to_contain_text("Different clips")
    assert sample(page,"a")==fa["달빛"] and sample(page,"b")==fb["달빛"]
    paired = plan(page)
    assert paired["target_frames"]==separate["target_frames"]==31 and paired["fps"]==separate["fps"]==19
    assert [(x["side"],x["file"],x["state"],x["frames"],x["source_fps"]) for x in paired["assets"]] == [
        ("a","atlas.png","달빛",4,10), ("b","atlas.png","달빛",2,10)]
    assert page.locator("#shelf-asset").inner_text() == shelf
    ca.select_option("Rise"); cb.select_option("rise")
    expect(common).to_have_value(""); expect(note).to_contain_text("Different clips")
    assert "Rise" not in common.locator("option").all_text_contents() and "rise" not in common.locator("option").all_text_contents()
    page.get_by_role("button", name="Swap reference A and revision B").click()
    expect(ca).to_have_value("rise"); expect(cb).to_have_value("Rise")
    common.select_option(LONG)
    expect(ca).to_have_value(LONG); expect(cb).to_have_value(LONG)
    expect(page.locator("#stage-scale")).to_be_enabled()
    box=common.bounding_box()
    assert box["height"]>=44 and box["x"]+box["width"]<=page.viewport_size["width"]+1
    ca.select_option("B only")
    expect(cb).to_have_value(LONG)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    put(page,"a",{"land":1, "fall":3},64)
    expect(common).to_be_disabled(); expect(note).to_contain_text("No exact names")
    expect(cb).to_have_value(LONG)
    # Grid is a geometry label, never a named state match.
    page.get_by_role("button",name="Import or configure reference sheet").click()
    page.locator("#mode").select_option("grid"); page.locator("#apply").click()
    expect(page.locator("#importer")).not_to_be_visible()
    expect(common).to_be_hidden()
    assert plan(page)["assets"][0]["layout"] == "grid"
    page.locator("#reset").click()
    expect(common).to_have_value("walk"); expect(common).to_be_enabled()


def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--html",type=Path,default=ROOT/"web"/"index.html")
    p.add_argument("--binary")
    p.add_argument("--without-worker",action="store_true")
    args=p.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.binary,args=["--disable-gpu"])
        for width in (320,1280):
            page=browser.new_page(viewport={"width":width,"height":800})
            if args.without_worker:
                page.add_init_script("window.Worker=undefined")
            errors, external=[], []
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda r:external.append(r.url) if r.url.startswith(("http:","https:","ws:","wss:")) else None)
            page.goto(args.html.resolve().as_uri())
            page.wait_for_selector("#clip-b")
            check(page)
            assert not errors and not external,(errors,external)
            page.close()
            print(f"PASS {width}px: independent, exact shared and no-match choices, native keyboard, same-name sources, real PNG pixels and JSON, scope and offline checks")
        browser.close()

if __name__=="__main__":
    run()
