# Changelog

## 0.8.0.dev3 · Stage 11D

- Fixed horizontal strip seams in some bicubic PNG exports. The PNG notice now shows horizontal and vertical pixels per character cell and flags tight sampling.

## 0.8.0.dev2 · Stage 11C

- Added generation presets to the precision prompt chooser and made active choices visible through `/context`.
- Added plain-language precision rendering and viewing requests. Rendering changes reuse the source, and fitted or full viewing keeps the same master.
- Added a skippable, viewport-only cinematic reveal for precision prompt generation. History can reopen saved precision masters when their source has been evicted.

## 0.8.0.dev1 · Stage 11B

- Accelerated large precision conversions with bounded CPU strip parallelism. The same glyph matcher and master format are used.
- Released the diffusion pipeline before conversion for one-shot precision prompt commands. The interactive studio can still reuse the loaded pipeline.

## 0.8.0.dev0 · Stage 11A

- Added precision RGB and grayscale prompt generation with Black, Neutral and Photographic styles.
- Added reusable prompt settings and conversion of a retained source without AI inference. Classic remains the default.

## v0.7.0

- Import local images at automatic, maximum or custom character resolution. Match RGB or grayscale strokes on a black or neutral background, or choose the hybrid Photographic visualization.
- Inspect large masters with Fit, Full, panning and responsive terminal resizing. Mark, restore and delete history entries with keyboard controls.
- Export TXT, ANSI, SVG, HTML, native glyph PNG, 4K and 8K. Conversion runs on CPU by default, with optional CLI CUDA glyph search.
- Existing offline prompt generation, animation and saved artwork remain supported. The accepted Linux build passed 11 of 12 physical checks. Absolute photographic color fidelity in strict ASCII remains limited.

## v0.6.2

- Added keyboard selection and confirmed deletion in F3 History, plus `/history clear`. History deletion keeps shared cache assets, exports, settings and installed models.
- Added a first-artwork walkthrough and expanded the documentation for generation modes, viewing, saving and shortcuts.

## v0.6.1

First public release of the offline terminal studio. Generate and refine artwork locally, render images and typography, watch a cinematic reveal, and reopen or export character grids.

The public source snapshot derives from local stable commit `36eca0e` and accepted candidate `958cec7`. It starts an independent history with public documentation, packaging, setup scripts, Windows compatibility changes and CPU CI. Portable procedural test images replace private comparison artifacts.

The accepted Linux candidate passed 161 tests including five hardware checks and all eleven user acceptance checks on Omarchy and Alacritty. Local stable packaging verification passed 156 with the five hardware cases skipped. These measurements predate the public snapshot.
