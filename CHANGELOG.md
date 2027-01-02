# Changelog

## v0.8.0

- Generate precision character artwork directly from offline text prompts. Choose Black, Neutral or Photographic in RGB or Grayscale, with Automatic, Maximum or Custom width.
- Change color, style or width from a retained source without AI inference. Scene changes use the existing planner and generate a new source.
- Convert large masters faster with bounded CPU parallelism. One-shot prompt commands release the image model before matching glyphs.
- Use the precision chooser for generation presets and the existing cinematic controls. Reopen and export a cached master even if its source was evicted.
- Fixed bicubic PNG strip seams and added the export pixel budget to PNG notices.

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
