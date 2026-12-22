"""A folder's A/B badges describe this selection's files, not another same-named export.

Run: python tests/catalog_snapshot.py [--studio review.html] [--binary PATH] [--without-worker]
"""
import argparse
import json
import os
import struct
import tempfile
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def make_export(root, colors):
    root.mkdir(parents=True)
    for name, rgb in zip(('sheet.png', 'loose.png'), colors):
        def chunk(kind, data):
            return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

        # Uncompressed pixel data keeps both revisions' file sizes identical.
        png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 1, 8, 6, 0, 0, 0))
               + chunk(b'IDAT', zlib.compress(b'\0' + bytes([*rgb, 255]) * 2, level=0)) + chunk(b'IEND', b''))
        (root / name).write_bytes(png)
    rect = {'x': 0, 'y': 0, 'w': 1, 'h': 1}
    (root / 'layout.json').write_text(json.dumps({'game_input': 'sheet.png', 'frame_layout': {'rows': {
        'pose': [rect], 'other': [{**rect, 'x': 1}]}}}))
    for f in root.iterdir():
        os.utime(f, (1700000000, 1700000000))


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--studio', type=Path, default=ROOT / 'web' / 'index.html')
    parser.add_argument('--binary')
    parser.add_argument('--without-worker', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as runner:
        old, new = [Path(tmp) / version / 'export' for version in ('previous', 'current')]
        old_colors, new_colors = [(215, 55, 60), (240, 185, 30)], [(40, 110, 220), (35, 175, 95)]
        make_export(old, old_colors)
        make_export(new, new_colors)
        browser = runner.chromium.launch(executable_path=args.binary)
        page = browser.new_page(accept_downloads=True)
        errors, external, workers = [], [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda req: external.append(req.url) if req.url.startswith(('http:', 'https:')) else None)
        page.on('worker', lambda worker: workers.append(worker))
        if args.without_worker:
            page.add_init_script('window.Worker = undefined;')
        page.goto(args.studio.resolve().as_uri())
        browse = page.get_by_role('button', name='Browse folder')
        gallery = page.locator('#gallery')
        details = page.locator('#catalog-details')

        def scan(folder):
            page.locator('#gallery-folder').set_input_files(folder)
            expect(page.locator('#catalog-summary')).to_contain_text('3 shown by filters')

        def card(label):
            path = 'loose.png' if label == 'loose.png' else 'sheet.png'
            return page.get_by_role('button', name=f'Select {label} · export/{path}', exact=True)

        def assign(label, side):
            card(label).click()
            details.get_by_role('button', name=f'Assign selected clip to {side}').click()
            if label == 'loose.png':
                expect(page.locator('#current-png')).to_contain_text('export/loose.png')
                page.get_by_role('button', name='Apply layout').click()
                expect(page.locator('#importer')).not_to_be_visible()
            expect(gallery).not_to_be_visible()

        def flags():
            return tuple(card(key).locator('.catalog-flag').inner_text() for key in ('pose', 'other', 'loose.png'))

        def colors():
            return [page.locator(f'#cv-{side}').evaluate(
                '(c) => [...c.getContext("2d").getImageData(0, 0, 1, 1).data].slice(0, 3)') for side in ('a', 'b')]

        def report():
            with page.expect_download() as dl:
                page.get_by_role('button', name='Export plan').click()
            return json.loads(Path(dl.value.path()).read_text())

        browse.click()
        scan(old)
        assign('pose', 'A')
        browse.click()
        assign('loose.png', 'B')
        before = report()
        assert colors() == list(map(list, old_colors))
        browse.click()
        assert flags() == ('A', '', 'B')

        # Different directories deliberately have identical displayed names, counts, paths,
        # dimensions, file lengths and timestamps. Their *pixels* visibly disagree.
        scan(new)
        card('pose').click()
        expect(details.locator('.catalog-focus-hero canvas')).to_be_visible()
        assert details.locator('canvas').evaluate(
            '(c) => [...c.getContext("2d").getImageData(0, 0, 1, 1).data].slice(0, 3)') == list(new_colors[0])
        assert colors() == list(map(list, old_colors))
        observed = flags(), details.get_by_text('Assigned to A', exact=True).count()
        assert observed == (('', '', ''), 0), f'new folder falsely claims active sources: {observed}'
        page.get_by_role('button', name='Close gallery').click()
        assert report() == before

        browse.click()
        assign('pose', 'B')
        assert colors() == [list(old_colors[0]), list(new_colors[0])]
        browse.click()
        assert flags() == ('B', '', '')
        card('pose').click()
        expect(details.get_by_text('Assigned to B', exact=True)).to_be_visible()
        page.get_by_role('button', name='Close gallery').click()
        page.get_by_role('button', name='Swap reference A and revision B').click()
        page.locator('#clip-a').select_option('other')
        browse.click()
        assert flags() == ('', 'A', '')
        assign('loose.png', 'B')
        assert colors() == list(map(list, new_colors))
        browse.click()
        assert flags() == ('', 'A', 'B')
        # The old loose sheet is still in the shelf and remains usable, not mislabeled.
        page.get_by_role('button', name='Close gallery').click()
        page.locator('#shelf-asset').select_option(label='#3 · loose.png')
        page.locator('#load-b').click()
        assert colors() == [list(new_colors[0]), list(old_colors[1])]
        browse.click()
        assert flags() == ('', 'A', '')
        assert not errors and not external, (errors, external)
        assert bool(workers) == (not args.without_worker), 'PNG check did not use the requested path'
        browser.close()
    print('PASS: same-named exports, ready and loose PNGs, card/inspector badges, stage pixels, '
          'downloaded plan, reassignment, swap, clip switch and shelf restore.')


if __name__ == '__main__':
    run()
