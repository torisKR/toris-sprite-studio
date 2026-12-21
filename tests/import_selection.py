"""Optional Chromium test: python tests/import_selection.py [--binary PATH] [--html PATH]."""
import argparse
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'examples' / 'lantern-fox'


def open_chooser(page, selector, keyboard=True):
    picker = page.locator(selector)
    with page.expect_file_chooser() as chooser:
        if keyboard:
            picker.focus()
            page.keyboard.press('Enter')
        else:
            picker.click()
    return chooser.value


def upload(page, selector, name, data, mime):
    open_chooser(page, selector).set_files({'name': name, 'mimeType': mime, 'buffer': data})


def manifest_bytes(clip, count, side='b'):
    sample = json.loads((FIXTURES / f'lantern-fox-{side}.json').read_text())
    rows = {clip: sample['frame_layout']['rows']['walk'][:count]}
    return json.dumps({'game_input': sample['game_input'], 'frame_layout': {'rows': rows}}).encode()


def manifest(page, filename, clip, count, side='b'):
    upload(page, '#json', filename, manifest_bytes(clip, count, side), 'application/json')

def hold_manifest_read(page, name):
    # Gate one actual browser read; the controller and dialog run unmodified.
    page.evaluate("""name => {
        const original = File.prototype.text;
        File.prototype.text = function () {
            if (this.name !== name) return original.call(this);
            File.prototype.text = original;
            return new Promise((resolve, reject) => {
                window.finishRead = () => original.call(this).then(resolve, reject);
                document.documentElement.dataset.readHeld = "yes";
            });
        };
    }""", name)


def hold_png_decode(page):
    # Validation (worker or fallback) completes normally. Delay assigning only
    # the next local object URL to its real <img>; release really decodes it.
    page.evaluate("""() => {
        const proto = HTMLImageElement.prototype;
        const original = Object.getOwnPropertyDescriptor(proto, "src");
        Object.defineProperty(proto, "src", {...original, set(value) {
            if (!value.startsWith("blob:")) return original.set.call(this, value);
            Object.defineProperty(proto, "src", original);
            window.finishRead = () => original.set.call(this, value);
            document.documentElement.dataset.readHeld = "yes";
        }});
    }""")


def start_read(page):
    page.locator('#apply').click()
    expect(page.locator("html")).to_have_attribute("data-read-held", "yes")
    expect(page.locator('#apply')).to_be_disabled()


def finish_read(page):
    page.evaluate("() => {const finish = window.finishRead; delete window.finishRead; finish();}")
    expect(page.locator('#apply')).to_be_enabled()


def open_import(page, side):
    page.get_by_role('button', name=f'Import or configure {side} sheet').click()
    expect(page.locator('#importer')).to_be_visible()


def changed_manifest(page):
    open_import(page, 'revision')
    hold_manifest_read(page, 'first.json')
    manifest(page, 'first.json', 'first-pose', 2)
    start_read(page)
    manifest(page, 'chosen.json', 'chosen-pose', 3)
    expect(page.locator('#json')).to_be_focused()
    finish_read(page)
    # The visibly replaced manifest must not silently bind the old clip to B.
    expect(page.locator('#importer')).to_be_visible()
    expect(page.locator('#import-status')).to_contain_text('Choose Apply layout')
    expect(page.locator('#json')).to_be_focused()
    expect(page.locator('#clip-b')).to_have_value('walk')
    expect(page.locator('#shelf-asset option')).to_have_count(2)
    expect(page.locator('#import-err')).to_be_empty()
    expect(page.locator('#mismatch-box')).to_be_hidden()
    expect(page.locator('#apply')).to_be_enabled()
    page.locator('#apply').click()
    expect(page.locator('#importer')).to_be_hidden()
    expect(page.locator('#clip-b')).to_have_value('chosen-pose')
    expect(page.locator('#meta-b')).to_have_text('3 frames')
    expect(page.locator('#shelf-asset option')).to_have_count(3)
    with page.expect_download() as download:
        page.locator('#export').click()
    saved = json.loads(download.value.path().read_text())['assets'][1]
    assert (saved['state'], saved['frames'], saved['layout']) == ('chosen-pose', 3, 'sprite-gen')


def observe_chooser_cancel(picker):
    picker.evaluate("""input => {
        input.addEventListener('cancel', event => {
            input.dataset.chooserCanceled = String(event.isTrusted);
        }, {once: true});
    }""")


def chooser_open_before_read_finishes(page, outcome):
    # A real chooser is opened, but no new FileList is supplied until after the
    # earlier read settles. Event ordering, not a fast file replacement, matters.
    with tempfile.TemporaryDirectory() as tmp:
        first = Path(tmp) / 'first.json'
        first.write_bytes(manifest_bytes('first-pose', 2))
        chosen = Path(tmp) / 'chosen.json'
        chosen.write_bytes(manifest_bytes('chosen-pose', 3))
        open_import(page, 'revision')
        hold_manifest_read(page, first.name)
        open_chooser(page, '#json').set_files(first)
        start_read(page)

        picker = page.locator('#json')
        observe_chooser_cancel(picker)
        chooser = open_chooser(page, '#json', keyboard=outcome == 'replace')
        expect(picker).to_be_focused()
        finish_read(page)
        expect(page.locator('#importer')).to_be_visible()
        expect(page.locator('#clip-b')).to_have_value('walk')
        expect(page.locator('#shelf-asset option')).to_have_count(2)
        expect(picker).to_be_focused()

        if outcome == 'replace':
            chooser.set_files(chosen)
        else:
            chooser.set_files(first)
            # Reselecting the same path is a no-change chooser outcome.
            expect(picker).to_have_attribute('data-chooser-canceled', 'true')
        assert page.locator('#json').evaluate('(input) => input.files[0]?.name') == (
            chosen.name if outcome == 'replace' else first.name)
        expect(picker).to_be_focused()
        expect(page.locator('#import-status')).to_contain_text('Choose Apply layout')
        expect(page.locator('#import-err')).to_be_empty()
        expect(page.locator('#apply')).to_be_enabled()

        page.locator('#apply').click()
        expect(page.locator('#importer')).to_be_hidden()
        expect(page.locator('#clip-b')).to_have_value('chosen-pose' if outcome == 'replace' else 'first-pose')
        expect(page.locator('#shelf-asset option')).to_have_count(3)


def dismiss_chooser_during_png_read(page):
    open_import(page, 'reference')
    picker = page.locator('#png')
    first = FIXTURES / 'lantern-fox-b.png'
    picker.set_input_files(first)
    hold_png_decode(page)
    start_read(page)
    observe_chooser_cancel(picker)

    # Chromium itself cancels this native chooser. Playwright's set_files([])
    # would instead clear the existing file and synthesize input/change.
    client = page.context.new_cdp_session(page)
    try:
        opened = []
        client.on('Page.fileChooserOpened', lambda event: opened.append(event))
        client.send('Page.enable')
        client.send('Page.setInterceptFileChooserDialog', {'enabled': True, 'cancel': True})
        picker.focus()
        page.keyboard.press('Enter')
        expect(picker).to_have_attribute('data-chooser-canceled', 'true')
        assert len(opened) == 1
    finally:
        client.detach()

    finish_read(page)
    expect(page.locator('#importer')).to_be_visible()
    expect(picker).to_be_focused()
    assert picker.evaluate('(input) => input.files[0]?.name') == first.name
    expect(page.locator('.sheet .file-name').first).to_have_text('lantern-fox-a.png')
    expect(page.locator('#shelf-asset option')).to_have_count(2)
    expect(page.locator('#import-status')).to_contain_text('Choose Apply layout')
    page.locator('#apply').click()
    expect(page.locator('#importer')).to_be_hidden()
    expect(page.locator('.sheet .file-name').first).to_have_text(first.name)
    expect(page.locator('#shelf-asset option')).to_have_count(3)


def changed_png_or_grid(page, edit_png):
    open_import(page, 'reference')
    hold_png_decode(page)
    png_a = (FIXTURES / 'lantern-fox-a.png').read_bytes()
    upload(page, '#png', 'first.png', png_a, 'image/png')
    page.locator('#cols').fill('2')
    start_read(page)
    if edit_png:
        png_b = (FIXTURES / 'lantern-fox-b.png').read_bytes()
        upload(page, '#png', 'chosen.png', png_b, 'image/png')
    else:
        page.locator('#cols').fill('6')
    expect(page.locator('#import-status')).to_contain_text('Waiting for its file read')
    finish_read(page)
    expect(page.locator('#importer')).to_be_visible()
    expect(page.locator('.sheet .file-name').first).to_have_text('lantern-fox-a.png')
    expect(page.locator('#shelf-asset option')).to_have_count(2)
    expect(page.locator('#import-err')).to_be_empty()
    page.locator('#apply').click()
    expect(page.locator('#importer')).to_be_hidden()
    expect(page.locator('.sheet .file-name').first).to_have_text('chosen.png' if edit_png else 'first.png')
    expect(page.locator('#meta-a')).to_have_text('2 frames' if edit_png else '6 frames')
    # Native cell width reflects the chosen PNG and grid, not just its filename.
    expect(page.locator('#pos-a')).to_contain_text('256×128' if edit_png else '64×128')
    expect(page.locator('#shelf-asset option')).to_have_count(3)


def stale_error_after_reopen(page):
    open_import(page, 'revision')
    hold_manifest_read(page, 'invalid.json')
    upload(page, '#json', 'invalid.json', b'not valid JSON', 'application/json')
    start_read(page)
    page.keyboard.press('Escape')
    open_import(page, 'reference')
    expect(page.locator('#import-status')).to_contain_text('previous file read')
    manifest(page, 'correction.json', 'new-reference', 4, side='a')
    finish_read(page)
    expect(page.locator('#importer')).to_be_visible()
    expect(page.locator('#dialog-title')).to_have_text('Import reference A')
    expect(page.locator('#import-err')).to_be_empty()
    expect(page.locator('#mismatch-box')).to_be_hidden()
    expect(page.locator('#shelf-asset option')).to_have_count(2)
    page.locator('#apply').click()
    expect(page.locator('#clip-a')).to_have_value('new-reference')
    expect(page.locator('#clip-b')).to_have_value('walk')


def keyboard_apply_return(page):
    # Slot identity belongs to the role, even after swapping the original art.
    page.locator('#swap-sides').click()
    for side, slot in [('reference', 'a'), ('revision', 'b')]:
        opener = page.get_by_role('button', name=f'Import or configure {side} sheet')
        opener.focus()
        page.keyboard.press('Enter')
        page.locator('#apply').focus()
        page.keyboard.press('Enter')
        expect(page.locator('#importer')).to_be_hidden()
        expect(opener).to_be_focused()
        page.keyboard.press('Tab')
        expect(page.locator(f'#clip-{slot}')).to_be_focused()
        opener.focus()
        page.keyboard.press('Enter')
        page.keyboard.press('Escape')
        expect(opener).to_be_focused()

    # Some pointer interactions do not focus the clicked opener. Keep native
    # return to a still-connected control rather than forcing focus to a slot.
    page.locator('#target').focus()
    opener.evaluate("el => el.addEventListener('mousedown', e => e.preventDefault(), {once:true})")
    opener.click()
    page.locator('#apply').click()
    expect(page.locator('#target')).to_be_focused()


def keyboard_validation_focus(page):
    open_import(page, 'revision')
    for moved in (False, True):
        name = f'invalid-{moved}.json'
        hold_manifest_read(page, name)
        upload(page, '#json', name, b'not JSON', 'application/json')
        page.locator('#apply').focus()
        page.keyboard.press('Enter')
        expect(page.locator('html')).to_have_attribute('data-read-held', 'yes')
        expect(page.locator('#apply')).to_be_disabled()
        if moved:
            page.locator('#json').focus()
        else:
            # Repeated keyboard activation while reading cannot submit twice.
            page.keyboard.press('Enter')
            expect(page.locator('#apply')).to_be_focused()
            expect(page.locator('#import-err')).to_be_empty()
        finish_read(page)
        expect(page.locator('#importer')).to_be_visible()
        expect(page.locator('#import-err')).to_have_text('Manifest is not valid JSON.')
        expect(page.locator('#json' if moved else '#apply')).to_be_focused()
        expect(page.locator('#shelf-asset option')).to_have_count(2)
        page.locator('html').evaluate('el => delete el.dataset.readHeld')
    page.keyboard.press('Escape')
    expect(page.get_by_role('button', name='Import or configure revision sheet')).to_be_focused()


def gallery_grid_return(page):
    # An unpaired gallery PNG opens the same importer, but its opener is the
    # persistent Browse folder control, not the assignment button in a hidden dialog.
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / 'project'
        project.mkdir()
        (project / 'tile.png').write_bytes((FIXTURES / 'lantern-fox-a.png').read_bytes())
        browse = page.get_by_role('button', name='Browse folder')
        for accept in (False, True):
            browse.focus()
            page.keyboard.press('Enter')
            if not accept:
                page.locator('#gallery-folder').set_input_files(project)
            tile = page.get_by_role('button', name='Select tile.png', exact=False)
            tile.focus()
            page.keyboard.press('Shift+Enter')
            page.keyboard.press('Enter')
            expect(page.locator('#importer')).to_be_visible()
            page.locator('#apply' if accept else '#cancel').focus()
            page.keyboard.press('Enter')
            expect(page.locator('#importer')).to_be_hidden()
            expect(browse).to_be_focused()
        page.keyboard.press('Tab')
        expect(page.locator('#shot-open')).to_be_focused()



def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--binary')
    parser.add_argument('--html', type=Path, default=ROOT / 'web' / 'index.html')
    parser.add_argument('--without-worker', action='store_true')
    args = parser.parse_args()
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=args.binary, args=['--disable-gpu'])
        for test in [keyboard_apply_return, keyboard_validation_focus, gallery_grid_return, changed_manifest,
                     lambda p: chooser_open_before_read_finishes(p, 'replace'),
                     dismiss_chooser_during_png_read,
                     lambda p: chooser_open_before_read_finishes(p, 'same-file'),
                     lambda p: changed_png_or_grid(p, True),
                     lambda p: changed_png_or_grid(p, False), stale_error_after_reopen]:
            page = browser.new_page(viewport={'width': 390, 'height': 844})
            if args.without_worker:
                page.add_init_script("window.Worker = undefined;")
            page.set_default_timeout(4000)
            # Keep native-picker interception enabled across consecutive
            # selections, except when the cancellation test manages CDP itself.
            if test is not dismiss_chooser_during_png_read:
                page.on('filechooser', lambda _: None)
            errors, external = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: external.append(r.url) if r.url.startswith(('http:', 'https:', 'ws:', 'wss:')) else None)
            page.goto(args.html.resolve().as_uri())
            page.wait_for_selector('#cv-b')
            test(page)
            assert not errors and not external, (errors, external)
            page.close()
        browser.close()
    print('PASS: keyboard import, validation and gallery focus return; pending chooser replacement/dismissal/same file, changed manifest/PNG/grid, stale error, exact retry, no network.')


if __name__ == '__main__':
    run()
