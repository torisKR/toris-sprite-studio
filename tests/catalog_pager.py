"""Check keyboard focus when a folder-gallery pager disables itself at a boundary."""
import argparse
import json
import struct
import tempfile
import zlib
from datetime import datetime, timezone, timedelta
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def make_project(root):
    # One original, 49-colour horizontal strip, with a distinct named clip per pixel.
    pixels = bytes(channel for i in range(49) for channel in (4*i, 220-i, i+12, 255))
    def chunk(kind, value):
        return (struct.pack(">I", len(value)) + kind + value
                + struct.pack(">I", zlib.crc32(kind + value)))
    (root / "swatches.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 49, 1, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00" + pixels)) + chunk(b"IEND", b""))
    rows = {f"swatch-{i+1:02}": [{"x": i, "y": 0, "w": 1, "h": 1}] for i in range(49)}
    (root / "manifest.json").write_text(json.dumps({
        "game_input": "swatches.png", "frame_layout": {"rows": rows}
    }))


def check(page, studio, project):
    errors, network = [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda req: network.append(req.url) if req.url.startswith(("http:", "https:")) else None)
    page.goto(studio.resolve().as_uri())
    browse = page.get_by_role("button", name="Browse folder")
    browse.focus()
    page.keyboard.press("Enter")
    page.locator("#gallery-folder").set_input_files(str(project))
    counter = page.locator("#catalog-page")
    expect(counter).to_have_text("Page 1 / 3")
    next_page = page.get_by_role("button", name="Next page")
    previous_page = page.get_by_role("button", name="Previous page")
    first_card = page.locator("#catalog-items button").first
    assign_a = page.get_by_role("button", name="Assign selected clip to A")
    assign_b = page.get_by_role("button", name="Assign selected clip to B")

    # Rapid keyboard paging remains possible while the same control still works.
    next_page.focus()
    page.keyboard.press("Enter")
    expect(counter).to_have_text("Page 2 / 3")
    expect(next_page).to_be_focused()
    page.keyboard.press("Space")
    expect(counter).to_have_text("Page 3 / 3")
    expect(next_page).to_be_disabled()
    expect(first_card).to_have_attribute("aria-pressed", "true")
    expect(first_card).to_have_accessible_name("Select swatch-49 · swatches/swatches.png")
    expect(first_card).to_be_focused(timeout=1500)

    # No extra Tab through the catalog to assign that exact last-page clip to B.
    page.keyboard.press("Shift+Enter")
    expect(assign_a).to_be_focused()
    page.keyboard.press("Tab")
    expect(assign_b).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#gallery")).to_be_hidden()
    expect(page.locator("#clip-b")).to_have_value("swatch-49")
    expect(page.locator("#clip-a")).to_have_value("walk")
    pixel = page.locator("#cv-b").evaluate("c=>Array.from(c.getContext('2d').getImageData(0,0,1,1).data)")
    assert pixel == [192, 172, 60, 255], pixel

    browse.focus()
    page.keyboard.press("Enter")
    previous_page.focus()
    page.keyboard.press("Space")
    expect(counter).to_have_text("Page 2 / 3")
    expect(previous_page).to_be_focused()
    page.keyboard.press("Enter")
    expect(counter).to_have_text("Page 1 / 3")
    expect(previous_page).to_be_disabled()
    expect(first_card).to_be_focused()
    expect(first_card).to_have_accessible_name("Select swatch-01 · swatches/swatches.png")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Shift+Enter")
    expect(assign_a).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#gallery")).to_be_hidden()
    expect(page.locator("#clip-a")).to_have_value("swatch-02")
    expect(page.locator("#clip-b")).to_have_value("swatch-49")

    # Normal and non-focusing mouse clicks at the same edge do not jump to a card
    # or steal focus from an already-focused filter.
    browse.click()
    next_page.click()
    next_page.click()
    expect(counter).to_have_text("Page 3 / 3")
    expect(first_card).not_to_be_focused()
    previous_page.click()
    search = page.get_by_role("searchbox")
    search.focus()
    previous_page.evaluate("b=>b.addEventListener('mousedown',e=>e.preventDefault(),{once:true})")
    previous_page.click()
    expect(counter).to_have_text("Page 1 / 3")
    expect(search).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#gallery")).to_be_hidden()
    assert not errors and not network, (errors, network)



def check_filter_focus(page, studio, project):
    page.goto(studio.resolve().as_uri())
    page.get_by_role("button", name="Browse folder").click()
    page.locator("#gallery-folder").set_input_files(str(project))
    expect(page.locator("#catalog-page")).to_have_text("Page 1 / 3")
    search = page.get_by_role("searchbox")
    cards = page.locator("#catalog-items button")

    # Freeze only the browser clock to reliably model fast keyboard navigation
    # during the 120 ms search debounce, rather than relying on machine speed.
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    page.clock.install(time=now)
    page.clock.pause_at(now + timedelta(seconds=1))

    def enter_filter(value, position=0):
        search.fill(value)
        page.keyboard.press("Tab")
        expect(page.locator("#catalog-filter")).to_be_focused()
        page.keyboard.press("Tab")
        for _ in range(position):
            page.keyboard.press("Tab")
        expect(cards.nth(position)).to_be_focused()
        page.clock.run_for(130)

    # Focus a card which stays visible despite the filter.
    enter_filter("swatch-0", position=1)
    expect(cards).to_have_count(9)
    expect(cards.nth(1)).to_be_focused()
    expect(cards.nth(1)).to_have_accessible_name("Select swatch-02 · swatches/swatches.png")

    # If focus was on a card removed by the filter, recover to the selected result.
    enter_filter("swatch-03")
    expect(cards).to_have_count(1)
    expect(cards.first).to_be_focused()
    expect(cards.first).to_have_accessible_name("Select swatch-03 · swatches/swatches.png")
    expect(cards.first).to_have_attribute("aria-pressed", "true")

    enter_filter("not-present")
    expect(cards).to_have_count(0)
    expect(search).to_be_focused()

    # A user still typing must never be pulled out of the search box.
    search.fill("swatch")
    page.clock.run_for(130)
    expect(cards).to_have_count(24)
    expect(search).to_be_focused()

    search.fill("swatch-04")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    expect(cards.first).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(page.locator("#catalog-filter")).to_be_focused()
    page.clock.run_for(130)
    expect(cards).to_have_count(1)
    expect(page.locator("#catalog-filter")).to_be_focused()

    # Pending debounce must also never steal focus after closing the gallery.
    search.fill("swatch-05")
    page.get_by_role("button", name="Close gallery").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#gallery")).to_be_hidden()
    page.clock.run_for(130)
    expect(page.get_by_role("button", name="Browse folder")).to_be_focused()


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--studio", required=True, type=Path)
    parser.add_argument("--binary")
    parser.add_argument("--without-worker", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as runner:
        project = Path(tmp) / "swatches"
        project.mkdir()
        make_project(project)
        browser = runner.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        for width in (1280, 320):
            page = browser.new_page(viewport={"width": width, "height": 740}, offline=True)
            if args.without_worker:
                page.add_init_script("window.Worker=undefined")
            check(page, args.studio, project)
            check_filter_focus(page, args.studio, project)
            page.close()
        browser.close()
    print("PASS: 49 local clips, keyboard forward/back paging at both boundaries, retained middle "
          "pager, exact A/B assignments and B pixels, mouse and debounced filter focus, desktop + narrow.")


if __name__ == "__main__":
    run()
