"""Keep an A/B wipe's relative split while inspecting consecutive poses offline."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from frame_wipe import CLEAR, GREEN, GOLD, RED, BLUE, expected, manifest, png, raw

ROOT = Path(__file__).resolve().parents[1]


def ribbon(widths, palette):
    """Original strip with transparent notches, frame-specific colors and varying native widths."""
    rects, colors = [], []
    for n, width in enumerate(widths):
        rects.append(dict(x=len(colors), y=0, w=width, h=3))
        colors.extend([[palette[(n + x + y) % len(palette)] for y in range(3)] for x in range(width)])
    return png(len(colors), 3, lambda x, y: colors[x][y]), rects, colors


def run(html, binary):
    a = ribbon([9, 2, 4, 3, 9], [RED, GOLD, CLEAR])
    b = ribbon([9, 2, 5, 3, 9, 9], [BLUE, CLEAR, GREEN])
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=binary, args=["--disable-gpu"])
        for width in (320, 1280):
            page = browser.new_page(viewport={"width": width, "height": 680})
            issues = []
            page.on("pageerror", lambda e: issues.append(str(e)))
            page.on("request", lambda r: issues.append(r.url) if r.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
            page.goto(html.resolve().as_uri())
            op, slider = page.locator("#wipe-open"), page.locator("#wipe-position")

            def inspect(frame):
                page.locator("#scrub").fill(str(frame))
                op.press("Enter")
                expect(page.locator("#wipe-context")).to_contain_text(f"Frame {frame} ·")

            def dismiss():
                page.keyboard.press("Escape")
                expect(op).to_be_focused()

            for side, art in (("reference", a), ("revision", b)):
                manifest(page, side, side + "-ribbon.png", *art[:2])
            inspect(1)
            expect(slider).to_have_value("5")  # New pair: midpoint rounded to the source grid.
            slider.press("Home")
            slider.press("ArrowRight")
            slider.press("ArrowRight")
            dismiss()
            # 2/9 rounds to 0/2; merely opening that narrow pose must not erase 2/9.
            for frame, cut in ((2, 0), (3, None), (6, None), (8, None), (4, 1), (5, 2)):
                inspect(frame)
                if cut is None:
                    expect(slider).to_be_hidden()
                    expect(page.locator("#wipe-reason")).to_contain_text({3: "Frame sizes differ", 6: "No source frame in A.", 8: "No source frame in A and B."}[frame])
                else:
                    expect(slider).to_have_value(str(cut))
                    r, s = a[1][frame-1], b[1][frame-1]
                    rows = [[a[2][r["x"]+x][y] if x < cut else b[2][s["x"]+x][y] for x in range(r["w"])] for y in range(3)]
                    assert raw(page)["rows"] == expected(rows), (width, frame, cut)
                dismiss()
            inspect(1)
            # Pointer-selected cuts are remembered too. Do not infer selection from a redraw.
            box = page.locator("#wipe-image").bounding_box()
            page.mouse.click(box["x"] + box["width"]*7/9, box["y"] + box["height"]/2)
            expect(slider).to_have_value("7")
            dismiss()
            inspect(5)
            expect(slider).to_have_value("7")
            dismiss()
            # Reversing roles and replacing artwork (even same filename/key) start a new view.
            page.locator("#swap-sides").click()
            inspect(1)
            expect(slider).to_have_value("5")
            slider.press("End")
            dismiss()
            inspect(2)
            expect(slider).to_have_attribute("aria-valuetext", "Only reference A")
            dismiss()
            manifest(page, "revision", "reference-ribbon.png", *b[:2])
            inspect(1)
            expect(slider).to_have_value("5")
            dismiss()
            # A new animation in just one slot also resets the divider.
            page.locator("#reset").click()
            inspect(1)
            slider.press("Home")
            dismiss()
            inspect(2)
            expect(slider).to_have_attribute("aria-valuetext", "Only revision B")
            dismiss()
            page.locator("#clip-b").select_option("idle")
            inspect(1)
            expect(slider).to_have_value("32")
            dismiss()
            assert not issues, issues
            page.close()
            print(f"PASS {width}px: exact RGBA, gap/mismatch, rounded width round-trip, pointer/keys, new pair, Escape focus, offline")
        print("Chromium", browser.version)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, default=ROOT / "web/index.html")
    parser.add_argument("--binary")
    args = parser.parse_args()
    run(args.html, args.binary)
