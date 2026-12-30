import io
import math
import shutil
import struct
import subprocess
import sys
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from asciigen.engine.ink import match

SAMPLE = (5, 8)
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16 - 0.5


@lru_cache
def font_file():
    if sys.platform == "win32":
        return "consola.ttf"
    if shutil.which("fc-match"):
        return subprocess.check_output(
            ["fc-match", "-f", "%{file}", "monospace"], text=True, timeout=3
        )
    return "DejaVuSansMono.ttf"


def terminal_geometry():
    if sys.platform == "win32":
        return bytes(8)
    import fcntl
    import termios

    return fcntl.ioctl(1, termios.TIOCGWINSZ, bytes(8))


def ratio(s, *, terminal_size=None):
    if s.cell_ratio:
        return s.cell_ratio
    try:
        rows, cols, x, y = struct.unpack("HHHH", terminal_geometry())
        if terminal_size and (cols, rows) != terminal_size and rows and cols:
            return None
        if all((rows, cols, x, y)):
            return x * rows / (y * cols)
    except OSError:
        pass
    font = ImageFont.truetype(s.font or font_file(), s.font_px)
    return max(1, round(font.getlength("M"))) / sum(font.getmetrics())


def snapshot_geometry(s):
    """Read live cell dimensions once per render, never into saved preferences."""
    if s.cell_ratio is not None:
        return s
    return s.model_copy(update={"cell_ratio": ratio(s)})


def dimensions(im, s, bounds=None):
    w, h = s.canvas
    slope = im.height / im.width * ratio(s)
    if s.canvas_height is None and (
        s.canvas_width is not None or s.preset in ("gallery", "master")
    ):
        # Width-led exports, with a total-cell ceiling for pathological aspect ratios.
        h = max(1, round(slope * w))
        if h * w > 500_000:
            factor = math.sqrt(500_000 / (h * w))
            w, h = max(1, int(w * factor)), min(500_000, max(1, int(h * factor)))
    if bounds:
        w, h = min(w, max(1, bounds[0])), min(h, max(1, bounds[1]))
    if round(w * slope) <= h:
        return w, max(1, round(w * slope))
    cols = max(1, min(w, round(h / slope)))
    return cols, max(1, min(h, round(cols * slope)))


@lru_cache(maxsize=512)
def glyph_mask(char, font_path):
    font = ImageFont.truetype(font_path, 24)
    tile = Image.new("L", (math.ceil(font.getlength("M")), sum(font.getmetrics())))
    ImageDraw.Draw(tile).text((0, 0), char, font=font, fill=255)
    return np.asarray(tile.resize(SAMPLE, Image.Resampling.BOX)).flatten()


@lru_cache(maxsize=16)
def templates(palette, font_path):
    a = np.asarray([glyph_mask(c, font_path) for c in palette], dtype=np.float32) / 255
    densities = a.mean(1)
    densities = (densities - densities.min()) / max(0.001, float(np.ptp(densities)))
    shape = a - a.mean(1, keepdims=True)
    shape /= np.maximum(np.linalg.norm(shape, axis=1, keepdims=True), 0.08)
    return densities, shape, a


def enhance(im, gamma, local_contrast=True):
    rgb = np.asarray(im.convert("RGB"), dtype=np.float32) / 255
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    y = linear @ np.array([0.2126, 0.7152, 0.0722], dtype="f")
    lum = np.where(y <= 0.0031308, 12.92 * y, 1.055 * y ** (1 / 2.4) - 0.055)
    lo, hi = np.percentile(lum, [1, 99])
    if hi - lo > 0.12:
        lum = 0.8 * np.clip((lum - lo) / (hi - lo), 0, 1) + 0.2 * lum
    gray = Image.fromarray(np.uint8(np.clip(lum, 0, 1) ** gamma * 255))
    return (
        gray.filter(ImageFilter.UnsharpMask(radius=3, percent=85, threshold=4))
        if local_contrast
        else gray
    )


def detail_contrast(gray, w, h):
    # Work in character-cell units so an export and a viewport receive
    # comparable local treatment. Limit the residual to protect soft skin.
    scale = max(0.65, min(gray.width / w, gray.height / h))
    source = np.asarray(gray, dtype="f")
    broad = np.asarray(gray.filter(ImageFilter.GaussianBlur(scale * 2.3)), dtype="f")
    fine = np.asarray(gray.filter(ImageFilter.GaussianBlur(scale * 0.45)), dtype="f")
    residual = 6 * np.tanh((source - broad) / 25) + 4 * np.tanh((source - fine) / 12)
    return Image.fromarray(np.uint8(np.clip(source + residual, 0, 255)))


def cells(im, w, h):
    sw, sh = SAMPLE
    a = np.asarray(im.resize((w * sw, h * sh), Image.Resampling.LANCZOS), dtype="f") / 255
    return a.reshape(h, sh, w, sw).transpose(0, 2, 1, 3).reshape(h * w, -1)


def glyph_indices(patches, w, h, palette, font, dither):
    den, shapes, _ = templates(palette, font)
    means = patches.mean(1)
    structure = patches - means[:, None]
    # Chunk the distance matrix to bound temporary memory at extreme resolution.
    indices = np.empty(w * h, dtype=int)
    errors = np.zeros((h + 1, w + 2))
    for start in range(0, len(means), 1024):
        end = min(start + 1024, len(means))
        target = means[start:end].copy()
        if dither == "ordered":
            yy, xx = np.divmod(np.arange(start, end), w)
            target += BAYER[yy % 4, xx % 4] * 0.032 * np.sin(np.pi * target)
        score = np.einsum("ij,kj->ik", structure[start:end], shapes)
        score *= 0.055
        if dither != "floyd":
            indices[start:end] = np.argmin(abs(target[:, None] - den) - score, axis=1)
            continue
        for j, value in enumerate(target):
            y, x = divmod(start + j, w)
            value = np.clip(value + errors[y, x + 1], 0, 1)
            idx = np.argmin(abs(value - den) - score[j])
            indices[start + j] = idx
            delta = (value - den[idx]) / 16
            errors[y, x + 2] += 7 * delta
            errors[y + 1, x : x + 3] += delta * np.array([3, 5, 1])
    return indices.reshape(h, w)


def prepare_surface(im, s, w, h):
    # Limit enhancement buffers to twice the sampled glyph raster.
    max_side = max(w * SAMPLE[0], h * SAMPLE[1]) * 2
    if max(im.size) > max_side:
        im = im.resize(
            tuple(max(1, round(side * max_side / max(im.size))) for side in im.size),
            Image.Resampling.LANCZOS,
        )
    gray = enhance(im, s.gamma, s.local_contrast and not s.quality)
    if s.quality and s.local_contrast:
        gray = detail_contrast(gray, w, h)
    if s.contrast_strength != 1:
        gray = ImageEnhance.Contrast(gray).enhance(s.contrast_strength)
    return im, gray


def compact_grid(s, bounds, w, h):
    """Use the screen-specific match below the high preset's character dimensions."""
    return (
        bounds is not None
        and s.terminal_shading
        and s.mode == "ascii"
        and s.quality
        and s.backend == "custom"
        and s.local_contrast
        and w < 160
        and h < 80
    )


def render(im, s, bounds=None, *, surfaces=None):
    w, h = dimensions(im, s, bounds)
    if s.backend == "chafa":
        return chafa(im, s, w, h)
    if surfaces is None:
        im, gray = prepare_surface(im, s, w, h)
    else:
        # All candidates share the source and geometry within this call.
        key = (w, h, s.gamma, s.local_contrast, s.quality)
        if key not in surfaces:
            surfaces[key] = prepare_surface(im, s, w, h)
        im, gray = surfaces[key]
    if s.mode == "braille":
        dots = np.asarray(gray.resize((w * 2, h * 4))).reshape(h, 4, w, 2)
        threshold = np.array([[16, 144], [208, 80], [48, 176], [240, 112]])
        bits = np.array([[1, 8], [2, 16], [4, 32], [64, 128]])
        codes = ((dots > threshold[None, :, None, :]) * bits[None, :, None, :]).sum((1, 3))
        return "\n".join("".join(chr(0x2800 + int(c)) if c else " " for c in row) for row in codes)
    palette = " ░▒▓█" if s.mode == "blocks" else s.palette
    if s.quality and s.mode != "blocks":
        idx = match(
            gray,
            w,
            h,
            palette,
            s.font or font_file(),
            s.font_px,
            s.shape_weight,
            s.dither,
            s.refine_neighbors,
            fitted=compact_grid(s, bounds, w, h),
        )
    else:
        idx = glyph_indices(cells(gray, w, h), w, h, palette, s.font or font_file(), s.dither)
    chars = np.array(list(palette))[idx]
    if s.mode in {"color", "gray"}:
        rgb = np.asarray(im.convert("RGB").resize((w, h)))
        if s.mode == "gray":
            rgb = np.repeat(np.asarray(gray.resize((w, h)))[:, :, None], 3, axis=2)
        return "\n".join(
            "".join(f"\033[38;2;{r};{g};{b}m{c}" for c, (r, g, b) in zip(row, colors)) + "\033[0m"
            for row, colors in zip(chars, rgb)
        )
    return "\n".join("".join(row) for row in chars)


def chafa(im, s, w, h):
    if not shutil.which("chafa"):
        raise RuntimeError("Chafa unavailable. Install chafa or select the custom backend.")
    data = io.BytesIO()
    (im.convert("L") if s.mode == "gray" else im).save(data, "PNG")
    symbols = {"blocks": "block", "braille": "braille"}.get(s.mode, "ascii")
    colors = {"color": "full", "gray": "full"}.get(s.mode, "none")
    args = [
        "chafa",
        "--format=symbols",
        "--stretch",
        "--fg-only",
        "--optimize=0",
        "--polite=on",
        "--animate=off",
        f"--size={w}x{h}",
        f"--symbols={symbols}",
        f"--colors={colors}",
        "-",
    ]
    return (
        subprocess.run(args, input=data.getvalue(), capture_output=True, check=True, timeout=30)
        .stdout.decode()
        .rstrip("\n")
    )


def demo():
    # A continuously shaded sphere with relief and a terminator, generated from normals.
    y, x = np.mgrid[-1:1:512j, -1:1:512j]
    r = x * x + y * y
    z = np.sqrt(np.maximum(0, 0.82 - r))
    bands = np.sin(26 * y + 3 * np.sin(5 * x + z) + np.sin(23 * x) * 0.25)
    light = np.clip(-0.58 * x - 0.46 * y + 0.7 * z, 0, 1)
    value = np.where(r < 0.82, (0.13 + 0.78 * light) * (0.82 + 0.15 * bands), 0.015)
    return Image.fromarray(np.uint8(value * 255)).convert("RGB")
