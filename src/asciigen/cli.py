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
    p.add_argument(
        "--precision",
        choices=("rgb", "gray"),
        help="render --image or --prompt with font-aware precision matching",
    )
    p.add_argument(
        "--maximum",
        action="store_true",
        help="target 3840 precision columns within resource limits",
    )
    p.add_argument(
        "--style",
        choices=("ascii", "photographic"),
        help="precision stroke-only ASCII (default) or two-color photographic cells",
    )
    p.add_argument(
        "--background", choices=("black", "neutral"), help="uniform precision ASCII background"
    )
    p.add_argument("--output", type=Path, help="precision output file (.txt .ansi .png .svg .html)")
    p.add_argument("--pixels", help="PNG canvas native, 1080p, 4k, 8k or WIDTHxHEIGHT")
    p.add_argument("--cuda-search", action="store_true", help="opt into CUDA for CLI glyph search")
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
        if (
            a.output or a.maximum or a.pixels or a.cuda_search or a.style or a.background
        ) and not a.precision:
            raise ValueError("Use --image PATH or --prompt TEXT with --precision rgb or gray")
        if a.precision and (
            not (a.image or a.prompt)
            or (a.maximum and a.columns is not None)
            or (a.pixels and not a.output)
            or (a.tui and (a.cuda_search or a.output))
        ):
            raise ValueError(
                "Use --image PATH or --prompt TEXT with --precision rgb|gray [--maximum | --columns N] [--tui | --output FILE [--pixels SIZE]]"
            )
        if a.style == "photographic" and a.background is not None:
            raise ValueError("--background applies to precision ASCII")
        if a.columns is not None and not a.precision:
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
        studio = Studio(s) if a.prompt or a.tui or not a.precision else None
        spec = None
        if a.precision:
            from asciigen.engine.grid_export import FORMATS, export, export_notice, lines
            from asciigen.engine.precision import (
                PrecisionOptions,
                convert,
                cuda_search,
                dimensions,
                nearest,
            )

            width = "maximum" if a.maximum else a.columns if a.columns is not None else "auto"
            bounds = (
                shutil.get_terminal_size()
                if not (a.output or a.tui or a.full or a.maximum or a.columns)
                and sys.stdout.isatty()
                else None
            )
            options = PrecisionOptions(
                mode=a.precision,
                resolution=width,
                style=a.style or "ascii",
                background=a.background or "black",
            )
            spec = options
            if a.image:
                if bounds:
                    spec = dimensions(
                        im,
                        s,
                        options.mode,
                        options.resolution,
                        bounds,
                        style=options.style,
                        background=options.background,
                    )
                else:
                    spec = options.grid(im, s)
                log_status(spec.estimate)
            if not a.tui:
                fmt = a.output.suffix.lower()[1:] if a.output else "ansi"
                if fmt not in FORMATS:
                    raise ValueError("Choose a TXT, ANSI, SVG, HTML or PNG output")
                if a.pixels and fmt != "png":
                    raise ValueError("--pixels requires PNG output")
                search = cuda_search if a.cuda_search else nearest
                if a.prompt:
                    # This command converts one image and exits. Release the pipeline
                    # before allocating the precision master.
                    studio.slot.close()
                    ctrl = Control()
                    ctrl.profile = s.timing
                    result = studio.run(
                        a.prompt, precision=options, control=ctrl, search=search, log=log_status
                    )
                    if ctrl.profile:
                        print(json.dumps(ctrl.timings), file=sys.stderr)
                    grid = result.master
                    if grid is None:
                        if a.output:
                            if fmt != "txt":
                                raise ValueError("The prompt produced typography. Save as TXT.")
                            with a.output.open("x", encoding="ascii", newline="\n") as f:
                                f.write(result.art + "\n")
                        else:
                            print(result.art)
                        return 0
                else:
                    grid = convert(im, s, spec, search=search)
                notice = export_notice(grid.spec, s, fmt, a.pixels or "")
                if notice:
                    log_status(notice)
                if a.output:
                    log_status(str(export(a.output, grid, s, a.pixels or "")))
                else:
                    sys.stdout.writelines(lines(grid, "ansi"))
                return 0
        if a.tui or prompt is None:
            from asciigen.ui.app import StudioApp

            initial = (prompt, im, a.text is not None) if prompt else None
            if a.precision and a.image:
                initial = ("Local image", im, False)
            app = StudioApp(studio, initial, initial_spec=spec if a.precision else None)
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
