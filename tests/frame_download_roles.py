"""A/B fixture exports must not give different artwork the same download name."""
import argparse
import io
import json
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from frame_editor import ROOT, non_idat, png, upload


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary")
    parser.add_argument("--html", type=Path, default=ROOT / "web/index.html")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        top = Path(tmp)
        project = top / "secret-project"
        dims, tile, cut = (8, 4), (4, 4), (4, 0, 8, 4)
        revisions = {}
        for branch, seed in (("baseline-private", 17), ("candidate-private", 73)):
            folder = project / branch
            folder.mkdir(parents=True)
            src, rgba = png(*dims, seed)
            (folder / "hero.png").write_bytes(src)
            (folder / "layout.json").write_text(json.dumps({"game_input": "hero.png",
                "frame_layout": {"rows": {"walk": [
                    {"x": 0, "y": 0, "w": 4, "h": 4}, {"x": 4, "y": 0, "w": 4, "h": 4}]}}}))
            revisions[branch] = (src, Image.frombytes("RGBA", dims, rgba))
        browser = pw.chromium.launch(executable_path=args.binary)
        page = browser.new_page(accept_downloads=True)
        errors, remote = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda req: remote.append(req.url) if req.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
        page.goto(args.html.resolve().as_uri())
        browse = page.get_by_role("button", name="Browse folder")
        browse.click()
        page.locator("#gallery-folder").set_input_files(project)
        expect(page.locator("#catalog-summary")).to_contain_text("2 ready clips")
        for side, branch in zip("AB", revisions):
            if not page.locator("#gallery").is_visible():
                browse.click()
            page.get_by_role("button", name=f"Select walk · {project.name}/{branch}/hero.png", exact=True).click()
            page.get_by_role("button", name=f"Assign selected clip to {side}").click()
            expect(page.locator("#gallery")).not_to_be_visible()

        mismatches = []
        def capture(trigger, expected_name, expected_pixels):
            with page.expect_download() as event:
                trigger.click()
            dl = event.value
            label = dl.suggested_filename
            payload = Path(dl.path()).read_bytes()
            with Image.open(io.BytesIO(payload)) as image:
                assert image.mode == "RGBA" and image.size == expected_pixels.size
                assert image.tobytes() == expected_pixels.tobytes(), label
                assert 0 in image.getchannel("A").tobytes()
            assert len(label.encode("utf-8")) <= 255
            assert all(part not in label for part in (project.name, *revisions))
            if label != expected_name:
                mismatches.append((expected_name, label))
            return payload

        def export_pair(side, branch, role, stem="hero", key="walk", frame=2):
            src, pixels = revisions[branch]
            page.locator("#edit-" + side.lower()).click()
            page.get_by_role("button", name="Prepare original PNG").click()
            name = f"{stem}.{key}.frame-{frame}" + (f".{role}" if role else "")
            crop = pixels.crop(cut) if frame == 2 else pixels
            capture(page.get_by_role("link", name="Download original PNG"), name+".png", crop)
            patch, rgba = png(*crop.size, seed=31 if side == "A" else 92)
            upload(page.locator("#frame-file"), "pose.png", patch)
            edited = pixels.copy()
            edited.paste(Image.frombytes("RGBA", crop.size, rgba), cut if frame == 2 else (0, 0))
            result = capture(page.get_by_role("button", name="Download edited sheet"), name+".edited.png", edited)
            assert non_idat(result) == non_idat(src)
            page.get_by_role("button", name="Close", exact=True).click()

        page.get_by_role("button", name="Revision frame 2", exact=True).click()
        first, second = revisions
        export_pair("A", first, "A")
        export_pair("B", second, "B")
        # Labels name the currently reviewed role, never a hidden directory nor the old side.
        page.get_by_role("button", name="Swap reference A and revision B").click()
        export_pair("A", second, "A")
        export_pair("B", first, "B")
        # Noncolliding names keep their existing spelling; downloaded files leave both sources intact.
        page.get_by_role("button", name="Import or configure revision sheet").click()
        upload(page.locator("#png"), "distinct.png", revisions[first][0])
        page.locator("#mode").select_option("grid")
        page.locator("#apply").click()
        expect(page.locator("#importer")).not_to_be_visible()
        export_pair("B", first, "", "distinct", "grid", 1)
        assert all((project / branch / "hero.png").read_bytes() == src for branch, (src, _) in revisions.items())
        assert not errors and not remote, (errors, remote)
        browser.close()
        assert not mismatches, f"Names mismatched (expected, downloaded): {mismatches}"
    print("PASS: 10 real original/edited PNG downloads, native RGBA, A/B and swap, original metadata, unchanged sources and ordinary names; offline.")


if __name__ == "__main__":
    run()
