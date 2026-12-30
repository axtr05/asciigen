# ASCII//GEN

**An offline, AI-powered terminal artwork studio.**

Describe a scene, watch it take shape in characters, then revise it in conversation. ASCII//GEN converts a locally generated image or your own file into a grid you can scroll, copy and save. Every mark is a text character. The terminal needs no image protocol.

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

**Windows GPU generation and interactive desktop behavior await physical verification.** Use a 64-bit Python installation with the Python launcher.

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

| Studio | CLI | Local checkpoint | Source pixels | Steps |
| --- | --- | --- | --- | --- |
| `/fast` | `--generation fast` | SDXL Turbo | 512×512 | 1 |
| `/balanced` | `--generation balanced` | SDXL Turbo | 512×512 | 4 |
| `/quality` | `--generation quality` | SDXL Base 1.0 | 1024×1024 | 28 |

The default `configured` mode follows your TOML settings and starts with four-step Turbo.

## Character resolution

`--quality` chooses the text canvas. Choose `/standard` (100×50), `/high` (160×80), `/ultra` (240×120, default) or `/extreme` (320×160) to rerender. Gallery and master target 400 and 480 columns with proportional height. The image shape, cell aspect ratio and available rows and columns determine fitted detail. A small terminal can hide fine features. Use F11, reduce the font size or switch to full resolution with F8.

## Controls

| Action | Keys or commands |
| --- | --- |
| Send, recall, focus input | Enter, Ctrl+P / Ctrl+N, F6 |
| Help, conversation, history, latest work | F1, F2, F3, F4 |
| Inspect and pan | F11, arrows, Page Up / Page Down |
| Skip reveal, cancel, quit | Ctrl+K, Esc, Ctrl+C |
| Copy, save, export at 480 columns | Ctrl+Y, Ctrl+S, `/save max` |
| Revisit, rerender, start over | `/back`, `/rerender`, `/new` |
| Style | `/text hello`, `/palette .:+#@`, `/color`, `/braille`, `/blocks`, `/ascii` |

Type `/` for suggestions. [Every CLI option, shortcut and slash command](docs/commands.md)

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

## License

Original ASCII//GEN software is available under the [MIT license](LICENSE). [Third-party dependencies and model terms](THIRD_PARTY_NOTICES.md) apply separately. [Release history](CHANGELOG.md)

## Support

[Report a problem](https://github.com/axtr05/asciigen/issues) with a minimal example and your platform details. Remove private prompts, paths and credentials before sharing logs.

<!-- [Buy me a coffee](https://www.buymeacoffee.com/REPLACE_WITH_USERNAME) -->
