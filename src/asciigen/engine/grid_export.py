"""Static exports built exclusively from the printable grid and its two colors."""

import math
import re
import shutil
from html import escape
from pathlib import Path

import numpy as np
import psutil
from PIL import Image

from asciigen.engine.ink import atlas
from asciigen.engine.precision import NEUTRAL_BACKGROUND, grid_font
from asciigen.engine.quality import PRINTABLE

SIZES = {"1080p": (1920, 1080), "4k": (3840, 2160), "8k": (7680, 4320)}
FORMATS = {"txt", "ans", "ansi", "png", "svg", "html"}
NATIVE_MAX_PIXELS = 100_000_000
NATIVE_MAX_SIDE = 16384
SRGB = np.arange(256, dtype=np.float32) / 255
LINEAR = np.where(SRGB <= 0.04045, SRGB / 12.92, ((SRGB + 0.055) / 1.055) ** 2.4)


def encode_srgb(values):
    values = np.clip(values, 0, 1)
    encoded = np.where(values <= 0.0031308, values * 12.92, 1.055 * values ** (1 / 2.4) - 0.055)
    return np.rint(255 * encoded).astype(np.uint8)


def pixel_ratio(spec):
    # Old masters only have a cell aspect. New imports preserve the exact
    # source shape independently of grid rounding and the current terminal.
    return spec.source_aspect or spec.width * spec.aspect / spec.height


def font_masks(spec, settings):
    return atlas(PRINTABLE, grid_font(settings, spec.style), settings.font_px)


def canvas_size(spec, pixels, settings=None):
    if pixels.lower() == "native":
        _, cell_height, cell_width = font_masks(spec, settings).shape
        aspect = pixel_ratio(spec)
        width = max(spec.width * cell_width, math.ceil(spec.height * cell_height * aspect))
        height = math.ceil(width / aspect)
        if width * height > NATIVE_MAX_PIXELS or max(width, height) > NATIVE_MAX_SIDE:
            raise ValueError(
                f"Native PNG needs {width}×{height} pixels. "
                "Limit is 100 MP and 16384 per side. Use fewer columns, 8k or ANSI."
            )
        return width, height
    if not pixels:
        ratio = pixel_ratio(spec)
        width = min(10 * spec.width, 7680, 7680 * ratio, math.sqrt(39_900_000 * ratio))
        return max(1, round(width)), max(1, round(width / ratio))
    if pixels.lower() in SIZES:
        return SIZES[pixels.lower()]
    if re.fullmatch(r"[1-9][0-9]{0,4}[xX][1-9][0-9]{0,4}", pixels):
        w, h = map(int, pixels.lower().split("x"))
        if w * h <= 40_000_000 and max(w, h) <= 16384:
            return w, h
    raise ValueError("Use native, 1080p, 4k, 8k or WIDTHxHEIGHT up to 40 MP and 16384 per side")


def artwork_size(spec, width, height):
    aspect = pixel_ratio(spec)
    return max(1, round(min(width, height * aspect))), max(1, round(min(height, width / aspect)))


def export_notice(spec, settings, fmt, pixels=""):
    if fmt == "png":
        width, height = canvas_size(spec, pixels, settings)
        art_width, art_height = artwork_size(spec, width, height)
        x_pitch, y_pitch = art_width / spec.width, art_height / spec.height
        message = f"PNG {width}×{height} · {x_pitch:.1f}×{y_pitch:.1f} px/cell"
        return message + (" · fine glyphs may merge" if x_pitch < 6 or y_pitch < 10 else "")
    if fmt in {"txt", "ans", "ansi"} and spec.width >= 960:
        return f"{spec.width} columns · full grid · use a no-wrap viewer"
    return ""


def raster(grid, settings, pixels="", check=lambda: None):
    spec = grid.spec
    w, h = spec.size
    width, height = canvas_size(spec, pixels, settings)
    if width * height * 8 + 128 * 2**20 > psutil.virtual_memory().available // 2:
        raise ValueError("Insufficient RAM for PNG. Choose a smaller canvas.")
    rw, rh = artwork_size(spec, width, height)
    background = NEUTRAL_BACKGROUND if spec.background == "neutral" else 0
    result = Image.new("RGB", (width, height), (background,) * 3)
    masks = font_masks(spec, settings)
    _, ch, cw = masks.shape
    # Average emitted light for reduced exports of the revised stroke style.
    # Preserve the older composition for Photographic and existing masters.
    neutral = spec.style == "ascii" and spec.background == "neutral"
    linear = spec.style == "ascii" and spec.ink_revision == 2 and (rw < w * cw or rh < h * ch)
    # Prefilter the real alpha tiles once when several strokes occupy a pixel.
    # This bounds the native intermediate even on very small custom canvases.
    tw, th = min(cw, max(1, math.ceil(3 * rw / w))), min(ch, max(1, math.ceil(3 * rh / h)))
    if (tw, th) != (cw, ch):
        if linear and not neutral:
            masks = np.stack(
                [
                    encode_srgb(
                        np.asarray(
                            Image.fromarray(LINEAR[tile]).resize((tw, th), Image.Resampling.BOX)
                        )
                    )
                    for tile in masks
                ]
            )
        else:
            masks = np.stack(
                [
                    np.asarray(Image.fromarray(tile).resize((tw, th), Image.Resampling.LANCZOS))
                    for tile in masks
                ]
            )
        cw, ch = tw, th
    filter_mode = Image.Resampling.BOX if rw <= w * cw else Image.Resampling.BICUBIC
    # Interpolating filters need their full support on either side of the
    # output strip. BOX samples within the selected pixel boundaries.
    radius = 1 if linear else 2 if filter_mode == Image.Resampling.BICUBIC else 0
    overlap = math.ceil(radius * max(1 / ch, h / rh))
    if w * cw * ch * (math.ceil(h / rh) + 1 + 2 * overlap) > 18_000_000:
        raise ValueError("Excessive strip memory. Choose a less extreme PNG aspect ratio.")
    # Sample consecutive native glyph strips at continuous output coordinates.
    # Each strip contains complete input rows, including fractional end cells.
    step = max(1, int(1_000_000 / (w * cw * ch) * rh / h))
    for y in range(0, rh, step):
        check()
        end = min(y + step, rh)
        top = max(0, y * h // rh - overlap)
        bottom = min(h, (end * h + rh - 1) // rh + overlap)
        box = (
            0,
            (y * h / rh - top) * ch,
            w * cw,
            min((bottom - top) * ch, (end * h / rh - top) * ch),
        )
        rows = grid.data[top:bottom]
        alpha = masks[rows[:, :, 0] - 32].astype("uint16")
        planes = []
        for c in range(3):
            if linear and neutral:
                blend = alpha.astype("f") / 255
                values = LINEAR[rows[:, :, 1 + c, None, None]] * blend + LINEAR[
                    NEUTRAL_BACKGROUND
                ] * (1 - blend)
                plane = values.transpose(0, 2, 1, 3).reshape(-1, w * cw)
                reduced = Image.fromarray(plane).resize(
                    (rw, end - y), Image.Resampling.BILINEAR, box=box
                )
                planes.append(Image.fromarray(encode_srgb(np.asarray(reduced))))
                continue
            values = (
                alpha * rows[:, :, 1 + c, None, None]
                + (255 - alpha) * rows[:, :, 4 + c, None, None]
                + 127
            ) // 255
            plane = values.transpose(0, 2, 1, 3).reshape(-1, w * cw).astype("uint8")
            if linear:
                reduced = Image.fromarray(LINEAR[plane]).resize(
                    (rw, end - y), Image.Resampling.BILINEAR, box=box
                )
                plane = encode_srgb(np.asarray(reduced))
            planes.append(Image.fromarray(plane))
        part = Image.merge("RGB", planes)
        if not linear:
            part = part.resize((rw, end - y), filter_mode, box=box)
        result.paste(part, ((width - rw) // 2, (height - rh) // 2 + y))
    return result


def lines(grid, fmt):
    w, h = grid.spec.size
    bold = grid.spec.style == "ascii"
    weight = "bold" if bold else "normal"
    pitch = 10 * w / (h * pixel_ratio(grid.spec))
    if fmt == "svg":
        yield f'<svg xmlns="http://www.w3.org/2000/svg" width="{10 * w}" height="{pitch * h:g}" font-family="monospace" font-weight="{weight}" font-size="{pitch * 0.8:g}">'
    elif fmt == "html":
        yield f'<!doctype html><meta charset="utf-8"><title>ASCII//GEN</title><style>pre{{font:{weight} 16px/{pitch}px monospace;font-variant-ligatures:none}}span{{display:inline-block;width:10px}}</style><pre>'
    for y, row in enumerate(grid.data):
        if fmt == "txt":
            yield row[:, 0].tobytes().decode("ascii") + "\n"
        elif fmt in {"ans", "ansi"} and bold and grid.spec.ink_revision == 2:
            bg = NEUTRAL_BACKGROUND if grid.spec.background == "neutral" else 0
            yield (
                f"\033[1;48;2;{bg};{bg};{bg}m"
                + "".join(f"\033[38;2;{r};{g};{b}m{chr(c)}" for c, r, g, b in row[:, :4].tolist())
                + "\033[0m\n"
            )
        elif fmt in {"ans", "ansi"}:
            yield (
                ("\033[1m" if bold else "")
                + "".join(
                    f"\033[38;2;{r};{g};{b};48;2;{i};{j};{k}m{chr(c)}"
                    for c, r, g, b, i, j, k in row.tolist()
                )
                + "\033[0m\n"
            )
        else:
            parts = []
            for x, cell in enumerate(row):
                char = escape(chr(cell[0]))
                fg, bg = cell[1:4].tobytes().hex(), cell[4:].tobytes().hex()
                if fmt == "svg":
                    parts.append(
                        f'<rect x="{10 * x}" y="{pitch * y:.4f}" width="10" height="{pitch:.4f}" fill="#{bg}"/><text x="{10 * x}" y="{pitch * (y + 0.79):.4f}" textLength="10" lengthAdjust="spacingAndGlyphs" fill="#{fg}">{char}</text>'
                    )
                else:
                    parts.append(f'<span style="color:#{fg};background:#{bg}">{char}</span>')
            yield "".join(parts) + "\n"
    if fmt == "svg":
        yield "</svg>"
    elif fmt == "html":
        yield "</pre>"


def export(path, grid, settings, pixels="", check=lambda: None):
    path = Path(path).expanduser()
    fmt = path.suffix.lower()[1:]
    if fmt not in FORMATS or (pixels and fmt != "png"):
        raise ValueError("Choose txt, ansi, png [native|1080p|4k|8k|WxH], html or svg")
    w, h = grid.spec.size
    if fmt in {"html", "svg"} and w * h > 1_000_000:
        raise ValueError("Browser export limited to 1M cells. Use PNG or fewer columns.")
    estimate = w * h * {"txt": 2, "svg": 240, "html": 80}.get(fmt, 48)
    if fmt == "png":
        pw, ph = canvas_size(grid.spec, pixels, settings)
        estimate = pw * ph * 4 + 2**20
    if estimate > shutil.disk_usage(path.parent).free:
        raise ValueError("Insufficient free space for export")
    check()
    output = path.open("xb")
    try:
        with output:
            if fmt == "png":
                raster(grid, settings, pixels, check).save(output, "PNG")
            else:
                for line in lines(grid, fmt):
                    check()
                    output.write(line.encode("ascii"))
            check()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path
