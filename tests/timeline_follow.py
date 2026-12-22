"""The linked playhead stays visible in an overflowing rail without moving focus or the page."""
import argparse
import struct
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def strip():
    """25 original, distinct two-pixel columns, no downloaded assets."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    row = b"".join(bytes((n * 9, 225 - n * 8, 39 + n * 6, 255)) * 2 for n in range(25))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 50, 3, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + row) * 3)) + chunk(b"IEND", b""))


# A frame is not visible if it sits underneath either sticky track label.
MEASURE = """() => {
    const rail=document.querySelector('#tracks'), r=rail.getBoundingClientRect();
    const cols=[...rail.querySelectorAll('.selected')].map(b=>{
        const box=b.getBoundingClientRect(), label=b.parentNode.firstElementChild.getBoundingClientRect();
        return {frame:1+Number(b.dataset.index),
          shown:label.left>=r.left-1 && label.right<=r.right+1 &&
            box.left>=Math.max(r.left,label.right)-1 && box.right<=r.right+1};
    });
    return {cols, focused:document.activeElement.id, left:rail.scrollLeft,
        pageX:window.scrollX, pageY:window.scrollY};
}"""


def check(page, frame, control):
    expect(page.locator("#counter")).to_have_text(f"{frame} / 25")
    s = page.evaluate(MEASURE)
    assert s["focused"] == control and s["pageX"] == 0, (frame, control, s)
    assert s["cols"] == [{"frame": frame, "shown": True}] * 2, (frame, control, s)
    return s


def session(page, html):
    page.goto(html.resolve().as_uri())
    page.get_by_role("button", name="Import or configure revision sheet").click()
    page.locator("#png").set_input_files(dict(name="colour-strip.png", mimeType="image/png", buffer=strip()))
    page.locator("#mode").select_option("grid")
    page.locator("#cols").fill("25")
    page.locator("#rows").fill("1")
    page.locator("#apply").click()
    expect(page.locator("#meta-b")).to_contain_text("25 frames")
    return page.locator("#scrub")


def run(args):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        for width in (320, 390, 1280):
            page = browser.new_page(viewport={"width": width, "height": 670})
            issues = []
            page.on("pageerror", lambda e: issues.append(str(e)))
            page.on("request", lambda r: issues.append(r.url) if r.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
            scrub = session(page, args.html)

            # Real keyboard steps and page crossings in both directions, including
            # both real frames and missing A frames after the six-pose demo ends.
            for name, frames in (("next", range(2, 26)), ("prev", range(24, 0, -1))):
                page.locator("#" + name).focus()
                for pos in frames:
                    page.keyboard.press("Enter")
                    check(page, pos, name)
            scrub.focus()
            for pos in (12, 13, 24, 25, 23, 14, 2, 10):
                scrub.fill(str(pos))
                check(page, pos, "scrub")
            page.keyboard.press("ArrowRight")
            check(page, 11, "scrub")

            if width == 320:
                # Exercise a wide/narrow layout round trip in one task, before a
                # ResizeObserver can report the intermediate width. The wide
                # layout fits every frame and clamps scrollLeft to zero.
                page.evaluate("""() => new Promise(done => requestAnimationFrame(
                    () => requestAnimationFrame(done)))""")
                narrow_width = page.locator("#tracks").evaluate("r => r.clientWidth")
                widths = page.evaluate("""() => {
                    const rail = document.querySelector('#tracks');
                    const scrub = document.querySelector('#scrub');
                    const prior = rail.style.width;
                    rail.style.width = '1000px';
                    const wide = rail.clientWidth;
                    scrub.value = '12';
                    scrub.dispatchEvent(new Event('input', {bubbles: true}));
                    const widenedScroll = rail.scrollLeft;
                    rail.style.width = prior;
                    return [wide, widenedScroll, rail.clientWidth];
                }""")
                assert widths == [1000, 0, narrow_width], widths
                page.wait_for_function("() => {const s=(" + MEASURE + ")();"
                                       "return s.cols.length===2 && s.cols.every(c=>c.shown)}")
                check(page, 12, "scrub")

                # An explicit selection followed by a manual pan in the same
                # rendering interval must not be corrected at unchanged width.
                page.evaluate("""() => {
                    const rail = document.querySelector('#tracks');
                    const scrub = document.querySelector('#scrub');
                    scrub.value = '11';
                    scrub.dispatchEvent(new Event('input', {bubbles: true}));
                    rail.scrollLeft = 0;
                }""")
                stable_pan = page.locator("#tracks").evaluate(
                    "r => new Promise(done => requestAnimationFrame("
                    "() => requestAnimationFrame(() => done(r.scrollLeft))))"
                )
                assert stable_pan == 0, stable_pan
                expect(page.locator("#counter")).to_have_text("11 / 25")
                assert page.evaluate("document.activeElement.id") == "scrub"
                scrub.fill("10")
                check(page, 10, "scrub")
                scrub.fill("11")
                check(page, 11, "scrub")

                # Real orientation changes must not strand a visible frame either.
                page.set_viewport_size({"width": 1280, "height": 670})
                scrub.fill("12")
                check(page, 12, "scrub")
                page.set_viewport_size({"width": 320, "height": 670})
                page.wait_for_function("() => (" + MEASURE + ")().cols.every(c => c.shown)")
                check(page, 12, "scrub")
                # Let a paused reviewer pan away. Following resumes on the next move.
                rail = page.locator("#tracks")
                def settled_pan():
                    return rail.evaluate("r => new Promise(done => requestAnimationFrame("
                                         "() => requestAnimationFrame(() => done(r.scrollLeft))))")

                rail.evaluate("r => r.scrollLeft=0")
                assert settled_pan() == 0

                # Settings and a role swap rebuild the rail without moving the
                # playhead. Preserve a paused manual pan, including a nonzero one.
                page.locator("#fps").fill("13")
                expect(page.locator("#counter")).to_have_text("12 / 25")
                after_fps = settled_pan()
                assert after_fps == 0, f"FPS edit moved the paused rail from 0 to {after_fps}"

                rail.evaluate("r => r.scrollLeft=37")
                page.locator("#target").fill("24")
                expect(page.locator("#counter")).to_have_text("12 / 25")
                assert settled_pan() == 37, "target edit moved the paused rail"

                swap = page.locator("#swap-sides")
                swap.click()
                expect(page.locator("#meta-a")).to_contain_text("25 frames")
                expect(page.locator("#counter")).to_have_text("12 / 25")
                assert settled_pan() == 37, "swap moved the paused rail"
                swap.click()
                expect(page.locator("#meta-b")).to_contain_text("25 frames")
                assert settled_pan() == 37, "swap back moved the paused rail"

                # A responsive resize explicitly re-reveals the same frame.
                for resized in (390, 320):
                    page.set_viewport_size({"width": resized, "height": 670})
                    page.wait_for_function("() => (" + MEASURE + ")().cols.every(c => c.shown)")
                    check(page, 12, "swap-sides")
                rail.evaluate("r => r.scrollLeft=37")

                scrub.focus()
                scrub.fill("11")
                check(page, 11, "scrub")

            # Playback runs while the document is scrolled away from the rail.
            # Mutations are observed after each real render, rather than sampling
            # arbitrary timeouts or forcing the production clock forward.
            page.locator("#fps").fill("16")
            scrub.fill("5")
            page.locator("#play").click()
            page.evaluate("""() => {
                window.scrollTo(0,0);
                const snapshot = """ + MEASURE + """;
                window.poses=[];
                window.watcher=new MutationObserver(()=>window.poses.push(snapshot()));
                window.watcher.observe(document.querySelector('#counter'),{childList:true});
            }""")
            page.wait_for_function("() => window.poses.some(p=>p.cols[0].frame>=15)", timeout=6000)
            samples = page.evaluate("() => { window.watcher.disconnect();return window.poses; }")
            for s in samples:
                assert s["focused"] == "play" and s["pageX"] == s["pageY"] == 0, s
                assert len(s["cols"]) == 2 and all(c["shown"] for c in s["cols"]), s
            page.locator("#play").click()
            assert not issues, issues
            print(f"PASS {width}px: 48 transport steps, scrub jumps + key, live page crossing, sticky labels and stable focus/page")
            page.close()
        print("Chromium", browser.version)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary")
    parser.add_argument("--html", type=Path, default=ROOT / "web/index.html")
    run(parser.parse_args())
