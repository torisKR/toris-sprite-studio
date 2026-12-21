# Toris Sprite Studio

[한국어 빠른 시작](docs/QUICKSTART.ko.md) · [Design notes](docs/DESIGN.md) · [Format & attribution](THIRD_PARTY.md)

**Compare two sprite exports and decide how many poses to draw next.** Put last week's walk cycle beside today's candidate. Preview both, check exactly which frames exist, and set a target without mistaking repeated poses or empty atlas cells for new animation.

The studio runs locally. It does not generate art, call a model, need an account, or upload your images.

![Running studio showing six baseline walk frames, eight candidate frames and four empty target slots](docs/images/sprite-studio-desktop.png)

## Try it in one minute

Open [web/index.html](web/index.html) from a **downloaded** copy in a modern desktop browser. Opening the link on GitHub displays the source; open the local file to run the studio. The original Lantern Fox demo is ready to compare without installing Rust.

1. Compare the **walk** in A (six poses) with the **walk** in B (eight poses). Look for the moving lantern in B.
2. Set the review speed to **12 FPS** and your target to **12 frames**. B has eight frames, plays in about 0.67 seconds and needs four more to fill a one-second plan. Faster playback changes the time, not the number of poses.
3. Load a local PNG and its matching component-row manifest on each side to compare your own two exports. Select the **same state** on each side. Use **Uniform grid** without a manifest only if the clip fills consecutive cells from the top left. **Used cells** keeps the first N cells, left to right and then down; it cannot select a later row or skip gaps.
4. Keep added sheets in the **Session shelf** and use **Use in A** / **Use in B** to switch revisions without selecting the same PNG again. Up to 16 sheets fit in the shelf, including the two demo entries. Refreshing or closing the tab clears the shelf; **Remove** does not delete a file.
5. Click **Export plan** for a local JSON summary of the selected files, states, rates and frame counts. The plan includes filenames and any known project-relative gallery paths, but no pixels. It is a report, not a restorable project.

For example, Lantern Fox A has four idle poses and two empty cells on its first row, then six walk poses on its second. Entering 10 in **Used cells** includes both blanks and leaves out the last two walk poses. To preview the walk, import the sheet with its [matching JSON](examples/lantern-fox/lantern-fox-a.json) and choose **walk**. For a count without playback, use the [CLI row example](#rust-cli).

## Pack screenshots for delivery

Open **Screenshot pack**, choose local PNG/JPEG screenshots, and use the arrows to order them. Check the displayed dimensions, then choose **Prepare ZIP → Download ZIP**. The ZIP contains numbered filenames and the untouched image bytes, including embedded metadata such as EXIF. No account, model, upload, or build is needed. Closing the panel keeps the queue; refreshing the tab clears it.

Optionally pick **Compare with a store screenshot size**. The advisory compares queue count and displayed pixels in either orientation against the selected iPhone (large Dynamic Island, large Face ID, or medium Dynamic Island), 13-inch iPad, or standard Google Play phone profile. Apple lists medium Dynamic Island as a required iPhone display size and notes that large Face ID screenshots are scaled if the listed medium sizes are not supplied. A screenshot can match one profile and not another. For Play, ratios above 2:1 through 2.3:1 are marked for manual review: [Korean guidance](https://support.google.com/googleplay/android-developer/answer/9866151?hl=ko) and [English guidance](https://support.google.com/googleplay/android-developer/answer/9866151?hl=en) differ. For other Apple devices, see [Apple’s table](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications). The checks run offline; the links are optional. Switching targets never changes the ZIP or blocks download.

Checks cover dimensions and count only, not store acceptance, file size for that store, alpha/color, content, or promotional eligibility. This is not a screenshot generator. Limits: 20 static images, 16 MiB per file, 64 MiB combined, 16 megapixels per image. Gallery assets and source files are not modified.

## Inspect a pose in place

Select a frame and open **Frame wipe…**. Drag across the artwork to uncover the reference (A, left) and revision (B, right), or use the divider slider and its arrow keys. Home shows only B; End shows only A. Both crops use the same top-left origin. Transparent areas reveal a checkerboard, not the other sprite. Mismatched sizes or missing source frames are explained instead of stretching or repeating art. Crops over 512 pixels on either edge use a reduced visual preview. Closing returns to the paused timeline; nothing is written or exported.

## Try one replacement frame

Select an existing pose in the timeline, then choose **Try replacement…** on A or B. If you need a starting image, choose **Prepare original PNG → Download original PNG**. Edit that native-size frame in your own pixel editor. The extracted PNG retains exact RGBA, supported color information and pixel density, but not sheet-wide text annotations. Extracting a shared frame is safe because it only reads the sheet. To try an edit, pick a local PNG exactly the size shown; the dialog compares the original and candidate. **Download edited sheet** saves a separate PNG containing the replacement. Close without downloading to discard it. Neither the currently loaded sheet nor the manifest changes. Dashed cells are not editable. If another frame in the active layout overlaps this one, the editor declines rather than changing both.

For exact RGBA preservation (including color values under transparent pixels), both images must be static, non-interlaced, 8-bit RGBA PNGs, at most 4 megapixels and 16 MiB each, with matching color metadata. Source text, physical dimensions and supported color chunks are retained; files with other chunk types are rejected rather than silently dropping metadata. Previewing other supported formats in the workbench is unaffected. The editor requires local Web Workers and browser compression streams; no model, server or account is involved.

## Check sprite size across versions

In **Preview scale**, choose **Same pixel scale** so a 32 px frame appears half as wide as a 64 px frame, even if the sheets use different grids. The stage uses one scale that fits the largest dimensions across both selected clips, so poses do not jump in size as the playhead moves. Each frame rectangle is still centered independently; this does not align by a character's pivot or opaque pixels. **Fit each frame** restores the default. This setting is only for the side-by-side preview and does not change plan data, frame downloads, or source files.

## Find existing exports in a project folder

Click **Browse folder** and select a project folder, or the parent that contains your projects. The picker gives the app only the files within that folder, including nested folders. The catalog lists each supported manifest's **named clip**, its relative paths, frame count and source FPS when present. Search and filter the results, then choose **Open in A** or **Open in B**. A previous baseline can stay open while you try different candidates.

Automatic matching needs a component-row JSON with `frame_layout.rows` and a `game_input` reference to a static PNG in the manifest's folder or one of its subfolders. A manifest with unresolved PNG or unsupported/invalid data remains visible as an issue, rather than a guessed frame count. Unpaired PNGs are listed separately: **Open in A/B** opens the uniform-grid setup for the selected sheet. The gallery also lists GIF and WebP files as unsupported for playback. A generic filename cannot establish that a file came from sprite-gen, and APNG is rejected as a static sheet.

The gallery is a session view of the **selected folder**, not a whole-computer scan or persistent catalog. Select a different folder to replace it, or use single-sheet import if your browser lacks folder-picking support. A scan is limited to 20,000 selected files, 20,000 catalog entries and 256 MiB of JSON/paired PNG validation reads. If a limit is reached, the gallery reports an incomplete or skipped scan; pick a narrower output folder.

[See the folder gallery using synthetic fixtures](docs/images/sprite-studio-gallery.png).

## Rust CLI

Requires Rust 1.85 or later with Cargo. The CLI has no third-party crate dependencies; these commands do not contact a registry.

```sh
cargo test --locked --offline
cargo run --locked --offline -- studio review.html
```

Open the resulting `review.html` locally. The command writes a **new** standalone file; it will not overwrite an existing one.

To reproduce the demo's frame budget in a terminal (row numbers in the CLI start at **1**):

```sh
cargo run --locked --offline -- compare \
  examples/lantern-fox/lantern-fox-a.png examples/lantern-fox/lantern-fox-b.png \
  --old-grid 6x2 --old-row 2 --new-grid 8x2 --new-row 2 \
  --fps 12 --target 12 --json
```

The expected result is a change of **+2 frames**, not +4: the other row contains a separate idle animation. The **four** is how far B is from the target. For files such as `walk1.png`, `walk2.png`, `walk10.png`, pass their folder to `inspect` instead. For every flag, run `cargo run --offline -- --help`.

## What the numbers mean

| Readout | Meaning | Not a claim about |
|---|---|---|
| Grid capacity | Number of cells in the chosen geometry | Which poses are unique or nonempty |
| Clip length | Listed rectangles in this manifest state, numbered PNGs, or the used cells you specify | Whether the drawing or motion is good |
| Target | Your desired frame count for the clip | A generator's maximum or the number of frames it will produce |
| Duration at review FPS | Clip length divided by the chosen constant FPS | Original variable frame holds or engine timing |
| Frames remaining | Target minus clip length, clamped to zero | New poses created by the studio |

The browser shows pixels; the CLI inspects PNG **containers and dimensions** and compares counts. A successful CLI report is not an image-decoding or visual-quality test. The native CLI accepts static PNG sheets / PNG frame folders. For **named** component-row states, use the browser and its JSON import. Neither path executes a generator. This version compares two inputs at a time and does not keep a permanent catalog.

## Why another sprite tool?

[Aseprite](https://aseprite.org/docs/animation/) is where you draw and time an animation. [sprite-gen](https://github.com/aldegad/sprite-gen) can produce an atlas and curate candidates inside its own run. This independent studio starts **after export**: keep a known-good revision on A, try another source on B, and discuss a specific frame budget without installing either tool. A common name is not a universal format; see [compatibility](THIRD_PARTY.md).

## Reverse the comparison without reloading

Choose **Swap A / B** to exchange the two open sheets and their selected clips. Playback pauses on the same numbered frame, even when one track has no source there. The target and review FPS stay the same, but revision coverage and the B entry in an exported plan now describe the new revision. The shelf and original files are unchanged.

## Build on it

The Rust library (`src/lib.rs`) owns grid arithmetic, ordering, PNG structure checks and report values. `src/main.rs` exposes those as a CLI. `web/index.html` is the self-contained interactive player; it does not require a local web server. [Contributing](CONTRIBUTING.md) explains how to propose a new adapter with a shareable fixture.

[MIT](LICENSE) for this project's code and original demo. Imported artwork is not relicensed.
