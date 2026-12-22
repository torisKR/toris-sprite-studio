"""Regression: replacing an active sheet forgotten from the shelf uses the retained-image budget.

Run: python tests/session_image_budget.py [--studio review.html] [--binary /path/to/chromium]
"""
import argparse
import struct
import zlib
from contextlib import closing
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def png(w, h, rgba):
    """Small compressed file, an actual uniform 8-bit RGBA image."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    compressor = zlib.compressobj()
    row = b"\0" + bytes(rgba) * w
    data = b"".join(compressor.compress(row) for _ in range(h)) + compressor.flush()
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">2I5B", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", data) + chunk(b"IEND", b""))


def compare(page, studio):
    errors, network = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: network.append(req.url)
            if req.url.startswith(("http:", "https:")) else None)
    page.goto(studio)
    shelf = page.locator("#shelf-asset")
    info = page.locator("#shelf-info")
    names = page.locator("#stages .sheet .file-name")
    importer = page.locator("#importer")

    def remove(name):
        options = shelf.locator("option").all_text_contents()
        matches = [label for label in options if label.endswith(" · " + name)]
        assert len(matches) == 1, (name, options)
        shelf.select_option(label=matches[0])
        page.locator("#forget").click()

    def choose(side, name, data):
        page.locator("#import-" + side).click()
        page.locator("#png").set_input_files(dict(name=name, mimeType="image/png", buffer=data))
        page.locator("#mode").select_option("grid")
        page.locator("#cols").fill("1")
        page.locator("#rows").fill("1")
        page.locator("#used").fill("")
        page.locator("#apply").click()

    def expect_assets(a, b):
        expect(names).to_have_text([a, b], timeout=15000)

    # Clear demo shelf entries, not active slots. Initial active dimensions are
    # small enough to allow importing both large test sheets with the old code.
    expect(info).to_have_text("2 / 16 sheets · resets on close")
    expect_assets("lantern-fox-a.png", "lantern-fox-b.png")
    remove("lantern-fox-a.png")
    remove("lantern-fox-b.png")
    expect(info).to_have_text("0 / 16 sheets · resets on close")

    # Each PNG is <= 16 megapixels; both total 32,777,216 pixels (< 32 Mi pixels).
    choose("a", "large-a.png", png(4096, 4096, (255, 0, 0, 255)))
    expect(importer).not_to_be_visible(timeout=15000)
    expect_assets("large-a.png", "lantern-fox-b.png")
    choose("b", "large-b.png", png(4000, 4000, (0, 255, 0, 255)))
    expect(importer).not_to_be_visible(timeout=15000)
    expect_assets("large-a.png", "large-b.png")
    expect(info).to_have_text("2 / 16 sheets · resets on close")

    replacement = png(1024, 1024, (0, 0, 255, 255))
    # Retaining the old A on the shelf really does exceed the budget after
    # importing the candidate. The failed request must not evict or replace it.
    choose("a", "small-a.png", replacement)
    expect(page.locator("#import-err")).to_contain_text("Session image budget reached", timeout=15000)
    expect(importer).to_be_visible()
    expect_assets("large-a.png", "large-b.png")
    expect(info).to_have_text("2 / 16 sheets · resets on close")
    page.locator("#cancel").click()
    expect(importer).not_to_be_visible()

    # Remove old A from shelf. It still occupies A, but the next import will
    # release it. The retained budget is now 17,048,576 pixels (well below cap).
    remove("large-a.png")
    expect(info).to_have_text("1 / 16 sheets · resets on close")
    expect_assets("large-a.png", "large-b.png")
    choose("a", "small-a.png", replacement)
    expect(importer).not_to_be_visible(timeout=15000)
    expect_assets("small-a.png", "large-b.png")
    expect(info).to_have_text("2 / 16 sheets · resets on close")
    assert [label.split(" · ", 1)[1] for label in shelf.locator("option").all_text_contents()] == [
        "large-b.png", "small-a.png"]
    assert not errors and not network, (errors, network)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary")
    parser.add_argument("--without-worker", action="store_true")
    parser.add_argument("--studio", type=Path, default=ROOT / "web" / "index.html")
    args = parser.parse_args()
    with sync_playwright() as runtime, closing(runtime.chromium.launch(executable_path=args.binary)) as browser:
        with closing(browser.new_page(viewport=dict(width=1024, height=760))) as page:
            if args.without_worker:
                page.add_init_script("window.Worker=undefined")
            compare(page, args.studio.resolve().as_uri())
        mode = "without worker" if args.without_worker else "with worker"
        print(f"PASS: Chromium {browser.version} ({mode}) · retained sheet blocks over-budget import; forgotten active sheet can be replaced.")


if __name__ == "__main__":
    run()
