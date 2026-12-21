"""Offline screenshot packaging regression: python tests/screenshot_pack.py [--binary PATH] [--html PATH]."""
import argparse
import io
import struct
import tempfile
import zipfile
from pathlib import Path

from PIL import Image, PngImagePlugin
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def sample(fmt, size, color, rotated=False):
    data = io.BytesIO()
    exif = Image.Exif()
    if rotated:
        exif[274] = 6
    image = Image.new("RGB", size, color)
    if fmt == "JPEG":
        image.save(data, fmt, exif=exif)
    else:
        info = PngImagePlugin.PngInfo()
        info.add_text("fixture", "local-data" * 61000)  # crosses the ZIP reader’s chunk boundary
        image.save(data, fmt, pnginfo=info)
    return data.getvalue()


def check_selection_recovery(browser, html, image):
    # Real focus changes when the browser's file chooser returns, not a synthetic change event.
    # Twelve rows put the queue footer far below the picker on both small and large screens.
    fixtures = [{"name": f"shot-{i}.png", "mimeType": "image/png", "buffer": image} for i in range(12)]
    broken = {"name": "broken-shot.png", "mimeType": "image/png", "buffer": b"not a picture"}
    for width, height, mobile in [(320, 568, True), (960, 720, False)]:
        page = browser.new_page(viewport={"width": width, "height": height}, has_touch=mobile, is_mobile=mobile)
        page.set_default_timeout(4000)
        errors, remote, choosers = [], [], []
        page.on("filechooser", lambda chooser: choosers.append(chooser))  # keep interception active between consecutive retries
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:", "https:")) else None)
        page.goto(html.resolve().as_uri())
        opener = page.get_by_role("button", name="Screenshot pack", exact=True)
        opener.focus(); page.keyboard.press("Enter"); page.keyboard.press("Tab")
        dialog = page.get_by_role("dialog", name="Screenshot pack")
        picker = dialog.get_by_label("Add screenshots")
        selection = dialog.get_by_role("status", name="Screenshot selection")
        rows = dialog.get_by_role("listitem")
        target = dialog.get_by_label("Compare with a store screenshot size")
        expect(picker).to_be_focused()

        def choose(files, tap=False):
            with page.expect_file_chooser() as event:
                if tap:
                    picker.tap()
                else:
                    page.keyboard.press("Enter")
            event.value.set_files(files)

        def visible_at_picker():
            assert selection.evaluate("""e => {
              const s=e.getBoundingClientRect(), p=document.querySelector('#shot-files').getBoundingClientRect(),
                d=e.closest('dialog').getBoundingClientRect();
              return p.top>=d.top && p.bottom<=s.top && s.bottom<=d.bottom && s.top>=0 && s.bottom<=innerHeight;
            }"""), "The picker and its feedback must be visible together without scrolling."

        choose(fixtures, tap=mobile)
        expect(selection).to_have_text("Added 12 screenshots.")
        expect(rows).to_have_count(12); expect(picker).to_be_focused(); visible_at_picker()
        # Atomic rejection must leave the old queue and an existing prepared ZIP usable.
        dialog.get_by_role("button", name="Prepare ZIP").click()
        download = dialog.get_by_role("link", name="Download ZIP")
        expect(download).to_be_focused()
        old_url = download.get_attribute("href")
        expect(picker).to_be_enabled()
        picker.focus(); expect(picker).to_be_focused()
        choose([fixtures[0], broken])
        expect(selection).to_contain_text("broken-shot.png"); expect(selection).to_contain_text("No files")
        expect(rows).to_have_count(12); expect(picker).to_be_focused(); visible_at_picker()
        assert download.get_attribute("href") == old_url
        choose(fixtures[:9])  # 21 total: synchronous rejection should be reported at the same place.
        expect(selection).to_contain_text("20 screenshots"); visible_at_picker(); expect(picker).to_be_focused()
        choose([{**broken, "buffer": image}])  # retry under the same name using Enter, without refocusing
        expect(selection).to_have_text("Added 1 screenshot.")
        expect(rows).to_have_count(13); expect(download).not_to_be_visible(); expect(picker).to_be_focused()

        # If the user tabs to another control during a delayed read, completion must not pull focus back.
        page.evaluate("""() => {
          const read=Blob.prototype.arrayBuffer;
          Blob.prototype.arrayBuffer=function(){
            if(this.size!==8)return read.call(this); Blob.prototype.arrayBuffer=read;
            return new Promise(resolve=>{window.finishSelectionRead=()=>resolve(read.call(this));});
          };
        }""")
        choose(fixtures[:1])
        page.wait_for_function("typeof window.finishSelectionRead==='function'")
        page.keyboard.press("Tab"); expect(target).to_be_focused()
        page.evaluate("window.finishSelectionRead()")
        expect(rows).to_have_count(14); expect(target).to_be_focused()
        page.keyboard.press("Escape"); expect(opener).to_be_focused()
        opener.click(); expect(selection).to_be_empty(); expect(rows).to_have_count(14)
        assert len(choosers) == 5
        assert not errors, errors
        assert not remote, remote
        page.close()


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary")
    ap.add_argument("--html", type=Path, default=ROOT / "web/index.html")
    args = ap.parse_args()
    one = sample("PNG", (31, 47), "teal")
    two = sample("JPEG", (53, 29), "orange", rotated=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 375, "height": 812})
        page.set_default_timeout(4000)
        errors, remote = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:", "https:")) else None)
        page.goto(args.html.resolve().as_uri())
        expect(page.locator("#cv-b")).to_be_visible()
        opener = page.get_by_role("button", name="Screenshot pack", exact=True)
        opener.focus(); page.keyboard.press("Enter")
        dialog = page.get_by_role("dialog", name="Screenshot pack")
        expect(dialog).to_be_visible()
        picker = dialog.get_by_label("Add screenshots")
        prepare = dialog.get_by_role("button", name="Prepare ZIP")
        download = dialog.get_by_role("link", name="Download ZIP")
        rows = dialog.get_by_role("listitem")
        status = dialog.get_by_role("status", name="Screenshot selection")
        expect(prepare).to_be_disabled()
        picker.set_input_files([
            {"name": "첫 장.png", "mimeType": "image/png", "buffer": one},
            {"name": "cover.jpg", "mimeType": "image/jpeg", "buffer": two},
            {"name": "cover.jpg", "mimeType": "image/jpeg", "buffer": two}])
        expect(rows).to_have_count(3)
        expect(rows.nth(0)).to_contain_text("31 × 47")
        expect(rows.nth(1)).to_contain_text("29 × 53")
        assert dialog.evaluate("(d) => d.scrollWidth <= d.clientWidth")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        up = rows.nth(1).get_by_role("button", name="Move earlier", exact=False)
        up.focus(); page.keyboard.press("Enter")
        expect(rows.nth(0)).to_contain_text("cover.jpg")
        expect(rows.nth(0).get_by_role("button", name="Move later", exact=False)).to_be_focused()
        before = page.locator("#counter").inner_text()
        page.keyboard.press("ArrowRight")
        assert page.locator("#counter").inner_text() == before
        prepare.click(); expect(download).to_be_visible()
        with page.expect_download() as event:
            download.focus(); page.keyboard.press("Enter")
        archive = Path(tmp) / "pack.zip"
        assert event.value.suggested_filename == "screenshot-pack.zip"
        event.value.save_as(archive)
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            assert z.namelist() == ["01-cover.jpg", "02-첫-장.png", "03-cover.jpg"], z.namelist()
            assert [z.read(n) for n in z.namelist()] == [two, one, two]
        rows.nth(2).get_by_role("button", name="Remove", exact=False).click()
        expect(rows).to_have_count(2); expect(download).not_to_be_visible()
        picker.set_input_files([{"name":"ok.png", "mimeType":"image/png", "buffer":one},
                                {"name":"broken.png", "mimeType":"image/png", "buffer":b"not an image"}])
        expect(status).to_contain_text("broken.png")
        expect(rows).to_have_count(2)
        # Advise about dimensions before the browser is asked to decode.
        head = two.index(b'\xff\xc0')
        oversized = two[:head+5] + struct.pack(">HH", 16000, 16000) + two[head+9:]
        picker.set_input_files({"name":"large.jpg", "mimeType":"image/jpeg", "buffer":oversized})
        expect(status).to_contain_text("16 megapixels")
        expect(rows).to_have_count(2)
        # Normal keyboard dismissal returns the user to the same place without losing selections.
        page.keyboard.press("Escape")
        expect(opener).to_be_focused()
        opener.click(); expect(rows).to_have_count(2)
        # FileList limits are checked before decode; no real user files are used.
        page.evaluate("""() => {const i=document.querySelector('#shot-files'),d=new DataTransfer();
          for(let n=0;n<20;n++)d.items.add(new File(['x'],'small.png'));
          i.files=d.files;i.dispatchEvent(new Event('change'));}""")
        expect(status).to_contain_text("20 screenshots"); expect(rows).to_have_count(2)
        page.evaluate("""() => {const i=document.querySelector('#shot-files'),d=new DataTransfer();
          const sixteen=new Blob([new Uint8Array(16*1024*1024)]);
          d.items.add(new File([sixteen,'x'],'over.png'));i.files=d.files;i.dispatchEvent(new Event('change'));}""")
        expect(status).to_contain_text("each file"); expect(rows).to_have_count(2)
        page.evaluate("""() => {const i=document.querySelector('#shot-files'),d=new DataTransfer();
          const b=new Blob([new Uint8Array(16*1024*1024)]);
          for(let n=0;n<4;n++)d.items.add(new File([b],'large-'+n+'.png'));
          i.files=d.files;i.dispatchEvent(new Event('change'));}""")
        expect(status).to_contain_text("64 MiB"); expect(rows).to_have_count(2)
        # A stale valid import must not append after close/reopen.
        page.evaluate("""() => {
          const real=Blob.prototype.arrayBuffer; let unblock;
          window.nextRead=new Promise(ok=>unblock=ok);
          Blob.prototype.arrayBuffer=function(){
            if(this.size!==8)return real.call(this);
            Blob.prototype.arrayBuffer=real;
            return new Promise(resolve=>{window.resumeRead=()=>resolve(real.call(this));unblock();});
          };}""")
        picker.set_input_files({"name":"stale.png","mimeType":"image/png","buffer":one})
        page.evaluate("window.nextRead"); dialog.get_by_role("button",name="Close",exact=True).click()
        opener.click(); page.evaluate("window.resumeRead()")
        # Append a path-like name as a new selection, then assert neither traversal nor stale bytes occur.
        picker.set_input_files({"name":"..\\\\screens\\\\bad 名?.png","mimeType":"image/png","buffer":one})
        expect(rows).to_have_count(3)
        prepare.click(); expect(download).to_be_visible()
        with page.expect_download() as event: download.click()
        event.value.save_as(archive)
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            assert z.namelist() == ["01-cover.jpg", "02-첫-장.png", "03-bad-名.png"]
            assert z.read(z.namelist()[-1]) == one
        # Closing the dialog also invalidates in-flight packaging. A fresh click works afterwards.
        page.evaluate("""() => {
          const real=Blob.prototype.arrayBuffer;let ready;
          window.nextPack=new Promise(ok=>ready=ok);
          Blob.prototype.arrayBuffer=function(){Blob.prototype.arrayBuffer=real;
            return new Promise(resolve=>{window.resumePack=()=>resolve(real.call(this));ready();});};}""")
        prepare.click(); page.evaluate("window.nextPack")
        page.keyboard.press("Escape"); opener.click(); page.evaluate("window.resumePack()")
        expect(download).not_to_be_visible()
        prepare.click(); expect(download).to_be_visible()
        for _ in range(3): rows.first.get_by_role("button",name="Remove",exact=False).click()
        expect(picker).to_be_focused();expect(prepare).to_be_disabled();expect(download).not_to_be_visible()
        page.keyboard.press("Escape")
        assert not errors, errors
        assert not remote, remote
        recovery_image = io.BytesIO()
        Image.new("RGB", (31, 47), "teal").save(recovery_image, "PNG")
        check_selection_recovery(browser, args.html, recovery_image.getvalue())
        browser.close()
    print("PASS: offline PNG/JPEG, EXIF display dimensions, keyboard ordering/focus, duplicate names, "
          "exact source bytes in ZIP, edit invalidation, atomic rejection, file/byte/pixel bounds, cancellation, safe names, multi-chunk ZIP, visible selection feedback, keyboard retry and mobile layout.")


if __name__ == "__main__":
    run()
