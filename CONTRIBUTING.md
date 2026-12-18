# Contributing

Start with an export that makes a comparison hard: for example a manifest with uneven frame counts, or a row that ends in unused transparent cells. Describe **what the tool reported, what you expected, and how you determined the correct sequence**.

## Before opening a change

1. Reproduce with the original [Lantern Fox fixtures](examples/lantern-fox). To illustrate a new format, make the smallest synthetic PNG and metadata you can, ideally with different frame colors or positions so ordering mistakes can be seen.
2. Identify the producer, export settings and format version if known. State the coordinate origin, order, padding, state names, whether indices start at zero or one, duration units and what should happen on an unsupported file. Do not assume another tool called `sprite-gen` uses the same schema.
3. Keep parsing separate from drawing. For arithmetic or validation changes, add positive and negative tests. Exercise the browser on a local file, not only on localhost. Check that switching a clip updates the displayed count and that a rejected input leaves the other comparison slot intact.
4. From the repository root run `cargo fmt --check` and `cargo test --locked --offline`. The optional browser test is `python3 tests/ui_smoke.py` with Python Playwright and Chromium installed. Use `--screens DIR` to capture the running demo. For a visual change, include a screenshot of the running UI with redistributable demo art, plus a brief description of the reviewed interaction.

## Please keep private assets private

Do not attach client artwork, unreleased game art, full developer home paths, account identifiers, service credentials or raw production prompts. Do not add generated vendor SDKs, a hosted demo, telemetry, binaries or publishing workflows as part of a format fix. Explain any new runtime dependency or network access in the proposal. The original project and samples are offered under [MIT](LICENSE); new sample art needs explicit redistribution rights.
