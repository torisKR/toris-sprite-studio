"""The Load demo action must obey the shared retained decoded-image budget.

Run: python tests/demo_image_budget.py [--studio review.html] [--without-worker]
"""
import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from session_image_budget import png


ROOT = Path(__file__).resolve().parents[1]
DEMO_NAMES = ["lantern-fox-a.png", "lantern-fox-b.png"]
NAMES = ["large-a.png", "large-b.png"]
COLORS = [(210, 45, 80, 255), (45, 125, 210, 255)]


def assets(page, expected):
    expect(page.locator("#stages .sheet .file-name")).to_have_text(expected, timeout=15000)


def shelf_names(page):
    return [label.split(" · ", 1)[1]
            for label in page.locator("#shelf-asset option").all_text_contents()]


def forget(page, name):
    labels = page.locator("#shelf-asset option").all_text_contents()
    matches = [label for label in labels if label.endswith(" · " + name)]
    assert len(matches) == 1, labels
    page.locator("#shelf-asset").select_option(label=matches[0])
    page.locator("#forget").click()


def load_large(page, height_b):
    for side, name, height, color in zip(("a", "b"), NAMES, (4096, height_b), COLORS):
        page.locator("#import-" + side).click()
        data = png(4096, height, color)
        page.locator("#png").set_input_files(dict(name=name, mimeType="image/png", buffer=data))
        page.locator("#mode").select_option("grid")
        page.locator("#cols").fill("2")
        page.locator("#rows").fill("1")
        page.locator("#used").fill("")
        page.locator("#apply").click()
        expect(page.locator("#importer")).not_to_be_visible(timeout=15000)
    assets(page, NAMES)


def plan(page):
    with page.expect_download() as dl:
        page.locator("#export").click()
    return json.loads(Path(dl.value.path()).read_text())


def colors(page):
    return [page.locator(f"#cv-{side}").evaluate(
        '(c) => [...c.getContext("2d").getImageData(0, 0, 1, 1).data]')
        for side in ("a", "b")]


def reset_must_respect_full_shelf(page):
    # Demo images are no longer retained by the shelf. Both imported sheets
    # individually obey the 16 megapixel limit; together they exactly reach
    # 32 Mi pixels. Loading two new demo images would exceed the total budget.
    for name in DEMO_NAMES:
        forget(page, name)
    load_large(page, 4096)
    assert shelf_names(page) == NAMES
    page.locator("#target").fill("7")
    page.locator("#fps").fill("18")
    page.locator("#next").click()
    expect(page.locator("#scrub")).to_have_value("2")
    before = plan(page)
    before_colors = colors(page)
    assert before_colors == list(map(list, COLORS))
    select = page.locator("#shelf-asset").input_value()

    page.locator("#reset").click()
    expect(page.locator("#msg")).to_contain_text("Loading the demo would exceed", timeout=15000)
    assets(page, NAMES)
    expect(page.locator("#target")).to_have_value("7")
    expect(page.locator("#fps")).to_have_value("18")
    expect(page.locator("#scrub")).to_have_value("2")
    expect(page.locator("#swap-sides")).to_be_enabled()
    expect(page.locator("#shelf-asset")).to_have_value(select)
    assert plan(page) == before
    assert colors(page) == before_colors
    assert shelf_names(page) == NAMES

    # Remove just one shelf entry. Its active slot remains visible until the
    # successful reset; replacing both active slots can now release it.
    forget(page, NAMES[0])
    assets(page, NAMES)
    assert colors(page) == before_colors
    page.locator("#reset").click()
    assets(page, DEMO_NAMES)
    expect(page.locator("#target")).to_have_value("12")
    expect(page.locator("#fps")).to_have_value("12")
    assert shelf_names(page) == [NAMES[1]]
    page.locator("#load-a").click()
    assets(page, [NAMES[1], DEMO_NAMES[1]])
    assert colors(page)[0] == list(COLORS[1])


def reuse_retained_demo_images_at_exact_budget(page):
    # The two demo sheets are 384x128 and 512x128 = 114,688 pixels. This
    # pair of imported sheets plus those retained demos exactly reaches
    # 33,554,432 pixels. Reusing the same decoded demo images costs no extra.
    assert 4096 * (4096 + 4068) + (384 + 512) * 128 == 33554432
    load_large(page, 4068)
    assert shelf_names(page) == DEMO_NAMES + NAMES
    page.locator("#reset").click()
    assets(page, DEMO_NAMES)
    assert shelf_names(page) == DEMO_NAMES + NAMES
    expect(page.locator("#msg")).to_contain_text("Original Lantern Fox demo loaded.")
    page.locator("#shelf-asset").select_option(index=3)
    page.locator("#load-a").click()
    assets(page, [NAMES[1], DEMO_NAMES[1]])
    assert colors(page)[0] == list(COLORS[1])


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary")
    parser.add_argument("--without-worker", action="store_true")
    parser.add_argument("--studio", type=Path, default=ROOT / "web" / "index.html")
    args = parser.parse_args()
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=args.binary)
        for test in (reset_must_respect_full_shelf, reuse_retained_demo_images_at_exact_budget):
            page = browser.new_page(viewport=dict(width=1024, height=760), accept_downloads=True)
            if args.without_worker:
                page.add_init_script("window.Worker=undefined")
            errors, network, workers = [], [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: network.append(req.url)
                    if req.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
            page.on("worker", lambda worker: workers.append(worker))
            page.goto(args.studio.resolve().as_uri())
            assets(page, DEMO_NAMES)
            test(page)
            assert bool(workers) == (not args.without_worker)
            assert not errors and not network, (errors, network)
            page.close()
        mode = "fallback" if args.without_worker else "worker"
        print(f"PASS: Chromium {browser.version} ({mode}) · full-shelf reset refusal, retained plan, "
              "forgotten active recovery and exact-budget reuse of retained demos.")
        browser.close()


if __name__ == "__main__":
    run()
