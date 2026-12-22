"""Test local timeline keyboard review. Optional: --binary PATH --html CLI_OUTPUT.html."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary")
    ap.add_argument("--html", type=Path, default=ROOT / "web/index.html")
    args = ap.parse_args()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        for width in (1280, 320):
            page = browser.new_page(viewport={"width": width, "height": 780})
            errors, requests = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: requests.append(r.url))
            page.goto(args.html.resolve().as_uri())
            expect(page.locator("#cv-b")).to_be_visible()
            reference = page.get_by_role("toolbar", name="Reference frames")
            revision = page.get_by_role("toolbar", name="Revision frames")
            scrub = page.get_by_role("slider", name="Scrub")
            play = page.locator("#play")
            counter = page.locator("#counter")

            # One physical play/pause press is one toggle, regardless of key repeat.
            # Native Space on a focused button still activates on release, not keydown.
            def hold(key, during, released):
                states = []
                for _ in range(4):
                    page.keyboard.down(key)
                    states.append(play.get_attribute("aria-pressed") == "true")
                page.keyboard.up(key)
                assert states == [during] * 4, (key, states)
                expect(play).to_have_attribute("aria-pressed", str(released).lower())

            outside = page.get_by_role("heading", name="Sprite comparison")
            outside.click()
            hold("Space", True, True)
            expect(counter).not_to_have_text("1 / 12")
            hold("Space", False, False)
            page.get_by_role("button", name="Previous frame").click()
            page.keyboard.press("Tab")
            expect(play).to_be_focused()
            hold("Enter", True, True)
            hold("Enter", False, False)
            hold("Space", False, True)
            hold("Space", True, False)

            # Unlike a toggle, holding a frame-step key should keep advancing.
            scrub.fill("1")
            outside.click()
            for key, positions in [("ArrowRight", [2, 3, 4, 5]), ("ArrowLeft", [4, 3, 2, 1])]:
                for pos in positions:
                    page.keyboard.down(key)
                    expect(scrub).to_have_value(str(pos))
                page.keyboard.up(key)

            # The built-in B sheet has 16 real cells (8 x 2). Reconfigure it through
            # the importer to exercise a real pose on both sides of a track page.
            page.get_by_role("button", name="Import or configure revision sheet").click()
            page.locator("#mode").select_option("grid")
            for control, value in [("cols", "8"), ("rows", "2"), ("used", "16")]:
                page.locator("#" + control).fill(value)
            page.locator("#apply").click()
            expect(page.locator("#importer")).not_to_be_visible()
            expect(page.locator("#meta-b")).to_contain_text("16 frames")
            page.locator("#target").fill("24")

            def button(side, pos):
                role, limit = ("Reference", 6) if side == "A" else ("Revision", 16)
                name = f"{role} frame {pos}" + (", missing source" if pos > limit else "")
                return (reference if side == "A" else revision).get_by_role("button", name=name, exact=True)

            def position(side, pos, total=24):
                expect(page.locator("#counter")).to_have_text(f"{pos} / {total}")
                expect(button(side, pos)).to_be_focused()
                for track, which in [(reference, "A"), (revision, "B")]:
                    expect(track.locator('button[tabindex="0"]')).to_have_count(1)
                    expect(button(which, pos)).to_have_attribute("aria-pressed", "true")
                    expect(button(which, pos)).to_have_attribute("tabindex", "0")

            # Tab order uses the selected pose in each track, not every thumbnail.
            page.get_by_role("button", name="Next frame").focus()
            page.keyboard.press("Tab")
            position("A", 1)
            page.keyboard.press("ArrowLeft")
            position("A", 1)
            page.keyboard.press("ArrowRight")
            position("A", 2)
            page.keyboard.press("Tab")
            position("B", 2)
            page.keyboard.press("Tab")
            expect(scrub).to_be_focused()
            page.keyboard.press("ArrowRight")
            expect(scrub).to_be_focused()
            expect(scrub).to_have_value("3")
            page.keyboard.press("Shift+Tab")
            position("B", 3)

            # On a small screen the rail scrolls, not the page width. A focused
            # button must be fully visible on both forward and backward steps,
            # including the part of the rail covered by its sticky A/B label.
            if width == 320:
                for key in ["ArrowRight"] * 10 + ["ArrowLeft"] * 12:
                    page.keyboard.press(key)
                    assert page.evaluate("""() => {
                        const b=document.activeElement, box=b.getBoundingClientRect();
                        const rail=document.getElementById("tracks").getBoundingClientRect();
                        const label=b.parentElement.querySelector(".track-key").getBoundingClientRect();
                        return box.left>=Math.max(label.right,rail.left)-1 && box.right<=rail.right+1
                            && document.documentElement.scrollWidth<=innerWidth;
                    }""")

            # Pointer selection and key navigation share the playhead and the side.
            button("B", 12).click()
            page.keyboard.press("ArrowRight")
            position("B", 13)
            expect(page.locator("#cv-b")).to_have_attribute("aria-label", "Revision: grid frame 13")
            expect(page.locator("#no-a")).to_be_visible()
            page.keyboard.press("ArrowLeft")
            position("B", 12)
            page.keyboard.press("End")
            position("B", 24)
            expect(page.locator("#no-b")).to_be_visible()
            page.keyboard.press("ArrowRight")
            position("B", 24)
            page.keyboard.press("Shift+Tab")
            position("A", 24)
            page.keyboard.press("Home")
            position("A", 1)
            page.keyboard.press("Space")
            position("A", 1)
            expect(page.locator("#play")).to_have_attribute("aria-pressed", "false")

            # Playback may run while its transport or the slider has focus, but
            # must stop before it can leave focus on a previous (or removed) pose.
            page.locator("#fps").fill("4")
            play.press("Enter")
            expect(play).to_have_attribute("aria-pressed", "true")
            expect(counter).not_to_have_text("1 / 24")
            page.keyboard.press("Tab")  # Next frame
            page.keyboard.press("Tab")  # Reference's current thumbnail
            expect(play).to_have_attribute("aria-pressed", "false")
            held = int(counter.inner_text().split()[0])
            position("A", held)
            page.wait_for_timeout(600)  # More than two real playback intervals.
            position("A", held)
            page.keyboard.press("ArrowRight")
            position("A", held + 1)

            page.locator("#fps").fill("2")
            scrub.fill("11")
            play.press("Enter")
            expect(play).to_have_attribute("aria-pressed", "true")
            scrub.focus()
            expect(play).to_have_attribute("aria-pressed", "true")
            page.keyboard.press("Shift+Tab")  # From the slider to Revision.
            expect(play).to_have_attribute("aria-pressed", "false")
            held = int(counter.inner_text().split()[0])
            assert held < 13  # Focus entered before the old page would be removed.
            position("B", held)
            page.wait_for_timeout(1150)  # Playback would cross frame 13 by now.
            position("B", held)

            # A browser may activate a clicked button without moving focus first.
            play.evaluate("control => control.click()")
            expect(play).to_be_focused()
            expect(play).to_have_attribute("aria-pressed", "true")
            page.wait_for_function('() => Number(document.getElementById("scrub").value) >= 13', timeout=5000)
            expect(play).to_be_focused()
            play.press("Enter")
            expect(play).to_have_attribute("aria-pressed", "false")

            # Simulate a browser whose pointer activates buttons without focusing them.
            # Only take fallback focus from another thumbnail, not an unrelated input.
            def click_without_focus(control):
                control.evaluate('el => el.addEventListener("mousedown", e => e.preventDefault(), {once:true})')
                control.click()

            scrub.fill("1")
            button("A", 1).focus()
            click_without_focus(button("B", 6))
            position("B", 6)
            page.keyboard.press("ArrowRight")
            position("B", 7)

            previous = page.get_by_role("button", name="Previous frame")
            following = page.get_by_role("button", name="Next frame")
            scrub.fill("12")
            button("B", 12).focus()
            click_without_focus(following)
            expect(counter).to_have_text("13 / 24")
            expect(following).to_be_focused()
            following.press("Enter")
            expect(counter).to_have_text("14 / 24")
            scrub.fill("13")
            button("B", 13).focus()
            click_without_focus(previous)
            expect(counter).to_have_text("12 / 24")
            expect(previous).to_be_focused()

            scrub.focus()
            click_without_focus(button("B", 8))
            expect(counter).to_have_text("8 / 24")
            expect(scrub).to_be_focused()
            click_without_focus(following)
            expect(counter).to_have_text("9 / 24")
            expect(scrub).to_be_focused()

            # The paged timeline jumps over thousands of planning slots without
            # mounting all of them or trapping Tab at the last frame.
            page.locator("#target").fill("4096")
            scrub.fill("1")
            button("A", 1).click()
            page.keyboard.press("End")
            position("A", 4096, 4096)
            assert page.locator("#tracks button").count() <= 24
            page.keyboard.press("Home")
            position("A", 1, 4096)
            page.keyboard.press("Shift+Tab")
            expect(page.get_by_role("button", name="Next frame")).to_be_focused()

            # Shortcuts belong to their track, not the modal or another form control.
            page.get_by_role("button", name="Browse folder").click()
            search = page.locator("#catalog-search")
            search.fill("fox")
            search.press("Home")
            search.press("ArrowRight")
            expect(search).to_be_focused()
            assert search.evaluate("input => input.selectionStart") == 1
            expect(page.locator("#counter")).to_have_text("1 / 4096")
            page.get_by_role("button", name="Close gallery").click()
            expect(page.locator("#gallery")).not_to_be_visible()
            assert not errors, errors
            assert not any(url.startswith(("https:", "http:", "ws:", "wss:")) for url in requests), requests
            page.close()
        print(f"PASS: Chromium {browser.version}, both widths: held transport keys, timeline focus during playback, linked selection, real and missing frames, 12/13, bounds, 4,096 slots, Tab exit, native slider and Space, offline.")
        browser.close()


if __name__ == "__main__":
    run()
