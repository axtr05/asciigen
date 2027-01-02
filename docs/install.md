# Installation and offline use

## Requirements

Use 64-bit Linux or Windows 10/11, a modern UTF-8 terminal such as Alacritty or Windows Terminal, and a monospace TrueType font. Python 3.11+ is required by the package. Choose **Python 3.12** for these scripts and the tested CUDA stack. Other Python versions depend on compatible wheels. Linux was tested on Omarchy. Debian/Ubuntu instructions are provided for compatible installations. Physical Windows GPU operation is unverified.

There is no established universal hardware minimum. These are planning estimates for a modern x86-64 CPU, with lower targets and suggested headroom. The reference laptop had a Ryzen 7 7435HS, roughly 15 GiB usable RAM, and an NVIDIA RTX 4050 Laptop GPU with 6141 MiB VRAM.

| Workload | CPU estimate | RAM target / preferred | VRAM target / preferred |
| --- | --- | --- | --- |
| Demo, text, local image | 2+ cores | 2 / 4 GB | None required |
| Fast, 512² | 4+ cores | 16 / 24 GB | 6 / 8 GB |
| Balanced, 512² | 4+ cores | 16 / 24 GB | 6 / 8 GB |
| Quality, 1024² | 4+ cores | 16 / 32 GB | 6 / 12 GB |

The AI modes use NVIDIA CUDA. CPU offload still requires the GPU. Setup selects [PyTorch 2.9.1 with CUDA 12.8](https://pytorch.org/get-started/previous-versions/). Use a recent compatible driver. NVIDIA lists 570.26 on Linux and 570.65 on Windows for [CUDA 12.8 GA](https://docs.nvidia.com/cuda/archive/12.8.0/cuda-toolkit-release-notes/index.html). The wheel supplies runtime libraries. Check `nvidia-smi` and the CLI's `cuda_usable` result.

Measured Linux disk usage was about 244 MiB for a development environment without AI, 7.1 GiB for the original AI environment, 5.2 GB for Ollama's Qwen3 8B, 6.5 GiB for Turbo and 6.7 GiB for Base. Allow roughly 1 GB for demo setup, 30 GB free for Turbo or 40 GB for both checkpoints, including working space for installers. Reserve another 512 MiB for the default artwork cache plus history and exports. Actual usage varies with package versions, cache sharing and platform.

## Install

Install [Git](https://git-scm.com/downloads), [Python](https://www.python.org/downloads/) and pip. Clone the repository as shown in the [installation commands](../README.md#installation). Use an internet connection for initial packages and requested weights.

- **Arch and Omarchy** need Python with venv, fontconfig and a monospace font such as `ttf-dejavu`. If the rolling system Python is too new for your CUDA wheels, select a separate 3.12 interpreter with `PYTHON=/path/to/python3.12 ./scripts/setup.sh`.
- **Debian and Ubuntu** need the matching Python venv package, e.g. `python3.12-venv`, plus `fontconfig` and `fonts-dejavu-core`. Install through your distribution's package manager if missing. For Wayland clipboard support use `wl-clipboard`. Chafa is an optional external renderer.
- **Windows** uses the Python launcher and Consolas by default. Use PowerShell in Windows Terminal. If local scripts are restricted, invoke Python directly below. Keep your execution policy in place.

Run the setup wrapper again to add dependencies to the project environment. The equivalent direct commands from the repository root are

```bash
python3.12 -m venv .venv
.venv/bin/python scripts/setup.py
.venv/bin/asciigen --demo --tui
```

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe scripts\setup.py
.\.venv\Scripts\asciigen.exe --demo --tui
```

Append `--ai` or `--quality` to the Python setup command for AI support. For a package-only install in an active venv use `python -m pip install .` or install a locally built wheel with pip. The setup scripts use an editable install, so keep the checkout in place.

## Model provisioning

1. Install [Ollama for Linux or Windows](https://ollama.com/download). Start the Windows app or your local service. If needed, run `ollama serve` in a separate terminal. Check `ollama list`. The studio connects to the loopback API on port 11434.
2. Run `./scripts/setup.sh --ai` or `.\scripts\setup.ps1 -AI`. Use `--quality` or `-Quality` to add Base. Dependencies install first. Review [model licenses](../THIRD_PARTY_NOTICES.md) and answer each download question. Declining a missing model leaves setup incomplete. The CPU tools still work.
3. After installing AI dependencies, rerun just the provisioning step with `.venv/bin/python scripts/provision.py` or `.\.venv\Scripts\python.exe scripts\provision.py`. Add `--quality` to include Base, `--check` to inspect local files only, or both. File checks cover the model index, scheduler, tokenizer and FP16 components. They do not exercise inference.
4. Run `asciigen --doctor`, then `asciigen --offline`. Keep Ollama running for Qwen. For an offline check, disconnect external networking while retaining loopback, then enter `banana`. Demo and lettering work without the service.

Ollama uses its service user's model directory (often `~/.ollama/models`, `/usr/share/ollama/.ollama/models` or `%USERPROFILE%\.ollama\models`), configurable via `OLLAMA_MODELS` for the server. Hugging Face uses the current user's cache, normally `~/.cache/huggingface/hub`, including under the Windows user profile. Keep `HF_HOME` and `HF_HUB_CACHE` consistent between setup and use. On Windows, cache deduplication can require symlink privileges and extra disk space may be needed. The application loads snapshots locally and never initiates weight downloads.

## User-local launchers

Linux, from the checkout root, with `~/.local/bin` on PATH

```bash
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/.venv/bin/asciigen" "$HOME/.local/bin/asciigen"
```

If needed run `export PATH="$HOME/.local/bin:$PATH"` in your shell and add that line to your own startup file for future sessions. The symlink command refuses to replace existing files.

Windows, from the checkout root, creates a command wrapper in a per-user directory. Add the printed directory to **User variables → Path** in Windows Environment Variables, then open a new terminal.

```powershell
$bin = Join-Path $env:LOCALAPPDATA 'ASCIIgen\bin'
New-Item -ItemType Directory -Force -Path $bin | Out-Null
$exe = (Resolve-Path .\.venv\Scripts\asciigen.exe).Path
$cmd = Join-Path $bin 'asciigen.cmd'
New-Item -ItemType File -Path $cmd -Value ('@"' + $exe + '" %*')
$bin
```

Use `asciigen` from any directory. Recreate the launcher if you move the checkout.

## Troubleshooting

- **Install fails** — Check Python 3.12, matching venv support, disk space and internet access. On Windows, use the direct Python commands above. For PyTorch DLL errors check the [Microsoft Visual C++ runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).
- **Offline startup or missing models** — Confirm the same user and cache paths, check `ollama list`, then run the provisioning check. Reconnect for missing downloads. If Ollama is unreachable the studio falls back to local prompt rules.
- **CUDA memory or driver errors** — Check `asciigen --doctor` and `nvidia-smi`. Free competing VRAM, select `/fast` and use sequential offload. If CUDA is unavailable use the CPU tools.
- **Clipping or distorted proportions** — Try F8, F11 and a smaller terminal font. Set `font` to an installed monospace TTF path and `cell_ratio` to cell width divided by height when pixel geometry is unavailable. Disable line wrapping in file viewers.
- **Clipboard** — On Wayland check `wl-copy`. Windows invokes Windows PowerShell's Set-Clipboard with text on stdin. Terminal clipboard requests may be blocked. Use Ctrl+S for a file.
- **Export errors** — Check free space and write access to the [output location](commands.md#configuration). Use `/save` for lettering. Maximum resolution requires a retained image.

## Development

Use `./scripts/setup.sh --dev` or `.\scripts\setup.ps1 -Dev`. In the venv run `python -m pytest -q`, `ruff check`, `ruff format --check`, `mypy`, and `python -m pip wheel --no-deps -w dist .`. Optional Chafa tests need its executable on PATH. Only set `ASCIIGEN_GPU_TEST=1` on a provisioned NVIDIA system with a dedicated Ollama session. The five integration checks use real inference and exercise runner unloading.
