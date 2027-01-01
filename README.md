# ASCII//GEN

**An offline, AI-powered terminal artwork studio.**

Describe a scene, watch it take shape in characters, then revise it in conversation. ASCII//GEN converts a locally generated image or your own file into a grid you can scroll, copy and save. The terminal displays styled text without a terminal image protocol.

<!--
![Startup](assets/screenshots/startup.png)
![Anime portrait](assets/screenshots/anime.png)
![Samurai beneath the moon](assets/screenshots/samurai.png)
![Dragon emerging from darkness](assets/screenshots/dragon.png)
![Large ASCII lettering](assets/screenshots/typography.png)
![Terminal workspace](assets/screenshots/interface.png)
![Cinematic reveal](assets/screenshots/reveal.gif)
-->

## Features

- Generate scenes locally with Qwen3 8B and SDXL, or use the CPU for lettering and image conversion.
- Refine a prompt, request a variation or rerender the same image at up to 480 columns with `/save max`.
- Inspect a fitted or scrollable canvas in Textual. Choose printable ASCII, ANSI color or grayscale, Unicode blocks or Braille.
- Watch a skippable cinematic reveal. The default studio uses monochrome ANSI shading. Plain ASCII exports preserve characters and spaces without screen styling.
- Reopen cached work from local history. The planner and diffusion pipeline take turns using the GPU, with CPU offload for limited VRAM.

## Quick start

Install [Git](https://git-scm.com/downloads) and [Python 3.12](https://www.python.org/downloads/). These commands install the base dependencies in a project virtual environment and open a procedural demo. Run one platform's instructions.

### Linux

```bash
git clone https://github.com/axtr05/asciigen.git
cd asciigen
./scripts/setup.sh
.venv/bin/asciigen --offline --demo --tui
```

### Windows Terminal · PowerShell

**Native Windows GPU inference, terminal behavior and clipboard paste remain unverified for v0.7.0.** Use a 64-bit Python installation with the Python launcher.

```powershell
git clone https://github.com/axtr05/asciigen.git
cd asciigen
.\scripts\setup.ps1
.\.venv\Scripts\asciigen.exe --offline --demo --tui
```

If script execution is restricted, use the direct Python commands in [Installation](docs/install.md). Press **Ctrl+C** to exit. For a permanent `asciigen` command on either platform, see [User-local launchers](docs/install.md#user-local-launchers).

## Prerequisites

The demo, lettering and file conversion run on CPU. AI image generation requires NVIDIA CUDA, compatible [drivers](https://www.nvidia.com/Download/index.aspx), [PyTorch](https://pytorch.org/get-started/previous-versions/) and local model files. The tested Linux laptop has 16 GB RAM and a 6 GiB RTX 4050. Use a monospace TrueType font and a modern terminal. Plan for an internet connection during installation and model provisioning. [Hardware, disk budgets and Linux packages](docs/install.md#requirements)

## Model setup

Install [Ollama](https://ollama.com/download) and start its local service. Use `ollama serve` if it is stopped. From the checkout, run one of these commands.

| Models | Linux | PowerShell |
| --- | --- | --- |
| Qwen3 8B planner and SDXL Turbo | `./scripts/setup.sh --ai` | `.\scripts\setup.ps1 -AI` |
| Also include SDXL Base for quality | `./scripts/setup.sh --quality` | `.\scripts\setup.ps1 -Quality` |

Setup installs CUDA dependencies and asks before each missing model download. Qwen3 8B uses about 5.2 GB and each diffusion checkpoint about 7 GB. Review the [model terms](THIRD_PARTY_NOTICES.md) before accepting. Setup reuses Ollama's model store and the Hugging Face Hub cache. [Locations and offline checks](docs/install.md#model-provisioning)

After setup, use `asciigen --doctor` to inspect the system and `asciigen --offline` to open the studio. Use the executable path from Quick start until your launcher is on PATH. Runtime inference uses local files and Ollama at `127.0.0.1:11434`. The planner has a deterministic fallback.

## Getting started

1. **Launch.** Run `asciigen --offline` with the launcher on PATH, or use the virtual-environment executable shown in the installation instructions. Run `asciigen --offline --demo --tui` to try the interface without models.
2. **Generate.** With the models provisioned, enter `/balanced` and then `a lone samurai standing in heavy rain beneath the moon`. Press Enter after each line.
3. **Watch the reveal.** The default cinematic formation takes about 3.8 seconds after rendering. Press **Ctrl+K** to finish it immediately.
4. **See more detail.** Enter `/extreme` to rerender the same source on a larger canvas. Maximize the terminal or reduce its font size to make room for more characters.
5. **Inspect.** Press **F11**, then use **F8** if the status line says Fit. Pan with the arrow keys and Page Up or Page Down. Use **Esc** to return.
6. **Save or copy.** Press **Ctrl+S** to save the current grid, **Ctrl+Y** to copy it, or enter `/save max` to export at 480 columns.
7. **Reopen.** Press **F3**, move with **↑/↓**, then press **Enter** to open an entry.
8. **Clean up.** In **F3**, press **Space** to toggle marks or **Ctrl+A** to mark all. Press **Ctrl+D** to request deletion of the marked entries or the focused entry. Press **Y** to confirm or **N/Esc** to cancel. Use `/history clear` to request deletion of all entries.

## Precision image import

Open `/image` in the studio and enter a local PNG, JPEG, WebP, BMP, GIF or TIFF path. Choose RGB or Grayscale, a style, and **Automatic**, **Maximum** or **Custom** resolution. Maximum aims for up to 3840 columns and adjusts for aspect ratio and memory. A master can contain up to eight million characters. The renderer works on CPU by default. With CUDA-enabled PyTorch, `--cuda-search` optionally accelerates direct CLI glyph matching.

```bash
asciigen --offline --image "portrait.png" --precision rgb --background neutral --columns 480 --tui
asciigen --offline --image "portrait.png" --precision gray --columns 480 --output portrait-native.png --pixels native
```

**F8** toggles Fit and Full. Fit recomposes for the current viewport and Full preserves the master grid. **F11** opens inspection with keyboard panning. Resize the window or change font size without changing the master. **F3** opens history, where **Space** marks entries, **Enter** restores one and **Ctrl+D** requests confirmed deletion.

Use `/save max` for the full printable TXT grid and `/save ansi` for color in a truecolor terminal. `/save svg` and `/save html` produce styled text for browsers. `/save png native` preserves the font atlas detail within the native limit of 100 MP and 16,384 pixels per side. `/save png 4k` and `/save png 8k` retain source proportions in fixed-size raster canvases. At very high character counts these PNG sizes show the composition, with fewer pixels available per glyph. [Export commands, limits and viewing instructions](docs/commands.md#viewing-precision-exports)

## Rendering modes

| Style | What depicts the image |
| --- | --- |
| **ASCII · Black** | Printable glyphs on a uniform black background. |
| **ASCII · Neutral** | Printable glyphs on a uniform middle-gray background. Dark and light strokes carry the detail. |
| **Photographic** | A hybrid ANSI visualization with colored glyphs and image-dependent cell backgrounds. The filled cells also depict the image. |

Genuine ASCII uses printable glyphs exclusively on a uniform background. Each glyph covers part of its cell, and at small font sizes the vacant space blends visually with the strokes. Black reduces apparent brightness. Neutral can improve brightness while reducing saturation or contrast. More character columns can reveal detail without making the image brighter. Photographic reproduces color more closely using colored ANSI cells. The accepted Linux build passed 11 of 12 physical checks. Absolute photographic color fidelity in strict ASCII remains limited.

## Gallery

The slots below specify the images for a future approved gallery. Compare the same source and framing across all six style examples. [Media filenames and approval checklist](assets/screenshots/README.md)

| Style | RGB example | Grayscale example |
| --- | --- | --- |
| ASCII Black | Pending · `black-rgb.png` | Pending · `black-gray.png` |
| ASCII Neutral | Pending · `neutral-rgb.png` | Pending · `neutral-gray.png` |
| Photographic | Pending · `photographic-rgb.png` | Pending · `photographic-gray.png` |

### AI-generated ASCII artwork

Pending · `ai-ascii.png` · A local prompt rendered as printable glyphs.

### High-resolution ASCII portraits

Pending · `precision-portrait.png` · The full RGB or grayscale portrait at readable scale.

### Individual ASCII characters

Pending · `glyph-detail.png` · A magnified crop showing the printable strokes and spacing.

### Full-terminal workspace

Pending · `terminal-workspace.png` · The complete terminal in inspection mode.

### Native and high-resolution PNG exports

Pending · `native-export.png` and `high-resolution-export.png` · Preview the glyph-level native export alongside a 4K or 8K overview.

## Try it

Enter one line at a time in the studio.

```text
anime girl
make her look towards the moon
render it at 480 columns
make another version
/back
banana
monolith
a lone samurai standing in heavy rain beneath the moon
a terrifying dragon emerging from darkness
extraordinary
```

A scene edit regenerates the image from the prompt and retained direction. Character identity and pose can change. Rendering changes reuse the existing image. Standalone nonvisual words such as `extraordinary` become large ASCII lettering.

```bash
asciigen --demo
asciigen --text ORBIT
asciigen --image portrait.png --tui
asciigen --offline --generation fast --prompt "a single banana" --seed 187
```

## Generation modes

Enter a slash command by itself before your next visual prompt. On the CLI use the corresponding `--generation` flag, for example `asciigen --offline --generation balanced --prompt "a single banana" --tui`. The three modes use the checkpoint scheduler. The planner uses local Qwen3 8B when available.

| Studio | CLI | Source image | Best for |
| --- | --- | --- | --- |
| `/fast` | `--generation fast` | `stabilityai/sdxl-turbo`, 512×512, 1 step | Lower-latency drafts |
| `/balanced` | `--generation balanced` | `stabilityai/sdxl-turbo`, 512×512, 4 steps | Recommended quality-to-speed compromise |
| `/quality` | `--generation quality` | `stabilityai/stable-diffusion-xl-base-1.0`, 1024×1024, 28 steps | Highest supported source-image fidelity. Requires the optional Base checkpoint |

The default configured mode follows the TOML file and ships with four-step Turbo. See [Performance](#performance) for measured timings.

## ASCII rendering and resolution

Source-image pixels come from diffusion or a local file. The renderer samples the source into a grid of character columns and rows. Character density is how many cells depict the scene. The custom quality renderer scores candidate grids for fidelity. `--quality` selects a character canvas preset, and the TOML `quality` setting controls candidate search and the default step count in configured generation. The viewport is the portion the terminal can show.

| Studio command | CLI preset | Character canvas target |
| --- | --- | --- |
| `/standard` | `--quality standard` | Up to 100×50 |
| `/high` | `--quality high` | Up to 160×80 |
| `/ultra` | `--quality ultra` | Up to 240×120, default |
| `/extreme` | `--quality extreme` | Up to 320×160 |
| `/gallery` | `--quality gallery` | 400 columns, proportional height |
| `/master` | `--quality master` | 480 columns, proportional height |

Preset width and height can shrink to preserve the source aspect ratio, or to fit the viewport. Switching a preset rerenders the loaded source. Use `/rerender` after adjusting rendering settings, `/columns 480` for a width-led full canvas, or `/save max` for a fresh 480-column export from the retained image. These operations reuse the source image without diffusion. Try `/palette .:+#@`, `/ascii`, `/gray`, `/color`, `/blocks` or `/braille` for other character styles.

## Viewing more detail with F8, F11 and terminal zoom

- **F8** toggles fitted and full canvas. Fit shrinks the grid to the available viewport. Full keeps the stored character canvas scrollable. Precision Fit rebuilds from the imported source for the current geometry.
- **F11** opens inspection, hides the input and focuses the canvas. Use the arrows and Page Up/Page Down to pan. **Esc** leaves inspection when there is no active work. Outside inspection, use **Tab** to focus the canvas for scrolling.
- **Terminal zoom** changes how many character cells are visible. Try **Ctrl+-** to shrink the font and **Ctrl+0** to reset on Alacritty for Linux or Windows Terminal. Bindings can vary with your terminal settings and keyboard layout. [Alacritty defaults](https://alacritty.org/config-alacritty-bindings.html) · [Windows Terminal font actions](https://learn.microsoft.com/en-us/windows/terminal/customize-settings/actions#adjust-font-size)

**Maximum detail.** With image artwork open, enter `/columns 480`, then press **F11**. The command already turns fitting off. If a 160-column terminal shows only part of the 480-column grid, the rest is available by panning. Widen the terminal or reduce its font size to see more at once. Press **Esc** to return, then use `/save max` for a file you can view with wrapping disabled.

## Save and copy

| Key or command | Result |
| --- | --- |
| **Ctrl+Y** or `/copy` | Copy the current static character grid with ANSI styling stripped |
| **Ctrl+S** or `/save` | Save the current static grid, using its current fit or full dimensions |
| `/save original` | Save the initial grid of the current artwork, before viewport refitting |
| `/save max` | Render the retained image to 480 columns and save it. Use `/save` for typography |

The studio assigns a unique filename in `outputs/` under an editable checkout. A wheel install uses `$XDG_DATA_HOME/asciigen/outputs` or `~/.local/share/asciigen/outputs` by default, under the user's home on either platform. Studio save commands accept only the options in the table. Provide a custom name or location by redirecting CLI output or moving the exported file. The studio shows the save path in its status or conversation log. [Precision master export formats](docs/commands.md#viewing-precision-exports)

ASCII files are plain character grids, including spaces. Interactive monochrome shading colors the terminal cells without changing those characters. Explicit grayscale and color modes save ANSI escape sequences in `.ans` files. Clipboard support depends on the platform and terminal. Use Ctrl+S if clipboard access fails.

For a custom plain-text export from an image in the current directory, run one of the following. These examples use `config.example.toml` to select the default ASCII mode. Use the installed `asciigen` executable path if it is outside PATH.

**Linux**

```bash
asciigen --offline --config config.example.toml --image portrait.png --columns 480 --full > "$HOME/portrait-480.txt"
less -S "$HOME/portrait-480.txt"
```

Open exports in `less -S` and pan with the arrows. Press `q` to leave.

**Windows PowerShell**

```powershell
cmd /d /c 'asciigen --offline --config config.example.toml --image portrait.png --columns 480 --full > portrait-480.txt'
notepad .\portrait-480.txt
```

Turn off **Word wrap** in your editor and use a monospace font. The Windows example uses cmd redirection to preserve the CLI's output encoding across PowerShell versions.

## Keyboard shortcuts and commands

| Keys | Action |
| --- | --- |
| Enter | Send a prompt or command |
| F1 / F2 / F3 / F4 | Help, conversation, history or latest artwork in the session |
| F6 | Focus the prompt |
| F8 / F11 | Toggle fitted canvas or enter/leave inspection |
| Ctrl+K | Skip the animation |
| Ctrl+Y / Ctrl+S | Copy or save the current grid |
| Ctrl+P / Ctrl+N | Recall older prompts or return toward your draft |
| ↑/↓ / Enter in History | Navigate or reopen |
| Space / Ctrl+A in History | Mark or unmark an entry, or mark all |
| Ctrl+D in History | Request deletion |
| Y / N / Esc at the deletion prompt | Confirm or cancel |
| Esc / Ctrl+C | Cancel or return, or exit the app |

Type `/` for suggestions and press Right to complete a command. Try `/text hello` for local lettering, `/animation quick` for a shorter reveal, `/context` for the current artwork's direction, and `/stats` for diagnostics. Use `/back` to revisit earlier work or `/new` to start a fresh conversation. Deleted entries are removed from history navigation. If you delete the currently displayed artwork, the canvas stays open for viewing or exporting until you replace it. [Full command and configuration reference](docs/commands.md)

## Configuration and privacy

For an editable install, copy [config.example.toml](config.example.toml) to `config.toml` in the checkout. Prompts, history, UI preferences and cached work live in `.runtime/`. Exports go to `outputs/`. Cache eviction can make older history entries unavailable. Save important work separately. [Configuration reference and preference recovery](docs/commands.md#configuration)

## Performance

Historical Linux measurements on an RTX 4050 Laptop GPU (6141 MiB, approximately 55 W) with sequential CPU offload. Fast mode used 512² Turbo, one step, three ASCII candidates and a 240-column canvas.

| Time to validated text | First request | Median of four later new prompts |
| --- | ---: | ---: |
| Complete planning | 9.33 s | 9.68 s |
| UNet denoising | 1.33 s | 0.93 s |
| ASCII conversion and scoring | 0.47 s | 0.44 s |
| End to end, including loading and other work | 16.74 s | 12.47 s |

The first request used a new process, empty application cache and unloaded planner. Later prompts reused the process. Across five existing plans, a new seed took a median 2.61 s and a repeat seed 14.1 ms. Separate three-run diffusion trials measured 4.60 s for reused four-step Turbo and 48.74 s for 28-step SDXL Base. Hardware, memory pressure and cache state affect timings. Playback adds 3.8 s for cinematic, 1.1 s for quick or 6.3 s for extended. Use `/animation instant` to skip it.

## Troubleshooting

Run `asciigen --doctor`. Check `ollama list` for the planner and rerun the appropriate setup for missing weights. Try `/fast` if GPU memory is tight. Use `--image`, `--text` or `--demo` on CPU. For clipboard failures use Ctrl+S. [Installation, offline, Windows, display and export fixes](docs/install.md#troubleshooting)

## Roadmap

Planned work includes high-resolution prompt-to-ASCII generation, prompt-generated RGB and grayscale precision artwork, and prompt-generated Photographic visualization. Other plans include custom character palettes with selection, deselection and addition, video import and animated ASCII rendering, and high-resolution video export with configurable frame rates.

## License

Original ASCII//GEN software is available under the [MIT license](LICENSE). [Third-party dependencies and model terms](THIRD_PARTY_NOTICES.md) apply separately. [Release history](CHANGELOG.md)

## Support

[Add your own screenshots or a reveal GIF](assets/screenshots/README.md). The comparison gallery lists the filenames to use after review.

[Report a problem](https://github.com/axtr05/asciigen/issues) with a minimal example and your platform details. Remove private prompts, paths and credentials before sharing logs.

<!-- [Buy me a coffee](https://www.buymeacoffee.com/REPLACE_WITH_USERNAME) -->
