"""Read local inventory without initializing inference or changing the desktop."""

import os
import shutil
import subprocess
import sys
from importlib.util import find_spec

import httpx

from asciigen.agent.planner import URL, local_model
from asciigen.engine.imagegen import gpu_status, snapshot


def inventory(settings):
    s = settings.inference_settings()
    name = s.deep_model if s.deep else s.model
    try:
        with httpx.Client(base_url=URL, trust_env=False, timeout=1) as client:
            local_model(client, name)
        planner = f"{name} installed"
    except (httpx.HTTPError, LookupError, ValueError, TypeError):
        planner = f"{name} unavailable · fallback planner"

    missing = [
        m
        for m in (
            "torch",
            "diffusers",
            "transformers",
            "accelerate",
            "safetensors",
            "huggingface_hub",
        )
        if find_spec(m) is None
    ]
    model = {
        "stabilityai/sdxl-turbo": "SDXL Turbo",
        "stabilityai/stable-diffusion-xl-base-1.0": "SDXL Base",
    }.get(s.checkpoint, s.checkpoint)
    if missing:
        model = "Missing " + ", ".join(missing)
    else:
        try:
            path = snapshot(s)
            components = ("unet", "vae", "text_encoder", "text_encoder_2")
            weights = all(
                any(f.is_file() for f in (path / part).glob("*fp16*.safetensors"))
                for part in components
            )
            model += " weights found" if weights else " · incomplete weights"
        except (RuntimeError, OSError, ValueError):
            model += " · missing local files"
    try:
        gpu = gpu_status()
    except (OSError, subprocess.SubprocessError, ValueError):
        gpu = None
    device = (
        f"{gpu['name']} · {gpu['free']} MiB free"
        if gpu
        else "NVIDIA GPU unavailable · use /text or --image"
    )
    if s.backend == "chafa" and not shutil.which("chafa"):
        model += " · chafa missing"
    return planner, model, device


WINDOWS = sys.platform == "win32"


async def copy_grid(plain, terminal_copy):
    import asyncio

    if WINDOWS:
        shell = os.path.join(
            os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
        )
        try:
            await asyncio.to_thread(
                subprocess.run,
                [
                    shell,
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "$ErrorActionPreference='Stop'; [Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())",
                ],
                input=plain.encode(),
                capture_output=True,
                check=True,
                timeout=5,
            )
            return "Set-Clipboard accepted artwork"
        except (OSError, subprocess.SubprocessError):
            return "Clipboard failed · use Ctrl+S to save"
    if os.getenv("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
        try:
            await asyncio.to_thread(
                subprocess.run,
                ["wl-copy", "--type", "text/plain;charset=utf-8"],
                input=plain.encode(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=3,
            )
            return "wl-copy accepted artwork"
        except (OSError, subprocess.SubprocessError):
            return "wl-copy failed · use Ctrl+S to save"
    try:
        terminal_copy(plain)
    except Exception:
        return "Clipboard unavailable · use Ctrl+S to save"
    return "Terminal copy requested · unconfirmed · Ctrl+S saves"
