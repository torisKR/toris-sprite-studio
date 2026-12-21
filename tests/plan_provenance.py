"""Browser regression for source paths in a downloaded comparison plan.

Run: python tests/plan_provenance.py [--studio review.html] [--binary /path/to/chromium]
"""
import argparse
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--binary')
    parser.add_argument('--studio', type=Path, default=ROOT / 'web' / 'index.html')
    args = parser.parse_args()
    example = ROOT / 'examples' / 'lantern-fox' / 'lantern-fox-b'
    source = json.loads(example.with_suffix('.json').read_text())
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as runner:
        temp = Path(tmp)
        project = temp / 'project'
        project.mkdir()
        (project / 'sheet.png').write_bytes(example.with_suffix('.png').read_bytes())
        source['game_input'] = 'sheet.png'
        (project / 'layout.json').write_text(json.dumps(source))
        expected = 'project/layout.json'
        browser = runner.chromium.launch(executable_path=args.binary)
        page = browser.new_page(accept_downloads=True)
        errors = []
        bad_paths = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(args.studio.resolve().as_uri())
        browse = page.get_by_role('button', name='Browse folder')
        browse.click()
        page.locator('#gallery-folder').set_input_files(project)
        walk = page.get_by_role('button', name='Select walk · project/sheet.png', exact=True)

        def assign(side):
            if not page.locator('#gallery').is_visible():
                browse.click()
            walk.click()
            page.get_by_role('button', name=f'Assign selected clip to {side}').click()
            expect(page.locator('#gallery')).not_to_be_visible()

        def check(label, layout, frames, path):
            with page.expect_download() as dl:
                page.get_by_role('button', name='Export plan').click()
            report = temp / 'plan.json'
            dl.value.save_as(report)
            a, b = json.loads(report.read_text())['assets']
            assert (a['state'], a['frames'], a['sheet_path'], a['manifest_path']) == (
                'walk', 8, 'project/sheet.png', expected), (label, a)
            assert (b['layout'], b['frames'], b['sheet_path']) == (layout, frames, 'project/sheet.png'), (label, b)
            if b.get('manifest_path') != path:
                bad_paths.append((label, b.get('manifest_path'), path))

        edit = page.get_by_role('button', name='Import or configure revision sheet')
        apply = page.locator('#apply')
        assign('A')
        assign('B')
        edit.click()
        apply.click()  # Same PNG, same manifest: keep both known paths.
        expect(page.locator('#importer')).not_to_be_visible()
        check('reuse manifest', 'sprite-gen', 8, expected)

        edit.click()
        page.locator('#mode').select_option('grid')
        page.locator('#cols').fill('8')
        page.locator('#rows').fill('2')
        page.locator('#used').fill('5')
        apply.click()
        expect(page.locator('#importer')).not_to_be_visible()
        check('switch to grid', 'grid', 5, None)

        assign('B')
        edit.click()
        # A different manifest can share the old basename. A manual pick does
        # not establish a project-relative path, even if its name matches.
        alternate = {'game_input': 'sheet.png', 'frame_layout': {'rows': {
            'walk': source['frame_layout']['rows']['walk'][:3]}}}
        page.locator('#json').set_input_files({
            'name': 'layout.json', 'mimeType': 'application/json',
            'buffer': json.dumps(alternate).encode()})
        apply.click()
        expect(page.locator('#importer')).not_to_be_visible()
        check('replace manifest', 'sprite-gen', 3, None)
        assert not errors, errors
        assert not bad_paths, f'Incorrect manifest paths in downloaded JSON (case, actual, expected): {bad_paths}'
        browser.close()
    print('PASS: downloaded plan preserves the exact reused manifest, never attributes grid or replacement layouts to it.')


if __name__ == '__main__':
    run()
