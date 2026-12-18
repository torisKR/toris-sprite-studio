# Sprite Studio asset gallery upgrade

Private draft against public `torisKR/toris-sprite-studio` commit `b0ffd9cd60cc952b24616bb0f85134e58c3a74ee` (web blob `2a7e44d5b2066989ecec2e5d81ed3df741813834`). No editor model integration, external fonts, network, or new paid tools.

## Try the draft

Open the standalone HTML locally in Chromium/Chrome, select **Browse folder** and choose an output folder containing sprite-gen exports. The default Lantern Fox comparison is original synthetic art. The gallery has a current selection, large preview, A/B badges, and explicit assign actions. Search works on paths or state names. Arrow keys choose a neighbor and Shift+Enter focuses assignment; mobile taps bring the selected preview into view. Original relative paths still disambiguate same-named sheets.

## Performance and validation

- Same-size stage canvases reuse backing buffers and clear pixels before drawing the next cropped source frame. Only prior/current timeline selection markers change during playback.
- PNG structure+CRC checks run serially in a local blob worker. A cooperative, bounded main-thread fallback validates files when workers are unavailable. There is no server or browser upload.
- Rendering is paginated/visibility-gated. A single queue groups currently visible frame crops by source file and decodes one sheet at a time. It checks the currently selected result before painting, caches up to 128 small thumbnails, and yields between sheets. Checks and the existing file/read/catalog limits remain intact.
- User-facing controls preserve static PNG fallback, report invalid or missing assets, and do not persist folder access.

`profile.py` measures synthetic 1024×768 sprite sheets (six clips per asset, eight frames per clip), with identical inputs and headless Chromium flags on each side; it alternates baseline/candidate order. `bitmap` counts direct decode calls; `obj` counts object URL creation (baseline thumbnail per-decode, candidate worker bootstrap). Downloaded art is not part of the measured dataset. Scan completion includes Playwright wait overhead. RAF samples are delivery intervals in this headless browser, not FPS on a physical display; frame timing is only sampled for 1.8 seconds at a requested 60 FPS. The benchmark requires Pillow and Playwright only as optional test tools. No format generally improves FPS on the basis of this test. Failed trials, if present, are logged.

Run `python qa/profile.py --binary /path/to/chromium --repeats 3 --sheets 72` with `web/baseline.html` (the exact public HTML) and `web/index.html` (draft). Run `python tests/ui_smoke.py --binary /path/to/chromium` for comparison, import and folder-gallery behavior.
