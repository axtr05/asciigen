"""Perceptual reconstruction at reading distance, using fixed font calibration."""

from functools import lru_cache

import numpy as np
from PIL import Image, ImageFilter

from asciigen.engine.ink import SH, SW, atlas

PRINTABLE = "".join(chr(i) for i in range(32, 127))


@lru_cache(maxsize=8)
def calibration(path, size):
    tiles = atlas(PRINTABLE, path, size)
    # Average physical ink before resampling. All outputs share one white point.
    peak = float(tiles.mean((1, 2)).max() / 255)
    small = np.stack(
        [np.asarray(Image.fromarray(t).resize((SW, SH), Image.Resampling.BOX)) for t in tiles]
    )
    return small, peak


def local_mean(a):
    box = 7
    padded = np.pad(a, box // 2, mode="edge")
    integral = np.pad(padded, ((1, 0), (1, 0))).cumsum(0, dtype="d").cumsum(1)
    return (
        integral[box:, box:]
        + integral[:-box, :-box]
        - integral[:-box, box:]
        - integral[box:, :-box]
    ) / (box * box)


def structural_similarity(a, b):
    ma, mb = local_mean(a), local_mean(b)
    va = np.maximum(0, local_mean(a * a) - ma * ma)
    vb = np.maximum(0, local_mean(b * b) - mb * mb)
    cov = local_mean(a * b) - ma * mb
    return float(
        np.mean(
            (2 * ma * mb + 0.01**2)
            * (2 * cov + 0.03**2)
            / ((ma * ma + mb * mb + 0.01**2) * (va + vb + 0.03**2))
        )
    )


def glyph_reconstruction(art, path, size):
    rows = art.splitlines()
    w = max(map(len, rows))
    ids = (
        np.frombuffer("".join(r.ljust(w) for r in rows).encode("ascii"), dtype=np.uint8).reshape(
            -1, w
        )
        - 32
    )
    glyphs, peak = calibration(path, size)
    grid = glyphs[ids].transpose(0, 2, 1, 3).reshape(len(rows) * SH, w * SW)
    raster = Image.fromarray(grid)
    # A reading-distance low pass averages glyph holes and line spacing.
    # Keep twice the horizontal cell resolution for contour placement.
    sample = (w * 2, len(rows) * 4)
    recon = np.asarray(
        raster.filter(ImageFilter.GaussianBlur(2)).resize(sample, Image.Resampling.BOX), dtype="f"
    ) / (255 * peak)
    return np.clip(recon, 0, 1)


def reference_image(im, w, h):
    return (
        np.asarray(
            im.convert("L")
            .resize((w * SW, h * SH), Image.Resampling.LANCZOS)
            .filter(ImageFilter.GaussianBlur(2))
            .resize((w * 2, h * 4), Image.Resampling.BOX),
            dtype="f",
        )
        / 255
    )


def reconstruction(im, art, path, size):
    recon = glyph_reconstruction(art, path, size)
    return reference_image(im, recon.shape[1] // 2, recon.shape[0] // 4), recon


def fidelity(im, art, path, size, reference=None):
    if reference is None:
        src, recon = reconstruction(im, art, path, size)
    else:
        src = reference
        recon = glyph_reconstruction(art, path, size)
    sim = structural_similarity(src, recon)
    tone = 1 - float(np.mean(abs(src - recon)))

    def grad(a):
        dy, dx = np.gradient(a)
        return np.stack((dx, dy), axis=-1)

    g = grad(src)
    mask = np.linalg.norm(g, axis=-1) > 0.025
    err = np.linalg.norm(g - grad(recon), axis=-1)
    edge = 1 - float(err[mask].mean() if mask.any() else err.mean())
    delta = abs(src - recon)

    def region_error(mask):
        return float(delta[mask].mean()) if mask.any() else None

    return dict(
        ssim=sim,
        tone_similarity=tone,
        contour_similarity=edge,
        shadow_mae=region_error(src < 0.25),
        highlight_mae=region_error(src > 0.75),
        reconstruction_score=0.5 * tone + 0.35 * sim + 0.15 * edge,
    )
