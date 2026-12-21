"""Verify that two manifests defining the same sheet/clip are distinguishable.

Run: python tests/catalog_sources.py --studio review.html [--binary /path/to/chromium]
Generate review.html with the documented 'sprite-studio studio' command first.
"""
import argparse
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--binary')
    parser.add_argument('--studio', required=True, type=Path)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1] / 'examples' / 'lantern-fox'
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as runner:
        project = Path(tmp) / 'project'
        nested = project / 'art'
        nested.mkdir(parents=True)
        image = (source / 'lantern-fox-b.png').read_bytes()
        (nested / 'sheet.png').write_bytes(image)
        walk = json.loads((source / 'lantern-fox-b.json').read_text())['frame_layout']['rows']['walk']

        def manifest(path, sheet, rows):
            path.write_text(json.dumps({'game_input': sheet, 'frame_layout': {'rows': rows}}))

        # Common first pose, frame count, file, state and manifest basename. Only
        # the authored order of later poses and the manifest directory differ.
        manifest(nested / 'manifest.json', 'sheet.png', {
            'walk': walk, **{f'pose-{n}': walk[:1] for n in range(24)}})
        manifest(project / 'manifest.json', 'art/sheet.png', {'walk': [walk[0], *walk[:0:-1]]})
        browser = runner.chromium.launch(executable_path=args.binary)
        page = browser.new_page(viewport={'width': 320, 'height': 680})
        errors = []
        external = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda req: external.append(req.url) if req.url.startswith(('http:', 'https:')) else None)
        page.goto(args.studio.resolve().as_uri())
        browse = page.get_by_role('button', name='Browse folder')
        browse.click()
        page.locator('#gallery-folder').set_input_files(project)
        expect(page.locator('#catalog-summary')).to_contain_text('26 ready clips')
        sheet = 'project/art/sheet.png'
        base = f'Select walk · {sheet}'
        inner, outer = 'project/art/manifest.json', 'project/manifest.json'

        def pick(path):
            return page.get_by_role('button', name=f'{base} · Manifest: {path}', exact=True)

        expect(page.locator('#catalog-page')).to_have_text('Page 1 / 2')
        expect(pick(inner)).to_be_visible(timeout=2000)
        expect(pick(inner)).to_contain_text(f'Manifest: {inner}')
        expect(page.get_by_role('button', name=f'Select pose-0 · {sheet}', exact=True)).to_be_visible()
        page.get_by_role('button', name='Next page', exact=True).click()
        expect(pick(outer)).to_be_visible()
        page.locator('#catalog-search').fill('walk')
        expect(page.locator('.catalog-card')).to_have_count(2)
        expect(pick(inner)).to_be_visible()
        expect(pick(outer)).to_be_visible()
        assert page.locator('#gallery').evaluate('(el) => el.scrollWidth <= el.clientWidth')

        # Filename search can leave just one result; provenance must still be
        # visible without requiring a second matching result on this page.
        page.locator('#catalog-search').fill(outer)
        expect(page.locator('.catalog-card')).to_have_count(1)
        expect(pick(outer)).to_be_visible()
        pick(outer).focus()
        page.keyboard.press('Shift+Enter')
        expect(page.locator('#catalog-details')).to_contain_text(f'Manifest: {outer}')
        assign_a = page.get_by_role('button', name='Assign selected clip to A')
        expect(assign_a).to_be_focused()
        page.keyboard.press('Enter')
        expect(page.locator('#gallery')).not_to_be_visible()
        browse.click()
        page.locator('#catalog-search').fill('walk')
        expect(page.locator('.catalog-card')).to_have_count(2)
        expect(pick(outer).locator('.catalog-flag')).to_have_text('A')
        expect(pick(inner).locator('.catalog-flag')).to_have_text('')
        pick(inner).click()
        expect(page.locator('#catalog-details')).to_contain_text(f'Manifest: {inner}')
        page.get_by_role('button', name='Assign selected clip to B').click()
        expect(page.locator('#gallery')).not_to_be_visible()
        with page.expect_download() as result:
            page.locator('#export').click()
        report_file = Path(tmp) / 'plan.json'
        result.value.save_as(report_file)
        assets = json.loads(report_file.read_text())['assets']
        assert [(a['sheet_path'], a['manifest_path'], a['state'], a['frames']) for a in assets] == [
            (sheet, outer, 'walk', len(walk)), (sheet, inner, 'walk', len(walk))]
        assert not errors and not external, (errors, external)
        browser.close()
    print('PASS: source identity across pages, search, keyboard, 320px, A/B and exported plan')


if __name__ == '__main__':
    run()
