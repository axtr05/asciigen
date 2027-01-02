"""Tiled, font-calibrated photograph conversion. No model or terminal dependency."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from math import sqrt
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import psutil
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator

from asciigen.engine.ink import SH, SW, atlas
from asciigen.engine.quality import PRINTABLE
from asciigen.engine.render import font_file, ratio

MAX_AXIS = 16384
MAX_CELLS = 8_000_000
NEUTRAL_BACKGROUND = 128
LUMA = np.array([0.2126, 0.7152, 0.0722], dtype="f")


class Spec(BaseModel):
    model_config = ConfigDict(frozen=True)
    mode: Literal["rgb", "gray"]
    # Absence in a saved 09A context always means the original two-color solver.
    style: Literal["ascii", "photographic"] = "photographic"
    ink_revision: Literal[1, 2] = 1
    background: Literal["black", "neutral"] = "black"
    source_aspect: float | None = Field(None, gt=0)
    width: int = Field(ge=1, le=MAX_AXIS)
    height: int = Field(ge=1, le=MAX_AXIS)
    aspect: float = Field(gt=0, le=2)

    @model_validator(mode="after")
    def bounded(self):
        if self.background == "neutral" and (self.style != "ascii" or self.ink_revision != 2):
            raise ValueError("Neutral background requires the current ASCII matcher")
        if self.width * self.height > MAX_CELLS:
            raise ValueError("Grid exceeds eight million characters")
        return self

    @property
    def size(self):
        return self.width, self.height

    @property
    def estimate(self):
        return f"{self.width}×{self.height} cells · {self.width * self.height * 7 / 2**20:.2f} MiB master"


class PrecisionOptions(BaseModel):
    """Rendering choices that can be selected before the RGB source exists."""

    model_config = ConfigDict(frozen=True)
    mode: Literal["rgb", "gray"] = "rgb"
    style: Literal["ascii", "photographic"] = "ascii"
    background: Literal["black", "neutral"] = "black"
    resolution: Literal["auto", "maximum"] | Annotated[int, Field(ge=1, le=MAX_AXIS)] = "auto"
    ink_revision: Literal[1, 2] = 2

    @property
    def label(self):
        style = "Photographic" if self.style == "photographic" else self.background.title()
        resolution = (
            f"{self.resolution} cols"
            if isinstance(self.resolution, int)
            else "Automatic"
            if self.resolution == "auto"
            else "Maximum"
        )
        return f"{style} · {'Grayscale' if self.mode == 'gray' else 'RGB'} · {resolution}"

    @classmethod
    def from_spec(cls, spec, *, resolution=None):
        return cls(
            mode=spec.mode,
            style=spec.style,
            background=spec.background,
            resolution=spec.width if resolution is None else resolution,
            ink_revision=spec.ink_revision,
        )

    def grid(self, image, settings):
        return dimensions(
            image,
            settings,
            self.mode,
            self.resolution,
            style=self.style,
            background=self.background,
            ink_revision=self.ink_revision,
        )


def dimensions(
    image,
    settings,
    mode,
    resolution="auto",
    bounds=None,
    *,
    style="ascii",
    ink_revision=2,
    background="black",
):
    aspect = ratio(settings)
    slope = image.height * aspect / image.width
    # Reserve work space for source encoding, the strip matcher and cache writes.
    budget = (
        psutil.virtual_memory().available // 2 - 64 * 2**20 - image.width * image.height * 8
    ) // 32
    cells = min(MAX_CELLS, budget)
    if cells < 1:
        raise ValueError("Insufficient available RAM for this image")
    limit = min(MAX_AXIS, int(MAX_AXIS / slope), int(sqrt(cells / slope)))
    while limit and limit * max(1, round(limit * slope)) > cells:
        limit -= 1
    if not limit:
        raise ValueError("Image too tall for available grid")
    if bounds:
        width = max(1, min(limit, bounds[0], round(bounds[1] / slope)))
    elif resolution == "auto":
        thumb = np.asarray(image.resize((96, 96), reducing_gap=2).convert("L"), dtype="f")
        detail = sum(np.abs(np.diff(thumb, axis=i)).mean() for i in range(2))
        # Complex contours benefit from nearly one column per source pixel.
        width = min(limit, 3840, max(1, round(image.width * min(1, 0.55 + float(detail) / 80))))
    elif resolution == "maximum":
        width = min(limit, 3840)
    else:
        width = int(resolution)
        if not 1 <= width <= limit:
            raise ValueError(f"Choose 1–{limit} columns for this image and available RAM")
    height = max(1, round(width * slope))
    if bounds:
        height = min(height, max(1, bounds[1]))
    return Spec(
        mode=mode,
        style=style,
        ink_revision=ink_revision if style == "ascii" else 1,
        background=background if style == "ascii" else "black",
        width=width,
        height=height,
        aspect=aspect,
        source_aspect=image.width / image.height,
    )


@dataclass(frozen=True)
class Grid:
    spec: Spec
    # Per character: ASCII code, foreground RGB, background RGB.
    data: np.ndarray

    def text(self):
        return b"\n".join(row.tobytes() for row in self.data[:, :, 0]).decode("ascii")

    @classmethod
    def unpack(cls, spec, raw):
        if not isinstance(raw, bytes) or len(raw) != spec.width * spec.height * 7:
            return None
        data = np.frombuffer(raw, dtype=np.uint8).reshape(spec.height, spec.width, 7)
        codes = data[:, :, 0]
        if codes.min() < 32 or codes.max() > 126:
            return None
        return cls(spec, data)


def grid_font(settings, style):
    path = settings.font or font_file()
    if style == "ascii":
        if path == "consola.ttf":
            return "consolab.ttf"
        font = Path(path)
        stem = font.stem.removesuffix("-Regular")
        bold = font.with_name(stem + "-Bold" + font.suffix)
        if bold.is_file():
            return str(bold)
    return path


def multiscale(values):
    fine = features(values)
    coarse = fine[:, : SH * SW].reshape(-1, 4, 2, 2, 2).mean((2, 4)).reshape(-1, 8)
    return np.column_stack((fine, 1.4 * coarse))


def features(x):
    centered = x - x.mean(axis=1, keepdims=True)
    patch = centered.reshape(-1, SH, SW)
    return np.concatenate(
        [centered, *(np.diff(patch, axis=a).reshape(len(x), -1) * 0.45 for a in (1, 2))], axis=1
    )


@lru_cache(maxsize=8)
def dictionary(path, size, strokes=False):
    masks = atlas(PRINTABLE[1:], path, size)
    coverage = masks.mean((1, 2), dtype="f") / 255
    patch = (
        np.stack(
            [
                np.asarray(Image.fromarray(m).resize((SW, SH), Image.Resampling.LANCZOS))
                for m in masks
            ]
        )
        .reshape(len(masks), -1)
        .astype("f")
        / 255
    )
    vectors = multiscale(patch) if strokes else features(patch)
    vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-6)
    centered = patch - patch.mean(1, keepdims=True)
    regression = centered / np.maximum((centered**2).sum(1, keepdims=True), 1e-6)
    return vectors, coverage, regression


def nearest(samples, vectors, *, signed=False):
    # Absolute projection permits both dark and light strokes. The final two
    # components encode a small tone penalty, independent of stroke polarity.
    scores = np.einsum("ij,kj->ik", samples[:, :-2], vectors[:, :-2])
    if not signed:
        np.abs(scores, out=scores)
    scores += np.einsum("ij,kj->ik", samples[:, -2:], vectors[:, -2:])
    return scores.argmax(1)


def cuda_search(samples, vectors, *, signed=False):
    try:
        import torch

        a, b = [torch.from_numpy(x).cuda() for x in (samples, vectors)]
        scores = a[:, :-2] @ b[:, :-2].T
        if not signed:
            scores.abs_()
        scores += a[:, -2:] @ b[:, -2:].T
        return scores.argmax(1).cpu().numpy()
    except (ImportError, RuntimeError, AssertionError, OSError) as exc:
        raise RuntimeError(
            "CUDA search unavailable. Retry without --cuda-search for CPU conversion."
        ) from exc


def match(patches, bank, search):
    vectors, coverage, regression = bank
    luminance = np.einsum("npc,c->np", patches, LUMA)
    mean = patches.mean(1)
    tone = luminance.mean(1) / 255
    density = coverage / coverage.max()
    # Break low-texture ties with the ink density nearest the source tone.
    idx = search(
        np.column_stack((features(luminance), tone, np.ones_like(tone))),
        np.column_stack((vectors, 16 * density, -8 * density**2)),
    )
    # Least squares per channel. Constrain faint strokes for legibility,
    # then solve the intercept using physical (pre-resampling) ink coverage.
    delta = np.einsum("np,npc->nc", regression[idx], patches - mean[:, None, :])
    # A single stroke polarity avoids false hues where channels straddle mid-gray.
    faint = np.max(np.abs(delta), axis=1) < 40
    delta[faint] = np.where(tone[faint, None] < 0.5, 40, -40)
    alpha = coverage[idx, None]
    fg = np.clip(mean + (1 - alpha) * delta, 0, 255)
    bg = np.clip((mean - alpha * fg) / (1 - alpha), 0, 255)
    return np.column_stack((idx + 33, fg.round(), bg.round())).astype("uint8")


def ink_match(patches, bank, search):
    """Reconstruct with strokes alone on black, normalized to the font's white point."""
    vectors, coverage, _ = bank
    density = coverage / max(1e-6, coverage.max())
    rgb = patches.mean(1) / 255
    luma = np.einsum("npc,c->np", patches, LUMA) / 255
    # Lift midtones within the reachable ink range. Keep saturated colors
    # from clipping by budgeting coverage against the strongest channel.
    peak = rgb.max(1)
    target = peak**0.76
    tone = luma.mean(1)
    desired = target + 0.07 * (1 - target) * tone
    # Signed, normalized correlation places ink on the light side of an edge.
    # The quadratic coverage cost also discourages sparse bright highlights.
    structure = multiscale(luma)
    magnitude = np.linalg.norm(structure, axis=1)
    structure /= np.maximum(1, magnitude[:, None])
    weight = 5 + 4 * target
    idx = search(
        np.column_stack((structure, 2 * weight * desired, weight)),
        np.column_stack((vectors, density, -(density**2))),
        signed=True,
    )
    ink = density[idx]
    # Divide the requested channel averages by measured ink. Constrain gain
    # uniformly across channels so that saturated strokes keep their hue.
    value = np.minimum(1, target / np.maximum(ink, 1e-6))
    fg = rgb * (255 * value / np.maximum(peak, 1e-6))[:, None]
    cells = np.zeros((len(idx), 7), dtype=np.uint8)
    cells[:, 0] = idx + 33
    cells[:, 1:4] = np.rint(fg)
    return cells


@lru_cache(maxsize=8)
def row_harmonic(path, size):
    # Compare the normalized first harmonic of horizontal ink averaged across
    # the font cell. Repeating high-amplitude profiles accentuates character rows.
    masks = atlas(PRINTABLE[1:], path, size)
    profile = masks.mean(axis=2)
    energy = np.abs(np.fft.rfft(profile, axis=1))
    return (energy[:, 1] / np.maximum(1e-6, energy[:, 0])).astype("f")


def bright_ink_match(patches, bank, search, harmonic):
    vectors, coverage, _ = bank
    density = coverage / max(1e-6, coverage.max())
    rgb = patches.mean(1) / 255
    peak = rgb.max(1)
    luma = np.einsum("npc,c->np", patches, LUMA) / 255

    # Lift midtones inside the font's reachable range. Prefer slightly denser
    # glyphs than that budget requires so visible ink can stay below clipping.
    target = peak**0.64
    desired = np.minimum(1, target + 0.26 * np.sqrt(peak) * (1 - peak))
    structure = multiscale(luma)
    structure /= np.maximum(1, np.linalg.norm(structure, axis=1, keepdims=True))
    weight = 5 + 4 * desired
    idx = search(
        np.column_stack((structure, 2 * weight * desired, weight)),
        np.column_stack((vectors, density, -(density**2) - 0.08 * harmonic**2)),
        signed=True,
    )

    # Use a common gain for all channels to preserve the source hue.
    value = np.minimum(1, target / np.maximum(density[idx], 1e-6))
    foreground = rgb * (255 * value / np.maximum(peak, 1e-6))[:, None]
    cells = np.zeros((len(idx), 7), dtype=np.uint8)
    cells[:, 0] = idx + 33
    cells[:, 1:4] = np.rint(foreground)
    return cells


def neutral_ink_match(patches, bank, search, harmonic):
    """Fit colored strokes on a single neutral canvas."""
    vectors, coverage, _ = bank
    density = coverage / max(1e-6, coverage.max())
    background = NEUTRAL_BACKGROUND / 255
    delta = patches.mean(1) / 255 - background
    luma = np.einsum("npc,c->np", patches, LUMA) / 255
    extent = np.maximum(delta.max(1) / (1 - background), -delta.min(1) / background)
    target = extent**0.78
    desired = np.minimum(1, target + 0.25 * np.sqrt(extent) * (1 - extent))
    structure = multiscale(luma)
    # Dark strokes carry the opposite gradient. Mixed RGB signs are
    # retained when solving the foreground below.
    structure *= np.where(luma.mean(1, keepdims=True) >= background, 1.0, -1.0)
    structure /= np.maximum(1, np.linalg.norm(structure, axis=1, keepdims=True))
    weight = 5 + 4 * desired
    idx = search(
        np.column_stack((structure, 2 * weight * desired, weight)),
        np.column_stack((vectors, density, -(density**2) - 0.08 * harmonic**2)),
        signed=True,
    )
    value = np.minimum(1, target / np.maximum(density[idx], 1e-6))
    foreground = background + delta * (value / np.maximum(extent, 1e-6))[:, None]
    cells = np.full((len(idx), 7), NEUTRAL_BACKGROUND, dtype=np.uint8)
    cells[:, 0] = idx + 33
    cells[:, 1:4] = np.rint(np.clip(foreground, 0, 1) * 255)
    return cells


def strip_workers(width, height, search):
    # Keep previews, CUDA and caller-supplied search functions serial. Limit
    # CPU concurrency and scratch space while an interactive studio is live.
    if width * height < 250_000 or search is not nearest:
        return 1
    try:
        cores = len(psutil.Process().cpu_affinity())
    except (AttributeError, OSError, psutil.Error):
        cores = psutil.cpu_count() or 1
    available = psutil.virtual_memory().available
    return max(1, min(4, cores // 2, available // (128 * 2**20)))


def convert(image, settings, spec, check=lambda: None, progress=lambda _: None, search=nearest):
    check()
    width, height = spec.size
    font = grid_font(settings, spec.style)
    bank = dictionary(font, settings.font_px, spec.style == "ascii")
    matcher = ink_match if spec.style == "ascii" else match
    harmonic = (
        row_harmonic(font, settings.font_px)
        if spec.style == "ascii" and spec.ink_revision == 2
        else None
    )
    compensated_match = neutral_ink_match if spec.background == "neutral" else bright_ink_match
    data = np.empty((height, width, 7), dtype=np.uint8)
    step = max(1, 8192 // width)

    def render_strip(y):
        end = min(y + step, height)
        box = (0, image.height * y / height, image.width, image.height * end / height)
        strip = image.resize((width * SW, (end - y) * SH), Image.Resampling.LANCZOS, box=box)
        patches = (
            np.asarray(strip)
            .reshape(-1, SH, width, SW, 3)
            .transpose(0, 2, 1, 3, 4)
            .reshape(-1, SW * SH, 3)
            .astype("f")
        )
        if spec.mode == "gray":
            patches[:] = np.einsum("npc,c->np", patches, LUMA)[:, :, None]
        cells = (
            matcher(patches, bank, search)
            if harmonic is None
            else compensated_match(patches, bank, search, harmonic)
        )
        return y, end, cells

    last = -1

    def accept(result):
        nonlocal last
        check()
        y, end, cells = result
        data[y:end] = cells.reshape(-1, width, 7)
        percent = end * 100 // height
        if percent != last:
            progress(f"Matching glyphs · {percent}%")
            last = percent

    offsets = range(0, height, step)
    workers = strip_workers(width, height, search)
    if workers == 1:
        for y in offsets:
            check()
            accept(render_strip(y))
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for start in range(0, len(offsets), workers):
                check()
                for result in pool.map(render_strip, offsets[start : start + workers]):
                    accept(result)
    check()
    data.flags.writeable = False
    return Grid(spec, data)


def fitted(image, settings, master, bounds, check):
    if not bounds:
        return None
    spec = dimensions(
        image,
        settings,
        master.spec.mode,
        bounds=bounds,
        style=master.spec.style,
        ink_revision=master.spec.ink_revision,
        background=master.spec.background,
    )
    if spec.size == master.spec.size:
        return None
    return convert(image, settings, spec, check)
