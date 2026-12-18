# Design brief: compare the decision, not just the pixels

## Job to be done

An indie developer has a previously shipped attack, a new export and a tight art budget. Before adding two more anticipation frames, they need to know which poses actually exist and whether the extra time improves the motion. Keep the baseline in sight while the candidate changes. Review deliberately: match the action, direction, FPS and canvas registration before judging it.

## Workbench

1. **Select evidence.** Import exports from different runs or projects onto a session-only shelf and assign two to the comparison. The shelf holds at most 16 sheets, counts the original demos, and enforces a shared decoded-pixel budget. A is the reference; B is the candidate. Set both to the intended state instead of combining unrelated rows.
2. **Compare.** Display the original pixels and give both revisions a common timing control. Review first and last poses explicitly. Frame indices alone do not establish a semantic match between differing cycles.
3. **Decide.** Show capacity, available clip frames, review FPS, target and missing count separately. Slots beyond the candidate's available frames are not generated drawings. When a budget is below the existing count, no extra frames are required; do not delete anything.
4. **Reproduce.** Use the CLI to compare grid/sequence geometry with explicit parameters or emit a JSON report. A JSON count does not replace a visual review.

### One worked example

A 6-frame walk at 12 FPS lasts 0.50 s and an 8-frame revision lasts about 0.67 s. Keeping **time** at 0.50 s rather than increasing duration would mean playing the new 8-frame walk at 16 FPS. Those are different design choices; exact per-frame holds and easing remain the animator's job.

## Stack and trade-offs

- **Rust 2021 / standard library:** share deterministic frame-budget calculations across the CLI and tests; no crates need downloading to build this revision. The CLI checks structure and sizes, not whether pixels decode. Depend on maintained decoders if future native operations require pixel data; do not extend bespoke PNG parsing into a codec.
- **Portable UI: self-contained HTML, Canvas 2D and JavaScript**, packaged into the Rust binary via `include_bytes!`. A native shell or GPU engine is not necessary to review two pixel-art exports. Off-the-shelf browsers already provide a PNG decoder, keyboard controls and local file pickers. There is no server, upload endpoint or model key to configure.
- **Price of that choice:** the browser does not call the Rust library; user-facing limits must match where they overlap, and comparable inputs should have parity tests. The CLI is not a headless copy of every UI feature. A desktop-native shell is a future packaging decision, not a feature of this build.
- **Bounded inputs:** explicit local selection, named-state rectangles or a declared uniform grid; a folder catalog only sees the recursive tree returned by the browser picker. Neither path executes generator commands from a manifest or fetches remote art by URL. Folder discovery maps a precise relative manifest reference to the selected file list; it does not follow arbitrary paths or infer origin by visual similarity.

## Product boundaries

A frame budget gives no information about a provider's model limit, cost or expected quality. A sprite-gen request is an intention; a produced atlas is evidence. An empty slot, a reused drawing and a missing drawing can have distinct intentional meanings. Do not silently interpolate or infer authenticity from a count. Keep imported content out of samples and screenshots unless redistribution is authorized.

## Candidate milestones (not implemented promises)

- **Persistent collection:** a project index with user-authorized references, source/run tags and a local-only “compare against baseline” shortcut across sessions. Persist relative references rather than copying a project's assets. Treat permitted local folder access as a separate UX decision.
- **Adapter coverage:** add a versioned adapter when there is a real fixture and a documented ordering/timing contract. Next candidates: Aseprite JSON with variable durations, and single-action PNG sequences in the browser. Reject unsupported rotated/trimmed layouts until their transform is implemented.
- **Generator bridge:** only after a specific upstream/version and user-owned workflow are agreed. A dry-run should show inputs, destination, provider and cost assumptions. Never run a shell command contained in a manifest or turn a planning target into a billed generation job.
- **Packaging:** consider native binaries and OS accessibility QA after measured demand. Browser and CLI releases require real test results and owner review; application store deployment and package publication are independent steps.
