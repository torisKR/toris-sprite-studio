"""Offline screenshot-size advice through the real editor and a downloaded archive.

python tests/screenshot_sizes.py --binary /path/to/chrome [--html generated-studio.html]
"""
import argparse
import io
import tempfile
import zipfile
from pathlib import Path
from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def jpeg(name, size, rotate=False):
    data = io.BytesIO()
    exif = Image.Exif()
    if rotate:
        exif[274] = 6
    Image.new("RGB", size, "#468678").save(data, format="JPEG", exif=exif)
    return {"name": name + ".jpg", "mimeType": "image/jpeg", "buffer": data.getvalue()}


def verify_zip(page, download, destination, fixtures):
    with page.expect_download() as event:
        download.click()
    event.value.save_as(destination)
    with zipfile.ZipFile(destination) as z:
        assert z.testzip() is None
        assert z.namelist() == [f"{i:02}-{f['name']}" for i, f in enumerate(fixtures, 1)]
        assert [z.read(n) for n in z.namelist()] == [f["buffer"] for f in fixtures]


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary")
    ap.add_argument("--html", type=Path, default=ROOT / "web/index.html")
    args = ap.parse_args()
    # Include both orientations, edge-adjacent pixel sizes and an EXIF-rotated original.
    fixtures = [jpeg(str(i), dims, i == 3) for i, dims in enumerate([
        (1000, 2000), (2001, 1000), (1000, 2300), (1000, 2301), (319, 320),
        (320, 320), (3840, 1920), (3841, 2000), (1320, 2868), (2778, 1284),
        (2064, 2752), (2732, 2048), (2736, 1260), (1290, 2796), (1242, 2688),
    ])]
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 320, "height": 568})
        remote, errors = [], []
        page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:", "https:")) else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.html.resolve().as_uri())
        opener = page.get_by_role("button", name="Screenshot pack", exact=True)
        opener.click()
        dialog = page.get_by_role("dialog", name="Screenshot pack")
        picker = dialog.get_by_label("Add screenshots")
        target = dialog.get_by_label("Compare with a store screenshot size")
        summary = dialog.locator("#shot-check-summary")
        rows = dialog.get_by_role("listitem")
        results = rows.locator(".check-result")
        assert target.input_value() == ""
        expect(summary).to_be_hidden()
        target.select_option("playPhone")
        expect(summary).to_contain_text("Add 2 more")
        picker.set_input_files(fixtures[:1])
        expect(summary).to_contain_text("Add 1 more")
        picker.set_input_files(fixtures[1:8])
        expect(summary).to_contain_text("Within count range")
        expect(summary).to_contain_text("3 match · 2 to review · 3 outside")
        picker.set_input_files(fixtures[8:])
        expect(results).to_have_count(len(fixtures))
        expect(summary).to_contain_text("Remove 7")
        assert [results.nth(i).get_attribute("data-level") for i in range(9)] == [
            "match", "review", "review", "outside", "outside", "match", "match", "outside", "review"]
        expect(rows.nth(3)).to_contain_text("2301 × 1000")
        dialog.get_by_text("What this checks", exact=True).click()
        expect(dialog.locator("#shot-play-notes")).to_contain_text("recommendation")
        assert dialog.evaluate("(d)=>d.scrollWidth<=d.clientWidth")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

        def levels():
            return [r.get_attribute("data-level") for r in results.all()]

        for profile, matches in [
            ("iphoneIsland", {8, 12, 13}), ("iphoneFace", {9, 14}), ("ipad13", {10, 11})
        ]:
            target.select_option(profile)
            expect(summary).to_contain_text("Remove 5")
            assert {i for i, value in enumerate(levels()) if value == "match"} == matches
            expect(dialog.locator("#shot-sources-apple")).to_be_visible()
            expect(dialog.locator("#shot-sources-play")).to_be_hidden()

        # A switch is advisory; never repack/invalidate a prepared ZIP just to change the label.
        target.select_option("playPhone")
        prepare = dialog.get_by_role("button", name="Prepare ZIP")
        download = dialog.get_by_role("link", name="Download ZIP")
        prepare.click()
        expect(download).to_be_visible()
        original_url = download.get_attribute("href")
        target.select_option("")
        expect(summary).to_be_hidden()
        expect(results).to_have_count(0)
        target.select_option("iphoneIsland")
        assert download.get_attribute("href") == original_url
        verify_zip(page, download, Path(tmp) / "pack.zip", fixtures)

        # Reorder then remove: result follows the file, count/summary recalculate.
        rows.nth(8).get_by_role("button", name="Move earlier", exact=False).click()
        expect(rows.nth(7)).to_contain_text("8.jpg")
        expect(results.nth(7)).to_have_attribute("data-level", "match")
        rows.nth(7).get_by_role("button", name="Remove", exact=False).click()
        expect(summary).to_contain_text("2 match")
        expect(summary).to_contain_text("Remove 4")
        for _ in range(4):
            rows.last.get_by_role("button", name="Remove", exact=False).click()
        expect(summary).to_contain_text("Queue: 10")
        expect(summary).to_contain_text("Within count range")
        for _ in range(9):
            rows.last.get_by_role("button", name="Remove", exact=False).click()
        expect(summary).to_contain_text("Queue: 1")
        expect(summary).to_contain_text("Within count range")
        page.keyboard.press("Escape")
        expect(opener).to_be_focused()
        opener.click()
        assert target.input_value() == "iphoneIsland"
        expect(summary).to_contain_text("Queue: 1")
        page.reload()
        opener.click()
        assert target.input_value() == ""
        expect(rows).to_have_count(0)

        # A separate medium profile uses the same count guidance as other Apple sets.
        target.select_option(label="App Store · iPhone, medium Dynamic Island")
        expect(summary).to_contain_text("Queue: 0 of 1–10 screenshots")
        expect(summary).to_contain_text("Add 1 more")
        expect(dialog.locator("#shot-check-target")).to_contain_text("large Face ID screenshots are scaled")
        expect(dialog.locator("#shot-check-target")).to_contain_text("1179 × 2556 / 1206 × 2622")
        medium = [jpeg(name, dims) for name, dims in [
            ("exact-a-portrait", (1179, 2556)), ("exact-a-landscape", (2556, 1179)),
            ("exact-b-portrait", (1206, 2622)), ("exact-b-landscape", (2622, 1206)),
            ("miss-a-portrait", (1178, 2556)), ("miss-a-landscape", (2556, 1180)),
            ("miss-b-portrait", (1206, 2621)), ("miss-b-landscape", (2623, 1206)),
            ("mixed-pair", (1179, 2622)), ("large-island", (1320, 2868)),
        ]]
        picker.set_input_files(medium)
        expect(results).to_have_count(len(medium))
        assert levels() == ["match"] * 4 + ["outside"] * 6
        expect(summary).to_contain_text("4 match · 0 to review · 6 outside")
        expect(summary).to_contain_text("Within count range")
        target.select_option("iphoneIsland")
        assert levels() == ["outside"] * 9 + ["match"]
        expect(dialog.locator("#shot-check-target")).not_to_contain_text("scaled")
        prepare.click()
        expect(download).to_be_visible()
        prepared_url = download.get_attribute("href")
        target.select_option("iphoneIslandMedium")
        assert download.get_attribute("href") == prepared_url
        verify_zip(page, download, Path(tmp) / "medium.zip", medium)
        assert not remote, remote
        assert not errors, errors
        browser.close()
    print("PASS: target profiles, per-file ratio and edge boundaries, count, EXIF, order, "
          "scope/help, 320px layout, zero network, original ZIP and tab lifetime.")


if __name__ == "__main__":
    run()
