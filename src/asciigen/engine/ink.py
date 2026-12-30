"""Match local ink distribution in the physical font cell, at two spatial scales."""

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Area samples retain left/right strokes, bowls, ascenders and descenders.
SW, SH = 4, 8


@lru_cache(maxsize=24)
def atlas(palette, path, size):
    font = ImageFont.truetype(path, size)
    width = max(1, round(font.getlength("M")))
    height = sum(font.getmetrics())
    tiles = []
    for char in palette:
        tile = Image.new("L", (width, height))
        ImageDraw.Draw(tile).text((0, 0), char, font=font, fill=255)
        tiles.append(np.asarray(tile))
    return np.stack(tiles)


def patches(gray, w, h):
    array = np.asarray(gray.resize((w * SW, h * SH), Image.Resampling.LANCZOS), dtype="f") / 255
    return array.reshape(h, SH, w, SW).transpose(0, 2, 1, 3).reshape(-1, SH, SW)


def features(samples):
    # The low-pass shape feature suppresses within-stroke aliasing. Include
    # signed gradients so a rising stroke differs from a falling one.
    coarse = samples.reshape(-1, 4, 2, 2, 2).mean((2, 4))
    mean = samples.mean((1, 2))
    centered = coarse - mean[:, None, None]
    horizontal = coarse[:, :, 1] - coarse[:, :, 0]
    vertical = np.diff(coarse, axis=1).reshape(-1, 6)
    return mean, np.concatenate(
        (centered.reshape(-1, 8), horizontal * 0.55, vertical * 0.55), axis=1
    )


@lru_cache(maxsize=24)
def descriptors(palette, path, size):
    tiles = atlas(palette, path, size)
    samples = (
        np.stack(
            [np.asarray(Image.fromarray(t).resize((SW, SH), Image.Resampling.BOX)) for t in tiles]
        ).astype("f")
        / 255
    )
    mean, shape = features(samples)
    # Normalize to the density actually attainable by this palette.
    peak = max(mean.max(), 0.001)
    return mean / peak, shape / peak, samples.reshape(-1, 4, 2, 2, 2).mean((2, 4)) / peak


def fitted_detail(samples, w, h, aspect):
    """Boost fine and broad contours before the last reduction to one glyph per cell."""
    values = samples.mean((1, 2))
    grid = Image.fromarray(values.reshape(h, w))

    def lowpass(scale):
        # Match the two blur axes in source space, including non-square cells.
        small = grid.resize(
            (max(1, round(w / scale)), max(1, min(h, round(w / (aspect * scale))))),
            Image.Resampling.BILINEAR,
        )
        return np.asarray(small.resize((w, h), Image.Resampling.BILINEAR)).ravel()

    fine = lowpass(3)
    broad = lowpass(8)
    residual = values - fine + 0.4 * (fine - broad)
    enhanced = np.clip(values + 0.16 * np.tanh(4 * residual), 0, 1)
    enhanced += 0.30 * enhanced * (1 - enhanced)
    return samples + (enhanced - values)[:, None, None]


def match(gray, w, h, palette, path, size, weight, dither, refine=True, *, fitted=False):
    from asciigen.engine.render import BAYER

    means, forms, tiles = descriptors(palette, path, size)
    samples = patches(gray, w, h)
    if fitted:
        samples = fitted_detail(samples, w, h, gray.width / gray.height)
        # Downsampled masks exaggerate some strokes. Keep the full cell's
        # measured area for tone and the coarse mask for shape.
        means = atlas(palette, path, size).mean((1, 2), dtype="f")
        means /= max(1, means.max())
        tiles = tiles + (means - tiles.mean((1, 2)))[:, None, None]
    target, structure = features(samples)
    norms = np.einsum("ij,ij->i", forms, forms)
    indices = np.empty(w * h, dtype=np.intp)
    errors = np.zeros((h + 1, w + 2), dtype="f") if dither == "floyd" else None
    for start in range(0, len(target), 1024):
        end = min(start + 1024, len(target))
        yy, xx = np.divmod(np.arange(start, end), w)
        t = target[start:end].copy()
        shape = structure[start:end]
        # Stronger geometry matching near transitions. In smooth skin tones,
        # suppress the tendency of dense glyphs to form a repeated pattern.
        energy = np.sqrt(np.mean(shape * shape, axis=1))
        strength = weight * (0.012 + np.minimum(0.45, energy * 2.4))
        spatial = (
            (norms - 2 * np.einsum("ij,kj->ik", shape, forms)) * strength[:, None] / forms.shape[1]
        )
        if dither == "ordered":
            t += BAYER[yy % 4, xx % 4] * 0.024 * np.sin(np.pi * t) * np.exp(-10 * energy)
        if errors is None:
            cost = (t[:, None] - means) ** 2 + spatial
            indices[start:end] = np.argmin(cost, axis=1)
        else:
            for j, (y, x) in enumerate(zip(yy, xx)):
                tone = np.clip(t[j] + errors[y, x + 1], 0, 1)
                idx = np.argmin((tone - means) ** 2 + spatial[j])
                indices[start + j] = idx
                err = (tone - means[idx]) / 16
                errors[y, x + 2] += 7 * err
                errors[y + 1, x : x + 3] += err * np.array((3, 5, 1))
    result = indices.reshape(h, w)
    if refine:
        refine_neighbors(
            result,
            samples,
            tiles,
            means,
            target,
            fitted=fitted,
            vary=fitted and dither == "ordered",
        )
    return result


def spread(a):
    """Separable triangular point spread, including the one-sample outer rim."""
    x = np.pad(a, [(0, 0)] * (a.ndim - 1) + [(2, 2)])
    x = (x[..., :-2] + 2 * x[..., 1:-1] + x[..., 2:]) * 0.25
    y = np.pad(x, [(0, 0)] * (a.ndim - 2) + [(2, 2), (0, 0)])
    return (y[..., :-2, :] + 2 * y[..., 1:-1, :] + y[..., 2:, :]) * 0.25


def refine_neighbors(ids, samples, tiles, means, tones, *, fitted=False, vary=False):
    # A glyph spills into adjacent cells at reading distance. Minimize the
    # overlapping raster error exactly for one glyph with its neighbors fixed.
    # Four disjoint groups allow simultaneous replacements within each group.
    h, w = ids.shape

    def stitch(grid):
        return grid.transpose(0, 2, 1, 3).reshape(h * 4, w * 2)

    source = samples.reshape(h, w, 4, 2, 2, 2).mean((3, 5))
    target = spread(stitch(source))
    footprints = spread(tiles).reshape(len(tiles), -1)
    penalty = (footprints**2).sum(1)
    for ry, rx in ((0, 0), (1, 1), (0, 1), (1, 0)):
        ys, xs = np.mgrid[ry:h:2, rx:w:2]
        ys, xs = ys.ravel(), xs.ravel()
        residual = target - spread(stitch(tiles[ids]))
        windows = np.lib.stride_tricks.sliding_window_view(residual, (6, 4))[::4, ::2]
        for start in range(0, len(ys), 1024):
            y, x = ys[start : start + 1024], xs[start : start + 1024]
            desired = windows[y, x].reshape(len(y), -1) + footprints[ids[y, x]]
            cost = penalty - 2 * np.einsum("ij,kj->ik", desired, footprints)
            cost += (7 if fitted else 2) * (tones[y * w + x, None] - means) ** 2
            if vary:
                # Break ties in flat areas without introducing another repeating row.
                phase = (x * 0.754877666 + y * 0.569840296) % 1
                cost += (
                    0.19
                    * np.minimum(1, 5 * tones[y * w + x, None])
                    * ((phase[:, None] + np.arange(len(means)) * 0.618033989) % 1)
                )
            ids[y, x] = cost.argmin(1)


def rasterize(art, path, size=16):
    rows = art.splitlines()
    palette = "".join(dict.fromkeys(" " + "".join(rows)))
    width = max(map(len, rows))
    lookup = {c: i for i, c in enumerate(palette)}
    ids = np.asarray([[lookup[c] for c in row.ljust(width)] for row in rows])
    tiles = atlas(palette, path, size)
    _, ch, cw = tiles.shape
    return Image.fromarray(tiles[ids].transpose(0, 2, 1, 3).reshape(len(rows) * ch, width * cw))
