import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path

import psutil

from asciigen.agent.studio import Studio, read_image
from asciigen.config import PRESETS, ROOT, Settings
from asciigen.engine.animation import Control, frames
from asciigen.engine.imagegen import gpu_status
from asciigen.engine.render import demo, font_file, ratio
from asciigen.engine.store import Store


def log_status(message):
    print("".join(c if c.isprintable() else " " for c in message), file=sys.stderr)


def doctor(s):
    import httpx

    from asciigen.agent.planner import URL

    info = dict(
        python=sys.version.split()[0],
        cpu=platform.machine(),
        cores=os.cpu_count(),
        available_ram_mib=psutil.virtual_memory().available // 2**20,
        disk_free_gib=shutil.disk_usage(ROOT if ROOT.exists() else Path.home()).free // 2**30,
        gpu=gpu_status(),
        term=os.getenv("TERM"),
        font=s.font or font_file(),
        cell_ratio=ratio(s),
        terminal=shutil.get_terminal_size(),
        chafa=shutil.which("chafa"),
    )
    try:
        import torch

        info.update(
            torch=torch.__version__,
            torch_cuda=torch.version.cuda,
            cuda_usable=torch.cuda.is_available(),
        )
    except ImportError:
        info["torch"] = None
    try:
        with httpx.Client(trust_env=False, timeout=2) as c:
            info["ollama"] = [m["name"] for m in c.get(URL + "/api/tags").json()["models"]]
    except (httpx.HTTPError, ValueError, LookupError, TypeError) as e:
        info["ollama"] = str(e)
    return info


def benchmark(s):
    if sys.platform != "win32":
        import resource

    with tempfile.TemporaryDirectory() as d:
        studio = Studio(s, Store(d))
        im = demo()
        out = {}
        for i in ("cold", "warm"):
            t = time.perf_counter()
            result = studio.run("Relief sphere", image=im)
            out[i + "_pipeline_s"] = time.perf_counter() - t
        t = time.perf_counter()
        count = sum(1 for _ in frames(im, result.art, s, Control()))
        out.update(
            reveal_compute_s=time.perf_counter() - t,
            frames=count,
            peak_process_mib=(
                getattr(psutil.Process().memory_info(), "peak_wset") / 2**20
                if sys.platform == "win32"
                else resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
            ),
            cache_hit=result.cache_hit,
            quality=result.report,
        )
        return out


def main(argv=None):
    if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="ASCII//GEN · offline terminal art studio")
    group = p.add_mutually_exclusive_group()
    for name, help_text in [
        ("demo", "render a procedural relief sphere"),
        ("doctor", "inspect local runtime"),
        ("benchmark", "measure CPU pipeline and cache"),
    ]:
        group.add_argument("--" + name, action="store_true", help=help_text)
    group.add_argument("--prompt", help="generate character artwork")
    group.add_argument("--image", type=Path, help="convert a local image")
    group.add_argument("--text", help="typeset text offline")
    p.add_argument("--offline", action="store_true", help="offline inference (always enabled)")
    p.add_argument("--quality", choices=PRESETS, help="target character canvas")
    p.add_argument(
        "--generation",
        choices=["configured", "fast", "balanced", "quality"],
        help="diffusion generation mode",
    )
    p.add_argument(
        "--profile", action="store_true", help="collect synchronized timings (stderr or /stats)"
    )
    p.add_argument("--columns", type=int, help="target character width with aspect-correct height")
    p.add_argument("--seed", type=int)
    p.add_argument("--full", action="store_true", help="emit full preset dimensions")
    p.add_argument("--tui", action="store_true", help="open input in the interactive studio")
    p.add_argument("--config", type=Path)
    a = p.parse_args(argv)
    try:
        s = Settings.load(a.config)
        if a.profile:
            s.timing = True
        if a.generation:
            s.generation = a.generation
        if a.columns is not None:
            s.canvas_width = a.columns
            s.canvas_height = None
        if a.quality:
            s.preset = a.quality
        if a.seed is not None:
            s.seed = a.seed
        if a.doctor or a.benchmark:
            print(json.dumps(doctor(s) if a.doctor else benchmark(s), indent=2))
            return 0
        im = read_image(a.image) if a.image else demo() if a.demo else None
        prompt = (
            a.prompt or a.text or (a.image.name if a.image else "Relief sphere" if a.demo else None)
        )
        if (
            a.prompt is not None
            and not a.prompt.strip()
            or a.text is not None
            and not a.text.strip()
        ):
            raise ValueError("Enter a printable single-line prompt")
        studio = Studio(s)
        if a.tui or prompt is None:
            from asciigen.ui.app import StudioApp

            app = StudioApp(studio, (prompt, im, a.text is not None) if prompt else None)
            if a.generation:
                app.studio.s.generation = a.generation
            if a.quality:
                app.studio.s.preset = a.quality
            if a.seed is not None:
                app.studio.s.seed = a.seed
            if a.full:
                app.studio.s.fit = False
            app.run()
        else:
            # Plain stdout has no per-glyph terminal shading.
            s.terminal_shading = False
            bounds = None if a.full else shutil.get_terminal_size((100, 50))
            ctrl = Control()
            ctrl.profile = s.timing
            r = studio.run(
                prompt,
                image=im,
                text=a.text is not None,
                control=ctrl,
                bounds=bounds,
                log=log_status,
            )
            print(r.art)
            if ctrl.profile:
                print(json.dumps(ctrl.timings), file=sys.stderr)
        return 0
    except (Exception, KeyboardInterrupt) as e:
        message = str(e) or "interrupted"
        log_status("ASCII//GEN · " + message)
        return 130 if isinstance(e, KeyboardInterrupt) else 1
