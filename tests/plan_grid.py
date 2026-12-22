"""Verify that different uniform crops of the same PNG stay distinct in downloaded plans.

Run: python tests/plan_grid.py [--studio review.html] [--binary /path/to/chromium]
"""
import argparse
import json
import struct
from contextlib import closing
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'examples' / 'lantern-fox' / 'lantern-fox-a.png'
ROLES = {'a': 'Reference', 'b': 'Revision'}


def compare(page, studio):
    errors = []
    network = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('request', lambda req: network.append(req.url) if req.url.startswith(('http:', 'https:')) else None)

    def open_studio():
        page.goto(studio)
        expect(page.get_by_role('combobox', name='Reference animation state')).to_be_visible()

    def plan_bytes():
        with page.expect_download() as event:
            page.get_by_role('button', name='Export plan').click()
        assert event.value.suggested_filename == 'sprite-studio-plan.json'
        return event.value.path().read_bytes()

    def plan():
        return json.loads(plan_bytes())

    def configure(side, columns, rows, used):
        role = ROLES[side].lower()
        page.get_by_role('button', name=f'Import or configure {role} sheet').click()
        page.locator('#png').set_input_files(SOURCE)
        page.locator('#mode').select_option('grid')
        page.locator('#cols').fill(str(columns))
        page.locator('#rows').fill(str(rows))
        page.locator('#used').fill('' if used is None else str(used))
        page.locator('#apply').click()
        expect(page.locator('#importer')).not_to_be_visible()

    def frame(side, index):
        page.get_by_role('button', name=f'{ROLES[side]} frame {index}', exact=True).click()
        page.get_by_role('button', name='Try a replacement frame in ' + side.upper()).click()
        page.get_by_role('button', name='Prepare original PNG').click()
        with page.expect_download() as event:
            page.get_by_role('link', name='Download original PNG').click()
        data = event.value.path().read_bytes()
        assert data[:8] == b'\x89PNG\r\n\x1a\n'
        page.keyboard.press('Escape')
        return struct.unpack('>II', data[16:24]), data

    def grids(report):
        return [asset.get('grid') for asset in report['assets']]

    open_studio()
    initial = plan()
    assert initial['version'] == 1
    assert all(a['layout'] == 'sprite-gen' and 'grid' not in a for a in initial['assets'])
    configure('a', 4, 2, None)  # All eight cells, without entering a used count.
    configure('b', 2, 4, 8)
    page.get_by_label('Target length').fill('11')
    page.get_by_label('Playback rate').fill('17')
    original = [frame(side, 2) for side in 'ab']
    sizes = [result[0] for result in original]
    assert sizes == [(96, 64), (192, 32)], sizes
    before_bytes = plan_bytes()
    page.get_by_role('button', name='Swap reference A and revision B').click()
    after_bytes = plan_bytes()
    before, after = json.loads(before_bytes), json.loads(after_bytes)
    print(f'Downloaded frame 2 sizes: {sizes}. JSON bytes identical after swap: {before_bytes == after_bytes}.', flush=True)
    first = {'columns': 4, 'rows': 2, 'used_cells': 8}
    second = {'columns': 2, 'rows': 4, 'used_cells': 8}
    assert before != after and before_bytes != after_bytes, 'Swapping different crops produced an indistinguishable plan.'
    assert grids(before) == [first, second] and grids(after) == [second, first]
    for report in (before, after):
        assert (report['format'], report['version'], report['fps'], report['target_frames']) == (
            'sprite-studio-plan', 1, 17, 11)
        assert [(a['side'], a['file'], a['state'], a['frames'], a['missing']) for a in report['assets']] == [
            (side, SOURCE.name, 'grid', 8, 3) for side in 'ab']
        assert all('sheet_path' not in a and 'manifest_path' not in a for a in report['assets'])

    # This is a report, not an import format. Start a fresh session, select the
    # original file again, and use only the saved geometry to rebuild the crops.
    open_studio()
    for asset in after['assets']:
        grid = asset['grid']
        configure(asset['side'], grid['columns'], grid['rows'], grid['used_cells'])
    assert [frame(side, 2) for side in 'ab'] == original[::-1]

    # A partially used grid is not the same as all cells of a grid of this shape.
    configure('b', 4, 2, 5)
    partial = plan()['assets'][1]
    assert partial['grid'] == dict(columns=4, rows=2, used_cells=5)
    assert partial['frames'] == 5
    page.get_by_role('button', name='Revision frame 6, missing source', exact=True).click()
    expect(page.get_by_role('button', name='Try a replacement frame in B')).to_be_disabled()
    assert not errors and not network, (errors, network)


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--binary')
    parser.add_argument('--studio', type=Path, default=ROOT / 'web' / 'index.html')
    args = parser.parse_args()
    with sync_playwright() as runtime, closing(runtime.chromium.launch(executable_path=args.binary)) as browser:
        print(f'Chromium {browser.version}', flush=True)
        for width in (320, 1024):
            with closing(browser.new_page(viewport=dict(width=width, height=760), accept_downloads=True)) as page:
                compare(page, args.studio.resolve().as_uri())
                print(f'PASS: {width}px · eight-cell, swapped and partial grids; manual reopen matched both PNG downloads.')


if __name__ == '__main__':
    run()
