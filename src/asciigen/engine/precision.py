"""Tiled, font-calibrated photograph conversion. No model or terminal dependency."""

from dataclasses import dataclass
from functools import lru_cache
from math import sqrt
from typing import Literal

import numpy as np
import psutil
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator

from asciigen.engine.ink import SH, SW, atlas
from asciigen.engine.quality import PRINTABLE
from asciigen.engine.render import font_file, ratio

MAX_AXIS = 16384
MAX_CELLS = 8_000_000
LUMA = np.array([0.2126, 0.7152, 0.0722], dtype="f")


class Spec(BaseModel):
    model_config = ConfigDict(frozen=True)
    mode: Literal["rgb", "gray"]
    width: int = Field(ge=1, le=MAX_AXIS)
    height: int = Field(ge=1, le=MAX_AXIS)
    aspect: float = Field(gt=0, le=2)

    @model_validator(mode="after")
    def bounded(self):
        if self.width * self.height > MAX_CELLS:
            raise ValueError("Grid exceeds eight million characters")
        return self

    @property
    def size(self):
        return self.width, self.height

    @property
    def estimate(self):
        return f"{self.width}×{self.height} cells · {self.width * self.height * 7 / 2**20:.2f} MiB master"


def dimensions(image, settings, mode, resolution="auto", bounds=None):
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
        width = max(1, min(limit, bounds[0], int((bounds[1] + 0.499) / slope)))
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
    return Spec(mode=mode, width=width, height=max(1, round(width * slope)), aspect=aspect)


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


def features(x):
    centered = x - x.mean(axis=1, keepdims=True)
    patch = centered.reshape(-1, SH, SW)
    return np.concatenate(
        [centered, *(np.diff(patch, axis=a).reshape(len(x), -1) * 0.45 for a in (1, 2))], axis=1
    )


@lru_cache(maxsize=8)
def dictionary(path, size):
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
    vectors = features(patch)
    vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-6)
    centered = patch - patch.mean(1, keepdims=True)
    regression = centered / np.maximum((centered**2).sum(1, keepdims=True), 1e-6)
    return vectors, coverage, regression


def nearest(samples, vectors):
    # Absolute projection permits both dark and light strokes. The final two
    # components encode a small tone penalty, independent of stroke polarity.
    scores = np.einsum("ij,kj->ik", samples[:, :-2], vectors[:, :-2])
    np.abs(scores, out=scores)
    scores += np.einsum("ij,kj->ik", samples[:, -2:], vectors[:, -2:])
    return scores.argmax(1)


def cuda_search(samples, vectors):
    try:
        import torch

        a, b = [torch.from_numpy(x).cuda() for x in (samples, vectors)]
        scores = (a[:, :-2] @ b[:, :-2].T).abs() + a[:, -2:] @ b[:, -2:].T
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


def convert(image, settings, spec, check=lambda: None, progress=lambda _: None, search=nearest):
    check()
    width, height = spec.size
    bank = dictionary(settings.font or font_file(), settings.font_px)
    data = np.empty((height, width, 7), dtype=np.uint8)
    step = max(1, 8192 // width)
    last = -1
    for y in range(0, height, step):
        check()
        end = min(y + step, height)
        box = (0, image.height * y / height, image.width, image.height * end / height)
        strip = image.resize((width * SW, (end - y) * SH), Image.Resampling.LANCZOS, box=box)
        patches = (
            np.asarray(strip, dtype="f")
            .reshape(-1, SH, width, SW, 3)
            .transpose(0, 2, 1, 3, 4)
            .reshape(-1, SW * SH, 3)
        )
        if spec.mode == "gray":
            patches[:] = np.einsum("npc,c->np", patches, LUMA)[:, :, None]
        data[y:end] = match(patches, bank, search).reshape(-1, width, 7)
        percent = end * 100 // height
        if percent != last:
            progress(f"Matching glyphs · {percent}%")
            last = percent
    check()
    data.flags.writeable = False
    return Grid(spec, data)


def fitted(image, settings, master, bounds, check):
    if not bounds:
        return None
    spec = dimensions(
        image, settings, master.spec.mode, bounds=(min(bounds[0], master.spec.width), bounds[1])
    )
    if spec.size == master.spec.size:
        return None
    return convert(image, settings, spec, check)
