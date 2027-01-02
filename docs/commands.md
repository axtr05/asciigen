# Studio commands

Run `asciigen` to open the offline studio. Run `asciigen --help` for CLI flags or `asciigen --offline --demo --tui` for a model-free demo. [Setup and CLI examples](../README.md)

Type `/` to see matches, narrow them with more letters and press Right at the end of the input to accept the suggested command. Ordinary prompts remain free text.

| Keys | Action |
| --- | --- |
| Enter | Send the current prompt or command |
| Ctrl+P / Ctrl+N | Recall older or newer prompts and return to the draft |
| F1 / F2 / F3 | Toggle help, the session transcript or persistent history |
| ↑ / ↓ and Enter in History | Navigate and open artwork |
| Space / Ctrl+A in History | Toggle the focused mark or mark all entries |
| Ctrl+D in History | Request deletion of the marked entries, or the focused entry if none are marked |
| Y / N / Esc during confirmation | Confirm with Y or cancel with N or Esc |
| F4 | Return to the latest completed generation in this conversation |
| F6 | Return to the input, including from inspection |
| F8 / F11 | Toggle fit versus full canvas / enter or leave inspection |
| Tab, then arrows and PgUp/PgDn | Focus the canvas from the input and scroll it. F11 focuses it directly |
| Ctrl+K | Skip the current reveal |
| Esc | Close an open panel, otherwise cancel active work or leave inspection |
| Ctrl+Y / Ctrl+S | Request plain-text copy / save the displayed static grid |
| Ctrl+C | Quit |

F2 retains prompts, completion IDs and responses during the session. F3 shows saved artwork across sessions, newest first. Space toggles `[ ]` and `[*]`. Check the marked count and the IDs in the Ctrl+D confirmation before pressing Y. N or Esc cancels and retains the marks until you leave History. Ctrl+P and Ctrl+N recall the most recent 100 saved prompts. Use `/history ID` to open a specific entry while its cache files remain available. The displayed dimensions count character columns and rows. Smaller fitted grids show less detail. ASCII copies and exports contain plain text. The interactive monochrome view applies ANSI shading on screen. `/save original` uses the initial grid even after resizing. `/save max` uses the retained image, including from a fitted view. Explicit color and gray modes save styled `.ans` files. On Windows the app uses Set-Clipboard. Copy strips styling and retains spaces. On Wayland a successful process exit confirms that wl-copy accepted the text. Terminal clipboard requests (OSC 52) have no success acknowledgement here. A failed wl-copy reports an error. Use Ctrl+S if paste is unavailable.

In fit mode, the display balances shared blank edge columns on ASCII grids. F8 shows the full canvas with its original margins. Copies and saves retain the underlying whitespace in either view. During a font change, wait for the dimensions in the status line to settle. The studio refits from the existing image without asking the models to generate it again.

New typography uses the configured local font and printable ASCII. Long words wrap across centered lines. Very small windows or lengthy prompts fall back to wrapped text. Use `/text @slant extraordinary` for the earlier lettering. Saved entries retain their font when reopened.

## Slash commands

| Command | Action |
| --- | --- |
| `/help` | Open the scrollable keyboard and command guide |
| `/clear` | Clear the viewport and session log |
| `/exit` | Close studio |
| `/list`, `/list ID` | Open saved history or reopen an entry by numeric ID |
| `/fast` | Single-step turbo and fast planner |
| `/balanced` | Four-step Turbo at 512×512 |
| `/quality` | Conventional SDXL at 1024×1024 with 28 steps |
| `/think` | Toggle deep planner |
| `/mono` | Monochrome ascii |
| `/color` | True-color ansi |
| `/ascii` | Strict ascii |
| `/gray` | Grayscale ansi |
| `/blocks` | Unicode blocks |
| `/braille` | Unicode dots |
| `/standard` | Target 100×50 |
| `/high` | Target 160×80 |
| `/ultra` | Target 240×120 |
| `/extreme` | Target 320×160 |
| `/gallery` | Target 400 columns with proportional height |
| `/master` | Target 480 columns with proportional height |
| `/animation cinematic\|quick\|instant\|extended` | Choose the reveal for subsequent requests |
| `/countdown on\|off` | Show or hide the extended preset's final 3–2–1 in the status line |
| `/motion off\|on` | Disable both reveal and live effects, or restore the selected settings |
| `/animate` | Toggle live scanline |
| `/pause` | Pause or resume live scanline |
| `/skip` | Finish current reveal |
| `/regenerate` | Repeat previous prompt and seed |
| `/variation` | Request an unused seed for the previous image prompt |
| `/precision` | Choose precision rendering and the generation preset for new visual prompts in this session |
| `/precision current` | Render the retained source again with new precision settings |
| `/classic` | Select Classic for new visual prompts |
| `/image [PATH]` | [Convert a local photograph](#precision-image-conversion) |
| `/save` | For precision imports see below. Otherwise export current art, `/save original` for the initial grid or `/save max` for 480 columns |
| `/stats` | Show device and render statistics |
| `/models` | List ollama models |
| `/settings` | Show preferences |
| `/text` | Make responsive uppercase ASCII lettering with `/text hello`. Choose `@bold` (default), `@slant`, `@big`, `@small` or `@standard` before the word. |
| `/history` | Open History. Use `/history ID` to reopen a work or `/history clear` to request deletion of all entries |
| `/seed 187`, `/seed random` | Set a 32-bit unsigned seed or restore automatic seed selection |
| `/fit`, `/fit on`, `/fit off` | Toggle fit versus full canvas or explicitly select either view |
| `/speed 2` | Reveal speed multiplier from 0 to 8. Use 0 for instant |
| `/copy` | Copy displayed artwork |
| `/full`, `/full on` | Toggle full-screen inspection or explicitly enter it |
| `/cancel` | Cancel active work |

For example, use `/seed 187`, `/seed random`, `/speed 2`, `/text @small Terminal`, `/history 1`, or `/save max`. Full canvas enables horizontal and vertical scrolling. The live animation dims one row every 800 ms. Both spellings, `/animate` and `/pause`, toggle it. Copy and export read the static character grid.

Ctrl+K or `/skip` finishes playback and records the completed artwork. Esc or `/cancel` cancels the request and restores the prior artwork. Text entered during playback stays in the input field when submitted. Press Enter again after completion to send it. Resizing a fitted reveal finishes playback and fits the source to the new bounds. In full-canvas mode the viewport scrolls. `/animation instant` skips playback while allowing an explicitly enabled live effect. `/motion off` also pauses the live timer. Preferences survive restart and artwork navigation.

## Managing saved history

Press **F3** and use Up and Down to move, or Enter to open an entry. **Space** toggles a mark on the focused row. **Ctrl+A** marks the entire list, including rows below the current viewport. **Ctrl+D** asks to delete the marked entries. With no marks it asks to delete the focused entry. Read the count, then press **Y** to confirm or **N** or **Esc** to cancel. Leaving History clears your marks.

Use `/history clear` to request deletion of the entire saved history. It opens the same confirmation. Confirmed deletions persist across restarts and remove the entries from artwork navigation and prompt recall. An open canvas remains available until you replace it. Deletion removes history records and their associated conversation metadata. Cached assets remain subject to ordinary eviction. Exports, settings and models are preserved.

## Conversation

| Command | Effect |
| --- | --- |
| `/context` | Show the active subject, direction, seed, render mode and recent scene edits |
| `/back` | Return to the previous completed artwork in this session |
| `/history ID` | Restore a persisted artwork and its saved settings and plan when available |
| `/new`, `/clear` | Reset active context, viewport, navigation stack and visible log; keep stored history, cache, exports and preferences |
| `/rerender` | Run the current source through the renderer with the active settings |
| `/larger`, `/columns 480` | Increase to the next width or select 1–480 columns with proportional height and scrolling |
| `/palette .:+#@` | Set printable ASCII glyphs and rerender |
| `/contrast`, `/tone dark`, `/tone light` | Adjust character rendering on the custom backend |

“Make another version” uses a fresh seed. “Regenerate with the same seed” reuses the active plan and seed. “Make her look towards the moon” generates a new source from retained direction. “Use Braille” and “export at 480 columns” work from the current source. For “make it darker”, answer “lighting” or “ASCII” to choose which part to change.

## CLI reference

Run `asciigen` for the studio. Choose at most one input or diagnostic. Single-artwork commands write the grid to stdout and status to stderr. On Windows, use the studio's save commands for exact UTF-8 files across PowerShell versions.

| Argument | Behavior |
| --- | --- |
| `-h`, `--help` | Print available flags and exit |
| `--demo` | Render a procedural relief sphere locally |
| `--style ascii\|photographic` | Choose stroke-only ASCII or two-color Photographic for a precision import |
| `--image PATH` | Convert a supported local still, up to 32 megapixels |
| `--precision rgb\|gray` | Opt into [precision image conversion](#precision-image-conversion) with `--image` |
| `--text "HELLO"` | Force local typography |
| `--prompt "banana"` | Route a prompt through the generation pipeline |
| `--doctor` | Print JSON with hardware, font, CUDA and Ollama inventory |
| `--benchmark` | Measure CPU rendering, cache reuse, reveal computation and process memory on the demo |
| `--tui` | Open the input in the interactive studio |
| `--offline` | Explicitly select the default local-only inference behavior |
| `--generation configured`, `fast`, `balanced`, `quality` | Use TOML settings or select a source model preset. Fast and balanced use Turbo at 512² with 1 and 4 steps. Quality uses Base at 1024² with 28 steps |
| `--quality standard`, `high`, `ultra`, `extreme`, `gallery`, `master` | Select a character canvas as in the slash command table |
| `--columns 320` | Set a width from 1 to 640 with proportional height. The renderer caps width-led output at 500,000 cells |
| `--full` | Use the full canvas without fitting to the terminal |
| `--seed 187` | Set a seed from 0 through 4294967295 |
| `--config PATH` | Load a specific UTF-8 TOML file |
| `--profile` | Collect synchronized timings on stderr or via `/stats` |

```bash
asciigen --offline --demo --quality standard
asciigen --image portrait.png --columns 480 --full
asciigen --generation balanced --prompt "a lone samurai" --seed 187 --tui
asciigen --config config.example.toml --text hello
```

## Configuration

In an editable checkout use `config.toml` beside `pyproject.toml`. Installed wheels use `$XDG_DATA_HOME/asciigen` or `~/.local/share/asciigen` under the user's home directory on either platform. This base contains `outputs/`, `assets/` and `.runtime/`. An image in the assets directory with a matching subject stem can provide a local source. `ASCIIGEN_HOME` relocates the database and artwork cache. The GPU lock stays in the base runtime folder. `--config` takes precedence over `ASCIIGEN_CONFIG`, then the default TOML file. [Example settings](../config.example.toml)

| Keys | Values and behavior |
| --- | --- |
| `model`, `deep_model`, `deep` | Local Ollama tags for normal and detailed planning (both qwen3:8b), and deep planning switch |
| `generation`, `checkpoint`, `profile`, `revision` | Default configured mode uses a local checkpoint, turbo or sdxl profile and main revision. Named presets override checkpoint, revision, profile, steps, resolution and scheduler |
| `resolution`, `steps`, `negative_prompt`, `seed` | Square source size 512–1024 in multiples of 64, 1–50 steps, up to 300 negative prompt characters for Base, and an optional unsigned 32-bit seed |
| `prefetch`, `reuse_pipeline`, `ram_floor_mb` | Enable supported OS weight hints, reuse the CPU pipeline, set available RAM threshold in MiB (512–32768, default 2304) |
| `reserve_mb`, `offload`, `scheduler`, `timing` | Free VRAM reserve 128–4096 MiB (640), auto/sequential/group offload, checkpoint/dpm scheduler, synchronized timing |
| `cache_mb` | Image and grid cache budget 1–8192 MiB (512) |
| `preset`, `canvas_width`, `canvas_height`, `fit` | Canvas name, optional bounds of 1–640 columns and 1–320 rows, fit to available space |
| `mode`, `backend`, `palette` | ascii, color, gray, blocks or braille. Custom backend by default, optional chafa. Palette uses 2–128 printable ASCII characters with at least two distinct glyphs |
| `font`, `font_px`, `cell_ratio` | Local font path, raster size 8–40 (16), cell width / height override 0.2–1.5 |
| `quality`, `candidates`, `shape_weight`, `refine_neighbors` | Quality search, 1–4 candidates (3), shape matching weight 0–3 (0.8), neighbor refinement. With no explicit steps, quality also sets configured Turbo to 4 vs 1 and Base to 28 vs 18 steps |
| `dither`, `contrast_strength`, `local_contrast`, `gamma` | none/ordered/floyd, contrast 0.5–2, local enhancement, tone exponent 0.4–2 |
| `terminal_shading` | Enable fitted matching and monochrome screen shading |
| `animation`, `speed`, `motion`, `countdown`, `live` | cinematic (3.8 s), quick (1.1 s), extended (6.3 s) or instant. Speed multiplier 0–8, motion switch, extended countdown and live scanline |

Saved studio preferences override corresponding defaults for fit, live, generation, preset, mode, quality, deep planning, speed, animation, motion, countdown and seed. Change these through studio commands. To preview defaults with a fresh history, point `ASCIIGEN_HOME` at a new empty directory for one session and use `--config config.example.toml`. Restore the previous environment variable to return to the original history.

`/list ID` also reopens a saved work. Use `/save` for the current static grid, including typography. For classic image work, `/save max` rerenders the retained source at 480 columns.

For executable paths and permanent launchers, see [Installation](install.md). For more visible character cells, lower the terminal font size. Alacritty and Windows Terminal often use Ctrl+- to zoom out and Ctrl+0 to reset. Bindings depend on your terminal settings.

## Precision prompt generation

Use `/precision` to configure subsequent visual prompts in the current session. Select RGB or Grayscale, ASCII Black, ASCII Neutral or Photographic, and Automatic, Maximum or Custom. The Generation row selects Configured, Fast, Balanced or Quality. Use ↑/↓ to select a field, ←/→ to change it and Enter to apply. Esc keeps the current choices. Use `/context` to see settings for new prompts and the current artwork. `/classic` selects Classic for new prompts. Typography continues to use the existing text renderer.

A precision prompt uses the same local planner, checkpoint, source resolution, scheduler and seed as a Classic prompt. `/fast` and `/balanced` use 512×512 Turbo, and `/quality` uses 1024×1024 SDXL Base with provisioned local weights. The default configured preset follows TOML. These are model pixel dimensions. Precision resolution sets the independent character grid after generation. Maximum targets 3840 columns and can reduce that width for tall sources or memory limits. Custom can request 480, 960, 1920 or 3840 columns if they fit the current geometry and limits.

| Request | Effect |
| --- | --- |
| Make it grayscale | Match the retained source in Grayscale at the current width |
| Switch to Neutral | Change to ASCII Neutral while keeping color mode and width |
| Render at 1920 columns | Match the retained source at a new character width |
| Change to Photographic | Render the retained source as hybrid ANSI colored cells |
| Add a moon behind the dragon | Generate an edited source using the prior visual plan |
| Change the background to a snowy mountain | Generate a new scene background while retaining the precision rendering choices |
| Fit to window, show full resolution, inspect artwork | Change only the view or enter full-screen inspection |

`/precision current`, `/columns N` and precision `/rerender` reuse the image without planning or inference. Visual edits, `/variation` and `/regenerate` keep the active generated artwork's precision style. A visual edit carries the previous scene description into a new diffusion run. The model generates the entire source image, so details outside the requested change may shift. Variation uses a fresh seed. Regenerate repeats the stored prompt and seed with current model settings and can use the source cache.

Planning, local model preparation, diffusion and glyph matching appear in the status line as they occur. Precision prompt artwork uses the selected reveal timing on visible cells only. Ctrl+K skips it. Esc cancels, and `/motion off` or `/animation instant` displays the completed artwork immediately. Imports and rendering-only changes display after matching. F8 and F11 inspect the same saved master.

```bash
asciigen --offline --generation balanced --prompt "samurai beneath cherry blossoms" --precision rgb --background neutral --columns 960 --tui
asciigen --offline --prompt "grayscale mountain landscape" --precision gray --style photographic --maximum --seed 187 --output mountain.ansi
```

Omit `--precision` for Classic. Precision accepts the same flags for local images and prompts, including `--output`, `--pixels` and direct CLI `--cuda-search`. The latter only controls glyph matching. Actual prompt-to-image inference requires the provisioned CUDA backend. For a prompt that resolves to typography, use TXT or stdout. CLI visual prompts record successful results in history. Direct local image conversion uses no history entry.

## Precision image conversion

Use `/image`, `/image ./photo.jpg` or `/image "my photos/city at night.png"`. The path is local to the running process. Absolute paths, a leading tilde, quoted filenames, POSIX backslash-escaped spaces and local file URIs work. Terminals that paste a single file path on drop can use the same field. The importer opens static PNG, JPEG, WebP, BMP, TIFF and GIF with Pillow, applies EXIF orientation and composites transparency over black. Limits are 32 million source pixels and 128 MiB. Animated or multipage files need to be saved to a single frame first.

Use ↑/↓ for Color, Style or Resolution. Use ←/→ to change the selection. RGB Color and Grayscale are available in both styles.

- **ASCII · Black** (default) uses colored strokes on solid black. The matcher uses the font's ink coverage and stroke direction. Bold glyphs increase brightness where the font supports them. Relative brightness and line spacing vary by terminal.
- **ASCII · Neutral** uses one middle-gray canvas with both dark and light glyph strokes. RGB and Grayscale use the same background. The strokes carry the shape and color. Choose Neutral in the importer or pass `--background neutral`.
- **Photographic** is colored-cell ANSI rendering. It uses independent character and cell background colors to reproduce the source. The image remains recognizable in those backgrounds alone. Existing precision history without a style field reopens as Photographic. Reimport the source to choose a different style or use the revised ASCII matcher. Previously cached ASCII masters retain their renderer.

Both emit printable ASCII. Use a truecolor terminal and a matching monospace font. Enter accepts the displayed dimensions. Esc leaves the chooser or cancels active conversion between strips.

| Resolution | Master size |
| --- | --- |
| Automatic | About 55–100% of the source width in columns, guided by thumbnail gradients, up to 3840 |
| Maximum | Target 3840 columns with automatic reduction for tall images and available memory |
| Custom | Type columns and use Backspace to correct them. Larger values are possible within the limits |

Rows follow the source aspect and the measured terminal cell ratio, with configured `cell_ratio` taking precedence and font metrics as fallback. Rounding to whole characters affects very thin images. The cap is 8 million cells and 16384 along either axis. Available RAM can reduce it further. The estimate shows only the packed master at seven bytes per cell. Decoding, conversion, preview, text, cache and exports need additional memory. Increasing width beyond the source does not recover missing details.

F8 switches between Fit and Full. Fit renders the source at the current viewport dimensions and reuses recent previews. It can show more columns than a small master. Full shows the master characters exactly as saved. If the physical cell ratio changes during font scaling, the same fixed grid can look wider or narrower. Return to Fit to restore proportions at the new size. Neither view changes the master or export resolution. PNG uses the original source proportions for new imports. F11 gives the canvas more room. Use arrows and PgUp/PgDn to pan, Esc to return. `/columns 960` requests a new precision master. `/larger` doubles the width. `/rerender` and `/regenerate` reuse the imported source and mode. Classic rendering commands such as `/ascii` and `/ultra` return to the classic pipeline. Precision imports display directly after real conversion progress. Live scanlines remain available on the Classic path.

F3 and `/back` reopen cached work. The decoded source and master share the local cache budget. If the source is evicted while a precision master remains cached, you can still view, pan, copy and export it. Fit and rendering changes require a source. Deleting history removes its navigation entry and keeps shared cache files. Export important work separately.

| Precision operation | Result |
| --- | --- |
| Ctrl+Y or `/copy` | Copy master characters without color. Large grids can exceed terminal clipboard limits |
| Ctrl+S, `/save`, `/save txt`, `/save original`, `/save max` | Save the full master as plain TXT. The classic 480-column rule applies only to classic work |
| `/save ansi` or `/save ans` | Save the full grid and 24-bit ANSI foreground colors. ASCII preserves the selected uniform black or neutral-gray background. Photographic preserves each cell background. |
| `/save png` | Rasterize the glyphs with the configured font. Default targets 10 pixels per column, bounded to 7680 per side and 40 MP |
| `/save png 1080p`, `/save png 4k`, `/save png 8k`, `/save png 2400x3000` | Center on a canvas at 1920×1080, 3840×2160, 7680×4320 or custom dimensions. ASCII Neutral uses its uniform gray canvas. Custom sizes allow 40 MP and 16384 per side |
| `/save png native` | Keep at least the configured font atlas pixel width and height per character, with source proportions. Up to 100 MP and 16384 pixels per side, subject to memory and disk space. |
| `/save html`, `/save svg` | Escaped, individually styled text. Browser fonts vary. Limited to 1 million cells |

Interactive saves create unique files under `outputs/`. Esc cancels at the next export checkpoint. PNG compression may take time. The PNG notice reports horizontal × vertical pixels per character in the fitted artwork area. It warns of merged glyphs below roughly 6 pixels across or 10 pixels tall per cell. Legibility also depends on stroke shape, contrast and the font. Reduced PNG exports of newer ASCII masters average linear light. Native PNG preserves the font atlas detail, with small proportion corrections when cell and source ratios differ.

### Tighter rows in Alacritty

For the JetBrains Mono Nerd Font on Linux, slightly tighter rows can increase visible ink in Black mode. This example applies only to the launched window. Check descenders, proportions in Fit and navigation at your preferred font sizes.

```bash
alacritty -o font.offset.y=-2 -o font.glyph_offset.y=-1 -e asciigen --offline
```

### Viewing precision exports

- **TXT** contains printable ASCII and row breaks. Turn off word wrap and use a monospace font. It carries no color data.
- **ANSI** contains the same characters with terminal color instructions. An ordinary editor will show uncolored text or visible escape codes. On Linux, use `less -RS -- artwork.ansi` in a truecolor terminal and pan with the arrows. On Windows, use PowerShell 7 in Windows Terminal and run `Get-Content -LiteralPath .\artwork.ansi` for an ANSI preview. For no-wrap panning there, use `less -RS` from WSL, or reopen the artwork in the studio with F11 and F8. Use local and trusted ANSI files.
- **PNG** works in standard image viewers. Source pixels are the model or file input, grid columns and rows are printable characters, and PNG pixels sample those glyphs. A square artwork inside 4K is 2160 pixels across, and inside 8K it is 4320 pixels across. The empty sides of those canvases add no detail to the image.
- **SVG and HTML** contain styled text. Use the browser to zoom and pan. Its monospace font may differ from the configured terminal font.

| Square master | 4K pixels per column | 8K pixels per column |
| --- | ---: | ---: |
| 480 columns | 4.50 | 9.00 |
| 1920 columns | 1.125 | 2.25 |
| 3840 columns | 0.5625 | 1.125 |

At the finest grids, glyph strokes and the gaps between rows blend into individual pixels. Enlarging a reduced PNG can make that horizontal texture more visible. For glyph inspection, make a 480-column version with `/columns 480` and use `/save png native` or SVG within the browser-export limit. Native PNG reports when the full raster would exceed its pixel or dimension limits. To inspect a very large master at its original character resolution, use F11 and Full, or export TXT or ANSI and view it without line wrapping.

### Command line

```bash
asciigen --offline --image "photo.jpg" --precision rgb --style photographic --tui
asciigen --offline --image "photo.jpg" --precision gray --columns 240 --output fine.svg
asciigen --offline --image "photo.jpg" --precision rgb --columns 480 --output photo.png --pixels native
asciigen --offline --image "photo.jpg" --precision rgb --maximum --cuda-search --output large.ansi
```

Use `--precision rgb` or `--precision gray` with `--image PATH`. Select `--style ascii` (default) or `--style photographic`. For ASCII, choose `--background neutral` or `--background black` (default). Choose either `--maximum` or `--columns N` to override Automatic. `--tui` opens the studio and records history. `--full` starts on the full grid. Without the TUI, `--output FILE` creates a new file by extension (txt, ans, ansi, png, svg, html). Existing files are refused. Only PNG accepts `--pixels native|1080p|4k|8k|WIDTHxHEIGHT`. With no output file, direct conversion writes ANSI to stdout, fitted to an interactive terminal unless a width, Maximum or `--full` is requested. Direct conversion bypasses studio history. Use `--cuda-search` only with direct conversion and an installed CUDA-enabled PyTorch. Omit it for CPU. No model provisioning is needed.
