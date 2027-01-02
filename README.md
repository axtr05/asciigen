# ASCII//GEN

Turn text prompts and existing images into detailed terminal character art. AI generation runs offline after setup.

**Buy Me a Coffee** · Link coming soon.
<!-- Replace the support line with your Buy Me a Coffee link when ready. -->

## Example artwork

| RGB | Grayscale |
| --- | --- |
| [Example image — RGB ASCII Black] | [Example image — Grayscale ASCII Black] |
| [Example image — RGB ASCII Neutral] | [Example image — Grayscale ASCII Neutral] |
| [Example image — RGB Photographic] | [Example image — Grayscale Photographic] |

[Example image — AI-generated artwork]

[Example image — High-resolution portrait]

[Example image — Magnified ASCII characters]

[Example image — Full terminal workspace]

[Example image — Native PNG export]

[Example image — 4K or 8K export]

[Gallery filenames and instructions](assets/screenshots/README.md)

<!--
![Startup](assets/screenshots/startup.png)
![Anime portrait](assets/screenshots/anime.png)
![Samurai beneath the moon](assets/screenshots/samurai.png)
![Dragon emerging from darkness](assets/screenshots/dragon.png)
![Large ASCII lettering](assets/screenshots/typography.png)
![Terminal workspace](assets/screenshots/interface.png)
![Cinematic reveal](assets/screenshots/reveal.gif)
-->

## Installation

Install Git and Python 3.12. The demo and image import work without AI models.

### Linux

```bash
git clone https://github.com/axtr05/asciigen.git   # Download the project
cd asciigen                                      # Open the project folder
./scripts/setup.sh                               # Create the environment and install the app
.venv/bin/asciigen --offline --demo --tui          # Open the model-free demo
```

### Windows PowerShell

```powershell
git clone https://github.com/axtr05/asciigen.git      # Download the project
cd asciigen                                         # Open the project folder
.\scripts\setup.ps1                                  # Create the environment and install the app
.\.venv\Scripts\asciigen.exe --offline --demo --tui  # Open the model-free demo
```

For text-to-image generation, install the local models first. See [model setup](docs/install.md#model-provisioning), [hardware and storage requirements](docs/install.md#requirements), [launcher setup](docs/install.md#user-local-launchers) and [troubleshooting](docs/install.md#troubleshooting).

## Quick start

Use the executable above until the launcher is on your PATH.

```bash
asciigen --offline   # Open the studio
```

1. Type `/image` and enter a path to a picture on your computer. Choose a style and press Enter.
2. With the AI models ready, type `/precision` and choose a preset, style and width. Then try a prompt like **a samurai beneath cherry blossoms**.
3. Try **make it grayscale** to reuse that image. **Add a moon behind the samurai** asks the AI to generate an edited scene.

## Commands and keys

Inside the studio, enter only the command before the comment.

```text
/precision          # Set the style, width and AI preset for new prompts
/precision current  # Rerender the current image without AI
/classic            # Return to Classic for new prompts
/context            # Check the active settings
/image              # Import an image from your computer
/columns 480        # Set the artwork width to 480 characters
/save png 8k        # Export an 8K PNG
```

Use `/fast` for drafts, `/balanced` for everyday generation, or `/quality` with the optional SDXL Base model. These presets affect the generated image. The character grid has its own settings.

| Key | Action |
| --- | --- |
| **F1** | Show help |
| **F3** | Open history. Use arrows and Enter to reopen artwork |
| **F8** | Switch between fitted and full artwork |
| **F11** | Enter inspection. Use arrows to pan |
| **Ctrl+K** | Skip the reveal |
| **Ctrl+Y / Ctrl+S** | Copy text / save artwork |
| **Esc / Ctrl+C** | Cancel or go back / quit |

[Full command and keyboard reference](docs/commands.md) · [Configuration](docs/commands.md#configuration)

## Rendering modes

Precision offers RGB and Grayscale with three styles.

- **ASCII Black** uses printable characters on black.
- **ASCII Neutral** uses printable characters on a uniform gray background.
- **Photographic** uses colored characters and individual cell backgrounds. It is a hybrid ANSI view.

Pick **Automatic**, **Maximum** or **Custom** to set the character grid. Maximum aims for 3840 columns, depending on the image and available memory.

## Exporting artwork

```text
/save txt         # Save the full precision grid as plain text
/save ansi        # Keep color for a compatible terminal
/save png 4k      # Export a 4K overview
/save png native  # Keep the font's pixel detail if the grid fits
/save svg         # Save scalable characters within the browser export limit
/save html        # Save styled characters for a browser
```

[Format limits and viewing tips](docs/commands.md#viewing-precision-exports)

## Known limitations

- ASCII Black can appear dark because characters fill only part of each cell. ASCII Neutral looks brighter and can soften colors. Photographic gets closer to the source by coloring whole cells.
- Very wide grids can blur into bands in a 4K or 8K PNG. Use a smaller grid with native PNG or SVG for close-ups. Use F11 and Full or a no-wrap ANSI viewer to inspect the largest masters.
- A scene edit can regenerate the entire image. The subject's appearance, pose and background can change.
- Native Windows GPU inference, terminal behavior and clipboard paste remain unverified.

## Future features

Planned work includes subject-preserving image editing, landscape and portrait generation, custom dimensions and terminal-fill generation, improved Classic ASCII authenticity, custom character palettes and video-to-ASCII rendering.

## License

[MIT](LICENSE) · [Third-party notices and model licenses](THIRD_PARTY_NOTICES.md) · [Changelog](CHANGELOG.md)
