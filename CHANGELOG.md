# Changelog

## 0.7.0.dev3 · Local development

- Added a brighter strict ASCII option with light and dark glyph strokes on a single neutral-gray background. Supports RGB, Grayscale, native PNG and the existing export formats.
- Documented per-window Alacritty spacing for users who prefer a black canvas.

## 0.7.0.dev2 · Local development

- Refined precision ASCII midtones and reduced repeating row texture using measured glyph coverage and stroke profiles. Existing cached masters keep their renderer.
- Added native glyph-resolution PNG export, linear-light reduction for revised ASCII PNGs and size guidance for large exports.

## 0.7.0.dev1 · Local development

- Precision imports default to colored or grayscale ASCII strokes on black. Photographic remains available for two-color matching. Earlier masters retain their style.
- Coalesced resize bursts, clipped terminal rendering to visible cells, cached fitted views and removed animated precision panning. New raster exports retain source proportions independently of grid rounding.
- History now displays explicit `[*]` selection indicators, a marked count and confirmation IDs.

## 0.7.0.dev0 · Local development

- Added keyboard-driven `/image` and opt-in `--precision rgb|gray` conversion with CPU matching and optional CLI CUDA search.
- Added independent color masters, fitted previews and TXT, ANSI, glyph PNG, SVG and HTML exports.
- Preserved the classic renderer and incorporated the public Windows font, locking and clipboard fallbacks.

## v0.6.2

- Added keyboard selection and confirmed deletion in F3 History, plus `/history clear`. History deletion keeps shared cache assets, exports, settings and installed models.
- Added a first-artwork walkthrough and expanded the documentation for generation modes, viewing, saving and shortcuts.

## v0.6.1

First public release of the offline terminal studio. Generate and refine artwork locally, render images and typography, watch a cinematic reveal, and reopen or export character grids.

The public source snapshot derives from local stable commit `36eca0e` and accepted candidate `958cec7`. It starts an independent history with public documentation, packaging, setup scripts, Windows compatibility changes and CPU CI. Portable procedural test images replace private comparison artifacts.

The accepted Linux candidate passed 161 tests including five hardware checks and all eleven user acceptance checks on Omarchy and Alacritty. Local stable packaging verification passed 156 with the five hardware cases skipped. These measurements predate the public snapshot.
