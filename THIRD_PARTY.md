# Formats, sample provenance and attribution

## Compatibility, not affiliation

- [aldegad/sprite-gen](https://github.com/aldegad/sprite-gen) is a separate generator and curator, released under [Apache-2.0](https://github.com/aldegad/sprite-gen/blob/main/LICENSE). Studio reads a **subset of a produced atlas format**: named lists of pixel rectangles in `frame_layout.rows[state]`, where a rectangle uses `x, y, w, h`; companion timing can appear in `animation.rows[state].fps`. You can select PNG and JSON explicitly or pick a folder and let the studio resolve the manifest’s relative `game_input` within that selected tree. Reading these files does not require installing the upstream skill, running a generator or authorizing a model provider.
- The similarly named [gpwork4u/sprite-gen](https://github.com/gpwork4u/sprite-gen) describes per-frame PNGs and horizontal strips. Its name does not imply that `frame_layout.rows` is present. Use the ordinary PNG strip or folder workflow for suitable exports; there is no dedicated adapter or tested provider integration for that project.
- [Aseprite](https://aseprite.org/docs/sprite-sheet/) documents sheet export/import, and [frame duration](https://aseprite.org/docs/frame-duration/) can vary per pose. A uniform PNG exported by an editor may be compared as a grid. That is not native support for `.aseprite`, its JSON format, variable-duration playback or editor layers.

No upstream source, CLI, skill instructions, logos, fonts or sample art are vendored. Product names refer to their respective projects, not endorsement.

## What is original here?

The Lantern Fox baseline and candidate are original procedural artwork for this repository. [The generator](examples/lantern-fox/make_demo.py) draws the samples from geometric primitives; the generated PNGs and metadata live alongside it. They do not use artwork or private asset files from another game. The project's [MIT license](LICENSE) covers these examples and original code. The optional **fixture-authoring** script uses Python with Pillow; neither is required to build the CLI or use the workbench and no Pillow code is bundled.

Imported assets retain their own licenses and ownership. A local review does not grant permission to publish a sample, screenshot or exported report containing private data.
