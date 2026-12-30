import re
from contextlib import nullcontext

import numpy as np

from asciigen.engine.render import SAMPLE, font_file, ratio, templates

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _density_metrics(im, art, s, bounds):
    rows = ANSI.sub("", art).splitlines()
    h = len(rows)
    w = max(map(len, rows))
    palette = "".join(dict.fromkeys(" " + "".join(rows)))
    densities, _, masks = templates(palette, s.font or font_file())
    ids = np.array([[palette.index(c) for c in row.ljust(w)] for row in rows])
    recon = densities[ids]
    src = np.asarray(im.convert("L").resize((w, h)), dtype="f") / 255

    def edges(a):
        return np.hypot(*np.gradient(a)) if min(a.shape) > 1 else np.zeros_like(a)

    sim = 1 - float(np.mean(abs(src - recon)))
    sw, sh = SAMPLE
    raster = masks[ids].reshape(h, w, sh, sw).transpose(0, 2, 1, 3).reshape(h * sh, w * sw)
    target = np.asarray(im.convert("L").resize((w * sw, h * sh)), dtype="f") / 255
    edge_score = 1 - float(np.mean(abs(edges(src) - edges(recon))))
    report = dict(
        blank=len(np.unique(ids)) < 2,
        dark=float(recon.mean()) < 0.035,
        bright=float(recon.mean()) > 0.965,
        contrast=float(np.std(recon)),
        density=np.histogram(recon, 5, (0, 1))[0].tolist(),
        edge_score=edge_score,
        raster_similarity=1 - float(np.mean(abs(raster - target))),
        aspect_error=abs(w / h * ratio(s) - im.width / im.height),
        clipped=bool(bounds and (w > bounds[0] or h > bounds[1])),
        score=0.8 * sim + 0.2 * edge_score,
    )
    return report


def evaluate(im, art, s, bounds=None):
    report = _density_metrics(im, art, s, bounds)
    if s.mode == "ascii":
        from asciigen.engine.quality import fidelity

        measures = fidelity(im, art, s.font or font_file(), s.font_px)
        report.update(measures)
    return report


def select_render(im, s, bounds=None, check=lambda: None, measure=lambda _: nullcontext()):
    """Bounded CPU-only competition. Every candidate respects the requested alphabet."""
    from asciigen.config import ASCII
    from asciigen.engine.render import compact_grid, dimensions, render, snapshot_geometry

    # All candidates share the same sampled reference, even across SIGWINCH.
    s = snapshot_geometry(s)
    compact = compact_grid(s, bounds, *dimensions(im, s, bounds))
    candidates = [s]
    if s.quality and s.backend == "custom" and s.mode == "ascii":
        # Compare the full alphabet with a stroke-rich subset; include extra
        # user glyphs only in the full-alphabet candidates.
        strokes = "".join(c for c in s.palette if c in ASCII)
        candidates.extend(
            [
                s.model_copy(update={"local_contrast": compact, "gamma": min(2, s.gamma * 1.06)}),
                s.model_copy(
                    update={
                        "palette": strokes if len(strokes) > 1 else s.palette,
                        "shape_weight": min(3, s.shape_weight * 1.5),
                    }
                ),
                s.model_copy(
                    update={"gamma": max(0.4, s.gamma * 0.87), "shape_weight": s.shape_weight * 0.7}
                ),
            ]
        )
    best = None
    surfaces = {}
    reference = None
    for i, candidate in enumerate(candidates[: s.candidates]):
        check()
        with measure("ascii_conversion"):
            art = render(im, candidate, bounds, surfaces=surfaces)
        with measure("candidate_scoring"):
            if s.mode == "ascii":
                # The ranking uses fidelity alone. Compute descriptive density
                # statistics once, after the winning candidate is known.
                from asciigen.engine.quality import fidelity, reference_image

                if reference is None:
                    rows = art.splitlines()
                    reference = reference_image(im, max(map(len, rows)), len(rows))

                metrics = fidelity(im, art, s.font or font_file(), s.font_px, reference)
            else:
                metrics = evaluate(im, art, candidate, bounds)
        ranking = "reconstruction_score" if "reconstruction_score" in metrics else "score"
        if best is None or metrics[ranking] > best[1][ranking]:
            metrics.update(
                candidate=i + 1,
                candidate_gamma=candidate.gamma,
                candidate_palette=candidate.palette,
                candidate_local_contrast=candidate.local_contrast,
                candidate_shape_weight=candidate.shape_weight,
            )
            best = (art, metrics)
    if s.mode == "ascii":
        with measure("candidate_scoring"):
            best[1].update(_density_metrics(im, best[0], s, bounds))
    return best
